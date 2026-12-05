#!/usr/bin/env python3
"""
The cases for `_suite_command.py` - which command runs the suites a task adds.

These call the functions directly. What the writer's prompt does with the
answers is held by the `ws` and `wp` cases in `test_audit_lookup.py`.

Exit codes (as a command): 0 selftest pass - 1 selftest fail - 2 usage error.
"""
import sys

import _harness                                    # sets sys.path for scripts/ + hooks/
from _output import safe_stdio                     # noqa: E402
import _suite_command as M                         # noqa: E402

_SUITE = "tests/test_refund.py"
_SWEEP = "python3 tools/sweep-selftests.py"


def _cut_cases(check):
    """`own_suite_command`: a declared command cut down to the task's suites."""
    cut = M.own_suite_command
    whole = "%s %s tests/test_other.py tools/_suite.py" % (_SWEEP, _SUITE)
    got = cut(whole, [_SUITE])
    check("sc1 the cut keeps the runner and drops every other path it is "
          "handed: %r" % (got,), got == "%s %s" % (_SWEEP, _SUITE))
    module_run = "python3 -m pytest tests/test_other.py %s -q" % (_SUITE,)
    shapes = (cut(module_run, [_SUITE]),
              cut("python3 a.py %s && vermin x.py" % (_SUITE,), [_SUITE]),
              cut(whole, ["tests/test_absent.py"]))
    check("sc2 the cut reads the command's shape: a module run has no script, "
          "so its first path is a suite and is dropped; a compound command and "
          "one naming none of the task's suites are not cut: %r" % (shapes,),
          shapes == ("python3 -m pytest %s -q" % (_SUITE,), None, None))
    rooted = cut("python3 $ROOT/tools/sweep-selftests.py %s tests/test_other.py"
                 % (_SUITE,), [_SUITE])
    check("sc3 a $ROOT word stays unquoted in the cut: %r" % (rooted,),
          rooted == "python3 $ROOT/tools/sweep-selftests.py %s" % (_SUITE,))
    only = "%s --only=tests/test_other.py" % (_SWEEP,)
    kept = cut("%s %s" % (only, _SUITE), [_SUITE])
    check("sc4 a --only=<suite> word is a flag the cut keeps whole: %r" % (kept,),
          kept == "%s %s" % (only, _SUITE))


def _plan(gate, spelled=()):
    """A plan whose one task gates on `gate`; `spelled` is a phase gate, where
    the plan can show a runner handed a suite path."""
    task = {"id": "P1.1", "tests": {"gate": list(gate)}}
    return {"meta": {"buildCommands": {}},
            "phases": [{"id": "P1", "testGate": list(spelled), "tasks": [task]}]}


def _coverage(gate, spelled=(), listed=(), suites=(_SUITE,)):
    return M.suite_coverage(_plan(gate, spelled), [(c, c) for c in gate],
                            list(listed), list(suites))


def _coverage_cases(check):
    """`suite_coverage`: `(derived, unrun)` for the suites nothing listed runs."""
    spelled = ("%s tests/test_other.py" % (_SWEEP,),)
    known = M.suite_taking_runners(_plan((_SWEEP,), spelled))
    check("sc5 a runner is known to take suites from the plan's own spelling, "
          "for the kind it is spelled with: %r" % (known,),
          known == {("script", "tools/sweep-selftests.py"): {".py"}})
    given = _coverage((_SWEEP,), spelled)
    check("sc6 an unrun suite is handed to the declared step of a known "
          "runner: %r" % (given,),
          given == (["%s %s" % (_SWEEP, _SUITE)], []))
    named = _coverage((_SWEEP,), listed=("%s %s" % (_SWEEP, _SUITE),))
    whole = _coverage((_SWEEP,), spelled, listed=(_SWEEP,))
    check("sc7 a suite a listed command names, or runs as a whole run, gets "
          "neither a command nor a line: %r" % ((named, whole),),
          named == ([], []) and whole == ([], []))
    bare = _coverage(())
    check("sc8 with no gate command the line says so: %r" % (bare,),
          bare == ([], ["%s: no command to run it is given - the task declares "
                        "no gate command" % (_SUITE,)]))
    unknown = _coverage((_SWEEP,))
    check("sc9 a runner the plan never hands a suite is given none, with the "
          "reason: %r" % (unknown,),
          unknown == ([], ["%s: no command to run it is given - no declared "
                           "command names it, and none is a single command "
                           "known to take suite paths" % (_SUITE,)]))
    ui = "tests/ui.test.js"
    other_kind = _coverage((_SWEEP,), spelled, suites=(ui,))
    check("sc10 a runner handed only another kind of suite is not handed this "
          "one, and the line names the kinds: %r" % (other_kind,),
          other_kind == ([], [
              "%s: no command to run it is given - no declared command names "
              "it, and the plan hands tools/sweep-selftests.py only .py suite "
              "paths" % (ui,)]))
    fixture = _coverage((_SWEEP,), spelled, suites=("fixtures/rates.json",))
    check("sc11 an added file that is no suite is asked about nowhere: %r"
          % (fixture,), fixture == ([], []))


def _cases(check):
    _cut_cases(check)
    _coverage_cases(check)


def _selftest():
    return _harness.run(_cases)


if __name__ == "__main__":
    safe_stdio()
    if "--selftest" in sys.argv[1:]:
        raise SystemExit(_selftest())
    sys.stderr.write("usage: test__suite_command.py --selftest\n")
    raise SystemExit(2)
