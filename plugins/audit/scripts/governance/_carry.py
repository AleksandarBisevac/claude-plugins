#!/usr/bin/env python3
"""
Where a task's carried work lives and how it is named, read, moved and dropped.

A filed task's bytes are left in `refs/audit/carry/<id>` of the repository, so
the work outlives the tree it was made in. The step driver files and restores
one, and the task verbs that re-key or keep one need the same naming and the
same ref moves; an entry point may not import another, so the naming and the
moves live here, below both.

Every function takes the git root and, where the remote matters, the config,
and answers `(result, why)` - the ref, commit or state in `result`, the reason
in `why` when it is not the plain answer. None of them writes a did-line or
reads the drive's state: the caller says what happened in its own words.

THE REMOTE IS OPT-IN. A carry travels only when `ci.pushCarry` is the JSON
`true` (`_config_rules.carry_push_setting`); `carry_remote` is the one place
that reads it, so with the key absent, or unreadable, no function here starts a
git call that names a remote.

This module is not an entry point and takes no command line.

Stdlib only, Python 3.8 compatible.
"""
import os
import re
import subprocess
import sys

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

import _config_rules  # noqa: E402  (carry_push_setting: whether carries travel)

CARRY_NS = "refs/audit/carry/"
CARRY_REMOTE = "origin"

# What `push_carry` and `drop_carry` answer in `result`.
PUSHED = "pushed"
NOT_ASKED = "not-asked"
NO_REMOTE = "no-remote"
PUSH_FAILED = "push-failed"
ABSENT = "absent"
DROPPED = "dropped"
DROPPED_HERE_ONLY = "dropped-here-only"

GIT_TIMEOUT = 120
STDERR_WIDTH = 120


def carry_ref(task_id):
    """The ref holding a task's carried work: every character a ref name may not
    hold becomes `-`, and an id with nothing left reads as `task`."""
    safe = re.sub(r"[^A-Za-z0-9._-]", "-", str(task_id)).strip(".-") or "task"
    return CARRY_NS + safe


def _clip(text, width):
    data = (text or "").encode("utf-8")
    if len(data) <= width:
        return text or ""
    return data[:max(width - 3, 0)].decode("utf-8", "ignore") + "..."


def carry_git(where, argv, env=None, stdin=None):
    """`(code, stdout_bytes, stderr_text)` of one git call in `where`; code 127
    and the exception's name when git could not be started."""
    try:
        done = subprocess.run(["git", "-C", where] + list(argv), input=stdin,
                              env=env, capture_output=True, timeout=GIT_TIMEOUT)
    except (OSError, subprocess.SubprocessError) as exc:
        return 127, b"", exc.__class__.__name__
    return done.returncode, done.stdout, _clip(
        done.stderr.decode("utf-8", "replace").strip(), STDERR_WIDTH)


def carry_pushes(config):
    """Whether the project asked for carries to travel: `ci.pushCarry` is true.
    A value the config rules refuse reads as no, not as yes - the unreadable
    setting is said by the caller (`_config_rules.carry_push_setting` names it),
    and the validator and the doctor name it too."""
    push, _problem = _config_rules.carry_push_setting(config)
    return push is True


def carry_remote(git_root, config, git=carry_git):
    """The remote the carry travels by, or None when it travels by none: the
    project did not set `ci.pushCarry`, or the repository has no `origin`. Every
    contact with the remote - the push, the fetch that finds a carry made
    elsewhere, the delete that takes one down - asks here, so a default run
    starts no git call that names a remote."""
    if not carry_pushes(config):
        return None
    code, out, _err = git(git_root, ["remote"])
    names = out.decode("utf-8", "replace").split() if code == 0 else []
    return CARRY_REMOTE if CARRY_REMOTE in names else None


def read_carry(git_root, config, task_id, git=carry_git):
    """`(sha, why)` - the commit `refs/audit/carry/<id>` names in this
    repository, fetched from the remote first when this repository does not hold
    it and the carry travels. `sha` is None beside why none was found: the
    remote was not asked (and why), it holds none or refused the fetch."""
    ref = carry_ref(task_id)
    held = _rev_parse_commit(git_root, ref, git)
    if held:
        return held, ""
    remote = carry_remote(git_root, config, git)
    if remote is None:
        return None, "no %s here and the carry does not travel by a remote" % (ref,)
    code, _out, err = git(git_root, ["fetch", "-q", remote, "+%s:%s" % (ref, ref)])
    if code != 0:
        return None, "no %s here and %s did not give one%s" % (
            ref, remote, (" (%s)" % (err,)) if err else "")
    fetched = _rev_parse_commit(git_root, ref, git)
    if fetched:
        return fetched, ""
    return None, "%s gave no commit for %s" % (remote, ref)


def _rev_parse_commit(git_root, ref, git):
    code, out, _err = git(git_root, ["rev-parse", "--verify", "--quiet",
                                     ref + "^{commit}"])
    return out.decode("utf-8").strip() if code == 0 and out.strip() else ""


def move_carry(git_root, task_id, sha, git=carry_git):
    """`(ref, why)` - point the task's carry ref at `sha` in this repository;
    `ref` is None beside git's stderr (empty when git said nothing) when the ref
    did not move."""
    ref = carry_ref(task_id)
    code, _out, err = git(git_root, ["update-ref", ref, sha])
    if code != 0:
        return None, err
    return ref, ""


def push_carry(git_root, config, task_id, git=carry_git):
    """`(state, why)` - send the carry ref to the remote, only under
    `ci.pushCarry`. `state` is `PUSHED` (`why` empty), `NOT_ASKED` (the key is
    absent or unreadable; `why` is the config rule's problem text, empty for an
    absent key), `NO_REMOTE` (the repository has no `origin`) or `PUSH_FAILED`
    (`why` is git's reason). Nothing is run for the first two."""
    if not carry_pushes(config):
        _push, problem = _config_rules.carry_push_setting(config)
        return NOT_ASKED, problem or ""
    remote = carry_remote(git_root, config, git)
    if remote is None:
        return NO_REMOTE, ""
    ref = carry_ref(task_id)
    code, _out, err = git(git_root, ["push", "-q", remote, "+%s:%s" % (ref, ref)])
    if code != 0:
        return PUSH_FAILED, err
    return PUSHED, ""


def drop_carry(git_root, config, task_id, git=carry_git):
    """`(state, why)` - take the task's carry down here, and on the remote when
    the carry travels. `ABSENT`: this repository held none, so nothing was run
    and the remote was not asked. `DROPPED`: the local ref is gone and the
    remote, if one is used, no longer has it. `DROPPED_HERE_ONLY`: the local ref
    is gone and the remote's delete failed, `why` being git's reason."""
    ref = carry_ref(task_id)
    if git(git_root, ["rev-parse", "--verify", "--quiet", ref])[0] != 0:
        return ABSENT, ""
    git(git_root, ["update-ref", "-d", ref])
    remote = carry_remote(git_root, config, git)
    if remote is None:
        return DROPPED, ""
    code, _out, err = git(git_root, ["push", "-q", remote, ":" + ref])
    if code != 0:
        return DROPPED_HERE_ONLY, err
    return DROPPED, ""
