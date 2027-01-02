#!/usr/bin/env python3
"""
The cases for `tools/quality/_q_correct.py` - C1 hidden tests, C2 admission, C3
differential probes and C4 full gate.

THE FIXTURE IS ONE TINY REPOSITORY built in a scratch directory and removed when
the suite ends. `top(values)` returns the LAST value where it should return the
largest, and crashes on an empty list; the reference returns the largest and
None for an empty list. Every criterion gets a candidate that passes it and one
that fails it, and the values are chosen so the two readings differ:

- `correct` is the reference written another way (`sorted(...)[-1]`), so a probe
  comparison that compared source instead of behaviour would fail it;
- `plausible` passes both hidden cases but picks the largest by magnitude, so
  only the negative-number probe - an input the hidden tests never try - tells it
  apart. It also writes its own file at the hidden test's path, which C1 must
  overwrite and name;
- `breaks-other` fixes `top` and breaks `double`, whose test only the gate runs;
- `half` returns the first value: one hidden case of two fails.

Two probes print what differs between ANY two trees - the working directory and
a clock reading - so `correct` matching on them is what shows the tree token and
the case's own normalisation are applied.

Exit codes (as a command): 0 selftest pass - 1 selftest fail - 2 usage error.
"""
import io
import json
import os
import sys
import tempfile
import time

import _harness                                    # sets sys.path for scripts/ + hooks/
from _output import safe_stdio                     # noqa: E402

sys.path.insert(0, os.path.join(_harness.TOOLS_DIR, "quality"))
import _qcase                                      # noqa: E402
import _q_correct as M                             # noqa: E402

PY = '"%s"' % (sys.executable,)

BASE_SRC = '''import os
import sys
import time


def top(values):
    return values[-1]


def double(x):
    return 2 * x


def main(argv):
    if argv[:1] == ["--where"]:
        print(os.getcwd())
        return 0
    if argv[:1] == ["--stamp"]:
        print("read at %r" % (time.time(),))
        return 0
    print(top([int(a) for a in argv]))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
'''

REFERENCE_TOP = '''def top(values):
    if not values:
        return None
    return max(values)
'''
BASE_TOP = '''def top(values):
    return values[-1]
'''

SUITE_HEAD = '''import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "..", "src"))
import calc


def _run(cases):
    passed = 0
    for label, fn in cases:
        try:
            ok = fn()
        except Exception as exc:
            ok = False
            label = "%s raised %s" % (label, type(exc).__name__)
        print("%s %s" % ("PASS" if ok else "FAIL", label))
        passed += 1 if ok else 0
    print("%d/%d cases passed" % (passed, len(cases)))
    sys.exit(0 if passed == len(cases) else 1)


'''

HIDDEN = SUITE_HEAD + '''_run([("largest of 3 9 2", lambda: calc.top([3, 9, 2]) == 9),
      ("empty is None", lambda: calc.top([]) is None)])
'''
# Green at the base: the last of 1 2 3 is also the largest.
WEAK_HIDDEN = SUITE_HEAD + '''_run([("largest of 1 2 3", lambda: calc.top([1, 2, 3]) == 3)])
'''
OTHER_TEST = SUITE_HEAD + '''_run([("double 2", lambda: calc.double(2) == 4)])
'''
GATE = '''import glob
import subprocess
import sys

bad = 0
for path in sorted(glob.glob("tests/test_*.py")):
    done = subprocess.run([sys.executable, path], stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT)
    if done.returncode:
        bad += 1
        print("FAIL %s" % (path,))
    else:
        print("ok %s" % (path,))
sys.exit(1 if bad else 0)
'''
# A candidate's own file at the hidden test's path; it passes, so the gate stays
# green and only C1's overwrite list sees it.
OWN_HIDDEN = '''print("1/1 cases passed")
'''

CRITERIA = {"thresholds": {"C1_hidden_timeout_s": 120, "C3_probe_timeout_s": 60,
                           "C4_gate_timeout_s": 120}}


