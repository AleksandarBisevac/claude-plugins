#!/usr/bin/env python3
"""
The cases for `_affected_tests.py` -- which suites a task's change can break.

Every case outside `_dogfood_cases` and `_gather_cases` builds its `facts` BY
HAND: the selection is pure, so a related listing's answer, the Python sources
and the tree's suite files are dicts and strings here, never a subprocess or a
checkout. The cases in `_dogfood_cases` make claims about this repository's own
listings, sources and plan, so they read them; the cases in `_gather_cases` are
about the gathering that measures those facts, so they run listing commands in
a scratch tree. `af`-prefixed cases.

The four headline cases are the four ways the selection has to be right: a
recorded listing naming the test a move broke (the testbed's own regression),
an import graph that reaches exactly the tests it should and no other, a
listing that could not answer widening to the phase gate rather than reading
as "nothing affected", and e2e specs selected wholesale when nothing recorded
can say which of them a source change reaches.
"""

import ast
import os
import re
import shlex
import sys
import time

import _harness                                  # sets sys.path for scripts/ + hooks/
import _output                                     # noqa: E402
from _output import safe_stdio                     # noqa: E402
import _affected_tests as M                        # noqa: E402
import _evidence_io                                # noqa: E402  (MAX_PATHS: the bound a fixture list is built past)


LISTING = "pnpm vitest related --run --passWithNoTests --listTests {paths}"


def _meta(listing=None, coupling=None, answer="vitest/3.2.4"):
    derived = {"runner": "test",
               "verifiedOn": {"command": "pnpm vitest --version",
                              "answer": answer}}
    if listing is not None:
        derived["listing"] = listing
    meta = {"buildCommands": {"test": "pnpm vitest run"},
            "phaseGate": {"derived": derived}}
    if coupling is not None:
        meta["coupling"] = coupling
    return meta


def _suites(result):
    return [(s["path"], s["arm"]) for s in result["suites"]]


def _cases(check):
    # --- which paths a change touched ----------------------------------------
    moved = M.changed_paths("R100\0app/page.tsx\0app/[locale]/page.tsx\0"
                            "D\0lib/old.ts\0M\0lib/kept.ts\0")
    check("af1 a rename counts as BOTH its old and its new path, and a deletion "
          "as its old one - the old path is what another task's test still "
          "imports: %r" % (moved,),
          moved == ["app/page.tsx", "app/[locale]/page.tsx", "lib/old.ts",
                    "lib/kept.ts"])

    # --- the testbed's regression: a move, and the listing that sees it -------
    changed = M.changed_paths("R100\0app/page.tsx\0app/[locale]/page.tsx\0")
    command = LISTING.replace("{paths}", "app/page.tsx 'app/[locale]/page.tsx'")
    facts = {"versionAnswer": "vitest/3.2.4",
             "related": {"command": command, "exit": 0,
                         "paths": ["tests/unit/smoke.test.ts"]}}
    res = M.select(changed, _meta(listing={"related": LISTING}), facts)
    picked = [s for s in res["suites"] if s["path"] == "tests/unit/smoke.test.ts"]
    check("af2 a rename of app/page.tsx selects the smoke test importing "
          "@/app/page through the recorded related listing, and its basis names "
          "the listing command it came from: %r" % (res,),
          res["widen"] is None and len(picked) == 1
          and picked[0]["arm"] == "related" and command in picked[0]["basis"])

    # --- the Python import graph ----------------------------------------------
    sources = {
        "pkg/core.py": "import os\n",
        "pkg/mid.py": "from pkg import core\n",
        "pkg/other.py": "import json\n",
        "tests/test_direct.py": "import pkg.core\n",
        "tests/test_transitive.py": "from pkg.mid import thing\n",
        # a `.py` name handed to a call that loads nothing is not an import
        "tests/test_unrelated.py": ("import pkg.other\n"
                                    "WHERE = os.path.join('pkg', 'core.py')\n"),
        "tests/test_relative.py": "from .helpers import x\n",
        "tests/helpers.py": "from pkg.mid import y\n",
        "tests/test_loaded.py": "M = load_script('runner-tool.py')\n",
        "scripts/runner-tool.py": "import core\n",
    }
    res = M.select(["pkg/core.py"], {}, {"pySources": sources})
    got = sorted(p for p, arm in _suites(res) if arm == "python")
    check("af3 a Python module change selects EVERY test whose import closure "
          "reaches it - directly, through another module, through a relative "
          "import, and through a script loaded by its file name - and NO other: "
          "%r" % (res,),
          res["widen"] is None
          and got == ["tests/test_direct.py", "tests/test_loaded.py",
                      "tests/test_relative.py", "tests/test_transitive.py"])
    check("af4 ...and each python suite's basis names the changed path its "
          "imports reach: %r" % (res["suites"],),
          all("pkg/core.py" in s["basis"] for s in res["suites"]))

    gone = M.select(["pkg/core.py"], {},
                    {"pySources": dict((k, v) for k, v in sources.items()
                                       if k != "pkg/core.py")})
    check("af5 a DELETED module is still a node: the tests that import it are "
          "selected though its source no longer exists: %r" % (_suites(gone),),
          ("tests/test_direct.py", "python") in _suites(gone))

    broken = M.select(["pkg/other.py"], {},
                      {"pySources": {"pkg/other.py": "x = 1\n",
                                     "tests/test_bad.py": "def (:\n"}})
    check("af6 a test file that does not parse has imports nobody can read, so it "
          "is SELECTED with that basis rather than left out: %r" % (broken,),
          [(s["path"], s["arm"]) for s in broken["suites"]]
          == [("tests/test_bad.py", "python")]
          and "does not parse" in broken["suites"][0]["basis"])

    unread = M.select(["pkg/core.py"], {}, {})
    check("af7 a .py change whose sources were never read WIDENS - no graph is "
          "not an empty graph: %r" % (unread,),
          unread["widen"] is not None and unread["suites"] == [])

    # --- a listing that cannot answer ------------------------------------------
    failed = M.select(changed, _meta(listing={"related": LISTING}),
                      {"versionAnswer": "vitest/3.2.4",
                       "related": {"command": command, "exit": 2, "paths": []}})
    check("af8 a related listing that exits non-zero yields the PHASE GATE with "
          "the skip reason printed, never an empty selection read as 'nothing "
          "affected': %r" % (failed,),
          failed["suites"] == [] and failed["widen"] is not None
          and "exited 2" in failed["widen"]
          and "phase gate" in failed["widen"]
          and any(failed["widen"] in ln for ln in failed["lines"]))

    stale = M.select(changed, _meta(listing={"related": LISTING}),
                     {"versionAnswer": "vitest/4.0.0",
                      "related": {"command": command, "exit": 0,
                                  "paths": ["tests/unit/smoke.test.ts"]}})
    check("af9 a listing verified on another version is not trusted - it widens "
          "with both answers named: %r" % (stale["widen"],),
          stale["suites"] == [] and "vitest/3.2.4" in (stale["widen"] or "")
          and "vitest/4.0.0" in (stale["widen"] or ""))

    noversion = M.select(changed, _meta(listing={"related": LISTING}),
                         {"versionCheckFailed": True,
                          "related": {"command": command, "exit": 0,
                                      "paths": ["tests/unit/smoke.test.ts"]}})
    check("af10 a version command that failed is its own reason, never read as "
          "this machine answering None: %r" % (noversion["widen"],),
          noversion["suites"] == []
          and "version command failed" in (noversion["widen"] or ""))

    e2e_failed = M.select(["lib/a.ts"], _meta(listing={
        "e2eChanged": "pnpm playwright test --list --only-changed {paths}"}),
        {"versionAnswer": "vitest/3.2.4",
         "e2eChanged": {"command": "x", "exit": 1, "paths": []}})
    check("af11 the e2e runner's changed listing widens the same way when it "
          "exits non-zero: %r" % (e2e_failed["widen"],),
          e2e_failed["suites"] == [] and "exited 1" in (e2e_failed["widen"] or ""))

    # --- e2e specs nothing can see -------------------------------------------
    tree = ["e2e/i18n.spec.ts", "e2e/nav.spec.ts", "tests/unit/smoke.test.ts",
            "app/[locale]/page.tsx"]
    wide = M.select(["components/Team.tsx"], {}, {"suites": tree})
    got = sorted(p for p, arm in _suites(wide) if arm == "e2e-widening")
    check("af12 a task changing app source in a project with e2e specs and no "
          "listing that sees them selects EVERY e2e spec, each with the "
          "widening basis: %r" % (wide,),
          wide["widen"] is None
          and got == ["e2e/i18n.spec.ts", "e2e/nav.spec.ts"]
          and all("components/Team.tsx" in s["basis"]
                  and "no recorded listing" in s["basis"]
                  for s in wide["suites"]))

    seen = M.select(["components/Team.tsx"], _meta(listing={
        "e2eChanged": "pnpm playwright test --list --only-changed {paths}"}),
        {"versionAnswer": "vitest/3.2.4", "suites": tree,
         "e2eChanged": {"command": "x", "exit": 0,
                        "paths": ["e2e/nav.spec.ts"]}})
    check("af13 ...and with a recorded e2e listing that answered, only the specs "
          "it named run, under that arm: %r" % (_suites(seen),),
          _suites(seen) == [("e2e/nav.spec.ts", "e2e-changed")])

    docs = M.select(["README.md"], {}, {"suites": tree})
    check("af14 a change to documentation alone selects no e2e spec - prose is "
          "not app source: %r" % (docs,),
          docs["suites"] == [] and docs["widen"] is None)

    # --- what the task already runs --------------------------------------------
    # The two selections differ only in meta.coupling, whose entry names a test
    # nothing else selects: a reader of the key would add it, so equality and the
    # absence of that test are what separate "ignored" from "read".
    coupling = [{"test": "tests/unit/cart.test.ts", "sources": ["lib/store.ts"]}]
    plain = M.select(["lib/store.ts"], _meta(), {})
    coupled = M.select(["lib/store.ts"], _meta(coupling=coupling), {})
    check("af15 a manifest carrying meta.coupling selects exactly what the same "
          "manifest without it selects; no arm named coupling appears in the "
          "selection's basis",
          coupled == plain and plain["suites"] == []
          and "tests/unit/cart.test.ts" not in repr(coupled)
          and "coupling" not in repr(coupled).replace("meta.coupling", "")
          and "coupling" not in M.ARMS)

    own = M.select(["pkg/core.py"], {}, {"pySources": sources},
                   exclude=["tests/test_direct.py"])
    check("af16 a suite the task's own gate already names is not added twice: %r"
          % (_suites(own),),
          "tests/test_direct.py" not in [p for p, _a in _suites(own)]
          and "tests/test_transitive.py" in [p for p, _a in _suites(own)])

    check("af17 a task whose gate already carries every phase-gate entry is "
          "already wide, and one missing an entry is not",
          M.already_wide(["lint", "test", "e2e"], ["test", "e2e"])
          and not M.already_wide(["lint", "sh tests/a.sh"], ["test", "e2e"])
          and not M.already_wide(["lint"], []))

    nothing = M.select([], _meta(listing={"related": LISTING}), {})
    check("af18 no changed path selects nothing and widens nothing, and says so: "
          "%r" % (nothing,),
          nothing["suites"] == [] and nothing["widen"] is None
          and nothing["lines"])

    # --- turning suites into commands ------------------------------------------
    phase = {"id": "P1", "tasks": [
        {"id": "P1.1", "tests": {"gate": ["lint", "sh tests/own_test.sh"]}}]}
    picked = [{"path": "tests/smoke_test.sh", "arm": "related", "basis": "b"},
              {"path": "tests/x_test.sh", "arm": "python", "basis": "c"}]
    steps, why = M.entries_for(picked, phase, {"buildCommands": {"lint": "true"}},
                               ".")
    check("af19 each arm becomes its own step in the sibling's spelling, named "
          "for the arm and the suites it carries, and the shared key is not "
          "copied through: %r" % (steps,),
          why is None and steps == [
              ("affected/related: tests/smoke_test.sh", "sh tests/smoke_test.sh"),
              ("affected/python: tests/x_test.sh", "sh tests/x_test.sh")])

    spelled, why = M.entries_for(picked[:1], {"id": "P1", "tasks": []},
                                 {"phaseGate": {"derived": {
                                     "spelling": "pytest -q {paths}"}}}, ".")
    check("af20 with no sibling, meta.phaseGate.derived.spelling is filled in: %r"
          % (spelled,),
          why is None and spelled == [
              ("affected/related: tests/smoke_test.sh",
               "pytest -q tests/smoke_test.sh")])

    none, why = M.entries_for(picked, {"id": "P1", "tasks": []}, {}, ".")
    check("af21 no spelling to run them under WIDENS, with the reason: %r"
          % (why,),
          none == [] and why is not None and "phase gate" in why)

    # --- a declared entry that already runs what a step would add -------------
    # The dogfood shape: a shared key whose command is the selection's own
    # spelling with no path in it, which runs every suite that spelling runs.
    sweep = "python3 tools/sweep.py"
    swept = {"buildCommands": {"selftests": sweep, "lint": "ruff check ."},
             "phaseGate": {"derived": {"spelling": sweep + " {paths}"}}}
    chosen = [{"path": "tests/test_other.py", "arm": "related", "basis": "r"},
              {"path": "tests/test_core.py", "arm": "python", "basis": "p"}]
    sweep_steps, why = M.entries_for(chosen, {"id": "P1", "tasks": []}, swept,
                                     ".")
    kept, left, said = M.left_to_run(sweep_steps, chosen, ["selftests", "lint"],
                                     swept["buildCommands"])
    check("af22 a task gate holding a key whose command is the unscoped sweep is "
          "already wide for the Python arm: no affected/python or "
          "affected/related step is added, and each one left out is said, "
          "naming the key that runs it: %r" % ((sweep_steps, kept, left, said),),
          why is None and len(sweep_steps) == 2 and kept == [] and left == []
          and len(said) == 2
          and all("selftests" in ln and sweep in ln for ln in said)
          and any("tests/test_other.py" in ln for ln in said)
          and any("tests/test_core.py" in ln for ln in said))
    # The other direction: an "always drop" or "drop on any shared key" version
    # passes af22. A path-scoped call of the same runner, the same runner with
    # an option, and an unrelated key each leave the steps where they were.
    narrow = dict(swept["buildCommands"], fast=sweep + " --fast")
    for gate in (["python3 tools/sweep.py tests/test_own.py", "lint"],
                 ["fast"], ["lint"]):
        kept, left, said = M.left_to_run(sweep_steps, chosen, gate, narrow)
        check("af23 a declared gate that is not the unscoped spelling (%r) "
              "keeps every affected step and says nothing about one: %r"
              % (gate, (kept, said)),
              kept == sweep_steps and left == chosen and said == [])

    # --- a path no arm reads ----------------------------------------------------
    odd = M.select(["assets/logo.svg"], {}, {})
    check("af24 a changed path no arm reads (no listing, not Python, not prose, "
          "no e2e spec to widen to) WIDENS to the phase gate and names the "
          "path, never an empty selection read as 'nothing affected': %r"
          % (odd,),
          odd["suites"] == [] and odd["widen"] is not None
          and "assets/logo.svg" in odd["widen"] and "phase gate" in odd["widen"]
          and any(odd["widen"] in ln for ln in odd["lines"]))
    mixed = M.select(["pkg/core.py", "assets/logo.svg"], {},
                     {"pySources": sources})
    check("af24b ...and a Python change beside it does not hide it: %r"
          % (mixed["widen"],),
          mixed["suites"] == [] and "assets/logo.svg" in (mixed["widen"] or "")
          and "pkg/core.py" not in (mixed["widen"] or ""))
    # The other direction: an "always widen" version passes af24. A listing
    # that answered for the path read it, and so did the graph and prose.
    answered = M.select(["assets/logo.svg"], _meta(listing={"related": LISTING}),
                        {"versionAnswer": "vitest/3.2.4",
                         "related": {"command": "x", "exit": 0, "paths": []}})
    read = [M.select(["pkg/core.py"], {}, {"pySources": sources}),
            M.select(["README.md"], {}, {}),
            M.select(["tests/own_test.sh"], {}, {},
                     exclude=["tests/own_test.sh"])]
    # The measured miss: a change to the suite harness turned the harness's own
    # run red, and the listing - which answered, naming its importers - did not
    # name the harness itself. Its own run is its main guard: a helper with none
    # is settled by its importers (`afi2`).
    harnessed = {"tests/_harness.py": ("X = 1\n\n\nif __name__ == '__main__':\n"
                                       "    raise SystemExit(0)\n"),
                 "tests/test_a.py": "import _harness\n"}
    helper = M.select(["tests/_harness.py"], _meta(listing={"related": LISTING}),
                      {"versionAnswer": "vitest/3.2.4", "pySources": harnessed,
                       "related": {"command": "x", "exit": 0,
                                   "paths": ["tests/test_a.py"]}})
    spec = M.select(["e2e/nav.spec.ts"], {}, {"suites": tree})
    check("af26 a changed suite path no arm selected (test support such as the "
          "harness, or a spec nothing listed) WIDENS to the phase gate naming "
          "it - a listing that answered for it is not enough: %r / %r"
          % (helper["widen"], spec["widen"]),
          helper["suites"] == [] and "tests/_harness.py" in (helper["widen"] or "")
          and "phase gate" in (helper["widen"] or "")
          and "e2e/nav.spec.ts" in (spec["widen"] or ""))
    # The other direction: a changed suite the listing named, or the graph
    # reached as itself, is selected and widens nothing.
    named = M.select(["tests/test_a.py"], _meta(listing={"related": LISTING}),
                     {"versionAnswer": "vitest/3.2.4", "pySources": harnessed,
                      "related": {"command": "x", "exit": 0,
                                  "paths": ["tests/test_a.py"]}})
    itself = M.select(["tests/test_direct.py"], {}, {"pySources": sources})
    check("af26b ...and a changed suite an arm selected does not widen: %r / %r"
          % (named["widen"], itself["widen"]),
          named["widen"] is None and _suites(named) == [("tests/test_a.py",
                                                         "related")]
          and itself["widen"] is None
          and ("tests/test_direct.py", "python") in _suites(itself))
    check("af25 a path the related listing answered for, a .py path the graph "
          "read, prose, and a suite the task's own gate runs do NOT widen: %r"
          % ([answered["widen"]] + [r["widen"] for r in read],),
          answered["widen"] is None and all(r["widen"] is None for r in read))

    _walk_cases(check)
    _support_cases(check)
    _deleted_suite_cases(check)
    _dogfood_cases(check)

    # ARMS carries machine ids, not human labels, so the guide's wording for
    # each id is mapped here; an arm with no entry fails by name rather than
    # being skipped, and a guide phrase with no arm behind it fails too.
    labels = {"related": "related listing", "python": "Python imports",
              "walk": "tree walks", "e2e-changed": "e2e listing",
              "e2e-widening": "e2e widening"}
    unmapped = [a for a in M.ARMS if a not in labels]
    guide_path = os.path.join(_output.REPO_ROOT, "PLUGIN-BUILD-GUIDE.md")
    with open(guide_path, encoding="utf-8") as fh:
        lines = [ln for ln in fh.read().splitlines()
                 if ln.lstrip().startswith("_affected_tests.py ")]
    found = re.search(r"by arm \(([^)]*)\)", lines[0]) if len(lines) == 1 else None
    documented = [x.strip() for x in found.group(1).split(",")] if found else None
    wanted = [labels.get(a, a) for a in M.ARMS]
    check("the build guide's tree line for _affected_tests names exactly "
          "the arms ARMS holds, so a removed arm cannot stay documented "
          "(tree lines %d, documented %r, ARMS %r, unmapped %r)"
          % (len(lines), documented, wanted, unmapped),
          not unmapped and documented == wanted)


