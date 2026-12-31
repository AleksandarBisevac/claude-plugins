#!/usr/bin/env python3
"""
The cases for `_step_clock.py` - the drive's clock around its own steps inside
a `next` call, and the reading of its step log back into a task's stages.

The clock is driven by a fake millisecond counter, so every length below is
exact and chosen so that no two figures are equal: a step that kept a nested
step's time, or a call envelope that forgot to take one out, gives a number
the right answer does not.

Exit codes (as a command): 0 selftest pass - 1 selftest fail - 2 usage error.
"""

import json
import os
import shutil
import sys
import tempfile

import _harness                                    # sets sys.path for scripts/ + hooks/
from _output import safe_stdio                     # noqa: E402
import _step_clock as C                            # noqa: E402
import _task_timing as T                           # noqa: E402

BASE = 1767225600000   # 2026-01-01T00:00:00Z in epoch milliseconds


class _Clock(object):
    """A settable millisecond clock standing in for `_step_clock._now_ms`."""

    def __init__(self):
        self.at = BASE

    def __call__(self):
        return self.at


def _with_clock(fn):
    clock = _Clock()
    held = C._now_ms
    C._now_ms = clock
    try:
        return fn(clock)
    finally:
        C._now_ms = held


def _stamp(offset_ms):
    return T.iso_ms(BASE + offset_ms)


def _clock_cases(check):
    def run(clock):
        ctx = {"phase": "P7"}
        C.begin_call(ctx)
        clock.at += 3000
        with C.region(ctx, "claim", "P7.1"):
            clock.at += 2000
            with C.region(ctx, None):          # a proof: timed elsewhere
                clock.at += 11000
            with C.region(ctx, "explain"):
                clock.at += 500
            clock.at += 1500
        clock.at += 700
        return ctx, list(C.pending_rows(ctx))
    ctx, rows = _with_clock(run)
    by = dict((r["kind"], r) for r in rows)
    check("sc1 a step holds its own time: the claim's 15 s span less the "
          "proof inside it (timed elsewhere, so no row) and the explain step "
          "inside it is 3.5 s; the nested explain holds its 0.5 s; each row "
          "carries its span: %r" % (rows,),
          sorted(by) == ["claim", "explain"]
          and by["claim"]["ms"] == 3500 and by["explain"]["ms"] == 500
          and by["claim"]["task"] == "P7.1" and by["explain"]["task"] is None
          and by["claim"]["startedAt"] == _stamp(3000)
          and by["claim"]["endedAt"] == _stamp(18000))
    tmp = tempfile.mkdtemp()
    try:
        def finish(clock):
            clock.at = BASE + 20000
            return C.end_call(ctx, {"signal": {
                "subject": "P7.1", "step": "dispatch-writer"}}, "P7", tmp)
        problem = _with_clock(finish)
        logged, unread = C.read_log(C.log_path(tmp, "P7"))
        with open(C.log_path(tmp, "P7"), "r", encoding="utf-8") as fh:
            lines = fh.read().splitlines()
    finally:
        shutil.rmtree(tmp)
    env = [r for r in logged if r["kind"] == "drive"]
    check("sc2 the call's end writes one line per step in one append: the "
          "envelope is the 20 s call less the claim's whole 15 s span (5 "
          "s), carries the call's start and the step it printed, and every "
          "row with no task is the call's subject: %r" % (logged,),
          problem is None and unread is None and len(lines) == 3
          and len(env) == 1 and env[0]["ms"] == 5000
          and env[0]["call"] == _stamp(0) and env[0]["step"] == "dispatch-writer"
          and all(r["task"] == "P7.1" for r in logged)
          and C.CLOCK_KEY not in ctx)
    plain = {"phase": "P7"}
    with C.region(plain, "claim", "P7.1"):
        pass
    check("sc3 a context nobody started a clock on runs the body plain and "
          "records nothing, and ending it writes nothing: %r" % (plain,),
          C.pending_rows(plain) == [] and C.end_call(plain, None, "P7", "/nonexistent")
          is None)

    def cutting(clock):
        cctx = {"phase": "P7"}
        C.begin_call(cctx)
        clock.at += 4000
        with C.region(cctx, "judge", "P7.2"):
            clock.at += 6000
            C.cut(cctx, "P7.2")
            clock.at += 1000
        clock.at += 2000
        tail = C._cut_envelope(C._clock(cctx), clock.at, "P7.2")
        return C.pending_rows(cctx), tail
    rows, tail = _with_clock(cutting)
    cuts = [r for r in rows if r["kind"] == "drive"]
    judge = [r for r in rows if r["kind"] == "judge"]
    check("sc4 a cut inside an open step ends the envelope there with only the "
          "time before the step (4 s), and the step's remaining second is not "
          "taken from the next part twice - that part is the 2 s after it: "
          "%r / %r" % (rows, tail),
          [c["ms"] for c in cuts] == [4000] and tail["ms"] == 2000
          and judge[0]["ms"] == 7000)


