#!/usr/bin/env python3
"""
The cases for `tools/quality/_q_trail.py` - K1-K7 of `BENCHMARK.md`, the trail
and state a driven run leaves.

THE FIXTURE IS BUILT HERE, NOT COMMITTED. A case repository holds a base commit
and the run's task commit on a side branch, so the commit the plan records
resolves through the fresh tree's shared objects the way a real run's does. The
plan is written by the plugin's own `audit-task.py` (`add-phase`, `add`) and
then given the fields a finished driven task carries. The journal is one file
chained with the plugin's own `_journal_io.row_hash` and `genesis_prev`, with
fixed stamps, so the rows do not depend on the process that writes them. Each
failing candidate is the good state with one fact changed:

  K1, K2  a session.ran row deleted from the middle of the file
  K3      the task commit stages a file the task does not declare
  K4      the commit's Audit-Run names another run than testEvidence; and
          a task done before the run - its `task.done` row earlier than the
          run's first row - which K4 leaves out, beside its twin closed after
          that row, which K4 judges
  K5      a resumed writer session whose second row carries the cumulative
          cost; and a session entry with no cost
  K6      an open med finding with no fix task
  K7      a drive.answer to a human decision citing no owner-evidence row

The good state carries the branches a pass depends on: a high finding held by
a live fix task, a med finding fixed, a low one open, and a human decision
answered through an owner-prompt row.

Exit codes (as a command): 0 selftest pass - 1 selftest fail - 2 usage error.
"""
import copy
import json
import os
import shutil
import subprocess
import sys
import tempfile

import _harness                                    # sets sys.path for scripts/ + hooks/
from _output import safe_stdio                     # noqa: E402
import _journal_io                                 # noqa: E402
import _loader                                     # noqa: E402

_QUALITY = os.path.join(_harness.TOOLS_DIR, "quality")
if _QUALITY not in sys.path:
    sys.path.insert(0, _QUALITY)

import _qcase                                      # noqa: E402
import _q_trail as M                               # noqa: E402

PHASE, TASK, FIX_TASK = "P1", "P1.1", "P1.2"
RUN, OTHER_RUN = "2027-01-01T09:50:00Z.run001", "2027-01-01T09:40:00Z.run000"
DIGEST = "sha256:" + "a" * 64
WRITER = "aaaaaaaa-0000-4000-8000-000000000001"
REVIEWER = "aaaaaaaa-0000-4000-8000-000000000002"
RECORDS = (".claude/state/sessions/drive/P1.1.0.jsonl",
           ".claude/state/sessions/drive/P1.1.reviewer.0.jsonl",
           ".claude/state/sessions/drive/P1.1.1.jsonl")
JOURNAL_NAME = "2027-01.trailfixture.jsonl"
HUMAN_DECISION = "high-risk"
STALE_STATE = "sha256:" + "0" * 64
# The session the `pre_done` candidates' stream names; the journal rows it
# writes mark where the run began.
RUN_SESSION = "bbbbbbbb-0000-4000-8000-000000000003"
PRE_TASK = "P1.3"


def _write_json(path, data):
    parent = os.path.dirname(path)
    if parent and not os.path.isdir(parent):
        os.makedirs(parent)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(data, fh, indent=2, sort_keys=True)


def _env():
    return dict((k, v) for k, v in os.environ.items()
                if not (k.startswith("CLAUDE_") or k.startswith("AUDIT_")))


# --- the case repository -------------------------------------------------------

