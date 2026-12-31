#!/usr/bin/env python3
"""
The cases for `_task_timing.py` - the one home of a task's timing record.

Every writer that records a stage and every reader that prints one goes
through this module, so the suite asks it the questions a reader of the
figures would ask: do the parts add up to the window, and when a source is
missing, is that said rather than read as zero.

THE FIXTURE WINDOW IS NOT COVERED BY ITS STAGES ON PURPOSE. A summary that
dropped the remainder, or reported the window as the stage total, agrees with
the right answer only when the stages cover the whole window - so the fixture
leaves a gap of a size no stage has, and the remainder is asserted exactly.

Exit codes (as a command): 0 selftest pass - 1 selftest fail - 2 usage error.
"""

import copy
import json
import os
import sys

import _harness                                    # sets sys.path for scripts/ + hooks/
import _output                                     # noqa: E402  (PLUGIN_ROOT, to read the schema)
from _output import safe_stdio                     # noqa: E402
import _json_schema                                # noqa: E402  (the repo's reader of the published schema)
import _task_timing as T                           # noqa: E402


def _stage(kind, start, ms, basis="journal:fixture", **kw):
    return T.make_stage(kind, start, ms, basis, **kw)


def _timed_task(**kw):
    # The window is 600000 ms; the stages below cover 410000 of it, so the
    # remainder (190000) is a figure no single stage or partial sum equals.
    t = {"id": "P0.1", "title": "t", "status": "done",
         "startedAt": "2026-01-01T00:07:00Z",
         "completedAt": "2026-01-01T00:10:00Z",
         "timing": {"firstStartedAt": "2026-01-01T00:00:00Z", "stages": [
             _stage("writer", "2026-01-01T00:00:00Z", 200000, round=1),
             _stage("gate", "2026-01-01T00:03:20Z", 100000, run_id="r1"),
             _stage("gate", "2026-01-01T00:05:00Z", 50000, run_id="r2"),
             _stage("reviewer", "2026-01-01T00:08:00Z", 60000,
                    basis="result:reviewer")]}}
    t.update(kw)
    return t


def _schema_defs():
    path = os.path.join(_output.PLUGIN_ROOT, "schema", "audit-plan.schema.json")
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)["$defs"]


def _schema_kinds():
    return _schema_defs()["timingStage"]["properties"]["kind"]["enum"]


