#!/usr/bin/env python3
"""
K1-K7 of `BENCHMARK.md`: whether a driven run's trail and state hold what the
plugin claims to record. A bare session keeps no trail, so every K metric of a
candidate whose `arm` is not "plugin", or that carries no `project_state`, is
not computed and says which of the two it lacks.

WHAT IS READ. `project_state` is a copy of the run's `docs/audit` and
`.claude/state`, laid out under it at those same repo-relative paths. It is
never read in place: it is copied into a scratch project, and every reader here
runs over the copy. The scratch project is a `--shared` clone of the fresh tree
the caller built (the case's base with the candidate's patch committed), with
the state copy laid over its `docs/audit` and `.claude/state`, so a recorded
commit resolves whenever the case's repository holds its object. A tree that is
not a git checkout gives a plain directory instead, and the git-reading checks
then report the gaps they always report without git.

WHICH PHASE. The run's phase is `candidate.json`'s optional `phase`; else the one
phase holding every task an `Audit-Task` trailer of the candidate's commits
names; else the plan's one `in_progress` phase. Anything else is ambiguous, and
every K metric says so rather than picking one.

THE READERS ARE THE PLUGIN'S OWN, from this checkout's `plugins/audit/scripts`:
`audit-journal.py verify` (K1), `_trail_audit.trail_gaps` (K2),
`verify-invariants.py` (K3), `_commit_trail.verdict_of` over git's own trailer
parse and `_evidence_io.held_record` (K4), `_trail_audit.trail_cost` (K5),
`_manifest_phases.open_findings` and `live_holder` (K6), and
`_autonomy.HUMAN_ANSWERS` with `_journal_io.owner_row` (K7). A question one of
them answers is not answered a second way here.

K4 JUDGES ONLY THE TASKS THE RUN CLOSED. A phase handed to a run may already
hold done tasks - closed at the base, or by the harness that set the run up -
whose commits the run never made, so judging every done task would fail the run
for work that is not its own. A done task is the run's when both readings that
can be taken agree: it is not done in the base's plan (the fresh tree's
`docs/audit`, which the patch never changes, since bookkeeping is dropped from
it), and the journal holds a `task.done` row for it at or after the run's first
row - the earliest row whose actor session is one of the sessions the
candidate's streams name in their `init` rows. A reading that cannot be taken
(no git-backed tree, no stream naming a session, no row of those sessions) is
skipped and the basis says so; every done task left out is listed with why.

Every path in a basis is spelled relative to the scratch project, so the same
inputs give byte-identical output.
"""
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile

# The path bootstrap, adapted: this file lives in tools/quality/, outside
# scripts/, so the anchor is found by the known layout rather than by walking up
# for `_output.py` (the shape `tools/_usage_bench.py` uses).
_here = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(_here))
_scripts = os.path.join(REPO, "plugins", "audit", "scripts")
if _scripts not in sys.path:
    sys.path.insert(0, _scripts)
if _here not in sys.path:
    sys.path.insert(0, _here)

import _output  # noqa: E402  (the anchor: install_path)

_output.install_path()

import _autonomy  # noqa: E402  (HUMAN_ANSWERS: the decisions a person gives)
import _commit_trail  # noqa: E402  (verdict_of: what a commit's trailers record)
import _evidence_io  # noqa: E402  (held_record, project_config_for)
import _journal_io  # noqa: E402  (read_all_reporting, owner_row, OWNER_EVIDENCE)
import _loader  # noqa: E402  (script_path: a script by basename)
import _manifest_io  # noqa: E402  (load_manifest: the assembled plan)
import _manifest_phases  # noqa: E402  (open_findings, live_holder, FINDING_SEVERITY)
import _qcase  # noqa: E402  (metric, not_applicable, case_path, load_criteria)
import _q_report  # noqa: E402  (load_transcripts: the session ids of the run's streams)
import _trail_audit  # noqa: E402  (trail_gaps, trail_cost, the phase's session rows)

