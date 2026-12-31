#!/usr/bin/env python3
"""
Does a recorded gate verdict bind the declared work as it stands now - ONE answer.

WHY THIS IS A MODULE AND NOT A FUNCTION IN EACH CALLER. Every writer below
stands on a recorded verdict: `commit-task-work.py` commits a task's work only under a green
run of the gate that measures it, `audit-task.py signoff` records a `passed`
sign-off only under a green run of the phase's gate, and `audit-task.py done` and
`close-phase.py` close a task or land a phase only while its newest recorded
verdict still holds (`close_refusal`). They ask the same question of the same
ledger, and a second implementation of it had fewer arms than the first: it
graded a repeated verdict by the repeat's own empty stamp and refused
it, it compared a digest the recorder had taken with its own writes left out
against one taken with them in, and it accepted an `empty-gate` row under a gate
that had since gained entries. Entry points cannot import one another, so the
rule lives here, one layer above the two modules it reads - `_evidence_io` for the
ledger and `_tree_stamp` for the digest, which are peers and cannot hold it.

THE RULE, arm by arm, each with its sentence:

  * The subject's rows are the ones carrying its ids (`_evidence_io._same_subject`),
    read from the ledger and from the records the plan holds, one per run
    (`subject_runs`), and the NEWEST by `ts` is the verdict - never the plan's
    pointer, which is a cache that a refused write leaves behind the record.
  * A ledger line that will not parse and could be the subject's row blocks: the
    verdict is then not established. A line that names another task is passed
    over and said.
  * No gate entries now: bound to no verdict (`no-gate`), unless a red recorded
    under entries after the last green is still unanswered.
  * Entries now and an `empty-gate` newest row, or a row measured under other
    entries, other resolved commands or another gate source: a different gate.
  * A newest row that is not `passed`: refused, naming it.
  * A repeated verdict is graded against the run that MEASURED it, through
    `reusedFrom`; a repeat whose source is gone from the ledger is refused.
    A row that repeated only some steps (`_evidence_io.PART_REUSED`) read the
    tree itself and is graded as measured; its sentence names the steps it
    copied and their run (`repeated_clause`).
  * The declared work's digest, with the recorder's own paths left out on both
    sides, must match the row's - a changed LIST is told apart from changed
    CONTENT, and a question the tree cannot answer is said as that.

Every refusal carries the `arm` that produced it, so a caller asking a narrower
question than a commit - a CLOSE - reads which refusal it was rather than
re-parsing the sentence.

A CLOSE NEVER VOUCHES FOR A VERDICT THAT NO LONGER HOLDS. A close refuses on
every arm of `binding` that refuses (`CLOSE_REFUSING_ARMS`) except the two where
there is no measurement to vouch for at all - no run recorded under a gate that
has entries, and an `empty-gate` row under one - because those are what
sign-off's `--no-evidence-reason` and a gate declared empty already answer, and
refusing them would refuse every phase signed off that way. The one way past a
refusal is the caller's `OVERRIDE_FLAG` with a reason, journaled as
`ACTION_CLOSE_OVERRIDDEN`.

THE DIGEST READS THE DECLARED FILES' CONTENT AND NOTHING WIDER. Whether an
undeclared file's bytes moved is the stamp's question (`_tree_stamp`'s
`content` field), and the gate row carries no content digest of undeclared
paths to compare one against: `tested_state` records the three older fields
only. A task commit stages its declared files alone, so an undeclared file is
not part of the work the verdict is bound to.

This module carries no `--selftest` of its own; its cases live in
`tests/test__verdict_binding.py`.
"""

import json
import os
import re
import subprocess
import sys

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

import _evidence_io  # noqa: E402  (the ledger, the subject rule, the recorder's own paths)
import _journal_io  # noqa: E402  (the ledger's config and its line parser)
import _loader  # noqa: E402  (load_hooks_config: checkout_top/git_to_plan, git's path base to the plan's)
import _manifest_io as _mio  # noqa: E402  (which gate measures a task or a phase)
import _manifest_vocab  # noqa: E402  (review-only entries: a read, never a step the phase gate runs)
import _tree_stamp  # noqa: E402  (the declared-work digest a gate row records)

# The one status a verdict binds as.
VERDICT_PASSED = "passed"

# The status `run-test-gate.py --record` writes for a gate that declares no
# command. It is the recorded answer for a gate that is empty NOW, and binds
# nothing under a gate that has entries.
VERDICT_EMPTY_GATE = "empty-gate"

# The command that shows an unreadable ledger line for what it is.
VERIFY_COMMAND = "audit-journal.py verify"

# The arms of `binding`'s refusals, one word each, each with why a CLOSE over
# it would vouch for a verdict that does not hold.
# a ledger file or line that could be the newest verdict cannot be read - it may be a red
ARM_UNREADABLE = "unreadable"
# a subject row names no moment, so it may be newer than every green
ARM_UNDATED = "undated"
# a red after the last green is unanswered, and emptying the gate does not answer it
ARM_RED_AFTER_GREEN = "red-after-green"
# the newest verdict says the work failed
ARM_RED = "red"
# the newest verdict repeats a run the ledger no longer holds, so what it measured is unknown
ARM_REPEAT_GONE = "repeat-gone"
# the green was measured under a different gate from the one declared now
ARM_GATE_CHANGED = "gate-changed"
# the declared files, or their list, changed after the green measured them
ARM_DIGEST_MOVED = "digest-moved"
# whether the green measured the declared files as they stand cannot be answered
ARM_DIGEST_UNANSWERABLE = "digest-unanswerable"
# NOT refusing a close: no run is recorded under a gate that has entries, or the
# newest row is an `empty-gate` answer under one - there is no measurement to
# vouch for, and sign-off's `--no-evidence-reason` and a gate declared empty
# are the records that answer that.
ARM_NO_VERDICT = "no-verdict"
ARM_EMPTY_GATE = "empty-gate"
CLOSE_REFUSING_ARMS = (ARM_UNREADABLE, ARM_UNDATED, ARM_RED_AFTER_GREEN, ARM_RED,
                       ARM_REPEAT_GONE, ARM_GATE_CHANGED, ARM_DIGEST_MOVED,
                       ARM_DIGEST_UNANSWERABLE)

# The journal action a close made over its verdict's refusal writes - `done`
# and `close-phase` alike, so one name finds every such close in the trail.
ACTION_CLOSE_OVERRIDDEN = "audit.verdict.close-overridden"

