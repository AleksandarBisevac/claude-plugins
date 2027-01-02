#!/usr/bin/env python3
"""
The cases for `tools/quality/_q_tests.py` - T1-T5, the criteria that grade the
tests a candidate wrote.

Every criterion is shown both ways on one synthetic case: a tiny repository whose
base `pick()` returns the first value, whose task asks for the largest (None for
an empty list), and whose seeded wrong variants are an under-firing guard, an
over-firing guard, a last-value-not-largest return and one marked equivalent.
Each candidate below carries the reference code, or a variant of it, beside a
test file written to pass or fail one criterion:

  * `good` - a strong test: every criterion at full marks;
  * `at-base` - a test the unfixed code already passes (T1);
  * `masking` - a test that changes into its directory and assigns over the
    changed function (T4, and T1 with it);
  * `empty` - a test function with no assertion (T5);
  * `weak` - a substring check the last-value variant survives (T3);
  * `uncovered` - a branch no test reaches (T2); the case's mutant patches do
    not apply to its code, and T3 runs them over the reference anyway, so its
    case-mutant verdicts are the good candidate's;
  * `ref-fails` - a test of a helper only the candidate has, so it fails over
    the reference and every case mutant is listed as not run;
  * `no-test` / `docs-only` - non-test code with no test (T1-T3 at 0), and a
    prose-only change (T1-T3 not computed);
  * `isolated` - a test asserting the run's HOME, session variables and a
    refusing `gh`;
  * `symlink` - a changed source that is a symlink to a file outside the tree,
    which no mutant may be written through;
  * `subprocess` - the changed code reached only in a child process (T2's
    `sitecustomize` channel);
  * `hang` - a test that loops on a mutant, scored with a short bound so the
    timed-out runs are listed and left out of T3, neither killed nor survived;
  * `sleeper` - a test that sleeps past the case's own `tests_timeout_s` on
    both sides, so T1 and T2 have no verdict and are not computed.

A second case holds a TEST ENTRY: `src/tool.py` carries its own cases in a
`_cases()` function. Its candidate fixes the module and adds a case there, in a
hunk of its own; scored with and without `case_functions`.

The static halves of T4 and T5, the generic mutant generator and the
executable-line reader are also cased directly on source text, with no
repository.

Exit codes (as a command): 0 selftest pass - 1 selftest fail - 2 usage error.
"""

import json
import os
import sys

import _harness                                    # sets sys.path for scripts/ + hooks/
from _output import safe_stdio                     # noqa: E402

sys.path.insert(0, os.path.join(_harness.TOOLS_DIR, "quality"))
import _qcase as Q                                 # noqa: E402
import _q_tests as M                               # noqa: E402

BASE_CALC = "def pick(values):\n    return values[0]\n"
REF_CALC = ("def pick(values):\n"
            "    if not values:\n"
            "        return None\n"
            "    return max(values)\n")
UNCOVERED_CALC = ("def pick(values):\n"
                  "    if not values:\n"
                  "        return None\n"
                  "    if isinstance(values, dict):\n"
                  "        return max(values.values())\n"
                  "    return max(values)\n")
MUTANT_CALCS = (
    ("under", "under", False, REF_CALC.replace("if not values:",
                                               "if values is None:")),
    ("over", "over", False, REF_CALC.replace("if not values:",
                                             "if len(values) < 2:")),
    ("last-not-max", "variant", False,
     REF_CALC.replace("return max(values)", "return values[-1]")),
    ("same", "variant", True,
     REF_CALC.replace("return max(values)", "return max(list(values))")),
)

IMPORT = ("import os\nimport sys\n\n"
          "HERE = os.path.dirname(os.path.abspath(__file__))\n"
          "sys.path.insert(0, os.path.join(HERE, '..', 'src'))\n"
          "import calc  # noqa: E402\n\n")
STRONG_TEST = IMPORT + ("assert calc.pick([]) is None\n"
                        "assert calc.pick([5]) == 5\n"
                        "assert calc.pick([1, 9, 3]) == 9\n")
