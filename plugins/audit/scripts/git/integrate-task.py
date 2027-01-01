#!/usr/bin/env python3
"""Carry ONE task tree's work into the phase tree, or refuse by name.

WHY THIS EXISTS. A wave runs tasks in worktrees of their own and the tree that
holds the record is the phase tree, so something has to move bytes from the one to
the other - and the tree is removed afterwards, so whatever is not moved is gone.
That makes every silent choice here a lost edit: a path the task never declared, a
file a sibling already changed, a lockfile two tasks both rewrote. Each is either
integrated on purpose or refused with the names of the tasks and paths involved;
none is dropped.

WHAT IT WRITES, AND WHAT IT NEVER TOUCHES. Bytes into the phase tree's WORKING
TREE and a small state file in the phase tree's git directory (never the working
tree, never tracked). The phase tree's INDEX is left alone, because `commit-task-work`
stages exactly the declared files afterwards and a pre-staged path is something it
refuses; every git call here runs with `GIT_OPTIONAL_LOCKS=0`. That is DEFENSIVE
and UNPROVEN for the calls made here: measured on a stale stat cache, `git status`
rewrote the index without it and left it alone with it, but `git diff HEAD` (the
form used below) rewrote nothing either way, and no test fails if it is removed.

THE ORDER OF THE QUESTIONS is the order of what each one costs to get wrong:
  1. is the phase tree clean apart from record paths (manifest, journal, evidence)
     and paths other integrations of this wave put there?  -> `dirty`
  2. what did the task really change?  Read from the task tree's own index
     (`git add -A` there is private to that tree), never from its declaration.
  3. which of those paths did something else change since the base?  A lockfile
     among them is refused outright (`non-mergeable`) - a clean text merge of two
     machine-written files is not a file any tool wrote; the rest are merged per
     path with `git merge-file`, and a conflict is refused (`conflict`). Both name
     every task involved. This runs BEFORE the declaration check on purpose: a
     path two tasks both wrote is a refusal whether or not either declared it.
  4. which changed paths does the task not declare - neither its `files` nor
     its own honoured `outputs` cover (`undeclared_paths`)?  A DECISION (exit 3) - widen,
     discard or block - because the task tree is about to be removed. Except a
     path an owner claims whose recipe, run in a scratch copy of the task's work
     with that path back at the base, writes the tree's bytes exactly
     (`reproduced`): it is integrated as that owner's follower, in `followers`.
  5. write, with the intent recorded first so a crash mid-write is resumable.

RESUME. A second run is a no-op that says "already integrated": the state file
says so, and if that file is lost the bytes say it (the phase tree already holds
exactly the task tree's bytes at every changed path, and no other integration
accounts for them).

Usage:
  integrate-task.py <manifest> <taskId> [--project DIR] [--json]
                    [--undeclared widen|discard|block]
  integrate-task.py <manifest> <taskId> --refresh-records [--project DIR] [--json]
  integrate-task.py <manifest> <taskId> --withdraw [--project DIR] [--json]

`--refresh-records` writes into the TASK tree instead: it brings that tree's
record paths - the same `record_paths` the integration leaves out - to the phase
tree's committed records, so a member's checks read the plan the phase tree
holds. Work paths are not touched, and the task tree's index is left at its base.

`--withdraw` is the integration's inverse, for a task that left the wave after
its bytes were placed - blocked, held or cancelled, whose work is then in the
phase tree and in no commit. Each path it placed is put back to the phase tree's
HEAD, the working tree only, once the task's own tree is found to hold that work,
so the task resumes from its tree and nothing is lost (`withdraw`). A path
another integration also placed, one whose only copy is the phase tree's, or
one whose phase-tree bytes are no longer the bytes the integration placed (a
clash resolved there by hand since), is kept and named. Each withdrawal that
moved or kept a path writes its own journal row. `audit-task.py`'s block,
hold, cancel and amend run it.

Exit codes:
  0  integrated, or already integrated, or there was nothing to integrate
  1  refused: dirty | conflict | non-mergeable | undeclared (blocked) |
     no-task-tree | in-progress - the answer names the paths and the tasks; a
     `dirty` refusal names the task whose integrated work each path is and the
     verb that takes it back out
  2  usage error - unknown task, bad option
  3  a DECISION is owed (undeclared paths): rerun with `--undeclared`
  4  it could not be asked - git would not answer. Not 0 and not a refusal
"""
import argparse
import hashlib
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile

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

import _claude_home  # noqa: E402  (a usage error names this copy and a newer installed one)
import _evidence_io  # noqa: E402  (the follower protocol and its owners)
import _invariants  # noqa: E402  (the git root, and the one record-path definition)
import _journal_io  # noqa: E402  (the withdrawal's own journal row)
import _loader  # noqa: E402  (load_hooks_config: the one door between git's path base and the plan's)
import _manifest_io as _mio  # noqa: E402  (dual-format loader)
import _merge_bytes  # noqa: E402  (merge_bytes: the one three-way merge of a path's bytes, shared with the drive)
import _task_outputs  # noqa: E402  (the ONE rule for what a declared entry covers)
import _wave  # noqa: E402  (which path classes a text merge cannot be trusted with)
import _worktrees as _wt  # noqa: E402  (git's worktree list and the task marker)