# The flag both closing verbs take for it - `commit-task-work.py`'s spelling of
# the same act, going over a verdict that refused, with the reason recorded.
OVERRIDE_FLAG = "--override-verdict"

# A `taskId` value spelled out WHOLE on a line - its closing quote included - is
# proof of whose row the line was even when the rest of it will not parse.
_TASK_ID_VALUE = re.compile(r'"taskId"\s*:\s*"((?:[^"\\]|\\.)*)"')


# --- the binding: does the newest verdict bind the work now -------------------
def label_of(ids):
    """The subject a sentence names: the task when there is one, else the phase."""
    return str((ids or {}).get("taskId") or (ids or {}).get("phaseId"))


def newest(rows):
    """The newest row by `ts`, a later row winning a tie, or None.

    BY `ts` AND NOT BY FILE ORDER, `_evidence_io.latest_by_subject`'s rule: rows
    land in one file per writer per month, so the concatenation of the ledger is
    in no meaningful order. A tie goes to the row read later, which within one
    writer's file is the row appended later. By the MOMENT `ts` names, never its
    spelling - `_evidence_io.newest_row` is that one comparison.
    """
    return _evidence_io.newest_row(rows)


# The suffix `unreadable_lines` gives a FILE it lost whole, which is a
# different repair from a line that will not parse - `blocking_sentence` says
# each in its own words.
UNREADABLE_MARK = " (unreadable)"


def blocking_sentence(who, blocking):
    """The refusal for `unreadable_lines`' blocking entries: files lost whole
    and lines that will not parse, each with the repair that fits it."""
    lost = [b for b in blocking if b.endswith(UNREADABLE_MARK)]
    lines = [b for b in blocking if not b.endswith(UNREADABLE_MARK)]
    parts = []
    if lost:
        parts.append(
            "the evidence ledger holds file(s) that could not be read at all - "
            "%s - and a file lost whole could hold %s's newest verdict, so the "
            "verdict it stands under is not established. `%s` names why for "
            "each: the first byte that is not UTF-8 text and its offset in "
            "bytes from the start of the file, or why it would not open. For a "
            "byte, restore the file from its committed copy"
            % (", ".join(b[:-len(UNREADABLE_MARK)] for b in lost), who,
               VERIFY_COMMAND))
    if lines:
        parts.append(
            "the evidence ledger holds line(s) that will not parse and could be "
            "%s's newest verdict - %s - so the verdict it stands under is not "
            "established. `%s` shows each; repair or remove it"
            % (who, ", ".join(lines), VERIFY_COMMAND))
    return "; ".join(parts)


def ledger_texts(project, config=None, directory=None):
    """`[(label, text or None)]` - every ledger file under `project`, decoded
    by the ledger's one strict decode; None where it would not open or decode.

    `directory` reads another directory of the same shape - the journal's - by
    the same rule. A file lost whole could hold the subject's newest verdict,
    so it travels as None and blocks rather than going silently missing.
    """
    config = _journal_io.load_config(project) if config is None else config
    if directory is None:
        paths = _evidence_io.ledger_files(project, config)
    else:
        try:
            paths = [os.path.join(directory, n) for n in sorted(os.listdir(directory))
                     if n.endswith(".jsonl")]
        except Exception:
            paths = []
    out = []
    for path in paths:
        try:
            text = _evidence_io.ledger_text(path)
        except Exception:
            text = None
        out.append((_journal_io.repo_relative_or_token(project, path), text))
    return out


def _row_identity(row):
    """A row's identity for a union of two copies of one ledger: its recorded
    fields, the parser's own bookkeeping left out."""
    return json.dumps(dict((k, v) for k, v in row.items()
                           if not str(k).startswith("_")), sort_keys=True)


def rows_of(texts):
    """Every parsed row in `texts`, once each by `_row_identity` - the union a
    reader of two copies of one ledger needs, so a row both copies hold is one
    row and a row only one of them holds is still read."""
    seen, rows = set(), []
    for _label, text in texts:
        if text is None:
            continue
        for row in _journal_io.rows_from_text(text)[0]:
            if row.get("_unparseable") or not isinstance(row, dict):
                continue
            key = _row_identity(row)
            if key not in seen:
                seen.add(key)
                rows.append(row)
    return rows


def unreadable_lines(project, ids, config=None, texts=None):
    """`(blocking, excused)` - the ledger lines that will not parse, as
    `"<file>:<line>"`, split by whether they could be the subject's row.

    `texts` is the ledger as `ledger_texts` reads it, or another reading of the
    same shape (a branch tip's, a worktree's); None reads the project's.

    A LINE IS EXCUSED ONLY WHEN IT PROVES WHOSE IT IS: a whole `taskId` value
    naming another task - or, for a PHASE subject, naming any task, because a
    phase's own row carries no `taskId` at all. Everything else might be the
    subject's newest verdict - a torn line can end before its `taskId` - so it
    blocks.
    """
    texts = ledger_texts(project, config) if texts is None else texts
    task_id = (ids or {}).get("taskId")
    blocking, excused = [], []
    for where, text in texts:
        if text is None:
            blocking.append("%s%s" % (where, UNREADABLE_MARK))
            continue
        raw = text.splitlines()
        parsed, torn = _journal_io.rows_from_text(text)
        numbers = [r.get("_line") for r in parsed if r.get("_unparseable")]
        if torn:
            numbers.append(len(raw))
        for number in numbers:
            line = raw[number - 1] if number and number <= len(raw) else ""
            found = _TASK_ID_VALUE.search(line)
            label = "%s:%s" % (where, number)
            if found and (task_id is None or found.group(1) != str(task_id)):
                excused.append(label)
            else:
                blocking.append(label)
    return blocking, excused


def phase_gate_lost(left, phase_gate, build=None):
    """The names in `left` the phase gate `phase_gate` (its declared entries)
    does not hold, once each, in order. The rule is the run's own
    (`_config_rules.phase_gate_only_split`): an entry of that name, or one
    resolving through `build` to the same command, with the review-only
    entries - a read the sign-off says and never runs - not counted."""
    build = build if isinstance(build, dict) else {}
    held = [e for e in phase_gate or []
            if not _manifest_vocab.review_only_entry(e, build)]
    names = set(held)
    commands = set(build.get(e, e) for e in held)
    return [e for e in dict.fromkeys(left)
            if e not in names and build.get(e, e) not in commands]


