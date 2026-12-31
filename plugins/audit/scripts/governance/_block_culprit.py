#!/usr/bin/env python3
"""
Which task of a phase turned a staged block red: a block red at the phase
gate, run alone at the phase's task commits until the first red one is found.

A task's gate runs a changed module's own staged suite as the blocks its
change reaches (`_gate_blocks`); the phase gate runs every suite whole, so a
block a task gate left out can first go red there, after the task that broke
it has closed. Naming that task is what lets one fix task be filed against it
rather than a human reading the red: the block is run at the phase's base and
at the task commits, newest first and then by halving (`culprit`), and the
first red commit after a green one names the task.

THREE READINGS, EACH SAID WHEN IT CANNOT ANSWER:

- which blocks are red (`red_blocks`): each failing case line of the phase
  gate's recorded steps (`<suite>: FAIL <label>`) placed in the first block of
  its suite whose functions hold a `check(...)` call with that case id, read
  from the suite's text (`_staged_cases`); a block the replay named as not
  reporting is that block. A case no block holds, a suite that is not staged,
  or a list the recorder cut leaves nothing to trace, said.
- which commit first holds the red (`culprit`): the block is red at the
  newest task commit and green at the base, else no single task turned it -
  red already at the base, or green at every task commit and red only where
  they meet. Between the two ends it halves.
- running one block at one commit (`block_probe`): one detached worktree of
  the repository, moved from commit to commit, and the suite run as
  `<interpreter> <suite> --selftest --stage <label>` in it. A commit whose
  suite has no such block reads as `absent` - the block came later - and a run
  that did not finish, or exited other than 0 or 1, as `error`.

Stdlib only, Python 3.8 compatible. The cases are in
`tests/test__block_culprit.py`.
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

import _staged_cases  # noqa: E402  (stage_rows, stage_reach, check_calls, case_id)
import _runner_output as _ro  # noqa: E402  (house_case_id: a failing line's case id)

RED, GREEN, ABSENT, ERROR = "red", "green", "absent", "error"
# The words the harness's replay fails a block with when its process wrote no
# cases (`_harness.replay_results`): the label leads them.
_DID_NOT_REPORT = " DID NOT REPORT"
# The phrase a recorded step's failing list carries when it was cut at its
# bound (`_evidence_io.LIST_CUT`, `run-test-gate.failing_lines`).
_CASES_CUT = "the rest are not carried"
# At most this many red blocks are traced at one phase gate. Each costs a run at
# a handful of commits, and each traced block files one task: past this the red
# is wide, one human reading it is cheaper than tracing it, and filing a task per
# block would be the fan-out a phase gate must never produce.
MAX_TRACED = 3
# The title a fix task filed for a red block opens with. A task of the phase
# already carrying it means that block was traced and handed back once and is
# red again, so the second red goes to a human rather than to another task.
FIX_TITLE = "fix red block %s of %s"
# How long one block may run at one commit, in seconds. The phase gate already
# ran it inside the sign-off step's bound; a block that hangs at an older
# commit is an `error`, which stops the tracing rather than the drive.
PROBE_SECONDS = 600


# --- which blocks are red -----------------------------------------------------------
def _failing_cases(steps):
    """`({suite: [case id or label]}, why)` - every failing house case line of
    the failed `steps`, by suite; why the list cannot be read whole, else
    None."""
    out = {}
    for step in steps or []:
        if not isinstance(step, dict) or step.get("exit") in (0, None) \
                or step.get("outcome") or step.get("muted"):
            continue
        if _CASES_CUT in str(step.get("failingBasis") or ""):
            return None, ("the recorded failing cases of %s were cut at their "
                          "bound, so a red block past the cut is on no row"
                          % (step.get("name"),))
        for line in step.get("failing") or []:
            suite, sep, label = str(line).partition(": FAIL ")
            if not sep:
                continue
            label = label.strip()
            if label.endswith(_DID_NOT_REPORT) or _DID_NOT_REPORT + " " in label:
                said = label.split(_DID_NOT_REPORT, 1)[0].strip()
            else:
                said = _ro.house_case_id(label) or label
            out.setdefault(suite.strip(), [])
            if said not in out[suite.strip()]:
                out[suite.strip()].append(said)
    return out, None


def red_blocks(steps, text_of):
    """`(blocks, unplaced)` - `[{suite, label, cases}]`, each red block of the
    phase gate's recorded `steps` once, in the order its suite and its first
    case were met; and `[why]` for every failure no block can be named for.
    `text_of(suite)` is the suite's text in the tree the gate ran over, or None.

    A case held by several blocks (a helper they share) is placed in the first
    in table order: any of them runs it, and one block is the unit traced."""
    cases, why = _failing_cases(steps)
    if cases is None:
        return [], [why]
    blocks, unplaced, placed = [], [], {}
    for suite, said in cases.items():
        text = text_of(suite)
        rows = _staged_cases.stage_rows(text) if text is not None else None
        if rows is None:
            unplaced.append("%s is not a staged suite this can read, so its red "
                            "is not traced to a block" % (suite,))
            continue
        labels = [label for label, _fn in rows]
        reach = _staged_cases.stage_reach(text, rows) or {}
        calls = _staged_cases.check_calls(text) or {}
        held = {}
        for fn, literal in calls:
            cid = _staged_cases.case_id(literal)
            for label in reach.get(fn) or []:
                held.setdefault(cid, [])
                if label not in held[cid]:
                    held[cid].append(label)
        for one in said:
            named = [one] if one in labels else held.get(one) or []
            if not named:
                unplaced.append("case %s of %s sits in no block this can read "
                                "(a label built when it runs, or a function no "
                                "STAGES row reaches)" % (one, suite))
                continue
            first = min(named, key=labels.index)
            key = (suite, first)
            if key not in placed:
                placed[key] = {"suite": suite, "label": first, "cases": []}
                blocks.append(placed[key])
            placed[key]["cases"].append(one)
    return blocks, unplaced


# --- which commit first holds the red ---------------------------------------------
def culprit(base, commits, probe):
    """`(index, lines)` - the index into `commits` (`[(task id, sha)]`, oldest
    first) of the first commit at which `probe(sha)` reads the block red after
    a green one, and the lines saying what each probe read; `(None, lines)`
    when no single task turned it red, the last line saying why. `base` is the
    sha the phase forked from.

    The block must be red at the newest task commit and green (or `absent` -
    the block came later) at the base; between the two it halves, so a phase
    of many tasks costs a handful of runs. An `error` anywhere ends it: a run
    that did not answer names nobody."""
    lines = []

    def read(label, sha):
        got = probe(sha)
        lines.append("%s %s: %s" % (label, str(sha)[:12], got))
        return got
    if not commits:
        return None, lines + ["the phase holds no task commit to run it at"]
    newest = read("newest task commit (%s)" % (commits[-1][0],), commits[-1][1])
    if newest == ERROR:
        return None, lines + ["the run at the newest task commit did not answer"]
    if newest != RED:
        return None, lines + [
            "the block is not red at the newest task commit, so it is red "
            "only where the phase's work meets - no single task turned it"]
    at_base = read("phase base", base)
    if at_base == ERROR:
        return None, lines + ["the run at the phase's base did not answer"]
    if at_base == RED:
        return None, lines + ["the block was already red at the phase's base, "
                              "so no task of the phase turned it red"]
    low, high = -1, len(commits) - 1
    while high - low > 1:
        mid = (low + high) // 2
        got = read("task commit (%s)" % (commits[mid][0],), commits[mid][1])
        if got == ERROR:
            return None, lines + ["the run at %s's commit did not answer"
                                  % (commits[mid][0],)]
        if got == RED:
            high = mid
        else:
            low = mid
    return high, lines + ["%s's commit %s is the first that holds the red"
                          % (commits[high][0], str(commits[high][1])[:12])]


# --- running one block at one commit ----------------------------------------------
def _clean_env():
    """This process's environment less the session's own variables, so a
    suite run here reads no live session and no writer's marker, and with
    no bytecode written."""
    env = dict((k, v) for k, v in os.environ.items()
               if not (k.startswith("CLAUDE") or k.startswith("AUDIT_")))
    # Bytecode is written nowhere: the tree is one path moved between commits,
    # and a module cached under `PYTHONPYCACHEPREFIX` - outside the tree, so
    # no clean reaches it - is read in place of the source the next commit
    # holds when its size and second match.
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return env


def _git(where, args, timeout=120):
    try:
        done = subprocess.run(["git", "-C", where] + list(args),
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              timeout=timeout)
    except (OSError, subprocess.SubprocessError):
        return None
    return done.returncode


def block_probe(git_root, project_rel, suite, label, interpreter,
                timeout=PROBE_SECONDS):
    """`(probe, close)` - `probe(sha)` runs block `label` of `suite` (project
    relative) at commit `sha` of the repository at `git_root` and reads `red`,
    `green`, `absent` or `error`; `close()` removes the one worktree the
    probes share. `project_rel` is the project's place under the checkout's
    top ("" at the top); `interpreter` the words that start the suite."""
    box = {"dir": None}

    def tree():
        if box["dir"] is None:
            box["dir"] = tempfile.mkdtemp(prefix="audit-block-culprit-")
        return os.path.join(box["dir"], "tree")

    def probe(sha):
        where = tree()
        if os.path.isdir(where):
            moved = _git(where, ["checkout", "-q", "--detach", "--force", sha])
        else:
            moved = _git(git_root, ["worktree", "add", "-q", "--detach", where,
                                    sha])
        if moved != 0:
            return ERROR
        project = os.path.join(where, *[p for p in project_rel.split("/") if p])
        path = os.path.join(project, *suite.split("/"))
        try:
            with open(path, encoding="utf-8", errors="replace") as fh:
                rows = _staged_cases.stage_rows(fh.read())
        except (IOError, OSError):
            rows = None
        if not rows or label not in [lab for lab, _fn in rows]:
            return ABSENT
        try:
            done = subprocess.run(
                list(interpreter) + [suite, "--selftest", "--stage", label],
                cwd=project, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                env=_clean_env(), timeout=timeout)
        except (OSError, subprocess.SubprocessError):
            return ERROR
        return {0: GREEN, 1: RED}.get(done.returncode, ERROR)

    def close():
        if box["dir"] is None:
            return
        shutil.rmtree(box["dir"], ignore_errors=True)
        _git(git_root, ["worktree", "prune"])
        box["dir"] = None
    return probe, close


# --- the phase's task commits, and the tracing of every red block ---------------
def ordered_commits(git_root, base, tasks):
    """`(commits, left)` - `[(task id, sha)]` of the tasks whose recorded commit
    is in `base..HEAD`, oldest first as git lists that range, and one line for
    each recorded commit outside it (a reset took it out, or git does not know
    it) - never traced, and said. `(None, [why])` when git cannot list it."""
    try:
        done = subprocess.run(["git", "-C", git_root, "rev-list", "--reverse",
                               "%s..HEAD" % (base,)], stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, timeout=120)
    except (OSError, subprocess.SubprocessError) as exc:
        return None, ["git rev-list could not be run (%s)" % (
            exc.__class__.__name__,)]
    if done.returncode != 0:
        return None, ["git rev-list %s..HEAD failed, so the phase's task commits "
                      "cannot be ordered" % (str(base)[:12],)]
    order = done.stdout.decode("utf-8", "replace").split()
    place = dict((sha, i) for i, sha in enumerate(order))
    found, left = [], []
    for task in tasks or []:
        sha = str(task.get("commit") or "")
        if not sha:
            continue
        hit = [full for full in order if full.startswith(sha)] if sha not in \
            place else [sha]
        if not hit:
            left.append("%s's commit %s is not in %s..HEAD, so it is not run"
                        % (task.get("id"), sha[:12], str(base)[:12]))
            continue
        found.append((place[hit[0]], task.get("id"), hit[0]))
    return [(tid, sha) for _i, tid, sha in sorted(found)], left


def trace(blocks, base, commits, make_probe):
    """Each red block of `blocks` with `culprit` - `(task id, sha)` of the
    task that turned it red, or None - and `lines`, what its runs read.
    `make_probe(suite, label)` answers `(probe, close)` (`block_probe`); the
    worktree it holds is closed after each block, a failure included."""
    out = []
    for block in blocks:
        probe, close = make_probe(block["suite"], block["label"])
        try:
            index, lines = culprit(base, commits, probe)
        finally:
            close()
        out.append(dict(block, culprit=None if index is None else commits[index],
                        lines=lines))
    return out


def fix_task(block, task, run_id):
    """`(title, files, description)` of the one fix task for a red `block`
    whose culprit is `task` (its plan entry). Its files are the culprit's
    declared files and the suite; its description names the culprit, the
    block, the cases red in it and the run that showed it, so the writer
    starts from the change that broke it."""
    tid, sha = block["culprit"]
    files = [str(f) for f in task.get("files") or []]
    if block["suite"] not in files:
        files.append(block["suite"])
    description = (
        "Block %s of %s is red at the phase gate (run %s; cases %s). Run alone at "
        "the phase's task commits, it is first red at %s's commit %s, so that "
        "task's change turned it red. Read that commit's diff (git show %s), "
        "then make the block green again: correct the change if the cases "
        "describe what must hold, or the cases if the change is the intended "
        "behaviour. The block runs as: %s --selftest --stage %s"
        % (block["label"], block["suite"], run_id, ", ".join(block["cases"]),
           tid, sha[:12], sha[:12], block["suite"], block["label"]))
    return FIX_TITLE % (block["label"], block["suite"]), files, description
