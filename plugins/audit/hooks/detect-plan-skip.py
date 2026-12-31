#!/usr/bin/env python3
"""
UserPromptSubmit hook — plan-first opt-out logger + config-error surfacing.

1. Bypass arming. Watches the owner's prompt (`_config.owner_prompt`: never
   a subagent's, and never the brief of a writer or reviewer session the
   runner started) for the bypass keyword
   (default `#no-plan`, overridable via `.claude/audit.config.json` →
   bypassKeyword, case-insensitive). When present, it ARMS a single-use
   plan-first bypass for the current session (see `_arm_bypass`):
     - writes <stateDir>/plan-bypass-<session_id>.json
       ({ts, armedAtEpoch})
     - appends a line to <logsDir>/plan-bypass.log and a `bypass.armed` line
       to the gate events feed — the log line quotes the submitted prompt,
       the feed row deliberately does not (see `_arm_bypass`)
     - tells the user (systemMessage) that the bypass is live and expires
       unused after 30 minutes (_config.BYPASS_TTL_SECONDS)
   The bypass is later CONSUMED (deleted — single-use) by require-plan.py's
   PostToolUse pass, after a non-trivial edit actually happened; unused past
   the TTL it is treated as never armed and cleaned up there.

2. Config-error surfacing. When `.claude/audit.config.json` exists but is
   malformed, _config.load() falls back to defaults and sets a `_configError`
   marker. A silently broken config means the project's custom secret patterns
   / custom rules / thresholds are NOT applied — so this hook warns the user
   ONCE per session (flag file <stateDir>/config-error-notified-<session>.json).

3. State GC. Session state files (`plan-gate-*`, `tdd-reminder-*`,
   `bash-writes-*`, `config-error-notified-*`, `plan-bypass-*`,
   `journal-preimage-*`, `owner-note-*`, `running-plugin-*`) are otherwise never
   deleted; this hook opportunistically removes ones older than 7 days on every
   prompt — stale-session leftovers (and forgotten armed bypasses) expire instead
   of accumulating.

4. The standing high-risk approval. `#approve-high-risk` in the owner's own
   prompt arms it and `#revoke-high-risk` revokes it (`_config.owner_prompt`
   reads the `prompt` of a UserPromptSubmit payload and nothing else, and
   answers nothing for a subagent or a runner-started writer session). Each is
   one journal row with the prompt's words in it, written in the main
   worktree's journal whichever checkout the session is in, which is the only
   record `drive-phase.py` reads before letting a high-risk commit through
   unasked.
   `#approve-diverges` / `#revoke-diverges` arm and revoke the standing
   review-diverges grant the same way, from the same prompt only.

4b. The owner's answer to a drive stop. When the typed prompt carries one of
   an open drive stop's option words (`phase.drive.stop.options`), one
   `owner.prompt` journal row records the word and the stop's identity - never
   the prompt - and the drive's `drive.answer` row cites it, so the trail
   tells the owner's answer apart from one the session gave.

5. Stamping which plugin copy is running. `CLAUDE_PLUGIN_ROOT` is fixed when a
   session starts, so a session that began before an upgrade keeps executing the
   copy it started with — and `/audit:doctor` is a different process that cannot
   see that root, because the harness substitutes the variable into a command
   string rather than exporting it. A hook is the only thing that knows, so this
   one writes <stateDir>/running-plugin-<session_id>.json ({root, version}) on
   every prompt for the doctor to read back. A prompt is the coarsest
   event a session cannot avoid, which is why the stamp is here and not in a
   guard on the per-tool-call path.

This hook never blocks a prompt. Messages go out as JSON {"systemMessage": ...}
on stdout with exit 0.

Contract: always exit 0. Any unexpected input / exception also exits 0.

This hook carries no `--selftest` of its own any more; its cases live in
`tests/test_detect_plan_skip.py` (hyphens become underscores - a
hyphenated name is not importable). A test of a hook may import from `scripts/`
even though the hook itself may not; see `tests/_harness.py`.
"""
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _config  # noqa: E402