def gate_mismatch(measured, entries, source, build=None, phase_gate=None):
    """The sentence a verdict measured under a different gate earns, or None.

    THE ROW'S STEPS ARE ITS GATE: `run-test-gate` runs every declared entry in
    order and records one step per entry under the entry's name, so the names in
    order are the declaration it was measured under. A row that dropped steps for
    length is compared on the steps it kept AND on the count it dropped, so a
    gate widened past the kept steps is still a different gate. `gateSource` is
    compared when the row has one - the same names measured as a task gate and
    as its phase's fallback are different claims - and so is `gateDigest`, the
    entries beside what `meta.buildCommands` resolves each to: a name that held
    still while its command changed is a different gate too.

    THE STEPS A TASK'S RUN ADDS ARE NOT ITS GATE: the suites a narrower task
    gate's change can break are recorded after the declared steps, and
    `_evidence_io.declared_steps` - the answer the recorder digests - says
    which of a row's steps are declared. Only those are compared. A declared
    entry the run joined with the affected steps into one call is one step
    named for the entry and each of them, and `declared_steps` reads it as the
    entry, so it is compared as the entry; one whose name does not open with
    the entry is not that entry and does not bind.

    THE ENTRIES A TASK'S RUN LEFT TO THE PHASE GATE ARE ITS GATE TOO, WHILE
    THE PHASE GATE STILL HOLDS THEM: a row that lists a declared entry under
    `_evidence_io.LEFT_TO_PHASE_GATE_KEY` is one step short for the reason its
    recorded basis states (`executor.phaseGateOnly`, or the foreground bound),
    which holds only while the phase gate runs that entry. The comparison is
    made against the declaration less those entries, and each of them is asked
    of `phase_gate` - the phase's declared entries as they stand at the bind -
    so an entry dropped from the phase gate since is a mismatch naming it:
    nothing measures it any more. `phase_gate` is `entries` itself for a phase
    verdict, and for a task's verdict a caller that does not hand it over has
    not said what the phase gate holds, so a row listing an entry is refused
    rather than bound. A listed name the gate does not declare, or one the row
    also ran, describes some other gate and does not bind.

    THE ONE GATE THAT CAN NEVER BIND, AND SAID AS THAT: an entry of the gate being
    asked about that `_evidence_io.step_parts` does not read back as itself - it
    starts with `DERIVED_STEP_PREFIX`, or it is spelled as a joined step - is
    read back as one of the steps a run adds, so the row it recorded never
    holds it and no run can match. The generic sentence below would blame a
    gate that changed; this one names the entry and the reserved spelling,
    which is the only repair.
    """
    which = "task" if source == "task" else "phase"
    for entry in entries:
        if _evidence_io.is_derived_step(entry):
            return ("the %s gate entry %r starts with %r, which is reserved for "
                    "the steps a run adds beside the gate - such an entry is "
                    "read back as one of those, so no verdict can bind it; "
                    "rename the entry"
                    % (which, entry, _evidence_io.DERIVED_STEP_PREFIX))
        if _evidence_io.step_parts(entry) != (entry, []):
            return ("the %s gate entry %r carries %r, the spelling reserved for "
                    "a step that ran a gate entry joined with the steps a run "
                    "adds beside it - such an entry is read back as one of "
                    "those, so no verdict can bind it; rename the entry"
                    % (which, entry, _evidence_io.JOINED_STEP_SEPARATOR
                       + _evidence_io.DERIVED_STEP_PREFIX))
    recorded, dropped = _evidence_io.declared_steps(
        [s.get("name") for s in (measured.get("steps") or [])
         if isinstance(s, dict)], measured.get("stepsDropped"))
    now = list(entries)
    # Nothing else is asked of a listed name: one the gate does not declare
    # leaves `ran_now` whole, so the recorded steps fall short of it, and one
    # the row also ran is a step `ran_now` no longer holds.
    left = _evidence_io.left_to_phase_gate_names(measured)
    if phase_gate is None and source != "task":
        phase_gate = entries
    asked = [e for e in left if e in now]
    if asked and phase_gate is None:
        return ("it left [%s] to the phase gate, and the phase gate as it "
                "stands now was not read, so nothing says it still measures "
                "them" % (", ".join(dict.fromkeys(asked)),))
    lost = phase_gate_lost(asked, phase_gate, build)
    if lost:
        return ("it left [%s] to the phase gate, and the phase gate no longer "
                "holds %s, so nothing measures %s - a verdict that rests on a "
                "gate run elsewhere does not bind once that gate dropped the "
                "entry"
                % (", ".join(dict.fromkeys(asked)), ", ".join(lost),
                   "it" if len(lost) == 1 else "them"))
    ran_now = [e for e in now if e not in left]
    same_steps = (recorded == ran_now[:len(recorded)]
                  and len(recorded) + dropped == len(ran_now))
    was_source = measured.get("gateSource")
    was_digest = measured.get(_evidence_io.GATE_DIGEST_KEY)
    same_digest = (was_digest is None
                   or was_digest == _evidence_io.gate_digest(entries, build))
    if same_steps and same_digest and (was_source is None
                                       or was_source == source):
        return None
    if same_steps and not same_digest:
        return ("it was measured under the gate [%s] as `meta.buildCommands` "
                "resolved it then, and the same entries resolve to different "
                "commands now - a verdict about a different gate is not this "
                "gate's verdict" % (", ".join(recorded),))
    return ("it was measured under the gate [%s]%s%s, and the %s declares "
            "[%s] (%s gate) now - a verdict about a different gate is not this "
            "gate's verdict"
            % (", ".join(recorded),
               " leaving [%s] to the phase gate" % (", ".join(left),)
               if left else "",
               " (%s gate)" % (was_source,) if was_source else "",
               "task" if source == "task" else "phase",
               ", ".join(entries), source))


def red_after_green(rows):
    """The newest row measured under entries that is not `passed`, recorded
    after the last `passed` one - or None when every such red was retired.

    `rows` are one subject's rows; an `empty-gate` row is not measured under
    entries and retires nothing. With no green at all, every red counts.
    """
    ordered = _evidence_io.oldest_first(rows)
    greens = [i for i, r in enumerate(ordered)
              if r.get("status") == VERDICT_PASSED]
    tail = ordered[greens[-1] + 1:] if greens else ordered
    reds = [r for r in tail
            if r.get("status") not in (VERDICT_PASSED, VERDICT_EMPTY_GATE)]
    return reds[-1] if reds else None


