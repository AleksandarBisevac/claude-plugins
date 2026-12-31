#!/usr/bin/env python3
"""
The cases for `_block_culprit.py` - which task of a phase turned a staged
block red, by running that block alone at the phase's task commits.

`red_blocks`, `culprit` and `fix_task` are driven with data alone; the
ordering of the task commits, the probe and the tracing run against a real
git repository built in a scratch directory and removed with it.

Exit codes (as a command): 0 selftest pass - 1 selftest fail - 2 usage error.
"""
import os
import shutil
import sys

import _harness                                    # sets sys.path for scripts/ + hooks/
from _output import safe_stdio                     # noqa: E402
import _block_culprit as M                         # noqa: E402

SUITE = ("import os\nimport sys\n\n"
         "sys.path.insert(0, os.path.dirname(os.path.dirname("
         "os.path.abspath(__file__))))\n"
         "import mod  # noqa: E402\n\n\n"
         "def _a_cases(check):\n    check('a1 one', mod.one() == 1)\n"
         "    shared(check)\n\n\n"
         "def _b_cases(check):\n    check('b1 two', mod.two() == 2)\n"
         "    check('b2 two again', mod.two() > 1)\n    shared(check)\n\n\n"
         "def shared(check):\n    check('s1 shared', True)\n\n\n"
         "STAGES = (('a-block', '_a_cases'), ('b-block', '_b_cases'))\n\n"
         "if __name__ == '__main__':\n"
         "    label = sys.argv[sys.argv.index('--stage') + 1]\n"
         "    failed = []\n\n"
         "    def check(text, ok):\n"
         "        print(('PASS ' if ok else 'FAIL ') + text)\n"
         "        if not ok:\n            failed.append(text)\n"
         "    globals()[dict(STAGES)[label]](check)\n"
         "    raise SystemExit(1 if failed else 0)\n")
MOD = "def one():\n    return 1\n\n\ndef two():\n    return 2\n"


def _step(failing, **extra):
    return dict({"name": "unit", "exit": 1, "failing": failing}, **extra)


def _red_cases(check):
    """`red_blocks`: each failing case line placed in the block holding it."""
    text_of = {"tests/test_mod.py": SUITE, "tests/test_flat.py": "x = 1\n"}.get
    blocks, unplaced = M.red_blocks([_step([
        "tests/test_mod.py: FAIL b1 two", "tests/test_mod.py: FAIL b2 two again",
        "tests/test_mod.py: FAIL s1 shared"])], text_of)
    check("rb1 the cases of one block are one red block carrying them, and a "
          "case in a helper two blocks reach goes to the first in table order",
          blocks == [{"suite": "tests/test_mod.py", "label": "b-block",
                      "cases": ["b1", "b2"]},
                     {"suite": "tests/test_mod.py", "label": "a-block",
                      "cases": ["s1"]}] and unplaced == [],
          repr((blocks, unplaced)))
    blocks, unplaced = M.red_blocks([_step([
        "tests/test_mod.py: FAIL b-block DID NOT REPORT - its process ended "
        "without writing its cases"])], text_of)
    check("rb2 a block the replay says did not report is that block",
          [b["label"] for b in blocks] == ["b-block"] and unplaced == [],
          repr((blocks, unplaced)))
    for label, steps, words in (
            ("a suite with no table", [_step(["tests/test_flat.py: FAIL f1 x"])],
             "not a staged suite"),
            ("a case no block holds", [_step(["tests/test_mod.py: FAIL z9 gone"])],
             "case z9 of tests/test_mod.py sits in no block"),
            ("a list cut at its bound", [_step(
                ["tests/test_mod.py: FAIL b1 two"],
                failingBasis="12 cases; the rest are not carried")],
             "were cut at their bound")):
        blocks, unplaced = M.red_blocks(steps, text_of)
        check("rb3 %s is said rather than traced: %r" % (label, unplaced),
              blocks == [] and len(unplaced) == 1 and words in unplaced[0])
    quiet = [_step(["tests/test_mod.py: FAIL b1 two"], exit=0),
             _step(["tests/test_mod.py: FAIL b1 two"], muted=True),
             _step(["tests/test_mod.py: FAIL b1 two"], outcome="timeout")]
    check("rb4 a green, muted or verdictless step holds no red block",
          M.red_blocks(quiet, text_of) == ([], []),
          repr(M.red_blocks(quiet, text_of)))


def _culprit_cases(check):
    """`culprit`: newest red, base green, then halving to the first red."""
    commits = [("T%d" % (i,), "c%d" % (i,)) for i in range(8)]

    def probe_of(states, base_state="green"):
        seen = []

        def probe(sha):
            seen.append(sha)
            return base_state if sha == "base" else states[int(sha[1:])]
        return probe, seen
    probe, seen = probe_of(["green"] * 5 + ["red"] * 3)
    index, lines = M.culprit("base", commits, probe)
    check("cp1 halving names the first red task commit after a green base, "
          "running the block at fewer commits than the phase holds",
          index == 5 and len(seen) < len(commits)
          and "T5's commit c5 is the first that holds the red" in lines[-1],
          repr((index, seen, lines)))
    probe, seen = probe_of(["red"] * 8, base_state="absent")
    check("cp2 a block absent at the base reads as green there, so its first "
          "task commit can be the one",
          M.culprit("base", commits, probe)[0] == 0)
    for label, states, base_state, words in (
            ("red already at the base", ["red"] * 8, "red", "already red at "
             "the phase's base"),
            ("green at the newest commit", ["red"] * 7 + ["green"], "green",
             "not red at the newest task commit"),
            ("a run that did not answer", ["green", "green", "green", "error"]
             + ["red"] * 4, "green", "did not answer")):
        probe, _seen = probe_of(states, base_state)
        index, lines = M.culprit("base", commits, probe)
        check("cp3 %s names no task, said: %r" % (label, lines[-1:]),
              index is None and words in lines[-1])
    check("cp4 a phase with no task commit names no task, said",
          M.culprit("base", [], lambda sha: "red") == (
              None, ["the phase holds no task commit to run it at"]))


