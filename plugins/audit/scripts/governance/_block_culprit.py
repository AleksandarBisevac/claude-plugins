#!/usr/bin/env python3
"""
Which task of a phase turned a staged block red: a block red at the phase
gate, run alone at the phase's task landings until the first red one is found.

A task's gate runs a changed module's own staged suite as the blocks its
change reaches (`_gate_blocks`); the phase gate runs every suite whole, so a
block a task gate left out can first go red there, after the task that broke
it has closed. Naming that task is what lets a fix task be filed against it
rather than a human reading the red: the block is run at the phase's base and
at the commits that landed its tasks, newest first and then by halving
(`culprit`), and the first red landing after a green one names the task.

FOUR READINGS, EACH SAID WHEN IT CANNOT ANSWER:

- which blocks are red (`red_blocks`): each failing case line of the phase
  gate's recorded steps (`<suite>: FAIL <label>`) placed in the first block of
  its suite whose functions hold a `check(...)` call with that case id, read
  from the suite's text (`_staged_cases`). A red step no case line of which
  can be placed - a linter, a JS run, a step that timed out, a block that
  ended without reporting - a case no block holds, a suite that is not
  staged, or a list the recorder cut is said, never skipped.
- which landings the phase holds (`ordered_commits`): the commits on the
  phase branch's first-parent line past its base, each task at the commit
  that landed it - its own commit when that is on the line, else the merge
  that brought it in.
- which landing first holds the red (`culprit`): the block is red at the
  newest landing and green at the base, else no single task turned it - red
  already at the base, or green at every landing. Between the two it halves,
  and the answer is read twice - the culprit's landing red again, the one
  before it green again - so a flaky block names nobody.
- which landing first holds a SUITE's red, read off runs already recorded
  (`suite_readings`, `red_landing`): a task gate red at its base on a suite
  an earlier task of the phase broke is not the environment's red, and the
  ledger often already says where it turned - nothing is run for it.
- running one block at one commit (`block_probe`): one detached worktree of
  the repository, moved from commit to commit, and the block run through the
  project's own sweep (`_runner_collects.SWEEP_SCRIPT`, `--blocks`) at that
  commit, so it runs with the sweep's isolation and is graded by the sweep's
  verdict. Red only when the sweep reports one of the block's red cases
  failing; a crash, another case failing, a timeout or a tree with no sweep is
  an error, which names nobody. A commit whose suite has no such block reads
  `absent` - the block came later.

Stdlib only, Python 3.8 compatible. The cases are in
`tests/test__block_culprit.py`.
"""
import hashlib
import os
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

import _staged_cases  # noqa: E402  (stage_rows, stage_reach, check_calls, case_id)
import _runner_output as _ro  # noqa: E402  (house_case_id, the sweep's verdict)
import _runner_collects as _collects  # noqa: E402  (SWEEP_SCRIPT: the project's own sweep)
import _proc_group  # noqa: E402  (group_kwargs, stop_and_drain: a probe's sweep torn down whole)
import _locks  # noqa: E402  (pid_alive: the one rule for whether a process still runs)
import _evidence_io as _evio  # noqa: E402  (what a recorded row says of a commit: tested_tree_clean, same_head, BASE_RED_KEY)
import _wave  # noqa: E402  (same_suite: the one reading of two spellings of a suite path)

RED, GREEN, ABSENT, ERROR = "red", "green", "absent", "error"
# The words the harness's replay fails a block with when its process wrote no
# cases (`_harness.replay_results`): the label leads them.
_DID_NOT_REPORT = " DID NOT REPORT"
# The phrase a recorded step's failing list carries when it was cut at its
# bound (`_evidence_io.LIST_CUT`, `run-test-gate.failing_lines`).
_CASES_CUT = "the rest are not carried"
# At most this many red blocks are traced at one phase gate. Each costs runs at
# a handful of commits: past this the red is wide, and one human reading it is
# cheaper than tracing it.
MAX_TRACED = 3
# The title of the one fix task filed for the blocks traced to one task.
FIX_TITLE = "fix the red blocks %s traced to %s"
# How long one block may run at one commit, in seconds. The phase gate already
# ran it inside the sign-off step's bound; a block that hangs at an older
# commit is an `error`, which stops the tracing rather than the drive.
PROBE_SECONDS = 600
# The name every probe worktree's directory opens with, then the repository's
# key and the pid of the process holding it (`probe_tree`), so a run killed
# before it removed its tree is found and removed by the next (`sweep_stale`).
TREE_PREFIX = "audit-block-culprit-"


