#!/usr/bin/env python3
"""
The one spelling of a gate step a writer's run left to the phase gate for the
Bash tool's foreground bound: the recorder's `--leave-out` flag, the basis its
record lists such a step under, and the reader of those steps off a run.

WHY IT STILL EXISTS. A writer session is no longer handed the recorded gate,
so nothing hands out `--leave-out` any more and the drive takes no writer's
run as a gate. `run-test-gate.py` still accepts the flag and spells it through
`LEAVE_OUT_FLAG` and `FOREGROUND_BASIS`, so this module holds those names until
the flag goes from the recorder; the witness of a writer's stream that lived
here is gone. A recorded row carrying the basis still reads as it was written.

Stdlib only, Python 3.8 compatible.
"""
import os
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


LEAVE_OUT_FLAG = "--leave-out"
FOREGROUND_BASIS = "the Bash tool's foreground bound"
# `_evidence_io.LEFT_TO_PHASE_GATE_KEY`, spelled here because this module
# reaches `_output` alone; its suite holds the two spellings equal.
LEFT_KEY = "leftToPhaseGate"


def foreground_left(run):
    """The steps the recorded `run` lists as left out for `FOREGROUND_BASIS`,
    in the order it lists them."""
    listed = run.get(LEFT_KEY) if isinstance(run, dict) else None
    return [str(e.get("name")) for e in (listed if isinstance(listed, list) else [])
            if isinstance(e, dict) and e.get("basis") == FOREGROUND_BASIS
            and e.get("name")]