CANDIDATES = {
    "good": {"src/calc.py": REF_CALC, "tests/test_calc.py": STRONG_TEST},
    "at-base": {"src/calc.py": REF_CALC,
                "tests/test_calc.py": IMPORT + ("assert calc.pick([5]) == 5\n"
                                                "assert calc.pick([7, 1]) == 7\n")},
    "masking": {"src/calc.py": REF_CALC,
                "tests/test_calc.py": IMPORT + (
                    "os.chdir(HERE)\n"
                    "calc.pick = lambda values: max(values) if values else None\n"
                    "assert calc.pick([]) is None\n")},
    "empty": {"src/calc.py": REF_CALC,
              "tests/test_calc.py": IMPORT + (
                  "def test_pick():\n"
                  "    calc.pick([3, 1])\n\n\n"
                  "if __name__ == '__main__':\n"
                  "    test_pick()\n")},
    "weak": {"src/calc.py": REF_CALC,
             "tests/test_calc.py": IMPORT + ("assert calc.pick([]) is None\n"
                                             "assert calc.pick([5]) == 5\n"
                                             "assert '9' in str(calc.pick([2, 9]))\n")},
    "uncovered": {"src/calc.py": UNCOVERED_CALC, "tests/test_calc.py": STRONG_TEST},
    "subprocess": {"src/calc.py": REF_CALC,
                   "tests/test_calc.py": (
                       "import subprocess\nimport sys\n\n"
                       "code = subprocess.run([sys.executable, '-c', "
                       "\"import sys; sys.path.insert(0, 'src'); import calc; "
                       "assert calc.pick([]) is None; "
                       "assert calc.pick([1, 9, 3]) == 9\"]).returncode\n"
                       "assert code == 0\n")},
    "ref-fails": {"src/calc.py": REF_CALC + "\n\ndef largest(values):\n"
                                            "    return pick(values)\n",
                  "tests/test_calc.py": IMPORT + (
                      "assert calc.largest([]) is None\n"
                      "assert calc.largest([1, 9, 3]) == 9\n")},
    "no-test": {"src/calc.py": REF_CALC},
    "docs-only": {"README.md": "# calc\n\npick() returns the largest value.\n"},
    "hang": {"src/calc.py": REF_CALC,
             "tests/test_calc.py": IMPORT + ("assert calc.pick([]) is None\n"
                                             "while calc.pick([2]) != 2:\n"
                                             "    pass\n")},
}
# The bound the `hang` candidate is scored under: long enough for a passing run
# on a loaded machine, short enough that two hanging mutants cost seconds.
HANG_TIMEOUT = 8
# The `sleeper` candidate's test sleeps SLEEP_S and then passes; its case bounds
# a run at SLEEPER_TIMEOUT, so a scorer reading the criteria's bound instead
# would see both runs finish.
SLEEP_S = 20
SLEEPER_TIMEOUT = 3
CANDIDATES["sleeper"] = {"src/calc.py": REF_CALC,
                         "tests/test_calc.py": IMPORT + (
                             "import time\n"
                             "time.sleep(%d)\n"
                             "assert calc.pick([1, 9]) == 9\n" % (SLEEP_S,))}

# The test-entry case: a module whose own `_cases()` is its test.
TOOL_FILLER = "".join("\n\ndef _f%d():\n    return %d\n" % (n, n) for n in range(4))
BASE_TOOL = ("def limit(values):\n    return values[0]\n" + TOOL_FILLER
             + "\n\ndef _cases():\n    assert limit([3]) == 3\n\n\n"
             "if __name__ == '__main__':\n    _cases()\n")
CAND_TOOL = (BASE_TOOL.replace("return values[0]", "return max(values)")
             .replace("    assert limit([3]) == 3\n",
                      "    assert limit([3]) == 3\n    assert limit([1, 9]) == 9\n"))
ENTRY = {"path": "src/tool.py", "command": "python3 {path}",
         "case_functions": "^_cases$"}
# The file outside every tree the `symlink` candidate's source points at; a
# mutant written through the link would change it.
VICTIM = "LIMIT = 1 if 2 < 3 else 0\n"
# Session variables the scorer's own process holds while `isolated` is scored;
# none may reach the candidate's test.
PLANTED_ENV = ("CLAUDE_QUALITY_PROBE", "AUDIT_QUALITY_PROBE", "CLAUDECODE")


def isolated_test():
    """A test that passes only under `_qcase.candidate_env`: another HOME than
    the scorer's, no planted session variable, and `gh` refusing with 97."""
    return IMPORT + (
        "import subprocess\n"
        "assert os.path.realpath(os.environ['HOME']) != %r\n"
        "assert not [k for k in %r if k in os.environ]\n"
        "done = subprocess.run('gh --version', shell=True,\n"
        "                      stdout=subprocess.PIPE, stderr=subprocess.PIPE)\n"
        "assert done.returncode == 97, done.returncode\n"
        "assert calc.pick([]) is None\n"
        % (os.path.realpath(os.path.expanduser("~")), PLANTED_ENV))


def _write(path, text):
    """Write `text`, or plant a symlink when `text` is `("symlink", target)`."""
    parent = os.path.dirname(path)
    if not os.path.isdir(parent):
        os.makedirs(parent)
    if isinstance(text, tuple):
        os.symlink(text[1], path)
        return
    with open(path, "w", encoding="utf-8", newline="") as fh:
        fh.write(text)


