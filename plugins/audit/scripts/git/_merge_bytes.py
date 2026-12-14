#!/usr/bin/env python3
"""
The three-way merge of one path's bytes, the one reading `integrate-task.py` and
`drive-phase.py` both rest on.

WHY THIS IS A MODULE. The verb merges a path two tasks changed, and the drive
asks, before it files a writer's claim again, whether the phase tree holds exactly
what that merge writes. The second answer is an explanation of the first: a copy
of the merge that read one case differently would call a tree the verb wrote
"bytes nobody wrote", or the reverse. Two entry points may not import each other,
so the merge lives below both.

THE ANSWER IS TWO-VALUED AND THE REASON IS A WORD, NOT A FLAG. `(bytes, None)` is
a clean result; `(None, why)` is a refusal that says what it refused, which the
verb prints and the drive turns into "does not merge cleanly".

WHAT IT DOES NOT SWALLOW. Git that cannot be started, or a scratch directory that
cannot be written, raises `OSError` or `subprocess.SubprocessError`: that is
"could not be asked", which is a different answer from "conflict", and each
caller keeps its own word for it (the verb's exit 4, the drive's refusal to
re-file).

This module carries no `--selftest` of its own; its cases live in
`tests/test__merge_bytes.py`.
"""
import os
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

MERGE_TIMEOUT = 120


def merge_bytes(current, base, other):
    """`(bytes, None)` for a clean three-way result, or `(None, why)`.

    Equal sides and a side equal to the base need no text merge; a deletion
    against an edit (a side that is not bytes: absent, or a link) is a conflict;
    anything else is `git merge-file`, whose refusal of binary content is a
    conflict too. `OSError` and `subprocess.SubprocessError` are NOT turned into
    a refusal - see the module docstring."""
    if current == other:
        return other, None
    if current == base:
        return other, None
    if other == base:
        return current, None
    if not isinstance(current, bytes) or not isinstance(other, bytes) \
            or not isinstance(base, (bytes, type(None))):
        return None, "one side is deleted, absent at the base or a link"
    scratch = tempfile.mkdtemp(prefix="merge-bytes-")
    try:
        names = []
        for name, body in (("current", current), ("base", base or b""),
                           ("other", other)):
            names.append(os.path.join(scratch, name))
            with open(names[-1], "wb") as fh:
                fh.write(body)
        done = subprocess.run(["git", "-C", scratch, "merge-file", "-p"] + names,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              timeout=MERGE_TIMEOUT)
    finally:
        shutil.rmtree(scratch, ignore_errors=True)
    code = done.returncode
    if code == 0:
        return done.stdout, None
    return None, ("%d conflicting hunk(s)" % code if 0 < code < 128
                  else "git merge-file refused: %s" % (
                      done.stderr.decode("utf-8", "replace").strip()
                      or "binary content"))