def plan_records(project, manifest_path):
    """`(records, unreadable)` - the records the plan at `manifest_path`
    holds, each in its run's row shape (`_evidence_io.records_of_bodies`),
    and what that read lost: the label of each plan file that would not read
    (`plan_bodies`), then each record that is not the record's shape, as
    `_evidence_io.unreadable_records` names it."""
    bodies, lost = _evidence_io.plan_bodies(manifest_path, project)
    doc = _evidence_io.record_schema()[0]
    plan = _evidence_io.plan_said(project, manifest_path)
    return (_evidence_io.records_of_bodies(bodies, doc, plan=plan),
            list(lost) + _evidence_io.unreadable_records(bodies, doc,
                                                         plan=plan))


def subject_file_lost(lost, manifest_path, phase_id):
    """The labels among `lost` (plan files that would not read) that could
    hold the record of a subject of phase `phase_id`: the file its phase
    lives in - its shard, or the one file - matched by that file's path
    under the plan's directory, so a label read off the disk and one read at
    a branch tip (`branch:path`) are matched alike; every lost label when
    the index itself names no such file, since the index is then what was
    lost - and a lost label naming the index itself, wherever it was read:
    the index is what says which file a phase lives in, so with it lost no
    file can be said not to hold the subject's record."""
    lost = [label for label in lost or [] if not isinstance(label, dict)]
    if not lost:
        return []
    try:
        path, _sharded = _evidence_io._phase_file(manifest_path, phase_id)
    except Exception:                                          # noqa: BLE001
        path = None
    if not path:
        return list(lost)
    index = os.path.basename(manifest_path)
    tail = os.path.relpath(path, os.path.dirname(
        os.path.abspath(manifest_path))).replace(os.sep, "/")

    def names(label, end):
        said = str(label).replace(os.sep, "/").split(":")[-1]
        return said == end or said.endswith("/" + end)
    return [label for label in lost if names(label, tail)
            or names(label, index)]


def subject_runs(texts, records):
    """Every run `texts` (`ledger_texts`' shape) and `records` (`plan_records`'
    shape) hold, one entry per run: the ledger's row where both hold it - and,
    for a record that would not read, the row standing for it with every older
    run of its subject naming none (`_evidence_io.with_records`)."""
    return _evidence_io.with_records(rows_of(texts), records)[0]


def own_runs(rows, ids):
    """The runs among `rows` that are verdicts of the work `ids` names - THE ONE
    SELECTION, asked by the binding and by the member check alike. A run of
    that work (`_same_subject`, so a task's run on its phase's gate is the
    task's and never the phase's), less a base run a task's red keeps: it
    names the phase but measured the base commit for that task, so it is no
    run of either. A row standing for the subject's record that would not
    read is among them, newest (`_evidence_io.oldest_first`)."""
    return [r for r in rows or []
            if isinstance(r, dict)
            and r.get("scope") != _evidence_io.BASE_SCOPE
            and _evidence_io._same_subject(r, ids)]


def unreadable_refusal(who, row, record):
    """`binding`'s refusal over `row`, a row standing for a record that would
    not read (`_evidence_io.is_unreadable_row`), naming that record and the
    command that measures it again - or None for any other row."""
    if not _evidence_io.is_unreadable_row(row):
        return None
    entry = row[_evidence_io.UNREADABLE_ROW_KEY]
    return {"state": "refused", "arm": ARM_UNREADABLE, "row": None,
            "measured": None, "notes": [],
            "sentence": ("%s - %s's own among them, so its newest run is not "
                         "established and no older verdict can stand for it; "
                         "%s" % (_evidence_io.unreadable_records_sentence(
                             [entry]), who, record))}


