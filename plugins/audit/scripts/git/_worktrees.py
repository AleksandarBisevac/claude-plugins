#!/usr/bin/env python3
"""
Which worktrees this repository has, whose phase each one is, and what may be reaped.

WHY THIS IS A MODULE AND NOT A PARAGRAPH. `commands/worktree.md` composes a path --
`../<repo>-<phaseId>` -- and then RECORDS IT NOWHERE. No manifest field, no state
file, no lock names where a phase ran, so the only account of a plan's worktrees is
git's own list and until now nothing read it. Residue accumulates in one direction:
`git worktree prune` clears a hand-deleted worktree's record and LEAVES ITS BRANCH,
so every abandoned parallel run deposits an orphan branch nothing could name.

GIT IS THE REGISTRY, NOT THE MANIFEST. A `phase.worktree` field would be a second
source of truth that goes stale the moment somebody moves a directory. `git worktree
list --porcelain` already gives the authoritative (path, branch) pair; the phase is
joined onto it through `phase.branch`. A worktree made by hand, at a path nobody
predicted, is therefore still seen and still judged.

THE WORD IS `contained`, NOT `merged`. `git merge-base --is-ancestor` answers 1 for a
squash-merged branch: the work IS in the parent and the tip is not an ancestor of it.
A report saying "never merged" about that branch would be false, so nothing here says
it.

EVERY QUESTION HAS THREE ANSWERS. Yes, no, and could-not-ask -- and the third is
loud rather than folded into the second. `_doctor_policy.check_branch_naming` shows
the cost of collapsing them: `merged = (out.returncode == 0)` turns exit 128 (a
`parentBranch` this clone does not have) into a definite "is NOT yet merged"
accusation. `merged_into()` is the shape that cannot do that.

I/O IS AT THE EDGE. `parse_list` and every planner below it are pure functions over
text and dicts, so their cases need no `git init` and can drive branches a fixture
cannot reach. The three functions that must ask git take an injectable `run`.

Reads git, and writes it in two places only. The plans it returns name the argv a
caller would run; running them is `close-phase.py`'s and `manage-worktrees.py`'s
job, and the lock, the journal row and the revalidation are theirs too. The git
writes are `advance_tree`, which moves a task tree's detached HEAD to the phase
head with its uncommitted work carried, and `restore_copy`, which puts back what
the copy a killed move left holds: each is a write and the byte check that decides
it counted as one operation, and a caller holding only the argv could run the
first without the second. `write_record` writes the marker file a worktree's
provenance is read from, and `advance_task_tree` uses it to record a move.
`tree_unsettled` is the one reading of whether such a copy stands beside a tree,
and `refuse_unsettled` the refusal a remover built on it says.

This module carries no `--selftest` of its own; its cases live in
`tests/test__worktrees.py`.
"""
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import time

# The path bootstrap: byte-identical in every `.py` under `scripts/`, counted by
# `_output.path_preamble_violations()`. It walks UP to the directory holding
# `_output.py` instead of counting `dirname()` calls, so it does not encode how deep
# this file sits and keeps working if the file is moved into a subdirectory.
# `install_path()` then adds that directory AND every subdirectory of it holding a
# `.py`: the folders are LABELS, NOT NAMESPACES, and every sibling below is still
# reached by a bare basename.
_anchor_dir = os.path.dirname(os.path.abspath(__file__))
while not os.path.isfile(os.path.join(_anchor_dir, "_output.py")):
    _anchor_up = os.path.dirname(_anchor_dir)
    if _anchor_up == _anchor_dir:
        raise ImportError("audit plugin: walked to the filesystem root from %s "
                          "without finding _output.py - the scripts/ anchor is "
                          "gone and no sibling can be imported" % (__file__,))
    _anchor_dir = _anchor_up
if _anchor_dir not in sys.path:
    sys.path.insert(0, _anchor_dir)

import _output  # noqa: E402  (the anchor: install_path, py_files, safe_stdio)

_output.install_path()

import _loader  # noqa: E402  (load_hooks_config: the one place answers are asked)

# The three answers `merged_into` gives. Named constants rather than bare strings
# because two of them are substrings of each other -- `"contained" in
# "not-contained"` is True -- and a caller comparing with `in` would read a refusal
# as an approval. Callers compare with `==` against these.
CONTAINED = "contained"
NOT_CONTAINED = "not-contained"
UNKNOWN = "unknown"

# The answer a caller gives `cleanup_plan` when it HAS asked where it is standing and
# the answer is "outside every worktree". It exists because absence used to mean that
# `cwd_tree=None` skipped the check, so a caller that never asked and a caller
# that asked and got "nowhere" were one value -- and the panel passed the first one
# literally while the CLI passed the second. `owned` and `settled` already refuse on
# an absent answer; this is the third precondition joining them.
CWD_OUTSIDE = "cwd-outside-every-worktree"

# How a merge can be reached. `refuse` is a mode rather than an absence, so a plan
# always has one and a caller never has to tell "no mode" from "not planned yet".
MERGE_MODES = ("already-contained", "in-parent-worktree", "no-checkout", "refuse")

# What the sweep may do, and it may do nothing by default. A verb the caller did not
# name is not performed, which is why this is a set the caller builds rather than a
# flag the sweep infers from "there was something to do".
SWEEP_VERBS = ("removeWorktrees", "deleteBranches", "prune")

# --- provenance ------------------------------------------------------------------
# THE PLUGIN MAY ONLY REAP WHAT THE PLUGIN STARTED. Being able to SEE a worktree and
# being allowed to DELETE it are different questions, and answering the second from
# git alone is what made the first version of this dangerous: a worktree somebody
# opened by hand, or a colleague's, is indistinguishable from ours by branch name and
# merge state.
#
# The record lives in the worktree's OWN admin directory -- `<common>/worktrees/<n>`,
# what `git rev-parse --git-dir` prints from inside it -- and not in the manifest.
# Three properties come from that placement, and the third is the one that matters:
#
#   * git tolerates unknown files there (measured: `worktree list` is unaffected),
#   * it needs no manifest write, so `/audit:worktree` keeps its "never edits the
#     manifest" contract,
#   * IT DIES WITH ITS SUBJECT. `git worktree remove` and `git worktree prune` delete
#     that directory, so a marker can never outlive the worktree it describes and
#     authorise the removal of a DIFFERENT directory that later reuses the path.
PROVENANCE_FILE = "audit-worktree.json"
PROVENANCE_MARK = "audit"


def native_spelling(path, flavour=None):
    """`path` with every separator the platform's own - `flavour`'s, the
    running platform's path module when None. git prints a directory with
    forward slashes on windows, and a native join onto that spelling names one
    path two ways in one sentence (`C:/r/.git/worktrees/t\\audit-advance`),
    which a reader matching the native spelling never finds. Only the
    alternative separator is rewritten - nothing collapsed, nothing resolved -
    and a platform with none (posix, where a backslash is a character a name
    may hold) gets the path back as written."""
    mod = os.path if flavour is None else flavour
    if not path or not mod.altsep:
        return path
    return path.replace(mod.altsep, mod.sep)


def admin_dir(tree_path, run=None, flavour=None):
    """The worktree's own git-dir, or "" when git will not say - in the native
    spelling (`native_spelling`), so every path joined onto it, and every
    sentence naming one, spells it one way. `flavour` is the path module the
    answer is spelled and joined by, the running platform's when None.

    Asked git rather than composed from the path: the admin directory's NAME is not
    always the basename of the worktree (git disambiguates a collision by appending),
    and composing it would silently point at another worktree's record.
    """
    mod = os.path if flavour is None else flavour
    code, out, _ = _place(tree_path, "--git-dir", run)
    if code != 0:
        return ""
    path = native_spelling((out or "").strip(), mod)
    if not path:
        return ""
    return path if mod.isabs(path) else mod.join(native_spelling(tree_path, mod), path)


def write_record(tree_path, record, run=None):
    """The marker file for `record`, in the worktree's own admin directory.
    Returns `(file, "")`, or `("", why)` -- the one writer of a marker, here
    beside its reader so the tree mover below records a new base through it.
    Serialised first and renamed into place, so a marker that cannot be
    written leaves the one before it whole."""
    admin = admin_dir(tree_path, run=run)
    if not admin:
        return "", "git would not name the admin directory of %s" % (tree_path,)
    path = os.path.join(admin, PROVENANCE_FILE)
    try:
        body = json.dumps(record, indent=1, sort_keys=True) + "\n"
        _write_aside(path, body.encode("utf-8"))
    except (TypeError, ValueError, OSError) as exc:
        return "", "%s could not be written: %s" % (path, exc)
    return path, ""


def read_provenance(tree_path, run=None, expect_branch=None, expect_task=None):
    """{"ours", "record", "basis"} -- did THIS plugin create THIS worktree?

    `ours` is True, False, or None when the question could not be put. None is
    treated as NOT ours by every caller, because the whole point is that an
    unanswered question never authorises a deletion -- but it is a distinct value so
    the report can say "could not tell" rather than "somebody else's", which are
    different things to a reader deciding what to do next.

    `expect_branch` IS WHAT MAKES THE ANSWER ABOUT THIS WORKTREE. The marker
    records the phase and the branch it was written for, and only `createdBy` used to
    be read -- so the join from worktree to phase was made purely from whatever branch
    git reports NOW. An operator who runs `git switch` inside a phase worktree to look
    at something hands P1's still-open working directory to P2's settlement verdict,
    and it is removed with the ignored files `dirtiness()` deliberately cannot see.
    Reproduced against a real worktree. Passing None keeps the weaker question, which
    is right for a report that only asks "did we make this at all".

    `expect_task` IS THE SAME BINDING FOR A TASK TREE. A task tree is detached, so
    its marker carries a `taskId` and no branch, and the branch test cannot say whose
    it is. A marker for another task -- or a phase marker with no `taskId` at all --
    is the plugin's and not THIS task's, so it answers False with the two names.
    """
    admin = admin_dir(tree_path, run=run)
    if not admin:
        return {"ours": None, "record": None,
                "basis": "git would not name the admin directory of %s"
                         % (native_spelling(tree_path),)}
    path = os.path.join(admin, PROVENANCE_FILE)
    if not os.path.isfile(path):
        return {"ours": False, "record": None,
                "basis": "no %s in %s - this worktree was not created by the plugin"
                         % (PROVENANCE_FILE, admin)}
    try:
        with open(path, "r", encoding="utf-8") as fh:
            rec = json.load(fh)
    except Exception as exc:
        return {"ours": None, "record": None,
                "basis": "%s could not be read: %s" % (path, exc)}
    if not isinstance(rec, dict) or rec.get("createdBy") != PROVENANCE_MARK:
        return {"ours": False, "record": rec if isinstance(rec, dict) else None,
                "basis": "%s does not carry createdBy=%r" % (path,
                                                             PROVENANCE_MARK)}
    if expect_branch is not None and rec.get("branch") != expect_branch:
        # The marker is ours and describes a DIFFERENT job. Not "somebody else's" and
        # not "could not tell" - a third thing, and the wording has to say which,
        # because the repair is neither "leave it alone" nor "investigate git".
        return {"ours": False, "record": rec,
                "basis": "%s was created by this plugin for phase %r on branch %r, "
                         "and this worktree now holds %r - the marker does not "
                         "describe the work in it"
                         % (path, rec.get("phaseId"), rec.get("branch"),
                            expect_branch)}
    if expect_task is not None and rec.get("taskId") != expect_task:
        return {"ours": False, "record": rec,
                "basis": "%s was created by this plugin for task %r, not for task "
                         "%r - the marker does not describe the work in it"
                         % (path, rec.get("taskId"), expect_task)}
    return {"ours": True, "record": rec, "basis": path}


def task_tree_home(root, run=None):
    """None when `root` is not a task tree, else {"taskId", "phaseTree",
    "refusal"} -- the tree a plan write made at `root` belongs in.

    A task tree's plan is replaced by the phase tree's at integration, so the
    phase tree is where a record made there is kept. A task tree is a worktree
    whose plugin marker names a `taskId`; the marker's `phaseTree` is the tree
    it was cut from. `refusal` is "" when that tree is a directory and the
    sentence naming it when it is not -- a write redirected to a tree that is
    gone has nowhere to land, and the task tree's copy is the one that is lost.
    A marker that cannot be read, or that is not the plugin's, is not a task
    tree: every caller then writes where it stands, as it does in a phase tree.
    """
    prov = read_provenance(root, run=run)
    rec = prov.get("record") or {}
    if prov.get("ours") is not True or not rec.get("taskId"):
        return None
    task_id = str(rec["taskId"])
    phase_tree = rec.get("phaseTree")
    if not phase_tree:
        return {"taskId": task_id, "phaseTree": None,
                "refusal": "%s is task %s's tree but its marker %s names no "
                           "phaseTree, so the plan this write belongs in cannot "
                           "be found" % (native_spelling(root), task_id,
                                         prov.get("basis"))}
    if not os.path.isdir(phase_tree):
        return {"taskId": task_id, "phaseTree": phase_tree,
                "refusal": "%s is task %s's tree and its marker names the phase "
                           "tree %s, which is not a directory any more - nothing "
                           "written" % (native_spelling(root), task_id,
                                        native_spelling(phase_tree))}
    return {"taskId": task_id, "phaseTree": phase_tree, "refusal": ""}


def phase_settled(phase, terminal, status_of=None):
    """{"settled", "why"} -- has the plugin FINISHED with this phase?

    A branch being contained in its parent says the COMMITS are safe. It says nothing
    about whether the plugin is done: a phase can be merged early, or merged and then
    re-opened, or have a task still running while an earlier commit already landed.
    Sign-off is the event that means finished, and it leaves three marks -- so all
    three are asked, and the FIRST failing one is the reason reported.

    `terminal` is the set of statuses that end a task, passed in rather than imported:
    `_manifest_io.TERMINAL` is a layer-mate's, and a second copy of it here would be a
    second opinion about whether a phase is over.

    `status_of` is the same move for the phase's own status: every caller hands in
    `_manifest_io.effective_phase_status`, because sign-off now RECORDS a verdict and
    no longer writes `status` - reading the stored field alone would refuse the
    cleanup every signed-off merge owes. Omitted, the stored field is read.
    """
    phase = phase or {}
    status = status_of(phase) if status_of else phase.get("status")
    if status != "done":
        return {"settled": False,
                "why": "phase %s is %r, not 'done' - sign-off has not passed"
                       % (phase.get("id"), status)}
    # AN ENTRY THIS CANNOT READ IS A REFUSAL, NOT A FINISHED TASK. The
    # `isinstance` test used to sit inside the comprehension, where it dropped the
    # item from the OPEN list -- so `"tasks": ["P2.1", "P2.2"]`, or a `tasks` object
    # rather than an array, produced `settled: True` with a `why` that stated "every
    # task is terminal" about a list it had never looked at. `settled` is one of the
    # two permission gates for deleting a working directory, and the sweep does not
    # revalidate the manifest first, so a half-written one reaches this directly.
    tasks = phase.get("tasks") or []
    unreadable = [t for t in tasks if not isinstance(t, dict)]
    if unreadable:
        return {"settled": False,
                "why": "phase %s has %d task entr%s that could not be read as a "
                       "task object (first: %r) - a phase is never called finished "
                       "on a list this cannot see into"
                       % (phase.get("id"), len(unreadable),
                          "y" if len(unreadable) == 1 else "ies", unreadable[0])}
    open_tasks = [str(t.get("id")) for t in tasks
                  if t.get("status") not in terminal]
    if open_tasks:
        return {"settled": False,
                "why": "phase %s still has unfinished task(s): %s"
                       % (phase.get("id"), ", ".join(open_tasks))}
    if not phase.get("mergedAt"):
        return {"settled": False,
                "why": "phase %s records no mergedAt, so nothing says the merge "
                       "happened" % (phase.get("id"),)}
    return {"settled": True,
            "why": "phase %s is done, every task is terminal, and mergedAt is %s"
                   % (phase.get("id"), phase.get("mergedAt"))}