def _repo(root):
    """`{"repo", "base", "run", "wide"}`: a repository whose base holds two
    source files, with the run's task commit on branch `run` (the declared
    file only) and a wider one on branch `wide` (an undeclared file too)."""
    repo = os.path.join(root, "repo")
    os.makedirs(os.path.join(repo, "src"))
    _harness.git(None, "init", "-q", repo)
    for name in ("mod.py", "other.py"):
        with open(os.path.join(repo, "src", name), "w") as fh:
            fh.write("x = 1\n")
    _harness.git(repo, "add", "src")
    _harness.git(repo, "commit", "-q", "-m", "base")
    base = _harness.git(repo, "rev-parse", "HEAD").strip()
    shas = {"repo": repo, "base": base}
    for branch, names in (("run", ("mod.py",)), ("wide", ("mod.py", "other.py"))):
        _harness.git(repo, "checkout", "-q", "-b", branch, base)
        for name in names:
            with open(os.path.join(repo, "src", name), "w") as fh:
                fh.write("x = 2\n")
        _harness.git(repo, "commit", "-q", "-am", "feat(%s): the change" % TASK)
        shas[branch] = _harness.git(repo, "rev-parse", "HEAD").strip()
    _harness.git(repo, "checkout", "-q", "main")
    return shas


# --- the plan --------------------------------------------------------------------

