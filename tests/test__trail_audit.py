#!/usr/bin/env python3
"""
The cases for `_trail_audit.py` - whether the plan's recorded events each have
their journal row, computed from the two and never remembered by a writer.

WHAT IS PINNED, and why each one is here rather than trusted:

- **One missing row is one gap, naming the subject and the event.** A gap that
  is counted twice, or that names only the event, sends a reader to the wrong
  place; ta1 counts occurrences rather than looking for one.
- **The row closes the gap** (ta2), so a check that reports every session as a
  gap regardless of the journal cannot pass.
- **Nothing to read is said, not passed** (ta3): an empty plan gives no gaps AND
  a `looked` of zero with a basis naming that, which the clean plan of ta2 does
  not carry.
- **Each kind of event is matched by its own key**: a gate run by its run id, a
  CI run by its `phase.ci` row, a drive stop by its decision and subject and an
  answer by its word, each row stamped no earlier than the held `at` (ta11 -
  the real writer appends after stamping `at`, so `ts` never equals it), a
  writer's claim by its start and round. Each fixture row is built from the
  writers' own constants (`_journal_io`'s event actions, `_evidence_io`'s
  moved-pointer actions, `_filed_returns`' claim action and tag), so a renamed
  action turns these red instead of leaving a fixture that matches nothing real.
- **Gaps before `since` are returned apart** (ta8), and a gap with no time of
  its own is never excused by it.
- **A `lastRun` is read on both of its branches, for a task and for a phase.**
  The record `_evidence_io.held_record` accepts is built by the writer's own
  `run_record`, and ta6 asserts it is accepted, so the fixture cannot slide
  into the refused branch unnoticed (ta6, ta7). Its own `at` is what `since`
  is compared with (ta13). A record that reader refuses still owes its run's
  row, timed by the run id's stamp alone (ta14).

Exit codes (as a command): 0 selftest pass - 1 selftest fail - 2 usage error.
"""
import sys

import _harness                                    # sets sys.path for scripts/ + hooks/
from _output import safe_stdio                     # noqa: E402
import _evidence_io                                # noqa: E402
import _filed_returns                              # noqa: E402
import _journal_io                                 # noqa: E402
import _trail_audit as M                           # noqa: E402
import _usage_core                                 # noqa: E402

SESSION = "1f7a1312-639b-4f5c-a35e-7c58ba5095b8"
OTHER = "0c3d2f8e-5a1b-4c7d-9e2f-3b4a5c6d7e8f"
RECORD = ".claude/state/sessions/drive/P9.1.20261202T162902Z.0.jsonl"
RUN = "2026-12-02T16:47:06Z.b0101d"
SELECTION_RUN = "2026-12-02T16:47:01Z.023aea"
FULL_RUN = "2026-12-02T18:00:00Z.ffff01"
CI_RUN = "46966707324"
PHASE_RUN = "2026-12-02T18:30:00Z.9a5e01"


def _session_row(session=None, record=None, task="P9.1"):
    details = {"taskId": task}
    if session:
        details["session"] = session
    if record:
        details["record"] = record
    return {"action": _journal_io.SESSION_RAN_ACTION, "ts": "2026-12-02T16:40:00Z",
            "details": details}


def _run_row(run, action):
    return {"action": action, "ts": "2026-12-02T16:47:06Z",
            "details": {"runId": run, "taskId": "P9.1", "phaseId": "P9"}}


def _ci_row(run):
    return {"action": _journal_io.PHASE_CI_ACTION, "ts": "2026-12-02T21:06:06Z",
            "details": {"phaseId": "P9", "runId": run}}


