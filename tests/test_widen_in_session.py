#!/usr/bin/env python3
"""
The cases for `widen-in-session.py` - the plan gate's question at a writer's
refused edit: may the running task be widened by this file now?

Every fixture is a plan on disk under one `tempfile.mkdtemp()`, removed in a
`finally`; the widen itself runs the real `audit-task.py scope`, so a case that
says "widened" reads the task's `files` back off the plan and the rows back off
the journal rather than trusting the script's own JSON.

WHAT IS PINNED. Each refusal has a twin that widens, so a script that refused
everything - or widened everything - goes red: the bound is asked at
`SESSION_WIDEN_BOUND - 1` counted widens (widened) and at the bound (refused),
over rows this suite seeds, so the count is shown to read them; a path another
running task declares is refused beside a free sibling that is widened.

Exit codes (as a command): 0 selftest pass - 1 selftest fail - 2 usage error.
"""
import json
import os
import shutil
import sys
import tempfile

import _harness                                    # sets sys.path for scripts/ + hooks/
from _output import safe_stdio                     # noqa: E402
import _autonomy                                   # noqa: E402
import _journal_io                                 # noqa: E402
import _loader                                     # noqa: E402

M = _loader.load_script("widen-in-session.py", modname="widen_in_session")

MANIFEST = os.path.join("docs", "audit", "audit-plan.json")
WRITER = {"AUDIT_WRITER_SESSION": "writer", "AUDIT_SESSION_SUBJECT": "P1.1"}


def _plan():
    tasks = [{"id": "P1.1", "title": "a", "status": "in_progress",
              "files": ["src/pkg/a.py", "hooks/run.py"]},
             {"id": "P1.2", "title": "b", "status": "in_progress",
              "files": ["src/pkg/held.py"]},
             {"id": "P1.3", "title": "c", "status": "pending",
              "files": ["src/pkg/c.py"]}]
    index = {}
    for task in tasks:
        for path in task["files"]:
            index.setdefault(path, []).append(task["id"])
    return {"meta": {"version": 3, "developmentBranch": "main"},
            "fileIndex": index,
            "phases": [{"id": "P1", "title": "p", "status": "in_progress",
                        "tasks": tasks}]}


def _project(scratch, name, config=None):
    root = os.path.join(scratch, name)
    os.makedirs(os.path.join(root, "docs", "audit"))
    os.makedirs(os.path.join(root, "src", "pkg"))
    os.makedirs(os.path.join(root, ".claude"))
    with open(os.path.join(root, "src", "pkg", "a.py"), "w",
              encoding="utf-8") as fh:
        fh.write("A = 1\n")
    with open(os.path.join(root, MANIFEST), "w", encoding="utf-8") as fh:
        json.dump(_plan(), fh, indent=2)
    with open(os.path.join(root, ".claude", "audit.config.json"), "w",
              encoding="utf-8") as fh:
        json.dump(config or {}, fh)
    return root


def _files(root, task_id):
    with open(os.path.join(root, MANIFEST), encoding="utf-8") as fh:
        plan = json.load(fh)
    for task in plan["phases"][0]["tasks"]:
        if task["id"] == task_id:
            return list(task.get("files") or [])
    return None


def _rows(root, action):
    return [r for r in _journal_io.read_all(root)
            if r.get("action") == action
            and (r.get("details") or {}).get("mode") == M.MODE]


def _seed(root, count):
    """`count` in-session stop rows for P1.1, as the script writes them."""
    for _ in range(count):
        M._event_row(root, None, _journal_io.DRIVE_STOP_ACTION, "P1.1", "P1",
                  {"basis": "seeded"})


def _widen_cases(check, scratch):
    root = _project(scratch, "widen")
    got = M.widen(root, "P1.1", "src/pkg/b.py", env=WRITER)
    stops = _rows(root, _journal_io.DRIVE_STOP_ACTION)
    answers = _rows(root, _journal_io.DRIVE_ANSWER_ACTION)
    check("wi1 a source file beside a declared one is widened: the plan's "
          "task now declares it, and one stop and one answer row - word "
          "widen, the drive's own reason - are journaled: %r %r %r"
          % (got, _files(root, "P1.1"), answers),
          got["widened"] is True and got["spent"] == 1
          and _files(root, "P1.1") == ["src/pkg/a.py", "hooks/run.py",
                                      "src/pkg/b.py"]
          and len(stops) == 1 and len(answers) == 1
          and answers[0]["details"].get("word") == "widen"
          and answers[0]["details"].get("subject") == "P1.1"
          and str(answers[0]["details"].get("reason", "")).startswith(
              M.ANSWER_LEAD))
    never = M.widen(root, "P1.1", "hooks/new.py", env=WRITER)
    check("wi2 a source file beside a declared one under a never-widened "
          "directory is refused, the plan and the journal untouched: %r"
          % (never,),
          never["widened"] is False and never["reason"] == _autonomy.NOT_SIBLING
          and "hooks/new.py" not in _files(root, "P1.1")
          and len(_rows(root, _journal_io.DRIVE_STOP_ACTION)) == 1)
    held = M.widen(root, "P1.1", "src/pkg/held.py", env=WRITER)
    check("wi3 a sibling another running task declares is refused, naming "
          "that task: %r" % (held,),
          held["widened"] is False and "P1.2" in held["reason"]
          and "src/pkg/held.py" not in _files(root, "P1.1"))


