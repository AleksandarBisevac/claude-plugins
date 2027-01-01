#!/usr/bin/env python3
"""
One question, one answer - never the whole plan for the sake of one row of it.

An agent asking "why was this task cancelled", "what did this bug conclude" or
"which task last touched this file" today has one way to find out: render the
whole manifest, or the whole journal, and read past everything else in it to find
the one row that answers the question. That cost grows with the project, not with
the question. This is the answer to each of those, read where the plugin
already keeps it and handed back with the pointer that lets a reader check it:

    audit-lookup.py <manifest> cancel <taskOrPhaseId> [--json]
    audit-lookup.py <manifest> bug <bugId> [--json]
    audit-lookup.py <manifest> file <path> [--json]
    audit-lookup.py <manifest> brief <taskId> [--json]
    audit-lookup.py <manifest> run <runId> [--json]
    audit-lookup.py <manifest> run latest (--phase <id> | --task <id>) [--json]
    audit-lookup.py <manifest> dependants <taskId>

`dependants` is the one search here, and it is git's, not the manifest's: every
tracked file that reads each file the task declares (`_impact`), unbounded. A
brief carries the same list bounded, and its cut line names this command.

THE FILE QUESTION IS A LOOKUP, NOT A SEARCH. `fileIndex` already records which
tasks declared a path, in the order they were added - `manifest-conventions.md`'s
own rule ("never remove other tasks' ids") makes the LAST entry the most recently
declared task for that path, structurally, not by inference. So this reads the
key `path` names, exactly, and nothing else: a path the index does not carry gets
told so. IT NEVER RETURNS THE NEAREST THING - there is no fuzzy or prefix match
here, because a lookup that guessed at a similar path would be answering a
question nobody asked.

`brief` IS `file` FOLDED OVER ONE TASK'S OWN DECLARED FILES, so a spawn prompt
can carry the answer instead of the question. An executor is already handed
`task.files`; what it lacked was the one fact it would otherwise grep the
manifest or the journal for - who else last declared each of those same paths -
and answering that per path at spawn time is what turns "explore the tree" from
an agent's default first move into a deliberate step it has to justify, because
the plan already told it what grepping would have found.

`brief` ALSO CARRIES `executor.runsGate`, RESOLVED, because that word goes into
the same spawn prompt and was the one other fact the orchestrator had to look up
for it by hand. The reading is `hooks/_config.executor_gate_policy`'s, reached
through `_loader` because a script may not import `hooks/`, and it is printed
with its basis: the key and the file that set it, or that it is the default
because the file or the key is absent. A value outside the vocabulary, or a
config file that does not parse, is a REFUSAL - exit `E_CONFIG`, the problem
named on stderr, nothing on stdout - never the default, because printing the
default there would make a typo read as a decision.

A MATCH THAT FINDS NOTHING SAYS SO. `cancel` on an id this manifest does not have
at all, `bug` on an id not in `bugs[]`, `file` on a path `fileIndex` never
recorded, `brief` on a task id this manifest does not have (or that names a
phase, since `files` is a task field), `run` on a `runId` (or a `latest`
subject) the evidence ledger never recorded: all five exit non-zero with the
plain sentence that nothing was found, never a nearest guess dressed as an
answer. An id that DOES exist but was never cancelled is a different,
legitimate answer - not a miss - and says so too; so is a task `brief` finds
that simply declares no files yet.

`run` IS THE ONE QUESTION THAT READS THE EVIDENCE LEDGER RATHER THAN THE
MANIFEST OR THE JOURNAL. A gate that runs under `run_in_background` (longer
than the Bash tool's foreground bound) writes its verdict there long before its
own terminal is read again, so the orchestrator reads the row back instead of a
truncated terminal: `runId`, `ts`, `scope`/`subject`, `status`, `failed`, per
step `name`/`exit`/`durationMs`/`outcome`, and the failing lines and
`failingSuites` with their bases EXACTLY as `_evio.row_for` already bounded and
redacted them - never re-derived or re-cut here. `latest` in place of a runId,
with `--phase <id>` or `--task <id>`, answers the newest recorded row for that
subject (`_evio.latest_by_subject`) instead of one that must already be known.
AN UNREADABLE LEDGER FILE IS SAID, NEVER READ AS "no such run": a miss folds in
how many ledger files could not be read, because the run in question may be
sitting in one of those rather than one that never happened.

`brief --role writer|reviewer|phase` WRITES THE WHOLE SPAWN BRIEF TO A FILE,
and the agent is handed its path. The main loop used to compose each brief by
hand from `reference/execute-task.md`, and the brief then sat in its context for
the rest of the run; computed here it is the same every time, carries what a
retry owes (`attempts > 1`), and never passes through the main loop at all:
    audit-lookup.py <manifest> brief <taskId>  --role writer|reviewer
    audit-lookup.py <manifest> brief <phaseId> --role phase
`--role writer` is not a brief: it writes the prompt the writer's top-level
session is started on - `compose_writer_prompt`'s driven composition: the
task's own text with no path, rules, skills or submit in it, listing to run
bare only the commands for the suites the writer itself runs and the suites
its declared files can break, and saying that the drive measures the gate
after the session. The plain composition, which lists the gate's commands in
the layout the baseline measured, is the measurement's plain arm, never a
prompt the drive hands a writer.
The reviewer's brief carries the writer's claim AS RECORDED, so it is REFUSED
(exit `E_REFUSED`, nothing written) until that claim is recorded for the task's
current start; the phase reviewer's brief is refused while any task of the phase
has no commit yet, because the binding it asks for would have no diff.

READ-ONLY OVER THE RECORD. This never writes the manifest, the ledger or the
journal; the one file it writes is a brief, under `stateDir`.

This module carries no `--selftest` of its own; its cases live in
`tests/test_audit_lookup.py` - see `tests/_harness.py`.
"""
import argparse
import json
import os
import pathlib
import posixpath
import re
import shlex
import subprocess
import sys
import time

# The path bootstrap: byte-identical in every `.py` under `scripts/`, counted by
# `_output.path_preamble_violations()`. It walks UP to the directory holding
# `_output.py` instead of counting `dirname()` calls, so it does not encode how deep
# this file sits and keeps working if the file is moved into a subdirectory.
# `install_path()` then adds that directory AND every subdirectory of it holding a
# `.py`: the folders are LABELS, NOT NAMESPACES, and every sibling below is still
# reached by a bare basename.
_anchor_dir = os.path.dirname(os.path.abspath(__file__))
while not os.path.isfile(os.path.join(_anchor_dir, "_output.py")):
    _anchor_up = os.path.dirname(_anchor_dir)
    if _anchor_up == _anchor_dir:
        raise ImportError("audit plugin: walked to the filesystem root from %s "
                          "without finding _output.py - the scripts/ anchor is "
                          "gone and no sibling can be imported" % (__file__,))
    _anchor_dir = _anchor_up
if _anchor_dir not in sys.path:
    sys.path.insert(0, _anchor_dir)

import _output  # noqa: E402  (the anchor: install_path, py_files, safe_stdio)

_output.install_path()

import _claude_home  # noqa: E402  (a usage error names this copy and a newer installed one)
import _manifest_io as _mio  # noqa: E402  (the loader, the id indexes)
import _manifest_phases as _phases  # noqa: E402  (is_suite_path: a declared `.py` that is no suite)
import _manifest_vocab as _vocab  # noqa: E402  (`_strip_line_suffix`, the one
#                                             reading of a `files` entry's range suffix)
import _journal_io  # noqa: E402  (the trail this cross-checks against)
import _evidence_io as _evio  # noqa: E402  (project/config resolution)
import _excerpt  # noqa: E402  (a red step's output is quoted both ends, never head-cut)
import _loader  # noqa: E402  (the one way scripts/ loads hooks/_config as a library)
import _clause_coverage as _cc  # noqa: E402  (task_clauses: the one numbering of a task's clauses)
import _areas  # noqa: E402  (resolve_skills: the plan default, then the areas', then the task's; resolve_review_skill: the phase reviewer's)
import _filed_returns as _fr  # noqa: E402  (where `submit` filed a return, and
#                                            which tasks a phase review owes)
import _config_rules  # noqa: E402  (review_per_task_mode: the config's reading now)
import _gate_feed  # noqa: E402  (review_asks: what the plan asks a reviewer to refuse)
import _impact  # noqa: E402  (who among the tracked files reads a task's files)
import _reuse  # noqa: E402  (text_names: the backticked names a task's text spells)
import _scoped_commit  # noqa: E402  (head_sha: the one reader of HEAD)
import _worktrees  # noqa: E402  (task_trees: which tree a task works in, by its marker)
import _suite_command as _suites  # noqa: E402  (which command runs a task's suites)
import _affected_tests as _affected  # noqa: E402  (select: the suites a task's declared files can break)
import _task_outputs as _touts  # noqa: E402  (FRAGMENT_DIR, FRAGMENT_KINDS: a task's own changelog fragment)

E_OK = 0
E_NOMATCH = 1
E_USAGE = 2
E_CONFIG = 3
# A brief whose inputs are not on the record yet: the reviewer's before the
# executor's return is filed, the phase's before every task has a commit.
E_REFUSED = 4
# A search that could not run (a git call failing), so its answer is a reason
# rather than a list: never exit 0 over an unlisted search.
E_SEARCH = 5


# --- shared resolution ----------------------------------------------------------
def _find_node(manifest, node_id):
    """`(kind, node)` for a phase or task id, or `(None, None)`.

    Phases first and in full, because a phase can be cancelled before it has a
    single task - the same reason `audit-task.py`'s own `_find_target` sweeps
    phases before tasks."""
    for ph in (manifest.get("phases") or []):
        if isinstance(ph, dict) and ph.get("id") == node_id:
            return "phase", ph
    task = _mio.tasks_by_id(manifest).get(node_id)
    if task is not None:
        return "task", task
    return None, None


def _latest_cancel_row(rows, kind, node_id):
    """The newest `<kind>.cancel` journal row naming `node_id`, or None.

    `rows` is `_journal_io.read_all`'s output - oldest first - so the last
    match is the newest one, exactly as `fileIndex`'s own append-only order
    makes its last entry the most recent declaration. Matched on `details`,
    never on `target`: a task's cancel row's `target` is the SHARD PATH the
    write landed in, which several tasks in one phase share, while
    `details.taskId`/`details.phaseId` is the identity this question is about."""
    action = "%s.cancel" % (kind,)
    field = "taskId" if kind == "task" else "phaseId"
    hits = [r for r in (rows or [])
            if r.get("action") == action
            and (r.get("details") or {}).get(field) == node_id]
    return hits[-1] if hits else None


# --- the three questions ----------------------------------------------------------
def cancel_lookup(manifest, journal_rows, node_id):
    """`(found, payload_or_message)` for "why was `node_id` cancelled".

    An id this manifest does not have at all is the one case that returns
    `found=False` - a lookup that matches nothing says so and stops there,
    never reading a sibling id as the answer. An id that exists but was never
    cancelled is a legitimate answer of its own (`cancelled: False`), not a
    miss: the question was answerable, and the answer is that it does not
    apply."""
    kind, node = _find_node(manifest, node_id)
    if node is None:
        return False, "no task or phase %r in this manifest" % (node_id,)
    status = node.get("status")
    if status != "cancelled":
        # A phase's status is DERIVED, and the answer is the derivation's; the
        # stored value rides beside it only where the two differ.
        payload = {"id": node_id, "kind": kind, "cancelled": False,
                   "status": status,
                   "pointer": "%s.status in the manifest" % (node_id,)}
        if kind == "phase":
            derived = _mio.effective_phase_status(node)
            if derived != status:
                payload.update(status=derived, stored=status,
                               basis=_mio.phase_basis(node))
        return True, payload
    if kind == "task":
        reason_text = (node.get("outcome") or {}).get("descriptive") or ""
        field = "outcome.descriptive"
    else:
        reason_text = node.get("summary") or ""
        field = "summary"
    payload = {"id": node_id, "kind": kind, "cancelled": True,
              "reasonText": reason_text,
              "pointer": "%s.%s in the manifest" % (node_id, field)}
    row = _latest_cancel_row(journal_rows, kind, node_id)
    if row is not None:
        payload["journal"] = {"file": row.get("_file"), "ts": row.get("ts"),
                              "reason": (row.get("details") or {}).get("reason"),
                              "pointer": "action %s.cancel in %s"
                                        % (kind, row.get("_file"))}
    return True, payload


def bug_lookup(manifest, bug_id):
    """`(found, payload_or_message)` for "what did bug `bug_id` conclude".

    The manifest's own bug fields ARE the conclusion: there is no separate
    `resolution`/`conclusion` key in this schema, only `status` and the
    operator's own `notes`, carried verbatim by `/audit:bug close` - so that
    is what this reports, with the exact array index as the pointer rather
    than a synthesised one.

    `status` and `fixedIn` are the DERIVED values (`_mio.derived_disagreements`), which a
    linked fix task that is done moves to `fixed` and its commit; where the stored
    ones differ, `stored` carries them and `basis` says why."""
    bugs = manifest.get("bugs") or []
    for i, bug in enumerate(bugs):
        if isinstance(bug, dict) and bug.get("id") == bug_id:
            payload = {"id": bug_id, "status": bug.get("status"),
                       "notes": bug.get("notes"),
                       "fixedIn": bug.get("fixedIn"),
                       "taskId": bug.get("taskId"),
                       "pointer": "bugs[%d] in the manifest" % (i,)}
            drift = [r for r in _mio.derived_disagreements(manifest)
                     if r["kind"] == "bug" and r["id"] == bug_id]
            if drift:
                payload["stored"] = {"status": bug.get("status"),
                                     "fixedIn": bug.get("fixedIn")}
                payload["basis"] = drift[0]["basis"]
                for row in drift:
                    payload[row["field"]] = row["derived"]
            return True, payload
    return False, "no bug %r in this manifest" % (bug_id,)


def _drift_line(payload):
    """`stored X, derived Y (basis)` -- or None where stored and derived agree."""
    stored = payload.get("stored")
    if stored is None:
        return None
    if isinstance(stored, dict):
        pairs = [(field, stored.get(field), payload.get(field))
                 for field in ("status", "fixedIn")
                 if stored.get(field) != payload.get(field)]
    else:
        pairs = [("status", stored, payload.get("status"))]
    return "%s (%s)" % ("; ".join("%sstored %s, derived %s"
                                  % ("" if field == "status" else field + " ",
                                     was, now)
                                  for field, was, now in pairs),
                        payload.get("basis"))


def file_lookup(manifest, path):
    """`(found, payload_or_message)` for "which task last touched `path`".

    EXACT PATH MATCH ONLY. `fileIndex` is a lookup because the plugin already
    maintains it as one, keyed by the PATH a `files` entry names - a
    `:line-range` suffix stripped, the way the plan gate, the validator and the
    writers all read it - so `path` is compared on that same stripped form and
    kept as typed in the answer. A row an older writer keyed by the raw entry
    joins the same path. A path this manifest never declared returns
    `found=False`; there is no nearest-match fallback, because a lookup that
    guessed at a similar path would be a search wearing a lookup's name."""
    fidx = manifest.get("fileIndex")
    key = _vocab._strip_line_suffix(path)
    declaring = []
    if isinstance(fidx, dict):
        rows = [fidx.get(key)] + [ids for k, ids in sorted(fidx.items())
                                  if k != key and _vocab._strip_line_suffix(k) == key]
        for ids in rows:
            for tid in (ids if isinstance(ids, list) else []):
                if tid not in declaring:
                    declaring.append(tid)
    if not declaring:
        return False, "no task declares %r in fileIndex" % (path,)
    last = declaring[-1]
    task = _mio.tasks_by_id(manifest).get(last)
    return True, {"path": path, "declaringTasks": list(declaring), "last": last,
                  "lastStatus": task.get("status") if task else None,
                  "pointer": "fileIndex[%r][-1] of %d entries in the manifest"
                            % (key, len(declaring))}


def brief_lookup(manifest, task_id):
    """`(found, payload_or_message)` for "what does `task_id`'s own spawn brief
    owe about the files it declares" - `file_lookup` folded over every path
    in `task.files`, ONE CALL rather than one per path.

    An executor is already handed `task.files` in its spawn prompt
    (`reference/execute-task.md` step 3); what it is NOT handed is the one
    question it would otherwise grep the manifest or the journal to answer -
    which task last declared each of those same paths. `file_lookup` already
    answers that per path; this is the fold that makes it a single lookup at
    spawn time instead of `len(task.files)` of them, so exploring the tree
    for a fact the plan already carries becomes a deliberate, justified step
    rather than an agent's default first move.

    TASK ONLY, unlike `cancel_lookup` above: `files` is a task field, so a
    phase id here is a miss rather than an answer with an empty list -
    `cancel_lookup` reads a phase for a different reason and `brief_lookup`
    does not inherit it. A task with no declared files is a legitimate answer
    (`files: []`), never a miss: the question was answerable and the plan
    simply names nothing for this task yet."""
    kind, node = _find_node(manifest, task_id)
    if node is None or kind != "task":
        return False, "no task %r in this manifest" % (task_id,)
    entries = []
    for path in (node.get("files") or []):
        found, payload = file_lookup(manifest, path)
        entries.append({
            "path": path,
            "declaringTasks": payload["declaringTasks"] if found else [],
            "last": payload["last"] if found else None,
            "lastStatus": payload["lastStatus"] if found else None,
        })
    return True, {"id": task_id, "files": entries,
                  "pointer": "%s.files against fileIndex in the manifest"
                            % (task_id,)}


# --- executor.runsGate ------------------------------------------------------
def hooks_config():
    """`hooks/_config`, through `_loader` - the module that owns
    `executor_gate_policy`, `RUNS_GATE_MODES` and `CONFIG_REL`."""
    return _loader.load_hooks_config(modname="audit__config")


def runs_gate_reading(project, hc=None):
    """`(ok, payload_or_message)` for "which reading of `executor.runsGate`
    does the executor get".

    The WORD is `executor_gate_policy`'s and nobody else's; this adds only the
    basis, which that function cannot give because it reads a merged config
    where an absent key and a key set to the default look the same. So the
    project's own file is read as written, and the policy is asked about that
    dict - for which absent and default are still one answer, by its contract.

    A refusal (`ok=False`) is a value outside the vocabulary or a file that
    does not parse as a JSON object: the reading cannot be known, and the
    message names why instead of standing in a default for it."""
    hc = hc if hc is not None else hooks_config()
    rel = hc.CONFIG_REL
    try:
        with open(os.path.join(project, rel), "r", encoding="utf-8") as fh:
            raw = json.load(fh)
    except (FileNotFoundError, NotADirectoryError):
        return True, {"reading": hc.executor_gate_policy({}), "default": True,
                      "basis": "the default - no %s" % (rel,)}
    except Exception as exc:
        return False, ("%s cannot be read (%s: %s) - no executor.runsGate "
                       "reading is printed, because the default would be a "
                       "guess at what the file says"
                       % (rel, type(exc).__name__, exc))
    if not isinstance(raw, dict):
        return False, ("%s is a JSON %s, not an object - no executor.runsGate "
                       "reading is printed" % (rel, type(raw).__name__))
    reading = hc.executor_gate_policy(raw)
    block = raw.get("executor")
    keyed = isinstance(block, dict) and "runsGate" in block
    if reading is None:
        return False, ("executor.runsGate is %r in %s, not one of %s - no "
                       "reading is printed, because folding it into the "
                       "default would make a typo read as a decision"
                       % (block["runsGate"], rel,
                          ", ".join(hc.RUNS_GATE_MODES)))
    if keyed:
        return True, {"reading": reading, "default": False,
                      "basis": "set by executor.runsGate in %s" % (rel,)}
    return True, {"reading": reading, "default": True,
                  "basis": "the default - executor.runsGate not set in %s"
                           % (rel,)}


# --- the computed brief ------------------------------------------------------
BRIEF_ROLES = ("writer", "reviewer", "phase")
BRIEFS_DIRNAME = _fr.BRIEFS_DIRNAME

# The one question a phase review asks of the request, fixed so every phase
# brief asks it in the same words.
PHASE_QUESTION = ("Where does a task choose something the request leaves open? "
                  "Name the task, the choice it made and the line of the request "
                  "that left it open.")
# The phase reviewer is handed each task's diff and gate results below, and the
# diff is lines, not code: this is the one sentence telling it to read the code.
OPEN_CODE_LINE = ("Open each changed function in the tree at this head before "
                  "you judge it: a diff shows the lines a task changed, not the "
                  "function around them; nothing checks that you did. Cite each "
                  "finding as `file:line` of a line the diffs below show, in that "
                  "diff's numbering: under a writer session the drive hands a "
                  "confirmed finding to the task whose diff holds that line.")

# A gate entry that names a `meta.buildCommands` key with a project after the
# colon: one token, a colon, no spaces.
_KEY_PROJECT = _fr.GATE_KEY_SHAPE


