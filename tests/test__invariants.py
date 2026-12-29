#!/usr/bin/env python3
"""
The cases for `_invariants.py` — the post-hoc reader of the orchestrator's rules.

Every case here runs against a REAL git repository built in a temp directory, not
against a fake `git` that returns what the assertion wants. That is deliberate and
it is the whole reason this file is long: the module's claims are claims about what
git records, and a fake would encode the assumption rather than the behaviour. The
fixtures build a phase branch, commit two tasks the way `execute-task.md` step 4c
says to, and then break exactly one thing per case.

WHAT EACH CASE HAD TO PROVE, and why the pairs exist. A check that has only been
seen green may be asserting nothing, so every rule is exercised in BOTH directions:
the clean fixture must say `clean` and the broken one must say `breach`, and the
breach cases COUNT what was found instead of asserting a substring is present —
"there is a line mentioning rogue.py" also passes when every file in the commit was
reported.

THE THIRD DIRECTION IS THE ONE THIS MODULE EXISTS FOR. `clean` and `breach` are not
the only two answers: a deleted branch reflog, an unmetered repository and a
manifest state no commit preserved each produce `no-basis` or `partial`, and a check
that folded those into `clean` would be the exact failure the README's enforcement
table was written to stop. Those cases are here too, and they assert the verdict is
NOT `clean` rather than only that a gap line exists.

Exit codes (as a command): 0 selftest pass - 1 selftest fail - 2 usage error.
"""

import ast
import copy
import hashlib
import json
import os
import shutil
import subprocess
import sys

import _harness                                    # sets sys.path for scripts/ + hooks/
from _output import safe_stdio                     # noqa: E402
import _invariants as M                            # noqa: E402
import _output                                     # noqa: E402
import _evidence_io                                # noqa: E402
import _journal_io                                 # noqa: E402
import _loader                                     # noqa: E402
import _manifest_io as _mio                        # noqa: E402

BRANCH = "audit/p1-demo"
PARENT = "main"

INDEX = {
    "meta": {"version": 3, "repo": "fixture", "title": "fixture",
             "createdISO": "2026-01-01T00:00:00Z", "developmentBranch": PARENT,
             "branchPrefix": "audit", "gitRoot": ".", "reviewSkill": None,
             "runtimeBoot": None, "nodePreamble": None,
             "commit": {"type": "chore", "coauthor": None},
             "buildCommands": {"test": "true"}},
    "phases": [{"id": "P1", "title": "one", "shard": "phases/P1.json",
                "status": "pending"},
               {"id": "P2", "title": "two", "shard": "phases/P2.json",
                "status": "pending"}],
    # P2's file is here too. It is not decoration: without it EVERY committed
    # state is invalid, `manifest-revalidated` reports a breach on the clean
    # fixture, and the case that proves an INVALID state is caught would have been
    # passing on the fixture's own defect rather than on the thing it broke.
    "fileIndex": {"src/a.py": ["P1.1"], "src/b.py": ["P1.2"],
                  "src/c.py": ["P2.1"]},
    "deferred": {"note": "none", "target": None, "items": []},
    "proposals": [],
    "bugs": [],
}


def _task(tid, name, risk="low"):
    return {"id": tid, "title": tid, "status": "pending", "model": "sonnet",
            "skills": [], "blockedBy": [], "dependsOn": [], "files": [name],
            "docs": [], "description": "d",
            "tests": {"mode": "gate-only", "add": [], "expectRedFirst": False,
                      "gate": ["test"]},
            "outcome": {"technical": None, "descriptive": None},
            "commit": None, "attempts": 0, "maxAttempts": 3,
            "startedAt": None, "completedAt": None, "risk": risk,
            "verifiedBy": []}


def _phase(pid, tasks):
    return {"id": pid, "title": pid, "status": "pending", "model": "sonnet",
            "blockedBy": [], "desiredOutcome": "d", "testGate": ["test"],
            "baseRef": None, "branch": None, "mergedAt": None,
            "review": {"tool": None, "model": "sonnet", "status": "pending",
                       "findings": []},
            "summary": None, "tasks": tasks}


# --- fixtures -----------------------------------------------------------------
def _git(cwd, *args):
    """git, or the reason it failed — a fixture that half-built is not a fixture."""
    done = subprocess.run(["git"] + list(args), cwd=cwd,
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    if done.returncode != 0:
        raise RuntimeError("git %s failed in %s: %s"
                           % (" ".join(args), cwd,
                              done.stdout.decode("utf-8", "replace")[:300]))
    return done.stdout.decode("utf-8", "replace")


def _head(cwd, ref="HEAD"):
    return _git(cwd, "rev-parse", ref).strip()


def _write_json(path, obj):
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, indent=2)


def _write(path, text):
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _write_exact(path, text):
    """`text` as its own bytes, with no newline translation.

    Text mode turns every "\\n" into "\\r\\n" on Windows, and a probe file that
    is hashed to stand for bytes git printed must be those bytes - the journal's
    stateHash is taken over the bytes the validator's materialiser writes with
    newline="\\n", so a CRLF probe hashes to a state no commit holds.
    """
    with open(path, "w", encoding="utf-8", newline="") as fh:
        fh.write(text)


# The audit-state fixtures, as one word each. A string rather than a boolean apiece
# because they are alternatives and never a combination: each names the ONE thing
# that is different about the audit-state commit this repo carries, and a pair of
# booleans set together would build a repository no case describes.
#
#   clean         the commit carries the shard, the journal and the evidence
#   rogue         ...and a source file the task owns, which is the whole breach
#   index         ...and the manifest INDEX, which is its own separate breach
#   unresolvable  a row naming a commit that is not in this clone (a gap)
#   unnamed       a row claiming a commit and not saying which (a gap)
#   evidence-other ...and a file under the evidence directory that is no row
AUDIT_STATE_KINDS = ("clean", "rogue", "index", "unresolvable", "unnamed",
                     "evidence-other")

# The manifest-index fixtures, the same way and for the same reason. Each names
# the ONE thing that is different about the index commit this repo carries:
#
#   clean       the commit carries the manifest index and nothing else
#   with-shard  ...and this phase's own shard, which is the pair that makes two
#               parallel phases conflict, and so has its own breach sentence
#   with-work   ...and a source file, which is the generic breach
INDEX_COMMIT_KINDS = ("clean", "with-shard", "with-work")
_ABSENT_SHA = "0" * 40
EVIDENCE_NAME = "2026-08.fixture.jsonl"
FAILED_RUN_ID = "run-that-went-red"


def _evidence_file(audit, status):
    """One evidence file holding a row with `status`; returns its path.

    Named in `_evidence_io`'s `<YYYY-MM>.<writerId>.jsonl` shape rather than
    something arbitrary, so a case that asserts on the path is asserting the path
    the product would really write.
    """
    directory = os.path.join(audit, "evidence")
    os.makedirs(directory, exist_ok=True)
    path = os.path.join(directory, EVIDENCE_NAME)
    _write(path, json.dumps(
        {"v": 1, "runId": FAILED_RUN_ID, "ts": "2026-08-20T10:00:00Z",
         "scope": "task", "taskId": "P1.2", "phaseId": "P1", "status": status,
         "failed": ["test"] if status != "passed" else []}) + "\n")
    return path


# Where `audit-task.py file-return` lays an executor's return for P1.2's start,
# below the git root: `<evidence dir>/returns/<taskId>/<start>.<role>.json`.
FILED_RETURN_REL = ("docs/audit/evidence/returns/P1.2/"
                    "20260820T100000Z.executor.json")


def _filed_return(audit, status):
    """The return a red attempt of P1.2 filed, saying `status`, on one line;
    returns its path. The record a failed run leaves under the evidence
    directory now: no run writes a ledger row, and a filed return is what the
    task and state commits carry from there."""
    path = os.path.join(os.path.dirname(os.path.dirname(audit)),
                        *FILED_RETURN_REL.split("/"))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    _write(path, json.dumps({"taskId": "P1.2", "runId": FAILED_RUN_ID,
                             "status": status}) + "\n")
    return path


def _state_row(root, sha):
    """The journal row an audit-state commit anchors itself with.

    Written through the REAL appender: a hand-made line would prove that a dict
    with the right keys can be read back, which is not the claim - the claim is
    that a row `_journal_io.append` produced is one `read_all` finds and one
    `audit_state_commits` recognises.
    """
    details = {"phaseId": "P1"}
    if sha:
        details["commit"] = sha
    return _journal_io.append(root, {
        "action": M.ACTION_STATE_COMMITTED,
        "actor": {"via": "fixture"},
        "target": "docs/audit/evidence",
        "summary": "audit state for P1 committed",
        "details": details})


def _audit_state(root, audit, index_path, kind, with_evidence=True):
    """Give the repo an audit-state commit of `kind`, plus the row naming it.

    `with_evidence` is False when the config points the evidence directory OUTSIDE
    the repository: staging `docs/audit/evidence` anyway would build a commit
    carrying a directory that is not this manifest's evidence at all, and the case
    about an unreachable evidence directory would then be passing on a fixture
    that contradicts its own config.
    """
    if kind == "unnamed":
        _state_row(root, None)
        return None
    if kind == "unresolvable":
        _state_row(root, _ABSENT_SHA)
        return _ABSENT_SHA
    staged = ["docs/audit/phases/P1.json"]
    if with_evidence:
        _evidence_file(audit, "failed")
        staged.append("docs/audit/evidence")
    if kind == "rogue":
        # The file P1.1 owns. An audit-state commit carrying it has committed the
        # implementation of a run that failed - which is the one thing the verb
        # exists to make impossible, so it is the breach this fixture builds.
        _write(os.path.join(root, "src", "a.py"), "a = 2  # the fix that failed\n")
        staged.append("src/a.py")
    if kind == "index":
        index = _mio.read_json(index_path)
        index["meta"]["title"] = "touched by the audit-state commit"
        _write_json(index_path, index)
        staged.append("docs/audit/audit-plan.json")
    if kind == "evidence-other":
        # Under the evidence directory and not a row: nothing any release's
        # recorder wrote, so no state commit may carry it either.
        _write(os.path.join(audit, "evidence", "notes.txt"), "a note\n")
        staged.append("docs/audit/evidence/notes.txt")
    _git(root, "add", *staged)
    # The spelling `commit-task-work.py --state` really writes: the fixed literal
    # is the SCOPE, so the type is one commitlint accepts. Nothing here parses the
    # subject - `audit_state_commits` finds these through the journal trail - but a
    # fixture that spells it the old way is a second answer waiting to be believed.
    _git(root, "commit", "-q", "-m", "chore(audit-state): P1 - fixture")
    sha = _head(root)
    _state_row(root, sha)
    return sha


def _index_row(root, sha):
    """The journal row a manifest-index commit anchors itself with.

    Through the REAL appender, `_state_row`'s reason one action over: the claim
    is that a row `_journal_io.append` produced is one `index_commits` finds, and
    a hand-made line would prove only that a dict with the right keys reads back.
    """
    return _journal_io.append(root, {
        "action": M.ACTION_INDEX_COMMITTED,
        "actor": {"via": "fixture"},
        "target": "docs/audit/audit-plan.json",
        "summary": "the manifest index was committed for P1",
        "details": {"phaseId": "P1", "commit": sha}})


def _index_write_row(root, ts, action, via):
    """A journal row recording that `action` (via `via`) wrote the index at
    `ts` - through the REAL appender, `_index_row`'s reason: the claim is
    that a row `_journal_io.append` produced is one `read_all` finds with the
    `ts` and `target` asked for it, not a dict shaped to look like one."""
    return _journal_io.append(root, {
        "ts": ts, "action": action, "actor": {"via": via},
        "target": "docs/audit/audit-plan.json",
        "summary": "fixture wrote the index",
        "details": {"phaseId": "P1"}})


def _index_commit(root, index_path, kind):
    """Give the repo a manifest-index commit of `kind`, plus the row naming it.

    The index really is EDITED first: a commit of an unchanged file is an empty
    commit git refuses, so a fixture that only staged it would build no commit at
    all and every case below would be grading the audit-state commit beside it.
    """
    index = _mio.read_json(index_path)
    index["fileIndex"]["src/widened.py"] = ["P1.2"]
    _write_json(index_path, index)
    staged = ["docs/audit/audit-plan.json"]
    if kind == "with-shard":
        # The shared index AND this phase's own file in one commit. Not a stray
        # path: it is the exact shape the split exists to prevent, so the check
        # owes it a sentence of its own.
        shard_path = os.path.join(root, "docs", "audit", "phases", "P1.json")
        shard = _mio.read_json(shard_path)
        shard["summary"] = "touched by the manifest-index commit"
        _write_json(shard_path, shard)
        staged.append("docs/audit/phases/P1.json")
    if kind == "with-work":
        _write(os.path.join(root, "src", "a.py"), "a = 3  # swept in\n")
        staged.append("src/a.py")
    _git(root, "add", *staged)
    # The spelling the retired index commit wrote, and history still holds:
    # `chore` so commitlint took it, the fixed literal in the SCOPE where no
    # manifest could reach it. Nothing here parses the subject - the rows are how
    # these commits are found - but a fixture spelling it another way is a
    # second answer.
    _git(root, "commit", "-q", "-m", "chore(audit-index): P1 - fixture")
    sha = _head(root)
    _index_row(root, sha)
    return sha