# --- the runner -----------------------------------------------------------------

def _git(git_root, args, timeout=60):
    """(code, stdout, stderr), or (None, "", why) when git could not be run.

    KEEPS BOTH STREAMS ON BOTH PATHS, which is not the shape `_commit_trail._git`
    has. That one sends stderr to DEVNULL because its answers are READS whose
    absence is itself an answer. These answers are consumed by a WRITER, and the two
    commands a writer needs split their output the opposite way from each other:
    `git fetch` writes everything to stderr and nothing to stdout, while `git merge
    --ff-only` on a refusal writes `Aborting` to stderr and `Updating <a>..<b>` to
    stdout. Discarding either stream loses a refusal a human has to act on.

    It cannot borrow `_commit_trail._git` for a second reason: that module is a
    LAYER-MATE, and a sideways edge is the one `_deps.layer_violations()`
    refuses.
    """
    code, out, err = _git_bytes(git_root, args, timeout)
    return (code, out.decode("utf-8", "replace"), err)


def _git_bytes(git_root, args, timeout=60):
    """`_git`'s answer with stdout left as git wrote it: (code, bytes, stderr),
    or (None, b"", why). For a read whose answer IS the bytes - a decode with
    "replace" turns every invalid sequence into one character, so two files
    differing only there would read as equal."""
    if not shutil.which("git"):
        return (None, b"", "git is not on PATH")
    argv = ["git"]
    if git_root:
        argv.extend(["-C", git_root])
    argv.extend(list(args))
    try:
        out = subprocess.run(argv, stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE, timeout=timeout)
    except Exception as exc:
        return (None, b"", "%s" % (exc,))
    return (out.returncode, out.stdout, out.stderr.decode("utf-8", "replace"))


_REAL_GIT = _git


def _runner(run):
    """The injected runner, or the real one. One line, named, because every public
    function below takes `run=None` and repeating the conditional is where one of
    them would eventually get it backwards."""
    return run if run is not None else _git


def _place(cwd, field, run):
    """`(code, out, err)` of `git -C <cwd> rev-parse <field>`, for a field that
    names a place. With the real runner and a directory named, the answer
    comes through `_config`'s place memo, which every caller in this process
    shares and which re-checks a kept answer against the disk before reusing
    it; a runner a caller injected, a `_git` a case replaced, or no directory
    (the process's own, which `_git` asks without `-C`) is asked as before. A
    refusal comes back as a non-zero code beside git's own first line of
    stderr."""
    fn = _runner(run)
    if fn is not _REAL_GIT or not cwd:
        return fn(cwd, ["rev-parse", field])
    got, why = _loader.load_hooks_config(modname="audit__config").git_place(
        cwd, [field], timeout=60)
    if got is None:
        return 128, "", why
    return 0, got[0] + "\n", ""


# --- parsing (pure) --------------------------------------------------------------

def _records(text, nul):
    """The raw attribute lines, grouped per worktree, in git's order.

    Both spellings end a record with an EMPTY item -- a blank line in the plain
    form, an extra NUL in the `-z` form -- so one loop reads both and there is no
    second parser to keep agreeing with the first.
    """
    sep = "\0" if nul else "\n"
    out, cur = [], []
    for item in text.split(sep):
        if not nul:
            item = item.rstrip("\r")
        if item == "":
            if cur:
                out.append(cur)
                cur = []
            continue
        cur.append(item)
    if cur:
        out.append(cur)
    return out


def _is_zero_sha(sha):
    """An all-zero HEAD is git's spelling of an UNBORN branch, not a commit.

    A fresh repository's worktree prints forty zeros. Handing that to `rev-parse`
    or to `merge-base` produces `fatal: Not a valid object name`, so it is named
    here and refused there rather than travelling as though it were a SHA. Written
    as "every character is zero" so a sha256 repository's sixty-four zeros are the
    same answer.
    """
    return bool(sha) and set(sha) == set("0")


def _native_path(path):
    """git's spelling of a worktree path, made this platform's own only when it
    names a drive: git prints `C:/x/y` on Windows, which `os.path.normpath`
    turns into `C:\\x\\y`, while a drive-less path (`/repo`) is not a native
    Windows path and `normpath` would rewrite it to `\\repo`."""
    return os.path.normpath(path) if os.path.splitdrive(path)[0] else path


def parse_list(text, nul=False):
    """The records in `git worktree list --porcelain` output, in git's order.

    EVERY KEY IS ALWAYS PRESENT, so a caller never has to tell "absent" from
    "false":

        path            str, git's spelling; a path with a drive is run through
                        os.path.normpath so it is this platform's own
                        (backslashes on Windows, where git prints forward
                        slashes), any other path is kept exactly as printed;
                        symlinks stay unresolved -- see same_tree
        head            str SHA, or "" for a bare record
        unborn          True when head is the all-zero SHA
        branch          the short name ("feature/p1"), or None when detached or bare.
                        None and never "" -- a falsy check would otherwise let a
                        detached tree match a lookup for a branch named ""
        ref             the full "refs/heads/..." spelling, or None
        detached        bool
        bare            bool
        locked          bool
        lockReason      str, "" when locked with no reason
        prunable        bool
        prunableReason  str
        isMain          True for the FIRST record only, which is what git's own
                        ordering guarantees

    `locked` IS THE ANSWER AND THE REASON IS DECORATION. git prints a bare `locked`
    line as readily as `locked <why>`, so an implementation that reads the reason as
    the flag misses half the locked worktrees -- and a locked worktree that reads as
    unlocked is one a sweep would try to remove.

    `nul=True` parses the `-z` form. Prefer it wherever the caller can: without it a
    worktree path containing a newline splits into two records and the second is
    garbage.
    """
    out = []
    for index, lines in enumerate(_records(text or "", nul)):
        rec = {"path": "", "head": "", "unborn": False, "branch": None,
               "ref": None, "detached": False, "bare": False,
               "locked": False, "lockReason": "", "prunable": False,
               "prunableReason": "", "isMain": index == 0}
        for line in lines:
            # Split once only: a worktree path may contain spaces, and git does not
            # quote or escape it.
            key, _, rest = line.partition(" ")
            if key == "worktree":
                rec["path"] = _native_path(rest)
            elif key == "HEAD":
                rec["head"] = rest
                rec["unborn"] = _is_zero_sha(rest)
            elif key == "branch":
                rec["ref"] = rest
                rec["branch"] = rest[len("refs/heads/"):] \
                    if rest.startswith("refs/heads/") else rest
            elif key == "detached":
                rec["detached"] = True
            elif key == "bare":
                rec["bare"] = True
            elif key == "locked":
                rec["locked"] = True
                rec["lockReason"] = rest
            elif key == "prunable":
                rec["prunable"] = True
                rec["prunableReason"] = rest
        out.append(rec)
    return out


def parse_error(code, stderr, records=None):
    """Why the list could not be read, or "" when it could.

    A SEPARATE FUNCTION FROM `parse_list` so "git said nothing" and "git said no"
    are two answers rather than one empty list. And an empty parse from a git that
    exited 0 IS an error: the main worktree is always a record, so a healthy
    repository cannot list none. Reporting that as "no worktrees" is the clean sheet
    this whole module exists to avoid, which is why `records` is read here rather
    than left to each caller to remember.
    """
    if code is None:
        return "git could not be run: %s" % ((stderr or "unknown reason").strip(),)
    if code != 0:
        first = (stderr or "").strip().split("\n")[0]
        return first or "git exited %d and said nothing" % (code,)
    if records is not None and not records:
        return ("git listed no worktree at all, which cannot happen in a "
                "repository - the main worktree is always a record")
    return ""


# --- identity (pure, given a resolver) -------------------------------------------

def same_tree(a, b, resolve=None):
    """Do two paths name one directory? `resolve` defaults to os.path.realpath.

    REALPATH AND NOT ABSPATH, and this is not a preference. git prints the RESOLVED
    path even when it was reached through a symlink -- and on macOS `/tmp` and every
    `tempfile.mkdtemp()` are symlinks into `/private`, so an abspath comparison
    answers "different directories" for one directory. It is right on ubuntu and
    wrong on macOS, which is the worst kind of wrong: CI would stay green.

    `resolve` is an ARGUMENT so a case can inject a fake resolver and separate the
    two implementations on every platform, rather than only on the one whose
    filesystem happens to expose the bug.
    """
    fn = resolve if resolve is not None else os.path.realpath
    if not a or not b:
        return False
    try:
        return fn(a) == fn(b)
    except Exception:
        return False


def holder_of(trees, branch, resolve=None):
    """{"tree", "basis"} -- the worktree holding `branch`, and how that is known.

    A PRUNABLE RECORD STILL COUNTS AS A HOLDER. git refuses both `branch -d` and
    `fetch . <b>:<p>` for a branch held by a worktree whose directory was deleted by
    hand -- the errors name a path that no longer exists -- so reporting it as free
    produces a plan git rejects and a message nobody can act on.
    """
    if not branch:
        return {"tree": None, "basis": "no branch to look for"}
    for rec in trees or []:
        if rec.get("branch") == branch:
            return {"tree": rec, "basis": "worktree list names %s at %s"
                    % (branch, rec.get("path"))}
    return {"tree": None,
            "basis": "worktree list names no worktree holding %s" % (branch,)}


def within_tree(root, path, resolve=None):
    """True when `path` IS `root` or sits under it, on resolved paths.

    THE SEPARATOR BOUNDARY IS THE WHOLE POINT, not tidiness: a bare `startswith`
    makes `/x/repo-P1-old` a child of `/x/repo-P1`, and those are two worktrees whose
    only relationship is a shared prefix. Removing one because the caller is in the
    other is the same class of mistake this function exists to prevent.

    AND BOTH SPELLINGS ARE ONE SEPARATOR, which is not a tidy-up either. The two
    sides of this comparison come from different places: git's porcelain prints
    POSIX separators on EVERY platform, while `os.getcwd()` on Windows gives
    backslashes. A boundary built from `os.sep` then compares a slash-spelled root
    against a backslash-spelled cwd and answers False - so on Windows the "do not
    delete the directory you are standing in" guard would go quietly back to never
    firing,
    which is the same defect returning on one platform. Caught by windows-latest
    on the 2.1.1 candidate, which is the second time that leg has found a real
    defect a green macOS run had.
    """
    fn = resolve if resolve is not None else os.path.realpath
    if not root or not path:
        return False
    try:
        a, b = fn(root).replace("\\", "/"), fn(path).replace("\\", "/")
    except Exception:
        return False
    return a == b or b.startswith(a.rstrip("/") + "/")


def standing_in(trees, cwd, resolve=None):
    """The worktree this process is inside, or None.

    `git worktree remove` will delete the tree the caller's cwd is inside --
    measured: silently, exit 0, empty stdout AND empty stderr, and the ignored files
    a `git status` never mentioned go with it. Nothing in git asks the question, so
    this is the only place it can be asked.

    INSIDE, NOT AT. This was realpath EQUALITY, which answered a different
    question than its own docstring asked: from `<worktree>/src` it returned None and
    the guard never fired, so one `cd` into a subdirectory turned the refusal into
    the deletion. Reproduced on a real repository -- clean per `status --porcelain`,
    exit 0, directory and `.env` both gone.

    THE INNERMOST MATCH WINS, because a worktree nested under the main one (`<repo>/
    worktrees/P1`) is inside two records and git resolves such a path to the deeper
    of them. Returning the first would name the main worktree, which is never removed
    anyway -- so the guard would silently stop protecting the linked one.
    """
    best = None
    for rec in trees or []:
        if within_tree(rec.get("path"), cwd, resolve=resolve):
            if best is None or len(str(rec.get("path") or "")) > \
                    len(str(best.get("path") or "")):
                best = rec
    return best


def phase_trees(trees, wanted_branches, resolve=None):
    """{"named", "strangers", "basis"} -- the allow-list, split rather than filtered.

    `wanted_branches` is a branch-name -> phaseId mapping the CALLER built from the
    manifest. `_branch` is a layer-mate and cannot be imported here, so composed
    names arrive as ARGUMENTS -- which is `_ado_tracked`'s constraint and the same
    benefit: this whole classifier is exercised with a dict and no repository.

    `strangers` is the safety property and it is RETURNED rather than dropped. A
    worktree this plan does not name is reported and never touched, the way
    `commit-task-work` reports foreign staged paths rather than sweeping them in.
    A filter would make the same decision and say nothing about it, and a silent
    skip over somebody's unrelated worktree is indistinguishable from not having
    looked.
    """
    named, strangers = [], []
    wanted = wanted_branches or {}
    for rec in trees or []:
        if rec.get("isMain"):
            continue
        branch = rec.get("branch")
        if branch and branch in wanted:
            row = dict(rec)
            row["phaseId"] = wanted[branch]
            named.append(row)
        else:
            strangers.append(rec)
    return {"named": named, "strangers": strangers,
            "basis": "the plan names %d branch(es); git lists %d linked worktree(s)"
                     % (len(wanted), len(named) + len(strangers))}


# --- questions that need git -----------------------------------------------------

def tree_root(cwd, run=None):
    """{"root", "basis"} -- the working tree `cwd` stands in; `root` is None when
    git would not say.

    ASKED OF GIT, NOT OF THE FILESYSTEM. A linked worktree's `.git` is a FILE, an
    ordinary checkout's is a directory, and a subdirectory of either holds
    neither -- so a marker hunt answers "is a repository rooted here" and not
    "which working tree is this directory in", and those differ at exactly the
    place a caller standing two levels down needs them to agree.

    `standing_in` ANSWERS THE SAME QUESTION FROM A LIST, and is the door for a
    caller that already has one: it is bounded to the worktrees of one
    repository, which is what the sweep needs and what a caller holding nothing
    but a directory cannot build. This door is bounded by nothing -- it names
    whatever tree the directory is in, including one belonging to a repository
    the caller has never heard of.

    None rather than a guess when git is absent, refuses or times out. A caller
    that renders "you are standing somewhere else" off a guess would announce it
    on every machine without git, and a divergence nobody can verify is the
    advisory people learn to scroll past.
    """
    asked = "git -C %s rev-parse --show-toplevel" % (cwd,)
    code, out, err = _place(cwd, "--show-toplevel", run)
    if code != 0:
        return {"root": None,
                "basis": "%s could not be asked: %s"
                         % (asked, (err or "").strip().split("\n")[0])}
    top = (out or "").strip()
    if not top:
        return {"root": None, "basis": "%s answered with nothing" % (asked,)}
    return {"root": top, "basis": asked}