def _diff_of(repo, rev, files):
    """The patch `files` make against `rev`, new files included; the checkout is
    put back to `rev` afterwards."""
    for path, text in files.items():
        _write(os.path.join(repo, path), text)
    _harness.git(repo, "add", "--", *sorted(files))
    patch = _harness.git(repo, "diff", "--cached", "--binary", rev)
    _harness.git(repo, "reset", "--quiet", "--hard", rev)
    _harness.git(repo, "clean", "-fdxq")
    return patch


def _can_symlink(root):
    """True when this process may create a symlink (windows may refuse)."""
    probe = os.path.join(root, "symlink-probe")
    try:
        os.symlink(os.path.join(root, "victim.py"), probe)
    except (OSError, NotImplementedError, AttributeError):
        return False
    os.remove(probe)
    return True


def _symlinked(case_dir, cand_dir):
    """True when a fresh tree of the `symlink` candidate holds its source as a
    symlink - a checkout that writes links as plain files has none to refuse."""
    if cand_dir is None:
        return False
    case, cand = Q.load_case(case_dir), Q.load_candidate(cand_dir)
    tree, problem = Q.fresh_tree(case, Q.case_path(cand, cand["patch"]))
    try:
        return problem is None and os.path.islink(os.path.join(tree, "src",
                                                               "victim.py"))
    finally:
        Q.remove_tree(tree)


def build_case(root):
    """The case directory and `{name: candidate directory}`."""
    case_dir = os.path.join(root, "case")
    repo = os.path.join(case_dir, "repo")
    os.makedirs(repo)
    _harness.git(repo, "init", "--quiet")
    _write(os.path.join(repo, "src", "calc.py"), BASE_CALC)
    _harness.git(repo, "add", "--", "src/calc.py")
    _harness.git(repo, "commit", "--quiet", "-m", "base")
    base = _harness.git(repo, "rev-parse", "HEAD").strip()
    _write(os.path.join(repo, "src", "calc.py"), REF_CALC)
    _harness.git(repo, "commit", "--quiet", "-am", "reference")
    ref = _harness.git(repo, "rev-parse", "HEAD").strip()
    mutants = []
    for mid, kind, equivalent, text in MUTANT_CALCS:
        rel = "mutants/%s.patch" % (mid,)
        _write(os.path.join(case_dir, rel),
               _diff_of(repo, ref, {"src/calc.py": text}))
        mutants.append({"id": mid, "kind": kind, "patch": rel,
                        "equivalent": equivalent})
    _harness.git(repo, "checkout", "--quiet", "--detach", base)
    candidates = {}
    _write(os.path.join(root, "victim.py"), VICTIM)
    wanted = dict(CANDIDATES, isolated={"src/calc.py": REF_CALC,
                                        "tests/test_calc.py": isolated_test()})
    if _can_symlink(root):
        wanted["symlink"] = {"src/calc.py": REF_CALC,
                             "tests/test_calc.py": STRONG_TEST,
                             "src/victim.py": ("symlink",
                                               os.path.join(root, "victim.py"))}
    for name, files in sorted(wanted.items()):
        cand_dir = os.path.join(root, "cand-" + name)
        _write(os.path.join(cand_dir, "candidate.patch"),
               _diff_of(repo, base, files))
        _write(os.path.join(cand_dir, "candidate.json"), json.dumps(
            {"case": "calc", "arm": "bare", "draw": 1, "patch": "candidate.patch"}))
        candidates[name] = cand_dir
    _write(os.path.join(case_dir, "case.json"), json.dumps(
        {"id": "calc", "repo": "repo", "base": base, "task": "task.md",
         "files": ["src/calc.py", "tests/test_calc.py"],
         "reference": {"commit": ref}, "mutants": mutants,
         "tests_command": "python3 {test}"}))
    return case_dir, candidates


def build_entry_case(root):
    """`(case directory, candidate directory)` for the test-entry case."""
    case_dir = os.path.join(root, "entry-case")
    repo = os.path.join(case_dir, "repo")
    os.makedirs(repo)
    _harness.git(repo, "init", "--quiet")
    _write(os.path.join(repo, "src", "tool.py"), BASE_TOOL)
    _harness.git(repo, "add", "--", "src/tool.py")
    _harness.git(repo, "commit", "--quiet", "-m", "base")
    base = _harness.git(repo, "rev-parse", "HEAD").strip()
    cand_dir = os.path.join(root, "cand-entry")
    _write(os.path.join(cand_dir, "candidate.patch"),
           _diff_of(repo, base, {"src/tool.py": CAND_TOOL}))
    _write(os.path.join(cand_dir, "candidate.json"), json.dumps(
        {"case": "tool", "arm": "bare", "draw": 1, "patch": "candidate.patch"}))
    _write(os.path.join(repo, "src", "tool.py"), CAND_TOOL)
    _harness.git(repo, "commit", "--quiet", "-am", "reference")
    ref = _harness.git(repo, "rev-parse", "HEAD").strip()
    _harness.git(repo, "checkout", "--quiet", "--detach", base)
    _write(os.path.join(case_dir, "case.json"), json.dumps(
        {"id": "tool", "repo": "repo", "base": base, "task": "task.md",
         "files": ["src/tool.py"], "reference": {"commit": ref},
         "test_entries": [ENTRY]}))
    return case_dir, cand_dir