# --- state gc -----------------------------------------------------------------
# The names a session's state files start with are the ones the session-start
# sweep reads too, so both read one tuple: a prefix added there is aged out here
# without a second list to forget. A session that dies keeps its slots until one
# of the two removes them.
_GC_PREFIXES = _config.SESSION_STATE_PREFIXES
_GC_MAX_AGE = 7 * 86400  # seconds


def _gc_state(state_dir, now=None):
    """Delete session state files older than 7 days. Returns count removed.
    Best-effort — never raises."""
    removed = 0
    try:
        now = now if now is not None else time.time()
        for f in state_dir.glob("*.json"):
            if not f.name.startswith(_GC_PREFIXES):
                continue
            try:
                if now - f.stat().st_mtime > _GC_MAX_AGE:
                    f.unlink()
                    removed += 1
            except Exception:
                continue
    except Exception:
        pass
    return removed


# --- arming the bypass ----------------------------------------------------------
# The `reason` a `bypass.armed` row carries, with the keyword substituted in. A
# named constant rather than an inline literal for one reason: it is a PUBLISHED
# sentence, the panel paints it and a case pins it byte for byte, so the sentence
# and the pin have to be able to point at one definition. `%s` is the configured
# `bypassKeyword`, which is a value the project chose and the panel's Settings
# card already shows - unlike the prompt it appeared in.
ARMED_REASON = "single-use bypass armed by keyword %s"


def _arm_bypass(state_dir, logs_dir, session_id,
                keyword, prompt):
    """Arm the single-use plan-first bypass; returns the systemMessage line.

    Extracted from main() so the TTL contract is testable (v0.34 B4). The slot
    carries `armedAtEpoch` as EPOCH SECONDS -- require-plan compares clock to
    clock, with no %z ISO parsing to get wrong -- while `ts`, the human-readable
    stamp beside it, is `_config.local_stamp()`'s, never a second spelling -- and
    both the log line and the message say the bypass expires unused after 30
    minutes, because a fact that changes what the keyword means belongs where
    the keyword is used.

    THE PROMPT'S WORDING NEVER REACHES A SURFACE ANYTHING PAINTS. The
    keyword is typed in the same sentence as whatever the person was actually
    doing, so a snippet of the prompt is a sentence a human wrote about their
    own work - and this function used to copy one into the gate events feed,
    whose `reason` the panel's gate card paints in its WHY column and a
    committed screenshot renders. That is the last of this release's three
    writers into that feed, and the one that differs in KIND: an interpolated
    path could be respelled against a known root by `_config.redact_paths` and
    a command could become a digest, but a sentence a person typed has no root
    to resolve it against and no digest anyone could check against a candidate.
    There is nothing to redact here, only something not to write.

    WHAT THE ROW NEEDS IS THE FACT AND THE KEYWORD, which is what it now
    carries: `bypass.armed`, the session, and the configured word that armed
    it. That answers everything the card asks - who opted out, and by which
    keyword - and it is the shape require-plan already writes one row later
    ("single-use bypass consumed").

    THE SLOT'S `reason` IS GONE RATHER THAN REWRITTEN, because nothing ever
    read it: require-plan and `_panel_runstate` both open the slot for
    `armedAtEpoch` alone. A field no reader wants, holding the one string that
    must not be published, is 1.3.0's `actor.host` one directory over.

    AND THE WORDING STAYS IN `plan-bypass.log`, WHICH IS NOT A LOOPHOLE. That
    file is the only sink here nothing renders: the panel reads the events feed
    beside it and never this log, no command prints it, and `ensure_local_dir`
    drops a `*` .gitignore in the directory it lives in. Dropping the phrasing
    from every sink would leave an operator with no way to see what they had
    actually asked for when they armed an opt-out, and the systemMessage below
    does not carry it either - it names the keyword, not the sentence. The
    distinction that decides this is not which directory a file sits in but
    whether anything paints it."""
    ts = _config.local_stamp()
    snippet = " ".join(prompt.split())[:120]
    minutes = _config.BYPASS_TTL_SECONDS // 60
    _config.ensure_local_dir(state_dir)
    _config.ensure_local_dir(logs_dir)
    with open(state_dir / ("plan-bypass-%s.json" % session_id), "w",
              encoding="utf-8", newline="\n") as fh:
        json.dump({"ts": ts, "armedAtEpoch": int(time.time())}, fh)
    with open(logs_dir / "plan-bypass.log", "a", encoding="utf-8",
              newline="\n") as fh:
        fh.write("%s session=%s bypass armed (single-use, expires unused "
                 "after %d minutes): %s\n" % (ts, session_id, minutes, snippet))
    _config.append_gate_event(logs_dir, {
        "event": "bypass.armed", "reason": ARMED_REASON % keyword,
        "sessionId": session_id})
    return ("[audit] Plan-first bypass ARMED (%s): the next non-trivial edit "
            "in this session proceeds without a manifest task (single-use, "
            "logged, expires in %d minutes if unused)." % (keyword, minutes))


