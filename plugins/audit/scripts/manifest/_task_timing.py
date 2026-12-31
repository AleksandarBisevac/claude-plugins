"""A task's timing record: the stages of its wall time, and the reading of them.

`task.startedAt` is re-stamped on every restart, so it cannot say when work on a
task began, and nothing on a task said where its wall time went. `timing` is the
record that does both: `firstStartedAt`, set by the first start and never moved,
and `stages`, one entry per measured stretch - a writer round, a gate run, the
time spent choosing what to run, a base measurement, the review, the record
commit, a handed-out step's wait - each with its start, its length and the
record the length was read from.

ONE MODULE, EVERY WRITER AND EVERY READER. The verbs that record a stage, the
validator that grades a record, and the status surfaces that print one all ask
these functions, so a stage is built, checked and summed one way. The kinds and
the keys are this module's tables; the published schema states the same lists,
and `tests/test__task_timing.py` holds the two to agreeing item for item.

A MISSING SOURCE IS NAMED, NEVER READ AS ZERO. A summary of a task with no
`completedAt`, no record, no first start, a `stages` value that is not a list
or a stage it cannot read gives no window and no total, and says which of
those it lacked: a zero there would be a measurement nobody made. A kind no
stage recorded is absent from the totals for the same reason.

THE WINDOW RUNS FROM THE FIRST START, WHATEVER HAPPENED BETWEEN. The first
start never moves, so a task reopened after it was done has a window from that
first start to its NEW completion, and the time it sat closed is inside it as
unattributed time. A median of windows is therefore time on the plan, not
time worked, for any task that was reopened.

THE WINDOW IS READ AT ITS COMPLETION STAMP'S RESOLUTION. The stamps are written
in whole seconds while most stages are timed in milliseconds, so a window whose
true length is 3999 ms reads as 3000, and stages that really fit inside it can
sum past it by up to one step of the completion's resolution. An excess under that step is
rounding, not an overrun: the window is read as the stages' sum and
`windowBasis` says by how much and why. An excess of a whole step or more is
reported as `overrunMs`, against the stamps' own difference.

This module carries no `--selftest` of its own; its cases live in
`tests/test__task_timing.py` - see `tests/_harness.py`.

Stdlib only, Python 3.8 compatible.
"""
import binascii
import hashlib
import os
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

import _usage_core  # noqa: E402  (parse_ts: the one reading of an ISO stamp)


# --- the vocabulary -----------------------------------------------------------
# A CLOSED LIST, in the order a task's work runs: the writer, the red-first
# proof of its tests, the gate and the choosing of what it ran, the base
# measurement, the review, the record commit, and the wait before a handed-out
# step started; then the time the task waited on the drive - queued behind a
# sibling or a wave barrier, or with a decision stop open - and the drive's own
# work inside its `next` calls, split into integration, claim filing, review
# judging, explain and decision writing, CI polling, and the rest of the call
# (`drive`). The schema's `timingStage` definition gives `kind` the same list
# as its enum.
KINDS = ("writer", "proof", "gate", "selection", "base", "reviewer", "commit",
         "wait", "queued", "decision", "drive", "integrate", "claim", "judge",
         "explain", "ciPoll")
# The kinds the drive's step clock records around its own work in a `next`
# call (`_step_clock`): each is the call's time, never a child process's.
DRIVE_KINDS = ("drive", "integrate", "claim", "judge", "explain", "ciPoll")
# The kinds that are a WAIT, which says what it waited on: a stage of one of
# them carries `reason`, and `stage_problems` refuses one without.
REASON_KINDS = ("queued", "decision")
TIMING_KEYS = frozenset(["firstStartedAt", "stages", "traceId"])
STAGE_KEYS = frozenset(["kind", "startedAt", "ms", "basis", "round", "runId",
                        "endedAt", "reason"])
WINDOW_BASIS = "timing.firstStartedAt -> completedAt"
# How `summarize` names the stages under `missing`: alone for a value that is
# not a list, with `[i]` for a stage that fails `stage_problems`.
STAGES_FIELD = "timing.stages"
# The task's record of the sessions its current start ran (the drive writes it),
# and the stage kind each role's session is timed under.
SESSIONS_FIELD = "sessions"
SESSION_KINDS = {"writer": "writer", "reviewer": "reviewer"}


def _is_count(value):
    """An int that is not a bool - `True` is an int to Python and a length to
    nobody."""
    return isinstance(value, int) and not isinstance(value, bool)


def _is_whole(value):
    """A count, or a float with no fractional part (`7.0`): the schema's
    `integer` admits one, as draft 2020-12 does, and no schema can refuse it -
    JSON gives `7.0` and `7` one value, and `ajv` reads both as `7`. So the
    Python check admits it too, and the summary sums it as the int it is."""
    return _is_count(value) or (isinstance(value, float) and value.is_integer())