E_OK, E_REFUSED, E_USAGE, E_DECIDE, E_NO_BASIS = 0, 1, 2, 3, 4

PREFIX = "integrate-task:"
STATE_NAME = "audit-wave-integration.json"
CHOICES = ("widen", "discard", "block")
NO_SIBLING = "(a change in the phase tree that no integration here accounts for)"


class GitUnavailable(RuntimeError):
    """git could not be asked, which is not the same as git saying no."""


# --- git, as bytes ---------------------------------------------------------------
def _git(cwd, args, stdin=None):
    """(code, stdout bytes, stderr text). Raises GitUnavailable when git cannot run.

    `GIT_OPTIONAL_LOCKS=0` is the reason this is not `_worktrees._git`: that one
    decodes text and may let a read refresh the index, and this file's contract is
    that the phase tree's index file is not rewritten."""
    if not shutil.which("git"):
        raise GitUnavailable("git is not on PATH")
    env = dict(os.environ, GIT_OPTIONAL_LOCKS="0")
    try:
        done = subprocess.run(["git", "-C", cwd] + list(args), input=stdin,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              env=env, timeout=120)
    except Exception as exc:
        raise GitUnavailable("%s" % (exc,))
    return done.returncode, done.stdout, done.stderr.decode("utf-8", "replace")


def _git_ok(cwd, args):
    code, out, err = _git(cwd, args)
    if code != 0:
        raise GitUnavailable("git %s failed in %s: %s"
                             % (" ".join(args), cwd, err.strip()))
    return out


def _nul_list(raw):
    return [p.decode("utf-8", "replace") for p in raw.split(b"\0") if p]


# --- the facts (I/O) ---------------------------------------------------------------
def state_file(git_root):
    """The state file's path: in the phase tree's git directory, so no `git status`
    sees it and no commit can carry it."""
    # A path: a byte that is not UTF-8 stays the same byte rather than naming
    # another file.
    rel = _git_ok(git_root, ["rev-parse", "--git-path", STATE_NAME]).decode(
        "utf-8", "surrogateescape").strip()
    return rel if os.path.isabs(rel) else os.path.join(git_root, rel)


def _load_state(path):
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return {}
    return data.get("tasks") if isinstance(data.get("tasks"), dict) else {}


def _save_state(path, tasks):
    _mio.atomic_write_text(path, json.dumps({"version": 1, "tasks": tasks},
                                            indent=2, sort_keys=True) + "\n")


def _index_at(git_root, rev, manifest_path):
    """The raw index as commit `rev` holds it, or None when that commit has no
    such file or it does not parse - the working copy's index still names its
    shards then. GitUnavailable when git cannot run at all."""
    rel = os.path.relpath(os.path.abspath(manifest_path), git_root).replace(os.sep, "/")
    if rel.startswith(".."):
        return None
    code, out, _err = _git(git_root, ["show", "%s:%s" % (rev, rel)])
    if code != 0:
        return None
    try:
        return json.loads(out.decode("utf-8"))
    except ValueError:
        return None


def record_paths(manifest, phase, manifest_path, project, git_root, head_index=None):
    """Git-root-relative paths (files or directories) that are RECORD, not work -
    `_invariants.record_rels`, the one definition audit-task and
    commit-task-work read too. `head_index` is a second raw index - the one at
    the commit a refresh copies from - whose shards are record too. `manifest`
    is not read: the set comes from the index on disk and `head_index`."""
    return _invariants.record_rels(manifest_path, phase, project, git_root,
                                   head_index=head_index)


def task_tree(git_root, task_id):
    """(record, path) of the worktree whose marker names THIS task, else (None, why)."""
    listing = _wt.list_worktrees(git_root)
    if listing["error"]:
        raise GitUnavailable(listing["error"])
    for rec in listing["trees"]:
        if rec.get("isMain") or not rec.get("path"):
            continue
        prov = _wt.read_provenance(rec["path"], expect_task=str(task_id))
        if prov["ours"] is True:
            return prov["record"], rec["path"]
    return None, "no worktree is marked for task %r" % (task_id,)


def task_changes(tree, base):
    """{path: "D" | "M"} - what the task really changed against the base, from the
    tree's own index. Ignored files are not here, which is what `add -A` means."""
    _git_ok(tree, ["add", "-A"])
    raw = _git_ok(tree, ["diff", "--cached", "--name-status", "-z",
                         "--no-renames", base])
    items = _nul_list(raw)
    return {items[i + 1]: ("D" if items[i].startswith("D") else "M")
            for i in range(0, len(items) - 1, 2)}


def _untracked(root):
    return _nul_list(_git_ok(root, ["ls-files", "-o", "--exclude-standard", "-z"]))


def changed_since(root, rev):
    """Paths whose working-tree bytes differ from `rev` in `root`."""
    return set(_nul_list(_git_ok(root, ["diff", "--name-only", "-z",
                                        "--no-renames", rev]))) | set(_untracked(root))


def dirty_paths(root):
    """Paths that differ from HEAD (staged or not) plus untracked ones."""
    return set(_nul_list(_git_ok(root, ["diff", "--name-only", "-z",
                                        "--no-renames", "HEAD"]))) | set(_untracked(root))