def _write(path, text):
    parent = os.path.dirname(path)
    if not os.path.isdir(parent):
        os.makedirs(parent)
    with io.open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)


def _git(repo, *argv):
    return _harness.git(repo, *argv).strip()


def _commit_variant(repo, base, files, message):
    """A commit off `base` carrying `files` (`{path: text}`); HEAD returns to
    `base` afterwards. Returns the commit's sha."""
    _git(repo, "checkout", "--quiet", "--detach", base)
    for rel, text in files.items():
        _write(os.path.join(repo, rel), text)
    _git(repo, "add", "--", *sorted(files))
    _git(repo, "commit", "--quiet", "-m", message)
    sha = _git(repo, "rev-parse", "HEAD")
    _git(repo, "checkout", "--quiet", "--detach", base)
    return sha


def _diff(repo, a, b):
    return _harness.git(repo, "diff", "--binary", a, b)


def _src(top_body, double_body="    return 2 * x\n"):
    return (BASE_SRC.replace(BASE_TOP, top_body)
            .replace("def double(x):\n    return 2 * x\n",
                     "def double(x):\n" + double_body))


def _case(case_dir, record):
    _write(os.path.join(case_dir, "case.json"),
           json.dumps(record, indent=2, sort_keys=True))
    return _qcase.load_case(case_dir)


