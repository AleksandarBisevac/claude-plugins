#!/usr/bin/env python3
"""
The cases for `manage-worktrees.py` — the account of what `/audit:worktree` created.

WHAT IS PINNED, and why each one is here rather than trusted:

- **The two do-nothing outcomes, in BOTH directions.** "There was no worktree to
  look at" (exit 5) and "every worktree was examined and none needed anything"
  (exit 0) are two states of the world that an empty action list renders identically.
  One case asserts each, and the second is the one that looks vacuous and is the only
  one that fails when the empty branch becomes unconditional.
- **A stranger survives AND is named.** Surviving without being named is a silent
  skip, and a silent skip over somebody's unrelated worktree is indistinguishable
  from not having looked.
- **Provenance, in BOTH directions.** The same repository is swept or spared by the
  presence of one marker file. A single case either way would prove nothing: "the
  sweep refused" and "the sweep checks whose worktree it is" look identical from one
  side. `--include-strangers` was tested here once and is gone with the flag — it
  adopted foreign worktrees on a guessed parent, which is the property these cases
  now forbid.
- **Settlement, one mark at a time.** Sign-off not passed, a task still open, no
  `mergedAt` — each spares the worktree and each names ITS own reason, because
  "not cleaned up" without saying which mark is missing is a report nobody can act
  on.
- **`--apply` with no verb is a usage error.** "Sweep everything" is never inferred
  from having found something to do.
- **The phase id is sanitised into the directory name**, which the prose never did:
  an id carrying a path separator composed a path outside the intended parent.
- **`remove` refuses a dirty tree, an unreadable tree, and the tree it is standing
  in** — the last of which git does not ask about at all.

Exit codes (as a command): 0 selftest pass - 1 selftest fail - 2 usage error.
"""
import contextlib
import io
import json
import ntpath
import os
import subprocess
import sys

import _harness                                    # sets sys.path for scripts/ + hooks/
from _output import safe_stdio                     # noqa: E402
import _loader                                     # noqa: E402

M = _loader.load_script("manage-worktrees.py")

# The phases are SETTLED by construction — signed off, no task left open, mergedAt
# recorded — because `cleanup_plan` fails closed and a fixture that left any of the
# three out would refuse every sweep and pass its assertions for the wrong reason.
# The cases that WITHHOLD settlement say so in their own phase dict.
PLAN = {"meta": {"developmentBranch": "dev", "branchPrefix": "audit"},
        "phases": [{"id": "P2", "title": "Two", "branch": "audit/p2-two",
                    "status": "done", "mergedAt": "2026-01-01T00:00:00Z",
                    "tasks": [{"id": "P2.1", "status": "done"}]},
                   {"id": "P3", "title": "Three", "branch": "audit/p3-three",
                    "parentBranch": "release/1.2",
                    "status": "done", "mergedAt": "2026-01-01T00:00:00Z",
                    "tasks": []}]}

LIST = ("worktree /repo\nHEAD aaa\nbranch refs/heads/dev\n\n"
        "worktree /wt-p2\nHEAD bbb\nbranch refs/heads/audit/p2-two\n\n"
        "worktree /wt-x\nHEAD ccc\nbranch refs/heads/somebody/else\n")
ONLY_MAIN = "worktree /repo\nHEAD aaa\nbranch refs/heads/dev\n"


def _fake(script, listing=LIST, admin_root=None, ours=()):
    """A recording git. `admin_root` + `ours` make provenance REAL rather than
    stubbed: `rev-parse --git-dir` answers a directory under `admin_root`, and a
    marker file is written into the ones named in `ours`. The product reads the
    filesystem, so a fixture that faked the read would be asserting the fake."""
    calls = []
    if admin_root:
        # CLEARS FIRST, then writes. The fixture root is shared across cases, so a
        # version that only added would leave an earlier case's marker in place and
        # the "no provenance" case would pass or fail depending on what ran before
        # it. Setting the state is the only form of this that means anything.
        for name in (os.listdir(admin_root) if os.path.isdir(admin_root) else []):
            marker = os.path.join(admin_root, name, M._wt.PROVENANCE_FILE)
            if os.path.isfile(marker):
                os.remove(marker)
        # THE MARKER CARRIES THE BRANCH THE LISTING SAYS THAT PATH HOLDS, read out
        # of `listing` rather than written twice: the provenance gate compares the
        # two, so a fixture that invented a branch here would be asserting
        # its own invention. `ours` may name a path with an explicit branch as a
        # pair, which is how the mismatch case is driven.
        held = {}
        for block in listing.split("\n\n"):
            path_line = [ln for ln in block.split("\n")
                         if ln.startswith("worktree ")]
            br_line = [ln for ln in block.split("\n") if ln.startswith("branch ")]
            if path_line and br_line:
                held[path_line[0].split(" ", 1)[1]] = \
                    br_line[0].split(" ", 1)[1].replace("refs/heads/", "")
        for entry in ours:
            path, branch = entry if isinstance(entry, tuple) else \
                (entry, held.get(entry, ""))
            adm = os.path.join(admin_root, os.path.basename(path))
            if not os.path.isdir(adm):
                os.makedirs(adm)
            with open(os.path.join(adm, M._wt.PROVENANCE_FILE), "w") as fh:
                fh.write(json.dumps({"createdBy": "audit", "phaseId": "P2",
                                     "branch": branch}))

    def key_of(args):
        rest = args[2:] if len(args) > 2 and args[0] == "-C" else args
        return " ".join(rest[:2])

    def run(git_root, args, timeout=None):
        calls.append(list(args))
        if args[:2] == ["worktree", "list"]:
            return (0, listing.replace("\n", "\0") if "-z" in args else listing, "")
        if args[:2] == ["rev-parse", "--git-dir"] and admin_root:
            return (0, os.path.join(admin_root,
                                    os.path.basename(git_root or "")) + "\n", "")
        return script.get(key_of(args), script.get("*", (0, "", "")))
    return run, calls


def _cases(check):
    root = _harness.fixture_root("mwt")
    try:
        _run_cases(check, root)
        _task_cases(check, root)
        _advance_cases(check, root)
        _adopt_cases(check, root)
        _env_cases(check, root)
        _spelling_cases(check, root)
    finally:
        _harness.remove_tree(root)


# A windows-shaped listing, as git prints one there: forward slashes. Spelled
# under the windows path rules on any platform, so the class - a refusal naming
# the tree as git spelled it - is caught on posix too, where the two separators
# never meet.
WIN_LIST = ("worktree C:/r/repo\nHEAD aaa\nbranch refs/heads/dev\n\n"
            "worktree C:/r/wt-p2\nHEAD bbb\nbranch refs/heads/audit/p2-two\n\n"
            "worktree C:/r/wt-t\nHEAD ccc\ndetached\n\n"
            "worktree C:/r/wt-u\nHEAD ddd\ndetached\n")


def _windows_spelling():
    """`(install, restore)`: the one spelling helper answering under the
    windows path rules for a windows-shaped path, and as before for any other -
    the admin directories the fake names are this machine's, and must still be
    found on disk."""
    real = M._wt.native_spelling

    def spelled(path, flavour=None):
        if isinstance(path, str) and path.startswith("C:"):
            return real(path, ntpath)
        return real(path, flavour)
    return (lambda: setattr(M._wt, "native_spelling", spelled),
            lambda: setattr(M._wt, "native_spelling", real))


def _mark_task(root, name, task_id):
    with open(os.path.join(root, name, M._wt.PROVENANCE_FILE), "w") as fh:
        fh.write(json.dumps({"createdBy": M._wt.PROVENANCE_MARK,
                             "taskId": task_id, "phaseId": "P1"}))


def _one_spelling(text):
    """Every windows path `text` names - a run from `C:` to the next space,
    `(` or `,`, the punctuation closing its sentence taken off - and those
    holding a forward slash, which a path spelled natively never does."""
    paths, at = [], text.find("C:")
    while at >= 0:
        end = at
        while end < len(text) and text[end] not in " (),":
            end += 1
        paths.append(text[at:end].rstrip(":;."))
        at = text.find("C:", end)
    return paths, [p for p in paths if "/" in p]


