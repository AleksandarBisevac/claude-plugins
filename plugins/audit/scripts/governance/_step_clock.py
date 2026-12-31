"""The drive's step clock: where a `next` call's own time goes, and what a task
waited on between them.

A task's timing record held the stretches some other record measured - a
session's result, a gate run's ledger row, the commit verb's runs - and nothing
for the drive itself: the work a `next` call does after a writer returns
(integrating, filing the claim, judging a review, writing the step's text or a
decision, asking CI) and the time a task sat waiting while the drive served a
sibling or a wave barrier held it. That time read as unattributed, and it was
the part of a task's wall time nobody could name.

THE CLOCK IS IN-PROCESS AND WRITES ONCE PER CALL. `begin_call` starts it on the
call's context; `region` (or the `timed` decorator) times one step of the
drive's own work, nested steps subtracting from the step around them, so each
step's `ms` is its own time; `end_call` closes the call's envelope - the call's
time no step inside it claimed, kind `drive` - and appends every step of the
call to the phase's step log under the state dir (`log_dir`), one JSON line
per step, in one write. No process is started and nothing is committed: a
metric that adds work to what it measures measures itself.

A STEP REACHES THE TASK THROUGH THE WRITE THE CLOSE ALREADY MAKES.
`task_stages` reads the step log back for one task when the drive closes it,
with the steps the closing call timed so far (`cut` ends the call's envelope
there; `claim_pending` makes those that named no task the closing task's, in
the rows the log is then written from, so one step is one task's), and turns
them into timing stages the close carries through `--stage`:

  * every step the clock timed for the task, under its own kind;
  * `decision` - each stop about the task, from the journal's stop row to the
    answer that closed it, in the parts no other stage of the task covers;
  * `queued` - the parts of the task's window no stage of its own covers while
    the drive was serving another subject: inside a `next` call about a
    sibling, or after one, while the main loop ran the step that call printed.
    The reason names the sibling and its step, or the wave the task was a
    member of when the step was a wave's - the wave barrier;
  * `drive` with a reason - a `next` call over a wave the task is a member of,
    in the parts no stage of its own covers: the call served every member.

The derived stages are cut against everything the task already holds, so they
never overlap its own stages and a sum of the record stays a sum of disjoint
time. A gap the log cannot explain - the drive's last call was about the task
itself, or the log is gone - stays unattributed, which is what the timeline
then says; it is never filled with a guess.

THE LOG IS LOCAL STATE, NOT A RECORD. It sits beside the drive's other working
files; deleting it loses the steps not yet folded into a task, and those are
then unattributed time - said, never zero.

This module carries no `--selftest` of its own; its cases live in
`tests/test__step_clock.py` - see `tests/_harness.py`.

Stdlib only, Python 3.8 compatible.
"""
import contextlib
import functools
import json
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

import _task_timing  # noqa: E402  (the stage shape, the intervals, the decision pairs)


# The call's clock, kept on the drive's context under this key; a context with
# none is a call nobody is timing, and every step runs plain.
CLOCK_KEY = "stepClock"
# The phase's step log: `<state dir>/<LOG_DIR>/<phase><LOG_SUFFIX>`. Not under
# the drive's working directory: that directory's presence is the drive's own
# state - a run in flight - and a timing record must not read as one.
LOG_DIR = "steps"
LOG_SUFFIX = ".steps.jsonl"
STEP_BASIS = ("the drive's step clock, in-process around this step of a next "
              "call, less the steps timed inside it (step log %s)")
CALL_BASIS = ("the drive's step clock: this next call from %s, less the steps "
              "timed inside it (step log %s)")
DERIVED_BASIS = ("the drive's step log %s - the next calls and the step each "
                 "printed - less every stage the task already holds")
DECISION_BASIS = ("journal drive.stop ts -> drive.answer ts, less every stage "
                  "the task already holds")


# THE CLOCK NEVER STEPS BACK. A step's length is the difference of two
# readings, and a wall clock the system sets back between them makes that
# difference negative, or a parent's own time longer than its span - a stage
# the close refuses. So a reading is the epoch moment this process started at,
# plus the monotonic time since: an epoch stamp for the log, a length that
# only grows.
_EPOCH_AT_START = time.time()
_MONO_AT_START = time.monotonic()