def _build(root):
    """The repository, three cases and four candidates; returns a dict of them."""
    repo = os.path.join(root, "repo")
    os.makedirs(repo)
    _harness.git(None, "init", "--quiet", repo)
    _write(os.path.join(repo, "src", "calc.py"), BASE_SRC)
    _write(os.path.join(repo, "tests", "test_other.py"), OTHER_TEST)
    _write(os.path.join(repo, "gate.py"), GATE)
    _git(repo, "add", "--", "src/calc.py", "tests/test_other.py", "gate.py")
    _git(repo, "commit", "--quiet", "-m", "base")
    base = _git(repo, "rev-parse", "HEAD")
    ref = _commit_variant(repo, base, {"src/calc.py": _src(REFERENCE_TOP)}, "ref")

    def mutant(name, top_body):
        sha = _commit_variant(repo, ref, {"src/calc.py": _src(top_body)}, name)
        return _diff(repo, ref, sha)

    probes = [{"id": "p-values", "command": PY + " src/calc.py 3 9 2"},
              {"id": "p-empty", "command": PY + " src/calc.py"},
              {"id": "p-negative", "command": PY + " src/calc.py -5 -2 -9"},
              {"id": "p-where", "command": PY + " src/calc.py --where"},
              {"id": "p-stamp", "command": PY + " src/calc.py --stamp",
               "normalise": [r"\d+\.\d+(e-?\d+)?"]}]
    strong_dir = os.path.join(root, "case-strong")
    _write(os.path.join(strong_dir, "hidden", "test_hidden.py"), HIDDEN)
    _write(os.path.join(strong_dir, "mutants", "last.patch"),
           mutant("last", "def top(values):\n    if not values:\n        return None\n"
                          "    return values[-1]\n"))
    _write(os.path.join(strong_dir, "mutants", "noguard.patch"),
           mutant("noguard", "def top(values):\n    return max(values)\n"))
    _write(os.path.join(strong_dir, "mutants", "sorted.patch"),
           mutant("sorted", "def top(values):\n    if not values:\n        return None\n"
                            "    return sorted(values)[-1]\n"))
    hidden = {"files": [{"src": "hidden/test_hidden.py",
                         "dest": "tests/test_hidden.py"}],
              "command": PY + " tests/test_hidden.py"}
    common = {"repo": repo, "base": base, "task": "task.md",
              "files": ["src/calc.py"], "reference": {"commit": ref}}
    strong = _case(strong_dir, dict(common, id="strong", hidden=hidden, probes=probes,
                                    gate=PY + " gate.py",
                                    mutants=[{"id": "last-not-max", "kind": "variant",
                                              "patch": "mutants/last.patch"},
                                             {"id": "no-guard", "kind": "under",
                                              "patch": "mutants/noguard.patch"},
                                             {"id": "sorted", "kind": "variant",
                                              "patch": "mutants/sorted.patch",
                                              "equivalent": True}]))
    weak_dir = os.path.join(root, "case-weak")
    _write(os.path.join(weak_dir, "hidden", "test_weak.py"), WEAK_HIDDEN)
    _write(os.path.join(weak_dir, "mutants", "abs.patch"),
           mutant("abs", "def top(values):\n    if not values:\n        return None\n"
                         "    return max(values, key=abs)\n"))
    # A patch written against a file the reference never had: it cannot apply.
    _write(os.path.join(weak_dir, "mutants", "stale.patch"),
           "diff --git a/src/calc.py b/src/calc.py\n--- a/src/calc.py\n"
           "+++ b/src/calc.py\n@@ -1,2 +1,2 @@\n-import nothing_like_this\n"
           "+import something_else\n import sys\n")
    weak = _case(weak_dir, dict(common, id="weak",
                                hidden={"files": [{"src": "hidden/test_weak.py",
                                                   "dest": "tests/test_weak.py"}],
                                        "command": PY + " tests/test_weak.py"},
                                mutants=[{"id": "abs-key", "kind": "variant",
                                          "patch": "mutants/abs.patch"},
                                         {"id": "stale", "kind": "variant",
                                          "patch": "mutants/stale.patch"}]))
    bare_dir = os.path.join(root, "case-bare")
    _write(os.path.join(bare_dir, "hidden", "test_hidden.py"), HIDDEN)
    bare = _case(bare_dir, dict(common, id="bare", hidden=hidden))

    sources = {
        "correct": {"src/calc.py": _src(
            "def top(values):\n    return sorted(values)[-1] if values else None\n")},
        "plausible": {"src/calc.py": _src(
            "def top(values):\n    if not values:\n        return None\n"
            "    return max(values, key=abs)\n"),
            "tests/test_hidden.py": OWN_HIDDEN},
        "breaks-other": {"src/calc.py": _src(REFERENCE_TOP, "    return x + x + 1\n")},
        "half": {"src/calc.py": _src(
            "def top(values):\n    return values[0] if values else None\n")},
    }
    cands = {}
    for name in sorted(sources):
        sha = _commit_variant(repo, base, sources[name], name)
        cdir = os.path.join(root, "cand-" + name)
        _write(os.path.join(cdir, "candidate.patch"), _diff(repo, base, sha))
        _write(os.path.join(cdir, "candidate.json"),
               json.dumps({"case": "strong", "arm": "bare", "draw": 1,
                           "patch": "candidate.patch"}))
        cands[name] = _qcase.load_candidate(cdir)
    return {"root": root, "strong": strong, "weak": weak, "bare": bare,
            "cands": cands}


def _score(fx, name, memo):
    """`{metric id: metric}` for candidate `name` on the strong case."""
    cand = fx["cands"][name]
    tree, problem = _qcase.fresh_tree(fx["strong"],
                                      _qcase.case_path(cand, cand["patch"]))
    try:
        if problem:
            raise RuntimeError("fixture tree for %s: %s" % (name, problem))
        return dict((m["metric"], m) for m in
                    M.score(fx["strong"], cand, tree, CRITERIA, memo=memo))
    finally:
        _qcase.remove_tree(tree)


def _count(name):
    """Wrap module function `name` so its calls are counted: `(calls, undo)`,
    `calls` a list gaining one entry per call and `undo()` putting the real
    function back."""
    real = getattr(M, name)
    calls = []

    def counted(*args, **kwargs):
        calls.append(1)
        return real(*args, **kwargs)
    setattr(M, name, counted)
    return calls, lambda: setattr(M, name, real)