def _spelling_cases(check, root):
    install, restore = _windows_spelling()
    said = {}
    install()
    try:
        for label, status in (("dirty", (0, " M a.py\n", "")),
                              ("undescribed", (128, "", "fatal: no\n"))):
            run, calls = _fake({"status --porcelain": status}, listing=WIN_LIST,
                               admin_root=root, ours=("C:/r/wt-p2",))
            said["remove " + label] = M.do_remove("/repo", PLAN, "P2", run=run)
            run, calls = _fake({"status --porcelain": status}, listing=WIN_LIST,
                               admin_root=root, ours=("C:/r/wt-t", "C:/r/wt-u"))
            _mark_task(root, "wt-t", "P1.1")
            _mark_task(root, "wt-u", "P1.2")
            said["task-remove " + label] = M.do_task_remove(
                "/repo", TASK_PLAN, "P1.1", run=run)
        run, calls = _fake({}, listing=WIN_LIST, admin_root=root,
                           ours=("C:/r/wt-u",))
        _mark_task(root, "wt-u", "P1.2")
        said["task-remove others"] = M.do_task_remove("/repo", TASK_PLAN, "P1.1",
                                                      run=run)
    finally:
        restore()
    want = {"remove dirty": "C:\\r\\wt-p2", "remove undescribed": "C:\\r\\wt-p2",
            "task-remove dirty": "C:\\r\\wt-t",
            "task-remove undescribed": "C:\\r\\wt-t",
            "task-remove others": "C:\\r\\wt-u"}
    wrong = {}
    for key, (code, ans) in sorted(said.items()):
        paths, bad = _one_spelling(ans.get("error", "") + " " + ans.get("remedy", ""))
        if code != M.E_FAIL or want[key] not in paths or bad:
            wrong[key] = (code, paths, bad)
    check("ns1 every refusal `remove` and `task-remove` say over a tree they will "
          "not take down - dirty, not described by git, and the trees of other "
          "tasks named when none is this one's - names it in one native spelling "
          "under the windows path rules, never as git printed it, and every one "
          "still refuses: %r" % (wrong,),
          not wrong and len(said) == len(want))


def _g(cwd, *argv):
    """(code, stdout) of a real git run in `cwd`, identity pinned so the fixture
    does not lean on the host's config."""
    done = subprocess.run(["git", "-c", "user.email=t@t.t", "-c", "user.name=t",
                           "-c", "commit.gpgsign=false"] + list(argv),
                          cwd=cwd, capture_output=True, text=True, timeout=60)
    return done.returncode, done.stdout.strip()


TASK_PLAN = {"meta": {"developmentBranch": "dev", "branchPrefix": "audit"},
             "phases": [{"id": "P1", "title": "One", "branch": "audit/p1-one",
                         "status": "in_progress",
                         "tasks": [{"id": "P1.1", "status": "pending"},
                                   {"id": "P1.2", "status": "pending"}]}]}


def _task_cases(check, root):
    """The task-tree verbs against a REAL repository: the claims are about what git
    holds afterwards (detached, at this SHA), which a recording fake cannot say."""
    proj = os.path.join(root, "proj")
    os.makedirs(proj)
    _g(proj, "init", "-q", "-b", "dev")
    with open(os.path.join(proj, "a.txt"), "w") as fh:
        fh.write("one\n")
    _g(proj, "add", "-A")
    _g(proj, "commit", "-qm", "one")
    base = _g(proj, "rev-parse", "HEAD")[1]
    with open(os.path.join(proj, "a.txt"), "w") as fh:
        fh.write("two\n")
    _g(proj, "commit", "-qam", "two")
    head = _g(proj, "rev-parse", "HEAD")[1]

    code, ans = M.do_task_add(proj, TASK_PLAN, "P1.1", base, project=proj)
    path = ans.get("path") or ""
    check("ta1 task-add exits 0 and the tree is DETACHED at the base SHA - not at "
          "the phase tree's newer HEAD, which is what a defaulted base would give "
          "(base %s, HEAD %s, tree at %s)" % (base[:7], head[:7],
                                              _g(path, "rev-parse", "HEAD")[1][:7]
                                              if path else "-"),
          code == 0 and base != head and _g(path, "rev-parse", "HEAD")[1] == base
          and _g(path, "symbolic-ref", "-q", "HEAD")[0] != 0, repr(ans))
    check("ta2 ...and it sits OUTSIDE the project directory",
          path and not M._wt.within_tree(proj, path), repr(path))
    prov = M._wt.read_provenance(path, expect_task="P1.1") if path else {}
    rec = prov.get("record") or {}
    check("ta3 ...with a marker that names the task, its phase, the base and the "
          "phase tree, and that read_provenance accepts for P1.1",
          prov.get("ours") is True and rec.get("taskId") == "P1.1"
          and rec.get("phaseId") == "P1" and rec.get("base") == base
          and rec.get("phaseTree") == proj, repr(prov))
    other = M._wt.read_provenance(path, expect_task="P1.2") if path else {}
    check("ta4 ...and that marker is NOT ours for task P1.2",
          other.get("ours") is False, repr(other.get("basis")))

    inside = os.path.join(proj, "wt-in")
    code, ans = M.do_task_add(proj, TASK_PLAN, "P1.2", base, project=proj,
                              path=inside)
    check("ta5 a root INSIDE the project is refused (exit 1), names the reason, "
          "and creates nothing",
          code == M.E_FAIL and "inside" in (ans.get("error") or "")
          and not os.path.exists(inside), repr((code, ans)))
    code, ans = M.do_task_add(proj, TASK_PLAN, "P9.9", base, project=proj)
    check("ta6 an unknown task is a usage error (exit 2)",
          code == M.E_USAGE, repr((code, ans)))
    code, ans = M.do_task_add(proj, TASK_PLAN, "P1.2", "f" * 40, project=proj)
    check("ta7 a base that is no commit is refused (exit 1) before a directory is "
          "made",
          code == M.E_FAIL and not os.path.exists(M.default_path(proj, "P1.2")),
          repr((code, ans)))

    second = path + "-again"
    code, ans = M.do_task_add(proj, TASK_PLAN, "P1.1", head, project=proj,
                              path=second)
    check("ta8 task-add for a task that already has a tree ADOPTS it (exit 0): "
          "the existing path, at the base its marker records rather than the "
          "one asked for, and nothing is created at the other path",
          code == 0 and ans.get("adopted") is True
          and os.path.realpath(ans.get("path") or "-") == os.path.realpath(path)
          and ans.get("base") == base and not os.path.exists(second),
          repr((code, ans)))
    check("ta8a ...and a tree whose marker records a completed setup is not set "
          "up again",
          rec.get("setup") == "none"
          and (ans.get("setup") or {}).get("status") == M.SETUP_KEPT,
          repr((rec, ans.get("setup"))))

    # --- the sweep, over the same real tree -------------------------------------
    with open(os.path.join(path, "b.txt"), "w") as fh:
        fh.write("scratch\n")
    code, ans = M.do_sweep(proj, TASK_PLAN, ("removeWorktrees",), apply_it=True)
    kept = [k for k in ans.get("kept", []) if k.get("taskId") == "P1.1"]
    check("ts4 the sweep keeps the DIRTY task tree, names task P1.1 and the dirty "
          "file, and removes nothing even under --apply",
          kept and "b.txt" in " ".join(r["why"] for r in kept[0]["reasons"])
          and os.path.isdir(path) and not ans.get("applied"), repr(ans)[:300])

    # --- task-remove ------------------------------------------------------------
    code, ans = M.do_task_remove(proj, TASK_PLAN, "P1.1")
    check("tr1 task-remove refuses the dirty tree (exit 1) and names the file",
          code == M.E_FAIL and "b.txt" in (ans.get("error") or "")
          and os.path.isdir(path), repr((code, ans)))
    os.remove(os.path.join(path, "b.txt"))
    code, ans = M.do_task_remove(proj, TASK_PLAN, "P1.2")
    check("tr2 task-remove for a task with no tree of its own is refused and the "
          "other task's tree stays (exit 1)",
          code == M.E_FAIL and os.path.isdir(path), repr((code, ans)))
    code, ans = M.do_task_remove(proj, TASK_PLAN, "P1.1")
    check("tr3 a clean task tree comes down (exit 0), the directory goes, and "
          "the base commit is untouched",
          code == 0 and not os.path.exists(path)
          and _g(proj, "cat-file", "-t", base)[1] == "commit", repr((code, ans)))
    p2, _m = M.build_parser(), None
    ns = p2.parse_args(["task-add", "m.json", "P1.1", "--base", base])
    ns2 = p2.parse_args(["task-remove", "m.json", "P1.1", "--force"])
    check("tr4 both verbs parse under their own names",
          ns.verb == "task-add" and ns.base == base and ns2.force is True)