def _claim_cases(check, scratch):
    """The script's own row, appended with no scope verb run beside it (the
    verb files a claim for the same journal file, which would hide a missing
    one), is claimed for the write guard."""
    root = _project(scratch, "claim")
    _seed(root, 1)
    files = sorted(set(r["_file"] for r in
                       _rows(root, _journal_io.DRIVE_STOP_ACTION)))
    slot = _journal_io.plugin_write_sidecar(
        root, _journal_io.load_config(root), _journal_io.CLI_JOURNAL_WRITER)
    try:
        with open(slot, encoding="utf-8") as fh:
            claimed = json.load(fh).get(_journal_io.PLUGIN_WRITE_KEY)
    except (OSError, ValueError, TypeError):
        claimed = None
    check("wj1 the journal file an in-session row landed in is claimed under "
          "the script key, so the writer's next Bash command is not blamed "
          "for it: %r vs %r" % (claimed, files),
          len(files) == 1 and isinstance(claimed, list)
          and any(c.endswith("/" + files[0]) for c in claimed))


def _bound_cases(check, scratch):
    under = _project(scratch, "under")
    _seed(under, _autonomy.SESSION_WIDEN_BOUND - 1)
    took = M.widen(under, "P1.1", "src/pkg/b.py", env=WRITER)
    at = _project(scratch, "at")
    _seed(at, _autonomy.SESSION_WIDEN_BOUND)
    refused = M.widen(at, "P1.1", "src/pkg/b.py", env=WRITER)
    check("wb1 the bound, read off the journal: one widen short of it is "
          "taken, at it the widen is refused and nothing is declared: %r %r"
          % (took, refused),
          took["widened"] is True
          and took["spent"] == _autonomy.SESSION_WIDEN_BOUND
          and refused["widened"] is False and "bound" in refused["reason"]
          and refused["spent"] == _autonomy.SESSION_WIDEN_BOUND
          and "src/pkg/b.py" not in _files(at, "P1.1"))
    off = _project(scratch, "journal-off", {"journal": {"enabled": False}})
    blind = M.widen(off, "P1.1", "src/pkg/b.py", env=WRITER)
    check("wb2 with the journal off the widens cannot be counted, so none "
          "is taken: %r" % (blind,),
          blind["widened"] is False and "counted" in blind["reason"]
          and "src/pkg/b.py" not in _files(off, "P1.1"))
    auto = _project(scratch, "autonomy-off", {"executor": {"autonomy": False}})
    said = M.widen(auto, "P1.1", "src/pkg/b.py", env=WRITER)
    check("wb3 executor.autonomy false refuses: %r" % (said,),
          said["widened"] is False and "executor.autonomy" in said["reason"])


def _who_cases(check, scratch):
    root = _project(scratch, "who")
    for env, word in ((dict(WRITER, AUDIT_WRITER_SESSION="reviewer"),
                       "not a writer"),
                      ({}, "not a writer"),
                      (dict(WRITER, AUDIT_SESSION_SUBJECT="P1.2"), "P1.2")):
        said = M.widen(root, "P1.1", "src/pkg/b.py", env=env)
        check("ww1 a call that is not P1.1's writer session (%r) widens "
              "nothing: %r" % (env, said),
              said["widened"] is False and word in said["reason"])
    pending = M.widen(root, "P1.3", "src/pkg/d.py",
                      env=dict(WRITER, AUDIT_SESSION_SUBJECT="P1.3"))
    check("ww2 a task that is not in_progress is never widened: %r"
          % (pending,),
          pending["widened"] is False and "pending" in pending["reason"])
    check("ww3 nothing above was declared or journaled: %r"
          % (_files(root, "P1.1"),),
          _files(root, "P1.1") == ["src/pkg/a.py", "hooks/run.py"]
          and not _rows(root, _journal_io.DRIVE_STOP_ACTION))


def _cli_cases(check, scratch):
    root = _project(scratch, "cli")
    env = dict(os.environ, **WRITER)
    script = _loader.script_path("widen-in-session.py")
    code, out, _err = _harness.run_script(
        script, ["--project-dir", root, "--task", "P1.1", "--path",
                 "src/pkg/b.py"], root, env=env)
    lines = out.decode("utf-8", "replace").strip().splitlines()
    no_code, no_out, _e = _harness.run_script(
        script, ["--project-dir", root, "--task", "P1.1", "--path",
                 "elsewhere/x.py"], root, env=env)
    refused = no_out.decode("utf-8", "replace").strip().splitlines()
    check("wc1 the command prints one JSON line and exits 0 only when it "
          "widened, 1 when it refused: %r %r %r %r"
          % (code, lines, no_code, refused),
          code == 0 and len(lines) == 1
          and json.loads(lines[0]).get("widened") is True
          and no_code == 1 and len(refused) == 1
          and json.loads(refused[0]).get("widened") is False)
    bad, _o, _e = _harness.run_script(script, ["--task", "P1.1"], root, env=env)
    check("wc2 a missing argument is a usage error: %r" % (bad,), bad == 2)


def _cases(check):
    scratch = tempfile.mkdtemp(prefix="widen-in-session-")
    held = dict((k, os.environ.get(k)) for k in WRITER)
    try:
        # The rows the script appends carry the process's own marks; the
        # fixture's writer is the one named here, never the caller's.
        os.environ.update(WRITER)
        _harness.stage(check, "wi", lambda c: _widen_cases(c, scratch))
        _harness.stage(check, "wj", lambda c: _claim_cases(c, scratch))
        _harness.stage(check, "wb", lambda c: _bound_cases(c, scratch))
        _harness.stage(check, "ww", lambda c: _who_cases(c, scratch))
        _harness.stage(check, "wc", lambda c: _cli_cases(c, scratch))
    finally:
        for key, value in held.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        shutil.rmtree(scratch, ignore_errors=True)


def _selftest():
    return _harness.run(_cases)


if __name__ == "__main__":
    safe_stdio()
    if "--selftest" in sys.argv[1:]:
        raise SystemExit(_selftest())
    sys.stderr.write("usage: test_widen_in_session.py --selftest\n")
    raise SystemExit(2)
