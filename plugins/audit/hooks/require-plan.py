#!/usr/bin/env python3
"""
Plan-first enforcement — registered under BOTH PreToolUse and PostToolUse
(matcher: Edit|Write|MultiEdit|NotebookEdit, and mcp__.*).

AN MCP SERVER'S WRITE TOOL IS THE SAME WRITE. It reaches no edit-tool matcher, so
until it was wired here a filesystem server's `write_file` walked past this gate
while `Edit` of the same path was refused — the same disagreement `sed -i` had, in
the other direction. `_mcp_plan_target` resolves WHICH path such a call is decided
on and hands it to the ordinary decision below, so the verdict is not a second
implementation that can drift: an MCP write to a phase shard meets the subagent
refusal and the lock, an MCP write to a source file meets the gate's tier.
`_config.mcp_payload` says what counts as a write and states the direction it is
allowed to be wrong in (under-coverage, never a refused read).

Enforces a "Plan-first development" workflow: a non-trivial code change must be
planned via a task in the audit manifest and executed through /audit, OR opted out
for a single change with the bypass keyword (armed by detect-plan-skip.py).

This is the PLUGIN version — every project-specific value comes from the consuming
repo's `.claude/audit.config.json` (loaded by _config.py) with safe defaults:
  manifestPath, exemptGlobs, trivialLineThreshold, stateDir, logsDir, bypassKeyword.

Decision order (ALLOW = silent exit 0; BLOCK = permissionDecision "deny" JSON
on stdout + exit 0 — the canonical PreToolUse protocol — PreToolUse only;
ASK = permissionDecision "ask" when planGate pins that tier):
  1. No file_path / unknown tool / parse error → ALLOW (never break legit work).
  1b. Target is outside `root` (_config.within_root said no) → asked a SECOND
     question before any verdict: is it a LINKED WORKTREE of this same
     repository (_config.path_tree)? If so this is not out of scope at all —
     the plan gate re-roots onto that tree's own toplevel and every step below
     runs exactly as it would have from inside it, manifest included. Only a
     tree that is genuinely unrelated (a different repository, or none at
     all) is OUT OF SCOPE → ALLOW, naming the scope: a manifest names paths in
     its own tree, so no plan could ever cover this one. And a tree this
     process cannot even ask git about → BLOCK, naming what could not be
     established — a guard does not guess at its own jurisdiction.
  2. Target matches an exempt glob (from config) → ALLOW.
  3. Target belongs to a task whose status == "in_progress" in the manifest →
     ALLOW. On the PostToolUse pass a covered edit may additionally carry the
     ownership advisory (_owner_note): additionalContext, once per
     session+area, never a verdict.
  3b. Target matches an `outputs` pattern of such a task → ALLOW. The files a
     run PRODUCES have a place in the plan instead of being reported as
     uncovered forever; the pattern is graded by the same rule that refuses to
     write one, and a pattern reaching the whole tree is honoured by nothing.
  3c. The call is a runner-started WRITER session's, on PreToolUse, and
     `audit-task.py scope --in-session` widens its task by the target there
     and then (`_session_widen`: one locked decision over the real path - a
     source file beside one the task declares, held by no other live task,
     never a module a hook runs or imports, a bounded number of times per
     task), read off the plan afterwards → ALLOW. Asked the same way in a
     task worktree, before the bound task's refusal; never for a subagent, or
     for a writer whose task is bound to another worktree. Not widened -
     refused, or any error - the edit goes on through the steps below, and a
     refusal tells the writer to ask in its closing JSON object and finish
     the rest of the task.
  4. A single-use bypass is armed for this session (and not older than
     BYPASS_TTL_SECONDS via its armedAtEpoch; a legacy slot without the field
     has no TTL) → ALLOW.
  5. Trivial-edit allowance: the FIRST non-exempt code file of a writer (the
     main loop, or one dispatched agent - `_config.slot_key`) with
     change magnitude <= trivialLineThreshold → ALLOW. A 2nd distinct
     non-exempt file, or a change over the threshold → the gate's tier decides
     (observe/warn/ask/deny — _config.plan_gate_mode; which ladder step put
     it there is _config.plan_gate_step, and a plan holding phases with none
     running is a deny step whose refusal names how to start a phase).

Every verdict past step 5 also drops one line into the gate events feed
(_config.append_gate_event → <logsDir>/plan-gate-events.jsonl): deny and
ask.shown on the Pre pass (a denial has no Post), allow.trivial when the slot
is taken (normally Pre — see below), everything else when the edit actually
happened.

"Change magnitude" is max(added lines, added chars / 200, removed lines) — a
single-line minified blob and a large deletion both count as large.

TRANSACTIONAL STATE (decide at PreToolUse, commit at PostToolUse), WITH ONE
EXCEPTION:
  PreToolUse does not consume the bypass, because the edit may still be denied
  by a sibling hook (guard-edits) or by the user's permission prompt.
  PostToolUse — which fires only after the tool actually ran — CONSUMES the
  bypass (single-use, logged). Accepted residual: several edits batched in one
  assistant message can ride one armed bypass ("single-use per tool batch").
  THE FREE-FILE SLOT IS THE EXCEPTION: it is TAKEN at PreToolUse (and its
  allow.trivial row written then), because guard-secrets-read takes the same
  slot for a shell write at its own Pre and has no Post pass; a slot left free
  until this hook's Post was a window in which a shell write could take it
  from an edit already allowed. The exclusive take (`_config.take_trivial_slot`)
  means two files racing the slot cannot both win it. The cost is the
  stricter direction: an edit refused after its Pre has still spent the slot
  for every other file.
  BUT A TAKE IS NOT AN EDIT. Anything handing this hook a Pre payload takes
  the slot, an executor asking by hand whether an edit would pass included,
  so the take alone never vouches for its own file. The Post pass CONFIRMS
  the take (`_config.confirm_trivial_slot`), and a later edit of the slot's
  file is "already being worked" only once confirmed or once git lists the
  file changed from HEAD (`_config.file_differs_from_head`). An unconfirmed
  take of an unchanged file is graded as a fresh take of that same file:
  allowed when small, graded on the tier when large. guard-secrets-read's
  shell takes are never confirmed (it has no Post pass); its own verdicts
  read the slot unchanged, and an Edit of a file a shell write took is
  waved through once that write has changed it.

Contract: a block emits {"hookSpecificOutput": {"permissionDecision": "deny",
"permissionDecisionReason": ...}} on stdout and exits 0 (the deprecated exit-2 +
stderr channel is indistinguishable from a hook crash). PostToolUse always
exits 0 silently. Any unexpected input / exception exits 0.

This hook carries no `--selftest` of its own any more; its cases live in
`tests/test_require_plan.py` (hyphens become underscores - a
hyphenated name is not importable). A test of a hook may import from `scripts/`
even though the hook itself may not; see `tests/_harness.py`.
"""
import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _config  # noqa: E402


# --- the reasons this gate publishes -------------------------------------------
# Every `reason` a gate-events row from this hook carries, as the TEMPLATE it is
# formatted from, keyed by the event carrying it. Published for the reason
# `detect-plan-skip.ARMED_REASON` is published, a tier further up: these sentences
# are PAINTED. The panel's gate card lists them and the screenshot fixture seeds a
# feed it then photographs, so a painter left to retype them holds a copy that
# agrees with the writer right up until the release that repairs the writer alone.
#
# THE WRITERS BELOW FORMAT THESE ENTRIES, which is what makes the table a
# publication rather than a second spelling. The wording lives here; the values a
# conversion takes live at the call site that has them; neither half can drift
# from the other because neither is a copy.
#
# AN OUT-OF-POLICY EDIT IS GRADED, NOT REWORDED, so the same pair of templates is
# keyed under every tier it can be graded into: what the gate FOUND does not
# change with how loudly it is allowed to say it. Only this hook's own events are
# here - `bypass.armed` is written one file over and published there.
#
# A REFUSAL WITH NO ROW IS OUT OF SCOPE BY THE SAME RULE, NOT AN EXCEPTION TO IT.
# `_CANNOT_PLACE` (jurisdiction - a target this process cannot even ask git about)
# and `_SUBAGENT_MANIFEST` (authority - a subagent reaching for the plan) each
# `block` straight out of `decide()` without ever calling `append_gate_event`: the
# edit is refused before there is a row to paint, so neither reaches the events
# feed, the panel's gate card, or the screenshot fixture that reads this table.
# This table publishes what gets painted; a refusal nothing paints belongs to the
# permission-decision message alone, and adding it here would be a wording this
# hook can never produce as a row - the over-fire half of the same floor below.
#
# `tests/test_require_plan.py` holds the floor in both directions,
# as cases rather than as this paragraph: a sentence this hook writes that the
# table does not carry, and a table entry this hook cannot produce, each turn it
# red. A published set that quietly stops covering its subject is the defect the
# table exists to make impossible, not a smaller version of it.
REASON_FIRST_SMALL = "first small file (magnitude %d)"
REASON_BYPASS_EXPIRED = "expired unused"
REASON_BYPASS_CONSUMED = "single-use bypass consumed"
REASON_SLOT_SPENT = "this writer's one free file was already spent on %s by %s at %s"
REASON_MAGNITUDE = "change magnitude %d (> %d)"

_OUT_OF_POLICY = (REASON_SLOT_SPENT, REASON_MAGNITUDE)