def _advance_cases(check, root):
    """A tree `task-add` made and marked, moved by `_worktrees.advance_task_tree`
    against a REAL repository: the marker `task-add` wrote is the one the move
    reads its base from, and it is made to name the new base - the commit
    `integrate-task.py` diffs the task's work against."""
    proj = os.path.join(root, "advproj")
    os.makedirs(proj)
    _g(proj, "init", "-q", "-b", "dev")
    for name in ("a.txt", "b.txt"):
        with open(os.path.join(proj, name), "w") as fh:
            fh.write("%s at base\n" % (name,))
    _g(proj, "add", "-A")
    _g(proj, "commit", "-qm", "base")
    base = _g(proj, "rev-parse", "HEAD")[1]
    trees = {}
    for task_id, rel in (("P1.1", "b.txt"), ("P1.2", "a.txt")):
        code, ans = M.do_task_add(proj, TASK_PLAN, task_id, base, project=proj,
                                  path=os.path.join(root, "adv-" + task_id))
        trees[task_id] = ans.get("path") or ""
        with open(os.path.join(trees[task_id], rel), "w") as fh:
            fh.write("the work of %s\n" % (task_id,))
    with open(os.path.join(proj, "a.txt"), "w") as fh:
        fh.write("a at head\n")
    _g(proj, "commit", "-qam", "the phase moved a.txt")
    head = _g(proj, "rev-parse", "HEAD")[1]

    tree = trees["P1.1"]
    ans = M._wt.advance_task_tree(tree, "P1.1", head, at="2026-10-26T00:00:00Z")
    rec = M._wt.read_provenance(tree, expect_task="P1.1").get("record") or {}
    moves = rec.get("baseMoves") or []
    with open(os.path.join(tree, "b.txt"), encoding="utf-8") as fh:
        work = fh.read()
    check("tv1 a marked task tree is moved to the head with its work, and its "
          "marker names the new base and keeps the move - old base, new base, "
          "the files that moved, the caller's moment",
          ans.get("advanced") is True and ans.get("marker")
          and _g(tree, "rev-parse", "HEAD")[1] == head
          and rec.get("base") == head and len(moves) == 1
          and moves[0] == {"from": base, "to": head, "moved": ["a.txt"],
                           "at": "2026-10-26T00:00:00Z"}
          and rec.get("taskId") == "P1.1" and work == "the work of P1.1\n",
          repr((ans, rec)))
    again = M.do_task_add(proj, TASK_PLAN, "P1.1", base, project=proj)[1]
    check("tv2 ...and `task-add` adopting that tree afterwards hands it back at "
          "the base the marker now records, not the one it was cut at",
          again.get("adopted") is True and again.get("base") == head,
          repr(again))
    tree = trees["P1.2"]
    ans = M._wt.advance_task_tree(tree, "P1.2", head, at="2026-10-26T00:00:00Z")
    rec = M._wt.read_provenance(tree, expect_task="P1.2").get("record") or {}
    with open(os.path.join(tree, "a.txt"), encoding="utf-8") as fh:
        work = fh.read()
    check("tv3 a task whose work overlaps a moved file is refused and the file "
          "named; the tree stays at its base and its marker still names it, with "
          "no move recorded",
          ans.get("advanced") is False and ans.get("overlap") == ["a.txt"]
          and "a.txt" in ((ans.get("refusal") or {}).get("why") or "")
          and _g(tree, "rev-parse", "HEAD")[1] == base and rec.get("base") == base
          and "baseMoves" not in rec and work == "the work of P1.2\n",
          repr((ans, rec)))
    # P1.1's tree, at the head now, asked about as P1.2's and moved back to the
    # base: nothing it changed moved between the two, so only the marker check
    # stands between the question and a move of another task's tree.
    tree = trees["P1.1"]
    other = M._wt.advance_task_tree(tree, "P1.2", base)
    check("tv4 a tree whose marker names ANOTHER task is not moved: the move reads "
          "its base from this task's marker or not at all",
          other.get("advanced") is False and other.get("refusal")
          and _g(tree, "rev-parse", "HEAD")[1] == head, repr(other))

def _py(code):
    """A shell command running `code` under this interpreter - the same spelling on
    a POSIX shell and on cmd, so the cases below hold on both CI platforms."""
    return '"%s" -c "%s"' % (sys.executable, code)


def _listed_in(order):
    """A git runner whose `worktree list` answers the linked trees in `order`
    (`forward` as git printed them, `reversed` the other way round): the one
    thing a platform may do differently, and what a decision must not read."""
    def run(root, args, timeout=None):
        code, out, err = M._wt._git(root, args)
        if list(args[:2]) == ["worktree", "list"] and code == 0:
            sep = "\0\0" if "\0\0" in out else "\n\n"
            recs = [r for r in out.split(sep) if r]
            if order == "reversed":
                recs = recs[:1] + recs[1:][::-1]
            out = "".join(r + sep for r in recs)
        return code, out, err
    return run


def _adopt_cases(check, root):
    """(ad) Two trees marked for one task: `task-add` adopts the one standing
    where the task's tree is cut, whichever order git lists them in - the
    decision the drive's own reading makes (`_worktrees.task_trees`), not a
    second one - and with neither standing there it refuses, naming both."""
    proj = os.path.join(root, "adoptproj")
    os.makedirs(proj)
    _g(proj, "init", "-q", "-b", "dev")
    _g(proj, "commit", "-q", "--allow-empty", "-m", "base")
    base = _g(proj, "rev-parse", "HEAD")[1]
    at_default = M._wt.default_tree_path(proj, "P1.1")
    stray = os.path.join(root, "aaa-adopt-stray")
    for tree in (at_default, stray):
        _g(proj, "worktree", "add", "-q", "--detach", tree, base)
        M._wt.write_record(tree, {"createdBy": M._wt.PROVENANCE_MARK, "phaseId": "P1",
                                  "taskId": "P1.1", "base": base, "setup": "none"})
    got = {}
    for order in ("forward", "reversed"):
        code, ans = M.do_task_add(proj, TASK_PLAN, "P1.1", base, project=proj,
                                  run=_listed_in(order))
        chosen = M._wt.task_trees(proj, "P1", run=_listed_in(order))
        got[order] = (code, os.path.realpath(ans.get("path") or ""),
                      os.path.realpath(chosen["trees"]["P1.1"]["path"]))
    check("ad1 two trees marked for one task: `task-add` adopts the tree standing "
          "where the task's tree is cut, in BOTH listing orders, and the one "
          "the drive's reading names - not the first one git lists: %r" % (got,),
          all(c == 0 and a == os.path.realpath(at_default) and a == t
              for c, a, t in got.values()))
    # Neither tree stands at the cut place: nothing says which is the task's.
    gone = os.path.realpath(at_default)
    _g(proj, "worktree", "remove", "--force", at_default)
    other = os.path.join(root, "bbb-adopt-stray")
    _g(proj, "worktree", "add", "-q", "--detach", other, base)
    M._wt.write_record(other, {"createdBy": M._wt.PROVENANCE_MARK, "phaseId": "P1",
                               "taskId": "P1.1", "base": base, "setup": "none"})
    said = {}
    for order in ("forward", "reversed"):
        code, ans = M.do_task_add(proj, TASK_PLAN, "P1.1", base, project=proj,
                                  run=_listed_in(order))
        said[order] = (code, ans.get("error") or "")
    check("ad2 ...and with NEITHER standing where it is cut, the refusal exits 1 "
          "in both orders, names both trees and the place, and creates nothing "
          "- the drive's own words (`_worktrees.unresolved_trees_words`): %r"
          % (said,),
          all(c == M.E_FAIL and os.path.basename(stray) in e
              and os.path.basename(other) in e and "P1.1" in e
              and e == M._wt.unresolved_trees_words(
                  proj, None, M._wt.task_trees(proj, "P1")["duplicates"])
              for c, e in said.values())
          and not os.path.exists(gone))