def _file_bytes(root, rel):
    """The file's bytes, ("link", target) for a symlink, or None when absent."""
    path = os.path.join(root, rel)
    if os.path.islink(path):
        return ("link", os.readlink(path))
    try:
        with open(path, "rb") as fh:
            return fh.read()
    except OSError:
        return None


def _base_bytes(root, base, rel):
    code, out, _err = _git(root, ["show", "%s:%s" % (base, rel)])
    return out if code == 0 else None


# What an integration records of each path it placed, so a withdrawal can tell
# the bytes it placed from a change made in the phase tree since.
ABSENT_DIGEST = "absent"


def _digest(content):
    """The recorded identity of `content` as `_file_bytes` reads it: a sha256
    of the bytes, of a link's target behind `link:`, or `ABSENT_DIGEST`."""
    if content is None:
        return ABSENT_DIGEST
    if isinstance(content, tuple):
        return "link:" + hashlib.sha256(
            str(content[1]).encode("utf-8", "surrogateescape")).hexdigest()
    return hashlib.sha256(content).hexdigest()


# --- the decisions (pure over bytes) ------------------------------------------------
def undeclared_paths(task, paths, git_root, project):
    """The changed `paths` `task` does not declare, sorted, as given.

    DECLARED IS THE ONE READING: `_config.declared_git_rels` over this task
    alone, asked about `paths` themselves - its `files` entries spelled from
    the checkout's top (`plan_to_git`, so a nested project's entry and git's
    name for it meet), and each of `paths` its own honoured `outputs` cover.
    The member's submit counted the same paths declared, so a path a pattern
    covers is never asked widen, discard or block after the review, where a
    discard would drop the task's own output. `paths` are git-root relative,
    as git names them."""
    hc = _loader.load_hooks_config(modname="audit__config")
    declared = hc.declared_git_rels({"phases": [{"tasks": [task]}]}, project,
                                    git_root, also=[task.get("id")],
                                    only=task.get("id"), changed=paths)
    return sorted(p for p in paths
                  if not any(_task_outputs.covers(d, p) for d in declared))


def attribution(entries, task_id, base, path):
    """The other tasks of THIS wave (same base) whose integration wrote `path`."""
    return sorted(t for t, e in entries.items()
                  if t != task_id and e.get("base") == base
                  and path in (e.get("paths") or []))


def stray_owners(entries, task_id, stray):
    """`{task id: [path]}` - for each path of `stray`, every OTHER task whose
    integration state still lists it, whatever base that integration read. A
    member admitted at a later phase head reads against another base, so a
    sibling's placed and uncommitted bytes are stray to it; this names whose
    they are, which `attribution` cannot."""
    owners = {}
    for path in stray:
        for tid, entry in sorted(entries.items()):
            if tid != task_id and isinstance(entry, dict) \
                    and path in (entry.get("paths") or []):
                owners.setdefault(tid, []).append(path)
    return owners


def withdraw_command(task_id, manifest_path, project):
    """The command that takes `task_id`'s integrated work back out of the
    phase tree (`withdraw`), spelled to run as printed."""
    return "python3 %s %s %s --project %s --withdraw" % (
        shlex.quote(_loader.script_path("integrate-task.py")),
        shlex.quote(os.path.abspath(manifest_path)), shlex.quote(str(task_id)),
        shlex.quote(os.path.abspath(project)))


def dirty_reason(stray, owners, manifest, manifest_path, project):
    """The sentence a `dirty` refusal says: each owner's integrated, uncommitted
    work with the verb that resolves it - its close, for a task still in
    progress (blocking, holding or cancelling it withdraws too), else
    `withdraw_command` - and the paths no integration accounts for."""
    status = dict((str(t.get("id")), t.get("status"))
                  for _p, t in _mio.iter_tasks(manifest))
    parts = []
    for owner in sorted(owners):
        held = status.get(owner) or "not in this plan"
        verb = ("its close commits it; blocking, holding or cancelling it takes "
                "it back to its tree" if held == "in_progress" else
                "`%s` takes it back to its tree" % (
                    withdraw_command(owner, manifest_path, project),))
        parts.append("%s's integrated, uncommitted work (%s; %s) - %s" % (
            owner, held, ", ".join(owners[owner]), verb))
    claimed = set(p for paths in owners.values() for p in paths)
    loose = [p for p in stray if p not in claimed]
    if loose:
        parts.append("changes no integration accounts for: %s" % (", ".join(loose),))
    return ("the phase tree holds changes that are neither record paths nor an "
            "integration of this task's base: %s" % ("; ".join(parts),))