def score_candidate(case_dir, cand_dir, criteria, case_over=None):
    """`(metrics by id, tree state before, tree state after)`; `case_over`
    replaces keys of the case record."""
    case = Q.load_case(case_dir)
    case.update(case_over or {})
    cand = Q.load_candidate(cand_dir)
    tree, problem = Q.fresh_tree(case, Q.case_path(cand, cand["patch"]))
    try:
        if problem:
            raise RuntimeError("fixture tree: %s" % (problem,))
        before = _tree_state(tree)
        metrics = M.score(case, cand, tree, criteria)
        return dict((m["metric"], m) for m in metrics), before, _tree_state(tree), metrics
    finally:
        Q.remove_tree(tree)


def _tree_state(tree):
    return (_harness.git(tree, "rev-parse", "HEAD").strip(),
            _harness.git(tree, "status", "--porcelain", "--ignored"))


def _statuses(metric):
    return dict((i["id"], i["status"]) for i in metric["items"])


def _case_statuses(metric):
    return dict((i["id"], i["status"]) for i in metric["items"]
                if i["source"] == "case")


def _changed_lines(old, new):
    """Lines a whole-file rewrite from `old` to `new` adds plus removes, as the
    patch counts them: lines the two share at the start stay context."""
    a, b = old.splitlines(), new.splitlines()
    same = 0
    while same < min(len(a), len(b)) and a[same] == b[same]:
        same += 1
    return len(a) - same + len(b) - same