def _brief_context(manifest_path, project_arg):
    """Everything a brief resolves once: the roots, the manifest's path as the
    commands spell it, and the plugin copy THIS process is running."""
    project, config = _evio.project_config_for(manifest_path, project_arg)
    hc = hooks_config()
    return {"project": project, "config": config, "hc": hc,
            "gitRoot": os.path.abspath(os.path.join(
                project, (config or {}).get("gitRoot") or ".")),
            "manifest": _output.posix_rel(os.path.abspath(manifest_path),
                                          os.path.abspath(project)),
            "evidence": _evio.evidence_dir(project, config),
            "state": str(hc.state_dir(pathlib.Path(project), config or {})),
            "plugin": _output.PLUGIN_ROOT,
            "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}


def _script(ctx, rel):
    return 'python3 "%s"' % (os.path.join(ctx["plugin"], "scripts",
                                          *rel.split("/")),)


def filed_return(ctx, task, role):
    """`(rel, text)` of `task`'s `role` return for its CURRENT start, or
    `(rel, None)` when none is filed there. The executor's is the writer's
    record on the task (`_fr.writer_record`: `rel` names it, `text` is its
    return as JSON), else a return file filed under the start before the record
    existed; the reviewer's is the reviewer record on the task
    (`_fr.reviewer_record`), else a reviewer return file from before it. A
    record or a file of an earlier start answers another start, so it is never
    read as this one's."""
    if role == "executor":
        record = _fr.writer_record(task)
        if record is not None:
            return (_fr.record_where(task, record),
                    json.dumps(record.get("return"), indent=2, sort_keys=True))
    if role == "reviewer":
        record = _fr.reviewer_record(task)
        if record is not None:
            return (_fr.reviewer_record_where(task.get("id"), record),
                    json.dumps(record.get("return"), indent=2, sort_keys=True))
    rel = _fr.return_rel(str(task.get("id")), task.get("startedAt"), role)
    path = os.path.join(ctx["evidence"], *rel.split("/"))
    try:
        with open(path, "r", encoding="utf-8", newline="") as fh:
            return rel, fh.read()
    except OSError:
        return rel, None


def retry_reason(ctx, phase, task):
    """The operator's own `--reason` beside the `--answer retry` that started
    this attempt, as `drive-phase.py` noted it on the task for that start
    (`_filed_returns.RETRY_REASON_MARK`) - or None when it noted none (no
    reason was given, or this attempt was never reached through a retry). The
    note names THIS attempt's own start, so an earlier retry's reason is never
    read as this one's. `operator_note_lines` quotes it in the writer's
    prompt. Only `task` is read: `ctx` and `phase` are accepted so a caller
    holding the drive's context passes what it has, and decide nothing. An
    unreadable note raises `_filed_returns.MarkUnreadable`."""
    value = _fr.start_mark(task, _fr.RETRY_REASON_MARK)
    return value if isinstance(value, str) and value.strip() else None


OPERATOR_NOTES_TITLE = "Operator notes on this attempt"
OPERATOR_NOTES_LEAD = ("These notes correct the description below; where a "
                       "note and the description disagree, the note wins.")


def operator_note_lines(phase, task):
    """The section the writer's prompt carries ABOVE the description - the
    retry reason of the current start (`retry_reason`) and every operator note
    on the task (`_filed_returns.prompt_notes` for a fresh session: a brief
    always opens one), each verbatim, under `OPERATOR_NOTES_TITLE` and
    `OPERATOR_NOTES_LEAD`, then every note whose author is not recorded under
    its own heading without that authority
    (`_filed_returns.unattributed_note_lines`) - or [] when there is none of
    them, so a task nobody corrected keeps its prompt's bytes. A retry reason
    whose note does not read is said to be unknown, with the reason it does
    not read, rather than dropped."""
    try:
        reason = retry_reason(None, phase, task)
        items = ["- Retry reason given with this start: %s" % (reason,)] \
            if reason else []
    except _fr.MarkUnreadable as exc:
        items = ["- The retry reason of this start is not known: %s" % (exc,)]
    operator, unattributed = _fr.prompt_notes(task)
    items += ["- Note of %s: %s" % (at, text) for at, text in operator]
    below = _fr.unattributed_note_lines(unattributed)
    if not items:
        return below
    return ["%s:" % (OPERATOR_NOTES_TITLE,), OPERATOR_NOTES_LEAD] + items + [""] + below


def gate_lines(manifest, entries):
    """One line per gate entry, the entry kept as written and its command beside
    it - or what stops it resolving, said rather than dropped."""
    build = ((manifest.get("meta") or {}).get("buildCommands") or {})
    build = build if isinstance(build, dict) else {}
    resolved = dict(_evio.resolved_commands(manifest, entries))
    lines = []
    for entry in entries or []:
        if not isinstance(entry, str) or not entry.strip():
            continue
        if entry in build:
            lines.append("- `%s` -> `%s`" % (entry, resolved.get(entry)))
        elif _KEY_PROJECT.match(entry):
            lines.append("- `%s` - unresolved: no meta.buildCommands entry "
                         "names it, so which tests it selects is not on the "
                         "record" % (entry,))
        else:
            lines.append("- `%s` (a literal command)" % (entry,))
    return lines or ["- none declared"]


def _task_gate(manifest, phase, task):
    """`(entries, whose)` - the task's own `tests.gate`, else its phase's."""
    return _fr.task_gate_entries(phase, task)


def _section(title, body_lines):
    return ["", "## %s" % (title,)] + list(body_lines)


def refuse_lines(manifest):
    """The reviewer's instructions from the plan's read-only gate entries, as a
    section, or [] when the plan declares none. A read of the diff has no
    command form, so this brief is the only place it is ever asked."""
    asks = _gate_feed.review_asks(manifest)
    if not asks:
        return []
    return _section("Refuse", [
        "The plan declares these checks as reads of the diff, not commands; "
        "nothing runs them, so you apply them:"]
        + ["- %s: %s" % (key, sentence) for key, sentence in asks])


def _verbatim(text, absent):
    return [text] if isinstance(text, str) and text.strip() else [absent]


def wave_tree_read(ctx, phase, task):
    """`(tree, base, error)` of a task's own tree - the one git lists whose
    marker names the task in this phase, where the drive reads it too, and the
    base that marker records (a move of the tree rewrites it) - or
    `(None, None, None)` for a task with no tree (width 1, or a phase not
    driven in waves, or a git root in no repository, where no tree stands).
    `error` is the sentence for the cause - git's refusal to list its
    worktrees in a repository, or two trees carrying the task's key with none
    where its tree is cut (the drive's words, `unresolved_trees_words`): which
    tree the task works in is then not known."""
    read = _worktrees.task_trees(ctx["gitRoot"], str(phase.get("id")),
                                 config=ctx.get("config"))
    if read["trees"] is None and not _worktrees.in_a_repository(ctx["gitRoot"]):
        return None, None, None
    if read["trees"] is None:
        return None, None, "git would not list the worktrees of %s (%s)" % (
            ctx["gitRoot"], read["error"])
    ambiguous = _worktrees.unresolved_trees_words(
        ctx["gitRoot"], ctx.get("config"),
        [d for d in read["duplicates"] if d["key"] == str(task.get("id"))])
    if ambiguous:
        return None, None, ambiguous
    entry = read["trees"].get(str(task.get("id")))
    if not entry:
        return None, None, None
    return entry["path"], entry.get("base"), None


def wave_tree(ctx, phase, task):
    """`(tree, base)` of `wave_tree_read`, `(None, None)` for no tree or none
    known."""
    return wave_tree_read(ctx, phase, task)[:2]


def wave_tree_lines(ctx, phase, task):
    """The lines that tell a wave member where it works: its own tree, the
    commit the tree was cut at, and the rules that follow from it; none for a
    task with no tree, and the refusal itself when git would not say."""
    tree, base, error = wave_tree_read(ctx, phase, task)
    if error is not None:
        return ["tree: not known - %s, so whether this task works in a tree of its "
                "own is not known; stop and say so rather than work in the "
                "project" % (error,)]
    if tree is None:
        return []
    return ["tree: %s" % (tree,),
            "base: %s" % (base,),
            "You work in this tree, not the project's. Begin every command "
            "with `cd %s &&`, and edit only files under it." % (tree,),
            "Never commit there: the driver carries your bytes into the phase "
            "tree, and the orchestrator commits."]


def review_skill_lines(manifest, phase):
    """The phase brief's Review skill section, or [] when no skill resolves.

    `_areas.resolve_review_skill` is the one reader of the three levels, so the
    name and the basis are printed as it returns them; a level that answers
    with an explicit null resolves nothing and gets no section, exactly like a
    plan that declares none - the reviewer then reviews without a skill, which
    agents/audit-reviewer.md already states for that case. The section, not the
    agent file, carries the `skillsInvoked` ask, its `skillUnavailable`
    alternative and why: `drive-phase.py submit`'s `skipped_review_skill` is
    what refuses a return with neither, and `unavailable_skill_finding` what
    files the second with a finding for triage."""
    skill, basis = _areas.resolve_review_skill(manifest, phase)
    if not skill:
        return []
    return _section("Review skill", [
        "- %s (basis: %s, as _areas.resolve_review_skill resolves "
        "phase.reviewSkill, then each area tag's, then meta.reviewSkill)"
        % (skill, basis),
        "Invoke it via the Skill tool FIRST, before reading the diff.",
        "Then name it in your return's `skillsInvoked` field, a list of the "
        "skill names you invoked - the name the session runner records a "
        "headless session's calls under. The drive does not read your Skill "
        "calls (the plugin's hooks see them), so the return is where you say "
        "you used the skill: `drive-phase.py submit` refuses a phase return - "
        "each slice's included - that neither names this skill in "
        "`skillsInvoked` nor carries `skillUnavailable`, and files nothing.",
        "If the Skill tool will not load it, do not review as if it had: put "
        "what the Skill tool said in `skillUnavailable`, a string. submit "
        "files that return and adds a med finding naming the skill and that "
        "reason, so a human decides whether the review stands without it."])


# --- who depends on this ---------------------------------------------------------
# The tracked files that read a task's files, from `_impact`, in the executor's
# brief, the writer's prompt and the reviewer's brief. The two writing roles are
# asked to answer each one; the reviewer is asked to check those answers. The
# subset an edit can reach (`_impact.owed`) is graded before this brief exists:
# `audit-task.py start` refuses the task until each of those is declared or
# waived with a reason. The rest of the listing is graded by nothing mechanical -
# the reviewer's verdict is the check.
DEPENDANTS_TITLE = "Who depends on this"
# The blocks of the plugin's own config: a dotted name a declared file reads that
# starts with one of them is a config key, and a document naming it describes
# what that file does with it (`_impact`'s prose passages).
CONFIG_ROOTS = tuple(sorted(_config_rules.KNOWN_ROOT))
_DEPENDANT_ANSWER = ("still correct, and why - or changed, and what changed in "
                     "it or in this task's change.")
DEPENDANTS_ASK_WRITER = ("Answer each listed dependant in your last message, "
                         "before its JSON object: %s" % (_DEPENDANT_ANSWER,))
DEPENDANTS_CHECK = ("Check that the executor's outcome answers each listed "
                    "dependant - still correct and why, or changed - and that "
                    "each answer holds against the diff.")


def _dependant_scope(ctx, task):
    """`(top, inside, outside, exclude)` for a task's dependant search: the
    checkout's top it runs from, the declared entries as git paths, the
    entries outside the checkout, and the plan's own directory left out (it
    names every file it indexes and reads none)."""
    hc = hooks_config()
    top = _top(ctx)
    declared = [_vocab._strip_line_suffix(f) for f in task.get("files") or []
                if isinstance(f, str)]
    specs = [(f, hc.plan_to_git(f, top, ctx["project"])) for f in declared]
    return (top, [spec for _f, spec in specs if spec],
            [f for f, spec in specs if spec is None], _plan_excludes(ctx, top))


def _plan_excludes(ctx, top):
    """The plan's own directories as git pathspecs from `top`, left out of every
    search: the plan names every file it indexes and reads none."""
    hc = hooks_config()
    planned = sorted(set(d for d in (DOCS_AUDIT, posixpath.dirname(ctx["manifest"]))
                         if d))
    return [spec for spec in (hc.plan_to_git(d, top, ctx["project"])
                              for d in planned) if spec]


def dependants_command(ctx, task_id):
    """The command that lists every declared file's dependants, unbounded."""
    return "%s %s dependants %s --project %s" % (
        _script(ctx, "status/audit-lookup.py"),
        shlex.quote(absolute_manifest(ctx["project"], ctx["manifest"])),
        task_id, shlex.quote(ctx["project"]))


def dependant_lines(ctx, task, ask):
    """The section's lines: `_impact.section` over the declared files - bounded
    by its file and line budgets, a cut closing with the command that lists the
    rest - then `ask`, which a section naming nothing to answer for does not
    get. A declared entry outside the checkout is named as such, not dropped."""
    top, inside, outside, exclude = _dependant_scope(ctx, task)
    if not inside and not outside:
        return ["The task declares no files, so nothing is searched for."]
    got = _impact.section(top, inside, task.get("description") or "",
                          dependants_command(ctx, task.get("id")),
                          exclude=exclude, config_roots=CONFIG_ROOTS)
    lines = got["lines"] if inside else []
    lines += ["- %s: outside the checkout, not searched" % (f,) for f in outside]
    return lines + [ask] if got["answerable"] else lines


CALLERS_TITLE = "Callers of what the diff changes"
CALLERS_CHECK = ("For each caller listed, read its line against the diff: does it "
                 "still read the changed def, class or constant correctly? A "
                 "caller the change should have reached and did not is a med "
                 "finding against the diff, at least. The list is a word "
                 "search, so a site that is not a caller is dismissed, not "
                 "charged.")


def caller_lines(manifest, ctx, task, tree=None, base=None):
    """The section's lines: `_impact.changed_callers` over the diff of the
    paths the task declares - both halves, through `declared_git_rels` - in
    the phase tree against HEAD, or in a wave member's tree against its base,
    then `CALLERS_CHECK` when a caller is listed. The diff runs here rather
    than in `_impact`, which sits below `_config`'s path pair."""
    top, tid = _top(ctx), str(task.get("id"))
    declared = hooks_config().declared_git_rels(
        manifest, ctx["project"], top, also=[tid], only=tid, tree=tree)
    if not declared:
        return ["The task declares no path git can list in the checkout, so no "
                "changed name was parsed and no caller was searched."]
    where, against = (tree, base) if tree else (top, "HEAD")
    exclude = _plan_excludes(ctx, top)
    py = _impact.python_paths(declared)
    diff = (_impact.run_git(["diff", "-U0", "--no-color", "--no-ext-diff",
                             against, "--"] + py, where) if py else (0, "", ""))
    got = _impact.changed_callers(where, declared, diff, against, exclude=exclude)
    lines = _impact.caller_lines(got, exclude)
    listed = any(row["total"] for row in got["names"])
    return lines + [CALLERS_CHECK] if listed else lines


def dependants_listing(ctx, task):
    """Every declared file's dependants, with no budget and no cap - every
    dependant file, every name with every file naming it, every prose file -
    what the cut line and the totals line of a bounded section point at."""
    top, inside, outside, exclude = _dependant_scope(ctx, task)
    lines = _impact.render(_impact.dependants(
        top, inside, cap=None, exclude=exclude,
        config_roots=CONFIG_ROOTS)) if inside else []
    return lines + ["- %s: outside the checkout, not searched" % (f,)
                    for f in outside] or [
        "The task declares no files, so nothing is searched for."]


# --- what the task's code may reuse -----------------------------------------------
# The writer's prompt names who READS the declared files; this names the
# existing code that already ANSWERS what the task is about (`_reuse.candidates`
# over the task's title, description and declared files), so a writer extends a
# reader rather than writing a second one. Bounded by `_reuse.CAP`; a cut closes
# with the command that lists every candidate, and an empty answer is
# `_reuse`'s note naming the terms and files searched, never a bare nothing.
REUSE_TITLE = _fr.REUSE_TITLE
REUSE_ASK = ("Before writing a reader, use or extend a listed helper that "
             "already answers the question; write a new one only where none "
             "listed does.")


def reuse_command(ctx, task_id):
    """The command that lists every reuse candidate, unbounded."""
    return "%s %s reuse %s --project %s" % (
        _script(ctx, "status/audit-lookup.py"),
        shlex.quote(absolute_manifest(ctx["project"], ctx["manifest"])),
        task_id, shlex.quote(ctx["project"]))


def _reuse_found(ctx, task, cap):
    """`_reuse.candidates` for the task, over the declared entries inside the
    checkout - those outside it are named by the dependants section."""
    top, inside, _outside, _exclude = _dependant_scope(ctx, task)
    return _reuse.candidates(top, inside, task.get("title") or "",
                             task.get("description") or "", cap=cap)


def _reuse_failed(got):
    return ["The reuse search could not run, so no candidate is listed: %s"
            % (got["error"],)]


def reuse_lines(ctx, task):
    """The section's lines: `REUSE_ASK`, then one line per candidate up to
    `_reuse.CAP`, a cut closing with `reuse_command`; `_reuse`'s note when
    nothing is found, and the failure when the search could not run."""
    got = _reuse_found(ctx, task, None)
    if got["error"]:
        return _reuse_failed(got)
    if not got["candidates"]:
        return [got["note"]]
    lines = [REUSE_ASK] + [_fr.reuse_row(row) for row in got["candidates"]]
    if got["total"] > got["shown"]:
        lines.append("%d of %d candidates shown; every one: %s"
                     % (got["shown"], got["total"],
                        reuse_command(ctx, task.get("id"))))
    return lines


def reuse_listing(ctx, task):
    """`(failed, lines)`: every candidate with no cap - what the cut line of
    the bounded section points at."""
    got = _reuse_found(ctx, task, sys.maxsize)
    if got["error"]:
        return True, _reuse_failed(got)
    return False, ([_fr.reuse_row(row) for row in got["candidates"]]
                   or [got["note"]])


# --- where the declared files are documented ---------------------------------------
# The section of a document that describes a declared module is the edit an
# executor most often makes outside its files: the change alters what the
# module does, so the paragraph about it is wrong until it is rewritten. The
# brief names each such heading, with its line and whether its document is
# declared, so the executor sees the edit before making it rather than at
# submit. A heading counts where it names the module (`heading_words`): the
# declared path in full, a directory spelled with its slash, or a basename
# standing alone when no other tracked file carries it - a basename after a
# directory is some other file's path, and one two files share, or a
# directory's last component, is an ordinary word in a heading. Headings are
# `_impact`'s reading (ATX, outside a fence), so this section and the owed
# `section` reader agree on what a heading is.
DOCUMENTED_TITLE = "Where your files are documented"
DOCUMENTED_SCOPE = ("A listed document your task does not declare is outside "
                    "your scope. "
                    "submit compares the paths your attempt changed with your "
                    "files (drive-phase.py submit_strays): it refuses a serial "
                    "filing that changed one, and names it on a wave member's "
                    "filing. If your change makes such a section untrue, give "
                    "the reason in your outcome so the scope can be widened.")
_MARKDOWN_GLOBS = ("*.md", "*.markdown")


def heading_words(path, tracked):
    """The spellings by which a heading names the declared `path`, given every
    tracked file's path: a directory (files tracked under it, none at it) by
    its path with the slash, so neither its last component as a word nor a
    file under it counts; anything else by its path in full, and by its
    basename alone only when that basename is this tracked file's and no
    other's."""
    if path not in tracked and any(t.startswith(path + "/") for t in tracked):
        return [path + "/"]
    name = posixpath.basename(path)
    owners = [t for t in tracked if posixpath.basename(t) == name]
    if name != path and owners == [path]:
        return [path, name]
    return [path]


def documented_rows(top, paths, exclude=(), git=None, read=None):
    """`(rows, error)` - one `{"path", "doc", "line", "heading"}` per Markdown
    heading of a tracked document naming a declared git path by one of its
    `heading_words`, in declared order then document then line; `rows` None
    beside why when git would not search. One `git grep` finds the documents
    holding any basename; only those are read, and only then is git asked
    which files it tracks."""
    run = git if git is not None else _impact.run_git
    read = read if read is not None else _impact._read_text
    declared = [_impact._norm(p) for p in paths]
    names = sorted(set(posixpath.basename(p) for p in declared))
    if not names:
        return [], None
    argv = ["grep", "-l", "-z", "-I", "-F"]
    for name in names:
        argv += ["-e", name]
    argv += ["--"] + list(_MARKDOWN_GLOBS) + [
        ":(exclude)%s" % _impact._norm(e) for e in exclude]
    code, out, err = run(argv, top)
    error = _impact._grep_error(code, err)
    if error is not None:
        return None, error
    docs = sorted(set(_impact._norm(d) for d in out.split("\0") if d.strip()))
    if not docs:
        return [], None
    code, out, err = run(["ls-files", "-z"], top)
    if code != 0:
        return None, ((err.strip().splitlines() or [""])[0]
                      or "git ls-files exited %s" % (code,))
    tracked = set(_impact._norm(t) for t in out.split("\0") if t.strip())
    heads = dict((doc, _impact._headings(read(top, doc))) for doc in docs)
    rows = []
    for path in declared:
        words = [_impact._path_word(w) for w in heading_words(path, tracked)]
        rows += [{"path": path, "doc": doc, "line": number,
                  "heading": text.strip()}
                 for doc in docs if doc != path
                 for number, _level, text in heads[doc]
                 if any(w.search(text) for w in words)]
    return rows, None


def documented_lines(ctx, task):
    """The section's lines: one row per heading `documented_rows` finds, each
    saying whether its document is among the task's files, then the scope line
    when any is not; one line naming what was searched when nothing is found,
    and the failure when git would not search."""
    top, inside, outside, exclude = _dependant_scope(ctx, task)
    if not inside and not outside:
        return ["The task declares no files, so nothing is searched for."]
    rows, error = documented_rows(top, inside, exclude=exclude)
    away = ["- %s: outside the checkout, not searched" % (f,) for f in outside]
    if rows is None:
        return ["The tracked documents could not be searched: %s" % (error,)] + away
    if not rows:
        return ["No heading of a tracked Markdown document names a declared "
                "file, by its path or its basename standing alone."] + away
    owned = set(inside)
    lines = ["- %s: %s:%d %s (%s)" % (
        r["path"], r["doc"], r["line"], r["heading"],
        "in your files" if r["doc"] in owned else "not in your files")
        for r in rows] + away
    if any(r["doc"] not in owned for r in rows):
        lines.append(DOCUMENTED_SCOPE)
    return lines


# --- the writer's prompt ---------------------------------------------------------
# The writer is a plain top-level session, so what it is handed is the task and
# nothing else: no brief path, no rules, no skills, no return contract. Two
# compositions share that frame. The plain one is the layout the owner's
# baseline measured, the gate's commands listed, and is what the measurement's
# plain arm reads; the driven one (`compose_writer_prompt`'s `driven`) is what
# the drive hands a writer: in place of the gate's commands, the suites the
# writer runs and the affected ones, then the line saying the drive measures
# the gate after the session. In the plain composition three lines differ from
# that measured text on purpose: the commit sentence
# (the drive commits), the sentence naming what is left to the phase gate
# (`executor.phaseGateOnly`, and a step whose recorded mean outlives the Bash
# tool's foreground bound; absent when neither names one) and the closing line
# (one answer per acceptance clause). When a slow step is named, one line after
# that sentence states the bound, and a gate command with no measured run says
# so on its own line.

WRITER_COMMIT_LINE = ("Fix whatever does not pass. When everything is green, "
                      "leave the changes uncommitted: the drive commits them.")


# `executor.phaseGateOnly`'s matcher is `_config_rules`', the one the recorded
# task gate and the drive's view of a task's steps read too.
left_to_phase_gate = _config_rules.left_to_phase_gate

# What a command the setting names says beside itself when the phase gate does
# not hold it: it stays on the list, and why.
UNHELD_NOTE = ("executor.phaseGateOnly names it, but the phase gate does not "
               "hold it: left out here, it runs nowhere")


# The clause list is `_clause_coverage`'s: the closing line below asks for an
# answer per clause and the drive reads the answer against the same list, so
# the numbering is defined once, where the check that reads it lives.
acceptance_items = _cc.acceptance_items
task_clauses = _cc.task_clauses


def _clause_span(first, last):
    return ("clause %d" % first) if first == last else (
        "clauses %d to %d" % (first, last))


# The kinds a task with no Acceptance marker derives from its prose: the reader
# picked these sentences, so the line quotes each beside its number and the
# writer need not guess which sentences it took.
_QUOTED_KINDS = ("stated", "rest")


def _quoted_clauses(group):
    """`: 3 "text"; 4 "text"` for a group of derived clauses, each text as the
    JSON string it is, so a quote inside it cannot end the quotation early."""
    return ": " + "; ".join("%d %s" % (c["n"], json.dumps(c["text"], ensure_ascii=False))
                            for c in group)


CASES_ASK = ("When the task lists Tests to add entries, also give the object a "
             "\"casesAdded\" list with one item per entry, in the order listed: "
             "the id of the case your suite prints for that entry, or a list of "
             "ids when one entry covers several cases. An entry with no item is "
             "reported as having no case.")


def writer_closing_line(task):
    """The one line that asks for an answer per clause, numbered by
    `task_clauses`; a task with no clause is told the empty object is the
    answer rather than asked for entries that do not exist. The clauses read
    from the description's prose are quoted beside their numbers, and a task
    with `tests.add` entries is asked for the `casesAdded` list the drive binds
    to them."""
    clauses = task_clauses(task)
    if not clauses:
        return ("The task numbers no acceptance clause, so finish your last "
                "message with the empty JSON object {}.")
    parts = []
    for kind, what in (("tests.add", "the Tests to add entries in the order listed"),
                       ("acceptance", "the Acceptance items %s of the task description"),
                       ("title", "the task's title"),
                       ("stated", "the description's imperative sentences in order"),
                       ("rest", "the rest of those sentences, left in the description "
                                "by the cap")):
        group = [c for c in clauses if c["kind"] == kind]
        if not group:
            continue
        if kind == "acceptance":
            what = what % ("(1)" if len(group) == 1 else "(1) to (%d)" % len(group))
        parts.append("%s %s %s%s" % (_clause_span(group[0]["n"], group[-1]["n"]),
                                     "is" if len(group) == 1 else "are", what,
                                     _quoted_clauses(group) if kind in _QUOTED_KINDS else ""))
    asks = CASES_ASK if ((task.get("tests") or {}).get("add")) else None
    return ("Finish your last message with one JSON object holding one entry "
            "per acceptance clause, keyed by the clause's number: %s. Each entry "
            "is {\"delivered\": true, \"file\": \"<path>\", \"line\": <number>} "
            "naming the file and line that deliver the clause, or "
            "{\"delivered\": false, \"reason\": \"<why it is not delivered>\"}. "
            "The JSON object must be the last thing in your message - put any "
            "note before it, because text after the object makes the whole "
            "message unreadable as an answer."
            % (", and ".join(parts),) + (" " + asks if asks else ""))


def _unique(items):
    out = []
    for item in items:
        if item not in out:
            out.append(item)
    return out


def _or_list(items, word="or"):
    return items[0] if len(items) == 1 else (
        "%s %s %s" % (", ".join(items[:-1]), word, items[-1]))


# A gate step whose recorded mean outlives the Bash tool's foreground bound
# (`_evidence_io.FOREGROUND_BOUND_MS`, read there at each call) buys the writer
# only a wait: the drive runs the task's whole gate again after the session.
UNMEASURED_NOTE = "duration unmeasured"


def _seconds(ms):
    """`ms` as seconds for a sentence, whole unless rounding would bring a mean
    that is past the bound down onto it."""
    whole = int(round(ms / 1000.0))
    if whole * 1000 <= _evio.FOREGROUND_BOUND_MS < ms:
        return "%.1f s" % (ms / 1000.0,)
    return "%d s" % (whole,)


def _slow_basis(mean_ms, runs):
    return "mean %s over %d run%s" % (_seconds(mean_ms), runs,
                                     "" if runs == 1 else "s")


def foreground_bound_line():
    """The one sentence saying why a command carrying a mean was left out."""
    return ("A command with a mean takes longer than the %s the Bash tool keeps "
            "a command in the foreground." % (_seconds(_evio.FOREGROUND_BOUND_MS),))


def gate_step_readings(rows, entries):
    """`slow` for `compose_writer_prompt`: `(name, mean_ms, runs)` for each gate
    entry, read off the ledger `rows` by step name (`_evio.step_mean_ms`), with
    `(name, None, 0)` for an entry no recorded run measured."""
    readings = []
    for name in entries or []:
        mean = _evio.step_mean_ms(rows, name)
        readings.append((name,) + (mean if mean is not None else (None, 0)))
    return tuple(readings)


# What a command cut down to the task's own suites says beside itself, and what
# the list says when the gate declares commands and none is left to the writer.
OWN_SUITES_NOTE = _suites.OWN_SUITES_NOTE
# What the prompt says of the command red-first runs when the writer may not run
# it: the drive's run, never one asked of the writer - `DRIVE_RUNS_LINE` for a
# command made from a gate step left to the phase gate, `DRIVE_RUNS_SELF_LINE`
# for the suite run as its own program that executor.phaseGateOnly names.
# `_suite_command.drive_runs_line` picks one per entry.
DRIVE_RUNS_LINE = _suites.DRIVE_RUNS_LINE
DRIVE_RUNS_SELF_LINE = _suites.DRIVE_RUNS_SELF_LINE
# What a writer the drive dispatches is told in place of the gate's commands
# (`compose_writer_prompt`'s `driven`): the gate is the drive's measurement,
# made after the session, and a red of it comes back to this session.
DRIVE_MEASURES_LINE = ("The drive measures the task's gate itself after your "
                       "session; a red comes back to this session with its "
                       "failing lines.")
# What an affected-suite line says beside its command.
AFFECTED_NOTE = "a suite the task's declared files can break"
# What the prompt says when the task's gate leaves the rest of the affected
# selection to the phase gate, after the near suites it lists.
AFFECTED_DEFERRED = ("The other suites the task's declared files can break, "
                     "beyond those one import from the change, are left to "
                     "the phase gate, whose run runs them.")
# The same deferral when no near suite is listed: nothing is said to be listed.
AFFECTED_DEFERRED_NONE = ("The suites the task's declared files can break are "
                          "left to the phase gate, whose run runs them.")
# What the prompt says when the affected selection could not be gathered at
# all - never the silence a selection that answered "none" leaves, so a broken
# gathering is seen in the prompt rather than read as nothing to run.
AFFECTED_UNREAD = ("The suites the task's declared files can break could not "
                   "be read (%s), so none is listed; the drive's measurement "
                   "after your session is the gate either way.")
NOTHING_IN_FOREGROUND = ("no command to run here: every declared one is left to "
                         "the phase gate, below")


# The pre-gate (`meta.buildCommands.preGate`): the project's fast must-pass
# check, told to the writer ahead of the gate's own list. The two writing roles
# print the same facts with their own opening line, so the command and the
# unusable-value sentence are one reading here.
PRE_GATE_TITLE = "Pre-gate"
PRE_GATE_WRITER_HEAD = ("Fast checks that must pass before you return (the "
                        "project's pre-gate):")
def pre_gate_reading(manifest):
    """`(command, problem)` for a plan's declared pre-gate - `(None, None)` when
    it declares none - with the command spelled as a gate entry is, through
    `meta.nodePreamble` (`_evio.resolved_commands`), so the writer is told the
    command the gate would run and not a second spelling of it."""
    meta = manifest.get("meta") if isinstance(manifest.get("meta"), dict) else {}
    raw, problem = _vocab.pre_gate_command(meta.get("buildCommands"))
    if raw is None:
        return None, problem
    return _evio.resolved_commands(manifest, [_vocab.PRE_GATE_KEY])[0][1], None


def pre_gate_unusable_line(problem):
    """The one sentence a declared-but-unusable pre-gate gets: said, so a plan
    that declared one is never read as declaring none, and never listed as a
    command to run."""
    return "The plan's %s cannot be run: not listed as a check." % (problem,)


def own_suite_lines(alone):
    """One line per suite file a task adds that the writer runs or that nobody
    can, the commands first - `alone` is `_suite_command.suite_plan`'s answer
    of that name, asked with the project's `executor.phaseGateOnly`, the
    ledger's readings and the project the suite files are read from, so this
    renders and derives nothing. A suite with a command is that command, as a
    `- ` bullet; a suite with none is the reason the plan gives, as a sentence
    of its own with no bullet, after every bullet: the bullets under the list
    head are the commands to run bare, and a reason bulleted there reads as
    one. A suite the plan gives to the drive or the phase gate has no `alone`
    row: its command is the drive's run (`_suite_command.drive_runs_line`)
    or is in the "Do not run" sentence already."""
    commands = _unique("- %s" % (a["command"],) for a in alone if a["command"])
    return commands + _unique(a["basis"] for a in alone if not a["command"])


def _bulleted_commands(lines):
    """The commands among `own_suite_lines`' lines - the bulleted ones, bullet
    removed; a reason is a sentence with no bullet and names no command."""
    return [ln[2:] for ln in lines if ln.startswith("- ")]


def affected_commands(ctx, manifest, phase, task, seen=None):
    """`(commands, unread, deferred)` - the commands of the suites the task's
    declared files can break (`_affected_tests.select` over those files,
    spelled by `steps_for`), for the writer to run, None, and whether the rest
    of the selection is left to the phase gate (below); `([], None, False)`
    when the selection answers with nothing to run: it widens to the phase
    gate, selects nothing, or the task's gate already carries every entry of
    the phase's (`_affected_tests.already_wide`). Those are where
    `run-test-gate.affected_steps` joins nothing to the recorded task gate,
    asked here as it asks them, so the writer is not told to run a suite that
    gate does not; on a widening that gate joins the phase's wide entries,
    which the writer is not handed either. `([], why, False)` when the
    gathering or the selection raised, `why` naming the exception: advisory,
    so it fails open - the drive's measurement after the session is the gate
    - but the prompt says so (`AFFECTED_UNREAD`) rather than looking like a
    selection that found nothing.

    A TASK WHOSE GATE DEFERS THE SELECTION IS LISTED ONLY ITS NEAR SUITES.
    When its gate runs a suite it adds and the phase gate can take the rest
    (`_affected_tests.defers_arms`, `defers_everything`), the recorded task
    gate still runs the suites one import from the change and leaves every
    other suite, and any widening, to the phase gate. The selection is
    gathered as for any task and cut by the runner's own split
    (`_affected_tests.task_gate_split`: the near suites and those
    `executor.taskGateAlways` names), then joined by the suites
    `executor.taskGateRequired` names (`_affected_tests.keep_named`), so the
    writer is told the suites that run will execute, and `deferred` is True
    so the prompt says the rest is the phase gate's (`AFFECTED_DEFERRED`).
    The split is the gate's; its input here is the declared files, where the
    gate's is the diff. A malformed key of either name is `([], problem,
    deferred)`: said in the prompt (`AFFECTED_UNREAD`), never read as unset.
    A deferred widening lists only what those two keys name, as the gate
    runs only those. A gate that runs a suite it adds
    while the phase gate cannot take the rest defers nothing
    (`defer_to_signoff` hands its steps back as they were), so every selected
    suite is listed, as every one joins that run.

    A deferring task that declares no `.py` besides suites has no near suite
    (`_affected_tests.near_suites` names one only for a changed module), so
    with neither key set nothing is gathered for it: `([], None, True)`. With
    either key set the selection still runs, as the gate's does for any diff,
    so the suites `executor.taskGateRequired` names are listed for a task that
    declares only documents.

    `seen` is `_affected_tests.gather_facts`' own: listings a caller already
    has answers for (`affected_gathering` says which it will run) are read
    from it rather than run again."""
    answer, asked = affected_gathering(ctx, manifest, phase, task)
    if answer is not None:
        return answer
    files, meta, names, deferred, always, required = asked
    try:
        facts = _affected.gather_facts(ctx["project"], meta, files, seen=seen)
        own = _affected.run_whole(_affected.gate_named_paths(names), phase,
                                  meta, ctx["project"], names)
        info = _affected.select(files, meta, facts, exclude=own)
        if deferred and info.get("widen") is None:
            info = _affected.task_gate_split(info, always)[0]
        steps, info = _affected.steps_for(info, phase, meta, ctx["project"], names)
        if info.get("widen") is not None and not deferred:
            return [], None, deferred
        if info.get("widen") is not None:
            # A deferred widening runs no selected suite here, only the
            # suites the two keys name (as `defer_to_signoff` leaves it).
            steps, info = [], dict(info, suites=[], widen=None,
                                   deferredWiden=info["widen"])
        steps, info = _affected.keep_named(steps, info, always, required,
                                           phase, meta, ctx["project"], names)
    except Exception as exc:                                   # noqa: BLE001
        return [], "%s: %s" % (exc.__class__.__name__, exc), deferred
    return _unique(command for _name, command in steps), None, deferred


def affected_gathering(ctx, manifest, phase, task):
    """`(answer, None)` when `affected_commands` answers without a selection
    (its docstring says when), else `(None, (files, meta, names, deferred,
    always, required))` - what the selection is gathered over and cut by."""
    files = _unique(_vocab._strip_line_suffix(f).strip()
                    for f in task.get("files") or [] if isinstance(f, str))
    if not files:
        return ([], None, False), None
    meta = manifest.get("meta") if isinstance(manifest.get("meta"), dict) else {}
    names = _fr.task_gate_entries(phase, task)[0]
    if _affected.already_wide(names, _mio.gate_entries(phase, None)[0]):
        return ([], None, False), None
    commands = [command for _name, command in _evio.resolved_commands(manifest, names)]
    deferred = _affected.defers_arms(task, commands) \
        and _affected.defers_everything(
            _evio.phase_gate_steps(manifest, phase), phase, meta)
    always, problem = _config_rules.task_gate_always_setting(ctx.get("config"))
    required, required_problem = \
        _config_rules.task_gate_required_setting(ctx.get("config"))
    if problem or required_problem:
        return ([], problem or required_problem, deferred), None
    if deferred and not (always or required) \
            and not any(f.endswith(".py") and not _phases.is_suite_path(f)
                        for f in files):
        return ([], None, True), None
    return None, (files, meta, names, deferred, always, required)


def affected_head_start(ctx, manifest, phase, task, seen):
    """`join` from `_affected_tests.listings_in_background` over the listings
    `affected_commands` will gather for `task`, started now into `seen`; a
    `join` that does nothing when it gathers none, or when starting them
    raised - advisory, so the gathering then runs them itself, as it always
    did."""
    try:
        answer, asked = affected_gathering(ctx, manifest, phase, task)
        if answer is None:
            return _affected.listings_in_background(ctx["project"], asked[1],
                                                    asked[0], seen)
    except Exception:                                          # noqa: BLE001
        pass
    return lambda stop=False: None


# Said to the driven writer right after the declared files: a writer handed a
# list edits every entry, and a document declared in case it needed a change was
# rewritten though the behaviour it describes had not changed. The other way
# round, a writer reading the list as a cage declined a documentation clause
# whose right file was undeclared and never asked for it. The plain
# composition does not carry it, so it stays the measured baseline's bytes.
CEILING_LINE = ("The declared files are where the plan expects the change, not "
                "a list to change or a cage for the requirement: a requirement "
                "whose right home is an undeclared file is asked for (below), "
                "never dropped. Edit a declared document only when the "
                "behaviour it describes changes, and say in your last message, "
                "before its JSON object, which declared files were left "
                "untouched and why.")

# How a driven writer gets a file its task does not declare - a helper to
# extend, a document to correct. A source file beside one it declares it just
# edits: the plan gate widens the task by it at the edit, within the bound
# `_autonomy.session_widen` holds, or refuses saying why. Any other file it
# cannot widen itself, so it asks in the closing JSON object, under
# `_clause_coverage.SCOPE_REQUEST_KEY`, the key drive-phase.py's
# `scope_request` parses; the example is built from that key, so the brief and
# the parser cannot spell it two ways. The plain composition carries none of
# this: its bytes are the measured baseline's.
SCOPE_REQUEST_TITLE = "A file outside the declared files"
SCOPE_REQUEST_EXAMPLE = json.dumps({
    "1": {"delivered": False, "reason": "needs a helper outside my files"},
    _cc.SCOPE_REQUEST_KEY: {"files": ["<path>"],
                            "reason": "<why the work needs them>"}},
    sort_keys=True)
SCOPE_REQUEST_LINES = (
    "A source file in the same directory as a source file you declare, edit "
    "when the work needs it: the plan gate widens your task by it there, a "
    "few times per task, or refuses and says why. Any other file outside the "
    "declared files, and one the gate refused, do not edit. Finish what the "
    "declared files allow, answer the clauses that need that file as not "
    "delivered, and add a \"%s\" key to the same closing JSON object, with "
    "the files and the reason, like this:"
    % (_cc.SCOPE_REQUEST_KEY,),
    SCOPE_REQUEST_EXAMPLE,
    "The drive answers the request and records the answer. An edit outside "
    "the declared files without a request is judged as an undeclared change, "
    "and the drive sends a clause answered not delivered without one back to "
    "you, then to a human.")


# The shape a test the task adds must have, stated to the driven writer under
# its Tests to add list. A test asserting near its clause, a guard with no case
# showing it stays quiet, and a fixture the code before the change also passes
# all read green while proving nothing, and the brief said nothing about any of
# them. One constant, so the per-task reviewer can be asked in these words too.
# How red-first is proved: `stamp-verification.py` runs the declared test
# command over HEAD's code and credits only a failing case the runner locates
# in a declared test file, so a case added anywhere else proves nothing.
RED_AT_HEAD_LINE = (
    "- the drive proves red by running the declared test command at HEAD, so "
    "the new case must fail there and live in a declared test file.")
TEST_SHAPE_LINES = (
    "Each test you add has this shape:",
    "- Tests to add is a minimum: every refusal and edge the description "
    "names gets its own case, and so does each edge the change creates (a "
    "cycle, empty or duplicate input, a state it refuses) - the reviewer "
    "probes them;",
    "- each Tests to add entry is asserted by at least one literal assertion "
    "on the value its clause names, not on something near it;",
    "- a check that must fire has a twin case on a near input where it must "
    "stay quiet;",
    "- fixture values are chosen so that the code before the change fails "
    "the case;",
    RED_AT_HEAD_LINE)
# The modes that owe a new test; a gate-only task adds none, so it is told no
# rule about the shape of one.
TEST_SHAPE_MODES = tuple(m for m in _vocab.TESTS_MODE if m != "gate-only")
# The per-task reviewer's third question, opening the writer's own shape lines;
# judged by reading, so it names the case and never a run it did not make.
TEST_SHAPE_ASK = ("(3) does each test this task added have the shape its writer "
                  "was given, below? Judge by reading and name the case's "
                  "file:line - a tests.add entry with no literal assertion, or "
                  "a firing check with no quiet twin, is a med finding.")


# What a comment in the code may say, told to every driven writer whatever its
# tests mode - the prompt hands it ids and causes, and a writer told nothing
# copies them into comments; the plain prompt stays the measured baseline - and
# asked of the per-task reviewer in the same words, as the shape
# lines are. The drive also reads each added comment for the plan's own ids at
# close (`drive-phase.py`'s `comment_id_findings`).
COMMENT_RULE = (
    "Comments you write describe the code itself, precisely and briefly.",
    "- no task, phase, finding or bug id, and no history of the change;",
    "- no process narration, and no restating of the task.")
DEFECT_TITLE = "A defect you find that this task does not fix"


# The name of the task's own changelog fragment, resolved. A project document may
# state the rule with placeholders (`changelog.d/<task-id>.<kind>.md`), which a
# writer can take for the file name itself; so the driven brief spells this
# task's names: the one its files declare when they declare
# one, else one per kind the implicit outputs allow (`_touts.implicit_outputs`).
# Said only where the project keeps the fragment folder or the task declares a
# fragment - elsewhere there is no fragment rule to resolve. The plain
# composition carries none of it: its bytes are the measured baseline's.
FRAGMENT_TITLE = "This task's changelog fragment"


def fragment_lines(task, project):
    """The lines naming `task`'s own changelog fragment by its resolved name,
    or [] when the task has no id, or neither declares a fragment nor sits in a
    project holding `_touts.FRAGMENT_DIR`."""
    tid = task.get("id")
    if not tid:
        return []
    declared = [f for f in (task.get("files") or []) if isinstance(f, str)
                and _touts.is_own_fragment(_vocab._strip_line_suffix(f), tid)]
    if declared:
        return ["If this task writes a changelog entry, it goes in %s - that "
                "exact file name, with nothing in it replaced."
                % (_or_list(declared, "and"),)]
    if not (project and os.path.isdir(os.path.join(project, _touts.FRAGMENT_DIR))):
        return []
    names = ["%s/%s.%s.md" % (_touts.FRAGMENT_DIR, tid, kind)
             for kind in _touts.FRAGMENT_KINDS]
    return ["If this task writes a changelog entry, the file is one of %s - "
            "one file per kind of entry, named exactly as listed."
            % (_or_list(names),)]


# Told to every driven writer, whatever its tests mode. A fix that resolved a
# path against the working directory instead of the project passed its own
# test, which chdir'ed into the fixture first, and failed from anywhere else;
# the writer and its reviewer both missed it while a plain session ran the
# verb from elsewhere and caught it. The reviewer is asked the same class in
# `ENTRY_POINT_REVIEW_LINES`.
ENTRY_POINT_RULE = (
    "Run the change end to end through the entry point its user or caller "
    "runs (the verb, CLI or hook), from a context your tests did not set up: "
    "another working directory, the project given by flag, a path with a "
    "space.",
    "- no test may pass only because it chdirs into its fixture, patches the "
    "function under change, or stubs the module it tests.")


def defect_lines(plugin=None):
    """How a driven writer files a defect it finds and is not fixing: the
    `bug-add` command of the plugin at `plugin` (this copy when None, the root
    every brief command is spelled from), and where the row lands. `bug-add` run in a task tree
    writes the phase tree's plan, whose id allocation is the one that holds, so
    the command names no `--project-dir` and is right in either tree."""
    return ["File it as a bug rather than fixing it here or only mentioning it:",
            "- %s bug-add \"<title>\" --severity low|med|high --description "
            "\"<what is wrong, and where>\""
            % (_script({"plugin": plugin or _output.PLUGIN_ROOT},
                       "manifest/audit-task.py"),),
            "Run in this tree, it files into the phase tree's plan and prints "
            "the id that plan allocated; this tree's own plan is discarded at "
            "integration, so never edit it to record a bug."]


COMMENT_ASK = ("Does every comment this task added keep to the rule its writer "
               "was given, below? Name its file:line - a breach is a med "
               "finding.")


def test_shape_lines(task):
    """`TEST_SHAPE_LINES` when `task` owes a new test by its `tests.mode` - read
    from the mode, not from `tests.add`, since a tdd or regression task listing
    no entry still writes a test - else nothing."""
    tests = task.get("tests") or {}
    return list(TEST_SHAPE_LINES) if tests.get("mode") in TEST_SHAPE_MODES else []


def compose_writer_prompt(manifest, phase, task, dependants=None,
                          phase_gate_only=(), slow=(), driven=False, affected=(),
                          affected_unread=None, project=None, reuse=None,
                          affected_deferred=False):
    """The writer session's whole prompt, as lines: plain's own text for the
    task - no brief path, no rules, no skills, no submit - composed from the
    task, its phase's `testGate` when the task declares no gate, the plan's
    `meta.buildCommands`, and every command the plan spells
    (`_suite_command._plan_commands`, for which runners take which suites), so
    two calls on the same plan (and, driven, the same suite files on disk)
    are the same bytes.

    `operator_note_lines` sits between the title and the description, in both
    compositions, and adds nothing for a task carrying no retry reason and no
    operator note since its start.

    `dependants` is `dependant_lines`' answer for the task, placed after the
    declared files; `write_brief` always passes it, and None leaves the section
    out - the composition the measured baseline the selftests compare against
    holds.

    `reuse` is `reuse_lines`' answer, placed after the dependants and before
    Tests to add under `REUSE_TITLE` - in the driven prompt only, so the plain
    composition stays the measured baseline's bytes; None leaves it out.
    The driven prompt then always carries `SCOPE_REQUEST_LINES` under
    `SCOPE_REQUEST_TITLE`, reuse section or not: which file outside the
    declared files the plan gate widens at the edit, and how to ask for any
    other rather than edit it.

    `ENTRY_POINT_RULE` follows the comment rule and `defect_lines` follows
    it under `DEFECT_TITLE`, both in the driven prompt only; `fragment_lines`
    follows those under `FRAGMENT_TITLE`, in the driven prompt only and only
    when it names a fragment.

    `test_shape_lines` follows the Tests to add list, in the driven prompt only
    and for the same reason; so does `CEILING_LINE`, right after the declared
    files and before the dependants.

    `phase_gate_only` is the project's `executor.phaseGateOnly` (empty when it
    sets none, which is the default).

    A gate entry that names no `meta.buildCommands` key is a literal command, as
    the gate itself runs it (`_evio.resolved_commands`). Which entries the
    project's `phase_gate_only` leaves to the phase gate is
    `_config_rules.phase_gate_only_split`'s answer against the phase's own gate
    (`_evio.phase_gate_steps`) - the one the recorded task gate acts on, so
    the writer is told to leave out exactly what that run leaves out. Such an
    entry is left out of the commands to run and listed, once, as left to the
    phase gate; one the setting names that the phase gate does not hold stays
    on the list with `UNHELD_NOTE` beside it. A plan whose gate has no such
    entry gets no sentence: naming commands the task does not have would be a
    claim with no basis.

    `slow` is `gate_step_readings`' answer - `(name, mean_ms, runs)` per gate
    entry, by the step name the ledger records. An entry whose mean outlives
    `_evio.FOREGROUND_BOUND_MS` joins the same sentence, once, carrying its mean and
    the run count it was taken over, whether or not `phase_gate_only` names it
    too, and one line after it states the bound; an entry with a reading and
    no measured run stays in the commands to run and says it is unmeasured. A
    gate whose every declared command is left to the phase gate says so in
    the list, which reads `none declared` only when the gate declares none.

    Which command runs each suite the task adds, and who runs it, is
    `_suite_command.suite_plan`'s answer, asked once; this renders it and
    decides nothing about a suite. A `writer` entry whose command is not a
    listed step is one line under its note (`OWN_SUITES_NOTE` for a cut, the
    given-suites note for a derived command), once however many suites share
    it; a `drive` entry is `_suite_command.drive_runs_line`'s sentence
    (`DRIVE_RUNS_LINE`, or `DRIVE_RUNS_SELF_LINE` for the suite run as its own
    program), once per command; a `phase-gate`
    entry adds nothing, its step being in the "Do not run" sentence already;
    a `none` entry is its reason, a line of its own. The command red-first
    runs is the same answer's `red`, so the line and the proof's command are
    one string, not two derivations agreeing - except a driven line narrowed to
    a staged suite's blocks, which is the writer's check and not the proof. Only the prompt changes: the
    gate the drive runs after the session is the one `_task_gate` reads from
    the plan. `slow` left empty reads no ledger, and the prompt then holds no
    mean.

    `driven` is the prompt of a writer the drive dispatches (`brief --role
    writer`): no command of the gate is listed and no recorder run is handed,
    since the drive measures the gate itself after the session. In their
    place it lists, to run bare in the foreground, the command of each suite
    the task adds (`own_suite_lines`; whether a suite runs itself is read
    against `project` - its file, or for one not written yet the project's
    sweep convention - and None reads nothing and claims no such command)
    and `affected` - the commands
    `affected_commands` read, each once and not already listed - then
    `AFFECTED_DEFERRED` when `affected_deferred` says the task's gate leaves
    the rest of that selection to the phase gate (`AFFECTED_DEFERRED_NONE`
    when none of it was listed, so the sentence does not imply one was) - then, below every command, the reason of each suite no command could be given for,
    then `AFFECTED_UNREAD` when `affected_unread` says the selection could not
    be read, then `DRIVE_MEASURES_LINE`, then `_suite_command.drive_gate_line`:
    the gate steps the drive runs, which the writer is asked not to run; with
    nothing to list there is no list line at all. A staged suite handed with
    `--stage` is dropped from `affected` where a command runs only it. The pre-gate stays where it is. False - the plain composition the
    measurement's plain arm reads - lists the gate's commands, byte for byte
    as before."""
    tests = task.get("tests") or {}
    files = [f for f in (task.get("files") or []) if isinstance(f, str)]
    added = [a for a in (tests.get("add") or []) if isinstance(a, str) and a.strip()]
    # The plain composition reads no file: its bytes are the measured
    # baseline's, and a suite's own program is the driven writer's alone.
    plan = _suites.suite_plan(manifest, phase, task, phase_gate_only, slow,
                              project if driven else None)
    steps, entries = plan["steps"], plan["entries"]
    left = [("%s (%s)" % (s["command"], _slow_basis(s["mean_ms"], s["runs"]))
             if s["held"] == "slow" else s["command"]) for s in steps if s["held"]]
    slowed = any(s["held"] == "slow" for s in steps)
    plain = []
    for step in [s for s in steps if s["held"] is None]:
        notes = ([UNHELD_NOTE] if step["unheld"] else []) + (
            [UNMEASURED_NOTE] if step["read"] and step["mean_ms"] is None else [])
        plain.append("%s (%s)" % (step["command"], "; ".join(notes)) if notes
                     else step["command"])
    ran = [s["command"] for s in steps if s["held"] is None]
    # One rendering per entry: a writer command no listed step already is,
    # under its note; the drive's run; the reason no command could be given.
    # A phase-gate entry's step is in the "Do not run" sentence already.
    writer_lines = _unique("- %s (%s)" % (e["command"], e["reason"]) for e in entries
                           if e["who"] == _suites.WHO_WRITER and e["command"] not in ran)
    drive_lines = _unique(_suites.drive_runs_line(plan, e) for e in entries
                          if e["who"] == _suites.WHO_DRIVE)
    unrun_lines = _unique("- %s" % (e["reason"],) for e in entries
                          if e["who"] == _suites.WHO_NONE)
    lines = ["Implement the following task in this repository.", "",
             "Task: %s" % (task.get("title"),), ""]
    lines += operator_note_lines(phase, task)
    lines += _verbatim(task.get("description"), _fr.no_description(task))
    lines += ["", "Files the task declares:"]
    lines += ["- %s" % (f,) for f in files] or ["- none declared"]
    lines += ["", CEILING_LINE] if driven else []
    if dependants is not None:
        lines += ["", "%s:" % (DEPENDANTS_TITLE,)] + list(dependants)
    if driven and reuse is not None:
        lines += ["", "%s:" % (REUSE_TITLE,)] + list(reuse)
    if driven:
        lines += ["", "%s:" % (SCOPE_REQUEST_TITLE,)] + list(SCOPE_REQUEST_LINES)
    lines += ["", "Tests to add:"]
    lines += ["- %s" % (a,) for a in added] or ["- none"]
    shape = test_shape_lines(task) if driven else []
    lines += [""] + shape if shape else []
    lines += [""] + list(COMMENT_RULE) if driven else []
    lines += [""] + list(ENTRY_POINT_RULE) if driven else []
    lines += ["", "%s:" % (DEFECT_TITLE,)] + defect_lines() if driven else []
    fragment = fragment_lines(task, project) if driven else []
    lines += ["", "%s:" % (FRAGMENT_TITLE,)] + fragment if fragment else []
    pre_command, pre_problem = pre_gate_reading(manifest)
    if pre_command is not None:
        lines += ["", PRE_GATE_WRITER_HEAD, "- %s" % (pre_command,)]
    elif pre_problem:
        lines += ["", pre_gate_unusable_line(pre_problem)]
    lines += ["", "Before you finish, check that everything passes:"]
    if driven:
        own = own_suite_lines(plan["alone"])
        listed = _bulleted_commands(own)
        lines += ["- %s" % (c,) for c in listed]
        # A suite handed block by block is not handed whole again as affected.
        narrowed = [a["suite"] for a in plan["alone"] if a["stages"]]
        beside = [c for c in _unique(affected)
                  if c not in listed and not _suites.runs_only(c, narrowed)]
        lines += ["- %s (%s)" % (c, AFFECTED_NOTE) for c in beside]
        if affected_deferred:
            lines += [AFFECTED_DEFERRED if beside else AFFECTED_DEFERRED_NONE]
        lines += [ln for ln in own if not ln.startswith("- ")]
        lines += [AFFECTED_UNREAD % (affected_unread,)] if affected_unread else []
        lines += [DRIVE_MEASURES_LINE]
        gate_line = _suites.drive_gate_line(manifest, steps,
                                            listed + beside + [pre_command])
        lines += [gate_line] if gate_line else []
    else:
        run = ["- %s" % (c,) for c in plain] + writer_lines
        lines += run or ["- %s" % (NOTHING_IN_FOREGROUND if steps else "none declared",)]
        lines += unrun_lines
    if left:
        lines += ["", "Do not run %s: left to the phase gate." % (_or_list(left),)]
        lines += [foreground_bound_line()] if slowed else []
    for line in drive_lines:
        lines += ["", line]
    lines += ["", WRITER_COMMIT_LINE, "", writer_closing_line(task)]
    return lines + (writer_skills_lines(_areas.resolve_skills(manifest, phase, task))
                    if driven else [])


def failing_suite_lines(suites, failing):
    """One entry per failing file the row names, each followed by the recorded
    FAIL lines that mention it. A file can be named with no line of its own -
    the row's line list is cut shorter than its file list, or the file printed
    no case line at all - and that is printed as such, the cut named only when
    the list reached it; a file list that itself reached its bound says
    further files are not recorded. Lines naming none of the files follow,
    unchanged."""
    out = []
    for suite in suites:
        own = [line for line in failing if suite in line]
        out.append("  - %s" % (suite,))
        out += ["      %s" % (line,) for line in own]
        if not own and len(failing) >= _evio.MAX_FAILING:
            out.append("      (no FAIL line recorded for this file: the row "
                       "keeps at most %d lines)" % (_evio.MAX_FAILING,))
        elif not own:
            out.append("      (no FAIL line recorded for this file)")
    out += ["  - %s" % (line,) for line in failing
            if not any(suite in line for suite in suites)]
    if len(suites) >= _evio.MAX_PATHS:
        out.append("  (the row keeps at most %d failing files: any further "
                   "failing file is not recorded)" % (_evio.MAX_PATHS,))
    return out


# The return travels on the submit's stdin, never through a file: the reviewer
# has no Write tool, and the plan gate refuses an executor's write outside its
# task's files, so "write it to a file" named a step one agent cannot take and
# the other is refused at. The delimiter is QUOTED so the shell leaves `$` and
# backticks inside the JSON as typed, and the block is fenced rather than
# indented because a heredoc ends only on a line that starts with its delimiter.
RETURN_DELIMITER = "AUDIT_RETURN"
RETURN_ON_STDIN = ("Put the return object in place of the middle line and run "
                   "the block as it stands - the object goes on the command's "
                   "stdin and nothing is written to disk")
# A sub-agent that reaches the end of its brief on a sentence has printed its
# return as a final message and filed nothing, so every brief ENDS on its
# submit block and says this before it. `_deps.submit_ending_drift` reads this
# constant and holds each agent definition filing through `submit` to carry
# the same words after its own block.
PRINTED_FILES_NOTHING = "Printing the return object as your reply files nothing."


def recorded_runs(ctx):
    """`_evidence_io.read_rows` over the ledger and the records of the plan
    this lookup was handed - `ctx["manifest"]`, never the one the config
    names, which in a project holding two plans is the other one."""
    return _evio.read_rows(ctx["project"], ctx["config"],
                           manifest_path=absolute_manifest(ctx["project"],
                                                           ctx["manifest"]))


def absolute_manifest(project, manifest, path=os.path):
    """`manifest` (spelled with `/`, as the plan records it) under `project`,
    in one separator style: joined alone, a Windows project would print
    `C:\\p\\docs/audit/audit-plan.json`, half of each. `path` is the path
    module to spell it with, so a test can ask for the Windows shape anywhere."""
    return path.normpath(path.join(project, manifest))


def submit_command(ctx, node_id, role, tail="", in_tree=False):
    """The resolved `drive-phase.py submit` an agent's last act runs, as a
    fenced block carrying the return on stdin in a quoted heredoc, the fence
    the last line. A task in a tree of its own gets the phase tree's manifest
    spelled absolutely, and a line before the block saying the command runs
    from the project: its own tree holds a committed copy of the relative
    path, with the task still pending."""
    manifest = ctx["manifest"]
    if in_tree:
        manifest = absolute_manifest(ctx["project"], manifest)
    block = []
    if in_tree:
        block.append("Run this command from the project (%s), not from your "
                     "tree: the plan it files against is the project's."
                     % (ctx["project"],))
    block += [
        "```sh",
        "%s submit %s --role %s %s --project-dir %s%s <<'%s'" % (
            _script(ctx, "governance/drive-phase.py"), node_id, role,
            manifest, ctx["project"], tail, RETURN_DELIMITER),
        "<the return object, as JSON>",
        RETURN_DELIMITER,
        "```"]
    return "\n".join(block)


def _top(ctx):
    """The checkout's top for the brief's git root - where every diff below
    runs, so its pathspecs and its output share one base with the pair. The
    configured root is not always that top (a member project with no
    `gitRoot` set); when git cannot say, the configured root is kept and the
    git call that follows reports why it failed."""
    return hooks_config().checkout_top(ctx["gitRoot"]) or ctx["gitRoot"]


def _git_specs(ctx, files, top):
    """`files` as pathspecs read from `top` - each declared entry
    `_config.plan_to_git` places inside the checkout, its `:line` suffix
    dropped; an entry outside the checkout has no change git could list."""
    hc = hooks_config()
    specs = [hc.plan_to_git(_vocab._strip_line_suffix(f), top, ctx["project"])
             for f in files or [] if isinstance(f, str)]
    return [s for s in specs if s is not None]


# Opens `_diff_lines`' list of new files, which `named_split` reads back.
UNTRACKED_LEAD = ("Untracked declared files, which the diff above does not "
                  "show - read them whole: ")


# The most of one untracked file the names split reads. A longer file is named
# as unread, never split on its head: the part left out may spell the name.
UNTRACKED_READ_BYTES = 400000


def _untracked_reading(new):
    """`(texts, unread)` of `_diff_read`'s `(plan path, disk path)` pairs: the
    text of each file read, and each other one as its path and why. Only a
    regular file is opened - git's content for a link is where it points, not
    what is there. A text comes back with "\r\n" normalised to "\n": the names
    split reads lines, so a line's ending is not content."""
    texts, unread = [], []
    for path, disk in new:
        if os.path.islink(disk) or not os.path.isfile(disk):
            unread.append("%s (not a regular file)" % (path,))
            continue
        try:
            with open(disk, "rb") as fh:
                data = fh.read(UNTRACKED_READ_BYTES + 1)
            if len(data) > UNTRACKED_READ_BYTES:
                unread.append("%s (longer than the %d bytes read)"
                              % (path, UNTRACKED_READ_BYTES))
            elif b"\0" in data:
                unread.append("%s (binary)" % (path,))
            else:
                texts.append(data.decode("utf-8").replace("\r\n", "\n"))
        except UnicodeDecodeError:
            unread.append("%s (not UTF-8)" % (path,))
        except OSError as exc:
            unread.append("%s (%s)" % (path, type(exc).__name__))
    return texts, unread


def _diff_lines(ctx, files, tree=None, base=None):
    """`_diff_read`'s lines alone."""
    return _diff_read(ctx, files, tree, base)[0]


# The most bytes of a diff read with each changed function whole that a
# session's brief carries. Past it the hunks fall back to git's three lines of
# context, and the section says so: a function-context diff of a large change
# is the whole of every file it touches, which a first message cannot hold.
FUNCTION_CONTEXT_BYTES = 120000


def _diff_read(ctx, files, tree=None, base=None, function_context=False,
               exclude=()):
    """`(lines, new)`. `lines` is the change to `files`, read from git, or why
    it is not: the phase tree's against HEAD, or - for a wave member, whose
    bytes are in its own tree until the driver integrates them - `tree`'s
    against `base`. `tree` is a checkout of the same repository, so the offset
    from its top to the project is the phase tree's and one set of pathspecs
    serves both. `new` is `(plan path, disk path)` of each untracked declared
    file, in the checkout the diff was read in.

    `function_context` reads the hunks with each changed function whole
    (`git diff --function-context`), up to `FUNCTION_CONTEXT_BYTES`; a longer
    one is read again as the plain diff, with a sentence after it saying why.
    Whatever reads the diff for what it CHANGED reads the plain one: whole
    functions put unchanged lines in the hunks.

    `exclude` is git paths, as `_generated_split` names them, left out of the
    diff and of the untracked list: their bytes are summarised, never shown."""
    hc = hooks_config()
    top = _top(ctx)
    declared = _git_specs(ctx, files, top)
    paths = declared + (_exclude_specs(exclude) if declared else [])
    where, against = (tree, base) if tree else (top, "HEAD")
    flag = "--function-context " if function_context else ""
    command = "git %sdiff %s%s -- %s" % ("-C %s " % (tree,) if tree else "",
                                         flag, against, " ".join(paths))
    if not declared:
        return (["`%s`: no declared file lies inside the checkout, so there "
                 "is no change git could list." % (command,)], [])
    try:
        flags = ["--function-context"] if function_context else []
        done = subprocess.run(["git", "-C", where, "diff"] + flags
                              + [against, "--"] + paths,
                              stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, timeout=60)
        fallback = (function_context and done.returncode == 0
                    and len(done.stdout) > FUNCTION_CONTEXT_BYTES)
        if fallback:
            held_bytes = len(done.stdout)
            command = command.replace(" --function-context", "")
            done = subprocess.run(["git", "-C", where, "diff", against, "--"]
                                  + paths, stdout=subprocess.PIPE,
                                  stderr=subprocess.PIPE, timeout=60)
        # `--full-name` prints from the checkout's top, as `diff` reads.
        untracked = subprocess.run(
            ["git", "-C", where, "ls-files", "-z", "--others", "--full-name",
             "--exclude-standard", "--"] + paths,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=60)
    except (OSError, subprocess.SubprocessError) as exc:
        return (["`%s` could not be run here (%s); run it yourself."
                 % (command, exc)], [])
    if done.returncode != 0:
        return (["`%s` exited %d here (%s); run it yourself."
                 % (command, done.returncode,
                    _excerpt.excerpt(done.stderr.decode("utf-8", "replace")))],
                [])
    lines = ["`%s`:" % (command,), "```diff",
             done.stdout.decode("utf-8", "replace").rstrip("\n") or "(empty)",
             "```"]
    if fallback:
        lines.append(
            "The hunks carry git's three lines of context, not each changed "
            "function whole: the diff with function context is %d bytes, past "
            "the %d-byte bound a session's brief holds. Open a changed "
            "function in the tree when you need it whole."
            % (held_bytes, FUNCTION_CONTEXT_BYTES))
    new = [(hc.git_to_plan(p, top, ctx["project"]), os.path.join(where, p))
           for p in untracked.stdout.decode("utf-8", "replace").split("\0")
           if p]
    if new:
        lines.append(UNTRACKED_LEAD + ", ".join(path for path, _disk in new))
    return lines, new


# --- generated files: summarised, never shown as a diff ---

# The most bytes one declared file's plain diff may hold before the brief
# summarises the file instead of printing its hunks. A re-rendered page is one
# changed line of a megabyte, and the whole of it in a first message is a review
# that spends its budget reading it. The follower owners and `.gitattributes`
# name a file generated before its size is asked; this is the backstop for one
# neither names.
GENERATED_DIFF_BYTES = 60000

GENERATED_TITLE = "Generated files"


def _exclude_specs(paths):
    """`paths` (as git spells them from the checkout's top) as pathspecs that
    leave each out, literally: a name holding `*` is a name, not a pattern."""
    return [":(exclude,literal)%s" % (p,) for p in paths]


def _git_stdout(where, argv):
    """The stdout of `git -C where <argv>`, or None when git could not run or
    exited non-zero. None is not an empty answer: the callers below read it as
    "not asked", and the diff that follows them reports git's own failure."""
    try:
        done = subprocess.run(["git", "-C", where] + argv,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              timeout=60)
    except (OSError, subprocess.SubprocessError):
        return None
    return done.stdout if done.returncode == 0 else None


def _numstat(where, before, after, specs):
    """`{path: (added, deleted)}` of `git diff --numstat` between `before` and
    `after` (the working tree when None) over `specs`; a binary file's counts
    are `(None, None)`. None when git could not be asked."""
    out = _git_stdout(where, ["diff", "--numstat", "-z", "--no-renames",
                              before] + ([after] if after else [])
                      + ["--"] + specs)
    if out is None:
        return None
    rows = {}
    for record in out.decode("utf-8", "replace").split("\0"):
        parts = record.split("\t", 2)
        if len(parts) == 3:
            added, deleted, path = parts
            rows[path] = ((int(added), int(deleted))
                          if added.isdigit() and deleted.isdigit()
                          else (None, None))
    return rows


def _attribute_marked(where, paths):
    """The `paths` `.gitattributes` marks generated (`generated` or
    `linguist-generated` set) or `-diff`, as `git check-attr` answers for them
    in `where`."""
    out = _git_stdout(where, ["check-attr", "-z", "diff", "generated",
                              "linguist-generated", "--"] + list(paths))
    if out is None:
        return set()
    cells = out.decode("utf-8", "replace").split("\0")
    marked = set()
    for path, attr, value in zip(cells[0::3], cells[1::3], cells[2::3]):
        if ((attr == "diff" and value == "unset")
                or (attr != "diff" and value in ("set", "true"))):
            marked.add(path)
    return marked


def _diff_sizes(where, before, after, paths):
    """`{path: bytes}` of each file's own plain diff between `before` and
    `after`, read as one diff and cut at its file headers. A file whose header
    git quotes is left out: it is measured by nothing, so no bound applies."""
    if not paths:
        return {}
    out = _git_stdout(where, ["-c", "core.quotepath=false", "diff",
                              "--no-renames", before]
                      + ([after] if after else [])
                      + ["--"] + [":(literal)%s" % (p,) for p in paths])
    sizes, path = {}, None
    for line in (out or b"").splitlines(True):
        if line.startswith(b"diff --git "):
            # `a/X b/X`, no renames: X twice. A quoted header is no such pair.
            rest = line[len(b"diff --git a/"):].rstrip(b"\r\n")
            half = (len(rest) - 3) // 2
            pair = (line.startswith(b"diff --git a/") and half > 0
                    and rest == rest[:half] + b" b/" + rest[:half])
            path = rest[:half].decode("utf-8", "replace") if pair else None
        if path is not None:
            sizes[path] = sizes.get(path, 0) + len(line)
    return sizes


def _blob_bytes(where, ref, path):
    """The bytes of `path` as `ref` holds it, or None when it holds none."""
    out = _git_stdout(where, ["cat-file", "-s", "%s:%s" % (ref, path)])
    text = (out or b"").strip()
    return int(text) if text.isdigit() else None


def _disk_bytes(where, path):
    """The bytes of `path` in the working tree, or None when it is no file."""
    try:
        return os.path.getsize(os.path.join(where, path))
    except OSError:
        return None


def _generated_in(ctx, where, before, after, specs):
    """The declared files under `specs` whose bytes a brief summarises, each
    `{path, plan, reason, owner, recipe, diffBytes, before, after, lines}` in path
    order. `reason` is `owner` (a follower owner claims it,
    `_evidence_io.claimed_followers`, the integration's own reading), `attribute`
    (`.gitattributes`) or `bound` (its plain diff passes `GENERATED_DIFF_BYTES`);
    the first that holds. `after` None reads the working tree, where an
    untracked file is a candidate too. Empty when git could not be asked: the
    diff read beside this reports that failure itself."""
    stat = _numstat(where, before, after, specs)
    if stat is None:
        return []
    new = []
    if after is None:
        listed = _git_stdout(where, ["ls-files", "-z", "--others",
                                     "--full-name", "--exclude-standard",
                                     "--"] + specs)
        new = [p for p in (listed or b"").decode("utf-8", "replace").split("\0")
               if p]
    candidates = sorted(set(stat) | set(new))
    if not candidates:
        return []
    claims = dict((r["path"], r)
                  for r in _evio.claimed_followers(where, candidates))
    marked = _attribute_marked(where, candidates)
    sizes = _diff_sizes(where, before, after,
                        [p for p in candidates if p in stat
                         and p not in claims and p not in marked])
    found, top, hc = [], _top(ctx), hooks_config()
    for path in candidates:
        if path in claims:
            reason = "owner"
        elif path in marked:
            reason = "attribute"
        elif sizes.get(path, 0) > GENERATED_DIFF_BYTES:
            reason = "bound"
        else:
            continue
        found.append({
            "path": path, "reason": reason,
            "plan": hc.git_to_plan(path, top, ctx["project"]) or path,
            "owner": (claims.get(path) or {}).get("owner"),
            "recipe": (claims.get(path) or {}).get("recipe"),
            "diffBytes": sizes.get(path),
            "before": _blob_bytes(where, before, path),
            "after": (_blob_bytes(where, after, path) if after
                      else _disk_bytes(where, path)),
            "lines": stat.get(path)})
    return found


def _generated_split(ctx, files, tree=None, base=None):
    """`_generated_in` over the change `_diff_read` reads for the same
    arguments: the phase tree's against HEAD, or `tree`'s against `base`."""
    top = _top(ctx)
    specs = _git_specs(ctx, files, top)
    if not specs:
        return []
    where, before = (tree, base) if tree else (top, "HEAD")
    return _generated_in(ctx, where, before, None, specs)


def _bytes_said(count):
    return "absent" if count is None else "%d bytes" % (count,)


def _generated_how(entry):
    """How a generated file is regenerated - or why it is summarised when no
    one regenerates it. The absence of a recipe is stated, never filled."""
    if entry["reason"] == "bound":
        return "its diff is %d bytes, past the bound" % (entry["diffBytes"],)
    if entry["reason"] == "attribute":
        return ("no recipe on record (.gitattributes marks it generated or "
                "-diff)")
    if entry["recipe"]:
        return "regenerated by `%s` (owner `%s`)" % (entry["recipe"],
                                                     entry["owner"])
    return "no recipe on record (claimed by owner `%s`)" % (entry["owner"],)


def _generated_lines(found):
    """The body of the `Generated files` section, or [] when none is
    summarised: a sentence saying what these lines stand in for, then one line
    per file - its path, bytes before and after, lines changed, and how it is
    regenerated."""
    if not found:
        return []
    lines = ["These declared files are summarised, not shown: their bytes are "
             "not in the diff above (a file is summarised when a follower "
             "owner or .gitattributes names it generated, or when its diff "
             "alone passes %d bytes). Open one in the tree when you need a "
             "part of it." % (GENERATED_DIFF_BYTES,)]
    for entry in found:
        counts = entry["lines"]
        if counts is None:
            changed = "untracked, lines not counted"
        elif counts[0] is None:
            changed = "binary, lines not counted"
        else:
            changed = "%d lines changed" % (counts[0] + counts[1],)
        lines.append("- `%s`: %s before, %s after, %s; %s" % (
            entry["plan"], _bytes_said(entry["before"]), _bytes_said(entry["after"]), changed,
            _generated_how(entry)))
    return lines


# Process bookkeeping, never code the reviewer judges: every diff this module
# computes for a phase brief leaves the project's docs/audit out, which
# `_diff_lines` itself does not need because a task-mode brief never spans more
# than one task.
DOCS_AUDIT = "docs/audit"


def _docs_audit_exclude(ctx, top):
    """The exclusion pathspec for the project's docs/audit, spelled from
    `top` - none when the checkout does not hold it, since a diff there
    cannot list it."""
    spec = hooks_config().plan_to_git(DOCS_AUDIT, top, ctx["project"])
    return [] if spec is None else [":(exclude)%s" % (spec,)]


# git's own hash for the empty tree, the same on every repository - the `against`
# side for a commit with no parent (a fixture's own root commit).
_EMPTY_TREE_SHA = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"


def _task_commit_diff_lines(ctx, commit, files):
    """One owed task's own diff, computed once here instead of left as an
    instruction the reviewer re-derives: `commit`'s content restricted to
    `files`, docs/audit excluded. This is `git show <commit> -- <files>`'s
    patch half without its commit-message header, so concatenating every
    listed task's own diff, in order, equals one `git diff <base> <head>`
    over the union of their files - `commit`'s parent (or the empty tree for
    a root commit) against `commit` is the same comparison `git show` makes."""
    top = _top(ctx)
    paths = _git_specs(ctx, files, top)
    command = ("git show %s -- %s" % (commit, " ".join(paths)) if paths
              else "git show %s" % (commit,))
    if not paths and any(isinstance(f, str) for f in files or []):
        # An empty pathspec would widen the diff to the whole commit.
        return ["diff (%s): no declared file lies inside the checkout, so the "
                "commit holds no change to them." % (command,)]
    parent = "%s^" % (commit,)
    has_parent = subprocess.run(
        ["git", "-C", top, "rev-parse", "--verify", "--quiet",
         parent], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        timeout=60).returncode == 0
    against = parent if has_parent else _EMPTY_TREE_SHA
    docs_out = _docs_audit_exclude(ctx, top)
    generated = _generated_in(ctx, top, against, commit, paths + docs_out)
    try:
        done = subprocess.run(
            ["git", "-C", top, "diff", against, commit, "--"]
            + paths + docs_out
            + _exclude_specs([g["path"] for g in generated]),
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=60)
    except (OSError, subprocess.SubprocessError) as exc:
        return ["`%s` could not be run here (%s); run it yourself." % (command, exc)]
    if done.returncode != 0:
        return ["`%s` exited %d here (%s); run it yourself."
                % (command, done.returncode,
                   _excerpt.excerpt(done.stderr.decode("utf-8", "replace")))]
    out = done.stdout.decode("utf-8", "replace").rstrip("\n")
    shown = ["diff (%s, docs/audit excluded) - computed once, not re-derived:"
             % (command,), "```diff", out or "(empty)", "```"]
    if generated:
        shown += ["%s:" % (GENERATED_TITLE,)] + _generated_lines(generated)
    return shown


def _phase_diff_paths(ctx, base, head):
    """Every path `git diff <base> <head>` names, docs/audit excluded - or
    `(None, why)` when it could not be read."""
    top = _top(ctx)
    exclude = _docs_audit_exclude(ctx, top)
    command = "git diff --name-only %s %s -- %s" % (base, head,
                                                     " ".join(exclude))
    try:
        done = subprocess.run(
            ["git", "-C", top, "diff", "--name-only", base, head,
             "--"] + exclude,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=60)
    except (OSError, subprocess.SubprocessError) as exc:
        return None, "`%s` could not be run here (%s)." % (command, exc)
    if done.returncode != 0:
        return None, "`%s` exited %d (%s)." % (
            command, done.returncode,
            _excerpt.excerpt(done.stderr.decode("utf-8", "replace")))
    # git names these from the checkout's top, a task declares its files from
    # the project: one base, or a nested project's declared file reads as an
    # outside path and a checkout-root file of the same name reads as covered.
    hc = hooks_config()
    return [hc.git_to_plan(p, top, ctx["project"])
            for p in done.stdout.decode("utf-8", "replace").splitlines()
            if p], None


def _phase_scope_lines(ctx, phase, head):
    """The phase diff's whole path list and, named as such, every path it
    changed that no task in the phase declares - the scope no per-task diff
    can show, because each of those only ever reads one task's own files."""
    base = phase.get("baseRef")
    if not base:
        return ["Not computed: phase.baseRef is absent, so the phase's whole "
                "diff path list cannot be read."]
    if not head:
        return ["Not computed: the head could not be read."]
    paths, why = _phase_diff_paths(ctx, base, head)
    if why:
        return ["Not computed: %s" % (why,)]
    declared = set()
    for t in phase.get("tasks") or []:
        if isinstance(t, dict):
            declared.update(_vocab._strip_line_suffix(f)
                            for f in (t.get("files") or [])
                            if isinstance(f, str))
    outside = [p for p in paths if p not in declared]
    return (["Phase diff paths (git diff %s %s, docs/audit excluded):"
            % (base, head)]
            + (["- %s" % (p,) for p in paths] or ["none"])
            + ["Paths outside every task's declared files:"]
            + (["- %s" % (p,) for p in outside] or ["none"]))


def _filed_obj(text):
    """The executor's filed return as a dict, parsed once - `{}` when none is
    filed yet or the text on record does not parse as a JSON object, so a
    caller reading `testsAdded` off it gets an absent value rather than a
    raise. Never printed itself: the brief prints `text` AS FILED."""
    if not isinstance(text, str) or not text.strip():
        return {}
    try:
        obj = json.loads(text)
    except ValueError:
        return {}
    return obj if isinstance(obj, dict) else {}


# Probe 2 (24 reviewer runs, Opus/Sonnet/Haiku, over a real P5.3 brief
# section): the brief as filed, task text first with the claim labelled, and
# the claim hidden, each found 0/3 `diverges`; only a rule asking the reviewer
# to quote each clause worked, 3/3 on all three models. Computed here rather
# than added to `agents/audit-reviewer.md` - that file is already within a few
# bytes of `measure-context.py --gate`'s ceiling, and this text is per-brief,
# not loaded on every reviewer start.
CLAUSE_QUOTING_LINES = [
    "Quote each clause of the task's own title and description (below, "
    "labelled `## Task`) and judge the diff against THAT clause - never against the "
    "executor's restatement or its test titles. A scope difference between "
    "a clause and the diff is `diverges`, quoted both sides, even when the "
    "executor's own note agrees with its narrowed scope.",
    "Answer two things, not one: does the diff do what the clause asked, "
    "and separately, does the executor's claim (labelled `## Claim under "
    "review` below) describe the diff in front of you - `intent.note` "
    "quotes both.",
    "A finding whose `issue` contradicts a task clause is floored at `med` "
    "before it can file as `low`, but only by its spelling: start the issue "
    'with "%s" (the drive\'s `floor_contradicted_clause` matches that text '
    "and nothing else) - do not file it low yourself."
    % (_fr._CONTRADICTED_CLAUSE_MARKER,)]


# The per-task reviewer's edge probe, a section of its own after the intent
# question. A review that graded the diff only against what the tests named
# passed a change that deadlocked on a cycle through its own input, which a
# plain session had handled; the severities are the ones the drive routes on
# (a med or higher sends the task back to its writer).
EDGE_PROBE_TITLE = "The edges the change creates"
EDGE_PROBE_LINES = (
    "Go through the description clause by clause against the diff: a clause "
    "the diff leaves undone is a finding, its issue opening with the marker "
    "above.",
    "Then probe, by reading, the edges the change itself creates - not only "
    "those its tests name: a cycle (a thing waiting on itself, directly or "
    "through another), empty and duplicate input, each state the change must "
    "refuse. Each one mishandled is a finding with its file:line: med when it "
    "yields a wrong result, a hang or a crash, low when only its test is "
    "missing.")


# The per-task reviewer's run of the change from outside its tests, a section
# of its own after the edge probe. A reviewer that checked every clause against
# the diff and probed the changed function passed a fix that held only inside
# its test's chdir; the writer is told the same class in `ENTRY_POINT_RULE`.
# The runs it asks for happen in the sandbox `run-agent-session.py` makes for a
# task-review session and names under `SANDBOX_TITLE` at the end of the prompt
# (`build_sandbox`, `sandbox_section` there): a copy with a repository of its
# own, because a copy the reviewer made itself kept the tree's link into the
# real repository and a commit there moved the task's branch. A brief read by
# path has no sandbox behind it, so it asks for no run (`ENTRY_POINT_READ_LINES`).
ENTRY_POINT_REVIEW_TITLE = "Outside the test's environment"
# Mirror of `run-agent-session.SANDBOX_TITLE`; pinned equal by a case.
SANDBOX_TITLE = "The sandbox"
_ENTRY_POINT_MASKING = (
    "Read each new or changed test for environment masking: a chdir into its "
    "fixture, a patched global or function the production path does not "
    "have, a stub replacing the code under change. Each is a finding with its "
    "file:line - med when the behaviour does not hold without it, low "
    "otherwise.")
ENTRY_POINT_REVIEW_LINES = (
    "For each behaviour the diff changes, run it through its real entry point "
    "(the verb, CLI or hook a user or caller runs) from a context the tests "
    "did not set up - another working directory, the project given by flag, "
    "a path with a space - in the sandbox `## %s` names at the end of this "
    "prompt, never the tree. A fix that does not hold there is a med finding "
    "quoting the command and what it printed." % (SANDBOX_TITLE,),
    _ENTRY_POINT_MASKING)
ENTRY_POINT_READ_LINES = (
    "No sandbox is made for a brief read by path, so run no entry point: judge "
    "by reading whether each behaviour the diff changes holds from a context "
    "the tests did not set up - another working directory, the project given "
    "by flag, a path with a space - and file one that cannot as a med finding "
    "with its file:line.",
    _ENTRY_POINT_MASKING)


def _filed_gaps(task, filed):
    """The tests.add gaps a filed return carries: the drive's own reading
    (`testsAddGaps`, written at `submit` against the labels the suite printed)
    when the return holds one, else the binding alone - what a return filed
    before the drive wrote that field can still be graded on."""
    held = filed.get(_fr.GAPS_FIELD)
    if isinstance(held, list):
        return [str(g) for g in held]
    return _fr.case_binding_gaps(task, filed.get(_fr.CASES_FIELD), None)


def _filed_unchecked(filed):
    """The `tests.add` entries a filed return records as never compared with a
    printed label (`testsAddUnchecked`, written at `submit`), or [] for a return
    that holds none - one filed before the field, or one whose submit graded
    every entry."""
    held = filed.get(_fr.UNCHECKED_FIELD)
    return [str(g) for g in held] if isinstance(held, list) else []


def _step_ran_suite(row, suite, commands):
    """The first step of the recorded run `row` known to have run `suite`, or
    None - also for a row that is None, which says nothing ran it. A step ran
    it when the row says so (`step_runs_suite`) or when the gate entry the step
    is (`commands`, `{step name: command}`) names the suite's path: the step
    then ran that command, whatever exit it recorded."""
    return next((st for st in (row or {}).get("steps") or []
                 if _evio.step_runs_suite(st, suite)
                 or _fr.names_path(commands.get(st.get("name")) or "", suite)),
                None)


def _unchecked_lines(task, unchecked, row, commands):
    """The review lines for the ids the submit never compared with a printed
    label. An id whose suite a step of the recorded gate run `row` ran is told
    apart from one nothing ran: the step's own exit is that suite's result, and
    the writer's submit not running it leaves nothing for the reviewer to run.
    The wording of an id no step ran is the submit's own."""
    ran, rest = [], []
    for sentence in unchecked:
        suite = _fr.unchecked_suite(task, sentence)
        step = _step_ran_suite(row, suite, commands) if suite else None
        if step is None:
            rest.append(sentence)
        else:
            ran.append("%s - the writer's submit did not run `%s`; gate step "
                       "%s ran it (exit %s)" % (
                           sentence.split(" - not checked", 1)[0], suite,
                           step.get("name"), step.get("exit")))
    lines = []
    if rest:
        lines += ["Ids the drive never compared with a printed label (the "
                  "submit's command did not run their suite - neither passed "
                  "nor failed, so verify them yourself):"] + (
            ["- %s" % (u,) for u in rest])
    if ran:
        lines += ["Ids the drive never compared with a printed label, whose "
                  "suite a recorded gate step ran (that step's exit is the "
                  "suite's result; the ids were not matched to its labels):"] + (
            ["- %s" % (u,) for u in ran])
    return lines


def _tests_add_review_lines(task, filed, per_task=False, row=None,
                            commands=None):
    """`tests.add`, the gaps the drive already named before any reviewer runs
    (`filed` is the executor's return as an object), and the two questions (4)
    asks of every declared test:
    can it fail on the unfixed code, and does it reach a real external
    service or side effect rather than a stub. Measured on the testbed with
    the same model: the plugin's executors alone shipped a lazy-load test
    that could not fail, an e2e that sent real mail, and a race asserting
    state the SSR HTML already had - none of the three a plain session
    shipped.

    `per_task` adds a third question for the per-task reviewer alone: does
    each test have the shape the writer was told, asked in the writer's own
    words (`test_shape_lines`) so the two never read different rules. The
    phase sign-off brief calls this without it, since its questions are
    `PER_TASK_QUESTIONS` and nothing else.

    `row` is the ledger row of the task's recorded gate run, when the caller
    read it, and `commands` the `{step name: command}` of the task's gate: an
    unchecked id is then worded by whether one of the row's steps ran the
    suite."""
    tests = task.get("tests") or {}
    add = [str(a) for a in tests.get("add") or []]
    gaps = _filed_gaps(task, filed)
    lines = ["tests.add:"] + (["- %s" % (a,) for a in add] or ["- none"])
    if gaps:
        lines += ["Declared with no filed counterpart (named by the drive, "
                 "before you run - not yours to re-derive):"] + (
            ["- %s" % (g,) for g in gaps])
    lines += _unchecked_lines(task, _filed_unchecked(filed), row, commands or {})
    if add:
        lines += ["Per declared test, ask: (1) can it fail on the unfixed "
                 "code - read the executor's `redFirst` word and basis, or "
                 "say it was never seen red; (2) does it reach a real "
                 "external service or side effect (mail, payment, network) "
                 "rather than a stub - name its file:line if it does."]
    shape = test_shape_lines(task) if per_task else []
    if shape:
        lines += [TEST_SHAPE_ASK] + shape
    return lines


# --- the names the task text spells ------------------------------------------
TASK_NAMES_TITLE = "Names the task text spells"
_GIT_HEADER = re.compile(r"^diff --git (\S+) (\S+)$")
# Opens the names section's list of untracked files whose text it did not read.
UNREAD_LEAD = ("Not read as text, so no name counts as spelled inside them - "
               "check them before answering an unchanged name: ")


def _diff_reading(body):
    """`(paths, changed)` of one unified diff: the paths its file headers name,
    and its added and removed lines. Header and context lines are neither."""
    paths, changed, in_hunk = [], [], False
    for line in body.split("\n"):
        header = _GIT_HEADER.match(line)
        if header:
            paths += header.groups()
            in_hunk = False
        elif line.startswith("@@"):
            in_hunk = True
        elif in_hunk and line.startswith(("+", "-")):
            changed.append(line[1:])
    return paths, changed


def _mentions(name, paths, changed):
    """Whether `name` is a path the change touches, or stands whole - not
    inside a longer word - on one of the `changed` lines."""
    if any(p == name or p.endswith("/" + name) for p in paths):
        return True
    pattern = re.compile("%s%s%s" % (
        r"(?<!\w)" if re.match(r"\w", name) else "", re.escape(name),
        r"(?!\w)" if re.search(r"\w$", name) else ""))
    return any(pattern.search(line) for line in changed)


def named_split(text, diff_lines, new_texts=()):
    """`(names, mentioned)`: the names `text` spells, and those of them the
    change spells - in the diff in `_diff_lines`' output, or anywhere in
    `new_texts`, the untracked files' text, where every line is a new one.
    `mentioned` is None when that output holds no diff - not read is not the
    same answer as left unchanged."""
    names = _reuse.text_names(text)
    if "```diff" not in diff_lines:
        return names, None
    paths, changed = _diff_reading(diff_lines[diff_lines.index("```diff") + 1])
    for line in diff_lines:
        if line.startswith(UNTRACKED_LEAD):
            paths += line[len(UNTRACKED_LEAD):].split(", ")
    for body in new_texts:
        changed += body.split("\n")
    return names, [n for n in names if _mentions(n, paths, changed)]


def _task_names_lines(task, diff_lines, new):
    """What the task reviewer answers first: the task text's names the change
    does not spell, and the contracts on the changed path. `new` is
    `_diff_read`'s untracked files."""
    texts, unread = _untracked_reading(new)
    names, mentioned = named_split(task.get("description"), diff_lines, texts)
    if not names:
        lines = ["The task text spells no backticked identifier or path, so "
                 "there are no names to split."]
    elif mentioned is None:
        lines = ["The diff could not be read here (see '## The diff'), so the "
                 "names are not split - run it and split them yourself:"]
        lines += ["- `%s`" % (n,) for n in names]
    else:
        unchanged = [n for n in names if n not in mentioned]
        lines = ["Split over the change to the declared files: a name is "
                 "changed when an added or removed line of the diff below, or "
                 "any line of an untracked declared file, mentions it, or it "
                 "is a changed or untracked file's path."]
        if unread:
            lines += [UNREAD_LEAD + ", ".join(unread)]
        for label, group in (("changed", mentioned), ("unchanged", unchanged)):
            lines += ["%s:%s" % (label, "" if group else " none")]
            lines += ["- `%s`" % (n,) for n in group]
        if unchanged:
            lines += ["Answer each unchanged name in `intent.note`. It makes "
                      "`intent.answer` `diverges` unless the task text says to "
                      "keep it (quote those words), or the change reaches it on "
                      "lines that do not spell it (cite them)."]
    return lines + [
        "Then: which existing contracts sit on the changed path - a default, a "
        "flag, a hand-over such as `auto`, a test pinning a string in a changed "
        "line, a dependant listed under '## %s' - and does the diff keep each? "
        "No script checks these answers; your return is the only check."
        % (DEPENDANTS_TITLE,)]


# How many failing names of one step the reviewer's brief lists; the row keeps
# at most `_evio.MAX_FAILING` of them, and a longer list says how many it cut.
GATE_RUN_FAILING_SHOWN = 5
UNRUN_SUITES_TITLE = "Suites no gate step runs"
UNRUN_SUITES_LEAD = "Named by no gate step, so nothing ran them before you:"


def _step_detail_lines(step):
    """The lines of one recorded step in the reviewer's brief: its result, the
    count of checks it ran when the row knows it, the mutes that excused it,
    and the names it recorded as failing with the basis that says where they
    came from."""
    text = "- %s" % (_step_result(step),)
    if isinstance(step.get("ran"), int):
        text += ", ran %d" % (step["ran"],)
    lines = [text]
    mutes = [m for m in step.get("muted") or [] if isinstance(m, dict)]
    if step.get("muted"):
        lines.append("  muted (a known failure the run excused): %s" % (
            "; ".join("%s (%s, until %s)" % (m.get("test"), m.get("bugId"),
                                             m.get("until")) for m in mutes)
            or "the row names no test"))
    failing = [str(f) for f in step.get("failing") or []]
    if failing:
        lines.append("  failing (%s): %s%s" % (
            step.get("failingBasis") or "the row records no basis",
            "; ".join(failing[:GATE_RUN_FAILING_SHOWN]),
            "; and %d more" % (len(failing) - GATE_RUN_FAILING_SHOWN,)
            if len(failing) > GATE_RUN_FAILING_SHOWN else ""))
    return lines


def _recorded_run(ctx, recorded):
    """`(lines, row)`: the reviewer's 'The recorded gate run' section for a
    task whose `testEvidence` is `recorded`, and the ledger row of that run
    (None when there is none to read). The first line is the run's identity as
    the task records it; the lines after it are the row's own steps, or the
    reason there are none to show - a step list that is absent is never
    worded as a run that had no step."""
    if not recorded:
        return (["No run is recorded for this task (no task.testEvidence) - "
                 "read that as absent, not as passed."], None)
    head = ("runId %s, status %s, at %s (task.testEvidence)"
            % (recorded.get("runId"), recorded.get("status"), recorded.get("at")))
    try:
        rows = recorded_runs(ctx)["rows"]
    except Exception as exc:                                   # noqa: BLE001
        return ([head, "Per-step results are not known: the evidence ledger "
                 "could not be read (%s)." % (str(exc) or exc.__class__.__name__,)],
                None)
    row = _evio.row_by_run(rows, recorded.get("runId"))
    if row is None:
        return ([head, "Per-step results are not known: no ledger row carries "
                 "that runId."], None)
    steps = [s for s in row.get("steps") or [] if isinstance(s, dict)]
    if not steps:
        return [head, "The row of that run records no step."], row
    lines = [head, "Per step, as the row of that run records it:"]
    for step in steps:
        lines += _step_detail_lines(step)
    return lines, row


def _changed_suite_paths(ctx, diff_lines, new, tree=None):
    """The suites the change touches, spelled from the project: the files of
    the diff `diff_lines` holds that still exist (the diff reads only the
    task's declared files, and its paths are the checkout's, read in `tree`
    for a wave member) and the untracked declared files `new`, those
    `_manifest_phases.is_suite_path` reads as suites."""
    top = _top(ctx)
    offset = posixpath.relpath(ctx["project"].replace(os.sep, "/"),
                               top.replace(os.sep, "/"))
    seen = []
    if "```diff" in diff_lines:
        for git_path in _diff_reading(
                diff_lines[diff_lines.index("```diff") + 1])[0]:
            git_path = re.sub(r"^[ab]/", "", git_path)
            rel = posixpath.relpath(git_path, offset)
            if (not rel.startswith("../")
                    and os.path.exists(os.path.join(tree or top, git_path))):
                seen.append(rel)
    seen += [plan_path for plan_path, _disk in new]
    return [p for p in _unique(seen) if _phases.is_suite_path(p)]


def unrun_suite_lines(manifest, phase, task, ctx, diff_lines, new, tree=None):
    """The reviewer's section of suites no gate step runs: the writer prompt's
    own reading (`suite_plan`'s `none` entries, with the reason line each
    carries) asked over the task's `tests.add` and over the suites the diff
    changes - one reading, so the two readers cannot disagree about a suite.
    Empty when there is none, so the brief carries no heading for it."""
    added = [a for a in ((task.get("tests") or {}).get("add") or [])
             if isinstance(a, str)]
    held = set(_fr.tests_add_files(task))
    extra = [f for f in _changed_suite_paths(ctx, diff_lines, new, tree)
             if f not in held]
    asked = dict(task, tests=dict(task.get("tests") or {}, add=added + extra))
    plan = _suites.suite_plan(manifest, phase, asked, (), (), ctx["project"])
    reasons = _unique("- %s" % (e["reason"],) for e in plan["entries"]
                      if e["who"] == _suites.WHO_NONE)
    return [UNRUN_SUITES_LEAD] + reasons if reasons else []


# What the brief of a reviewer launched beside the task gate (`drive-phase.py`'s
# `brief_args` passes `--beside-gate`) says in place of the recorded run: the
# run it would name was taken over a tree this round replaced, or there is
# none, and the run measuring this tree has not ended. An absent input reads
# as `cannot-tell` to the reviewer, and a `cannot-tell` sends the task back,
# which would stop the very gate the review runs beside.
BESIDE_GATE_LINES = [
    "This task's gate is running beside this review, over the tree you are "
    "reading (`drive-phase.py review-beside`). Its verdict is deliberately not "
    "an input here, and no earlier run is printed: one was taken over a tree "
    "this round replaced. The drive reads the gate's verdict itself, and a red "
    "one decides whatever you return - so the gate run's absence is not a "
    "missing input: do not answer `cannot-tell` for it, and do not run the "
    "gate yourself."]


SKILLS_TITLE = "Skills as rule sources"
SKILLS_NONE_TITLE = "Skills resolved: none"


def skills_none_lines(task):
    """The reviewer brief's section for a task resolving no skill: an opted-out
    task is told it opted out, any other is told every level the resolver read,
    so an empty list is shown as read and empty rather than as nothing to say."""
    if _areas.skills_opted_out(task):
        return ["`task.skills` is null: this task opted out of every level, so "
                "no skill is a rule source for it."]
    return ["No skill resolved for this task. Levels read, in order: %s; none "
            "named a skill, so no skill is a rule source for it."
            % ("; ".join(_areas.SKILL_LEVELS),)]


def writer_skills_lines(skills):
    """The driven writer prompt's closing ask for the skills it applied, under
    the field the drive reads (`_fr.INVOKED_FIELD`); [] for a task resolving no
    skill, so an unskilled prompt keeps its bytes. The plain composition, the
    measured baseline, never carries it."""
    if not skills:
        return []
    return ["", "Skills resolved for this task: %s. Also give the object a %r "
            "list naming the ones you applied." % (", ".join(skills),
                                                   _fr.INVOKED_FIELD)]


def _skill_names(names):
    return [_areas.bare_skill(n) for n in names]


def skills_review_lines(skills, reading, claimed):
    """The reviewer brief's skills section: `skills`, the task's resolved list,
    as rule sources; the session runner's `reading` of the writer's session
    (`{"declared", "invoked", "why"}`, `invoked` None when the runner read no
    stream, the whole reading None when none was handed to the brief); and the
    writer's own `claimed` list cross-checked against it. A mismatch is shown
    for judgement and decides nothing; with no runner reading the claim is
    named as unchecked rather than taken as the record. [] when no skill
    resolves."""
    if not skills:
        return []
    lines = ["Rule sources: %s. A change breaking a rule one of these skills "
             "states is a finding: name the skill and the rule in its text."
             % (", ".join(skills),)]
    invoked = reading.get("invoked") if isinstance(reading, dict) else None
    if not isinstance(reading, dict):
        lines.append("The session runner's record of the writer's Skill tool "
                     "calls was not handed to this brief: which skills were "
                     "loaded is not established.")
    elif invoked is None:
        lines.append("The session runner recorded no reading of the writer's "
                     "Skill tool calls (declared: %s)%s." % (
                         ", ".join(reading.get("declared") or []) or "none",
                         ": %s" % (reading["why"],) if reading.get("why") else ""))
    else:
        declared = reading.get("declared") or []
        called = set(_skill_names(invoked))
        lines.append("The session runner's record of the writer's session: "
                     "declared %s; invoked through the Skill tool %s; never "
                     "invoked %s." % (
                         ", ".join(declared) or "none", ", ".join(invoked) or "none",
                         ", ".join(n for n in declared
                                   if _areas.bare_skill(n) not in called) or "none"))
    if not isinstance(claimed, list):
        lines.append("The writer's return names no %s." % (_fr.INVOKED_FIELD,))
        return lines
    said = [str(n) for n in claimed]
    if invoked is None:
        lines.append("The writer's return claims %s: %s - unchecked, with no "
                     "runner reading to check it against." % (
                         _fr.INVOKED_FIELD, ", ".join(said) or "none"))
        return lines
    called, told = set(_skill_names(invoked)), set(_skill_names(said))
    unbacked = [n for n in said if _areas.bare_skill(n) not in called]
    untold = [n for n in invoked if _areas.bare_skill(n) not in told]
    if not unbacked and not untold:
        lines.append("The writer's return claims %s: %s, matching the runner's "
                     "record." % (_fr.INVOKED_FIELD, ", ".join(said) or "none"))
        return lines
    lines.append("Discrepancy between the writer's %s and the runner's record "
                 "(shown for your judgement, not a failure by itself): claimed "
                 "but never invoked: %s; invoked but not claimed: %s." % (
                     _fr.INVOKED_FIELD, ", ".join(unbacked) or "none",
                     ", ".join(untold) or "none"))
    return lines


UNCHANGED_TITLE = "The declared work is unchanged"

# The most basis sentences the section lists: a task declaring many files still
# leaves the section a few lines, and the rest is counted rather than dropped.
UNCHANGED_BASIS_SHOWN = 8

UNCHANGED_QUESTION = (
    "The diff below is empty for that reason, so the intent question is: does "
    "what the task asked already hold at HEAD? Cite the file and the lines that "
    "show it - `matches` then means nothing was owed, and it stands on that "
    "evidence alone. If the intent does not hold there, the work was not done: "
    "answer `diverges` and name what is missing.")


def unchanged_review_lines(ctx, plan, phase, task, tree):
    """The reviewer brief's section for a task whose declared work carries no
    change since its start, as lines, or [] for any other reading - `changed`,
    `cannot-tell`, `no-declared-work`, or a journal read in part, so the start
    head is not known - which leave the brief as it is. The reading is
    `_scoped_commit.declared_change`'s, asked in the tree the review reads
    (`tree`, else the git root); its basis is what that reading says holds: each
    declared path's last commit before the start, a path absent then and now,
    and a commit another task landed."""
    rows = []
    if _journal_io.enabled(ctx["config"]):
        try:
            rows, unread = _journal_io.read_all_reporting(ctx["project"],
                                                          ctx["config"])
        except Exception:                                      # noqa: BLE001
            return []
        if unread:
            return []
    where = tree or ctx["gitRoot"]
    # A task tree is another checkout of the repository: the project's offset
    # from the top is the one the pathspecs of `_diff_read` already use there.
    project = (os.path.join(tree, os.path.relpath(ctx["project"], _top(ctx)))
               if tree else ctx["project"])
    reading = _scoped_commit.declared_change(
        project, where, plan, phase, task,
        start_head=_scoped_commit.start_head_of(rows, task))
    if reading["state"] != "unchanged":
        return []
    basis = _scoped_commit.unchanged_basis(reading)
    cut = len(basis) - UNCHANGED_BASIS_SHOWN
    return _section(UNCHANGED_TITLE, [
        "The task's declared work carries no change since the task started: no "
        "declared file differs from its state then, and no commit of this "
        "attempt changed one (read by git in %s)." % (where,),
        "Basis:"]
        + ["- %s" % (said,) for said in basis[:UNCHANGED_BASIS_SHOWN]]
        + (["- and %d more" % (cut,)] if cut > 0 else [])
        + ([] if basis else ["- git names no commit before the start for any "
                             "declared path"])
        + [UNCHANGED_QUESTION])


def compose_reviewer_brief(manifest, phase, task, ctx, filed, for_session,
                           beside_gate=False, skills_reading=None):
    """The task-mode reviewer's whole brief, as lines. `filed` is the
    executor's `(rel, text)` for the current start, text present. `for_session`
    says who reads it, and the two readers differ in two sections: a reviewer
    SESSION files nothing - the drive files its last message - so its brief
    ends without `## Your return`; the reviewer Agent an orchestrator spawns
    with the brief's path files its own return, so its brief keeps that
    section and its submit command. And only a session runs in the sandbox its
    runner makes, so only its entry-point section asks for runs
    (`ENTRY_POINT_REVIEW_LINES`, else `ENTRY_POINT_READ_LINES`). Both read the diff with each changed
    function whole (`function_context`), which only adds lines. It opens on
    the task text's names against the change (`_task_names_lines`), ahead of
    every provenance section. The task's
    own description and the executor's filed return are the LAST section,
    adjacent and in that order (`claim_section`) - everything else a reviewer
    needs (the gate, the diff) comes first, so nothing sits between the task's
    words and the claim graded against them."""
    tid = str(task.get("id"))
    entries, whose = _task_gate(manifest, phase, task)
    evidence = task.get("testEvidence") or {}
    filed_obj = _filed_obj(filed[1])
    lines = ["# Brief for %s (reviewer, mode: task)" % (tid,), "",
             "Computed by audit-lookup.py brief from %s at %s, plugin copy %s."
             % (ctx["manifest"], ctx["at"], ctx["plugin"]),
             "The rules and the return shape are agents/audit-reviewer.md's."]
    lines += _section("Phase desired outcome",
                      _verbatim(phase.get("desiredOutcome"),
                                "The phase records no desiredOutcome."))
    tree, base = wave_tree(ctx, phase, task)
    # The names split reads what a hunk ADDS or REMOVES, so it reads the plain
    # diff; the section the session judges from is the one with each changed
    # function whole.
    # Generated files leave both reads: their bytes are a summary of their
    # own below the diff, and the names split reads source only.
    generated = _generated_split(ctx, task.get("files"), tree, base)
    left_out = [g["path"] for g in generated]
    plain, new = _diff_read(ctx, task.get("files"), tree, base,
                            exclude=left_out)
    diff, _new = _diff_read(ctx, task.get("files"), tree, base,
                            function_context=True, exclude=left_out)
    lines += _section(TASK_NAMES_TITLE, _task_names_lines(task, plain, new))
    lines += _section("The intent question", CLAUSE_QUOTING_LINES)
    lines += _section(EDGE_PROBE_TITLE, EDGE_PROBE_LINES)
    lines += _section(ENTRY_POINT_REVIEW_TITLE, ENTRY_POINT_REVIEW_LINES
                      if for_session else ENTRY_POINT_READ_LINES)
    lines += unchanged_review_lines(ctx, manifest, phase, task, tree)
    # A reviewer launched beside the gate (`beside_gate`) is shown no earlier
    # run, so its ledger row is not read at all.
    run_lines, row = ([], None) if beside_gate else _recorded_run(ctx, evidence)
    commands = dict((st["name"], st["raw"]) for st in
                    _suites.gate_steps(manifest, phase, task))
    lines += _section("tests.add", _tests_add_review_lines(
        task, filed_obj, per_task=True, row=row, commands=commands))
    lines += _section("Comments", [COMMENT_ASK] + list(COMMENT_RULE))
    skill_lines = skills_review_lines(_areas.resolve_skills(manifest, phase, task),
                                      skills_reading, filed_obj.get(_fr.INVOKED_FIELD))
    lines += (_section(SKILLS_TITLE, skill_lines) if skill_lines
              else _section(SKILLS_NONE_TITLE, skills_none_lines(task)))
    # A reviewer launched beside the gate is told the run is measuring the
    # tree it reads, and is shown no earlier run.
    lines += _section("The recorded gate run", list(BESIDE_GATE_LINES)
                      if beside_gate else run_lines)
    lines += _section("Gate commands, %s" % (whose,),
                      gate_lines(manifest, entries))
    unrun = unrun_suite_lines(manifest, phase, task, ctx, plain, new, tree)
    lines += _section(UNRUN_SUITES_TITLE, unrun) if unrun else []
    lines += refuse_lines(manifest)
    if tree is not None:
        lines += _section("Tree", [
            "tree: %s" % (tree,), "base: %s" % (base,),
            "This task ran in a tree of its own and its bytes are not in the "
            "phase tree yet; the diff below is read in that tree against that "
            "base. Read its files there, not in the project."])
    lines += _section(DEPENDANTS_TITLE,
                      dependant_lines(ctx, task, DEPENDANTS_CHECK))
    lines += _section(CALLERS_TITLE, caller_lines(manifest, ctx, task, tree, base))
    lines += _section("The diff", diff)
    if generated:
        lines += _section(GENERATED_TITLE, _generated_lines(generated))
    lines += [""] + _fr.claim_section(task, filed[1]).split("\n")
    if not for_session:
        lines += _section("Your return", [
            "File the return object agents/audit-reviewer.md declares - your one "
            "write. %s. %s" % (RETURN_ON_STDIN, PRINTED_FILES_NOTHING),
            submit_command(ctx, tid, "reviewer", "", tree is not None)])
    return lines


def phase_brief_refusal(phase):
    """The task ids that leave a phase review nothing to bind, or []: a task
    still open, or one closed as done with neither a commit nor a no-change
    answer."""
    held = []
    for task in phase.get("tasks") or []:
        if not isinstance(task, dict) or task.get("status") == "cancelled":
            continue
        no_change = (task.get("outcome") or {}).get("noChange")
        if task.get("status") != "done" or not (task.get("commit") or no_change):
            held.append(str(task.get("id")))
    return held


def _choices_lines(phase):
    """`phase.openChoices` verbatim, one line each, or what its absence means."""
    choices = phase.get("openChoices")
    if not isinstance(choices, list):
        return ["No open choices were recorded (phase.openChoices is absent): "
                "nobody was asked which choices the request left open."]
    if not choices:
        return ["The planner recorded that the request left no choice open."]
    return ["- %s" % (c,) for c in choices]


def _head(ctx):
    """`(sha, None)` - the head this brief is computed at - or `(None, why)`.

    Read through `_scoped_commit.head_sha`, the one reader of HEAD: plain
    `rev-parse HEAD` on an unborn branch whose tree holds an entry named
    `HEAD` (or `head`, where the filesystem folds case) exits 0 and prints the
    word, which a brief would then carry as the head it was computed at."""
    sha = _scoped_commit.head_sha(ctx["gitRoot"])
    if sha is None:
        return None, ("`git rev-parse --verify -q HEAD` in %s named no commit "
                      "(an unborn branch, a broken ref, or no git to ask)"
                      % (ctx["gitRoot"],))
    return sha, None


# The three per-task questions a phase review answers under `review.perTask:
# phase`, each by the rule `mode: task` applies to one task. The second and
# third are asked only where a task's own section says they are yours: the
# filing verb fills the mechanical ones (`_fr.complete_phase_return`).
PER_TASK_QUESTIONS = (
    "1. intent: does this task's diff do what its title and description "
    "asked, and does "
    "its executor's claim describe the diff?",
    "2. red-first, where its section says yours: was a test this task added "
    "ever seen red? Grade the executor's `redFirst` by its basis.",
    "3. inherited tests, where its section says yours: of the tests its gate "
    "commands select, would any still pass with the behaviour it names deleted?")


def answer_lines(answers, owed):
    """The two lines saying, for one owed task, whether the filing verb fills
    its red-first and inherited-test answers or the reviewer gives them - and,
    for a filled one, the word only a human settles that may be typed over it
    (`_fr.ESCALATIONS`)."""
    lines = []
    for label, word, basis in (("red-first", "redFirst", "redFirstBasis"),
                               ("inherited tests", "inheritedTests",
                                "inheritedTestsBasis")):
        if word in answers:
            ups = " or ".join("`%s`" % (u,) for u in _fr.ESCALATIONS[word])
            lines.append("%s: computed (%s) - the filing verb fills `%s` and "
                         "`%s`; leave both out of its entry, or type %s with "
                         "its basis to put it to a human, and the verb "
                         "records the override"
                         % (label, answers[word], word, basis, ups))
        else:
            lines.append("%s: yours - %s" % (label, owed.get(word)
                                             or "no rule computes it"))
    return lines


def existing_test_lines(ctx, phase, head):
    """The existing test files the phase's diff modifies - modified between
    `phase.baseRef` and the brief's head, a test path by `_fr.is_test_path` -
    or why the list cannot be computed. A test file the phase added is not
    listed, and neither is one it moved."""
    base = phase.get("baseRef")
    if not base:
        return ["Not computed: phase.baseRef is absent, so which test files "
                "existed when the phase began is not on the record."]
    if not head:
        return ["Not computed: the head could not be read."]
    command = "git diff --no-renames --diff-filter=M --name-only %s %s" % (
        base, head)
    top = _top(ctx)
    try:
        done = subprocess.run(["git", "-C", top, "-c",
                               "core.quotepath=off", "diff", "--no-renames",
                               "--diff-filter=M", "--name-only", base, head],
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              timeout=60)
    except (OSError, subprocess.SubprocessError) as exc:
        return ["Not computed: `%s` could not be run here (%s)." % (command, exc)]
    if done.returncode != 0:
        return ["Not computed: `%s` exited %d (%s)." % (
            command, done.returncode,
            _excerpt.excerpt(done.stderr.decode("utf-8", "replace")))]
    hc = hooks_config()
    paths = [hc.git_to_plan(p, top, ctx["project"])
             for p in done.stdout.decode("utf-8", "replace").splitlines() if p]
    paths = [p for p in paths if _fr.is_test_path(p)]
    return (["`%s`, test paths only; a test file the phase added is not listed. "
             "Read each change against the task whose diff holds it:" % (command,)]
            + (["- %s" % (p,) for p in paths] or ["None."]))


def _review_owed(ctx, phase):
    """`(live, answered, reviewed, problem)` - the config's `review.perTask` now
    (read only where a task with a commit records no key), the commits the
    phase reviews already recorded answer - in the shard, or as a file an
    older plugin filed - and every commit a recorded round reviewed
    (`_fr.reviewed_entries`)."""
    live, problem = None, None
    if any(t.get("commit") and _fr.review_key(t, phase, None)[1] == "config"
           for t in phase.get("tasks") or [] if isinstance(t, dict)):
        live, problem = _config_rules.review_per_task_mode(ctx["config"])
    filed = _fr.phase_returns(ctx["evidence"], str(phase.get("id")), phase)
    unread = [why for _rel, _body, why in filed if why]
    return (live, _fr.answered_entries(filed), _fr.reviewed_entries(filed),
            problem or ("; ".join(unread) if unread else None))


def shown_argument(tasks):
    """The `--shown` value naming `tasks` at the commit each records, in their
    order: what a phase brief showed, for the filing verb to record."""
    return _fr.shown_argument_of(shown_pairs(tasks))


def shown_pairs(tasks):
    """`(id, commit)` for each of `tasks`, in their order - the set a phase
    brief showed, as the record beside it and its `--shown` both name it."""
    return [(str(t.get("id")), t.get("commit")) for t in tasks]


def _owed_line(task, phase, live, answered):
    """What this task's entry is owed, said on its own line."""
    hit = answered.get((str(task.get("id")), task.get("commit")))
    if hit is not None:
        return "review answers: answered by %s at this commit" % (hit[0],)
    key, source = _fr.review_key(task, phase, live)
    if key != _fr.KEY_PHASE:
        return ("review answers: not owed here - review.perTask reads %s (%s)"
                % (key, source))
    if _fr.is_fix_task(task, phase):
        return ("review answers: not owed - a fix task the plan records as one "
                "(task.fixes), closed with its own basis")
    return "review answers: OWED - answer the three questions for this task"


def gate_banners(row):
    """The banners a green gate run still printed, read off its ledger row:
    NO OVERLAP when the run named none of the task's files (`coverage` empty -
    None is a run that could not be asked, which is not this), TREE CHANGED
    when files changed while it ran. Both say the gate did not measure the work
    the way its exit code reads. A tree-changed list the run's record cut past
    its bound is said as cut, with the record's own basis (`treeBasis`), since
    whether files changed is then not known - never read as none changing."""
    obs = (row or {}).get("observations")
    obs = obs if isinstance(obs, dict) else {}
    out = []
    if obs.get("coverage") == []:
        out.append("NO OVERLAP - the gate named none of this task's files, so "
                   "it did not measure this work")
    mutated = obs.get("treeMutated")
    if isinstance(mutated, list) and mutated:
        out.append("TREE CHANGED - files changed while it ran: %s"
                   % (", ".join(str(m) for m in mutated),))
    elif "treeMutated" in obs and mutated is None and obs.get("treeBasis"):
        out.append("TREE CHANGED not known - the list of files that changed "
                   "while it ran was cut: %s" % (obs["treeBasis"],))
    return out


def _recorded_run_line(evidence, rows, rows_why):
    """The `recorded run:` line of one task in the phase brief, with the gate's
    banners beside it, or why the row that would carry them was not read."""
    if not evidence:
        return "recorded run: none recorded"
    line = "recorded run: runId %s, status %s" % (evidence.get("runId"),
                                                 evidence.get("status"))
    if rows_why:
        return "%s (its ledger row could not be read: %s)" % (line, rows_why)
    row = _evio.row_by_run(rows, evidence.get("runId"))
    if row is None:
        return ("%s (its ledger row was not found, so whether the gate printed "
                "a banner is not known)" % (line,))
    banners = gate_banners(row)
    return "%s; %s" % (line, "; ".join(banners)) if banners else line


def _step_result(step):
    """One recorded step's name, exit and - where the row names one - outcome."""
    return "%s exit %s%s" % (step.get("name") or "?", step.get("exit"),
                             " (%s)" % (step["outcome"],)
                             if step.get("outcome") else "")


def _gate_results_line(evidence, rows, rows_why):
    """The `gate results:` line of one task in the phase brief: each step of
    its recorded run with the exit it recorded - and the outcome where the row
    names one, and the mute where one excused it - or why there is none to
    show. A run's status alone hides which step went red."""
    run_id = (evidence or {}).get("runId")
    if not run_id:
        return "gate results: none - the task records no run"
    if rows_why:
        return "gate results: not read - the ledger could not be read (%s)" % (
            rows_why,)
    row = _evio.row_by_run(rows, run_id)
    if row is None:
        return "gate results: not read - no ledger row carries runId %s" % (run_id,)
    steps = [s for s in row.get("steps") or [] if isinstance(s, dict)]
    if not steps:
        return "gate results: run %s records no step" % (run_id,)
    return "gate results, per step, of run %s: %s" % (run_id, "; ".join(
        "%s%s" % (_step_result(s), " muted" if s.get("muted") else "")
        for s in steps))


def phase_brief_parts(manifest, phase, ctx):
    """The sign-off reviewer's brief in the pieces a slice is cut from: the
    `header` (the request as saved, the choices it left open, the fixed
    question, the re-review scope), one `units` entry `(task, lines)` for every
    task with a diff on its own record, the `wide` sections that belong to the
    phase and not to a task, and what the closing sections are made of - `owed`
    (the task ids owed their three answers under `review.perTask: phase`),
    `shown` (the tasks the units show), the head this brief was computed at and
    `owed_why` where which tasks are owed could not be read. `head` is None
    when git did not answer."""
    pid = str(phase.get("id"))
    head, head_why = _head(ctx)
    live, answered, seen, owed_why = _review_owed(ctx, phase)
    lines = ["# Brief for %s (reviewer, mode: phase)" % (pid,), "",
             "Computed by audit-lookup.py brief from %s at %s, plugin copy %s."
             % (ctx["manifest"], ctx["at"], ctx["plugin"]),
             "head: %s" % (head,) if head else
             "head: not read - %s" % (head_why,)]
    skill_lines = review_skill_lines(manifest, phase)
    lines.append(
        "The rules and the return shape are agents/audit-reviewer.md's, and the "
        "Review skill section below adds `skillsInvoked` and `skillUnavailable` "
        "to that shape." if skill_lines else
        "The rules and the return shape are agents/audit-reviewer.md's.")
    lines += skill_lines
    lines += _section("The request, as saved", _verbatim(
        phase.get("request"),
        "No request was saved for this phase (phase.request is absent), so "
        "where a task chose what the request left open cannot be asked of "
        "the record."))
    lines += _section("The choices the request left open", _choices_lines(phase))
    lines += _section("The question", [PHASE_QUESTION])
    lines += _section("Reading the work", [OPEN_CODE_LINE])
    lines += refuse_lines(manifest)
    lines += _section("Phase desired outcome",
                      _verbatim(phase.get("desiredOutcome"),
                                "The phase records no desiredOutcome."))
    lines += _section("The intent question, per task", CLAUSE_QUOTING_LINES)
    listed, skipped = [], []
    for task in phase.get("tasks") or []:
        if not isinstance(task, dict) or not task.get("commit"):
            if isinstance(task, dict):
                skipped.append(str(task.get("id")))
            continue
        listed.append(task)
    rows, rows_why = [], ""
    try:
        read = recorded_runs(ctx)
        rows = read["rows"]
    except Exception as exc:
        rows_why = str(exc) or exc.__class__.__name__
    build = (manifest.get("meta") or {}).get("buildCommands") or {}
    mechanical = _fr.phase_answers(
        ctx["evidence"], phase, build,
        lambda entries: _evio.resolved_commands(manifest, entries))
    # A RE-REVIEW SHOWS WHAT NO EARLIER ROUND REVIEWED, AND NOTHING IT DID.
    # What an earlier round reviewed is read off its filed return at the
    # commit of each task: the `tasks` entries it answered, and the `shown`
    # list the filing verb records from this brief's own `--shown` - the one
    # record of a fix task, which is owed no entry. Its head is not used: an
    # ancestor test misreads a rewritten branch, and a task closed by hand
    # after the round is just as absent from the return as from that head.
    # So the shown set is every task with a diff at a commit no round
    # reviewed - every task closed since, and every fix since - and `owed`
    # below is drawn from the same set, which is why each owed task has a
    # section: a task still owed is shown even where a round's list names it.
    # With no filed return nothing is known reviewed, and all shows.
    def reviewed_by(task):
        return seen.get((str(task.get("id")), task.get("commit")))

    def is_shown(task):
        return (reviewed_by(task) is None
                or _fr.owed_answer(task, phase, live, answered))
    reviewed = [t for t in listed if not is_shown(t)]
    shown = [t for t in listed if is_shown(t)]
    fixers = [t for t in shown if _fr.is_fix_task(t, phase)]
    scope = []
    if reviewed:
        returns = sorted(set(reviewed_by(t) for t in reviewed))
        scope += [
            "An earlier round reviewed these, recorded by %s at the commit "
            "each records, so they are not repeated here: %s"
            % (", ".join(returns),
               ", ".join(str(t.get("id")) for t in reviewed)),
            "Shown below is every task no filed round reviewed at its commit "
            "- every task closed since, fix tasks included: %s"
            % (", ".join(str(t.get("id")) for t in shown) or "none",)]
    if fixers:
        scope += [
            "This phase already carries findings from an earlier review; "
            "its fix task(s) are among the tasks shown: %s"
            % (", ".join(str(t.get("id")) for t in fixers),),
            "A new `low` finding in these fixes is carried (`--answer carry "
            "--to <task or bug id>`), not looped into another fix and another "
            "round; only a `med` or `high` one owes a fix."]
    if scope:
        lines += _section("Re-review scope", scope)
    header, units = lines, []
    for task in shown:
        tid = str(task.get("id"))
        entries, whose = _task_gate(manifest, phase, task)
        evidence = task.get("testEvidence") or {}
        _rel, text = filed_return(ctx, task, "executor")
        answers, owed_by = mechanical.get(tid, ({}, {}))
        computed = answer_lines(answers, owed_by) if (
            not owed_why and _fr.owed_answer(task, phase, live, answered)) else []
        # The task's own description and its filed return are the LAST two
        # things in the section, adjacent and in that order (`claim_section`)
        # - everything a reviewer needs to ask about first (the gate, the
        # diff, the owed answers) comes before them, same rule as the
        # task-mode brief. Ordered before the nested `## Task` / `## Claim
        # under review` headers `claim_section` writes, not after: the
        # per-task body a re-review reads (`answer_lines` in
        # `test_audit_lookup.py`) is split at the next `## ` header, so text
        # placed after that nested pair would read as outside this task.
        units.append((task, _section("%s %s" % (tid, task.get("title") or ""), [
            "commit: %s" % (task.get("commit"),),
            "files:"] + ["- %s" % (f,) for f in task.get("files") or []]
            + _tests_add_review_lines(task, _filed_obj(text)) + [
            _recorded_run_line(evidence, rows, rows_why),
            _gate_results_line(evidence, rows, rows_why),
            "gate commands, %s:" % (whose,)] + gate_lines(manifest, entries)
            + _task_commit_diff_lines(ctx, task.get("commit"),
                                      task.get("files"))
            + [_owed_line(task, phase, live, answered)] + computed
            + [""] + _fr.claim_section(
                _fr.described(task, phase, manifest),
                text if text is not None else
                "none filed for its current start").split("\n"))))
    wide = _section("Phase diff scope", _phase_scope_lines(ctx, phase, head))
    wide += _section("Existing test files the phase modifies",
                     existing_test_lines(ctx, phase, head))
    if skipped:
        wide += _section("Tasks with no diff", [
            "Closed with no commit (a no-change close) or cancelled, so there "
            "is no diff to review: %s" % (", ".join(skipped),)])
    owed = [str(t.get("id")) for t in shown
            if _fr.owed_answer(t, phase, live, answered)]
    return {"pid": pid, "head": head, "head_why": head_why, "header": header,
            "units": units, "wide": wide, "owed": owed, "owed_why": owed_why,
            "shown": shown}


def phase_closing_lines(ctx, parts, shown, owed, slice_of=None):
    """The brief's last sections for the `shown` tasks and the `owed` ids among
    them: which are owed their answers, and the filing command keyed on this
    head, this shown set and - for a slice `(n, total)` - this slice."""
    pid, head, head_why = parts["pid"], parts["head"], parts["head_why"]
    # The set this brief shows rides on its filing command, so the verb can
    # record what the round reviewed - fix tasks included, which no `tasks`
    # entry ever names - and the next round's brief leaves it out.
    file_cmd = submit_command(ctx, pid, "reviewer", " --head %s%s%s" % (
        head or "<head>",
        " --shown %s" % (shlex.quote(shown_argument(shown)),) if shown else "",
        " --slice %d/%d" % slice_of if slice_of else ""))
    lines = []
    if not owed:
        # FILED EVEN WHEN NOTHING IS OWED: the step driver reads the phase
        # review's findings from the filed return, so a return handed back
        # only as a final message would be a review it never sees.
        lines += _section("Review answers owed per task", [
            "None: no task here is owed its three answers by this review."])
        lines += _section("Your return", [
            "File the return object agents/audit-reviewer.md declares, with "
            "`\"tasks\": []` - the verb writes it once for this head. %s. %s"
            % (RETURN_ON_STDIN, PRINTED_FILES_NOTHING),
            file_cmd if head else
            "The head could not be read (%s), so there is no head to file "
            "under: run this brief again where git answers." % (head_why,)])
        return lines
    lines += _section("Review answers owed per task", [
        "review.perTask reads `phase`, so this phase review still owes each "
        "task listed below its three answers; a per-task review, where one ran, "
        "does not answer for it. Give them by the rules `mode: task` applies to "
        "one task. Each line below is one task owed a `tasks` entry, bound to "
        "the commit named in its section above:"] + ["owed: %s" % (tid,) for tid in owed]
        + ["Ask of each:"] + list(PER_TASK_QUESTIONS))
    lines += _section("Your return", [
        "File the return object agents/audit-reviewer.md declares, with one "
        "`tasks` entry per task owed above - the verb refuses a return that "
        "leaves one out, and writes it once for this head. %s. %s"
        % (RETURN_ON_STDIN, PRINTED_FILES_NOTHING),
        file_cmd if head else
        "The head could not be read (%s), so there is no head to file under: "
        "run this brief again where git answers." % (head_why,)])
    return lines


def compose_phase_brief(manifest, phase, ctx):
    """`(lines, head, shown)` - the sign-off reviewer's whole brief, as lines:
    the header, every task with a diff on its own record, and under
    `review.perTask: phase` the tasks owed their three answers, the head this
    brief was computed at and the filing command keyed on it. `head` is None
    when git did not answer; `shown` is the `(id, commit)` set its sections
    show, None when the brief stops before computing it."""
    return whole_phase_brief(ctx, phase_brief_parts(manifest, phase, ctx))


def whole_phase_brief(ctx, parts):
    """`compose_phase_brief`'s answer for `phase_brief_parts`' pieces."""
    lines = list(parts["header"])
    for _task, unit in parts["units"]:
        lines += unit
    lines += parts["wide"]
    if parts["owed_why"]:
        lines += _section("Review answers owed per task", [
            "Which tasks are owed their answers could not be read: %s. Sign-off "
            "and its filing refuse until it can." % (parts["owed_why"],)])
        return lines, parts["head"], None
    lines += phase_closing_lines(ctx, parts, parts["shown"], parts["owed"])
    return lines, parts["head"], shown_pairs(parts["shown"])


# --- a phase brief past the reader's budget ------------------------------------
# A reader takes a brief whole, so a phase of many tasks with large diffs wrote
# one nobody could take: two phase reviews were 2.5 and 2.3 megabytes and were
# possible only by cutting the brief by hand and adding the returns up by hand.
# A brief over the budget is cut instead at TASK boundaries - a task's section is
# the unit a reviewer answers, so a cut inside one would split a claim from its
# diff. Each slice holds the header, whole tasks and its own owed lines and
# filing command; `drive-phase.py` dispatches one reviewer per slice and files
# their returns as the one return. A single task whose section alone passes the
# budget is a slice of its own: there is nothing smaller to cut at.
PHASE_BRIEF_BUDGET = 400000
SLICE_ROOM = 2000     # bytes a slice's banner and index line may add to its estimate
SLICE_LINE = "slice %d/%d: %s"


def _bytes_of(lines):
    return sum(len(line.encode("utf-8")) + 1 for line in lines)


def pack_slices(ctx, parts, budget):
    """The `units` of `parts` grouped into slices, as lists of `(task, lines)`:
    each group is filled in plan order until the next task would take its
    estimated size past `budget`, the phase-wide sections counted in the first
    group. A group always holds at least one task."""
    owed = set(parts["owed"])

    def closing(group):
        tasks = [task for task, _unit in group]
        ids = [str(t.get("id")) for t in tasks if str(t.get("id")) in owed]
        return _bytes_of(phase_closing_lines(ctx, parts, tasks, ids, (99, 99)))

    fixed = _bytes_of(parts["header"]) + SLICE_ROOM
    groups, used = [[]], fixed + _bytes_of(parts["wide"])
    for pair in parts["units"]:
        grown = groups[-1] + [pair]
        cost = used + _bytes_of(pair[1]) + closing(grown)
        if groups[-1] and cost > budget:
            groups.append([pair])
            used = fixed + _bytes_of(pair[1])
        else:
            groups[-1] = grown
            used += _bytes_of(pair[1])
    return groups


def slice_lines(ctx, parts, group, number, total, budget, first):
    """One slice of the brief: the header under a title naming the slice, a
    banner saying what the reader holds, its task sections, the phase-wide
    sections where `first`, and the owed lines and filing command of its own
    tasks."""
    tasks = [task for task, _unit in group]
    ids = [str(t.get("id")) for t in tasks]
    owed = [tid for tid in parts["owed"] if tid in ids]
    head_lines = list(parts["header"])
    head_lines[0] = "# Brief for %s (reviewer, mode: phase, slice %d/%d)" % (
        parts["pid"], number, total)
    banner = [
        "This is slice %d of %d of one phase brief that outgrew the reader "
        "budget (%d bytes) and was cut at task boundaries. It holds whole: %s."
        % (number, total, budget, ", ".join(ids)),
        "Another reviewer holds each other slice. Answer the tasks owed below "
        "and file the return your slice prints under `## Your return`: the drive "
        "files the one phase return once every slice has filed."]
    lines = head_lines[:2] + banner + head_lines[2:]
    for _task, unit in group:
        lines += unit
    if first:
        lines += parts["wide"]
    lines += phase_closing_lines(ctx, parts, tasks, owed, (number, total))
    return lines, owed


def sliced_phase_brief(ctx, parts, whole_size, node_id, budget=PHASE_BRIEF_BUDGET):
    """`None` while the brief stays one file, else `{"index": text, "slices":
    [{"n", "path", "text", "tasks", "owed", "shown"}, ...]}` - the index file's
    text and each slice's file, the ids it holds, the ids it is owed and the
    `(id, commit)` pairs it shows. A brief stays whole when it fits `budget`,
    when git named no head to key a slice's filing on, when which tasks are owed
    could not be read, and when the tasks do not make more than one group."""
    if (whole_size <= budget or not parts["head"] or parts["owed_why"]
            or len(parts["units"]) < 2):
        return None
    groups = pack_slices(ctx, parts, budget)
    if len(groups) < 2:
        return None
    total = len(groups)
    slices = []
    for number, group in enumerate(groups, 1):
        lines, owed = slice_lines(ctx, parts, group, number, total, budget,
                                  number == 1)
        tasks = [task for task, _unit in group]
        slices.append({"n": number, "text": "\n".join(lines) + "\n",
                       "path": brief_file(ctx, node_id, "phase", None, number),
                       "tasks": [str(t.get("id")) for t in tasks],
                       "owed": owed, "shown": shown_pairs(tasks)})
    head = parts["header"]
    index = [head[0] + " - sliced", ""] + head[2:4] + [
        "The brief outgrew the reader budget (%d bytes) and is written as %d "
        "slices, one per reviewer; no reviewer reads this file." % (budget, total)]
    for one in slices:
        index += [SLICE_LINE % (one["n"], total, one["path"]),
                  "  tasks: %s" % (", ".join(one["tasks"]),)]
    return {"index": "\n".join(index) + "\n", "slices": slices}


def with_slices_text(record_text, slices):
    """The shown-set record `_fr.shown_brief_text` wrote, with a `slices` list
    added - each slice's number, the tasks it holds and is owed, and the pairs
    it shows - for the filing verb to hold a slice's return to."""
    body = json.loads(record_text)
    body["slices"] = [{"n": one["n"], "tasks": one["tasks"], "owed": one["owed"],
                       "shown": _fr.shown_record(one["shown"])}
                      for one in slices]
    return json.dumps(body, indent=2) + "\n"


def brief_target(manifest, node_id, role):
    """`(phase, task)` for a brief, or None when `node_id` is not the kind of
    node `role` briefs: a phase for `phase`, a task otherwise."""
    if role == "phase":
        for ph in manifest.get("phases") or []:
            if isinstance(ph, dict) and ph.get("id") == node_id:
                return ph, None
        return None
    for ph in manifest.get("phases") or []:
        for task in (ph.get("tasks") or []) if isinstance(ph, dict) else []:
            if isinstance(task, dict) and task.get("id") == node_id:
                return ph, task
    return None


def brief_file(ctx, node_id, role, started_at=None, part=None):
    """Where a brief is written: under `stateDir`, keyed by the start a task
    brief belongs to, so a retry's brief never reads as the first one's. `part`
    is the number of a slice of a phase brief that outgrew the reader budget."""
    if role != "phase":
        return _fr.task_brief_path(ctx["state"], node_id, role, started_at)
    name = "phase.md" if part is None else "phase.slice%d.md" % (part,)
    return os.path.join(ctx["state"], BRIEFS_DIRNAME, node_id, name)


def write_brief(manifest, manifest_path, project_arg, node_id, role,
                for_session=False, beside_gate=False, skills_reading=None):
    """`(code, message)` - compute one brief and write it, or why not.
    `for_session` is true only for the brief a reviewer SESSION is handed
    (`compose_reviewer_brief` says what that changes); any other reader gets the
    brief that ends on its return section. A writer's brief is the driven
    prompt (`compose_writer_prompt`'s `driven`): the drive measures its gate."""
    if for_session and role != "reviewer":
        return E_USAGE, ("--session is the reviewer session's brief: give "
                         "--role reviewer. No brief written.")
    if beside_gate and not for_session:
        return E_USAGE, ("--beside-gate is the brief of a reviewer session "
                         "launched beside the task gate: give --role reviewer "
                         "--session. No brief written.")
    target = brief_target(manifest, node_id, role)
    if target is None:
        return E_NOMATCH, ("no %s %r in this manifest"
                           % ("phase" if role == "phase" else "task", node_id))
    phase, task = target
    if task is not None:
        # Before either composer: the clauses, the dependants search and the
        # reviewer's task section all read the same text.
        task = _fr.described(task, phase, manifest)
    ctx = _brief_context(manifest_path, project_arg)
    record, extra = None, []
    if role == "phase":
        held = phase_brief_refusal(phase)
        if held:
            return E_REFUSED, (
                "REFUSED: %s has task(s) with no commit yet (%s) - the phase "
                "review binds each task's answers to its commit, and those would "
                "have no diff. Close them first. No brief written."
                % (node_id, ", ".join(held)))
        parts = phase_brief_parts(manifest, phase, ctx)
        lines, head, shown = whole_phase_brief(ctx, parts)
        record = (None if head is None or shown is None else
                  (_fr.shown_brief_path(ctx["state"], node_id, head),
                   _fr.shown_brief_text(head, shown)))
        cut = sliced_phase_brief(ctx, parts, _bytes_of(lines), node_id)
        if cut is not None:
            # The index is what `written:` names, so the drive finds the head
            # and the slices there; the whole brief is not written at all.
            lines = cut["index"].rstrip("\n").split("\n")
            record = (record[0], with_slices_text(record[1], cut["slices"]))
            extra = [(one["path"], one["text"]) for one in cut["slices"]]
    elif not task.get("startedAt"):
        return E_REFUSED, ("REFUSED: %s records no start (`startedAt`), and a "
                           "brief belongs to one start - /audit:task start %s "
                           "first. No brief written." % (node_id, node_id))
    elif role == "reviewer":
        filed = filed_return(ctx, task, "executor")
        if filed[1] is None:
            return E_REFUSED, (
                "REFUSED: the reviewer's brief carries the writer's claim as "
                "recorded, and none is recorded for %s's current start (%s). "
                "The writer's session records it. No brief written."
                % (node_id, filed[0]))
        lines = compose_reviewer_brief(manifest, phase, task, ctx, filed,
                                       for_session, beside_gate, skills_reading)
    else:
        left, problem = _config_rules.phase_gate_only_setting(ctx["config"])
        if problem:
            return E_CONFIG, problem
        # The project's related listing is the slowest read here and waits on
        # none of the others, so it runs while they do and is joined last.
        seen = {}
        join = affected_head_start(ctx, manifest, phase, task, seen)
        try:
            entries, _whose = _task_gate(manifest, phase, task)
            try:
                rows = recorded_runs(ctx)["rows"]
            except Exception:                                  # noqa: BLE001
                # Advisory: a ledger that cannot be read measured nothing, and
                # every step then says it is unmeasured rather than passing as
                # fast.
                rows = []
            dependants = dependant_lines(ctx, task, DEPENDANTS_ASK_WRITER)
            reuse = reuse_lines(ctx, task)
        except BaseException:
            join(stop=True)
            raise
        join()
        affected, unread, deferred = affected_commands(ctx, manifest, phase, task,
                                                       seen)
        lines = compose_writer_prompt(
            manifest, phase, task, dependants,
            phase_gate_only=left,
            slow=gate_step_readings(rows, entries), driven=True,
            affected=affected, affected_unread=unread, project=ctx["project"],
            affected_deferred=deferred,
            reuse=reuse)
    path = brief_file(ctx, node_id, role, (task or {}).get("startedAt"))
    writes = [(path, "\n".join(lines) + "\n")] + extra
    if record is not None:
        writes.append(record)
    for where, text in writes:
        try:
            os.makedirs(os.path.dirname(where), exist_ok=True)
            with open(where, "w", encoding="utf-8", newline="") as fh:
                fh.write(text)
        except OSError as exc:
            return E_USAGE, ("the brief could not be written to %s (%s)"
                             % (where, exc))
    return E_OK, path


def write_exact(stream, text):
    """Put `text` on `stream` as the UTF-8 bytes a brief is written in.

    A text stream is no route for those bytes: on Windows it turns every "\\n"
    into "\\r\\n", so a CRLF line a brief embeds leaves as "\\r\\r\\n", and its
    encoding is the console's code page, which cannot spell every character a
    brief carries. So the bytes go to the stream's own buffer. A stream with
    no buffer is an in-memory one, which neither translates nor encodes."""
    raw = getattr(stream, "buffer", None)
    if raw is None:
        stream.write(text)
        return
    stream.flush()
    raw.write(text.encode("utf-8"))
    raw.flush()


def read_brief(manifest, manifest_path, project_arg, node_id, role, part=None):
    """`(code, text)` - the brief `write_brief` wrote for `node_id`'s current
    start, read back unchanged, or why there is none. It composes nothing, so
    an agent reads the brief the drive dispatched it with - for a phase brief
    cut into slices, the slice `part` numbers."""
    if role is None:
        return E_USAGE, "--read reads one role's brief: give --role"
    if part is not None and role != "phase":
        return E_USAGE, "--slice reads a slice of a phase brief: give --role phase"
    target = brief_target(manifest, node_id, role)
    if target is None:
        return E_NOMATCH, ("no %s %r in this manifest"
                           % ("phase" if role == "phase" else "task", node_id))
    ctx = _brief_context(manifest_path, project_arg)
    path = brief_file(ctx, node_id, role, (target[1] or {}).get("startedAt"), part)
    try:
        with open(path, "r", encoding="utf-8", newline="") as fh:
            return E_OK, fh.read()
    except OSError as exc:
        return E_NOMATCH, ("no %s brief is written for %s's current start (%s: "
                           "%s)" % (role, node_id, path, exc.strerror or exc))


# --- run ---------------------------------------------------------------------
# The step fields `run_lookup` reports, in the order the row already carries
# them - `_evio.STEP_KEYS` minus `ran`, `measured`, `timeoutSeconds`,
# `teardown`, `suiteReader` and the retry bookkeeping (`retriedAfterSignal`/
# `retryBasis`): each of those is a fact about how or whether a step was
# measured or retried, not a fact this lookup's caller is asking for.
# `failing`/`failingSuites` cross through EXACTLY as `_evio._step` bounded
# them at write time (`MAX_FAILING`/`MAX_PATHS`), never re-cut here - a
# second cut would be a second, possibly disagreeing, opinion about where
# the line is. `outcomeBasis`/`derivedGap` are the same rule applied to WHY a
# `could-not-run` step has no verdict: a derived-run gap, a missing
# interpreter and a runner's own no-verdict signature all set that one word,
# and without these two this lookup told a caller nothing more than the
# terminal it was meant to stand in for already scrolled past. `muted` is the
# mute that excused a step's failure, so a passed run beside a non-zero step
# says why.
_RUN_STEP_KEYS = ("name", "exit", "durationMs", "outcome",
                  "failing", "failingBasis", "failingSuites", "failingSuitesBasis",
                  "outcomeBasis", "derivedGap", "muted")


def _run_payload(row):
    """The bounded render of one evidence row - never raw runner output.

    `subject` is read off whichever of `taskId`/`phaseId` the row's own
    `scope` names, the same branch `_evio.latest_by_subject` takes to build its
    key - a row recording one and rendering the other would be answering a
    different row's question."""
    scope = row.get("scope")
    subject = row.get("taskId") if scope == "task" else row.get("phaseId")
    payload = {
        "runId": row.get("runId"), "ts": row.get("ts"), "scope": scope,
        "subject": subject, "status": row.get("status"),
        "failed": list(row.get("failed") or []),
        "steps": [dict((k, s[k]) for k in _RUN_STEP_KEYS if k in s)
                  for s in (row.get("steps") or []) if isinstance(s, dict)],
        "pointer": "evidence ledger row for runId %r" % (row.get("runId"),),
    }
    if row.get(_evio.VERDICT_SOURCE) is not None:
        payload[_evio.VERDICT_SOURCE] = row[_evio.VERDICT_SOURCE]
    if isinstance(row.get("reusedFrom"), dict):
        payload["reusedFrom"] = dict(row["reusedFrom"])
    return payload


def run_lookup(rows, run_id, phase_id=None, task_id=None, aliases=None,
              unreadable=0, records_lost=None):
    """`(found, payload_or_message)` for "what did run `run_id` record" - or,
    with `run_id == "latest"`, the newest recorded run for the ONE subject
    named by `phase_id`/`task_id`.

    THE ANSWER TO "a gate ran in the background; what did it say", which today
    can only be read from a terminal a long gate may already have scrolled
    past. `rows` is `_evio.read_rows(...)["rows"]`; a specific `run_id` goes
    through `_evio.row_by_run`, `"latest"` through `_evio.newest_or_unreadable`
    keyed exactly as `_evio.latest_by_subject` keys its own answers (`aliases`
    is `_evio.subject_aliases(manifest)`, so a task moved to a new id still
    answers under it). `records_lost` is `read_rows`' `unreadableRecords`: a
    subject whose own record would not read answers no `latest`, never an
    older run in its place.

    AN UNKNOWN RUN IS A MISS, worded like every other question here - never
    "no such run", which would claim more than a ledger this caller may not
    have read in full is entitled to. `unreadable` (a count of ledger files
    `_evio.read_rows` could not read) and the plan records that would not
    read are folded into that same miss rather than swallowed: the run may be
    genuinely absent, or sitting in one of the files or records nothing here
    could read, and a caller deciding whether to re-run a gate needs to know
    which."""
    if run_id == "latest":
        scope = "phase" if phase_id else "task"
        subject = phase_id if phase_id else task_id
        ask = _evio.newest_or_unreadable(rows, records_lost, scope, subject,
                                         aliases=aliases)
        if ask["unreadable"]:
            return False, ask["sentence"]
        row = ask["row"]
        label = "%s %r" % (scope, subject)
    else:
        row = _evio.row_by_run(rows, run_id)
        label = "run %r" % (run_id,)
    if row is None:
        message = "no recorded %s in the evidence ledger" % (label,)
        if unreadable:
            message += (" (%d ledger file(s) could not be read - the miss "
                        "may be there rather than a run that never happened)"
                        % (unreadable,))
        lost = _evio.unreadable_records_sentence(records_lost)
        if lost:
            message += (" (the miss may be in a plan record that would not "
                        "read: %s)" % (lost,))
        return False, message
    return True, _run_payload(row)


# --- cli --------------------------------------------------------------------------
def _render_human(question, node_id, found, payload):
    if not found:
        return ["no match: %s" % (payload,)]
    if question == "cancel":
        if not payload["cancelled"]:
            lines = ["%s is not cancelled (status: %s)"
                     % (node_id, payload["status"])]
            if _drift_line(payload):
                lines.append("  %s" % (_drift_line(payload),))
            return lines
        lines = ["%s was cancelled: %s" % (node_id, payload["reasonText"]),
                "pointer: %s" % (payload["pointer"],)]
        if "journal" in payload:
            lines.append("journal: %s (%s)"
                         % (payload["journal"]["pointer"], payload["journal"]["ts"]))
        return lines
    if question == "bug":
        lines = ["%s: status=%s notes=%s fixedIn=%s"
                 % (node_id, payload["status"], payload["notes"] or "(none)",
                    payload["fixedIn"] or "(none)")]
        if _drift_line(payload):
            lines.append("  %s" % (_drift_line(payload),))
        return lines + ["pointer: %s" % (payload["pointer"],)]
    if question == "brief":
        if not payload["files"]:
            lines = ["%s declares no files yet" % (node_id,)]
        else:
            lines = ["%s declares %d file(s):"
                     % (node_id, len(payload["files"]))]
            for entry in payload["files"]:
                if entry["last"] is None:
                    lines.append("  %s: not in fileIndex yet" % (entry["path"],))
                else:
                    lines.append("  %s: last declared by %s (status: %s)"
                                 % (entry["path"], entry["last"],
                                    entry["lastStatus"]))
            lines.append("pointer: %s" % (payload["pointer"],))
        gate = payload.get("runsGate")
        if gate is not None:
            lines.append("executor.runsGate: %s (%s)"
                         % (gate["reading"], gate["basis"]))
        return lines
    if question == "run":
        lines = ["run %s (%s %s): %s"
                 % (payload["runId"], payload["scope"], payload["subject"],
                    payload["status"])]
        for step in payload["steps"]:
            outcome = " outcome=%s" % (step["outcome"],) if step.get("outcome") else ""
            lines.append("  %s: exit=%s durationMs=%s%s"
                         % (step.get("name"), step.get("exit"),
                            step.get("durationMs"), outcome))
            for line in step.get("failing") or []:
                lines.append("    failing: %s" % (line,))
            for suite in step.get("failingSuites") or []:
                lines.append("    failingSuite: %s" % (suite,))
            # A PASSED run can hold a step that exited non-zero: the failure a
            # mute quarantined. Naming the mute is what keeps that row from
            # reading as a contradiction.
            for mute in step.get("muted") or []:
                if isinstance(mute, dict):
                    lines.append("    muted: %s (bug %s, until %s)"
                                 % (mute.get("test"), mute.get("bugId"),
                                    mute.get("until")))
            # WHY, WHEN THE STEP HAS NO VERDICT. Printed only for a step that
            # carries the field - a step recorded before it existed, or one
            # that measured cleanly, says nothing here rather than an empty
            # basis reading as a claim. `derivedGap` is named beside it rather
            # than folded into the same sentence, because it is a fact this
            # lookup can render on its own without re-parsing the basis text
            # a build might phrase differently tomorrow.
            if step.get("outcomeBasis"):
                lines.append("    basis: %s" % (step["outcomeBasis"],))
            if step.get("derivedGap"):
                lines.append("    derivedGap: this step answered a narrower "
                             "question than the phase's derived gate declared")
        if _evio.VERDICT_SOURCE in payload:
            lines.append("verdictSource: %s" % (payload[_evio.VERDICT_SOURCE],))
        if "reusedFrom" in payload:
            lines.append("reusedFrom: %s" % (payload["reusedFrom"],))
        lines.append("pointer: %s" % (payload["pointer"],))
        return lines
    # question == "file"
    return ["%s: last declared by %s (status: %s), %d task(s) total"
           % (node_id, payload["last"], payload["lastStatus"],
              len(payload["declaringTasks"])),
           "pointer: %s" % (payload["pointer"],)]


def _skills_reading_arg(text):
    """`(reading, None)` for `--skills-reading`'s JSON object, `(None, None)`
    when it is absent, `(None, why)` when it does not parse as one."""
    if text is None:
        return None, None
    try:
        reading = json.loads(text)
    except ValueError as exc:
        return None, "--skills-reading is not JSON: %s" % (exc,)
    if not isinstance(reading, dict):
        return None, "--skills-reading is not a JSON object"
    return reading, None


def _brief_role(word):
    """argparse's `type` for `--role`: a word in `BRIEF_ROLES`, or an error
    that exits 2. `executor` is named apart - it was a role until its brief
    was retired, and the answer is the writer prompt that replaced it."""
    if word == "executor":
        raise argparse.ArgumentTypeError(
            "the executor brief is retired: a task is written from the writer "
            "prompt (`brief <taskId> --role writer`)")
    if word not in BRIEF_ROLES:
        raise argparse.ArgumentTypeError(
            "invalid choice: %r (choose from %s)" % (word, ", ".join(BRIEF_ROLES)))
    return word


def build_parser():
    # `--project`/`--json` are declared on a PARENT parser and inherited by
    # every subcommand, never on the top-level parser alone: argparse's
    # subparsers action consumes every token after the subcommand name into
    # the SUBPARSER's own namespace, so a flag typed after `cancel <id>`
    # (the natural place to type it) would otherwise be reported as
    # unrecognised rather than accepted.
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--project", dest="project", default=None, metavar="DIR",
                        help="project root (default: CLAUDE_PROJECT_DIR, else "
                             "the manifest's own directory)")
    common.add_argument("--json", action="store_true", dest="as_json",
                        help="print the answer as JSON instead of the human "
                             "render")
    p = argparse.ArgumentParser(
        prog="audit-lookup.py", add_help=True, allow_abbrev=False,
        parents=[common],
        description="Answer one question about the plan's trail, with a "
                    "pointer, instead of rendering the whole plan.")
    p.add_argument("manifest", help="path to the audit manifest")
    sub = p.add_subparsers(dest="question")
    sub.required = True
    cancel_p = sub.add_parser("cancel", parents=[common],
                              help="why was this task/phase cancelled")
    cancel_p.add_argument("id")
    bug_p = sub.add_parser("bug", parents=[common],
                           help="what did this bug conclude")
    bug_p.add_argument("id")
    file_p = sub.add_parser("file", parents=[common],
                            help="which task last touched this file")
    file_p.add_argument("path")
    brief_p = sub.add_parser(
        "brief", parents=[common],
        help="who last declared each file this task itself declares - "
             "one call, for a spawn prompt, instead of one `file` call per "
             "path - and the executor.runsGate reading, with its basis")
    brief_p.add_argument("id")
    brief_p.add_argument(
        "--role", dest="role", default=None, type=_brief_role,
        help="write the whole spawn brief for this role to a file under "
             "stateDir and print its path: writer or reviewer for a task, "
             "phase for a phase")
    brief_p.add_argument(
        "--session", dest="for_session", action="store_true",
        help="with --role reviewer: write the brief for a reviewer SESSION, "
             "which files nothing and so gets no return section; without it "
             "the reviewer's brief ends on the block that files its return")
    brief_p.add_argument(
        "--beside-gate", dest="beside_gate", action="store_true",
        help="with --role reviewer --session: the reviewer runs beside the "
             "task gate, so the brief says the gate is measuring this tree and "
             "prints no earlier run in its place")
    brief_p.add_argument(
        "--skills-reading", dest="skills_reading", default=None, metavar="JSON",
        help="with --role reviewer: the session runner's reading of the "
             "writer's skills, {\"declared\", \"invoked\", \"why\"}, which "
             "the brief's skills section shows and checks the writer's claim "
             "against")
    brief_p.add_argument(
        "--read", dest="read", action="store_true",
        help="with --role: print the brief already written for the current "
             "start, byte for byte, and write nothing")
    brief_p.add_argument(
        "--slice", dest="slice", type=int, default=None, metavar="N",
        help="with --read --role phase: print slice N of a phase brief that "
             "outgrew the reader budget and was written as slices")
    deps_p = sub.add_parser(
        "dependants", parents=[common],
        help="every tracked file that reads each file this task declares, "
             "unbounded - the list a brief's bounded section points at")
    deps_p.add_argument("id")
    reuse_p = sub.add_parser(
        "reuse", parents=[common],
        help="every existing definition that may already answer what this "
             "task is about, unbounded - the list a writer brief's bounded "
             "reuse section points at")
    reuse_p.add_argument("id")
    run_p = sub.add_parser(
        "run", parents=[common],
        help="the evidence ledger row a background gate is read from")
    run_p.add_argument("id", metavar="runId", help="a runId, or 'latest'")
    run_p.add_argument("--phase", dest="phase", default=None, metavar="ID",
                       help="with `latest`: the newest run recorded for this "
                            "phase")
    run_p.add_argument("--task", dest="task", default=None, metavar="ID",
                       help="with `latest`: the newest run recorded for this "
                            "task")
    return _claude_home.attach_usage_hint(p)