# --- cases --------------------------------------------------------------------
def _cases(check):
    # --- the summary: parts add up to the window ---
    task = _timed_task()
    s = T.summarize(task)
    by = s.get("byKind") or {}
    parts = sum(v["ms"] for v in by.values()) + (s.get("unattributedMs") or 0)
    check("tt1 a summary of a task whose stages cover PART of its window gives "
          "per-kind totals, the window from timing.firstStartedAt to completedAt, "
          "and the remainder as unattributed - and the parts add up to the "
          "window: %r" % (s,),
          s.get("windowMs") == 600000
          and by.get("writer", {}).get("ms") == 200000
          and by.get("gate", {}).get("ms") == 150000
          and by.get("reviewer", {}).get("ms") == 60000
          and s.get("unattributedMs") == 190000
          and parts == s.get("windowMs")
          and s.get("missing") == [])
    check("tt2 ...and the window is read from firstStartedAt, not the restarted "
          "startedAt (which would give 180000), and each figure carries the "
          "record it was read from: %r" % (s,),
          s.get("windowMs") != 180000
          and "firstStartedAt" in (s.get("windowBasis") or "")
          and "completedAt" in (s.get("windowBasis") or "")
          and by.get("gate", {}).get("basis") == ["journal:fixture"]
          and by.get("reviewer", {}).get("basis") == ["result:reviewer"]
          and by.get("gate", {}).get("stages") == 2)
    check("tt3 SECOND-DIRECTION CASE: a kind no stage recorded is ABSENT from "
          "the per-kind totals rather than present at zero - a zero there would "
          "read as a stage that was measured and took no time: %r"
          % (sorted(by),), sorted(by) == ["gate", "reviewer", "writer"])

    # --- the summary: a missing source is named, and there is no total ---
    open_task = _timed_task(completedAt=None)
    so = T.summarize(open_task)
    check("tt4 a task with no completedAt: the summary names `completedAt` as "
          "missing and gives no window, no attributed total and no remainder: "
          "%r" % (so,),
          so.get("missing") == ["completedAt"] and so.get("windowMs") is None
          and so.get("unattributedMs") is None
          and so.get("attributedMs") is None)
    bare = {"id": "P0.2", "title": "t", "status": "done",
            "startedAt": "2026-01-01T00:00:00Z",
            "completedAt": "2026-01-01T00:10:00Z"}
    sb = T.summarize(bare)
    check("tt5 a task with no timing at all: the summary names `timing` as "
          "missing and gives no total - startedAt is NOT taken in its place, "
          "since a restart re-stamps it: %r" % (sb,),
          "timing" in (sb.get("missing") or []) and sb.get("windowMs") is None
          and sb.get("unattributedMs") is None and sb.get("attributedMs") is None
          and not sb.get("byKind"))
    nofirst = _timed_task()
    nofirst["timing"] = {"stages": list(nofirst["timing"]["stages"])}
    sn = T.summarize(nofirst)
    check("tt6 ...and a timing record with no firstStartedAt names THAT field "
          "rather than reading the window from startedAt: %r" % (sn,),
          sn.get("missing") == ["timing.firstStartedAt"]
          and sn.get("windowMs") is None)
    check("tt7 SECOND-DIRECTION CASE: a complete record names nothing missing - "
          "the case that fails if `missing` is filled unconditionally: %r"
          % (s.get("missing"),), s.get("missing") == [])

    # --- a stage, and the validator's reading of one ---
    good = _stage("commit", "2026-01-01T00:09:00Z", 1200, round=2, run_id="x")
    check("tt8 make_stage builds the stage the schema describes, carrying round "
          "and runId only when given: %r" % (good,),
          good == {"kind": "commit", "startedAt": "2026-01-01T00:09:00Z",
                   "ms": 1200, "basis": "journal:fixture", "round": 2,
                   "runId": "x"}
          and sorted(_stage("wait", "2026-01-01T00:00:00Z", 0))
          == ["basis", "kind", "ms", "startedAt"])
    probs = {
        "kind": T.stage_problems(dict(good, kind="lunch")),
        "ms": T.stage_problems(dict(good, ms=-1)),
        "basis": T.stage_problems(dict((k, v) for k, v in good.items()
                                       if k != "basis")),
        "good": T.stage_problems(good),
    }
    check("tt9 stage_problems: an unknown kind, a negative ms and a missing "
          "basis are each ONE problem naming its field, and a well-formed stage "
          "has none: %r" % (probs,),
          len(probs["kind"]) == 1 and "kind" in probs["kind"][0]
          and len(probs["ms"]) == 1 and "ms" in probs["ms"][0]
          and len(probs["basis"]) == 1 and "basis" in probs["basis"][0]
          and probs["good"] == [])
    check("tt10 the closed list of kinds is the schema's enum, item for item - "
          "the validator and the schema read one list: module=%r schema=%r"
          % (list(T.KINDS), _schema_kinds()),
          list(T.KINDS) == _schema_kinds()
          and list(T.KINDS) == ["writer", "proof", "gate", "selection", "base",
                                "reviewer", "commit", "wait", "queued",
                                "decision", "drive", "integrate", "claim",
                                "judge", "explain", "ciPoll"])
    # A proof stage (the red-first run) is a stage like any other: it passes
    # the validator, it lands in the per-kind totals, and the schema's enum
    # names it. Each half is asserted apart so a list that gained the word in
    # one place only cannot pass on the other's strength.
    pstage = _stage("proof", "2026-01-01T00:04:00Z", 90000,
                    basis="stamp-verification red")
    ptask = _timed_task()
    ptask["timing"]["stages"].append(pstage)
    psum = T.summarize(ptask)
    check("tt10c a stage of kind proof validates, KINDS and the schema's enum "
          "both hold it exactly once, and summarize totals it as its own kind "
          "beside the gate's (the gate total stays 150000): %r"
          % (psum["byKind"],),
          T.stage_problems(pstage) == []
          and list(T.KINDS).count("proof") == 1
          and _schema_kinds().count("proof") == 1
          and psum["missing"] == []
          and psum["byKind"]["proof"]["ms"] == 90000
          and psum["byKind"]["proof"]["stages"] == 1
          and psum["byKind"]["gate"]["ms"] == 150000)
    defs = _schema_defs()
    keys = {"timing": (sorted(T.TIMING_KEYS), sorted(defs["timing"]["properties"])),
            "stage": (sorted(T.STAGE_KEYS),
                      sorted(defs["timingStage"]["properties"]))}
    check("tt10b ...and so are the keys of the record and of a stage, the "
          "vocabulary the validator's unknown-key warning reads: %r" % (keys,),
          all(mine == theirs for mine, theirs in keys.values())
          and keys["stage"][0] == ["basis", "endedAt", "kind", "ms", "reason",
                                   "round", "runId", "startedAt"]
          and keys["timing"][0] == ["firstStartedAt", "stages", "traceId"])

    # --- the writers: append, and the first start ---
    before = copy.deepcopy(task)
    extra = _stage("wait", "2026-01-01T00:09:30Z", 500)
    timing = T.append_stage(task, extra)
    check("tt11 append_stage returns the task's timing with the stage last and "
          "the first start kept, and leaves the task it was handed untouched: "
          "%r" % (timing,),
          timing["stages"][-1] == extra
          and len(timing["stages"]) == len(before["timing"]["stages"]) + 1
          and timing["firstStartedAt"] == "2026-01-01T00:00:00Z"
          and task == before)
    fresh = T.append_stage({"id": "P0.3"}, extra)
    check("tt12 ...and on a task with no record it starts one holding that "
          "stage alone, with no first start invented: %r" % (fresh,),
          fresh == {"stages": [extra]})
    # An identical stage is held once however many writes carry it; a stage
    # differing in any ONE of the identity fields is a separate stage.
    base = _stage("wait", "2026-01-01T00:09:30Z", 500, round=2, run_id="r9")
    held = {"id": "P0.4", "timing": {"stages": [base]}}
    again = T.append_stage(held, dict(base))
    check("tt31 append_stage with a stage whose kind, startedAt, ms, runId and "
          "round the record already holds returns the record unchanged, once: %r"
          % (again,),
          again == held["timing"] and len(again["stages"]) == 1
          and again is not held["timing"])
    differing = {"kind": _stage("gate", base["startedAt"], 500, round=2, run_id="r9"),
                 "startedAt": _stage("wait", "2026-01-01T00:09:31Z", 500,
                                     round=2, run_id="r9"),
                 "runId": _stage("wait", base["startedAt"], 500, round=2,
                                 run_id="r10"),
                 "round": _stage("wait", base["startedAt"], 500, round=3,
                                 run_id="r9"),
                 "ms": _stage("wait", base["startedAt"], 501, round=2,
                              run_id="r9")}
    counts = dict((field, len(T.append_stage(held, s)["stages"]))
                  for field, s in differing.items())
    check("tt32 ...and a stage differing in any one of those fields is "
          "appended, never taken for a duplicate: %r" % (counts,),
          sorted(counts) == ["kind", "ms", "round", "runId", "startedAt"]
          and all(n == 2 for n in counts.values()))
    _background_gate_case(check)
    # The identity is public because the drive's `stage_args` reads it: a
    # stage differing only in round is a different stage to both.
    rounds = [_stage("wait", base["startedAt"], 500, round=n, run_id="r9")
              for n in (1, 2)]
    kept = T.append_stage({"timing": T.append_stage({}, rounds[0])}, rounds[1])
    again = T.append_stage({"timing": kept}, dict(rounds[0]))
    check("tt32r stage_identity tells two stages differing only in round "
          "apart: append_stage keeps both and drops an exact repeat of "
          "either: %r" % ([st.get("round") for st in again["stages"]],),
          T.stage_identity(rounds[0]) != T.stage_identity(rounds[1])
          and [st["round"] for st in kept["stages"]] == [1, 2]
          and [st["round"] for st in again["stages"]] == [1, 2])
    once = {"timing": T.append_stage({}, extra)}
    twice = T.append_stage(once, dict(extra))
    check("tt33 ...a stage with no round or run id is identified by what it "
          "has: the same one is not added twice, one with a round is: %r"
          % (twice,),
          len(twice["stages"]) == 1
          and len(T.append_stage(once, dict(extra, round=1))["stages"]) == 2)
    kept = T.first_start(task, "2026-02-02T00:00:00Z")
    born = T.first_start({"id": "P0.3"}, "2026-02-02T00:00:00Z")
    check("tt13 first_start sets firstStartedAt once and never moves it: a "
          "record that has one keeps it, one that has none takes the start "
          "given: kept=%r born=%r" % (kept.get("firstStartedAt"), born),
          kept.get("firstStartedAt") == "2026-01-01T00:00:00Z"
          and kept.get("stages") == task["timing"]["stages"]
          and born == {"firstStartedAt": "2026-02-02T00:00:00Z", "stages": [],
                       "traceId": T.trace_id_for("P0.3", "2026-02-02T00:00:00Z")})