# --- which blocks are red -----------------------------------------------------------
def _failing_cases(steps):
    """`({suite: [case id]}, unplaced)` - every failing house case line of the
    red `steps`, by suite, and one sentence for each red step, or line of
    one, no block can be named for: a step that reached no verdict, a list
    the recorder cut, a step that failed with no case line (a linter, a JS
    run), a line that is not a case, and a block that ended without
    reporting - a crash, which no probe can grade. A green or muted step is
    not red."""
    out, unplaced = {}, []
    for step in steps or []:
        if not isinstance(step, dict) or step.get("exit") in (0, None) \
                or step.get("muted"):
            continue
        name = step.get("name")
        if step.get("outcome"):
            unplaced.append("step %s reached no verdict (%s), so its red is in "
                            "no block" % (name, step.get("outcome")))
            continue
        if _CASES_CUT in str(step.get("failingBasis") or ""):
            unplaced.append("the recorded failing cases of %s were cut at their "
                            "bound, so a red block past the cut is on no row"
                            % (name,))
            continue
        lines = [str(line) for line in step.get("failing") or []]
        if not lines:
            unplaced.append("step %s failed with no failing case this can place "
                            "(%s)" % (name, step.get("failingBasis")
                                      or "its runner named none"))
            continue
        for line in lines:
            suite, sep, label = line.partition(": FAIL ")
            if not sep:
                unplaced.append("step %s's failing line %r is not a case this "
                                "can place" % (name, line[:120]))
                continue
            label = label.strip()
            if label.endswith(_DID_NOT_REPORT) or _DID_NOT_REPORT + " " in label:
                unplaced.append("block %s of %s ended without reporting its "
                                "cases - a crash, which no run at an older "
                                "commit can pin on a task"
                                % (label.split(_DID_NOT_REPORT, 1)[0].strip(),
                                   suite.strip()))
                continue
            said = _ro.house_case_id(label) or label
            out.setdefault(suite.strip(), [])
            if said not in out[suite.strip()]:
                out[suite.strip()].append(said)
    return out, unplaced


def red_blocks(steps, text_of):
    """`(blocks, unplaced)` - `[{suite, label, cases}]`, each red block of the
    phase gate's recorded `steps` once, in the order its suite and its first
    case were met; and `[why]` for every failure no block can be named for.
    `text_of(suite)` is the suite's text in the tree the gate ran over, or None.

    A case held by several blocks (a helper they share) is placed in the first
    in table order: any of them runs it, and one block is the unit traced."""
    cases, unplaced = _failing_cases(steps)
    blocks, placed = [], {}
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
            named = held.get(one) or []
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


# --- which landing first holds the red -------------------------------------------
def is_error(got):
    """Whether a probe's reading is an `error` - a run that did not answer,
    with or without the reason after a colon."""
    return str(got).split(":", 1)[0] == ERROR


def who(tid):
    """A landing's task words: one id, or several landed by one commit."""
    return ", ".join(tid) if isinstance(tid, (tuple, list)) else str(tid)