def _now_ms():
    return int(round((_EPOCH_AT_START + (time.monotonic() - _MONO_AT_START))
                     * 1000))


def now_ms():
    """This moment in epoch milliseconds, read off the clock every step here
    reads - so a close that cuts the call and the reading that follows it
    agree on when now is."""
    return _now_ms()


def log_dir(state_dir):
    """The directory of every phase's step log under the state dir."""
    return os.path.join(state_dir, LOG_DIR)


def log_path(log_dir_, phase):
    return os.path.join(log_dir_, "%s%s" % (phase, LOG_SUFFIX))


# --- timing a call --------------------------------------------------------------
def begin_call(ctx, now=None):
    """Start the clock of one `next` call on `ctx`."""
    at = _now_ms() if now is None else now
    ctx[CLOCK_KEY] = {"callStart": at, "segStart": at, "children": 0,
                      "stack": [], "rows": []}


def _clock(ctx):
    held = ctx.get(CLOCK_KEY) if isinstance(ctx, dict) else None
    return held if isinstance(held, dict) else None


def _row(kind, task, start, end, ms, reason=None):
    """One step's log row. Its length is held inside its span, and its end is
    never before its start, whatever clock gave the readings - so no row this
    writes is one `_task_timing.stage_problems` refuses for its span."""
    end = max(end, start)
    row = {"kind": kind, "task": task, "startedAt": _task_timing.iso_ms(start),
           "endedAt": _task_timing.iso_ms(end),
           "ms": min(max(0, int(ms)), end - start)}
    if reason:
        row["reason"] = reason
    return row


@contextlib.contextmanager
def region(ctx, kind, task=None, reason=None, now=None):
    """Time the body as one step of `kind` for `task` (an id, or None for the
    call's subject). Nested steps subtract from it, so the row it leaves holds
    its own time; a `kind` of None is a step timed elsewhere - a gate run, a
    proof, the commit verb, whose stages their own records give - that still
    subtracts from the step around it and leaves no row. A context with no
    clock runs the body plain. `now` is a clock for the cases: a callable
    giving epoch milliseconds."""
    clock = _clock(ctx)
    if clock is None:
        yield
        return
    tick = now or _now_ms
    frame = {"start": tick(), "children": 0}
    frame["counted"] = frame["start"]
    clock["stack"].append(frame)
    try:
        yield
    finally:
        end = tick()
        clock["stack"].pop()
        whole = end - frame["start"]
        if clock["stack"]:
            clock["stack"][-1]["children"] += whole
        else:
            clock["children"] += end - frame["counted"]
        if kind is not None:
            clock["rows"].append(_row(kind, task, frame["start"], end,
                                      whole - frame["children"], reason))


def _task_of(names, args, kwargs):
    """The id of the task a timed function was called for: its `task`
    argument's `id`, or its `task_id`; None when it takes neither."""
    for name in ("task", "task_id"):
        if name in kwargs:
            value = kwargs[name]
        elif name in names and names.index(name) < len(args):
            value = args[names.index(name)]
        else:
            continue
        if isinstance(value, dict):
            return value.get("id")
        return value if isinstance(value, str) else None
    return None


def timed(kind):
    """A decorator timing every call of a drive function as a `region` of
    `kind` (None: timed elsewhere, see `region`), for the task its `task` or
    `task_id` argument names. Its first argument is the drive's context."""
    def wrap(fn):
        code = getattr(fn, "__code__", None)
        names = list(code.co_varnames[:code.co_argcount]) if code else []

        def run(*args, **kwargs):
            ctx = args[0] if args else kwargs.get("ctx")
            if _clock(ctx) is None:
                return fn(*args, **kwargs)
            with region(ctx, kind, _task_of(names, args, kwargs)):
                return fn(*args, **kwargs)
        return functools.update_wrapper(run, fn)
    return wrap


# A drive function whose time another record gives - the recorded gate run, the
# red-first proof, the commit verb, the base run - so it leaves no row of its
# own and still takes its time out of the step around it.
elsewhere = timed(None)