GATE_REASONS = {
    "allow.trivial": (REASON_FIRST_SMALL,),
    "bypass.expired": (REASON_BYPASS_EXPIRED,),
    "bypass.consumed": (REASON_BYPASS_CONSUMED,),
    "observe": _OUT_OF_POLICY,
    "warn": _OUT_OF_POLICY,
    "ask.shown": _OUT_OF_POLICY,
    "ask.approved": _OUT_OF_POLICY,
    "deny": _OUT_OF_POLICY,
}


# --- helpers (shared implementations live in _config.py) -----------------------
_rel_path = _config.rel_path
_matches_exempt = _config.matches_exempt
_strip_line_suffix = _config.strip_line_suffix


def _as_subagent(data):
    """Whether this call gets a SUBAGENT's verdict: a dispatched subagent's
    (`_config.is_subagent`), or any call from a writer or reviewer session the
    runner started (`_config.writer_role`), whose payload carries no `agent_id`.

    The second question can only add restriction: with no mark in the
    environment this is `is_subagent` alone, so every verdict an orchestrator
    session got before is the one it gets now."""
    return _config.is_subagent(data) or _config.writer_role(data) is not None


def _change_magnitude(tool, ti):
    """Effective size of a change, in 'lines'.

    max(added lines, added chars / 200, removed lines): line count alone lets a
    20k-char single-line blob or a 2000-line deletion pass as 'trivial'. The
    old content of a Write is unknowable from tool_input — documented residual.

    An MCP payload is measured off the longest string it carries
    (`_config.mcp_payload`'s `body`), because which key holds the bytes is the
    server author's vocabulary and not a contract. Same residual, one server over:
    what the target held BEFORE the call is not in the payload.
    """
    lines = _config.text_lines
    measure = _config.text_magnitude
    char_lines = _config.text_char_lines

    if str(tool).startswith("mcp__"):
        return measure(_config.mcp_payload(ti).get("body") or "")
    if tool == "Write":
        return measure(ti.get("content", ""))
    if tool == "Edit":
        return _config.change_magnitude(ti.get("new_string", ""),
                                        ti.get("old_string", ""))
    if tool == "MultiEdit":
        new_l = new_c = old_l = 0
        for e in ti.get("edits", []) or []:
            new, old = e.get("new_string", ""), e.get("old_string", "")
            new_l += lines(new)
            new_c += char_lines(new)
            old_l += lines(old)
        return max(new_l, new_c, old_l)
    if tool == "NotebookEdit":
        return measure(ti.get("new_source", ""))
    return 0


def _ensure_dir(p):
    # ensure_local_dir also drops the `*` .gitignore marker - every dir this
    # hook creates (state, logs) is local scratch that must not reach git.
    _config.ensure_local_dir(p)


def _append_log(logs, line):
    try:
        _ensure_dir(logs)
        with open(logs / "plan-bypass.log", "a", encoding="utf-8",
                  newline="\n") as fh:
            fh.write(line + "\n")
    except Exception:
        pass


# A REFUSAL ABOUT JURISDICTION RATHER THAN THE PLAN - the first of two such
# refusals in this file, and this one fires earlier than either: every OTHER
# block here says the plan does not cover a file; this one says the gate
# cannot even tell whether the file is its business at all, which is a
# question `_config.path_tree` asks only once `within_root` has already
# answered no. Refusing rather than allowing is deliberate here and nowhere
# else in this file's out-of-scope handling: an edit this process cannot place
# is not the same claim as one it placed and found unrelated, and folding the
# two together is exactly how a worktree of this project went unjudged.
_CANNOT_PLACE = (
    "%s cannot be placed: %s.\n"
    "This project is a git repository, and an edit outside it is judged "
    "against whichever tree git says it actually belongs to - a linked "
    "worktree of this same repository is still the plan's business, and a "
    "truly unrelated location is not. This process could not ask that "
    "question at all, so it will not guess at the answer either way.\n"
    "Run the edit somewhere `git -C` can reach (an existing directory), or "
    "point CLAUDE_PROJECT_DIR at the tree the file actually sits in."
)

# THE SECOND, AND THE ONE THAT IS ABOUT CONCURRENCY RATHER THAN COVERAGE OR
# JURISDICTION. It is about who is holding the pen: another session has this
# manifest's lock and is alive, so this write would land on top of theirs.
# Says the holder, what they are doing, the basis for calling them alive, and
# the one command that resolves it.
# What a SUBAGENT is told when it reaches for the plan itself. Its own
# constant rather than a branch inside the refusal below, because this is a
# different refusal: the file is not out of scope, it is out of AUTHORITY, and the
# remedy is not a wider scope but a message to the orchestrator.
#
# AND IT NAMES THE COMMAND. "Tell the orchestrator what you need" left the reader
# to invent the request, and a refusal a subagent cannot act on without a human is
# the shape `_declaration_note` already paid for twice. The three writes it may ask
# for each have one verb, so the report can carry it: the orchestrator runs the
# command, the subagent quotes it. Named as the ROUTE to a state, the way
# `_declaration_note` names `/audit:task start` - a respelt verb leaves the
# sentence around it true.
_SUBAGENT_MANIFEST = (
    "%s is the audit plan, and the plan belongs to the orchestrator.\n"
    "You are a subagent: your job is one task, and a task that edits the plan it "
    "is being judged by is a task nobody can review. This is why the exemption "
    "that lets the ORCHESTRATOR write here does not extend to you.\n"
    "Do this: STOP, and tell the orchestrator what you need, naming the command "
    "it has to run - a wider scope is `/audit:task scope <taskId> --files ...`, "
    "an unstarted task is `/audit:task start <taskId>`, new work is "
    "`/audit:task add \"<title>\" --phase <phaseId>`. Those are ITS commands, not "
    "yours to run: they write the plan. It owns those writes and will make them, "
    "then tell you to carry on.\n"
    "If you reached for %s to get past a plan-gate refusal on a source file, that "
    "is the case this rule exists for: report the refusal instead."
)

_LOCK_DENY = (
    "%s is under the %s lock, held by another LIVE session (%s).\n"
    "  doing: %s\n"
    "  basis: %s\n"
    "Writing it now would overwrite their work with no conflict and no warning —\n"
    "one working tree, so git never sees two versions.\n"
    "Wait for that run, or check it with:\n"
    "  python3 \"${CLAUDE_PLUGIN_ROOT}/scripts/governance/audit-lock.py\" status\n"
    "If you believe that session is gone, do NOT edit around this — take the lock\n"
    "over properly so the record says who holds it:\n"
    "  python3 \"${CLAUDE_PLUGIN_ROOT}/scripts/governance/audit-lock.py\" acquire %s --takeover"
)

_LOCK_WARN = (
    "%s is under the %s lock, held by %s — a session that is no longer running\n"
    "(%s). Nothing is writing against you, so this edit is allowed. But the lock is\n"
    "still there and the takeover was never performed, so the next session will be\n"
    "told this phase is held by someone who has not been here for a while. Clear it:\n"
    "  python3 \"${CLAUDE_PLUGIN_ROOT}/scripts/governance/audit-lock.py\" acquire %s --takeover"
)


_BINDING_BROKEN = (
    "this tree is a task worktree whose binding cannot be proved, so nothing "
    "is edited in it: %s (edit: %s). Repair or remove the worktree with "
    "`manage-worktrees.py task-remove`.")
_BOUND_OUTSIDE = (
    "%s is outside task %s, the task this worktree is bound to (plan: %s): %s. "
    "Only that task's files are open here.")
_BOUND_ELSEWHERE = (
    "%s belongs to task %s, which is bound to the worktree %s. Edit it there, "
    "not in the phase tree.")


# --- the widen a writer's session takes at the edit --------------------------------
# A writer that needed a file outside its task ended its session to ask for it,
# and the resume that followed re-read the whole session's context on every
# turn. Now the refused edit asks first: a runner-started WRITER session's edit
# of a file its task does not cover runs `WIDEN_SCRIPT scope <task> --files
# +<path> --in-session --json` (found by basename, since a hook may not import
# `scripts/`). That verb is ONE atomic, locked decision over the real path: the
# policy (`_autonomy.session_widen` - a source file beside one the task
# declares, held by no other live task, never a module a hook runs or imports,
# a bounded number of times per task), the writer check, the count (kept on the
# task in the plan) and the declaration happen under the manifest's lock in
# that one process, and a path involving a symbolic link is refused there.
#
# THE ANSWER IS READ OFF THE PLAN, NOT OFF THE VERB'S WORD. After the verb
# returns - or crashes, or is killed at `WIDEN_TIMEOUT_SECONDS` - this hook
# asks the plan whether the task now declares the path, and that is the
# verdict: so whatever it answers is the plan state afterwards. The verb's
# output only supplies the reason. Not widened, the edit meets the refusal it
# met before, worded for the writer (`_WRITER_NOT_WIDENED`).
#
# NEVER ASKED for a dispatched subagent (`_config.is_subagent` - one inside a
# writer session inherits the session's marks), a reviewer, the orchestrator,
# or a writer whose task is bound to a worktree other than the tree the edit
# lands in: such a writer meets the bound task's refusal, never a widen.
WIDEN_SCRIPT = "audit-task.py"
# Under the registration's own timeout in hooks.json, so a slow widen ends
# here as not widened rather than with the hook killed mid-question.
WIDEN_TIMEOUT_SECONDS = 25
# The key a writer's closing JSON object asks for a file under - the spelling
# `_clause_coverage.SCOPE_REQUEST_KEY` holds, written out because a hook may
# not import it; `tests/test_require_plan.py` holds the two equal.
SCOPE_REQUEST_KEY = "scope"
_WRITER_NOT_WIDENED = (
    "Not widened in this session: %s.\n"
    "Do not stop, and do not edit the plan yourself. Finish the rest of the "
    "task, answer the clauses that need %s as not delivered, and name it in "
    "your closing JSON object's \"" + SCOPE_REQUEST_KEY + "\" key with the "
    "reason: the drive records the request for the owner.")