def _background_gate_case(check):
    """A gate left to the background, as the drive times it: the writer and
    the gate are handed out in one whole second, so their two waits share a
    kind and a start and carry no run id; the recorder appends the run's
    selection and gate stages; then the drive reads the run back twice - off
    its launch, and off the repeat that names the run - and each read carries
    the gate's wait again."""
    hand_out, run_id, began = "2026-11-18T05:00:00Z", "2026-11-18T05:00:03Z.r1", \
        "2026-11-18T05:00:03Z"
    gate_wait = _stage("wait", hand_out, 3000, "hand-out stamped by the drive -> "
                       "start of run %s" % (run_id,))
    task = {"id": "P0.5", "timing": {"firstStartedAt": hand_out, "stages": [
        _stage("wait", hand_out, 0, "hand-out stamped by the drive -> startedAt "
               "in session record P0.5.0.jsonl")]}}
    run, _gaps = T.run_stages(run_id, began, 12, 66, "run %s's record" % (run_id,))
    task["timing"] = T.append_run_stages(task, run)
    for _read in ("launch", "repeat naming the run"):
        task["timing"] = T.append_run_stages(task, run)
        task["timing"] = T.append_stage(task, dict(gate_wait))
    kinds = [s["kind"] for s in task["timing"]["stages"]]
    waits = [s for s in task["timing"]["stages"] if s["kind"] == "wait"
             and "start of run %s" % (run_id,) in s["basis"]]
    gate = [s for s in task["timing"]["stages"] if s["kind"] == "gate"]
    # Where the wait ends, read with the module's own stamp arithmetic: the
    # whole second `ms` before the run's start must be the hand-out.
    ends_at_run = len(waits) == 1 and len(gate) == 1 \
        and T.stamp_less(gate[0]["startedAt"], waits[0]["ms"]) == hand_out \
        and gate[0]["runId"] == run_id
    # Red against the four-field identity (no length): the gate's wait shares
    # the writer's kind and start, was taken for it, and `waits` came back
    # empty. The second read is the other direction - one wait, never two.
    check("tt34 a background gate read back off its launch and again off the "
          "repeat that names its run records one gate stage and one selection "
          "stage, and one wait from the hand-out ending where the run began - "
          "beside the writer's wait of the same second, never taken for it: %r"
          % (task["timing"]["stages"],),
          kinds.count("gate") == 1 and kinds.count("selection") == 1
          and kinds.count("wait") == 2 and ends_at_run)


def _unreadable_cases(check):
    """A record the summary cannot read is NAMED, and gives no figure.

    Every fixture keeps a valid first start and completion, so a summary that
    read past the unreadable part would still have a window to report - which
    is exactly the figure these cases say must not appear."""
    shapes = {"object": {"writer": {"ms": 1000}}, "string": "writer 1000"}
    for name, value in sorted(shapes.items()):
        task = _timed_task()
        task["timing"] = {"firstStartedAt": "2026-01-01T00:00:00Z",
                          "stages": value}
        s = T.summarize(task)
        check("tt14 a `stages` value that is not a list (%s) is named under "
              "missing as `timing.stages`, and the summary gives no window, no "
              "attributed and no unattributed figure - it is not read as a "
              "record of no stages, whose whole window would print as "
              "unattributed time: %r" % (name, s),
              s.get("missing") == ["timing.stages"]
              and s.get("windowMs") is None and s.get("attributedMs") is None
              and s.get("unattributedMs") is None
              and s.get("overrunMs") is None and s.get("byKind") == {}
              and T.is_unreadable(s))
    bad = _timed_task()
    bad["timing"]["stages"][1] = dict(bad["timing"]["stages"][1], ms=-5)
    sb = T.summarize(bad)
    check("tt15 a stage that fails its own check is named by its index under "
          "missing, and the summary gives no attributed or unattributed figure "
          "rather than summing the other stages: %r" % (sb,),
          sb.get("missing") == ["timing.stages[1]"]
          and sb.get("windowMs") is None and sb.get("attributedMs") is None
          and sb.get("unattributedMs") is None and T.is_unreadable(sb))
    back = _timed_task(completedAt="2025-12-31T23:59:00Z")
    sk = T.summarize(back)
    check("tt16 a completion BEFORE the first start is named as no window - a "
          "negative window is not a length - and it is not an unreadable "
          "record, which a reader prints differently: %r" % (sk,),
          sk.get("missing") == ["a window: completedAt precedes "
                                "timing.firstStartedAt"]
          and sk.get("windowMs") is None and sk.get("unattributedMs") is None
          and not T.is_unreadable(sk))
    check("tt17 SECOND DIRECTION: a readable record, and one lacking only its "
          "completion, are not unreadable - the case that fails if every "
          "summary naming something missing were read as unreadable",
          not T.is_unreadable(T.summarize(_timed_task()))
          and not T.is_unreadable(T.summarize(_timed_task(completedAt=None))))
    whole = _timed_task()
    whole["timing"]["stages"][0] = dict(whole["timing"]["stages"][0], ms=200000.0)
    sw = T.summarize(whole)
    check("tt18 an integral float length (`200000.0`) is the integer it equals, "
          "as the schema's `integer` and draft 2020-12 read it - no problem, "
          "and summed as an int - so a plan the schema passes is one the "
          "plugin passes: %r" % (sw,),
          T.stage_problems(whole["timing"]["stages"][0]) == []
          and sw.get("attributedMs") == 410000
          and type(sw.get("attributedMs")) is int
          and type((sw.get("byKind") or {}).get("writer", {}).get("ms")) is int
          and T.stage_problems(dict(whole["timing"]["stages"][0], ms=1.5))
          != [])


