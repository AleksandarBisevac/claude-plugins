#!/usr/bin/env python3
"""
The cases for `_still_owed.py` - whether a claim recorded earlier is still owed.

WHAT IS PINNED, and why each one is here rather than trusted:

- **Every arm of every kind answers its verdict and a basis naming the deciding
  fact.** Each fixture puts a value in the deciding fact that the basis must
  quote, so a basis that names some other fact fails.
- **An absent fact is unknown, never false.** `finding` with no facts answers
  `INCONCLUSIVE`, and every other kind answers `OWED` through `owed_or_check`;
  none answers `NOT_OWED`. The raw `still_owed` of those kinds is shown to be
  `INCONCLUSIVE` first, so the case reads the helper's mapping and goes red if
  the helper hands the raw verdict back.
- **A runner's own conclusion keeps CI owed**, and a task fixing a bug is owed
  with every finding settled.

Exit codes (as a command): 0 selftest pass - 1 selftest fail - 2 usage error.
"""
import sys

import _harness                                    # sets sys.path for scripts/ + hooks/
from _output import safe_stdio                     # noqa: E402
import _still_owed as M                            # noqa: E402

OPEN = {"status": "", "fix_task": "", "fix_commit": "", "holder": "",
        "cited_paths": ["app/x.py"], "touching_commits": []}


def _finding_cases(check):
    got = [M.still_owed("finding", dict(OPEN, **over)) for over in (
        {"status": "wontfix"},
        {"fix_task": "T9", "fix_commit": "c0ffee1"},
        {"holder": "T7"},
        {},
        {"touching_commits": None},
        {"cited_paths": []},
        {"touching_commits": ["beef123"]},
        {"fix_task": "T9"},
    )]
    check("so1 finding: a plan status settles it, naming the status: %r" % (got[0],),
          got[0][0] == M.NOT_OWED and "wontfix" in got[0][1])
    check("so2 finding: a fix task with its commit settles it, naming both: %r"
          % (got[1],),
          got[1][0] == M.NOT_OWED and "T9" in got[1][1] and "c0ffee1" in got[1][1])
    check("so3 finding: another task holding it is not owed, naming the holder: %r"
          % (got[2],),
          got[2][0] == M.NOT_OWED and "T7" in got[2][1])
    check("so4 finding: known cited paths and no commit touching them is owed, "
          "naming the path: %r" % (got[3],),
          got[3][0] == M.OWED and "app/x.py" in got[3][1])
    check("so5 finding: git not answering, no readable cite, or a commit touching "
          "a cited path is inconclusive, each naming its fact: %r" % (got[4:7],),
          [g[0] for g in got[4:7]] == [M.INCONCLUSIVE] * 3
          and "touching_commits" in got[4][1] and "no readable path" in got[5][1]
          and "beef123" in got[6][1])
    check("so6 finding: a fix task with no landed commit does not settle it - the "
          "twin of so2 stays owed: %r" % (got[7],),
          got[7][0] == M.OWED)


def _fix_task_cases(check):
    settled = dict(OPEN, status="fixed")
    deferred = dict(OPEN, touching_commits=["beef123"], deferred_suite=True,
                    suite_green_since_filed=True)
    stale = dict(deferred, suite_green_since_filed=False)
    got = [M.still_owed("fix-task", f) for f in (
        {"fixes_bug": False, "findings": [settled, deferred]},
        {"fixes_bug": True, "findings": [settled, deferred]},
        {"fixes_bug": False, "findings": [settled, dict(OPEN)]},
        {"fixes_bug": False, "findings": [settled, stale]},
    )]
    check("so7 fix-task: every finding settled or a deferred suite green since "
          "filing is not owed: %r" % (got[0],),
          got[0][0] == M.NOT_OWED and "no longer owed" in got[0][1])
    check("so8 fix-task: a task fixing a bug is owed with every finding settled, "
          "naming the bug: %r" % (got[1],),
          got[1][0] == M.OWED and "bug" in got[1][1])
    check("so9 fix-task: otherwise the worst finding answers, naming which: %r / %r"
          % (got[2], got[3]),
          got[2][0] == M.OWED and got[2][1].startswith("finding 2")
          and got[3][0] == M.INCONCLUSIVE and "beef123" in got[3][1])