def merged_into(git_root, branch, parent, run=None):
    """{"answer", "basis", "detail"} -- CONTAINED, NOT_CONTAINED or UNKNOWN.

    THREE ANSWERS, NEVER A BOOLEAN, AND UNKNOWN IS THE LOUD ONE. `git merge-base
    --is-ancestor` exits 0 for contained, 1 for not, and 128 when either ref does not
    resolve -- a `parentBranch` absent from this clone, or an unborn HEAD. `code == 0`
    collapses 1 and 128 into one answer, which is the defect live in
    `_doctor_policy.check_branch_naming` today: a missing parent is printed there as
    a definite "is NOT yet merged".

    `detail` carries the squash sentence for NOT_CONTAINED. A squash-merged branch
    is IN the parent and is not an ancestor of it, so a report that turned this
    answer into "the work never landed" would be false about a real and common
    workflow. What was measured is that the tip is not reachable, and that is what
    the line says.
    """
    fn = _runner(run)
    if not branch or not parent:
        return {"answer": UNKNOWN, "detail": "",
                "basis": "no %s to ask about" % ("branch" if not branch
                                                 else "parent branch",)}
    code, _, err = fn(git_root, ["merge-base", "--is-ancestor", branch, parent])
    asked = "git merge-base --is-ancestor %s %s" % (branch, parent)
    if code == 0:
        return {"answer": CONTAINED, "detail": "", "basis": asked}
    if code == 1:
        return {"answer": NOT_CONTAINED,
                "detail": ("the tip of %s is not reachable from %s; a squash merge "
                           "gives this same answer for work that DID land"
                           % (branch, parent)),
                "basis": asked}
    return {"answer": UNKNOWN,
            "detail": (err or "").strip().split("\n")[0],
            "basis": "%s could not be asked" % (asked,)}


def git_user_name(git_root, run=None):
    """`git config user.name`, or "" when git cannot say.

    What a branch's `{initials}` come from when `meta.branch.initials` is unset.
    One reader for every door that names a phase branch - `resolve-branch.py`,
    `/audit:worktree add` and `audit-task start` - because two readers composed
    two different names for one phase the day a template carried `{initials}`.
    Fail-open: a machine with no git identity gets a branch with no initials
    rather than no branch.
    """
    code, out, _err = _runner(run)(git_root or ".", ["config", "user.name"])
    return (out or "").strip() if code == 0 else ""


def ref_exists(git_root, ref, run=None):
    """{"exists", "sha", "basis"} -- `exists` is True, False, or None for unknown.

    THE PRECONDITION THE NO-CHECKOUT MERGE CANNOT DO WITHOUT. Measured: `git fetch .
    <branch>:<parent>` CREATES `<parent>` when it does not exist, prints
    `* [new branch]` and exits 0. A phase whose `parentBranch` is a typo would
    therefore be reported as successfully merged into a branch that command had just
    invented. `git rev-parse --verify --quiet refs/heads/<name>` exits 0 with the
    SHA or 1 with nothing; anything else is None and the caller refuses.
    """
    fn = _runner(run)
    if not ref:
        return {"exists": False, "sha": "", "basis": "no ref named"}
    full = ref if ref.startswith("refs/") else "refs/heads/%s" % (ref,)
    code, out, _ = fn(git_root, ["rev-parse", "--verify", "--quiet", full])
    asked = "git rev-parse --verify --quiet %s" % (full,)
    if code == 0:
        return {"exists": True, "sha": (out or "").strip(), "basis": asked}
    if code == 1:
        return {"exists": False, "sha": "", "basis": asked}
    return {"exists": None, "sha": "", "basis": "%s could not be asked" % (asked,)}


def dirtiness(tree_path, run=None):
    """{"dirty", "lines", "basis"} -- `dirty` is True, False, or None for unknown.

    None rather than False when git would not describe the tree, because "clean" and
    "unreadable" are the two answers a boolean renders identically -- and the one
    that leads to a `worktree remove` nobody sanctioned.

    IGNORED FILES ARE NOT DIRT HERE, AND THAT MATCHES `git worktree remove`.
    Measured: a worktree holding an ignored `node_modules/` and `build.log` reports
    zero status lines and is removed without complaint. The two agree, and the price
    of that agreement is that removal destroys ignored content -- a `.env` in a
    parallel-run worktree dies with the sweep. That is stated in the refusal text
    rather than left to be discovered.

    `-uall` and not the default: a directory of untracked files collapses to one
    line without it, so the count under-reports exactly where the operator needs the
    names. That is the same correction already made elsewhere in this tree.
    """
    fn = _runner(run)
    code, out, err = fn(tree_path, ["status", "--porcelain", "-uall"])
    asked = "git -C %s status --porcelain -uall" % (tree_path,)
    if code != 0:
        return {"dirty": None, "lines": [],
                "basis": "%s could not be asked: %s"
                         % (asked, (err or "").strip().split("\n")[0])}
    lines = [ln for ln in (out or "").split("\n") if ln.strip()]
    return {"dirty": bool(lines), "lines": lines, "basis": asked}


def list_worktrees(git_root, run=None, nul=True):
    """{"trees", "error", "basis"} -- the composed reader every caller wants.

    Front door rather than a fourth place that remembers to pair `parse_list` with
    `parse_error`. `nul=True` by default, because the newline-safe spelling is the
    right default and the plain one exists for a case that pins the other parser.

    AND IT FALLS BACK, because `-z` is not as old as the command. `git worktree list
    --porcelain` predates it by years; `-z` arrives in 2.36, and Ubuntu 22.04 LTS
    ships 2.34 while Debian 11 ships 2.30. Without a fallback the whole feature -
    every `/audit:worktree` verb, sign-off's cleanup, the panel's table and the
    doctor's residue row - fails on a default LTS install with `unknown switch 'z'`,
    which reads like a broken plugin rather than an old git. The module already
    carries a parser for the newline form and `p10` pins the two equal, so the plain
    spelling is a real answer here rather than a default invented to fill a gap. What
    is lost is newline-safety in a path, and the basis says which spelling answered.
    """
    fn = _runner(run)
    args = ["worktree", "list", "--porcelain"]
    if nul:
        args.append("-z")
    code, out, err = fn(git_root, args)
    if nul and code not in (0, None) and _rejected_z(err, out):
        code, out, err = fn(git_root, ["worktree", "list", "--porcelain"])
        nul = False
    trees = parse_list(out or "", nul=nul) if code == 0 else []
    return {"trees": trees, "error": parse_error(code, err, trees),
            "basis": "git worktree list --porcelain%s" % (" -z" if nul else "",)}


def default_tree_path(git_root, name):
    """`../<repo>-<name>` -- where a phase's or a task's tree is cut when no
    path is named, the convention `commands/worktree.md` states in prose.

    The name is used for the directory name and is SANITISED here, which the
    prose never did: an id carrying a path separator would compose a path outside the
    intended parent, and `migrate-manifest.py` already does the same check for shard
    filenames. Anything that is not a plain identifier character becomes a hyphen.
    """
    safe = "".join(c if (c.isalnum() or c in "._-") else "-"
                   for c in str(name))
    # A component made only of dots is the one shape that still travels: `..` as a
    # WHOLE component walks up, and every other appearance of a dot is an ordinary
    # character in an ordinary name. The prefix below already prevents it, and this
    # says so rather than leaving a reader to work out why.
    safe = safe.strip(".-") or "phase"
    base = os.path.basename(os.path.abspath(git_root))
    return os.path.join(os.path.dirname(os.path.abspath(git_root)),
                        "%s-%s" % (base, safe))


def in_a_repository(path):
    """Whether `path` or a directory above it holds a `.git` entry.

    The fact that tells a directory in no repository - where no worktree,
    lock or task tree can stand, an answer - from a repository git could not
    describe, a failure: a `.git` file or directory is what makes a directory
    part of a repository at all, so its absence all the way up is the one
    reading that means no repository.
    """
    here = os.path.realpath(path or ".")
    while True:
        if os.path.exists(os.path.join(here, ".git")):
            return True
        up = os.path.dirname(here)
        if up == here:
            return False
        here = up


def marked_trees(git_root, run=None):
    """{"rows", "error", "basis"} - every task tree git lists, read with the
    marker in it: `rows` holds one {"key", "phaseId", "path", "base",
    "record"} per worktree whose directory stands and whose marker is the
    plugin's (`read_provenance`) and names a key - a task id, or the key a
    redo keeps an old tree under - the path in the platform's own spelling
    (`native_spelling`), the one `os.path.abspath` gives the verb that cut it.
    Nothing a caller recorded is asked, so a caller that lost its own records
    still finds every tree; a phase tree's marker names no key and is left out.

    `rows` is None beside `error` when git would not list its worktrees: an
    unanswered question is not "no tree stands"."""
    listed = list_worktrees(git_root, run=run)
    if listed["error"]:
        return {"rows": None, "error": listed["error"], "basis": listed["basis"]}
    rows = []
    for row in listed["trees"]:
        path = row.get("path")
        if row.get("isMain") or not path or not os.path.isdir(path):
            continue
        held = read_provenance(path, run=run)
        record = held.get("record") or {}
        if held.get("ours") is True and record.get("taskId"):
            rows.append({"key": str(record["taskId"]),
                         "phaseId": record.get("phaseId"),
                         "path": native_spelling(path),
                         "base": record.get("base"), "record": record})
    return {"rows": rows, "error": None, "basis": listed["basis"]}


def configured_tree_path(git_root, config, key):
    """`<root>/<repo>-<key>` when `executor.worktreeRoot` of `config` names a
    root (a relative one is read from `git_root`), else None - the path a
    drive hands `task-add` when it cuts a task's tree, which composes
    `default_tree_path` for itself when it is handed none."""
    root = ((config or {}).get("executor") or {}).get("worktreeRoot")
    if not isinstance(root, str) or not root.strip():
        return None
    safe = "".join(c if (c.isalnum() or c in "._-") else "-"
                   for c in str(key)).strip(".-") or "task"
    return os.path.join(os.path.abspath(os.path.join(git_root, root)),
                        "%s-%s" % (os.path.basename(os.path.abspath(git_root)), safe))


def _same_place(left, right):
    return (os.path.normcase(os.path.realpath(left))
            == os.path.normcase(os.path.realpath(right)))


def task_trees(git_root, phase_id, run=None, config=None):
    """{"trees", "duplicates", "error", "basis"} - the task trees of
    `phase_id` (`marked_trees` narrowed to the markers naming that phase),
    the one reading a drive's wave and its kept trees come from: `trees` maps
    the key each marker names to {"path", "base", "record"}. `trees` is None
    beside `error` when git would not list its worktrees.

    A key that two or more trees carry is decided here and nowhere else, never
    by the order git lists them (which differs by platform): the tree standing
    where the key's tree is cut (`configured_tree_path` of `config`, else
    `default_tree_path`) is the key's, and each other tree carrying the key is
    a row of `duplicates`, the `marked_trees` row with `chosen` - the path of
    the tree `trees` names for the key, None when no candidate stands at the
    place and so none is chosen and the key is absent from `trees`. A key one
    tree carries is that tree's wherever it stands."""
    read = marked_trees(git_root, run=run)
    if read["rows"] is None:
        return {"trees": None, "duplicates": None, "error": read["error"],
                "basis": read["basis"]}
    by_key = {}
    for row in read["rows"]:
        if row["phaseId"] == phase_id:
            by_key.setdefault(row["key"], []).append(row)
    found, duplicates = {}, []
    for key, rows in by_key.items():
        place = (configured_tree_path(git_root, config, key)
                 or default_tree_path(git_root, key))
        chosen = rows[0] if len(rows) == 1 else next(
            (r for r in rows if _same_place(r["path"], place)), None)
        if chosen:
            found[key] = {"path": chosen["path"], "base": chosen["base"],
                          "record": chosen["record"]}
        duplicates += [dict(r, chosen=chosen["path"] if chosen else None)
                       for r in sorted(rows, key=lambda r: r["path"])
                       if r is not chosen]
    return {"trees": found, "duplicates": duplicates, "error": None,
            "basis": read["basis"]}


def unresolved_trees_words(git_root, config, duplicates):
    """The refusal naming the trees carrying one key when none of them stands
    where that key's tree is cut, or None when every duplicate has a chosen
    tree (`task_trees`' `duplicates`). One sentence for the drive and for
    `task-add`, so the two cannot word the same fact two ways; the key named is
    the first in sorted order, and its paths are sorted, never git's order."""
    unresolved = sorted((d["key"], native_spelling(d["path"]))
                        for d in duplicates if d["chosen"] is None)
    if not unresolved:
        return None
    key = unresolved[0][0]
    paths = [p for k, p in unresolved if k == key]
    place = configured_tree_path(git_root, config, key) \
        or default_tree_path(git_root, key)
    return ("%d trees carry the key %r and none stands where %s is cut (%s), so "
            "which is its tree is not known: %s; remove the one that is not, or "
            "move the right one there"
            % (len(paths), key, key, native_spelling(place), " and ".join(paths)))


def _rejected_z(err, out):
    """Did git refuse the `-z` FLAG, as opposed to failing at the job?

    Read off the message rather than off the exit code, because git spends 128 and
    129 on several things and "this repository is broken" must not be retried as if
    it were "this git is old". Both spellings git has used are matched, and the test
    is narrowed to a message that also names the option, so a repository error that
    happens to contain the word `usage` is not swallowed.
    """
    text = ("%s %s" % (err or "", out or "")).lower()
    return ("unknown switch" in text or "unknown option" in text
            or "usage: git worktree" in text) and "z" in text


# --- planning the merge (pure, given the answers above) --------------------------

def _refusal(why, remedy):
    """One refusal, in two halves. The remedy is separate from the reason because a
    refusal a reader cannot act on gets routed around, and the thing that has to
    change is usually not the thing that is wrong."""
    return {"why": why, "remedy": remedy}


# The one refusal kind a caller acts on: the task's work changes files that
# moved between the tree's base and the head. Read as a field, never off `why`.
REFUSED_WORK_MOVED = "work-moved"


def _refusal_of(kind, why, remedy):
    """`_refusal`, carrying `kind` when there is one."""
    return dict(_refusal(why, remedy), kind=kind) if kind else _refusal(why, remedy)


