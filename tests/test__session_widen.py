#!/usr/bin/env python3
"""
The cases for `_session_widen.py` - the facts the scope verb reads under its
lock when the plan gate asks it to widen a running task by the file a writer
session's edit names (`audit-task.py scope <task> --files +PATH --in-session
--json`).

Every fixture is a plan on disk under one `tempfile.mkdtemp()`, removed in a
`finally`; the widen runs the real `audit-task.py scope`, so a case that says
"widened" reads the task's `files` and its `sessionWidens` count back off the
plan rather than trusting the verb's own JSON.

WHAT IS PINNED. Each refusal has a twin that widens, so a verb that refused
everything - or widened everything - goes red: the bound is asked one short
of `SESSION_WIDEN_BOUND` (widened) and at it (refused) over a count this suite
seeds on the task; a path another running task holds, a symbolic link, a
module a hook runs or imports, each beside a free sibling that is widened.
The count is shown to live in the plan - deleting the journal changes nothing
- and to be decided under the lock: six calls started together leave exactly
the bound declared, and exactly the calls that answered widened.

Exit codes (as a command): 0 selftest pass - 1 selftest fail - 2 usage error.
"""
import json
import os
import subprocess
import sys
import tempfile

import _harness                                    # sets sys.path for scripts/ + hooks/
from _output import safe_stdio                     # noqa: E402
import _autonomy                                   # noqa: E402
import _journal_io                                 # noqa: E402
import _loader                                     # noqa: E402
import _output                                     # noqa: E402
import _session_widen as M                         # noqa: E402

MANIFEST = os.path.join("docs", "audit", "audit-plan.json")
WRITER = {"AUDIT_WRITER_SESSION": "writer", "AUDIT_SESSION_SUBJECT": "P1.1"}
VERB = _loader.script_path("audit-task.py")


def _plan(declared=None, widens=None):
    tasks = [{"id": "P1.1", "title": "a", "status": "in_progress",
              "files": declared or ["src/pkg/a.py", "hooks/run.py"]},
             {"id": "P1.2", "title": "b", "status": "in_progress",
              "files": ["src/pkg/held.py"]},
             {"id": "P1.3", "title": "c", "status": "pending",
              "files": ["src/pkg/c.py"]}]
    if widens is not None:
        tasks[0][M.WIDENS_KEY] = widens
    index = {}
    for task in tasks:
        for path in task["files"]:
            index.setdefault(path, []).append(task["id"])
    return {"meta": {"version": 3, "developmentBranch": "main"},
            "fileIndex": index,
            "phases": [{"id": "P1", "title": "p", "status": "in_progress",
                        "tasks": tasks}]}


def _project(scratch, name, config=None, declared=None, widens=None,
             git=False):
    root = os.path.join(scratch, name)
    os.makedirs(os.path.join(root, "docs", "audit"))
    os.makedirs(os.path.join(root, "src", "pkg"))
    os.makedirs(os.path.join(root, "hooks"))
    os.makedirs(os.path.join(root, ".claude"))
    for rel in ("src/pkg/a.py", "hooks/run.py"):
        with open(os.path.join(root, rel), "w", encoding="utf-8") as fh:
            fh.write("A = 1\n")
    with open(os.path.join(root, MANIFEST), "w", encoding="utf-8") as fh:
        json.dump(_plan(declared, widens), fh, indent=2)
    with open(os.path.join(root, ".claude", "audit.config.json"), "w",
              encoding="utf-8") as fh:
        json.dump(config or {}, fh)
    if git:
        with open(os.path.join(root, ".gitignore"), "w",
                  encoding="utf-8") as fh:
            fh.write(".claude/\n")
        for argv in (["init", "-q"], ["add", "-A"], ["commit", "-qm", "init"]):
            _harness.git(root, *argv, prefix=_harness.GIT, timeout=30)
    return root


def _task(root, task_id="P1.1"):
    with open(os.path.join(root, MANIFEST), encoding="utf-8") as fh:
        plan = json.load(fh)
    for task in plan["phases"][0]["tasks"]:
        if task["id"] == task_id:
            return task
    return {}


def _files(root, task_id="P1.1"):
    return list(_task(root, task_id).get("files") or [])


def _rows(root, action):
    return [r for r in _journal_io.read_all(root)
            if r.get("action") == action
            and (r.get("details") or {}).get("mode") == M.MODE]


def _argv(root, path, task_id="P1.1"):
    return ["scope", task_id, os.path.join(root, MANIFEST), "--project-dir",
            root, "--files", "+" + path, "--in-session", "--json"]