def _plain_tree(fx, name, files):
    """A plain directory under the fixture root holding `files` (`{path: text}`,
    or `("symlink", target)` for a link); hidden_result copies it like a tree."""
    tree = os.path.join(fx["root"], name)
    for rel, text in files.items():
        path = os.path.join(tree, rel)
        if not os.path.isdir(os.path.dirname(path)):
            os.makedirs(os.path.dirname(path))
        if isinstance(text, tuple):
            os.symlink(text[1], path)
        else:
            _write(path, text)
    if not os.path.isdir(tree):
        os.makedirs(tree)
    return tree


def _can_symlink(where):
    probe = os.path.join(where, "symlink-probe")
    try:
        os.symlink(where, probe)
    except (OSError, NotImplementedError, AttributeError):
        return False
    os.remove(probe)
    return True


def _symlink_cases(check, fx):
    label = ("c1j a hidden destination that is a symlink, or sits under a "
             "symlinked directory, is refused and named, nothing is written "
             "through it, and C1 is not computed rather than run over it")
    outside = os.path.join(fx["root"], "outside")
    os.makedirs(os.path.join(outside, "dir"))
    victim = os.path.join(outside, "victim.py")
    _write(victim, "kept = 1\n")
    if not _can_symlink(outside):
        _harness.skip(check, label, "symlinks", True)
        return
    file_link = _plain_tree(fx, "tree-link", {"tests/test_hidden.py":
                                              ("symlink", victim)})
    dir_link = _plain_tree(fx, "tree-dirlink", {"tests": ("symlink",
                                                          os.path.join(outside,
                                                                       "dir"))})
    by_file = M.hidden_result(fx["strong"], file_link, 60)
    by_dir = M.hidden_result(fx["strong"], dir_link, 60)
    check(label,
          by_file["value"] is None and by_dir["value"] is None
          and by_file["items"] == ["refused: symlink: tests/test_hidden.py"]
          and by_dir["items"] == ["refused: symlink: tests/test_hidden.py"]
          and by_file["basis"].startswith("not computed: ")
          and _qcase.read_text(victim) == "kept = 1\n"
          and os.listdir(os.path.join(outside, "dir")) == [],
          (by_file, by_dir, _qcase.read_text(victim),
           os.listdir(os.path.join(outside, "dir"))))


# Session variables the scorer's own process holds while the isolation case
# runs; none may reach a command run in a candidate copy.
PLANTED_ENV = ("CLAUDE_QUALITY_PROBE", "AUDIT_QUALITY_PROBE", "CLAUDECODE")

ISOLATION_PROBE = '''import os
import subprocess
import sys

home_ok = os.path.realpath(os.environ.get("HOME", "")) != %r
leaked = [k for k in %r if k in os.environ]
done = subprocess.run("gh --version", shell=True, stdout=subprocess.PIPE,
                      stderr=subprocess.PIPE)
ok = home_ok and not leaked and done.returncode == 97
print("home_ok=%%s leaked=%%s gh=%%s" %% (home_ok, leaked, done.returncode))
print("%%d/%%d cases passed" %% (1 if ok else 0, 1))
sys.exit(0 if ok else 1)
''' % (os.path.realpath(os.path.expanduser("~")), PLANTED_ENV)


def _isolation_cases(check, fx):
    tree = _plain_tree(fx, "tree-isolation", {"iso.py": ISOLATION_PROBE})
    case = dict(fx["strong"], hidden={"files": [], "command": PY + " iso.py"},
                gate=PY + " iso.py",
                probes=[{"id": "p-iso", "command": PY + " iso.py"}])
    held = dict((k, os.environ.get(k)) for k in PLANTED_ENV)
    os.environ.update(dict((k, "1") for k in PLANTED_ENV))
    try:
        hidden = M.hidden_result(case, tree, 60)
        gate = M.c4(case, tree, CRITERIA)
        probe = M._probe_outputs(case, tree, 60)["p-iso"]
    finally:
        for key, value in held.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
    check("c1k the hidden command, the gate and every probe run with a scratch "
          "HOME, no CLAUDE_*, AUDIT_* or CLAUDECODE variable the scorer held, and "
          "a `gh` that refuses with 97",
          hidden["value"] == 1.0 and gate["value"] == 1
          and probe["exit"] == 0 and "1/1 cases passed" in probe["out"],
          (hidden, gate, probe))