def _decorator_cases(check):
    calls = []

    @C.timed("integrate")
    def integrate_member(ctx, phase, task):
        calls.append(task["id"])
        return "merged"

    def run(clock):
        ctx = {"phase": "P7"}
        C.begin_call(ctx)
        got = integrate_member(ctx, {"id": "P7"}, {"id": "P7.3"})
        return got, C.pending_rows(ctx)
    got, rows = _with_clock(run)
    check("sc5 a decorated drive function returns what it returns and leaves "
          "a row of its kind for the task its `task` argument names: %r"
          % (rows,),
          got == "merged" and calls == ["P7.3"]
          and [(r["kind"], r["task"]) for r in rows] == [("integrate", "P7.3")]
          and integrate_member.__name__ == "integrate_member")

    @C.timed("judge")
    def by_id(ctx, task_id, raise_it=False):
        if raise_it:
            raise ValueError("stop")
        return task_id

    def raising(clock):
        ctx = {"phase": "P7"}
        C.begin_call(ctx)
        try:
            by_id(ctx, "P7.4", raise_it=True)
        except ValueError:
            pass
        return C.pending_rows(ctx)
    rows = _with_clock(raising)
    check("sc6 a step that raises - the drive's stops do - still leaves its "
          "row, and `task_id` names the task: %r" % (rows,),
          [(r["kind"], r["task"]) for r in rows] == [("judge", "P7.4")])
    check("sc7 the said subject reads a signal's own fields, a plain print's "
          "signal block, a wave's members, and falls back with no step",
          C.said_subject({"verb": "dispatch", "subject": "P7.1",
                          "step": "dispatch-writer"}, "P7")
          == ("P7.1", "dispatch-writer", [])
          and C.said_subject({"signal": {"subject": "P7", "step": "dispatch-wave",
                                         "members": [{"subject": "P7.1"},
                                                     {"subject": "P7.2"}]}}, "P7")
          == ("P7", "dispatch-wave", ["P7.1", "P7.2"])
          and C.said_subject(("stopped", "x"), "P7") == ("P7", None, []))


def _call_row(start, end, subject, step, members=()):
    return {"kind": "drive", "task": subject, "startedAt": _stamp(start),
            "endedAt": _stamp(end), "ms": end - start, "call": _stamp(start),
            "step": step, "members": list(members)}