def _schema_findings(name, value):
    """`(findings, unread)` of `value` against `$defs/<name>`, by the repo's own
    reader of the published schema."""
    path = os.path.join(_output.PLUGIN_ROOT, "schema", "audit-plan.schema.json")
    doc = _json_schema.load_document(path)
    return _json_schema.check_findings(doc["$defs"][name], value, doc, name)


def _schema_cases(check):
    """The schema refuses what the Python check refuses, so a plan an external
    validator passes is one the plugin passes.

    Each looseness is written as a value the Python check refuses, and the case
    asks both readers: the schema's answer alone could pass for a schema that
    refuses everything."""
    good = _stage("gate", "2026-01-01T00:03:20Z", 100000, run_id="r1")
    loose = {
        "runId empty": dict(good, runId=""),
        "runId blank": dict(good, runId="   "),
        "basis blank": dict(good, basis="   "),
        "startedAt not a stamp": dict(good, startedAt="yesterday"),
        "startedAt month 13": dict(good, startedAt="2026-13-01T00:00:00Z"),
    }
    verdicts = {}
    for name, stage in sorted(loose.items()):
        found, unread = _schema_findings("timingStage", stage)
        verdicts[name] = (bool(found), bool(T.stage_problems(stage)),
                          sorted(unread))
    check("tt19 each looseness the schema had is refused by it AND by the "
          "Python check, with nothing the schema reader left unread: %r"
          % (verdicts,),
          verdicts == dict((n, (True, True, [])) for n in loose))
    first, unread_first = _schema_findings(
        "timing", {"firstStartedAt": "not a stamp", "stages": []})
    check("tt20 ...and `firstStartedAt` carries the same stamp pattern: %r"
          % (first,),
          bool(first) and not unread_first
          and bool(T.timing_problems({"firstStartedAt": "not a stamp",
                                      "stages": []})))
    # The shapes the writers produce: the drive's own stamp format, a session
    # record's fractional stamp with an offset, the demo's, and a zero wait.
    written = [
        _stage("writer", "2026-11-18T04:17:24Z", 1200, round=1),
        _stage("gate", "2026-11-18T04:17:24.123456+00:00", 5000, run_id="R-1"),
        _stage("wait", "2026-11-18T04:17:24Z", 0,
               basis="hand-out stamped by the drive; under a second: 0"),
        _stage("selection", "2026-11-18 04:17:24+0100", 30, run_id="R-2"),
    ]
    taken = [_schema_findings("timingStage", s) for s in written]
    record = T.first_start({"timing": {"stages": written}}, "2026-11-18T04:17:24Z")
    rec_found, rec_unread = _schema_findings("timing", record)
    check("tt21 SECOND DIRECTION: every stage shape the writers produce passes "
          "the tightened schema and the Python check alike - the case that "
          "fails if a pattern refuses a stamp the drive writes: %r"
          % (([f for f, _u in taken], rec_found),),
          all(not f and not u for f, u in taken)
          and all(T.stage_problems(s) == [] for s in written)
          and not rec_found and not rec_unread
          and T.timing_problems(record) == [])
    ms_float, ms_unread = _schema_findings("timingStage", dict(good, ms=1.0))
    check("tt22 a length of `1.0` is one both readers ACCEPT, as the integer it "
          "equals - no schema can tell it from `1`, since JSON gives the two "
          "one value - and both refuse `1.5`: %r" % (ms_float,),
          not ms_float and not ms_unread
          and T.stage_problems(dict(good, ms=1.0)) == []
          and bool(_schema_findings("timingStage", dict(good, ms=1.5))[0])
          and bool(T.stage_problems(dict(good, ms=1.5))))


def _run_stage_cases(check):
    """The stages a recorded run appends to its task: built from that run's own
    figures, appended once, and kept when the next run replaces the record.

    THE FIGURES ARE CHOSEN SO NO TWO AGREE - a selection of 2300 ms ending at a
    start whose whole second is :04:10, and a length of 8125 ms - so a stage
    holding the other figure, or a selection read from the start rather than
    ending at it, reads as a different value rather than the same one."""
    where = "run R-1's record"
    stages, gaps = T.run_stages("R-1", "2026-11-18T04:04:10Z", 8125, 2300, where)
    by = dict((s.get("kind"), s) for s in stages)
    check("tt23 a run's stages are its selection, ENDING where the run starts, "
          "and its gate, starting there - each carrying the run's id, its own "
          "figure and a basis naming where the figure came from: %r"
          % ((stages, gaps),),
          gaps == [] and [s.get("kind") for s in stages] == ["selection", "gate"]
          and by["selection"]["ms"] == 2300
          and by["selection"]["startedAt"] == "2026-11-18T04:04:07Z"
          and by["gate"]["ms"] == 8125
          and by["gate"]["startedAt"] == "2026-11-18T04:04:10Z"
          and all(s.get("runId") == "R-1" and where in s.get("basis", "")
                  for s in stages)
          and all(T.stage_problems(s) == [] for s in stages))
    no_pick, _g = T.run_stages("R-2", "2026-11-18T04:04:10Z", 8125, None, where)
    no_len, len_gaps = T.run_stages("R-3", "2026-11-18T04:04:10Z", None, 2300,
                                    where)
    no_start, start_gaps = T.run_stages("R-4", None, 8125, 2300, where)
    check("tt24 a run that timed no selection gives the gate stage alone, a run "
          "with no length gives no gate stage and NAMES the gap, and one with no "
          "readable start gives no stage at all and names that - never a stage "
          "with a zero or a guessed start: %r"
          % ((no_pick, no_len, len_gaps, no_start, start_gaps),),
          [s["kind"] for s in no_pick] == ["gate"]
          and [s["kind"] for s in no_len] == ["selection"]
          and len(len_gaps) == 1 and "durationMs" in len_gaps[0]
          and no_start == [] and len(start_gaps) == 1
          and "startedAt" in start_gaps[0])
    why = {"2026-11-18T04:04:10": "no zone",
           "2026-11-31T04:04:10Z": "impossible date",
           "soon": "unparseable"}
    got = dict((at, T.run_stages("R-6", at, 8125, 2300, where)) for at in why)
    check("tt24z a start with no zone, one on a day that does not exist and one "
          "that is no stamp each give no stage and one gap line naming WHICH it "
          "is - none is placed as if it were UTC or rolled over: %r" % (got,),
          all(stages == [] and len(gaps) == 1 and why[at] in gaps[0]
              and sum(word in gaps[0] for word in why.values()) == 1
              for at, (stages, gaps) in got.items()))
    graded = (T.stage_problems(_stage("gate", "2026-11-18T04:04:10", 5))
              + T.timing_problems({"firstStartedAt": "2026-11-18T04:04:10"}))
    check("tt24y ...and the grading of a stored record says no zone too, for a "
          "stage's start and for the first start: %r" % (graded,),
          len(graded) == 2 and all("no zone" in line for line in graded))

    task = {"id": "P0.4", "timing": {"firstStartedAt": "2026-11-18T04:00:00Z",
                                     "stages": [_stage("writer",
                                                       "2026-11-18T04:00:00Z",
                                                       1000, round=1)]}}
    before = copy.deepcopy(task)
    once = T.append_run_stages(task, stages)
    twice = T.append_run_stages(dict(task, timing=once), stages)
    check("tt25 append_run_stages adds a run's stages after the ones already "
          "there and adds them ONCE - a second call with the same run's stages "
          "leaves the record as the first call left it - and leaves the task "
          "it was handed untouched: %r" % ((once, twice),),
          once["stages"][0] == before["timing"]["stages"][0]
          and once["stages"][1:] == stages
          and twice == once and task == before
          and once["firstStartedAt"] == "2026-11-18T04:00:00Z")
    later, _g2 = T.run_stages("R-5", "2026-11-18T04:09:00Z", 4400, 120, where)
    kept = T.append_run_stages(dict(task, timing=once), later)
    ids = [(s.get("kind"), s.get("runId")) for s in kept["stages"]]
    check("tt26 THE STAGE SURVIVES THE RECORD'S REPLACEMENT: the next run's "
          "stages land beside the first run's, which keep their figures - the "
          "record names only the newest run, the timing keeps every one: %r"
          % (ids,),
          ids == [("writer", None), ("selection", "R-1"), ("gate", "R-1"),
                  ("selection", "R-5"), ("gate", "R-5")]
          and kept["stages"][2]["ms"] == 8125 and kept["stages"][4]["ms"] == 4400)
    fresh = T.append_run_stages({"id": "P0.5"}, later)
    check("tt27 ...and a task with no timing record starts one holding the run's "
          "stages, with no first start invented: %r" % (fresh,),
          fresh == {"stages": later})