def culprit(base, commits, probe):
    """`(index, lines)` - the index into `commits` (`[(task id, sha)]`, oldest
    first; a tuple of ids for a commit that landed several) of the first
    landing at which `probe(sha)` reads the block red after a green one, and
    the lines saying what each probe read; `(None, lines)` when no single task
    turned it red, the last line saying why. `base` is the sha the phase forked
    from.

    The block must be red at the newest landing and green (or `absent` - the
    block came later) at the base; between the two it halves, so a phase of
    many tasks costs a handful of runs. An `error` anywhere ends it: a run that
    did not answer names nobody. The answer is read again - the culprit's
    landing must read red a second time and the landing before it (or the
    base) green a second time - so a block that reads differently twice names
    nobody either; and a commit that landed several tasks names none of
    them."""
    lines = []

    def read(label, sha):
        got = probe(sha)
        lines.append("%s %s: %s" % (label, str(sha)[:12], got))
        return got
    if not commits:
        return None, lines + ["the phase holds no task commit to run it at"]
    newest = read("newest landing (%s)" % (who(commits[-1][0]),),
                  commits[-1][1])
    if is_error(newest):
        return None, lines + ["the run at the newest landing did not answer"]
    if newest != RED:
        return None, lines + [
            "the block is not red at the newest landing, so it is red only "
            "where the phase's work meets - no single task turned it"]
    at_base = read("phase base", base)
    if is_error(at_base):
        return None, lines + ["the run at the phase's base did not answer"]
    if at_base == RED:
        return None, lines + ["the block was already red at the phase's base, "
                              "so no task of the phase turned it red"]
    low, high = -1, len(commits) - 1
    while high - low > 1:
        mid = (low + high) // 2
        got = read("landing (%s)" % (who(commits[mid][0]),), commits[mid][1])
        if is_error(got):
            return None, lines + ["the run at %s's landing did not answer"
                                  % (who(commits[mid][0]),)]
        if got == RED:
            high = mid
        else:
            low = mid
    again = read("again, landing (%s)" % (who(commits[high][0]),),
                 commits[high][1])
    before = (commits[high - 1][1], "again, landing (%s)" % (
        who(commits[high - 1][0]),)) if high > 0 else (base, "again, phase base")
    prior = read(before[1], before[0])
    if again != RED or prior == RED or is_error(prior):
        return None, lines + [
            "the second reading did not repeat the first (%s at %s's landing, "
            "%s before it), so a flaky or unanswered block names no task"
            % (again, who(commits[high][0]), prior)]
    if isinstance(commits[high][0], (tuple, list)):
        return None, lines + ["commit %s landed %s together, so no single task "
                              "turned the block red"
                              % (str(commits[high][1])[:12], who(commits[high][0]))]
    return high, lines + ["%s's landing %s is the first that holds the red"
                          % (commits[high][0], str(commits[high][1])[:12])]


# --- running one block at one commit ----------------------------------------------
def _clean_env():
    """This process's environment less the session's own variables, so a
    sweep run here reads no live session and no writer's marker, and with no
    bytecode written."""
    env = dict((k, v) for k, v in os.environ.items()
               if not (k.startswith("CLAUDE") or k.startswith("AUDIT_")))
    # Bytecode is written nowhere: the tree is one path moved between commits,
    # and a module cached for one commit is read in place of the source the
    # next commit holds when its size and second match.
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


def _git_out(where, args, timeout=120):
    """`(code, stdout)` of one git call, `(None, "")` when it could not run."""
    try:
        done = subprocess.run(["git", "-C", where] + list(args),
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              timeout=timeout)
    except (OSError, subprocess.SubprocessError):
        return None, ""
    return done.returncode, done.stdout.decode("utf-8", "replace")


def _root_key(git_root):
    """A short key of the repository, so one machine's probes of two
    repositories never sweep each other's trees."""
    return hashlib.sha1(os.path.realpath(git_root).encode("utf-8")
                        ).hexdigest()[:10]


def probe_tree(git_root, pid=None):
    """The directory one process's probe worktree of `git_root` lives under."""
    return os.path.join(tempfile.gettempdir(), "%s%s-%d" % (
        TREE_PREFIX, _root_key(git_root), os.getpid() if pid is None else pid))


def sweep_stale(git_root):
    """Remove every probe worktree of `git_root` whose process is gone - one
    killed before it closed its tree - and prune git's registrations of them;
    the removed directories, in name order."""
    lead = "%s%s-" % (TREE_PREFIX, _root_key(git_root))
    gone = []
    try:
        names = sorted(os.listdir(tempfile.gettempdir()))
    except OSError:
        names = []
    for name in names:
        if not name.startswith(lead):
            continue
        try:
            pid = int(name[len(lead):])
        except ValueError:
            continue
        if pid != os.getpid() and _locks.pid_alive(pid):
            continue
        shutil.rmtree(os.path.join(tempfile.gettempdir(), name),
                      ignore_errors=True)
        gone.append(name)
    if gone:
        _git(git_root, ["worktree", "prune"])
    return gone