def merge_plan(trees, branch, parent, contained, parent_exists, parent_dirty,
               dirty_lines=None, cwd_tree=None):
    """{"mode", "where", "argv", "refusal", "basis"} -- HOW this merge must be done,
    decided in full before a single git write.

    Every precondition is validated here, which is `commit-task-work.py`'s rule
    applied to a merge: a plan that refuses has written nothing, so there is no
    half-made state to unpick.

    THE ORDER OF THE QUESTIONS IS THE DESIGN, not a style:

      1. `contained is UNKNOWN`   -> refuse. A could-not-ask is never a merge, and it
                                     is never a "not merged" either.
      2. `contained is CONTAINED` -> already-contained, zero git writes. ASKED SECOND
                                     AND NOT LAST BECAUSE THE NO-CHECKOUT PATH CANNOT
                                     SEE IT: measured, `git fetch . <b>:<p>` reports
                                     an already-landed phase as
                                     `! [rejected] (non-fast-forward)` exit 1 --
                                     byte-identical to a genuine divergence -- while
                                     `git merge --ff-only` calls the same state
                                     `Already up to date.` exit 0. Two write paths
                                     must not give one repository two verdicts.
      3. parent held by a worktree -> in-parent-worktree. Refuses when that record is
                                     prunable (the directory is gone, so `git -C`
                                     cannot run there) or when the tree is dirty or
                                     unreadable.
      4. parent ref absent         -> refuse. Named apart from every other refusal
                                     because the failure it prevents is silent branch
                                     CREATION, not an error: `git fetch` invents the
                                     target and exits 0.
      5. otherwise                 -> no-checkout. NO leading "+" in the refspec,
                                     ever: the plus is the force spelling, and git's
                                     own fast-forward check is the whole safety of
                                     this path.

    THE DIRTY REFUSAL IS OURS AND SAYS SO. Measured: git fast-forwards over unrelated
    dirt and exits 0, leaving the dirt alone; it refuses only when the merge would
    overwrite the dirty path. Wording this as though git refused would be a claim the
    operator disproves in one command, and a guard disproved once is a guard routed
    around.

    THIS FUNCTION NEVER PLANS A `git switch`. The merge is one path that works from
    inside a worktree, from the main tree and from a bare checkout, and it stays that.
    The one switch a landing makes is decided apart, by `landing_switch`, because it
    depends on facts the merge does not ask: which checkout the landing runs in, and
    whether that checkout holds uncommitted work.
    """
    plan = {"mode": "refuse", "where": None, "argv": [], "refusal": None,
            "basis": ""}

    if contained == UNKNOWN:
        plan["refusal"] = _refusal(
            "whether %r is already contained in %r could not be established"
            % (branch, parent),
            "run `git merge-base --is-ancestor %s %s` and read the error; a merge "
            "is not attempted on an unanswered question" % (branch, parent))
        plan["basis"] = "merged_into answered %s" % (UNKNOWN,)
        return plan

    if contained == CONTAINED:
        plan["mode"] = "already-contained"
        plan["basis"] = ("%r is already contained in %r - nothing to merge, and no "
                         "git write is made" % (branch, parent))
        return plan

    held = holder_of(trees, parent)
    tree = held["tree"]
    if tree is not None:
        if tree.get("prunable"):
            plan["refusal"] = _refusal(
                "%r is checked out at %s, which git reports as prunable - the "
                "directory is gone but the record still holds the branch"
                % (parent, tree.get("path")),
                "clear the record first: `git worktree remove %s` (or `git worktree "
                "prune`), then run this again" % (tree.get("path"),))
            plan["basis"] = held["basis"]
            return plan
        if parent_dirty is None:
            plan["refusal"] = _refusal(
                "the worktree holding %r (%s) could not be described by git, so "
                "whether it is safe to merge into is unknown"
                % (parent, tree.get("path")),
                "run `git -C %s status` and fix what stops it answering"
                % (tree.get("path"),))
            plan["basis"] = held["basis"]
            return plan
        if parent_dirty:
            plan["refusal"] = _refusal(
                "the worktree holding %r (%s) has uncommitted changes: %s"
                % (parent, tree.get("path"),
                   ", ".join(dirty_lines or []) or "reported by git status"),
                "this is the plugin's rule and not git's - git would fast-forward "
                "over unrelated changes and leave them. Commit or stash them so the "
                "sign-off lands in a tree somebody can read")
            plan["basis"] = held["basis"]
            return plan
        plan["mode"] = "in-parent-worktree"
        plan["where"] = tree.get("path")
        plan["argv"] = ["-C", tree.get("path"), "merge", "--ff-only", branch]
        plan["basis"] = held["basis"]
        return plan

    if parent_exists is not True:
        plan["refusal"] = _refusal(
            "%r does not resolve to a branch in this repository" % (parent,)
            if parent_exists is False
            else "whether %r exists could not be established" % (parent,),
            "fix `phase.parentBranch` or `meta.developmentBranch`; the no-checkout "
            "merge would CREATE %r and report success" % (parent,))
        plan["basis"] = "ref_exists answered %r" % (parent_exists,)
        return plan

    plan["mode"] = "no-checkout"
    plan["where"] = None
    plan["argv"] = ["fetch", ".", "%s:refs/heads/%s" % (branch, parent)]
    plan["basis"] = ("%r is checked out nowhere, so it is fast-forwarded without a "
                     "checkout" % (parent,))
    return plan


# --- planning the cleanup (pure) -------------------------------------------------

def cleanup_plan(trees, branch, parent, contained, tree_dirty, dirty_lines=None,
                 cwd_tree=None, want_worktree=True, want_branch=True,
                 resolve=None, owned=None, settled=None, tree=None,
                 branch_sha=None):
    """{"steps", "blocked", "followUp", "basis"} -- the ordered cleanup, or why each
    half cannot. `followUp` is `main_tree_release`'s answer when the branch is held
    by the main worktree, else None.

    `steps` IS ORDERED AND THE ORDER IS THE CONTRACT. Worktree removal comes strictly
    before branch deletion, because `git branch -d` refuses with `error: cannot delete
    branch '<b>' used by worktree at '<path>'` for a branch checked out in ANY
    worktree, the current one included. The reverse order is not slower, it is an
    error.

    BRANCH DELETION IS GATED ON `contained`, NEVER ON `git branch -d`. Measured: a
    branch whose declared parent is `develop`, merged only into `main`, is deleted by
    `git branch -d` with exit 0 -- because that safety net grades reachability from
    HEAD, which is a different question from the one the manifest asks. The inverse
    bites too: a branch contained in its parent but not in HEAD is refused for the
    wrong reason. Only `merge-base --is-ancestor <branch> <parent>` asks the
    manifest's question, so only its answer opens this gate.

    Four refusals are worded apart because they are four different repairs, and one of
    them git does not make at all.

    `tree` IS THE RECORD THAT WAS MEASURED, and passing it is how a caller keeps this
    plan about the same directory its answers were about. `git worktree add
    --force <path> <branch>` legally puts two records on one branch; `sweep_plan`
    measures provenance and dirtiness per RECORD, and re-resolving here by branch took
    the FIRST holder instead -- so a plan could keep `/a` as "somebody else's" and
    remove `/a` in the next line, with both safety answers having been about `/b`.
    Omitting it falls back to the lookup, which is right for a caller that only has a
    branch name and only one worktree can hold it.
    """
    steps, blocked = [], []
    held = holder_of(trees, branch)
    tree = held["tree"] if tree is None else tree
    # Every record still on this branch, which is what `git branch -d` actually
    # objects to. Removing one of two holders does not free the branch.
    holders = [r for r in (trees or []) if r.get("branch") == branch]
    removed_here = False
    # The commands that finish what this plan cannot do itself, or None. Only the
    # main-worktree case has any: every other refusal is repaired by changing the
    # repository, and a follow-up printed there would be advice to route around it.
    follow_up = None

    # FAIL CLOSED. `owned` and `settled` default to None, which means the caller did
    # not establish them, and an unestablished precondition refuses. The alternative
    # -- defaulting to permission -- would make every existing call site reap by
    # omission, which is exactly the accident this pair exists to prevent.
    if want_worktree:
        if tree is not None and tree.get("isMain"):
            # ASKED BEFORE PROVENANCE, because the main tree is never removed and
            # carries no marker: asked second, the ownership refusal answered for
            # it and its remedy told the operator to `git worktree remove` the
            # main tree. What frees the branch is the operator's own switch, which
            # the branch half below names.
            blocked.append(_refusal(
                "%r is checked out in the MAIN worktree (%s), which is not a linked "
                "worktree and is never removed" % (branch, tree.get("path")),
                "nothing to remove - the main worktree stays where it is"))
        elif not (owned or {}).get("ok"):
            # THE FIRST QUESTION, ahead of containment, because it is about whose
            # directory this is rather than about whether the work is safe. A
            # worktree somebody opened by hand is indistinguishable from ours by
            # branch name and merge state, and deleting it destroys their working
            # copy however cleanly the branch had landed.
            blocked.append(_refusal(
                (owned or {}).get("why")
                or "nothing establishes that this plugin created this worktree",
                "the plugin only removes worktrees it started, which it records "
                "when `/audit:worktree add` creates one. Remove this one by hand "
                "if you meant to: `git worktree remove <path>`"))
        elif not (settled or {}).get("ok"):
            # THE SECOND. Contained says the commits are safe; settled says the
            # plugin is FINISHED - sign-off passed, no task still open, the merge
            # recorded. A phase can be merged early and still be running.
            blocked.append(_refusal(
                (settled or {}).get("why")
                or "nothing establishes that this phase is finished",
                "a worktree is cleanup only once its phase has signed off; until "
                "then it is where the work is"))
        elif contained != CONTAINED:
            # CONTAINMENT GATES THE WORKTREE TOO, and not only the branch. Deleting
            # the directory of a branch that never reached its parent loses no
            # COMMIT -- the branch survives -- but it loses the working tree, and
            # "clean up after the merge" is the whole premise: there was no merge.
            # Asked first among the removal blockers because it is the premise
            # rather than a hazard; the dirty and locked rows below are reasons a
            # justified removal still cannot happen.
            blocked.append(_refusal(
                "%r is not established to be contained in %r (%s), so its worktree "
                "is not cleanup - it is work in progress"
                % (branch, parent, contained),
                "merge it into %r first, or remove the worktree by hand if you "
                "meant to abandon the phase" % (parent,)))
        elif tree is None:
            blocked.append(_refusal(
                "no worktree holds %r, so there is none to remove" % (branch,),
                "nothing to do - this is a report, not a failure"))
        elif cwd_tree is None:
            # FAIL CLOSED, like `owned` and `settled` one gate up. This used
            # to skip on None, so "the caller never asked where it is standing" and
            # "the caller asked and is outside every worktree" were the same value -
            # and the panel passed the first one literally, which made the panel
            # able to delete the worktree it was being served from.
            blocked.append(_refusal(
                "nothing establishes where this process is standing, and git "
                "removes the directory its caller is sitting in - measured: "
                "silently, exit 0, empty stdout and stderr",
                "pass the answer: `standing_in(trees, os.getcwd())`, or the "
                "CWD_OUTSIDE sentinel when it is outside every worktree"))
        elif cwd_tree is not CWD_OUTSIDE and cwd_tree != CWD_OUTSIDE \
                and within_tree(tree.get("path"),
                                cwd_tree.get("path")
                                if isinstance(cwd_tree, dict) else cwd_tree,
                                resolve=resolve):
            blocked.append(_refusal(
                "this process is standing inside %s, the worktree it was asked to "
                "remove" % (tree.get("path"),),
                "git does NOT ask this - measured, it removes the directory the "
                "caller is sitting in, silently, exit 0. Run this from the main "
                "worktree instead"))
        elif tree.get("locked"):
            blocked.append(_refusal(
                "%s is locked%s" % (tree.get("path"),
                                    ": %s" % (tree.get("lockReason"),)
                                    if tree.get("lockReason") else ""),
                "`git worktree unlock %s` if the lock has outlived its reason"
                % (tree.get("path"),)))
        elif tree_dirty is None:
            blocked.append(_refusal(
                "%s could not be described by git, so whether it holds unsaved work "
                "is unknown" % (tree.get("path"),),
                "run `git -C %s status` and fix what stops it answering; a worktree "
                "is never removed on an unanswered question" % (tree.get("path"),)))
        elif tree_dirty:
            blocked.append(_refusal(
                "%s holds uncommitted work: %s"
                % (tree.get("path"), ", ".join(dirty_lines or [])
                   or "reported by git status"),
                "commit it, or remove the worktree by hand with --force once you "
                "have read it. Note that removal also destroys IGNORED files - a "
                ".env or a node_modules under this path goes with it, and git "
                "status never mentioned them"))
        else:
            steps.append({"action": "worktree-remove",
                          "argv": ["worktree", "remove", tree.get("path")],
                          "why": "%r is contained in %r and %s is clean"
                                 % (branch, parent, tree.get("path"))})
            removed_here = True

    if want_branch:
        if not (settled or {}).get("ok"):
            # A BRANCH IS NOT DELETED BEFORE ITS PHASE IS FINISHED EITHER, and the
            # asymmetry with the worktree above is deliberate: this half does NOT
            # ask about provenance. The plan naming the branch IS the provenance -
            # `phase.branch` is written by the orchestrator at phase entry - and a
            # merged branch is recoverable from the reflog, which a deleted working
            # copy is not.
            blocked.append(_refusal(
                (settled or {}).get("why")
                or "nothing establishes that this phase is finished",
                "a branch is deleted once its phase has signed off and the merge "
                "is recorded, not merely once the commits are reachable"))
        elif contained != CONTAINED:
            blocked.append(_refusal(
                "%r is not established to be contained in %r (%s)"
                % (branch, parent, contained),
                "`git branch -d` would not stop this - measured, it grades against "
                "HEAD and deletes a branch that never reached its declared parent. "
                "Merge it into %r first" % (parent,)))
        elif [r for r in holders
              if not (removed_here and same_tree(r.get("path"),
                                                 tree.get("path")
                                                 if tree else None,
                                                 resolve=resolve))]:
            # EVERY holder, not the one this plan happened to look at. Two records
            # can share a branch, and removing one of them leaves git refusing the
            # deletion for the other - which is the right refusal, said here rather
            # than discovered as a raw `error:` at the shell.
            _rest = [r for r in holders
                     if not (removed_here and same_tree(r.get("path"),
                                                        tree.get("path")
                                                        if tree else None,
                                                        resolve=resolve))]
            if len(_rest) == 1 and _rest[0].get("isMain"):
                follow_up = main_tree_release(trees, branch, parent, _rest[0])
                blocked.append(_refusal(
                    "%r is checked out in the main worktree (%s), which was not "
                    "switched" % (branch, _rest[0].get("path")),
                    "from %s, run %s%s"
                    % (follow_up["from"],
                       ", then ".join("`%s`" % c for c in follow_up["commands"]),
                       " - which %s" % (follow_up["note"],)
                       if follow_up["note"] else "")))
            else:
                blocked.append(_refusal(
                    "%r is still checked out at %s"
                    % (branch, ", ".join(str(r.get("path")) for r in _rest)),
                    "the worktree must go first; git refuses with `cannot delete "
                    "branch %r used by worktree at %r`"
                    % (branch, _rest[0].get("path"))))
        else:
            # NOT `git branch -d` WHEN WE CAN DO BETTER, and this is measured rather
            # than preferred. After a `no-checkout` merge the parent is by
            # construction checked out nowhere, so HEAD is not the parent - and
            # `branch -d` grades from HEAD. Driven on a real repository: a branch
            # proven contained in `develop` by `merge-base --is-ancestor` is refused
            # with `error: the branch 'feature/p1' is not fully merged`, exit 1,
            # AFTER its worktree has already been removed. That leaves the orphan
            # branch this module's opening docstring exists to eliminate, and it
            # accuses a branch that landed.
            #
            # `update-ref -d <ref> <oldvalue>` is not `-D`. It deletes only if the
            # ref still points where we looked, so it refuses exactly what a force
            # delete would not: a branch that moved under us. The schema's rule is
            # about never discarding unmerged work, and containment is already
            # established by the question the manifest asks. Without a sha there is
            # nothing to guard on, so the old command stays as the fallback.
            if branch_sha:
                steps.append({"action": "branch-delete",
                              "argv": ["update-ref", "-d",
                                       "refs/heads/%s" % (branch,), branch_sha],
                              "why": "%r is contained in %r, nothing holds it any "
                                     "more, and it still points at %s"
                                     % (branch, parent, branch_sha[:12])})
            else:
                steps.append({"action": "branch-delete",
                              "argv": ["branch", "-d", branch],
                              "why": "%r is contained in %r, and nothing holds it "
                                     "any more (no sha to guard on, so git's own "
                                     "HEAD-graded check is the fallback)"
                                     % (branch, parent)})

    return {"steps": steps, "blocked": blocked, "followUp": follow_up,
            "basis": "%s; contained=%s" % (held["basis"], contained)}