def binding(project, ids, entries, source, owns, manifest_path, record,
            no_gate, config=None, build=None, texts=None, digest_root=None,
            records=None, records_lost=(), phase_gate=None):
    """`{"state", "sentence", "row", "measured", "notes"}` - whether the subject's
    newest recorded verdict binds the declared work `owns` as it stands now.

    `texts` is the ledger to read (`ledger_texts`' shape) when it is not the
    one under `project` - a landing reads the branch it would merge - and
    `digest_root` the tree whose declared files the digest is taken over when
    that is not `project` either. `records` is the plan's records to read
    beside it (`plan_records`' first half) when they are not the ones the
    plan at `manifest_path` holds - the branch's, for a landing - and
    `records_lost` the plan files that read could not read; a lost file
    holding this subject's record refuses (`ARM_UNREADABLE`), as a ledger
    file lost whole does. `phase_gate` is the phase's declared `testGate`
    entries, which `gate_mismatch` asks of every entry a task's run left to
    it.

    THE RECORDS ARE RUNS AS THE ROWS ARE: the newest run of the subject is
    read from the union, so a plan whose ledger holds no row of a run its
    record holds binds exactly as the row would have.

    `ids` is `{"taskId", "phaseId"}` for a task, `{"phaseId"}` for a phase;
    `entries`/`source` are `_manifest_io.gate_entries`' answer; `record` is the
    sentence naming the run that would supply a verdict; `no_gate` is the
    caller's own sentence for a subject no gate measures. `state` is `"bound"`,
    `"no-gate"` or `"refused"`; `row` is the newest row, so an override can name
    it; `measured` is the row that measured the tree - `row` itself, or the run a
    repeated verdict repeats; `reading`, on a verdict that reached the digest
    check, is the row whose `testedState` answers for the declared files
    (`_evidence_io.reading_row`) - a repeat over a grown list itself, else
    `measured`; `notes` are unparseable ledger lines passed over.
    """
    config = _journal_io.load_config(project) if config is None else config
    who = label_of(ids)
    texts = ledger_texts(project, config) if texts is None else texts
    blocking, excused = unreadable_lines(project, ids, config, texts=texts)
    notes = []
    if excused:
        notes.append("%d evidence ledger line(s) will not parse and each names "
                     "another task, so they were passed over: %s (`%s` shows "
                     "them)" % (len(excused), _output.some_of(excused),
                                VERIFY_COMMAND))
    out = {"state": "refused", "row": None, "measured": None, "notes": notes,
           "arm": None}
    if blocking:
        out["sentence"] = blocking_sentence(who, blocking)
        out["arm"] = ARM_UNREADABLE
        return out
    if records is None:
        records, records_lost = plan_records(project, manifest_path)
    # A PLAN FILE THAT WOULD NOT READ BLOCKS AS A LOST LEDGER FILE DOES, when
    # it is the file this subject's record lives in: its newest run may be
    # the record that read lost, and an older row read in its place is a
    # verdict nobody can say is the newest.
    lost_here = subject_file_lost(records_lost, manifest_path, ids.get("phaseId"))
    if lost_here:
        out["sentence"] = (
            "the plan file %s, which holds %s's record, could not be read, so "
            "%s's newest run - the record that read lost - is not established "
            "and no verdict found in the evidence ledger can stand for it; "
            "repair the file (`validate-manifest.py` names what is wrong with "
            "it) and %s" % (", ".join(lost_here), who, who, record))
        out["arm"] = ARM_UNREADABLE
        return out
    ledger = {"rows": subject_runs(texts, records)}
    # THE ONE ANSWER (`newest_or_unreadable`): the subject's own record not
    # the record's shape blocks as a lost file does: it gave no run, and it
    # may be the newest one.
    scope, subject = (("task", ids.get("taskId")) if ids.get("taskId")
                      else ("phase", ids.get("phaseId")))
    ask = _evidence_io.newest_or_unreadable(
        ledger["rows"], [e for e in records_lost or [] if isinstance(e, dict)],
        scope, subject)
    if ask["unreadable"]:
        out["sentence"] = (
            "%s - %s's own among them, so its newest run is not established "
            "and no older verdict can stand for it; %s"
            % (_evidence_io.unreadable_records_sentence(ask["unreadable"]),
               who, record))
        out["arm"] = ARM_UNREADABLE
        return out
    # The verdict's runs are the runs of the WORK `ids` names (`own_runs`,
    # the one selection the member check asks too). A row standing for a
    # record that would not read is the newest of them when it is the
    # subject's; the question above names it, and this is the same answer
    # for one the question was not asked about.
    rows = own_runs(ledger["rows"], ids)
    stands = unreadable_refusal(who, newest(rows), record)
    if stands is not None:
        return dict(out, **dict(stands, notes=notes))
    # A SUBJECT ROW WHOSE ts NAMES NO MOMENT BLOCKS, as an unparseable line
    # does: it cannot be placed before or after any other row, so it could be
    # the newest verdict - and ordering it first would let a green retire it.
    undated = [r for r in rows
               if _evidence_io.stamp_moment(r.get("ts")) is None]
    if undated:
        out["sentence"] = (
            "the evidence ledger and the plan's records hold %s run(s) whose ts "
            "names no moment - %s "
            "- so none of them can be placed before or after the others and "
            "any could be %s's newest verdict; the verdict it stands under is "
            "not established. `%s` shows the ledger; repair the ts or remove "
            "the row on purpose" % (
                who, ", ".join("run %s at %r" % (r.get("runId"), r.get("ts"))
                               for r in undated), who, VERIFY_COMMAND))
        out["arm"] = ARM_UNDATED
        return out
    last = newest(rows)
    out["row"] = last
    run = ("run %s at %s" % (last.get("runId"), last.get("ts")) if last else "")
    if not entries:
        red = red_after_green(rows)
        if red is not None:
            out["row"] = red
            out["sentence"] = (
                "%s declares no gate now, and a red was recorded under its gate "
                "after the last green - `%s`, run %s at %s. Neither emptying the "
                "gate nor the `%s` row recording it retires that red: record a "
                "green on a gate" % (who, red.get("status"), red.get("runId"),
                                     red.get("ts"), VERDICT_EMPTY_GATE))
            out["arm"] = ARM_RED_AFTER_GREEN
            return out
        out["state"] = "no-gate"
        out["measured"] = last
        out["sentence"] = ("%s (the newest verdict recorded for it is %s, `%s`)"
                           % (no_gate, run, last.get("status"))
                           if last is not None else no_gate)
        return out
    if last is None:
        out["sentence"] = ("no gate verdict is recorded for %s, and its gate "
                           "declares entries - %s" % (who, record))
        out["arm"] = ARM_NO_VERDICT
        return out
    if last.get("status") == VERDICT_EMPTY_GATE:
        out["sentence"] = ("%s's newest verdict is `%s` (%s), but %s; %s"
                           % (who, VERDICT_EMPTY_GATE, run,
                              gate_mismatch(last, entries, source, build,
                                            phase_gate), record))
        out["arm"] = ARM_EMPTY_GATE
        return out
    if last.get("status") != VERDICT_PASSED:
        out["sentence"] = ("%s's newest gate verdict is `%s` (%s), and it binds "
                           "only as `%s` - the gate is what decides the work is "
                           "done. Fix the work and %s"
                           % (who, last.get("status"), run, VERDICT_PASSED, record))
        out["arm"] = ARM_RED
        return out
    measured = last
    if last.get(_evidence_io.VERDICT_SOURCE) == _evidence_io.REUSED:
        origin = (last.get("reusedFrom") or {}).get("runId")
        # The newest row carrying that runId by moment, never the last in
        # ledger order: two worktrees' files concatenate in no order at all.
        measured = (_evidence_io.row_by_run(ledger["rows"], origin)
                    if origin else None)
        if measured is None:
            out["sentence"] = ("%s's newest verdict (%s) repeats run %s, which is "
                               "not in the ledger nor in any record the plan "
                               "holds, so the tree it was measured on is not "
                               "established - %s" % (who, run, origin, record))
            out["arm"] = ARM_REPEAT_GONE
            return out
    # A FIELD THE RECORD STORED ONCE, IN THE RUN IT CARRIES, AND THAT RUN NO
    # LONGER GIVES BACK (`SHARED_UNRESOLVED_KEY`) is a field of the verdict
    # nobody can read - the tested state the digest is checked against among
    # them - so it refuses naming the paths, never as the field missing.
    unresolved = [(r.get("runId"), list(r.get(
        _evidence_io.SHARED_UNRESOLVED_KEY) or []))
        for r in ([last] + ([measured] if measured is not last else []))
        if r.get(_evidence_io.SHARED_UNRESOLVED_KEY)]
    if unresolved:
        out["measured"] = measured
        out["sentence"] = (
            "%s's newest verdict (%s) stores %s once, in the run its record "
            "carries (`%s`), and that run does not give %s back, so the "
            "verdict's own fields are not established; %s"
            % (who, run, "; ".join("run %s's %s" % (r, ", ".join(
                str(p) for p in paths)) for r, paths in unresolved),
               _evidence_io.SHARED_KEY,
               "it" if sum(len(p) for _r, p in unresolved) == 1 else "them",
               record))
        out["arm"] = ARM_UNREADABLE
        return out
    out["measured"] = measured
    mismatch = gate_mismatch(measured, entries, source, build, phase_gate)
    if mismatch:
        out["sentence"] = ("%s's newest verdict is `%s` (%s), but %s; %s"
                           % (who, VERDICT_PASSED, run, mismatch, record))
        out["arm"] = ARM_GATE_CHANGED
        return out
    # A REPEAT OVER A DECLARED LIST THAT GREW read the declared files itself
    # (`_evidence_io.reading_row`): the run it copies read a shorter list, so
    # the digest is checked against the repeat's own reading.
    out["reading"] = _evidence_io.reading_row(ledger["rows"], last) or measured
    answer = digest_binding(project, manifest_path, who, owns, config,
                            out["reading"], run, record, digest_root=digest_root)
    # A ROW THAT REPEATED PART OF ITS GATE took its own reading of the tree and
    # its digest, so it binds as a measured row does; what the sentence owes
    # the reader is which of its steps it copied, and from which run.
    clause = repeated_clause(measured)
    if clause:
        answer = dict(answer, sentence="%s (%s)" % (answer["sentence"], clause))
    return dict(out, **answer)