def build(root, rogue=False, index_in_task=False, haiku=False, bad_base=False,
          stash=False, push=False, invalid_state=False, no_base_ref=False,
          drop_branch=False, forced=False, journal_rows=0, parent_branch=None,
          journal_in_commit=False, journal_real=False,
          evidence_in_commit=False, evidence_near_miss=False,
          audit_state=None, evidence_outside=False, journal_off=False,
          leave_dirty=False, evidence_pointer=None, index_commit=None,
          index_writes=None):
    """A repo with one finished phase, broken in exactly the way the flags say.

    ONE BUILDER RATHER THAN ONE PER CASE, because the clean path has to be the
    same clean path every broken case starts from. A per-case fixture drifts, and
    then a `breach` case is passing because its fixture differs somewhere nobody
    is comparing.

    `audit_state`, `evidence_outside`, `journal_off` and `leave_dirty` ARE ALSO
    `test_commit_task_work.py`'s FIXTURE for its state commit - which is why
    they are here rather than in a second builder over there. That suite drives
    the command that MAKES these commits and this one grades the commits it
    makes, so the two must start from one repository or the grader would be
    reading a shape the writer never produces.
    """
    audit = os.path.join(root, "docs", "audit")
    os.makedirs(os.path.join(audit, "phases"))
    os.makedirs(os.path.join(root, "src"))
    os.makedirs(os.path.join(root, ".claude"))
    cfg = {"manifestPath": "docs/audit/audit-plan.json"}
    if evidence_outside:
        # OUTSIDE THE REPOSITORY, not merely somewhere else in it: `root` IS the
        # git root here, so one segment up is the layout step 4c degrades for.
        cfg["evidence"] = {"dir": "../outside-evidence"}
        os.makedirs(os.path.join(os.path.dirname(root), "outside-evidence"),
                    exist_ok=True)
    if journal_off:
        cfg["journal"] = {"enabled": False}
    _write_json(os.path.join(root, ".claude", "audit.config.json"), cfg)

    index = copy.deepcopy(INDEX)
    if parent_branch is not None:
        index["phases"][0]["parentBranch"] = parent_branch
    shard = _phase("P1", [_task("P1.1", "src/a.py"),
                          _task("P1.2", "src/b.py",
                                risk="high" if haiku else "low")])
    if parent_branch is not None:
        shard["parentBranch"] = parent_branch
    if haiku:
        shard["tasks"][1]["model"] = "haiku" if haiku == "declared" else "sonnet"
    other = _phase("P2", [_task("P2.1", "src/c.py")])
    index_path = os.path.join(audit, "audit-plan.json")
    shard_path = os.path.join(audit, "phases", "P1.json")
    _write_json(index_path, index)
    _write_json(shard_path, shard)
    _write_json(os.path.join(audit, "phases", "P2.json"), other)
    _write(os.path.join(root, "README.md"), "fixture\n")
    if evidence_in_commit == "rewrite":
        _evidence_file(audit, "failed")

    _git(root, "init", "-q")
    _git(root, "symbolic-ref", "HEAD", "refs/heads/" + PARENT)
    _git(root, "config", "user.email", "fixture@example.com")
    _git(root, "config", "user.name", "Fixture")
    _git(root, "config", "commit.gpgsign", "false")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "base")
    base = _head(root)

    _git(root, "checkout", "-q", "-b", BRANCH)
    shard["branch"] = BRANCH
    shard["baseRef"] = base
    shard["status"] = "in_progress"

    # --- task P1.1 ------------------------------------------------------------
    _write(os.path.join(root, "src", "a.py"), "a = 1\n")
    shard["tasks"][0]["status"] = "done"
    _write_json(shard_path, shard)
    staged = ["src/a.py", "docs/audit/phases/P1.json"]
    if index_in_task == "bug-link":
        # A BUG LINKED THROUGH THE NORMAL FLOW: `add --bug` writes the task's
        # `bugId` into the shard and the bug's `taskId` into the index, and a
        # commit carrying only one half records a manifest that does not
        # validate - so this task commit carries the index too.
        shard["tasks"][0]["bugId"] = "BUG-1"
        _write_json(shard_path, shard)
        index["bugs"] = [{"id": "BUG-1", "title": "b", "status": "in_progress",
                          "taskId": "P1.1"}]
        # ...and the phase's stub mirroring its shard, as the plugin's writers
        # keep it: an index carried with a shard carries the phase's own part
        # of it whole, the stub included (`owned_index`).
        index["phases"][0].update(
            dict((k, shard[k]) for k in ("title", "status") if k in shard))
        _write_json(index_path, index)
        staged.append("docs/audit/audit-plan.json")
    elif index_in_task:
        index["meta"]["title"] = "touched"
        _write_json(index_path, index)
        staged.append("docs/audit/audit-plan.json")
    if journal_in_commit:
        os.makedirs(os.path.join(audit, "journal"), exist_ok=True)
        _write(os.path.join(audit, "journal", "2026-08-fixture.jsonl"), "{}\n")
        staged.append("docs/audit/journal/2026-08-fixture.jsonl")
    if evidence_in_commit in (True, "rewrite"):
        # WHAT THE PREVIOUS RELEASE'S RECORDER LEFT: a row appended to a ledger
        # file, staged by its task commit. "rewrite" changes the row the base
        # commit already holds instead, which no release's writer ever did.
        if evidence_in_commit == "rewrite":
            # The held row's status flipped to a word of the same length, and a
            # well-formed row appended after it, so the file's tail past the
            # base's length IS a row: a reading that only looked at what
            # follows the old length, without asking that the old bytes are
            # still there, would call this commit an append.
            path = os.path.join(audit, "evidence", EVIDENCE_NAME)
            with open(path) as fh:
                held = fh.read()
            _write(path, held.replace('"status": "failed"', '"status": "passed"')
                   + json.dumps({"v": 1, "runId": "appended-after",
                                 "status": "passed"}) + "\n")
        else:
            path = _evidence_file(audit, "failed")
        staged.append("docs/audit/evidence/" + os.path.basename(path))
    if evidence_in_commit == "rows-not-ledger":
        # Lines that ARE rows carrying a runId, in a file no reader of the
        # ledger would ever read as one: a ledger file is a `.jsonl` file in
        # the evidence directory itself (`_evidence_io.ledger_files`), and no
        # release's recorder wrote anywhere else there.
        os.makedirs(os.path.join(audit, "evidence"), exist_ok=True)
        _write(os.path.join(audit, "evidence", "notes.md"),
               json.dumps({"v": 1, "runId": "not-a-ledger",
                           "status": "passed"}) + "\n")
        staged.append("docs/audit/evidence/notes.md")
    if evidence_in_commit == "other":
        # Under the evidence directory and not a row: no writer of any release
        # puts this there, so no task commit may carry it.
        os.makedirs(os.path.join(audit, "evidence"), exist_ok=True)
        _write(os.path.join(audit, "evidence", "notes.txt"), "a note\n")
        staged.append("docs/audit/evidence/notes.txt")
    if evidence_in_commit == "returns":
        # A filed return, which the commit verb carries as a record.
        os.makedirs(os.path.join(audit, "evidence", "returns", "P1.1"))
        _write_json(os.path.join(audit, "evidence", "returns", "P1.1",
                                 "20260820T100000Z.executor.json"),
                    {"gates": {}})
        staged.append("docs/audit/evidence/returns/P1.1/"
                      "20260820T100000Z.executor.json")
    if evidence_near_miss:
        # A SIBLING whose name merely starts the same way. The allow-list arm is a
        # prefix test, and a prefix test written without the separator swallows it.
        os.makedirs(os.path.join(audit, "evidence-notes"), exist_ok=True)
        _write(os.path.join(audit, "evidence-notes", "x.jsonl"), "{}\n")
        staged.append("docs/audit/evidence-notes/x.jsonl")
    _git(root, "add", *staged)
    _git(root, "commit", "-q", "-m", "chore(P1.1): audit - a")
    sha1 = _head(root)

    # --- task P1.2 ------------------------------------------------------------
    _write(os.path.join(root, "src", "b.py"), "b = 1\n")
    shard["tasks"][0]["commit"] = sha1
    shard["tasks"][1]["status"] = "done"
    if invalid_state:
        # A reference no task answers. The state COMMITTED here is invalid; the
        # working tree below is put back, so only the recorded state is wrong -
        # which is the only thing that separates this check from re-validating
        # the file that is already on disk.
        shard["tasks"][1]["dependsOn"] = ["P9.9"]
    if invalid_state in ("fileindex", "fileindex-unsettled", "fileindex-multi"):
        # A different shape instead: a task whose `files` grew mid-phase. The shard is
        # committed (step 4c stages it) and the index is NOT (step 4c forbids it),
        # so the state this commit recorded pairs a file with no fileIndex entry.
        # This is what a real run produces 39 and 93 times; nothing the operator
        # can reorder avoids it.
        shard["tasks"][1].pop("dependsOn", None)
        shard["tasks"][1]["files"] = list(shard["tasks"][1].get("files") or [])
        widened = ["src/widened.py"]
        if invalid_state == "fileindex-multi":
            # TWO unpaired files in the ONE commit that carries them: 1 commit,
            # 2 unpaired rows. A count that sums findings across the commit
            # loop reads this as "2" and calls it commits - wrong by exactly
            # the multiplication P59.7 is about, and wrong in a way a
            # single-widened-file fixture could never show, because 1 commit
            # times 1 row is 1 either way it is misread.
            widened.append("src/widened2.py")
        shard["tasks"][1]["files"].extend(widened)
        for _w in widened:
            _write(os.path.join(root, *_w.split("/")), "w = 1\n")
        if invalid_state == "fileindex":
            # ...and the chore commit the operator makes afterwards, which is what
            # settles the pairing. `fileindex-unsettled` is the same repository
            # without it, so the pair separates "deferred" from "never paid".
            idx = _mio.read_json(index_path)
            idx.setdefault("fileIndex", {})["src/widened.py"] = ["P1.2"]
            _write_json(index_path, idx)
    _write_json(shard_path, shard)
    staged = ["src/b.py", "docs/audit/phases/P1.json"]
    if evidence_pointer:
        # A pointer in the COMMITTED state, and a row for it in three shapes:
        # committed beside it, never written at all, or written and left out of
        # the commit. The third is the realistic failure - the row exists on the
        # machine that ran the gate and reaches no clone.
        shard["tasks"][0]["testEvidence"] = {
            "runId": "RUN-1", "status": "failed", "at": "2026-08-26T10:00:00Z"}
        if evidence_pointer == "phase":
            shard["testEvidence"] = {"runId": "RUN-2", "status": "passed",
                                     "at": "2026-08-26T11:00:00Z"}
        # The shape a recorded run leaves now: the pointer's run is the task's
        # own record in the shard, and no ledger exists at all. Its twin holds
        # a record of ANOTHER run, so a pointer naming neither that record nor
        # any committed row is still unbacked.
        if evidence_pointer in ("record", "record-other", "record-other-row"):
            # Built by the recorder's own constructor, so the record is one its
            # reader reads.
            shard["tasks"][0][_evidence_io.RECORD_KEY] = _evidence_io.run_record({
                "runId": "RUN-1" if evidence_pointer == "record" else "RUN-9",
                "ts": "2026-08-26T10:00:00Z", "scope": "task",
                "taskId": "P1.1", "phaseId": "P1", "status": "failed",
                "steps": []})
        _write_json(shard_path, shard)
        if evidence_pointer not in ("orphan", "record", "record-other"):
            evdir = os.path.join(audit, "evidence")
            os.makedirs(evdir, exist_ok=True)
            rows = ['{"runId":"RUN-1","scope":"task","taskId":"P1.1","v":1}']
            if evidence_pointer == "phase":
                rows.append('{"runId":"RUN-2","scope":"phase","phaseId":"P1","v":1}')
            if evidence_pointer == "torn":
                # A row COMMITTED unreadable. It says a row could not be read,
                # never that a pointer is unsupported - and the two must not
                # arrive as the same verdict.
                rows.append("{not json at all")
            _write(os.path.join(evdir, "2026-08.fixture.jsonl"),
                   "\n".join(rows) + "\n")
            if evidence_pointer != "uncommitted-row":
                staged.append("docs/audit/evidence/2026-08.fixture.jsonl")
    if rogue:
        _write(os.path.join(root, "src", "rogue.py"), "rogue = 1\n")
        staged.append("src/rogue.py")
    _git(root, "add", *staged)
    _git(root, "commit", "-q", "-m", "chore(P1.2): audit - b")
    sha2 = _head(root)

    shard["tasks"][1]["commit"] = sha2
    shard["tasks"][1]["dependsOn"] = []
    if no_base_ref:
        shard["baseRef"] = None
    if bad_base:
        shard["baseRef"] = sha1               # on the phase branch, never on main
    _write_json(shard_path, shard)

    state_sha = None
    if audit_state:
        if audit_state not in AUDIT_STATE_KINDS:
            raise ValueError("unknown audit_state %r - the kinds are %r"
                             % (audit_state, AUDIT_STATE_KINDS))
        state_sha = _audit_state(root, audit, index_path, audit_state,
                                 with_evidence=not evidence_outside)
    index_sha = None
    if index_commit:
        if index_commit not in INDEX_COMMIT_KINDS:
            raise ValueError("unknown index_commit %r - the kinds are %r"
                             % (index_commit, INDEX_COMMIT_KINDS))
        index_sha = _index_commit(root, index_path, index_commit)
    if leave_dirty:
        # WHAT A FAILED RUN LEAVES: the return its attempt filed and the code it
        # went red on, both uncommitted. The command under test has to carry the
        # first and leave the second exactly where it is, so a fixture with only
        # one of them could not tell a correct run from one that stages
        # everything it sees.
        _filed_return(audit, "failed")
        _write(os.path.join(root, "src", "a.py"), "a = 2  # the fix that failed\n")

    if forced:
        # Rewind and rebuild: the tip then moves to a commit the previous tip is
        # not an ancestor of, which is what a force leaves behind.
        _git(root, "reset", "--hard", "-q", sha1)
        _write(os.path.join(root, "src", "b.py"), "b = 2\n")
        _git(root, "add", "src/b.py")
        _git(root, "commit", "-q", "-m", "chore(P1.2): audit - b again")
    if stash:
        _write(os.path.join(root, "src", "a.py"), "a = 99\n")
        _git(root, "stash", "push", "-q", "-m", "wip")
    if push:
        remote = os.path.join(os.path.dirname(root), "remote.git")
        _git(root, "init", "-q", "--bare", remote)
        _git(root, "remote", "add", "origin", remote)
        _git(root, "push", "-q", "origin", BRANCH)
    if drop_branch:
        # What sign-off actually does, in its own order: commit the last shard
        # write, ff-merge into the parent, delete the branch. Discarding the
        # working tree instead would leave a manifest with no `task.commit` in
        # it, and every other check would then be answering about a phase that
        # never ran.
        _git(root, "add", "docs/audit/phases/P1.json")
        _git(root, "commit", "-q", "-m", "chore(P1): phase sign-off")
        _git(root, "checkout", "-q", PARENT)
        _git(root, "merge", "-q", "--ff-only", BRANCH)
        _git(root, "branch", "-q", "-d", BRANCH)

    if journal_rows or journal_real:
        d = os.path.join(audit, "journal")
        os.makedirs(d, exist_ok=True)
        rows = []
        if journal_real:
            # A row whose stateHash names bytes a commit DID preserve. Without
            # one, every row is unrecoverable and the coverage count reads the
            # same whether the module hashes the shard or the index - which is
            # exactly the bug this fixture exists to keep caught.
            probe = os.path.join(root, "state-probe.json")
            _write_exact(probe, _git(root, "show",
                                     "%s:docs/audit/phases/P1.json" % sha1))
            rows.append(json.dumps({
                "v": 1, "ts": "2026-08-01T10:00:00Z", "action": "manifest.edit",
                "target": "docs/audit/phases/P1.json",
                "summary": "Edit wrote it",
                "stateHash": _journal_io.file_hash(probe)}))
            os.remove(probe)
        for i in range(journal_rows):
            rows.append(json.dumps({
                "v": 1, "ts": "2026-08-2%dT10:00:00Z" % (i % 10,),
                "action": "manifest.edit",
                "target": "docs/audit/phases/P1.json",
                "summary": "Edit wrote it",
                "stateHash": "sha256:%064d" % (i,)}))
        _write(os.path.join(d, "2026-08-rows.jsonl"), "\n".join(rows) + "\n")

    if index_writes:
        # `(ts, action, via)` tuples, written through the real appender AFTER
        # the task commits above, so the row's own ts - not when the fixture
        # runs - is what the breach is graded against.
        for ts, action, via in index_writes:
            _index_write_row(root, ts, action, via)

    return {"root": root, "manifest": index_path, "shard": shard_path,
            "base": base, "sha1": sha1, "sha2": sha2, "stateSha": state_sha,
            "indexSha": index_sha, "audit": audit}


class Repos(object):
    """Built once per option signature, torn down at the end.

    A cache rather than a fixture per case: several cases ask different questions
    of the same repository, and rebuilding it per case would multiply the git
    calls without changing a single answer.
    """

    def __init__(self):
        self.tmp = _harness.fixture_root("audit-inv-")
        self.made = {}

    def get(self, **opts):
        key = json.dumps(opts, sort_keys=True)
        if key not in self.made:
            root = os.path.join(self.tmp, "r%d" % (len(self.made),), "repo")
            os.makedirs(root)
            self.made[key] = build(root, **opts)
        return self.made[key]

    def close(self):
        _harness.remove_tree(self.tmp)


def _phase_answer(fx, ledger_dir=None, mutate=None):
    """`check_phase` over a fixture, with an optional in-memory manifest edit.

    `mutate` is how the both-directions cases are written: the same repository,
    one field changed, and the verdict must move. Editing the loaded manifest
    rather than the file keeps the git history — the other half of the evidence —
    identical between the two runs.
    """
    manifest = _mio.load_manifest(fx["manifest"])
    if mutate:
        mutate(manifest)
    return M.check_phase(manifest, "P1", fx["manifest"], fx["root"], fx["root"],
                         ledger_dir=ledger_dir)


def _check(answer, name):
    for c in answer["checks"]:
        if c["name"] == name:
            return c
    raise KeyError("no check named %r in %r"
                   % (name, [c["name"] for c in answer["checks"]]))


def _ledger(root, rows):
    """A ledger directory holding one month file, or the empty directory."""
    d = os.path.join(root, ".claude", "usage")
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, "2026-08.jsonl"), "w", encoding="utf-8") as fh:
        for row in rows:
            fh.write(json.dumps(row) + "\n")
    return d


def _row(task_id, model):
    return {"ts": "2026-08-21T10:00:00Z", "taskId": task_id, "phaseId": "P1",
            "model": model, "msgs": 1, "costUSD": 0.01}