def _env_cases(check, root):
    """The environment a task tree is given: `.worktreeinclude` and the declared setup.
    Real git again - the claims are about which files exist in the tree afterwards."""
    proj = os.path.join(root, "envproj")
    os.makedirs(os.path.join(proj, "build"))
    os.makedirs(os.path.join(proj, "node_modules", "x"))
    _g(proj, "init", "-q", "-b", "dev")
    files = {".gitignore": ".env\n*.key\nbuild/\nnode_modules/\n",
             "a.txt": "tracked\n"}
    for name, body in files.items():
        with open(os.path.join(proj, name), "w") as fh:
            fh.write(body)
    _g(proj, "add", "-A")
    _g(proj, "commit", "-qm", "base")
    base = _g(proj, "rev-parse", "HEAD")[1]
    ignored = {".env": "TOKEN=abc\n", "other.key": "KEY\n",
               os.path.join("build", "o.js"): "built\n",
               os.path.join("node_modules", "x", "i.js"): "dep\n"}
    for name, body in dict(ignored, **{".env.local": "NOT-IGNORED\n"}).items():
        with open(os.path.join(proj, name), "w") as fh:
            fh.write(body)
    with open(os.path.join(proj, ".worktreeinclude"), "w") as fh:
        fh.write(".env\n.env.local\nbuild/*.js\n**/i.js\n")

    def tree(n):
        return os.path.join(root, "envtree-%s" % (n,))

    # --- .worktreeinclude -------------------------------------------------------
    t1 = tree(1)
    code, ans = M.do_task_add(proj, TASK_PLAN, "P1.1", base, project=proj, path=t1)
    inc = ans.get("include") or {}
    got = lambda rel: os.path.isfile(os.path.join(t1, rel))
    check("wi1 an ignored file the include lists is COPIED into the tree, with its "
          "bytes", code == 0 and got(".env")
          and open(os.path.join(t1, ".env")).read() == ignored[".env"]
          and got(os.path.join("build", "o.js")), repr(ans)[:400])
    check("wi2 ...a listed file git does NOT ignore is not copied (the tree has its "
          "own checkout of tracked files; an untracked, un-ignored file is not "
          "'ignored')", not got(".env.local"), repr(inc))
    check("wi3 ...an ignored file the include does NOT list stays out",
          not got("other.key"), repr(inc))
    check("wi4 ...node_modules is never copied even when a pattern reaches it, and "
          "the result names the skip - no symlink stands in for it either",
          not os.path.lexists(os.path.join(t1, "node_modules"))
          and any("node_modules" in str(x) for x in inc.get("skipped") or []),
          repr(inc))
    check("wi5 ...the result lists exactly what was copied, in sorted order, nothing more",
          inc.get("copied") == [".env", "build/o.js"], repr(inc))
    M.do_task_remove(proj, TASK_PLAN, "P1.1", force=True)

    # --- setup ------------------------------------------------------------------
    t2 = tree(2)
    cmd = _py("import os,time;time.sleep(0.3);"
              "open('setup-ran.txt','w').write(os.getcwd())")
    code, ans = M.do_task_add(proj, TASK_PLAN, "P1.1", base, project=proj, path=t2,
                              setup=cmd)
    st = ans.get("setup") or {}
    ran_in = ""
    if os.path.isfile(os.path.join(t2, "setup-ran.txt")):
        ran_in = open(os.path.join(t2, "setup-ran.txt")).read()
    check("su1 the setup runs IN THE TREE - its marker file is in the tree, with the "
          "tree as its working directory, and not in the project",
          code == 0 and os.path.realpath(ran_in) == os.path.realpath(t2)
          and not os.path.exists(os.path.join(proj, "setup-ran.txt")), repr((code, st)))
    check("su2 ...its duration is on the result, measured (the command sleeps 0.3 "
          "s, so a constant or a missing figure cannot pass)",
          st.get("status") == "ran" and isinstance(st.get("seconds"), float)
          and 0.3 <= st["seconds"] < 60, repr(st))
    check("su3 ...a setup that succeeds is not reported as could-not-run",
          "couldNotRun" not in ans, repr(ans)[:300])
    M.do_task_remove(proj, TASK_PLAN, "P1.1", force=True)

    t3 = tree(3)
    code, ans = M.do_task_add(proj, TASK_PLAN, "P1.1", base, project=proj, path=t3,
                              setup=_py("import sys;sys.exit(3)"))
    st = ans.get("setup") or {}
    check("su4 a setup that fails is COULD-NOT-RUN: its own exit code (not the "
          "generic failure), flagged, and it spends no attempt",
          code == M.E_SETUP and ans.get("couldNotRun") is True
          and ans.get("spendsAttempt") is False and st.get("status") == "failed"
          and st.get("exitCode") == 3, repr((code, ans))[:400])
    check("su5 ...and the tree is kept and marked, so task-remove can take it down "
          "- a failed setup is not a half-deleted tree",
          os.path.isdir(t3) and ans.get("provenance"), repr(ans)[:300])
    failed_rec = (M._wt.read_provenance(t3, expect_task="P1.1").get("record") or {})
    code, ans = M.do_task_add(proj, TASK_PLAN, "P1.1", base, project=proj,
                              path=tree(31), setup=_py(
                                  "open('setup-again.txt','w').write('ok')"))
    again_rec = (M._wt.read_provenance(t3, expect_task="P1.1").get("record") or {})
    check("su5a ...and the next task-add adopts THAT tree, runs the setup again in "
          "it, and records the completed setup in its marker",
          failed_rec.get("setup") == "failed" and code == 0
          and ans.get("adopted") is True
          and os.path.realpath(ans.get("path") or "-") == os.path.realpath(t3)
          and os.path.isfile(os.path.join(t3, "setup-again.txt"))
          and not os.path.exists(tree(31)) and again_rec.get("setup") == "ran",
          repr((failed_rec.get("setup"), code, ans, again_rec.get("setup")))[:500])
    check("su6 ...and the include was copied BEFORE the setup ran (the setup may "
          "need .env): a setup that reads it passes",
          M.do_task_remove(proj, TASK_PLAN, "P1.1", force=True)[0] == 0
          and M.do_task_add(proj, TASK_PLAN, "P1.1", base, project=proj,
                            path=tree(4), setup=_py(
                                "import sys,os;sys.exit(0 if os.path.exists('.env') "
                                "else 4)"))[0] == 0)
    M.do_task_remove(proj, TASK_PLAN, "P1.1", force=True)

    code, ans = M.do_task_add(proj, TASK_PLAN, "P1.1", base, project=proj,
                              path=tree(5), setup=None)
    check("su7 no setup configured: the tree is made, and the result SAYS there was "
          "none (status none) rather than omitting the question",
          code == 0 and (ans.get("setup") or {}).get("status") == "none",
          repr(ans.get("setup")))
    M.do_task_remove(proj, TASK_PLAN, "P1.1", force=True)

    code, ans = M.do_task_add(proj, TASK_PLAN, "P1.1", base, project=proj,
                              path=tree(6), setup=_py("import time;time.sleep(30)"),
                              setup_timeout=1)
    check("su8 a setup that outlives its timeout is also could-not-run, naming the "
          "timeout - not a hang",
          code == M.E_SETUP and (ans.get("setup") or {}).get("status") == "timeout",
          repr(ans)[:300])
    M.do_task_remove(proj, TASK_PLAN, "P1.1", force=True)

    cfgdir = os.path.join(proj, ".claude")
    os.makedirs(cfgdir)
    with open(os.path.join(cfgdir, "audit.config.json"), "w") as fh:
        json.dump({"executor": {"worktreeSetup": "echo hi"}}, fh)
    check("su9 the setup command is read from executor.worktreeSetup in the "
          "project's config",
          M.read_worktree_setup(proj) == ("echo hi", ""), repr(M.read_worktree_setup(proj)))
    with open(os.path.join(cfgdir, "audit.config.json"), "w") as fh:
        fh.write("{ not json")
    cmd, why = M.read_worktree_setup(proj)
    check("su10 an unreadable config is not 'no setup': the reason comes back so the "
          "caller can say it", cmd is None and why, repr((cmd, why)))
    check("su11 no config file at all is a plain none, with no reason",
          M.read_worktree_setup(os.path.join(root, "nowhere")) == (None, ""))
    _phase_setup_cases(check, root, proj)