# --- the sessions a start ran, read for their lengths -----------------------------
def _session(role, sid, started, ms, **kw):
    """One `task.sessions` entry, shaped as the drive writes it."""
    entry = {"role": role, "sessionId": sid, "model": "claude-sonnet-4-5",
             "seq": 0, "round": 0, "cost": 0.25, "start": "20260101T000000Z",
             "record": ".claude/state/sessions/drive/P0.1.20260101T000000Z.0.jsonl",
             "stream": ".claude/state/sessions/P0.1.writer.x.jsonl"}
    if started is not None:
        entry["startedAt"] = started
    if ms is not None:
        entry["ms"] = ms
    entry.update(kw)
    return entry


def _session_cases(check):
    bare = _timed_task(timing={"firstStartedAt": "2026-01-01T00:00:00Z",
                               "stages": []},
                       sessions=[_session("writer", "s-1", "2026-01-01T00:00:00Z",
                                          240000),
                                 _session("reviewer", "s-2",
                                          "2026-01-01T00:08:00Z", 70000)])
    s = T.summarize(bare)
    by = s.get("byKind") or {}
    check("tt28 a task whose timing holds no stage of its sessions reads each "
          "session's length from the task's session record, under the role's "
          "kind, the record named as the basis: %r" % (s,),
          by.get("writer", {}).get("ms") == 240000
          and by.get("reviewer", {}).get("ms") == 70000
          and all("task.sessions" in b for row in by.values()
                  for b in row.get("basis") or [])
          and s.get("unattributedMs") == 600000 - 240000 - 70000)
    twice = _timed_task(sessions=[_session("writer", "s-1",
                                           "2026-01-01T00:00:00Z", 200000)])
    st = T.summarize(twice)
    check("tt29 ...and a session whose stage the timing record already holds - "
          "the same kind and start - is counted once, not twice: %r" % (st,),
          (st.get("byKind") or {}).get("writer", {}).get("ms") == 200000
          and (st.get("byKind") or {}).get("writer", {}).get("stages") == 1)
    none = T.summarize(_timed_task(timing={"firstStartedAt": "2026-01-01T00:00:00Z",
                                           "stages": []},
                                   sessions=[_session("writer", None, None, None)]))
    check("tt30 SECOND-DIRECTION CASE: a session that left no length - no "
          "result - adds no stage, so its kind is absent rather than a zero: %r"
          % (none,), "writer" not in (none.get("byKind") or {}))


def _resolution_task(first, completed, gate_ms):
    # The stages of the drive's run that once read as an overrun: a gate over
    # two runs, a wait over two whole-second hand-out -> start stages, and the
    # commit, proof and selection, all in milliseconds but the wait.
    return {"id": "P0.2", "title": "t", "status": "done", "completedAt": completed,
            "timing": {"firstStartedAt": first, "stages": [
                _stage("gate", first, gate_ms, run_id="r1"),
                _stage("wait", first, 1000),
                _stage("commit", first, 152),
                _stage("proof", first, 272),
                _stage("selection", first, 38)]}}


def _adds_up(s):
    return (s.get("missing") == [] and s["attributedMs"] - s["overrunMs"]
            + s["unattributedMs"] == s["windowMs"])