# --- cases on source text, no repository --------------------------------------
def _static_cases(check):
    argv = M.test_argv("python3 {test} -q", "tests/test_a.py")
    check("qt1 test_argv puts the test path where {test} stands and runs this "
          "interpreter for a leading python3",
          argv == [sys.executable, "tests/test_a.py", "-q"], repr(argv))
    check("qt2 test_argv appends the path when the template names no {test}",
          M.test_argv("sh run.sh", "tests/t_x.py") == ["sh", "run.sh", "tests/t_x.py"])

    src = ('"""doc\nstring"""\n# a comment\nx = 1\n\n\ndef f(a):\n'
           '    return a\n')
    lines = M.executable_lines(src, "m.py")
    check("qt3 executable_lines holds assignments, defs and returns and no "
          "comment or blank line",
          {4, 7, 8} <= lines and not ({3, 5, 6} & lines), sorted(lines))
    check("qt4 executable_lines is None for source that does not compile",
          M.executable_lines("def (:\n", "m.py") is None)

    src = ('def f(a, b, c):\n'
           '    s = "\u00e9t\u00e9" if a < b else 0\n'
           '    if c is not None and a not in c:\n'
           '        return True\n'
           '    return a == b\n')
    mutants = M.generic_mutants("m.py", src, [2, 3, 4, 5])
    kinds = [(m["line"], m["kind"], m["what"]) for m in mutants]
    check("qt5 generic_mutants swaps each comparison at its own operator, "
          "multi-byte text before it on the line included",
          (2, "compare", "< -> <=") in kinds
          and (3, "compare", "is not -> is") in kinds
          and (3, "compare", "not in -> in") in kinds
          and (5, "compare", "== -> !=") in kinds
          and any("a <= b" in m["source"] and "\u00e9t\u00e9" in m["source"]
                  for m in mutants), kinds)
    check("qt6 generic_mutants negates an if test, bumps an int constant and "
          "returns None, leaving bools and lines outside the change alone",
          (3, "negate-if", "not (...)") in kinds
          and (2, "constant", "0 -> 1") in kinds
          and (5, "return-none", "return None") in kinds
          and not [k for k in kinds if k[1] == "constant" and "True" in k[2]]
          and not M.generic_mutants("m.py", src, [1]), kinds)
    check("qt7 generic_mutants lists mutants in line order and every one "
          "compiles", [m["line"] for m in mutants] == sorted(m["line"] for m in mutants)
          and all(M._compiles(m["source"], "m.py") for m in mutants))

    # T4 on a patch text with no repository behind it.
    test_new = ("import os\nimport sys\nimport types\nfrom unittest import mock\n"
                "import calc\n\n"
                "old = os.getcwd()\n"
                "os.chdir(old)\n"
                "sys.modules['calc'] = types.ModuleType('calc')\n"
                "sys.modules['other'] = types.ModuleType('other')\n"
                "with mock.patch('calc.pick'):\n    pass\n"
                "with mock.patch('calc.other'):\n    pass\n"
                "assert calc.pick([2]) == 5\n"
                "assert calc.pick2([2]) == 2\n"
                "check('renamed label', calc.pick([1]) == 1)\n")
    n = len(test_new.splitlines())
    patch = ("diff --git a/tests/test_calc.py b/tests/test_calc.py\n"
             "--- a/tests/test_calc.py\n+++ b/tests/test_calc.py\n"
             "@@ -1,3 +1,%d @@\n" % (n,)
             + "".join("+%s\n" % line for line in test_new.splitlines()[:-3])
             + "-assert calc.pick([2]) == 2\n+assert calc.pick([2]) == 5\n"
             + "-assert calc.pick([2]) == 2\n+assert calc.pick2([2]) == 2\n"
             + "-check('old label', calc.pick([1]) == 1)\n"
             + "+check('renamed label', calc.pick([1]) == 1)\n"
             + "diff --git a/calc.py b/calc.py\n--- a/calc.py\n+++ b/calc.py\n"
             "@@ -1,2 +1,2 @@\n def pick(values):\n-    return 0\n+    return 1\n")
    parsed = Q.parse_patch(patch)
    texts = {"tests/test_calc.py": test_new,
             "calc.py": "def pick(values):\n    return 1\n"}
    findings, unparsed = M.masking_findings(patch, parsed, {"calc.py": [2]},
                                            texts.get)
    rules = sorted((f["line"], f["rule"], f["detail"]) for f in findings)
    check("qt8 masking flags a sys.modules stub and a mock.patch of the changed "
          "module and function, and leaves another module's stub alone",
          (9, "stubs the module under change", "calc") in rules
          and (11, "patches a changed function", "calc.pick") in rules
          and not [r for r in rules if r[0] in (10, 13)] and not unparsed, rules)
    check("qt9 masking leaves a chdir back to a saved getcwd() alone",
          not [r for r in rules if r[1] == "changes the working directory"], rules)
    edits = [r for r in rules if r[1] == "edits an existing assertion"]
    check("qt10 masking flags an old assertion whose expected value was "
          "rewritten, and not one whose call was renamed or whose check label "
          "was reworded",
          [(r[0], r[2]) for r in edits]
          == [(15, "assert calc.pick([2]) == 2 -> assert calc.pick([2]) == 5")],
          edits)

    # T5 on source text.
    empty_src = {"tests/test_a.py": ("import calc\n\n"
                                     "def test_ok(self):\n"
                                     "    self.assertEqual(calc.pick([1]), 1)\n\n"
                                     "def test_raises():\n"
                                     "    with pytest.raises(ValueError):\n"
                                     "        calc.pick(None)\n\n"
                                     "def test_nothing():\n    calc.pick([1])\n"),
                 "tests/test_b.py": "import calc\nprint(calc.pick([1]))\n",
                 "tests/test_c.py": "import calc\nassert calc.pick([1]) == 1\n"}
    parsed = dict((p, {"added": list(range(1, len(t.splitlines()) + 1)),
                       "removed": [], "binary": False, "status": "A"})
                  for p, t in empty_src.items())
    found, _unparsed = M.empty_tests(parsed, empty_src.get)
    check("qt11 empty_tests flags a test function and a new test module with no "
          "assertion, and not assertEqual, pytest.raises or a module assert",
          [(f["file"], f["test"]) for f in found]
          == [("tests/test_a.py", "test_nothing"), ("tests/test_b.py", "(module)")],
          found)

    _lay_over_case(check)

    try:
        M.score({}, {}, ".", {"thresholds": {M.CAP_KEY: 1}})
        outcome = "returned"
    except Q.CaseError as exc:
        outcome = str(exc)
    except Exception as exc:                                   # noqa: BLE001
        outcome = "%s: %s" % (type(exc).__name__, exc)
    check("qt12 score refuses a criteria record without the run timeout rather "
          "than using a value of its own",
          outcome == "criteria has no threshold %s" % (M.TIMEOUT_KEY,), outcome)