# --- the standing high-risk approval -------------------------------------------
def _record_standing(root, data, session_id, act, grant="high-risk"):
    """Journal the owner's arming or revoking prompt; returns the systemMessage.

    The words go into the row as typed - the journal is where an approval has
    to be answerable for, and an approval with no words behind it is one
    nobody can hold to what was said. The row is the whole record: when it
    does not land, nothing is armed or revoked, and the message says so rather
    than reporting a state the reader will not find.

    The row goes into the main worktree's journal (`_config.standing_home`),
    under the main worktree's own config, whichever checkout the session is
    in: every reading reads that journal, so an arming or a revocation typed
    in one phase checkout reaches a drive in another and the main checkout's
    reading alike. When the main worktree cannot be named, nothing is
    written. The append is claimed for this session in the tree it landed in,
    the way the journal-writes hook claims its own, so the next shell command
    is not told the plugin's write was a hand edit."""
    armed = act == "arm"
    lib = _config.journal_lib()
    home, why = _config.standing_home(str(root))
    if home is None:
        path, why = False, "the main worktree could not be named: %s" % (why,)
    elif lib is None:
        path, why = False, "the journal module could not be loaded"
    else:
        home_cfg = _config.load(home)
        entry = _config.standing_entry(act, _config.owner_prompt(data),
                                       session_id, _config.agent_of(data), grant)
        path, why = lib.append_why(home, entry, config=home_cfg)
        if path:
            lib.record_plugin_write(home, home_cfg, session_id, path)
    if grant == "diverges":
        return _diverges_message(armed, path, why)
    if not path:
        return ("[audit] Standing high-risk approval NOT %s: the journal row "
                "could not be written (%s), and the journal is the only record "
                "the drive reads. %s"
                % ("armed" if armed else "revoked", why,
                   "High-risk tasks still ask before their commit." if armed else
                   "If one was armed it still is - fix the journal and type %s "
                   "again." % (_config.STANDING_REVOKE_KEYWORD,)))
    if armed:
        return ("[audit] Standing high-risk approval ARMED (%s): a high-risk "
                "task's commit proceeds without asking until you revoke it, and "
                "each one writes a %s journal row naming the task and its scope "
                "digest. Type %s to revoke; a per-phase confirmation keeps "
                "working beside it."
                % (_config.STANDING_ARM_KEYWORD, _config.STANDING_USED,
                   _config.STANDING_REVOKE_KEYWORD))
    return ("[audit] Standing high-risk approval REVOKED (%s): a high-risk task "
            "asks before its commit again." % (_config.STANDING_REVOKE_KEYWORD,))


