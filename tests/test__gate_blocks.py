#!/usr/bin/env python3
"""
The cases for `_gate_blocks.py` - which blocks of a staged suite a task's
change can turn red, read from the suite's text and the changed module's.

Every case is texts in and data out: no repository, no temp directory.

Exit codes (as a command): 0 selftest pass - 1 selftest fail - 2 usage error.
"""
import sys
import tempfile

import _harness                                    # sets sys.path for scripts/ + hooks/
from _output import safe_stdio                     # noqa: E402
import _gate_blocks as M                           # noqa: E402
import _output_lints                               # noqa: E402  (PATH_PREAMBLE, the pinned text)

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
    check("gc5 a file new at HEAD names every top-level name in it but one "
          "only an import binds - that name is another module",
          M.changed_names(M.NEW, head)[0] == set(
              ["LIMIT", "alpha", "beta", "main", "Box", "size"]),
          repr(M.changed_names(M.NEW, head)))
    names, why = M.changed_names(M.NEW, guarded)
    check("gc7 a file new at HEAD with a statement binding no name (a main "
          "guard) is still placed by its names - nothing at HEAD runs it - "
          "while the same statement added to a file HEAD holds is not (gc4)",
          why is None and names == set(
              ["LIMIT", "alpha", "beta", "main", "Box", "size"]),
          repr((names, why)))
    otherwise = M.reading("import reg\n\nif __name__ == '__main__':\n    pass\n"
                          "else:\n    reg.HANDLERS['x'] = 0\n")
    check("gc9 a main guard with an `else` runs that branch on import, so a "
          "new file holding one cannot be placed, said",
          M.changed_names(M.NEW, otherwise)[0] is None
          and "main guard nor the pinned" in (
              M.changed_names(M.NEW, otherwise)[1] or ""),
          repr(M.changed_names(M.NEW, otherwise)))
    rebound = M.reading("import os\nos = None\n")
    check("gc8 a name an import binds and a statement rebinds is the file's "
          "own, so a new file names it",
          M.changed_names(M.NEW, rebound) == (set(["os"]), None),
          repr(M.changed_names(M.NEW, rebound)))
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
          and "1 of its 5 blocks" in got["lines"][0]
          and "a-block (names alpha)" in got["lines"][0], repr(got))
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
          and "b-block (the task's own case)" in got["lines"][0],
          repr(got))
    width = _edit(SUITE, "WIDTH = 2", "WIDTH = 3")
    got = M.select_blocks("tests/test_mod.py", SUITE, width, [])
    check("gs5 an edit to a suite's constant runs every block naming it",
          got["blocks"] == ["c-block"], repr(got))
    os_only = _edit(MODULE, "import os\n", "import os\nimport re\n")
    got = M.select_blocks("tests/test_mod.py", SUITE, edited,
                          [("pkg/mod.py", MODULE, os_only)])
    check("gs6 a changed name of the suite's own module that nothing relates - "
          "no block names it and no caller reaches it - runs the suite whole, "
          "said, even beside the suite's own changed blocks",
          got["blocks"] is None and "nothing relates it to a block"
          in (got["whole"] or "") and "re" in got["whole"], repr(got))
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
    check("gs9 a cut past the share runs the suite whole, said; at or under it "
          "the cut stands",
          got["blocks"] is None and "past the 20%" in (got["whole"] or "")
          and M.select_blocks("tests/test_mod.py", SUITE, SUITE,
                              [("pkg/mod.py", MODULE, many)],
                              share=0.5)["blocks"] == ["a-block", "e-block"],
          repr(got))


# The module with a helper no block names (`gamma`, called by `alpha`), one
# only the entry point calls (`delta`), and a name of an imported module
# (`lib.tool`) reached through `alpha`.
MOD2 = ("import os\nimport lib\n\nLIMIT = 3\n\n\n"
        "def gamma():\n    return 5\n\n\n"
        "def alpha():\n    return 1 + gamma() * 0 + lib.tool() * 0\n\n\n"
        "def beta():\n    return alpha() + LIMIT\n\n\n"
        "def delta():\n    return 0\n\n\n"
        "def main(argv):\n    return beta() + delta()\n\n\n"
        "class Box(object):\n    def size(self):\n        return 1\n")