# --- cases --------------------------------------------------------------------
def _cases(check):
    repos = Repos()
    try:
        clean = repos.get()

        # --- the verdict vocabulary -------------------------------------------
        check("iv1 `clean` is unreachable without something examined - a filter "
              "that narrowed to nothing says no-basis, which is the direction a "
              "boolean gets wrong",
              M.verdict_of([], [], 0, True) == M.NO_BASIS
              and M.verdict_of([], [], 3, True) == M.CLEAN)
        check("iv2 ...and a check that examined things but lost some evidence is "
              "`partial`, not `clean` - the middle answer that has to exist for "
              "the other two to mean anything",
              M.verdict_of([], ["gone"], 3, True) == M.PARTIAL
              and M.verdict_of(["b"], ["gone"], 3, True) == M.BREACH
              and M.verdict_of([], [], 0, False) == M.NA)
        check("iv3 every result carries its basis, and there is no way to build "
              "one without: `result()` takes it positionally",
              all(M.result(n, "b", [], [], 1)["basis"] == "b"
                  for n in M.CHECK_NAMES))

        # --- commit scope ------------------------------------------------------
        answer = _phase_answer(clean)
        scope = _check(answer, "commit-scope")
        check("iv4 the clean fixture's two task commits are examined and clean - "
              "and `examined` is asserted, so a fixture that stopped resolving "
              "its SHAs could not pass this as a clean phase: %r"
              % (scope["verdict"],),
              scope["verdict"] == M.CLEAN and scope["examined"] == 2
              and scope["breaches"] == [], scope["gaps"])

        rogue = repos.get(rogue=True)
        scope = _check(_phase_answer(rogue), "commit-scope")
        check("iv5 a file the task does not own is ONE breach, not a report of "
              "every file in the commit - counted, because 'a line mentions "
              "rogue.py' passes either way: %r" % (scope["breaches"],),
              len(scope["breaches"]) == 1
              and "src/rogue.py" in scope["breaches"][0]
              and "P1.2" in scope["breaches"][0])

        scope = _check(_phase_answer(clean, mutate=_drop_file), "commit-scope")
        check("iv6 ...and the OTHER direction: take `src/a.py` out of the task's "
              "`files` and the same clean commit becomes a breach. This is the "
              "case that fails if the allow-list stops being read at all: %r"
              % (scope["breaches"],),
              len(scope["breaches"]) == 1 and "src/a.py" in scope["breaches"][0])

        for name, mut in (("without a slash", _declare_dir),
                          ("with a slash", _declare_dir_slash)):
            scope = _check(_phase_answer(clean, mutate=mut), "commit-scope")
            check("iv4a a declared DIRECTORY %s covers the file the commit "
                  "staged under it - no breach, with the commit still examined: "
                  "%r" % (name, scope["breaches"]),
                  scope["breaches"] == [] and scope["examined"] == 2)
        scope = _check(_phase_answer(clean, mutate=_declare_other_dir),
                       "commit-scope")
        check("iv4b ...and a directory the commit's file is NOT under still "
              "breaches, so the first case is not a check that stopped looking: "
              "%r" % (scope["breaches"],),
              len(scope["breaches"]) == 1 and "src/a.py" in scope["breaches"][0])

        indexed = repos.get(index_in_task=True)
        scope = _check(_phase_answer(indexed), "commit-scope")
        check("iv7 staging the manifest INDEX in a task commit is its own breach "
              "with its own sentence - it is what makes parallel phases conflict, "
              "and reporting it as 'an unexpected path' would price it as a stray "
              "README: %r" % (scope["breaches"],),
              len(scope["breaches"]) == 1
              and "INDEX" in scope["breaches"][0])

        linked = repos.get(index_in_task="bug-link")
        linked_answer = _phase_answer(linked)
        scope = _check(linked_answer, "commit-scope")
        revalidated = _check(linked_answer, "manifest-revalidated")
        check("iv7b RED-FIRST, the ALLOW twin of iv7: a task commit whose shard "
              "links a bug carries the index holding the link's other half - "
              "the one way the commit records a manifest that validates - and "
              "that is no breach, while the commit is still examined and the "
              "state it recorded revalidates: %r"
              % ((scope["breaches"], scope["examined"],
                  revalidated["breaches"]),),
              scope["breaches"] == [] and scope["examined"] == 2
              and revalidated["breaches"] == [])
        links = M.completed_bug_links(
            {"bugs": [{"id": "BUG-1", "taskId": "P1.1"}]}, {"bugs": []},
            {"tasks": [{"id": "P1.1", "bugId": "BUG-1"}]})
        unlinked = M.completed_bug_links(
            {"bugs": [{"id": "BUG-1", "taskId": "P1.1"}]},
            {"bugs": [{"id": "BUG-1", "taskId": "P1.1"}]},
            {"tasks": [{"id": "P1.1", "bugId": "BUG-1"}]})
        check("iv7c ...and the exception is the link and nothing wider: the "
              "pair a commit completes is named, and a link whose index half "
              "was already committed completes nothing, so an index change "
              "that is not a bug link stays iv7's breach: %r"
              % ((links, unlinked),),
              links == [("BUG-1", "P1.1")] and unlinked == [])

        journalled = repos.get(journal_in_commit=True)
        scope = _check(_phase_answer(journalled), "commit-scope")
        check("iv8 the journal directory is allowed in a task commit - step 4c "
              "says to stage it, so a checker that called it unexpected would "
              "report every correct run: %r" % (scope["breaches"],),
              scope["breaches"] == [] and scope["verdict"] == M.CLEAN)

        evidenced = repos.get(evidence_in_commit=True)
        scope = _check(_phase_answer(evidenced), "commit-scope")
        check("iv40 A COMMIT OF THE PREVIOUS RELEASE IS READ AS BEFORE: a task "
              "commit that appended a run's row to a ledger file under the "
              "evidence directory - what that release's recorder wrote and its "
              "commit verb staged - is examined and clean: %r"
              % ((scope["breaches"], scope["examined"]),),
              scope["breaches"] == [] and scope["verdict"] == M.CLEAN
              and scope["examined"] == 2)

        other = repos.get(evidence_in_commit="other")
        scope = _check(_phase_answer(other), "commit-scope")
        check("iv40a NO TASK COMMIT MAY CARRY A PATH UNDER THE EVIDENCE "
              "DIRECTORY beyond those rows: a file there that is no appended row "
              "is a breach naming it, since no run writes there any more and the "
              "commit verb no longer stages the directory: %r"
              % (scope["breaches"],),
              len(scope["breaches"]) == 1
              and "docs/audit/evidence/notes.txt" in scope["breaches"][0]
              and scope["verdict"] == M.BREACH)

        not_ledger = repos.get(evidence_in_commit="rows-not-ledger")
        scope = _check(_phase_answer(not_ledger), "commit-scope")
        check("iv40d ...and so is a file that is NO LEDGER FILE, though every "
              "line of it is a row carrying a runId: a ledger is a `.jsonl` "
              "file in the evidence directory itself, so only an append to one "
              "is what the previous release's writer did: %r"
              % (scope["breaches"],),
              len(scope["breaches"]) == 1
              and "docs/audit/evidence/notes.md" in scope["breaches"][0]
              and scope["verdict"] == M.BREACH)

        rewritten = repos.get(evidence_in_commit="rewrite")
        scope = _check(_phase_answer(rewritten), "commit-scope")
        check("iv40b ...and a commit that REWRITES a row an earlier commit "
              "holds is one too: rows already written are never rewritten, so "
              "no release's writer made that change and it is not read as the "
              "previous release's: %r" % (scope["breaches"],),
              len(scope["breaches"]) == 1
              and ("docs/audit/evidence/" + EVIDENCE_NAME)
              in scope["breaches"][0]
              and scope["verdict"] == M.BREACH)

        returned = repos.get(evidence_in_commit="returns")
        scope = _check(_phase_answer(returned), "commit-scope")
        check("iv40c ...while a FILED RETURN in the evidence directory's "
              "returns folder is a record a task commit carries, examined and "
              "clean - the over-fire direction of iv40a, which a rule refusing "
              "the whole directory would turn red: %r"
              % ((scope["breaches"], scope["examined"]),),
              scope["breaches"] == [] and scope["verdict"] == M.CLEAN
              and scope["examined"] == 2)

        nearby = repos.get(evidence_near_miss=True)
        scope = _check(_phase_answer(nearby), "commit-scope")
        check("iv41 ...and the arm is a PREFIX test, so its boundary is asserted "
              "in the over-firing direction too: a sibling directory whose name "
              "merely starts the same way is still a breach. Written because a "
              "prefix test that forgets the separator passes iv40 and admits the "
              "whole repository: %r" % (scope["breaches"],),
              len(scope["breaches"]) == 1
              and "docs/audit/evidence-notes/x.jsonl" in scope["breaches"][0])

        scope = _check(_phase_answer(clean, mutate=_fake_sha), "commit-scope")
        check("iv9 a recorded SHA git does not have is a GAP and no-basis, never "
              "a clean phase: nothing could be read, and the count says so: %r"
              % (scope["gaps"],),
              scope["verdict"] == M.NO_BASIS and scope["examined"] == 0
              and len(scope["gaps"]) == 2)

        scope = _check(_phase_answer(clean, mutate=_no_commits), "commit-scope")
        check("iv10 a phase with no recorded commit is not-applicable, which is "
              "not the same word as clean",
              scope["verdict"] == M.NA and scope["examined"] == 0)

        # --- audit-state scope -------------------------------------------------
        check("iv42 the allow-list arms are one PREFIX predicate, and its "
              "separator is asserted in both directions here rather than "
              "re-argued at each arm: a sibling that merely starts the same way "
              "is outside, and an unresolved directory admits nothing instead of "
              "everything",
              M._under("a/b/c.json", "a/b") and M._under("a/b", "a/b")
              and not M._under("a/bx/c.json", "a/b")
              and not M._under("a/b/c.json", None))

        plain = repos.get()
        state = _check(_phase_answer(plain), "audit-state-scope")
        check("iv43 a phase whose trail records no audit-state commit is "
              "not-applicable, not clean - there is no subject here, and `clean` "
              "would be a verdict about a commit nobody made: %r"
              % (state["verdict"],),
              state["verdict"] == M.NA and state["examined"] == 0
              and state["breaches"] == [])

        stated = repos.get(audit_state="clean")
        state = _check(_phase_answer(stated), "audit-state-scope")
        check("iv44 ...and an audit-state commit carrying the phase's shard and "
              "the evidence beside it is examined and clean. `examined` is "
              "asserted, so a check that stopped finding the journal row could "
              "not pass this as a clean phase: %r"
              % (state["verdict"],),
              state["verdict"] == M.CLEAN and state["examined"] == 1
              and state["breaches"] == [], state["gaps"])

        rogue_state = repos.get(audit_state="rogue")
        state = _check(_phase_answer(rogue_state), "audit-state-scope")
        check("iv45 an audit-state commit that staged a file the task OWNS is a "
              "breach - counted, and naming the file. This is the whole point of "
              "the separate verb: the commit exists because the gate went red, so "
              "the implementation it went red on must not ride along: %r"
              % (state["breaches"],),
              len(state["breaches"]) == 1 and "src/a.py" in state["breaches"][0]
              and state["verdict"] == M.BREACH)

        indexed_state = repos.get(audit_state="index")
        state = _check(_phase_answer(indexed_state), "audit-state-scope")
        check("iv46 ...and the manifest INDEX is NOT a breach here: the state "
              "commit is the one that lands the index with the shard it names, "
              "since either half alone records a plan that does not validate - "
              "the commit is still examined, so this is no check that stopped "
              "looking, and the work file beside it is iv45's breach: %r"
              % ((state["breaches"], state["examined"]),),
              state["breaches"] == [] and state["examined"] == 1
              and state["verdict"] == M.CLEAN)

        noted_state = repos.get(audit_state="evidence-other")
        state = _check(_phase_answer(noted_state), "audit-state-scope")
        check("iv46b ...and a file under the evidence directory that is no "
              "appended row is a breach of an audit-state commit as it is of a "
              "task commit (iv40a), while the row beside it, the previous "
              "release's record of the red run (iv44), is not: %r"
              % (state["breaches"],),
              len(state["breaches"]) == 1
              and "docs/audit/evidence/notes.txt" in state["breaches"][0]
              and state["verdict"] == M.BREACH and state["examined"] == 1)

        gone = repos.get(audit_state="unresolvable")
        state = _check(_phase_answer(gone), "audit-state-scope")
        check("iv47 a row naming a commit this clone does not hold is a GAP and "
              "never a breach - git could not answer, which is the absence of "
              "evidence and not evidence of a breach: %r %r"
              % (state["verdict"], state["gaps"]),
              state["verdict"] == M.NO_BASIS and state["breaches"] == []
              and len(state["gaps"]) == 1 and state["examined"] == 0)

        unnamed = repos.get(audit_state="unnamed")
        state = _check(_phase_answer(unnamed), "audit-state-scope")
        check("iv48 ...and a row that claims an audit-state commit without saying "
              "WHICH is its own gap. It is a claim whose basis is missing, and "
              "dropping such a row would leave the check reporting the calm "
              "`not-applicable` over a phase that says it committed: %r"
              % (state["gaps"],),
              state["verdict"] == M.NO_BASIS and state["breaches"] == []
              and len(state["gaps"]) == 1 and state["examined"] == 0)

        no_trail = repos.get(journal_off=True, audit_state=None)
        state = _check(_phase_answer(no_trail), "audit-state-scope")
        check("iv49 with the journal off the answer is no-basis and NOT "
              "not-applicable: an audit-state commit announces itself in the "
              "trail and nowhere else, so a disabled trail means nobody could "
              "look - which is a different sentence from 'none was made': %r %r"
              % (state["verdict"], state["gaps"]),
              state["verdict"] == M.NO_BASIS and state["breaches"] == []
              and len(state["gaps"]) == 1)

        outside = repos.get(audit_state="clean", evidence_outside=True)
        state = _check(_phase_answer(outside), "audit-state-scope")
        check("iv50 an evidence directory OUTSIDE the git root leaves the check "
              "with one fewer allow-list entry and no breach - it cannot be "
              "committed at all, so nothing in the commit can be inside it. The "
              "unreachability is asserted positively, so this case cannot pass on "
              "a fixture whose evidence was inside after all: %r"
              % (state["verdict"],),
              M._rel(_evidence_io.evidence_dir(outside["root"]),
                     outside["root"]) is None
              and state["verdict"] == M.CLEAN and state["examined"] == 1
              and state["breaches"] == [], state["gaps"])

        check("iv51 the writer and the reader share ONE spelling of the action, "
              "and the row the real appender produced is one `audit_state_commits` "
              "finds - the pair that fails if either half invents its own name: %r"
              % (M.ACTION_STATE_COMMITTED,),
              M.audit_state_commits(stated["root"], "P1")[0] == [stated["stateSha"]]
              and M.audit_state_commits(stated["root"], "P404")[0] == []
              and M.ACTION_STATE_COMMITTED == "audit.state.committed")

        # --- manifest-index scope ----------------------------------------------
        idx = _check(_phase_answer(plain), "index-scope")
        check("iv51b a phase whose trail records no manifest-index commit is "
              "not-applicable, not clean - `clean` here would be a verdict about "
              "a commit nobody made, and the whole reason this class exists is "
              "that for a long time nobody made any: %r" % (idx["verdict"],),
              idx["verdict"] == M.NA and idx["examined"] == 0
              and idx["breaches"] == [])

        indexed = repos.get(index_commit="clean")
        idx = _check(_phase_answer(indexed), "index-scope")
        check("iv51c ...and a commit carrying the manifest index ALONE is "
              "examined and clean. `examined` is asserted, so a check that "
              "stopped finding the journal row could not pass this as a clean "
              "phase: %r" % (idx["verdict"],),
              idx["verdict"] == M.CLEAN and idx["examined"] == 1
              and idx["breaches"] == [], idx["gaps"])

        with_shard = repos.get(index_commit="with-shard")
        idx = _check(_phase_answer(with_shard), "index-scope")
        check("iv51d an index commit that ALSO staged this phase's manifest file "
              "is a breach with its own sentence - the mirror of the one "
              "commit-scope writes about the index. The pair in one commit is "
              "the shape parallel phases conflict on, and the whole point of "
              "this class is that they arrive apart: %r" % (idx["breaches"],),
              len(idx["breaches"]) == 1 and idx["verdict"] == M.BREACH
              and "docs/audit/phases/P1.json" in idx["breaches"][0]
              and "parallel phases" in idx["breaches"][0])

        with_work = repos.get(index_commit="with-work")
        idx = _check(_phase_answer(with_work), "index-scope")
        check("iv51e ...and a source file swept in beside the index is the "
              "GENERIC breach, worded apart from the one above. Counted, and "
              "naming the file: 'there is a line mentioning src/a.py' also "
              "passes when every path in the commit was reported: %r"
              % (idx["breaches"],),
              len(idx["breaches"]) == 1 and idx["verdict"] == M.BREACH
              and "src/a.py" in idx["breaches"][0]
              and "parallel phases" not in idx["breaches"][0])

        no_index_trail = repos.get(journal_off=True, index_commit=None)
        idx = _check(_phase_answer(no_index_trail), "index-scope")
        check("iv51f with the journal off the answer is no-basis and NOT "
              "not-applicable, `audit-state-scope`'s sentence one class over: an "
              "index commit announces itself in the trail and nowhere else, so a "
              "disabled trail means nobody could look: %r %r"
              % (idx["verdict"], idx["gaps"]),
              idx["verdict"] == M.NO_BASIS and idx["breaches"] == []
              and len(idx["gaps"]) == 1)

        check("iv51g the writer and the reader share ONE spelling of this action "
              "too, and the row the real appender produced is one `index_commits` "
              "finds - the pair that fails if either half invents its own name. "
              "It is NOT the audit-state action, which is what a copied constant "
              "would have made it: %r" % (M.ACTION_INDEX_COMMITTED,),
              M.index_commits(indexed["root"], "P1")[0] == [indexed["indexSha"]]
              and M.index_commits(indexed["root"], "P404")[0] == []
              and M.ACTION_INDEX_COMMITTED == "audit.index.committed"
              and M.ACTION_INDEX_COMMITTED != M.ACTION_STATE_COMMITTED)

        # --- branch history ----------------------------------------------------
        hist = _check(_phase_answer(clean), "branch-history")
        check("iv11 a live branch with clean history reads `clean`, over all three "
              "sources. The two standing limits of the method - one clone only, a "
              "dropped stash - are in the BASIS, not appended as gaps: a gap on "
              "every run would make this verdict unreachable, and a verdict "
              "nothing can reach is one nobody reads: %r %r"
              % (hist["verdict"], hist["gaps"]),
              hist["verdict"] == M.CLEAN and hist["breaches"] == []
              and hist["gaps"] == [] and hist["examined"] == 3)
        check("iv11b ...and both limits are still SAID, in the basis that travels "
              "with the verdict - dropped from the output altogether would be the "
              "other way to make this check dishonest: %r" % (hist["basis"][-90:],),
              "THIS clone only" in hist["basis"] and "DROPPED" in hist["basis"])

        stashed = repos.get(stash=True)
        hist = _check(_phase_answer(stashed), "branch-history")
        check("iv12 a stash taken on this branch is exactly one breach, naming "
              "the branch it was taken on: %r" % (hist["breaches"],),
              len(hist["breaches"]) == 1 and BRANCH in hist["breaches"][0]
              and "stash" in hist["breaches"][0])

        pushed = repos.get(push=True)
        hist = _check(_phase_answer(pushed), "branch-history")
        check("iv13 a branch that reached a remote is a breach naming the "
              "remote-tracking ref - the evidence a plain `git push` leaves, "
              "which no hook can refuse: %r" % (hist["breaches"],),
              len(hist["breaches"]) == 1
              and "refs/remotes/origin/" + BRANCH in hist["breaches"][0])

        forced = repos.get(forced=True)
        hist = _check(_phase_answer(forced), "branch-history")
        # Sliced on the sentence each half writes, not on a word both carry: the
        # ancestry line QUOTES the reflog message, so "reset:" appears in both and
        # a naive filter would count one line twice and still look right.
        ancestry = [b for b in hist["breaches"] if b.startswith("the branch tip moved")]
        worded = [b for b in hist["breaches"] if b.startswith("the branch reflog records")]
        check("iv14 a forced update is caught by ANCESTRY - the tip moved to a "
              "commit the old tip does not reach - and separately by the reflog's "
              "own word for it. Both fire here, and the ancestry half is the one "
              "that survives a rewrite spelled some other way: %r"
              % (hist["breaches"],),
              len(ancestry) == 1 and len(worded) == 1)

        dropped = repos.get(drop_branch=True)
        hist = _check(_phase_answer(dropped), "branch-history")
        # Sliced on the branch NAME, not on the words "no reflog". Written the
        # obvious way this case passed with the gap deleted: the stash caveat
        # printed on every run contains "no reflog entry", so the assertion was
        # matching a line that is always there. The mutation is what found it.
        named = [g for g in hist["gaps"] if ("has no reflog for " + BRANCH) in g]
        check("iv15 a branch deleted at sign-off takes its reflog with it, and "
              "the answer is a gap NAMING that branch - not clean. This is the "
              "single most common state a finished phase is in: %r"
              % (hist["gaps"],),
              hist["verdict"] != M.CLEAN and len(named) == 1)

        hist = _check(_phase_answer(clean, mutate=_no_branch), "branch-history")
        check("iv16 a phase that never cut a branch is not-applicable: there is "
              "no history, which is different from a clean one",
              hist["verdict"] == M.NA)

        # --- manifest revalidated ---------------------------------------------
        valid = _check(_phase_answer(clean), "manifest-revalidated")
        check("iv17 both committed manifest states are reassembled from git and "
              "re-validated, and they pass: %r %r"
              % (valid["verdict"], valid["breaches"]),
              valid["examined"] == 2 and valid["breaches"] == [])

        broken = repos.get(invalid_state=True)
        valid = _check(_phase_answer(broken), "manifest-revalidated")
        check("iv18 a state that was COMMITTED invalid is a breach naming the "
              "commit and the finding - and the working tree is valid in this "
              "fixture, so nothing but the recorded state could have produced it: "
              "%r" % (valid["breaches"],),
              len(valid["breaches"]) == 1
              and broken["sha2"][:12] in valid["breaches"][0])

        written = repos.get(invalid_state=True, index_writes=[
            ("2000-01-01T00:00:00Z", "manifest.edit", "cli"),
            ("2010-06-01T00:00:00Z", "audit.task.scope", "orchestrator"),
            ("2099-01-01T00:00:00Z", "manifest.edit", "cli-future")])
        valid = _check(_phase_answer(written), "manifest-revalidated")
        check("iv18g an index-validity breach names the NEWEST journal row "
              "that wrote the index before the commit's committer time - not "
              "the oldest one, and not the one written AFTER it: %r"
              % (valid["breaches"],),
              len(valid["breaches"]) == 1
              and "last written by audit.task.scope via orchestrator at "
                  "2010-06-01T00:00:00Z" in valid["breaches"][0]
              and "cli-future" not in valid["breaches"][0]
              and "2000-01-01" not in valid["breaches"][0])

        unwritten = repos.get(invalid_state=True, index_writes=[
            ("2099-01-01T00:00:00Z", "manifest.edit", "cli-future")])
        valid = _check(_phase_answer(unwritten), "manifest-revalidated")
        check("iv18h ...and when no journal row targets the index AT OR "
              "BEFORE the commit, the breach says the write is not in the "
              "journal rather than naming the nearest row it could find: %r"
              % (valid["breaches"],),
              len(valid["breaches"]) == 1
              and "the write is not in the journal" in valid["breaches"][0]
              and "cli-future" not in valid["breaches"][0])

        # `task.files` lives in the phase shard and `fileIndex` lives in the
        # index, and step 4c forbids a task commit from staging the index - so a
        # scope corrected mid-run commits a shard the committed index does not
        # pair with, and EVERY later commit reports it. Measured on two separate
        # live runs: 39 breaches across 10 of 12 tasks, and 93 in one phase. There
        # is no commit ordering that avoids it, and it punished the right instinct.
        fidx = repos.get(invalid_state="fileindex")
        valid = _check(_phase_answer(fidx), "manifest-revalidated")
        check("iv18b a task whose scope grew mid-phase is NOT a breach at the "
              "commit that recorded it: the pairing it is missing is one step 4c "
              "makes impossible to carry, and a rule nothing can satisfy is a "
              "rule people learn to route around: %r" % (valid["breaches"],),
              not [b for b in valid["breaches"] if "fileIndex" in b],
              repr(valid["breaches"]))
        check("iv18c ...and the deferral is PAID against the manifest as it "
              "stands, so the exemption is a moment and not a hole. This fixture "
              "leaves the index paired, so nothing is owed",
              valid["verdict"] != M.BREACH, repr(valid))
        unsettled = repos.get(invalid_state="fileindex-unsettled")
        _uv = _check(_phase_answer(unsettled), "manifest-revalidated")
        check("iv18d ...and a deferral NEVER PAID is a real breach: the same "
              "repository without the chore commit that settles the index. This "
              "is what stops iv18b being a hole - the rule is 'not yet', not "
              "'never': %r" % (_uv["breaches"],),
              [b for b in _uv["breaches"] if "STILL does not pair" in b]
              and [b for b in _uv["breaches"] if "deferred this pairing" in b],
              repr(_uv["breaches"]))
        check("iv18e ...while an ordinary invalid state committed alongside it is "
              "still a breach - without this, iv18b could be a rule that stopped "
              "reading the validator at all",
              len([b for b in _check(_phase_answer(repos.get(invalid_state=True)),
                                     "manifest-revalidated")["breaches"]]) == 1)

        # iv18d pinned only that the PHRASE "deferred this pairing" survives - never
        # its value, which is exactly the gap that let the printed number BE a
        # product of commits and rows while its own noun said "commit(s)". This
        # fixture is the one that can tell the two apart: one commit carries TWO
        # unpaired files, so a correct count is 1 commit and 2 rows, while summing
        # findings across the commit loop (the bug) prints 2 and calls it commits.
        multi = repos.get(invalid_state="fileindex-multi")
        _mv = _check(_phase_answer(multi), "manifest-revalidated")
        deferred = [b for b in _mv["breaches"] if "deferred this pairing" in b]
        check("iv18f the breach names the commit count and the row count "
              "separately: ONE commit deferred it, and TWO rows are unpaired "
              "now - not the 2 a sum-of-findings-per-commit would print while "
              "calling it 'commit(s)': %r" % (_mv["breaches"],),
              deferred and "1 task commit(s) deferred this pairing, leaving "
              "2 row(s) unpaired now" in deferred[0],
              repr(_mv["breaches"]))

        rowed = repos.get(journal_rows=3)
        valid = _check(_phase_answer(rowed), "manifest-revalidated")
        gap = [g for g in valid["gaps"] if "journal-recorded writes" in g]
        check("iv19 journal rows whose stateHash matches no state git preserved "
              "are COUNTED as the coverage gap - the honest half of a check that "
              "cannot see between two commits: %r" % (valid["gaps"],),
              len(gap) == 1 and "3 of the 3" in gap[0]
              and valid["verdict"] == M.PARTIAL)

        mixed = repos.get(journal_rows=1, journal_real=True)
        valid = _check(_phase_answer(mixed), "manifest-revalidated")
        gap = [g for g in valid["gaps"] if "journal-recorded writes" in g]
        check("iv39 ...and a row whose bytes a commit DID preserve is not counted "
              "against coverage: one of the two is recoverable, so the gap says "
              "so. This is the case that fails if the state hashed is the INDEX "
              "rather than the phase's own file - a mistake iv19 cannot see, "
              "because there every row is unrecoverable either way: %r"
              % (valid["gaps"],),
              len(gap) == 1 and "1 of the 2" in gap[0])

        # The Windows shape, built on every OS: a probe whose bytes are CRLF must
        # reach the hash as CRLF, and the same text with LF must hash differently,
        # so a probe writer that translated newlines could not pass this anywhere
        # it ran.
        _crlf = os.path.join(mixed["root"], "crlf-probe.json")
        _write_exact(_crlf, '{"a": 1}\r\n')
        _h_crlf = _journal_io.file_hash(_crlf)
        _write_exact(_crlf, '{"a": 1}\n')
        _h_lf = _journal_io.file_hash(_crlf)
        os.remove(_crlf)
        check("iv39a a probe written for hashing keeps its bytes: CRLF text hashes "
              "as the CRLF bytes and LF text as the LF bytes, on every OS - %r vs %r"
              % (_h_crlf, _h_lf),
              _h_crlf == "sha256:" + hashlib.sha256(b'{"a": 1}\r\n').hexdigest()
              and _h_lf == "sha256:" + hashlib.sha256(b'{"a": 1}\n').hexdigest()
              and _h_crlf != _h_lf)

        valid = _check(_phase_answer(clean), "manifest-revalidated")
        check("iv20 ...and with no journal row at all it says THAT, rather than "
              "reporting full coverage over an empty set: %r" % (valid["gaps"],),
              any("holds no row" in g for g in valid["gaps"]))

        # --- high-risk model ---------------------------------------------------
        risky = _check(_phase_answer(clean), "high-risk-model")
        check("iv21 a phase with no high-risk task is not-applicable",
              risky["verdict"] == M.NA and risky["examined"] == 0)

        declared = repos.get(haiku="declared")
        risky = _check(_phase_answer(declared,
                                     ledger_dir=_ledger(declared["root"],
                                                        [_row("P1.2", "sonnet")])),
                       "high-risk-model")
        check("iv22 a high-risk task the MANIFEST routes to haiku is a breach "
              "even when the ledger says something else ran - the routing is "
              "wrong whatever happened to answer it: %r" % (risky["breaches"],),
              len(risky["breaches"]) == 1
              and "manifest routes it" in risky["breaches"][0])

        observed = repos.get(haiku="metered")
        led = _ledger(observed["root"],
                      [_row("P1.2", "claude-3-5-haiku-20241022")])
        risky = _check(_phase_answer(observed, ledger_dir=led), "high-risk-model")
        check("iv23 ...and the OTHER source: a manifest that says sonnet with a "
              "ledger row that says haiku is still a breach. This is the case a "
              "manifest-only check reports as compliance: %r"
              % (risky["breaches"],),
              len(risky["breaches"]) == 1
              and "ledger records" in risky["breaches"][0])

        compliant = repos.get(haiku="metered", journal_rows=1)
        risky = _check(_phase_answer(compliant,
                                     ledger_dir=_ledger(compliant["root"],
                                                        [_row("P1.2", "sonnet")])),
                       "high-risk-model")
        check("iv24 ...and a high-risk task metered on sonnet is clean, which is "
              "what makes iv23 a finding rather than a check that always fires: "
              "%r %r" % (risky["verdict"], risky["breaches"]),
              risky["verdict"] == M.CLEAN and risky["breaches"] == []
              and risky["examined"] == 1)

        risky = _check(_phase_answer(observed, ledger_dir=None),
                       "high-risk-model")
        check("iv25 with NO ledger the check is `partial` and says only the "
              "manifest's routing could be read - a spawn that ignored "
              "`task.model` leaves nothing here, and silence would have read as "
              "compliance: %r" % (risky["gaps"],),
              risky["verdict"] == M.PARTIAL
              and any("no usage ledger" in g for g in risky["gaps"]))

        empty = _ledger(repos.get(haiku="metered", drop_branch=True)["root"], [])
        risky = _check(_phase_answer(repos.get(haiku="metered", drop_branch=True),
                                     ledger_dir=empty), "high-risk-model")
        check("iv26 ...and a ledger with no row for THIS task names the task "
              "rather than passing it: the executor is spawned with the id in its "
              "description precisely so that a row would exist: %r"
              % (risky["gaps"],),
              risky["verdict"] == M.PARTIAL
              and any("P1.2" in g and "no row" in g for g in risky["gaps"]))

        # --- base ref ----------------------------------------------------------
        ref = _check(_phase_answer(clean), "base-ref")
        check("iv27 a phase cut from the development branch is clean, and the "
              "basis names the ancestry test AND the branch it resolved to - a "
              "verdict rendered against the wrong parent is the one mistake this "
              "check could otherwise make in silence: %r" % (ref["basis"],),
              ref["verdict"] == M.CLEAN and "is-ancestor" in ref["basis"]
              and "'main' (meta.developmentBranch)" in ref["basis"])

        wrong = repos.get(bad_base=True)
        ref = _check(_phase_answer(wrong), "base-ref")
        check("iv28 a baseRef that the parent branch does not contain is a "
              "breach - the phase was cut from somewhere else: %r"
              % (ref["breaches"],),
              len(ref["breaches"]) == 1
              and "not an ancestor" in ref["breaches"][0])

        missing = repos.get(no_base_ref=True)
        ref = _check(_phase_answer(missing), "base-ref")
        check("iv29 a branch with NO baseRef recorded is a breach rather than a "
              "gap: step 1b writes it before the branch is cut, so its absence is "
              "the rule being skipped, not evidence going missing: %r %r"
              % (ref["verdict"], ref["breaches"]),
              ref["verdict"] == M.BREACH and len(ref["breaches"]) == 1
              and "recorded no baseRef" in ref["breaches"][0])

        ref = _check(_phase_answer(clean, mutate=_unknown_parent), "base-ref")
        check("iv30 a parent branch this clone does not have is no-basis, and the "
              "line names the branch AND where the name came from: %r"
              % (ref["gaps"],),
              ref["verdict"] == M.NO_BASIS
              and any("no-such-branch" in g and "developmentBranch" in g
                      for g in ref["gaps"]))

        forked = repos.get(parent_branch=BRANCH)
        ref = _check(_phase_answer(forked), "base-ref")
        check("iv31 `phase.parentBranch` is what the check resolves against, not "
              "`meta.developmentBranch` - and the basis says so by naming the "
              "branch and the key. Both parents contain this baseRef, so the "
              "VERDICT cannot tell the two apart and only the basis can: %r"
              % (ref["basis"],),
              ref["verdict"] == M.CLEAN
              and ("%r (phase.parentBranch)" % BRANCH) in ref["basis"])

        ref = _check(_phase_answer(wrong, mutate=_parent_is_main), "base-ref")
        check("iv32 ...and the same repository with the parent forced back to "
              "main is a breach again, which is the pair that proves the resolver "
              "is what decides: %r" % (ref["breaches"],),
              len(ref["breaches"]) == 1)

        # --- evidence-committed -------------------------------------------
        # C3's other half. `audit-state-scope` grades what a commit STAGED;
        # this grades what the committed plan POINTS AT. A pointer names its
        # holder's own record, or a row an earlier release committed; one whose
        # run neither carries is a plan referring to evidence that does not
        # travel with it.
        paired = repos.get(evidence_pointer="paired")
        ec = _check(_phase_answer(paired), "evidence-committed")
        check("iv61 a committed pointer whose row is committed beside it is "
              "clean, and `examined` is asserted - a check that resolved no "
              "pointer at all would otherwise print the calmest word in the "
              "vocabulary: %r" % ((ec["verdict"], ec["examined"]),),
              ec["verdict"] == M.CLEAN and ec["examined"] == 1
              and ec["breaches"] == [], ec["gaps"])

        orphan = repos.get(evidence_pointer="orphan")
        ec = _check(_phase_answer(orphan), "evidence-committed")
        check("iv62 THE FAULT: a pointer committed with no row anywhere is a "
              "BREACH naming the run and the subject - the plan as cloned "
              "refers to evidence the repository does not hold: %r"
              % (ec["breaches"],),
              ec["verdict"] == M.BREACH and len(ec["breaches"]) == 1
              and "RUN-1" in ec["breaches"][0] and "P1.1" in ec["breaches"][0])

        left_out = repos.get(evidence_pointer="uncommitted-row")
        ec = _check(_phase_answer(left_out), "evidence-committed")
        check("iv63 ...and the REALISTIC shape is the same breach: the row is on "
              "the machine that ran the gate, in the working tree, and simply "
              "not in the commit. This is what C3 exists to prevent, and it is "
              "the one a working-tree reader would call fine: %r"
              % (ec["breaches"],),
              ec["verdict"] == M.BREACH and "RUN-1" in ec["breaches"][0])

        own = repos.get(evidence_pointer="record")
        ec = _check(_phase_answer(own), "evidence-committed")
        check("iv69 a committed pointer naming its holder's OWN committed "
              "record is clean with no ledger in the repository at all - the "
              "record is the run's only copy now, and a reader of rows alone "
              "would call every recorded run unbacked: %r"
              % ((ec["verdict"], ec["examined"], ec["breaches"]),),
              ec["verdict"] == M.CLEAN and ec["examined"] == 1
              and ec["breaches"] == [])

        other = repos.get(evidence_pointer="record-other")
        ec = _check(_phase_answer(other), "evidence-committed")
        check("iv70 THE OVER-FIRE TWIN: a holder whose committed record is of "
              "ANOTHER run, and no committed row for the pointer's run, is "
              "still a breach naming the run - a record backs the pointer that "
              "names it, never any pointer of the same subject: %r"
              % (ec["breaches"],),
              ec["verdict"] == M.BREACH and len(ec["breaches"]) == 1
              and "RUN-1" in ec["breaches"][0] and "P1.1" in ec["breaches"][0])

        older = repos.get(evidence_pointer="record-other-row")
        ec = _check(_phase_answer(older), "evidence-committed")
        check("iv71 ...and the same holder with the pointer's run in a "
              "COMMITTED OLDER ROW is clean: the second arm, a plan an earlier "
              "release wrote, still resolves through the ledger it committed: "
              "%r" % ((ec["verdict"], ec["examined"], ec["breaches"]),),
              ec["verdict"] == M.CLEAN and ec["examined"] == 1
              and ec["breaches"] == [])

        plain_repo = repos.get()
        ec = _check(_phase_answer(plain_repo), "evidence-committed")
        check("iv64 a committed plan carrying NO pointer is not-applicable, not "
              "clean - there was nothing to resolve, and saying `clean` would "
              "spend the word on a phase nobody checked: %r" % (ec["verdict"],),
              ec["verdict"] == M.NA and ec["examined"] == 0)

        both = repos.get(evidence_pointer="phase")
        ec = _check(_phase_answer(both), "evidence-committed")
        check("iv65 a PHASE pointer is resolved as well as a task's - the "
              "sign-off gate's own run is the one a reader most wants to follow, "
              "and a check that walked only tasks would clear a phase pointing "
              "at nothing: %r" % ((ec["verdict"], ec["examined"]),),
              ec["verdict"] == M.CLEAN and ec["examined"] == 2)

        torn = repos.get(evidence_pointer="torn")
        ec = _check(_phase_answer(torn), "evidence-committed")
        check("iv67 a committed row that is not readable JSON is a GAP beside a "
              "resolved pointer, never a breach: it says a row could not be "
              "read, and calling that unsupported would accuse the plan of "
              "something the reader could not establish: %r"
              % ((ec["verdict"], ec["gaps"]),),
              ec["verdict"] == M.PARTIAL and ec["breaches"] == []
              and len(ec["gaps"]) == 1 and "not readable" in ec["gaps"][0])

        # REMOVED WHERE IT IS MADE, because this root is a fixture of one case
        # rather than of the block: it is asked one question and never touched
        # again, so leaving it for a later sweep is how a directory outlives the
        # case that explains it.
        nogit = _harness.fixture_root("audit-inv-nogit-")
        try:
            empty, gap_lines = M._committed_run_ids(nogit, "docs/audit/evidence")
        finally:
            _harness.remove_tree(nogit)
        check("iv68 where git will not list the committed evidence directory, "
              "the answer is NO ROWS PLUS A GAP - never an empty set on its "
              "own. Silent emptiness would turn every pointer into a breach "
              "with nothing beside it saying the reader could not look, which "
              "is a false accusation rather than a missed one: %r"
              % ((sorted(empty), gap_lines),),
              empty == set() and len(gap_lines) == 1
              and "unknown" in gap_lines[0])

        outside = repos.get(evidence_pointer="paired", evidence_outside=True)
        ec = _check(_phase_answer(outside), "evidence-committed")
        check("iv66 an evidence directory OUTSIDE the git root is "
              "not-applicable, never a breach. It cannot be committed at all, "
              "so the plan is not at fault for pointing at rows git was never "
              "going to hold - step 4c degrades for exactly this layout: %r"
              % ((ec["verdict"], ec["gaps"]),),
              ec["verdict"] == M.NA and ec["breaches"] == [])

        # --- folding -----------------------------------------------------------
        answer = _phase_answer(rogue)
        check("iv33 the phase answer prefixes every breach with the check that "
              "found it, so a caller printing the list alone still knows which "
              "rule was broken: %r" % (answer["breaches"],),
              all(b.split(":")[0] in M.CHECK_NAMES for b in answer["breaches"])
              and any(b.startswith("commit-scope:") for b in answer["breaches"]))
        check("iv34 ...and every declared check ran, in the declared order - a "
              "check silently dropped would otherwise shorten the list and "
              "shorten the breaches with it",
              [c["name"] for c in answer["checks"]] == list(M.CHECK_NAMES))

        missing_phase = M.check_phase(_mio.load_manifest(clean["manifest"]),
                                      "P404", clean["manifest"], clean["root"],
                                      clean["root"])
        check("iv35 an unknown phase id answers `found: False` rather than an "
              "empty clean report - the caller turns that into exit 2",
              missing_phase["found"] is False
              and missing_phase["breaches"] == [])

        manifest = _mio.load_manifest(rogue["manifest"])
        whole = M.check_manifest(manifest, rogue["manifest"], rogue["root"],
                                 rogue["root"])
        check("iv36 check_manifest looks only at phases that STARTED, and names "
              "the ones it skipped - 'no breaches' over a manifest whose phases "
              "were all skipped is a claim about nothing: %r %r"
              % (whole["checked"], whole["skipped"]),
              whole["checked"] == ["P1"] and whole["skipped"] == ["P2"])
        check("iv37 ...and its breaches carry the phase id as well as the check "
              "name, because a gate prints this list and nothing else: %r"
              % (whole["breaches"],),
              whole["breaches"]
              and all(b.startswith("P1 ") for b in whole["breaches"]))
        check("iv38 started_phases counts a recorded commit as started even with "
              "no branch left to look at - which is what a finished, merged and "
              "deleted phase looks like",
              M.started_phases({"phases": [
                  {"id": "A", "tasks": [{"id": "A.1", "commit": "abc"}]},
                  {"id": "B", "tasks": [{"id": "B.1"}]}]}) == ["A"])

        # --- structured keys ----------------------------------------------------
        keyed = [c for c in whole["phases"][0]["checks"] if c["breaches"]]
        check("ik1 every breach carries a structured key beside its sentence, "
              "one per line, and no key is the sentence itself - a baseline "
              "matches the key and only ever shows the line: %r"
              % ([c["keys"] for c in keyed],),
              keyed and all(len(c["keys"]) == len(c["breaches"]) for c in keyed)
              and all(k["subject"] and k["subject"] != line
                      for c in keyed for k, line in zip(c["keys"], c["breaches"])))
        try:
            M.result("commit-scope", "b", ["a bare sentence"], [], 1)
            refused = False
        except TypeError:
            refused = True
        check("ik2 ...and a breach built without found() is refused at once, so "
              "a check cannot ship a breach no baseline could match", refused)

        # --- the live pairing re-check is the phase's own ------------------------
        lines = [
            "task P1.1: file 'src/a.py' %s (fileIndex['src/a.py'] must include "
            "'P1.1')" % (M._crossrefs.FILEINDEX_PAIRING,),
            "task P9.3: file 'src/z.py' %s (fileIndex['src/z.py'] must include "
            "'P9.3')" % (M._crossrefs.FILEINDEX_PAIRING,),
            "fileIndex['src/a.py']: task 'P1.7' does not exist",
        ]
        own = M.own_pairing_findings(lines, {"tasks": [{"id": "P1.1"}]})
        check("ik3 the pairing re-check keeps only rows naming THIS phase's "
              "tasks - another phase mid-flight has unpaired rows by "
              "construction, and they are not this phase's breach: %r" % (own,),
              own == [lines[0]])

        # --- a validator finding keys on its locus and ids ---------------------
        said = ("task P1.1: file 'src/a.py' %s (fileIndex['src/a.py'] must include "
                "'P1.1')" % (M._crossrefs.FILEINDEX_PAIRING,))
        reworded = ("task P1.1: file 'src/a.py' is not paired in the index "
                    "(fileIndex['src/a.py'] must list 'P1.1')")
        elsewhere = said.replace("src/a.py", "src/b.py")
        check("ik4 a REWORDED validator finding keys the same - its locus and the "
              "ids it quotes are the finding, the sentence is how it is said "
              "today - while one about another file does not: %r"
              % (M._validator_subject(said),),
              M._validator_subject(said) == M._validator_subject(reworded)
              and M._validator_subject(said) != M._validator_subject(elsewhere)
              and "missing" not in M._validator_subject(said))
        check("ik5 ...and a validator that crashed is keyed on that fact, never on "
              "the exception's text",
              M._validator_subject(M._VALIDATOR_CRASH % ("boom 1",))
              == M._validator_subject(M._VALIDATOR_CRASH % ("other 2",)))

        # --- every breach site builds its breach with found() ------------------
        tree = ast.parse(open(M.__file__, encoding="utf-8").read())
        visited, bare = _breach_sites(tree)
        founds = sum(1 for n in ast.walk(tree) if _is_found(n))
        check("ik6 every breach this module appends, extends, adds with += or "
              "passes to result() - under whatever name result() is handed - is "
              "a found() call, read from the syntax tree so a bare sentence on a "
              "path only a live repository reaches fails CI: %d site(s) visited, "
              "%d found() call(s), bare at lines %r" % (visited, founds, bare),
              bare == [] and visited > 0 and visited == founds)

        # --- local evidence goes stale on the clone that wrote it --------------
        def _history(breaches):
            return {"found": True, "phaseId": "P7", "branch": "b", "breaches": [],
                    "gaps": [], "checks": [M.result("branch-history", "b",
                                                    breaches, [], 1)]}
        gone = {"phase": "P7", "check": "branch-history", "subject": "stash x",
                "sha": None, "breach": "y", "clone": "clone-a"}
        here = M.compare_baseline([gone], _history([]), "clone-a")
        there = M.compare_baseline([gone], _history([]), "clone-b")
        check("ik7 an entry read from a clone's own evidence goes stale ON THAT "
              "CLONE and is set aside on any other: %r / %r"
              % (len(here["unmatched"]), there["notComparedWhy"]),
              len(here["unmatched"]) == 1
              and there["unmatched"] == []
              and there["notComparedWhy"] == {M.NOT_COMPARED_LOCAL: 1})
        stamped = M.fingerprints(_history([
            M.found("stash", "stash x", local=True),
            M.found("pushed", "remote r")]), "clone-a")
        check("ik8 ...and the clone is stamped per BREACH, only on the local ones: "
              "%r" % ([(e["subject"], e["clone"]) for e in stamped],),
              [(e["subject"], e["clone"]) for e in stamped]
              == [("remote r", None), ("stash x", "clone-a")])

        # --- the clone id is a token the clone carries --------------------------
        home = _harness.fixture_root("clone-id-")
        try:
            spot = os.path.join(home, "repo")
            _harness.git(None, "init", "-q", spot, prefix=("git",))
            before = M.clone_id(spot)
            minted = M.clone_id(spot, create=True)
            moved = os.path.join(home, "moved")
            shutil.move(spot, moved)
            after_move = M.clone_id(moved)
            _harness.git(None, "init", "-q", spot, prefix=("git",))
            same_path = M.clone_id(spot, create=True)
        finally:
            _harness.remove_tree(home)
        check("ik12 the clone id is minted only when asked, moves WITH the clone "
              "- a clone read from a new path is still itself - and a second "
              "clone made at the SAME path is a different clone: %r"
              % ((before, minted, after_move, same_path),),
              before is None and minted and after_move == minted
              and same_path and same_path != minted
              and "/" not in minted and home not in minted)
        home = _harness.fixture_root("clone-id-empty-")
        try:
            spot = os.path.join(home, "repo")
            _harness.git(None, "init", "-q", spot, prefix=("git",))
            common = os.path.dirname(M._locks.lock_dir(spot))
            with open(os.path.join(common, M.CLONE_ID_NAME), "w") as fh:
                fh.write("")
            empty_read = M.clone_id(spot)
            healed = M.clone_id(spot, create=True)
            litter = [n for n in os.listdir(common) if n.startswith(".clone-id-")]
            real_clone_id = M.clone_id
            M.clone_id = lambda _root, create=False: None
            try:
                target = os.path.join(home, "baseline.json")
                written, why = M.write_baseline(
                    target, _history([M.found("stash", "stash x", local=True)]),
                    {"phases": [{"id": "P7", "status": "done"}]}, spot)
            finally:
                M.clone_id = real_clone_id
        finally:
            _harness.remove_tree(home)
        check("ik16 an EMPTY token file - a truncation, or a write that never "
              "landed - reads as no id, and the next minting replaces it instead "
              "of reading empty for ever; the publish leaves no sibling behind: "
              "%r" % ((empty_read, healed, litter),),
              empty_read is None and healed and litter == [])
        check("ik17 ...and a baseline write with a local breach and no clone id "
              "is REFUSED, never stored under no clone where every other clone "
              "would compare it: %r" % (why,),
              written is None and why and "no id" in why)
        pair = [dict(gone, clone="clone-a"), dict(gone, clone="clone-b")]
        held = M.compare_baseline(pair, _history([
            M.found("stash", "stash x", local=True)]), "clone-a")
        check("ik13 two clones' local entries with one subject stay two entries - "
              "the clone is in the key - so the one this clone wrote matches and "
              "the other is set aside, not re-stamped: %r"
              % ((held["matched"], held["notComparedWhy"], held["new"]),),
              held["matched"] == 1 and held["new"] == []
              and held["notComparedWhy"] == {M.NOT_COMPARED_LOCAL: 1}
              and len(set(M.baseline_key(e) for e in pair)) == 2)

        # --- a validator finding's key is its rule, locus and ids --------------
        acme = _mio.load_manifest(os.path.join(
            str(_output.REPO_ROOT), "examples", "acme-store",
            "audit-plan.json"))
        task = acme["phases"][0]["tasks"][0]
        task["status"] = "bogus"
        task["blockedBy"] = [5]
        task["dependsOn"] = [5]
        found_now = M._rules.validate(acme)[0]
        status_line = [x for x in found_now if "'bogus'" in x]
        widened = [str(x).replace("'cancelled']", "'cancelled', 'parked']")
                   for x in status_line]
        widened = [_output.finding(_output.finding_code(status_line[0]), x)
                   for x in widened]
        check("ik9 a status finding keys the SAME after one value is appended to "
              "the allowed list it quotes - the vocabulary is the validator's, "
              "not the finding's: %r"
              % ([M._validator_subject(x) for x in status_line + widened],),
              len(status_line) == 1
              and M._validator_subject(status_line[0])
              == M._validator_subject(widened[0]))
        same_locus = [x for x in found_now
                      if "entry must be a string id" in x]
        keys = set(M._validator_subject(x) for x in same_locus)
        check("ik10 two findings on ONE locus from different rules key "
              "differently - a key without the rule would let a new rule's "
              "finding be absorbed by an old one's baseline entry: %r"
              % (sorted(keys),),
              len(same_locus) == 2 and len(keys) == 2)
        import _manifest_vocab as _vocab
        origin_task = {"id": "P1.1", "ado": {"origin": "sideways"}}
        said_origin = []
        _vocab._check_ado(origin_task, "task P1.1", said_origin)
        real_origin = _vocab.ADO_ORIGIN
        _vocab.ADO_ORIGIN = tuple(real_origin) + ("imported",)
        try:
            grown_origin = []
            _vocab._check_ado(origin_task, "task P1.1", grown_origin)
        finally:
            _vocab.ADO_ORIGIN = real_origin
        check("ik14 an allowed-values list spelled WITHOUT brackets - `one of 'a', "
              "'b'` - leaves the key too: one value appended to ADO_ORIGIN does "
              "not re-key the finding: %r"
              % ([M._validator_subject(x) for x in said_origin + grown_origin],),
              len(said_origin) == 1 and len(grown_origin) == 1
              and said_origin[0] != grown_origin[0]
              and M._validator_subject(said_origin[0])
              == M._validator_subject(grown_origin[0])
              and "sideways" in M._validator_subject(said_origin[0]))
        dotted = [_output.finding("fields.template.object-field-reference",
                                  "meta.ado.fields.%s must be an object of field "
                                  "reference name -> literal value, got list"
                                  % (k,)) for k in ("x", "y")]
        check("ik15 a finding with no `: ` keys on the dotted path it opens with, "
              "so two fields' findings under one rule stay two: %r"
              % ([M._validator_subject(x) for x in dotted],),
              M._validator_subject(dotted[0]) != M._validator_subject(dotted[1]))
        check("ik11 ...and every finding validate() returned carries the code of "
              "the rule that raised it: %r"
              % ([str(x)[:40] for x in found_now
                  if not _output.finding_code(x)],),
              found_now and all(_output.finding_code(x) for x in found_now))
        _trailer_cases(check)
        _carrier_cases(check)
    finally:
        repos.close()