def _resolution_cases(check):
    # --- the window is read at its stamps' resolution ---
    check("tr1 a stamp's resolution is read off its own spelling: whole "
          "seconds 1000 ms, one decimal 100, three or more 1, and a stamp that "
          "will not read None",
          [T.stamp_resolution_ms(v) for v in
           ("2026-01-01T00:00:03Z", "2026-01-01T00:00:03.5Z",
            "2026-01-01T00:00:03.123Z", "2026-01-01T00:00:03.123456+00:00",
            "yesterday", None)] == [1000, 100, 1, 1, None, None])
    # Whole-second stamps 3000 ms apart; the stages sum to 3521, 521 ms past
    # the stamps' difference - under one step of their resolution.
    s = T.summarize(_resolution_task("2026-01-01T00:00:00Z",
                                     "2026-01-01T00:00:03Z", 2059))
    check("tr2 whole-second window stamps, millisecond stages summing UNDER one "
          "resolution step past them: no overrun, the window read as the "
          "stages' sum, and the basis says it was read at 1000 ms and by how "
          "much: %r" % (s,),
          s.get("attributedMs") == 3521 and s.get("overrunMs") == 0
          and s.get("windowMs") == 3521 and s.get("unattributedMs") == 0
          and s.get("windowResolutionMs") == 1000
          and "1000 ms" in s["windowBasis"] and "521 ms" in s["windowBasis"]
          and "3000 ms" in s["windowBasis"] and _adds_up(s))
    s = T.summarize(_resolution_task("2026-01-01T00:00:00Z",
                                     "2026-01-01T00:00:03Z", 3059))
    check("tr3 ...and PAST one step (1521 ms over the whole-second window) the "
          "overrun is reported, against the stamps' own difference, with the "
          "plain basis: %r" % (s,),
          s.get("attributedMs") == 4521 and s.get("overrunMs") == 1521
          and s.get("windowMs") == 3000 and s.get("unattributedMs") == 0
          and s.get("windowBasis") == T.WINDOW_BASIS and _adds_up(s))
    s = T.summarize(_resolution_task("2026-01-01T00:00:00Z",
                                     "2026-01-01T00:00:03Z", 2538))
    check("tr4 BOUNDARY: a sum exactly one step past the stamps is an overrun - "
          "whole seconds floor, so the true window is under a step longer than "
          "their difference: %r" % (s,),
          s.get("attributedMs") == 4000 and s.get("overrunMs") == 1000
          and s.get("windowMs") == 3000)
    s = T.summarize(_resolution_task("2026-01-01T00:00:00.000Z",
                                     "2026-01-01T00:00:03.000Z", 2059))
    check("tr5 SECOND-DIRECTION CASE: the same 521 ms excess over MILLISECOND "
          "stamps is an overrun - the allowance is the stamps' resolution, not "
          "a fixed second: %r" % (s,),
          s.get("windowResolutionMs") == 1 and s.get("overrunMs") == 521
          and s.get("windowMs") == 3000 and s.get("windowBasis") == T.WINDOW_BASIS)
    s = T.summarize(_resolution_task("2026-01-01T00:00:00Z",
                                     "2026-01-01T00:00:03.000Z", 2038))
    check("tr6 the allowance is the COMPLETION's resolution alone: a whole-"
          "second first start under a millisecond completion allows nothing, "
          "so the stages 500 ms past the difference are a 500 ms overrun (a "
          "floored start only lengthens the window): %r" % (s,),
          s.get("windowResolutionMs") == 1 and s.get("overrunMs") == 500
          and s.get("windowMs") == 3000 and s.get("windowBasis") == T.WINDOW_BASIS)
    s = T.summarize(_resolution_task("2026-01-01T00:00:00.000Z",
                                     "2026-01-01T00:00:03Z", 2059))
    check("tr7 SECOND DIRECTION: a millisecond start under a whole-second "
          "completion still allows the completion's second: %r" % (s,),
          s.get("windowResolutionMs") == 1000 and s.get("overrunMs") == 0
          and s.get("windowMs") == 3521)


def _phase_stage_cases(check):
    def row(action, ts, decision="land", subject="P9", phase="P9"):
        return {"ts": ts, "action": action,
                "details": {"phaseId": phase, "decision": decision,
                            "subject": subject}}
    stop = row("drive.stop", "2026-12-01T10:00:00Z")
    answer = row("drive.answer", "2026-12-01T10:07:30Z")
    got = T.decision_open_stages([stop, answer], "P9")
    check("ps1 decisionOpen is derived from the stop row's ts to the answer "
          "row's: one stage of 450 seconds, its stamps the rows' own: %r" % (got,),
          len(got) == 1 and got[0]["kind"] == "decisionOpen"
          and got[0]["seconds"] == 450
          and got[0]["startedAt"] == "2026-12-01T10:00:00Z"
          and got[0]["endedAt"] == "2026-12-01T10:07:30Z"
          and "head" not in got[0])
    got = T.decision_open_stages([stop], "P9")
    check("ps2 THE TWIN: a stop with no answer yet has no stage - absent, not "
          "0 seconds: %r" % (got,), got == [])
    other = row("drive.answer", "2026-12-01T10:05:00Z", decision="sign-off")
    elsewhere = row("drive.answer", "2026-12-01T10:01:00Z", phase="P8")
    got = T.decision_open_stages([stop, elsewhere, other, answer], "P9")
    check("ps3 an answer to another decision, or on another phase, does not "
          "close the stop: %r" % (got,),
          [g["seconds"] for g in got] == [450])
    check("ps4 a stage whose end is before its start, or a stamp that will not "
          "read, is not built - no length is no stage, never 0",
          T.make_phase_stage("invariants", "2026-12-01T10:00:05Z",
                             "2026-12-01T10:00:00Z", "h", "b") is None
          and T.make_phase_stage("invariants", None, "2026-12-01T10:00:00Z",
                                 "h", "b") is None)
    defs = _schema_defs()
    check("ps5 the phase kinds are the schema's enum, item for item, and the "
          "phase carries the key: %r" % (list(T.PHASE_KINDS),),
          list(T.PHASE_KINDS) == defs["phaseStage"]["properties"]["kind"]["enum"]
          and list(T.PHASE_KINDS) == ["deferred", "invariants", "lintProbe",
                                      "phaseReview", "ciWait", "decisionOpen"]
          and T.PHASE_STAGES_FIELD in defs["phase"]["properties"])
    s1 = T.make_phase_stage("lintProbe", "2026-12-01T10:00:00Z",
                            "2026-12-01T10:00:09Z", "h", "b")
    held = T.append_phase_stage(T.append_phase_stage([], s1), dict(s1))
    check("ps6 appending a stage already held keeps one: %r" % (held,),
          held == [s1])
    reprinted = row("drive.stop", "2026-12-01T10:03:00Z")
    got = T.decision_open_stages([stop, reprinted, answer], "P9")
    check("ps7 two stops of one decision and subject followed by one answer "
          "give one stage, from the stop the answer answered (the newer): %r"
          % (got,),
          len(got) == 1 and got[0]["startedAt"] == "2026-12-01T10:03:00Z"
          and got[0]["endedAt"] == "2026-12-01T10:07:30Z"
          and got[0]["seconds"] == 270)
    again = row("drive.stop", "2026-12-01T10:20:00Z")
    last = row("drive.answer", "2026-12-01T10:21:00Z")
    got = T.decision_open_stages([stop, answer, again, last], "P9")
    check("ps8 THE TWIN: a stop after an answered one is a new stop and has "
          "its own stage; an answer closes at most one stop, never none of "
          "the stops after it: %r" % (got,),
          [g["seconds"] for g in got] == [450, 60])
    got = T.decision_open_stages([stop, answer, answer], "P9")
    check("ps9 a second answer with no stop open closes nothing: %r" % (got,),
          [g["seconds"] for g in got] == [450])