def _session_widen(data, plan_tree, manifest_rel, rel, bound_task=None):
    """`{"widened", "reason"}` for a writer session's edit of `rel`, which its
    task does not cover - or None when nothing is asked: the call is no
    writer session of a task (`_config.writer_role`,
    `_config.session_subject`), it is a dispatched subagent's, it names
    another task than the tree is bound to (`bound_task`), or - in a tree
    bound to no task - its task is bound to a worktree elsewhere (any task
    worktree of the repository, `_config.bound_worktrees(every=True)`). `plan_tree` is the tree whose plan holds the
    task."""
    if _config.writer_role(data) != "writer" or _config.is_subagent(data):
        return None
    task_id = _config.session_subject()
    if not task_id:
        return None
    if bound_task is not None and task_id != bound_task:
        return None
    if bound_task is None and any(
            w.get("taskId") == task_id
            for w in _config.bound_worktrees(plan_tree, every=True)):
        return None
    return _ask_widen(plan_tree, manifest_rel, task_id, rel)


def _declares(plan_tree, manifest_rel, task_id, rel):
    """Whether the plan at `plan_tree` has `task_id` running and covering
    `rel` - the plan state the widen's verdict is read off."""
    tmap = _config.in_progress_task_map(plan_tree, manifest_rel)
    return any(e.get("taskId") == task_id for key, rows in tmap.items()
               if _config.covering_key({key: 1}, rel) is not None
               for e in rows)


def _verb_said(raw):
    """`(said, text)`: the verb's JSON answer (a dict, else {}) and its last
    lines, for the reason."""
    text = raw.decode("utf-8", "replace").strip()
    try:
        said = json.loads(text) if text else {}
    except ValueError:
        lines = text.splitlines()
        try:
            said = json.loads(lines[-1]) if lines else {}
        except ValueError:
            said = {}
    return (said if isinstance(said, dict) else {}), text[-400:]


def _ask_widen(plan_tree, manifest_rel, task_id, rel):
    """`{"widened", "reason"}`: widened exactly when, after `WIDEN_SCRIPT`
    returned or was stopped, the plan declares `rel` for `task_id`. Never
    raises; an error of any kind - the script missing, a crash, a timeout,
    unreadable output - is in the reason, and the plan decides."""
    reason = ""
    try:
        import subprocess
        script = _config.find_script(WIDEN_SCRIPT)
        if script is None:
            reason = "%s is not installed with this plugin" % (WIDEN_SCRIPT,)
        else:
            done = subprocess.run(
                [sys.executable, script, "scope", task_id,
                 os.path.join(str(plan_tree), manifest_rel),
                 "--project-dir", str(plan_tree), "--files", "+" + rel,
                 "--in-session", "--json"],
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                timeout=WIDEN_TIMEOUT_SECONDS)
            said, text = _verb_said(done.stdout)
            inner = said.get("inSession") if isinstance(
                said.get("inSession"), dict) else {}
            reason = str(inner.get("reason") or said.get("reason") or (
                "%s exited %s: %s" % (WIDEN_SCRIPT, done.returncode,
                                      text or "no output")))
    except Exception as exc:
        reason = "the widen could not be asked (%s: %s)" % (
            type(exc).__name__, exc)
    if _declares(plan_tree, manifest_rel, task_id, rel):
        return {"widened": True, "reason": reason or "the plan declares it"}
    return {"widened": False, "reason": reason or (
        "the plan does not declare it for %s" % (task_id,))}


def _not_widened(asked, rel):
    """The writer's half of a refusal after `_session_widen` asked and was
    refused, or "" when nothing was asked."""
    if not asked:
        return ""
    return _WRITER_NOT_WIDENED % (asked["reason"].rstrip("."), rel)


def _warn_payload(msg):
    """Non-blocking advisory, delivered on the PostToolUse pass.

    Deliberately NOT a PreToolUse decision. There is no `permissionDecision:
    "allow"` path in this hook and there must not be one: emitting `allow` would
    auto-approve the tool call and skip the user's own permission prompt, so an
    advisory would silently widen what the agent may do. `additionalContext` on
    Post is the same channel remind-tdd and guard-bash-writes already use."""
    return {
        "hookSpecificOutput": {
            "hookEventName": "PostToolUse",
            "additionalContext": "[require-plan] " + msg,
        }
    }


def block(msg):
    print(json.dumps(_config.deny_payload("[require-plan] " + msg)))
    sys.exit(0)