def _fold_cases(check):
    """A task's window, first start at 0 and closed at 600 s, read from a step
    log in which the drive served it, a sibling, and a wave."""
    task = {"id": "P7.1", "status": "in_progress",
            "timing": {"firstStartedAt": _stamp(0), "stages": [
                T.make_stage("writer", _stamp(10000), 90000, "session"),
                T.make_stage("gate", _stamp(250000), 40000, "ledger",
                             run_id="g1"),
                T.make_stage("reviewer", _stamp(350000), 20000, "session")]}}
    rows = [
        _call_row(0, 10000, "P7.1", "dispatch-writer"),
        _call_row(100000, 108000, "P7.2", "dispatch-writer"),
        _call_row(160000, 170000, "P7.1", "dispatch-gate"),
        _call_row(290000, 300000, "P7", "dispatch-wave", ["P7.1", "P7.2"]),
        dict(_call_row(420000, 430000, "P7.1", "close"), step="close"),
        {"kind": "claim", "task": "P7.1", "startedAt": _stamp(422000),
         "endedAt": _stamp(426000), "ms": 4000},
        {"kind": "claim", "task": "P7.2", "startedAt": _stamp(102000),
         "endedAt": _stamp(104000), "ms": 2000},
    ]
    journal = [
        {"action": "drive.stop", "ts": T.iso_ms(BASE + 500000)[:19] + "Z",
         "details": {"phaseId": "P7", "decision": "gate-red", "subject": "P7.1"}},
        {"action": "drive.answer", "ts": T.iso_ms(BASE + 560000)[:19] + "Z",
         "details": {"phaseId": "P7", "decision": "gate-red", "subject": "P7.1"}},
    ]
    held = task["timing"]["stages"]
    got = C.task_stages(task, rows, "P7", held, journal, BASE + 600000, "log")
    kinds = [(g["kind"], g["startedAt"], g["ms"]) for g in got]
    queued = [g for g in got if g["kind"] == "queued"]
    check("sc8 the task's own steps come back under their kinds, a sibling's "
          "step does not: %r" % (kinds,),
          [k for k in kinds if k[0] == "claim"] == [("claim", _stamp(422000), 4000)]
          and all(T.stage_problems(g) == [] for g in got))
    check("sc9 the time after the task's writer while the drive served the "
          "sibling is queued behind it, in the call and after it, with a reason "
          "naming the sibling and its step; the time after the wave's call is "
          "the wave barrier, less the task's own review inside it: %r"
          % ([(q["startedAt"], q["ms"], q["reason"]) for q in queued],),
          [(q["startedAt"], q["ms"]) for q in queued]
          == [(_stamp(100000), 8000), (_stamp(108000), 52000),
              (_stamp(300000), 50000), (_stamp(370000), 50000)]
          and queued[0]["reason"].startswith("behind P7.2: a next call")
          and queued[1]["reason"].startswith("behind P7.2: the main loop ran")
          and queued[2]["reason"].startswith("wave barrier")
          and queued[3]["reason"] == queued[2]["reason"])
    shared = [g for g in got if g["kind"] == "drive" and g.get("reason")]
    decided = [g for g in got if g["kind"] == "decision"]
    check("sc10 the wave's own call is the drive's work for its member, shared, "
          "and a decision about the task is held stop to answer; neither "
          "overlaps a stage the task already holds: %r / %r"
          % (shared, decided),
          [(g["startedAt"], g["ms"]) for g in shared] == [(_stamp(290000), 10000)]
          and [(g["startedAt"], g["ms"], g["reason"]) for g in decided]
          == [(_stamp(500000), 60000, "gate-red")])
    done = dict(task, status="done", completedAt=T.iso_ms(BASE + 600000))
    done["timing"] = dict(task["timing"],
                          stages=held + [s for s in got])
    line = T.timeline(done)
    check("sc11 folded into the record, the timeline sums to the window, the "
          "drive's calls about the task are its own, and what stays "
          "unattributed is only what no record explains - after a call about "
          "the task itself the log cannot say what the main loop did: the 80 "
          "s before its gate run, the 70 s between its close call and the "
          "decision, the 40 s after the answer: %r"
          % ({k: line[k] for k in ("byKind", "unattributedMs")},),
          sum(line["byKind"].values()) + line["unattributedMs"] == 600000
          and line["byKind"]["queued"] == 160000
          and line["byKind"]["reviewer"] == 20000
          and line["byKind"]["decision"] == 60000
          and line["unattributedMs"] == 80000 + 70000 + 40000)
    none = C.task_stages(dict(task, timing={"stages": []}), rows, "P7", [], [],
                         BASE + 600000, "log")
    check("sc12 a task with no first start gives nothing - no window to wait "
          "in: %r" % (none,), none == [])
    tmp = tempfile.mkdtemp()
    try:
        path = os.path.join(tmp, "P7.steps.jsonl")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(json.dumps({"kind": "drive"}) + "\n{cut short\n")
        read, problem = C.read_log(path)
        missing = C.read_log(os.path.join(tmp, "none.jsonl"))
    finally:
        shutil.rmtree(tmp)
    check("sc13 a log line cut short is skipped, and no log is no rows with no "
          "problem: %r / %r" % (read, missing),
          read == [{"kind": "drive"}] and problem is None and missing == ([], None))


