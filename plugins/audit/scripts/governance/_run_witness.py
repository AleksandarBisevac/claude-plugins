#!/usr/bin/env python3
"""
Whether a writer session's stream witnesses the recorded gate run the plan
holds: the session called Bash with the recorder command the drive printed,
in the foreground, and the call's result recorded that run under that record
digest.

THE COMMAND IS COMPARED, NEVER READ. A call stands only when its
`input.command` is the string the drive handed the writer, byte for byte: no
pattern over what a command might do, no prefix or wrapper allowed, so a
writer cannot make some other command's output pass for the gate's. The run
id and the digest come from the plan, and the digest is the one the recorder
prints when it writes the record (`_evidence_io.record_digest`): a record
rewritten after the run no longer matches what the stream shows.

A STREAM THAT DOES NOT HANG TOGETHER WITNESSES NOTHING. Every tool result must
follow the call it answers, and nothing may follow the stream's last result
event - the session ended there, so a line after it was written by something
else. A line that is not JSON makes the stream unread, never skipped.

Pure functions over the events of the files handed in; nothing else is read.

Stdlib only, Python 3.8 compatible.
"""
import json
import os
import re
import shlex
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

# The recorder's own lines on a green recorded run: the verdict, then the run
# it recorded and the digest of the record it wrote (`run-test-gate.py`).
GREEN_LINE = "GATE GREEN"
# The verdict opens a line, or follows the recorder's own `[run-test-gate] `
# tag on the one-line summary its default form prints.
_GREEN = re.compile(r"^(?:\[run-test-gate\] )?GATE GREEN\b", re.M)
_RECORDED = re.compile(r"evidence: recorded ([^\s;]+)[\s;]*record "
                       r"(sha256-[0-9a-f]+)")


# --- what the handed command leaves out ------------------------------------------
# A gate step whose recorded mean outlives the Bash tool's foreground bound is
# left to the phase gate by the writer's prompt, so the command the prompt hands
# must not run it: the recorder takes `LEAVE_OUT_FLAG` once per such step, and
# its record lists the step under `_evidence_io.LEFT_TO_PHASE_GATE_KEY` with
# `FOREGROUND_BASIS` as the basis - never among the steps that ran. The prompt,
# the recorder and the drive's witness all spell the flag through
# `leave_out_args`, so the command the drive compares byte for byte is the one
# the prompt printed.
LEAVE_OUT_FLAG = "--leave-out"
FOREGROUND_BASIS = "the Bash tool's foreground bound"
# `_evidence_io.LEFT_TO_PHASE_GATE_KEY`, spelled here because this module
# reaches `_output` alone; its suite holds the two spellings equal.
LEFT_KEY = "leftToPhaseGate"


def leave_out_args(names):
    """The recorder arguments leaving out each of `names`, sorted and once
    each, so two callers naming one set spell one command."""
    return [arg for name in sorted(set(names)) for arg in (LEAVE_OUT_FLAG, name)]


def handed_command(base, names):
    """`base` - the recorder command, already one shell string - with
    `leave_out_args(names)` appended, each word quoted; `base` itself when
    `names` is empty."""
    return " ".join([base] + [shlex.quote(w) for w in leave_out_args(names)])


def foreground_left(run):
    """The steps the recorded `run` lists as left out for `FOREGROUND_BASIS`,
    in the order it lists them."""
    listed = run.get(LEFT_KEY) if isinstance(run, dict) else None
    return [str(e.get("name")) for e in (listed if isinstance(listed, list) else [])
            if isinstance(e, dict) and e.get("basis") == FOREGROUND_BASIS
            and e.get("name")]


def read_events(path):
    """`([(line_number, event)], None)` - every line of the stream at `path`,
    1-based - or `(None, why)` when it cannot be read or a line is not a JSON
    object."""
    try:
        with open(path, "r", encoding="utf-8") as fh:
            raw = fh.read()
    except (OSError, TypeError, UnicodeDecodeError) as exc:
        return None, "it could not be read (%s)" % (exc.__class__.__name__,)
    events = []
    for number, line in enumerate(raw.splitlines(), 1):
        if not line.strip():
            continue
        try:
            event = json.loads(line)
        except ValueError:
            return None, "line %d is not JSON" % (number,)
        if not isinstance(event, dict):
            return None, "line %d is not a JSON object" % (number,)
        events.append((number, event))
    return events, None


