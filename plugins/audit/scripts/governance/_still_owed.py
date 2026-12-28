#!/usr/bin/env python3
"""
Whether a claim recorded earlier is still owed, asked before a paid dispatch
acts on it: one pure verdict over facts the caller gathered.

A hand-back, a fix task, a CI dispatch, a task gate, a deferred result's fold
and a session hand-out each act on something recorded at an earlier head. Each
kind has one function here; `still_owed(kind, facts)` is the entry and answers
`(verdict, basis)` - the verdict one of `OWED`, `NOT_OWED`, `INCONCLUSIVE`, the
basis one sentence naming the fact that decided. The arms of a kind are tried
in order and the first that applies answers. This module calls no git, reads no
file and starts no process.

THE FAIL RULE. A missing fact is never a default. A key the kind needs that is
absent from `facts`, or holds None, reads as unknown - not as false, not as
empty - so it can never be what makes a verdict `NOT_OWED`. Every kind but
`finding` reaches its caller through `owed_or_check`, the one place that turns
`INCONCLUSIVE` into `OWED`: the predicate removes a dispatch only on positive
evidence and never removes a guard. `finding` alone keeps `INCONCLUSIVE`,
because its caller has a read-only, reviewer-sized check to send it to.

THE FACTS, per kind (a plain dict):

- `finding`: `status` - the closing status the plan records for the finding,
  "" while it is open; `fix_task`, `fix_commit` - the task fixing it and the
  commit that task landed in, "" for none; `holder` - another task that holds
  the finding, "" when none does; `cited_paths` - the paths the finding cites,
  [] when it cites none readably; `touching_commits` - the commits since the
  claim's head that touch a cited path, None when git could not answer.
- `fix-task`: `fixes_bug` - True when the task fixes a bug; `findings` - one
  `finding` facts dict per finding the task fixes, where `deferred_suite` True
  marks a finding about a deferred suite and `suite_green_since_filed` True says
  that suite was checked green at a code identity taken after it was filed.
- `gate`: `files_moved` - whether the task's declared files moved since its
  start, as the shared reading answered it.
- `ci`: `head_identity` - the head's code identity; `graded` - a list of
  `{"identity", "conclusion"}` CI already gave; `open_reds` - the identities a
  red conclusion of the code (not the runner's own) holds open.
- `deferred-result`: `result_identity`, `launch_identity` - the head identity
  the result was taken at and the one its launch named.
- `handout`: `status_takes_session` - the task's status still takes a session;
  `start_current` - the start the hand-out names is the task's current one;
  `superseded` - a later launch replaced it; `phase_level` - it is a phase-level
  hand-out, with `handout_identity` and `head_identity` to compare; `reviewer` -
  it hands out a reviewer, with `writer_round_current` saying whether the writer
  round it reviews is still the current one.

A kind this module does not know raises `ValueError`.

Stdlib only, Python 3.8 compatible.
"""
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

OWED = "owed"
NOT_OWED = "not-owed"
INCONCLUSIVE = "inconclusive"

# Conclusions the CI runner reaches on its own, with no grading of the code.
RUNNER_CONCLUSIONS = ("timed_out", "startup_failure")

# How strongly a verdict asks for the dispatch; a fix task answers its worst.
_RANK = {NOT_OWED: 0, INCONCLUSIVE: 1, OWED: 2}


def _known(facts, key):
    """True when `key` holds a value; absent and None are both unknown."""
    return facts.get(key) is not None


# --- the kinds ------------------------------------------------------------------

def _finding(facts):
    status, holder = facts.get("status"), facts.get("holder")
    fix_task, fix_commit = facts.get("fix_task"), facts.get("fix_commit")
    if status:
        return NOT_OWED, "the plan settles the finding with status %r" % (status,)
    if fix_task and fix_commit:
        return NOT_OWED, ("the plan settles the finding: fix task %s landed in %s"
                          % (fix_task, fix_commit))
    if holder:
        return NOT_OWED, "task %s already holds the finding" % (holder,)
    unknown = [k for k in ("status", "holder", "fix_commit", "cited_paths",
                           "touching_commits") if not _known(facts, k)]
    if unknown:
        return INCONCLUSIVE, "%s unknown" % (", ".join(unknown),)
    paths, touched = facts["cited_paths"], facts["touching_commits"]
    if not paths:
        return INCONCLUSIVE, "the finding cites no readable path"
    if touched:
        return INCONCLUSIVE, ("%d commit(s) since the claim's head touched a cited "
                              "path, first %s" % (len(touched), touched[0]))
    return OWED, ("no commit since the claim's head touched the cited path(s) %s"
                  % (", ".join(paths),))


def _fix_finding(facts):
    if facts.get("deferred_suite") and facts.get("suite_green_since_filed") is True:
        return NOT_OWED, ("its suite was checked green at a code identity taken "
                          "after it was filed")
    return _finding(facts)