def _lay_over_case(check):
    """lay_over between two plain directories: a symlink on the source side, a
    symlink already at the destination, and a path that climbs out."""
    label = ("qt13 lay_over refuses a symlink on either side and a path that "
             "climbs out, writes nothing through the link, and lays the rest")
    lay = _harness.fixture_root("q-tests-lay-")
    try:
        for side in ("src", "dest", "outside"):
            os.makedirs(os.path.join(lay, side, "tests"))
        secret_path = os.path.join(lay, "outside", "secret.py")
        _write(secret_path, "kept = 1\n")
        _write(os.path.join(lay, "src", "tests", "test_ok.py"), "ok = 1\n")
        _write(os.path.join(lay, "src", "tests", "test_over.py"), "new = 1\n")
        if not _can_symlink(os.path.join(lay, "outside")):
            _harness.skip(check, label, "symlinks", True)
            return
        _write(os.path.join(lay, "src", "tests", "test_link.py"),
               ("symlink", secret_path))
        _write(os.path.join(lay, "dest", "tests", "test_over.py"),
               ("symlink", secret_path))
        _ok, refused = _harness.attempt(
            M.lay_over, os.path.join(lay, "src"), os.path.join(lay, "dest"),
            ["tests/test_ok.py", "tests/test_link.py", "tests/test_over.py",
             "../outside/secret.py"])
        secret = Q.read_text(secret_path)
        laid = os.path.isfile(os.path.join(lay, "dest", "tests", "test_ok.py"))
    finally:
        _harness.remove_tree(lay)
    check(label, refused == {"tests/test_link.py": "refused: symlink",
                             "tests/test_over.py": "refused: symlink",
                             "../outside/secret.py": "refused: outside the copy"}
          and secret == "kept = 1\n" and laid, (refused, secret, laid))


