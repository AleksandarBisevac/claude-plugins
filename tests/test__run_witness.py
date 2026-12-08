#!/usr/bin/env python3
"""
The cases for `_run_witness.py` - the one spelling of a gate step a writer's
run left to the phase gate for the Bash tool's foreground bound, which the
recorder still reads until its `--leave-out` flag goes.

Exit codes (as a command): 0 selftest pass - 1 selftest fail - 2 usage error.
"""

import sys

import _harness                                    # sets sys.path for scripts/ + hooks/
from _output import safe_stdio                     # noqa: E402
import _run_witness as M                           # noqa: E402
import _evidence_io                                # noqa: E402  (LEFT_TO_PHASE_GATE_KEY: the key M spells too)


def _cases(check):
    check("rw19 the record key read here is the one the recorder writes: %r"
          % (M.LEFT_KEY,), M.LEFT_KEY == _evidence_io.LEFT_TO_PHASE_GATE_KEY)
    check("rw23 the flag is the recorder's `--leave-out` and the basis names "
          "the foreground bound: %r" % ((M.LEAVE_OUT_FLAG, M.FOREGROUND_BASIS),),
          M.LEAVE_OUT_FLAG == "--leave-out"
          and M.FOREGROUND_BASIS == "the Bash tool's foreground bound")
    run = {M.LEFT_KEY: [
        {"name": "slow", "basis": M.FOREGROUND_BASIS},
        {"name": "browser", "basis": "executor.phaseGateOnly"},
        "not a record"]}
    check("rw22 only the steps left out for the foreground bound are read back, "
          "never one the config's setting left: %r" % (M.foreground_left(run),),
          M.foreground_left(run) == ["slow"] and M.foreground_left({}) == []
          and M.foreground_left(None) == [])
    check("rw24 the witness of a writer's stream is gone: no `witness`, "
          "`handed_command` or `leave_out_args` is left to call: %r"
          % ([n for n in ("witness", "handed_command", "leave_out_args")
              if hasattr(M, n)],),
          not any(hasattr(M, n) for n in ("witness", "handed_command",
                                          "leave_out_args")))


def _selftest():
    return _harness.run(_cases)


if __name__ == "__main__":
    safe_stdio()
    if "--selftest" in sys.argv[1:]:
        raise SystemExit(_selftest())
    sys.stderr.write("usage: test__run_witness.py --selftest\n")
    raise SystemExit(2)