# --- followers: an undeclared path its owner's recipe writes byte for byte --------
def reproduced(tree, base, records):
    """`(followers, refused)` - the records whose recipe, run in a scratch copy
    of the tree's work with every claimed path put back at the base, writes the
    tree's bytes exactly; and `{path: why}` for every other claimed path. A
    recipe that needs a browser or a hand is never run here."""
    refused = dict((r["path"], "its owner %s %s" % (
        r["owner"], "runs `%s` in a browser" % (r["recipe"],) if r["recipe"]
        else "names no recipe: a hand edit")) for r in records
        if not r["recipe"] or r.get("needsBrowser"))
    runnable = [r for r in records if r["path"] not in refused]
    if not runnable:
        return [], refused
    scratch = tempfile.mkdtemp(prefix="integrate-follow-")
    try:
        for rel in _nul_list(_git_ok(tree, ["ls-files", "-z"])):
            if _file_bytes(tree, rel) is not None:
                _place(scratch, tree, rel, _file_bytes(tree, rel))
        for r in runnable:
            _place(scratch, tree, r["path"], _base_bytes(tree, base, r["path"]))
        for recipe in sorted(set(r["recipe"] for r in runnable)):
            code, _said = _evidence_io.run_recipe(recipe, scratch)
            why = None if code == 0 else "could not run" if code is None \
                else "exited %d" % (code,)
            for r in runnable:
                if r["recipe"] == recipe and (why or _file_bytes(scratch, r["path"])
                                              != _file_bytes(tree, r["path"])):
                    refused[r["path"]] = "its owner %s's recipe `%s` %s" % (
                        r["owner"], recipe, why or "writes other bytes than the "
                        "tree holds")
    finally:
        shutil.rmtree(scratch, ignore_errors=True)
    return [r for r in runnable if r["path"] not in refused], refused


# --- the answer --------------------------------------------------------------------
def _answer(task_id, phase_id, **fields):
    base = {"task": task_id, "phaseId": phase_id, "tree": None, "base": None,
            "headBefore": None, "paths": [], "already": False, "regate": False,
            "overlapWith": [], "discarded": [], "widened": [], "followers": [],
            "refused": None, "decision": None, "error": None, "sentence": ""}
    base.update(fields)
    return base


def _refuse(answer, kind, paths, tasks, reason):
    refused = {"kind": kind, "paths": sorted(paths), "tasks": sorted(set(tasks)),
               "reason": reason}
    return E_REFUSED, dict(answer, refused=refused,
                           sentence="integration refused (%s): %s" % (kind, reason))


# --- the operation -------------------------------------------------------------------
def integrate(manifest, phase, task, manifest_path, project, git_root,
              undeclared=None):
    """`(exitCode, answer)` - integrate one task tree, or say why not. Prints nothing.

    Every refusal is reached BEFORE the first byte is written, so a refused task
    leaves the phase tree exactly as it found it."""
    task_id, phase_id = str(task.get("id")), str((phase or {}).get("id"))
    answer = _answer(task_id, phase_id)
    try:
        return _integrate(manifest, phase, task, manifest_path, project, git_root,
                          undeclared, answer)
    except GitUnavailable as exc:
        return E_NO_BASIS, dict(answer, error=str(exc),
                                sentence="could not be asked: %s" % (exc,))