def _nonce_row(root, action, nonce, target):
    """A row naming its commit by nonce, the way a scoped commit writes it."""
    return _journal_io.append(root, {
        "action": action, "actor": {"via": "fixture"}, "target": target,
        "summary": "committed as the commit carrying the fixture's trailer",
        "details": {"phaseId": "P1", M.NONCE_KEY: nonce}})


def _commit_carrying(root, paths, header, nonce):
    """Stage `paths` and commit them with the row trailer; returns the SHA."""
    _git(root, "add", "--", *paths)
    _git(root, "commit", "-q", "-m", header, "-m",
         "%s: %s" % (M.ROW_TRAILER, nonce))
    return _head(root)


# --- a row inside the commit it names -------------------------------------------
def _trailer_cases(check):
    tmp = _harness.fixture_root("audit-inv-trailer-")
    try:
        root = os.path.join(tmp, "repo")
        os.makedirs(root)
        fx = build(root)
        audit = fx["audit"]
        _evidence_file(audit, "failed")
        _nonce_row(root, M.ACTION_STATE_COMMITTED, "aaaa000000000001",
                   "docs/audit/evidence")
        sha = _commit_carrying(root, ["docs/audit/phases/P1.json",
                                      "docs/audit/evidence",
                                      "docs/audit/journal"],
                               "chore(audit-state): phase P1 - fixture",
                               "aaaa000000000001")
        shas, unnamed, why, unresolved = M.audit_state_commits(
            root, "P1", git_root=root)[:4]
        check("it1 a row keyed by a nonce resolves to the commit whose message "
              "carries `%s: <nonce>` - the row is inside that commit and so "
              "cannot hold its SHA: %r" % (M.ROW_TRAILER, (shas, why)),
              shas == [sha] and unnamed == 0 and why == "" and unresolved == [])
        state = _check(_phase_answer(fx), "audit-state-scope")
        check("it2 ...and `audit-state-scope` grades that commit, found through "
              "the trailer, CLEAN with one commit examined - the row and the "
              "journal file holding it are both inside it: %r / %r"
              % (state["verdict"], state["gaps"]),
              state["verdict"] == M.CLEAN and state["examined"] == 1)

        _git(root, "commit", "-q", "--amend", "--no-edit",
             "--date", "2026-01-02T00:00:00Z")
        rewritten = _head(root)
        again = M.audit_state_commits(root, "P1", git_root=root)[0]
        check("it3 ...and the row still names the commit it is inside after the "
              "commit is REWRITTEN - an amend here, a rebase in the field - "
              "because the message travels with the commit where a SHA does "
              "not: %r -> %r" % (sha, again),
              rewritten != sha and again == [rewritten])

        _nonce_row(root, M.ACTION_STATE_COMMITTED, "bbbb000000000002",
                   "docs/audit/evidence")
        shas, _u, why, unresolved = M.audit_state_commits(
            root, "P1", git_root=root)[:4]
        state = _check(_phase_answer(fx), "audit-state-scope")
        check("it4 a nonce NO commit in this history carries is `unresolved` "
              "and a gap, never dropped and never a clean pass - a row claiming "
              "a commit this checkout cannot find is a claim without its basis: "
              "%r / %r / %r" % (unresolved, state["verdict"], state["gaps"]),
              unresolved == ["bbbb000000000002"] and shas == [rewritten]
              and state["verdict"] != M.CLEAN
              and any("bbbb000000000002" in g for g in state["gaps"]))

        _journal_io.append(root, {
            "action": M.ACTION_COMMIT_WITHDRAWN, "actor": {"via": "fixture"},
            "target": "P1", "summary": "the commit was refused",
            "details": {"phaseId": "P1", M.NONCE_KEY: "bbbb000000000002",
                        "reason": "a hook refused it"}})
        shas, _u, why, unresolved = M.audit_state_commits(
            root, "P1", git_root=root)[:4]
        state = _check(_phase_answer(fx), "audit-state-scope")
        check("it5 ...and once a row WITHDRAWS that nonce the reader drops the "
              "claim instead of reporting it: the commit was never made, and "
              "there is nothing to grade - the pair for it4 over one row: "
              "%r / %r / %r" % (unresolved, state["verdict"], state["gaps"]),
              unresolved == [] and shas == [rewritten]
              and state["verdict"] == M.CLEAN and state["gaps"] == [])

        index = _mio.read_json(fx["manifest"])
        index["fileIndex"]["src/widened.py"] = ["P1.2"]
        _write_json(fx["manifest"], index)
        _nonce_row(root, M.ACTION_INDEX_COMMITTED, "cccc000000000003",
                   "docs/audit/audit-plan.json")
        _commit_carrying(root, ["docs/audit/audit-plan.json",
                                "docs/audit/journal"],
                         "chore(audit-index): phase P1 - fixture",
                         "cccc000000000003")
        scope = _check(_phase_answer(fx), "index-scope")
        check("it6 an index commit carrying the journal file that holds its own "
              "row is CLEAN - the journal is the one path beside the index it "
              "may carry, because the row naming the commit is in it: %r / %r"
              % (scope["verdict"], scope["breaches"]),
              scope["verdict"] == M.CLEAN and scope["examined"] == 1
              and scope["breaches"] == [])

        _write(os.path.join(root, "src", "a.py"), "a = 9  # swept in\n")
        _nonce_row(root, M.ACTION_INDEX_COMMITTED, "dddd000000000004",
                   "docs/audit/audit-plan.json")
        _commit_carrying(root, ["src/a.py", "docs/audit/journal"],
                         "chore(audit-index): phase P1 - fixture",
                         "dddd000000000004")
        scope = _check(_phase_answer(fx), "index-scope")
        check("it7 ...and the journal allowance widens nothing else: the same "
              "class carrying a source file beside the journal is still a "
              "breach naming that file - the pair for it6: %r"
              % (scope["breaches"],),
              scope["verdict"] == M.BREACH and len(scope["breaches"]) == 1
              and "src/a.py" in scope["breaches"][0])

        # A SQUASH MERGE INDENTS EVERY SQUASHED BODY, trailer included.
        _nonce_row(root, M.ACTION_STATE_COMMITTED, "eeee000000000005",
                   "docs/audit/evidence")
        _git(root, "add", "--", "docs/audit/journal")
        _git(root, "commit", "-q", "-m", "squashed", "-m",
             "    chore(audit-state): phase P1 - fixture\n\n"
             "    %s: eeee000000000005" % (M.ROW_TRAILER,))
        squashed = _head(root)
        found, _why = M.commits_carrying(root, ["eeee000000000005"])
        check("it8 a trailer INDENTED the way a squash merge writes a squashed "
              "commit's body still resolves - that commit really does contain "
              "the row: %r" % (found,),
              found == {"eeee000000000005": [squashed]})

        # A COMMIT CHERRY-PICKED ALONGSIDE ITSELF: both copies reachable.
        _git(root, "checkout", "-q", "-b", "side")
        _evidence_file(audit, "passed")
        _write(os.path.join(audit, "evidence", "side.jsonl"), "{}\n")
        _nonce_row(root, M.ACTION_STATE_COMMITTED, "ffff000000000006",
                   "docs/audit/evidence")
        picked = _commit_carrying(root, ["docs/audit/evidence",
                                         "docs/audit/journal"],
                                  "chore(audit-state): phase P1 - side",
                                  "ffff000000000006")
        _git(root, "checkout", "-q", "-")
        # The line moves on first, so the pick lands on a different parent and
        # is a different commit - picked in the same second onto the same
        # parent it would hash to the very same object.
        _write(os.path.join(root, "README.md"), "moved on\n")
        _git(root, "commit", "-q", "-am", "fixture: the line moved on")
        _git(root, "cherry-pick", picked)
        copy = _head(root)
        _git(root, "merge", "-q", "--no-edit", "side")
        found, _why = M.commits_carrying(root, ["ffff000000000006"])
        shas, _u, _w, unresolved = M.audit_state_commits(
            root, "P1", git_root=root)[:4]
        state = _check(_phase_answer(fx), "audit-state-scope")
        check("it9 a commit cherry-picked alongside itself is carried by BOTH "
              "copies, and the reader returns both and grades every commit it "
              "returns: %r / %r / examined %r"
              % (found, shas, state["examined"]),
              state["examined"] == len(shas) and
              sorted(found.get("ffff000000000006", [])) == sorted([picked, copy])
              and picked in shas and copy in shas and unresolved == [])
    finally:
        _harness.remove_tree(tmp)