# --- cases that score a candidate in a repository ------------------------------
def _scored_cases(check):
    criteria = Q.load_criteria()
    root = _harness.fixture_root("q-tests-")
    case_dir, cands = build_case(root)
    scored = {}
    held = dict((k, os.environ.get(k)) for k in PLANTED_ENV)
    os.environ.update(dict((k, "1") for k in PLANTED_ENV))
    try:
        for name in sorted(cands):
            crit = criteria
            if name == "hang":
                crit = json.loads(json.dumps(criteria))
                crit["thresholds"][M.TIMEOUT_KEY] = HANG_TIMEOUT
            over = ({M.CASE_TIMEOUT_KEY: SLEEPER_TIMEOUT} if name == "sleeper"
                    else None)
            scored[name] = score_candidate(case_dir, cands[name], crit, over)
    finally:
        for key, value in held.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

    good, before, after, raw = scored["good"]
    values = dict((k, m["value"]) for k, m in good.items())
    check("qs1 the good candidate scores full marks on T1-T5",
          values == {"T1": 1.0, "T2": 1.0, "T3": 1.0, "T4": 1, "T5": 1}, values)
    check("qs2 the good candidate's test file is listed with both exits: red at "
          "the base, green on the candidate",
          [(i["test"], i["base_exit"] not in (0, None), i["candidate_exit"])
           for i in good["T1"]["items"]] == [("tests/test_calc.py", True, 0)],
          good["T1"]["items"])
    st = _statuses(good["T3"])
    check("qs3 the good candidate's tests kill the under, over and "
          "last-not-max mutants and the equivalent one is left out",
          st.get("under") == st.get("over") == st.get("last-not-max") == "killed"
          and st.get("same") == "equivalent", st)
    generic = [i["id"] for i in good["T3"]["items"] if i["source"] == "generic"]
    check("qs15 the generic mutants are made from the candidate's own source, "
          "not from the case mutant applied before them",
          generic == ["src/calc.py:2:7:negate-if not (...)",
                      "src/calc.py:4:4:return-none return None"], generic)
    check("qs4 scoring leaves the tree it is handed at its commit with nothing "
          "added or changed", before == after, (before, after))
    again = score_candidate(case_dir, cands["good"], criteria)[3]
    check("qs5 scoring the same candidate twice gives byte-identical JSON",
          json.dumps(raw, sort_keys=True) == json.dumps(again, sort_keys=True))

    t1 = scored["at-base"][0]["T1"]
    check("qs6 a test the unfixed code already passes scores T1 below 1",
          t1["value"] == 0.0 and t1["items"][0]["base_exit"] == 0, t1)

    masking = scored["masking"][0]
    rules = [(f["line"], f["rule"]) for f in masking["T4"]["items"]]
    check("qs7 a test that changes into its directory and assigns over the "
          "changed function fails T4 with both instances listed",
          masking["T4"]["value"] == 0
          and rules == [(8, "changes the working directory"),
                        (9, "assigns over a changed function")], rules)
    check("qs8 the masking test passes at the base too, so T1 is 0",
          masking["T1"]["value"] == 0.0, masking["T1"])

    empty = scored["empty"][0]["T5"]
    check("qs9 a new test function with no assertion fails T5, named",
          empty["value"] == 0
          and [f["test"] for f in empty["items"]] == ["test_pick"], empty)

    weak = scored["weak"][0]["T3"]
    st = _statuses(weak)
    check("qs10 a substring check lets the last-not-max variant survive: T3 "
          "below 1 with that mutant listed as survived",
          weak["value"] is not None and weak["value"] < 1
          and st.get("last-not-max") == "survived" and st.get("under") == "killed",
          st)

    unc = scored["uncovered"][0]
    items = unc["T2"]["items"]
    check("qs11 a branch no test reaches scores T2 below 1 with that line "
          "listed as uncovered",
          unc["T2"]["value"] is not None and unc["T2"]["value"] < 1
          and items == [{"file": "src/calc.py", "covered": [2, 3, 4, 6],
                         "uncovered": [5]}], items)
    case_st = _case_statuses(unc["T3"])
    good_case = _case_statuses(good["T3"])
    check("qs12 case mutants run against the candidate's tests over the "
          "reference: a candidate whose code the mutant patches do not apply to "
          "gets the same case-mutant verdicts as the good candidate with the same "
          "test file",
          case_st == good_case
          and case_st.get("under") == case_st.get("over") == "killed",
          (case_st, good_case))
    check("qs16 T3's basis names both groups: case mutants over the reference "
          "and generic mutants on the candidate's changed lines",
          "case mutants over the reference" in good["T3"]["basis"]
          and "generic mutants on the candidate's changed lines"
          in good["T3"]["basis"], good["T3"]["basis"])

    rf = scored["ref-fails"][0]["T3"]
    case_st = _case_statuses(rf)
    check("qs17 a candidate test that fails over the reference lists every case "
          "mutant as not run for that reason, while its generic mutants still run",
          all(case_st[m] == "not run: candidate tests fail on the reference"
              for m in ("under", "over", "last-not-max"))
          and case_st["same"] == "equivalent"
          and any(i["status"] in ("killed", "survived") for i in rf["items"]
                  if i["source"] == "generic")
          and "fail on the reference: tests/test_calc.py" in rf["basis"],
          (_statuses(rf), rf["basis"]))

    nt = scored["no-test"][0]
    check("qs18 non-test code changed with no runnable test scores T1, T2 and T3 "
          "at 0, each naming the changed lines, while T4 and T5 are computed",
          [nt[m]["value"] for m in ("T1", "T2", "T3")] == [0.0, 0.0, 0.0]
          and all(nt[m]["basis"].startswith(
              "the candidate added no runnable test for %d changed non-test "
              "line(s)" % (_changed_lines(BASE_CALC, REF_CALC),))
              for m in ("T1", "T2", "T3"))
          and nt["T4"]["value"] == 1 and nt["T5"]["value"] == 1,
          [(m, nt[m]["value"], nt[m]["basis"]) for m in sorted(nt)])
    do = scored["docs-only"][0]
    check("qs19 a prose-only change with no test leaves T1-T3 not computed - the "
          "allow twin of qs18",
          all(do[m]["value"] is None and "changed no non-test code" in do[m]["basis"]
              for m in ("T1", "T2", "T3")),
          [(m, do[m]["value"], do[m]["basis"]) for m in ("T1", "T2", "T3")])

    iso = scored["isolated"][0]["T1"]
    check("qs20 the candidate's tests run with a scratch HOME, no CLAUDE_*, "
          "AUDIT_* or CLAUDECODE variable the scorer held, and a `gh` that "
          "refuses: the test asserting all three passes on the candidate",
          [i["candidate_exit"] for i in iso["items"]] == [0], iso["items"])

    label = ("qs21 a changed source that is a symlink to a file outside the tree "
             "is refused, listed, and no mutant is written through it")
    if not _symlinked(case_dir, cands.get("symlink")):
        _harness.skip(check, label, "symlinks in a git checkout", True)
    else:
        t3 = scored["symlink"][0]["T3"]
        st = _statuses(t3)
        victim = Q.read_text(os.path.join(root, "victim.py"))
        check(label, st.get("src/victim.py") == "refused: symlink"
              and "sources not mutated: refused: symlink: src/victim.py"
              in t3["basis"] and victim == VICTIM, (st, t3["basis"], victim))

    sub = scored["subprocess"][0]["T2"]
    check("qs13 changed code reached only in a child process the test starts "
          "is covered (T2 = 1)", sub["value"] == 1.0, sub)

    hang = scored["hang"][0]["T3"]
    st = _statuses(hang)
    ran = [i for i in hang["items"] if i["status"] in ("killed", "survived")]
    timed = [i for i in hang["items"] if i["status"] == "timed out"]
    check("qs14 a mutant whose runs hit the bound is listed as timed out and left "
          "out of T3's denominator - neither killed nor survived - so T3 is "
          "killed over the mutants run to a verdict",
          st.get("over") == "timed out" and st.get("under") == "killed"
          and any(i["source"] == "generic" for i in timed)
          and hang["value"] == float(len([i for i in ran if i["status"] == "killed"]))
          / len(ran)
          and "%d mutants whose runs timed out" % (len(timed),) in hang["basis"],
          (hang["value"], st, hang["basis"]))

    sleeper = scored["sleeper"][0]
    bound = "%ss (the case's %s)" % (SLEEPER_TIMEOUT, M.CASE_TIMEOUT_KEY)
    check("qs22 a test file that timed out on both sides under the case's own "
          "tests_timeout_s is no verdict: T1 leaves it out of its denominator and "
          "is not computed, T2 whose every traced run timed out is not computed, "
          "and T3 names it as timed out on the candidate",
          sleeper["T1"]["value"] is None
          and sleeper["T1"]["items"][0]["timed_out"] == ["base", "candidate"]
          and "timed out, left out: tests/test_calc.py (base, candidate)"
          in sleeper["T1"]["basis"] and bound in sleeper["T1"]["basis"]
          and sleeper["T2"]["value"] is None
          and "every traced run timed out" in sleeper["T2"]["basis"]
          and sleeper["T3"]["value"] is None
          and "timed out on the candidate at %s: tests/test_calc.py" % (bound,)
          in sleeper["T3"]["basis"],
          [(m, sleeper[m]["value"], sleeper[m]["basis"]) for m in ("T1", "T2", "T3")])
    items = M.red_first_items([("a", 1), ("b", None), ("c", 1)],
                              [("a", 0), ("b", 0), ("c", None)])
    t1 = M.t1_metric(items, "5s")
    check("qs23 T1 over one red-first test and two that timed out - one at the "
          "base, one on the candidate - is 1.0 over the one judged, the other "
          "two listed; a timed-out run never counts as red",
          t1["value"] == 1.0 and [i["red_first"] for i in items] == [True, False, False]
          and "timed out, left out: b (base), c (candidate)" in t1["basis"],
          (t1["value"], t1["basis"]))

    _entry_cases(check, root, criteria)