def _tiled_task(stages, completed="2026-01-01T00:10:00Z", tid="P0.9"):
    return {"id": tid, "title": "t", "status": "done",
            "startedAt": "2026-01-01T00:00:00Z", "completedAt": completed,
            "timing": {"firstStartedAt": "2026-01-01T00:00:00Z",
                       "stages": stages}}


def _timeline_cases(check):
    """The timeline gives every millisecond of the window to one stage, so its
    rows and the unattributed row add up to the window exactly whatever the
    record holds. The fixtures pick lengths no other figure equals, so a
    timeline that dropped a row, or counted an overlap twice, is red."""
    exact = _tiled_task([
        _stage("writer", "2026-01-01T00:00:00Z", 263000),
        _stage("gate", "2026-01-01T00:04:23Z", 131000, run_id="g1"),
        _stage("drive", "2026-01-01T00:06:34Z", 97000,
               ended_at="2026-01-01T00:08:11Z"),
        _stage("queued", "2026-01-01T00:08:11Z", 109000,
               reason="behind P0.2: a next call about it (dispatch-writer)")])
    tl = T.timeline(exact)
    total = sum(tl["byKind"].values()) + (tl["unattributedMs"] or 0)
    check("tl1 a fixture task whose stages tile its window: each step holds its "
          "own length, nothing is unattributed, and the steps sum to the window "
          "exactly: %r" % ({k: tl[k] for k in ("byKind", "unattributedMs",
                                               "windowMs", "missing")},),
          tl["missing"] == [] and tl["windowMs"] == 600000
          and tl["byKind"] == {"writer": 263000, "gate": 131000,
                               "queued": 109000, "drive": 97000}
          and tl["unattributedMs"] == 0 and total == 600000)
    check("tl1b ...a row per stage in the order they began, each naming the "
          "task, its start and end, its recorded and held length, and a wait's "
          "reason: %r" % (tl["rows"],),
          [r["kind"] for r in tl["rows"]] == ["writer", "gate", "drive", "queued"]
          and all(r["task"] == "P0.9" for r in tl["rows"])
          and tl["rows"][1]["endedAt"] == "2026-01-01T00:06:34.000Z"
          and [r["attributedMs"] for r in tl["rows"]]
          == [263000, 131000, 97000, 109000]
          and tl["rows"][3]["reason"].startswith("behind P0.2")
          and "reason" not in tl["rows"][0])
    gap = _tiled_task([
        _stage("writer", "2026-01-01T00:00:00Z", 263000),
        _stage("gate", "2026-01-01T00:05:00Z", 131000, run_id="g1")])
    tg = T.timeline(gap)
    check("tl2 a gap between stages, and the tail after the last, are the "
          "unattributed row - 37 s + 169 s, a figure no stage has - and the "
          "parts still sum to the window: %r" % ({k: tg[k] for k in (
              "byKind", "unattributedMs", "windowMs")},),
          tg["unattributedMs"] == 206000
          and tg["byKind"] == {"writer": 263000, "gate": 131000}
          and sum(tg["byKind"].values()) + tg["unattributedMs"] == 600000)
    nested = _tiled_task([
        _stage("drive", "2026-01-01T00:00:00Z", 240000,
               ended_at="2026-01-01T00:07:00Z"),
        _stage("gate", "2026-01-01T00:01:00Z", 120000, run_id="g1"),
        _stage("proof", "2026-01-01T00:02:00Z", 120000),
        _stage("integrate", "2026-01-01T00:05:00Z", 60000,
               ended_at="2026-01-01T00:06:00Z")])
    tn = T.timeline(nested)
    sm = T.summarize(nested)
    check("tl3 stages that overlap - a call's span holding a gate, a proof "
          "launched beside the gate, a step timed inside the call - give each "
          "millisecond to the innermost: the proof takes the minute it shares "
          "with the gate, the call keeps what no step inside claimed, and the "
          "sum is the window, where the record's sum runs past it: %r / "
          "summed %r" % (tn["byKind"], sm.get("attributedMs")),
          tn["byKind"] == {"gate": 60000, "proof": 120000, "drive": 180000,
                           "integrate": 60000}
          and tn["unattributedMs"] == 180000
          and sum(tn["byKind"].values()) + tn["unattributedMs"] == 600000
          and sm["attributedMs"] == 540000)
    late = _tiled_task([_stage("writer", "2026-01-01T00:08:00Z", 300000)])
    tlate = T.timeline(late)
    check("tl4 a stage running past the completion holds only the window's "
          "part of it: %r" % ({k: tlate[k] for k in ("byKind", "unattributedMs")},),
          tlate["byKind"] == {"writer": 120000}
          and tlate["unattributedMs"] == 480000)
    opened = _tiled_task([_stage("writer", "2026-01-01T00:00:00Z", 1000)],
                         completed=None)
    to = T.timeline(opened)
    check("tl5 a task with no completion has no window: the figures are None, "
          "never 0, the source it lacks is named, and its stages are listed "
          "unheld: %r" % (to,),
          to["windowMs"] is None and to["unattributedMs"] is None
          and to["missing"] == ["completedAt"]
          and [r["attributedMs"] for r in to["rows"]] == [None])
    good = _stage("drive", "2026-01-01T00:00:00Z", 5000,
                  ended_at="2026-01-01T00:00:09Z")
    probs = {
        "queued with no reason": T.stage_problems(
            _stage("queued", "2026-01-01T00:00:00Z", 5000)),
        "decision with no reason": T.stage_problems(
            _stage("decision", "2026-01-01T00:00:00Z", 5000)),
        "blank reason": T.stage_problems(dict(good, reason="  ")),
        "end before start": T.stage_problems(
            dict(good, endedAt="2026-01-01T00:00:00Z", startedAt="2026-01-01T00:00:05Z",
                 ms=0)),
        "ms past the span": T.stage_problems(dict(good, ms=11000)),
        "end not a stamp": T.stage_problems(dict(good, endedAt="later")),
    }
    check("tl6 a wait with no reason, a blank reason, an end before the start, "
          "a length longer than its span by more than a stamp's step and an "
          "unreadable end are each refused with a sentence; a sound drive "
          "stage is not: %r" % (probs,),
          all(len(v) == 1 for v in probs.values())
          and "reason" in probs["queued with no reason"][0]
          and "before" in probs["end before start"][0]
          and "more than" in probs["ms past the span"][0]
          and T.stage_problems(good) == []
          and T.stage_problems(dict(good, ms=9900)) == [])
    first = T.first_start({"id": "P0.9"}, "2026-01-01T00:00:00Z")
    again = T.first_start({"id": "P0.9", "timing": first}, "2026-03-01T00:00:00Z")
    tid = first.get("traceId")
    check("tl7 the first start records the task's W3C trace id, derived from "
          "the id and the first start, and a restart keeps it; a task started "
          "before the field existed derives the same id: %r" % (first,),
          T.trace_id_problem(tid) is None
          and tid == T.trace_id_for("P0.9", "2026-01-01T00:00:00Z")
          and tid != T.trace_id_for("P0.10", "2026-01-01T00:00:00Z")
          and again["traceId"] == tid
          and T.task_trace_id({"id": "P0.9", "timing": {
              "firstStartedAt": "2026-01-01T00:00:00Z"}}) == tid
          and T.task_trace_id({"title": "no id"}) is None)
    parent = T.traceparent(tid, "00f067aa0ba902b7")
    check("tl7b the traceparent names the trace and the parent span, version "
          "00, sampled; a malformed trace id, span id or header is refused: %r"
          % (parent,),
          parent == "00-%s-00f067aa0ba902b7-01" % (tid,)
          and T.traceparent_problem(parent) is None
          and T.traceparent_problem(T.traceparent(tid)) is None
          and T.traceparent(tid, "xyz") is None
          and T.traceparent("0" * 32, "00f067aa0ba902b7") is None
          and T.traceparent_problem("01-%s-00f067aa0ba902b7-01" % (tid,))
          is not None
          and T.timing_problems({"traceId": "ABC", "stages": []})
          and T.timing_problems({"traceId": tid, "stages": []}) == [])
    steps = T.phase_steps({"a": tl, "b": tg, "c": to})
    check("tl8 the phase summary sums the tasks with a window (the open one is "
          "left out): a step's median and mean are over the tasks that "
          "recorded it, its share is over the summed windows, the unattributed "
          "row is over every task, and the overhead ratio is (wall - writer) / "
          "writer: %r" % (steps,),
          steps["tasks"] == 2 and steps["windowMs"] == 1200000
          and steps["steps"]["writer"]["medianMs"] == 263000
          and steps["steps"]["queued"]["tasks"] == 1
          and steps["steps"]["queued"]["meanMs"] == 109000
          and steps["steps"]["gate"]["share"] == round(262000 / 1200000.0, 4)
          and steps["unattributed"]["medianMs"] == 103000
          and steps["unattributed"]["tasks"] == 2
          and steps["overheadRatio"] == round((1200000 - 526000) / 526000.0, 3))
    bare = T.phase_steps({"a": T.timeline(_tiled_task([
        _stage("gate", "2026-01-01T00:00:00Z", 1000, run_id="g")]))})
    check("tl8b ...with no writer time anywhere there is no ratio, and the "
          "basis says why rather than a 0 or an infinity: %r" % (bare,),
          bare["overheadRatio"] is None and "no writer" in bare["overheadBasis"]
          and T.phase_steps({"c": to}) is None)
    check("tl9 minus takes the covered parts out of each piece, in order: %r"
          % (T.minus([(0, 100), (200, 300)], [(10, 20), (90, 210), (250, 260)]),),
          T.minus([(0, 100), (200, 300)], [(10, 20), (90, 210), (250, 260)])
          == [(0, 10), (20, 90), (210, 250), (260, 300)]
          and T.minus([(5, 6)], []) == [(5, 6)]
          and T.minus([(5, 6)], [(0, 10)]) == [])

    def row(action, ts, subject):
        return {"action": action, "ts": ts, "details": {
            "phaseId": "P9", "decision": "gate-red", "subject": subject}}
    spans = T.task_decision_spans([
        row("drive.stop", "2026-12-01T10:00:00Z", "P9.1"),
        row("drive.stop", "2026-12-01T10:01:00Z", "P9.2"),
        row("drive.answer", "2026-12-01T10:02:00Z", "P9.2"),
        row("drive.answer", "2026-12-01T10:07:30Z", "P9.1")], "P9", "P9.1")
    check("tl10 a task's decision spans are its own stops, stop to answer, and "
          "a sibling's stop is not one of them: %r" % (spans,),
          len(spans) == 1 and spans[0][1] - spans[0][0] == 450000
          and spans[0][2] == "gate-red")
    found, unread = _schema_findings("timingStage", _stage(
        "queued", "2026-01-01T00:00:00Z", 1000, ended_at="2026-01-01T00:00:01Z",
        reason="behind P0.2"))
    trace, unread_trace = _schema_findings("timing", {"traceId": "Z" * 32,
                                                      "stages": []})
    check("tl11 the schema takes a queued stage with its end and reason, and "
          "refuses a trace id the Python check refuses: %r / %r"
          % (found, trace),
          not found and not unread and bool(trace) and not unread_trace)


def _selftest():
    def body(check):
        _timeline_cases(check)
        _cases(check)
        _resolution_cases(check)
        _unreadable_cases(check)
        _schema_cases(check)
        _run_stage_cases(check)
        _session_cases(check)
        _phase_stage_cases(check)
    return _harness.run(body)


if __name__ == "__main__":
    safe_stdio()
    if "--selftest" in sys.argv[1:]:
        raise SystemExit(_selftest())
    sys.stderr.write("usage: test__task_timing.py --selftest\n")
    raise SystemExit(2)
