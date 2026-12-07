#!/usr/bin/env python3
"""
The cases for `_run_witness.py` - whether a writer session's stream shows the
recorder command the drive printed, run byte for byte in the foreground, with
a result naming the run and record digest the plan holds.

Every stream here is built by hand. The allow case is first; each refusal after
it is that stream with one thing changed, and each must name the condition it
failed, so a refusal for the wrong reason reads red too.

Exit codes (as a command): 0 selftest pass - 1 selftest fail - 2 usage error.
"""

import json
import os
import shutil
import sys
import tempfile

import _harness                                    # sets sys.path for scripts/ + hooks/
from _output import safe_stdio                     # noqa: E402
import _run_witness as M                           # noqa: E402
import _evidence_io                                # noqa: E402  (LEFT_TO_PHASE_GATE_KEY: the key M spells too)

COMMAND = "'/usr/bin/python3' '/p/run-test-gate.py' '/p/plan.json' P1 --task P1.1 --record --no-reuse"
RUN = "2026-12-07T10:00:00Z.abc123"
DIGEST = "sha256-" + "0" * 31 + "1"
OTHER_DIGEST = "sha256-" + "0" * 31 + "2"


def _green(run=RUN, digest=DIGEST):
    return ("  test   exit 0   ok\nGATE GREEN: every step passed\n"
            "  evidence: recorded %s\n  record %s\n  pointer:  P1.1 now names it\n"
            % (run, digest))


def _events(command=COMMAND, background=None, text=None, is_error=False,
            orphan=False, trailing=False, call=True, list_content=False):
    """A writer stream: init, an assistant turn calling Bash, the user turn
    carrying its result, and the result event - each argument changes one
    thing about it."""
    tool_input = {"command": command}
    if background is not None:
        tool_input["run_in_background"] = background
    body = text if text is not None else _green()
    content = [{"type": "text", "text": body}] if list_content else body
    events = [{"type": "system", "subtype": "init", "session_id": "s"}]
    if call:
        events.append({"type": "assistant", "message": {"content": [
            {"type": "text", "text": "running the gate"},
            {"type": "tool_use", "id": "toolu_1", "name": "Bash",
             "input": tool_input}]}})
        events.append({"type": "user", "message": {"content": [
            {"type": "tool_result", "tool_use_id": "toolu_1",
             "is_error": is_error, "content": content}]}})
    if orphan:
        events.append({"type": "user", "message": {"content": [
            {"type": "tool_result", "tool_use_id": "toolu_ghost",
             "is_error": False, "content": "nothing"}]}})
    events.append({"type": "result", "subtype": "success", "result": "done"})
    if trailing:
        events.append({"type": "assistant", "message": {"content": [
            {"type": "text", "text": "after the result"}]}})
    return events


def _stream(where, name, events):
    path = os.path.join(where, name)
    with open(path, "w", encoding="utf-8") as fh:
        for event in events:
            fh.write(json.dumps(event) + "\n")
    return path


def _leave_out_cases(check):
    """(rw-lo) The one spelling of a step the writer's prompt leaves out: the
    prompt appends it to the handed command, the drive rebuilds the command it
    compares from the run's record, and both pass through here."""
    check("rw19 the record key read here is the one the recorder writes: %r"
          % (M.LEFT_KEY,), M.LEFT_KEY == _evidence_io.LEFT_TO_PHASE_GATE_KEY)
    check("rw20 the leave-out arguments are sorted and once each, so two "
          "callers naming one set spell one command: %r"
          % (M.leave_out_args(["b", "a", "b"]),),
          M.leave_out_args(["b", "a", "b"]) == ["--leave-out", "a", "--leave-out", "b"]
          and M.leave_out_args([]) == [])
    check("rw21 the handed command is the base with each word quoted, and the "
          "base itself when nothing is left out: %r"
          % (M.handed_command("run x", ["a b"]),),
          M.handed_command("run x", ["a b"]) == "run x --leave-out 'a b'"
          and M.handed_command("run x", []) == "run x")
    run = {M.LEFT_KEY: [
        {"name": "slow", "basis": M.FOREGROUND_BASIS},
        {"name": "browser", "basis": "executor.phaseGateOnly"},
        "not a record"]}
    check("rw22 only the steps left out for the foreground bound are read back, "
          "never one the config's setting left: %r" % (M.foreground_left(run),),
          M.foreground_left(run) == ["slow"] and M.foreground_left({}) == []
          and M.foreground_left(None) == [])


def _cases(check):
    _leave_out_cases(check)
    where = tempfile.mkdtemp(prefix="run-witness-")
    try:
        _witness_cases(check, where)
    finally:
        shutil.rmtree(where, ignore_errors=True)