def repeated_clause(row):
    """`"tree repeated from run R1, not run by it"` for the steps `row` copied
    from other runs, in step order, consecutive steps from one run under one
    clause - None when it copied none."""
    by_run = []
    for name, run_id in _evidence_io.repeated_step_sources(row):
        if by_run and by_run[-1][0] == run_id:
            by_run[-1][1].append(name)
        else:
            by_run.append((run_id, [name]))
    if not by_run:
        return None
    return "; ".join("%s repeated from run %s, not run by it"
                     % (", ".join(names), run_id) for run_id, names in by_run)


def declared_digest_of(project, manifest_path, config=None, digest_root=None):
    """`digest_of(files)` -> `(digest, basis)`: the declared-work digest of
    `files` under `digest_root` (else `project`), the recorder's own paths left
    out - `digest_binding`'s arithmetic, which is the gate row's. THE ONE
    reading a writer's claim record is taken and asked with: the drive
    stamping a return, the filing verb taking one a return did not carry, and
    the close and the commit asking a record's own files."""
    excluded, _dropped = _evidence_io.recorded_paths(project, manifest_path, config)

    def digest_of(files):
        return _tree_stamp.scope_digest(digest_root or project, list(files or []),
                                        excluded=excluded)
    return digest_of


def digest_binding(project, manifest_path, who, owns, config, measured, run,
                   record, digest_root=None):
    """`{"state", "sentence"}` - the declared-work half of `binding`: the measured
    row's digest against the declared files now - under `digest_root` when the
    caller names the tree being judged, else under `project`.

    The record paths are left out on this side exactly as the recorder left them
    out (`_evidence_io.recorded_paths`), which is what lets a subject declare its
    own manifest file and still be graded on the rest of its work.
    """
    excluded, _dropped = _evidence_io.recorded_paths(project, manifest_path, config)
    owns = list(owns or [])
    state = measured.get("testedState") or {}
    was = state.get("scopeDigest")
    now, basis = _tree_stamp.scope_digest(digest_root or project, owns,
                                          excluded=excluded)
    list_now = _tree_stamp.scope_list_digest(owns, excluded=excluded)
    field = _tree_stamp.field_state("scopeDigest", was, now, list_now is not None)
    if field == _tree_stamp.MOVED:
        list_was = state.get("scopeListDigest")
        if list_was is not None and list_was != list_now:
            what = ("the declared file LIST has changed since it was measured - a "
                    "scope change is a change to what the gate covered, so the "
                    "gate owes a new run on the new scope")
        elif list_was is not None:
            what = "the declared files' CONTENTS have changed since it was measured"
        else:
            what = ("the declared files, or the list of them, have changed since "
                    "it was measured (the row predates the list digest, so which "
                    "is not recorded)")
        return {"state": "refused", "arm": ARM_DIGEST_MOVED,
                "sentence": ("%s's newest verdict is `%s` (%s), but %s - "
                             "scopeDigest was %s and is %s now (%s); %s"
                             % (who, VERDICT_PASSED, run, what, was, now, basis,
                                record))}
    if field == _tree_stamp.UNANSWERABLE:
        return {"state": "refused", "arm": ARM_DIGEST_UNANSWERABLE,
                "sentence": ("%s's newest verdict is `%s` (%s), and whether it "
                             "was measured on the declared files as they stand is "
                             "not established - scopeDigest was %s and is %s now "
                             "(%s); %s" % (who, VERDICT_PASSED, run, was, now,
                                           basis, record))}
    if field == _tree_stamp.NOT_DECLARED:
        return {"state": "bound",
                "sentence": ("bound to %s (`%s`); %s declares no files the "
                             "recorder does not write itself, so the verdict word "
                             "is bound and no declared-work digest could be"
                             % (run, VERDICT_PASSED, who))}
    return {"state": "bound",
            "sentence": ("bound to %s (`%s`) - measured under the gate declared "
                         "now, and the declared-work digest it recorded matches "
                         "the declared files now. %s"
                         % (run, VERDICT_PASSED, _tree_stamp.SCOPE_LIMIT))}


# --- the close: a task's `done`, a phase's landing ------------------------------
def phase_files(phases):
    """The union of the task files `phases` declare, in plan order."""
    files = []
    for ph in phases:
        for task in (ph.get("tasks") or []):
            if isinstance(task, dict):
                files.extend(f for f in (task.get("files") or []) if f not in files)
    return files


def task_binding(project, manifest_path, manifest, phase, task, record, no_gate,
                 config=None):
    """`binding` for `task` under the gate that measures it - its own, or its
    phase's - over its declared files. `record` and `no_gate` are the caller's
    words; which gate and which files are this one answer."""
    entries, source = _mio.gate_entries(phase, task)
    build = ((manifest or {}).get("meta") or {}).get("buildCommands")
    return binding(project, {"taskId": str(task.get("id")),
                             "phaseId": str(phase.get("id"))},
                   entries, source, list(task.get("files") or []), manifest_path,
                   record, no_gate, config=config, build=build,
                   phase_gate=_mio.declared_gate_entries(phase.get("testGate")))


def phase_binding(project, manifest_path, manifest, phase, files, record,
                  no_gate, config=None, texts=None, digest_root=None,
                  records=None, records_lost=()):
    """`binding` for `phase`'s own gate over `files` - its task files, or a
    group's union when `phase` carries a group's one run. `texts`, `records`,
    `records_lost` and `digest_root` are `binding`'s: the ledger, the plan's
    records, the plan files that would not read, and the tree being judged
    when they are not the ones under `project`."""
    entries, source = _mio.gate_entries(phase, None)
    build = ((manifest or {}).get("meta") or {}).get("buildCommands")
    return binding(project, {"phaseId": str(phase.get("id"))}, entries, source,
                   files, manifest_path, record, no_gate, config=config,
                   build=build, texts=texts, digest_root=digest_root,
                   records=records, records_lost=records_lost)