def sweep_verdict(code, text, suite, cases):
    """`green`, `red` or `error: why` - the project's sweep's verdict on one
    block of `suite`, from its exit `code` and its output `text`: green when
    it exited 0 with every file it graded ok, red only when it exited 1 and
    reported one of `cases` (the block's red case ids) failing in `suite`, and
    an error for anything else - a crash, another case failing, no summary."""
    summary = _ro.sweep_summary(text)
    if summary is None:
        return "%s: the sweep printed no summary (exit %s)" % (ERROR, code)
    if code == 0 and summary["files"] and summary["ok"] == summary["files"]:
        return GREEN
    failing = _ro.sweep_failing_cases(text) or []
    seen = set(c.get("id") or c.get("label") for c in failing
               if c.get("script") == suite)
    if code == 1 and seen & set(cases):
        return RED
    return ("%s: the block failed without reporting %s failing (exit %s; "
            "reported %s) - a crash or another case, which names no task"
            % (ERROR, ", ".join(cases), code,
               ", ".join(sorted(str(x) for x in seen)) or "no case"))


def block_probe(git_root, project_rel, block, interpreter,
                timeout=PROBE_SECONDS, memo=None, deadline=None,
                clock=time.time):
    """`(probe, close)` - `probe(sha)` runs `block` (`{suite, label, cases}`,
    the suite project relative) at commit `sha` of the repository at
    `git_root` through the project's own sweep at that commit and reads `red`,
    `green`, `absent` or `error: why` (`sweep_verdict`); `close()` removes the
    one worktree the probes share. `project_rel` is the project's place under
    the checkout's top ("" at the top); `interpreter` the words that start the
    sweep.

    `memo` is `{sha: [reading]}`, kept by the caller so a run stopped part
    way resumes where it stopped: the k-th probe of a sha reads the k-th
    reading it holds, and only a reading past those runs (and is appended).
    `deadline`, a `clock()` moment, ends the probing: a probe past it reads an
    error rather than running."""
    suite, label = block["suite"], block["label"]
    memo = {} if memo is None else memo
    asked = {}
    box = {"dir": None}

    def tree():
        if box["dir"] is None:
            box["dir"] = probe_tree(git_root)
            os.makedirs(box["dir"], exist_ok=True)
        return os.path.join(box["dir"], "tree")

    def run(sha):
        if deadline is not None and clock() > deadline:
            return "%s: the tracing's time budget was spent" % (ERROR,)
        where = tree()
        if os.path.isdir(where):
            moved = _git(where, ["checkout", "-q", "--detach", "--force", sha])
        else:
            moved = _git(git_root, ["worktree", "add", "-q", "--detach", where,
                                    sha])
        if moved != 0:
            return "%s: the tree could not be moved to %s" % (ERROR, sha[:12])
        project = os.path.join(where, *[p for p in project_rel.split("/") if p])
        path = os.path.join(project, *suite.split("/"))
        try:
            with open(path, encoding="utf-8", errors="replace") as fh:
                rows = _staged_cases.stage_rows(fh.read())
        except (IOError, OSError):
            rows = None
        if not rows or label not in [lab for lab, _fn in rows]:
            return ABSENT
        sweep = os.path.join(project, *_collects.SWEEP_SCRIPT.split("/"))
        if not os.path.isfile(sweep):
            return "%s: the tree at %s holds no %s to run the block through" % (
                ERROR, sha[:12], _collects.SWEEP_SCRIPT)
        kwargs = {"stdout": subprocess.PIPE, "stderr": subprocess.STDOUT}
        kwargs.update(_proc_group.group_kwargs())
        try:
            proc = subprocess.Popen(
                list(interpreter) + [_collects.SWEEP_SCRIPT, suite, "--blocks",
                                     "%s=%s" % (suite, label)],
                cwd=project, env=_clean_env(), **kwargs)
        except (OSError, subprocess.SubprocessError) as exc:
            return "%s: the sweep could not run (%s)" % (
                ERROR, exc.__class__.__name__)
        try:
            raw, _err = proc.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            _proc_group.stop_and_drain(proc)
            return "%s: the sweep did not finish in %d s" % (ERROR, timeout)
        except BaseException:
            # A stop signal reaching the tracing tears the sweep's whole group
            # down before it surfaces, so no suite outlives the probe.
            _proc_group.stop_and_drain(proc)
            raise
        return sweep_verdict(proc.returncode, raw.decode("utf-8", "replace"),
                             suite, block.get("cases") or [])

    def probe(sha):
        k = asked.get(sha, 0)
        asked[sha] = k + 1
        held = memo.setdefault(sha, [])
        if k < len(held):
            return held[k]
        got = run(sha)
        if not str(got).endswith("time budget was spent"):
            held.append(got)
        return got

    def close():
        if box["dir"] is None:
            return
        shutil.rmtree(box["dir"], ignore_errors=True)
        _git(git_root, ["worktree", "prune"])
        box["dir"] = None
    return probe, close