# A lint is a runner whose cases walk a directory and read every file under it,
# so a suite edited under that directory can turn it red without being named by
# any import. The fixture's walks reach their directory every way the real
# lints do: through a shared walk in another module, handed a constant anchored
# on that module's own file; through a local function whose parameter is the
# walked directory; and through a lint module whose function walks a fixed root.
_WALK_SOURCES = {
    "scripts/_out.py": (
        "import os\n"
        "HERE = os.path.dirname(os.path.abspath(__file__))\n"
        "ROOT = os.path.dirname(HERE)\n"
        "TESTS = os.path.join(ROOT, 'tests')\n"
        "SRC = os.path.join(ROOT, 'scripts')\n"
        "def files(directory):\n"
        "    found = []\n"
        "    for top, _dirs, names in os.walk(directory):\n"
        "        found.extend(names)\n"
        "    return found\n"),
    "tools/lints/_lint.py": (  # refs: fixture
        "import _out\n"
        "def everything():\n"
        "    return _out.files(_out.ROOT)\n"),
    # tools/_suite.py's own shape: a removal lint over TESTS_DIR, reached
    # through a parameter, with a fallback spelled as a conditional. The
    # fallback walks scripts/, so only the parameter route reaches tests/.
    "tools/_suite.py": (
        "import os\n"
        "import _out\n"
        "_HERE = os.path.dirname(os.path.abspath(__file__))\n"
        "TESTS_DIR = os.path.join(os.path.dirname(_HERE), 'tests')\n"
        "def removals(root=None):\n"
        "    top = root if root is not None else _out.SRC\n"
        "    return [n for n in _out.files(top)]\n"
        "def _cases(check):\n"
        "    check('s1', removals(TESTS_DIR) == [])\n"),
    # tools/lints/_refs.py's shape: a table of surfaces, each joined onto a
    # root handed in, the separator swapped for the platform's, and walked.
    "tools/lints/_surf.py": (  # refs: fixture
        "import os\n"
        "import _out\n"
        "SURFACES = (('docs', 1), ('tests', 2))\n"
        "def _surface_files(root, surface):\n"
        "    path = os.path.join(root, surface.replace('/', os.sep))\n"
        "    return [n for _t, _d, n in os.walk(path)]\n"
        "def scanned(root=None):\n"
        "    top = root if root is not None else _out.ROOT\n"
        "    found = []\n"
        "    for surface, _mode in SURFACES:\n"
        "        found.extend(_surface_files(top, surface))\n"
        "    return found\n"),
    "tests/test_surf.py": (
        "import _surf\n"
        "def _cases(check):\n"
        "    check('r1', _surf.scanned() == [])\n"),
    "tools/_other.py": (
        "import _out\n"
        "def _cases(check):\n"
        "    check('o1', _out.files(_out.SRC) == [])\n"),
    # Walks a scratch directory and a directory read off a bare file name, and
    # holds the word `tests` in a literal: none of the three is the tree.
    "tests/test_tmp.py": (
        "import os, tempfile\n"
        "WHERE = 'tests'\n"
        "def _cases(check):\n"
        "    check('t1', os.listdir(tempfile.mkdtemp()) == [])\n"
        "    check('t2', os.listdir(os.path.dirname('plan.json')) != [])\n"),
    "tests/test_lint.py": (
        "import _lint\n"
        "def _cases(check):\n"
        "    check('l1', _lint.everything() == [])\n"),
    "tests/test_x.py": "pass\n",
    "e2e/a.spec.ts": "",
}
_WALK_RUNNERS = ["e2e/a.spec.ts", "tests/test_lint.py", "tests/test_surf.py",
                 "tests/test_tmp.py", "tests/test_x.py", "tools/_other.py",
                 "tools/_suite.py"]


def _walk_facts(**extra):
    facts = {"versionAnswer": "vitest/3.2.4",
             "pySources": dict((k, v) for k, v in _WALK_SOURCES.items()
                               if k.endswith(".py")),
             "all": {"command": "list-all", "exit": 0,
                     "paths": list(_WALK_RUNNERS)}}
    facts.update(extra)
    return facts


def _walk_cases(check):
    """A task editing a suite gets every runner whose walk covers it."""
    meta = _meta(listing={"all": "list-all"})
    res = M.select(["tests/test_x.py"], meta, _walk_facts(),
                   exclude=["tests/test_x.py"])
    walked = [(s["path"], s["basis"]) for s in res["suites"]
              if s["arm"] == "walk"]
    check("af30 A TASK EDITING A SUITE GETS EVERY LINT WHOSE WALK COVERS IT: a "
          "change to tests/test_x.py, which the task's own gate already runs, "
          "selects tools/_suite.py (a removal lint over tests/, reached through "
          "a parameter), tests/test_lint.py (a lint module walking the whole "
          "tree) and tests/test_surf.py (a table of surfaces joined onto a root "
          "handed in) under the walk arm, each basis naming the directory "
          "walked and the edited suite - and neither the runner walking only "
          "scripts/ nor the one walking a scratch directory: %r / widen %r"
          % (walked, res["widen"]),
          res["widen"] is None
          and [p for p, _b in walked] == ["tests/test_lint.py",
                                          "tests/test_surf.py",
                                          "tools/_suite.py"]
          and all("tests/test_x.py" in b for _p, b in walked)
          and "walk tests, which holds" in dict(walked)["tools/_suite.py"]
          and "the project root" in dict(walked)["tests/test_lint.py"])
    # The other direction: a version that walked every runner would pass af30
    # on the whole-tree lint alone. A suite outside tests/ is walked by the
    # whole-tree lint and NOT by the removal lint over tests/.
    spec = M.select(["e2e/a.spec.ts"], meta, _walk_facts(),
                    exclude=["e2e/a.spec.ts"])
    check("af31 ...and the walk read is the directory, not the runner: a spec "
          "outside tests/ selects the whole-tree lint and not the lint over "
          "tests/; a change to app source selects no walker at all: %r / %r"
          % (_suites(spec),
             _suites(M.select(["scripts/_out.py"], meta, _walk_facts()))),
          [p for p, arm in _suites(spec) if arm == "walk"]
          == ["tests/test_lint.py"]
          and not [p for p, arm in _suites(M.select(["scripts/_out.py"], meta,
                                                     _walk_facts()))
                   if arm == "walk"])
    runs = M.gate_named_paths(["python3 tools/_suite.py tests/test_x.py",
                        "python3 tests/test_lint.py --selftest", "lint",
                        "python3 a.py && python3 tools/_other.py tests/test_tmp.py"])
    check("af37 what a task's gate runs is the suites its entries hand their "
          "program, and a path an entry runs alone - never the program a "
          "path-scoped call names, whose own cases that call does not run: %r"
          % (runs,),
          runs == ["tests/test_x.py", "tests/test_lint.py", "a.py",
                   "tests/test_tmp.py"])
    failed = M.select(["tests/test_x.py"], meta,
                      _walk_facts(all={"command": "list-all", "exit": 3,
                                       "paths": []}),
                      exclude=["tests/test_x.py"])
    check("af32 a recorded all-runners listing that could not answer widens, "
          "naming it - a walker it would have named is not silently dropped: "
          "%r" % (failed["widen"],),
          failed["suites"] == [] and "exited 3" in (failed["widen"] or "")
          and "walk" in (failed["widen"] or ""))


def _deleted_suite_cases(check):
    """A suite this change deletes is no suite to run, whichever arm names it;
    a suite that stays is still named when the module it reached is deleted."""
    module, suite = "pkg/gone.py", "tests/test_gone.py"
    sources = {"pkg/kept.py": "import os\n",
               "tests/test_kept.py": "import pkg.kept\n"}
    listing = "printf '%s\\n' {paths}"
    command = listing.replace("{paths}", "%s %s" % (module, suite))
    facts = {"versionAnswer": "vitest/3.2.4", "pySources": sources,
             "absent": [module, suite],
             "related": {"command": command, "exit": 0,
                         "paths": [suite, "tests/test_kept.py"]}}
    both = M.select([module, suite], _meta(listing={"related": listing}),
                    facts)
    said = [ln for ln in both["lines"] if suite in ln]
    check("af53 A MODULE AND ITS SUITE DELETED TOGETHER GET A RUNNABLE GATE: "
          "the deleted suite is selected by no arm - not the import graph, "
          "where it is still a node, and not the listing that names it - it "
          "widens nothing as test support, and one line says it was left out "
          "because the tree under test does not hold it; the suite the "
          "listing names that stays is still selected: %r"
          % ((_suites(both), both["widen"], both["lines"]),),
          both["widen"] is None
          and suite not in [p for p, _a in _suites(both)]
          and ("tests/test_kept.py", "related") in _suites(both)
          and len(said) == 1 and "not in the tree under test" in said[0]
          and "answers for nothing" in said[0])
    # The twin: only the module is deleted, so its suite stays in the tree
    # and must still run - the over-fire a rule reading "a changed suite path
    # the module's deletion touches" would make.
    stays = dict(sources, **{suite: "import pkg.gone\n"})
    twin = M.select([module], {}, {"pySources": stays, "absent": [module]})
    check("af54 THE TWIN: a module deleted while its suite remains still "
          "names that suite, through the import graph, and no line says a "
          "suite was left out: %r" % ((_suites(twin), twin["lines"]),),
          twin["widen"] is None
          and (suite, "python") in _suites(twin)
          and not any("not in the tree under test" in ln
                      for ln in twin["lines"]))