def _drive_row(action, ts, held, asked=None):
    """A drive row as `drive-phase.py`'s `_drive_rows` builds its details,
    beside the ids `_event_ids` gives it, for the `held` stop or answer -
    `asked` the stop an answer answers. The real writer stamps `ts` when it
    appends, after the held record's `at` was taken, and puts no `at` in the
    details, so neither is copied here."""
    if action == _journal_io.DRIVE_STOP_ACTION:
        details = {"decision": held.get("decision"), "subject": held.get("subject"),
                   "options": held.get("options"), "basis": held.get("basis")}
        subject = held.get("subject")
    else:
        asked = asked or {}
        details = {"word": held.get("word"), "reason": held.get("reason"),
                   "decision": asked.get("decision"),
                   "subject": asked.get("subject"), "parent": None,
                   "basis": "no owner prompt named this word"}
        subject = asked.get("subject")
    details["phaseId"] = "P9"
    if subject and subject != "P9":
        details["taskId"] = subject
    return {"action": action, "ts": ts, "details": details}


STOP = {"at": "2026-12-02T19:30:51Z", "decision": "gate-red-writer",
        "subject": "P9.1", "basis": "GATE RED: the suite is red",
        "options": ["resume", "retry", "rerun", "block"]}
ANSWER = {"word": "resume", "reason": "back to the writer's session",
          "at": "2026-12-02T19:31:10Z"}


def _claim_row(task, claim):
    return {"action": _filed_returns.WRITER_CLAIM_ACTION, "ts": claim["at"],
            "details": {"taskId": task["id"], "phaseId": "P9", "changes": [
                {"id": task["id"], "field": _filed_returns.WRITER_CLAIM_FIELD,
                 "from": None, "to": _filed_returns.record_tag(claim)}]}}


def _plan(task):
    return [{"id": "P9", "tasks": [task]}]


def _session_task(**entry):
    session = {"role": "writer", "start": "20261202T162902Z", "round": 0,
               "startedAt": "2026-12-02T16:29:02Z"}
    session.update(entry)
    return {"id": "P9.1", "sessions": [session]}


def _writer_record(run, scope, **fields):
    """A `lastRun` as the recorder writes it for a `scope` subject: the
    writer's own `run_record` over a ledger row of run `run`, `fields` laid
    over that row (`ts` is what becomes the record's `at`)."""
    row = {"runId": run, "ts": run[:20], "status": "passed", "scope": scope,
           "gateSource": scope, "steps": []}
    row.update(fields)
    return _evidence_io.run_record(row)


def _full_task():
    """A task holding one of each per-task event, and its phase one of each
    per-phase event, so a case can drop one row and see exactly that gap."""
    claim = {"start": "2026-12-02T16:29:02Z", "round": 1,
             "at": "2026-12-02T16:47:11Z", "scope": ["a.py"]}
    task = {"id": "P9.1",
            "sessions": [{"sessionId": SESSION, "record": RECORD,
                          "startedAt": "2026-12-02T16:29:02Z"}],
            "timing": {"stages": [{"kind": "selection", "runId": SELECTION_RUN,
                                   "startedAt": "2026-12-02T16:37:04Z"}]},
            "lastRun": _writer_record(RUN, "task"),
            _filed_returns.WRITER_CLAIM_FIELD: claim}
    phase = {"id": "P9", "tasks": [task],
             "lastRun": _writer_record(PHASE_RUN, "phase"),
             "fullGateRuns": [{"runId": FULL_RUN, "at": "2026-12-02T18:00:00Z"}],
             "ci": {"runId": CI_RUN, "at": "2026-12-02T21:06:04Z",
                    "conclusion": "failure"},
             "drive": {"stop": dict(STOP), "answer": dict(ANSWER)}}
    rows = [_session_row(SESSION),
            _run_row(SELECTION_RUN, _evidence_io.ACTION_MOVED["task"]),
            _run_row(RUN, _evidence_io.ACTION_MOVED["task"]),
            _run_row(FULL_RUN, _journal_io.FULL_RUN_ACTION),
            _ci_row(CI_RUN),
            _drive_row(_journal_io.DRIVE_STOP_ACTION, "2026-12-02T19:30:53Z",
                       STOP),
            _drive_row(_journal_io.DRIVE_ANSWER_ACTION, "2026-12-02T19:31:12Z",
                       ANSWER, STOP),
            _claim_row(task, claim),
            _run_row(PHASE_RUN, _evidence_io.ACTION_MOVED["phase"])]
    return [phase], rows