def success_line(lines):
    """None, always: a lookup's answer is a PAYLOAD, printed whole.

    What this prints is the answer the caller asked for rather than a report
    that something was done - `brief` is folded verbatim into an executor's
    spawn prompt - so there is no shorter line to say it in, and a cut one
    would hand the caller part of an answer. The command still goes through
    `_output.terse_cli`, so `--verbose` is accepted here as on every verb the
    main loop calls, and prints the same bytes.
    """
    return None


def main(argv):
    args = build_parser().parse_args(argv)
    try:
        manifest = _mio.load_manifest(args.manifest)
    except Exception as exc:
        sys.stderr.write("audit-lookup.py: cannot read %s: %s\n"
                         % (args.manifest, exc))
        return E_USAGE

    if args.question == "cancel":
        project, config = _evio.project_config_for(args.manifest, args.project)
        try:
            journal_rows = _journal_io.read_all(project, config)
        except Exception:
            journal_rows = []
        found, payload = cancel_lookup(manifest, journal_rows, args.id)
        node_id = args.id
    elif args.question == "bug":
        found, payload = bug_lookup(manifest, args.id)
        node_id = args.id
    elif args.question == "dependants":
        target = brief_target(manifest, args.id, "writer")
        if target is None:
            print("no task %r in this manifest" % (args.id,))
            return E_NOMATCH
        ctx = _brief_context(args.manifest, args.project)
        for line in dependants_listing(ctx, target[1]):
            print(line)
        return E_OK
    elif args.question == "reuse":
        target = brief_target(manifest, args.id, "writer")
        if target is None:
            print("no task %r in this manifest" % (args.id,))
            return E_NOMATCH
        ctx = _brief_context(args.manifest, args.project)
        failed, lines = reuse_listing(ctx, _fr.described(target[1], target[0],
                                                         manifest))
        for line in lines:
            print(line)
        return E_SEARCH if failed else E_OK
    elif args.question == "brief" and args.read:
        code, said = read_brief(manifest, args.manifest, args.project, args.id,
                                args.role, args.slice)
        if code == E_OK:
            write_exact(sys.stdout, said)
        else:
            sys.stderr.write("audit-lookup.py: %s\n" % (said,))
        return code
    elif args.question == "brief" and args.role:
        reading, problem = _skills_reading_arg(args.skills_reading)
        if problem:
            sys.stderr.write("audit-lookup.py: %s\n" % (problem,))
            return E_USAGE
        code, said = write_brief(manifest, args.manifest, args.project, args.id,
                                 args.role, args.for_session, args.beside_gate,
                                 reading)
        # MEASURED, NEVER GATED: this brief is a per-run artifact, not the
        # agent's static prompt `tools/measure-context.py --gate`'s
        # `AGENT_CEILINGS` bounds - printed so a brief that grew (a phase
        # brief's embedded diffs are the usual reason) is visible before it is
        # spent on a request, with no ceiling enforced here. Printed on
        # STDERR in the human form: stdout's "written: <path>" line is a
        # contract `drive-phase.py` parses with `written: (.+)$` to find the
        # path, and a size appended there would feed it a path that is not one.
        size = None
        if code == E_OK:
            try:
                size = os.path.getsize(said)
            except OSError:
                size = None
        if args.as_json:
            payload = {"ok": code == E_OK, "id": args.id, "role": args.role,
                      "written" if code == E_OK else "message": said}
            if size is not None:
                payload["bytes"] = size
            print(json.dumps(payload, indent=2, sort_keys=True))
        elif code == E_OK:
            print("brief for %s (%s) written: %s" % (args.id, args.role, said))
            if size is not None:
                sys.stderr.write("audit-lookup.py: %s is %d bytes\n"
                                 % (said, size))
        else:
            sys.stderr.write("audit-lookup.py: %s\n" % (said,))
        return code
    elif args.question == "brief":
        found, payload = brief_lookup(manifest, args.id)
        node_id = args.id
        if found:
            project, _config = _evio.project_config_for(args.manifest,
                                                        args.project)
            ok, gate = runs_gate_reading(project)
            if not ok:
                sys.stderr.write("audit-lookup.py: %s\n" % (gate,))
                return E_CONFIG
            payload["runsGate"] = gate
    elif args.question == "run":
        if args.id == "latest":
            if bool(args.phase) == bool(args.task):
                sys.stderr.write(
                    "audit-lookup.py: `run latest` needs exactly one of "
                    "--phase or --task\n")
                return E_USAGE
        elif args.phase or args.task:
            sys.stderr.write(
                "audit-lookup.py: --phase/--task only apply to `run "
                "latest`\n")
            return E_USAGE
        project, config = _evio.project_config_for(args.manifest, args.project)
        try:
            read = _evio.read_rows(project, config,
                                   manifest_path=os.path.abspath(args.manifest))
        except Exception as exc:
            sys.stderr.write(
                "audit-lookup.py: cannot read the evidence ledger: %s\n"
                % (exc,))
            return E_USAGE
        aliases = _evio.subject_aliases(manifest)
        found, payload = run_lookup(
            read["rows"], args.id, phase_id=args.phase, task_id=args.task,
            aliases=aliases, unreadable=read["unreadable"],
            records_lost=read.get("unreadableRecords"))
        node_id = args.id
    else:
        found, payload = file_lookup(manifest, args.path)
        node_id = args.path

    if args.as_json:
        print(json.dumps({"found": found,
                          "answer" if found else "message": payload},
                         indent=2, sort_keys=True))
    else:
        for line in _render_human(args.question, node_id, found, payload):
            print(line)
    return E_OK if found else E_NOMATCH


if __name__ == "__main__":
    from _output import safe_stdio  # same dir; sys.path[0] when run as a command
    safe_stdio()
    # `--read` prints a record through `write_exact`, and only reaches stdout's
    # buffer when `terse_cli` does not hold it: a held one is printed again
    # through the text layer, which on Windows writes a CRLF the brief carries
    # as CR CR LF. So it is a long-form flag, run unheld.
    sys.exit(_output.terse_cli(main, sys.argv[1:], success_line,
                               long_form=("--read",)))
