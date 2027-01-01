#!/usr/bin/env python3
"""
The cases for `_block_culprit.py` - which task of a phase turned a staged
block red, by running that block alone at the phase's task commits.

`red_blocks`, `culprit`, `by_culprit` and `fix_task` are driven with data
alone; the ordering of the landings, the probe through a stand-in sweep, the
stale-tree sweep and the tracing run against a real git repository built in a
scratch directory and removed with it.

Exit codes (as a command): 0 selftest pass - 1 selftest fail - 2 usage error.
"""
import os
import subprocess
import sys

import _harness                                    # sets sys.path for scripts/ + hooks/
from _output import safe_stdio                     # noqa: E402
from _suite import remove_tree                     # noqa: E402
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
    """`red_blocks`: each failing case line placed in the block holding it,
    and every red no block can be named for said."""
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
    for label, steps, words in (
            ("a suite with no table", [_step(["tests/test_flat.py: FAIL f1 x"])],
             "not a staged suite"),
            ("a case no block holds", [_step(["tests/test_mod.py: FAIL z9 gone"])],
             "case z9 of tests/test_mod.py sits in no block"),
            ("a list cut at its bound", [_step(
                ["tests/test_mod.py: FAIL b1 two"],
                failingBasis="12 cases; the rest are not carried")],
             "were cut at their bound"),
            ("a block that did not report - a crash", [_step([
                "tests/test_mod.py: FAIL b-block DID NOT REPORT - its process "
                "ended without writing its cases"])],
             "block b-block of tests/test_mod.py ended without reporting"),
            ("a step that reached no verdict", [_step(
                ["tests/test_mod.py: FAIL b1 two"], outcome="timed-out")],
             "reached no verdict (timed-out)"),
            ("a red step with no case line (a linter)", [_step(
                [], name="ruff", failingBasis="no failing case readable")],
             "step ruff failed with no failing case this can place"),
            ("a failing line that is not a case", [_step(
                ["src/a.test.js > renders"], name="vitest")],
             "is not a case this can place")):
        blocks, unplaced = M.red_blocks(steps, text_of)
        check("rb2 %s is said rather than traced or skipped: %r"
              % (label, unplaced),
              blocks == [] and len(unplaced) == 1 and words in unplaced[0])
    blocks, unplaced = M.red_blocks([
        _step(["tests/test_mod.py: FAIL b1 two"]),
        _step([], name="ruff")], text_of)
    check("rb3 a placed red beside one that is not still says the other - the "
          "red is not all in blocks",
          [b["label"] for b in blocks] == ["b-block"] and len(unplaced) == 1
          and "ruff" in unplaced[0], repr((blocks, unplaced)))
    quiet = [_step(["tests/test_mod.py: FAIL b1 two"], exit=0),
             _step(["tests/test_mod.py: FAIL b1 two"], muted=True)]
    check("rb4 a green or muted step is no red at all",
          M.red_blocks(quiet, text_of) == ([], []),
          repr(M.red_blocks(quiet, text_of)))