def _cases(check):
    bodies = _plan(_session_task(sessionId=SESSION))
    got = M.trail_gaps(bodies, [], None)
    named = [g for g in got["gaps"]
             if g["subject"] == "P9.1" and SESSION in g["says"]]
    check("ta1 a sessions entry for session S with no row gives EXACTLY one gap, "
          "and it names the task and S: %r" % (got["gaps"],),
          len(got["gaps"]) == 1 and len(named) == 1
          and named[0]["kind"] == M.KIND_SESSION and named[0]["ref"] == SESSION)

    clean = M.trail_gaps(bodies, [_session_row(SESSION)], None)
    check("ta2 ...and adding its session.ran row gives none, having looked at one "
          "session: %r" % (clean,),
          clean["gaps"] == [] and clean["before"] == []
          and clean["looked"][M.KIND_SESSION] == 1 and clean["basis"] is None)

    empty = M.trail_gaps([], [], None)
    nothing = M.trail_gaps([{"id": "P1", "tasks": [{"id": "P1.1"}]}], [], None)
    check("ta3 an empty plan gives no gaps AND says it looked at nothing - the "
          "same for a plan whose tasks hold no event: %r / %r" % (empty, nothing),
          empty["gaps"] == [] and sum(empty["looked"].values()) == 0
          and empty["basis"] == M.LOOKED_AT_NOTHING
          and nothing["gaps"] == [] and nothing["basis"] == M.LOOKED_AT_NOTHING)

    wrong = M.trail_gaps(bodies, [_session_row(OTHER)], None)
    check("ta4 a session.ran row for ANOTHER session does not close S's gap - "
          "the row is matched by the session id, not by the task: %r"
          % (wrong["gaps"],),
          len(wrong["gaps"]) == 1 and wrong["gaps"][0]["ref"] == SESSION)

    unnamed = _plan(_session_task(record=RECORD))
    absolute = "/home/someone/checkout/" + RECORD
    check("ta5 an outcome with no session is matched by its record path, an "
          "absolute row path ending in the plan's: %r"
          % (M.trail_gaps(unnamed, [_session_row(record=absolute)], None),),
          M.trail_gaps(unnamed, [_session_row(record=absolute)], None)["gaps"] == []
          and [g["ref"] for g in M.trail_gaps(unnamed, [], None)["gaps"]]
          == [RECORD]
          and M.trail_gaps(unnamed, [_session_row(
              record="/x/" + RECORD.replace("P9.1", "P9.2"))], None)["gaps"] != [])

    phases, rows = _full_task()
    whole = M.trail_gaps(phases, rows, None)
    held = [_evidence_io.held_record(phases[0], None),
            _evidence_io.held_record(phases[0]["tasks"][0],
                                     phases[0]["tasks"][0])]
    check("ta6 a plan holding one of every event, each with its row, has no gap "
          "and counts what it looked at by kind, its task's and its phase's "
          "lastRun both records held_record accepts: %r / %r" % (whole, held),
          all(record is not None and problem is None
              for record, problem in held)
          and whole["gaps"] == [] and whole["basis"] is None
          and whole["looked"] == {M.KIND_SESSION: 1, M.KIND_GATE: 4,
                                  M.KIND_CI: 1, M.KIND_DRIVE: 2,
                                  M.KIND_CLAIM: 1})

    missing = {}
    for index, row in enumerate(rows):
        less = rows[:index] + rows[index + 1:]
        missing[row["action"] + ":" + str(index)] = [
            (g["kind"], g["subject"], g["ref"])
            for g in M.trail_gaps(phases, less, None)["gaps"]]
    expected = [
        [(M.KIND_SESSION, "P9.1", SESSION)],
        [(M.KIND_GATE, "P9.1", SELECTION_RUN)],
        [(M.KIND_GATE, "P9.1", RUN)],
        [(M.KIND_GATE, "P9", FULL_RUN)],
        [(M.KIND_CI, "P9", CI_RUN)],
        [(M.KIND_DRIVE, "P9", _journal_io.DRIVE_STOP_ACTION)],
        [(M.KIND_DRIVE, "P9", _journal_io.DRIVE_ANSWER_ACTION)],
        [(M.KIND_CLAIM, "P9.1", "2026-12-02T16:29:02Z round 1")],
        [(M.KIND_GATE, "P9", PHASE_RUN)]]
    check("ta7 dropping any ONE row gives exactly that event's gap and no other "
          "- each event is matched by its own key: %r" % (missing,),
          [missing[key] for key in sorted(missing, key=lambda k: int(
              k.rsplit(":", 1)[1]))] == expected)

    moved = [dict(row) for row in rows]
    moved[5] = _drive_row(_journal_io.DRIVE_STOP_ACTION, "2026-12-02T19:30:53Z",
                          dict(STOP, decision="high-risk"))
    moved[1] = _run_row(SELECTION_RUN, _journal_io.PHASE_CI_ACTION)
    check("ta7b a drive.stop row recording another decision, and a run id under "
          "an action that is not a gate run's, close nothing: %r"
          % (M.trail_gaps(phases, moved, None)["gaps"],),
          sorted(g["kind"] for g in M.trail_gaps(phases, moved, None)["gaps"])
          == sorted([M.KIND_GATE, M.KIND_DRIVE]))

    based = _plan({"id": "P9.1", "timing": {"stages": [
        {"kind": "base", "runId": RUN}]}})
    closed = M.trail_gaps(based, [_run_row(RUN, "base.run")], None)["gaps"]
    open_gap = M.trail_gaps(based, [], None)["gaps"]
    check("ta7c a base timing stage's run is closed by the base run's own row, "
          "and with no row the gap names that action among the ones that would "
          "close it: %r" % ((open_gap, closed),),
          closed == [] and len(open_gap) == 1
          and "base.run" in open_gap[0]["says"])

    # The real writer: `stop_record` (or `unpark`'s change) stamps the held
    # `at`, then `write_drive_record` appends the row, whose `ts` is the
    # append - later, and the row carries no `at`. Matching by `ts == at` read
    # every real decision as a gap; this fixture's ts are each later than the
    # held `at`, so it tells the two readings apart.
    drive_plan = [{"id": "P9", "tasks": [],
                   "drive": {"stop": dict(STOP), "answer": dict(ANSWER)}}]
    written = [_drive_row(_journal_io.DRIVE_STOP_ACTION, "2026-12-02T19:30:53Z",
                          STOP),
               _drive_row(_journal_io.DRIVE_ANSWER_ACTION, "2026-12-02T19:31:12Z",
                          ANSWER, STOP)]
    got = M.trail_gaps(drive_plan, written, None)
    clipped = [dict(written[0], details=dict(written[0]["details"],
                                             basis="GATE RED: the s")),
               dict(written[1], details=dict(written[1]["details"],
                                             reason="back to"))]
    earlier = [dict(row, ts="2026-12-02T19:00:00Z") for row in written]
    check("ta11 a drive.stop and drive.answer row written the way "
          "write_drive_record writes them - ts later than the held at, details "
          "carrying the decision, subject and word - give no gap, even with the "
          "journal's clipped basis and reason; the same rows stamped BEFORE the "
          "held at are an earlier decision and close nothing: %r / %r"
          % (got, M.trail_gaps(drive_plan, earlier, None)["gaps"]),
          got["gaps"] == [] and got["looked"][M.KIND_DRIVE] == 2
          and M.trail_gaps(drive_plan, clipped, None)["gaps"] == []
          and sorted(g["ref"] for g in M.trail_gaps(
              drive_plan, earlier, None)["gaps"])
          == sorted([_journal_io.DRIVE_STOP_ACTION,
                     _journal_io.DRIVE_ANSWER_ACTION]))

    # The session writer logs `record` repo-relative, exactly as the plan
    # holds it (docs/audit/journal/2026-12*.jsonl); ta5 feeds only absolute
    # paths, so this is the case the relative branch answers to.
    relative = M.trail_gaps(unnamed, [_session_row(record=RECORD)], None)
    check("ta12 an outcome's repo-relative record path in the row matches the "
          "plan's relative one, an absolute one ending in it does too, and a "
          "relative path of another record does not: %r" % (relative,),
          relative["gaps"] == [] and relative["looked"][M.KIND_SESSION] == 1
          and M.trail_gaps(unnamed, [_session_row(record=absolute)],
                           None)["gaps"] == []
          and M.trail_gaps(unnamed, [_session_row(
              record=RECORD.replace("P9.1", "P9.2"))], None)["gaps"] != [])

    timed = [_session_task(sessionId=SESSION, startedAt="2026-12-02T10:00:00Z")]
    timed[0]["sessions"].append({"sessionId": OTHER,
                                 "startedAt": "2026-12-02T20:00:00Z"})
    timed[0]["sessions"].append({"sessionId": "no-time-of-its-own"})
    # An empty time sorts before every stamp, so this entry is the one that
    # tells "no time is never excused" apart from comparing whatever is there.
    timed[0]["sessions"].append({"sessionId": "empty-time", "startedAt": ""})
    split = M.trail_gaps([{"id": "P9", "tasks": timed}], [],
                         "2026-12-02T18:10:41Z")
    check("ta8 gaps before `since` are returned apart, and one with no time of "
          "its own is never excused by it: %r" % (split,),
          [g["ref"] for g in split["before"]] == [SESSION]
          and sorted(g["ref"] for g in split["gaps"])
          == sorted([OTHER, "no-time-of-its-own", "empty-time"])
          and split["since"] == "2026-12-02T18:10:41Z")

    # The record's `at` is later than the stamp its run id opens with and than
    # its `startedAt`, and `since` falls between: reading either of those as
    # the run's time would excuse a run the plan claims a trail for.
    times = {"ts": "2026-12-02T18:40:00Z", "startedAt": "2026-12-02T16:00:00Z"}
    late = [{"id": "P9", "lastRun": _writer_record(PHASE_RUN, "phase", **times),
             "tasks": [{"id": "P9.1",
                        "lastRun": _writer_record(RUN, "task", **times)}]}]
    got = M.trail_gaps(late, [], "2026-12-02T18:35:00Z")
    check("ta13 an accepted lastRun's gap is timed by the record's own `at`, "
          "not by its run id's stamp or its startedAt, when `since` is "
          "applied: %r" % (got,),
          got["before"] == []
          and [(g["subject"], g["ref"], g["at"]) for g in got["gaps"]]
          == [("P9.1", RUN, times["ts"]), ("P9", PHASE_RUN, times["ts"])])

    # No `gateSource`, so the reader refuses each; the `at` each carries is
    # not its run id's stamp, which is what tells "only the run id is read"
    # apart from reading the refused record.
    def refused(run):
        return {"runId": run, "status": "passed", "at": "2026-12-02T23:00:00Z"}

    task = {"id": "P9.1", "lastRun": refused(RUN)}
    phase = {"id": "P9", "tasks": [task], "lastRun": refused(PHASE_RUN)}
    held = [_evidence_io.held_record(task, task),
            _evidence_io.held_record(phase, None)]
    got = M.trail_gaps([phase], [], None)
    logged = M.trail_gaps([phase], [
        _run_row(RUN, _evidence_io.ACTION_MOVED["task"]),
        _run_row(PHASE_RUN, _evidence_io.ACTION_MOVED["phase"])], None)
    check("ta14 a lastRun held_record refuses still owes its run's row, for "
          "the task and the phase, timed by the run id's stamp; the rows close "
          "both: %r / %r / %r" % (held, got["gaps"], logged["gaps"]),
          all(record is None and problem is not None
              for record, problem in held)
          and [(g["subject"], g["ref"], g["at"]) for g in got["gaps"]]
          == [("P9.1", RUN, RUN[:20]), ("P9", PHASE_RUN, PHASE_RUN[:20])]
          and logged["gaps"] == [] and logged["looked"][M.KIND_GATE] == 2)

    plan_doc = {"meta": {"lastFullRun": {"runId": FULL_RUN}},
                "phases": [{"id": "P9", "tasks": []}]}
    check("ta9 a plan document's meta.lastFullRun is a gate run too, read from "
          "the document beside its inline phases: %r"
          % (M.trail_gaps([plan_doc], [], None),),
          [(g["kind"], g["subject"], g["ref"])
           for g in M.trail_gaps([plan_doc], [], None)["gaps"]]
          == [(M.KIND_GATE, "meta", FULL_RUN)]
          and M.trail_gaps([plan_doc], [_run_row(
              FULL_RUN, _journal_io.FULL_RUN_ACTION)], None)["gaps"] == [])

    junk = M.trail_gaps(bodies, [None, "text", {"action": None},
                                 _session_row(SESSION)], None)
    check("ta10 a row that is not a dict is skipped, never raised on: %r"
          % (junk,), junk["gaps"] == [])

    unplaced = {"sessionId": SESSION, "attr": "unattributed", "phaseId": None,
                "taskId": None, "in": 7}
    plan = _plan({"id": "P9.1"})
    subjects = M.session_subjects(plan, [_session_row(SESSION)])
    got = M.placed_rows([unplaced], subjects)
    check("ta20 an unattributed ledger row whose session id appears in a "
          "session.ran row is placed on that task, on a copy: %r" % (got,),
          got == [dict(unplaced, phaseId="P9", taskId="P9.1", attr="session")]
          and unplaced["taskId"] is None and unplaced["attr"] == "unattributed")

    held = M.session_subjects(_plan(_session_task(sessionId=SESSION)), [])
    phase_row = {"action": _journal_io.SESSION_RAN_ACTION,
                 "details": {"phaseId": "P9", "session": OTHER}}
    check("ta21 a shard's sessions[] places a session with no row, and a "
          "phase's session.ran row places on the phase alone: %r"
          % ((held, M.session_subjects(plan, [phase_row])),),
          held == {SESSION: ("P9", "P9.1")}
          and M.session_subjects(plan, [phase_row]) == {OTHER: ("P9", None)})

    two = _plan({"id": "P9.1"})
    two[0]["tasks"].append({"id": "P9.2"})
    check("ta22 nothing is invented: a task the plan does not hold, and a "
          "session claimed by two tasks, are placed nowhere",
          M.session_subjects(plan, [_session_row(SESSION, task="P8.1")]) == {}
          and M.session_subjects(two, [_session_row(SESSION),
                                       _session_row(SESSION, task="P9.2")]) == {})

    both = M.claimed_sessions(two, [_session_row(SESSION),
                                    _session_row(SESSION, task="P9.2")])
    check("ta22b the claims map keeps a session two tasks claim, with both "
          "places, which `session_subjects` leaves out of its single-place "
          "reading: %r" % (both,),
          both == {SESSION: {("P9", "P9.1"), ("P9", "P9.2")}})

    kept = [dict(unplaced, attr="task", phaseId="P1", taskId="P1.1"),
            dict(unplaced, sessionId=OTHER)]
    check("ta23 an attributed row keeps its place, and a session nothing names "
          "stays unattributed", M.placed_rows(kept, subjects) == kept)

    # --- a phase's session cost ---------------------------------------------
    def ran(ts, session=None, cost=None, **place):
        details = dict(place or {"taskId": "P9.1"})
        if session:
            details["session"] = session
        if cost is not None:
            details["costUsd"] = cost
        return {"action": _journal_io.SESSION_RAN_ACTION, "ts": ts,
                "details": details}

    phase = {"id": "P9", "tasks": [{"id": "P9.1"}]}
    # Handed over later-first: the rows of two journal files arrive in file
    # order, so the stamp and not the position says which entry is last.
    rows = [ran("2026-12-02T17:00:00Z", SESSION, 2.10),
            ran("2026-12-02T16:00:00Z", SESSION, 1.33),
            ran("2026-12-02T18:00:00Z", OTHER, 0.5, phaseId="P9"),
            ran("2026-12-02T18:00:00Z", "elsewhere", 9.0, taskId="P8.1"),
            ran("2026-12-02T18:00:00Z", "elsewhere-2", 9.0, phaseId="P8"),
            {"action": _journal_io.FULL_RUN_ACTION,
             "details": {"phaseId": "P9", "costUsd": 9.0}}]
    got = M.trail_cost(rows, phase)
    check("tk1 a resumed session counts its last row once, the phase's own "
          "session is included, and other phases and actions are not: %r"
          % (got,),
          abs(got["cost"] - 2.60) < 1e-9 and got["sessions"] == 2
          and got["unknown"] == [])

    got = M.trail_cost(rows + [ran("2026-12-02T19:00:00Z", SESSION)], phase)
    check("tk2 a session whose last row has no cost makes the phase's cost "
          "unknown, the rest kept as a floor: %r" % (got,),
          got["cost"] is None and got["recorded"] == 0.5
          and got["unknown"] == [SESSION] and "unknown" in got["basis"])

    held = {"id": "P9", "tasks": [_session_task(sessionId="no-row")]}
    got = M.trail_cost(rows, held)
    check("tk3 a session the plan holds with no session.ran row is not summed "
          "as nothing - the cost is unknown and names it: %r" % (got,),
          got["cost"] is None and got["unknown"] == ["no-row"]
          and got["sessions"] == 3)

    moved = {"id": "P9", "tasks": [dict(_session_task(sessionId=SESSION),
                                        id="P9.7")]}
    got = M.trail_cost(rows[:2], moved)
    check("tk4 a row under a task's earlier id is still counted through the "
          "session id the task holds: %r" % (got,),
          got["cost"] == 2.10 and got["sessions"] == 1)

    got = M.trail_cost([], phase)
    check("tk5 a phase with no session recorded is unknown, never zero: %r"
          % (got,),
          got["cost"] is None and got["recorded"] is None
          and got["sessions"] == 0 and "unknown" in got["basis"])


