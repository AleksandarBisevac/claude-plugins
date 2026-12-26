#!/usr/bin/env python3
"""
The cases for `_held_reading.py` - which uncommitted change in a task's declared
files another started task holds, the one reading `start --adopt` refuses by and
the task commit's `--adopt` hint is spelled from.

WHAT IS PINNED, and why each one is here rather than trusted:

- **Who holds.** A blocked or in_progress declarer that has spent an attempt is
  charged with the path; a declarer never attempted, a finished one, and one
  declaring another file are not. Each twin differs from the charged case in the
  one field the predicate reads.
- **`dirty` replaces the git read.** Paths the caller has already read decide
  the reading over a clean tree, and an empty list holds nothing - so a caller's
  list is never silently replaced by `git status`.
- **No manifest, no release.** Without `mpath` there is no evidence to release a
  pairing on, so every pairing stays charged.

The journal readers' cases (`_status_events`, `_status_chain`, `_echoes`,
`_ran_within`, `_tree_resident`) and the release on evidence stay in
`test_audit_task.py`, whose fixtures build the journal and the filed returns
they read.

Exit codes (as a command): 0 selftest pass - 1 selftest fail - 2 usage error.
"""
import os
import shutil
import subprocess
import sys
import tempfile

import _harness                                    # sets sys.path for scripts/ + hooks/
from _output import safe_stdio                     # noqa: E402
import _held_reading as M                          # noqa: E402

OWNED = "src/a.py"


def _plan(holder):
    return {"phases": [{"id": "P1", "tasks": [
        {"id": "P1.1", "files": [OWNED], "status": "in_progress",
         "attempts": 1},
        dict({"id": "P1.2", "files": [OWNED]}, **holder)]}]}


def _reading(root, holder, **kw):
    plan = _plan(holder)
    return M.held_reading(root, root, plan, plan["phases"][0]["tasks"][0],
                          **kw)


def _cases(check):
    root = tempfile.mkdtemp(prefix="audit-held-reading-")
    try:
        subprocess.run(["git", "init", "-q", root], check=True)
        os.makedirs(os.path.join(root, "src"))
        with open(os.path.join(root, OWNED), "w") as fh:
            fh.write("a = 1\n")

        got = _reading(root, {"status": "blocked", "attempts": 1})
        check("hr1 an uncommitted declared file a blocked declarer with an "
              "attempt also declares is held, by that task: %r" % (got,),
              got == ([(OWNED, "P1.2", "blocked", 1)], []))
        got = _reading(root, {"status": "in_progress", "attempts": 2})
        check("hr2 ...and so it is by an in_progress declarer with an attempt: "
              "%r" % (got,),
              got == ([(OWNED, "P1.2", "in_progress", 2)], []))
        quiet = [_reading(root, {"status": "blocked", "attempts": 0}),
                 _reading(root, {"status": "done", "attempts": 1}),
                 _reading(root, {"status": "blocked", "attempts": 1,
                                 "files": ["src/b.py"]})]
        check("hr3 the twins: a declarer never attempted, a finished one and "
              "one declaring another file hold nothing: %r" % (quiet,),
              quiet == [([], [])] * 3)

        os.remove(os.path.join(root, OWNED))
        clean = _reading(root, {"status": "blocked", "attempts": 1})
        given = _reading(root, {"status": "blocked", "attempts": 1},
                         dirty=[OWNED])
        empty = _reading(root, {"status": "blocked", "attempts": 1},
                         dirty=[])
        check("hr4 over a clean tree nothing is held, the caller's `dirty` "
              "decides the reading in its place, and an empty `dirty` holds "
              "nothing: %r" % ((clean, given, empty),),
              clean == ([], []) and empty == ([], [])
              and given == ([(OWNED, "P1.2", "blocked", 1)], []))
    finally:
        shutil.rmtree(root, ignore_errors=True)


def _selftest():
    return _harness.run(_cases)


if __name__ == "__main__":
    safe_stdio()
    if "--selftest" in sys.argv[1:]:
        raise SystemExit(_selftest())
    sys.stderr.write("usage: test__held_reading.py --selftest\n")
    raise SystemExit(2)