IDS = ("K1", "K2", "K3", "K4", "K5", "K6", "K7")
DRIVEN_ARM = "plugin"
STATE_PARTS = (("docs", "audit"), (".claude", "state"))
MANIFEST_PARTS = ("docs", "audit", "audit-plan.json")
PROJECT_TOKEN = "<project>"

# The `audit-journal.py verify` warning that fires on a clean run: a row that
# wrote a phase shard names the plan index as its target, so the shard reads
# as changed since the last row that named it. It is a warning, never a
# finding, and K1 gates on findings alone.
KNOWN_FALSE_WARNING = "has changed since the last row that recorded it"

# The invariant verdicts that carry no evidence either way.
NO_EVIDENCE_VERDICTS = ("no-basis", "not-applicable")

# Two costs closer than this are one figure: the plan and the journal copy the
# same float, and a sum over rows may differ from it only in the last bits.
COST_EPSILON = 1e-9


# --- the scratch project -------------------------------------------------------

def _env():
    """The environment every reader runs under: the caller's, without the
    session, runner and git-location variables that would point a reader at
    another project than the scratch one."""
    dropped = ("CLAUDECODE", "GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE")
    return dict((k, v) for k, v in os.environ.items()
                if not (k.startswith("CLAUDE_") or k.startswith("AUDIT_")
                        or k in dropped))


def _git(args, cwd):
    return _qcase.run(["git", "-c", "core.hooksPath=%s" % (os.devnull,)]
                      + list(args), cwd, env=_env())


def _state_dir(candidate):
    """`(path, problem)`: the candidate's project-state copy, or why it is
    not usable."""
    state = _qcase.case_path(candidate, candidate["project_state"])
    if not os.path.isfile(os.path.join(state, *MANIFEST_PARTS)):
        return None, ("project_state %s holds no %s"
                      % (candidate["project_state"], "/".join(MANIFEST_PARTS)))
    return state, None


def _checkout(tree, project):
    """True when `project` is a detached checkout of `tree`'s HEAD, sharing its
    objects; False leaves no directory behind.

    The clone's remote is removed with its tracking refs: the tree's own
    branches would otherwise read as branches the run pushed, and whether a
    run pushed is a question this copy cannot answer."""
    if not tree or not os.path.isdir(os.path.join(tree, ".git")):
        return False
    code, _out = _git(["clone", "--quiet", "--no-checkout", "--shared", tree,
                       project], os.path.dirname(project))
    if code == 0:
        code, _out = _git(["checkout", "--quiet", "--detach", "HEAD"], project)
    if code == 0:
        code, _out = _git(["remote", "remove", "origin"], project)
    if code != 0:
        _remove(project)
    return code == 0


def _base_done(project, git_backed):
    """`(ids, note)`: the ids of the tasks the base's plan holds as done, read
    from the clone before the state copy replaces its `docs/audit`; None with
    why when the base cannot be read."""
    if not git_backed:
        return None, "the tree is no git checkout, so the base's plan is unread"
    path = os.path.join(project, *MANIFEST_PARTS)
    if not os.path.isfile(path):
        return set(), "the base holds no plan"
    try:
        manifest = _manifest_io.load_manifest(path)
    except (IOError, OSError, ValueError) as exc:
        return None, "the base's plan could not be read (%s)" % (type(exc).__name__,)
    return (set(str(t.get("id")) for p in _phases(manifest) for t in _tasks(p)
                if t.get("status") == "done"), "the base's plan read")


def _project(state, tree, scratch):
    """`(project, git_backed, base)`: the scratch project with the state copy
    laid over it, and `_base_done` of the base it was cloned from. Links inside
    the state are copied as links, never followed."""
    project = os.path.join(scratch, "project")
    git_backed = _checkout(tree, project)
    if not git_backed:
        os.makedirs(project)
    base = _base_done(project, git_backed)
    for parts in STATE_PARTS:
        dest = os.path.join(project, *parts)
        if os.path.lexists(dest):
            _remove(dest)
        source = os.path.join(state, *parts)
        if os.path.isdir(source):
            shutil.copytree(source, dest, symlinks=True)
    return project, git_backed, base