def _culprit_cases(check):
    """`culprit`: newest red, base green, halving to the first red, and the
    answer read twice."""
    commits = [("T%d" % (i,), "c%d" % (i,)) for i in range(8)]

    def probe_of(states, base_state="green", flips=None):
        seen = []

        def probe(sha):
            seen.append(sha)
            got = base_state if sha == "base" else states[int(sha[1:])]
            if flips and sha in flips and seen.count(sha) > 1:
                return flips[sha]
            return got
        return probe, seen
    probe, seen = probe_of(["green"] * 5 + ["red"] * 3)
    index, lines = M.culprit("base", commits, probe)
    check("cp1 halving names the first red landing after a green base, running "
          "the block at fewer commits than the phase holds, and reads the "
          "culprit's landing and the one before it a second time",
          index == 5 and len(seen) < len(commits) and seen[-2:] == ["c5", "c4"]
          and "T5's landing c5 is the first that holds the red" in lines[-1],
          repr((index, seen, lines)))
    probe, seen = probe_of(["red"] * 8, base_state="absent")
    check("cp2 a block absent at the base reads as green there, so its first "
          "landing can be the one, the base read again",
          M.culprit("base", commits, probe)[0] == 0 and seen[-1] == "base",
          repr(seen))
    for label, states, base_state, words in (
            ("red already at the base", ["red"] * 8, "red", "already red at "
             "the phase's base"),
            ("green at the newest landing", ["red"] * 7 + ["green"], "green",
             "not red at the newest landing"),
            ("a run that did not answer", ["green", "green", "green",
                                           "error: crashed"] + ["red"] * 4,
             "green", "did not answer")):
        probe, _seen = probe_of(states, base_state)
        index, lines = M.culprit("base", commits, probe)
        check("cp3 %s names no task, said: %r" % (label, lines[-1:]),
              index is None and words in lines[-1])
    check("cp4 a phase with no task commit names no task, said",
          M.culprit("base", [], lambda sha: "red") == (
              None, ["the phase holds no task commit to run it at"]))
    for label, flips in (("the culprit's landing read green the second time",
                          {"c5": "green"}),
                         ("the landing before it read red the second time",
                          {"c4": "red"})):
        probe, _seen = probe_of(["green"] * 5 + ["red"] * 3, flips=flips)
        index, lines = M.culprit("base", commits, probe)
        check("cp5 %s - a flaky block - names no task, said" % (label,),
              index is None and "did not repeat the first" in lines[-1],
              repr(lines[-1:]))
    joint = commits[:5] + [(("T5", "T6"), "c5")] + commits[6:]
    probe, _seen = probe_of(["green"] * 5 + ["red"] * 3)
    index, lines = M.culprit("base", joint, probe)
    check("cp6 a landing several tasks share names none of them, said",
          index is None and "landed T5, T6 together" in lines[-1],
          repr(lines[-1:]))


def _fix_cases(check):
    """`by_culprit` and `fix_task`: one task per culprit, owing its blocks."""
    one = {"suite": "tests/test_mod.py", "label": "b-block",
           "cases": ["b1", "b2"], "culprit": ("P9.2", "abcdef0123456789")}
    two = {"suite": "tests/test_mod.py", "label": "a-block", "cases": ["a1"],
           "culprit": ("P9.2", "abcdef0123456789")}
    three = {"suite": "tests/test_lib.py", "label": "x-block", "cases": ["x1"],
             "culprit": ("P9.4", "1234567890abcdef")}
    groups = M.by_culprit([one, three, two])
    check("fx1 blocks traced to one task are one group, in the order met - one "
          "fix task per culprit, never one per block",
          [(t, [b["label"] for b in bs]) for t, _s, bs in groups]
          == [("P9.2", ["b-block", "a-block"]), ("P9.4", ["x-block"])],
          repr(groups))
    title, files, description, owed = M.fix_task(
        "P9.2", "abcdef0123456789", [one, two],
        {"id": "P9.2", "files": ["mod.py", "tests/test_mod.py"]}, "run-7")
    check("fx2 the fix task owes exactly its culprit's blocks, its files are "
          "the culprit's with each suite once, and its description names the "
          "landing, every block's cases, the run and how to run them",
          owed == {"tests/test_mod.py": ["b-block", "a-block"]}
          and files == ["mod.py", "tests/test_mod.py"]
          and "P9.2" in title and "b-block of tests/test_mod.py" in title
          and all(w in description for w in (
              "P9.2's landing abcdef012345", "b-block of tests/test_mod.py "
              "(cases b1, b2)", "run run-7",
              "tests/test_mod.py --blocks tests/test_mod.py=b-block,a-block")),
          repr((title, files, description, owed)))
    _t, files, _d, _o = M.fix_task("P9.4", "1234567890abcdef", [three],
                                   {"files": ["lib.py"]}, "run-7")
    check("fx3 a culprit that did not declare the suite gets it added",
          files == ["lib.py", "tests/test_lib.py"], repr(files))