def _integrate(manifest, phase, task, manifest_path, project, git_root, undeclared,
               answer):
    task_id = answer["task"]
    marker, tree = task_tree(git_root, task_id)
    if marker is None:
        return _refuse(answer, "no-task-tree", [], [task_id], tree)
    base = marker.get("base")
    if not base:
        return _refuse(answer, "no-task-tree", [], [task_id],
                       "the marker of %s records no base commit" % (tree,))
    head = _git_ok(git_root, ["rev-parse", "HEAD"]).decode("utf-8", "replace").strip()
    answer = dict(answer, tree=tree, base=base, headBefore=head)
    sfile = state_file(git_root)
    entries = _load_state(sfile)
    own = entries.get(task_id) or {}
    if own.get("base") != base:
        own = {}
    if own.get("status") == "done":
        return E_OK, dict(answer, already=True, paths=own.get("paths") or [],
                          regate=own.get("regate"),
                          followers=own.get("followers") or [],
                          overlapWith=own.get("overlapWith") or [],
                          sentence="task %s is already integrated (recorded for "
                                   "base %s)" % (task_id, base[:12]))
    records = record_paths(manifest, phase, manifest_path, project, git_root)

    changes = {p: s for p, s in task_changes(tree, base).items()
               if not _invariants.is_record_path(p, records)}
    paths = sorted(changes)
    answer["paths"] = paths
    if not paths:
        entries[task_id] = {"base": base, "paths": [], "status": "done",
                            "regate": False, "overlapWith": []}
        _save_state(sfile, entries)
        return E_OK, dict(answer, sentence="task %s changed nothing outside the "
                                           "record paths; nothing to integrate"
                          % (task_id,))

    others = {t: e for t, e in entries.items()
              if t != task_id and e.get("base") == base}
    accounted = set(own.get("paths") or [])
    for entry in others.values():
        accounted.update(entry.get("paths") or [])

    # The bytes may already be there with the state file lost.
    if not own and not any(attribution(entries, task_id, base, p) for p in paths) \
            and all(_file_bytes(git_root, p) == _file_bytes(tree, p)
                    for p in paths) and set(paths) <= changed_since(git_root, base):
        entries[task_id] = {"base": base, "paths": paths, "status": "done",
                            "regate": None, "overlapWith": [],
                            "placed": dict((p, _digest(_file_bytes(git_root, p)))
                                           for p in paths)}
        _save_state(sfile, entries)
        return E_OK, dict(answer, already=True, regate=None,
                          sentence="task %s is already integrated: the phase tree "
                                   "holds exactly its bytes at every changed path "
                                   "(the state file was lost, so whether it needs "
                                   "a re-gate is unknown - re-gate)" % (task_id,))

    stray = sorted(p for p in dirty_paths(git_root)
                   if not _invariants.is_record_path(p, records)
                   and p not in accounted)
    if stray:
        owners = stray_owners(entries, task_id, stray)
        code, refused = _refuse(answer, "dirty", stray, [task_id] + sorted(owners),
                                dirty_reason(stray, owners, manifest,
                                             manifest_path, project))
        return code, dict(refused, refused=dict(refused["refused"], owners=owners))

    moved = changed_since(git_root, base)
    clash = sorted(p for p in paths if p in moved
                   and not _invariants.is_record_path(p, records)
                   and (p not in set(own.get("paths") or [])
                        or attribution(entries, task_id, base, p)))
    siblings = {}
    for path in clash:
        siblings[path] = attribution(entries, task_id, base, path) or [NO_SIBLING]
    involved = [t for names in siblings.values() for t in names] + [task_id]
    locked = [p for p in clash if _wave.is_non_mergeable(p)]
    if locked:
        return _refuse(answer, "non-mergeable", locked, involved,
                       "%s changed by more than one task; a lockfile is machine-"
                       "written and a text merge of two is not a file any tool "
                       "wrote" % (", ".join(locked),))

    results, conflicts = {}, {}
    for path in paths:
        mine = _file_bytes(tree, path)
        if path not in clash:
            results[path] = mine
            continue
        try:
            merged, why = _merge_bytes.merge_bytes(
                _file_bytes(git_root, path), _base_bytes(git_root, base, path), mine)
        except (OSError, subprocess.SubprocessError) as exc:
            raise GitUnavailable("git merge-file could not be run for %s: %s"
                                 % (path, exc))
        if why:
            conflicts[path] = why
        else:
            results[path] = merged
    if conflicts:
        return _refuse(answer, "conflict", conflicts, involved,
                       "; ".join("%s: %s" % (p, w) for p, w in sorted(conflicts.items())))

    extra = undeclared_paths(task, paths, git_root, project)
    claimed = _evidence_io.claimed_followers(tree, extra) if extra else []
    followers, unreproduced = reproduced(tree, base, claimed)
    extra = [p for p in extra if p not in [f["path"] for f in followers]]
    if extra and undeclared is None:
        return E_DECIDE, dict(answer, decision={
            "kind": "undeclared-change", "options": list(CHOICES), "paths": extra,
            "unreproduced": unreproduced,
            "browser": [r for r in claimed if r.get("needsBrowser")]},
            sentence="task %s changed %d path(s) it does not declare: %s - choose "
                     "widen, discard or block (the task tree is removed after "
                     "integration)%s" % (task_id, len(extra), ", ".join(extra), "".join(
                         "; %s: %s" % pw for pw in sorted(unreproduced.items()))))
    if extra and undeclared == "block":
        return _refuse(answer, "undeclared", extra, [task_id],
                       "undeclared paths, blocked on request: %s" % (", ".join(extra),))
    discarded = extra if undeclared == "discard" else []
    widened = extra if undeclared == "widen" else []
    for path in discarded:
        results.pop(path, None)

    written = sorted(results)
    overlap_with = sorted(set(t for p in written for t in siblings.get(p, [])))
    regate = any(p in siblings for p in written)
    entries[task_id] = {"base": base, "paths": written, "status": "writing",
                        "regate": regate, "overlapWith": overlap_with,
                        "followers": followers,
                        "placed": dict((p, _digest(results[p])) for p in written)}
    _save_state(sfile, entries)
    for path in written:
        _place(git_root, tree, path, results[path])
    entries[task_id]["status"] = "done"
    _save_state(sfile, entries)
    return E_OK, dict(answer, paths=written, regate=regate, followers=followers,
                      overlapWith=overlap_with, discarded=discarded, widened=widened,
                      sentence="integrated %d path(s) of task %s%s"
                               % (len(written), task_id,
                                  "; overlaps %s, so it needs a re-gate on the "
                                  "integrated tree" % (", ".join(overlap_with),)
                                  if regate else ""))


def _place(git_root, tree, path, content):
    """Write one result into the phase tree's working tree (never its index)."""
    target = os.path.join(git_root, path)
    if content is None:
        if os.path.lexists(target):
            os.remove(target)
        return
    if not os.path.isdir(os.path.dirname(target)):
        os.makedirs(os.path.dirname(target))
    if os.path.lexists(target):
        os.remove(target)
    if isinstance(content, tuple):
        os.symlink(content[1], target)
        return
    with open(target, "wb") as fh:
        fh.write(content)
    source = os.path.join(tree, path)
    if os.path.isfile(source) and not os.path.islink(source):
        shutil.copymode(source, target)