def main_tree_release(trees, branch, parent, main_tree):
    """{"from", "commands", "note"} -- what the operator runs to free `branch` from
    the main worktree when the landing did not switch it. `note` says what the
    commands leave behind when that is not the parent checked out, else None.

    `git switch <parent>` puts HEAD where `git branch -d` then grades the right
    question, because `-d` grades against HEAD. When another worktree holds the
    parent, git refuses that switch (`already used by worktree`), so the main tree
    detaches at the parent instead - the same commit, and the same grading.
    """
    elsewhere = [r for r in (trees or []) if r.get("branch") == parent
                 and not same_tree(r.get("path"), main_tree.get("path"))]
    switch = ("git switch --detach %s" % (parent,) if elsewhere
              else "git switch %s" % (parent,))
    note = ("leaves %s on a detached HEAD at %s" % (main_tree.get("path"), parent)
            if elsewhere else None)
    return {"from": main_tree.get("path"),
            "commands": [switch, "git branch -d %s" % (branch,)], "note": note}


def landing_switch(trees, branch, parent, mode, run_tree, tree_dirty):
    """{"argv", "path", "why"} -- the one `git switch` a landing makes, or why it makes
    none (`argv` is then None and `why` says which condition failed).

    THE RULE, in one sentence: a landing that fast-forwarded the parent without
    checking it out leaves the checkout it ran in on the merged branch, so that
    checkout is switched to the parent -- when it is the MAIN worktree, it is the one
    holding `branch`, nothing holds `parent`, and it holds no uncommitted work. Each
    condition is a reason the switch would be wrong rather than merely unwanted:
    a linked worktree is the phase's own and is removed or kept as such; a parent
    held elsewhere makes git refuse; and a switch over uncommitted work carries it
    onto the parent under a commit that never saw it.

    `tree_dirty` is `dirtiness()`'s answer, and None -- git would not say -- is not a
    clean tree. `run_tree` is the checkout the landing was asked in.
    """
    none = {"argv": None, "path": None, "why": ""}
    if mode != "no-checkout":
        return dict(none, why="the merge was not a ref-only fast-forward")
    held = holder_of(trees, branch)["tree"]
    if held is None or held.get("prunable"):
        return dict(none, why="no worktree holds %r" % (branch,))
    if not held.get("isMain"):
        return dict(none, path=held.get("path"),
                    why="%s is a linked worktree, which is the phase's own"
                        % (held.get("path"),))
    if not same_tree(held.get("path"), run_tree):
        return dict(none, path=held.get("path"),
                    why="the landing was not run in %s" % (held.get("path"),))
    if holder_of(trees, parent)["tree"] is not None:
        return dict(none, path=held.get("path"),
                    why="%r is checked out in another worktree" % (parent,))
    if tree_dirty is not False:
        return dict(none, path=held.get("path"),
                    why="%s holds uncommitted work" % (held.get("path"),)
                    if tree_dirty else
                    "git would not say whether %s holds uncommitted work"
                    % (held.get("path"),))
    return {"argv": ["switch", parent], "path": held.get("path"),
            "why": "%s is clean and %r is checked out nowhere" % (held.get("path"),
                                                                parent)}


def trees_after_switch(trees, path, parent):
    """`trees` as they read once the worktree at `path` stands on `parent`: the
    preview's picture of the repository after the switch, so a dry run and the run
    plan the same cleanup."""
    return [dict(t, branch=parent) if same_tree(t.get("path"), path) else dict(t)
            for t in (trees or [])]


# --- planning a sweep (pure) -----------------------------------------------------

def observe_for_sweep(git_root, trees, wanted_branches, parent_of,
                      phase_by_branch=None, terminal=(), run=None,
                      resolve=None, status_of=None):
    """{"contained", "dirty", "owned", "settled"} -- the four questions a sweep needs.

    FOUR AND NOT TWO, and the two that were added are the ones that decide whether a
    deletion is ALLOWED rather than whether it is safe. `contained` and `dirty` say
    the work would survive; `owned` says whose directory it is, and `settled` says
    whether the plugin has finished with it. A sweep that asked only the first pair
    would reap a colleague's worktree whose branch happened to be merged.

    ONE PLACE, because there are two callers: `manage-worktrees.py sweep` and the
    panel's sweep endpoint. A panel that asked git its own way would be a second
    opinion about which worktrees may go, and the panel is the surface where the
    button is -- so the disagreement would be discovered by whoever pressed it.

    The panel cannot reach `manage-worktrees.py` to borrow the loop: that is an
    entry point and the panel sits below it, which is the edge
    `_deps.layer_violations()` refuses. The shared answer therefore lives HERE, at
    the floor, where both can reach down to it.
    """
    contained, dirty, owned, settled, shas = {}, {}, {}, {}, {}
    tasks = {}
    # A detached tree carrying a TASK marker is a task tree, not a stranger. Only
    # detached ones are asked, so the extra git calls stay off every other record.
    for rec in phase_trees(trees, wanted_branches, resolve=resolve)["strangers"]:
        if not rec.get("detached") or not rec.get("path"):
            continue
        prov = read_provenance(rec.get("path"), run=run)
        task_id = (prov["record"] or {}).get("taskId")
        if prov["ours"] is True and task_id:
            tasks[rec.get("path")] = {"ok": True, "taskId": str(task_id),
                                      "phaseId": (prov["record"] or {}).get("phaseId")}
            dirty[rec.get("path")] = dirtiness(rec.get("path"), run=run)
    for rec in phase_trees(trees, wanted_branches, resolve=resolve)["named"]:
        branch = rec.get("branch")
        parent = (parent_of or {}).get(branch) or ""
        # Where the branch points RIGHT NOW, so the deletion can be guarded on it
        # rather than re-asked of git's HEAD-graded `branch -d`.
        shas[branch] = ref_exists(git_root, branch, run=run).get("sha") or ""
        contained[branch] = merged_into(git_root, branch, parent,
                                        run=run)["answer"]
        dirty[rec.get("path")] = dirtiness(rec.get("path"), run=run)
        # The branch is what binds the marker to the work now in the tree.
        # This is the observation the sweep's permission gate reads, so it asks the
        # narrow question; the report in `_panel_composition` asks the wide one.
        prov = read_provenance(rec.get("path"), run=run, expect_branch=branch)
        owned[rec.get("path")] = {"ok": prov["ours"] is True,
                                  "why": prov["basis"], "record": prov["record"]}
        phase = (phase_by_branch or {}).get(branch)
        if phase is None:
            # NO PHASE, NO SETTLEMENT. A branch the plan does not describe cannot be
            # shown to be finished, and "we could not tell" is refused rather than
            # waved through - which is the whole difference between this and the
            # `--include-strangers` flag it replaces.
            settled[branch] = {"ok": False,
                               "why": "no phase in this plan carries branch %r, so "
                                      "nothing says the work on it is finished"
                                      % (branch,)}
        else:
            verdict = phase_settled(phase, terminal or (), status_of=status_of)
            settled[branch] = {"ok": verdict["settled"], "why": verdict["why"]}
    return {"contained": contained, "dirty": dirty, "owned": owned,
            "settled": settled, "shas": shas, "tasks": tasks}


def sweep_plan(trees, wanted_branches, parent_of, contained_by_branch,
               dirty_by_path, cwd_tree=None, verbs=None, resolve=None,
               owned_by_path=None, settled_by_branch=None, sha_by_branch=None,
               task_by_path=None):
    """{"examined", "actions", "kept", "strangers", "empty", "basis"}.

    `examined` IS A COUNT AND IT IS ALWAYS REPORTED, and `empty` is a separate field
    rather than an empty `actions` list. "There was no linked worktree to look at" and
    "every worktree was examined and none needed anything" are two states of the
    world that a falsy list renders identically, and only one of them describes a
    repository somebody should feel good about. `commit-task-work` words the same
    pair apart; this is that rule on a filesystem.

    `kept` CARRIES A REASON PER WORKTREE LEFT ALONE -- dirty, locked, not contained,
    could-not-ask -- so a sweep that did nothing says why for each, rather than
    printing a number and letting the reader infer health.

    `verbs` is a set the CALLER builds. A verb it does not name is not performed:
    "sweep everything" is not something this function infers from having found
    something to do.
    """
    verbs = set(verbs or ())
    split = phase_trees(trees, wanted_branches, resolve=resolve)
    actions, kept = [], []
    # TASK TREES ARE KEPT, ALWAYS. They are the plugin's own and they are short-lived:
    # the step driver takes one down itself once nothing in it would be lost, so a
    # sweep that reaped a clean one would race a wave that has not integrated it yet.
    # The marker's key may be a task id or the key a redo sets an old tree aside
    # under, which `task-remove` refuses, so the reason names the driver's removal
    # and no verb. What the sweep owes is the name of the key and of any dirty path.
    tasked = [r for r in split["strangers"] if r.get("path") in (task_by_path or {})]
    split = dict(split, strangers=[r for r in split["strangers"] if r not in tasked])
    for rec in tasked:
        mark = task_by_path[rec.get("path")]
        dirt = (dirty_by_path or {}).get(rec.get("path")) or {}
        why = "task tree for %s (phase %s): the step driver takes it down itself " \
              "once nothing in it would be lost - a task's tree once the task " \
              "is closed, a tree a redo set aside once the recut holds its work " \
              "or the task is closed - and keeps it on any doubt, saying why, so " \
              "the sweep never does" % (mark.get("taskId"), mark.get("phaseId"))
        reasons = [{"why": why}]
        if dirt.get("dirty"):
            reasons.append({"why": "task %s has uncommitted work: %s"
                                   % (mark.get("taskId"),
                                      ", ".join(dirt.get("lines") or []))})
        elif dirt.get("dirty") is None:
            reasons.append({"why": "task %s could not be described by git, and an "
                                   "unanswered question is not a clean tree"
                                   % (mark.get("taskId"),)})
        kept.append({"path": rec.get("path"), "branch": None,
                     "taskId": mark.get("taskId"), "ours": True, "settled": None,
                     "phaseId": mark.get("phaseId"), "parent": "",
                     "contained": UNKNOWN, "dirty": dirt.get("dirty"),
                     "dirtyLines": dirt.get("lines") or [], "reasons": reasons})

    for rec in split["named"]:
        branch = rec.get("branch")
        parent = (parent_of or {}).get(branch) or ""
        contained = (contained_by_branch or {}).get(branch, UNKNOWN)
        dirt = (dirty_by_path or {}).get(rec.get("path")) or {}
        owned = (owned_by_path or {}).get(rec.get("path"))
        settled = (settled_by_branch or {}).get(branch)
        plan = cleanup_plan(
            trees, branch, parent, contained,
            dirt.get("dirty"), dirt.get("lines"),
            cwd_tree=cwd_tree,
            want_worktree="removeWorktrees" in verbs,
            want_branch="deleteBranches" in verbs,
            # THE RECORD, not the branch. `owned` and `dirt` above were both
            # read at `rec`'s path; handing the branch over instead let the plan act
            # on a different record carrying the same branch, judged by this one's
            # answers.
            resolve=resolve, owned=owned, settled=settled, tree=rec,
            branch_sha=(sha_by_branch or {}).get(branch))
        row = {"path": rec.get("path"), "branch": branch,
               "ours": (owned or {}).get("ok"),
               "settled": (settled or {}).get("ok"),
               "phaseId": rec.get("phaseId"), "parent": parent,
               "contained": contained, "dirty": dirt.get("dirty"),
               "dirtyLines": dirt.get("lines") or []}
        if plan["steps"]:
            actions.append(dict(row, steps=plan["steps"], blocked=plan["blocked"]))
        else:
            kept.append(dict(row, reasons=plan["blocked"]))

    if "prune" in verbs and any(r.get("prunable") for r in trees or []):
        actions.append({"path": None, "branch": None, "phaseId": None,
                        "parent": None, "contained": None, "dirty": None,
                        "dirtyLines": [],
                        "steps": [{"action": "worktree-prune",
                                   "argv": ["worktree", "prune"],
                                   "why": "git reports at least one prunable record; "
                                          "note that prune clears the RECORD and "
                                          "leaves the branch"}],
                        "blocked": []})

    examined = len(split["named"]) + len(split["strangers"]) + len(tasked)
    return {"examined": examined,
            "actions": actions,
            "kept": kept,
            "strangers": split["strangers"],
            "empty": examined == 0,
            "basis": split["basis"]}


# --- a task tree brought to the phase head (the one write here) -----------------
# A task tree holds an agent's only copy of its work: uncommitted changes over a
# detached HEAD at the commit the tree was cut from. Once the phase head moves past
# that commit, a gate run in the tree measures a base the phase no longer has, and a
# red the phase has since fixed is charged to the task. The move is a plain
# `git checkout --detach <head>` - never `-f`, never a rebase, never a commit: git
# carries the working-tree changes and refuses as a whole when one would be
# overwritten. It is asked only after the plan below finds none of the task's
# changed paths among those that moved and no ignored file where the head starts
# tracking one (git overwrites those without a word).
#
# GIT'S EXIT IS NOT THE VERDICT. It exits 0 over a file it could not unlink, and a
# .gitignore the head adds turns the task's untracked file into one no `add -A`
# takes - both measured. So the move counts only when the tree then answers as the
# work and nothing else: HEAD is the head, `status` lists exactly the work paths,
# `diff <head>` names nothing outside them, and each work path reads back byte for
# byte. Anything else is undone back to the base from a copy taken before the move
# - the bytes and the git index both - and the undo is checked the same way. The
# copy sits in the tree's own admin directory with the move it was taken for, so
# a process killed mid-move leaves it beside the tree, and the next move of that
# task reads it first: a move that completed is finished, one cut short undone -
# but only over bytes the copy or the move accounts for. A path holding anything
# else is newer work, and nothing is forced over it.
#
# WHETHER A COPY IS LEFT IS READ OFF THE DISK, never remembered: every answer's
# `kept` is the copy (or its tombstone) found beside the tree when the answer is
# made, so no step that fails to take one down can report a settled tree.
ADVANCE_BACKUP = "audit-advance"
COPY_INDEX, COPY_GIT_INDEX = "index.json", "git-index"
DROPPED = ".dropped"
# `_write_aside` names its temp file with this prefix and holds it for one write
# and one sync; a hard kill between the two leaves it in the admin directory. One
# older than the age below was left by a process that is gone, and the next
# reading of the directory (`tree_unsettled`) clears it; a younger one may be a
# write in flight, and is left.
STRAY_PREFIX = ".audit-"
STRAY_AGE_SECONDS = 600