# --- the phase's landings, and the tracing of every red block -------------------
def first_parent_line(git_root, base):
    """`(line, None)` - the commits of the phase branch's first-parent line in
    `base..HEAD`, oldest first - or `(None, why)` when git cannot list it."""
    code, text = _git_out(git_root, ["rev-list", "--first-parent", "--reverse",
                                     "%s..HEAD" % (base,)])
    if code is None:
        return None, "git rev-list could not be run"
    if code != 0:
        return None, ("git rev-list %s..HEAD failed, so the phase's landings "
                      "cannot be ordered" % (str(base)[:12],))
    return text.split(), None


def ordered_commits(git_root, base, tasks, line=None):
    """`(commits, left)` - `[(task id, sha)]` of the tasks whose recorded commit
    landed in `base..HEAD`, in the order of the phase branch's first-parent
    line, each at its landing: its own commit when that is on the line, else
    the first commit of the line holding it (the merge that brought it in). A
    landing several tasks share comes back once, its ids a tuple. `left` is
    one line for each recorded commit not landed there (a reset took it out,
    it was already in the base, or git does not know it) - never traced, and
    said. `(None, [why])` when git cannot list the line. `line` is
    `first_parent_line`'s, for a caller that already read it."""
    if line is None:
        line, why = first_parent_line(git_root, base)
        if line is None:
            return None, [why]
    place = dict((sha, i) for i, sha in enumerate(line))

    def holds(sha, at):
        return _git(git_root, ["merge-base", "--is-ancestor", sha, at]) == 0
    landed, left = {}, []
    for task in tasks or []:
        short = str(task.get("commit") or "")
        if not short:
            continue
        code, full = _git_out(git_root, ["rev-parse", "--verify", "--quiet",
                                         "%s^{commit}" % (short,)])
        full = full.strip()
        at = place.get(full) if code == 0 else None
        if at is None and code == 0 and full and line \
                and not holds(full, base) and holds(full, line[-1]):
            low, high = 0, len(line) - 1
            while low < high:
                mid = (low + high) // 2
                if holds(full, line[mid]):
                    high = mid
                else:
                    low = mid + 1
            at = low
        if at is None:
            left.append("%s's commit %s did not land in %s..HEAD, so it is not "
                        "run" % (task.get("id"), short[:12], str(base)[:12]))
            continue
        landed.setdefault(at, []).append(task.get("id"))
    return [(ids[0] if len(ids) == 1 else tuple(ids), line[at])
            for at, ids in sorted(landed.items())], left


# --- which landing first holds a suite's red, off the recorded runs ------------------
def suite_readings(rows, suite):
    """`[(commit, RED | GREEN)]` - what the recorded `rows` say of `suite` at a
    commit itself. A row whose tested tree was its HEAD (`tested_tree_clean`)
    says RED where a step names the suite failing and GREEN where a step that
    exited 0 is known to have run it (`step_runs_suite`); a row's base reading
    (`BASE_RED_KEY`) says RED at its `head` for a suite it holds `atBase` and
    GREEN for one it holds `introduced` - red at the task, measured green at
    that base. A task gate over uncommitted work says nothing of any commit."""
    out = []
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        state = row.get("testedState") if isinstance(
            row.get("testedState"), dict) else {}
        if state.get("head") and _evio.tested_tree_clean(state):
            for step in row.get("steps") or []:
                if not isinstance(step, dict):
                    continue
                if any(_wave.same_suite(named, suite)
                       for named in _evio.named_failing_suites([step])):
                    out.append((str(state["head"]), RED))
                elif step.get("exit") == 0 and _evio.step_runs_suite(step, suite):
                    out.append((str(state["head"]), GREEN))
        reading = row.get(_evio.BASE_RED_KEY)
        if not isinstance(reading, dict) or not reading.get("head"):
            continue
        for key, verdict in (("atBase", RED), ("introduced", GREEN)):
            if any(_wave.same_suite(str(named), suite)
                   for named in reading.get(key) or []):
                out.append((str(reading["head"]), verdict))
    return out