# --- withdraw: an integration taken back out, for a task that left the wave -----
# A member blocked, held or cancelled after its bytes were placed leaves them in
# the phase tree and in no commit, and every later integration reads them as a
# change nobody accounts for. The withdrawal puts each such path back to the
# phase tree's HEAD, in the working tree only, as `_place` writes. It never
# loses work: a path is put back only while the task's own tree holds the
# change and the phase tree still holds the very bytes the integration placed
# (`placed`, their digests), and the state keeps what it kept with why.
WITHDRAWN = "withdrawn"
WITHDRAW_ACTION = "integration.withdraw"
# The git modes a path put back to HEAD may hold: a file, an executable file,
# a symbolic link. Anything else - a submodule - is kept and named.
HEAD_MODES = (b"100644", b"100755", b"120000")


def _head_entry(git_root, rel):
    """`(mode, content)` of `rel` at the phase tree's HEAD - `(None, None)`
    when HEAD holds no such path; a link's content is `("link", target)`, the
    shape `_file_bytes` reads."""
    out = _git_ok(git_root, ["ls-tree", "-z", "HEAD", "--", rel])
    row = out.split(b"\0")[0]
    if not row:
        return None, None
    mode = row.split(b" ", 1)[0]
    if mode not in HEAD_MODES:
        return mode, None
    blob = _git_ok(git_root, ["cat-file", "blob", "HEAD:%s" % (rel,)])
    if mode == b"120000":
        return mode, ("link", blob.decode("utf-8", "surrogateescape"))
    return mode, blob


def _put_head(git_root, rel, mode, content):
    """Write `rel` back to what HEAD holds, in the phase tree's working tree
    (never its index): removed when HEAD holds none."""
    target = os.path.join(git_root, rel)
    if mode is None:
        if os.path.lexists(target):
            os.remove(target)
        return
    _place(git_root, git_root, rel, content)
    if mode != b"120000":
        os.chmod(target, 0o755 if mode == b"100755" else 0o644)


def withdraw(manifest, phase, task, manifest_path, project, git_root):
    """`(exitCode, answer)` - take `task`'s integrated, uncommitted work back
    out of the phase tree, or say why not. Prints nothing.

    Refused, before any byte is written, for a task in progress - its start
    holds the integration and its close commits it - and for a task whose own
    tree no marker names: the phase tree's copy would then be the only one.
    Of the paths its state entry lists, one already at HEAD is `already`; one
    another task's entry lists too is kept (its bytes may be merged with that
    task's); one whose phase-tree bytes are not those the integration placed
    - or whose placed digest the entry does not hold - is kept, since a change
    made there since would be lost; one the task's tree holds unchanged from
    the tree's base is kept, since the phase tree's copy is then the only one;
    every other is put back to HEAD and named `withdrawn`. The entry is marked
    `withdrawn` and lists only what was kept, so a later integration of the
    task runs afresh and a later withdrawal retries the kept paths. A
    withdrawal that withdrew or kept a path journals it (`journal`)."""
    task_id, phase_id = str(task.get("id")), str((phase or {}).get("id"))
    answer = {"task": task_id, "phaseId": phase_id, "tree": None,
              "withdrawn": [], "kept": {}, "already": [], "refused": None,
              "error": None, "sentence": "", "journal": None}
    try:
        code, answer = _withdraw(task, git_root, answer)
    except (GitUnavailable, OSError) as exc:
        return E_NO_BASIS, dict(answer, error=str(exc),
                                sentence="could not be asked: %s" % (exc,))
    if code == E_OK and (answer["withdrawn"] or answer["kept"]):
        answer = dict(answer, journal=_journal_withdrawal(
            project, manifest_path, answer))
    return code, answer


def _journal_withdrawal(project, manifest_path, answer):
    """Append the withdrawal's row - each path withdrawn to the task's tree,
    each kept in the phase tree with why - and say whether it landed:
    `{"journaled", "why"}`. The bytes already moved, so a row not appended is
    said, never raised."""
    task_id = answer["task"]
    changes = [{"id": p, "field": WITHDRAWN, "from": "phase tree",
                "to": "tree of %s" % (task_id,)} for p in answer["withdrawn"]]
    changes += [{"id": p, "field": "kept", "to": "phase tree"}
                for p in sorted(answer["kept"])]
    path, why = _journal_io.append_from_cli_why(project, {
        "action": WITHDRAW_ACTION, "target": task_id,
        "summary": answer["sentence"],
        "details": {"taskId": task_id, "phaseId": answer["phaseId"],
                    "changes": changes},
        "actor": {"sessionId": os.environ.get("CLAUDE_CODE_SESSION_ID"),
                  "via": "integrate-task"}},
        config=_journal_placement(project, manifest_path))
    return {"journaled": bool(path), "why": None if path else str(why)}


def _journal_placement(project, manifest_path):
    """The journal config the withdrawal's row is written with: the project's
    own config as read - an object, else nothing - handed to
    `_journal_io.cli_journal_cfg`, the rule `audit-task.py`'s rows follow, so
    the row lands beside the verb's."""
    hc = _loader.load_hooks_config(modname="audit__config")
    try:
        with open(os.path.join(project, *hc.CONFIG_REL.split("/")),
                  encoding="utf-8") as fh:
            held = json.load(fh)
    except (OSError, ValueError):
        held = None
    return _journal_io.cli_journal_cfg(held if isinstance(held, dict) else None,
                                       manifest_path, project)