LIB = "def tool():\n    return 0\n\n\ndef unused():\n    return 1\n"
SUPPORT = "def make():\n    return 2\n\n\ndef helper():\n    return 1\n"
# The suite with a test-support module: its driver calls `support.make` at
# import, and one block calls `support.helper`.
SUITE2 = _edit(_edit(SUITE, "import mod as core\n",
                     "import mod as core\nimport support\n"),
               "WIDTH = 2\n", "WIDTH = 2\nSETUP = support.make()\n").replace(
    "    check('e3 longer', True)\n",
    "    check('e3 longer', True)\n    check('e4 helper', support.helper() == 1)\n")


def _reach_cases(check):
    """`reverse_reach` through `select_blocks`: a changed name no block names
    selects the blocks naming the caller each path meets first; a walk to the
    driver or an entry point runs whole; a test-support or imported module is
    related by its names; one neither imports is said apart."""
    mod = ("pkg/mod.py", MOD2, _edit(MOD2, "return 5", "return 6"))
    got = M.select_blocks("tests/test_mod.py", SUITE2, SUITE2, [mod])
    check("gr1 a changed helper no block names runs the blocks naming its "
          "first caller - never those past it - each with that relation said",
          got["blocks"] == ["a-block"]
          and "a-block (reaches gamma via caller alpha)" in got["lines"][0],
          repr(got))
    entry = ("pkg/mod.py", MOD2, _edit(MOD2, "    return 0\n\n\ndef main",
                                       "    return 7\n\n\ndef main"))
    got = M.select_blocks("tests/test_mod.py", SUITE2, SUITE2, [entry])
    check("gr2 a walk reaching the module's entry point runs the suite whole, "
          "said",
          got["blocks"] is None and "reaches main, an entry point of pkg/mod.py"
          in (got["whole"] or ""), repr(got))
    unchanged = ("pkg/mod.py", MOD2, MOD2)
    helper = ("tests/support.py", SUPPORT, _edit(SUPPORT, "return 1", "return 3"))
    got = M.select_blocks("tests/test_mod.py", SUITE2, SUITE2,
                          [unchanged, helper], owners=["pkg/mod.py"])
    check("gr3 a changed test-support module runs the blocks naming what it "
          "changed",
          got["blocks"] == ["e-block"] and "e-block (names helper)"
          in got["lines"][0], repr(got))
    make = ("tests/support.py", SUPPORT, _edit(SUPPORT, "return 2", "return 4"))
    got = M.select_blocks("tests/test_mod.py", SUITE2, SUITE2,
                          [unchanged, make], owners=["pkg/mod.py"])
    check("gr4 a change the suite's driver reads - code no block runs - runs "
          "the suite whole, said",
          got["blocks"] is None and "the suite's driver reads"
          in (got["whole"] or "") and "make" in got["whole"], repr(got))
    tool = ("pkg/lib.py", LIB, _edit(LIB, "    return 0\n", "    return 9\n"))
    got = M.select_blocks("tests/test_mod.py", SUITE2, SUITE2,
                          [unchanged, tool], owners=["pkg/mod.py"])
    check("gr5 a changed name of a module the suite's own module imports is "
          "walked into it, to the blocks naming the caller there",
          got["blocks"] == ["a-block"]
          and "a-block (reaches tool via caller alpha)" in got["lines"][0],
          repr(got))
    unused = ("pkg/lib.py", LIB, _edit(LIB, "    return 1\n", "    return 8\n"))
    other = ("pkg/other.py", "X = 1\n", "X = 2\n")
    got = M.select_blocks("tests/test_mod.py", SUITE2, SUITE2,
                          [mod, unused, other], owners=["pkg/mod.py"])
    check("gr6 an imported module's name nothing reaches selects no block and "
          "is said, and a module neither the suite nor its own module imports "
          "is said apart - neither adds an unrelated block",
          got["blocks"] == ["a-block"] and len(got["lines"]) == 3
          and "pkg/lib.py changed unused" in got["lines"][1]
          and "pkg/other.py is imported by neither" in got["lines"][2],
          repr(got))
    got = M.select_blocks("tests/test_mod.py", SUITE2, SUITE2,
                          [unchanged, unused], owners=["pkg/mod.py"])
    check("gr7 when nothing the change touched is read by any block the suite "
          "runs whole - no block stands for a change it does not read",
          got["blocks"] is None and "no block reads what the task changed"
          in (got["whole"] or ""), repr(got))
    both = ("pkg/mod.py", MOD2, _edit(_edit(MOD2, "return 5", "return 6"),
                                      "LIMIT = 3", "LIMIT = 4"))
    edited = _edit(SUITE2, "check('c1 size', core.Box().size() == WIDTH - 1)",
                   "check('c1 size', core.Box().size() == WIDTH - 1 + 0)")
    got = M.select_blocks("tests/test_mod.py", SUITE2, edited, [both])
    check("gr8 the cut line names each selected block's relation: the task's "
          "own case, a name it names, a name it reaches through a caller",
          got["blocks"] == ["a-block", "c-block", "e-block"]
          and all(w in got["lines"][0] for w in (
              "c-block (the task's own case)", "e-block (names LIMIT)",
              "a-block (reaches gamma via caller alpha)")), repr(got))


