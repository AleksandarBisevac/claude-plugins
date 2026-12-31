#!/usr/bin/env python3
"""
The cases for `_gate_blocks.py` - which blocks of a staged suite a task's
change can turn red, read from the suite's text and the changed module's.

Every case is texts in and data out: no repository, no temp directory.

Exit codes (as a command): 0 selftest pass - 1 selftest fail - 2 usage error.
"""
import sys

import _harness                                    # sets sys.path for scripts/ + hooks/
from _output import safe_stdio                     # noqa: E402
import _gate_blocks as M                           # noqa: E402

MODULE = ("import os\n\nLIMIT = 3\n\n\n"
          "def alpha():\n    return 1\n\n\n"
          "def beta():\n    return alpha() + LIMIT\n\n\n"
          "def main(argv):\n    return beta()\n\n\n"
          "class Box(object):\n    def size(self):\n        return 1\n")

SUITE = ("import subprocess\nimport sys\n\nimport mod as core\n\n"
         "SCRIPT = 'mod.py'\nWIDTH = 2\n\n\n"
         "def _a_cases(check):\n    check('a1 alpha', core.alpha() == 1)\n\n\n"
         "def _b_cases(check):\n    check('b1 beta', core.beta() == 4)\n"
         "    shared(check)\n\n\n"
         "def _c_cases(check):\n    check('c1 size', core.Box().size() == WIDTH - 1)\n\n\n"
         "def _d_cases(check):\n    out = subprocess.run([sys.executable, SCRIPT])\n"
         "    check('d1 program', out.returncode == 0)\n\n\n"
         "def _e_cases(check):\n    check('e1 limit', core.LIMIT == 3)\n"
         "    check('e2 long', True)\n    check('e3 longer', True)\n\n\n"
         "def shared(check):\n    check('s1 shared', True)\n\n\n"
         "STAGES = (('a-block', '_a_cases'), ('b-block', '_b_cases'),\n"
         "          ('c-block', '_c_cases'), ('d-block', '_d_cases'),\n"
         "          ('e-block', '_e_cases'))\n\n"
         "if __name__ == '__main__':\n    raise SystemExit(0)\n")


def _edit(text, old, new):
    assert text.count(old) == 1, old
    return text.replace(old, new)


def _changed_cases(check):
    """`changed_names`: the top-level names whose binding statements differ."""
    head, now = M.reading(MODULE), M.reading(_edit(MODULE, "return 1\n\n\ndef beta",
                                                   "return 11\n\n\ndef beta"))
    check("gc1 an edit to one function names that function alone - its callers "
          "are not changed by it",
          M.changed_names(head, now) == (set(["alpha"]), None),
          repr(M.changed_names(head, now)))
    moved = M.reading(_edit(MODULE, "LIMIT = 3\n\n\n", "") + "\n\nLIMIT = 3\n")
    check("gc2 code that only moved names nothing",
          M.changed_names(head, moved) == (set(), None),
          repr(M.changed_names(head, moved)))
    method = M.reading(_edit(MODULE, "        return 1\n", "        return 2\n"))
    check("gc3 an edited method names its class and the method",
          M.changed_names(head, method) == (set(["Box", "size"]), None),
          repr(M.changed_names(head, method)))
    guarded = M.reading(MODULE + "\nif __name__ == '__main__':\n    main([])\n")
    names, why = M.changed_names(head, guarded)
    check("gc4 a changed statement that binds no name cannot be placed, said",
          names is None and "binds no name" in (why or ""), repr((names, why)))
    check("gc5 a file new at HEAD names every top-level name in it",
          M.changed_names(M.NEW, head)[0] == set(
              ["os", "LIMIT", "alpha", "beta", "main", "Box", "size"]),
          repr(M.changed_names(M.NEW, head)))
    check("gc6 a copy that does not parse is said, never read as unchanged",
          M.changed_names(M.reading("def ("), head) == (
              None, "HEAD's copy does not parse")
          and M.changed_names(head, M.reading("def (")) == (
              None, "the working copy does not parse"))