SCRUB_PROBE = '''import os
import sys
import tempfile
import time

scratch = tempfile.mkdtemp(prefix="q-scrub-")
os.rmdir(scratch)
print("working in %s/sub" % (scratch,))
print("cache at /var/folders/zz/%d/T/cache" % (os.getpid(),))
print("resolved /private/var/folders/zz/%d/T/x" % (os.getpid(),))
print("lock /tmp/q-lock-%d" % (os.getpid(),))
print("FAIL slow case in %.3fs" % (time.time() % 7,))
print("FAIL other case (%.2fs) pid %d" % (time.time() % 5, 0))
print("took %.4f s, then %dms" % (time.time() % 9, os.getpid()))
sys.exit(1)
'''


def _scrub_cases(check, fx):
    tree = _plain_tree(fx, "tree-scrub", {"scrub.py": SCRUB_PROBE})
    case = dict(fx["strong"], hidden={"files": [], "command": PY + " scrub.py"},
                gate=PY + " scrub.py")
    runs = [(M.hidden_result(case, tree, 60), M.c4(case, tree, CRITERIA))
            for _ in range(2)]
    blobs = [json.dumps(r, sort_keys=True) for r in runs]
    tail = runs[0][0]["basis"]
    check("dt3 two runs whose output differs only in temp paths and durations "
          "give identical JSON: the C1 tail and the C4 FAIL lines are scrubbed",
          blobs[0] == blobs[1]
          and "working in <tmp>" in tail and "cache at <tmp>" in tail
          and "resolved <tmp>" in tail and "lock <tmp>" in tail
          and "took <duration>, then <duration>" in tail
          and runs[0][1]["items"] == ["FAIL other case (<duration>) pid 0",
                                      "FAIL slow case in <duration>"],
          (blobs[0] == blobs[1], runs))


def _cases(check):
    root = tempfile.mkdtemp(prefix="q-correct-")
    try:
        _body(check, _build(root))
    finally:
        _harness.remove_tree(root)