def _cut_envelope(clock, end, task, extra=None):
    """The call's envelope from its last cut to `end`, less the steps that ran
    inside it, as a `drive` row for `task`; the cut moves to `end`."""
    open_top = clock["stack"][0] if clock["stack"] else None
    inside = clock["children"]
    if open_top is not None:
        inside += end - open_top["counted"]
        open_top["counted"] = end
    row = _row("drive", task, clock["segStart"], end,
               (end - clock["segStart"]) - inside)
    row.update(extra or {})
    clock["segStart"], clock["children"] = end, 0
    return row


def cut(ctx, task, now=None):
    """End the call's envelope here, for `task`: the close calls this before
    it reads the task's steps (`task_stages`), so the part of the call before
    the close is one of them. Nothing when no clock runs, or when nothing ran
    since the last cut."""
    clock = _clock(ctx)
    end = _now_ms() if now is None else now
    if clock is None or end <= clock["segStart"]:
        return
    clock["rows"].append(_cut_envelope(clock, end, task))


def said_subject(said, fallback):
    """`(subject, step, members)` of what a `next` call printed: a signal's
    own fields, or a plain print's `signal` block, else `fallback` and no
    step."""
    if isinstance(said, dict):
        fields = said if "verb" in said and "subject" in said \
            else said.get("signal")
        if isinstance(fields, dict) and fields.get("subject"):
            members = [m.get("subject") if isinstance(m, dict) else m
                       for m in fields.get("members") or []]
            subjects = [s for s in fields.get("subjects") or [] if s]
            return (fields["subject"], fields.get("step"),
                    [m for m in members if m] or subjects[1:])
    return fallback, None, []


def end_call(ctx, said, fallback, log_dir_, now=None):
    """Close the call's clock: its envelope's last part as a `drive` row for
    the call's subject (`said_subject`) carrying the call's start, the step it
    printed and a wave's members; every row with no task named given that
    subject; and every row appended to the phase's step log in one write.
    None, or why the log was not written. The clock is removed either way."""
    clock = ctx.pop(CLOCK_KEY, None) if isinstance(ctx, dict) else None
    if not isinstance(clock, dict):
        return None
    subject, step, members = said_subject(said, fallback)
    end = _now_ms() if now is None else now
    rows = clock["rows"] + [_cut_envelope(clock, end, subject, {
        "call": _task_timing.iso_ms(clock["callStart"]), "step": step or "",
        "members": members})]
    for row in rows:
        if row.get("task") is None:
            row["task"] = subject
    path = log_path(log_dir_, ctx.get("phase"))
    try:
        os.makedirs(log_dir_, exist_ok=True)
        with open(path, "a", encoding="utf-8", newline="\n") as fh:
            fh.write("".join(json.dumps(r, sort_keys=True) + "\n" for r in rows))
    except OSError as exc:
        return "the step log %s was not written (%s: %s)" % (
            path, type(exc).__name__, exc)
    return None


def pending_rows(ctx):
    """The rows the running call timed so far, envelope cuts included."""
    clock = _clock(ctx)
    return list(clock["rows"]) if clock else []


def claim_pending(ctx, task_id):
    """The rows the running call timed so far, each naming no task given
    `task_id` in place - the close of that task reads them, and `end_call`
    then writes them under it rather than under the call's subject, so a row
    is one task's time and never two tasks'."""
    clock = _clock(ctx)
    if clock is None:
        return []
    for row in clock["rows"]:
        if row.get("task") is None:
            row["task"] = task_id
    return list(clock["rows"])


# --- reading it back for a task ---------------------------------------------------
def read_log(path):
    """`(rows, problem)`: every JSON object line of the step log at `path`;
    `([], None)` when there is none, `([], why)` when it cannot be read. A line
    that does not parse - a write cut short - is skipped."""
    try:
        with open(path, "r", encoding="utf-8") as fh:
            text = fh.read()
    except FileNotFoundError:
        return [], None
    except (OSError, UnicodeDecodeError) as exc:
        return [], "%s: %s" % (type(exc).__name__, exc)
    rows = []
    for line in text.splitlines():
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if isinstance(row, dict):
            rows.append(row)
    return rows, None