def _witness_cases(check, where):
    good = _stream(where, "good.jsonl", _events())
    ok, basis = M.witness([good], COMMAND, RUN, DIGEST)
    check("rw1 a stream holding the printed command byte for byte, its non-error "
          "result naming the run id and the record digest, witnesses the run, "
          "and the basis names the stream and the line: %r" % (basis,),
          ok is True and good in basis and "line 2" in basis)

    listed = _stream(where, "listed.jsonl", _events(list_content=True))
    ok, basis = M.witness([listed], COMMAND, RUN, DIGEST)
    check("rw2 THE TWIN of rw1 with the result's content as a list of text "
          "blocks, the other shape a tool result takes: %r" % (basis,),
          ok is True)

    summary = ("[run-test-gate] GATE GREEN: ... [clipped; --verbose prints all "
               "of it]; evidence: recorded %s; record %s; pointer: P1.1 now "
               "names it\n" % (RUN, DIGEST))
    one_line = _stream(where, "oneline.jsonl", _events(text=summary))
    ok, basis = M.witness([one_line], COMMAND, RUN, DIGEST)
    check("rw2b THE TWIN of rw1 in the one-line summary the recorder prints by "
          "default, its verdict after the recorder's tag: %r" % (basis,),
          ok is True)
    tagged_red = _stream(where, "taggedred.jsonl", _events(
        text=summary.replace("GATE GREEN", "GATE RED")))
    ok, basis = M.witness([tagged_red], COMMAND, RUN, DIGEST)
    check("rw2c ...and that summary saying GATE RED refuses: %r" % (basis,),
          ok is False and "GATE GREEN" in basis)

    fg = _stream(where, "fg.jsonl", _events(background=False))
    ok, basis = M.witness([fg], COMMAND, RUN, DIGEST)
    check("rw3 run_in_background spelled false is a foreground call: %r" % (basis,),
          ok is True)

    refusals = [
        ("rw4", "a prefixed command", _events(command="cd /x && " + COMMAND),
         "byte for byte"),
        ("rw5", "a background call", _events(background=True), "background"),
        ("rw6", "a result naming another digest",
         _events(text=_green(digest=OTHER_DIGEST)), DIGEST),
        ("rw7", "a result naming another run",
         _events(text=_green(run="2026-12-07T10:00:00Z.other")), RUN),
        ("rw8", "a result marked as an error", _events(is_error=True), "error"),
        ("rw9", "a red result", _events(text=_green().replace(
            "GATE GREEN", "GATE RED")), "GATE GREEN"),
        ("rw10", "an orphan tool_result", _events(orphan=True), "toolu_ghost"),
        ("rw11", "a line after the result event", _events(trailing=True),
         "after the last result"),
        ("rw12", "no such call at all", _events(call=False), "byte for byte"),
    ]
    for label, what, events, named in refusals:
        path = _stream(where, "%s.jsonl" % (label,), events)
        ok, basis = M.witness([path], COMMAND, RUN, DIGEST)
        check("%s %s refuses, naming why (%r): %r" % (label, what, named, basis),
              ok is False and named in basis and path in basis)

    no_result = _stream(where, "noresult.jsonl", _events()[:-1])
    ok, basis = M.witness([no_result], COMMAND, RUN, DIGEST)
    check("rw13 a stream with no result event is not consistent: %r" % (basis,),
          ok is False and "no result event" in basis)

    bad = os.path.join(where, "bad.jsonl")
    with open(bad, "w", encoding="utf-8") as fh:
        fh.write(json.dumps(_events()[0]) + "\nnot json\n")
    ok, basis = M.witness([bad], COMMAND, RUN, DIGEST)
    check("rw14 a line that is not JSON makes the stream unread, never skipped: "
          "%r" % (basis,), ok is False and "line 2" in basis)

    ok, basis = M.witness([], COMMAND, RUN, DIGEST)
    check("rw15 no stream at all is no witness, said as such: %r" % (basis,),
          ok is False and "no writer stream" in basis)

    missing = os.path.join(where, "missing.jsonl")
    refused = _stream(where, "refused.jsonl", _events(background=True))
    ok, basis = M.witness([missing, refused, good], COMMAND, RUN, DIGEST)
    check("rw16 one witnessing stream among several is enough, and the basis "
          "names that one: %r" % (basis,), ok is True and good in basis)
    ok, basis = M.witness([missing, refused], COMMAND, RUN, DIGEST)
    check("rw17 with none witnessing, the basis carries each stream's own "
          "reason: %r" % (basis,),
          ok is False and missing in basis and "background" in basis)

    ok, basis = M.witness([good], "", RUN, DIGEST)
    check("rw18 an empty command is never witnessed, though a call might carry "
          "one: %r" % (basis,), ok is False)


def _selftest():
    return _harness.run(_cases)


if __name__ == "__main__":
    safe_stdio()
    if "--selftest" in sys.argv[1:]:
        raise SystemExit(_selftest())
    sys.stderr.write("usage: test__run_witness.py --selftest\n")
    raise SystemExit(2)