def _breach_sites(tree):
    """`(visited, bare)` over every place a breach enters a check's answer.

    A breach list is any name a function hands `result()` as its breaches - the
    third positional argument or `breaches=` - and a site is each item that
    reaches such a name: an `append`, an `extend` or `+=` of a list, tuple or
    comprehension, or a list written into the `result()` call itself. An
    `extend` of anything else cannot be read here and counts as bare.
    """
    visited, bare = 0, []
    for fn in [n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)]:
        names, literal = set(), []
        for call in ast.walk(fn):
            if not (isinstance(call, ast.Call) and isinstance(call.func, ast.Name)
                    and call.func.id == "result"):
                continue
            arg = call.args[2] if len(call.args) > 2 else next(
                (k.value for k in call.keywords if k.arg == "breaches"), None)
            if isinstance(arg, ast.Name):
                names.add(arg.id)
            elif isinstance(arg, (ast.List, ast.Tuple)):
                literal.append(arg)
        items = []
        for arg in literal:
            items.extend(arg.elts)
        for node in ast.walk(fn):
            if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                    and node.func.attr in ("append", "extend")
                    and isinstance(node.func.value, ast.Name)
                    and node.func.value.id in names and node.args):
                arg = node.args[0]
                if node.func.attr == "append":
                    items.append(arg)
                else:
                    items.extend(_spread(arg))
            elif (isinstance(node, ast.AugAssign) and isinstance(node.op, ast.Add)
                  and isinstance(node.target, ast.Name)
                  and node.target.id in names):
                items.extend(_spread(node.value))
        for item in items:
            visited += 1
            if not _is_found(item):
                bare.append(getattr(item, "lineno", fn.lineno))
    return visited, bare