def _diverges_message(armed, path, why):
    """The systemMessage for the review-diverges grant's prompt row."""
    if not path:
        return ("[audit] Standing review-diverges grant NOT %s: the journal row "
                "could not be written (%s), and the journal is the only record "
                "the drive reads. %s"
                % ("armed" if armed else "revoked", why,
                   "A diverges review answer still asks." if armed else
                   "If one was armed it still is - fix the journal and type %s "
                   "again." % (_config.DIVERGES_REVOKE_KEYWORD,)))
    if armed:
        return ("[audit] Standing review-diverges grant ARMED (%s): a task "
                "review whose intent answer is diverges is answered continue "
                "with these words, its findings left open for sign-off triage, "
                "and each answer writes a %s journal row. Type %s to revoke."
                % (_config.DIVERGES_ARM_KEYWORD, _config.DIVERGES_USED,
                   _config.DIVERGES_REVOKE_KEYWORD))
    return ("[audit] Standing review-diverges grant REVOKED (%s): a diverges "
            "review answer asks again." % (_config.DIVERGES_REVOKE_KEYWORD,))


# --- the owner's answer to a drive stop ---------------------------------------
def _record_owner_answers(root, cfg, data, session_id, prompt):
    """Journal one `owner.prompt` row per open drive stop's option word the
    typed `prompt` carries (`_config.typed_stop_words`); returns the messages
    to show. Silent when no stop is open or no word was typed - the plain
    prompt is the common case, and the journal is read only past it. A row
    that does not land, or names no stop, is said: the drive's answer will
    then read as the session's rather than the owner's. The prompt text is
    never written."""
    manifest_rel = cfg.get("manifestPath") or _config.DEFAULTS["manifestPath"]
    plan, _problem = _config._read_manifest_assembled(
        os.path.join(str(root), manifest_rel))
    typed = _config.typed_stop_words(prompt, plan)
    if not typed:
        return []
    lib = _config.journal_lib()
    if lib is None:
        return ["[audit] Your answer %s was NOT recorded as yours: the journal "
                "module could not be loaded, so the drive's answer will read as "
                "the session's." % (", ".join(w for _p, _s, w in typed),)]
    entries = _config.owner_answer_entries(typed, lib.read_all(str(root)),
                                           session_id, _config.agent_of(data))
    said = []
    for entry in entries:
        details = entry["details"]
        path, why = lib.append_why(str(root), entry, config=cfg)
        if path:
            lib.record_plugin_write(str(root), cfg, session_id, path)
        if not path or not details["parent"]:
            said.append("[audit] Your answer %s to the %s stop of %s will NOT "
                        "read as yours: %s, so the drive's answer will read as "
                        "the session's." % (
                            details["word"], details["decision"],
                            details["phaseId"],
                            "the journal row could not be written (%s)" % (why,)
                            if not path else "the journal holds no drive.stop "
                            "row for that stop to tie it to"))
    return said


# --- detection ----------------------------------------------------------------
def _observed_message(state_dir, session_id, cfg=None):
    """One line naming what the plan gate would have blocked, then never again.

    The tally is written by require-plan.py's observe tier. It is reported once and
    marked notified rather than deleted, so the count keeps accumulating while the
    message does not repeat — a warning that reappears on every turn is a warning
    nobody reads, which is the same reasoning meter-usage applies to its per-task
    advisory. Returns [] on anything unexpected; this is an advisory path.

    WHY observe is in force decides what the line claims (v0.34 B1): with
    planGate: "observe" pinned, "this repo has no audit manifest" may be flatly
    false — the honest sentence names the knob and how to unpin it."""
    try:
        path = state_dir / ("plan-gate-observed-%s.json" % session_id)
        if not path.exists():
            return []
        with open(path, "r", encoding="utf-8") as fh:
            tally = json.load(fh) or {}
        if not isinstance(tally, dict) or tally.get("notified"):
            return []
        files = [f for f in (tally.get("files") or []) if f]
        if not files:
            return []
        tally["notified"] = True
        try:
            with open(path, "w", encoding="utf-8", newline="\n") as fh:
                json.dump(tally, fh)
        except Exception:
            pass
        shown = ", ".join(files[:3])
        more = "" if len(files) <= 3 else " (+%d more)" % (len(files) - 3)
        if _config.plan_gate_knob(cfg) == "observe":
            why = ("It is observing because planGate is set to \"observe\" in "
                   ".claude/audit.config.json - remove the key (or set it to "
                   "\"deny\") to enforce.")
        else:
            why = ("It is observing, not enforcing, because this repo has no "
                   "audit manifest - run /audit:init to turn enforcement on, or "
                   "set \"planGate\": \"deny\" in .claude/audit.config.json to "
                   "enforce without one.")
        return ["[audit] The plan gate would have held %d edit(s) this session: "
                "%s%s. %s" % (len(files), shown, more, why)]
    except Exception:
        return []