def advance_plan(base, to, changed, moved, is_record=None, occupied=()):
    """{"ok", "already", "work", "records", "overlap", "moved", "refusal"} -
    whether a tree at `base` whose working tree changed `changed` may move to
    `to`, over which `moved` changed. Pure.

    `is_record(rel)` says which changed paths are the caller's records rather
    than the task's work (a drive refreshes those into the tree; they move with
    the head). The overlap is work that moved, plus `occupied`: paths the tree
    holds outside what git lists as changed (ignored ones) where the head
    starts tracking a file. A non-empty overlap is the refusal, naming every
    path in it. `ok` is True only when the move may run: no overlap, and
    somewhere to move to.

    The refusal's `kind` is `REFUSED_WORK_MOVED` only when the task's own work
    moved and nothing else stands in the way: that one refusal a recut at the
    head answers, since the work is all the tree holds that the head lacks. An
    ignored file in the head's way is not work a recut carries, so a refusal
    naming one has no kind, and neither has any other refusal the mover makes."""
    record = is_record if is_record is not None else (lambda _rel: False)
    work = sorted(set(p for p in changed if not record(p)))
    overlap = sorted(set(work) & set(moved))
    held = sorted(set(occupied) - set(overlap))
    refusal = None
    if overlap or held:
        refusal = _refusal_of(REFUSED_WORK_MOVED if not held else None, "; ".join(
            ["the task's work changes %s, which the phase also changed between "
             "%s and %s" % (", ".join(overlap), base[:12], to[:12])] * bool(overlap)
            + ["the tree holds %s outside its listed changes (ignored), where %s "
               "starts tracking a file git would overwrite it with"
               % (", ".join(held), to[:12])] * bool(held)),
            "the tree stays at its base with its work untouched; %s" % (
                "the overlap is the integration's to settle, or a recut at the "
                "phase head" if not held else
                "a human moves the ignored file out of the head's way"))
    return {"ok": not (overlap or held) and base != to, "already": base == to,
            "work": work, "records": sorted(set(changed) - set(work)),
            "overlap": overlap + held, "moved": sorted(set(moved)),
            "refusal": refusal}


def _nul_paths(out, status=False):
    """The paths in git's NUL-separated output; `status` strips the two-letter
    code and the space a `status --porcelain -z` line starts with."""
    items = [i for i in (out or "").split("\0") if i]
    return [i[3:] for i in items] if status else items


def _snap(tree, rel):
    """What `rel` holds in `tree`: ("file", bytes, mode), ("link", target),
    ("absent",) - or ("dir",) for a directory, which no copy here can stand
    in for."""
    path = os.path.join(tree, *rel.split("/"))
    if os.path.islink(path):
        return ("link", os.readlink(path))
    if os.path.isdir(path):
        return ("dir",)
    if not os.path.exists(path):
        return ("absent",)
    with open(path, "rb") as fh:
        return ("file", fh.read(), os.stat(path).st_mode & 0o7777)


def _put(tree, rel, held):
    """Write `held` (a `_snap`) back to `rel` in `tree`."""
    path = os.path.join(tree, *rel.split("/"))
    if os.path.islink(path) or os.path.isfile(path):
        os.remove(path)
    if held[0] == "absent":
        return
    parent = os.path.dirname(path)
    if parent and not os.path.isdir(parent):
        os.makedirs(parent)
    if held[0] == "link":
        os.symlink(held[1], path)
        return
    with open(path, "wb") as fh:
        fh.write(held[1])
    os.chmod(path, held[2])


def _nul_pairs(out):
    """`[(status letter, path)]` from `diff --name-status -z --no-renames`."""
    items = (out or "").split("\0")
    return [(items[i], items[i + 1]) for i in range(0, len(items) - 1, 2)
            if items[i]]


def _tree_paths(fn, tree, ask, rev=None):
    """`(paths, why)` - git's answer to one question about `tree`, every path
    spelled from the tree's top: `changed` is what `status` lists (untracked
    included, ignored not), `moved` is `[(letter, path)]` between the commits
    `rev[0]` and `rev[1]`, `against` is the paths whose working copy differs
    from the commit `rev`. `paths` is None beside the reason git could not
    answer. Every listing the mover reads is asked here."""
    if ask == "changed":
        argv = ["status", "--porcelain", "-z", "--untracked-files=all",
                "--no-renames"]
    elif ask == "moved":
        argv = ["diff", "--name-status", "-z", "--no-renames", rev[0], rev[1]]
    else:
        argv = ["diff", "--name-only", "-z", "--no-renames", rev]
    code, out, err = fn(tree, argv)
    if code != 0:
        return None, "git %s could not answer in %s: %s" % (
            " ".join(argv[:2]), tree, (err or "no answer").strip())
    if ask == "changed":
        return _nul_paths(out, status=True), ""
    if ask == "moved":
        return _nul_pairs(out), ""
    return _nul_paths(out), ""


def _occupied(tree, added, moved, changed):
    """The paths a checkout of the head would overwrite though git lists them
    nowhere: a file outside `changed` (an ignored one) at a path the head adds,
    or standing where the head needs a directory. A path is read under the
    name the filesystem holds it by: on one that folds case, `readme` answers
    for a tracked `README`, and a README the head renames is no ignored file."""
    found, moved, changed = set(), set(moved), set(changed)
    for rel in added:
        parts = rel.split("/")
        spots = [rel] + ["/".join(parts[:n]) for n in range(1, len(parts))]
        for spot in spots:
            path = os.path.join(tree, *spot.split("/"))
            if not os.path.lexists(path):
                continue
            real = _on_disk(tree, spot)
            if real in changed or (spot != rel and os.path.isdir(path)) \
                    or (real != rel and real in moved):
                continue
            if os.path.isdir(path) and any(c.startswith(real + "/") for c in changed):
                # A directory holding listed changes where the head puts a file:
                # git refuses that checkout itself, and names the directory.
                continue
            found.add(real)
    return sorted(found)


def _on_disk(tree, rel):
    """`rel` spelled with the last part's name as its directory lists it - the
    same string where names are case-sensitive or already match."""
    parent, name = os.path.split(os.path.join(tree, *rel.split("/")))
    try:
        names = os.listdir(parent)
    except OSError:
        return rel
    if name in names:
        return rel
    folded = [n for n in names if n.lower() == name.lower()]
    if len(folded) != 1:
        return rel
    return "/".join(rel.split("/")[:-1] + [folded[0]])


def _write_aside(path, data):
    """Write the bytes `data` beside `path` under a temp name of mkstemp's own,
    synced to the disk, and rename it over `path`, so a reader sees the old
    bytes or the new ones and never a half-written file. The temp file is
    removed on any failure. Raises OSError."""
    fd, aside = tempfile.mkstemp(prefix=STRAY_PREFIX, dir=os.path.dirname(path))
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(aside, path)
    except BaseException:
        if os.path.exists(aside):
            os.remove(aside)
        raise


def keep_bytes(path, data):
    """Write the bytes `data` to `path` whole or not at all (`_write_aside`),
    then sync the directory's names, so a caller keeping the only copy of
    something - a redo's patch - finds it after a crash or not at all, never
    half. Raises OSError."""
    _write_aside(path, data)
    _fsync_dir(os.path.dirname(path) or ".")


def _write_synced(path, data):
    """Write the bytes `data` to the new file `path` and sync them to the disk
    before returning. Raises OSError."""
    with open(path, "wb") as fh:
        fh.write(data)
        fh.flush()
        os.fsync(fh.fileno())


def _fsync_dir(path):
    """Sync the names in the directory `path` to the disk. Windows will not
    open a directory to sync it, so there this does nothing. Raises OSError
    elsewhere."""
    if os.name == "nt":
        return
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _index_path(fn, tree):
    """The tree's git index file, or "" when git will not name it."""
    code, out, _err = fn(tree, ["rev-parse", "--git-path", "index"])
    rel = (out or "").strip()
    if code != 0 or not rel:
        return ""
    return rel if os.path.isabs(rel) else os.path.join(tree, rel)


def _keep_copy(where, held, meta, index_bytes):
    """The copy taken before a move, written into `where`, which this call
    creates: `os.mkdir` raises FileExistsError when a copy is already there -
    an earlier move not yet read, or another mover's - and that one is never
    this mover's to remove. Every changed path's bytes, the git index as it
    was, and `meta` (the move it was taken for) in `index.json`, written last
    so a copy that has one is whole - through a power cut too: every file and
    the directory's names are synced before `index.json` is written, and
    `index.json` and the names again before this returns and anything moves.
    Raises OSError."""
    os.mkdir(where)
    paths = {}
    for n, rel in enumerate(sorted(held)):
        kind = held[rel]
        paths[rel] = {"kind": kind[0], "slot": n}
        if kind[0] == "file":
            paths[rel]["mode"] = kind[2]
            _write_synced(os.path.join(where, "%d.bin" % (n,)), kind[1])
        elif kind[0] == "link":
            paths[rel]["target"] = kind[1]
    if index_bytes is not None:
        _write_synced(os.path.join(where, COPY_GIT_INDEX), index_bytes)
    _fsync_dir(where)
    _write_aside(os.path.join(where, COPY_INDEX), json.dumps(
        dict(meta, paths=paths), indent=1, sort_keys=True).encode("utf-8"))
    _fsync_dir(where)


def _read_copy(where):
    """`(held, meta, index_bytes)` from a copy `_keep_copy` wrote. Raises
    OSError, ValueError or KeyError when it is not whole."""
    with open(os.path.join(where, COPY_INDEX), encoding="utf-8") as fh:
        meta = json.load(fh)
    held = {}
    for rel, row in (meta.get("paths") or {}).items():
        if row["kind"] == "file":
            with open(os.path.join(where, "%d.bin" % (row["slot"],)), "rb") as fh:
                held[rel] = ("file", fh.read(), row["mode"])
        elif row["kind"] == "link":
            held[rel] = ("link", row["target"])
        else:
            held[rel] = (row["kind"],)
    index_bytes = None
    if os.path.exists(os.path.join(where, COPY_GIT_INDEX)):
        with open(os.path.join(where, COPY_GIT_INDEX), "rb") as fh:
            index_bytes = fh.read()
    return held, meta, index_bytes


def _differing(tree, held, rels):
    """The paths among `rels` whose bytes in `tree` are not `held`'s."""
    return [rel for rel in rels if _snap(tree, rel) != held[rel]]


def _answers_as(fn, tree, head, held, want, is_record=None):
    """Every way `tree` fails to stand at commit `head` holding exactly the
    paths `want` as changed, each with `held`'s bytes - [] when it does. The
    one test both a move and an undo must pass. A path `is_record` names is
    the caller's, which a drive refreshes after a move: listed or not, it is
    no fault."""
    record = is_record if is_record is not None else (lambda _rel: False)
    wrong = []
    code, out, _err = fn(tree, ["rev-parse", "--verify", "--quiet", "HEAD"])
    if code != 0 or (out or "").strip() != head:
        wrong.append("HEAD is %s, not %s" % ((out or "unknown").strip()[:12],
                                             head[:12]))
    changed, why = _tree_paths(fn, tree, "changed")
    if changed is None:
        return wrong + [why]
    extra = sorted(p for p in set(changed) - set(want) if not record(p))
    lost = sorted(set(want) - set(changed))
    if extra:
        wrong.append("changed though not the task's: %s" % (", ".join(extra),))
    if lost:
        wrong.append("no longer listed as changed (ignored, or gone): %s"
                     % (", ".join(lost),))
    differs, why = _tree_paths(fn, tree, "against", head)
    stray = sorted(p for p in set(differs or ()) - set(want) if not record(p))
    if differs is None or stray:
        wrong.append(why or "differs from %s outside the work: %s"
                     % (head[:12], ", ".join(stray)))
    off = _differing(tree, held, sorted(set(want) & set(held)))
    if off:
        wrong.append("does not read back byte for byte: %s" % (", ".join(off),))
    return wrong


def _undo(fn, tree, base, held, index_path, index_bytes):
    """Put the tree back at `base` with every held path's bytes and the git
    index it had, whatever state a move left it in: [] when it then answers as
    it did before the move (`_answers_as`), else what is still wrong.

    The bytes and the index go back even when git's half fails: a forced
    checkout that stops on one file has already overwritten others, the task's
    among them. Git's exit does not decide the undo any more than it decided
    the move - the check after it does, and git's words are kept beside a
    check that fails."""
    code, _out, err = fn(tree, ["checkout", "-q", "-f", "--detach", base])
    said = [] if code == 0 else ["git could not check out %s again: %s" % (
        base[:12], (err or "no answer").strip())]
    # The index is git's to write while a lock stands beside it: a git killed
    # mid-command leaves one, and writing under it would race whatever reads it.
    held_back = []
    try:
        if index_bytes is not None and index_path:
            if os.path.lexists(index_path + ".lock"):
                held_back.append("%s.lock is left by a git that did not finish, so "
                                 "the index was not put back" % (index_path,))
            else:
                _write_aside(index_path, index_bytes)
        for rel in sorted(held):
            _put(tree, rel, held[rel])
    except OSError as exc:
        return said + held_back + ["the copy could not be written back: %s" % (exc,)]
    wrong = held_back + _answers_as(fn, tree, base, held, sorted(held))
    return said + wrong if wrong else []


def _advance_answer(base, to):
    """A move's answer before anything is known: not advanced, nothing named."""
    return {"advanced": False, "already": False, "from": base, "to": to,
            "moved": [], "work": [], "overlap": [], "refusal": None,
            "restored": None, "kept": None, "error": None}


def _drop_copy(copy):
    """Take a copy down: "" once it is gone, else why not. Renamed to its
    tombstone first - one atomic step - so a process killed while removing it
    leaves no half copy for the next move to read, only a tombstone the next
    move clears. A copy that will not rename stays whole where it is. No
    caller has to act on the answer for the tree to read as unsettled: every
    answer's `kept` is read off the disk (`_with_kept`)."""
    tomb = copy + DROPPED
    try:
        if os.path.lexists(tomb):
            shutil.rmtree(tomb)
        os.rename(copy, tomb)
        shutil.rmtree(tomb)
    except OSError as exc:
        return "the copy at %s could not be taken down (%s)" % (copy, exc)
    return ""


def _left_beside(copy):
    """The copy, or its tombstone, standing on disk at `copy` - None when
    neither does. Every answer's `kept`."""
    for path in (copy, copy + DROPPED) if copy else ():
        if os.path.lexists(path):
            return path
    return None


def _with_kept(answer, copy):
    """`answer` with `kept` read off the disk, never taken from what a step said
    it did - and, when something is left there, an `error` saying so if the
    answer had none."""
    left = _left_beside(copy)
    if left and not answer.get("error"):
        answer = dict(answer, error="a copy of the work is left at %s" % (left,))
    return dict(answer, kept=left)