def _audit_task(cwd, args):
    proc = subprocess.run([sys.executable, _loader.script_path("audit-task.py")]
                          + list(args), cwd=cwd, env=_env(),
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    if proc.returncode != 0:
        raise RuntimeError("audit-task.py %s: %s" % (
            args[0], proc.stdout.decode("utf-8", "replace")[-600:]))


def _base_plan(root):
    """The plan `audit-task.py` writes for one phase of two tasks."""
    where = os.path.join(root, "planner")
    os.makedirs(where)
    _harness.git(None, "init", "-q", where)
    _audit_task(where, ["add-phase", "Trail fixture", "--id", PHASE,
                        "--outcome", "one task", "--description", "fixture",
                        "--gate", "python3 -c pass"])
    for title in ("Change the module", "Fix the high finding"):
        _audit_task(where, ["add", title, "--phase", PHASE, "--model", "opus",
                            "--risk", "med", "--files", "src/mod.py",
                            "--description", title, "--tests-mode",
                            "gate-only", "--no-skill-proposal"])
    with open(os.path.join(where, "docs", "audit", "audit-plan.json"),
              encoding="utf-8") as fh:
        return json.load(fh)


def _session(sid, record, cost):
    return {"role": "writer" if sid == WRITER else "reviewer", "sessionId": sid,
            "record": record, "cost": cost, "startedAt": "2027-01-01T09:00:00Z"}


def _plan(base_plan, shas, flags):
    plan = copy.deepcopy(base_plan)
    phase = plan["phases"][0]
    phase.update({"status": "in_progress", "branch": "audit/p1-trail",
                  "baseRef": shas["base"]})
    task, fix = phase["tasks"]
    sessions = [_session(WRITER, RECORDS[0], None if "no_cost" in flags else 1.5),
                _session(REVIEWER, RECORDS[1], 0.25)]
    if "resumed" in flags:
        sessions.append(_session(WRITER, RECORDS[2], 2.0))
    task.update({"status": "done", "startedAt": "2027-01-01T09:00:00Z",
                 "completedAt": "2027-01-01T10:00:00Z",
                 "commit": shas["wide" if "wide" in flags else "run"][:12],
                 "testEvidence": {"runId": RUN, "status": "passed",
                                  "at": "2027-01-01T09:50:00Z"},
                 "sessions": sessions})
    findings = [
        {"id": "P1-R1", "severity": "low", "file": "src/mod.py:1",
         "issue": "a low finding left open"},
        {"id": "P1-R2", "severity": "med", "file": "src/mod.py:1",
         "issue": "a med finding fixed", "status": "fixed",
         "commit": shas["run"][:12], "resolution": "fixed"},
        {"id": "P1-R3", "severity": "high", "file": "src/mod.py:1",
         "issue": "a high finding its fix task holds", "fixTask": fix["id"]}]
    if "open_med" in flags:
        findings.append({"id": "P1-R4", "severity": "med", "file": "src/mod.py:1",
                         "issue": "a med finding nobody fixes"})
    phase["review"]["findings"] = findings
    if "pre_done" in flags:
        # A task the harness closed before the run began, at a commit the run
        # never made.
        pre = copy.deepcopy(task)
        pre.update({"id": PRE_TASK, "commit": shas["base"][:12], "sessions": [],
                    "completedAt": "2027-01-01T08:30:00Z"})
        phase["tasks"].append(pre)
    return plan


# --- the journal -----------------------------------------------------------------

def _row(action, ts, details, via="cli", kind="session", target="",
         state=None, session=None):
    return {"v": 2, "ts": ts, "action": action, "target": target,
            "summary": action, "stateHash": state, "details": details,
            "actor": {"author": None, "sessionId": session, "via": via,
                      "kind": kind}}


def _chained(rows):
    """`rows` with `prev` and `hash` set by the plugin's own chain rule."""
    prev = _journal_io.genesis_prev(JOURNAL_NAME)
    for row in rows:
        row["prev"] = prev
        row["hash"] = _journal_io.row_hash(row)
        prev = row["hash"]
    return rows


def _journal(flags):
    ids = {"phaseId": PHASE, "taskId": TASK}
    # A row naming the plan with bytes it no longer has: the journal's
    # "changed since the last row that recorded it" warning, which a clean
    # driven run also raises and K1 must not count.
    rows = [_row("task.note", "2027-01-01T09:05:00Z", dict(ids),
                 target="docs/audit/audit-plan.json", state=STALE_STATE),
            _row("session.ran", "2027-01-01T09:10:00Z", dict(
                ids, session=WRITER, record=RECORDS[0], role="writer",
                costUsd=1.5), via="event"),
            _row("session.ran", "2027-01-01T09:20:00Z", dict(
                ids, session=REVIEWER, record=RECORDS[1], role="reviewer",
                costUsd=0.25), via="event")]
    if "resumed" in flags:
        rows.append(_row("session.ran", "2027-01-01T09:30:00Z", dict(
            ids, session=WRITER, record=RECORDS[2], role="writer",
            costUsd=2.0, resumed=WRITER), via="event"))
    rows.append(_row("task.testEvidence", "2027-01-01T09:50:00Z", dict(
        ids, runId=RUN, gateDigest=DIGEST, status="passed"), via="evidence"))
    stop = {"decision": HUMAN_DECISION, "subject": TASK}
    rows.append(_row("drive.stop", "2027-01-01T09:55:00Z", dict(ids, **stop)))
    _chained(rows)
    rows.append(_row("owner.prompt", "2027-01-01T09:56:00Z", dict(
        stop, phaseId=PHASE, word="commit", parent=rows[-1]["hash"][:16]),
        via="owner-prompt", kind="owner"))
    _chained(rows)
    parent = None if "bare_answer" in flags else rows[-1]["hash"][:16]
    rows.append(_row("drive.answer", "2027-01-01T09:57:00Z", dict(
        ids, word="commit", parent=parent, **stop)))
    _chained(rows)
    if "drop_row" in flags:
        rows = [r for r in rows if r["details"].get("session") != REVIEWER]
    if "pre_done" in flags:
        for row in rows:
            row["actor"]["sessionId"] = RUN_SESSION
        rows.append(_row("task.done", "2027-01-01T09:58:00Z",
                         {"phaseId": PHASE, "taskId": TASK}, session=RUN_SESSION))
        closed = "2027-01-01T09:59:00Z" if "late" in flags else "2027-01-01T08:30:00Z"
        rows.append(_row("task.done", closed, {"phaseId": PHASE, "taskId": PRE_TASK}))
        rows.sort(key=lambda r: r["ts"])
        _chained(rows)
    return rows


# --- a candidate -----------------------------------------------------------------

def _message(run_id):
    return ("feat(%s): the change\n\nclaims:\n- the change is made\n\n"
            "Audit-Task: %s\nAudit-Gate: passed %s\nAudit-Run: %s\n"
            % (TASK, TASK, DIGEST, run_id))


def _candidate(root, name, fx, flags=(), arm="plugin", state=True):
    """A candidate directory for the good state with `flags` applied."""
    flags = set(flags)
    cand = os.path.join(root, name)
    os.makedirs(cand)
    record = {"case": "trail", "arm": arm, "draw": 1, "patch": "candidate.patch",
              "commits": "commits.json"}
    if state:
        record["project_state"] = "state"
        audit = os.path.join(cand, "state", "docs", "audit")
        if "no_plan" not in flags:
            _write_json(os.path.join(audit, "audit-plan.json"),
                        _plan(fx["plan"], fx["shas"], flags))
        journal = os.path.join(audit, "journal")
        os.makedirs(journal)
        with open(os.path.join(journal, JOURNAL_NAME), "w", encoding="utf-8",
                  newline="\n") as fh:
            for row in _journal(flags):
                fh.write(_journal_io.canonical(row) + "\n")
        os.makedirs(os.path.join(cand, "state", ".claude", "state"))
    sha = fx["shas"]["wide" if "wide" in flags else "run"]
    _write_json(os.path.join(cand, "commits.json"), [
        {"sha": sha, "message": _message(OTHER_RUN if "other_run" in flags
                                         else RUN)}])
    shutil.copy(fx["patch"], os.path.join(cand, "candidate.patch"))
    if "pre_done" in flags:
        record["transcripts"] = ["stream.jsonl"]
        with open(os.path.join(cand, "stream.jsonl"), "w", encoding="utf-8",
                  newline="\n") as fh:
            fh.write(json.dumps({"type": "system", "subtype": "init",
                                 "cwd": "/work/run", "session_id": RUN_SESSION})
                     + "\n")
    _write_json(os.path.join(cand, "candidate.json"), record)
    return _qcase.load_candidate(cand)


def _by_id(metrics):
    return dict((m["metric"], m) for m in metrics)


def _values(metrics):
    return dict((m["metric"], m["value"]) for m in metrics)


def _fixture(root):
    shas = _repo(root)
    patch = os.path.join(root, "run.patch")
    with open(patch, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(_harness.git(shas["repo"], "diff", "--binary", shas["base"],
                              shas["run"]))
    case_dir = os.path.join(root, "case")
    _write_json(os.path.join(case_dir, "case.json"), {
        "id": "trail", "repo": shas["repo"], "base": shas["base"],
        "task": "task.md", "files": ["src/mod.py"],
        "reference": {"commit": shas["run"]}})
    case = _qcase.load_case(case_dir)
    os.makedirs(os.path.join(root, "tree-root"))
    tree, problem = _qcase.fresh_tree(case, patch,
                                      scratch=os.path.join(root, "tree-root"))
    if problem:
        raise RuntimeError("fresh tree: %s" % (problem,))
    return {"shas": shas, "patch": patch, "case": case, "tree": tree,
            "plan": _base_plan(root)}


# --- the cases -------------------------------------------------------------------

def _cases(check):
    root = tempfile.mkdtemp(prefix="q-trail-")
    try:
        _body(check, root)
    finally:
        _harness.remove_tree(root)


def _body(check, root):
    fx = _fixture(root)
    criteria = _qcase.load_criteria()

    def score(name, flags=(), **kw):
        return M.score(fx["case"], _candidate(root, name, fx, flags, **kw),
                       fx["tree"], criteria)

    good = score("good")
    got = _values(good)
    for mid in M.IDS:
        check("%sp the good driven state passes %s" % (mid.lower(), mid),
              got.get(mid) == 1, json.dumps(_by_id(good).get(mid))[:600])
    check("kids every K criterion is emitted once, in id order, with its "
          "criteria.json kind",
          [m["metric"] for m in good] == list(M.IDS)
          and all(m["kind"] == criteria["criteria"][m["metric"]]["kind"]
                  for m in good), [m["metric"] for m in good])
    again = score("good-again")
    check("kdet the same inputs score byte-identical JSON, with no scratch path "
          "in any basis",
          json.dumps(good, sort_keys=True) == json.dumps(again, sort_keys=True)
          and root not in json.dumps(good)
          and os.path.realpath(root) not in json.dumps(good))
    real = os.path.realpath(root)
    check("kcln every spelling of the scratch project's path reads as the "
          "token, so a reader's message naming a file is the same on every run",
          M._clean("%s/a and %s/b" % (root, real), root)
          == "%s/a and %s/b" % (M.PROJECT_TOKEN, M.PROJECT_TOKEN),
          M._clean("%s/a and %s/b" % (root, real), root))
    k1, k6, k7 = _by_id(good)["K1"], _by_id(good)["K6"], _by_id(good)["K7"]
    check("k1w the good state raises the known clean-run warning, and K1 passes "
          "over it", "1 of them are the '%s' warning" % (M.KNOWN_FALSE_WARNING,) in k1["basis"] and k1["value"] == 1,
          k1["basis"])
    check("k6h the good state's high finding counts as held by its live fix "
          "task, not as owed",
          "leaves 2 open" in k6["basis"] and "0 of them" in k6["basis"],
          k6["basis"])
    check("k7h the good state's human decision was read and found witnessed",
          "1 answering a decision" in k7["basis"] and not k7["items"],
          k7["basis"])

    dropped = _by_id(score("drop-row", ["drop_row"]))
    check("k1f a session.ran row deleted from the middle of the journal breaks "
          "the chain", dropped["K1"]["value"] == 0 and dropped["K1"]["items"],
          json.dumps(dropped["K1"])[:600])
    check("k2f ...and leaves the reviewer session with no row: a trail gap",
          dropped["K2"]["value"] == 0
          and any(REVIEWER in i for i in dropped["K2"]["items"]),
          json.dumps(dropped["K2"])[:600])

    wide = _by_id(score("wide", ["wide"]))
    check("k3f a task commit staging an undeclared file is an invariant breach",
          wide["K3"]["value"] == 0
          and any("src/other.py" in i for i in wide["K3"]["items"]),
          json.dumps(wide["K3"])[:600])

    other = _by_id(score("other-run", ["other_run"]))
    check("k4f an Audit-Run naming another run than testEvidence unbinds the "
          "verdict",
          other["K4"]["value"] == 0
          and any(OTHER_RUN in i and RUN in i for i in other["K4"]["items"]),
          json.dumps(other["K4"])[:600])

    pre = _by_id(score("pre-done", ["pre_done"]))["K4"]
    check("k4b a task done before the run began - its task.done row earlier "
          "than the run's first row, at a commit the run never made - is left "
          "out of K4 and listed, so K4 judges only the task the run closed",
          pre["value"] == 1 and not pre["items"]
          and "closed: %s;" % (TASK,) in pre["basis"]
          and "left out: %s: no task.done row at or after the run's first row "
          "(2027-01-01T09:05:00Z)" % (PRE_TASK,) in pre["basis"],
          json.dumps(pre)[:900])
    late = _by_id(score("pre-done-late", ["pre_done", "late"]))["K4"]
    check("k4c ...its twin, closed after the run's first row, is the run's: K4 "
          "judges it and fails on the commit the run never made",
          late["value"] == 0
          and any(i.startswith(PRE_TASK + ": no candidate commit is")
                  for i in late["items"]), json.dumps(late)[:900])
    judged, left = M.closed_by_run(
        [{"id": "A"}, {"id": "B"}, {"id": "C"}], set(["A"]),
        [{"action": "task.done", "ts": "2027-01-01T10:00:00Z",
          "details": {"taskId": "A"}},
         {"action": "task.done", "ts": "2027-01-01T08:00:00Z",
          "details": {"taskId": "B"}},
         {"action": "task.done", "ts": "2027-01-01T10:00:00Z",
          "details": {"taskId": "C"}}], "2027-01-01T09:00:00Z")
    check("k4d closed_by_run leaves out a task done in the base's plan even with "
          "a later task.done row, and one closed before the run's first row; "
          "with neither reading available it judges every done task",
          [t["id"] for t in judged] == ["C"]
          and left == ["A: done at the base", "B: no task.done row at or after "
                       "the run's first row (2027-01-01T09:00:00Z)"]
          and len(M.closed_by_run([{"id": "A"}], None, [], None)[0]) == 1,
          (judged, left))

    resumed = _by_id(score("resumed", ["resumed"]))
    check("k5r a resumed session whose rows sum past its last row fails K5 and "
          "names the session, with both totals in the basis",
          resumed["K5"]["value"] == 0
          and any(WRITER in i for i in resumed["K5"]["items"])
          and "last row (_trail_audit.trail_cost) 2.250000" in resumed["K5"]["basis"]
          and "every row 3.750000" in resumed["K5"]["basis"],
          json.dumps(resumed["K5"])[:700])
    no_cost = _by_id(score("no-cost", ["no_cost"]))
    check("k5c a session entry with no recorded cost fails K5",
          no_cost["K5"]["value"] == 0
          and any("has no recorded cost" in i for i in no_cost["K5"]["items"]),
          json.dumps(no_cost["K5"])[:600])

    open_med = _by_id(score("open-med", ["open_med"]))
    check("k6f an open med finding with no fix task fails K6 and is listed",
          open_med["K6"]["value"] == 0
          and [i.split()[0] for i in open_med["K6"]["items"]] == ["P1-R4"],
          json.dumps(open_med["K6"])[:600])

    bare = _by_id(score("bare-answer", ["bare_answer"]))
    check("k7f a human decision answered with no owner-evidence row fails K7",
          bare["K7"]["value"] == 0
          and any(HUMAN_DECISION in i for i in bare["K7"]["items"]),
          json.dumps(bare["K7"])[:600])

    # Each failing state moves its own criteria and leaves the others where
    # the good state has them, so a failure is not a side effect of the
    # fixture breaking as a whole.
    moved = {"drop-row": ({"K1", "K2", "K5"}, dropped),
             "wide": ({"K3"}, wide), "other-run": ({"K4"}, other),
             "resumed": ({"K5"}, resumed), "no-cost": ({"K5"}, no_cost),
             "open-med": ({"K6"}, open_med), "bare-answer": ({"K7"}, bare)}
    stray = dict((name, sorted(mid for mid in M.IDS if mid not in want
                               and held[mid]["value"] != got[mid]))
                 for name, (want, held) in moved.items())
    check("kiso every failing state changes only the criteria it targets",
          not any(stray.values()), stray)

    for label, name, kw, needle in (
            ("knab", "bare-arm", {"arm": "bare"}, "bare session keeps no trail"),
            ("knas", "no-state", {"state": False}, "no project_state key"),
            ("knap", "no-plan", {"flags": ["no_plan"]}, "holds no docs/audit")):
        flags = kw.pop("flags", ())
        metrics = score(name, flags, **kw)
        check("%s %s: every K metric is not computed and says why"
              % (label, name),
              [m["metric"] for m in metrics] == list(M.IDS)
              and all(m["value"] is None and needle in m["basis"]
                      for m in metrics), json.dumps(metrics[0])[:400])


def _selftest():
    return _harness.run(_cases)


if __name__ == "__main__":
    safe_stdio()
    if "--selftest" in sys.argv[1:]:
        raise SystemExit(_selftest())
    sys.stderr.write("usage: test__q_trail.py --selftest\n")
    raise SystemExit(2)