# The arms a sign-off recorded with `--no-evidence-reason` answers: a green that
# no longer binds. That sign-off chose to stand on no run, so a stale green is
# not the verdict it stood on; a red, an unplaceable row or an unreadable ledger
# is still asked.
STALE_GREEN_ARMS = (ARM_REPEAT_GONE, ARM_GATE_CHANGED, ARM_DIGEST_MOVED,
                    ARM_DIGEST_UNANSWERABLE)
_RED_ARMS = (ARM_RED, ARM_RED_AFTER_GREEN)


def close_refusal(answer, signed_without_run=None):
    """The sentence a close over `answer` is refused with, or None when the
    close may stand on it - `CLOSE_REFUSING_ARMS` is the rule.

    `signed_without_run` is `{"at": <ts or None>}` when the subject's sign-off
    recorded a `--no-evidence-reason`, else None. That decision is honoured: the
    stale-green arms do not refuse, and a red refuses only when it was recorded
    AFTER the sign-off - newer evidence it never saw. A red the sign-off came
    after, it chose to stand over. With no moment for the sign-off (`at` None:
    its journal row could not be read), every red refuses, the side that cannot
    land work over a red nobody answered.
    """
    if answer.get("state") != "refused" \
            or answer.get("arm") not in CLOSE_REFUSING_ARMS:
        return None
    if signed_without_run is not None:
        arm = answer.get("arm")
        if arm in STALE_GREEN_ARMS:
            return None
        at = _evidence_io.stamp_moment(signed_without_run.get("at"))
        red = _evidence_io.stamp_moment((answer.get("row") or {}).get("ts"))
        if arm in _RED_ARMS and at is not None and red is not None \
                and red <= at:
            return None
    return answer.get("sentence")


def member_red(texts, member_id, carrier_answer, record, records=()):
    """A refusal in `binding`'s shape when a group member's own newest red - the
    newest after its last green - is newer than the carrier's run that grades the
    group, else None. `records` (`plan_records`' shape) are read beside `texts`.

    The carrier's run is the group's verdict, and a member's own rows are not
    asked by it; a red recorded on the member alone afterwards is newer evidence
    about the branch every member lands. A red whose moment cannot be placed
    refuses, the side that cannot land over it unanswered.

    The member's runs are `own_runs`, the binding's own selection - so a base
    run a member's task keeps is no run of the member here either - and a
    member whose own record would not read refuses naming that record
    (`unreadable_refusal`): it may hold the member's newest red, and the
    read gives no older run in its place."""
    rows = own_runs(subject_runs(texts, records), {"phaseId": str(member_id)})
    stands = unreadable_refusal(str(member_id), newest(rows), record)
    if stands is not None:
        return dict(stands, notes=list(carrier_answer.get("notes") or []))
    red = red_after_green(rows)
    if red is None:
        return None
    graded = carrier_answer.get("measured") or carrier_answer.get("row") or {}
    then = _evidence_io.stamp_moment(graded.get("ts"))
    when = _evidence_io.stamp_moment(red.get("ts"))
    if then is not None and when is not None and when <= then:
        return None
    return {"state": "refused", "arm": ARM_RED, "row": red, "measured": None,
            "notes": list(carrier_answer.get("notes") or []),
            "sentence": ("%s's own newest gate verdict is `%s` (run %s at %s), "
                         "recorded after the group's run %s that grades it - a "
                         "red on one member is newer evidence about the branch "
                         "every member lands. Fix the work and %s"
                         % (member_id, red.get("status"), red.get("runId"),
                            red.get("ts"), graded.get("runId"), record))}


def signoff_moment(texts, phase_id):
    """The `ts` of the newest `phase.verdict` journal row for `phase_id` in
    `texts` (`ledger_texts`' shape over the journal), or None - the moment a
    sign-off was recorded, which the plan itself does not carry."""
    rows = [r for r in rows_of(texts)
            if r.get("action") == "phase.verdict"
            and str((r.get("details") or {}).get("phaseId")) == str(phase_id)]
    last = newest(rows)
    return (last or {}).get("ts")


def close_line(answer):
    """What a close says about the verdict it stood on - one sentence for every
    answer it closed over, a refused-for-a-commit one included, so a close never
    reads as bound when it was not."""
    if answer.get("state") != "refused":
        return answer.get("sentence")
    return ("not bound, and no measurement to vouch for: %s. A close refuses "
            "only over a verdict recorded and no longer holding"
            % (answer.get("sentence"),))


def group_of(manifest, phase):
    """`(carrier, members)` - the phase whose run grades `phase`, and every phase
    that run grades, carrier first; `(phase, [phase])` for a phase graded alone.

    A GROUP'S VERDICT IS ITS CARRIER'S RUN. Group sign-off records the one run
    on the carrier and copies its pointer onto every other member with
    `testEvidence.gradedBy` naming the carrier, so a member's own ledger rows
    are none and its own binding would read as no verdict at all. Asked the way
    sign-off asked it: the carrier's gate, over the union of the members' files.
    """
    phases = [p for p in ((manifest or {}).get("phases") or [])
              if isinstance(p, dict)]
    pid = str((phase or {}).get("id"))

    def graded_by(p):
        evidence = p.get("testEvidence")
        return str(evidence.get("gradedBy")) if isinstance(evidence, dict) \
            and evidence.get("gradedBy") else None
    carrier_id = graded_by(phase or {}) or pid
    carrier = ([p for p in phases if str(p.get("id")) == carrier_id] or [phase])[0]
    members = [carrier] + [p for p in phases
                           if graded_by(p) == carrier_id
                           and str(p.get("id")) != carrier_id]
    return carrier, members


def override_details(ids, answer, reason):
    """The `details` of the row a close over its verdict's refusal writes: the
    subject, the run it went over when there is one, and the operator's reason."""
    details = dict((k, str(v)) for k, v in (ids or {}).items()
                   if k in ("taskId", "phaseId") and v is not None)
    details["reason"] = reason
    row = answer.get("row") or {}
    if row.get("runId"):
        details["runId"] = str(row["runId"])
    return details


def override_summary(ids, answer, reason):
    """The row's summary: which close, over which refusal, and why."""
    return ("%s's close was asked to stand over the verdict that refused it "
            "(%s): %s"
            % (label_of(ids), answer.get("sentence"), reason))