def _widen(root, path, env=None, task_id="P1.1"):
    """`(exit code, the verb's JSON answer)` for one in-session widen."""
    code, out, err = _harness.run_script(
        VERB, _argv(root, path, task_id), root,
        env=dict(os.environ, **(WRITER if env is None else env)))
    text = out.decode("utf-8", "replace").strip()
    try:
        said = json.loads(text)
    except ValueError:
        said = {"unparsed": text, "stderr": err.decode("utf-8", "replace")}
    return code, said


def _in(said):
    """The decision half of an answer: `inSession` on a widen, the whole
    object on a refusal."""
    inner = said.get("inSession")
    return inner if isinstance(inner, dict) else said


def _widen_cases(check, scratch):
    root = _project(scratch, "widen")
    code, got = _widen(root, "src/pkg/b.py")
    stops = _rows(root, _journal_io.DRIVE_STOP_ACTION)
    answers = _rows(root, _journal_io.DRIVE_ANSWER_ACTION)
    check("wi1 a source file beside a declared one is widened: exit 0, the "
          "plan's task declares it and counts it in sessionWidens, and one "
          "stop and one answer row - word widen, the drive's own reason - "
          "are journaled: %r %r %r %r"
          % (code, got, _task(root), answers),
          code == 0 and _in(got).get("widen") is True
          and _in(got).get("spent") == 1
          and _files(root) == ["src/pkg/a.py", "hooks/run.py", "src/pkg/b.py"]
          and _task(root).get(M.WIDENS_KEY) == ["src/pkg/b.py"]
          and len(stops) == 1 and len(answers) == 1
          and answers[0]["details"].get("word") == "widen"
          and answers[0]["details"].get("subject") == "P1.1"
          and str(answers[0]["details"].get("reason", "")).startswith(
              M.ANSWER_LEAD))
    code, never = _widen(root, "hooks/new.py")
    check("wi2 a source file beside a declared one under a never-widened "
          "directory is refused, the plan and the journal untouched: %r %r"
          % (code, never),
          code == 1 and never.get("widened") is False
          and never.get("reason") == _autonomy.NOT_SIBLING
          and "hooks/new.py" not in _files(root)
          and _task(root).get(M.WIDENS_KEY) == ["src/pkg/b.py"]
          and len(_rows(root, _journal_io.DRIVE_STOP_ACTION)) == 1)
    code, held = _widen(root, "src/pkg/held.py")
    check("wi3 a sibling another running task declares is refused, naming "
          "that task: %r %r" % (code, held),
          code == 1 and "P1.2" in str(held.get("reason"))
          and "src/pkg/held.py" not in _files(root))


def _link_cases(check, scratch):
    """The real path is judged: a link to a guard under a sibling's name, and
    a sibling reached through a linked directory, are refused; a real file
    beside them is widened."""
    root = _project(scratch, "link")
    os.symlink(os.path.join("..", "..", "hooks", "run.py"),
               os.path.join(root, "src", "pkg", "link.py"))
    code, said = _widen(root, "src/pkg/link.py")
    check("wl1 a link named as a sibling, pointing into hooks/, is refused "
          "as a symbolic link and nothing is declared: %r %r" % (code, said),
          code == 1 and "symbolic link" in str(said.get("reason"))
          and "src/pkg/link.py" not in _files(root)
          and not _task(root).get(M.WIDENS_KEY))
    dir_root = _project(scratch, "link-dir",
                        declared=["src/lnk/run.py", "src/pkg/a.py"])
    os.symlink(os.path.join("..", "hooks"),
               os.path.join(dir_root, "src", "lnk"))
    code, through = _widen(dir_root, "src/lnk/new.py")
    check("wl2 a sibling of a declared file whose directory is a link is "
          "refused as a symbolic link: %r %r" % (code, through),
          code == 1 and "symbolic link" in str(through.get("reason"))
          and "src/lnk/new.py" not in _files(dir_root))
    code, real = _widen(root, "src/pkg/real.py")
    check("wl3 THE TWIN: a real sibling in the same tree is widened: %r %r"
          % (code, real),
          code == 0 and "src/pkg/real.py" in _files(root))
    said = [M.real_path_refusal(root, p) for p in
            ("src/pkg/z.py", os.path.join(root, "src/pkg/z.py"),
             "src/../hooks/x.py")]
    check("wl4 real_path_refusal reads a relative, link-free path as real and "
          "refuses an absolute one and a climb: %r" % (said,),
          said[0] is None and bool(said[1]) and bool(said[2]))


def _plugin_rel(path):
    return _output.posix_rel(path, os.path.dirname(_output.SCRIPTS_DIR))