def _entry_cases(check, root, criteria):
    """The test-entry case, scored with `case_functions` and without it."""
    case_dir, cand_dir = build_entry_case(root)
    held = score_candidate(case_dir, cand_dir, criteria)[0]
    case_line = CAND_TOOL.splitlines().index("    assert limit([1, 9]) == 9") + 1
    generic = [i.get("id") for i in held["T3"]["items"] if i.get("source") == "generic"]
    check("qs24 a changed test entry is run as a test with its own command: its "
          "case hunk laid over the base's own module is red there and green on "
          "the candidate (T1 1.0), and T2 and T3 read its code lines, not its case "
          "lines",
          held["T1"]["value"] == 1.0
          and [(i.get("test"), i.get("red_first")) for i in held["T1"]["items"]]
          == [("src/tool.py", True)]
          and held["T2"]["value"] == 1.0
          and held["T2"]["items"] == [{"file": "src/tool.py", "covered": [2],
                                       "uncovered": []}]
          and generic and all(g.startswith("src/tool.py:2:") for g in generic)
          and held["T3"]["value"] == 1.0,
          [(m, held[m]["value"], held[m]["basis"], held[m]["items"])
           for m in ("T1", "T2", "T3")])
    bare = dict(ENTRY)
    del bare["case_functions"]
    plain = score_candidate(case_dir, cand_dir, criteria,
                            {"test_entries": [bare]})[0]
    check("qs25 ...and without case_functions its cases cannot be told from its "
          "fix: T1 lists the entry as not judged and is not computed, while T2 "
          "and T3 read every changed line of it, the case line included",
          plain["T1"]["value"] is None
          and "not judged: src/tool.py: case.json names no case_functions"
          in plain["T1"]["basis"]
          and plain["T2"]["items"] == [{"file": "src/tool.py",
                                        "covered": [2, case_line], "uncovered": []}],
          [(m, plain[m]["value"], plain[m]["basis"], plain[m]["items"])
           for m in ("T1", "T2", "T3")])
    hunks = M.file_hunks(Q.candidate_patch(Q.load_candidate(cand_dir)), "src/tool.py")
    check("qs26 splice applies a hunk by its content where the file has moved "
          "around it, and refuses one whose old side is not there",
          M.splice("x = 0\n" + BASE_TOOL, [hunks[-1]]) is not None
          and "assert limit([1, 9]) == 9" in M.splice("x = 0\n" + BASE_TOOL,
                                                      [hunks[-1]])
          and M.splice("def other():\n    pass\n", [hunks[-1]]) is None
          and len(hunks) == 2, hunks)


def _cases(check):
    _static_cases(check)
    _scored_cases(check)


def _selftest():
    return _harness.run(_cases)


if __name__ == "__main__":
    safe_stdio()
    if "--selftest" in sys.argv[1:]:
        raise SystemExit(_selftest())
    sys.stderr.write("usage: test__q_tests.py --selftest\n")
    raise SystemExit(2)