def _blocks(event, kind):
    """The content blocks of type `kind` in `event`'s message."""
    content = (event.get("message") or {}).get("content") \
        if isinstance(event.get("message"), dict) else None
    return [b for b in (content if isinstance(content, list) else [])
            if isinstance(b, dict) and b.get("type") == kind]


def result_text(block):
    """A tool result's text: its content as a string, or its text blocks
    joined by newlines."""
    content = block.get("content")
    if isinstance(content, str):
        return content
    return "\n".join(str(b.get("text") or "") for b in (
        content if isinstance(content, list) else [])
        if isinstance(b, dict) and b.get("type") == "text")


def inconsistency(events):
    """Why `events` do not hang together as one session's stream, or None:
    a tool result with no earlier call of its id, no result event, or an
    event after the last result event."""
    seen = set()
    for number, event in events:
        for block in _blocks(event, "tool_use"):
            seen.add(block.get("id"))
        for block in _blocks(event, "tool_result"):
            if block.get("tool_use_id") not in seen:
                return ("line %d holds a tool_result for %s, which no earlier "
                        "tool_use called" % (number, block.get("tool_use_id")))
    results = [n for n, e in events if e.get("type") == "result"]
    if not results:
        return "the stream holds no result event"
    after = [n for n, _e in events if n > results[-1]]
    if after:
        return ("line %d comes after the last result event (line %d)"
                % (after[0], results[-1]))
    return None


def _calls(events, command):
    """`(matched, others)` - the Bash calls whose command is `command`, each
    `(line, block)`, and how many Bash calls ran some other command."""
    matched, others = [], 0
    for number, event in events:
        for block in _blocks(event, "tool_use"):
            if block.get("name") != "Bash":
                continue
            given = block.get("input") if isinstance(block.get("input"), dict) else {}
            if command and given.get("command") == command:
                matched.append((number, block))
            else:
                others += 1
    return matched, others


def _answer(events, call_id):
    """`(line, block)` of the tool result answering `call_id`, or None."""
    for number, event in events:
        for block in _blocks(event, "tool_result"):
            if block.get("tool_use_id") == call_id:
                return number, block
    return None


def call_refusal(events, line, block, run_id, digest):
    """`(None, result_line)` when the call at `line` ran in the foreground and
    its result, not an error, carries the green line and names `run_id` under
    `digest`; else `(why, None)`."""
    if block["input"].get("run_in_background"):
        return "the call at line %d ran in the background" % (line,), None
    answer = _answer(events, block.get("id"))
    if answer is None:
        return "the call at line %d has no tool_result" % (line,), None
    number, result = answer
    if result.get("is_error") is not False and result.get("is_error") is not None:
        return "its result at line %d is marked as an error" % (number,), None
    text = result_text(result)
    if not _GREEN.search(text):
        return "its result at line %d carries no %s line" % (number, GREEN_LINE), None
    if (run_id, digest) not in _RECORDED.findall(text):
        return ("its result at line %d does not record run %s under record %s"
                % (number, run_id, digest)), None
    return None, number


def stream_witness(path, command, run_id, digest):
    """`(True, basis)` when the stream at `path` witnesses the run, else
    `(False, why)` - each `why` naming the condition that failed."""
    events, why = read_events(path)
    if events is None:
        return False, why
    why = inconsistency(events)
    if why is not None:
        return False, why
    matched, others = _calls(events, command)
    if not matched:
        return False, ("no Bash call ran the printed command byte for byte "
                       "(%d Bash call(s) ran another command)" % (others,))
    reasons = []
    for line, block in matched:
        why, result_line = call_refusal(events, line, block, run_id, digest)
        if why is None:
            return True, ("the Bash call at line %d ran the printed command and "
                          "its result at line %d recorded run %s, record %s"
                          % (line, result_line, run_id, digest))
        reasons.append(why)
    return False, "; ".join(reasons)


def witness(streams, command, run_id, digest):
    """`(ok, basis)` - ok when one of `streams` (the paths of this start's
    writer sessions) witnesses the recorded run `run_id` under `digest`, made
    by the Bash call of `command`; `basis` names the stream and the lines
    that witnessed, or each stream's reason when none did."""
    if not streams:
        return False, "no writer stream of this start was recorded"
    reasons = []
    for path in streams:
        ok, why = stream_witness(path, command, run_id, digest)
        if ok:
            return True, "stream %s: %s" % (path, why)
        reasons.append("stream %s: %s" % (path, why))
    return False, "; ".join(reasons)