def _phase_setup_cases(check, root, proj):
    """A PHASE checkout is provisioned as a task tree is: `add` runs the setup in
    the checkout it makes and records it in that checkout's git directory, and
    `ensure_tree_setup` (the `phase-setup` verb) runs it again only when that
    record is absent, names another command, or says it did not complete. The
    setup appends a line per run, so a run is COUNTED, not just found."""
    phase_tree = os.path.join(root, "envphase")
    cmd = _py("open('phase-setup.txt','a').write('ran\\n')")
    try:
        code, ans = M.do_add(proj, TASK_PLAN, "P1", path=phase_tree, setup=cmd)
    except TypeError as exc:
        code, ans = None, {"error": "do_add takes no setup: %s" % (exc,)}
    mark = os.path.join(phase_tree, "phase-setup.txt")

    def runs():
        if not os.path.isfile(mark):
            return 0
        with open(mark) as fh:
            return fh.read().count("ran")

    git_dir = _g(phase_tree, "rev-parse", "--absolute-git-dir")[1] \
        if os.path.isdir(phase_tree) else ""
    record = M.read_setup_record(os.path.join(git_dir, M.SETUP_RECORD)) \
        if git_dir and hasattr(M, "SETUP_RECORD") else None
    check("ps1 `add` over a config with executor.worktreeSetup runs the setup ONCE "
          "in the new phase checkout and records the command as completed in that "
          "checkout's git directory",
          code == M.E_OK and runs() == 1
          and not os.path.exists(os.path.join(proj, "phase-setup.txt"))
          and (record or {}).get("command") == cmd
          and (record or {}).get("status") == "ran", repr((code, ans, record))[:400])
    if not hasattr(M, "ensure_tree_setup"):
        check("ps0 the phase checkout's setup check exists", False,
              "no ensure_tree_setup")
        return
    code, ans = M.ensure_tree_setup(phase_tree, cmd)
    check("ps2 a checkout whose record names the configured command as completed "
          "is not set up again", code == M.E_OK and runs() == 1
          and (ans.get("setup") or {}).get("status") == M.SETUP_KEPT, repr(ans)[:300])
    other = _py("open('phase-setup.txt','a').write('ran\\n') or None")
    code, ans = M.ensure_tree_setup(phase_tree, other)
    check("ps3 ...a record naming a DIFFERENT command is a setup the checkout has "
          "not had, so it runs", code == M.E_OK and runs() == 2, repr(ans)[:300])
    code, ans = M.ensure_tree_setup(phase_tree, _py("import sys;sys.exit(4)"))
    check("ps4 a setup that fails in the phase checkout is could-not-run, with "
          "its own exit code", code == M.E_SETUP and ans.get("couldNotRun") is True
          and (ans.get("setup") or {}).get("exitCode") == 4, repr(ans)[:300])
    code, ans = M.ensure_tree_setup(phase_tree, other)
    check("ps5 ...and the record it left does not count as completed: the next ask "
          "runs the setup again", code == M.E_OK and runs() == 3, repr(ans)[:300])
    bare = os.path.join(root, "envphase-bare")
    code, ans = M.do_add(proj, dict(TASK_PLAN, phases=[dict(
        TASK_PLAN["phases"][0], id="P9", branch="audit/p9-nine")]), "P9",
        path=bare, setup=None)
    bare_dir = _g(bare, "rev-parse", "--absolute-git-dir")[1] \
        if os.path.isdir(bare) else ""
    check("ps6 no setup configured is nothing to run and no record written",
          code == M.E_OK and (ans.get("setup") or {}).get("status") == "none"
          and bare_dir and not os.path.exists(os.path.join(bare_dir, M.SETUP_RECORD)),
          repr((code, ans))[:300])
    for made in (phase_tree, bare):
        if os.path.isdir(made):
            _g(proj, "worktree", "remove", "--force", made)
    _phase_setup_tree_cases(check, root, proj)


def _phase_setup_tree_cases(check, root, proj):
    """`phase-setup --tree` gives a tree other than the checkout the
    `.worktreeinclude` files before its setup runs, whether or not a setup is
    declared, and gives the checkout itself nothing. `proj` lists `.env` and
    `build/o.js` as ignored files that exist only in the checkout."""
    listed = [".env", "build/o.js"]
    plain = os.path.join(root, "envphase-plain")
    os.makedirs(plain)
    code, ans = M.do_phase_setup(proj, plain, None)
    inc = ans.get("include") or {}
    check("ps7 phase-setup --tree over a tree other than the checkout copies the "
          "listed ignored files into it and reports them under include, with "
          "no setup declared",
          code == M.E_OK and inc.get("copied") == listed
          and open(os.path.join(plain, ".env")).read() == "TOKEN=abc\n"
          and os.path.isfile(os.path.join(plain, "build", "o.js"))
          and (ans.get("setup") or {}).get("status") == "none", repr(ans)[:300])
    check("ps8 ...and a file the include does not list stays out of it",
          not os.path.exists(os.path.join(plain, "other.key")), repr(inc))

    # The twin of ps7: the copy must not run for the checkout itself.
    for n, label, tree in ((9, "omitted", None), (10, "named", proj)):
        code, ans = M.do_phase_setup(proj, tree, None)
        check("ps%d phase-setup --tree %s, the checkout itself, copies nothing: "
              "no include key in the answer" % (n, label),
              code == M.E_OK and "include" not in ans, repr(ans)[:300])

    # A declared setup sees the copied files: the copy comes first.
    withsetup = os.path.join(root, "envphase-with-setup")
    code, _out = _g(proj, "worktree", "add", "--detach", withsetup, "HEAD")
    seen = os.path.join(withsetup, "seen.txt")
    cmd = _py("import shutil;shutil.copy('.env','seen.txt')")
    code, ans = M.do_phase_setup(proj, withsetup, cmd)
    check("ps11 a declared setup in a tree other than the checkout runs over the "
          "copied files: the file it reads is already there",
          code == M.E_OK and os.path.isfile(seen)
          and open(seen).read() == "TOKEN=abc\n"
          and (ans.get("include") or {}).get("copied") == listed,
          repr(ans)[:300])
    _g(proj, "worktree", "remove", "--force", withsetup)
    _harness.remove_tree(plain)