# What `block_probe` reads from: the project's sweep, spelled as its output is
# read (`_runner_output.sweep_summary`, `sweep_failing_cases`). This one runs
# the chosen block of the suite and prints its verdict in the sweep's shape.
SWEEP = ("import subprocess\nimport sys\n\n"
         "suite = sys.argv[1]\n"
         "label = sys.argv[sys.argv.index('--blocks') + 1].split('=', 1)[1]\n"
         "done = subprocess.run([sys.executable, suite, '--selftest', '--stage', "
         "label], stdout=subprocess.PIPE, stderr=subprocess.STDOUT)\n"
         "text = done.stdout.decode()\n"
         "cases = sum(1 for ln in text.splitlines() "
         "if ln.startswith(('PASS ', 'FAIL ')))\n"
         "if done.returncode == 0:\n"
         "    print('PASS  %s' % suite)\n"
         "    print('1/1 files ok, %d cases' % cases)\n"
         "    raise SystemExit(0)\n"
         "print('FAIL  %s: exit %d' % (suite, done.returncode))\n"
         "print('--- %s: exit %d ---' % (suite, done.returncode))\n"
         "print(text)\n"
         "print('0/1 files ok, %d cases' % cases)\n"
         "raise SystemExit(1)\n")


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


_B = {"suite": "tests/test_mod.py", "label": "b-block", "cases": ["b1"]}
_A = {"suite": "tests/test_mod.py", "label": "a-block", "cases": ["a1"]}


def _repo_cases(check):
    """`ordered_commits`, `block_probe`, `sweep_stale` and `trace` over a real
    repository."""
    root = _harness.fixture_root("block-culprit-")
    repo = os.path.join(root, "repo")
    os.makedirs(repo)
    try:
        _repo_body(check, repo)
    finally:
        remove_tree(repo)