if __name__ == "__main__":
    from _output import safe_stdio  # same dir; sys.path[0] when run as a command
    safe_stdio()
    print(__doc__.strip())


# --- the code identity: do two commits or trees hold the same code ------------
#
# THE SHARED SOUNDNESS LIMIT of `code_key` and `code_moved`: both leave the
# recorder's paths (`_evidence_io.recorded_paths` - the plan, the journal, the
# filed returns) out, so a commit touching nothing else reads as the same code.
# A check that reads the plan while its command names no recorder path is
# therefore not re-measured by a record-only change. The gate's reuse key takes
# that limit on the same terms, and `grades_left_out` in run-test-gate.py is
# the escape: an entry naming a left-out path is measured on every run.

CODE_SAME, CODE_MOVED, CODE_UNESTABLISHED = "same", "moved", "unestablished"


def _git(where, args):
    """`(code, stdout_bytes, stderr_text)` of one git call in `where`; code 127
    and the exception's name when git could not be started."""
    try:
        done = subprocess.run(["git", "-C", where] + list(args),
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              timeout=120)
    except Exception as exc:                                   # noqa: BLE001
        return 127, b"", exc.__class__.__name__
    return (done.returncode, done.stdout,
            done.stderr.decode("utf-8", "replace").strip())


def recorded_path(path, recorded):
    """Whether the project-relative `path` is one of the prefixes `recorded`
    (`_evidence_io.recorded_paths`' first half) or lies under one."""
    return any(path == r or path.startswith(r.rstrip("/") + "/")
               for r in recorded)


def code_key(project, manifest_path, commit=None, tree=None, config=None):
    """`{key, basis, excluded, unexcluded}` - the content identity of `commit`,
    or of the live tree (`tree`, else `project`) when no commit is named, with
    the recorder's paths left out.

    A commit goes through `_tree_stamp.commit_digest` and a tree through
    `content_digest`, which hash one payload, so a commit and a clean checkout
    of it get ONE key. `key` is None, with `basis` saying why, when the content
    could not be established; a None never equals a None as an identity, and a
    caller comparing two keys has to refuse an empty one. `excluded` and
    `unexcluded` are `recorded_paths`' own answer: the exclusions as
    project-relative prefixes, and any write it could not turn into one."""
    excluded, unexcluded = _evidence_io.recorded_paths(project, manifest_path,
                                                       config)
    if commit is not None:
        key, basis = _tree_stamp.commit_digest(project, commit,
                                               excluded=excluded)
    else:
        key, basis = _tree_stamp.content_digest(
            project if tree is None else tree, excluded=excluded)
    return {"key": key, "basis": basis, "excluded": excluded,
            "unexcluded": unexcluded}


def same_code_key(one, other):
    """Whether two `code_key` answers name one code: both keys established
    and equal. An unestablished key agrees with nothing, itself included."""
    return (one.get("key") is not None and other.get("key") is not None
            and one["key"] == other["key"])


def _within(path, scope):
    return any(path == s or path.startswith(s.rstrip("/") + "/")
               for s in scope)


def code_moved(project, manifest_path, since, now, within=None, config=None,
               git=None):
    """`(verdict, paths, basis)` - whether commit `now` holds the code commit
    `since` held. `verdict` is 'same', 'moved' or 'unestablished'; a question
    that could not be asked - a commit not named, git refusing to compare - is
    never read as 'same'. `paths` are the changed paths that count, spelled
    the plan's way.

    The same commit is 'same' without asking git. Otherwise git lists the
    paths the two differ in from the checkout's top, each is spelled the
    plan's way (`checkout_top` + `git_to_plan`, so a project nested in a
    larger repository leaves out its own records and a path outside it,
    spelled with `../`, is never one), the recorder's paths are dropped, and
    when `within` is given the rest is narrowed to that declared scope
    (`_tree_stamp.declared_scope`). 'moved' when anything is left.

    `git` is a runner `(where, args) -> (code, stdout_bytes, stderr_text)`,
    injectable so a caller's own git wrapper is the one that runs."""
    run = git or _git
    if not since or not now:
        return CODE_UNESTABLISHED, [], "%s is not named" % (
            "the earlier commit" if not since else "the later commit")
    if _evidence_io.same_head(since, now):
        return CODE_SAME, [], "the same commit"
    hc = _loader.load_hooks_config(modname="audit__config")
    top = hc.checkout_top(project) or project
    code, out, err = run(top, ["diff", "--name-only", "--no-renames", "-z",
                               since, now])
    if code != 0:
        return (CODE_UNESTABLISHED, [],
                "git could not compare the two (%s)" % (err,))
    recorded = _evidence_io.recorded_paths(project, manifest_path, config)[0]
    changed = [hc.git_to_plan(p, top, project)
               for p in out.decode("utf-8", "replace").split("\0") if p]
    paths = [p for p in changed if not recorded_path(p, recorded)]
    if within is not None:
        scope = _tree_stamp.declared_scope(within)
        paths = [p for p in paths if _within(p, scope)]
    if not paths:
        return CODE_SAME, [], ("differs only inside the recorder's paths"
                               if changed else "no path differs")
    return (CODE_MOVED, paths, "moved outside the recorder's paths%s: %s"
            % ("" if within is None else " within the declared scope",
               ", ".join(paths)))


def same_tree(project, a, b, git=None):
    """`(verdict, basis)` - whether commits `a` and `b` hold one WHOLE tree
    (`git rev-parse <sha>^{tree}` equal): 'same', 'moved' or 'unestablished'.

    The identity for a reader outside the drive that reads the committed plan
    (CI): what it grades includes the plan, so the recorder's paths count here
    and a record-only commit is a move. A commit git cannot resolve is
    'unestablished', never 'same'."""
    run = git or _git
    trees = []
    for sha in (a, b):
        if not sha or str(sha).startswith("-"):
            return CODE_UNESTABLISHED, "%r is not a commit name" % (sha,)
        code, out, err = run(project, ["rev-parse", "--verify", "--quiet",
                                       "%s^{tree}" % (sha,)])
        tree = out.decode("utf-8", "replace").strip()
        if code != 0 or not tree:
            return (CODE_UNESTABLISHED,
                    "git could not resolve %s to a tree (%s)"
                    % (str(sha)[:12], err or "no output"))
        trees.append(tree)
    if trees[0] == trees[1]:
        return CODE_SAME, "both name tree %s" % (trees[0][:12],)
    return CODE_MOVED, "tree %s against tree %s" % (trees[0][:12],
                                                    trees[1][:12])