def _record_observed(state_dir, session_id, rel, reason):
    """Append to the observe tally for this session.

    Named `plan-gate-observed-<sid>.json` so detect-plan-skip's existing GC sweeps
    it: `_GC_PREFIXES` already matches `plan-gate-`. Distinct from
    `plan-gate-<sid>.json`, which is the free-file slot."""
    try:
        path = state_dir / ("plan-gate-observed-%s.json" % session_id)
        seen = {"files": [], "notified": False}
        if path.exists():
            with open(path, "r", encoding="utf-8") as fh:
                loaded = json.load(fh) or {}
            if isinstance(loaded, dict):
                seen["files"] = loaded.get("files", []) or []
                seen["notified"] = bool(loaded.get("notified"))
        if rel not in seen["files"]:
            seen["files"].append(rel)
        _ensure_dir(state_dir)
        with open(path, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(seen, fh)
    except Exception:
        pass


def _owner_note(root, cfg, state_dir, session_id, rel,
                manifest_rel, entries):
    """The ownership advisory for a COVERED edit (v0.34 D2), or None — which is
    the answer almost always.

    `meta.areas[tag].owner` is advisory by design: this note is the only thing
    the hook does with it, it rides additionalContext on the Post pass, and it
    can never change a verdict. Silence costs nothing and is the default in
    every direction — no owner declared anywhere (the default-off: a manifest
    that never says `owner` never pays past the map already in hand), an
    explicit `owner: null` ("nobody owns this"), the author IS the owner, or
    authorMode "none" (a project that refuses attribution is not nudged with
    it). The gates run cheapest first so the one subprocess — resolving the
    author the way journal-writes and the usage ledger do, `git config` under
    usage.authorMode — is paid only when a real mismatch is still possible.

    A mismatch is said ONCE per session+area (`owner-note-<sid>.json`, a state
    file detect-plan-skip's GC prefixes sweep): the point is coordination, and
    a nudge that repeats on every edit is a nudge nobody reads. Never raises.
    """
    try:
        task_id = None
        for e in entries or []:
            tid = (e or {}).get("taskId")
            if tid:
                task_id = tid
                break
        if not task_id:
            return None
        # The phase comes from the ASSEMBLED manifest — under the sharded
        # layout the index stubs carry no `area`, and an id-prefix convention
        # ("P1.1 belongs to P1") is a naming accident, not a fact.
        manifest = _config._load_manifest_assembled(Path(root) / manifest_rel)
        if not isinstance(manifest, dict):
            return None
        phase = None
        for ph in manifest.get("phases") or []:
            if isinstance(ph, dict) and any(
                    isinstance(t, dict) and t.get("id") == task_id
                    for t in ph.get("tasks") or []):
                phase = ph
                break
        if phase is None:
            return None
        areas = _config._areas_lib()
        if areas is None or not hasattr(areas, "owner_of"):
            return None
        owner, tag = areas.owner_of(manifest, phase)
        if not owner:
            return None
        note_file = state_dir / ("owner-note-%s.json" % session_id)
        mentioned = []
        try:
            if note_file.exists():
                with open(note_file, "r", encoding="utf-8") as fh:
                    loaded = json.load(fh) or {}
                if isinstance(loaded, dict):
                    mentioned = [t for t in loaded.get("areas") or []
                                 if isinstance(t, str)]
        except Exception:
            mentioned = []
        if tag in mentioned:
            return None
        mod = _config._ledger_lib()
        if mod is None:
            return None
        mode = (_config.usage_cfg(cfg) or {}).get("authorMode") or "email"
        author = mod.resolve_author(str(root), mode)
        if not author or author == owner:
            return None
        try:
            _ensure_dir(state_dir)
            with open(note_file, "w", encoding="utf-8", newline="\n") as fh:
                json.dump({"areas": mentioned + [tag]}, fh)
        except Exception:
            pass
        return ("heads-up, not a gate: %s belongs to phase %s (area '%s'), "
                "whose owner is %s; you are recorded as %s. Fine to continue "
                "- coordination is the point, say so in the handoff."
                % (rel, phase.get("id") or "?", tag, owner, author))
    except Exception:
        return None


# The two statuses `/audit:task start` refuses outright (a done or cancelled
# task's `_locked_start` calls this "terminal work" and will not re-open it).
# Spelled here rather than imported: `_manifest_io.TERMINAL` lives under
# `scripts/manifest/`, and a hook may not import `scripts/` — the two values
# are copied, not re-derived, so a third terminal status added there would not
# silently reach here either.
_TERMINAL_DECLARING_STATUSES = ("done", "cancelled")


def _split_declared(declared):
    """(owners, covers) of `_config.declaring_tasks`' rows. An owner is a task
    whose entry names the file itself, or one that is `in_progress`; a cover is
    a task that has not started and reaches the file only through a directory
    entry. A cover decides nothing - the verdict reads the entries of running
    tasks alone - so a message must not name it as the file's owner."""
    owners = [d for d in declared
              if d.get("direct") or d.get("status") == "in_progress"]
    covers = [d for d in declared if d not in owners]
    return owners, covers


def _covers_clause(covers):
    """What a directory entry of a task that is not running is, in words:
    covered by the directory entry `lib/` of P1.5 (status "pending"), and why
    it opens nothing - that the task has not started, or, for a `done` or
    `cancelled` one, that terminal work is not re-started, which is the wording
    `_declaration_note` has for a terminal task. Mixed covers say both."""
    terminal = [d for d in covers
                if d.get("status") in _TERMINAL_DECLARING_STATUSES]
    refused = ("terminal work is not re-started: `/audit:task start %s` "
               "refuses it" % (terminal[0].get("taskId") or "?")
               if terminal else "")
    if not terminal:
        why = "until that task is started"
    elif len(terminal) == len(covers):
        why = "- " + refused
    else:
        why = "until an unstarted task is started, and never for a terminal " \
              "one (%s)" % refused
    return "covered by " + ", ".join(
        "the directory entry `%s` of %s (status \"%s\")"
        % (d.get("entry") or "?", d.get("taskId") or "?",
           d.get("status") or "?")
        for d in covers) + ", which opens nothing " + why


def _index_drift_note(manifest_rel, rel, drift):
    """`_declaration_note`'s shape for a path non-terminal tasks reach ONLY
    through `fileIndex` rows: the row is index drift, and the two repairs are
    the orchestrator's - scope the path into the task's `files`, which is what
    opens an edit, or re-derive the index so the stale row goes. A task that is
    not running needs starting after the scope, and only then is that said:
    told of a running task, "start it" is a no-op presented as the route."""
    first = drift[0].get("taskId") or "?"
    first_status = drift[0].get("status")
    named = ", ".join(
        "%s (status \"%s\")" % (d.get("taskId") or "?", d.get("status") or "?")
        for d in drift)
    scope = "/audit:task scope %s --files +%s" % (first, rel)
    then_start = ("" if first_status == "in_progress" else
                  ", then start it (`/audit:task start %s`), since a task's "
                  "`files` open only while it is \"in_progress\"" % first)
    return {
        "stated": ("%s is named for %s only by a `fileIndex` row in %s - index "
                   "drift: an edit opens through a task's `files`, never "
                   "through the index, and no task's `files` list this path."
                   % (rel, named, manifest_rel)),
        "subagent": ("report to the orchestrator that %s reaches %s only "
                     "through a stale `fileIndex` row (index drift), and why "
                     "you need it. It will either scope the file into the task "
                     "(`%s`)%s and tell you to carry on, or re-derive the "
                     "index (`/audit:task reindex`) and give the work a task "
                     "of its own - its commands, not yours"
                     % (rel, first, scope, then_start)),
        "orchestrator": ("the `fileIndex` row naming %s for %s is index drift, "
                         "not a declaration - scope the file into the task "
                         "(`%s`)%s if the work belongs there, or re-derive the "
                         "index (`/audit:task reindex`) to drop the stale row "
                         "and add a task for the work if none should own it"
                         % (rel, first, scope, then_start)),
    }


def _declaration_note(root, manifest_rel, rel, manifest_exists):
    """The refusal's second sentence and the remedy each audience gets, keyed on
    WHICH cause actually holds - no task declares the file; only an unstarted
    task's directory entry covers it (`_covers_clause` words that sentence);
    a task declares it and has not started; a task declares it and is
    terminal:
    {"stated": <sentence>|None, "subagent": <clause>, "orchestrator": <clause>}.

    The refusal used to state one cause for both. It told a subagent the file was
    "outside your task's `files`" and told the main agent to add a task for it
    "(status \"in_progress\")" — sentences that are only true when NO task
    declares the file. When one does and is merely unstarted, the first is flatly
    false and the second sends the orchestrator to write a second task declaring
    a file the plan already covers. The gate had the fact and dropped it:
    `_config.in_progress_task_map` filters every other status away before
    `decide` ever looks, so nothing downstream could tell the two apart.

    THAT FIX STILL HAD ONE BRANCH FOR "NOT IN_PROGRESS", AND IT ASSUMED
    UNSTARTED. Against a task that is `done` or `cancelled` it said the same
    thing it says about a `pending` one — the task has not been started,
    starting it is the route — which is doubly wrong for terminal work:
    `/audit:task start` refuses a terminal task by name (`_locked_start`'s own
    "terminal work is not re-started by this verb"), and the sentence forbids
    the one thing that IS the route once a phase is signing off —
    `reference/phase-signoff.md` step 1 mandates a NEW task for a finding in a
    file whose declaring task is already `done`, precisely because that task's
    `outcome` describes a run that finished and widening it would make it claim
    a commit it never staged. So the old branch named a command that refuses,
    asserted a state ("not started") that is false, and forbade the route the
    orchestrator's own procedure requires — the same fault the unstarted fix
    above already paid for, one status over.

    The state, not the verb, is the load-bearing half of both remedies:
    `in_progress` is what opens a task's `files`, "terminal" is what closes the
    door on restarting one, and the commands are named as ROUTES to those
    states rather than promises in themselves — a route may be respelled and
    the state cannot be.

    ALL THREE SUBAGENT CLAUSES NAME A COMMAND, on those same terms. The
    unstarted one always did; the undeclared one said "it will either widen the
    scope … or add a task" and left the reader to invent the request, which is
    a refusal a subagent cannot act on without a human standing over it. The
    verbs are the orchestrator's and the clause says so — a subagent quoting
    `/audit:task scope` or `/audit:task add` into its report is the point;
    running it is what the manifest refusal above exists to stop.

    `stated` is None when there is no manifest at all: "no task declares this"
    would be true of an empty file, a missing one and a plan that never mentions
    the path, and only one of those is worth a reader's line. That branch is
    reachable only through planGate:"deny"/enforce:true, whose own cause sentence
    already says the refusal holds regardless of what the plan contains.

    A ROW ONLY `fileIndex` CARRIES IS NEITHER CAUSE. The gate opens an edit
    through a task's `files` alone, so a task reaching the file only through an
    index row - `indexOnly` on its `declaring_tasks` row - opens nothing at any
    status, and read as a declaration it produced a running task called "not
    started", sent to a start that changes nothing, with the second declaration
    that IS the repair forbidden. `_index_drift_note` words that cause. A task
    whose own `files` carry the path still decides the branch when there is
    one, and a terminal task keeps its terminal wording either way."""
    declared, covers = _split_declared(
        _config.declaring_tasks(root, manifest_rel, rel)
        if manifest_exists else [])
    listed = [d for d in declared if not d.get("indexOnly")]
    drift = [d for d in declared + covers if d.get("indexOnly")
             and d.get("status") not in _TERMINAL_DECLARING_STATUSES]
    if drift and not listed:
        return _index_drift_note(manifest_rel, rel, drift)
    declared = listed or declared
    if not declared:
        return {
            "stated": (("No task in %s names %s - it is %s." % (
                            manifest_rel, rel, _covers_clause(covers))
                        if covers else
                        "No task in %s declares %s - it is in no task's "
                        "`files`, in no task's `outputs` and in no "
                        "`fileIndex` row." % (manifest_rel, rel))
                       if manifest_exists else None),
            "subagent": ("report to the orchestrator that %s is outside your "
                         "task's `files` and why you need it, naming the "
                         "command it has to run. It will either widen the scope "
                         "(`/audit:task scope <taskId> --files ...`) and tell "
                         "you to carry on, or add a task for the work "
                         "(`/audit:task add \"<title>\" --phase <phaseId>`) - "
                         "its commands, not yours" % rel),
            "orchestrator": ("add a task covering this file to %s (status "
                             "\"in_progress\")" % manifest_rel),
        }
    named = ", ".join(
        "%s (status \"%s\")" % (d.get("taskId") or "?", d.get("status") or "?")
        for d in declared)
    first = declared[0].get("taskId") or "?"
    first_status = declared[0].get("status")
    if first_status in _TERMINAL_DECLARING_STATUSES:
        return {
            "stated": ("%s IS declared by %s - but %s is %s, and terminal work "
                       "is not re-started: `/audit:task start %s` refuses it."
                       % (rel, named, first, first_status, first)),
            "subagent": ("report to the orchestrator that %s is already "
                         "declared by %s, whose status is %s - restarting it "
                         "is refused, not a route. The route is a NEW task: "
                         "`/audit:task add \"<title>\" --phase <phaseId>` "
                         "then `/audit:run <the id that add printed>`, never "
                         "`/audit:task start %s`"
                         % (rel, named, first_status, first)),
            "orchestrator": ("the task declaring it is %s, so `/audit:task "
                             "start %s` refuses it - add a NEW task for this "
                             "finding (`/audit:task add \"<title>\" --phase "
                             "<phaseId>`) and run it (`/audit:run <the id "
                             "that add printed>`); do not try to restart %s "
                             "and do not widen its scope instead - a %s task's "
                             "`outcome` describes a run that already finished"
                             % (first_status, first, first, first_status)),
        }
    return {
        "stated": ("%s IS declared by %s - a task's `files` open only while its "
                   "own status is \"in_progress\"." % (rel, named)),
        "subagent": ("report to the orchestrator that %s is already declared by "
                     "%s and that the task has not been started. What has to "
                     "change is that task's status, to \"in_progress\" - not "
                     "the `files` list - and starting the task "
                     "(`/audit:task start %s`) is the route"
                     % (rel, named, first)),
        "orchestrator": ("the task declaring it has not been started, so move "
                         "%s to status \"in_progress\" (`/audit:task start %s` "
                         "is the route). Do not add a second task for a file "
                         "the plan already declares" % (first, first)),
    }


def _warned_files(state_dir, session_id):
    """The uncovered files this session has already been told about in full.

    `plan-gate-warned-<sid>.json`, the `_owner_note` throttle's shape: a list
    under one key, read defensively, and a name that starts with `plan-gate-`
    so detect-plan-skip's GC sweeps it with the rest of the session state.
    Never raises - a throttle that could break the gate would be a gate that
    fails for saying something twice."""
    try:
        path = Path(state_dir) / ("plan-gate-warned-%s.json" % session_id)
        if not path.exists():
            return []
        with open(path, "r", encoding="utf-8") as fh:
            loaded = json.load(fh) or {}
        if not isinstance(loaded, dict):
            return []
        return [f for f in loaded.get("files") or [] if isinstance(f, str)]
    except Exception:
        return []


def _record_warned(state_dir, session_id, files):
    """Write the list `_warned_files` reads. Best-effort, like every state write
    here: a failed write means the paragraph is said again, which is the
    harmless direction."""
    try:
        _ensure_dir(Path(state_dir))
        path = Path(state_dir) / ("plan-gate-warned-%s.json" % session_id)
        with open(path, "w", encoding="utf-8", newline="\n") as fh:
            json.dump({"files": list(files)}, fh)
    except Exception:
        pass


def _uncovered_tally(count):
    """`N uncovered file(s)` - the running total of DISTINCT uncovered files
    this session has been told about.

    The total is the length of the warned slot, which the warn tier already
    holds; rendering it here is what keeps the caller from printing a plural
    noun against a count that disagrees with it, because a repeat of the very
    first file reaches this with the smallest total there is.
    """
    return "%d uncovered file%s" % (count, "" if count == 1 else "s")


def _slot_reason(files_list, owner):
    """Why an edit is out of policy once the session's free slot is spent, with
    the file that spent it named.

    This sentence used to be frozen at "second distinct file in session". The
    slot holds one file, every uncovered file after it took that same wording,
    and a long session's last uncovered file was still announced as the second
    - in the message the model was asked to relay and in the gate-events row a
    later reader consults. The slot always had the name; what was wrong was an
    ordinal nothing was counting. Read by every tier, so no tier is left
    holding the old claim.

    The wording is `REASON_SLOT_SPENT` rather than a literal here, so the
    surfaces that paint this row read it instead of retyping it.

    WHO SPENT IT IS NAMED, because the slot is per writer and a refusal that
    names a file without its spender reads as a file the reader never edited.
    A slot with no recorded owner says so (`_config.SLOT_UNRECORDED_WHO`) rather than guessing.
    """
    who, at = _config.slot_spender_words(owner)
    return REASON_SLOT_SPENT % (", ".join(files_list), who, at)


# --- which path an MCP write is decided on ------------------------------------
def _mcp_plan_target(ti, root, cfg):
    """(the path this gate decides on, why) for an MCP call — (None, reason) when
    it decides on nothing.

    THE TWO QUESTIONS THE SHELL HALF ASKS, IN ITS ORDER, because one file is
    promised one verdict however it is written. guard-secrets-read resolves a
    `sed -i` target by asking first whether it is the PLAN — the manifest, its
    lockfile, a phase shard, via `governing_lock` and never via an extension — and
    then whether it is a SOURCE file, via `source_exts`, which deliberately excludes
    `.json` so that no consumer's package.json is gated. An MCP payload names its
    paths in VALUES instead of in shell grammar; the two questions are unchanged,
    and asking them here is what keeps this from being a second gate that can drift
    from the first.

    NOTHING IS DECIDED WITHOUT A WRITE BASIS. `_config.mcp_payload` says what counts
    as one and why the test is sufficient rather than necessary; the consequence
    here is that a read naming a source file returns (None, ...) and this gate never
    sees it.

    A payload naming SEVERAL writable paths is decided on the first that is not
    already exempt, and the others reach this gate through nothing — under-coverage,
    named. The shell half no longer shares it: `_source_write_hit` reports every
    uncovered file a command writes, and the second of two is graded.

    A CANDIDATE OUTSIDE `root` IS NOT NECESSARILY OUT OF SCOPE. `_config.in_project`
    widens the old `within_root` filter to a linked worktree of this same
    repository, for the reason `decide()`'s own 1b step carries at length: an
    MCP write into a worktree of the project is the project, one linked tree
    over, and treating it as unrelated skipped it exactly the way the older
    Edit/Write path used to. The locator returned here is not yet re-rooted —
    `decide()` asks the same question again for whichever one wins and commits
    to the answer — so this is only ever a "still a candidate" filter, never a
    verdict.
    """
    payload = _config.mcp_payload(ti)
    if payload["writeBasis"] is None:
        return (None, "mcp: nothing in the payload is evidence of a write")
    manifest_rel = str(cfg.get("manifestPath")
                       or _config.DEFAULTS["manifestPath"])
    exempt = cfg.get("exemptGlobs") or _config.DEFAULTS["exemptGlobs"]
    exts = _config.source_exts(cfg)
    fallback = None
    for loc in payload["locators"]:
        rel = _rel_path(root, loc)
        if (rel == manifest_rel or rel == manifest_rel + ".lock"
                or _config.governing_lock(manifest_rel, rel)):
            return (loc, "mcp write of the plan: %s" % rel)
        low = loc.lower()
        if not any(low.endswith(e) for e in exts):
            continue
        if not _config.in_project(loc, root, cfg):
            continue
        if _matches_exempt(rel, exempt):
            fallback = fallback if fallback is not None else loc
            continue
        return (loc, "mcp write of a source file: %s" % rel)
    if fallback is not None:
        return (fallback, "mcp write of an exempt source file")
    return (None, "mcp: names no plan file and no source file in this repository")


# --- core decision ------------------------------------------------------------
def decide(data, *, cfg=None, state_dir=None, logs_dir=None,
           event=None):
    """Pure-ish decision core. Returns ("allow", reason) or ("block", message).

    `event` selects the transactional side. "PreToolUse" (default) takes the
    free-file slot - as guard-secrets-read takes it for a shell write - and
    does not consume the bypass; "PostToolUse" consumes the bypass, confirms
    the slot, and takes it only when the Pre pass did not.
    `cfg`/`state_dir`/`logs_dir` override real values (used by --selftest).
    """
    tool = data.get("tool_name", "")
    is_mcp = str(tool).startswith("mcp__")
    if not is_mcp and tool not in ("Write", "Edit", "MultiEdit", "NotebookEdit"):
        return ("allow", "unknown tool")

    if event is None:
        event = str(data.get("hook_event_name") or "PreToolUse")
    commit_state = event == "PostToolUse"

    ti = data.get("tool_input", {}) or {}
    if is_mcp:
        # The config has to be loaded before the target can be resolved: which
        # paths are the plan and which extensions are source both come out of it.
        # An edit tool keeps its cheaper order below.
        home = _config.tree_for(data, _config.PROJECT_ONLY, cfg)
        cfg = home["cfg"]
        file_path, why = _mcp_plan_target(ti, home["project"], cfg)
        if file_path is None:
            return ("allow", why)
    else:
        file_path = ti.get("file_path", "") or ti.get("notebook_path", "")
        if not file_path:
            return ("allow", "no file_path")
    tree = _config.tree_for(data, file_path, cfg)
    root, cfg = tree["project"], tree["cfg"]
    threshold = int(cfg.get("trivialLineThreshold") or 80)
    manifest_rel = cfg.get("manifestPath") or "docs/audit/audit-plan.json"
    exempt = cfg.get("exemptGlobs") or []
    sd = state_dir if state_dir is not None else _config.state_dir(root, cfg)
    ld = logs_dir if logs_dir is not None else _config.logs_dir(root, cfg)

    # 1b. OUT OF SCOPE IS NOT UNPLANNED. `rel` is os.path.relpath, so a file
    #     outside the consuming repository arrives here as
    #     `../../../private/tmp/probe.py` - an ordinary string every step below
    #     reads as repo source. Reported live: a helper script written to the
    #     system temp directory during a read-only /audit:sync status was
    #     refused for want of plan coverage no plan could ever have given it,
    #     because a manifest can only name paths in its own tree.
    #
    #     BUT "OUTSIDE `root`" IS NOT YET "OUTSIDE THE PROJECT", and treating
    #     them as one and the same was the gap this step used to have. `root`
    #     is CLAUDE_PROJECT_DIR - the checkout the SESSION started in - and an
    #     agent's own recommended way of running one task is a WORKTREE of
    #     that same checkout, which sits beside it on disk rather than under
    #     it. An edit landing there names a `file_path` this cheap check calls
    #     "outside", exactly as it would for the system temp file above,
    #     though it is not outside the project at all - it is the project, one
    #     linked working tree over, and that tree carries its own manifest
    #     (its own uncommitted edits, possibly its own branch entirely; a
    #     worktree shares no working-directory state with its sibling). Calling
    #     that "not my business" was an unjudged edit inside the very plan this
    #     gate exists to hold agents to - worse than a missed refusal, because
    #     nothing here even recorded that a decision was skipped.
    #
    #     So a miss here asks a SECOND, more expensive question before
    #     concluding anything: `_config.tree_for` (through `path_tree`) asks git whether
    #     `file_path` sits inside a linked worktree of THIS repository. Three
    #     answers, and only one of them is new:
    #       * a linked worktree of this project -> re-root onto ITS toplevel
    #         and keep going. Every step from here down reads `rel` and the
    #         manifest off the tree that actually holds the file, which is the
    #         only tree whose evidence about it can be trusted;
    #       * genuinely unrelated (a different repository, or none at all, or
    #         this project names no git repository to compare against in the
    #         first place) -> ALLOW, and say which scope, exactly as before -
    #         a silent pass here would be the same verdict with the reason
    #         thrown away;
    #       * UNPLACEABLE - no existing directory even contains `file_path`,
    #         so there is nothing to run `git -C` against and therefore no
    #         confident "not a repository" to fall back on either -> BLOCK.
    #         This is the one branch that is new in KIND, not only in wording:
    #         a guard that cannot tell whether a file is its own jurisdiction
    #         does not default to the cheaper answer, it says so.
    #
    #     Paid for only on this rarer path: the ordinary edit, inside the tree
    #     the session started in, is answered by `within_root` with no process
    #     started at all, exactly as before.
    #
    #     `tree_for` resolves `file_path` before it subtracts the worktree's
    #     toplevel, because git answers that toplevel fully resolved and a
    #     symlinked component on one side only would come back as a `../..`
    #     climb no `files` entry could match. The messages below still quote
    #     the ORIGINAL `file_path`; only `rel` is computed that way.
    if not tree["placed"]:
        return ("block", _CANNOT_PLACE % (file_path, tree["basis"]))
    if not tree["inside"]:
        return ("allow",
                "outside the repository at %s (%s): %s"
                % (root, tree["basis"], file_path))
    root, rel = tree["root"], tree["rel"]

    # 1c. A TASK WORKTREE IS BOUND TO ITS TASK. A marker the tree carries names
    #     the task and the phase tree whose plan holds it; a marker that cannot
    #     be proved (no such phase tree, task not in that plan, not in_progress
    #     there) refuses every edit in the tree - a guard fails loud, and a
    #     bound tree judged as an ordinary one is the gate switched off.
    binding = _config.task_binding(root, manifest_rel)
    if binding.get("error"):
        return ("block", _BINDING_BROKEN % (rel, binding["error"]))

    # 2a. the manifest itself, its lockfile and its phase shards ARE the plan —
    #     never gated, even when a custom manifestPath falls outside the exempt
    #     globs.
    #
    #     The shard clause is not decoration. In the sharded layout the
    #     orchestrator writes `<manifest dir>/phases/<phaseId>.json` on every
    #     bookkeeping step — task status, attempts, the commit SHA, the outcome —
    #     and exact equality with `manifestPath` does not match those. At the
    #     DEFAULT path it worked anyway, by accident: `docs/audit/**` is an exempt
    #     glob and swallows the shards. At a custom path there is no such glob, so
    #     the gate denied the orchestrator its own writes — and only AFTER phase
    #     entry set `status: in_progress`, which is what flips the gate to deny.
    #     A phase run therefore died one step into itself, on exactly the layout
    #     `/audit:migrate` produces.
    #
    #     Scoped to `<dir>/phases/*.json` rather than the manifest's directory:
    #     a manifest at the repo root (`"manifestPath": "plan.json"`) would make
    #     that directory `.` and hand every file in the repo a permanent bypass.
    #
    #     Exempt from the PLAN gate is not the same as unconditionally writable.
    #     A manifest write is checked against the concurrency lock instead — see
    #     step 2a-ii.
    # 2a-0. THE PLAN IS THE ORCHESTRATOR'S, AND THE EXEMPTION SAID OTHERWISE.
    #     The writer's brief puts the manifest with the
    #     orchestrator, and this gate exempted it from everybody — so a subagent
    #     refused a source file could, and did, widen its own scope instead:
    #     measured on a live run, four tasks out of five took that route because
    #     it was the only door left open. The contract and the guard have to agree,
    #     and the guard is the half that can be checked.
    #
    #     `_as_subagent` asks it: `_config.is_subagent`, or a runner-started
    #     writer or reviewer session (`_config.writer_role`); the probe behind
    #     each is recorded in `_config`. The orchestrator is untouched: it is
    #     neither, so every branch below runs for it exactly as before.
    if _as_subagent(data) and (
            rel == manifest_rel or rel == manifest_rel + ".lock"
            or _config.governing_lock(manifest_rel, rel)):
        return ("block", _SUBAGENT_MANIFEST % (rel, rel))

    if rel == manifest_rel or rel == manifest_rel + ".lock" or (
            _config.governing_lock(manifest_rel, rel)):
        # 2a-ii. The lock, enforced. audit-lock.py can tell a live holder from an
        #     abandoned one, but a verdict nothing consults is advice — the
        #     orchestrator takes the lock in prose, so a session that ignored an
        #     exit 3 was stopped by nothing and its writes landed on top of the
        #     winner's. This is where the exit code becomes binding.
        #
        #     Only a LIVE holder denies. An abandoned lock means nobody is writing
        #     against you, so blocking would add friction after a crash and protect
        #     nothing — it is surfaced on the Post pass instead. Everything
        #     unattributable (no lock, no sessionId in it, no git, no lock module)
        #     allows: an unattributable lock must never be able to deny.
        conflict = _config.manifest_lock_conflict(
            root, cfg, manifest_rel, rel, str(data.get("session_id", "") or ""))
        if conflict and conflict["live"]:
            return ("block", _LOCK_DENY % (
                rel, conflict["lock"], conflict["holder"], conflict["note"],
                conflict["basis"], conflict["lock"]))
        if conflict:
            return ("warn", _LOCK_WARN % (
                rel, conflict["lock"], conflict["holder"], conflict["basis"],
                conflict["lock"]))
        if rel == manifest_rel or rel == manifest_rel + ".lock":
            return ("allow", "manifest/lock path: %s" % rel)
        return ("allow", "phase shard of the manifest: %s" % rel)

    # 2b. exempt globs
    if _matches_exempt(rel, exempt):
        return ("allow", "exempt path: %s" % rel)

    session_id = str(data.get("session_id", "") or "no-session")

    # 2c. the binding decides, in both directions. In a bound tree only the
    #     bound task's files and outputs are open - the verdict does not look at
    #     any other task. In a tree that has task worktrees bound to it, a file
    #     such a task covers belongs to that worktree, so an edit here is
    #     refused naming it.
    if binding["bound"]:
        if _config.covering_key(
                _config.task_covered_files(root, manifest_rel, binding),
                rel) is not None \
                or _config.covering_output(
                    _config.task_covered_outputs(root, manifest_rel, binding),
                    rel) is not None:
            return ("allow", "covered by the bound task %s: %s"
                    % (binding["taskId"], rel))
        # The bound task's own writer may widen it here, through the plan of
        # the phase tree that holds it (see `_session_widen`).
        asked = None if commit_state else _session_widen(
            data, binding["phaseTree"], manifest_rel, rel, binding["taskId"])
        if asked and asked["widened"]:
            return ("allow", "widened in session, bound task %s: %s (%s)"
                    % (binding["taskId"], rel, asked["reason"]))
        owners, covers = _split_declared([
            d for d in _config.declaring_tasks(
                binding["phaseTree"], manifest_rel, rel)
            if d["taskId"] != binding["taskId"]])
        return ("block", _BOUND_OUTSIDE % (
            rel, binding["taskId"], binding["phaseTree"],
            (("it is declared by %s, a different task"
              % ", ".join(d["taskId"] for d in owners))
             if owners else
             "no task of this plan declares it for this one")
            + (" (%s)" % _covers_clause(covers) if covers else ""))
            + ("\n" + _not_widened(asked, rel) if asked else ""))
    away = _config.bound_worktrees(root)
    if away:
        mine = {w["taskId"]: w["worktree"] for w in away}
        owners = [e["taskId"] for k, v in _config.in_progress_task_map(
            root, manifest_rel).items() if _config.covering_key({k: 1}, rel)
            for e in v]
        owners += [o[1] for o in _config.in_progress_outputs(root, manifest_rel)
                   if _config.covering_output([o], rel)]
        held = [t for t in owners if t in mine]
        if held:
            return ("block", _BOUND_ELSEWHERE % (
                rel, held[0],
                os.path.normpath(os.path.realpath(mine[held[0]]))))

    # 3. covered by an in_progress task (exact match OR directory prefix match).
    #    A covered edit is allowed on every tier — but on the Post pass it may
    #    still carry the ownership advisory (_owner_note): when the area this
    #    task belongs to declares an `owner` who is not the recorded author, a
    #    one-per-session-per-area heads-up rides additionalContext. Advisory
    #    only: the verdict never hardens past "warn", and no gate event is
    #    written — this is coordination, not a gate verdict.
    tmap = _config.task_covered_files(root, manifest_rel, binding)
    covering = _config.covering_key(tmap, rel)
    if covering is not None:
        if commit_state:
            note = _owner_note(root, cfg, sd, session_id, rel, manifest_rel,
                               tmap.get(covering))
            if note:
                return ("warn", note)
        return ("allow", "covered by in_progress task: %s" % rel)

    # 3b. covered by an in_progress task's declared OUTPUT PATTERN. The documents
    #     a run produces cannot be enumerated in `files` before the run makes
    #     them, so every such write was reported as uncovered - which is how an
    #     operator learns to read this gate's warnings as noise, and a gate whose
    #     warnings are noise is a gate that is off. The repair is a PLACE in the
    #     plan and never an exception: the pattern is declared on the task, it is
    #     graded by the same rule the writer and the validator use, and one that
    #     would cover the whole tree is refused rather than honoured.
    #
    #     AFTER the `files` clause and never instead of it. `files` is the
    #     enumerated scope a review reads; a pattern is the looser statement, so
    #     the exact answer is asked first and this one only runs when it missed.
    outputs = _config.task_covered_outputs(root, manifest_rel, binding)
    produced = _config.covering_output(outputs, rel)
    if produced is not None:
        return ("allow", "declared output of in_progress task %s (%s): %s"
                % (produced[1] or "?", produced[0], rel))

    # 3c. a writer session's own widen, asked before the bypass and the free
    #     file: a widened file is declared, so its task commits it, where the
    #     free file would have left an undeclared change to answer later
    #     (`_session_widen`). Refused, the edit goes on below as before.
    asked = None if commit_state else _session_widen(
        data, root, manifest_rel, rel)
    if asked and asked["widened"]:
        return ("allow", "widened in session: %s (%s)" % (rel, asked["reason"]))

    # 4. single-use bypass — observed at Pre, consumed at Post. An armed slot
    #    expires unused after BYPASS_TTL_SECONDS (via `armedAtEpoch`, written by
    #    detect-plan-skip): older than that, it is treated as never armed — the
    #    Pre pass falls through to the gate, and the Post pass deletes the slot
    #    and logs the expiry. A legacy slot WITHOUT the field is honoured with
    #    no TTL (fail-open; the 7-day state GC still sweeps it).
    bypass_file = sd / ("plan-bypass-%s.json" % session_id)
    try:
        if bypass_file.exists():
            expired = False
            try:
                with open(bypass_file, "r", encoding="utf-8") as fh:
                    info = json.load(fh) or {}
                armed_at = (info.get("armedAtEpoch")
                            if isinstance(info, dict) else None)
                if (isinstance(armed_at, (int, float))
                        and not isinstance(armed_at, bool)
                        and time.time() - armed_at
                        > _config.BYPASS_TTL_SECONDS):
                    expired = True
            except Exception:
                pass       # unreadable = legacy shape: honoured without TTL
            if expired:
                if commit_state:
                    try:
                        bypass_file.unlink()
                    except Exception:
                        pass
                    _append_log(
                        ld,
                        "%s session=%s bypass expired unused (armed more than "
                        "%d minutes ago)"
                        % (_config.local_stamp(), session_id,
                           _config.BYPASS_TTL_SECONDS // 60),
                    )
                    _config.append_gate_event(ld, {
                        "event": "bypass.expired", "file": rel,
                        "reason": REASON_BYPASS_EXPIRED,
                        "sessionId": session_id})
                # fall through: an expired bypass is not armed
            elif not commit_state:
                return ("allow", "bypass armed: %s" % rel)
            else:
                try:
                    bypass_file.unlink()
                except Exception:
                    pass
                _append_log(
                    ld,
                    "%s session=%s consumed by successful edit of %s"
                    % (_config.local_stamp(), session_id, rel),
                )
                _config.append_gate_event(ld, {
                    "event": "bypass.consumed", "file": rel, "mode": "allow",
                    "reason": REASON_BYPASS_CONSUMED,
                    "sessionId": session_id})
                return ("allow", "bypass consumed: %s" % rel)
    except Exception:
        pass

    # 5. trivial-edit allowance. The slot is `_config.trivial_slot`, the same
    #    one guard-secrets-read reads and writes for a shell write: a file
    #    spent through `sed -i` is spent here too, and the other way round.
    #
    #    TAKEN AT PRE, as the shell arm takes it, and that is the exception to
    #    this hook's decide-at-Pre / commit-at-Post rule. Taken at Post, the
    #    slot was free between an Edit's Pre allow and its Post: a shell write
    #    in that window took it, and the Edit's own Post then found its file
    #    a second one - after it had landed - so every later edit of it was
    #    refused. The Post pass CONFIRMS (`_config.confirm_trivial_slot`):
    #    the file is in the slot by then, and the slot records that its edit
    #    happened. It takes the slot only when the Pre pass did not (no Pre
    #    ran, or the state directory refused the write then), and that take is
    #    confirmed as it is made. A Pre take whose edit a sibling hook or the
    #    operator then refuses has still spent the slot for every OTHER file -
    #    the stricter direction, the one the shell arm already pays.
    #
    #    A TAKE IS NOT AN EDIT, so it does not vouch for its own file. A Pre
    #    payload with no edit behind it - an executor running this hook by
    #    hand to ask whether an edit would pass - takes the slot exactly as a
    #    real edit does, and reading the take alone as "already being worked"
    #    let every later edit of that file through, at any size. So the
    #    slot's own file is waved through only when an edit is evidenced: its
    #    Post confirmed it, or git lists the file changed from HEAD
    #    (`_config.file_differs_from_head`, asked only on this path). Without
    #    either, the file is graded as if the slot were free for it and taken
    #    again - allowed when small, graded on the tier when large - and the
    #    slot still names it, so a second file is refused as before.
    #    KEYED BY THE WRITER (`_config.slot_key`): the main loop, or the one
    #    dispatched agent whose call this is.
    slot_id = _config.slot_key(data)
    files_list = _config.trivial_slot(sd, slot_id)
    retake = False

    if rel in files_list:
        if commit_state:
            _config.confirm_trivial_slot(sd, slot_id, rel)
            return ("allow", "already being worked: %s" % rel)
        if (_config.trivial_slot_confirmed(sd, slot_id, rel)
                or _config.file_differs_from_head(root, rel)):
            return ("allow", "already being worked: %s" % rel)
        files_list, retake = [], True

    magnitude = _change_magnitude(tool, ti)

    if len(files_list) == 0 and magnitude <= threshold:
        took = True if retake else _config.take_trivial_slot(
            sd, slot_id, [rel], owner=_config.slot_owner_of(data),
            confirmed=commit_state)
        if took is True:
            _config.append_gate_event(ld, {
                "event": "allow.trivial", "file": rel, "mode": "allow",
                "reason": REASON_FIRST_SMALL % magnitude,
                "sessionId": session_id})
            return ("allow",
                    "recorded first trivial code file (magnitude %d): %s"
                    % (magnitude, rel))
        if took is None:
            # The open door `take_trivial_slot` names: nothing was recorded,
            # so nothing is logged as recorded either.
            return ("allow",
                    "first trivial code file (magnitude %d), but the slot "
                    "could not be recorded: %s" % (magnitude, rel))
        # Lost the race: another write took the slot first, so this file is
        # graded against it like any second file. A winner holding this same
        # file is this file's take; at Post it is confirmed, since the edit ran.
        files_list = _config.trivial_slot(sd, slot_id)
        if rel in files_list:
            if commit_state:
                _config.confirm_trivial_slot(sd, slot_id, rel)
            return ("allow", "already being worked: %s" % rel)

    reason = (
        _slot_reason(files_list, _config.slot_owner(sd, slot_id))
        if len(files_list) > 0
        else REASON_MAGNITUDE % (magnitude, threshold)
    )
    keyword = cfg.get("bypassKeyword") or _config.DEFAULTS["bypassKeyword"]

    # 6. This edit is out of policy. HOW LOUDLY to say so depends on how much the
    #    gate actually knows — see _config.plan_gate_mode. Everything above this
    #    point is unchanged by grading: an exempt file, a covered file or a first
    #    small file is allowed on every tier.
    state = _config.manifest_state(root, manifest_rel)
    mode = _config.plan_gate_mode(cfg, state)

    if mode == "observe":
        # Record what would have been blocked, so the next prompt can say so once.
        # This is the tier where the plugin has no plan to check against, so a deny
        # would be a decision made on no evidence.
        if commit_state:
            _record_observed(sd, session_id, rel, reason)
            _config.append_gate_event(ld, {
                "event": "observe", "file": rel, "mode": "observe",
                "reason": reason, "sessionId": session_id})
        return ("observe", "would have blocked (%s): %s" % (reason, rel))

    if mode == "warn":
        # THE PARAGRAPH IS SAID ONCE PER SESSION. The tier is advisory and the
        # sentence is correct, but the whole explanation was being relayed for
        # every uncovered file: a field session met a long run of distinct
        # files and read the same three lines for each of them, and an earlier
        # report counted the pre-throttle version across an afternoon's edits.
        # WHICH TIER THIS IS AND THE TWO ROUTES FORWARD ARE PROPERTIES OF THE
        # SESSION, not of the file - only the name and the running total change
        # from one file to the next - so the first uncovered file carries the
        # paragraph and every later one carries a line. A nudge that repeats is
        # a nudge nobody reads, which is the argument `_owner_note` already
        # makes for its own throttle; this is the same rule with the same state
        # shape. What is throttled is the RELAY TEXT alone: the gate event
        # below is still appended on every edit, so the log a later reader
        # consults is complete, and the decision is untouched. Pre reads the
        # throttle and Post writes it, the same transactional split every other
        # piece of state here follows.
        #
        # AND THE RELAY DEMAND DROPS "before continuing". This verdict reaches
        # a human only through main()'s PostToolUse branch - Pre prints nothing
        # for a warn - so the edit is on disk before the sentence can be read.
        # Asking for the relay "before continuing" named a moment that had
        # already gone; the paragraph says what is actually true instead.
        #
        # WHILE THIS TIER HOLDS, IT DOES NOT FALL QUIET. One proposal was to
        # stop relaying after enough uncovered edits and say so once - silence
        # with a counter in front of it - so the repair here is VOLUME, not
        # silence. `tests/test_require_plan.py` holds that as a
        # case: a mutation letting this branch fall quiet once the session has
        # already warned turns it red.
        #
        # A PLAN THAT HOLDS PHASES NO LONGER REACHES THIS BRANCH unless warn is
        # pinned: with none running, `_config.plan_gate_step` names the
        # `nothing-running` step, which refuses at Pre below. What is left here
        # is a manifest holding no phase, where there is nothing to start.
        warned = _warned_files(sd, session_id)
        repeat = rel in warned
        tally = len(warned) if repeat else len(warned) + 1
        if commit_state:
            _config.append_gate_event(ld, {
                "event": "warn", "file": rel, "mode": "warn",
                "reason": reason, "sessionId": session_id})
            if not repeat:
                _record_warned(sd, session_id, warned + [rel])
        if state.get("unreadable"):
            # ONLY A PINNED warn REACHES HERE WITH A PLAN THAT WILL NOT READ -
            # unpinned, such a plan holds phases and is refused. "Start one"
            # is no remedy for a plan that declares and starts nothing: the
            # remedy is the repair `plan_gate_cause` names, said every time
            # because it is not the session-wide paragraph the throttle
            # above relays once.
            return (
                "warn",
                "Tell the human this verbatim: "
                "%s is not covered by an in_progress task (%s). The edit has "
                "already been made - this tier does not stop anything.\n%s\n"
                "Repair the plan file named above, then the gate can say "
                "what covers this file."
                % (rel, reason,
                   _config.plan_gate_cause(cfg, state, manifest_rel)),
            )
        if warned:
            return (
                "warn",
                "%s is not covered by an in_progress task (%s) - %s this "
                "session, said in full once already; the plan gate stays "
                "advisory."
                % (rel, reason, _uncovered_tally(tally)),
            )
        return (
            "warn",
            "Tell the human this verbatim: "
            "%s is not covered by an in_progress task (%s). The edit has "
            "already been made - this tier does not stop anything.\n"
            "The plan gate is advisory until a phase is running: start one with "
            "/audit:next or /audit:phase, or add a task covering this file to %s.\n"
            "Further uncovered files this session add one line each, naming the "
            "file and the running total - this paragraph is said once."
            % (rel, reason, manifest_rel),
        )

    if mode == "ask":
        # planGate:"ask" — every out-of-plan edit is handed to the human's own
        # permission prompt, once per edit (consistent with strictManifestState:
        # nothing is remembered, so approving one edit approves ONE edit).
        # main() prints the ask payload on Pre; on Post the edit having happened
        # IS the approval, so it stays silent — the ask.approved event is the
        # approval's only durable trace.
        _config.append_gate_event(ld, {
            "event": "ask.approved" if commit_state else "ask.shown",
            "file": rel, "mode": "ask", "reason": reason,
            "sessionId": session_id})
        return (
            "ask",
            "%s is not covered by an in_progress task (%s).\n"
            "planGate is set to \"ask\" in .claude/audit.config.json, so each "
            "edit outside the plan waits for your approval - approving covers "
            "this one edit. To stop being asked, add a task covering this file "
            "to %s, or set planGate to another tier."
            % (rel, reason, manifest_rel),
        )

    # The deny names its ACTUAL cause: "a phase is in_progress" was
    # printed even when the denial came from enforce:true in an empty repo —
    # a flatly false sentence, shipped because nothing pinned the text.
    cause = _config.plan_gate_cause(cfg, state, manifest_rel)
    if not commit_state:
        # Pre only: after a denial there is no Post pass to record anything.
        _config.append_gate_event(ld, {
            "event": "deny", "file": rel, "mode": "deny", "reason": reason,
            "sessionId": session_id})
    # WHICH of the two causes, named. This reads a SECOND, read-only map
    # (`_config.declaring_tasks`) that the verdict above never consults: the
    # decision is still `in_progress` coverage alone, so nothing here can widen
    # what the gate allows — a task the plan has not started opens no file, and
    # saying which task it is does not start it.
    if state.get("unreadable"):
        # A PLAN THAT WILL NOT READ declares nothing and starts nothing, so
        # neither "no task declares" nor "start a phase" is true of it: the
        # one remedy is the hand repair `cause` names, and only the reader
        # who owns the plan may make it.
        return (
            "block",
            "Outside the running plan (%s): %s\n%s\n%s"
            % (reason, rel, cause,
               "YOU ARE A SUBAGENT: STOP, and report to the orchestrator that "
               "the plan will not read - repairing it is the orchestrator's, "
               "and you will not be re-spawned for it."
               if _as_subagent(data) else
               "Repair the plan file named above by hand "
               "(validate-manifest.py names every key written twice; a "
               "conflict is resolved as any merge conflict), then retry."),
        )
    note = _declaration_note(root, manifest_rel, rel, state.get("exists"))
    head = "Outside the running plan (%s): %s\n%s\n" % (reason, rel, cause)
    if note["stated"]:
        head += note["stated"] + "\n"
    # THE REMEDY BRANCHES BY AUDIENCE, and it did not. The old text
    # told every reader to "add a task covering this file to <manifest>" — but a
    # subagent may not edit the manifest (the writer's brief puts it with
    # the orchestrator) and has no channel to the human, so the one line addressed
    # to it sent it into an action it is forbidden to take. Measured: one executor
    # stopped and asked the operator which of two things IT should do, and across
    # another run the same refusal produced three different resolutions — content
    # put in the wrong module, work reverted for a worse UX, and four tasks where
    # the agent edited the manifest itself because `docs/audit/**` is exempt.
    #
    # `_as_subagent` is the one place that question is asked here, and the probes
    # behind its two halves are recorded in `_config`.
    if asked:
        # A writer session whose own widen was refused: the request goes in
        # its closing JSON object, and it finishes the rest of the task.
        return ("block", head + _not_widened(asked, rel))
    if _as_subagent(data):
        return (
            "block",
            "%s"
            "YOU ARE A SUBAGENT, so this one is not yours to resolve: the "
            "manifest belongs to the orchestrator, and widening a scope from "
            "inside a task is how a plan stops describing the work.\n"
            "Do this: STOP, and %s - either way you will not be re-spawned.\n"
            # THIS USED TO PROMISE THE WIDENING FLATLY, and at sign-off
            # that promise was false. `_config.in_progress_task_map` reads only
            # `in_progress` tasks, and sign-off runs when every task is `done` -
            # so nothing is covered there, and no widening of a finished task
            # changes that: `audit-task.py`'s `_locked_scope` lets a done task's
            # `task.files` grow, but that only re-derives `fileIndex` -- it does
            # not reopen the file for editing under this gate. A live run spent
            # three fix-run subagents finding that out.
            # A refusal that names a remedy the reader cannot reach is worse than
            # one that names none: it sends them to spend the spawn twice.

            "Do NOT: edit the manifest yourself (it is exempt from this gate, "
            "which does not make it yours), put the change somewhere it does "
            "not belong to dodge the refusal, or abandon work you have already "
            "done. All three have happened, and each was worse than stopping."
            % (head, note["subagent"]),
        )
    if _config.plan_gate_step(cfg, state) == "nothing-running":
        # The remedy here is a running phase, not a task: no task the plan
        # holds opens a file until its phase runs, so the commands are the two
        # that make one run, in the order they are typed.
        return (
            "block",
            "%s"
            "Start a phase before editing further:\n"
            "  1. /audit:phase add \"<title>\" --outcome \"<what success is>\" "
            "- adds the phase and the tasks that declare these files to %s.\n"
            "  2. /audit:phase <the id add printed> - runs it; its tasks' "
            "`files` are covered while it runs.\n"
            "A phase the plan already holds starts the same way, or with "
            "/audit:next. A genuine one-off: the HUMAN types %s in their own "
            "prompt (single-use, expires unused after %d minutes).\n"
            "Exempt regardless: %s, and the first single small (magnitude <= "
            "%d) non-exempt file per session."
            % (head, manifest_rel, keyword, _config.BYPASS_TTL_SECONDS // 60,
               ", ".join(exempt), threshold),
        )
    return (
        "block",
        "%s"
        "Two ways forward, weighed:\n"
        "  1. This is part of the work at hand -> %s. Preferred: the change "
        "lands in the plan, reviewed and recorded. If a subagent is running, "
        "widen its scope and message it to continue - do not re-spawn it.\n"
        "  2. This is genuinely a one-off -> the HUMAN types %s in their own "
        "prompt to opt out for one change. Agents cannot arm it; it is "
        "single-use, logged, and expires unused after %d minutes.\n"
        "Exempt regardless: %s, and the first single small (magnitude <= %d: "
        "lines added, chars/200, or lines removed - whichever is larger) "
        "non-exempt file per session."
        % (head, note["orchestrator"], keyword,
           _config.BYPASS_TTL_SECONDS // 60, ", ".join(exempt), threshold),
    )


def main():
    try:
        data = json.load(sys.stdin)
    except Exception:
        sys.exit(0)

    event = str(data.get("hook_event_name") or "PreToolUse")
    try:
        verdict, msg = decide(data, event=event)
    except Exception:
        sys.exit(0)

    # PostToolUse cannot block — the edit already happened. It carries the two
    # non-blocking channels instead: the observe tally was written inside decide(),
    # and a warn is surfaced here as context.
    if event == "PostToolUse":
        if verdict == "warn":
            print(json.dumps(_warn_payload(msg)))
        sys.exit(0)

    if verdict == "block":
        block(msg)
    if verdict == "ask":
        # The planGate:"ask" channel, the same shape guard-edits' strict mode
        # uses: ask hands the decision to the human's own prompt, once per edit.
        print(json.dumps(_config.ask_payload("[require-plan] " + msg)))
        sys.exit(0)
    # observe and warn never gate on Pre. Printing nothing keeps the user's normal
    # permission prompt intact.
    sys.exit(0)


if __name__ == "__main__":
    main()