# A module new at HEAD, shaped like a script beside `_output.py`: imports, the
# pinned path preamble, and the one function its importer calls.
PREAMBLE = _output_lints.PATH_PREAMBLE
FRESH = ("import os\nimport sys\n\n" + PREAMBLE + "\n\n"
         "def cite():\n    return 1\n")
# The same module with a bootstrap of its own instead of the pinned one, and
# with a registration into another module's table - each a statement binding
# no name that acts outside the file.
OWN_BOOT = ("import os\nimport sys\n\n"
            "_here = os.path.dirname(os.path.abspath(__file__))\n"
            "if _here not in sys.path:\n    sys.path.insert(0, _here)\n\n\n"
            "def cite():\n    return 1\n")
REGISTERS = FRESH + "\n\nimport reg  # noqa: E402\n\nreg.HANDLERS['x'] = 0\n"
# The suite's own module before and after the change moving `alpha` onto the
# new module; it holds an `_anchor_dir` of its own that its main guard reads.
MOD3 = ("import os\n\n_anchor_dir = 1\nLIMIT = 3\n\n\n"
        "def alpha():\n    return 1\n\n\n"
        "def beta():\n    return alpha() + LIMIT\n\n\n"
        "def main(argv):\n    return beta()\n\n\n"
        "class Box(object):\n    def size(self):\n        return 1\n\n\n"
        "if __name__ == '__main__':\n    main([_anchor_dir])\n")
MOD3_MOVED = _edit(_edit(MOD3, "import os\n", "import os\nfrom fresh import cite\n"),
                   "def alpha():\n    return 1\n",
                   "def alpha():\n    return cite()\n")