def _fix_task(facts):
    bug = facts.get("fixes_bug")
    if bug is True:
        return OWED, "the task fixes a bug, which stays open until its own fix lands"
    if bug is None:
        return INCONCLUSIVE, "whether the task fixes a bug is unknown"
    findings = facts.get("findings")
    if findings is None:
        return INCONCLUSIVE, "the findings the task fixes are unknown"
    if not findings:
        return INCONCLUSIVE, "the task names no finding to judge"
    answers = [_fix_finding(f if isinstance(f, dict) else {}) for f in findings]
    worst = max(range(len(answers)), key=lambda i: _RANK[answers[i][0]])
    verdict, basis = answers[worst]
    if verdict == NOT_OWED:
        return NOT_OWED, ("every finding the task fixes is no longer owed, e.g. %s"
                          % (basis,))
    return verdict, "finding %d of the task: %s" % (worst + 1, basis)


def _gate(facts):
    moved = facts.get("files_moved")
    if moved is False:
        return NOT_OWED, "the declared files did not move since the start"
    if moved is True:
        return OWED, "the declared files moved since the start"
    return INCONCLUSIVE, "whether the declared files moved since the start is unknown"


def _ci(facts):
    head, graded, reds = (facts.get("head_identity"), facts.get("graded"),
                          facts.get("open_reds"))
    if not head:
        return INCONCLUSIVE, "the head's code identity is unknown"
    at_head = [g.get("conclusion") for g in (graded or ())
               if isinstance(g, dict) and g.get("identity") == head]
    by_code = [c for c in at_head if c and c not in RUNNER_CONCLUSIONS]
    if by_code:
        return NOT_OWED, ("CI already graded code identity %s: %s"
                          % (head, by_code[0]))
    if reds is not None and head in reds:
        return NOT_OWED, "a red is open at code identity %s" % (head,)
    runner = [c for c in at_head if c in RUNNER_CONCLUSIONS]
    if runner:
        return OWED, ("CI's only conclusion at code identity %s is the runner's "
                      "own: %s" % (head, runner[0]))
    if graded is None or reds is None:
        return INCONCLUSIVE, ("what CI graded or holds red is unknown at code "
                              "identity %s" % (head,))
    return OWED, "CI has not graded code identity %s" % (head,)


def _deferred_result(facts):
    got, launched = facts.get("result_identity"), facts.get("launch_identity")
    if got and launched and got == launched:
        return OWED, ("the result was taken at the launch's head identity %s"
                      % (got,))
    if got and launched:
        return INCONCLUSIVE, ("the result's head identity %s is not the launch's %s"
                              % (got, launched))
    return INCONCLUSIVE, "the result's or the launch's head identity is unknown"


def _handout(facts):
    if facts.get("superseded") is True:
        return NOT_OWED, "a later launch superseded the hand-out"
    if facts.get("start_current") is False:
        return NOT_OWED, "the start the hand-out names is not the task's current one"
    if facts.get("status_takes_session") is False:
        return NOT_OWED, "the task's status no longer takes a session"
    phase, own, head = (facts.get("phase_level"), facts.get("handout_identity"),
                        facts.get("head_identity"))
    if phase is True and own and head and own != head:
        return NOT_OWED, ("the phase-level hand-out's head identity %s is not "
                          "HEAD's %s" % (own, head))
    reviewer = facts.get("reviewer")
    if reviewer is True and facts.get("writer_round_current") is False:
        return NOT_OWED, "the writer round the reviewer hand-out reviews is not current"
    needed = ["superseded", "start_current", "status_takes_session",
              "phase_level", "reviewer"]
    needed += ["handout_identity", "head_identity"] if phase is True else []
    needed += ["writer_round_current"] if reviewer is True else []
    unknown = [k for k in needed if not _known(facts, k)]
    if unknown:
        return INCONCLUSIVE, "%s unknown" % (", ".join(unknown),)
    return OWED, "the hand-out is current: not superseded, its start and status hold"


KINDS = {
    "finding": _finding,
    "fix-task": _fix_task,
    "gate": _gate,
    "ci": _ci,
    "deferred-result": _deferred_result,
    "handout": _handout,
}


# --- the entry --------------------------------------------------------------------

def still_owed(kind, facts):
    """`(verdict, basis)` for a claim of `kind` over `facts`; raw, so `finding`
    and every other kind may answer `INCONCLUSIVE`. Callers other than a
    finding's read `owed_or_check` instead."""
    if kind not in KINDS:
        raise ValueError("still_owed: unknown kind %r (known: %s)"
                         % (kind, ", ".join(sorted(KINDS))))
    return KINDS[kind]({} if facts is None else facts)


def owed_or_check(kind, facts):
    """The verdict a caller acts on: `finding` keeps `INCONCLUSIVE` for its
    validation pass, and every other kind reads `INCONCLUSIVE` as `OWED`."""
    verdict, basis = still_owed(kind, facts)
    if verdict == INCONCLUSIVE and kind != "finding":
        return OWED, "%s - so the dispatch stays owed" % (basis,)
    return verdict, basis