def _withdraw(task, git_root, answer):
    task_id = answer["task"]
    if task.get("status") == "in_progress":
        return _refuse(answer, "in-progress", [], [task_id],
                       "task %s is in progress: its start holds the integration "
                       "and its close commits it - block, hold or cancel it, "
                       "each of which withdraws" % (task_id,))
    sfile = state_file(git_root)
    entries = _load_state(sfile)
    own = entries.get(task_id)
    paths = sorted((own or {}).get("paths") or [])
    if not paths:
        return E_OK, dict(answer, sentence="nothing of task %s is integrated in "
                                           "the phase tree; nothing to withdraw"
                          % (task_id,))
    marker, tree = task_tree(git_root, task_id)
    if marker is None:
        return _refuse(answer, "no-task-tree", paths, [task_id],
                       "%s, so its integrated work is in the phase tree alone and "
                       "is not withdrawn - it would be lost" % (tree,))
    answer = dict(answer, tree=tree)
    base = marker.get("base") or own.get("base")
    placed = own.get("placed") if isinstance(own.get("placed"), dict) else {}
    plan, kept, already = {}, {}, []
    for path in paths:
        mode, content = _head_entry(git_root, path)
        here = _file_bytes(git_root, path)
        if here == content and (mode is not None or here is None):
            already.append(path)
            continue
        sharers = [t for t, e in sorted(entries.items()) if t != task_id
                   and isinstance(e, dict) and path in (e.get("paths") or [])]
        if sharers:
            kept[path] = ("%s also integrated it, so the phase tree's copy may "
                          "hold that work too" % (", ".join(sharers),))
        elif mode is not None and content is None:
            kept[path] = "HEAD holds it as mode %s, which is not put back here" % (
                mode.decode("ascii", "replace"),)
        elif path not in placed:
            kept[path] = ("the integration recorded no digest of the bytes it "
                          "placed here, so a change made in the phase tree since "
                          "cannot be told from them")
        elif _digest(here) != placed[path]:
            kept[path] = ("the phase tree's copy is not the bytes the integration "
                          "placed - it changed there since, a clash resolved by "
                          "hand among the ways - so it would be lost")
        elif _file_bytes(tree, path) != here \
                and _file_bytes(tree, path) == _base_bytes(tree, base, path):
            kept[path] = ("%s's tree no longer holds this change, so the phase "
                          "tree's copy is the only one" % (task_id,))
        else:
            plan[path] = (mode, content)
    for path in sorted(plan):
        _put_head(git_root, path, plan[path][0], plan[path][1])
    entries[task_id] = dict(own, status=WITHDRAWN, paths=sorted(kept),
                            placed=dict((p, d) for p, d in placed.items()
                                        if p in kept),
                            withdrawn=sorted(set((own.get("withdrawn") or [])
                                                 + list(plan))))
    _save_state(sfile, entries)
    return E_OK, dict(answer, withdrawn=sorted(plan), kept=kept, already=already,
                      sentence="withdrew %d path(s) of task %s from the phase tree "
                               "to HEAD; its work stays in its tree%s" % (
                                   len(plan), task_id,
                                   "; kept %d: %s" % (len(kept), "; ".join(
                                       "%s (%s)" % pw for pw in sorted(kept.items())))
                                   if kept else ""))


# --- the command -----------------------------------------------------------------------
# --- the member tree's records, brought to the phase tree's ----------------------
def refresh_records(manifest, phase, task, manifest_path, project, git_root):
    """`(exitCode, answer)` - bring the task tree's record paths to the phase
    tree's COMMITTED records, and touch nothing else in it. Prints nothing.

    A task tree is cut at the wave's base and the phase tree goes on committing
    records after that (a task added, a state commit), so every check a member
    runs over the plan, the journal or the evidence would otherwise read a plan
    the phase tree no longer holds. The set is `record_paths` - the same set the
    integration leaves out of what a task changed - so a refreshed record can
    never be carried back as the task's work. Each record file the phase HEAD
    holds is checked out from it, a record file the tree has and the phase HEAD
    does not is removed, and the tree's index is put back at its own base for
    those paths: the refreshed bytes stay working-tree changes, never staged."""
    task_id, phase_id = str(task.get("id")), str((phase or {}).get("id"))
    answer = {"task": task_id, "phaseId": phase_id, "tree": None, "head": None,
              "records": [], "refreshed": [], "removed": [], "error": None,
              "sentence": ""}
    try:
        marker, tree = task_tree(git_root, task_id)
        if marker is None:
            return E_REFUSED, dict(answer, error=tree, sentence=(
                "records not refreshed: %s" % (tree,)))
        head = _git_ok(git_root, ["rev-parse", "HEAD"]).decode(
            "utf-8", "replace").strip()
        records = record_paths(manifest, phase, manifest_path, project, git_root,
                               head_index=_index_at(git_root, head, manifest_path))
        answer = dict(answer, tree=tree, head=head, records=records)
        if not records:
            return E_OK, dict(answer, sentence="task %s: no record path lies "
                              "inside the git root, so nothing to refresh"
                              % (task_id,))
        wanted = _nul_list(_git_ok(git_root, ["ls-tree", "-r", "-z", "--name-only",
                                              head, "--"] + records))
        # One listing for both halves: `-c` lists what the index holds whatever
        # the ignore rules say, `-o --exclude-standard` the untracked files they
        # do not ignore, and a path is never both.
        held = set(_nul_list(_git_ok(tree, ["ls-files", "-z", "-c", "-o",
                                            "--exclude-standard", "--"]
                                     + records)))
        if wanted:
            _git_ok(tree, ["checkout", head, "--"] + wanted)
        gone = sorted(p for p in held - set(wanted)
                      if os.path.lexists(os.path.join(tree, p)))
        for rel in gone:
            os.remove(os.path.join(tree, rel))
        _git_ok(tree, ["reset", "-q", "--"] + records)
    except (GitUnavailable, OSError) as exc:
        return E_NO_BASIS, dict(answer, error=str(exc),
                                sentence="could not be asked: %s" % (exc,))
    return E_OK, dict(answer, refreshed=sorted(wanted), removed=gone,
                      sentence="task %s: %d record file(s) brought to the phase "
                               "tree's HEAD %s, %d removed" % (
                                   task_id, len(wanted), head[:12], len(gone)))


