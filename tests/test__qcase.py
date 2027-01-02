#!/usr/bin/env python3
"""
The cases for `tools/quality/_qcase.py` - the case and candidate records, the
fresh tree, the patch reader and the one metric shape every scorer module
builds on.

The patch reader is checked against a diff git itself wrote over a scratch
repository rather than a hand-typed one: a modification, a deletion, a new
file and a binary change in one patch, plus the two content lines that look
like file headers - a markdown rule removed (`----` on the wire) and a line
`++x` added (`+++x`). A reader that took those for headers would under-count
exactly the documents the docs criteria read.

Exit codes (as a command): 0 selftest pass - 1 selftest fail - 2 usage error.
"""

import json
import os
import stat
import sys

import _harness                                    # sets sys.path for scripts/ + hooks/
from _output import safe_stdio                     # noqa: E402

sys.path.insert(0, os.path.join(_harness.TOOLS_DIR, "quality"))
import _qcase as M                                 # noqa: E402


def _write(path, data):
    parent = os.path.dirname(path)
    if parent and not os.path.isdir(parent):
        os.makedirs(parent)
    with open(path, "wb") as fh:
        fh.write(data)


def _repo(root):
    """`(repo, base, patch_text)`: a repository whose base holds four files
    and a patch over it touching each in a different way."""
    repo = os.path.join(root, "repo")
    os.makedirs(repo)
    _harness.git(repo, "init", "-q")
    _harness.git(repo, "config", "user.name", "fixture")
    _harness.git(repo, "config", "user.email", "fixture@invalid")
    _harness.git(repo, "config", "core.autocrlf", "false")
    _write(os.path.join(repo, "a.py"), b"one\ntwo\nthree\n")
    _write(os.path.join(repo, "doc.md"), b"# T\n\n---\n\ntext\n")
    _write(os.path.join(repo, "img.bin"), b"x\0y")
    _write(os.path.join(repo, "gone.txt"), b"bye\n")
    _harness.git(repo, "add", "-A")
    _harness.git(repo, "commit", "-q", "--no-verify", "-m", "base")
    base = _harness.git(repo, "rev-parse", "HEAD").strip()
    _write(os.path.join(repo, "a.py"), b"one\nTWO\nthree\nfour\n")
    _write(os.path.join(repo, "doc.md"), b"# T\n\n\ntext\n++x\n")
    _write(os.path.join(repo, "img.bin"), b"x\0z")
    os.remove(os.path.join(repo, "gone.txt"))
    _write(os.path.join(repo, "new.py"), b"n\n")
    _harness.git(repo, "add", "-A")
    patch = _harness.git(repo, "diff", "--cached", "--binary", base)
    _harness.git(repo, "commit", "-q", "--no-verify", "-m", "ref")
    return repo, base, patch


def _record_cases(check, root):
    d = os.path.join(root, "records")
    os.makedirs(d)
    with open(os.path.join(d, "case.json"), "w") as fh:
        json.dump({"id": "x", "repo": "r", "base": "b", "task": "t"}, fh)
    ok, err = _harness.attempt(M.load_case, d)
    check("q1 a case missing required keys is refused, naming each missing key",
          not ok and err.startswith("CaseError")
          and "files, reference" in err, err)
    with open(os.path.join(d, "candidate.json"), "w") as fh:
        json.dump({"case": "x", "arm": "bare", "draw": 1}, fh)
    ok, err = _harness.attempt(M.load_candidate, d)
    check("q2 a candidate without a patch is refused, naming it",
          not ok and err.startswith("CaseError") and err.endswith("patch"), err)
    with open(os.path.join(d, "case.json"), "w") as fh:
        json.dump({"id": "x", "repo": "r", "base": "b", "task": "t",
                   "files": [], "reference": {"commit": "c"}}, fh)
    rec = M.load_case(os.path.relpath(d))
    check("q3 a complete case loads with its directory made absolute, and a "
          "relative path it names resolves against that directory",
          rec["dir"] == os.path.abspath(d)
          and M.case_path(rec, "r") == os.path.join(os.path.abspath(d), "r"), rec)