def red_landing(base, line, commits, readings):
    """`(verdict, landings)` - where on the phase's first-parent `line` (past
    `base`, the phase's fork point) a suite's red began, by `readings`
    (`suite_readings`) at commits of that line; `commits` are
    `ordered_commits`' landings.

    `at-phase-base` when a reading holds it red at `base` itself and none
    green there: the red came with the phase's fork point, and `landings` is
    empty. `introduced` when a red reading follows the last green one on the
    line: `landings` are the task landings after that green and up to the
    first red past it - one names the task whose landing turned it red,
    several are the ones the readings do not separate. So a landing is named
    only for a red no green reading contradicts at or after its commit: a red
    and a green at one commit, or a red a later green follows, is a reading
    that does not hold (a flaky timeout among the ways), and it places
    nothing. `unknown` when no reading holds it red, none holds it green, no
    red follows the last green, or no landing lies between them."""
    def place(commit):
        if _evio.same_head(commit, base):
            return -1
        for i, sha in enumerate(line or []):
            if _evio.same_head(commit, sha):
                return i
        return None
    placed = [(place(c), v) for c, v in readings or []]
    reds = sorted(p for p, v in placed if p is not None and v == RED)
    greens = [p for p, v in placed if p is not None and v == GREEN]
    if not reds:
        return "unknown", []
    if reds[0] == -1 and -1 not in greens:
        return "at-phase-base", []
    if not greens:
        return "unknown", []
    low = max(greens)
    after = [p for p in reds if p > low]
    if not after:
        return "unknown", []
    landed = [(ids, sha) for ids, sha in commits or []
              if place(sha) is not None and low < place(sha) <= after[0]]
    return ("introduced", landed) if landed else ("unknown", [])


def trace(blocks, base, commits, make_probe):
    """Each red block of `blocks` with `culprit` - `(task id, sha)` of the
    task that turned it red, or None - and `lines`, what its runs read.
    `make_probe(block)` answers `(probe, close)` (`block_probe`); the
    worktree it holds is closed after each block, a failure included."""
    out = []
    for block in blocks:
        probe, close = make_probe(block)
        try:
            index, lines = culprit(base, commits, probe)
        finally:
            close()
        out.append(dict(block, culprit=None if index is None else commits[index],
                        lines=lines))
    return out


def by_culprit(traced):
    """`[(task id, sha, [block])]` - the traced blocks grouped by the task each
    names, in the order its first block was met: one fix task per culprit,
    owning exactly its blocks."""
    out, at = [], {}
    for block in traced:
        tid, sha = block["culprit"]
        if tid not in at:
            at[tid] = len(out)
            out.append((tid, sha, []))
        out[at[tid]][2].append(block)
    return out


def owned_blocks(blocks):
    """`{suite: [label]}` of `blocks`, in the order met - what a fix task for
    them owes (`_manifest_vocab.FAILING_BLOCKS_KEY`)."""
    owed = {}
    for block in blocks:
        labels = owed.setdefault(block["suite"], [])
        if block["label"] not in labels:
            labels.append(block["label"])
    return owed


def fix_task(tid, sha, blocks, task, run_id):
    """`(title, files, description, owed)` of the one fix task for the red
    `blocks` traced to `tid` (its plan entry `task`, landed at `sha`). Its
    files are the culprit's declared files and each suite; its description
    names the culprit, each block, the cases red in it and the run that showed
    it, so the writer starts from the change that broke them; `owed` is
    `owned_blocks`' answer, what its gate owes of the run."""
    owed = owned_blocks(blocks)
    files = [str(f) for f in task.get("files") or []]
    files += [suite for suite in owed if suite not in files]
    named = ", ".join("%s of %s" % (b["label"], b["suite"]) for b in blocks)
    reds = "; ".join("%s of %s (cases %s)" % (b["label"], b["suite"],
                                              ", ".join(b["cases"]))
                     for b in blocks)
    runs = "; ".join("%s %s %s --blocks %s=%s" % (
        "python3", _collects.SWEEP_SCRIPT, suite, suite, ",".join(labels))
        for suite, labels in owed.items())
    description = (
        "Red at the phase gate (run %s): %s. Run alone at the phase's landings, "
        "each is first red at %s's landing %s, so that task's change turned it "
        "red. Read that change (git diff %s^1 %s), then make the blocks green again: "
        "correct the change if the cases describe what must hold, or the cases "
        "if the change is the intended behaviour. They run as: %s"
        % (run_id, reds, tid, sha[:12], sha[:12], sha[:12], runs))
    return FIX_TITLE % (named, tid), files, description, owed