# --- building a stage, and the record it joins --------------------------------
def make_stage(kind, started_at, ms, basis, round=None, run_id=None,
               ended_at=None, reason=None):
    """One stage, shaped as the schema describes it; `round`, `runId`,
    `endedAt` and `reason` are written only when given, so a stage never
    carries a null it was not asked for. It does not grade its arguments -
    `stage_problems` does, and the validator asks it of every stage a plan
    carries.

    `endedAt` is for a stage whose span holds time that is not its own: the
    drive's step clock times a `next` call from its start to its end, and the
    call's `ms` is that span less the steps timed inside it. A stage without
    it spans `startedAt` plus `ms`."""
    stage = {"kind": kind, "startedAt": started_at, "ms": ms, "basis": basis}
    if round is not None:
        stage["round"] = round
    if run_id is not None:
        stage["runId"] = run_id
    if ended_at is not None:
        stage["endedAt"] = ended_at
    if reason is not None:
        stage["reason"] = reason
    return stage


def _timing_of(task):
    timing = task.get("timing") if isinstance(task, dict) else None
    return timing if isinstance(timing, dict) else None


def stage_identity(stage):
    """What makes two stages the same stage: kind, start, length, run id and
    round - the one identity, read by the writer here and by the drive's
    `stage_args`, so what the drive carries is what the writer appends. A field
    a stage does not carry reads as None, so two stages both lacking a round
    agree on it.

    THE LENGTH IS PART OF IT because a wait carries no run id: the drive stamps
    a writer's hand-out and its gate's hand-out in the same whole second, so
    the two waits agree on kind and start and differ only in how long each
    lasted. Without the length the gate's wait read the writer's as itself and
    was never written. A read-back of one stage carries its length unchanged,
    so it is still held once. The basis is left out: two waits starting in one
    second and lasting the same length are still taken for one."""
    return tuple(stage.get(k) for k in ("kind", "startedAt", "ms", "runId",
                                        "round")) \
        if isinstance(stage, dict) else None


def append_stage(task, stage):
    """The task's timing record with `stage` appended last, as a NEW dict: the
    task handed in is not touched. A stage the record already holds - the same
    kind, startedAt, ms, runId and round (`stage_identity`) - is not appended
    again, so a read-back carried by a later write (across a close and a
    reopen, say) is counted once; a stage differing in any one of those fields
    is a separate stage and is appended. A task with no record gets one
    holding that stage alone, and no first start is invented for it - only a
    start writes that."""
    timing = dict(_timing_of(task) or {})
    stages = timing.get("stages")
    kept = list(stages) if isinstance(stages, list) else []
    identity = stage_identity(stage)
    if identity is None or identity not in [stage_identity(s) for s in kept]:
        kept.append(stage)
    timing["stages"] = kept
    return timing


# The spelling a stage's derived start is written in: whole seconds, UTC.
STAMP_FORMAT = "%Y-%m-%dT%H:%M:%SZ"


def whole_ms(value):
    """A recorded length in whole milliseconds, or None for anything that is
    not a finite number of zero or more - a bool included."""
    if isinstance(value, bool) or not isinstance(value, (int, float)) \
            or value != value or value < 0 or value == float("inf"):
        return None
    return int(round(value))


def stamp_resolution_ms(stamp):
    """The smallest step, in whole milliseconds, a stamp's own spelling can
    tell apart: 1000 for whole seconds, 100 for one decimal, 1 for three or
    more; None when the stamp will not read. Read off the same pattern
    `_usage_core.parse_ts` reads, so the two never disagree on what a stamp
    is."""
    if _usage_core.parse_ts(stamp) is None:
        return None
    fraction = _usage_core._TS_RE.match(stamp.strip()).group(7) or ""
    return 10 ** (3 - min(len(fraction), 3))


def stamp_less(stamp, ms):
    """The whole second `ms` before `stamp`, or None when `stamp` will not read.
    Floored, so a start derived this way never reads as later than it was."""
    epoch = _usage_core.parse_ts(stamp)
    if epoch is None:
        return None
    return time.strftime(STAMP_FORMAT, time.gmtime(int(epoch - ms / 1000.0)))


def run_stages(run_id, started_at, duration_ms, selection_ms, where, kind="gate"):
    """`(stages, gaps)` for one recorded run: for a `gate` run the time it spent
    choosing what to run, ENDING where the run starts, then the run's own length
    under `kind`, starting there. Each stage carries `run_id` and a basis naming
    `where` the figure was read.

    A MISSING FIGURE IS A GAP, NEVER A STAGE: no readable start gives no stage at
    all (both are placed by it), no length gives no `kind` stage. A selection
    that was never timed is no gap - it is a run from before that figure, or one
    that measured none - and gives no selection stage."""
    problem = _usage_core.stamp_problem(started_at)
    if problem is not None:
        return [], ["%s records no readable startedAt (%r) - %s"
                    % (where, started_at, problem)]
    stages, gaps = [], []
    selection = whole_ms(selection_ms)
    if kind == "gate" and selection is not None:
        stages.append(make_stage(
            "selection", stamp_less(started_at, selection), selection,
            "selectionMs in %s, ending at its startedAt" % (where,),
            run_id=run_id))
    ms = whole_ms(duration_ms)
    if ms is not None:
        stages.append(make_stage(kind, started_at, ms,
                                 "durationMs in %s" % (where,), run_id=run_id))
    else:
        gaps.append("%s records no readable durationMs (%r)" % (where, duration_ms))
    return stages, gaps