def _spread(arg):
    if isinstance(arg, (ast.List, ast.Tuple)):
        return list(arg.elts)
    if isinstance(arg, (ast.ListComp, ast.GeneratorExp)):
        return [arg.elt]
    return [arg]


def _is_found(node):
    return (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
            and node.func.id == "found")


# --- the in-memory mutations the both-directions cases use --------------------
def _drop_file(manifest):
    manifest["phases"][0]["tasks"][0]["files"] = []


def _declare_dir(manifest):
    manifest["phases"][0]["tasks"][0]["files"] = ["src"]


def _declare_dir_slash(manifest):
    manifest["phases"][0]["tasks"][0]["files"] = ["src/"]


def _declare_other_dir(manifest):
    manifest["phases"][0]["tasks"][0]["files"] = ["docs/screenshots"]


def _fake_sha(manifest):
    for task in manifest["phases"][0]["tasks"]:
        task["commit"] = "0" * 40


def _no_commits(manifest):
    for task in manifest["phases"][0]["tasks"]:
        task["commit"] = None


def _no_branch(manifest):
    manifest["phases"][0]["branch"] = None


def _unknown_parent(manifest):
    manifest["meta"]["developmentBranch"] = "no-such-branch"


def _parent_is_main(manifest):
    manifest["phases"][0]["parentBranch"] = PARENT


# --- a row whose commit another commit absorbed ---------------------------------
def _squashed_side(tmp, name, message=None, scoped_first=False, kind="index"):
    """A clean side branch - a work commit and a scoped commit carrying its own
    row - squash-merged onto the phase branch. Returns (fx, squash sha).

    `scoped_first` puts the scoped commit BEFORE the work: git lists squashed
    commits newest first, so its trailer then ENDS the squash message and only
    the subject header tells the squash from the commit it absorbed. `kind` is
    "index" (a manifest-index commit) or "state" (an audit-state commit)."""
    root = os.path.join(tmp, name)
    os.makedirs(root)
    fx = build(root)
    branch = _git(root, "rev-parse", "--abbrev-ref", "HEAD").strip()
    _git(root, "checkout", "-q", "-b", "side")

    def work():
        _write(os.path.join(root, "src", "a.py"), "a = 42\n")
        _git(root, "add", "--", "src/a.py")
        _git(root, "commit", "-q", "-m", "fix(P1.2): audit - work")

    def scoped():
        if kind == "state":
            _evidence_file(fx["audit"], "failed")
            _nonce_row(root, M.ACTION_STATE_COMMITTED, "5a5a000000000001",
                       "docs/audit/evidence")
            _commit_carrying(root, ["docs/audit/evidence", "docs/audit/journal"],
                             "chore(audit-state): phase P1 - fixture",
                             "5a5a000000000001")
            return
        index = _mio.read_json(fx["manifest"])
        index["fileIndex"]["src/widened.py"] = ["P1.2"]
        _write_json(fx["manifest"], index)
        _nonce_row(root, M.ACTION_INDEX_COMMITTED, "5a5a000000000001",
                   "docs/audit/audit-plan.json")
        _commit_carrying(root, ["docs/audit/audit-plan.json",
                                "docs/audit/journal"],
                         "chore(audit-index): phase P1 - fixture",
                         "5a5a000000000001")

    for step in ((scoped, work) if scoped_first else (work, scoped)):
        step()
    _git(root, "checkout", "-q", branch)
    _git(root, "merge", "-q", "--squash", "side")
    if message is None:
        _git(root, "commit", "-q", "--no-edit")
    else:
        _git(root, "commit", "-q", "-m", message[0], "-m", message[1])
    _git(root, "branch", "-D", "-q", "side")
    return fx, _head(root)


def _carrier_cases(check):
    tmp = _harness.fixture_root("audit-inv-carrier-")
    try:
        fx, squash = _squashed_side(tmp, "squash")
        scope = _check(_phase_answer(fx), "index-scope")
        check("it10 after a real `git merge --squash` of a clean side branch the "
              "squash commit is NOT graded as the index commit it absorbed - no "
              "breach over the work it also carries - and the gap names the "
              "absorbing commit: %r / %r / %r"
              % (scope["verdict"], scope["breaches"], scope["gaps"]),
              scope["breaches"] == [] and scope["verdict"] != M.BREACH
              and any(squash[:12] in g for g in scope["gaps"]))
        check("it11 ...and it is not PASSED either: a row naming a commit this "
              "history absorbed is a gap, so the check is not `clean` and did not "
              "count the carrier as examined: %r / examined %r"
              % (scope["verdict"], scope["examined"]),
              scope["verdict"] != M.CLEAN and scope["examined"] == 0)
        gap = " ".join(scope["gaps"])
        check("it19 a carrier that failed BOTH tests keeps the squash reading, "
              "names both tests, and ends its sentence: %r" % (scope["gaps"],),
              "subject does not open" in gap
              and "not in its last paragraph" in gap
              and "squash" in gap and "not in this history" in gap
              and gap.rstrip().endswith("that commit's"))

        # THE SAME ABSORPTION WITH A MESSAGE THAT KEEPS THE CLASS HEADER but
        # moves the trailer out of the last paragraph, as a forge's squash does.
        fx, squash = _squashed_side(
            tmp, "squash-header",
            ("chore(audit-index): phase P1 - squashed",
             "Audit-Row: 5a5a000000000001\n\nand the work beside it"))
        scope = _check(_phase_answer(fx), "index-scope")
        gap = " ".join(scope["gaps"])
        check("it12 a carrier whose subject opens with the class header but whose "
              "trailer is not in its LAST paragraph is absorbed too - a gap "
              "naming it, never a breach - and, nothing else carrying the row "
              "having been graded, its cause offers BOTH readings such a carrier "
              "has - the scoped commit with a paragraph added after its trailer, "
              "or a squash that kept its subject - and claims no absence: %r / %r"
              % (scope["breaches"], scope["gaps"]),
              scope["breaches"] == []
              and any(squash[:12] in g for g in scope["gaps"])
              and "paragraph added after its trailer block" in gap
              and "squash that kept its subject" in gap
              and "not in this history" not in gap)

        # A GENUINE SCOPED COMMIT whose trailer line is indented (the stripped
        # form), in its last paragraph: graded, and clean.
        root = os.path.join(tmp, "genuine")
        os.makedirs(root)
        fx = build(root)
        index = _mio.read_json(fx["manifest"])
        index["fileIndex"]["src/widened.py"] = ["P1.2"]
        _write_json(fx["manifest"], index)
        _nonce_row(root, M.ACTION_INDEX_COMMITTED, "6b6b000000000002",
                   "docs/audit/audit-plan.json")
        _git(root, "add", "--", "docs/audit/audit-plan.json", "docs/audit/journal")
        _git(root, "commit", "-q", "-m", "chore(audit-index): phase P1 - fixture",
             "-m", "Co-Authored-By: A <a@example.com>\n    %s: 6b6b000000000002"
             % (M.ROW_TRAILER,))
        scope = _check(_phase_answer(fx), "index-scope")
        check("it13 a genuine index commit - its class header, the trailer an "
              "INDENTED line of its last paragraph - is still graded, and clean: "
              "%r / examined %r / %r"
              % (scope["verdict"], scope["examined"], scope["gaps"]),
              scope["verdict"] == M.CLEAN and scope["examined"] == 1)

        # THE ORDER ONLY THE HEADER DECIDES: the index commit first and work
        # after it, so the squash message ENDS with the index commit's trailer.
        fx, squash = _squashed_side(tmp, "squash-scoped-first",
                                    scoped_first=True)
        body = _git(fx["root"], "log", "-1", "--format=%B").strip()
        scope = _check(_phase_answer(fx), "index-scope")
        check("it14 a squash whose message ENDS with the index commit's trailer "
              "- the index commit first, then work - is still a gap naming the "
              "squash and no breach: its subject lacks the class header, and "
              "that is the only thing telling it from the commit it absorbed: "
              "%r / %r / last line %r"
              % (scope["breaches"], scope["gaps"], body.splitlines()[-1:]),
              body.splitlines()[-1].strip().startswith(M.ROW_TRAILER)
              and scope["breaches"] == [] and scope["examined"] == 0
              and any(squash[:12] in g for g in scope["gaps"]))
        gap = " ".join(scope["gaps"])
        check("it18 a carrier that failed ONLY the header test is read as a "
              "commit that absorbed the scoped one - a squash - and, nothing "
              "else having resolved, the named commit is not in this history as "
              "a commit of its own; a note after the trailer, which fails the "
              "other test, is not offered: %r" % (scope["gaps"],),
              "subject does not open" in gap
              and "not in its last paragraph" not in gap
              and "squash" in gap and "not in this history" in gap
              and "paragraph added" not in gap
              and gap.rstrip().endswith("that commit's"))

        # THE AUDIT-STATE HALF, which wires its own header and its own gap line.
        fx, squash = _squashed_side(tmp, "squash-state", kind="state")
        state = _check(_phase_answer(fx), "audit-state-scope")
        check("it15 an audit-state commit squash-merged together with work is a "
              "gap naming the squash and no breach, as the index half is: "
              "%r / %r / %r"
              % (state["verdict"], state["breaches"], state["gaps"]),
              state["breaches"] == [] and state["examined"] == 0
              and any(squash[:12] in g for g in state["gaps"]))

        # A GENUINE COMMIT WHOSE MESSAGE GAINED A NOTE after its trailer block.
        root = os.path.join(tmp, "noted")
        os.makedirs(root)
        fx = build(root)
        index = _mio.read_json(fx["manifest"])
        index["fileIndex"]["src/widened.py"] = ["P1.2"]
        _write_json(fx["manifest"], index)
        _nonce_row(root, M.ACTION_INDEX_COMMITTED, "7c7c000000000003",
                   "docs/audit/audit-plan.json")
        _git(root, "add", "--", "docs/audit/audit-plan.json",
             "docs/audit/journal")
        _git(root, "commit", "-q", "-m", "chore(audit-index): phase P1 - fixture",
             "-m", "%s: 7c7c000000000003" % (M.ROW_TRAILER,),
             "-m", "a note a commit-msg hook appended")
        noted = _head(root)
        scope = _check(_phase_answer(fx), "index-scope")
        gap = " ".join(scope["gaps"])
        check("it16 a genuine index commit whose message gained a paragraph after "
              "its trailer is not graded, and the gap says WHICH test it failed - "
              "the trailer is not in its last paragraph - naming it, and does "
              "not claim its subject lacks the header: %r" % (scope["gaps"],),
              scope["breaches"] == [] and noted[:12] in gap
              and "not in its last paragraph" in gap
              and "subject does not open" not in gap
              and "not in this history" not in gap
              and "paragraph added after its trailer block" in gap
              and "squash that kept its subject" in gap
              and "copy of the scoped commit" not in gap)

        # A ROW WITH A SCOPED COMMIT THAT RESOLVED *AND* A SECOND CARRIER.
        root = os.path.join(tmp, "both")
        os.makedirs(root)
        fx = build(root)
        index = _mio.read_json(fx["manifest"])
        index["fileIndex"]["src/widened.py"] = ["P1.2"]
        _write_json(fx["manifest"], index)
        _nonce_row(root, M.ACTION_INDEX_COMMITTED, "8d8d000000000004",
                   "docs/audit/audit-plan.json")
        genuine = _commit_carrying(root, ["docs/audit/audit-plan.json",
                                          "docs/audit/journal"],
                                   "chore(audit-index): phase P1 - fixture",
                                   "8d8d000000000004")
        _git(root, "commit", "-q", "--allow-empty", "-m",
             "Squashed commit of the following:", "-m",
             "    chore(audit-index): phase P1 - fixture\n\n"
             "    %s: 8d8d000000000004" % (M.ROW_TRAILER,))
        extra = _head(root)
        scope = _check(_phase_answer(fx), "index-scope")
        gap = " ".join(scope["gaps"])
        check("it17 when the row's scoped commit resolved and was graded and a "
              "SECOND commit also carries its trailer, the gap names both - the "
              "graded one as graded - and does not say the commit is not in this "
              "history: %r / examined %r" % (scope["gaps"], scope["examined"]),
              scope["examined"] == 1 and extra[:12] in gap
              and genuine[:12] in gap and "not in this history" not in gap
              and "subject does not open" in gap)

        # A GRADED GENUINE COMMIT AND A HEADER-KEPT COPY WITH A NOTE: the copy
        # cannot be the scoped commit, because that one was graded.
        root = os.path.join(tmp, "copy-with-note")
        os.makedirs(root)
        fx = build(root)
        index = _mio.read_json(fx["manifest"])
        index["fileIndex"]["src/widened.py"] = ["P1.2"]
        _write_json(fx["manifest"], index)
        _nonce_row(root, M.ACTION_INDEX_COMMITTED, "9e9e000000000005",
                   "docs/audit/audit-plan.json")
        genuine = _commit_carrying(root, ["docs/audit/audit-plan.json",
                                          "docs/audit/journal"],
                                   "chore(audit-index): phase P1 - fixture",
                                   "9e9e000000000005")
        _git(root, "commit", "-q", "--allow-empty", "-m",
             "chore(audit-index): phase P1 - fixture", "-m",
             "%s: 9e9e000000000005" % (M.ROW_TRAILER,), "-m",
             "(cherry picked, with a note)")
        copy = _head(root)
        scope = _check(_phase_answer(fx), "index-scope")
        gap = " ".join(scope["gaps"])
        check("it20 when the row's scoped commit was graded, a header-kept carrier "
              "whose trailer is not last is named as a COPY of it - a cherry-pick "
              "or a rebase - and not as possibly the scoped commit itself: %r"
              % (scope["gaps"],),
              scope["examined"] == 1 and copy[:12] in gap and genuine[:12] in gap
              and "copy of the scoped commit" in gap
              and "may be the scoped commit itself" not in gap
              and "not in this history" not in gap)
    finally:
        _harness.remove_tree(tmp)


