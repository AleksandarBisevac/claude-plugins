#!/usr/bin/env python3
"""
widen-in-session.py -- the plan gate's one question to the plan, asked at a
writer's refused edit: may this task be widened by this file now, inside the
writer's session, without anyone being asked?

WHY IT EXISTS. A writer that needed a file outside its task's declared files
ended its session to ask for it, the drive stopped on the request, and the
answer resumed the session - which re-read the whole session's context on
every turn and cost more than many first sessions did. Owners answered `widen`
to nearly every such request. For the one class `_autonomy.session_widen`
grants, the widen now happens at the edit: `hooks/require-plan.py` runs this
script (through `_config.find_script`, since a hook may not import `scripts/`),
and an exit 0 with `"widened": true` is the only answer it reads as allowed.

WHAT IT DOES, in order, and each step can refuse:
  1. the task must be `in_progress` in the plan at `--project-dir`, and the
     process must be that task's writer session (`AUDIT_WRITER_SESSION` is
     `writer` and `AUDIT_SESSION_SUBJECT` names the task) - a reviewer, the
     orchestrator, or a writer naming another task widens nothing;
  2. `_autonomy.session_widen` decides on the facts: `executor.autonomy`, the
     widens the task already took (counted off the journal's `drive.stop` rows
     this script writes, so a journal that is off or unread refuses), who else
     holds the path (`_autonomy.held_by_others` over the running tasks, the
     wave in flight and the marked task trees - the ownership a decision's widen
     reads), and whether the path is a source file beside one the task declares;
  3. a `drive.stop` row is appended before anything is widened - the count
     reads these, so a widen that fails after it still counts, the direction
     that takes fewer widens, never more;
  4. `audit-task.py scope <task> --files +<path>` records the scope, exactly
     as the owner's own widen records it, and revalidates the plan;
  5. a `drive.answer` row records the drive's own `widen` with its reason.

Usage:
  widen-in-session.py --project-dir DIR --task ID --path REL

Prints one JSON object: `{"widened", "reason", "task", "path", "beside",
"spent", "bound"}`.

Exit codes:
  0  widened: the scope is recorded and the edit may proceed
  1  not widened: refused by the policy, or a step failed - `reason` says which
  2  usage: a missing argument or a plan that will not read

This module carries no `--selftest` of its own; its cases live in
`tests/test_widen_in_session.py`.

Stdlib only, Python 3.8 compatible.
"""
import argparse
import json
import os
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

import _autonomy  # noqa: E402
import _claude_home  # noqa: E402  (a usage error names this copy and a newer installed one)
import _decide  # noqa: E402  (DRIVE_KEY: where the drive's record sits on a phase)
import _journal_io  # noqa: E402
import _loader  # noqa: E402
import _manifest_io as _mio  # noqa: E402
import _worktrees  # noqa: E402

E_OK, E_REFUSED, E_USAGE = 0, 1, 2

# The decision an in-session widen answers - the one a writer's request at the
# end of its session is - and the word the drive answers it with.
DECISION = "scope-gap"
WORD = "widen"
# The `mode` both rows carry, which the count reads them by, and the basis the
# stop row states.
MODE = "in-session"
STOP_BASIS = ("the writer's session edited %s, outside the task's files; "
              "the plan gate asked whether the drive widens it there")
ANSWER_LEAD = "the drive's own answer (in session): "
# How long the scope verb may take before this script gives up on it - under
# the plan gate's own registration timeout, so a slow verb ends here with a
# refusal rather than with the hook killed.
SCOPE_TIMEOUT_SECONDS = 20
# The basis a marked-tree reading that failed is held by, per path.
TREES_UNREAD = "a task tree (the worktrees could not be listed: %s)"


def _say(answer):
    sys.stdout.write(json.dumps(answer, sort_keys=True) + "\n")
    return E_OK if answer.get("widened") else E_REFUSED


def spent_widens(rows, task_id):
    """How many in-session widens `rows` (journal rows) record for `task_id`:
    its `drive.stop` rows of `DECISION` carrying `MODE`."""
    count = 0
    for row in rows:
        details = row.get("details") if isinstance(row.get("details"), dict) else {}
        if row.get("action") == _journal_io.DRIVE_STOP_ACTION \
                and details.get("decision") == DECISION \
                and details.get("mode") == MODE \
                and str(details.get("subject")) == str(task_id):
            count += 1
    return count


def writer_of(task_id, env=None):
    """None when this process is `task_id`'s writer session, else why not:
    the runner marks the session it starts with its role and its subject,
    and only a writer of this task may widen it."""
    hc = _loader.load_hooks_config(modname="audit__config")
    source = os.environ if env is None else env
    role = hc.writer_role(None, env=source)
    subject = hc.session_subject(env=source) or ""
    if role != "writer":
        return "this is not a writer session (role %r)" % (role or None,)
    if subject != str(task_id):
        return ("this writer session is for %r, not %s"
                % (subject or None, task_id))
    return None


