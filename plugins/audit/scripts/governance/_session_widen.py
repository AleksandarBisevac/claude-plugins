#!/usr/bin/env python3
"""
The facts and the trail of the widen a writer's session takes at an edit its
task does not cover, read by `audit-task.py scope --in-session` under the
manifest's index lock.

WHY IT EXISTS. A writer that needed a file outside its task's declared files
ended its session to ask for it, the drive stopped on the request, and the
answer resumed the session - which re-read the whole session's context on
every turn and cost more than many first sessions did. Owners answered `widen`
to nearly every such request. For the one class `_autonomy.session_widen`
grants, the widen now happens at the edit: `hooks/require-plan.py` runs
`audit-task.py scope <task> --files +<path> --in-session --json` (through
`_config.find_script`, since a hook may not import `scripts/`), and reads its
answer off the plan afterwards.

ONE ATOMIC, LOCKED DECISION OVER THE REAL PATH. Every check here runs inside
the scope verb's index lock, in the one process that also writes the
declaration: whether the caller is this task's writer session, whether the
path is the real path (no symbolic link anywhere on it, inside the tree the
task edits), how many widens the task already took - counted off the task's
own `WIDENS_KEY` list in the plan, which the same write extends - and who else
holds the path. A second call waits for the lock and reads the plan the first
one wrote, so neither the bound nor the ownership can be raced, and the count
lives nowhere the writer may delete.

WHAT `decide` ASKS, in order, and each step can refuse:
  1. the task must be `in_progress`, and the process must be that task's
     writer session (`AUDIT_WRITER_SESSION` is `writer` and
     `AUDIT_SESSION_SUBJECT` names the task) - a reviewer, the orchestrator,
     or a writer naming another task widens nothing;
  2. the tree the task edits in is the worktree marked for it when there is
     one, else the project; a task marked for more than one is refused;
  3. the path is judged as the real path in that tree (`real_path_refusal`);
  4. `_autonomy.session_widen` decides on the facts: `executor.autonomy`, the
     widens already taken, who else holds the path (`owners`), the modules a
     hook runs or imports (`guard_paths`), and whether the path is a source
     file beside one the task declares.

Stdlib only, Python 3.8 compatible. Its cases live in
`tests/test__session_widen.py`.
"""
import ast
import os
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
import _decide  # noqa: E402  (DRIVE_KEY: where the drive's record sits on a phase)
import _journal_io  # noqa: E402
import _loader  # noqa: E402
import _manifest_io as _mio  # noqa: E402
import _worktrees  # noqa: E402

# The task field the count lives in: the paths this task was widened by inside
# its writer's sessions, appended by the same locked write that declares each.
WIDENS_KEY = "sessionWidens"
# The decision an in-session widen answers - the one a writer's request at the
# end of its session is - and the word the drive answers it with.
DECISION = "scope-gap"
WORD = "widen"
# The `mode` both trail rows carry.
MODE = "in-session"
STOP_BASIS = ("the writer's session edited %s, outside the task's files; "
              "the plan gate asked whether the drive widens it there")
ANSWER_LEAD = "the drive's own answer (in session): "
# The basis a marked-tree reading that failed is held by, per path.
TREES_UNREAD = "a task tree (the worktrees could not be listed: %s)"
# The calls whose first string argument names a script a module runs or loads.
_LOADER_CALLS = ("find_script", "script_path", "load_script")


def spent(task):
    """How many in-session widens the plan records for `task`: the entries of
    its `WIDENS_KEY` list."""
    held = task.get(WIDENS_KEY) if isinstance(task, dict) else None
    if not isinstance(held, list):
        return 0
    return len([p for p in held if isinstance(p, str)])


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


def edit_tree(project, task_id):
    """`(tree, refusal)`: the tree `task_id` edits in - the worktree marked
    for it against `project`, else `project` itself - or why it cannot be
    named."""
    hc = _loader.load_hooks_config(modname="audit__config")
    marked = [w["worktree"] for w in hc.bound_worktrees(project)
              if w.get("taskId") == str(task_id)]
    if len(marked) > 1:
        return None, ("%s is marked for more than one worktree (%s), so the "
                      "tree its path lies in cannot be named"
                      % (task_id, ", ".join(marked)))
    return (marked[0] if marked else project), None


def _norm(rel):
    return [p for p in str(rel or "").replace("\\", "/").split("/")
            if p not in ("", ".")]


def real_path_refusal(tree, rel):
    """None when `rel` names a real path inside `tree` - relative, no `..`, no
    component that is a symbolic link, and its resolved path is `rel` itself
    under the resolved tree - else why not. A path involving a link is
    refused whatever the link points at: the class is judged on what the path
    IS, and a link is how a sibling's name writes somewhere else."""
    text = str(rel or "").replace("\\", "/")
    parts = _norm(text)
    if not parts or os.path.isabs(text) or text.startswith("/") \
            or ".." in parts:
        return "%r is not a path relative to the tree" % (rel,)
    walked = tree
    for part in parts:
        walked = os.path.join(walked, part)
        if os.path.islink(walked):
            return ("%s is a symbolic link, so the edit would land on a path "
                    "other than the one judged"
                    % ("/".join(_norm(os.path.relpath(walked, tree))),))
    base = os.path.realpath(tree)
    real = os.path.realpath(os.path.join(tree, *parts))
    if _norm(os.path.relpath(real, base)) != parts:
        return ("%s resolves to %s, not to itself under %s"
                % ("/".join(parts), real, base))
    return None