def _tokens(seed):
    """One model's counts under the ledger's own token fields, each distinct,
    so a row built from the wrong model or the wrong session reads apart."""
    return dict((key, seed * 10 + at)
                for at, key in enumerate(_usage_core.TOKEN_KEYS))


def _ran_by(ts, session, author=None, tokens=None, cost=None, **place):
    details = dict(place or {"taskId": "P9.1"}, session=session)
    if tokens is not None:
        details["modelTokens"] = tokens
    if cost is not None:
        details["costUsd"] = cost
    return {"action": _journal_io.SESSION_RAN_ACTION, "ts": ts,
            "actor": {"author": author, "sessionId": None, "via": "event"},
            "details": details}


def _who_cases(check):
    """Who spent it: the journal's per-session records, and the combiner that
    adds them to the ledger for the sessions the ledger does not hold."""
    two = {"claude-opus-5-5": _tokens(1), "claude-haiku-5-5": _tokens(2)}
    rows = [_ran_by("2026-12-02T17:00:00Z", OTHER, "b@example.test",
                    {"claude-opus-5-5": _tokens(3)}, 0.75),
            _ran_by("2026-12-02T16:00:00Z", OTHER, "b@example.test",
                    {"claude-opus-5-5": _tokens(9)}, 0.25),
            _ran_by("2026-12-02T16:30:00Z", SESSION, "a@example.test", two, 1.5,
                    phaseId="P9"),
            {"action": _journal_io.FULL_RUN_ACTION, "ts": "2026-12-02T18:00:00Z",
             "details": {"session": "not-a-session-row"}}]
    got = M.journal_sessions(rows)
    check("ws1 one record per session, read off its LAST row by moment, carrying "
          "who, the tokens per model, the cost, when and where: %r" % (got,),
          got == [{"sessionId": OTHER, "author": "b@example.test",
                   "tokens": {"claude-opus-5-5": _tokens(3)}, "costUsd": 0.75,
                   "ts": "2026-12-02T17:00:00Z", "taskId": "P9.1",
                   "phaseId": None},
                  {"sessionId": SESSION, "author": "a@example.test",
                   "tokens": two, "costUsd": 1.5, "ts": "2026-12-02T16:30:00Z",
                   "taskId": None, "phaseId": "P9"}])

    ledger = [{"ts": "2026-12-02T16", "author": "a@example.test",
               "sessionId": SESSION, "model": "claude-opus-5-5", "attr": "phase",
               "phaseId": "P9", "taskId": None, "in": 1, "out": 2, "cacheW5m": 3,
               "cacheW1h": 4, "cacheR": 5}]
    both = M.with_journal_sessions(ledger, got)
    ours = [row for row in both["rows"] if row.get("sessionId") == SESSION]
    theirs = [row for row in both["rows"] if row.get("sessionId") == OTHER]
    check("ws2 a session in both counts once, from the ledger, and one only the "
          "journal holds gives ledger-shaped rows, each row marked with its "
          "basis: %r" % (both,),
          ours == [dict(ledger[0], basis=M.LEDGER_BASIS)]
          and len(theirs) == 1 and len(both["rows"]) == 2
          and theirs[0]["basis"] == M.JOURNAL_BASIS
          and theirs[0]["author"] == "b@example.test"
          and theirs[0]["model"] == "claude-opus-5-5"
          and theirs[0]["ts"] == "2026-12-02T17"
          and theirs[0]["taskId"] == "P9.1" and theirs[0]["attr"] == "session"
          and all(theirs[0][key] == _tokens(3)[key]
                  for key in _usage_core.TOKEN_KEYS)
          and both["fromJournal"] == [OTHER]
          and both["noAuthor"] == [] and both["noTokens"] == []
          and ledger[0].get("basis") is None)

    alone = M.with_journal_sessions([], got)
    per_model = sorted(row["model"] for row in alone["rows"]
                       if row["sessionId"] == SESSION)
    check("ws3 SECOND DIRECTION: with no ledger row of it, the session the "
          "first case took from the ledger is built from the journal, one row "
          "per model: %r" % (per_model,),
          per_model == ["claude-haiku-5-5", "claude-opus-5-5"]
          and alone["fromJournal"] == [OTHER, SESSION])

    nameless = M.journal_sessions(
        [_ran_by("2026-12-02T16:00:00Z", "nameless", None, two),
         _ran_by("2026-12-02T16:00:00Z", "tokenless", "c@example.test"),
         _ran_by("2026-12-02T16:00:00Z", "partial", "c@example.test",
                 {"claude-opus-5-5": {"in": 4}})])
    got = M.with_journal_sessions([], nameless)
    check("ws4 a session with no author keeps its rows with author null - never "
          "a default name - and is counted; one with no whole token figure adds "
          "no row and is counted: %r" % (got,),
          got["noAuthor"] == ["nameless"]
          and got["noTokens"] == ["partial", "tokenless"]
          and sorted(set(row["sessionId"] for row in got["rows"])) == ["nameless"]
          and all(row["author"] is None for row in got["rows"])
          and "no author" in got["basis"] and "no whole token" in got["basis"])


def _selftest():
    def body(check):
        _cases(check)
        _who_cases(check)
    return _harness.run(body)


if __name__ == "__main__":
    safe_stdio()
    if "--selftest" in sys.argv[1:]:
        raise SystemExit(_selftest())
    sys.stderr.write("usage: test__trail_audit.py --selftest\n")
    raise SystemExit(2)