def _copy_path(tree, run):
    """Where the copy of `tree`'s work is kept, or "" when git will not name
    the tree's admin directory (and no copy can have been kept)."""
    admin = admin_dir(tree, run=run)
    return os.path.join(admin, ADVANCE_BACKUP) if admin else ""


def advance_tree(tree, base, to, is_record=None, run=None, settle=None):
    """{"advanced", "already", "from", "to", "moved", "work", "overlap",
    "refusal", "restored", "kept", "error"} - move the task tree `tree` from
    `base` to `to`, its uncommitted work carried.

    `settle(answer)` is the caller's record of a move that counted, run before
    the copy is dropped and answering "" or why it could not be made: the copy
    is the move's journal, so it outlives the move until the move is recorded.
    A move whose record failed is `advanced` with an `error` and its copy
    `kept`, for the next move to finish recording.

    `kept` is read off the disk as the answer is made (`_with_kept`): the copy
    or its tombstone where one is left beside the tree, for any reason - a copy
    that would not come down included - and None only where none is.

    Every refusal is asked before anything is written: the tree's HEAD must BE
    `base` (a move is from where the tree stands, never from a base somebody
    remembered), git must describe both the tree and the span, no changed path
    the task owns may be among those that moved, and no ignored file may stand
    where the head starts tracking one. Then the copy is taken (the bytes of
    every changed path and the git index), the record paths are put back at
    the base (they are the caller's, refreshed again after the move), and git
    checks out `to`. Not `advanced` unless the tree then answers as the work
    and nothing else (`_answers_as`); otherwise the move is undone back to the
    base from the copy (`restored` True once the undo answers as the tree did
    before), or - when even that fails - the copy is left in place and named
    in `kept`."""
    copy = _copy_path(tree, run)
    return _with_kept(_advance(tree, base, to, is_record, run, settle, copy), copy)


def _advance(tree, base, to, is_record, run, settle, copy):
    """`advance_tree`'s move, `copy` where its copy is kept ("" when git would
    not say). Its answer's `kept` is not its own to set."""
    fn = _runner(run)
    answer = _advance_answer(base, to)
    code, out, err = fn(tree, ["rev-parse", "--verify", "--quiet", "HEAD"])
    if code != 0:
        return dict(answer, error="git could not name the HEAD of %s: %s"
                                  % (tree, (err or "").strip()))
    if (out or "").strip() != base:
        return dict(answer, refusal=_refusal(
            "%s stands at %s, not at the base %s it was to move from"
            % (tree, (out or "").strip()[:12], (base or "")[:12]),
            "nothing was moved; ask again with the commit the tree stands on"))
    if base == to:
        return dict(answer, already=True)
    pairs, why = _tree_paths(fn, tree, "moved", (base, to))
    if pairs is None:
        return dict(answer, error=why)
    moved = [p for _letter, p in pairs]
    changed, why = _tree_paths(fn, tree, "changed")
    if changed is None:
        return dict(answer, moved=sorted(moved), error=why)
    added = [p for letter, p in pairs if letter.startswith("A")]
    plan = advance_plan(base, to, changed, moved, is_record=is_record,
                        occupied=_occupied(tree, added, moved, changed))
    answer = dict(answer, moved=plan["moved"], work=plan["work"],
                  overlap=plan["overlap"])
    if plan["refusal"]:
        return dict(answer, refusal=plan["refusal"])
    held, unread = {}, []
    for rel in changed:
        try:
            held[rel] = _snap(tree, rel)
        except OSError as exc:
            unread.append("%s (%s)" % (rel, exc.strerror or exc))
    if unread:
        return dict(answer, refusal=_refusal(
            "the task's changed %s cannot be read, so no copy of it could be "
            "taken" % (", ".join(unread),), "nothing was moved"))
    dirs = sorted(rel for rel, kind in held.items() if kind[0] == "dir")
    if dirs:
        return dict(answer, refusal=_refusal(
            "%s is a directory where git lists one changed path (a nested "
            "repository, or a tracked file the task replaced with a directory), "
            "and no copy taken here can stand in for it" % (", ".join(dirs),),
            "nothing was moved"))
    index_path = _index_path(fn, tree)
    if not copy or not index_path:
        return dict(answer, error="git would not name the admin directory or the "
                                  "index of %s, so no copy of the work could be "
                                  "kept beside it; nothing was moved" % (tree,))
    try:
        index_bytes = None
        if os.path.exists(index_path):
            with open(index_path, "rb") as fh:
                index_bytes = fh.read()
        _keep_copy(copy, held, {"from": base, "to": to, "work": plan["work"],
                                "moved": plan["moved"]}, index_bytes)
    except FileExistsError:
        return dict(answer, error="a copy is already at %s - an earlier move not "
                    "yet read, or another mover's - and it is not this move's to "
                    "remove; nothing was moved" % (copy,))
    except OSError as exc:
        return dict(answer, error="; ".join(filter(None, [
            "the copy of the work could not be written (%s); nothing was moved"
            % (exc,), _drop_copy(copy)])))
    undo = (fn, tree, base, held, index_path, index_bytes)
    try:
        for rel in plan["records"]:
            # One path at a time: a record the base does not hold is refused by
            # git, taken out of the index and removed; the copy holds its bytes.
            if fn(tree, ["checkout", "-q", base, "--", rel])[0] != 0:
                fn(tree, ["rm", "-q", "--cached", "--ignore-unmatch", "--", rel])
                _put(tree, rel, ("absent",))
    except OSError as exc:
        return _settle(answer, _undo(*undo), copy, "the record paths could not "
                       "be put back at the base (%s)" % (exc,))
    code, out, err = fn(tree, ["checkout", "-q", "--detach", to])
    if code != 0:
        return _settle(answer, _undo(*undo), copy, "git %s the checkout of %s: %s"
                       % ("gave no answer to" if code is None else "refused",
                          to[:12], ((err or "") + (out or "")).strip()))
    wrong = _answers_as(fn, tree, to, held, plan["work"])
    if wrong:
        return _settle(answer, _undo(*undo), copy, "git checked out %s and the "
                       "tree did not answer as the work: %s"
                       % (to[:12], "; ".join(wrong)))
    why = settle(dict(answer, advanced=True)) if settle is not None else ""
    if why:
        return dict(answer, advanced=True, error="%s; the copy stays at %s for the "
                    "next move to finish the record" % (why, copy))
    why = _drop_copy(copy)
    return dict(answer, advanced=True, error=(
        "%s; the move counted, and the tree is not settled until the copy is "
        "gone" % (why,)) if why else None)


def advance_task_tree(tree, task_id, to, is_record=None, at=None, run=None):
    """`advance_tree`'s answer plus `marker` - the tree marked for `task_id`
    moved from the base its marker records to `to`, and the marker made to
    record it.

    The marker is what `integrate-task.py` reads the base from, so once the
    tree stands on `to` its `base` must say `to`, or the task's work is diffed
    against a commit the tree no longer stands on. `baseMoves` keeps every
    move - old base, new base, the files that moved under the work (the
    caller's records left out), and `at`, the caller's stamp of the moment.

    THE COPY IS THE MOVE'S JOURNAL, and every way out keeps it until the move's
    outcome is recorded: the marker is written before the copy is dropped, so a
    process killed anywhere leaves the copy, the marker, or both saying what
    happened. A copy found beside the tree is read before anything else, and
    acted on only when every path it holds and every path the tree now changes
    reads as the copy recorded it or as the move it was taken for left it
    (`_newer_work`); a path holding anything else is newer work - the copy is
    kept, nothing is changed, and the answer names the path. Past that:
    - taken from the marker's base, it is a move cut short - finished (the
      marker brought up to it, `resumed`) when the tree answers as its result,
      undone back to the base from the copy otherwise;
    - taken for a move to the marker's base, the move was recorded and only
      dropping the copy was cut short - dropped;
    - with no `index.json` (written last), it was never finished, and nothing
      is moved before it is - dropped.
    Anything else - a copy that cannot be read, or one taken for another base -
    is left where it is.

    `kept` is the one word for "this tree is not settled", read off the disk as
    the answer is made: the copy or its tombstone wherever one is left beside
    the tree, whatever else the answer says. A caller runs nothing in the tree
    while it is set."""
    copy = _copy_path(tree, run)
    return _with_kept(_advance_task(tree, task_id, to, is_record, at, run, copy), copy)


def _advance_task(tree, task_id, to, is_record, at, run, copy):
    """`advance_task_tree`'s move, `copy` where its copy is kept. Its answer's
    `kept` is not its own to set."""
    fn = _runner(run)
    held = read_provenance(tree, run=run, expect_task=str(task_id))
    record = held.get("record") or {}
    base = record.get("base")
    if held.get("ours") is not True or not base:
        return dict(_advance_answer(base, to), marker=None, refusal=_refusal(
            "%s carries no marker naming task %s with a base commit (%s)"
            % (tree, task_id, held.get("basis") or "no base recorded"),
            "nothing was moved: a move is from the base the marker records"))
    record_of = is_record if is_record is not None else (lambda _rel: False)
    if copy and os.path.lexists(copy + DROPPED):
        try:
            shutil.rmtree(copy + DROPPED)
        except OSError as exc:
            return dict(_advance_answer(base, to), marker=None, error=(
                "the tombstone of a dropped copy at %s could not be cleared (%s); "
                "nothing was moved" % (copy + DROPPED, exc)))
    state = {"record": record, "marker": None}

    def settle(move):
        path, why, new = _record_move(tree, state["record"], move, record_of, at, run)
        if path:
            state["record"], state["marker"] = new, path
        return why
    finished = None
    if copy and os.path.lexists(copy):
        finished, why = _resume(fn, tree, copy, base, settle, record_of)
        if why:
            return dict(_advance_answer(base, to), marker=state["marker"], error=why)
        base = state["record"].get("base")
    moved = _advance(tree, base, to, is_record, run, settle, copy)
    if finished is not None and moved["already"]:
        return dict(moved, advanced=True, already=False, marker=state["marker"],
                    resumed=True, **{"from": finished["from"],
                                     "moved": finished.get("moved") or [],
                                     "work": finished.get("work") or []})
    return dict(moved, marker=state["marker"])


def _resume(fn, tree, copy, base, settle, record_of):
    """`(move, why)` for a copy found beside the tree (`advance_task_tree`
    names the three it settles): the move's meta when it was finished here,
    None when there was nothing to finish - and `why` when the copy could not
    be settled, the copy then left where it is. `record_of(rel)` names the
    caller's record paths, which the copy's own non-work paths join.

    Nothing is forced and nothing dropped until `_newer_work` finds every path
    accounted for: a forced checkout and the copy's bytes written back would
    take with them whatever an agent wrote after the copy was taken, and a
    copy dropped over such a tree loses the one record of what the tree held
    before."""
    if not os.path.lexists(os.path.join(copy, COPY_INDEX)):
        return None, _drop_copy(copy)
    try:
        held, meta, index_bytes = _read_copy(copy)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        return None, ("a copy at %s cannot be read (%s): an unfinished move whose "
                      "work only it may hold; nothing was moved" % (copy, exc))
    start, end = meta.get("from"), meta.get("to") or ""
    if base not in (start, end):
        return None, ("the copy at %s was taken for a move from %s to %s and the "
                      "marker names %s; nothing was moved"
                      % (copy, str(start)[:12], end[:12], base[:12]))
    work = meta.get("work") or []
    held_records = set(held) - set(work)

    def is_record(rel):
        return rel in held_records or record_of(rel)
    newer = _newer_work(fn, tree, meta, held, (start, end) if start == base else (end,),
                        is_record)
    if newer:
        return None, ("%s holds what neither the copy at %s nor the move from %s to "
                      "%s left there - newer work, or a state no move wrote: %s; "
                      "nothing was changed, and the copy stays"
                      % (tree, copy, str(start)[:12], end[:12], ", ".join(newer)))
    if end == base:
        return None, _drop_copy(copy)
    if not _answers_as(fn, tree, end, held, work, is_record=is_record):
        why = settle(meta)
        if why:
            return None, "%s; the copy stays at %s" % (why, copy)
        return meta, _drop_copy(copy)
    wrong = _undo(fn, tree, base, held, _index_path(fn, tree), index_bytes)
    if wrong:
        return None, ("an unfinished move to %s could not be put back (%s); "
                      "its copy is at %s" % (end[:12], "; ".join(wrong), copy))
    return None, _drop_copy(copy)


def _newer_work(fn, tree, meta, held, heads, is_record):
    """What in `tree` neither the copy `held` nor its move `meta` accounts for -
    [] when nothing. HEAD must be one of `heads` (the commits the move stood
    on); each of the task's work paths must read as the copy holds it (a move
    carries the work unchanged); and every path the tree lists as changed must
    be work, a path `is_record` names (the caller's, put back and refreshed by
    the drive, never the task's), or a path the move carries reading as the
    other of `heads` holds it. Anything else - an edit made since the copy was
    taken, a state a killed undo left - is named."""
    work, moved = set(meta.get("work") or []), set(meta.get("moved") or [])
    code, out, _err = fn(tree, ["rev-parse", "--verify", "--quiet", "HEAD"])
    at = (out or "").strip() if code == 0 else ""
    if at not in heads:
        return ["HEAD (at %s, where the move stood at %s)" % (
            at[:12] or "no commit git would name",
            " or ".join(h[:12] for h in heads))]
    changed, why = _tree_paths(fn, tree, "changed")
    if changed is None:
        return [why]
    diverged = [rel for rel in sorted(work) if not _holds(tree, rel, held.get(rel))]
    others = [h for h in heads if h != at]
    for rel in sorted(p for p in set(changed) - work if not is_record(p)):
        if rel not in moved or not any(_reads_as(fn, tree, rel, c) for c in others):
            diverged.append(rel)
    return diverged


def _held_moved_on(fn, tree, held, commits):
    """The paths of the copy `held` whose bytes in `tree` are none a killed
    move or a killed undo can leave there - not the copy's (`_holds`), and
    not what any of `commits` holds (`_reads_as`, absent where the commit has
    none) - sorted. Each is an edit made after the copy was taken, which a
    restore writing the copy back would destroy unsaid."""
    return sorted(rel for rel in held if not _holds(tree, rel, held[rel])
                  and not any(_reads_as(fn, tree, rel, c) for c in commits))


def _holds(tree, rel, kind):
    """Whether `rel` in `tree` holds `kind` (a `_snap`) - no, too, when it
    cannot be read."""
    try:
        return kind is not None and _snap(tree, rel) == kind
    except OSError:
        return False