def _named_scripts(tree, index, loader_only):
    """The script basenames of `index` that module `tree` (an AST) runs or
    imports: its `import` statements and the string a loader call
    (`_LOADER_CALLS`) is handed - and, `loader_only` false, every string
    constant naming a script, which is how a hook, which may not import
    `scripts/`, reaches one."""
    found = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found.update(a.name.split(".")[0] + ".py" for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            found.add(node.module.split(".")[0] + ".py")
        elif not loader_only and isinstance(node, ast.Constant) \
                and isinstance(node.value, str):
            found.add(node.value)
        elif isinstance(node, ast.Call) and node.args \
                and isinstance(node.args[0], ast.Constant) \
                and isinstance(node.args[0].value, str):
            func = node.func
            name = getattr(func, "attr", None) or getattr(func, "id", None)
            if name in _LOADER_CALLS:
                found.add(node.args[0].value)
    return set(n for n in found if len(index.get(n) or ()) == 1)


def _parsed(path):
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return ast.parse(fh.read(), filename=path)
    except (OSError, SyntaxError, ValueError):
        return None


def guard_paths(hooks_dir=None, root=None):
    """Sorted plugin-relative paths of every `.py` a hook runs or imports:
    each file under `hooks/`, each script a hook names, and - closed over -
    each script those import or load by name. Derived from the plugin's own
    source, so a module that becomes a guard's dependency is never widened
    in session from the day it does, with no list to keep. `hooks_dir` and
    `root` (a `scripts/` directory) are test seams."""
    hooks = hooks_dir or _output.HOOKS_DIR
    index = _loader.script_index(root=root)
    plugin = os.path.dirname(os.path.abspath(root or _output.SCRIPTS_DIR))
    out = set()
    queue = []
    for _rel, path in _output.py_files(hooks):
        out.add(os.path.abspath(path))
        tree = _parsed(path)
        if tree is not None:
            queue.extend(index[n][0] for n in
                         _named_scripts(tree, index, loader_only=False))
    while queue:
        path = os.path.abspath(queue.pop())
        if path in out:
            continue
        out.add(path)
        tree = _parsed(path)
        if tree is not None:
            queue.extend(index[n][0] for n in
                         _named_scripts(tree, index, loader_only=True))
    return sorted(_output.posix_rel(p, plugin) for p in out)


def owners(project, config, manifest, phase, task_id, path):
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


def decide(project, config, manifest, task, phase, task_id, path, env=None):
    """`{"widen", "beside", "reason", "spent", "bound", "path"}` - whether
    the writer session's edit of `path` widens `task` (`task_id`, of `phase`,
    in the plan `manifest` read under the lock) there and then, and the
    normalised path it would declare. Asked by the scope verb inside its
    lock, before it writes; see the module docstring for the order. Never
    writes."""
    answer = {"widen": False, "beside": None, "spent": spent(task),
              "bound": _autonomy.SESSION_WIDEN_BOUND,
              "path": "/".join(_norm(path))}

    def no(why):
        return dict(answer, reason=why)

    if (task or {}).get("status") != "in_progress":
        return no("task %s is %s, not in_progress"
                  % (task_id, (task or {}).get("status") or "absent"))
    whose = writer_of(task_id, env)
    if whose:
        return no(whose)
    tree, why = edit_tree(project, task_id)
    if why:
        return no(why)
    why = real_path_refusal(tree, path)
    if why:
        return no(why)
    rel = answer["path"]
    hc = _loader.load_hooks_config(modname="audit__config")
    known = os.path.basename(rel) in _loader.script_index()
    facts = {"enabled": hc.autonomy_enabled(config), "counted": True,
             "spent": answer["spent"],
             "owned": owners(project, config, manifest, phase, task_id, rel),
             "guards": guard_paths() if known else [],
             "task": task_id, "declared": list(task.get("files") or [])}
    said = _autonomy.session_widen(rel, facts)
    return dict(answer, widen=said["widen"], beside=said["beside"],
                reason=said["reason"])


def trail(project, config, task_id, phase_id, path, reason):
    """`[(path, why)]` of the two rows an in-session widen leaves on the
    journal - the stop the decision is and the drive's own `widen` answer -
    built by `_journal_io.append_event`, which also files the claim
    `guard-bash-writes` subtracts: the rows land between the writer's tool
    calls, and unclaimed they would be reported on the writer's next Bash
    command as a shell write into the append-only trail. A trail, never the
    count: the count is the task's `WIDENS_KEY` list."""
    hc = _loader.load_hooks_config(modname="audit__config")
    ids = {"taskId": task_id, "phaseId": phase_id}
    base = {"decision": DECISION, "subject": task_id, "mode": MODE}
    return [
        _journal_io.append_event(project, _journal_io.DRIVE_STOP_ACTION, ids,
                                 dict(base, basis=STOP_BASIS % (path,)),
                                 config=config),
        _journal_io.append_event(project, _journal_io.DRIVE_ANSWER_ACTION, ids,
                                 dict(base, word=WORD,
                                      reason=ANSWER_LEAD + reason,
                                      parent=None,
                                      basis=hc.OWNER_PROMPT_NONE),
                                 config=config)]