def _landing_repo(tmp, name):
    """`(manifest path, root)` - a committed single-file plan whose one phase
    records a branch and has not landed."""
    root = os.path.join(tmp, name)
    os.makedirs(os.path.join(root, "docs", "audit"))
    phase = _phase("P1", [])
    phase.update(branch="audit/p1", status="in_progress")
    path = os.path.join(root, "docs", "audit", "audit-plan.json")
    _write_json(path, {"meta": {"developmentBranch": "main"}, "phases": [phase]})
    for argv in (["init", "-q"], ["symbolic-ref", "HEAD", "refs/heads/main"],
                 ["config", "user.email", "fixture@example.com"],
                 ["config", "user.name", "Fixture"],
                 ["config", "commit.gpgsign", "false"],
                 ["add", "-A"], ["commit", "-q", "-m", "plan"]):
        _git(root, *argv)
    return path, root


def _land(path, when="2026-01-02T00:00:00Z"):
    """What a landing writes into the parent's copy: `mergedAt` and `done`."""
    with open(path, encoding="utf-8") as fh:
        body = json.load(fh)
    body["phases"][0].update(mergedAt=when, status="done")
    _write_json(path, body)


def _named(answer, name):
    """The check called `name` in `answer`, or None - an absent check is a
    failing case, never a raise that ends the block."""
    return next((c for c in answer.get("checks") or [] if c["name"] == name),
                None)


def _landing_cases(check):
    """`landing-committed`: a landed phase whose stamp is in the working tree
    and not in HEAD's commit of the plan - asked by the library, so the gate
    and the CLI read one answer."""
    tmp = _harness.fixture_root("inv-landing-")
    try:
        path, root = _landing_repo(tmp, "dirty")
        _land(path)
        manifest = _mio.load_manifest(path)
        answer = M.check_phase(manifest, "P1", path, root, root)
        got = _named(answer, "landing-committed")
        said = " ".join((got or {}).get("breaches") or [])
        check("ln1 the library's check_phase answers landing-committed: a landed "
              "phase whose status and mergedAt are uncommitted is a breach naming "
              "the file and the stamp, carried into the phase's breach lines: %r"
              % (((got or {}).get("verdict"), said),),
              (got or {}).get("verdict") == M.BREACH
              and "docs/audit/audit-plan.json" in said
              and "2026-01-02T00:00:00Z" in said
              and any(b.startswith("landing-committed: ")
                      for b in answer.get("breaches") or []))
        everything = M.check_manifest(manifest, path, root, root)
        check("ln2 ...and check_manifest - what /audit:status --gate reads - "
              "carries it too: %r" % (everything.get("breaches"),),
              any("P1 landing-committed: " in b
                  for b in everything.get("breaches") or []))
        _git(root, "commit", "-q", "-am", "landed")
        got = _named(M.check_phase(manifest, "P1", path, root, root),
                     "landing-committed")
        check("ln3 THE ALLOW TWIN: the same stamp committed is clean: %r"
              % ((got or {}).get("verdict"),),
              (got or {}).get("verdict") == M.CLEAN)
        _write(path, open(path, encoding="utf-8").read() + "\n")
        got = _named(M.check_phase(manifest, "P1", path, root, root),
                     "landing-committed")
        check("ln4 a plan dirty for another reason, its stamp committed, is not "
              "this breach: %r" % ((got or {}).get("verdict"),),
              (got or {}).get("verdict") == M.CLEAN)
        path, root = _landing_repo(tmp, "open")
        got = _named(M.check_phase(_mio.load_manifest(path), "P1", path, root,
                                   root), "landing-committed")
        check("ln5 a phase that has not landed gives the check no subject: %r"
              % ((got or {}).get("verdict"),),
              (got or {}).get("verdict") == M.NA)
    finally:
        _harness.remove_tree(tmp)


# --- which paths are records, asked of every caller ------------------------------
RECORD_CLAUSE = ("one record-path definition - the index, every phase file the "
                 "index names, the journal directory and the filed returns' "
                 "folder, and anything under them - answers audit-task, "
                 "commit-task-work and integrate-task alike")


def _guarded(fn, *args, **kwargs):
    """`fn(...)`, or the error it raised as a string: a definition a caller
    cannot reach is a failing case, not a crashed block."""
    try:
        return fn(*args, **kwargs)
    except Exception as exc:                                   # noqa: BLE001
        return "%s: %s" % (type(exc).__name__, exc)


def _record_world(root):
    """A sharded plan whose working index names P1 and P2, and the index at
    the commit a refresh copies from, which names P3 as well."""
    os.makedirs(os.path.join(root, ".claude"))
    os.makedirs(os.path.join(root, "docs", "audit", "phases"))
    _write_json(os.path.join(root, ".claude", "audit.config.json"),
                {"manifestPath": "docs/audit/audit-plan.json"})
    stubs = [{"id": "P1", "shard": "phases/P1.json"},
             {"id": "P2", "shard": "phases/P2.json"}]
    index = {"meta": {}, "phases": stubs, "fileIndex": {}}
    index_path = os.path.join(root, "docs", "audit", "audit-plan.json")
    _write_json(index_path, index)
    for pid in ("P1", "P2"):
        _write_json(os.path.join(root, "docs", "audit", "phases",
                                 "%s.json" % pid), _phase(pid, []))
    head = dict(index, phases=stubs + [{"id": "P3", "shard": "phases/P3.json"}])
    return index, index_path, head


def _record_rel_cases(check):
    IT = _loader.load_script("integrate-task.py", "it_for_records")
    AT = _loader.load_script("audit-task.py", "at_for_records")
    CTW = _loader.load_script("commit-task-work.py", "ctw_for_records")
    root = os.path.realpath(_harness.fixture_root("invariants-records-"))
    try:
        index, index_path, head = _record_world(root)
        phase = {"id": "P1", "shard": "phases/P1.json"}
        config = _journal_io.load_config(root)
        rel = lambda p: _output.posix_rel(p, root)
        journal = rel(_journal_io.journal_dir(root, config))
        evidence = rel(_evidence_io.evidence_dir(root, config))
        returns = rel(_evidence_io.returns_dir(root, config))
        expected = ["docs/audit/audit-plan.json", "docs/audit/phases/P1.json",
                    "docs/audit/phases/P2.json", "docs/audit/phases/P3.json",
                    journal, returns]
        got = _guarded(getattr, M, "record_rels")
        got = _guarded(got, index_path, phase, root, root, head_index=head) \
            if callable(got) else got
        check("%s (the set itself: the index, this phase's shard, the sibling "
              "the working index names, the sibling named only at HEAD, the "
              "journal and the filed returns - each once, nothing else, so no "
              "ledger file under the evidence directory): %r"
              % (RECORD_CLAUSE, got), got == expected)
        disk_only = expected[:3] + expected[4:]
        via_it = _guarded(IT.record_paths, index, phase, index_path, root, root,
                          head_index=head)
        check("%s (integrate-task's carry reads the same set, the HEAD-only "
              "sibling included): %r" % (RECORD_CLAUSE, via_it),
              via_it == expected)
        via_at = _guarded(AT._record_rels, index, phase, index_path, root)
        check("%s (audit-task's checks read the same set from the working "
              "index, so a task may not be scoped onto a sibling's shard): %r"
              % (RECORD_CLAUSE, via_at), via_at == disk_only)

        # commit-task-work: every record entry a task declares stays out of its
        # declared work, and only the non-record entries are declared.
        _git(root, "init", "-q")
        os.makedirs(os.path.join(root, "src"))
        os.makedirs(os.path.join(root, journal), exist_ok=True)
        os.makedirs(os.path.join(root, "docs", "audit", "journal-notes"))
        for name in ("src/a.py", journal + "/2026-10.x.jsonl",
                     "docs/audit/journal-notes/n.md"):
            _write(os.path.join(root, name), "x\n")
        files = expected[:3] + [journal + "/2026-10.x.jsonl", "src/a.py",
                                "docs/audit/journal-notes/n.md"]
        task = {"id": "P1.1", "files": files}
        targets = _guarded(CTW.stage_targets, index, phase, task, index_path,
                           root, root)
        declared = targets.get("declared") if isinstance(targets, dict) else targets
        check("%s (commit-task-work's staging declares only the entries the "
              "same predicate calls work): %r" % (RECORD_CLAUSE, declared),
              declared == ["src/a.py", "docs/audit/journal-notes/n.md"])

        # The predicate, both directions. The deny twins are a path outside
        # every record, a directory sharing only a prefix with the journal, a
        # shard no index names, a name sharing only a prefix with the index, and
        # a ledger file beside the returns' folder.
        records = expected
        inside = list(expected) + [journal + "/2026-10.x.jsonl",
                                   returns + "/P1.1/1.executor.json"]
        outside = ["src/a.py", "docs/audit/journal-notes/n.md",
                   "docs/audit/phases/P9.json", "docs/audit/audit-plan.json.bak",
                   evidence + "/2026-10.y.jsonl"]
        pred = getattr(M, "is_record_path", None)
        said_in = [p for p in inside if callable(pred) and pred(p, records)]
        said_out = [p for p in outside if callable(pred) and pred(p, records)]
        check("%s (the predicate: each record and anything under a record "
              "directory is a record): %r" % (RECORD_CLAUSE, said_in),
              said_in == inside)
        check("%s (DENY: a non-record path under the repo is not a record, "
              "nor one sharing only a prefix with a record, nor a ledger file "
              "under the evidence directory beside the returns): %r / %r"
              % (RECORD_CLAUSE, pred, said_out),
              callable(pred) and said_out == [])
        DP = _loader.load_script("drive-phase.py", "dp_for_records")
        check("%s (and no caller keeps a predicate of its own beside it)"
              % (RECORD_CLAUSE,),
              not hasattr(IT, "_is_record") and not hasattr(AT, "_is_record_path")
              and not hasattr(DP, "_is_record"))

        # The drive's check of a member tree reads the same predicate: a change
        # under a record directory is left out, one beside it is not. Both
        # directions, so a predicate that always or never says "record" is
        # caught.
        ident = ("-c", "user.name=t", "-c", "user.email=t@t")
        # HEAD's index names P3 and the working one does not, so P3 is a record
        # only to a caller that reads the HEAD index too.
        _write_json(index_path, head)
        _write_json(os.path.join(root, "docs", "audit", "phases", "P3.json"),
                    _phase("P3", []))
        _git(root, *(ident + ("add", "-A")))
        _git(root, *(ident + ("commit", "-q", "-m", "base")))
        _write_json(index_path, index)
        _write(os.path.join(root, journal, "2026-10.new.jsonl"), "y\n")
        # The tree is compared with a second one holding none of these paths,
        # so only the record predicate can leave a change out.
        elsewhere = root + "-other"
        os.makedirs(elsewhere)
        ctx = {"gitRoot": elsewhere}
        check("%s (the drive leaves a change under a record directory out of a "
              "member tree's own changes)" % (RECORD_CLAUSE,),
              DP.tree_holds_only_integrated(ctx, root, expected) is True)
        notes_md = os.path.join(root, "docs", "audit", "journal-notes", "n.md")
        _write(notes_md, "changed\n")
        check("%s (DENY: ...and a change beside the journal, not under it, "
              "still counts)" % (RECORD_CLAUSE,),
              DP.tree_holds_only_integrated(ctx, root, expected) is False)
        _write(notes_md, "x\n")

        # The attempt check reads it too: a tree whose only changes are sibling
        # shards (one named only at HEAD) and a journal file refuses nothing; a
        # stray file beside them is still refused.
        _write_json(os.path.join(root, "docs", "audit", "phases", "P2.json"),
                    _phase("P2", [{"id": "P2.1"}]))
        _write_json(os.path.join(root, "docs", "audit", "phases", "P3.json"),
                    _phase("P3", [{"id": "P3.1"}]))
        own = {"id": "P1.1", "status": "in_progress", "files": ["src/a.py"],
               "startedAt": "2000-01-01T00:00:00Z", "attempts": 1}
        manifest = {"phases": [dict(phase, tasks=[own])]}
        targets = CTW.stage_targets(manifest, phase, own, index_path, root, root)
        refusal, _notes, _attr = CTW.attempt_refusal(
            manifest, own, root, root, config, targets, [])
        check("%s (the attempt check: a tree whose only changes are sibling "
              "shards and a journal file refuses nothing): %r"
              % (RECORD_CLAUSE, refusal), refusal == "")
        _write(os.path.join(root, "src", "stray.py"), "z\n")
        refusal, _notes, _attr = CTW.attempt_refusal(
            manifest, own, root, root, config, targets, [])
        check("%s (DENY: ...and an undeclared file beside them is still "
              "refused, the shards not named): %r" % (RECORD_CLAUSE, refusal),
              "src/stray.py" in refusal and "phases/P2.json" not in refusal
              and "phases/P3.json" not in refusal)
    finally:
        _harness.remove_tree(root)
        _harness.remove_tree(root + "-other")


def _scrubbed_baseline_cases(check):
    """A baseline is written through the scrubbing writer, so a breach whose
    subject or line names a machine path is stored rewritten; the next run
    must still recognise it as the same breach rather than report it new."""
    home = _harness.fixture_root("baseline-scrub-")
    try:
        repo = os.path.join(home, "repo")
        _harness.git(None, "init", "-q", repo, prefix=("git",))
        machine = "/".join(("", "Users", "someone", "work", "x.py"))
        inside = os.path.join(repo, "src", "a.py")

        def history():
            return {"found": True, "phaseId": "P7", "branch": "b",
                    "breaches": [], "gaps": [], "checks": [M.result(
                        "branch-history", "b",
                        [M.found("touched %s" % (machine,), machine),
                         M.found("touched %s" % (inside,), inside),
                         M.found("plain", "src/plain.py")], [], 1)]}
        mpath = os.path.join(repo, "docs", "audit", "audit-plan.json")
        os.makedirs(os.path.dirname(mpath))
        target = M.baseline_path_for(mpath)
        written, why = M.write_baseline(
            target, history(), {"phases": [{"id": "P7", "status": "done"}]},
            repo)
        with open(target, encoding="utf-8") as fh:
            stored = fh.read()
        block, why2 = M.apply_baseline(history(), mpath, repo)
        check("bs1 a baseline written over breaches whose subject and line the "
              "writer scrubs - a home path and an in-repo absolute path - "
              "stores neither spelling and still MATCHES all of them on the "
              "next run, none reported new or unmatched: %r"
              % ((why, why2, block and (block["matched"], block["new"],
                                        block["unmatched"])),),
              written and why is None and why2 is None
              and "someone" not in stored and repo not in stored
              and block["matched"] == 3 and block["new"] == []
              and block["unmatched"] == [])
        again, why3 = M.write_baseline(
            target, history(), {"phases": [{"id": "P7", "status": "done"}]},
            repo)
        with open(target, encoding="utf-8") as fh:
            stored2 = json.load(fh)
        check("bs2 ...and writing the baseline again over the same run keeps "
              "one entry per breach, nothing removed as stale: %r"
              % ((why3, again and again["removed"],
                  len(stored2.get("entries") or [])),),
              again and why3 is None and again["removed"] == []
              and len(stored2.get("entries") or []) == 3)
    finally:
        _harness.remove_tree(home)


NESTED_SCOPE_CLAUSE = ("nested project - commit-scope reports no breach for a "
                       "declared file")


def _nested_scope_cases(check):
    """A real `git init` with the project at `member/`, `meta.gitRoot` naming
    the checkout's top: `git show --name-only` prints the checkout's paths and
    each task declares the project's."""
    root = os.path.realpath(_harness.fixture_root("invariants-member-"))
    proj = os.path.join(root, "member")
    os.makedirs(os.path.join(proj, "src"))
    os.makedirs(os.path.join(proj, "docs", "audit"))
    ident = ("git", "-c", "user.email=fixture@example.com", "-c",
             "user.name=Fixture", "-c", "commit.gpgsign=false")

    def git(*argv):
        return _harness.git(root, *argv, prefix=ident).strip()

    git("init", "-q")
    _write(os.path.join(proj, "src", "a.py"), "a = 1\n")
    _write(os.path.join(proj, "other.py"), "o = 1\n")
    git("add", "-A")
    git("commit", "-qm", "base")
    _write(os.path.join(proj, "src", "a.py"), "a = 2\n")
    git("add", "-A")
    git("commit", "-qm", "the task")
    declared_only = git("rev-parse", "HEAD")
    _write(os.path.join(proj, "src", "a.py"), "a = 3\n")
    _write(os.path.join(proj, "other.py"), "o = 2\n")
    git("add", "-A")
    git("commit", "-qm", "the task, and a stray")
    with_stray = git("rev-parse", "HEAD")
    manifest_path = os.path.join(proj, "docs", "audit", "audit-plan.json")

    def scope(sha):
        task = dict(_task("P1.1", "src/a.py"), status="done", commit=sha)
        manifest = {"meta": {"version": 2, "gitRoot": ".."},
                    "phases": [_phase("P1", [task])]}
        answer = M.check_phase(manifest, "P1", manifest_path, root, proj)
        return _check(answer, "commit-scope")

    clean, stray = scope(declared_only), scope(with_stray)
    check("ns1 %s (a commit staging only the declared file: %r)"
          % (NESTED_SCOPE_CLAUSE, clean["breaches"]),
          clean["breaches"] == [] and not clean["gaps"])
    # The twin: an allow-list that admitted every path would pass ns1.
    check("ns2 %s (...while a commit also staging an undeclared project file "
          "is one breach naming it: %r)" % (NESTED_SCOPE_CLAUSE, stray["breaches"]),
          len(stray["breaches"]) == 1 and "member/other.py" in stray["breaches"][0])