def _reads_as(fn, tree, rel, commit):
    """Whether `rel` in `tree` holds what `commit` holds there: absent where
    the commit has none, else a regular file whose own bytes are the bytes a
    checkout of the commit writes there. A link or a directory never answers
    yes, and neither does a question git could not answer.

    THE FILE'S RAW BYTES AGAINST WHAT CHECKOUT WRITES (`cat-file --filters`,
    smudge and line-ending conversion applied under this tree's attributes and
    config), never two hashes of the file. A hash through the clean filters
    reads a file differing from the commit only in its line endings as the
    commit's, and a path read as the move's own state is put back by the undo -
    so it would let an edit of the line endings alone be reset as if no one had
    made it. A hash of the bytes with no filter at all refuses that edit, and
    under core.autocrlf=true also refuses every text file a checkout wrote with
    CRLF, so a move killed part way through its checkout leaves moved paths no
    verb can settle (`un11`-`un13`). Only the commit's side is filtered, so a
    CRLF checkout matches and an LF file beside it does not.

    The rev-parse goes through `fn`; the content read goes to `_git_bytes`,
    because `fn` answers decoded text and a byte comparison of decoded text is
    lossy."""
    path = os.path.join(tree, *rel.split("/"))
    code, _out, _err = fn(tree, ["rev-parse", "--verify", "--quiet",
                                 "%s:%s" % (commit, rel)])
    if code == 1:
        return not os.path.lexists(path)
    if code != 0 or os.path.islink(path) or not os.path.isfile(path):
        return False
    code, checked_out, _err = _git_bytes(tree, ["cat-file", "--filters",
                                                "%s:%s" % (commit, rel)])
    if code != 0:
        return False
    try:
        with open(path, "rb") as fh:
            return fh.read() == checked_out
    except OSError:
        return False


def _record_move(tree, record, move, record_of, at, run):
    """`(path, why, record)` - the marker brought to `move["to"]`, the move
    appended to `baseMoves` with the files that moved under the work."""
    step = {"from": move["from"], "to": move["to"], "at": at,
            "moved": [p for p in move.get("moved") or [] if not record_of(p)]}
    new = dict(record, base=move["to"], baseMoves=list(
        record.get("baseMoves") or []) + [step])
    path, why = write_record(tree, new, run=run)
    if not path:
        return "", ("%s moved to %s with its work, and its marker could not record "
                    "the new base (%s): it still names %s, so integrating the tree "
                    "now would diff its work against that commit"
                    % (tree, move["to"][:12], why, move["from"][:12])), record
    return path, "", new


def _settle(answer, wrong, copy, why):
    """The answer of a move that did not count: the copy removed once the
    undo answers as the tree did before (`wrong` empty), and left - named,
    with what is still wrong - when it does not. Whether it is gone is the
    disk's to say (`_with_kept`), not this function's."""
    said = [why, "the tree is back at its base with its work and its index as "
                 "they were" if not wrong else "the work could NOT be put back "
                 "(%s) - its copy is at %s" % ("; ".join(wrong), copy)]
    if not wrong:
        said.append(_drop_copy(copy))
    return dict(answer, restored=not wrong, error="; ".join(filter(None, said)))


# --- whether a task tree is settled, and putting its work back -------------------
# The copy a move keeps lives in the tree's admin directory, and `git worktree
# remove` deletes that directory with the tree. So a function that removes a
# worktree or opens a writer session in a task tree asks `tree_unsettled`
# first - itself, through `refuse_unsettled` or the drive's `unsettled_stop`, or
# through every caller it has - and a stop over a tree it names unsettled names
# the restore verb (`restore_command`) beside where the work is. `ut5` in
# `tests/test__worktrees.py` reads every such function in `scripts/` and `hooks/`
# and names each one in which no call to one of the three stands before its
# first removal or dispatch - nor, in every caller it has, before the call to
# it. Before means earlier in the source, not on the path that runs: an ask in
# a branch the removal never takes still reads as first; and a removal or
# dispatch spelled some other way is outside what it reads.

def _clear_strays(admin, now=None):
    """The temp files `_write_aside` left in `admin` older than
    `STRAY_AGE_SECONDS`, removed - their paths. One that will not go is left
    for the next reading, unnamed: nothing reads a temp file, so one left
    behind costs disk and nothing else."""
    moment = time.time() if now is None else now
    try:
        names = sorted(os.listdir(admin))
    except OSError:
        return []
    gone = []
    for name in names:
        path = os.path.join(admin, name)
        if not name.startswith(STRAY_PREFIX) or os.path.islink(path) \
                or not os.path.isfile(path):
            continue
        try:
            if moment - os.path.getmtime(path) < STRAY_AGE_SECONDS:
                continue
            os.remove(path)
        except OSError:
            continue
        gone.append(path)
    return gone


def kept_where(left, flavour=None):
    """Where the work is, for `left` - the copy or its tombstone `_left_beside`
    found: the words every stop over an unsettled tree carries, each path in
    them spelled one way (`native_spelling` under `flavour`, the running
    platform's path module when None)."""
    mod = os.path if flavour is None else flavour
    left = native_spelling(left, mod)
    if left.endswith(DROPPED):
        return ("the tombstone of a copy being taken down stands at %s: the move "
                "it was taken for was settled, and the next move or restore "
                "clears it" % (left,))
    return ("a copy of its work stands at %s: each path it held is a numbered "
            "file there (%s) as %s lists them, and the git index as it was is %s"
            % (left, mod.join(left, "N.bin"), mod.join(left, COPY_INDEX),
               mod.join(left, COPY_GIT_INDEX)))


def tree_unsettled(tree, run=None, now=None, clear=True):
    """{"unsettled", "kept", "why", "cleared"} - THE ONE QUESTION a verb that
    removes a task tree or runs a session in it asks before it does (the
    section comment above names how, and the case that reads it off the
    code): is a move's copy of the work, or its tombstone, standing beside
    `tree`.

    `unsettled` is True with `kept` naming what stands and `why` where the
    work is (`kept_where`); False with neither when nothing does; None beside
    `why` when git will not name the tree's admin directory - not a settled
    tree, a question nobody could ask. Read off the disk each time, through
    the same `_left_beside` every move's `kept` is read through. `cleared`
    names the temp files a hard kill left there, which this reading removes
    (`_clear_strays`) - unless `clear` is False, the reading a caller that
    promises to change nothing takes (`/audit:status`, which holds no phase
    lock): then nothing is removed and `cleared` is empty. The answer about
    the copy is the same either way, since a stray is no copy."""
    admin = admin_dir(tree, run=run)
    if not admin:
        return {"unsettled": None, "kept": None, "cleared": [], "why": (
            "git would not name the admin directory of %s, so whether a copy of "
            "its work stands beside it is not known" % (native_spelling(tree),))}
    cleared = _clear_strays(admin, now) if clear else []
    left = _left_beside(os.path.join(admin, ADVANCE_BACKUP))
    if not left:
        return {"unsettled": False, "kept": None, "why": "", "cleared": cleared}
    return {"unsettled": True, "kept": left, "why": kept_where(left),
            "cleared": cleared}


def restore_command(task_id, manifest, project):
    """The command that puts `task_id`'s work back from the copy beside its
    tree - `drive-phase.py restore`, which runs `restore_copy` under the phase
    lock - spelled to run as printed: the one spelling every stop over an
    unsettled tree names. A `manifest` or `project` the caller does not hold
    is printed as its placeholder, `<manifest>` or `<project>`, never as a
    path guessed for it."""
    return "python3 %s restore %s %s --project-dir %s" % (
        shlex.quote(_loader.script_path("drive-phase.py")), shlex.quote(str(task_id)),
        shlex.quote(os.path.abspath(manifest)) if manifest else "<manifest>",
        shlex.quote(os.path.abspath(project)) if project else "<project>")


def refuse_unsettled(tree, manifest, project, task_id=None, run=None,
                     clear=True):
    """None when `tree` is settled (`tree_unsettled` answers False), else
    {"error", "kept", "remedy"}: the refusal a verb that would remove the tree
    says, forced or not - the removal deletes the tree's admin directory, and
    the copy in it may be the only record of the work. `kept` names what
    stands (None when the question could not be asked), and `remedy` the
    restore verb for `task_id`, or for the task the tree's marker names when
    `task_id` is None (`<taskId>` when it names none). `clear` is
    `tree_unsettled`'s: False for a reader that may remove nothing."""
    left = tree_unsettled(tree, run=run, clear=clear)
    if left["unsettled"] is False:
        return None
    if left["unsettled"] is None:
        return {"error": left["why"], "kept": None,
                "remedy": "nothing takes the tree down, forced or not, until git "
                          "names its admin directory and the question can be asked"}
    if task_id is None:
        task_id = (read_provenance(tree, run=run).get("record") or {}).get(
            "taskId") or "<taskId>"
    return {"error": "%s is not settled - %s" % (native_spelling(tree), left["why"]),
            "kept": left["kept"],
            "remedy": "nothing takes the tree down, forced or not, while that "
                      "stands: the removal deletes it with the tree's admin "
                      "directory. `%s` puts the work back from the copy, or "
                      "clears a tombstone, and takes it down"
                      % (restore_command(task_id, manifest, project),)}


def _dropped(answer, copy, why):
    """`answer` for a copy `restore_copy` had nothing to put back from: the
    copy taken down (`_drop_copy`), `restored` None and `dropped` True once
    nothing stands beside the tree, said as `why` and the drop - or, when it
    will not come down, `restored` False with why not, the copy kept."""
    failed = _drop_copy(copy)
    if failed:
        return _with_kept(dict(answer, error="%s; %s, so it stays and nothing was "
                                             "restored" % (why, failed)), copy)
    said = _with_kept(dict(answer, restored=None, error=(
        "%s; the copy was dropped, so there is nothing to restore and the tree "
        "is settled" % (why,))), copy)
    return dict(said, dropped=said["kept"] is None)


def _settle_recorded(fn, tree, copy, answer, meta, held, record):
    """`restore_copy`'s answer for the copy of a move the marker already
    recorded: nothing to put back once the tree holds what the move left -
    HEAD at the commit it reached and every path as the copy or that commit
    holds it (`_newer_work`) - so the copy is dropped; and kept, every
    diverging path named, when the tree holds newer work, which the copy is
    the one record of what it diverged from."""
    start, end = meta.get("from"), meta.get("to") or ""
    moved = "the copy at %s was taken for a move from %s to %s, which the marker " \
            "recorded" % (copy, str(start)[:12], end[:12])
    newer = _newer_work(fn, tree, meta, held, (end,), record)
    if not newer:
        return _dropped(answer, copy, "%s, and %s holds what that move left" % (
            moved, native_spelling(tree)))
    return _with_kept(dict(answer, error=(
        "%s; %s holds what neither the copy nor that move accounts for: %s - "
        "nothing was restored, and the copy stays until a human compares it with "
        "the tree: no move, restore, dispatch or integration takes it down over "
        "work newer than it" % (moved, native_spelling(tree), ", ".join(newer)))),
        copy)


def restore_copy(tree, task_id, is_record=None, run=None):
    """{"restored", "kept", "paths", "error", "dropped"} - the work of the
    task tree `tree`, marked for `task_id`, put back from the copy a move left
    beside it: the tree checked out at the base the copy was taken at, each
    path the copy holds written back from its numbered file, the git index
    from its `git-index`, and the copy dropped once the tree answers as it did
    before the move (`_undo`'s own check). The verb a stop over an unsettled tree
    names; a human runs it, and nothing runs it on its own.

    `restored` is True once the work is back and checked; None when no copy
    stands beside the tree, or none it could put back from, so there was
    nothing to put back: a tombstone alone is cleared, and a copy with no
    `index.json` - cut short before its move began - or of a move the marker
    already recorded, over a tree `_newer_work` finds nothing newer in, is
    dropped, the way `_resume` settles both, since every dispatch and
    integration stops over a standing copy before any move could; `dropped`
    is True for that drop alone, so a caller tells a tree the drop settled
    from one that had no copy to act on, both None. False beside why
    otherwise, the copy kept. Refused before anything is written
    when the marker does not name `task_id` with the base the copy was taken
    from or the commit its move reached, when the copy cannot be read, when
    a recorded move's tree holds work newer than its copy, and when the
    restore would write over newer work: a path
    the copy does not hold that neither the copy nor its move accounts for
    (`_newer_work`), or a path it does hold whose bytes are none a killed move
    or undo can leave (`_held_moved_on`) - not the copy's, the base's or the
    move's target's. `is_record(rel)` names the caller's record paths, which
    the copy's own non-work paths join."""
    fn = _runner(run)
    copy = _copy_path(tree, run)
    answer = {"restored": False, "kept": None, "paths": [], "error": None,
              "dropped": False}
    if not copy:
        return dict(answer, error="git would not name the admin directory of %s, "
                                  "so no copy beside it could be read"
                                  % (native_spelling(tree),))
    if not os.path.lexists(copy):
        said = ["no copy of the work stands beside %s, so there is nothing to "
                "restore" % (native_spelling(tree),)]
        if os.path.lexists(copy + DROPPED):
            try:
                shutil.rmtree(copy + DROPPED)
                said.append("the tombstone at %s was cleared" % (copy + DROPPED,))
            except OSError as exc:
                said.append("the tombstone at %s could not be cleared (%s)"
                            % (copy + DROPPED, exc))
        return _with_kept(dict(answer, restored=None, error="; ".join(said)), copy)
    mine = read_provenance(tree, run=run, expect_task=str(task_id))
    base = (mine.get("record") or {}).get("base")
    if mine.get("ours") is not True or not base:
        return _with_kept(dict(answer, error=(
            "%s carries no marker naming task %s with a base commit (%s); nothing "
            "was restored" % (native_spelling(tree), task_id,
                              mine.get("basis") or "no base"))), copy)
    if not os.path.lexists(os.path.join(copy, COPY_INDEX)):
        return _dropped(answer, copy, (
            "the copy at %s has no %s: it was cut short before its move began, so "
            "the tree still holds its work" % (copy, COPY_INDEX)))
    try:
        held, meta, index_bytes = _read_copy(copy)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        return _with_kept(dict(answer, error="the copy at %s cannot be read (%s); "
                                             "nothing was restored" % (copy, exc)),
                          copy)
    start, end = meta.get("from"), meta.get("to") or ""
    answer = dict(answer, paths=sorted(held))
    if base not in (start, end):
        return _with_kept(dict(answer, error=(
            "the copy at %s was taken for a move from %s to %s and the marker "
            "names %s - a base this copy was not taken at; nothing was restored"
            % (copy, str(start)[:12], end[:12], base[:12]))), copy)
    record_of = is_record if is_record is not None else (lambda _rel: False)
    held_records = set(held) - set(meta.get("work") or [])

    def record(rel):
        return rel in held_records or record_of(rel)
    if base != start:
        return _settle_recorded(fn, tree, copy, answer, meta, held, record)
    heads = (start, end) if end else (start,)
    newer = [p for p in _newer_work(fn, tree, meta, held, heads, record)
             if p not in held] + _held_moved_on(fn, tree, held, heads)
    if newer:
        return _with_kept(dict(answer, error=(
            "%s holds what neither the copy at %s nor the move from %s to %s "
            "accounts for: %s; a restore would write over it, so nothing was "
            "restored and the copy stays"
            % (native_spelling(tree), copy, str(start)[:12], end[:12],
               ", ".join(newer)))), copy)
    wrong = _undo(fn, tree, start, held, _index_path(fn, tree), index_bytes)
    if wrong:
        return _with_kept(dict(answer, error=(
            "the work could NOT be put back (%s) - its copy stays at %s"
            % ("; ".join(wrong), copy))), copy)
    return _with_kept(dict(answer, restored=True, error=_drop_copy(copy) or None),
                      copy)


# --- cli ------------------------------------------------------------------------
if __name__ == "__main__":
    import sys
    from _output import safe_stdio  # same dir; sys.path[0] when run as a command
    safe_stdio()
    print(__doc__.strip())