def _support_cases(check):
    """A test-support change is covered by a declared unscoped sweep."""
    sweep = "python3 tools/sweep.py"
    meta = {"buildCommands": {"selftests": sweep, "lint": "ruff check .",
                              "fast": sweep + " --fast"},
            "phaseGate": {"derived": {"spelling": sweep + " {paths}"}}}
    phase = {"id": "P1", "tasks": []}
    facts = {"pySources": {"tests/_harness.py": "X = 1\n",
                           "tests/test_a.py": "import os\n"}}
    info = M.select(["tests/_harness.py"], meta, facts)
    steps, settled = M.steps_for(info, phase, meta, ".", ["selftests"])
    check("af33 GATE [selftests] WITH ONLY tests/_harness.py CHANGED ADDS NO "
          "PHASE-GATE STEP and names the covering key: the support widening "
          "is satisfied by the declared entry whose command is the spelling "
          "with its paths taken out - the same word comparison left_to_run "
          "makes: widen before %r, steps %r, widen after %r, lines %r"
          % (info["widen"], steps, settled["widen"], settled["lines"]),
          info["widen"] is not None and steps == []
          and settled["widen"] is None
          and any("selftests" in ln and "tests/_harness.py" in ln
                  and sweep in ln for ln in settled["lines"]))
    # The other direction: a version that read any declared key, or any call
    # of the same runner, as covering would pass af33.
    for gate in (["python3 tools/sweep.py tests/test_own.py"], ["fast"],
                 ["lint"]):
        steps, kept = M.steps_for(info, phase, meta, ".", gate)
        check("af34 a narrow path-scoped gate, the same runner with an "
              "option, and an unrelated key (%r) with the same change STILL "
              "WIDEN to the phase gate: steps %r widen %r"
              % (gate, steps, kept["widen"]),
              steps == [] and kept["widen"] == info["widen"])
    # A support change beside a selected suite: the covering sweep runs that
    # suite too, so nothing joins, and each step left out is said.
    both = M.select(["tests/_harness.py", "pkg/core.py"], meta,
                    {"pySources": dict(facts["pySources"], **{
                        "pkg/core.py": "X = 1\n",
                        "tests/test_core.py": "import pkg.core\n"})})
    steps, settled = M.steps_for(both, phase, meta, ".", ["selftests"])
    check("af35 ...and a suite an arm selected beside the support change is "
          "run by the same covering entry, so no step joins and its line is "
          "said: steps %r widen %r lines %r"
          % (steps, settled["widen"], settled["lines"]),
          steps == [] and settled["widen"] is None
          and any("tests/test_core.py" in ln and "selftests" in ln
                  for ln in settled["lines"]))


def _tool_module(name, filename):
    """A `tools/` script as a module, loaded by path: its name is no identifier."""
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        name, os.path.join(_output.REPO_ROOT, "tools", filename))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _dogfood_cases(check):
    """THE ONE PLACE THIS SUITE READS THE REPOSITORY rather than hand-built facts.

    The claim is about this repository's configuration, not the module's logic:
    the related listing its plan records is what a task's gate reads, and the
    suites that walk the whole tree are left out of it because the phase gate
    runs them. Hand-built facts would say only what the fixture was written to
    say, so the listing is asked of `tools/affected.py` itself and the phase gate
    is read off the plan."""
    import contextlib
    import io
    import _manifest_io

    plan = _manifest_io.load_manifest(
        os.path.join(_output.REPO_ROOT, "docs", "audit", "audit-plan.json"))
    meta = plan.get("meta") or {}
    derived = (meta.get("phaseGate") or {}).get("derived") or {}
    template = M.listing_templates(meta).get("related") or ""
    selector = _tool_module("dogfood_affected", "affected.py")
    # ONE GRAPH AND ONE READING FOR EVERY CASE BELOW. Each `selector.main` call
    # builds `reach_graph()` afresh and each `M.select` over the whole tree's
    # sources parses every one of them again - the product's rule, since one
    # process asks one question. Asked here over and over of a tree no case
    # writes, those single-threaded parses were nearly all of this suite's
    # CPU, and a suite whose one slot gets a fraction of a core beside a
    # staged suite's blocks ran past its sweep timeout. So `reach_graph` is
    # rebound on this freshly loaded copy of the module, which `main` looks the
    # name up in at each call, and the sources' reading is measured once by the
    # function `select` measures it with and handed over as `pyReading`, which
    # `select` uses only when its digests are these sources'.
    # Both builders are counted from here to the end of this function, by the
    # last case in it, because a rebinding nobody counts can be deleted and
    # leave every other case green - only slower.
    real_graph = selector.reach_graph
    real_read = M.read_python
    graph_builds = []
    readings = []

    def counted_graph():
        graph_builds.append(1)
        return real_graph()

    def counted_read(sources, runners=None, want_refs=False, held=None,
                     trees=None):
        readings.append((tuple(runners) if runners is not None else None,
                         bool(want_refs)))
        return real_read(sources, runners, want_refs, held, trees)
    selector.reach_graph = counted_graph
    M.read_python = counted_read
    graph = selector.reach_graph()

    def built():
        return graph
    selector.reach_graph = built
    leaf = "plugins/audit/scripts/manifest/migrate-json-encoding.py"
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        listed_exit = selector.main(["--list-related", leaf])
    listed = [ln.strip() for ln in out.getvalue().splitlines() if ln.strip()]
    # The runners of the lints whose subject is a whole directory: these join a
    # task's listing for every `.py` they walk (af27b), so they are no blanket
    # scanner in the cases below.
    lint_runners = selector.directory_lint_runners()
    walker_suites = [rel for rel, _fn, _walk in selector.SCRIPT_WALKERS]
    scanners = [s for s in graph["scanners"]
                if s not in lint_runners and s not in walker_suites]
    scanner_suites = [s for s in scanners if s.startswith("tests/")]
    sources = {}
    for top in ("plugins", "tests", "tools", os.path.join(".claude", "hooks")):
        for rel, path in _output.py_files(os.path.join(_output.REPO_ROOT, top)):
            with open(path, encoding="utf-8", errors="replace") as fh:
                sources["%s/%s" % (top.replace(os.sep, "/"), rel)] = fh.read()
    trees = {}
    facts = {"versionAnswer": (derived.get("verifiedOn") or {}).get("answer"),
             "pySources": sources,
             "pyReading": M.read_python(sources, None, True, None, trees)[0],
             "related": {"command": template.replace("{paths}", leaf),
                         "exit": listed_exit, "paths": listed}}
    res = M.select([leaf], meta, facts)
    picked = [s["path"] for s in res["suites"]]
    # A scanner that imports or runs the module is selected for that edge like
    # any other suite; the ones left are those only the blanket rule brought in,
    # and there must be some or the case could not tell the two rules apart.
    by_edge = set(selector.reached_by(graph, leaf)) | set(
        s["path"] for s in res["suites"] if s["arm"] == "python")
    blanket = sorted(set(scanner_suites) - by_edge)
    check("af27 FOR A CHANGED MODULE THE PER-TASK SELECTION EXCLUDES THE TREE "
          "SCANNERS (a changed SUITE is af36's): this plan's "
          "related listing for one changed module, read through select(), "
          "names the module's own suite and no suite that walks the whole tree "
          "unless it reaches the module by an edge. Blanket scanners selected %r "
          "of %d; selected %r; widen %r"
          % (sorted(set(picked) & set(blanket)), len(blanket), picked,
             res["widen"]),
          "tools/affected.py --list-related" in template and listed_exit == 0
          and blanket and res["widen"] is None
          and "tests/test_migrate_json_encoding.py" in picked
          and not set(picked) & set(blanket))

    # The class a task's own gate missed: a function added to a scripts/ module
    # breaks a lint over every `.py` (the git path base rule, the removal rule),
    # no edge reaches the lint's suite, the task lands green and the red stops
    # an unrelated task as "red at base". The runners are prove-gates.py's
    # derivation; the two named below are the floor it must reach, so an empty
    # derivation cannot pass.
    floor = ("tests/test__deps.py", "tests/test__output_lints.py",
             "tools/_suite.py")
    check("af27b A TASK EDITING A scripts/ MODULE GETS THE DIRECTORY-WIDE LINT "
          "SUITES: the listing for %s names every runner prove-gates.py derives "
          "for a lint that walks a whole directory - missing %r of %r - and "
          "select() keeps them; picked lacks %r"
          % (leaf, sorted(set(lint_runners) - set(listed)), sorted(lint_runners),
             sorted(set(lint_runners) - set(picked))),
          listed_exit == 0 and all(f in lint_runners for f in floor)
          and set(lint_runners) <= set(listed)
          and set(lint_runners) <= set(picked)
          and "git_path_base_violations" in lint_runners["tests/test__deps.py"])

    # The suite whose own walk reads every script, which no lint table derives and
    # no import edge is promised to reach. Asked of an EMPTY graph, so the only
    # thing that can put the suite in the answer is the rule; the real graph's
    # answer is af27b's leaf above, where an edge may also reach it and would hide
    # a rule that had stopped firing.
    no_edges = {"imported_by": {}, "run_by": {}, "scanners": [], "broken": []}
    bare_leaf = "plugins/audit/scripts/_utc_stamp.py"
    own_suite = "tests/test__utc_stamp.py"
    bare_suites, _bare_gates, bare_reasons, bare_full = selector.select(
        [bare_leaf], no_edges)
    bare_listed = selector._related([bare_leaf], no_edges)[0]
    hook_edit = selector.select([".claude/hooks/guard-release.py"], no_edges)[0]
    walk_src = {}
    for rel, fn, _walk in selector.SCRIPT_WALKERS:
        with open(os.path.join(_output.REPO_ROOT, *rel.split("/")),
                  encoding="utf-8") as fh:
            walk_src[rel] = ("def %s(" % fn) in fh.read()
    check("af27c A CHANGED scripts/ .py SELECTS THE SUITES WHOSE WALK READS EVERY "
          "SCRIPT, WITH NO EDGE TO THEM: over a graph holding no edge, %s selects "
          "%r and its own suite %s; the reason names the walk (%r); the listing "
          "carries %r; a hook edit selects none of them (%r); every row's walk "
          "function is still in its suite (%r); and the real listing for the "
          "leaf names tests/test__config.py as well as the lint suites %r"
          % (bare_leaf, walker_suites, own_suite, bare_reasons, bare_listed, hook_edit,
             walk_src, sorted(lint_runners)),
          bare_full is False and walker_suites
          and "tests/test__config.py" in walker_suites
          and all(w[len("tests/"):] in bare_suites for w in walker_suites)
          and own_suite[len("tests/"):] in bare_suites
          and all(w in bare_listed for w in walker_suites)
          and any("files-half walk reads every script" in r
                  and "tests/test__config.py" in r for r in bare_reasons)
          and not set(w[len("tests/"):] for w in walker_suites) & set(hook_edit)
          and walk_src and all(walk_src.values())
          and "tests/test__config.py" in listed
          and set(lint_runners) <= set(listed))

    # A module the release hooks and the tools import: `--json` names gates
    # that are not `tests/` suites, and the per-task listing must carry every
    # one of them that is not a blanket scanner - the hook selftests are what
    # a task gate would otherwise never run.
    import json
    vocab = "plugins/audit/scripts/manifest/_manifest_vocab.py"
    hooks = [".claude/hooks/guard-release.py",
             ".claude/hooks/arm-release-bypass.py"]
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        vocab_exit = selector.main(["--list-related", vocab])
    vocab_listed = [ln.strip() for ln in out.getvalue().splitlines()
                    if ln.strip()]
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        json_exit = selector.main(["--json", vocab])
    gates = json.loads(out.getvalue()).get("gates") or []
    # Only the gates that run a file's own cases: a command gate (the parity
    # check, vitest, a browser gate) is no path a listing can carry.
    gate_paths = sorted(set(g.split()[1] for g in gates
                            if len(g.split()) == 3 and g.split()[0] == "python3"
                            and g.split()[2] == "--selftest"))
    vocab_edge = set(selector.reached_by(graph, vocab))
    vocab_blanket = sorted(set(scanners) - vocab_edge)
    owed = [p for p in gate_paths if p not in vocab_blanket]
    vocab_res = M.select([vocab], meta, dict(facts, related={
        "command": template.replace("{paths}", vocab), "exit": vocab_exit,
        "paths": vocab_listed}))
    vocab_picked = [s["path"] for s in vocab_res["suites"]]
    steps, why = M.entries_for(vocab_res["suites"], {"id": "PX", "tasks": []},
                               meta, _output.REPO_ROOT)
    commands = " ".join(cmd for _, cmd in steps)
    check("af29 A TASK'S LISTING KEEPS THE HOOK AND TOOL GATES --json NAMES: "
          "for %s, --json names %r, the listing drops %r of the non-scanner "
          "gates %d, select() drops %r, the step commands lack %r; blanket "
          "scanners listed %r; exits %r/%r, widen %r, why %r"
          % (vocab, [g for g in gates if any(h in g for h in hooks)],
             [p for p in owed if p not in vocab_listed], len(owed),
             [p for p in owed if p not in vocab_picked],
             [h for h in hooks if h not in commands],
             sorted(set(vocab_listed) & set(vocab_blanket)), vocab_exit,
             json_exit, vocab_res["widen"], why),
          vocab_exit == 0 and json_exit == 0 and why is None
          and all(("python3 %s --selftest" % h) in gates for h in hooks)
          and all(h in owed for h in hooks)
          and all(p in vocab_listed for p in owed)
          and all(p in vocab_picked for p in owed)
          and all(h in commands for h in hooks)
          and not set(vocab_listed) & set(vocab_blanket)
          and vocab_res["widen"] is None)
    # The other direction, on af27's leaf, where scanners reach the module by
    # no edge: a listing that printed every runner path would pass af29, and
    # af27 counts only the scanner SUITES. This counts the scanner TOOLS too.
    leaf_blanket = set(scanners) - set(selector.reached_by(graph, leaf))
    blanket_tools = sorted(p for p in leaf_blanket if not p.startswith("tests/"))
    check("af29b ...AND NO BLANKET SCANNER, SUITE OR TOOL, JOINS IT: the listing "
          "for %s names none of the %d scanners that reach it by no edge "
          "(tools among them %r); listed %r"
          % (leaf, len(leaf_blanket), blanket_tools,
             sorted(set(listed) & leaf_blanket)),
          blanket_tools and not set(listed) & leaf_blanket)

    # The class that turned main red: a task gated on the one suite it edited,
    # and tools/_suite.py's removal lint over tests/ convicted that suite. The
    # runners come from this plan's own all-runners listing and the walks from
    # this tree's sources - nothing here names the lint but the assertion.
    edited = "tests/test_stamp_verification.py"
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        all_exit = selector.main(["--list-all"])
    runners = [ln.strip() for ln in out.getvalue().splitlines() if ln.strip()]
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        edited_exit = selector.main(["--list-related", edited])
    # The directory-wide lints' runners are in this listing too (af27b's rule),
    # and a runner the related arm takes first is not the walk arm's; they are
    # taken out so this case still proves the walk arm reaches tools/_suite.py
    # on its own, as it must for a project whose listing names no lint.
    walk_facts = dict(facts, related={
        "command": template.replace("{paths}", edited), "exit": edited_exit,
        "paths": [ln.strip() for ln in out.getvalue().splitlines()
                  if ln.strip() and ln.strip() not in lint_runners]}, all={
        "command": M.all_template(meta), "exit": all_exit, "paths": runners})
    # The walks this select reads, measured over the parses the shared reading
    # already made; runners it cannot name leave `select` to say why itself.
    walk_runners, runners_why = M._walk_runners(meta, walk_facts, sources)
    if runners_why is None:
        walk_facts["pyReading"] = M.read_python(sources, walk_runners, True,
                                                None, trees)[0]
    walk_res = M.select([edited], meta, walk_facts, exclude=[edited])
    walkers = sorted(s["path"] for s in walk_res["suites"]
                     if s["arm"] == "walk")
    # A runner another arm selected first keeps that arm; it is selected all
    # the same, and its walk is asked of the reading directly. The reference
    # lint also lists the suites directory by a plain join, so `tests` alone
    # would stay green with its surfaces table unread; `tools` is a surface
    # reached only through that table, its separator swap and the join of two
    # parameters filled at the call - the reading this case is about.
    walk_index = M._walk_index(trees)
    refs_walk = sorted(M.runner_walks("tests/test__refs.py", walk_index))
    check("af36 THIS PLAN'S TASK EDITING A SUITE GETS tools/_suite.py: a change "
          "to %s, gated on that suite alone, selects the removal lint over "
          "tests/ and the reference lint's surfaces walk under the walk arm, and "
          "not tests/test__worktrees.py, whose walk is the scripts directory; "
          "all-runners listing exit %r over %d runners, walkers %r, selected "
          "%r, the reference lint walks %r, widen %r"
          % (edited, all_exit, len(runners), walkers,
             [(s["path"], s["arm"]) for s in walk_res["suites"]], refs_walk,
             walk_res["widen"]),
          all_exit == 0 and walk_res["widen"] is None
          and "tools/_suite.py" in walkers
          and "tests" in refs_walk and "tools" in refs_walk
          and "tests/test__refs.py" in [s["path"] for s in walk_res["suites"]]
          and "tests/test__worktrees.py" not in walkers)

    # The phase gate's half: every phase still to sign off carries an entry whose
    # command is the plan's own path-scoped spelling with the paths taken out - the
    # unscoped sweep - and that sweep runs every scanner, suite or tool.
    unscoped = [w for w in (M._words(derived.get("spelling")) or [])
                if w != "{paths}"]
    build = meta.get("buildCommands") or {}
    live = [p for p in plan.get("phases") or []
            if isinstance(p, dict) and p.get("status") not in _manifest_io.TERMINAL]
    without = [p.get("id") for p in live
               if not any(M._words(build.get(e, e)) == unscoped
                          for e in _manifest_io.gate_entries(p)[0])]
    swept = set(_tool_module("dogfood_sweep", "sweep-selftests.py")
                .sweep_files(_output.REPO_ROOT))
    check("af28 ...AND THE PHASE GATE KEEPS THEM: every phase still to sign off "
          "runs the unscoped sweep %r, and the sweep runs every scanner. Phases "
          "without it %r of %d; scanners not swept %r"
          % (" ".join(unscoped), without, len(live),
             sorted(set(graph["scanners"]) - swept)),
          unscoped and live and not without and graph["scanners"]
          and set(graph["scanners"]) <= swept)

    # The sharing the opening comment describes, counted. Every call above went
    # through `selector.main` or `M.select`; a graph built per call, or a
    # reading `select` measured again instead of taking the one handed over,
    # leaves more builds than one and a request made twice. The second
    # direction is the `readings` being non-empty: a spy that saw nothing
    # would pass the no-repeat half for any code.
    M.read_python = real_read
    repeated = sorted(set(r for r in readings if readings.count(r) > 1),
                      key=repr)
    check("af28b THE GRAPH AND THE PYTHON READING THESE CASES SHARE ARE BUILT "
          "ONCE: %d graph builds over every listing and selection above, the "
          "readings asked for %r, asked for twice %r"
          % (len(graph_builds), readings, repeated),
          len(graph_builds) == 1 and readings and not repeated)

    # THE SCREENSHOTS' OWN SURFACES. Asked of an EMPTY graph so that only the rule can
    # put the suite in the answer: over the real graph the assemblers reach
    # test__refs.py through `_surface_digest`, which would hide a rule that had stopped
    # firing. The `ui/` parts have no import edge at all, so for those the real
    # listing is asked as well - that is the one a task's gate reads.
    captured = ["plugins/audit/scripts/ui/panel/core.js",
                "plugins/audit/scripts/ui/report-css/README.md",
                "plugins/audit/scripts/ui/report/areas.js",
                "plugins/audit/scripts/ui/shared/clipboard.js",
                "plugins/audit/scripts/panel/_panel_page.py",
                "plugins/audit/scripts/report/_report_ui.py",
                "plugins/audit/scripts/_ui_theme.py"]
    docs_only = [c for c in captured if c.endswith(".md")]
    pictured = [c for c in captured if c not in docs_only]
    named = dict((c, selector.select([c], no_edges)) for c in captured)
    selected = dict((c, "test__refs.py" in named[c][0]) for c in captured)
    reason_ok = dict(
        (c, any("source digest" in r and "screenshots" in r
                and "node tools/capture-screenshots.mjs" in r for r in named[c][2]))
        for c in captured)
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        shots_exit = selector.main(["--list-related", pictured[0]])
    shots_listed = [ln.strip() for ln in out.getvalue().splitlines() if ln.strip()]
    check("af56 A CHANGE TO A SURFACE THE SCREENSHOTS CAPTURE SELECTS tests/test__refs.py: "
          "over an empty graph each of %r selects it with a reason naming the source "
          "digest and `node tools/capture-screenshots.mjs`; a documentation file under "
          "ui/ is no part of a page and does not (%r); the real listing for %s carries "
          "tests/test__refs.py (%r). Selected %r; reason found %r"
          % (pictured, docs_only, pictured[0], shots_listed, selected, reason_ok),
          shots_exit == 0 and pictured
          and all(selected[c] and reason_ok[c] for c in pictured)
          and not any(reason_ok[c] for c in docs_only)
          and "tests/test__refs.py" in shots_listed)