def _run_cases(check, root):
    # Provenance lives on disk, so the fixture puts it there. `_f` is `_fake` with
    # the admin root wired in and `/wt-p2` marked as ours, which is the state every
    # case below assumes unless it says otherwise.
    def _f(script, listing=LIST, ours=("/wt-p2",)):
        return _fake(script, listing=listing, admin_root=root, ours=ours)

    # --- the plan's own branches ----------------------------------------------
    wanted = M.wanted_branches(PLAN, "Ann Bee")
    check("w1 a phase's RECORDED branch wins over a composed one - a phase that ran "
          "has the name git actually got, and re-composing can differ for a plan "
          "whose convention changed mid-flight",
          wanted == {"audit/p2-two": "P2", "audit/p3-three": "P3"},
          repr(wanted))
    parents = M.parents_of(PLAN, "Ann Bee")
    check("w2 the parent is resolved PER PHASE, so a phase integrating into a story "
          "branch is judged against THAT - asking 'is it in the development "
          "branch' would keep a correctly landed phase for ever",
          parents["audit/p3-three"] == "release/1.2"
          and parents["audit/p2-two"] == "dev",
          repr(parents))

    # --- the path convention, with the sanitising the prose never did ---------
    check("p1 the default path is the documented `../<repo>-<phaseId>` shape",
          os.path.basename(M.default_path("/x/myrepo", "P2")) == "myrepo-P2",
          M.default_path("/x/myrepo", "P2"))
    # The property is CONTAINMENT, not the absence of a dot: `myrepo-..-etc` is an
    # ordinary directory name, and asserting `".." not in path` fails a correct
    # implementation while saying nothing about the thing that matters.
    #
    # THE EXPECTED PARENT IS DERIVED, NOT WRITTEN. `default_path` runs its argument
    # through `os.path.abspath`, so on Windows `/x/myrepo` comes back as
    # `C:\x\myrepo` and a literal `"/x"` compares a resolved path against an
    # unresolved one. That is what turned this case red on windows-latest while
    # ubuntu and macOS stayed green, and the code under test was correct the whole
    # time - the assertion was the platform-bound half.
    #
    # BOTH SEPARATORS, for the same reason one level down: `os.sep` is `/` here and
    # `\` there, so a check against it proves the neutralising of whichever
    # separator the RUNNER has and says nothing about the other one. A manifest
    # travels between machines and a phase id carrying `a\b` is a traversal on
    # Windows and an ordinary name here, so both spellings belong in the ids below
    # and in the assertion.
    _wt_root = "/x/myrepo"
    _wt_parent = os.path.dirname(os.path.abspath(_wt_root))
    check("p2 a hostile phase id still composes a path in the SAME parent "
          "directory and a basename with neither separator in it - "
          "`migrate-manifest.py` already checks this for shard filenames and the "
          "worktree path never did",
          all(os.path.dirname(M.default_path(_wt_root, pid)) == _wt_parent
              and "/" not in os.path.basename(M.default_path(_wt_root, pid))
              and "\\" not in os.path.basename(M.default_path(_wt_root, pid))
              for pid in ("../../etc", "a/b", "a\\b", "..\\..\\etc",
                          "..", ".", "", "  ")),
          repr([M.default_path(_wt_root, p)
                for p in ("../../etc", "a\\b", "..", "")]))
    check("p3 ...and an id that sanitises away to nothing still yields a NAME "
          "rather than a bare `myrepo-`, which would be the parent's sibling with "
          "a trailing separator and reads as a mistake in every listing",
          os.path.basename(M.default_path("/x/myrepo", "///")) == "myrepo-phase",
          M.default_path("/x/myrepo", "///"))

    # --- sweep: the two do-nothing states -------------------------------------
    run, _c = _f({}, listing=ONLY_MAIN)
    code, ans = M.do_sweep("/repo", PLAN, ("removeWorktrees",), run=run)
    check("s1 a repository with no linked worktree exits 5 and says examined=0 - "
          "NOT 0 with an empty list, which reads as 'everything is clean' about a "
          "repository where nothing was looked at",
          code == M.E_NOTHING and ans["examined"] == 0 and ans["empty"] is True,
          "exit=%d examined=%d" % (code, ans["examined"]))
    run, _c = _f({"merge-base --is-ancestor": (1, "", ""),
                     "status --porcelain": (0, "", "")})
    code, ans = M.do_sweep("/repo", PLAN, ("removeWorktrees", "deleteBranches"),
                           run=run)
    check("s2 ...and the OTHER direction: worktrees WERE examined and none needed "
          "anything, so exit 0 and empty is False. This is the case that looks "
          "vacuous and is the only one that fails when the empty branch becomes "
          "unconditional",
          code == M.E_OK and ans["empty"] is False and ans["actions"] == []
          and ans["examined"] > 0,
          "exit=%d examined=%d empty=%r" % (code, ans["examined"], ans["empty"]))
    check("s3 ...and each kept worktree carries a reason, so a sweep that did "
          "nothing does not leave the reader to infer health from a number",
          ans["kept"] and ans["kept"][0]["reasons"],
          ans["kept"][0]["reasons"][0]["why"][:60])
    check("s4 the stranger is reported and NOT swept - surviving without being "
          "named is a silent skip over somebody's unrelated worktree",
          len(ans["strangers"]) == 1
          and ans["strangers"][0]["branch"] == "somebody/else",
          repr([r["branch"] for r in ans["strangers"]]))

    # --- sweep: the contained-and-clean case ----------------------------------
    run, _c = _f({"merge-base --is-ancestor": (0, "", ""),
                     "status --porcelain": (0, "", "")})
    code, ans = M.do_sweep("/repo", PLAN, ("removeWorktrees", "deleteBranches"),
                           run=run)
    check("s5 a contained, clean worktree is planned for removal THEN branch "
          "deletion - the allow case, without which every refusal above could be "
          "a sweep that refuses everything",
          len(ans["actions"]) == 1
          and [x["action"] for x in ans["actions"][0]["steps"]]
          == ["worktree-remove", "branch-delete"],
          repr([x["action"] for x in ans["actions"][0]["steps"]]))
    run, _c = _f({"merge-base --is-ancestor": (0, "", ""),
                     "status --porcelain": (0, "?? .env\n", "")})
    code, ans = M.do_sweep("/repo", PLAN, ("removeWorktrees", "deleteBranches"),
                           run=run)
    check("s6 a CONTAINED branch whose worktree is DIRTY is spared and its files "
          "named - the one-axis sweep ('merged, therefore go') destroys this, and "
          "it is the case the 2026-08-26 hand-prune had to prove by hand over six "
          "hundred lines",
          ans["actions"] == [] and ans["kept"][0]["dirtyLines"] == ["?? .env"],
          repr(ans["kept"][0]["dirtyLines"]))
    run, _c = _f({"merge-base --is-ancestor": (0, "", ""),
                     "status --porcelain": (128, "", "fatal: no\n")})
    code, ans = M.do_sweep("/repo", PLAN, ("removeWorktrees",), run=run)
    check("s7 a worktree whose dirtiness could not be READ is kept, never removed "
          "- 'clean' and 'unreadable' are the two answers a boolean renders "
          "identically, and one of them is irreversible",
          ans["actions"] == [], repr([a["path"] for a in ans["actions"]]))

    # --- provenance: the sweep may only reap what the plugin started ----------
    # `--include-strangers` used to be tested here. The flag is gone and so are its
    # cases; what replaced them asserts the property the flag violated.
    run, _c = _f({"merge-base --is-ancestor": (0, "", ""),
                  "status --porcelain": (0, "", "")}, ours=())
    code, unowned = M.do_sweep("/repo", PLAN, ("removeWorktrees",), run=run)
    check("x1 a worktree with NO provenance marker is never reaped, however "
          "cleanly its branch landed and however settled its phase - the plugin "
          "only removes what it started, and a worktree somebody opened by hand "
          "is indistinguishable from ours by branch name and merge state",
          unowned["actions"] == [], repr([a["path"] for a in unowned["actions"]]))
    run, _c = _f({"merge-base --is-ancestor": (0, "", ""),
                  "status --porcelain": (0, "", "")})
    code, owned = M.do_sweep("/repo", PLAN, ("removeWorktrees",), run=run)
    check("x2 ...and the SAME repository with the marker present does reap it. The "
          "pair is what separates 'the plugin refuses to sweep' from 'the plugin "
          "checks whose worktree it is' - one case alone proves neither",
          len(owned["actions"]) == 1
          and owned["actions"][0]["path"] == "/wt-p2",
          "unowned=%d owned=%d" % (len(unowned["actions"]),
                                   len(owned["actions"])))
    # The marker names the phase and the branch it was written for, and only
    # `createdBy` used to be read - so the worktree-to-phase join was made from
    # whatever branch git reports NOW. An operator who runs `git switch` inside a
    # phase worktree to look at something hands that still-open directory to another
    # phase's settlement verdict, and it goes with its ignored files.
    run, _c = _f({"merge-base --is-ancestor": (0, "", ""),
                  "status --porcelain": (0, "", "")},
                 ours=(("/wt-p2", "audit/p9-elsewhere"),))
    code, moved = M.do_sweep("/repo", PLAN, ("removeWorktrees",), run=run)
    check("x2b ...and a marker written for a DIFFERENT branch does not authorise "
          "this one. Same repository, same clean tree, same settled phase as x2 - "
          "the only difference is which job the marker describes",
          moved["actions"] == [],
          repr([a["path"] for a in moved["actions"]]))
    check("x2c ...and the reason names the phase and branch the marker was "
          "written for AND the branch found in the tree. 'not ours' would send the "
          "reader looking for a colleague who does not exist",
          moved["kept"] and any("audit/p9-elsewhere" in r["why"]
                                and "audit/p2-two" in r["why"]
                                for r in moved["kept"][0]["reasons"]),
          repr([r["why"][:120] for r in (moved["kept"][0]["reasons"]
                                         if moved["kept"] else [])]))
    unsettled = {"meta": PLAN["meta"],
                 "phases": [dict(PLAN["phases"][0], status="in_progress")]}
    run, _c = _f({"merge-base --is-ancestor": (0, "", ""),
                  "status --porcelain": (0, "", "")})
    code, running = M.do_sweep("/repo", unsettled, ("removeWorktrees",), run=run)
    check("x3 OUR worktree whose phase has not signed off is kept, and the reason "
          "names sign-off rather than the branch - a phase can be merged early and "
          "still be running, and that worktree is where the work is",
          running["actions"] == []
          and any("sign-off" in r["why"] for r in running["kept"][0]["reasons"]),
          running["kept"][0]["reasons"][0]["why"][:70])
    open_task = {"meta": PLAN["meta"],
                 "phases": [dict(PLAN["phases"][0],
                                 tasks=[{"id": "P2.1", "status": "done"},
                                        {"id": "P2.9", "status": "in_progress"}])]}
    run, _c = _f({"merge-base --is-ancestor": (0, "", ""),
                  "status --porcelain": (0, "", "")})
    code, busy = M.do_sweep("/repo", open_task, ("removeWorktrees",), run=run)
    check("x4 ...nor one whose phase is marked done while a task is still open, "
          "and the unfinished task is NAMED so the reader knows where to look",
          busy["actions"] == []
          and any("P2.9" in r["why"] for r in busy["kept"][0]["reasons"]),
          busy["kept"][0]["reasons"][0]["why"][:70])
    no_stamp = {"meta": PLAN["meta"],
                "phases": [dict(PLAN["phases"][0], mergedAt=None)]}
    run, _c = _f({"merge-base --is-ancestor": (0, "", ""),
                  "status --porcelain": (0, "", "")})
    code, unstamped = M.do_sweep("/repo", no_stamp, ("removeWorktrees",), run=run)
    check("x5 ...nor one whose phase records no mergedAt. 'The branch is "
          "contained' is a different claim, and a cherry-pick or an early merge "
          "makes it true about work the plugin never signed off",
          unstamped["actions"] == [], repr(unstamped["actions"]))

    # --- remove: our questions before git's ------------------------------------
    run, calls = _f({"status --porcelain": (0, " M a.py\n", "")})
    code, ans = M.do_remove("/repo", PLAN, "P2", run=run)
    check("r1 a dirty worktree is refused BY NAME and no removal is attempted, and "
          "the remedy warns that removal destroys IGNORED files git status never "
          "mentioned",
          code == M.E_FAIL and "a.py" in ans["error"]
          and "IGNORED" in ans["remedy"]
          and not any(c[:2] == ["worktree", "remove"] for c in calls),
          ans["error"][:60])
    run, calls = _f({"status --porcelain": (128, "", "fatal: no\n")})
    code, ans = M.do_remove("/repo", PLAN, "P2", run=run)
    check("r2 a tree git will not describe is refused too - an unanswered question "
          "is not a clean tree",
          code == M.E_FAIL
          and not any(c[:2] == ["worktree", "remove"] for c in calls),
          ans["error"][:60])
    run, calls = _f({"status --porcelain": (0, "", "")})
    code, ans = M.do_remove("/repo", PLAN, "P2", run=run)
    check("r3 ...and a CLEAN tree IS removed, without --force. The allow case",
          code == M.E_OK
          and any(c[:2] == ["worktree", "remove"] and "--force" not in c
                  for c in calls),
          repr(ans.get("removed")))
    check("r4 ...and the answer states that the BRANCH is untouched - `worktree "
          "remove` never deletes one and `prune` does not either, which is how "
          "every abandoned run leaves an orphan branch behind",
          "BRANCH is untouched" in ans["note"], ans["note"][:50])
    run, calls = _f({"status --porcelain": (0, "", "")},
                    listing="worktree /repo\nHEAD aaa\nbranch refs/heads/audit/p2-two\n",
                    ours=())
    code, ans = M.do_remove("/repo", PLAN, "P2", run=run)
    check("r6 `remove P2` with the phase branch checked out in the MAIN worktree is "
          "refused as the main worktree, attempts no removal, and names the switch "
          "that frees the branch instead: exit %r, %r" % (code, ans),
          code == M.E_FAIL and "MAIN worktree" in ans.get("error", "")
          and "`git switch dev`" in ans.get("remedy", "")
          and not any(c[:2] == ["worktree", "remove"] for c in calls))
    code, ans = M.do_remove("/repo", PLAN, "P9",
                            run=_fake({})[0])
    check("r5 a phase the plan does not have is a USAGE error, not a failure - "
          "there is nothing wrong with the repository",
          code == M.E_USAGE, "exit=%d" % (code,))

    # --- add: preflight before git's three different exit codes ---------------
    run, calls = _f({}, listing="worktree /repo\nHEAD aaa\nbranch refs/heads/audit/p2-two\n",
                    ours=())
    code, ans = M.do_add("/repo", PLAN, "P2", run=run)
    check("a0 `add P2` with the phase branch in the MAIN worktree is refused without "
          "telling the operator to remove the main tree, and names the switch that "
          "frees it: exit %r, %r" % (code, ans),
          code == M.E_FAIL and "remove that worktree" not in ans.get("remedy", "")
          and "`git switch dev`" in ans.get("remedy", "")
          and not any(c[:2] == ["worktree", "add"] for c in calls))
    run, calls = _f({})
    code, ans = M.do_add("/repo", PLAN, "P2", run=run)
    check("a1 adding a worktree for a branch already checked out elsewhere is "
          "refused by us, naming the path - git says the same thing with exit "
          "128, and three of its refusals here carry three different codes",
          code == M.E_FAIL and "/wt-p2" in ans["error"],
          ans["error"][:60])
    run, calls = _f({"rev-parse --verify": (1, "", "")})
    code, ans = M.do_add("/repo", PLAN, "P3", path="/tmp/does-not-exist-p3",
                         run=run)
    check("a2 a branch that does not exist yet is CREATED from the phase's "
          "resolved parent, and one that exists is checked out without -b",
          code == M.E_OK and "-b" in ans["argv"]
          and ans["parent"] == "release/1.2",
          repr(ans["argv"]))
    run, calls = _f({"rev-parse --verify": (0, "sha\n", "")})
    code, ans = M.do_add("/repo", PLAN, "P3", path="/tmp/does-not-exist-p3",
                         run=run)
    check("a3 ...and an EXISTING branch drops -b, which is what the prose told a "
          "human to do by hand",
          code == M.E_OK and "-b" not in ans["argv"], repr(ans["argv"]))
    import _branch
    _ini = {"meta": {"developmentBranch": "dev",
                     "branch": {"template": "{type}/{initials}-{phase}-{slug}"}},
            "phases": [{"id": "P5", "title": "Five", "tasks": []}]}
    run, calls = _f({"rev-parse --verify": (1, "", ""),
                     "config user.name": (0, "Ann Bee\n", "")})
    code, ans = M.do_add("/repo", _ini, "P5", path="/tmp/does-not-exist-p5", run=run)
    _want = _branch.phase_answer(_ini["meta"], _ini["phases"][0], "Ann Bee")["branch"]
    check("a4 a template carrying {initials} checks out the SAME name resolve-branch "
          "and `start` compose - git user.name included - so a phase started in this "
          "worktree recognises its branch: %r vs %r" % (ans.get("branch"), _want),
          code == M.E_OK and ans["branch"] == _want and "/ab-" in _want)

    # --- every verb names a phase's branch the way `add` does ---------------
    # The worktree `add` just cut, under a template carrying {initials} and a git
    # identity that yields some: the listing git would print after that add. A verb
    # that composes the name WITHOUT the user name reads `feature/-p5-five` (or the
    # collapsed form) and so calls this worktree a stranger.
    _cut = "worktree /repo\nHEAD aaa\nbranch refs/heads/dev\n\n" \
           "worktree /wt-p5\nHEAD bbb\nbranch refs/heads/%s\n" % (_want,)
    run, _c = _f({"config user.name": (0, "Ann Bee\n", ""),
                  "status --porcelain": (0, "", "")},
                 listing=_cut, ours=("/wt-p5",))
    code, ans = M.do_list("/repo", _ini, run=run)
    check("n1 `list` owns the worktree `add` cut under an {initials} template - it "
          "names the branch through the same answer, git user.name included, so the "
          "new worktree is a row and not a stranger: rows=%r strangers=%r"
          % ([r["branch"] for r in ans.get("rows", [])],
             [r.get("branch") for r in ans.get("strangers", [])]),
          code == M.E_OK and [r["branch"] for r in ans["rows"]] == [_want]
          and ans["strangers"] == [] and ans["missing"] == [])
    run, calls = _f({"config user.name": (0, "Ann Bee\n", ""),
                     "status --porcelain": (0, "", "")},
                    listing=_cut, ours=("/wt-p5",))
    code, ans = M.do_remove("/repo", _ini, "P5", run=run)
    check("n2 ...and `remove P5` finds that worktree and removes it, rather than "
          "reporting that no worktree holds a branch nobody cut: %r"
          % (ans.get("error") or ans.get("removed"),),
          code == M.E_OK and ans.get("removed") == "/wt-p5"
          and any(c[:2] == ["worktree", "remove"] for c in calls))
    _parents = M.parents_of(_ini, "Ann Bee")
    check("n3 ...and `parents_of` keys the parent by that same name, so the sweep "
          "judges containment against the phase's parent rather than against none: "
          "%r" % (_parents,),
          _parents == {_want: "dev"})
    # THE OTHER DIRECTION: with no git identity the composed name carries no
    # initials, and every verb must agree on THAT too - otherwise n1 passes by a
    # verb reading user.name while `add` does not.
    _bare = _branch.phase_answer(_ini["meta"], _ini["phases"][0], "")["branch"]
    run, _c = _f({"rev-parse --verify": (1, "", ""),
                  "config user.name": (1, "", "")})
    code, bare_add = M.do_add("/repo", _ini, "P5", path="/tmp/does-not-exist-p5",
                              run=run)
    check("n4 with no git identity `add` and `wanted_branches` still agree, on the "
          "name without initials: add=%r wanted=%r"
          % (bare_add.get("branch"), sorted(M.wanted_branches(_ini, ""))),
          code == M.E_OK and bare_add["branch"] == _bare
          and sorted(M.wanted_branches(_ini, "")) == [_bare] and _bare != _want)

    # --- the CLI grammar ------------------------------------------------------
    class _P(object):
        rm_wt = rm_br = prune = False
    check("v1 no verb named yields an EMPTY tuple, which the caller refuses on - "
          "'sweep everything' is not inferred from having found something to do",
          M.verbs_from(_P()) == (), repr(M.verbs_from(_P())))
    _P.rm_wt = True
    check("v2 ...and a named verb comes back by name",
          M.verbs_from(_P()) == ("removeWorktrees",), repr(M.verbs_from(_P())))

    # A REAL manifest on disk, so a USAGE exit below is the grammar's answer and not
    # the manifest failing to load - which also exits 2, and made every refusal here
    # pass whatever the parser did.
    _plan_path = os.path.join(root, "plan.json")
    with open(_plan_path, "w") as fh:
        fh.write(json.dumps(PLAN))
    lines = []
    code = M.main(["sweep", _plan_path, "--apply"], out=lines.append)
    check("v3 `--apply` with no verb is a USAGE error and writes nothing - the "
          "irreversible half needs an explicit ask, because `git worktree remove` "
          "destroys ignored files a status never mentioned",
          code == M.E_USAGE and lines == [], "exit=%d" % (code,))

    def _parses(argv):
        # argparse writes its refusal to stderr; swallowed so the suite's own
        # output stays the cases.
        try:
            with contextlib.redirect_stderr(io.StringIO()):
                M.build_parser().parse_args(argv)
            return True
        except SystemExit:
            return False
    _refused = [v for v in (["add", _plan_path, "P2", "--apply"],
                            ["list", _plan_path, "--apply"],
                            ["remove", _plan_path, "P2", "--apply"],
                            ["add", _plan_path, "P2", "--prune"],
                            ["list", _plan_path, "--force"])
                if _parses(v)]
    check("v4 `--apply` and the sweep verbs parse ONLY under `sweep` - accepted "
          "silently by `add`, they read as an ask the verb never acts on: accepted "
          "%r" % (_refused,),
          _refused == [])
    _accepted = [v for v in (["sweep", _plan_path, "--apply", "--prune"],
                             ["sweep", _plan_path, "--remove-worktrees",
                              "--delete-branches", "--json"],
                             ["add", _plan_path, "P2", "--path", "/x", "--project",
                              "."],
                             ["remove", _plan_path, "P2", "--force"],
                             ["remove", _plan_path, "--path", "/x"],
                             ["list", _plan_path, "--json", "--project", "."])
                 if not _parses(v)]
    check("v5 ...and every documented spelling still parses under its own verb - "
          "the allow case, without which v4 passes by a parser that refuses "
          "everything: refused %r" % (_accepted,),
          _accepted == [])

    # --- render: an error answer prints its error ONCE -----------------------
    # `render` answers an error at its top and returns; the key loop below it
    # carries no `error` key, so nothing can print it a second time. Counted,
    # not searched for: a second copy would still contain the text once.
    _err_lines = []
    M.render("add", {"error": "no such phase", "remedy": "name one", "path": "/x"},
             out=_err_lines.append)
    check("rn1 an error answer prints its error once, then its remedy, and nothing "
          "else - the `path` it also carries is not listed (mutation: drop the early "
          "return from `render` -> red, the `path:` row and a second pass appear): %r"
          % (_err_lines,),
          _err_lines == ["[worktrees] no such phase", "            name one"]
          and "".join(_err_lines).count("no such phase") == 1)
    _ok_lines = []
    M.render("add", {"path": "/x", "task": "P2.1"}, out=_ok_lines.append)
    check("rn2 ...and an answer with no error still lists its keys, the allow case "
          "without which rn1 passes by a `render` that prints nothing: %r" % (_ok_lines,),
          _ok_lines == ["  path:    /x", "  task:    P2.1"])


def _selftest():
    return _harness.run(_cases)


if __name__ == "__main__":
    safe_stdio()
    if "--selftest" in sys.argv[1:]:
        raise SystemExit(_selftest())
    sys.stderr.write("usage: test_manage_worktrees.py --selftest\n")
    raise SystemExit(2)