def _other_cases(check):
    gate = [M.still_owed("gate", {"files_moved": v}) for v in (False, True)]
    check("so10 gate: unmoved declared files are not owed, moved ones owed: %r"
          % (gate,),
          gate[0][0] == M.NOT_OWED and gate[1][0] == M.OWED
          and "did not move" in gate[0][1] and "moved" in gate[1][1])

    def ci(conclusion, reds=(), identity="id-A"):
        return M.owed_or_check("ci", {
            "head_identity": "id-A", "open_reds": list(reds),
            "graded": [{"identity": identity, "conclusion": conclusion}]})
    got = [ci("success"), ci("timed_out"), ci("startup_failure"),
           ci("timed_out", reds=["id-A"]), ci("success", identity="id-B")]
    check("so11 ci: a head CI already graded is not owed, naming identity and "
          "conclusion: %r" % (got[0],),
          got[0][0] == M.NOT_OWED and "id-A" in got[0][1] and "success" in got[0][1])
    check("so12 ci: the same identity graded only timed_out or startup_failure is "
          "owed, naming the runner's conclusion: %r" % (got[1:3],),
          [g[0] for g in got[1:3]] == [M.OWED] * 2
          and "timed_out" in got[1][1] and "startup_failure" in got[2][1])
    check("so13 ci: an open red at the head's identity is not owed; a grading at "
          "another identity leaves it owed: %r" % (got[3:],),
          got[3][0] == M.NOT_OWED and "red" in got[3][1]
          and got[4][0] == M.OWED and "not graded" in got[4][1])

    same = M.still_owed("deferred-result",
                        {"result_identity": "h1", "launch_identity": "h1"})
    diff = M.still_owed("deferred-result",
                        {"result_identity": "h2", "launch_identity": "h1"})
    check("so14 deferred-result: the launch's identity is owed to fold, another "
          "is inconclusive, naming both: %r / %r" % (same, diff),
          same[0] == M.OWED and "h1" in same[1]
          and diff[0] == M.INCONCLUSIVE and "h2" in diff[1] and "h1" in diff[1])

    live = {"superseded": False, "start_current": True,
            "status_takes_session": True, "phase_level": True,
            "handout_identity": "h1", "head_identity": "h1",
            "reviewer": True, "writer_round_current": True}
    got = [M.still_owed("handout", dict(live, **over)) for over in (
        {}, {"superseded": True}, {"start_current": False},
        {"status_takes_session": False}, {"head_identity": "h9"},
        {"writer_round_current": False})]
    check("so15 handout: a current hand-out is owed: %r" % (got[0],),
          got[0][0] == M.OWED)
    check("so16 handout: superseded, a stale start, a status taking no session, a "
          "phase-level head moved, a stale writer round each answer not owed, "
          "naming the fact: %r" % (got[1:],),
          [g[0] for g in got[1:]] == [M.NOT_OWED] * 5
          and "superseded" in got[1][1] and "start" in got[2][1]
          and "status" in got[3][1] and "h9" in got[4][1]
          and "writer round" in got[5][1])


def _absent_cases(check):
    others = sorted(k for k in M.KINDS if k != "finding")
    raw = [M.still_owed(k, {})[0] for k in others]
    acted = [M.owed_or_check(k, {})[0] for k in others]
    finding = [M.still_owed("finding", {})[0], M.owed_or_check("finding", {})[0]]
    check("so17 an absent fact is unknown: every kind but finding is raw "
          "inconclusive and acted on as owed through owed_or_check: %r -> %r"
          % (raw, acted),
          raw == [M.INCONCLUSIVE] * len(others) and acted == [M.OWED] * len(others))
    check("so18 finding with no facts stays inconclusive through owed_or_check "
          "too: %r" % (finding,),
          finding == [M.INCONCLUSIVE, M.INCONCLUSIVE])

    # A dropped key in a fixture that otherwise answers NOT_OWED never answers it.
    full = {"fix-task": {"fixes_bug": False, "findings": [dict(OPEN, status="x")]},
            "gate": {"files_moved": False},
            "ci": {"head_identity": "a",
                   "graded": [{"identity": "a", "conclusion": "success"}]},
            "handout": {"superseded": True}}
    dropped = []
    for kind, facts in sorted(full.items()):
        assert M.still_owed(kind, facts)[0] == M.NOT_OWED, kind
        for key in facts:
            rest = dict((k, v) for k, v in facts.items() if k != key)
            dropped.append((kind, key, M.owed_or_check(kind, rest)[0]))
    check("so19 dropping any one deciding fact of a not-owed answer never leaves "
          "it not owed: %r" % (dropped,),
          dropped and all(v != M.NOT_OWED for _k, _key, v in dropped))

    try:
        M.still_owed("bogus", {})
        refused = None
    except ValueError as exc:
        refused = str(exc)
    check("so20 an unknown kind is refused, not answered: %r" % (refused,),
          refused is not None and "bogus" in refused)


def _cases(check):
    _finding_cases(check)
    _fix_task_cases(check)
    _other_cases(check)
    _absent_cases(check)


def _selftest():
    return _harness.run(_cases)


if __name__ == "__main__":
    safe_stdio()
    if "--selftest" in sys.argv[1:]:
        raise SystemExit(_selftest())
    sys.stderr.write("usage: test__still_owed.py --selftest\n")
    raise SystemExit(2)