def _new_file_cases(check):
    """A module new at HEAD is related by its names and by a block naming its
    file; its bootstrap and its imports never run the suite whole, while an
    existing module's changed bootstrap still does."""
    moved = ("pkg/mod.py", MOD3, MOD3_MOVED)
    fresh = ("pkg/fresh.py", None, FRESH)
    got = M.select_blocks("tests/test_mod.py", SUITE, SUITE, [moved, fresh],
                          owners=["pkg/mod.py"], preamble=PREAMBLE)
    check("gn1 a new module the suite's own module imports is cut, not run "
          "whole: its pinned preamble, its imports (`sys` the suite's driver "
          "reads) and a word its importer also binds (`_anchor_dir`, read by "
          "that module's main guard) relate no block, and the blocks are "
          "those reaching its names and its importer's changed names",
          got["whole"] is None and got["blocks"] == ["a-block"]
          and "a-block (names alpha" in got["lines"][0]
          and any("pkg/fresh.py changed _anchor_dir" in ln
                  for ln in got["lines"]),
          repr(got))
    for label, text in (("a bootstrap of its own", OWN_BOOT),
                        ("a registration into another module's table",
                         REGISTERS)):
        loud = M.select_blocks("tests/test_mod.py", SUITE, SUITE,
                               [moved, ("pkg/fresh.py", None, text)],
                               owners=["pkg/mod.py"], preamble=PREAMBLE)
        check("gn5 a new module with %s - a statement binding no name that "
              "acts outside the file, on code that never names it - runs the "
              "suite whole, said, where the preamble-only module is cut (gn1)"
              % (label,),
              loud["blocks"] is None and "pkg/fresh.py: a top-level statement "
              "of the new file binds no name" in (loud["whole"] or ""),
              repr(loud))
    bare = M.select_blocks("tests/test_mod.py", SUITE, SUITE, [moved, fresh],
                           owners=["pkg/mod.py"], preamble="")
    check("gn6 where no pinned preamble can be read (an installed plugin "
          "carries no lints) the preamble is a statement like any other and "
          "the new module runs the suite whole; read from the lints it is "
          "the text `_output_lints` pins",
          bare["blocks"] is None and "neither its main guard nor the pinned "
          "path preamble" in (bare["whole"] or "")
          and M.pinned_preamble() == PREAMBLE
          and M.pinned_preamble(lints_dir=tempfile.gettempdir()) == "",
          repr(bare))
    twin = ("pkg/fresh.py", FRESH, _edit(FRESH, "insert(0, _anchor_dir)",
                                         "insert(1, _anchor_dir)"))
    got = M.select_blocks("tests/test_mod.py", SUITE, SUITE, [moved, twin],
                          owners=["pkg/mod.py"], preamble=PREAMBLE)
    check("gn2 the same module held at HEAD with its bootstrap changed runs "
          "the suite whole, said",
          got["blocks"] is None and "pkg/fresh.py: a top-level statement that "
          "binds no name changed" in (got["whole"] or ""), repr(got))
    runs = SUITE.replace("SCRIPT = 'mod.py'", "SCRIPT = 'fresh.py'")
    alone = ("pkg/fresh.py", None, FRESH + "\n\nif __name__ == '__main__':\n"
                                          "    cite()\n")
    got = M.select_blocks("tests/test_mod.py", runs, runs,
                          [("pkg/mod.py", MODULE, MODULE), alone],
                          owners=["pkg/mod.py"], preamble=PREAMBLE)
    check("gn3 a block naming a new file - running it as a program - is "
          "selected for it, and only that block",
          got["blocks"] == ["d-block"]
          and "d-block (names <the new file fresh.py>)" in got["lines"][0],
          repr(got))
    held = MOD2.replace("import lib\n", "from lib import tool\n").replace(
        "lib.tool()", "tool()")
    tool = ("pkg/lib.py", LIB, _edit(LIB, "    return 0\n", "    return 9\n"))
    got = M.select_blocks("tests/test_mod.py", SUITE2, SUITE2,
                          [("pkg/mod.py", held, held), tool],
                          owners=["pkg/mod.py"])
    check("gn4 a module reaching an imported name as the bare name its "
          "`from x import name` binds is still walked into, to the blocks "
          "naming the caller there",
          got["blocks"] == ["a-block"]
          and "a-block (reaches tool via caller alpha)" in got["lines"][0],
          repr(got))


# The suite's own module reading `cite` from a module the change deletes, and
# from the module that replaces it; the deleted one registers into another
# module's table at import, or holds a name no block names.
MOD3_OLD = MOD3_MOVED.replace("from fresh import cite", "from oldlib import cite")
OLDLIB_REG = ("import reg\n\nreg.HANDLERS['x'] = 4\n\n\n"
              "def cite():\n    return 1\n")
OLDLIB_DEF = "def cite():\n    return 1\n\n\ndef spare():\n    return 2\n"