def _gather_cases(check):
    """`af38`-`af42` and `af55`: the one gathering of the facts `select`
    reads, and the runner under it. These are the cases that shell out: the
    subject is what a listing command does when it is run, so each one runs."""
    import subprocess
    import tempfile
    import time
    tree = tempfile.mkdtemp(prefix="affected-gather-")
    try:
        if hasattr(os, "killpg"):
            pid_file = os.path.join(tree, "grandchild.pid")
            started = time.time()
            # Quoted: a temp directory with a space in it otherwise sends the
            # pid to another file and leaves the case nothing to look for.
            res = M.run_listing(tree, {}, "sleep 30 & echo $! > %s; wait"
                                % (shlex.quote(pid_file),), 1)
            took = time.time() - started
            try:
                with open(pid_file) as fh:
                    grandchild = int(fh.read().strip())
            except (OSError, ValueError):
                grandchild = None
            # Judged by the product's liveness rule through the one deadline
            # helper: a `ps` of this suite's own would raise where a sandbox
            # refuses it, and the orphaned grandchild is reaped by init, so the
            # pid it leaves reads gone without the state letter.
            alive = (grandchild is not None
                     and not _harness.gone_within(grandchild, 5))
            check("af38 a listing that outlives its bound is torn down WHOLE: "
                  "the grandchild it started in the background is gone, the "
                  "answer is no exit 0, and the wait ended near the bound "
                  "rather than at the grandchild's end: %r"
                  % ((res, grandchild, alive, round(took, 1)),),
                  grandchild is not None and not alive
                  and res.get("exit") not in (0, None) and took < 20)
        else:
            _harness.skip(check, "af38 a timed-out listing torn down whole",
                          "posix", "no process groups on this platform")

        res = M.run_listing(tree, {"nodePreamble": "PRE=said"},
                            "printf '%s\\n' \"$PRE\"; echo err >&2; exit 3", 10)
        check("af39 a listing runs the way a plan command runs: the plan's "
              "node preamble in front, stderr folded into the output, and its "
              "own exit kept: %r" % (res,),
              res.get("exit") == 3
              and sorted(res.get("output", "").split()) == ["err", "said"])

        for rel in ("tests/test_a.py", "src/a.py", "docs/a.md"):
            path = os.path.join(tree, *rel.split("/"))
            if not os.path.isdir(os.path.dirname(path)):
                os.makedirs(os.path.dirname(path))
            with open(path, "w") as fh:
                fh.write("import a\n" if rel.endswith(".py") else "# a\n")
        # A checkout, so the gathering's own file list is git's answer: the
        # fresh gathering below is handed no list and reads the tree itself.
        subprocess.run(["git", "init", "-q", tree], stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL)
        meta = {"phaseGate": {"derived": {
            "listing": {"related": "printf '%s\\n' tests/test_a.py # {paths}"},
            "verifiedOn": {"command": "echo v1", "answer": "v1"}}}}
        heard = []
        real = M.run_listing

        def counted(project, meta_, command, timeout):
            heard.append(command)
            return real(project, meta_, command, timeout)
        M.run_listing = counted
        try:
            seen = {"files": ["tests/test_a.py", "src/a.py", "docs/a.md"]}
            first = M.gather_facts(tree, meta, ["docs/a.md"], seen=seen,
                                   sources=False)
            again = M.gather_facts(tree, meta, ["docs/a.md"], seen=seen)
            fresh = M.gather_facts(tree, meta, ["src/a.py"])
        finally:
            M.run_listing = real
        check("af40 one `seen` asks each command once: two gatherings of one "
              "path ran the version command and its listing a single time, "
              "and a fresh gathering asks again: %r" % (heard,),
              heard.count("echo v1") == 2
              and len([c for c in heard if "docs/a.md" in c]) == 1
              and len([c for c in heard if "src/a.py" in c]) == 1)
        check("af41 the facts are the ones `select` reads: the listing's "
              "paths, the tree's suites off the file list a caller handed in, "
              "the version answer, and Python sources only for a Python "
              "change: %r" % ((first, sorted(fresh)),),
              (first.get("related") or {}).get("paths") == ["tests/test_a.py"]
              and first.get("suites") == ["tests/test_a.py"]
              and first.get("versionAnswer") == "v1"
              and "pySources" not in first and "pySources" not in again
              and "src/a.py" in (fresh.get("pySources") or {})
              and M.select(["src/a.py"], meta, fresh)["widen"] is None)

        # A deletion not yet staged: git's index still lists the suite, and
        # only the tree says it is gone - the reading this case is for.
        gone = "tests/test_gone.py"
        with open(os.path.join(tree, "tests", "test_gone.py"), "w") as fh:
            fh.write("import a\n")
        subprocess.run(["git", "-C", tree, "add", gone],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        os.remove(os.path.join(tree, "tests", "test_gone.py"))
        observed = M.gather_facts(tree, {}, ["src/a.py", gone])
        picked = M.select(["src/a.py", gone], {}, observed)
        check("af55 the gathering observes which changed paths the tree under "
              "test does not hold - the deleted suite, though git's index "
              "still lists it, never the module that stays - and the "
              "selection over that gathering runs no deleted suite and widens "
              "nothing: %r"
              % ((observed.get("absent"), gone in (observed.get("suites") or []),
                  _suites(picked), picked["widen"]),),
              observed.get("absent") == [gone]
              and gone in (observed.get("suites") or [])
              and picked["widen"] is None
              and gone not in [p for p, _a in _suites(picked)]
              and ("tests/test_a.py", "python") in _suites(picked))

        seen = {"files": []}
        M.run_listing = counted
        del heard[:]
        try:
            M.prefetch_listings(tree, meta, ["docs/a.md", "src/a.py"], seen)
            M.gather_facts(tree, meta, ["docs/a.md"], seen=seen, sources=False)
        finally:
            M.run_listing = real
        check("af42 a prefetch runs each path's listing into `seen`, and the "
              "gathering after it reads them rather than running them again: "
              "%r" % (heard,),
              len([c for c in heard if "docs/a.md" in c]) == 1
              and len([c for c in heard if "src/a.py" in c]) == 1
              and sorted(seen.get("listings") or {}) == sorted(
                  c for c in heard if "{" not in c and "echo v1" != c))
    finally:
        # The fixture writes git objects (af55), which are read-only.
        _harness.remove_tree(tree)


def _background_cases(check):
    """`lb1`-`lb4`: the listings a gathering will ask, started ahead of it
    (`listings_in_background`) while its caller does other work. The runner is
    stubbed: what is judged is which commands run, on which thread, and what
    the gathering after the join reads."""
    import tempfile
    import threading
    tree = tempfile.mkdtemp(prefix="affected-background-")
    meta = {"phaseGate": {"derived": {
        "listing": {"related": "rel {paths}", "all": "every"},
        "verifiedOn": {"command": "echo v1", "answer": "v1"}}}}
    answers = {"echo v1": "v1\n", "every": "tests/test_a.py\ntests/test_b.py\n"}
    heard, fail_on_thread, started = [], set(), threading.Event()
    hold = {"stop": None}

    def stub(project, meta_, command, timeout):
        on_main = threading.current_thread() is threading.main_thread()
        heard.append((command, on_main))
        if hold["stop"] is not None and not on_main:
            started.set()
            stop = M._LISTING_STOP.get()
            deadline = time.time() + 10
            while time.time() < deadline and not (stop and stop.is_set()):
                time.sleep(0.02)
            hold["stop"] = bool(stop and stop.is_set())
            return {"exit": 130, "output": "stopped"}
        if command in fail_on_thread and not on_main:
            raise RuntimeError("fixture: this listing's thread fails")
        return {"exit": 0, "output": answers.get(command, "tests/test_a.py\n")}
    real = M.run_listing
    M.run_listing = stub
    changed = ["tests/test_a.py", "src/a.py"]
    asked = [c for _k, c in M.listing_asks(meta, changed)]
    try:
        M.gather_facts(tree, meta, changed, seen={"files": []}, sources=False)
        run = [c for c, _m in heard if c != "echo v1"]
        del heard[:]
        M.gather_facts(tree, meta, ["src/a.py"], seen={"files": []}, sources=False)
        run_plain = [c for c, _m in heard if c != "echo v1"]
        check("lb1 `listing_asks` is every listing the gathering runs, in its "
              "order - the all-runners one only when a suite changed: %r"
              % ((asked, run, run_plain),),
              asked == run and "every" in asked and run_plain == [
                  c for _k, c in M.listing_asks(meta, ["src/a.py"])]
              and "every" not in run_plain and len(run_plain) == 1)

        del heard[:]
        seen = {"files": []}
        M.listings_in_background(tree, meta, changed, seen)()
        ahead = list(heard)
        facts = M.gather_facts(tree, meta, changed, seen=seen, sources=False)
        after = [c for c, _m in heard[len(ahead):] if c != "echo v1"]
        plain = M.gather_facts(tree, meta, changed, seen={"files": []},
                               sources=False)
        check("lb2 a head start runs each listing the gathering will ask once, "
              "off the caller's thread, and the gathering after the join runs "
              "none of them again and reads what it would have read: %r"
              % ((ahead, after),),
              sorted(c for c, _m in ahead) == sorted(asked)
              and not any(on_main for _c, on_main in ahead)
              and after == [] and facts == plain)

        del heard[:]
        fail_on_thread.add(asked[0])
        seen = {"files": []}
        M.listings_in_background(tree, meta, changed, seen)()
        kept = sorted(seen.get("listings") or {})
        facts = M.gather_facts(tree, meta, changed, seen=seen, sources=False)
        rerun = [c for c, on_main in heard if on_main and c != "echo v1"]
        fail_on_thread.clear()
        check("lb3 a listing whose thread raised is left out of `seen`, and the "
              "gathering runs that one itself and answers as with no head "
              "start: %r" % ((kept, rerun),),
              asked[0] not in kept and rerun == [asked[0]] and facts == plain)

        del heard[:]
        hold["stop"] = False
        seen = {"files": []}
        join = M.listings_in_background(tree, meta, ["src/a.py"], seen)
        started.wait(10)
        join(stop=True)
        check("lb4 `join(stop=True)` stops the listing it started - the listing "
              "saw its stop set - and keeps no answer: %r"
              % ((hold["stop"], seen.get("listings")),),
              started.is_set() and hold["stop"] is True
              and not seen.get("listings"))
    finally:
        M.run_listing = real
        hold["stop"] = None
        _harness.remove_tree(tree)


def _pids_in(path):
    """The pids one per line in `path`, or [] while it is not written yet."""
    try:
        with open(path) as fh:
            return [int(ln) for ln in fh.read().split() if ln.strip().isdigit()]
    except OSError:
        return []


def _interrupt_cases(check):
    """`af43`: an interrupt landing while a prefetch waits on its listings.
    Every listing runs in a session of its own, so the interrupt the terminal
    sends the caller's group never reaches one; the prefetch is what has to stop
    them. Each listing starts a background grandchild that would outlive a
    teardown of the shell alone, and a slow one, so a prefetch that waited the
    listings out reads as a late return rather than as a pass."""
    if not hasattr(os, "killpg"):
        _harness.skip(check, "af43 an interrupted prefetch stops every listing",
                      "posix", "no process groups or SIGINT delivery here")
        return
    import shutil
    import signal
    import tempfile
    import threading
    import time
    tree = tempfile.mkdtemp(prefix="affected-interrupt-")
    pid_file = os.path.join(tree, "grandchildren.pid")
    paths = ["docs/a.md", "src/a.py"]
    meta = {"phaseGate": {"derived": {"listing": {
        "related": "sleep 6 & echo $! >> %s; wait # {paths}"
                   % (shlex.quote(pid_file),)}}}}
    stop = threading.Event()

    def interrupt():
        # Sent once every listing has started its grandchild, so the case
        # judges a teardown of started groups and never a race with a start.
        deadline = time.time() + 5
        while not stop.is_set() and time.time() < deadline:
            if len(_pids_in(pid_file)) >= len(paths):
                break
            time.sleep(0.05)
        if not stop.is_set():
            os.kill(os.getpid(), signal.SIGINT)
    previous = signal.signal(signal.SIGINT, signal.default_int_handler)
    sender = threading.Thread(target=interrupt)
    raised, took = None, None
    try:
        started = time.time()
        try:
            sender.start()
            M.prefetch_listings(tree, meta, paths, {"files": []})
        except KeyboardInterrupt:
            raised = "KeyboardInterrupt"
        took = time.time() - started
        stop.set()
        sender.join()
        pids = _pids_in(pid_file)
        # The product's liveness rule through the deadline helper, as af38
        # judges its grandchild; each pid is waited for in turn, so a survivor
        # is reported after its own bound rather than a shared one.
        alive = [p for p in pids if not _harness.gone_within(p, 2)]
        check("af43 an interrupt during a prefetch stops every listing it "
              "started - no grandchild survives it - and the call gives the "
              "interrupt back near when it landed rather than when the "
              "listings would have ended: %r"
              % ((raised, round(took, 1), pids, alive),),
              raised == "KeyboardInterrupt" and len(pids) == len(paths)
              and not alive and took < 4)
    except KeyboardInterrupt:
        stop.set()
        check("af43 an interrupt during a prefetch stops every listing it "
              "started: the interrupt landed outside the prefetch", False)
    finally:
        stop.set()
        if sender.is_alive():
            sender.join()
        signal.signal(signal.SIGINT, previous)
        for pid in _pids_in(pid_file):
            try:
                os.kill(pid, signal.SIGKILL)
            except OSError:
                pass
        shutil.rmtree(tree, ignore_errors=True)


def _join_cases(check):
    """A declared entry spelled exactly as the plan's recorded subset spelling
    over a list of paths, and the affected steps spelled the same way, are one
    call over the union of their paths (`joined_steps`), the declared paths
    first. Anything else - another runner, a build key, the same runner with
    an option, a spelling borrowed from a sibling, the phase-gate arm - keeps
    the steps as they were. The joined step's name is written out here as a
    row on disk holds it, since that is the contract its readers parse."""
    union = getattr(M, "union_paths", None)
    joiner = getattr(M, "joined_steps", None)
    got = union(["tests/test_own.py", "tests/test_b.py"],
                ["tests/test_c.py", "tests/test_own.py", "tests/test_d.py",
                 "tests/test_c.py"]) if union else None
    check("af44 the union of the declared paths and the affected paths keeps "
          "the declared ones first and in their order, then each affected one "
          "not already there, so a suite present in both lists is passed "
          "once: %r" % (got,),
          got == ["tests/test_own.py", "tests/test_b.py", "tests/test_c.py",
                  "tests/test_d.py"])

    sweep = "python3 tools/sweep.py"
    meta = {"buildCommands": {"selftests": sweep, "lint": "true"},
            "phaseGate": {"derived": {"spelling": sweep + " {paths}"}}}
    phase = {"id": "P1", "tasks": []}
    own = sweep + " tests/test_own.py"
    related = ("affected/related: tests/test_other.py, tests/test_own.py",
               sweep + " tests/test_other.py tests/test_own.py")
    python = ("affected/python: tests/test_core.py",
              sweep + " tests/test_core.py")

    def join(commands, on_meta=meta, on_phase=phase):
        if joiner is None:
            return "no joined_steps", None
        return joiner(commands, on_phase, on_meta)

    joined, lines = join([(own, own), ("lint", "true"), related, python])
    check("af45 a declared entry in the recorded spelling and the affected "
          "steps in that spelling are ONE step at the declared entry's place: "
          "its name is the entry followed by each affected step's name, and "
          "its command passes the union once, the declared path first - a "
          "suite both lists hold is not passed twice; a line says what was "
          "joined: %r / %r" % (joined, lines),
          joined == [
              (own + " + affected/related: tests/test_other.py, "
                     "tests/test_own.py + affected/python: tests/test_core.py",
               sweep + " tests/test_own.py tests/test_other.py "
                       "tests/test_core.py"),
              ("lint", "true")]
          and isinstance(lines, list) and len(lines) == 1
          and own in lines[0] and "tests/test_core.py" in lines[0])

    two = sweep + " tests/test_two.py"
    first, _lines = join([(own, own), (two, two), python])
    check("af46 with two declared entries in the recorded spelling the affected "
          "steps join the FIRST one and the second stays as it was: %r"
          % (first,),
          first == [(own + " + affected/python: tests/test_core.py",
                     sweep + " tests/test_own.py tests/test_core.py"),
                    (two, two)])

    # THE OTHER DIRECTION: an "always join" or "join on the runner's name"
    # version passes af45. Each of these is not the recorded spelling over a
    # list of paths, so every step stays its own.
    keyed = dict(meta["buildCommands"], own=own)
    sibling = {"id": "P1", "tasks": [
        {"id": "P1.9", "tests": {"gate": ["sh tests/sib_test.sh"]}}]}
    shell = ("affected/related: tests/smoke_test.sh", "sh tests/smoke_test.sh")
    stays = [
        ("af47", "another runner", [("python3 tests/test_own.py",
                             "python3 tests/test_own.py"), related, python],
         meta, phase),
        ("af49", "a build key", [("own", own), related, python],
         dict(meta, buildCommands=keyed), phase),
        ("af50", "the same runner with an option",
         [(sweep + " --fast tests/test_own.py",
           sweep + " --fast tests/test_own.py"), related, python], meta, phase),
        ("af51", "a sibling's spelling, not the recorded one",
         [("sh tests/i18n_test.sh", "sh tests/i18n_test.sh"), shell],
         {"buildCommands": {}}, sibling),
        ("af52", "the phase-gate arm", [(own, own),
                                        ("affected/phase-gate: " + two, two)],
         meta, phase),
    ]
    for case_id, label, commands, on_meta, on_phase in stays:
        kept, said = join(commands, on_meta, on_phase)
        check("%s %s stays its own step beside the affected ones, and no line "
              "claims a join: %r / %r" % (case_id, label, kept, said),
              kept == commands and said == [])

    alone, said = join([(own, own), ("lint", "true")])
    check("af48 with no affected step the commands come back exactly as they "
          "went in, with no line: %r / %r" % (alone, said),
          alone == [(own, own), ("lint", "true")] and said == [])


def _bare_cases(check):
    """(bfs) The BARE FORM of the plan's recorded spelling - its `{paths}` word
    taken out and nothing else - is the runner called with no path, which runs
    every suite the spelling would run over any list. A base measured for one
    red suite of such an entry may run the spelling over that suite alone, so
    the predicate is exact: a path, an option, another runner, a placeholder
    that is not a word of its own or a tail left off is not the bare form."""
    bare = getattr(M, "is_bare_spelling", None)
    entry = getattr(M, "is_bare_entry", None)
    sweep = "python3 tools/sweep.py"
    spelling = sweep + " {paths}"
    tailed = "pytest {paths} -q"

    def ask(shape, command):
        return bare(shape, command) if bare else "no is_bare_spelling"

    got = [ask(spelling, sweep), ask(tailed, "pytest -q"),
           ask(spelling, "  python3   tools/sweep.py ")]
    check("bfs1 the recorded spelling with its placeholder word taken out is "
          "its bare form, a tail after the placeholder kept in place, and the "
          "command is read as shell words, not as text: %r" % (got,),
          got == [True, True, True])

    twins = [("a path", spelling, sweep + " tests/test_a.py"),
             ("an option", spelling, sweep + " --fast"),
             ("another runner", spelling, "python3 tools/other.py"),
             ("the tail left off", tailed, "pytest"),
             ("a spelling with no placeholder", sweep, sweep),
             ("a placeholder inside a word", "pytest --paths={paths}", "pytest"),
             ("two placeholders", spelling + " {paths}", sweep),
             ("a command that does not split", spelling, sweep + " '"),
             ("no command", spelling, None), ("no spelling", None, sweep)]
    said = [(label, ask(shape, command)) for label, shape, command in twins]
    check("bfs2 the twins: none of these is the bare form, so none is measured "
          "suite by suite: %r" % (said,),
          all(answer is False for _label, answer in said))

    meta = {"buildCommands": {"selftests": sweep, "lint": "true"},
            "phaseGate": {"derived": {"spelling": spelling}}}
    phase = {"id": "P1", "tasks": []}

    def ask_entry(name, on_meta=meta):
        return entry(name, phase, on_meta) if entry else "no is_bare_entry"

    got = [ask_entry(sweep), ask_entry("selftests")]
    refused = [ask_entry("lint"), ask_entry(sweep + " tests/test_a.py"),
               ask_entry(sweep, {"buildCommands": {}}),
               ask_entry(sweep, {"buildCommands": {"selftests": sweep},
                                 "phaseGate": {"derived": {"spelling": sweep}}})]
    sibling = {"id": "P1", "tasks": [
        {"id": "P1.9", "tests": {"gate": [sweep + " tests/test_sib.py"]}}]}
    borrowed = entry(sweep, sibling, {"buildCommands": {}}) if entry \
        else "no is_bare_entry"
    check("bfs3 a gate entry is the bare form when its command - a build key's "
          "or its own words - is the plan's RECORDED spelling with no path; an "
          "entry of another command, the spelling over a path, a plan that "
          "records no spelling with a placeholder, and a spelling borrowed "
          "from a sibling's path-scoped entry all answer no: %r / %r / %r"
          % (got, refused, borrowed),
          got == [True, True] and refused == [False, False, False, False]
          and borrowed is False)

    import _evidence_io
    arm = getattr(_evidence_io, "DERIVED_BASE_ARM", None)
    check("bfs4 no arm a task run's affected steps are named under is the arm a "
          "per-suite base step is named under, so no task run's step reads as "
          "a base measured suite by suite: %r / %r" % (arm, M.ARMS),
          isinstance(arm, str) and arm and arm not in M.ARMS)


def _selection_store_cases(check):
    """`afs`: what is kept of a selection under one key, and what is refused.
    The key is the caller's; this is the store behind it, in a scratch
    repository, so each case reads and writes real files."""
    import tempfile
    root = tempfile.mkdtemp(prefix="affected-store-")
    try:
        _harness.git(None, "init", "-q", root)
        answer = {"suites": [{"path": "tests/a.sh", "arm": "related"}],
                  "lines": ["x"], "widen": None}
        check("afs1 an answer written under a key is read back under that key, "
              "equal to what went in: %r" % (M.read_selection(root, "k1"),),
              M.write_selection(root, "k1", answer) is True
              and M.read_selection(root, "k1") == answer)
        check("afs2 ...and no other key reads it, and a missing key reads and "
              "writes nothing: %r"
              % ((M.read_selection(root, "k2"), M.read_selection(root, None),
                  M.write_selection(root, None, answer)),),
              M.read_selection(root, "k2") is None
              and M.read_selection(root, None) is None
              and M.write_selection(root, None, answer) is False)
        store = M.selection_store(root)
        check("afs3 the store is under git's own directory, so it is in no "
              "tree: %r" % (store,),
              store is not None
              and os.path.realpath(store).startswith(
                  os.path.realpath(os.path.join(root, ".git")) + os.sep)
              and not _harness.git(root, "status", "--porcelain", "-uall"))
        check("afs4 an answer JSON would not give back as it went in (a tuple "
              "reads back a list) is not kept: %r"
              % (M.write_selection(root, "k3", {"steps": [("a", "b")]}),),
              M.write_selection(root, "k3", {"steps": [("a", "b")]}) is False
              and M.read_selection(root, "k3") is None)
        path = M._selection_file(store, "k1")
        with open(path, "w") as fh:
            fh.write('{"version": 1, "key": "other", "answer": {}}')
        check("afs5 a file naming another key than the one asked is not the "
              "answer, and neither is one that does not parse: %r"
              % (M.read_selection(root, "k1"),),
              M.read_selection(root, "k1") is None)
        with open(path, "w") as fh:
            fh.write("{not json")
        check("afs6 ...a file that does not parse reads as nothing kept, never "
              "as an exception: %r" % (M.read_selection(root, "k1"),),
              M.read_selection(root, "k1") is None)
        for n in range(M.SELECTION_KEEP + 3):
            M.write_selection(root, "bound%d" % n, answer)
        held = [n for n in os.listdir(store) if n.endswith(".json")]
        check("afs7 the store keeps the newest SELECTION_KEEP answers and no "
              "more, and the newest is among them: %d / %r"
              % (len(held), M.read_selection(
                  root, "bound%d" % (M.SELECTION_KEEP + 2)) is not None),
              len(held) == M.SELECTION_KEEP
              and M.read_selection(
                  root, "bound%d" % (M.SELECTION_KEEP + 2)) == answer)
        # A writer killed between mkstemp and replace leaves its temp file; the
        # next write sweeps the stale ones and leaves a young one, which may be
        # a live writer's.
        stale = os.path.join(store, "tmpdead1.tmp")
        young = os.path.join(store, "tmplive2.tmp")
        other = os.path.join(store, "notes.txt")
        for path_ in (stale, young, other):
            with open(path_, "w") as fh:
                fh.write("x")
        long_ago = time.time() - 2 * M.SELECTION_TMP_STALE_SECONDS
        os.utime(stale, (long_ago, long_ago))
        os.utime(other, (long_ago, long_ago))
        M.write_selection(root, "tmpclean", answer)
        check("afs9 a stale temp file left by a killed writer is removed by "
              "the next write, while a young one, an old file that is no "
              "temp file and the kept answers are left: stale %r / young %r "
              "/ other %r / kept %r"
              % (os.path.exists(stale), os.path.exists(young),
                 os.path.exists(other),
                 M.read_selection(root, "tmpclean") is not None),
              not os.path.exists(stale) and os.path.exists(young)
              and os.path.exists(other)
              and M.read_selection(root, "tmpclean") == answer)
        plain = tempfile.mkdtemp(prefix="affected-store-plain-")
        try:
            check("afs8 a directory git cannot place keeps nothing and says so "
                  "by returning False: %r"
                  % ((M.selection_store(plain),
                      M.write_selection(plain, "k", answer)),),
                  M.write_selection(plain, "k", answer) is False
                  and M.read_selection(plain, "k") is None)
        finally:
            import shutil
            shutil.rmtree(plain, ignore_errors=True)
    finally:
        import shutil
        shutil.rmtree(root, ignore_errors=True)


def _kept_reading_cases(check):
    """`afm`: the per-file reading kept by content. Two asks over trees that
    differ in one file must select exactly what a cold ask does, and the
    second must read only the file that changed. Each ask is the whole
    gathering plus the selection, over a scratch repository, because the
    subject is the answer that comes back through the store."""
    import shutil
    import tempfile
    tree = tempfile.mkdtemp(prefix="affected-kept-")
    files = {
        "pkg/core.py": "import os\n",
        "pkg/other.py": "import json\n",
        "tests/test_direct.py": "import pkg.core\n",
        "tests/test_lint.py": ("import os\n"
                               "HERE = os.path.dirname(os.path.abspath("
                               "__file__))\n"
                               "def cases():\n"
                               "    return os.listdir(HERE)\n"),
        "tests/_lintlib.py": ("import os\n"
                              "def scan(root):\n"
                              "    return os.listdir(root)\n"),
        "tests/test_via.py": ("import os\n"
                              "import _lintlib\n"
                              "ROOT = os.path.join(os.path.dirname("
                              "os.path.abspath(__file__)), 'suites')\n"
                              "def cases():\n"
                              "    return _lintlib.scan(ROOT)\n"),
        "tests/suites/test_new.py": "x = 1\n",
    }
    changed = ["pkg/core.py", "tests/suites/test_new.py"]

    def write(rel, text):
        path = os.path.join(tree, *rel.split("/"))
        if not os.path.isdir(os.path.dirname(path)):
            os.makedirs(os.path.dirname(path))
        with open(path, "w") as fh:
            fh.write(text)

    def ask():
        """`(selection, cold selection over the same facts, paths parsed)`."""
        real = M._parse
        parsed = []

        def counted(path, source):
            parsed.append(path)
            return real(path, source)
        M._parse = counted
        try:
            facts = M.gather_facts(tree, {}, changed)
            got = M.select(changed, {}, facts)
        finally:
            M._parse = real
        bare = dict((k, v) for k, v in facts.items() if k == "pySources"
                    or not k.startswith("py"))
        return got, M.select(changed, {}, bare), sorted(set(parsed))

    try:
        _harness.git(None, "init", "-q", tree)
        for rel, text in files.items():
            write(rel, text)
        first, first_cold, first_parsed = ask()
        picked = sorted((s["path"], s["arm"]) for s in first["suites"])
        check("afm1 the cold ask reads every Python file and selects through "
              "all three arms - the importer of pkg/core.py and the two "
              "runners whose walks hold the new suite, one of them through a "
              "helper it calls: %r" % ((picked, len(first_parsed)),),
              first["widen"] is None and len(first_parsed) == len(files)
              and picked == [("tests/suites/test_new.py", "python"),
                             ("tests/test_direct.py", "python"),
                             ("tests/test_lint.py", "walk"),
                             ("tests/test_via.py", "walk")])

        write("pkg/other.py", "import json\nVALUE = 1\n")
        second, second_cold, second_parsed = ask()
        check("afm2 a second ask over a tree that differs in ONE file "
              "recomputes only that file - the others are read from what the "
              "first ask kept, by their content: parsed %r" % (second_parsed,),
              second_parsed == ["pkg/other.py"])
        check("afm3 ...and the selection it gives equals a cold ask's, whole: "
              "%r / %r" % (second, second_cold),
              second == second_cold and second == first)

        write("tests/_lintlib.py",
              "def scan(root):\n    return []\n")
        third, third_cold, third_parsed = ask()
        got = sorted(s["path"] for s in third["suites"] if s["arm"] == "walk")
        check("afm4 a file changed in place under the SAME path is read again, "
              "not served from what the path held before: the helper stopped "
              "walking, so the runner that reached its walk through it is no "
              "longer selected, exactly as a cold ask says: %r / %r"
              % (got, third_parsed),
              third == third_cold and got == ["tests/test_lint.py"]
              and "tests/_lintlib.py" in third_parsed)

        write("tests/_lintlib.py", files["tests/_lintlib.py"])
        write("tests/test_bad.py", "def (:\n")
        bad, bad_cold, _bad_parsed = ask()
        check("afm5 a file that does not parse is kept as one that does not, "
              "and the selection over it equals a cold ask's - it is selected "
              "for its unreadable imports and joins no runner's walk: %r"
              % ((sorted(s["path"] for s in bad["suites"]),),),
              bad == bad_cold and "tests/test_bad.py"
              in [s["path"] for s in bad["suites"]]
              and bad != first)
        again, _again_cold, again_parsed = ask()
        check("afm6 an ask over the tree it was just kept for reads nothing "
              "again: parsed %r" % (again_parsed,),
              again == bad and again_parsed == [])
        for n in range(M.SELECTION_KEEP + 3):
            M.write_selection(tree, "bound%d" % n, {"suites": [], "lines": [],
                                                    "widen": None})
        store = M.selection_store(tree)
        answers = [n for n in os.listdir(store) if n.endswith(".json")]
        after, _after_cold, after_parsed = ask()
        check("afm7 what is kept per file sits beside the kept selections but "
              "is none of them: a store written past its bound of answers "
              "still holds the answers' bound and still serves the per-file "
              "reading: %d answers, parsed %r" % (len(answers), after_parsed),
              len(answers) == M.SELECTION_KEEP and after == bad
              and after_parsed == [])
        write("tests/test_direct.py", "import pkg.other\n")
        moved, moved_cold, moved_parsed = ask()
        direct = [s["path"] for s in moved["suites"] if s["arm"] == "python"]
        check("afm8 a test that now imports another module is selected for the "
              "change to THAT module and no longer for pkg/core.py, as a cold "
              "ask says - what was kept for its path before is not served for "
              "its new text: %r / %r" % (direct, moved_parsed),
              moved == moved_cold and "tests/test_direct.py" not in direct
              and moved_parsed == ["tests/test_direct.py"])
        facts = M.gather_facts(tree, {}, changed)
        edited_sources = dict(facts["pySources"],
                              **{"tests/test_via.py": "x = 1\n"})
        served = M.select(changed, {}, dict(facts, pySources=edited_sources))
        measured = M.select(changed, {}, {"pySources": edited_sources})
        check("afm9 a reading gathered over one set of sources is never served "
              "for another: facts whose sources were edited after the "
              "gathering select exactly what a cold ask over them does, and "
              "the runner whose text was emptied is gone from them: %r"
              % ([s["path"] for s in served["suites"]],),
              served == measured and "tests/test_via.py"
              not in [s["path"] for s in served["suites"]]
              and "tests/test_via.py"
              in [s["path"] for s in M.select(changed, {}, facts)["suites"]])
        write("pkg/_lintlib.py", "x = 1\n")
        shared, shared_cold, _shared_parsed = ask()
        walked = sorted(s["path"] for s in shared["suites"]
                        if s["arm"] == "walk")
        check("afm10 a file that makes a stem ambiguous changes what the "
              "runners importing it by that stem read, though neither the "
              "runner nor the helper changed: the stem now names no module, "
              "and the runner that reached its walk through it is gone from "
              "the selection, as a cold ask says: %r" % (walked,),
              shared == shared_cold and walked == ["tests/test_lint.py"])
    finally:
        shutil.rmtree(tree, ignore_errors=True)


def _deferred_cases(check):
    """`defers_arms`, `defer_to_signoff` and `deferred`: a task whose gate runs
    a `tests.add` suite leaves every affected suite to the phase gate while
    the phase declares a gate entry, and a widening while the plan records the
    subset spelling; what is left is said once per arm. What the phase gate
    then owes is `deferred_owed` and `deferred_uncovered`."""
    own = ["python3 tools/sweep.py tests/test_a.py"]
    asked = [M.defers_arms(t, own) for t in (
        {"tests": {"mode": "tdd", "add": ["tests/test_a.py: the case"]}},
        {"tests": {"mode": "tdd", "add": ["src/a.py: not a suite"]}},
        {"tests": {"mode": "tdd", "add": ["tests/test_b.py: not in the gate"]}},
        {"tests": {"mode": "regression"}}, {"tests": {"add": []}},
        {"tests": {"add": ["n/a"]}}, {}, None)]
    check("afd1 only a task whose tests.add names a SUITE its own gate runs "
          "defers the arms - a non-test file, a suite the gate does not name, "
          "none, an empty list, an entry naming no file and no task keep them: "
          "%r" % (asked,),
          asked == [True, False, False, False, False, False, False, False])

    sweep = "python3 tools/sweep.py"
    meta = {"buildCommands": {"selftests": sweep, "lint": "true"},
            "phaseGate": {"derived": {"spelling": sweep + " {paths}"}}}
    bare_meta = {"buildCommands": {"selftests": sweep, "lint": "true"}}
    phase = {"id": "P1", "tasks": []}
    suites = [{"path": "tests/test_b.py", "arm": "related",
               "basis": "related: named by the listing `ls {paths}`"},
              {"path": "tests/test_c.py", "arm": "python",
               "basis": "python: its import closure reaches a.py"}]
    info = {"suites": list(suites), "widen": None, "lines": ["kept line"]}
    steps = [("affected/related: tests/test_b.py",
              sweep + " tests/test_b.py"),
             ("affected/python: tests/test_c.py", sweep + " tests/test_c.py")]

    def split(phase_steps, on_info=info, on_steps=steps, on_meta=meta):
        return M.defer_to_signoff(list(on_steps), dict(on_info), phase_steps,
                                  phase, on_meta)
    whole = split([("selftests", sweep), ("lint", "true")])
    narrow = split([("own", sweep + " tests/test_b.py"), ("lint", "true")])
    none = split([])
    check("afd2 under any phase gate holding an entry - the unscoped sweep, or "
          "one narrowed to another suite - every suite is deferred and nothing "
          "joins: what the phase gate runs is read at its own run, not here; "
          "a phase gate of no entry defers nothing: %r"
          % (((whole[0], whole[1].get("deferred")),
              (narrow[0], narrow[1].get("deferred")),
              (none[0], none[1].get("deferred"))),),
          whole[0] == [] and whole[1]["deferred"] == ["tests/test_b.py",
                                                      "tests/test_c.py"]
          and whole[1]["suites"] == []
          and narrow[0] == [] and narrow[1]["deferred"] == whole[1]["deferred"]
          and none[0] == steps and none[1] == info)

    widen = "unrecognised: no arm reads x.svg" + M.WIDENS
    w_info = {"suites": [], "widen": widen, "lines": ["kept line", widen]}
    w_narrow = split([("own", sweep + " tests/test_b.py")], w_info, [])
    w_unspelled = split([("selftests", sweep)], w_info, [], bare_meta)
    check("afd3 a widening is deferred while the plan records the subset "
          "spelling, whose bare form the phase gate's run runs: said once, "
          "without the widening clause, kept under deferredWiden; with no "
          "recorded spelling it widens as before: %r"
          % ((w_narrow[1], w_unspelled[1]),),
          w_narrow[1]["widen"] is None and w_narrow[1]["deferredWiden"] == widen
          and w_narrow[1]["lines"][0] == "kept line"
          and len(w_narrow[1]["lines"]) == 2
          and "x.svg" in w_narrow[1]["lines"][1]
          and "deferred to the phase gate" in w_narrow[1]["lines"][1]
          and not any(M.WIDENS in ln for ln in w_narrow[1]["lines"])
          and w_unspelled[1] == w_info)

    # ONE LINE PER ARM, whatever the count: a listing naming many suites once
    # printed a line per suite, each repeating the listing's command.
    many = [{"path": "tests/test_%02d.py" % i, "arm": "related",
             "basis": "related: named by the recorded listing `ls {paths}`"}
            for i in range(12)]
    many.append({"path": "tests/test_z.py", "arm": "python",
                 "basis": "python: its import closure reaches a.py"})
    out = M.deferred({"suites": many, "widen": None, "lines": ["kept line"]})
    said = out["lines"][1:]
    related = [ln for ln in said if "related" in ln]
    check("afd4 deferred suites are said in ONE line per arm - the count, the "
          "first paths, how many more, the first basis and its listing once, and "
          "where the whole list is - while the record keeps every path: %r"
          % (said,),
          len(out["lines"]) == 3 and len(said) == 2 and len(related) == 1
          and related[0].count("`ls {paths}`") == 1
          and "tests/test_00.py" in related[0]
          and "tests/test_11.py" not in related[0]
          and "12 suite" in related[0] and "more" in related[0]
          and "record lists every one under deferred" in related[0]
          and "tests/test_z.py" in said[1]
          and out["deferred"] == [x["path"] for x in many])
    # THE OVER-FIRE TWIN: nothing selected and nothing widened says nothing.
    quiet = M.deferred({"suites": [], "widen": None, "lines": []})
    check("afd5 a selection that named nothing and widened nothing defers "
          "nothing and adds no line: %r" % (quiet,),
          quiet["lines"] == [] and quiet["deferred"] == []
          and quiet["deferredWiden"] is None)
    # THE RUNNER IS ALSO A SUITE: the bare spelling covers a deferred list
    # holding the runner's own path, which a word-for-word comparison with
    # the suite paths taken out could never see.
    run = {"runId": "R1", "at": "2026-11-29T00:00:00Z", "status": "passed",
           "steps": [], "gateSource": "task"}
    owed = M.deferred_owed([{"id": "P1", "tasks": [
        {"id": "P1.1", "status": "done", "lastRun": dict(run, deferred=[
            "tools/sweep.py", "tests/test_b.py"])},
        {"id": "P1.2", "status": "done", "lastRun": dict(
            run, deferred=["tests/test_b.py"], deferredDropped=3)},
        {"id": "P1.3", "status": "cancelled", "lastRun": dict(
            run, deferred=["tests/test_x.py"], deferredWiden="unrecognised")},
        {"id": "P1.4", "status": "done", "lastRun": dict(run, status="odd")},
        {"id": "P1.5", "status": "done"}]}])
    covered = M.deferred_uncovered(owed, [("selftests", sweep)], phase, meta)
    partial = M.deferred_uncovered(
        owed, [("own", sweep + " tools/sweep.py tests/test_b.py")], phase, meta)
    check("afd6 what the phase gate owes is every non-cancelled task's "
          "deferred suites, once each with the tasks that deferred them, read "
          "through the records' one projection; a cut list, and a record that "
          "is not the record's shape, owe every suite; the bare spelling covers it all - the "
          "runner's own path included - while the spelling over the listed "
          "paths covers the paths and not the cut list's rest: owed=%r "
          "covered=%r partial=%r" % (owed, covered, partial),
          owed == {"suites": ["tools/sweep.py", "tests/test_b.py"],
                   "by": {"tools/sweep.py": ["P1.1"],
                          "tests/test_b.py": ["P1.1", "P1.2"]},
                   "widen": ["P1.2", "P1.4"]}
          and covered == {"suites": [], "widen": []}
          and partial == {"suites": [], "widen": ["P1.2", "P1.4"]})


    # A WHOLE LIST IS OWED BY NAME: a record listing more than MAX_PATHS
    # suites with no cut count is no widening, whatever its length; a record
    # an older build wrote with `deferredDropped` is still one.
    long_list = ["tests/test_w%02d.py" % i
                 for i in range(_evidence_io.MAX_PATHS + 1)]
    long_record = dict(run, deferred=list(long_list))
    whole = M.deferred_owed([{"id": "P1", "tasks": [
        {"id": "P1.1", "status": "done", "lastRun": long_record}]}])
    old = M.deferred_owed([{"id": "P1", "tasks": [
        {"id": "P1.1", "status": "done",
         "lastRun": dict(long_record, deferred=long_list[:_evidence_io.MAX_PATHS],
                         deferredDropped=1)}]}])
    check("afd7 a record listing MAX_PATHS+1 deferred suites owes "
          "each by name and no widening; the same record holding "
          "deferredDropped, as an older build wrote it, is still owed as a "
          "widening: whole=%r old=%r" % (whole, old),
          whole["suites"] == long_list and whole["widen"] == []
          and whole["by"] == dict((p, ["P1.1"]) for p in long_list)
          and old["widen"] == ["P1.1"]
          and old["suites"] == long_list[:_evidence_io.MAX_PATHS])


def _near_sources(importers):
    """`m.py` changed; each of `importers` imports it and has a suite; `j.py`
    imports the first importer, so `tests/test_j.py` is two imports away."""
    sources = {"m.py": "X = 1\n", "tests/test_m.py": "import m\n",
               "j.py": "import %s\n" % (importers[0],),
               "tests/test_j.py": "import j\n"}
    for name in importers:
        sources["%s.py" % (name,)] = "import m\n"
        sources["tests/test_%s.py" % (name,)] = "import %s\n" % (name,)
    return sources


def _near_run(sources, phase_steps=(("selftests", "python3 tools/sweep.py"),)):
    """What `run-test-gate.py`'s `affected_steps` does with a deferring task's
    selection over `sources` for a change to `m.py`: `(selection, steps,
    info)`."""
    sweep = "python3 tools/sweep.py"
    meta = {"buildCommands": {"selftests": sweep},
            "phaseGate": {"derived": {"spelling": sweep + " {paths}"}}}
    phase = {"id": "P1", "tasks": []}
    own = [sweep + " tests/test_new.py"]
    sel = M.select(["m.py"], meta, {"pySources": sources})
    info, far = sel, None
    if M.defers_everything(list(phase_steps), phase, meta):
        info, far = M.keep_near(sel)
    steps, info = M.steps_for(info, phase, meta, None, own)
    steps, info = M.defer_to_signoff(steps, info, list(phase_steps), phase,
                                     meta, far=far)
    return sel, steps, info


def _near_cases(check):
    """A deferring task still runs, in its own run, the suites one import from
    its change - the changed module's own and its direct importers' - and
    defers only the rest; past `NEAR_IMPORTER_SUITES_MAX` importer suites only
    the module's own suite stays."""
    sel, steps, info = _near_run(_near_sources(["i"]))
    ran = sorted(p for _n, c in steps for p in c.split() if p.startswith("tests/"))
    check("afn1 a deferring task changing m.py runs tests/test_m.py (its own "
          "suite) and tests/test_i.py (i.py imports m) early and defers "
          "tests/test_j.py, two imports away, the record naming all three: "
          "near=%r ran=%r deferred=%r" % (sel.get("near"), ran,
                                          info.get("deferred")),
          sel.get("near") == {"tests/test_m.py": "own",
                              "tests/test_i.py": "importer"}
          and ran == ["tests/test_i.py", "tests/test_m.py"]
          and info["deferred"] == ["tests/test_i.py", "tests/test_m.py",
                                   "tests/test_j.py"]
          and [s["path"] for s in info["suites"]]
          == ["tests/test_i.py", "tests/test_m.py"])

    names = ["i%d" % (n,) for n in range(M.NEAR_IMPORTER_SUITES_MAX + 1)]
    _sel, steps9, info9 = _near_run(_near_sources(names))
    ran9 = sorted(p for _n, c in steps9 for p in c.split()
                  if p.startswith("tests/"))
    bound = [ln for ln in info9["lines"] if "importing a changed module" in ln]
    check("afn2 nine importer suites, one past NEAR_IMPORTER_SUITES_MAX (%d), "
          "keep only m.py's own suite and one line counts the nine deferred: "
          "ran=%r bound=%r deferred=%d" % (M.NEAR_IMPORTER_SUITES_MAX, ran9,
                                           bound, len(info9["deferred"])),
          M.NEAR_IMPORTER_SUITES_MAX == 8 and ran9 == ["tests/test_m.py"]
          and len(bound) == 1 and bound[0].startswith("affected: 9 suite(s)")
          and sorted(info9["deferred"]) == sorted(
              ["tests/test_j.py", "tests/test_m.py"]
              + ["tests/test_%s.py" % n for n in names]))
    # THE QUIET TWIN: at the bound itself every importer suite still runs.
    _sel, steps8, info8 = _near_run(_near_sources(names[:-1]))
    ran8 = [p for _n, c in steps8 for p in c.split() if p.startswith("tests/")]
    check("afn3 eight importer suites - the bound itself - all run beside m.py's "
          "own, and no line says any was deferred: ran=%d deferred=%r"
          % (len(ran8), info8["deferred"]),
          len(ran8) == 9 and sorted(info8["deferred"]) == sorted(
              ran8 + ["tests/test_j.py"])
          and not any("importing a changed module" in ln
                      for ln in info8["lines"]))

    # A near suite is run here AND recorded as owed: the step that runs it
    # and the record's deferred set both name tests/test_m.py. THE QUIET
    # TWIN: the far suite is owed but never run here.
    _sel, steps_o, info_o = _near_run(
        {"m.py": "X = 1\n", "tests/test_m.py": "import m\n",
         "i.py": "import m\n", "j.py": "import i\n",
         "tests/test_j.py": "import j\n"})
    ran_o = [p for _n, c in steps_o for p in c.split() if p.startswith("tests/")]
    early = [ln for ln in info_o["lines"] if "one import from the change" in ln]
    check("afn7 keep_near's near suite tests/test_m.py is both in the steps run "
          "here and in what defer_to_signoff records as owed, while "
          "tests/test_j.py is owed only: ran=%r deferred=%r early=%r"
          % (ran_o, info_o["deferred"], early),
          ran_o == ["tests/test_m.py"]
          and info_o["deferred"] == ["tests/test_m.py", "tests/test_j.py"]
          and len(early) == 1 and "still owed to the phase gate" in early[0])

    sweep = "python3 tools/sweep.py"
    meta = {"buildCommands": {"selftests": sweep},
            "phaseGate": {"derived": {"spelling": sweep + " {paths}"}}}
    widen = "unrecognised: no arm reads x.svg" + M.WIDENS
    w_info = {"suites": [], "widen": widen, "lines": [widen],
              "near": {"tests/test_m.py": "own"}}
    whole = [M.defer_to_signoff([], dict(w_info), [("selftests", sweep)],
                                {"id": "P1"}, meta, far=far)
             for far in (None, [])]
    check("afn4 a widening is never near: under deferral it still defers whole, "
          "with or without a near split, and no step joins: %r" % (whole,),
          all(st == [] and got["deferredWiden"] == widen and got["widen"] is None
              and got["suites"] == [] for st, got in whole))

    built = []
    real = M.importer_map

    def counting(*args, **kw):
        built.append(1)
        return real(*args, **kw)
    M.importer_map = counting
    try:
        sources = _near_sources(["i"])
        sel = M.select(["m.py"], {}, {"pySources": sources})
        in_select = len(built)
        alone = M._python_arm(["m.py"], sources)
    finally:
        M.importer_map = real
    check("afn5 one importer map is built per selection, read by both the "
          "python arm and the near split, and the arm alone builds it itself: "
          "select=%d arm=%d" % (in_select, len(built) - in_select),
          in_select == 1 and len(built) == 2
          and sorted(alone) == ["tests/test_i.py", "tests/test_j.py",
                                "tests/test_m.py"])
    # A task that does not defer: its steps and suites are main's - every
    # python suite joins, nothing is deferred, whatever `near` says.
    _sel, plain_steps, plain = _near_run(_near_sources(["i"]), phase_steps=())
    plain_ran = sorted(p for _n, c in plain_steps for p in c.split()
                       if p.startswith("tests/"))
    check("afn6 a non-deferring selection is main's: all three python suites "
          "join its run and none is deferred: ran=%r deferred=%r"
          % (plain_ran, plain.get("deferred")),
          _suites(_sel) == [("tests/test_i.py", "python"),
                            ("tests/test_j.py", "python"),
                            ("tests/test_m.py", "python")]
          and plain_ran == ["tests/test_i.py", "tests/test_j.py",
                            "tests/test_m.py"]
          and "deferred" not in plain)


def _listed_near(changed, listed):
    """`select`'s answer for `changed` over `_near_sources(["i"])` when the
    plan records a related listing that names `listed`: the listing's arm
    runs first, so every suite it names carries the arm `related`."""
    facts = {"versionAnswer": "vitest/3.2.4", "pySources": _near_sources(["i"]),
             "related": {"command": "x", "exit": 0, "paths": list(listed)}}
    return M.select(changed, _meta(listing={"related": LISTING}), facts)


def _listed_near_cases(check):
    """`afl`: `near` is read over every selected suite whichever arm named
    it, so a recorded listing that names a changed module's own suite first
    still leaves that suite near and kept by `keep_near`."""
    sel = _listed_near(["m.py"], ["tests/test_m.py", "tests/test_i.py"])
    kept, far = M.keep_near(sel)
    check("afl1 under a related listing naming tests/test_m.py and "
          "tests/test_i.py, near is {own, importer} and keep_near keeps both: "
          "suites=%r near=%r kept=%r"
          % (_suites(sel), sel.get("near"), _suites(kept)),
          _suites(sel) == [("tests/test_m.py", "related"),
                           ("tests/test_i.py", "related"),
                           ("tests/test_j.py", "python")]
          and sel.get("near") == {"tests/test_m.py": "own",
                                  "tests/test_i.py": "importer"}
          and _suites(kept) == [("tests/test_m.py", "related"),
                                ("tests/test_i.py", "related")]
          and [s["path"] for s in far] == ["tests/test_j.py"])
    # THE QUIET TWINS: a suite only the listing names, two imports from the
    # change, is not near; and with no .py changed there is no importer map,
    # so `near` stays absent rather than empty-and-present.
    two = _listed_near(["m.py"], ["tests/test_j.py"])
    prose = _listed_near(["notes.md"], ["tests/test_m.py"])
    check("afl2 tests/test_j.py, named by the listing alone and two imports "
          "from m.py, is not near; a change to notes.md alone carries no near: "
          "two=%r/%r prose=%r/%r"
          % (_suites(two), two.get("near"), _suites(prose), prose.get("near")),
          ("tests/test_j.py", "related") in _suites(two)
          and two.get("near") == {"tests/test_m.py": "own",
                                  "tests/test_i.py": "importer"}
          and "tests/test_j.py" not in two["near"]
          and _suites(prose) == [("tests/test_m.py", "related")]
          and prose["widen"] is None and "near" not in prose)


def _stale_selection_cases(check):
    """`afv`: an answer kept at the store version before `near` covered every
    arm is not served, so the caller measures again and gets `near`."""
    import json
    import shutil
    import tempfile
    root = tempfile.mkdtemp(prefix="affected-stale-")
    try:
        _harness.git(None, "init", "-q", root)
        store = M.selection_store(root)
        os.makedirs(store, exist_ok=True)
        stale = {"suites": [{"path": "tests/test_m.py", "arm": "related",
                             "basis": "x"}], "widen": None, "lines": []}
        # The version literal is the one such an answer was kept under; it is
        # spelled out so this case does not move with the constant it tests.
        with open(M._selection_file(store, "k-old"), "w",
                  encoding="utf-8") as fh:
            json.dump({"version": 2, "key": "k-old", "answer": stale}, fh)
        held = M.read_selection(root, "k-old")
        answer = held if held is not None else _listed_near(
            ["m.py"], ["tests/test_m.py", "tests/test_i.py"])
        check("afv1 a selection kept at version 2 is not served; the answer "
              "measured instead carries near: held=%r near=%r"
              % (held, answer.get("near")),
              held is None and M._SELECTION_VERSION != 2
              and answer.get("near") == {"tests/test_m.py": "own",
                                         "tests/test_i.py": "importer"})
    finally:
        shutil.rmtree(root, ignore_errors=True)


def _whole_run_cases(check):
    """`afw`: a suite an entry of the task's own gate runs only in part is not
    a suite that entry runs - `keep_named` still adds it whole - while one an
    entry runs whole, over its own path or a list holding it, joins no second
    step (`run_whole`, `left_to_run`)."""
    pytest = "python3 -m pytest"
    meta = {"buildCommands": {},
            "phaseGate": {"derived": {"spelling": pytest + " {paths}"}}}
    phase = {"id": "P1", "tasks": []}
    info = {"suites": [], "widen": None, "lines": []}

    def named(entry, spelling_meta=meta):
        steps, out = M.keep_named([], dict(info), (), ["tests/test_x.py"],
                                  phase, spelling_meta, ".", [entry])
        return [c for _n, c in steps], out.get("taskGateRequired")
    sweep = "python3 tools/sweep.py"
    sweep_meta = {"buildCommands": {},
                  "phaseGate": {"derived": {"spelling": sweep + " {paths}"}}}
    part = [named(pytest + " tests/test_x.py::test_one"),
            named(pytest + " tests/test_x.py -k one"),
            named(sweep + " tests/test_x.py --block b1", sweep_meta)]
    check("afw1 a required suite the task's own entry runs only in part - a "
          "node id, `-k`, a sweep's `--block` - is added as a whole-suite "
          "step of its own: %r" % (part,),
          part == [([pytest + " tests/test_x.py"], ["tests/test_x.py"]),
                   ([pytest + " tests/test_x.py"], ["tests/test_x.py"]),
                   ([sweep + " tests/test_x.py"], ["tests/test_x.py"])])
    whole = [named(pytest + " tests/test_x.py"),
             named(pytest + " tests/test_a.py tests/test_x.py"),
             named(sweep + " tests/test_x.py", sweep_meta)]
    check("afw2 ...while one an entry runs whole - over its own path, or a "
          "list holding it - joins no second step: %r" % (whole,),
          whole == [([], None), ([], None), ([], None)])
    # The program a sweep is run as is not one of the paths it is handed: an
    # entry sweeping another suite does not run the sweep's own cases.
    walked = M.run_whole(["tools/sweep.py"], phase, sweep_meta, ".",
                         [sweep + " tests/test_own.py"])
    check("afw3 an entry handing the sweep another suite does not run the "
          "sweep's own file whole: %r" % (walked,), walked == set())

    # NO SPELLING TO ASK: a suite the gate names is not read as run, so the
    # selection still picks the edited suite and, with no command to run it
    # under, widens to the phase gate - where it runs or is owed - rather
    # than leaving it out.
    entry = pytest + " tests/test_x.py::test_one"
    unasked = M.run_whole(["tests/test_x.py"], phase, {}, ".", [entry])
    picked = M.select(["tests/test_x.py"], {},
                      {"pySources": {"tests/test_x.py": "pass\n"}},
                      exclude=unasked)
    _steps, spelled = M.steps_for(picked, phase, {}, ".", [entry])
    check("afw4 with no spelling a suite the entry names is not read as run: "
          "the edited suite is selected and the selection widens to the phase "
          "gate rather than dropping it: %r" % ((unasked, spelled),),
          unasked == set()
          and [s.get("path") for s in picked.get("suites") or []]
          == ["tests/test_x.py"]
          and spelled.get("widen") is not None)


def _named_callee(call):
    """The name a call is made through - `f(...)` or `mod.f(...)` - or None."""
    func = call.func
    return func.id if isinstance(func, ast.Name) else getattr(func, "attr", None)


def exclusion_misuses(source):
    """`(misuses, seen)` - each `exclude=` keyword in `source` handed the
    paths a gate NAMES (`_affected_tests.gate_named_paths`) as the set it
    already runs, directly or through a name bound to that call in the same
    scope, as `"<line>: <text>"`; `seen` counts every `exclude=` keyword
    read, so a scan that read none is told from a clean one. Only
    `run_whole` answers "does the gate already run this suite"; a node id or
    a `-k` entry names a suite it runs in part."""
    tree = ast.parse(source)
    misuses, seen = [], 0
    scopes = [tree] + [n for n in ast.walk(tree)
                       if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
    for scope in scopes:
        body = list(ast.walk(scope)) if scope is tree else [
            n for stmt in scope.body for n in ast.walk(stmt)]
        named = set()
        for node in body:
            if isinstance(node, ast.Assign) and isinstance(node.value, ast.Call) \
                    and _named_callee(node.value) == "gate_named_paths":
                named.update(t.id for t in node.targets
                             if isinstance(t, ast.Name))
        for node in body:
            if not isinstance(node, ast.Call):
                continue
            for kw in node.keywords:
                if kw.arg != "exclude":
                    continue
                if scope is tree:
                    seen += 1
                value = kw.value
                if (isinstance(value, ast.Call)
                        and _named_callee(value) == "gate_named_paths") \
                        or (isinstance(value, ast.Name) and value.id in named):
                    misuses.append("%d: exclude=%s" % (
                        node.lineno, ast.dump(value)[:80]))
    return sorted(set(misuses)), seen


def _exclusion_lint_cases(check):
    """`afx`: no script hands `exclude=` the paths a gate names
    (`exclusion_misuses`), over every `.py` under `scripts/` and `hooks/`,
    and the reading tells a misuse from the one sanctioned spelling."""
    misuses, seen, files = [], 0, 0
    for root in (_output.SCRIPTS_DIR, _output.HOOKS_DIR):
        for _rel, path in _output.py_files(root):
            with open(path, encoding="utf-8") as fh:
                found, count = exclusion_misuses(fh.read())
            files += 1
            seen += count
            misuses += ["%s:%s" % (os.path.basename(path), m) for m in found]
    check("afx1 no script hands a selection's exclude= the paths a gate names "
          "as the suites it runs - run_whole is the one answer - and the scan "
          "read the exclude= calls it judges: files=%d exclude-calls=%d "
          "misuses=%r" % (files, seen, misuses),
          files > 0 and seen >= 2 and misuses == [])
    bad_direct = ("def f(n):\n"
                  "    return select(c, m, f, exclude=A.gate_named_paths(n))\n")
    bad_bound = ("def f(n):\n    own = gate_named_paths(n)\n"
                 "    return select(c, m, f, exclude=own)\n")
    good = ("def f(n):\n"
            "    own = A.run_whole(A.gate_named_paths(n), p, m, t, n)\n"
            "    return select(c, m, f, exclude=own)\n")
    read = [exclusion_misuses(src)[0] for src in (bad_direct, bad_bound, good)]
    check("afx2 ...a gate's named paths handed to exclude= directly or through "
          "a name are each a misuse, and run_whole's answer over them is not: "
          "%r" % (read,),
          len(read[0]) == 1 and len(read[1]) == 1 and read[2] == [])


def _reader_owed_cases(check):
    """`afr`: `answer_readers` owes a reader suite nothing in the run answers
    to the phase gate when the run defers its selection, joins it to the run
    when it does not, and leaves one the selection kept, one already
    deferred and one the task's entry runs whole as it was."""
    sweep = "python3 tools/sweep.py"
    meta = {"buildCommands": {},
            "phaseGate": {"derived": {"spelling": sweep + " {paths}"}}}
    phase = {"id": "P1", "tasks": []}
    own = [sweep + " tests/test_foo.py"]
    lint = "tests/test_lint_foo.py"

    def empty():
        return {"suites": [], "widen": None, "lines": []}

    def ask(info, defer=True, entries=own, on_meta=meta):
        return M.answer_readers([], info, [lint], phase, on_meta, ".",
                                entries, defer)
    steps, bare = ask(empty())
    check("afr1 a reader suite no arm selected and the task's entry does not "
          "run is listed under deferred when the run defers its selection, "
          "with a line naming it, and joins no step: %r" % ((steps, bare),),
          steps == [] and bare.get(_evidence_io.DEFERRED_KEY) == [lint]
          and any(lint in ln and "deferred" in ln
                  for ln in bare.get("lines") or []))
    _steps, held = ask(dict(empty(), deferred=["tests/test_b.py"]))
    check("afr2 ...beside what the run already deferred, kept first: %r"
          % (held.get(_evidence_io.DEFERRED_KEY),),
          held.get(_evidence_io.DEFERRED_KEY) == ["tests/test_b.py", lint])
    kept = dict(empty(), suites=[{"path": lint, "arm": "python", "basis": "b"}])
    deferred = dict(empty(), deferred=[lint])
    ran = [ask(kept), ask(deferred), ask(empty(), entries=[sweep + " " + lint]),
           ask(empty(), defer=False, entries=[sweep + " " + lint])]
    check("afr3 ...while a reader the selection kept, one already deferred, "
          "and one the task's entry runs whole come back as handed in: %r"
          % (ran,),
          ran == [([], kept), ([], deferred), ([], empty()), ([], empty())])
    joined, info = ask(empty(), defer=False)
    check("afr4 a run that defers nothing runs the reader as a step of its "
          "own and owes none: %r" % ((joined, info),),
          joined == [("affected/walk: " + lint, sweep + " " + lint)]
          and [s.get("path") for s in info.get("suites")] == [lint]
          and _evidence_io.DEFERRED_KEY not in info)
    steps, none = ask(empty(), defer=False, on_meta={})
    check("afr5 with no spelling to run it under, the reader is owed rather "
          "than read as run, and the line says why: %r" % ((steps, none),),
          steps == [] and none.get(_evidence_io.DEFERRED_KEY) == [lint]
          and any("no path-scoped spelling" in ln
                  for ln in none.get("lines") or []))


def _named_support_cases(check):
    """`afi`: a module imported through `importlib.import_module` or
    `__import__` by a literal is reached; a changed test-support helper whose
    importers reach a test, and a changed fixture a source names, select what
    leans on them instead of widening, while one the arms cannot name still
    widens."""
    sources = {
        "pkg/core.py": "X = 1\n",
        "tests/test_dyn.py": ("import importlib\n"
                              "M = importlib.import_module('pkg.core')\n"),
        "tests/test_dunder.py": "M = __import__('core')\n",
        "tests/test_computed.py": ("import importlib\n"
                                   "core = 'pkg.other'\n"
                                   "M = importlib.import_module(core)\n"),
        "tests/test_near.py": ("import importlib\n"
                               "M = importlib.import_module('pkg.coreish')\n"),
    }
    got = sorted(p for p, _a in _suites(M.select(["pkg/core.py"], {},
                                                 {"pySources": sources})))
    check("afi1 a module named by a literal to importlib.import_module or "
          "__import__ is imported, and a computed name or another module's "
          "literal imports nothing of it: %r" % (got,),
          got == ["tests/test_dunder.py", "tests/test_dyn.py"])

    support = {
        "tests/_helper.py": "import os\n",
        "tests/test_uses.py": "import _helper\n",
        "tests/test_other.py": "import os\n",
        "tests/_orphan.py": "import os\n",
        "tests/_runs.py": ("import os\n\n\nif __name__ == '__main__':\n"
                           "    raise SystemExit(0)\n"),
        "tests/test_runs.py": "import _runs\n",
        "tests/conftest.py": "import os\n",
        "tests/test_conf.py": "import conftest\n",
        "tests/test_opens.py": ("def load(name):\n    return open(name)\n\n\n"
                                "DATA = load('data.json')\n"),
        "tests/_fx.py": "PATH = 'fixtures/deep.json'\n",
        "tests/test_fx.py": "import _fx\n",
        "tests/test_elsewhere.py": "X = open('other/only.json')\n",
        "tests/test_tail.py": "X = open('xata.json')\n",
    }

    def ask(paths, meta=None, facts=None):
        res = M.select(paths, meta or {}, dict({"pySources": support},
                                                **(facts or {})))
        return sorted(p for p, _a in _suites(res)), res["widen"]
    helper = ask(["tests/_helper.py"])
    check("afi2 a changed test-support helper the suites import selects the "
          "tests its importers reach and does not widen: %r" % (helper,),
          helper == (["tests/test_uses.py"], None))
    data = ask(["tests/fixtures/data.json"])
    deep = ask(["tests/fixtures/deep.json"])
    check("afi3 a changed fixture selects the test naming it in a string, and "
          "the tests importing a module that names it, and does not widen: "
          "%r / %r" % (data, deep),
          data == (["tests/test_opens.py"], None)
          and deep == (["tests/test_fx.py"], None))
    listed = ask(["tests/_helper.py"],
                 meta={"phaseGate": {"derived": {
                     "listing": {"all": "runner --list-all"}}}},
                 facts={"all": {"command": "runner --list-all", "exit": 0,
                                "paths": ["tests/_helper.py"]}})
    still = [ask([p]) for p in ("tests/conftest.py", "tests/_orphan.py",
                                "tests/_runs.py",
                                "tests/fixtures/none.json",
                                "tests/fixtures/ata.json",
                                "tests/fixtures/only.json")]
    check("afi4 THE PAIR: a conftest.py, a helper no test reaches, a helper "
          "that runs as a program or that the all-runners listing names (its "
          "own cases), a fixture nothing names, one whose name only ends "
          "another string's and one a string names under another directory "
          "each still widen: "
          "%r / %r" % (listed, still),
          all(suites == [] and widen is not None
              for suites, widen in [listed] + still))
    gone = M.select(["tests/_helper.py"], {},
                    {"pySources": support, "absent": ["tests/_helper.py"]})
    check("afi5 ...and so does a helper the change deletes, whose importers "
          "read it at HEAD: %r" % (gone["widen"],),
          gone["widen"] is not None and "test support" in gone["widen"])

    # A helper is settled only when every file above it a runner may collect
    # is one the python arm selects: a file not named as a test that nothing
    # imports, or that the all-runners listing names, keeps the widening.
    above = {
        "tests/_shared.py": "import os\n",
        "tests/test_a.py": "import _shared\n",
        "tests/check_more.py": "import _shared\n",
        "tests/_solo.py": "import os\n",
        "tests/solo_test.py": "import _solo\n",
        "tests/_deep.py": "import os\n",
        "tests/_mid.py": "import _deep\n",
        "tests/test_mid.py": "import _mid\n",
        "tests/_lh.py": "import os\n",
        "tests/test_lh.py": "import _lh\n",
        "tests/check_lh.py": "import _lh\n",
        "tests/test_checks.py": "import check_lh\n",
    }

    def ask_above(path, listing=None):
        meta, facts = {}, {"pySources": above}
        if listing is not None:
            meta = {"phaseGate": {"derived": {
                "listing": {"all": "runner --list-all"}}}}
            facts["all"] = {"command": "runner --list-all", "exit": 0,
                            "paths": listing}
        res = M.select([path], meta, facts)
        return sorted(p for p, _a in _suites(res)), res["widen"]
    unlisted = ask_above("tests/_shared.py")
    named = ask_above("tests/_lh.py", ["tests/test_lh.py", "tests/check_lh.py",
                                       "tests/test_checks.py"])
    check("afi6 a helper a file not named as a test also imports - one nothing "
          "imports, with no all-runners listing to ask, or one the listing "
          "names though a test imports it too - still widens, since the python "
          "arm does not select that file: %r / %r" % (unlisted, named),
          unlisted[1] is not None and named[1] is not None)
    ruled = ask_above("tests/_shared.py", ["tests/test_a.py"])
    solo = ask_above("tests/_solo.py")
    deep = ask_above("tests/_deep.py")
    check("afi7 THE TWIN: the same helper is settled when the listing answers "
          "and does not name that file; a helper only a `*_test.py` imports "
          "selects it and is settled; and one reached through a helper that a "
          "test imports is settled: %r / %r / %r" % (ruled, solo, deep),
          ruled == (["tests/test_a.py"], None)
          and solo == (["tests/solo_test.py"], None)
          and deep == (["tests/test_mid.py"], None))


def _selftest():
    def body(check):
        _named_support_cases(check)
        _whole_run_cases(check)
        _reader_owed_cases(check)
        _exclusion_lint_cases(check)
        _cases(check)
        _deferred_cases(check)
        _near_cases(check)
        _listed_near_cases(check)
        _stale_selection_cases(check)
        _join_cases(check)
        _bare_cases(check)
        _gather_cases(check)
        _background_cases(check)
        _selection_store_cases(check)
        _kept_reading_cases(check)
        _interrupt_cases(check)
    return _harness.run(body)


if __name__ == "__main__":
    safe_stdio()
    if "--selftest" in sys.argv[1:]:
        raise SystemExit(_selftest())
    sys.stderr.write("usage: test__affected_tests.py --selftest\n")
    raise SystemExit(2)