def _tree_cases(check, root, repo, base, patch):
    case = {"dir": root, "repo": repo, "base": base}
    good = os.path.join(root, "good.patch")
    with open(good, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(patch)
    tree, problem = M.fresh_tree(case, good)
    try:
        with open(os.path.join(tree, "a.py"), "rb") as fh:
            body = fh.read()
        message = _harness.git(tree, "log", "-1", "--format=%s").strip()
        status = _harness.git(tree, "status", "--porcelain")
        gone = os.path.exists(os.path.join(tree, "gone.txt"))
    finally:
        M.remove_tree(tree)
    check("q4 a patch that applies gives a clean tree holding it, committed",
          problem is None and body == b"one\nTWO\nthree\nfour\n"
          and message == "candidate" and status == "" and not gone,
          (problem, body, message, status))
    check("q5 remove_tree removes the scratch root, read-only git objects "
          "included", not os.path.exists(os.path.dirname(tree)))

    bad = os.path.join(root, "bad.patch")
    with open(bad, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(patch.replace(" three\n", " THREE\n", 1))
    tree, problem = M.fresh_tree(case, bad)
    M.remove_tree(tree)
    check("q6 a patch that does not apply is its own result, apply-failed - "
          "never an empty diff scored as a clean one",
          problem is not None and problem.startswith("apply-failed: "), problem)
    tree, problem = M.fresh_tree(case, None)
    try:
        head = _harness.git(tree, "rev-parse", "HEAD").strip()
    finally:
        M.remove_tree(tree)
    check("q7 with no patch the tree is the base itself", problem is None
          and head == base, (problem, head))
    tree, problem = M.fresh_tree({"dir": root, "repo": repo, "base": "0" * 40},
                                 None)
    M.remove_tree(tree)
    check("q8 a base the repository does not hold is checkout-failed",
          problem is not None and problem.startswith("checkout-failed: "), problem)


def _patch_cases(check, patch):
    got = M.parse_patch(patch)
    check("q9 a modification: added and removed line numbers, one hunk",
          got["a.py"] == {"added": [2, 4], "removed": [2], "binary": False,
                          "status": "M", "hunks": 1}, got.get("a.py"))
    check("q10 a new file is status A, a deleted one D",
          got["new.py"]["status"] == "A" and got["new.py"]["added"] == [1]
          and got["gone.txt"]["status"] == "D"
          and got["gone.txt"]["removed"] == [1], (got["new.py"], got["gone.txt"]))
    check("q11 a binary change is flagged and carries no line",
          got["img.bin"] == {"added": [], "removed": [], "binary": True,
                             "status": "M", "hunks": 0}, got.get("img.bin"))
    check("q12 a removed markdown rule and an added `++x` line are content, "
          "not file headers: each is counted",
          got["doc.md"]["removed"] == [3] and got["doc.md"]["added"] == [5],
          got.get("doc.md"))
    check("q13 every file of the patch is read, and no other",
          sorted(got) == ["a.py", "doc.md", "gone.txt", "img.bin", "new.py"],
          sorted(got))


def _reference_cases(check, root, repo, base, patch):
    ref = _harness.git(repo, "rev-parse", "HEAD").strip()
    from_commit = M.reference_patch({"dir": root, "repo": repo, "base": base,
                                     "reference": {"commit": ref}})
    check("q14 a reference commit is read as the diff from the base",
          from_commit == patch, len(from_commit))
    p = os.path.join(root, "ref.patch")
    with open(p, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("PATCH TEXT\n")
    from_file = M.reference_patch({"dir": root, "repo": repo, "base": base,
                                   "reference": {"patch": "ref.patch"}})
    check("q15 a reference patch file is read as written", from_file == "PATCH TEXT\n",
          from_file)
    ok, err = _harness.attempt(M.reference_patch,
                               {"dir": root, "repo": repo, "base": base,
                                "reference": {"commit": "0" * 40}})
    check("q16 a reference commit the repository lacks is refused, not read "
          "as an empty reference", not ok and err.startswith("CaseError"), err)


def _metric_cases(check):
    ok, err = _harness.attempt(M.metric, "S1", 1, "gate", "")
    check("q17 a metric with an empty basis is refused", not ok
          and "no basis" in err, err)
    ok, err = _harness.attempt(M.metric, "S1", 1, "score", "basis")
    check("q18 a metric with a kind outside KINDS is refused", not ok
          and "kind" in err, err)
    na = M.not_applicable("S1", "gate", "no patch")
    check("q19 not_applicable is value None with the reason as its basis",
          na == {"metric": "S1", "value": None, "kind": "gate",
                 "basis": "not computed: no patch", "items": []}, na)
    check("q20 is_test_path: under tests/, test_*.py and *_test.py are tests; "
          "a module with test in its name is not",
          [M.is_test_path(p) for p in ("tests/a.py", "x/tests/b.md", "test_c.py",
                                       "d_test.py", "src/contest.py",
                                       "src/attest.py")]
          == [True, True, True, True, False, False])
    code, out = M.run([sys.executable, "-c",
                       "import sys, time; sys.stdout.write('partial');"
                       "sys.stdout.flush(); time.sleep(30)"], None, timeout=2)
    check("q21 a command past its timeout is exit None with its partial output, "
          "never an exception", code is None and out == "partial", (code, out))
    code, out = M.run([sys.executable, "-c",
                       "import sys; sys.stderr.write('e'); sys.exit(3)"], None)
    check("q22 a failing command keeps its exit code and its stderr",
          code == 3 and out == "e", (code, out))
    crit = M.load_criteria()
    kinds = set(v["kind"] for v in crit["criteria"].values())
    check("q23 every kind criteria.json declares is one metric accepts",
          kinds <= set(M.KINDS), sorted(kinds))


def _readonly_cases(check, root):
    scratch = os.path.join(root, "ro")
    os.makedirs(os.path.join(scratch, "tree", "objects"))
    leaf = os.path.join(scratch, "tree", "objects", "pack")
    _write(leaf, b"x")
    os.chmod(leaf, stat.S_IREAD)
    os.chmod(os.path.dirname(leaf), stat.S_IREAD | stat.S_IEXEC)
    M.remove_tree(os.path.join(scratch, "tree"))
    check("q24 remove_tree clears a directory it cannot write into",
          not os.path.exists(scratch))


def _bookkeeping_repo(root):
    """`(repo, base, patch_bytes)`: a base holding one source file, and a patch
    that changes it (with a line that is not UTF-8) and also writes a plan file,
    a journal row and a session state file - the bookkeeping a driven run
    commits beside its work."""
    repo = os.path.join(root, "bk-repo")
    os.makedirs(repo)
    _harness.git(repo, "init", "-q")
    _harness.git(repo, "config", "user.name", "fixture")
    _harness.git(repo, "config", "user.email", "fixture@invalid")
    _harness.git(repo, "config", "core.autocrlf", "false")
    _write(os.path.join(repo, "src", "a.py"), b"A = 1\n")
    _harness.git(repo, "add", "-A")
    _harness.git(repo, "commit", "-q", "--no-verify", "-m", "base")
    base = _harness.git(repo, "rev-parse", "HEAD").strip()
    _write(os.path.join(repo, "src", "a.py"), b"A = 1\nB = '\xe9'\n")
    _write(os.path.join(repo, "docs", "audit", "phases", "P1.json"), b"{}\n")
    _write(os.path.join(repo, "docs", "audit", "journal", "x.jsonl"), b"{}\n")
    _write(os.path.join(repo, ".claude", "state", "s.json"), b"{}\n")
    _harness.git(repo, "add", "-A")
    # Written to a file by git itself, so the patch keeps its bytes: the
    # helper that runs git decodes what it prints.
    out = os.path.join(root, "bk-raw.patch")
    _harness.git(repo, "diff", "--cached", "--binary", "--output=" + out, base)
    with open(out, "rb") as fh:
        patch = fh.read()
    _harness.git(repo, "reset", "-q", "--hard", base)
    return repo, base, patch


def _bookkeeping_cases(check, root):
    globs = M.load_criteria()["bookkeeping_globs"]
    check("q25 glob_match: `**` crosses directories, `*` stays in one, and a "
          "glob is anchored at the repository root",
          [M.glob_match(p, g) for p, g in (
              ("docs/audit/journal/2026/x.jsonl", "docs/audit/**"),
              (".claude/state/s.json", ".claude/state/**"),
              ("changelog.d/T-1.fixed.md", "changelog.d/*.md"),
              ("changelog.d/sub/T-1.fixed.md", "changelog.d/*.md"),
              ("src/.claude/state/x.py", ".claude/state/**"),
              ("docs/auditx/y.md", "docs/audit/**"))]
          == [True, True, True, False, False, False])
    check("q25b a `**/` stands for any run of directories, none included: "
          "`**/*.png` holds an image at the root and deeper down, and "
          "`examples/**/*.html` one directly under examples/",
          [M.glob_match(p, g) for p, g in (
              ("img.png", "**/*.png"),
              ("docs/screenshots/a.png", "**/*.png"),
              ("examples/x.html", "examples/**/*.html"),
              ("examples/shop/x-audit.html", "examples/**/*.html"),
              ("img.pngx", "**/*.png"),
              ("other/x.html", "examples/**/*.html"))]
          == [True, True, True, True, False, False])
    repo, base, patch = _bookkeeping_repo(root)
    kept, dropped = M.drop_bookkeeping(patch, globs)
    check("q26 drop_bookkeeping removes every plan, journal and .claude/ section "
          "and names each, keeping the work byte for byte",
          dropped == [".claude/state/s.json", "docs/audit/journal/x.jsonl",
                      "docs/audit/phases/P1.json"]
          and sorted(M.parse_patch(kept.decode("latin-1"))) == ["src/a.py"]
          and b"\xe9" in kept and isinstance(kept, bytes), (dropped, kept[:300]))
    check("q26b the repository's own tooling under .claude/ is work, not "
          "bookkeeping: a hook or a setting a task changes is scored",
          [any(M.glob_match(p, g) for g in globs) for p in (
              ".claude/hooks/guard.py", ".claude/settings.json",
              ".claude/state/x.json", ".claude/settings.local.json")]
          == [False, False, True, True], globs)
    text = patch.decode("utf-8", "replace")
    same, none = M.drop_bookkeeping(text, ["nothing/**"])
    only, all_dropped = M.drop_bookkeeping(
        M.drop_bookkeeping(text, ["src/**"])[0], globs)
    check("q27 nothing matching returns the patch unchanged; a patch of "
          "bookkeeping only is left empty, preamble and all",
          same is text and none == [] and only == "" and len(all_dropped) == 3,
          (none, only[:80], all_dropped))

    case = {"dir": root, "repo": repo, "base": base}
    mixed = os.path.join(root, "mixed.patch")
    _write(mixed, patch)
    tree, problem = M.fresh_tree(case, mixed)
    try:
        with open(os.path.join(tree, "src", "a.py"), "rb") as fh:
            body = fh.read()
        plan = os.path.exists(os.path.join(tree, "docs", "audit"))
        state = os.path.exists(os.path.join(tree, ".claude"))
        status = _harness.git(tree, "status", "--porcelain")
        beside = sorted(os.listdir(os.path.dirname(tree)))
    finally:
        M.remove_tree(tree)
    check("q28 the fresh tree holds the work and none of the bookkeeping, the "
          "non-UTF-8 line intact; the filtered patch sits beside the tree",
          problem is None and body == b"A = 1\nB = '\xe9'\n" and not plan
          and not state and status == ""
          and beside == ["patch-without-bookkeeping", "tree"],
          (problem, body, plan, state, status, beside))

    for label, data in (("empty", b""), ("bookkeeping only",
                                         M.drop_bookkeeping(patch, ["src/**"])[0])):
        path = os.path.join(root, "nothing.patch")
        _write(path, data)
        tree, problem = M.fresh_tree(case, path)
        # Read without raising: a tree that failed to build has no HEAD~1, and
        # the check below is what must say so.
        try:
            parent = M.run(["git", "rev-parse", "HEAD~1"], tree)[1].strip()
            message = M.run(["git", "log", "-1", "--format=%s"], tree)[1].strip()
            changed = M.run(["git", "diff", "--name-only", base, "HEAD"], tree)[1]
        finally:
            M.remove_tree(tree)
        check("q29 %s: the patch changes nothing, so the tree is the base with "
              "the empty candidate commit on top - never apply-failed" % (label,),
              problem is None and parent == base and message == "candidate"
              and changed == "", (problem, parent, message, changed))

    cand_dir = os.path.join(root, "bk-cand")
    _write(os.path.join(cand_dir, "candidate.patch"), patch)
    cand = {"dir": cand_dir, "patch": "candidate.patch"}
    check("q30 candidate_patch is the filtered text the tree was built from, "
          "and candidate_bookkeeping names what it left out",
          sorted(M.parse_patch(M.candidate_patch(cand))) == ["src/a.py"]
          and M.candidate_bookkeeping(cand) == dropped,
          (sorted(M.parse_patch(M.candidate_patch(cand))),
           M.candidate_bookkeeping(cand)))


def _scratch_cases(check, root):
    area = os.path.join(root, "scratch")
    # Whatever lies above the fixture root is the machine's; a directory
    # below it holding no marker must answer the same as the root does.
    outer = M.project_marker_above(root)
    clean = os.path.join(area, "clean", "deep")
    os.makedirs(clean)
    check("q31 with no marker below the fixture root, the nearest marker of a "
          "deep directory is the fixture root's own",
          M.project_marker_above(clean) == outer, (outer,
                                                  M.project_marker_above(clean)))
    planted = {}
    for name, make in (("git-dir", lambda p: os.makedirs(os.path.join(p, ".git"))),
                       ("git-file", lambda p: _write(os.path.join(p, ".git"),
                                                     b"gitdir: elsewhere\n")),
                       ("claude-dir", lambda p: os.makedirs(os.path.join(p,
                                                                        ".claude")))):
        top = os.path.join(area, name)
        os.makedirs(os.path.join(top, "a", "b"))
        make(top)
        planted[name] = (os.path.realpath(os.path.join(top, ".git" if "git" in name
                                                       else ".claude")),
                         M.project_marker_above(os.path.join(top, "a", "b")))
    claude_file = os.path.join(area, "claude-file")
    os.makedirs(os.path.join(claude_file, "a"))
    _write(os.path.join(claude_file, ".claude"), b"not a directory\n")
    check("q32 a .git directory, the .git file a linked worktree holds, and a "
          ".claude directory above a path are each found; a .claude that is a "
          "file is not a project",
          all(want == got for want, got in planted.values())
          and M.project_marker_above(os.path.join(claude_file, "a")) == outer,
          planted)
    under = os.path.join(area, "claude-dir", "a", "b")
    ok, err = _harness.attempt(M.scratch_parent, under)
    check("q33 a scratch directory under a .claude directory is refused, "
          "naming the marker and the way out",
          not ok and err.startswith("CaseError")
          and planted["claude-dir"][0] in err and "--tmp" in err, err)
    ok, err = _harness.attempt(M.scratch_parent, os.path.join(area, "nowhere"))
    check("q34 a scratch directory that does not exist is refused",
          not ok and "is not a directory" in err, err)
    held = os.environ.get(M.SCRATCH_ENV)
    os.environ[M.SCRATCH_ENV] = under
    try:
        ok, err = _harness.attempt(M.scratch_parent)
        named, _e = _harness.attempt(M.scratch_parent, clean)
    finally:
        if held is None:
            os.environ.pop(M.SCRATCH_ENV, None)
        else:
            os.environ[M.SCRATCH_ENV] = held
    check("q35 with no directory named, QUALITY_TMP is the scratch directory "
          "checked; a directory named wins over it",
          not ok and planted["claude-dir"][0] in err
          and (named if outer is None else not named), (err, named, outer))
    env = M.candidate_env(os.path.join(area, "env"))
    tmp = os.path.join(area, "env", "tmp")
    check("q36 a candidate's commands get a temp directory of their own beside "
          "their home, under every name a child reads it from",
          [env.get(n) for n in ("TMPDIR", "TEMP", "TMP")] == [tmp, tmp, tmp]
          and os.path.isdir(tmp), [env.get(n) for n in ("TMPDIR", "TEMP", "TMP")])


def _cases(check):
    root = _harness.fixture_root("q-case-")
    repo, base, patch = _repo(root)
    _harness.stage(check, "q1 records", lambda c: _record_cases(c, root))
    _harness.stage(check, "q4 trees", lambda c: _tree_cases(c, root, repo, base,
                                                              patch))
    _harness.stage(check, "q9 patches", lambda c: _patch_cases(c, patch))
    _harness.stage(check, "q14 references",
                   lambda c: _reference_cases(c, root, repo, base, patch))
    _harness.stage(check, "q17 metrics", _metric_cases)
    _harness.stage(check, "q24 read-only", lambda c: _readonly_cases(c, root))
    _harness.stage(check, "q25 bookkeeping", lambda c: _bookkeeping_cases(c, root))
    _harness.stage(check, "q31 scratch", lambda c: _scratch_cases(c, root))


def _selftest():
    return _harness.run(_cases)


if __name__ == "__main__":
    safe_stdio()
    if "--selftest" in sys.argv[1:]:
        raise SystemExit(_selftest())
    sys.stderr.write("usage: test__qcase.py --selftest\n")
    raise SystemExit(2)