def _deleted_file_cases(check):
    """A module the change deletes is never set aside, and what it held that
    nothing relates runs the suite whole."""
    moved = ("pkg/mod.py", MOD3_OLD, MOD3_MOVED)
    fresh = ("pkg/fresh.py", None, FRESH)
    for label, gone in (("deleted", None), ("emptied", "")):
        got = M.select_blocks("tests/test_mod.py", SUITE, SUITE,
                              [moved, fresh, ("pkg/oldlib.py", OLDLIB_REG, gone)],
                              owners=["pkg/mod.py"], preamble=PREAMBLE)
        check("gd1 a %s module whose import-time registration went with it - "
              "its importer now reads a new module - runs the suite whole, "
              "said, never set aside as imported by neither" % (label,),
              got["blocks"] is None and "pkg/oldlib.py: a top-level statement "
              "that binds no name changed" in (got["whole"] or "")
              and not any("imported by neither" in ln for ln in got["lines"]),
              repr(got))
    got = M.select_blocks("tests/test_mod.py", SUITE, SUITE,
                          [moved, fresh, ("pkg/oldlib.py", OLDLIB_DEF, None)],
                          owners=["pkg/mod.py"], preamble=PREAMBLE)
    check("gd2 a deleted module holding names no block names runs the suite "
          "whole, said - what read them did so at HEAD, which the reading "
          "does not walk",
          got["blocks"] is None and "pkg/oldlib.py is deleted by the change "
          "and held cite, spare" in (got["whole"] or ""), repr(got))
    got = M.select_blocks("tests/test_mod.py", SUITE, SUITE, [moved, fresh],
                          owners=["pkg/mod.py"], preamble=PREAMBLE)
    check("gd3 the same change with the old module left in place is cut "
          "(the twin of gd1 and gd2)",
          got["blocks"] == ["a-block"], repr(got))


def _import_cases(check):
    """`imports_module` reads a dotted, a relative and a literal-named dynamic
    import of a module as importing it, and nothing that only shares a word
    with it; the cut relates a test-support module a suite imports that way."""
    path = "tests/pkg/support.py"
    reaching = ["import pkg.support\n", "from pkg.support import helper\n",
                "from . import support\n",
                "import importlib\nM = importlib.import_module('pkg.support')\n"]
    got = [M.imports_module(M.reading(text), path) for text in reaching]
    check("gi1 a dotted `import`, a dotted `from`, a relative `from . import` "
          "and `importlib.import_module` with a literal each import the module "
          "at %s: %r" % (path, got), got == [True] * len(reaching))
    apart = ["import pkg.supporting\n", "from pkg import other\n",
             "from .support_x import y\n", "import supportive\n",
             "import importlib\nM = importlib.import_module(name)\n",
             "import importlib\nM = importlib.import_module('other.pkg')\n"]
    got = [M.imports_module(M.reading(text), path) for text in apart]
    check("gi2 THE PAIR: a module sharing only a prefix or a package with it, "
          "and a name computed at runtime, import nothing of it: %r" % (got,),
          got == [False] * len(apart))
    dotted = SUITE2.replace("import support\n", "import pkg.support as support\n")
    helper = ("tests/pkg/support.py", SUPPORT,
              _edit(SUPPORT, "return 1", "return 3"))
    got = M.select_blocks("tests/test_mod.py", dotted, dotted,
                          [("pkg/mod.py", MOD2, MOD2), helper],
                          owners=["pkg/mod.py"])
    check("gi3 a test-support module the suite imports by a dotted name is "
          "related by its names, not set apart as imported by neither: %r"
          % (got,),
          got["blocks"] == ["e-block"] and "e-block (names helper)"
          in got["lines"][0], repr(got))


def _cases(check):
    _import_cases(check)
    _changed_cases(check)
    _select_cases(check)
    _reach_cases(check)
    _new_file_cases(check)
    _deleted_file_cases(check)


def _selftest():
    return _harness.run(_cases)


if __name__ == "__main__":
    safe_stdio()
    if "--selftest" in sys.argv[1:]:
        raise SystemExit(_selftest())
    sys.stderr.write("usage: test__gate_blocks.py --selftest\n")
    raise SystemExit(2)