def _owners(project, config, manifest, phase, task_id, path):
    """`{path: holder}` - who else holds `path`: the running tasks, the
    wave in flight and every marked task tree, each through both halves of a
    declaration; every path held when the trees cannot be listed."""
    hc = _loader.load_hooks_config(modname="audit__config")
    git_root = os.path.abspath(os.path.join(
        project, (config or {}).get("gitRoot") or "."))
    read = _worktrees.task_trees(git_root, phase.get("id"), config=config)
    if read.get("trees") is None and _worktrees.in_a_repository(git_root):
        return {path: TREES_UNREAD % (read.get("error"),)}
    trees = read.get("trees") or {}
    drive = phase.get(_decide.DRIVE_KEY) if isinstance(
        phase.get(_decide.DRIVE_KEY), dict) else {}
    wave = drive.get("wave") if isinstance(drive.get("wave"), dict) else {}
    statuses = dict((tid, (t or {}).get("status"))
                    for tid, t in _mio.tasks_by_id(manifest).items())
    also = _autonomy.live_others(task_id, wave.get("tasks"), statuses, trees)
    return _autonomy.held_by_others([path], task_id,
                                    hc.declared_task_map(manifest, also=also),
                                    hc.declared_outputs(manifest, also=also))


def _event_row(project, config, action, task_id, phase_id, details):
    """`(path, why)` of one in-session row, built by `_journal_io.append_event`,
    which also files the claim `guard-bash-writes` subtracts - the row lands
    between the writer's tool calls, and unclaimed it would be reported on the
    writer's next Bash command as a shell write into the append-only trail."""
    return _journal_io.append_event(
        project, action, {"taskId": task_id, "phaseId": phase_id},
        dict(details, decision=DECISION, subject=task_id, mode=MODE),
        config=config)


def _scope(project, manifest_path, task_id, path):
    """`(ok, said)` of `audit-task.py scope <task> --files +<path>`."""
    argv = [sys.executable, _loader.script_path("audit-task.py"), "scope",
            task_id, manifest_path, "--project-dir", project,
            "--files", "+" + path]
    try:
        done = subprocess.run(argv, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT,
                              timeout=SCOPE_TIMEOUT_SECONDS)
    except (OSError, subprocess.SubprocessError) as exc:
        return False, "%s: %s" % (type(exc).__name__, exc)
    said = done.stdout.decode("utf-8", "replace").strip()
    return done.returncode == 0, said


def widen(project, task_id, path, env=None):
    """The whole question: the JSON answer `main` prints."""
    answer = {"widened": False, "task": task_id, "path": path, "beside": None,
              "spent": None, "bound": _autonomy.SESSION_WIDEN_BOUND}

    def no(why):
        return dict(answer, reason=why)

    hc = _loader.load_hooks_config(modname="audit__config")
    config = hc.load(project)
    manifest_path = os.path.join(project, config.get("manifestPath")
                                 or hc.DEFAULTS["manifestPath"])
    try:
        manifest = _mio.load_manifest(manifest_path)
    except Exception as exc:                                   # noqa: BLE001
        return no("the plan at %s will not read: %s" % (manifest_path, exc))
    task = _mio.tasks_by_id(manifest).get(task_id)
    if task is None or task.get("status") != "in_progress":
        return no("task %s is %s in %s, not in_progress" % (
            task_id, (task or {}).get("status") or "absent", manifest_path))
    phase = next((p for p in manifest.get("phases") or [] if isinstance(p, dict)
                  and any(isinstance(t, dict) and t.get("id") == task_id
                          for t in p.get("tasks") or [])), {})
    whose = writer_of(task_id, env)
    if whose:
        return no(whose)
    counted = _journal_io.enabled(config)
    rows, problems = (_journal_io.read_all_reporting(
        project, config, wants=lambda _name, text: MODE in text)
        if counted else ([], []))
    spent = spent_widens(rows, task_id)
    answer["spent"] = spent
    facts = {"enabled": hc.autonomy_enabled(config),
             "counted": counted and not problems, "spent": spent,
             "owned": _owners(project, config, manifest, phase, task_id, path),
             "task": task_id, "declared": list(task.get("files") or [])}
    said = _autonomy.session_widen(path, facts)
    answer["beside"] = said["beside"]
    if not said["widen"]:
        return no(said["reason"])
    stop, why = _event_row(project, config, _journal_io.DRIVE_STOP_ACTION,
                        task_id, phase.get("id"),
                        {"basis": STOP_BASIS % (path,)})
    if not stop:
        return no("the stop row was not journaled, so the widen could not be "
                  "counted: %s" % (why,))
    ok, out = _scope(project, manifest_path, task_id, path)
    if not ok:
        return no("audit-task.py scope refused: %s" % (out[-400:],))
    reason = ANSWER_LEAD + said["reason"]
    written, why = _event_row(project, config, _journal_io.DRIVE_ANSWER_ACTION,
                           task_id, phase.get("id"),
                           {"word": WORD, "reason": reason,
                            "parent": None, "basis": hc.OWNER_PROMPT_NONE})
    if not written:
        reason += " (the answer row was not journaled: %s)" % (why,)
    return dict(answer, widened=True, reason=reason, spent=spent + 1)


def main(argv):
    parser = argparse.ArgumentParser(
        prog="widen-in-session.py",
        description="Widen a running task by one file inside its writer's "
                    "session, when the policy allows.")
    parser.add_argument("--project-dir", required=True)
    parser.add_argument("--task", required=True)
    parser.add_argument("--path", required=True)
    _claude_home.attach_usage_hint(parser)
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return E_USAGE if exc.code else E_OK
    project = os.path.abspath(args.project_dir)
    if not os.path.isdir(project):
        sys.stdout.write(json.dumps({"widened": False, "reason": (
            "not a directory: %s" % (project,))}) + "\n")
        return E_USAGE
    return _say(widen(project, args.task, args.path))


if __name__ == "__main__":
    from _output import safe_stdio  # same dir; sys.path[0] when run as a command
    safe_stdio()
    raise SystemExit(main(sys.argv[1:]))