def _guard_cases(check, scratch):
    """A module a hook runs or imports is never widened, derived from the
    plugin's own source."""
    plug = os.path.join(scratch, "plug")
    hooks = os.path.join(plug, "hooks")
    scripts = os.path.join(plug, "scripts")
    os.makedirs(hooks)
    os.makedirs(os.path.join(scripts, "gov"))
    bodies = {
        os.path.join(hooks, "gate.py"): 'RUN = "run-me.py"\n',
        os.path.join(scripts, "_output.py"): "X = 1\n",
        os.path.join(scripts, "gov", "run-me.py"): "import _dep\n",
        os.path.join(scripts, "gov", "_dep.py"):
            "import _loader\n_loader.load_script('_far.py')\n",
        os.path.join(scripts, "_loader.py"): "X = 1\n",
        os.path.join(scripts, "gov", "_far.py"): "X = 'not-run.py'\n",
        os.path.join(scripts, "gov", "not-run.py"): "X = 1\n",
        os.path.join(scripts, "gov", "_alone.py"): "X = 1\n"}
    for path, body in bodies.items():
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(body)
    got = M.guard_paths(hooks_dir=hooks, root=scripts)
    check("wg1 guard_paths closes over what a hook names and what those "
          "import or load by name, and leaves out a module only a string in "
          "a script names and one nothing reaches: %r" % (got,),
          got == ["hooks/gate.py", "scripts/_loader.py", "scripts/gov/_dep.py",
                  "scripts/gov/_far.py", "scripts/gov/run-me.py"])
    real = M.guard_paths()
    index = _loader.script_index()
    free = sorted(n for n, paths in index.items() if len(paths) == 1
                  and not any(g.endswith("/" + n) for g in real))
    policy = [g for g in real if g.endswith("/_autonomy.py")]
    verb = [g for g in real if g.endswith("/audit-task.py")]
    check("wg2 on this plugin the policy and the verb a hook runs are guards, "
          "and some script is not: %r %r %r" % (policy, verb, free[:3]),
          len(policy) == 1 and len(verb) == 1 and bool(free))
    if not (policy and free):
        return
    fpath = _plugin_rel(index[free[0]][0])
    root = _project(scratch, "guard", declared=[
        "plugins/audit/%s/declared_x.py" % (os.path.dirname(policy[0]),),
        "plugins/audit/%s/declared_y.py" % (os.path.dirname(fpath),)])
    code, guard = _widen(root, "plugins/audit/" + policy[0])
    code2, twin = _widen(root, "plugins/audit/" + fpath)
    check("wg3 a task declaring a file beside the policy is refused the "
          "policy itself, while a plugin script no hook runs or imports, "
          "beside its own declared file, is widened: %r %r %r %r"
          % (code, guard, code2, twin),
          code == 1 and guard.get("reason") == _autonomy.GUARDED
          and "plugins/audit/" + policy[0] not in _files(root)
          and code2 == 0 and "plugins/audit/" + fpath in _files(root))


def _bound_cases(check, scratch):
    bound = _autonomy.SESSION_WIDEN_BOUND
    under = _project(scratch, "under", widens=[
        "src/pkg/s%d.py" % n for n in range(bound - 1)])
    code, took = _widen(under, "src/pkg/b.py")
    at = _project(scratch, "at", widens=[
        "src/pkg/s%d.py" % n for n in range(bound)])
    code2, refused = _widen(at, "src/pkg/b.py")
    check("wb1 the bound, read off the task's sessionWidens in the plan: one "
          "short of it is taken and counted, at it the widen is refused and "
          "nothing is declared: %r %r %r %r" % (code, took, code2, refused),
          code == 0 and _in(took).get("spent") == bound
          and len(_task(under).get(M.WIDENS_KEY)) == bound
          and code2 == 1 and "bound" in str(refused.get("reason"))
          and "src/pkg/b.py" not in _files(at))
    gone = _project(scratch, "journal-gone")
    answers = []
    for n in range(bound + 2):
        _harness.remove_tree(os.path.join(gone, "docs", "audit", "journal"))
        answers.append(_widen(gone, "src/pkg/g%d.py" % n)[0])
    declared = [f for f in _files(gone) if f.startswith("src/pkg/g")]
    check("wb2 THE JOURNAL IS NOT THE COUNT: deleting it before every call "
          "still stops the widens at the bound: %r %r" % (answers, declared),
          answers.count(0) == bound and len(declared) == bound
          and _task(gone).get(M.WIDENS_KEY) == declared)
    auto = _project(scratch, "autonomy-off", {"executor": {"autonomy": False}})
    code, said = _widen(auto, "src/pkg/b.py")
    check("wb3 executor.autonomy false refuses: %r %r" % (code, said),
          code == 1 and "executor.autonomy" in str(said.get("reason")))