def _span(row):
    start = _task_timing.epoch_ms(row.get("startedAt"))
    end = _task_timing.epoch_ms(row.get("endedAt"))
    return (start, end) if start is not None and end is not None \
        and end >= start else None


def _calls(rows):
    """`(start, end, subject, step, members)` of every finished call the log
    holds - the rows that carry `call` - in the order they started."""
    out = []
    for row in rows:
        start = _task_timing.epoch_ms(row.get("call"))
        end = _task_timing.epoch_ms(row.get("endedAt"))
        if start is None or end is None or end < start:
            continue
        members = row.get("members")
        out.append((start, end, row.get("task"), row.get("step") or "a step",
                    [m for m in members if isinstance(m, str)]
                    if isinstance(members, list) else []))
    return sorted(out, key=lambda c: c[0])


def _pieces_to_stages(kind, pieces, reason, basis):
    return [_task_timing.make_stage(kind, _task_timing.iso_ms(a), b - a, basis,
                                    ended_at=_task_timing.iso_ms(b), reason=reason)
            for a, b in pieces]


def _wait_segments(calls, task_id, until):
    """`(start, end, kind, reason)` for each stretch the drive spent on a
    subject other than `task_id`: each call about another subject, and the
    time after it to the next call (or `until`) while the main loop ran the
    step it printed. A call over a wave holding the task is the drive's work
    for it, shared; the time after it is the wave barrier."""
    out = []
    for i, (start, end, subject, step, members) in enumerate(calls):
        after = calls[i + 1][0] if i + 1 < len(calls) else until
        if subject == task_id:
            continue
        if task_id in members:
            out.append((start, end, "drive",
                        "a next call over the wave %s is a member of (%s, %d "
                        "members), shared" % (task_id, step, len(members))))
            out.append((end, after, "queued",
                        "wave barrier: the wave %s handed out held %s until "
                        "the rest of its members were back (%s)"
                        % (step, task_id, ", ".join(
                            m for m in members if m != task_id) or "none")))
            continue
        out.append((start, end, "queued",
                    "behind %s: a next call about it (%s)" % (subject, step)))
        out.append((end, after, "queued",
                    "behind %s: the main loop ran the %s step for it"
                    % (subject, step)))
    return [s for s in out if s[1] > s[0]]


def task_stages(task, rows, phase_id, held, journal_rows, until, where):
    """The timing stages the step log `rows` (and the journal's `journal_rows`)
    give `task` up to `until` (epoch ms, the close), as the module docstring
    lists them, each cut against `held` - the stages the task's record holds
    and the close already carries - and against each other in that order:
    the clock's own steps, then decisions, then the derived drive and queued
    time. `where` names the log in each basis."""
    tid = task.get("id")
    first = _task_timing.epoch_ms(((task.get("timing") or {}).get(
        "firstStartedAt")))
    if first is None:
        return []
    covered = [s for s in (_task_timing.stage_interval(h) for h in held) if s]
    out = []
    for row in rows:
        span = _span(row)
        ms = _task_timing.whole_ms(row.get("ms"))
        if row.get("task") != tid or span is None or ms is None \
                or row.get("kind") not in _task_timing.DRIVE_KINDS:
            continue
        # A row an older clock wrote may hold more than its span; the length
        # is the span's time less what was timed inside it, so never more.
        out.append(_task_timing.make_stage(
            row["kind"], row["startedAt"], min(ms, span[1] - span[0]),
            (CALL_BASIS % (row["call"], where)) if row.get("call")
            else STEP_BASIS % (where,), ended_at=row["endedAt"],
            reason=row.get("reason")))
        covered.append(span)
    def fresh(start, end):
        clipped = (max(start, first), min(end, until))
        if clipped[1] <= clipped[0]:
            return []
        pieces = _task_timing.minus([clipped], covered)
        covered.extend(pieces)
        return pieces

    for start, end, decision in _task_timing.task_decision_spans(
            journal_rows or [], phase_id, tid):
        out.extend(_pieces_to_stages("decision", fresh(start, end), decision,
                                     DECISION_BASIS))
    for start, end, kind, reason in _wait_segments(_calls(rows), tid, until):
        out.extend(_pieces_to_stages(kind, fresh(start, end), reason,
                                     DERIVED_BASIS % (where,)))
    return out