def _stage_key(stage):
    return (stage.get("kind"), stage.get("runId")) if isinstance(stage, dict) \
        else None


def append_run_stages(task, stages):
    """The task's timing record with a run's `stages` appended, as a NEW dict,
    each ONCE: a stage whose kind and run id the record already holds is not
    added again, so a run recorded twice into one task is timed once. The
    stages already recorded are kept - the record of a run is replaced by the
    next run's, its stages are not. No first start is invented."""
    timing = dict(_timing_of(task) or {})
    kept = timing.get("stages")
    kept = list(kept) if isinstance(kept, list) else []
    seen = set(k for k in (_stage_key(s) for s in kept)
               if k is not None and k[1] is not None)
    for stage in stages or []:
        if _stage_key(stage) in seen:
            continue
        seen.add(_stage_key(stage))
        kept.append(stage)
    timing["stages"] = kept
    return timing


def first_start(task, at):
    """The task's timing record with `firstStartedAt` set to `at` when it has
    none, and unchanged when it has one: a restart moves `startedAt` and never
    this. A new dict; the stages already recorded are kept. The task's trace
    id (`trace_id_for`) is written with the first start, read off the same
    two facts, so it never moves either; a restart leaves the record as it
    was, and a record started before the key existed derives the same id
    (`task_trace_id`)."""
    timing = dict(_timing_of(task) or {})
    if not isinstance(timing.get("stages"), list):
        timing["stages"] = []
    if not (isinstance(timing.get("firstStartedAt"), str)
            and timing.get("firstStartedAt")):
        timing["firstStartedAt"] = at
        if isinstance(task, dict) and task.get("id"):
            timing["traceId"] = trace_id_for(task["id"], at)
    return timing


# --- the task's trace ---------------------------------------------------------
# ONE W3C TRACE PER TASK. Every headless session the drive starts for a task is
# handed `TRACEPARENT` naming the task's trace (`traceparent`), so the spans
# Claude Code exports for a `claude -p` run - when the operator has turned its
# telemetry on - join one trace per task instead of one root per session. The
# trace id is a digest of the task id and its first start, so the drive and any
# reader derive the same id with no write between them, and `first_start`
# records it on the task.
TRACE_ID_HEX = 32
SPAN_ID_HEX = 16
TRACEPARENT_ENV = "TRACEPARENT"


def _is_hex(value, width):
    return (isinstance(value, str) and len(value) == width
            and all(c in "0123456789abcdef" for c in value)
            and value != "0" * width)


def trace_id_problem(value):
    """None for a W3C trace id - 32 lowercase hex digits, not all zero - else
    the sentence saying why `value` is not one."""
    if _is_hex(value, TRACE_ID_HEX):
        return None
    return ("%r is not a W3C trace id (%d lowercase hex digits, not all zero)"
            % (value, TRACE_ID_HEX))


def trace_id_for(task_id, first_started_at):
    """The task's trace id: the first 32 hex digits of a SHA-256 of its id and
    its first start. An all-zero digest, which W3C forbids, is not a case a
    SHA-256 prefix meets in practice; it is answered with the next 32 digits."""
    digest = hashlib.sha256(("audit-task-trace\0%s\0%s" % (
        task_id, first_started_at)).encode("utf-8")).hexdigest()
    return digest[:TRACE_ID_HEX] if _is_hex(digest[:TRACE_ID_HEX], TRACE_ID_HEX) \
        else digest[TRACE_ID_HEX:2 * TRACE_ID_HEX]


def task_trace_id(task):
    """The trace id `task` carries, or - for a task started before the record
    held one - the one `trace_id_for` derives from its id and its first start
    (its `startedAt` when the record holds no first start). None for a task
    with no id."""
    if not isinstance(task, dict) or not task.get("id"):
        return None
    timing = _timing_of(task) or {}
    held = timing.get("traceId")
    if trace_id_problem(held) is None:
        return held
    return trace_id_for(task["id"], timing.get("firstStartedAt")
                        or task.get("startedAt"))