def _backwards_cases(check):
    """A wall clock set back while a step runs, and a log row nobody wrote
    whole: neither may leave a stage the close refuses."""
    class _Wall(object):
        """`time` with a wall clock stepping back an hour on every read and
        the real monotonic clock."""
        def __init__(self):
            self.at = 1767225600.0

        def time(self):
            self.at -= 3600.0
            return self.at

        def monotonic(self):
            return time_monotonic()

    import time as _time
    time_monotonic = _time.monotonic
    held = C.time
    C.time = _Wall()
    try:
        readings = [C._now_ms() for _i in range(5)]
    finally:
        C.time = held
    check("sc14 the clock never steps back: readings taken while the wall "
          "clock is set back an hour each time still only grow: %r"
          % (readings,),
          all(b >= a for a, b in zip(readings, readings[1:])))

    def stepped(clock):
        ctx = {"phase": "P7"}
        C.begin_call(ctx)
        with C.region(ctx, "claim", "P7.1"):
            clock.at += 4000
            with C.region(ctx, "explain", "P7.1"):
                clock.at += 1000
                clock.at -= 6000        # the wall clock is set back
            clock.at += 8000
        return C.pending_rows(ctx)
    rows = _with_clock(stepped)
    task = {"id": "P7.1", "timing": {"firstStartedAt": _stamp(-1000)}}
    stages = C.task_stages(task, rows, "P7", [], [], BASE + 10000, "log")
    spans = [T.epoch_ms(r["endedAt"]) - T.epoch_ms(r["startedAt"]) for r in rows]
    check("sc15 a nested step whose end reads before its start, and the step "
          "around it whose own time would then exceed its span: each row ends "
          "no earlier than it starts and holds no more than its span, so every "
          "stage read from them grades: %r / %r" % (rows, stages),
          len(rows) == 2 and len(stages) == 2
          and all(0 <= r["ms"] <= span for r, span in zip(rows, spans))
          and all(T.stage_problems(st) == [] for st in stages))

    old = [{"kind": "judge", "task": "P7.1", "startedAt": _stamp(0),
            "endedAt": _stamp(1000), "ms": 5000},
           {"kind": "judge", "task": "P7.1", "startedAt": _stamp(2000),
            "endedAt": _stamp(3000), "ms": "a lot"},
           dict(_call_row(4000, 5000, "P7.2", "dispatch-writer"), members=7)]
    got = C.task_stages(task, old, "P7", [], [], BASE + 10000, "log")
    judged = [g for g in got if g["kind"] == "judge"]
    check("sc16 a row an older clock wrote with more time than its span comes "
          "back held to its span, one whose length is not a number is skipped, "
          "and a call row whose members are not a list reads as none: %r"
          % (got,),
          [(g["startedAt"], g["ms"]) for g in judged] == [(_stamp(0), 1000)]
          and all(T.stage_problems(g) == [] for g in got))

    def claiming(clock):
        ctx = {"phase": "P7"}
        C.begin_call(ctx)
        with C.region(ctx, "judge"):
            clock.at += 2000
        claimed = C.claim_pending(ctx, "P7.1")
        with C.region(ctx, "explain"):
            clock.at += 500
        return ctx, claimed
    tmp = tempfile.mkdtemp()
    try:
        ctx, claimed = _with_clock(claiming)
        _with_clock(lambda clock: C.end_call(ctx, {"signal": {
            "subject": "P7.2", "step": "dispatch-writer"}}, "P7", tmp))
        logged, _unread = C.read_log(C.log_path(tmp, "P7"))
    finally:
        shutil.rmtree(tmp)
    by = dict((r["kind"], r["task"]) for r in logged)
    check("sc17 the rows a close claimed for its task are written to the log "
          "under that task, not under the subject the call printed; a row "
          "timed after the claim is the subject's: %r" % (logged,),
          [r["task"] for r in claimed] == ["P7.1"]
          and by == {"judge": "P7.1", "explain": "P7.2", "drive": "P7.2"})


def _selftest():
    def body(check):
        _clock_cases(check)
        _decorator_cases(check)
        _fold_cases(check)
        _backwards_cases(check)
    return _harness.run(body)


if __name__ == "__main__":
    safe_stdio()
    if "--selftest" in sys.argv[1:]:
        raise SystemExit(_selftest())
    sys.stderr.write("usage: test__step_clock.py --selftest\n")
    raise SystemExit(2)