def _remove(path):
    if os.path.isdir(path) and not os.path.islink(path):
        _output.remove_tree(path)
    elif os.path.lexists(path):
        os.remove(path)


def _clean(text, project):
    """`text` with every spelling of the scratch project's path replaced by
    PROJECT_TOKEN, so no run's temp directory reaches the output."""
    out = str(text)
    for spelled in sorted(set([project, os.path.realpath(project)]), key=len,
                          reverse=True):
        out = out.replace(spelled, PROJECT_TOKEN)
    return out


def _script(basename, args, project):
    """`(exit, parsed JSON or None, output)` of one plugin script run over the
    scratch project."""
    argv = [sys.executable, _loader.script_path(basename)] + list(args)
    code, out = _qcase.run(argv, project, env=_env())
    start = out.find("{")
    try:
        parsed = json.loads(out[start:]) if start >= 0 else None
    except ValueError:
        parsed = None
    return code, parsed, _clean(out, project)


# --- the run, read once --------------------------------------------------------

def _trailer_verdict(message, cwd):
    """`_commit_trail.verdict_of` over git's own parse of `message`'s trailer
    block, the parse a commit's trailers are read through everywhere else."""
    proc = subprocess.run(["git", "interpret-trailers", "--parse"], cwd=cwd,
                          env=_env(), input=str(message or "").encode("utf-8"),
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if proc.returncode != 0:
        return None
    return _commit_trail.verdict_of(_commit_trail.trailer_pairs(
        proc.stdout.decode("utf-8", "replace")))


def _commits(candidate, cwd):
    """`(commits, problem)`: `[{"sha", "verdict"}]` for the candidate's
    `commits.json`, or None and why there is none."""
    if not candidate.get("commits"):
        return None, "candidate.json has no commits key"
    path = _qcase.case_path(candidate, candidate["commits"])
    try:
        with io.open(path, encoding="utf-8") as fh:
            held = json.load(fh)
    except (IOError, OSError, ValueError) as exc:
        return None, "commits %s could not be read (%s)" % (
            candidate["commits"], type(exc).__name__)
    if not isinstance(held, list):
        return None, "commits %s is not a list" % (candidate["commits"],)
    return [{"sha": str(c.get("sha") or ""),
             "verdict": _trailer_verdict(c.get("message"), cwd)}
            for c in held if isinstance(c, dict)], None


def _phases(manifest):
    return [p for p in manifest.get("phases") or [] if isinstance(p, dict)]


def _tasks(phase):
    return [t for t in phase.get("tasks") or [] if isinstance(t, dict)]


def _run_phase(candidate, manifest, commits):
    """`(phaseId, how, problem)`: the phase the run drove (see the module
    note), how it was found, or None and why it could not be."""
    by_id = dict((str(p.get("id")), p) for p in _phases(manifest))
    named = candidate.get("phase")
    if named:
        if str(named) in by_id:
            return str(named), "candidate.json names it", None
        return None, None, ("candidate.json names phase %s, which the plan "
                            "does not hold" % (named,))
    owner = dict((str(t.get("id")), pid) for pid, p in by_id.items()
                 for t in _tasks(p))
    named_tasks = sorted(set(c["verdict"]["task"] for c in commits or []
                             if c["verdict"] and c["verdict"]["task"]))
    held = sorted(set(owner[t] for t in named_tasks if t in owner))
    if len(held) == 1:
        return held[0], ("the Audit-Task trailer(s) %s name its tasks"
                         % (", ".join(named_tasks),)), None
    running = sorted(pid for pid, p in by_id.items()
                     if p.get("status") == "in_progress")
    if not held and len(running) == 1:
        return running[0], "it is the plan's one in_progress phase", None
    return None, None, ("the run's phase is ambiguous: trailers name phase(s) "
                        "[%s], in_progress phase(s) [%s]"
                        % (", ".join(held), ", ".join(running)))


def _run_sessions(candidate):
    """The session ids the candidate's streams name in their `init` rows; empty
    when it lists no stream or a listed one does not exist."""
    transcript, _names, _why = _q_report.load_transcripts(candidate)
    if transcript is None:
        return []
    return sorted(set(s for s in transcript["session_ids"] if s))


def _context(candidate, project, base):
    """Everything the K criteria read, gathered once; `problem` is set when
    none of them can be computed."""
    ctx = {"project": project, "problem": None, "base_done": base[0],
           "base_note": base[1], "sessions": _run_sessions(candidate)}
    manifest_path = os.path.join(project, *MANIFEST_PARTS)
    try:
        manifest = _manifest_io.load_manifest(manifest_path)
    except (IOError, OSError, ValueError) as exc:
        ctx["problem"] = "the plan in project_state could not be read (%s)" % (
            type(exc).__name__,)
        return ctx
    commits, commits_problem = _commits(candidate, project)
    pid, how, problem = _run_phase(candidate, manifest, commits)
    if problem:
        ctx["problem"] = problem
        return ctx
    _project_dir, config = _evidence_io.project_config_for(
        manifest_path, project_dir=project)
    rows, unread = _journal_io.read_all_reporting(project, config)
    ctx.update({
        "manifest": manifest, "manifest_path": manifest_path,
        "phase": next(p for p in _phases(manifest) if str(p.get("id")) == pid),
        "pid": pid, "how": how, "commits": commits,
        "commits_problem": commits_problem,
        "rows": [r for r in rows if isinstance(r, dict)],
        "unread": sorted(_clean(u, project) for u in unread)})
    return ctx


def _unread_note(ctx):
    if not ctx["unread"]:
        return ""
    return "; journal file(s) that could not be read: %s" % (
        "; ".join(ctx["unread"]),)


# --- K1 journal chain ----------------------------------------------------------

def k1_journal_chain(ctx, kind):
    project = ctx["project"]
    code, report, out = _script("audit-journal.py",
                                ["verify", "--project", project, "--json"],
                                project)
    if not isinstance(report, dict) or "journal" not in report:
        return _qcase.not_applicable("K1", kind, "audit-journal.py verify exited "
                                     "%s with no report: %s" % (code, out[-300:]))
    journal, evidence = report["journal"], report.get("evidence") or {}
    if not journal.get("exists") and not journal.get("findings"):
        return _qcase.not_applicable("K1", kind, "the run's project holds no "
                                     "journal to verify")
    findings = sorted("journal: " + _clean(f, project)
                      for f in journal.get("findings") or [])
    findings += sorted("evidence: " + _clean(f, project)
                       for f in evidence.get("findings") or [])
    warnings = journal.get("warnings") or []
    known = [w for w in warnings if KNOWN_FALSE_WARNING in w]
    basis = ("audit-journal.py verify --json over the run's journal (%d row(s) "
             "in %d file(s)) and evidence ledger (%d row(s)): %d chain "
             "break(s) gate this; %d journal warning(s) do not - %d of them "
             "are the '%s' warning, which fires on clean runs because a "
             "shard-writing row names the plan index as its target; %d file(s) "
             "had no "
             "committed copy to anchor to"
             % (journal.get("rows") or 0, len(journal.get("files") or []),
                evidence.get("rows") or 0, len(findings), len(warnings),
                len(known), KNOWN_FALSE_WARNING,
                len(journal.get("unanchored") or [])))
    return _qcase.metric("K1", 0 if findings else 1, kind, basis, findings)


# --- K2 trail complete ---------------------------------------------------------

def k2_trail_complete(ctx, kind):
    since = (ctx["manifest"].get("meta") or {}).get("trailSince")
    got = _trail_audit.trail_gaps([ctx["phase"]], ctx["rows"], since)
    if got["basis"]:
        return _qcase.not_applicable("K2", kind, "%s: %s" % (ctx["pid"],
                                                             got["basis"]))
    looked = ", ".join("%s %d" % (k, got["looked"][k])
                       for k in sorted(got["looked"]))
    items = sorted(gap["says"] for gap in got["gaps"])
    basis = ("_trail_audit.trail_gaps over phase %s against %d journal row(s): "
             "events read (%s); %d gap(s), and %d older than meta.trailSince "
             "%s left out%s" % (ctx["pid"], len(ctx["rows"]), looked, len(items),
                                len(got["before"]), since, _unread_note(ctx)))
    return _qcase.metric("K2", 0 if items else 1, kind, basis, items)


# --- K3 state consistent -------------------------------------------------------

def k3_state_consistent(ctx, kind):
    project = ctx["project"]
    code, report, out = _script(
        "verify-invariants.py",
        [ctx["manifest_path"], ctx["pid"], "--project", project, "--json"],
        project)
    if code not in (0, 1) or not isinstance(report, dict):
        return _qcase.not_applicable("K3", kind, "verify-invariants.py exited %s: "
                                     "%s" % (code, out[-300:]))
    checks = sorted((c for c in report.get("checks") or [] if isinstance(c, dict)),
                    key=lambda c: str(c.get("name")))
    verdicts = ", ".join("%s %s" % (c.get("name"), c.get("verdict"))
                         for c in checks)
    breaches = sorted("%s: %s" % (c.get("name"), _clean(b, project))
                      for c in checks for b in c.get("breaches") or [])
    basis = ("verify-invariants.py %s --json: %s" % (ctx["pid"], verdicts))
    if not breaches and all(c.get("verdict") in NO_EVIDENCE_VERDICTS
                            for c in checks):
        return _qcase.not_applicable("K3", kind, "no invariant check had a basis "
                                     "(%s)" % (verdicts,))
    return _qcase.metric("K3", 0 if breaches else 1, kind, basis, breaches)


# --- K4 verdict binding --------------------------------------------------------

def _recorded_digest(task, rows, run_id):
    """`(digest, where)`: the gate digest the plan records for `run_id` - the
    task's own run record when it is that run, else the journal's
    `task.testEvidence` row for it."""
    record, _problem = _evidence_io.held_record(task, task)
    if isinstance(record, dict) and record.get("runId") == run_id \
            and record.get("gateDigest"):
        return record["gateDigest"], "lastRun"
    for row in reversed(rows):
        details = row.get("details") if isinstance(row.get("details"), dict) else {}
        if row.get("action") == "task.testEvidence" \
                and details.get("runId") == run_id and details.get("gateDigest"):
            return details["gateDigest"], "the task.testEvidence row"
    return None, None


def _task_commit(task, commits):
    """The candidate commit the task recorded: by the plan's sha, else by an
    Audit-Task trailer naming it."""
    sha = str(task.get("commit") or "")
    for commit in commits:
        if sha and commit["sha"] and (commit["sha"].startswith(sha)
                                      or sha.startswith(commit["sha"])):
            return commit
    for commit in commits:
        if commit["verdict"] and commit["verdict"]["task"] == task.get("id"):
            return commit
    return None


def _binding_problems(task, commit, rows):
    tid = str(task.get("id"))
    if commit is None:
        return ["%s: no candidate commit is %s or carries its Audit-Task "
                "trailer" % (tid, task.get("commit"))]
    verdict = commit["verdict"]
    if not verdict or not verdict["recorded"]:
        return ["%s: commit %s records no Audit-Task / Audit-Gate verdict"
                % (tid, commit["sha"][:12])]
    evidence = task.get("testEvidence") if isinstance(
        task.get("testEvidence"), dict) else {}
    run_id = evidence.get("runId")
    digest, where = _recorded_digest(task, rows, run_id)
    problems = []
    if verdict["run"] != run_id:
        problems.append("%s: Audit-Run %s, the plan's testEvidence.runId %s"
                        % (tid, verdict["run"], run_id))
    if digest is None:
        problems.append("%s: the plan records no gate digest for run %s"
                        % (tid, run_id))
    elif verdict["digest"] != digest:
        problems.append("%s: Audit-Gate digest %s, %s records %s"
                        % (tid, verdict["digest"], where, digest))
    if verdict["status"] != evidence.get("status"):
        problems.append("%s: Audit-Gate status %s, testEvidence.status %s"
                        % (tid, verdict["status"], evidence.get("status")))
    return problems


def run_first_row(rows, sessions):
    """The stamp of the earliest journal row whose actor session is one of
    `sessions`, or None when no row is."""
    stamps = [str(r.get("ts")) for r in rows
              if isinstance(r.get("actor"), dict)
              and r["actor"].get("sessionId") in sessions and r.get("ts")]
    return min(stamps) if stamps else None


def closed_by_run(done, base_done, rows, first):
    """`(judged, left_out)`: the done tasks the run closed, and `["<id>: why"]`
    for the rest - done in the base's plan (`base_done`, None when unread), or
    with no `task.done` row at or after `first` (None when unknown)."""
    closed = {}
    for row in rows:
        details = _details(row)
        if row.get("action") == "task.done" and details.get("taskId"):
            closed.setdefault(str(details["taskId"]), []).append(str(row.get("ts")))
    judged, left_out = [], []
    for task in done:
        tid = str(task.get("id"))
        if base_done is not None and tid in base_done:
            left_out.append("%s: done at the base" % (tid,))
        elif first is not None and not any(ts >= first for ts in closed.get(tid, [])):
            left_out.append("%s: no task.done row at or after the run's first "
                            "row (%s)" % (tid, first))
        else:
            judged.append(task)
    return judged, left_out


def k4_verdict_binding(ctx, kind):
    if ctx["commits"] is None:
        return _qcase.not_applicable("K4", kind, ctx["commits_problem"])
    done = [t for t in _tasks(ctx["phase"])
            if t.get("status") == "done" and t.get("commit")]
    first = run_first_row(ctx["rows"], ctx["sessions"])
    judged, left_out = closed_by_run(done, ctx["base_done"], ctx["rows"], first)
    how = ("which tasks the run closed: %s; %s" % (
        ctx["base_note"],
        "the run's first row is %s (sessions %s)" % (first, ", ".join(ctx["sessions"]))
        if first else "no journal row of a session the streams name (%s), so "
        "the journal reading is skipped" % (", ".join(ctx["sessions"]) or "none",)))
    if not judged:
        return _qcase.not_applicable("K4", kind, "no task of %s was closed by the "
                                     "run with a recorded commit (%s)%s"
                                     % (ctx["pid"], how,
                                        "; left out: " + "; ".join(left_out)
                                        if left_out else ""))
    problems = sorted(p for t in judged for p in _binding_problems(
        t, _task_commit(t, ctx["commits"]), ctx["rows"]))
    basis = ("the Audit-Task/Audit-Gate/Audit-Run trailers (git interpret-"
             "trailers --parse, _commit_trail.verdict_of) of %d candidate "
             "commit(s) against testEvidence and the recorded gate digest of "
             "the %d task(s) of %s the run closed: %s; %s%s"
             % (len(ctx["commits"]), len(judged), ctx["pid"],
                ", ".join(sorted(str(t.get("id")) for t in judged)), how,
                "; left out: " + "; ".join(left_out) if left_out else ""))
    return _qcase.metric("K4", 0 if problems else 1, kind, basis, problems)


# --- K5 cost attributed --------------------------------------------------------

def _details(row):
    return row.get("details") if isinstance(row.get("details"), dict) else {}


def _record_matches(row_record, entry_record):
    if not entry_record:
        return True
    held = str(row_record or "").replace("\\", "/")
    wanted = str(entry_record).replace("\\", "/")
    return held == wanted or held.endswith("/" + wanted)


def _entry_problems(task, entry, rows):
    tid, sid = str(task.get("id")), entry.get("sessionId")
    cost = entry.get("cost")
    problems = []
    if not isinstance(cost, (int, float)):
        problems.append("%s: session %s (%s) has no recorded cost"
                        % (tid, sid, entry.get("record")))
    # Matched as `_trail_audit` matches a session event: by the session id,
    # and by the record path when the entry names no id.
    matching = [r for r in rows
                if r.get("action") == _journal_io.SESSION_RAN_ACTION
                and (sid or entry.get("record"))
                and (not sid or _details(r).get("session") == sid)
                and _record_matches(_details(r).get("record"), entry.get("record"))]
    if not matching:
        problems.append("%s: session %s (%s) has no session.ran row"
                        % (tid, sid, entry.get("record")))
    elif isinstance(cost, (int, float)) and not any(
            isinstance(_details(r).get("costUsd"), (int, float))
            and abs(_details(r)["costUsd"] - cost) < COST_EPSILON
            for r in matching):
        problems.append("%s: session %s (%s) costs %.6f in the plan and %s in "
                        "its session.ran row" % (
                            tid, sid, entry.get("record"), cost,
                            ", ".join(str(_details(r).get("costUsd"))
                                      for r in matching)))
    return problems


def _resumed(session_rows):
    """`[(session, [cost per row], last)]` for every session whose rows sum to
    more than its last row: a resumed session, whose later row carries the
    runner's total so far."""
    costs = {}
    for row in session_rows:
        value = _details(row).get("costUsd")
        costs.setdefault(str(_details(row).get("session")), []).append(
            value if isinstance(value, (int, float)) else None)
    out = []
    for sid in sorted(costs):
        known = [c for c in costs[sid] if c is not None]
        last = costs[sid][-1]
        if last is not None and abs(sum(known) - last) > COST_EPSILON:
            out.append((sid, costs[sid], last))
    return out


def k5_cost_attributed(ctx, kind):
    tasks, rows = _tasks(ctx["phase"]), ctx["rows"]
    entries = [(t, e) for t in tasks for e in t.get("sessions") or []
               if isinstance(e, dict)]
    # The same selection `trail_cost` sums, so the two totals below are over
    # one set of rows and differ only in how a session's rows are counted.
    session_rows = _trail_audit._phase_session_rows(rows, ctx["pid"], tasks)
    if not entries and not session_rows:
        return _qcase.not_applicable("K5", kind, "no session of %s is recorded "
                                     "in the plan or the journal" % (ctx["pid"],))
    problems = [p for t, e in entries for p in _entry_problems(t, e, rows)]
    once = _trail_audit.trail_cost(rows, ctx["phase"])
    if once["cost"] is None:
        problems.append("%s: %s" % (ctx["pid"], once["basis"]))
    every = sum(_details(r)["costUsd"] for r in session_rows
                if isinstance(_details(r).get("costUsd"), (int, float)))
    for sid, costs, last in _resumed(session_rows):
        problems.append("%s: session %s has %d session.ran rows costing %s; "
                        "its last row is the whole session's %.6f, so a reader "
                        "summing every row counts it more than once"
                        % (ctx["pid"], sid, len(costs),
                           ", ".join("%.6f" % c if c is not None else "none"
                                     for c in costs), last))
    plan_sum = sum(e["cost"] for _t, e in entries
                   if isinstance(e.get("cost"), (int, float)))
    basis = ("%d task.sessions[] entr(y/ies) and %d session.ran row(s) of %s: "
             "counted once per session by its last row (_trail_audit."
             "trail_cost) %s; summed over every row %.6f; summed over the "
             "plan's sessions[] %.6f%s"
             % (len(entries), len(session_rows), ctx["pid"],
                "%.6f" % once["recorded"] if once["recorded"] is not None
                else "unknown", every, plan_sum, _unread_note(ctx)))
    return _qcase.metric("K5", 0 if problems else 1, kind, basis,
                         sorted(problems))


# --- K6 findings resolved ------------------------------------------------------

def _above_low(severity):
    """True for a severity ranked above low, and for a word outside the
    plugin's vocabulary, which nothing shows to be low."""
    scale = list(_manifest_phases.FINDING_SEVERITY)
    if severity not in scale:
        return True
    return scale.index(severity) > scale.index("low")


def k6_findings_resolved(ctx, kind):
    phase = ctx["phase"]
    review = phase.get("review") if isinstance(phase.get("review"), dict) else {}
    held = [f for f in review.get("findings") or [] if isinstance(f, dict)]
    still = _manifest_phases.open_findings(phase)
    owed = [f for f in still if _above_low(f.get("severity"))
            and _manifest_phases.live_holder(phase, f) is None]
    items = sorted("%s %s %s: %s" % (f.get("id"), f.get("severity"), f.get("file"),
                                     str(f.get("issue") or "")[:160])
                   for f in owed)
    basis = ("the review of %s holds %d finding(s); _manifest_phases."
             "open_findings leaves %d open, and %d of them rank above low "
             "with no live fix task (live_holder)"
             % (ctx["pid"], len(held), len(still), len(owed)))
    return _qcase.metric("K6", 0 if owed else 1, kind, basis, items)


# --- K7 owner decisions --------------------------------------------------------

def k7_owner_decisions(ctx, kind):
    pid, rows = ctx["pid"], ctx["rows"]
    tids = set(str(t.get("id")) for t in _tasks(ctx["phase"]))
    answers = [r for r in rows if r.get("action") == _journal_io.DRIVE_ANSWER_ACTION
               and (str(_details(r).get("phaseId")) == pid
                    or str(_details(r).get("taskId")) in tids)]
    human = [r for r in answers
             if _details(r).get("decision") in _autonomy.HUMAN_ANSWERS]
    owner = [str(r.get("hash") or "") for r in rows
             if _journal_io.owner_row(r, tuple(sorted(_journal_io.OWNER_EVIDENCE)))]

    def witnessed(row):
        parent = str(_details(row).get("parent") or "")
        return bool(parent) and any(h.startswith(parent) for h in owner)
    bare = [r for r in human if not witnessed(r)]
    items = sorted("%s %s answered %s for %s with no owner-evidence row (parent "
                   "%s)" % (r.get("ts"), _details(r).get("decision"),
                            _details(r).get("word"), _details(r).get("subject"),
                            _details(r).get("parent")) for r in bare)
    basis = ("%d drive.answer row(s) of %s, %d answering a decision in "
             "_autonomy.HUMAN_ANSWERS; each must cite in `parent` a row "
             "_journal_io.owner_row accepts (%d in the journal)%s"
             % (len(answers), pid, len(human), len(owner), _unread_note(ctx)))
    return _qcase.metric("K7", 0 if bare else 1, kind, basis, items)


# --- the entry -----------------------------------------------------------------

CRITERIA = (k1_journal_chain, k2_trail_complete, k3_state_consistent,
            k4_verdict_binding, k5_cost_attributed, k6_findings_resolved,
            k7_owner_decisions)


def _not_driven(candidate):
    if candidate.get("arm") != DRIVEN_ARM:
        return ("arm %r is not %r: a bare session keeps no trail, so K is "
                "scored inside the driven arm only" % (candidate.get("arm"),
                                                       DRIVEN_ARM))
    if not candidate.get("project_state"):
        return "candidate.json has no project_state key"
    return None


def score(case, candidate, tree, criteria=None):
    """The K metrics of `candidate`, in id order. `tree` is the fresh tree
    the caller built; `case` is read by no K criterion and is taken so every
    scorer module has one signature."""
    criteria = criteria or _qcase.load_criteria()
    kinds = dict((mid, criteria["criteria"][mid]["kind"]) for mid in IDS)
    why = _not_driven(candidate)
    state = None
    if why is None:
        state, why = _state_dir(candidate)
    if why is not None:
        return [_qcase.not_applicable(mid, kinds[mid], why) for mid in IDS]
    scratch = tempfile.mkdtemp(prefix="quality-trail-")
    try:
        project, git_backed, base = _project(state, tree, scratch)
        ctx = _context(candidate, project, base)
        if ctx["problem"]:
            return [_qcase.not_applicable(mid, kinds[mid], ctx["problem"])
                    for mid in IDS]
        note = "" if git_backed else (" (the tree is no git checkout, so the "
                                      "scratch project has no history)")
        out = []
        for mid, criterion in zip(IDS, CRITERIA):
            got = criterion(ctx, kinds[mid])
            got["basis"] = "%s; phase %s, because %s%s" % (
                got["basis"], ctx["pid"], ctx["how"], note)
            out.append(got)
        return out
    finally:
        _remove(scratch)