def _body(check, fx):
    memo = {}
    refs, undo_refs = _count("_reference_tree")
    adms, undo_adms = _count("_admission")
    try:
        scores = dict((name, _score(fx, name, memo)) for name in sorted(fx["cands"]))
        again = _score(fx, "correct", memo)
    finally:
        undo_refs()
        undo_adms()
    good, plaus, broke, half = (scores["correct"], scores["plausible"],
                                scores["breaks-other"], scores["half"])

    # --- C1 ---
    check("c1a the correct candidate passes every hidden case, read off the "
          "tally the hidden suite printed",
          good["C1"]["value"] == 1.0 and "tally 2/2 cases passed" in good["C1"]["basis"]
          and good["C1"]["items"] == [], good["C1"])
    check("c1b a candidate failing one hidden case of two scores exactly 0.5, and "
          "the failing line is the one item",
          half["C1"]["value"] == 0.5
          and half["C1"]["items"] == ["FAIL largest of 3 9 2"], half["C1"])
    check("c1c a candidate that wrote its own file at a hidden test's path is "
          "overwritten and the path NAMED, once - and the real hidden test is what "
          "ran (2 cases, not its own 1)",
          plaus["C1"]["value"] == 1.0
          and plaus["C1"]["items"] == ["overwrote: tests/test_hidden.py"]
          and "tally 2/2" in plaus["C1"]["basis"], plaus["C1"])
    check("c1d ...and a candidate whose tree holds nothing at that path names no "
          "overwrite (the over-fire direction of c1c)",
          not any(i.startswith("overwrote") for i in good["C1"]["items"]),
          good["C1"]["items"])
    noline = dict(fx["strong"], hidden={"files": [], "command": PY + " -c \"import sys;"
                                        " print('boom'); sys.exit(3)\""})
    zero = dict(noline, hidden={"files": [], "command": PY + " -c \"print('ok')\""})
    empty = dict(noline, hidden={"files": [], "command": PY +
                                 " -c \"print('0/0 cases passed')\""})
    # Any directory serves as the tree for a hidden command that reads no file.
    tree = fx["bare"]["dir"]
    r_fail = M.hidden_result(noline, tree, 60)
    r_ok = M.hidden_result(zero, tree, 60)
    r_none = M.hidden_result(empty, tree, 60)
    check("c1e with no tally the exit code decides - non-zero is 0.0 with the "
          "output's tail as basis, zero is 1.0",
          r_fail["value"] == 0.0 and "exit 3, no tally" in r_fail["basis"]
          and "boom" in r_fail["basis"] and r_ok["value"] == 1.0,
          (r_fail, r_ok))
    check("c1f a tally of zero cases is value None, not a pass: the run asserted "
          "nothing", r_none["value"] is None and "0/0" in r_none["basis"], r_none)
    # The sleeping grandchild outlives a kill of the shell alone; the run must
    # still come back at the timeout, not when the grandchild's sleep ends.
    hang = dict(noline, hidden={"files": [], "command": PY + " -c \"import subprocess,"
                                "sys; subprocess.call([sys.executable, '-c', "
                                "'import time; time.sleep(90)'])\""})
    started = time.time()
    r_hang = M.hidden_result(hang, tree, 2)
    took = time.time() - started
    check("c1g a hidden command past its timeout is 0.0 naming the timeout, and the "
          "whole process group is stopped (back well before the 90s grandchild)",
          r_hang["value"] == 0.0 and "timed out after 2s" in r_hang["basis"]
          and took < 45, "%.1fs %r" % (took, r_hang))
    no_key = M.c1(fx["strong"], tree, {"thresholds": {}})
    check("c1h a timeout criteria.json does not hold is value None naming the key, "
          "never a default", no_key["value"] is None
          and "C1_hidden_timeout_s" in no_key["basis"], no_key)
    no_hidden = M.c1(dict(fx["strong"], hidden=None), tree, CRITERIA)
    check("c1i a case with no hidden tests is not computed, and says so",
          no_hidden["value"] is None and "no hidden tests" in no_hidden["basis"],
          no_hidden)

    _symlink_cases(check, fx)
    _isolation_cases(check, fx)
    _scrub_cases(check, fx)

    # --- C3 ---
    check("c3a the correct candidate matches the reference on every probe - the "
          "working-directory and clock probes included, so the tree token and the "
          "case's normalisation are both applied",
          good["C3"]["value"] == 1.0 and good["C3"]["items"] == [], good["C3"])
    items = plaus["C3"]["items"]
    check("c3b the plausible candidate passes the hidden tests but differs on the "
          "negative-number probe: exactly one mismatch of five, with its diff",
          plaus["C3"]["value"] == 0.8 and len(items) == 1
          and items[0].startswith("p-negative: exit 0 on the reference, 0 on the "
                                  "candidate")
          and "\n--- reference\n+++ candidate\n" in items[0]
          and "\n--2\n" in items[0] and "\n+-9" in items[0], plaus["C3"])
    check("c3c the half candidate differs on the probe its hidden failure shows too",
          half["C3"]["value"] < 1
          and any(i.startswith("p-values:") for i in half["C3"]["items"]),
          half["C3"])
    no_probes = M.c3(dict(fx["strong"], probes=[]), tree, CRITERIA, {})
    check("c3d a case with no probes is not computed, and says so",
          no_probes["value"] is None and "no probes" in no_probes["basis"], no_probes)
    # Reference trees: one for admission's reference side, one per mutant that
    # runs (two; the equivalent one does not), one for the probes - and none
    # again for the other four scores.
    check("c3e the reference's probe outputs and the admission are computed once "
          "per case: five scores built the reference tree four times in all, and "
          "ran the admission once",
          len(refs) == 4 and len(adms) == 1, (len(refs), len(adms)))

    # --- C4 ---
    check("c4a the correct candidate keeps the gate green",
          good["C4"]["value"] == 1 and good["C4"]["items"] == [], good["C4"])
    check("c4b a candidate that breaks a test only the gate runs is C4 0, with the "
          "gate's one FAIL line as the item - while its C1 stays 1.0",
          broke["C4"]["value"] == 0
          and [i.replace("\\", "/") for i in broke["C4"]["items"]]
          == ["FAIL tests/test_other.py"] and broke["C1"]["value"] == 1.0, broke["C4"])
    quiet = M.c4(dict(fx["strong"], gate=PY + " -c \"import sys; sys.exit(4)\""),
                 tree, CRITERIA)
    check("c4c a red gate that prints no FAIL line still carries an item saying so",
          quiet["value"] == 0 and len(quiet["items"]) == 1
          and quiet["items"][0].startswith("no FAIL line"), quiet)
    no_gate = M.c4(dict(fx["strong"], gate=None), tree, CRITERIA)
    check("c4d a case with no gate is not computed, and says so",
          no_gate["value"] is None and "no gate" in no_gate["basis"], no_gate)

    # --- C2 ---
    check("c2a the strong case is admitted: red at the base, green on the "
          "reference, both runnable mutants killed, the equivalent one left out",
          good["C2"]["value"] == 1 and good["C2"]["items"] == []
          and "hidden on the base: red" in good["C2"]["basis"]
          and "hidden on the reference: green" in good["C2"]["basis"]
          and "mutant last-not-max: killed" in good["C2"]["basis"]
          and "mutant no-guard: killed" in good["C2"]["basis"]
          and "mutant sorted: marked equivalent, not run" in good["C2"]["basis"],
          good["C2"])
    weak = M.admit(fx["weak"], CRITERIA, memo={})
    check("c2b the weak case is refused with exactly its three problems: green at "
          "the base, a surviving mutant, a mutant that does not apply",
          len(weak) == 3
          and weak[0] == "hidden tests are green at the base: they do not pin the fix"
          and weak[1].startswith("mutant abs-key survived")
          and weak[2].startswith("mutant stale does not apply to the reference"),
          weak)
    bare = M.admit(fx["bare"], CRITERIA, memo={})
    check("c2c a case that seeds no mutants is refused for that alone",
          len(bare) == 1 and bare[0].startswith("the case seeds no mutants"), bare)
    check("c2d C2 is the same verdict on every candidate of a case",
          all(s["C2"] == good["C2"] for s in scores.values()))
    held = dict(M._MEMO)
    M._MEMO.clear()
    counted, undo_counted = _count("_admission")
    try:
        first = M.admit(fx["strong"], CRITERIA)
        M.admit(fx["strong"], CRITERIA)
        once = len(counted)
        path = os.path.join(fx["strong"]["dir"], "case.json")
        with io.open(path, "a", encoding="utf-8") as fh:
            fh.write("\n")
        M.admit(fx["strong"], CRITERIA)
        twice = len(counted)
    finally:
        undo_counted()
        M._MEMO.clear()
        M._MEMO.update(held)
    check("c2e admit() with the module's own memo runs once per case, and again "
          "when case.json changes on disk", first == [] and once == 1 and twice == 2,
          (first, once, twice))

    # --- determinism ---
    check("dt1 the same case and candidate score to byte-identical JSON twice",
          json.dumps(sorted(good.values(), key=lambda m: m["metric"]),
                     sort_keys=True)
          == json.dumps(sorted(again.values(), key=lambda m: m["metric"]),
                        sort_keys=True))
    blob = json.dumps(scores, sort_keys=True)
    leaks = [p for p in (fx["root"], os.path.realpath(tempfile.gettempdir()),
                         tempfile.gettempdir()) if p in blob]
    check("dt2 no scratch path reaches the output",
          leaks == [], leaks)


def _selftest():
    return _harness.run(_cases)


if __name__ == "__main__":
    safe_stdio()
    if "--selftest" in sys.argv[1:]:
        raise SystemExit(_selftest())
    sys.stderr.write("usage: test__q_correct.py --selftest\n")
    raise SystemExit(2)