def _repo_body(check, repo):
    _harness.git(repo, "init", "-q")
    _write(repo, "mod.py", MOD)
    _write(repo, "tests/test_mod.py", SUITE)
    _write(repo, "tools/sweep-selftests.py", SWEEP)
    base = _commit(repo, "base")
    trunk = _harness.git(repo, "rev-parse", "--abbrev-ref", "HEAD").strip()
    _write(repo, "notes.txt", "one\n")
    first = _commit(repo, "T1")
    _write(repo, "mod.py", MOD.replace("return 2", "return 3"))
    second = _commit(repo, "T2")
    _harness.git(repo, "checkout", "-q", "-b", "side")
    _write(repo, "side.txt", "side\n")
    side = _commit(repo, "T4 on a side branch")
    _harness.git(repo, "checkout", "-q", trunk)
    _write(repo, "notes.txt", "two\n")
    third = _commit(repo, "T3")
    _harness.git(repo, "-c", "user.name=t", "-c", "user.email=t@example.invalid",
                 "merge", "-q", "--no-ff", "-m", "land T4", "side")
    landed = _harness.git(repo, "rev-parse", "HEAD").strip()
    tasks = [{"id": "T3", "commit": third[:12]}, {"id": "T1", "commit": first},
             {"id": "T2", "commit": second}, {"id": "T0"},
             {"id": "T4", "commit": side},
             {"id": "TX", "commit": "0" * 40}, {"id": "TB", "commit": base}]
    commits, left = M.ordered_commits(repo, base, tasks)
    check("rc1 the landings come back in first-parent order whatever order the "
          "plan lists them in, a short sha read whole, a task landed by a merge "
          "at that merge, and a commit that did not land past the base said and "
          "not run",
          commits == [("T1", first), ("T2", second), ("T3", third),
                      ("T4", landed)]
          and len(left) == 2 and "TX's commit 000000000000 did not land" in left[0]
          and "TB's commit" in left[1], repr((commits, left)))
    probe, close = M.block_probe(repo, "", _B, [sys.executable])
    try:
        reads = [probe(base), probe(second), probe(first)]
        gone = M.block_probe(repo, "", dict(_B, label="z-block"),
                             [sys.executable])
        try:
            absent = gone[0](third)
        finally:
            gone[1]()
    finally:
        close()
    listed = _harness.git(repo, "worktree", "list", "--porcelain")
    check("rp1 one block runs alone through the project's sweep at each commit "
          "- green, red, green again as the probe moves back - a block the "
          "suite lacks reads absent, and closing leaves no worktree registered",
          reads == ["green", "red", "green"] and absent == "absent"
          and listed.count("worktree ") == 1, repr((reads, absent, listed)))
    _write(repo, "mod.py", "raise ImportError('broken at this commit')\n")
    broken = _commit(repo, "a commit whose module does not import")
    probe, close = M.block_probe(repo, "", _B, [sys.executable])
    try:
        crashed = probe(broken)
        other = M.block_probe(repo, "", dict(_B, cases=["b2"]),
                              [sys.executable])
        try:
            elsewhere = other[0](second)
        finally:
            other[1]()
    finally:
        close()
    check("rp2 a crash at a commit, and a red that is not the block's own red "
          "case, each read as an error - never red, so no task is blamed: %r"
          % ((crashed, elsewhere),),
          M.is_error(crashed) and "crash or another case" in crashed
          and M.is_error(elsewhere) and "without reporting b2" in elsewhere)
    memo = {}
    probe, close = M.block_probe(repo, "", _B, [sys.executable], memo=memo)
    try:
        first_reads = [probe(second), probe(second)]
    finally:
        close()
    probe, close = M.block_probe(repo, "", _B, ["/nonexistent/interpreter"],
                                 memo=memo)
    try:
        replayed = [probe(second), probe(second), probe(base)]
    finally:
        close()
    check("rp3 a probe resumed from its memo replays each reading it holds, in "
          "order, and runs only past them",
          first_reads == ["red", "red"] and replayed[:2] == ["red", "red"]
          and M.is_error(replayed[2]) and memo[second] == ["red", "red"],
          repr((first_reads, replayed, memo)))
    probe, close = M.block_probe(repo, "", _B, [sys.executable], deadline=10,
                                 clock=lambda: 11)
    try:
        spent = probe(second)
    finally:
        close()
    check("rp4 a probe past the tracing's deadline runs nothing and reads an "
          "error naming the budget",
          M.is_error(spent) and "time budget was spent" in spent, repr(spent))
    stale = M.probe_tree(repo, pid=_dead_pid())
    os.makedirs(os.path.join(stale, "tree"))
    mine = M.probe_tree(repo)
    os.makedirs(mine, exist_ok=True)
    try:
        gone = M.sweep_stale(repo)
        check("rs1 a probe tree whose process is gone is removed when the next "
              "tracing starts",
              os.path.basename(stale) in gone and not os.path.isdir(stale),
              repr(gone))
    finally:
        remove_tree(stale)
        remove_tree(mine)
    traced = M.trace([_B, _A], base, commits, lambda block: M.block_probe(
        repo, "", block, [sys.executable]))
    check("rt1 tracing names T2 for the block its change turned red, and no "
          "task for a block green at the newest landing",
          [t["culprit"] for t in traced] == [("T2", second), None]
          and "not red at the newest landing" in traced[1]["lines"][-1],
          repr(traced))


_SUITE_S = "tests/test_s.py"


def _clean_row(head, exit_code, suite=_SUITE_S, digest=None):
    """A recorded run whose tested tree was commit `head` itself, one derived
    step over `suite` exiting `exit_code` - naming the suite failing when red."""
    step = {"name": "affected/python: %s" % (suite,), "exit": exit_code}
    if exit_code:
        step.update(failingSuites=[suite], failingSuitesBasis=(
            "the 1 suite file(s) pytest %s, read from its lines"
            % (M._evio.NAMED_FAILING,)))
    return {"runId": "run-%s-%d" % (head[:4], exit_code),
            "testedState": {"head": head, "dirtyDigest": digest
                            or M._evio.CLEAN_DIRTY_DIGEST}, "steps": [step]}