# --- cli ----------------------------------------------------------------------
def main():
    try:
        data = json.load(sys.stdin)
    except Exception:
        sys.exit(0)

    messages = []
    try:
        root = _config.repo_root(data)
        cfg = _config.load(root)
        session_id = str(data.get("session_id", "") or "no-session")
        state_dir = _config.state_dir(root, cfg)

        # --- 0. opportunistic GC of stale session state -----------------------
        _gc_state(state_dir)

        # --- 0b. which plugin copy is executing these hooks --------------------
        # `CLAUDE_PLUGIN_ROOT` is fixed when a session starts, so a session that
        # began before an upgrade keeps running the copy it started with - and
        # `/audit:doctor`, a different process, has no way to see that root
        # (the harness substitutes the variable into a command string, it does
        # not export it). This is the only process that knows, so this is where
        # the fact is written down. Deliberately here and not in a guard: a
        # prompt is the coarsest event a session cannot avoid, and the guards
        # are on the per-tool-call path. Best-effort by contract - a stamp that
        # cannot be written costs a diagnostic, never a prompt.
        _config.stamp_running_plugin(state_dir, session_id)

        # --- 1. surface a malformed config, once per session -----------------
        err = cfg.get("_configError")
        if err:
            flag = state_dir / ("config-error-notified-%s.json" % session_id)
            if not flag.exists():
                try:
                    _config.ensure_local_dir(state_dir)
                    flag.write_text(json.dumps({"error": str(err)}),
                                    encoding="utf-8")
                except Exception:
                    pass
                messages.append(
                    "[audit] .claude/audit.config.json is malformed (%s). "
                    "Safe defaults are active — the project's custom secret "
                    "patterns, custom rules and thresholds are NOT applied. "
                    "Fix the file to restore them." % err)

        # --- 2. arm the single-use bypass when the keyword is present --------
        keyword = (cfg.get("bypassKeyword")
                   or _config.DEFAULTS["bypassKeyword"]).lower()
        prompt = _config.owner_prompt(data)
        if keyword in prompt.lower():
            messages.append(_arm_bypass(state_dir, _config.logs_dir(root, cfg),
                                        session_id, keyword, prompt))

        # --- 2b. the standing high-risk approval, armed or revoked ----------
        # Read through `_config.owner_prompt` too, as the bypass keyword above
        # is: the one reader of what the owner typed.
        for grant in ("high-risk", "diverges"):
            act = _config.standing_prompt_act(data, grant)
            if act:
                messages.append(_record_standing(root, data, session_id, act,
                                                 grant))

        # --- 2c. the owner's typed answer to an open drive stop -------------
        # Read through `_config.owner_prompt` as well: only a word the owner
        # typed is recorded as the owner's.
        if prompt.strip():
            messages.extend(_record_owner_answers(root, cfg, data, session_id,
                                                  prompt))

        # --- 3. report what the plan gate observed, once per session ----------
        # In a repo with no manifest the gate records rather than denies. Saying so
        # once is what makes that tier useful: it demonstrates the guard working on
        # the user's own edits instead of asserting authority over them. Silence
        # here would make observe indistinguishable from the plugin being off.
        messages.extend(_observed_message(state_dir, session_id, cfg=cfg))
    except Exception:
        sys.exit(0)

    if messages:
        try:
            print(json.dumps({"systemMessage": "\n".join(messages)}))
        except Exception:
            pass
    sys.exit(0)


if __name__ == "__main__":
    main()