def _outputs_scope_cases(check):
    """A landed task commit carries the changed paths its own honoured
    `outputs` cover - the task commit stages them (`stage_targets`) - so the
    sign-off invariant reading the same commit allows them, through the one
    reading of "declared". A project nested at `member/` makes the spelling
    matter: git prints `member/gen/r.md` and the pattern says `gen/*.md`, so
    an allow-list matching the pattern against git's spelling refuses the
    very path the commit was built to carry."""
    root = os.path.realpath(_harness.fixture_root("invariants-outputs-"))
    proj = os.path.join(root, "member")
    os.makedirs(os.path.join(proj, "src"))
    os.makedirs(os.path.join(proj, "docs", "audit"))
    ident = ("git", "-c", "user.email=fixture@example.com", "-c",
             "user.name=Fixture", "-c", "commit.gpgsign=false")

    def git(*argv):
        return _harness.git(root, *argv, prefix=ident).strip()

    def commit(rels, message, base=None):
        for rel in rels:
            path = os.path.join(base or proj, *rel.split("/"))
            if not os.path.isdir(os.path.dirname(path)):
                os.makedirs(os.path.dirname(path))
            _write(path, "%s %s\n" % (rel, message))
        git("add", "-A")
        git("commit", "-qm", message)
        return git("rev-parse", "HEAD")

    git("init", "-q")
    _write(os.path.join(proj, "src", "a.py"), "a = 1\n")
    git("add", "-A")
    git("commit", "-qm", "base")
    produced = commit(["src/a.py", "gen/r.md"], "the task and its output")
    stray = commit(["src/a.py", "gen/r.txt"], "the task and a stray twin")
    commit(["gen/r.txt"], "a stray inside the project, again")
    outside = commit(["top.txt"], "a stray outside the project", base=root)
    manifest_path = os.path.join(proj, "docs", "audit", "audit-plan.json")

    def scope(sha, outputs):
        task = dict(_task("P1.1", "src/a.py"), status="done", commit=sha,
                    outputs=outputs)
        manifest = {"meta": {"version": 2, "gitRoot": ".."},
                    "phases": [_phase("P1", [task])]}
        answer = M.check_phase(manifest, "P1", manifest_path, root, proj)
        return _check(answer, "commit-scope")

    own = scope(produced, ["gen/*.md"])
    check("os1 a landed commit staging a changed path its task's own honoured "
          "`outputs` pattern covers is inside commit scope - the path the task "
          "commit carried is the path sign-off allows: %r %r"
          % (own["breaches"], own["gaps"]),
          own["breaches"] == [] and not own["gaps"] and own["examined"] == 1)
    twin = scope(stray, ["gen/*.md"])
    check("os2 SECOND DIRECTION: its twin staging a path the pattern does not "
          "cover is one breach naming it, so an allow-list admitting every "
          "path goes red here: %r" % (twin["breaches"],),
          len(twin["breaches"]) == 1 and "member/gen/r.txt" in twin["breaches"][0])
    refused = scope(produced, ["**"])
    check("os3 a pattern the outputs rule refuses covers nothing at sign-off "
          "either - the same commit's output path is a breach when the only "
          "pattern naming it is one the writer would not have honoured: %r"
          % (refused["breaches"],),
          len(refused["breaches"]) == 1
          and "member/gen/r.md" in refused["breaches"][0])
    # The plan sits below its git root, so git's name for a path and the
    # plan's differ by `member/`: the breach names both, so its reader can
    # hold it against the task's `files`, and a path the project does not
    # hold is said to be outside it rather than handed a spelling no entry
    # can carry.
    spelled = twin["breaches"][0] if len(twin["breaches"]) == 1 else ""
    away = scope(outside, ["gen/*.md"])
    check("os4 the plan below its git root: a breach spells the staged path the "
          "plan's way as well as git's (`gen/r.txt` beside `member/gen/r.txt`), "
          "and a staged path at the checkout's top is named outside the "
          "project: %r %r" % (spelled, away["breaches"]),
          "member/gen/r.txt" in spelled
          and "`gen/r.txt` in the plan's spelling" in spelled
          and len(away["breaches"]) == 1 and "top.txt" in away["breaches"][0]
          and "outside the project" in away["breaches"][0]
          and "outside the project" not in spelled)


def _root_below_scope_cases(check):
    """The other topology: the git root is a directory BELOW the project
    (`meta.gitRoot` `test`), so git names `gen/r.md` what the plan spells
    `test/gen/r.md`. The task's own output passes commit scope and its stray
    twin is one breach carrying both spellings."""
    proj = os.path.realpath(_harness.fixture_root("invariants-below-"))
    root = os.path.join(proj, "test")
    os.makedirs(os.path.join(root, "src"))
    ident = ("git", "-c", "user.email=fixture@example.com", "-c",
             "user.name=Fixture", "-c", "commit.gpgsign=false")

    def git(*argv):
        return _harness.git(root, *argv, prefix=ident).strip()

    def commit(rels, message):
        for rel in rels:
            path = os.path.join(root, *rel.split("/"))
            if not os.path.isdir(os.path.dirname(path)):
                os.makedirs(os.path.dirname(path))
            _write(path, "%s %s\n" % (rel, message))
        git("add", "-A")
        git("commit", "-qm", message)
        return git("rev-parse", "HEAD")

    git("init", "-q")
    _write(os.path.join(root, "src", "a.py"), "a = 1\n")
    git("add", "-A")
    git("commit", "-qm", "base")
    produced = commit(["src/a.py", "gen/r.md"], "the task and its output")
    stray = commit(["src/a.py", "gen/r.txt"], "the task and a stray twin")
    manifest_path = os.path.join(proj, "docs", "audit", "audit-plan.json")

    def scope(sha):
        task = dict(_task("P1.1", "test/src/a.py"), status="done", commit=sha,
                    outputs=["test/gen/*.md"])
        manifest = {"meta": {"version": 2, "gitRoot": "test"},
                    "phases": [_phase("P1", [task])]}
        answer = M.check_phase(manifest, "P1", manifest_path, root, proj)
        return _check(answer, "commit-scope")

    own, twin = scope(produced), scope(stray)
    check("os5 the git root below the project: the task's declared file and "
          "its own output, which git names without the `test/` prefix, pass "
          "commit scope, and the stray twin is one breach naming git's "
          "`gen/r.txt` and the plan's `test/gen/r.txt`: %r %r %r"
          % (own["breaches"], own["gaps"], twin["breaches"]),
          own["breaches"] == [] and not own["gaps"] and own["examined"] == 1
          and len(twin["breaches"]) == 1
          and "staged gen/r.txt" in twin["breaches"][0]
          and "`test/gen/r.txt` in the plan's spelling" in twin["breaches"][0])


def _door_and_torn_cases(check):
    """The committed plan's pointers are read through the plan's door, and a
    ledger whose parent ended in a torn line is compared up to its last
    complete line."""
    root = os.path.realpath(_harness.fixture_root("invariants-torn-"))
    audit = os.path.join(root, "docs", "audit")
    os.makedirs(os.path.join(audit, "evidence"))
    ident = ("git", "-c", "user.email=fixture@example.com", "-c",
             "user.name=Fixture", "-c", "commit.gpgsign=false")

    def git(*argv):
        return _harness.git(root, *argv, prefix=ident).strip()

    def commit(rel, text):
        _write_exact(os.path.join(root, *rel.split("/")), text)
        git("add", "-A")
        git("commit", "-qm", "fixture", "--allow-empty")
        return git("rev-parse", "HEAD")

    git("init", "-q")
    shard = "docs/audit/P1.json"
    twice = ('{"id": "P1", "title": "one", "tasks": [{"id": "P1.1", '
             '"testEvidence": {"runId": "first"}%s}]}')
    commit(shard, twice % (', "testEvidence": {"runId": "second"}',))
    pointers, gaps = _guarded(M._committed_pointers, root, shard)
    check("dk1 a committed phase file writing a key twice gives "
          "_committed_pointers one gap naming the file and the key, and no "
          "pointer read from either copy: %r / %r" % (pointers, gaps),
          pointers == [] and len(gaps) == 1 and shard in gaps[0]
          and "/tasks/0/testEvidence" in gaps[0])
    commit(shard, twice % ("",))
    pointers, gaps = M._committed_pointers(root, shard)
    check("dk2 THE ALLOW TWIN: the same file writing it once gives its pointer "
          "and no gap: %r / %r" % (pointers, gaps),
          pointers == [("task P1.1", "first", None)] and gaps == [])

    ledger = "docs/audit/evidence/2026-01.jsonl"
    row = '{"runId": "r%d"}\n'
    kept, torn = row % 1, '{"runId": "to'

    def appended(before, after):
        parent = commit(ledger, before)
        sha = commit(ledger, after)
        return sha, M.frozen_rows_appended(root, sha, parent, ledger)

    def scope(sha):
        task = dict(_task("P1.1", "src/a.py"), status="done", commit=sha)
        return M.commit_scope(_phase("P1", [task]), root, "", shard, None,
                              "docs/audit/journal", "docs/audit/evidence",
                              project=root)

    # The old writer opened the file to append and wrote no newline first, so
    # its first row lands on the torn bytes' own line.
    sha, read = appended(kept + torn, kept + torn + row % 2 + row % 3)
    answer = scope(sha)
    said = " ".join(answer["gaps"])
    check("tl1 a ledger whose parent ended in a torn line and whose commit "
          "appends complete rows after it is no breach, and the verdict says "
          "the parent was torn: %r %r %r %r"
          % (read, answer["verdict"], answer["breaches"], answer["gaps"]),
          read and answer["breaches"] == [] and answer["verdict"] == M.PARTIAL
          and len(answer["gaps"]) == 1 and ledger in said and "torn" in said)
    _state_row(root, sha)
    state = M.audit_state_scope(_phase("P1", []), root, root, shard, None,
                                "docs/audit/journal", "docs/audit/evidence")
    check("tl2 ...and audit-state-scope says the same of the same commit: "
          "%r %r %r" % (state["verdict"], state["breaches"], state["gaps"]),
          state["breaches"] == [] and state["verdict"] == M.PARTIAL
          and sum("torn" in g for g in state["gaps"]) == 1)
    shapes = [appended(kept + torn, kept + torn + "\n" + row % 2)[1],
              appended(kept + torn, kept + row % 2)[1],
              appended(kept + torn, kept + torn + row % 2)[1],
              appended(torn, torn + row % 2)[1]]
    check("tl3 ...whether the torn line was ended first, left out, glued to "
          "the one row appended, or was the whole parent: %r" % (shapes,),
          shapes == [True] * 4)
    # The twins: a prefix rule that forgave more than the torn bytes would
    # pass tl1 and tl3.
    refused = [
        appended(kept + torn, row % 9 + row % 2)[1],
        appended(kept + torn, kept + torn + "not a row\n" + row % 2)[1],
        appended(kept + torn, kept)[1],
        appended(kept + (row % 2).rstrip("\n"), kept + row % 3)[1]]
    check("tl4 ...while a rewritten complete row, a non-row appended, the torn "
          "bytes only removed, and a complete last row that merely lacks its "
          "newline being replaced stay no append: %r" % (refused,),
          refused == [False] * 4)
    sha, _read = appended(kept, kept + row % 2)
    answer = scope(sha)
    check("tl5 THE QUIET TWIN: a parent ending in a complete line is clean "
          "with no gap: %r %r" % (answer["verdict"], answer["gaps"]),
          answer["verdict"] == M.CLEAN and answer["gaps"] == [])


# --- a bug no task holds -------------------------------------------------------
def _bug(bid, status="open", task=None):
    return {"id": bid, "title": bid, "status": status, "taskId": task}


def _taskless_bug_cases(check):
    """The part of the index no phase owns by a link: the row of a bug no task
    holds rides the next commit that carries the plan, and the writer and the
    grader read that off one function."""
    base = {"bugs": [_bug("BUG-1")], "phases": []}
    shard = {"id": "P1", "tasks": [{"id": "P1.1", "files": []}]}
    closed = _bug("BUG-1", "fixed")
    changes, doc = M.owned_index(base, {"bugs": [closed, _bug("BUG-2")]},
                                 shard, shard, "P1")
    check("tb1 RED-FIRST: a closed bug with no task is taken whole from the "
          "source index, a filed one is appended, and each is reported with no "
          "task: %r" % ((doc.get("bugs"), changes["bugLinks"]),),
          doc.get("bugs") == [closed, _bug("BUG-2")]
          and changes["bugLinks"] == [("BUG-1", None), ("BUG-2", None)])

    other = {"id": "P2", "tasks": [{"id": "P2.1", "bugId": "BUG-1"}]}
    held = _bug("BUG-1", "fixed", "P2.1")
    gone = _bug("BUG-1", "fixed", "P9.9")
    linked_base = {"bugs": [_bug("BUG-1", "open", "P2.1")], "phases": []}

    def took(base_doc, row, others):
        return M.owned_index(base_doc, {"bugs": [row]}, shard, shard, "P1",
                             others=others)[1]["bugs"] == [row]

    got = (took(base, held, lambda: [other]),
           took(linked_base, closed, lambda: [other]),
           took(base, gone, lambda: [{"id": "P2", "tasks": []}]),
           took(base, gone, lambda: None),
           took(base, gone, None))
    check("tb2 a bug a task of another phase holds is not carried - by its "
          "`taskId`, or by that task's `bugId` once the row has lost its own - "
          "while a `taskId` naming no task of any shard is, and shards that "
          "cannot be read say nothing: %r" % (got,),
          got == (False, False, True, False, False))

    # A cancelled predecessor keeps the bugId it was materialized for; the live
    # successor carries the same one. Which task the bug belongs to must not
    # depend on the order the shard lists them in.
    pred = {"id": "P1.1", "status": "cancelled", "files": [], "bugId": "BUG-1"}
    succ = {"id": "P1.2", "status": "pending", "files": [], "bugId": "BUG-1"}
    row = _bug("BUG-1", "in_progress", "P1.2")
    orders = []
    for tasks in ([pred, succ], [succ, pred]):
        pair = {"id": "P1", "tasks": tasks}
        changes, doc = M.owned_index(base, {"bugs": [row]}, pair, pair, "P1")
        orders.append((doc["bugs"] == [row], changes["bugLinks"]))
    check("tb2b RED-FIRST: a bug linked by a cancelled predecessor and its live "
          "successor belongs to the successor, whichever task is listed last: %r"
          % (orders,),
          orders == [(True, [("BUG-1", "P1.2")])] * 2)
    # QUIET TWIN: a live task keeps the link by itself, and a bug row naming
    # the cancelled predecessor is not carried - the cancelled task holds nothing.
    alone = {"id": "P1", "tasks": [dict(pred, status="pending")]}
    stale = _bug("BUG-1", "in_progress", "P1.2")
    only_pred = {"id": "P1", "tasks": [pred]}
    got = (M.owned_index(base, {"bugs": [_bug("BUG-1", "in_progress", "P1.1")]},
                         alone, alone, "P1")[0]["bugLinks"],
           M.owned_index(base, {"bugs": [stale]}, only_pred, only_pred,
                         "P1")[0]["bugLinks"])
    check("tb2c QUIET TWIN: a live holder links its bug, and a cancelled task "
          "alone does not decide a bug whose row names another task: %r" % (got,),
          got[0] == [("BUG-1", "P1.1")] and ("BUG-1", "P1.1") not in got[1])

    root = _harness.fixture_root("iv-taskless-")
    try:
        index_rel = "docs/audit/audit-plan.json"
        shard_rel = "docs/audit/phases/P1.json"
        one = {"id": "P1", "title": "P1", "status": "pending",
               "tasks": [{"id": "P1.1", "files": ["a.py"]}]}
        two = {"id": "P2", "title": "P2", "status": "pending",
               "tasks": [{"id": "P2.1", "files": [], "bugId": "BUG-2"}]}
        index = {"fileIndex": {"a.py": ["P1.1"]},
                 "bugs": [_bug("BUG-1"), _bug("BUG-2", "open", "P2.1")],
                 "phases": [{"id": p["id"], "title": p["id"],
                             "status": "pending",
                             "shard": "phases/%s.json" % p["id"]}
                            for p in (one, two)]}
        os.makedirs(os.path.join(root, "docs", "audit", "phases"))
        _git(root, "init", "-q")
        _git(root, "config", "user.email", "t@example.invalid")
        _git(root, "config", "user.name", "t")
        _write(os.path.join(root, "a.py"), "0\n")
        _write_json(os.path.join(root, shard_rel), one)
        _write_json(os.path.join(root, "docs/audit/phases/P2.json"), two)
        _write_json(os.path.join(root, index_rel), index)
        _git(root, "add", "-A")
        _git(root, "commit", "-q", "-m", "base")

        def graded(bug_at, row, text):
            index["bugs"][bug_at] = row
            _write_json(os.path.join(root, index_rel), index)
            _write(os.path.join(root, "a.py"), text)
            _git(root, "commit", "-q", "-m", text.strip(), "--", "a.py",
                 index_rel)
            task = dict(one["tasks"][0], commit=_head(root))
            return M.commit_scope(dict(one, tasks=[task]), root, ".",
                                  shard_rel, index_rel, "docs/audit/journal",
                                  "docs/audit/evidence")

        first = graded(0, closed, "1\n")
        check("tb3 RED-FIRST: a task commit carrying the index for the close of "
              "a bug no task holds is in scope: %r" % (first.get("breaches"),),
              first.get("verdict") == M.CLEAN)
        second = graded(1, _bug("BUG-2", "fixed", "P2.1"), "2\n")
        check("tb4 ...and one carrying the row of a bug another phase's task "
              "holds is still a breach naming the index: %r"
              % (second.get("breaches"),),
              len(second.get("breaches") or []) == 1
              and index_rel in second["breaches"][0])
    finally:
        _harness.remove_tree(root)


def _selftest():
    def body(check):
        _scrubbed_baseline_cases(check)
        _cases(check)
        _harness.stage(check, "ln-block", _landing_cases)
        _harness.stage(check, "rp-block", _record_rel_cases)
        _harness.stage(check, "ns-block", _nested_scope_cases)
        _harness.stage(check, "os-block", _outputs_scope_cases)
        _harness.stage(check, "ob-block", _root_below_scope_cases)
        _harness.stage(check, "tl-block", _door_and_torn_cases)
        _harness.stage(check, "tb-block", _taskless_bug_cases)
    return _harness.run(body)


if __name__ == "__main__":
    safe_stdio()
    if "--selftest" in sys.argv[1:]:
        raise SystemExit(_selftest())
    sys.stderr.write("usage: test__invariants.py --selftest\n")
    raise SystemExit(2)