def build_parser():
    """The argument parser, separated so a case can read the option table."""
    parser = argparse.ArgumentParser(
        prog="integrate-task.py", add_help=True, allow_abbrev=False,
        description="Carry one task tree's work into the phase tree, or refuse by "
                    "name.")
    parser.add_argument("manifest")
    parser.add_argument("task")
    parser.add_argument("--project", default=".",
                        help="the directory holding .claude/ and the records "
                             "(default: the current directory)")
    parser.add_argument("--undeclared", choices=CHOICES, default=None,
                        help="what to do with changed paths the task does not "
                             "declare; without it they are a decision (exit 3)")
    parser.add_argument("--refresh-records", action="store_true",
                        dest="refresh_records",
                        help="bring the task tree's record paths to the phase "
                             "tree's committed records instead of integrating")
    parser.add_argument("--withdraw", action="store_true",
                        help="take a task's integrated, uncommitted work back "
                             "out of the phase tree, its own tree holding it")
    parser.add_argument("--json", action="store_true", dest="as_json")
    return _claude_home.attach_usage_hint(parser)


def render(answer, out=print):
    out("%s %s" % (PREFIX, answer.get("sentence")))
    refused = answer.get("refused") or {}
    if refused:
        out("  tasks: %s" % (", ".join(refused.get("tasks") or []),))
        out("  paths: %s" % (", ".join(refused.get("paths") or []),))
    decision = answer.get("decision") or {}
    if decision:
        out("  decide: %s -> rerun with --undeclared <%s>"
            % (", ".join(decision.get("paths") or []), "|".join(CHOICES)))
    for key in ("discarded", "widened", "withdrawn"):
        if answer.get(key):
            out("  %s: %s" % (key, ", ".join(answer[key])))
    for path, why in sorted((answer.get("kept") or {}).items()):
        out("  kept: %s - %s" % (path, why))
    journal = answer.get("journal") or {}
    if journal and not journal.get("journaled"):
        out("  journal: the withdrawal is NOT in the audit trail (%s)" % (
            journal.get("why"),))
    for follower in answer.get("followers") or []:
        out("  follower: %s, written by `%s` (%s)" % (
            follower["path"], follower["recipe"], follower["owner"]))
    if answer.get("regate"):
        out("  regate: true")


def main(argv, out=print):
    try:
        args = build_parser().parse_args(argv)
    except SystemExit as exc:
        return E_USAGE if exc.code else E_OK
    try:
        manifest = _mio.load_manifest(args.manifest)
    except Exception as exc:
        sys.stderr.write("ERROR: cannot read/parse %s: %s\n" % (args.manifest, exc))
        return E_USAGE
    phase, task = None, None
    for candidate_phase, candidate_task in _mio.iter_tasks(manifest):
        if str(candidate_task.get("id")) == str(args.task):
            phase, task = candidate_phase, candidate_task
            break
    if task is None:
        sys.stderr.write("ERROR: no task %r in %s\n" % (args.task, args.manifest))
        return E_USAGE
    project = os.path.abspath(args.project)
    git_root = _invariants.git_root_for(manifest, project)
    if sum(bool(x) for x in (args.refresh_records, args.withdraw,
                             args.undeclared)) > 1:
        sys.stderr.write("ERROR: --refresh-records, --withdraw and --undeclared "
                         "each choose what this run does; give one\n")
        return E_USAGE
    if args.refresh_records:
        code, answer = refresh_records(manifest, phase, task, args.manifest,
                                       project, git_root)
    elif args.withdraw:
        code, answer = withdraw(manifest, phase, task, args.manifest, project,
                                git_root)
    else:
        code, answer = integrate(manifest, phase, task, args.manifest, project,
                                 git_root, undeclared=args.undeclared)
    if args.as_json:
        out(json.dumps(answer, indent=2, sort_keys=True))
    else:
        render(answer, out=out)
    return code


if __name__ == "__main__":
    from _output import safe_stdio  # same dir; sys.path[0] when run as a command
    safe_stdio()
    raise SystemExit(main(sys.argv[1:]))