def _parallel_cases(check, scratch):
    """Six calls started together: the lock serialises them, so exactly the
    bound is declared, and the calls that answered widened are exactly the
    paths the plan holds."""
    root = _project(scratch, "parallel", git=True)
    env = dict(os.environ, **WRITER)
    paths = ["src/pkg/p%d.py" % n for n in range(6)]
    procs = [subprocess.Popen([sys.executable, VERB] + _argv(root, p),
                              cwd=root, env=env, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT) for p in paths]
    said = []
    for path, proc in zip(paths, procs):
        out, _e = proc.communicate(timeout=240)
        said.append((path, proc.returncode, out.decode("utf-8", "replace")))
    widened = sorted(p for p, code, _o in said if code == 0)
    declared = sorted(f for f in _files(root) if f in paths)
    check("wp1 six parallel in-session widens leave exactly the bound "
          "declared and counted, and the calls answering widened are those "
          "paths: %r %r %r"
          % (widened, declared, [(p, c) for p, c, _o in said]),
          len(declared) == _autonomy.SESSION_WIDEN_BOUND
          and widened == declared
          and sorted(_task(root).get(M.WIDENS_KEY) or []) == declared)


def _who_cases(check, scratch):
    root = _project(scratch, "who")
    for env, word in ((dict(WRITER, AUDIT_WRITER_SESSION="reviewer"),
                       "not a writer"),
                      ({"AUDIT_WRITER_SESSION": "", "AUDIT_SESSION_SUBJECT": ""},
                       "not a writer"),
                      (dict(WRITER, AUDIT_SESSION_SUBJECT="P1.2"), "P1.2")):
        code, said = _widen(root, "src/pkg/b.py", env=env)
        check("ww1 a call that is not P1.1's writer session (%r) widens "
              "nothing: %r %r" % (env, code, said),
              code == 1 and word in str(said.get("reason")))
    code, pending = _widen(root, "src/pkg/d.py",
                           env=dict(WRITER, AUDIT_SESSION_SUBJECT="P1.3"),
                           task_id="P1.3")
    check("ww2 a task that is not in_progress is never widened: %r %r"
          % (code, pending),
          code == 1 and "pending" in str(pending.get("reason")))
    check("ww3 nothing above was declared, counted or journaled: %r"
          % (_task(root),),
          _files(root) == ["src/pkg/a.py", "hooks/run.py"]
          and not _task(root).get(M.WIDENS_KEY)
          and not _rows(root, _journal_io.DRIVE_STOP_ACTION))


def _shape_cases(check, scratch):
    root = _project(scratch, "shape")
    env = dict(os.environ, **WRITER)
    for extra, why in ((["--files", "+src/pkg/c.py"], "two --files values"),
                       (["--risk", "low"], "another change")):
        code, out, _e = _harness.run_script(
            VERB, _argv(root, "src/pkg/b.py") + extra, root, env=env)
        check("wc1 --in-session with %s is a usage refusal and writes "
              "nothing: %r %r" % (why, code, out),
              code == 2 and b'"widened": false' in out
              and "src/pkg/b.py" not in _files(root))
    argv = [a for a in _argv(root, "src/pkg/b.py") if a != "--json"]
    code, out, _e = _harness.run_script(VERB, argv, root, env=env)
    check("wc2 --in-session without --json is refused: %r %r" % (code, out),
          code == 2 and "src/pkg/b.py" not in _files(root))


def _cases(check):
    scratch = tempfile.mkdtemp(prefix="session-widen-")
    held = dict((k, os.environ.get(k)) for k in WRITER)
    try:
        # The rows the verb appends carry the process's own marks; the
        # fixture's writer is the one named here, never the caller's.
        os.environ.update(WRITER)
        _harness.stage(check, "wi", lambda c: _widen_cases(c, scratch))
        _harness.stage(check, "wl", lambda c: _link_cases(c, scratch))
        _harness.stage(check, "wg", lambda c: _guard_cases(c, scratch))
        _harness.stage(check, "wb", lambda c: _bound_cases(c, scratch))
        _harness.stage(check, "wp", lambda c: _parallel_cases(c, scratch))
        _harness.stage(check, "ww", lambda c: _who_cases(c, scratch))
        _harness.stage(check, "wc", lambda c: _shape_cases(c, scratch))
    finally:
        for key, value in held.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        _harness.remove_tree(scratch)


def _selftest():
    return _harness.run(_cases)


if __name__ == "__main__":
    safe_stdio()
    if "--selftest" in sys.argv[1:]:
        raise SystemExit(_selftest())
    sys.stderr.write("usage: test__session_widen.py --selftest\n")
    raise SystemExit(2)