def _suite_red_cases(check):
    """`suite_readings` and `red_landing`: where a suite's red began on the
    phase's line, read off recorded runs alone."""
    fork, l1, l2, l3 = "f0" * 20, "a1" * 20, "b2" * 20, "c3" * 20
    rows = [_clean_row(fork, 0), _clean_row(l1, 1),
            _clean_row(l2, 1, digest="sha256:not-clean"),
            _clean_row(l3, 1, suite="tests/test_other.py"),
            {"runId": "task", M._evio.BASE_RED_KEY: {
                "head": l2, "atBase": [_SUITE_S], "introduced": []}},
            {"runId": "task2", M._evio.BASE_RED_KEY: {
                "head": l3, "atBase": [], "introduced": ["sub/" + _SUITE_S]}},
            "not a row"]
    got = M.suite_readings(rows, _SUITE_S)
    check("sr1 a suite's readings: green and red from runs whose tree was the "
          "commit, red at a base reading's head for a suite it holds at base and "
          "green for one it holds introduced - never a run over uncommitted work "
          "or another suite's red: %r" % (got,),
          got == [(fork, M.GREEN), (l1, M.RED), (l2, M.RED), (l3, M.GREEN)])
    line = [l1, l2, l3]
    commits = [("P1.1", l1), ("P1.2", l2), (("P1.3", "P1.4"), l3)]
    one = M.red_landing(fork, line, commits,
                        [(fork, M.GREEN), (l1, M.GREEN), (l2, M.RED), (l3, M.RED)])
    check("sr2 green at the landing before and red at the next: the red began "
          "at that one landing: %r" % (one,),
          one == ("introduced", [("P1.2", l2)]))
    several = M.red_landing(fork[:12], line, commits,
                            [(fork, M.GREEN), (l3[:10], M.RED)])
    check("sr3 landings the readings do not separate are all named, a short "
          "sha matching its commit: %r" % (several,),
          several == ("introduced", [("P1.1", l1), ("P1.2", l2),
                                     (("P1.3", "P1.4"), l3)]))
    at_fork = M.red_landing(fork, line, commits,
                            [(fork, M.RED), (l1, M.GREEN), (l2, M.RED)])
    check("sr4 THE TWIN: a red the fork point itself holds is the phase base's, "
          "whatever the landings after it read: %r" % (at_fork,),
          at_fork == ("at-phase-base", []))
    unplaced = [M.red_landing(fork, line, commits, r) for r in (
        [(l2, M.RED)], [(fork, M.GREEN), ("d4" * 20, M.RED)], [],
        [(l2, M.GREEN), (l1, M.RED)])]
    check("sr5 no green before the first red, a red off the line, no reading, "
          "and a green only after the red each leave the landing unknown: %r"
          % (unplaced,),
          unplaced == [("unknown", [])] * 4)
    flaky = [M.red_landing(fork, line, commits, r) for r in (
        [(fork, M.GREEN), (l1, M.RED), (l1, M.GREEN)],
        [(fork, M.GREEN), (l1, M.RED), (l2, M.GREEN)],
        [(fork, M.RED), (fork, M.GREEN)])]
    check("sr6 a red no later reading holds - a red and a green at one landing, "
          "a red a later landing reads green, a red and a green at the fork "
          "point - names no landing: %r" % (flaky,),
          flaky == [("unknown", [])] * 3)
    held = M.red_landing(fork, line, commits,
                         [(fork, M.GREEN), (l1, M.RED), (l2, M.GREEN),
                          (l3, M.RED)])
    check("sr7 THE TWIN: an early red a green contradicts is passed over, and "
          "the red that follows the last green names its landing: %r" % (held,),
          held == ("introduced", [(("P1.3", "P1.4"), l3)]))


def _dead_pid():
    """A pid no process holds: a child that has exited and been reaped."""
    done = subprocess.Popen([sys.executable, "-c", "pass"])
    done.wait()
    return done.pid


STAGES = (("rb-block", "_red_cases"), ("cp-block", "_culprit_cases"),
          ("fx-block", "_fix_cases"), ("rc-block", "_repo_cases"),
          ("sr-block", "_suite_red_cases"))


if __name__ == "__main__":
    safe_stdio()
    raise SystemExit(_harness.staged_main(sys.argv[1:], STAGES, globals(),
                                          "block-culprit-"))