def _fix_cases(check):
    """`fix_task`: one task bound to the culprit, scoped to its files."""
    block = {"suite": "tests/test_mod.py", "label": "b-block",
             "cases": ["b1", "b2"], "culprit": ("P9.2", "abcdef0123456789")}
    title, files, description = M.fix_task(
        block, {"id": "P9.2", "files": ["mod.py", "tests/test_mod.py"]}, "run-7")
    check("fx1 the fix task's title names the block, its files are the "
          "culprit's with the suite once, and its description names the "
          "culprit's commit, the cases, the run and how to run the block",
          title == M.FIX_TITLE % ("b-block", "tests/test_mod.py")
          and files == ["mod.py", "tests/test_mod.py"]
          and all(w in description for w in (
              "P9.2's commit abcdef012345", "cases b1, b2", "run run-7",
              "tests/test_mod.py --selftest --stage b-block")),
          repr((title, files, description)))
    _title, files, _d = M.fix_task(block, {"files": ["mod.py"]}, "run-7")
    check("fx2 a culprit that did not declare the suite gets it added",
          files == ["mod.py", "tests/test_mod.py"], repr(files))


def _write(root, rel, text):
    path = os.path.join(root, *rel.split("/"))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _commit(root, message):
    _harness.git(root, "add", "-A")
    _harness.git(root, "-c", "user.name=t", "-c", "user.email=t@example.invalid",
                 "commit", "-q", "-m", message)
    return _harness.git(root, "rev-parse", "HEAD").strip()


def _repo_cases(check):
    """`ordered_commits`, `block_probe` and `trace` over a real repository."""
    root = _harness.fixture_root("block-culprit-")
    repo = os.path.join(root, "repo")
    os.makedirs(repo)
    _harness.git(repo, "init", "-q")
    _write(repo, "mod.py", MOD)
    _write(repo, "tests/test_mod.py", SUITE)
    base = _commit(repo, "base")
    _write(repo, "notes.txt", "one\n")
    first = _commit(repo, "T1")
    _write(repo, "mod.py", MOD.replace("return 2", "return 3"))
    second = _commit(repo, "T2")
    _write(repo, "notes.txt", "two\n")
    third = _commit(repo, "T3")
    tasks = [{"id": "T3", "commit": third[:12]}, {"id": "T1", "commit": first},
             {"id": "T2", "commit": second}, {"id": "T0"},
             {"id": "TX", "commit": "0" * 40}]
    commits, left = M.ordered_commits(repo, base, tasks)
    check("rc1 the task commits come back oldest first as git orders the "
          "phase's range whatever order the plan lists them in, a short sha "
          "read whole, and a commit outside the range said and not run",
          commits == [("T1", first), ("T2", second), ("T3", third)]
          and len(left) == 1 and "TX's commit 000000000000 is not in" in left[0],
          repr((commits, left)))
    probe, close = M.block_probe(repo, "", "tests/test_mod.py", "b-block",
                                 [sys.executable])
    try:
        reads = [probe(base), probe(second), probe(first)]
        gone = M.block_probe(repo, "", "tests/test_mod.py", "z-block",
                             [sys.executable])
        try:
            absent = gone[0](third)
        finally:
            gone[1]()
    finally:
        close()
    listed = _harness.git(repo, "worktree", "list", "--porcelain")
    check("rp1 one block runs alone at each commit - green, red, green again "
          "as the probe moves back - a block the suite lacks reads absent, and "
          "closing leaves no worktree registered",
          reads == ["green", "red", "green"] and absent == "absent"
          and listed.count("worktree ") == 1, repr((reads, absent, listed)))
    traced = M.trace(
        [{"suite": "tests/test_mod.py", "label": "b-block", "cases": ["b1"]},
         {"suite": "tests/test_mod.py", "label": "a-block", "cases": ["a1"]}],
        base, commits, lambda suite, label: M.block_probe(
            repo, "", suite, label, [sys.executable]))
    check("rt1 tracing names T2 for the block its change turned red, and no "
          "task for a block green at the newest commit",
          [t["culprit"] for t in traced] == [("T2", second), None]
          and "not red at the newest task commit" in traced[1]["lines"][-1],
          repr(traced))
    shutil.rmtree(repo, ignore_errors=True)


STAGES = (("rb-block", "_red_cases"), ("cp-block", "_culprit_cases"),
          ("fx-block", "_fix_cases"), ("rc-block", "_repo_cases"))


if __name__ == "__main__":
    safe_stdio()
    raise SystemExit(_harness.staged_main(sys.argv[1:], STAGES, globals(),
                                          "block-culprit-"))