def traceparent(trace_id, span_id=None):
    """The W3C `traceparent` value naming `trace_id` with `span_id` as the
    parent span (16 hex digits; a random one when None), sampled. None when
    either id is malformed."""
    span = span_id if span_id is not None else binascii.hexlify(
        os.urandom(SPAN_ID_HEX // 2)).decode("ascii")
    if trace_id_problem(trace_id) is not None or not _is_hex(span, SPAN_ID_HEX):
        return None
    return "00-%s-%s-01" % (trace_id, span)


def traceparent_problem(value):
    """None for a `traceparent` this module would write (version 00, a trace
    id, a span id, flags), else why `value` is not one."""
    parts = value.split("-") if isinstance(value, str) else []
    if (len(parts) == 4 and parts[0] == "00" and _is_hex(parts[1], TRACE_ID_HEX)
            and _is_hex(parts[2], SPAN_ID_HEX) and len(parts[3]) == 2
            and all(c in "0123456789abcdef" for c in parts[3])):
        return None
    return ("%r is not a W3C traceparent (00-<32 hex trace id>-<16 hex span "
            "id>-<2 hex flags>)" % (value,))


# --- grading a record ---------------------------------------------------------
def stage_problems(stage):
    """What is wrong with one stage, one sentence per fault, each opening with
    the field it is about; [] for a well-formed stage."""
    if not isinstance(stage, dict):
        return ["not an object, got %s" % (type(stage).__name__,)]
    out = []
    if stage.get("kind") not in KINDS:
        out.append("kind %r is not one of %s" % (stage.get("kind"), list(KINDS)))
    problem = _usage_core.stamp_problem(stage.get("startedAt"))
    if problem is not None:
        out.append("startedAt %r is not a readable timestamp - %s"
                   % (stage.get("startedAt"), problem))
    ms = stage.get("ms")
    if not _is_whole(ms) or ms < 0:
        out.append("ms %r is not a non-negative integer" % (ms,))
    basis = stage.get("basis")
    if not (isinstance(basis, str) and basis.strip()):
        out.append("basis is missing - a length with no record it was read "
                   "from cannot be checked")
    if "round" in stage and not (_is_whole(stage["round"]) and stage["round"] >= 1):
        out.append("round %r is not a positive integer" % (stage["round"],))
    if "runId" in stage and not (isinstance(stage["runId"], str)
                                 and stage["runId"].strip()):
        out.append("runId %r is not a non-empty string" % (stage["runId"],))
    out.extend(_span_problems(stage))
    reason = stage.get("reason")
    if "reason" in stage and not (isinstance(reason, str) and reason.strip()):
        out.append("reason %r is not a non-empty string" % (reason,))
    elif stage.get("kind") in REASON_KINDS and "reason" not in stage:
        out.append("reason is missing - a %s stage says what it waited on"
                   % (stage.get("kind"),))
    return out


def _span_problems(stage):
    """What is wrong with a stage's `endedAt`: a stamp that will not read, one
    before `startedAt`, or a span shorter than the stage's own `ms` by more
    than the coarser of the two stamps' steps (`stamp_resolution_ms`) - the
    length is the span's time less what was timed inside it, so it never holds
    more than the span. [] when it carries none or a sound one."""
    if "endedAt" not in stage:
        return []
    ended = stage["endedAt"]
    problem = _usage_core.stamp_problem(ended)
    if problem is not None:
        return ["endedAt %r is not a readable timestamp - %s" % (ended, problem)]
    start = _usage_core.parse_ts(stage.get("startedAt"))
    ms = stage.get("ms")
    if start is None or not _is_whole(ms):
        return []
    span = int(round((_usage_core.parse_ts(ended) - start) * 1000))
    if span < 0:
        return ["endedAt %r is before startedAt %r" % (ended, stage["startedAt"])]
    step = max(stamp_resolution_ms(ended), stamp_resolution_ms(stage["startedAt"]))
    if ms > span + step:
        return ["ms %r is more than the %d ms from startedAt to endedAt" % (ms, span)]
    return []


def timing_problems(timing):
    """What is wrong with a task's `timing` value, each sentence opening with
    the path under `timing` it is about (`stages[1]: kind ...`); [] when it is
    well formed. Unknown keys are not graded here - the validator warns about
    them against `TIMING_KEYS` and `STAGE_KEYS`, the way it warns at every
    level."""
    if not isinstance(timing, dict):
        return ["must be an object, got %s" % (type(timing).__name__,)]
    out = []
    if "firstStartedAt" in timing:
        problem = _usage_core.stamp_problem(timing["firstStartedAt"])
        if problem is not None:
            out.append("firstStartedAt %r is not a readable timestamp - %s"
                       % (timing["firstStartedAt"], problem))
    if "traceId" in timing and trace_id_problem(timing["traceId"]) is not None:
        out.append("traceId %s" % (trace_id_problem(timing["traceId"]),))
    stages = timing.get("stages", [])
    if not isinstance(stages, list):
        return out + ["stages must be an array, got %s" % (type(stages).__name__,)]
    for i, stage in enumerate(stages):
        out.extend("stages[%d]: %s" % (i, why) for why in stage_problems(stage))
    return out


# --- the summary --------------------------------------------------------------
def session_stages(task):
    """A stage for each entry of `task`'s session record whose length and start
    the record holds, under its role's kind (`SESSION_KINDS`), with the entry
    as its basis. An entry with no length - a session that left no result - or
    an unreadable start gives none: no zero is made for a length nobody read."""
    held = task.get(SESSIONS_FIELD) if isinstance(task, dict) else None
    out = []
    for i, entry in enumerate(held if isinstance(held, list) else []):
        if not isinstance(entry, dict):
            continue
        kind, ms = SESSION_KINDS.get(entry.get("role")), whole_ms(entry.get("ms"))
        started = entry.get("startedAt")
        if kind is None or ms is None or _usage_core.parse_ts(started) is None:
            continue
        out.append(make_stage(kind, started, ms, "ms in task.%s[%d] (record %s)"
                              % (SESSIONS_FIELD, i, entry.get("record"))))
    return out


def _with_sessions(stages, task):
    """`stages` with every session stage (`session_stages`) the timing record
    does not already hold - the same kind starting at the same moment - so a
    session timed both ways counts once."""
    held = set((s.get("kind"), _usage_core.parse_ts(s.get("startedAt")))
               for s in stages)
    return list(stages) + [
        s for s in session_stages(task)
        if (s["kind"], _usage_core.parse_ts(s["startedAt"])) not in held]


def _by_kind(stages):
    """Per-kind totals in `KINDS` order, holding only the kinds a stage
    recorded."""
    rows = {}
    for kind in KINDS:
        mine = [s for s in stages if s.get("kind") == kind]
        if mine:
            rows[kind] = {"ms": sum(int(s["ms"]) for s in mine), "stages": len(mine),
                          "basis": sorted(set(s["basis"] for s in mine))}
    return rows


def _read_record(task):
    """`(timing, stages, missing)`: the task's timing record, the stages of it
    that read - with every session the task's session record times and no
    stage holds (`_with_sessions`) - and every source a window needs that it
    lacks, in the order `summarize` names them."""
    timing = _timing_of(task)
    missing = []
    stages = []
    if timing is None:
        missing.append("timing")
    else:
        if _usage_core.parse_ts(timing.get("firstStartedAt")) is None:
            missing.append("timing.firstStartedAt")
        raw = timing.get("stages", [])
        if not isinstance(raw, list):
            missing.append(STAGES_FIELD)
            raw = []
        for i, stage in enumerate(raw):
            if stage_problems(stage):
                missing.append("%s[%d]" % (STAGES_FIELD, i))
            else:
                stages.append(stage)
    stages = _with_sessions(stages, task)
    completed = _usage_core.parse_ts(task.get("completedAt")) \
        if isinstance(task, dict) else None
    if completed is None:
        missing.append("completedAt")
    return timing, stages, missing


def summarize(task):
    """Where a task's wall time went: per-kind totals, the window from
    `timing.firstStartedAt` to `completedAt`, and the part of the window no
    stage accounts for. A session the task's session record times and no
    stage holds is a stage of its own (`_with_sessions`).

    `missing` names every source the figures needed and did not find - `timing`,
    `timing.firstStartedAt`, a `timing.stages` that is not a list, a
    `timing.stages[i]` that fails `stage_problems`, or `completedAt` - and while
    it names any, `windowMs`, `attributedMs` and `unattributedMs` are None
    rather than a number nobody measured. A completion before the first start
    is named the same way, as no window. When stages overlap and sum past the
    window, `unattributedMs` is 0 and `overrunMs` says by how much, so
    `attributedMs - overrunMs + unattributedMs` is the window either way.

    `windowResolutionMs` is the step of `completedAt` alone
    (`stamp_resolution_ms`): a floored completion shortens the stamps'
    difference, while a floored start only lengthens it. A sum past the stamps' difference by less than
    that step is rounding the stamps cannot tell from no overrun: `windowMs`
    is then the sum, `overrunMs` 0, and `windowBasis` names the stamps'
    difference and the step it was read at. A sum a whole step or more past
    it is an overrun, measured against the stamps' difference.

    The window is first start to completion even across a reopen: the time the
    task sat closed is inside it, unattributed (the module docstring says
    why)."""
    timing, stages, missing = _read_record(task)
    completed = _usage_core.parse_ts(task.get("completedAt")) \
        if isinstance(task, dict) else None
    summary = {"byKind": _by_kind(stages), "windowBasis": WINDOW_BASIS,
               "windowMs": None, "windowResolutionMs": None,
               "attributedMs": None, "unattributedMs": None,
               "overrunMs": None, "missing": missing}
    if missing:
        return summary
    window = int(round((completed - _usage_core.parse_ts(
        timing["firstStartedAt"])) * 1000))
    if window < 0:
        summary["missing"] = ["a window: completedAt precedes "
                              "timing.firstStartedAt"]
        return summary
    attributed = sum(row["ms"] for row in summary["byKind"].values())
    # Only the completion's spelling is an allowance: a floored start is
    # earlier than the true one, so it only lengthens the window the stamps
    # give, and the stages cannot sum past it because of it.
    step = stamp_resolution_ms(task["completedAt"])
    summary["windowResolutionMs"] = step
    if 0 < attributed - window < step:
        summary["windowBasis"] = (
            "%s, read at its stamps' resolution of %d ms: the stages sum %d ms "
            "past the stamps' difference of %d ms, under one step, so the "
            "window is that sum" % (WINDOW_BASIS, step, attributed - window, window))
        window = attributed
    summary.update(windowMs=window, attributedMs=attributed,
                   unattributedMs=max(0, window - attributed),
                   overrunMs=max(0, attributed - window))
    return summary


def is_unreadable(summary):
    """Whether `summarize` withheld its figures because the record's stages
    could not be read - the list itself, or a stage in it - as against a
    record that is readable and simply has no window (no first start, no
    completion, a completion before the start). A reader prints the two
    differently: one is a record to repair, the other a window not yet
    there."""
    return any(m == STAGES_FIELD or m.startswith(STAGES_FIELD + "[")
               for m in (summary or {}).get("missing") or [])


# --- the timeline: every millisecond of the window, given to one step -----------
# `summarize` adds the stages up, kind by kind, which says how long each kind of
# work took - and stages overlap: a red-first proof launched beside the gate
# runs while the gate does, and a `next` call's span holds the steps timed
# inside it. A sum cannot say where the WALL time went. The timeline does: it
# walks the window from the first start to the completion and gives each
# millisecond to exactly one stage - the innermost covering it, which is the
# one started latest and, among those, ended first, so a step timed inside a
# call takes its own time from the call, and a later stage in the record breaks
# a tie. A millisecond no stage covers is unattributed, a row of its own. So its
# rows and the unattributed row add up to the window exactly, whatever the
# record holds, and a stage wholly inside another's time shows 0 of its own.
TIMELINE_BASIS = ("each millisecond of timing.firstStartedAt -> completedAt "
                  "given to the innermost stage covering it (latest started, "
                  "then first ended, then later in the record); a millisecond "
                  "no stage covers is unattributed")
UNATTRIBUTED = "unattributed"


def epoch_ms(stamp):
    """A stamp as whole milliseconds since the epoch, or None when it will not
    read."""
    epoch = _usage_core.parse_ts(stamp)
    return None if epoch is None else int(round(epoch * 1000))


def iso_ms(value):
    """Whole milliseconds since the epoch as the ISO stamp this module writes
    for a measured moment: UTC, three decimals."""
    whole, ms = divmod(int(value), 1000)
    return "%s.%03dZ" % (time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(whole)), ms)


def stage_interval(stage):
    """`(start, end)` of a readable stage in epoch milliseconds: its
    `startedAt` to its `endedAt` when it carries one, else to `startedAt` plus
    `ms`. None for a stage those do not place."""
    if not isinstance(stage, dict):
        return None
    start = epoch_ms(stage.get("startedAt"))
    ms = whole_ms(stage.get("ms"))
    if start is None or ms is None:
        return None
    end = epoch_ms(stage.get("endedAt")) if "endedAt" in stage else start + ms
    if end is None or end < start:
        return None
    return start, end


def minus(pieces, covered):
    """The parts of `pieces` - `(start, end)` intervals - no interval of
    `covered` overlaps, as a sorted list of non-empty intervals."""
    out = []
    holes = sorted(c for c in covered if c[1] > c[0])
    for start, end in sorted(pieces):
        cursor = start
        for h_start, h_end in holes:
            if h_end <= cursor or h_start >= end:
                continue
            if h_start > cursor:
                out.append((cursor, h_start))
            cursor = max(cursor, h_end)
            if cursor >= end:
                break
        if cursor < end:
            out.append((cursor, end))
    return out


def _innermost(placed, start, end):
    """The index into `placed` - `(index, start, end)` triples - of the stage
    that holds the segment `start`-`end`: covering it, started latest, ended
    first, later in the record. None when none covers it."""
    best = None
    for index, s, e in placed:
        if s <= start and e >= end and (best is None or (s, -e, index) > best[0]):
            best = ((s, -e, index), index)
    return None if best is None else best[1]


def timeline(task):
    """Where each millisecond of `task`'s window went (`TIMELINE_BASIS`):

    `rows` - one per stage, in the order they began - with its kind, the task,
    its start and end, its recorded `ms`, the milliseconds of the window it
    holds (`attributedMs`), its reason when it carries one and its basis;
    `byKind` - the held milliseconds per kind, in `KINDS` order, for the kinds
    a stage recorded; `unattributedMs` - the window no stage covers; and
    `windowMs`. `byKind` and `unattributedMs` add up to `windowMs` exactly.

    `missing` is `summarize`'s, and while it names anything the window figures
    are None and `rows` still lists what the record holds, unheld - a window
    nobody measured is no window to give out."""
    timing, stages, missing = _read_record(task)
    tid = task.get("id") if isinstance(task, dict) else None
    placed = []
    for index, stage in enumerate(stages):
        span = stage_interval(stage)
        if span is not None:
            placed.append((index, span[0], span[1]))
    held = [0] * len(stages)
    out = {"basis": TIMELINE_BASIS, "windowMs": None, "byKind": {},
           "unattributedMs": None, "missing": list(missing), "rows": []}
    if not missing:
        first = epoch_ms(timing["firstStartedAt"])
        last = epoch_ms(task["completedAt"])
        if last < first:
            out["missing"] = ["a window: completedAt precedes timing.firstStartedAt"]
        else:
            clipped = [(i, max(s, first), min(e, last)) for i, s, e in placed
                       if min(e, last) > max(s, first)]
            points = sorted(set([first, last] + [p for _i, s, e in clipped
                                                 for p in (s, e)]))
            loose = 0
            for a, b in zip(points, points[1:]):
                who = _innermost(clipped, a, b)
                if who is None:
                    loose += b - a
                else:
                    held[who] += b - a
            by = {}
            for kind in KINDS:
                mine = [held[i] for i, st in enumerate(stages)
                        if st.get("kind") == kind]
                if mine:
                    by[kind] = sum(mine)
            out.update(windowMs=last - first, byKind=by, unattributedMs=loose)
    spans = dict((i, (s, e)) for i, s, e in placed)
    for i, stage in sorted(enumerate(stages), key=lambda p: spans.get(
            p[0], (0, 0))):
        span = spans.get(i)
        row = {"kind": stage.get("kind"), "task": tid,
               "startedAt": stage.get("startedAt"),
               "endedAt": iso_ms(span[1]) if span else None,
               "ms": whole_ms(stage.get("ms")),
               "attributedMs": held[i] if out["windowMs"] is not None else None,
               "basis": stage.get("basis")}
        if stage.get("reason"):
            row["reason"] = stage["reason"]
        out["rows"].append(row)
    return out


PHASE_STEPS_BASIS = ("each finished task's timeline (_task_timing.timeline); a "
                     "step's median and mean are over the tasks that recorded "
                     "it, `tasks` says how many; its share is its held time "
                     "over the summed windows; the overhead ratio is the summed "
                     "windows less the summed writer time, over the summed "
                     "writer time")


def _median_int(values):
    ordered = sorted(values)
    mid = len(ordered) // 2
    if len(ordered) % 2:
        return ordered[mid]
    return int(round((ordered[mid - 1] + ordered[mid]) / 2.0))


def _spread(values, wall):
    return {"tasks": len(values), "totalMs": sum(values),
            "medianMs": _median_int(values),
            "meanMs": int(round(sum(values) / float(len(values)))),
            "share": round(sum(values) / float(wall), 4) if wall else None}


def phase_steps(timelines):
    """The phase summary of `{task id: timeline}` - the finished tasks with a
    window, the caller's choice - or None when no timeline has one.

    `steps` holds, per kind any task recorded and in `KINDS` order, the median,
    mean and total of the held milliseconds over the tasks that recorded it
    and its share of the summed windows; `unattributed` the same over every
    task. `overheadRatio` is (summed windows - summed writer) / summed writer,
    and None with `overheadBasis` saying why when no task held writer time - a
    ratio over a writer nobody timed is no ratio."""
    windowed = [tl for tl in (timelines or {}).values()
                if isinstance(tl, dict) and tl.get("windowMs") is not None]
    if not windowed:
        return None
    wall = sum(tl["windowMs"] for tl in windowed)
    steps = {}
    for kind in KINDS:
        values = [tl["byKind"][kind] for tl in windowed if kind in tl["byKind"]]
        if values:
            steps[kind] = _spread(values, wall)
    writer = sum(tl["byKind"].get("writer", 0) for tl in windowed)
    out = {"tasks": len(windowed), "windowMs": wall,
           "medianWindowMs": _median_int([tl["windowMs"] for tl in windowed]),
           "meanWindowMs": int(round(wall / float(len(windowed)))),
           "steps": steps,
           UNATTRIBUTED: _spread([tl["unattributedMs"] for tl in windowed], wall),
           "overheadRatio": round((wall - writer) / float(writer), 3)
           if writer else None,
           "overheadBasis": "(%d ms of windows - %d ms of writer) / %d ms of "
                            "writer" % (wall, writer, writer) if writer else
                            "no summed task held any writer time, so there is "
                            "no writer to divide by",
           "basis": PHASE_STEPS_BASIS}
    return out


# --- the phase's stages ---------------------------------------------------------
# A phase's own steps, timed on the phase rather than on any task: the invariant
# check, the lint probe, the phase review, the wait for CI, and the time a
# decision stop stayed open. `deferred` timed a run of the deferred suites at the
# phase head that the drive no longer makes; no step writes it, and it stays a
# kind so a record that holds one still reads. Each other entry is written by
# the step that ran it, except `decisionOpen`, which is derived
# from the journal's stop and answer rows (`decision_open_stages`) and folded
# into the record, stamps unchanged, when the answer is written.
# The schema's `phaseStage` definition gives `kind` the same list as its enum.
PHASE_KINDS = ("deferred", "invariants", "lintProbe", "phaseReview", "ciWait",
               "decisionOpen")
PHASE_STAGES_FIELD = "stageTiming"
PHASE_STAGE_KEYS = frozenset(["kind", "startedAt", "endedAt", "seconds", "head",
                              "basis"])
DECISION_OPEN_BASIS = "journal drive.stop ts -> drive.answer ts"


def stamp_seconds(started_at, ended_at):
    """Whole seconds from `started_at` to `ended_at`, or None when either will
    not read or the end is before the start - a length nobody measured is no
    length, never 0."""
    start = _usage_core.parse_ts(started_at)
    end = _usage_core.parse_ts(ended_at)
    if start is None or end is None or end < start:
        return None
    return int(round(end - start))


def make_phase_stage(kind, started_at, ended_at, head, basis):
    """One phase stage, its `seconds` computed from its two stamps; None when
    those do not give a length, so the caller writes nothing. `head` is left
    out when None."""
    seconds = stamp_seconds(started_at, ended_at)
    if seconds is None:
        return None
    stage = {"kind": kind, "startedAt": started_at, "endedAt": ended_at,
             "seconds": seconds, "basis": basis}
    if head is not None:
        stage["head"] = head
    return stage


def phase_stage_identity(stage):
    """What makes two phase stages one: the kind, the start and the head. The
    merge keys its union on the same three."""
    return (stage.get("kind"), stage.get("startedAt"), stage.get("head"))


def append_phase_stage(stages, stage):
    """`stages` (a list, or anything else read as none) with `stage` appended
    unless one with its identity is already there."""
    held = [s for s in stages if isinstance(s, dict)] \
        if isinstance(stages, list) else []
    if any(phase_stage_identity(s) == phase_stage_identity(stage) for s in held):
        return held
    return held + [stage]


def decision_open_stages(rows, phase_id):
    """The `decisionOpen` stages of phase `phase_id`, derived from journal
    `rows`: an answer closes the newest open `drive.stop` row naming the same
    decision and subject before it, and only that one. The drive writes a
    stop row again when the same decision comes out over changed facts, and
    an answer is given to the stop then open, so an earlier stop of the same
    matter was superseded and its time is inside the newer stop's; pairing
    each stop with an answer would count that time twice. A stop with no
    answer yet has no stage. Neither row carries a head, so the stage carries
    none. Stages come in the order of their stops."""
    found = []
    for stop, answer in decision_pairs(rows, phase_id):
        stage = make_phase_stage("decisionOpen", stop.get("ts"),
                                 answer.get("ts"), None, DECISION_OPEN_BASIS)
        found.extend([stage] if stage else [])
    return found


def _details(row):
    held = row.get("details") if isinstance(row, dict) else None
    return held if isinstance(held, dict) else {}


def decision_pairs(rows, phase_id):
    """`(stop row, answer row)` for every answered stop of phase `phase_id` in
    journal `rows`, in the order of the stops, paired as
    `decision_open_stages` describes: an answer closes the newest open stop
    of the same decision and subject."""
    def mine(row):
        return str(_details(row).get("phaseId")) == str(phase_id)

    def matter(row):
        return (_details(row).get("decision"), _details(row).get("subject"))

    open_stops = {}
    found = []
    for i, row in enumerate(r for r in rows if mine(r)):
        if row.get("action") == "drive.stop":
            open_stops[matter(row)] = (i, row)
        elif row.get("action") == "drive.answer" and matter(row) in open_stops:
            at, stop = open_stops.pop(matter(row))
            found.append((at, stop, row))
    return [(stop, answer) for _at, stop, answer in sorted(found,
                                                            key=lambda f: f[0])]


def task_decision_spans(rows, phase_id, task_id):
    """`(start ms, end ms, decision)` for every answered stop of phase
    `phase_id` whose subject is task `task_id`, paired by `decision_pairs`; a
    stop with no answer yet, or a stamp that will not read, gives none."""
    out = []
    for stop, answer in decision_pairs(rows, phase_id):
        if str(_details(stop).get("subject")) != str(task_id):
            continue
        start, end = epoch_ms(stop.get("ts")), epoch_ms(answer.get("ts"))
        if start is not None and end is not None and end >= start:
            out.append((start, end, str(_details(stop).get("decision"))))
    return out