def _select_cases(check):
    """`select_blocks`: the cut, its two halves, and every fallback said."""
    alpha = _edit(MODULE, "return 1\n\n\ndef beta", "return 11\n\n\ndef beta")
    got = M.select_blocks("tests/test_mod.py", SUITE, SUITE,
                          [("pkg/mod.py", MODULE, alpha)])
    check("gs1 a module change runs the blocks naming the changed name, not "
          "the blocks naming only its callers",
          got["blocks"] == ["a-block"] and got["whole"] is None
          and "1 of its 5 blocks" in got["lines"][0], repr(got))
    limit = _edit(MODULE, "LIMIT = 3", "LIMIT = 4")
    got = M.select_blocks("tests/test_mod.py", SUITE, SUITE,
                          [("pkg/mod.py", MODULE, limit)])
    check("gs2 a changed constant runs the blocks naming it as an attribute",
          got["blocks"] == ["e-block"], repr(got))
    main = _edit(MODULE, "    return beta()\n", "    return beta() + 1\n")
    got = M.select_blocks("tests/test_mod.py", SUITE, SUITE,
                          [("pkg/mod.py", MODULE, main)])
    check("gs3 a change to the entry point also runs every block naming the "
          "module's file, through a constant of the suite",
          got["blocks"] == ["d-block"], repr(got))
    edited = _edit(SUITE, "check('s1 shared', True)",
                   "check('s1 shared', 1 == 1)")
    got = M.select_blocks("tests/test_mod.py", SUITE, edited, [])
    check("gs4 an edit to a suite's helper runs every block reaching it, the "
          "reach `_staged_cases.stage_reach` gives",
          got["blocks"] == ["b-block"]
          and "1 whose cases the task added or edited" in got["lines"][0],
          repr(got))
    width = _edit(SUITE, "WIDTH = 2", "WIDTH = 3")
    got = M.select_blocks("tests/test_mod.py", SUITE, width, [])
    check("gs5 an edit to a suite's constant runs every block naming it",
          got["blocks"] == ["c-block"], repr(got))
    os_only = _edit(MODULE, "import os\n", "import os\nimport re\n")
    got = M.select_blocks("tests/test_mod.py", SUITE, edited,
                          [("pkg/mod.py", MODULE, os_only)])
    check("gs6 a module change no block names leaves the suite's own changed "
          "blocks to run alone, said - never an empty cut",
          got["blocks"] == ["b-block"]
          and "so the suite's own changed blocks run alone" in got["lines"][0],
          repr(got))
    got = M.select_blocks("tests/test_mod.py", SUITE, SUITE,
                          [("pkg/mod.py", MODULE, os_only)])
    check("gs7 with nothing named on either side the smallest block reading "
          "the module runs alone, said - by its source lines when no figure is "
          "handed in, by the figure when one is",
          got["blocks"] == ["a-block"]
          and "by its functions' source lines" in got["lines"][0]
          and M.select_blocks("tests/test_mod.py", SUITE, SUITE,
                              [("pkg/mod.py", MODULE, os_only)],
                              costs={"a-block": 9, "b-block": 1, "e-block": 5}
                              )["blocks"] == ["b-block"], repr(got))
    for label, got, words in (
            ("a suite new at HEAD", M.select_blocks(
                "tests/test_mod.py", None, SUITE, []), "new at HEAD"),
            ("a suite with no table", M.select_blocks(
                "tests/test_mod.py", "x = 1\n", "x = 2\n", []),
             "STAGES table cannot be read"),
            ("a change no name places", M.select_blocks(
                "tests/test_mod.py", SUITE, SUITE + "print(1)\n", []),
             "binds no name")):
        check("gs8 %s runs the suite whole, said" % (label,),
              got["blocks"] is None and words in (got["whole"] or "")
              and got["lines"] == ["blocks: tests/test_mod.py runs whole - %s"
                                   % (got["whole"],)], repr(got))
    many = _edit(_edit(MODULE, "return 1\n\n\ndef beta", "return 11\n\n\ndef beta"),
                 "LIMIT = 3", "LIMIT = 4")
    got = M.select_blocks("tests/test_mod.py", SUITE, SUITE,
                          [("pkg/mod.py", MODULE, many)], share=0.2)
    check("gs9 a cut past the share is still a cut, and one line says it is "
          "most of the suite",
          got["blocks"] == ["a-block", "e-block"] and len(got["lines"]) == 2
          and "past the 20%" in got["lines"][1]
          and len(M.select_blocks("tests/test_mod.py", SUITE, SUITE,
                                  [("pkg/mod.py", MODULE, many)],
                                  share=0.5)["lines"]) == 1, repr(got))


def _cases(check):
    _changed_cases(check)
    _select_cases(check)


def _selftest():
    return _harness.run(_cases)


if __name__ == "__main__":
    safe_stdio()
    if "--selftest" in sys.argv[1:]:
        raise SystemExit(_selftest())
    sys.stderr.write("usage: test__gate_blocks.py --selftest\n")
    raise SystemExit(2)
