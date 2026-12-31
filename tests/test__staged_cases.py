#!/usr/bin/env python3
"""
The cases for `_staged_cases.py` - which block of a staged suite holds each
case, read from the suite's text.

Every case is a suite's text in and data out: no repository, no temp
directory.

Exit codes (as a command): 0 selftest pass - 1 selftest fail - 2 usage error.
"""
import sys

import _harness                                    # sets sys.path for scripts/ + hooks/
from _output import safe_stdio                     # noqa: E402
import _staged_cases as M                          # noqa: E402


def _reach_cases(check):
    """`stage_reach` and `unplaced_check_calls`: which blocks run each case of a
    staged suite, read through the functions a block calls or hands on."""
    text = ("STAGES = [('a-block', 'f'), ('b-block', 'g')]\n\n\n"
            "def f(check):\n    check('a1 x', True)\n    shared(check)\n\n\n"
            "def g(check, lone=None):\n    shared(check)\n    lone(check)\n"
            "    stage(check, 'x', handed)\n    kept = [listed]\n\n\n"
            "def shared(check):\n    check('s1 y', True)\n\n\n"
            "def handed(check):\n    check('h1 z', True)\n\n\n"
            "def lone(check):\n    check('l1 w', True)\n\n\n"
            "def listed(check):\n    check('t1 v', True)\n")
    rows = M.stage_rows(text)
    reach = M.stage_reach(text, rows)
    check("rc1 a helper two blocks call is held by both, in table order; one "
          "handed to a call is reached; one a block binds as its own parameter, "
          "or only lists, is not: %r" % (reach,),
          reach.get("shared") == ["a-block", "b-block"]
          and reach.get("handed") == ["b-block"]
          and "lone" not in reach and "listed" not in reach)
    unplaced = M.unplaced_check_calls(text, rows)
    fixed = text.replace("    lone(check)\n",
                         "    lone(check)\n    listed(check)\n").replace(
        "def g(check, lone=None):", "def g(check):")
    check("rc2 the cases no block reaches are exactly those two helpers', and "
          "the twin - every helper called - has none: %r %r"
          % (unplaced, M.unplaced_check_calls(fixed, rows)),
          [fn for fn, _lit in unplaced] == ["listed", "lone"]
          and M.unplaced_check_calls(fixed, rows) == [])


def _table_cases(check):
    check("st1 a table of two-literal rows reads as its rows; one holding a row "
          "that is not two literals, or none at all, is no table",
          M.stage_rows("STAGES = [('a', 'f'), ('b', 'g')]\n") == [("a", "f"), ("b", "g")]
          and M.stage_rows("STAGES = [('a', 'f'), ('b', g)]\n") is None
          and M.stage_rows("X = 1\n") is None
          and M.stage_rows("def (:\n") is None)
    head = "def f(check):\n    check('a1 x', True)\n"
    now = head + "    check('a2 y', True)\n    check('a1 x', False)\n"
    check("st2 a case is new when its function holds more calls with that "
          "literal than HEAD's copy did; a file with no HEAD copy has every "
          "call new: %r" % (M.new_check_calls(head, now),),
          M.new_check_calls(head, now) == [("f", "a1 x"), ("f", "a2 y")]
          and M.new_check_calls(head, head) == []
          and M.new_check_calls(None, head) == [("f", "a1 x")])
    check("st3 a case's id is its label's first word, and a label built at run "
          "time is said to be one",
          M.case_id("a1 the case") == "a1"
          and M.case_id(None) == M.BUILT_AT_RUN)


def _cases(check):
    _reach_cases(check)
    _table_cases(check)


def _selftest():
    return _harness.run(_cases)


if __name__ == "__main__":
    safe_stdio()
    if "--selftest" in sys.argv[1:]:
        raise SystemExit(_selftest())
    sys.stderr.write("usage: test__staged_cases.py --selftest\n")
    raise SystemExit(2)
