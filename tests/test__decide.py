#!/usr/bin/env python3
"""
The cases for `_decide.py` - the drive's one pure decision table.

WHAT IS PINNED, and why each one is here rather than trusted:

- **A facts -> outcome table.** A task status outside the plan's vocabulary
  stops the drive rather than being started; a gate run that reached no verdict
  is run again rather than read as red, and the same no-verdict in a row at the
  bound stops the relaunching and asks; a gate exit that is neither green nor
  red is the runner's refusal, never a red.
- **No two outcomes share an exit code.** The drive's `next` used to exit 0 both
  when it handed out a dispatch and when it asked for a decision, so a caller
  reading the code alone could not tell the two apart. That code is what
  `--outcome-exit` exits with.
- **The process exit is not that code.** Claude Code shows a non-zero Bash exit
  as a failed call and runs no PostToolUse hook after it, so `next`'s own exit
  is `process_exit`: 0 for every outcome the drive goes on from, 1 a stop, 2 a
  usage refusal.
- **decide opens no file and starts no process.** open and the process starters
  are patched to raise while every row of the table runs, and the patch is shown
  to bite first, so a decision that reached for the disk fails here.

Exit codes (as a command): 0 selftest pass - 1 selftest fail - 2 usage error.
"""
import builtins
import inspect
import io
import os
import subprocess
import sys

import _harness                                    # sets sys.path for scripts/ + hooks/
from _output import safe_stdio                     # noqa: E402
import _decide as M                                # noqa: E402


def _arm(point, **facts):
    return M.decide(dict(facts, point=point))["arm"]


def _exit(step, usage=False):
    return M.decide({"point": "exit", "step": step, "usage": usage})["exit"]


def _status(status):
    return _arm("status", status=status, terminal=("done", "cancelled"),
                known=("pending", "in_progress", "blocked", "done",
                       "cancelled", "held"))


def _gap(no_json=True, session=True, rounds_left=True, auto_spent=False,
         declined=False, declined_spent=False):
    return _arm("clause-gap", noJson=no_json, session=session,
                roundsLeft=rounds_left, autoSpent=auto_spent,
                declined=declined, declinedSpent=declined_spent)


def _rows():
    """Every row of the table the purity case runs, with what it must answer."""
    return [
        (lambda: _exit("dispatch-writer"), M.EXIT_CODES["dispatch"]),
        (lambda: _exit("decide-gate-red"), M.EXIT_CODES["judge"]),
        (lambda: _exit("done", usage=True), M.EXIT_CODES["usage"]),
        (lambda: _status("no-such-status"), "stop-unknown"),
        (lambda: _status("blocked"), "stop-blocked"),
        (lambda: _arm("gate", code=1), "red"),
        (lambda: _arm("no-verdict", cancelled=1, replaced=0, unmeasured=0),
         "rerun"),
        (lambda: _arm("no-verdict", cancelled=2, replaced=0, unmeasured=0),
         "ask"),
        (lambda: M.process_exit("judge"), 0),
        (lambda: _gap(no_json=True), "auto-resume"),
    ]


class _Refused(Exception):
    pass


def _refuse(*_args, **_kwargs):
    raise _Refused("decide reached for the disk or a process")


def _sealed(body):
    """`body()` with every file opener and process starter raising `_Refused`;
    `(result, refused)` - `refused` is the `_Refused` it raised, else None."""
    held = [(builtins, "open"), (io, "open"), (os, "open"), (os, "popen"),
            (os, "system"), (subprocess, "Popen"), (subprocess, "run"),
            (subprocess, "call"), (subprocess, "check_output")]
    saved = [(mod, name, getattr(mod, name)) for mod, name in held]
    for mod, name in held:
        setattr(mod, name, _refuse)
    try:
        return body(), None
    except _Refused as exc:
        return None, exc
    finally:
        for mod, name, real in saved:
            setattr(mod, name, real)


def _cases(check):
    outcomes = tuple(M.VERBS) + ("usage",)
    codes = [M.EXIT_CODES.get(o) for o in outcomes]
    check("dc1 every outcome - each verb `next` can print, and a usage refusal - "
          "has an exit code, and no two share one: %r" % (M.EXIT_CODES,),
          None not in codes and len(set(codes)) == len(codes)
          and sorted(M.EXIT_CODES) == sorted(outcomes))

    check("dc2 a dispatch and a decision exit apart - the pair `next` once "
          "exited 0 for both: dispatch %r, judge %r, ask %r, review %r" % (
              _exit("dispatch-writer"), _exit("decide-gate-red"),
              _exit("decide-high-risk"), _exit("decide-triage")),
          len({_exit("dispatch-writer"), _exit("decide-gate-red"),
               _exit("decide-high-risk"), _exit("decide-triage"),
               _exit("wait-gate"), _exit("done")}) == 6)

    check("dc3 done, stop and a usage refusal keep the codes every other verb of "
          "the script exits with - 0, 1 and 2 - and a usage refusal is usage "
          "whatever step it printed",
          (_exit("done"), _exit("stopped"), _exit("done", usage=True),
           _exit("dispatch-writer", usage=True)) == (0, 1, 2, 2))

    wrong = [(step, verb, _exit(step)) for step, verb in M.SIGNAL_VERBS.items()
             if _exit(step) != M.EXIT_CODES[verb]]
    check("dc4 every step exits with its own verb's code, and a step no verb "
          "names is a stop, as the signal line reads it: %r" % (wrong,),
          not wrong and len(M.SIGNAL_VERBS) > 0
          and _exit("no-such-step") == M.EXIT_CODES["stop"]
          and M.verb_of("no-such-step") == "stop")

    got = dict((s, _status(s)) for s in ("no-such-status", "", None, "blocked",
                                         "done", "cancelled", "in_progress",
                                         "pending", "held"))
    check("dc5 a status outside the plan's vocabulary stops the drive - it is "
          "never started; blocked stops, terminal finishes, in_progress advances, "
          "and pending and held are started: %r" % (got,),
          got == {"no-such-status": "stop-unknown", "": "stop-unknown",
                  None: "stop-unknown", "blocked": "stop-blocked",
                  "done": "finish", "cancelled": "finish",
                  "in_progress": "advance", "pending": "start",
                  "held": "start"})

    gate = dict((c, _arm("gate", code=c)) for c in (0, 1, 2, 3, -9))
    check("dc6 a gate's exit: 0 is green, 1 is red, and any other is the runner's "
          "refusal - never read as a red, never as a green: %r" % (gate,),
          gate == {0: "green", 1: "red", 2: "refused", 3: "refused",
                   -9: "refused"})

    rows = dict(((c, r), _arm("no-verdict", cancelled=c, replaced=r,
                               unmeasured=0))
                for c, r in ((1, 0), (0, 1), (1, 1), (2, 0), (0, 2), (2, 2)))
    check("dc7 a gate run that could not reach a verdict is run again; the same "
          "no-verdict twice in a row - cancelled or replaced - is not launched a "
          "third time, the drive asks: %r (bound %r)" % (rows, M.CANCELLED_BOUND),
          M.CANCELLED_BOUND == 2
          and rows == {(1, 0): "rerun", (0, 1): "rerun", (1, 1): "rerun",
                       (2, 0): "ask", (0, 2): "ask", (2, 2): "ask"})
    unmeasured = dict((u, _arm("no-verdict", cancelled=0, replaced=0,
                               unmeasured=u)) for u in (1, 2, 3))
    check("dc7b a start's runs that reached no verdict on the work are counted "
          "at the same bound: the first is measured again by the drive, the "
          "second and every one after it is asked - never a third run unasked, "
          "never a writer round: %r" % (unmeasured,),
          unmeasured == {1: "rerun", 2: "ask", 3: "ask"})

    try:
        M.decide({"point": "no-such-point"})
        unknown = None
    except ValueError as exc:
        unknown = str(exc)
    try:
        M.decide({"point": "gate"})
        missing = None
    except KeyError as exc:
        missing = str(exc)
    check("dc8 a point the table does not know, and a fact the caller did not "
          "give, raise - neither is answered with a default: %r / %r"
          % (unknown, missing),
          unknown is not None and "no-such-point" in unknown
          and missing is not None and "code" in missing)

    # The seal must bite before its silence means anything: a body that opens a
    # file under it is refused.
    _bitten, bite = _sealed(lambda: open(os.devnull))
    answers, refused = _sealed(lambda: [row() for row, _want in _rows()])
    wanted = [want for _row, want in _rows()]
    check("dc9 decide opens no file and starts no process: every row answers "
          "under a seal on open and the process starters (which refuses an open "
          "of its own: %r), each row answering the arm the table gives it: %r"
          % (bite, refused),
          bite is not None and refused is None and answers == wanted)

    going = [o for o in M.VERBS if o != "stop"]
    process = dict((o, M.process_exit(o)) for o in tuple(M.VERBS) + ("usage",))
    try:
        M.process_exit("no-such-outcome")
        stray = None
    except ValueError as exc:
        stray = str(exc)
    check("dc11 the process exit Claude Code's Bash reads is 0 for every outcome "
          "the drive goes on from, 1 a stop and 2 a usage refusal - while the "
          "per-outcome codes stay apart - and an outcome the table does not "
          "know raises rather than exiting 0: %r / %r" % (process, stray),
          "dispatch" in going and "judge" in going and len(going) > 4
          and all(process[o] == 0 for o in going)
          and process["stop"] == 1 and process["usage"] == 2
          and len(set(M.EXIT_CODES.values())) == len(M.EXIT_CODES)
          and stray is not None and "no-such-outcome" in stray)

    bad = [(name, needs) for name, (options, needs) in M.DECISIONS.items()
           if not set(needs) <= set(options)]
    check("dc10 every decision's --reason answers are answers it offers: %r"
          % (bad,),
          not bad and "gate-red" in M.DECISIONS
          and set(M.PHASE_DECISIONS) <= set(M.DECISIONS))

    # A refused task commit is a decision the drive waits on, never a stop that
    # the next `next` repeats: rerun asks the commit again, override commits
    # over the refused verdict and needs the reason it is recorded with, block
    # stops the task with its reason. It is the orchestrator's to answer, so
    # its printed step is a `judge` and exits as every instruction does.
    offered, needs = M.DECISIONS.get("commit-refused", ((), ()))
    check("dc12 commit-refused is a decision: it offers rerun, override and "
          "block - no retry, since a review of an older writer round is asked "
          "again rather than cleared by a new start - override and block need "
          "--reason (rerun does not), it prints as a judge step, and its "
          "process exit is 0 beside a stop's 1: %r / %r / %r"
          % (offered, needs, M.verb_of("decide-commit-refused")),
          tuple(offered) == ("rerun", "override", "resume", "reindex", "block")
          and tuple(needs) == ("override", "block")
          and M.verb_of("decide-commit-refused") == "judge"
          and M.process_exit(M.verb_of("decide-commit-refused")) == 0
          and M.process_exit("stop") == 1)

    # `override` goes over the gate verdict and no other refusal, so what the
    # pending record says decides whether it is offered. The allow case (a
    # verdict carried) is the one a guard that withheld it everywhere fails.
    carried = {"decision": "commit-refused", "verdict": True,
               "refusalKind": "verdict"}
    earlier = {"decision": "commit-refused", "verdict": False,
               "refusalKind": "verdict"}
    unsaid = {"decision": "commit-refused", "refusalKind": "verdict"}
    other = {"decision": "gate-red", "verdict": False}
    got = [M.withheld(p) for p in (carried, earlier, unsaid, other, None)]
    check("dc13 override is withheld from a commit-refused whose refusal "
          "carried no gate verdict, also when the record does not say, and "
          "from no other decision, nor from a refusal that carried the "
          "verdict: %r" % (got,),
          got == [("resume", "reindex"), ("override", "resume", "reindex"),
                  ("override", "resume", "reindex"), (), ()]
          and set(M.WITHHELD_WHY) == {"override", "resume", "redispatch",
                                      "re-review", "no-change", "accept"})

    # A red at base's `override`, and an unmeasured run's, binds to the run it
    # goes over: open while the record's verdict names one, withheld - with
    # words of its own - when it names none, on every decision that offers it.
    named = {"verdict": {"runId": "r-1"}}
    bound = [M.withheld(dict(named, decision=k))
             for k in M.GATE_OVERRIDE_DECISIONS]
    unbound = [M.withheld({"decision": k, "verdict": v})
               for k in M.GATE_OVERRIDE_DECISIONS
               for v in ({}, {"runId": ""}, None)]
    said = M.withheld_why({"decision": "gate-red-base"}, "override")
    offered = [M.DECISIONS[k] for k in M.GATE_OVERRIDE_DECISIONS]
    check("dc41 override of a red at base, and of a run that reached no "
          "verdict, is offered and needs a reason on each decision offering "
          "it, open while the verdict names its run and withheld, saying why, "
          "when it names none: %r"
          % ((bound, unbound, said, offered),),
          M.GATE_OVERRIDE_DECISIONS == ("gate-red-base",
                                        "gate-red-base-unknown",
                                        "gate-unmeasured")
          and bound == [(), (), ()] and unbound == [("override",)] * 9
          and said == M.GATE_OVERRIDE_WHY
          and all("override" in o[0] and "override" in o[1] for o in offered))

    # The refusal's kind decides which answers are open. A hook refusal is the
    # writer's to fix, so `rerun` is withheld and `resume` open while a session
    # has a round; its twin, a verdict refusal, keeps `rerun`. A kind with no
    # row is offered block alone, and the refusal words name it.
    def kinds(kind, **extra):
        return M.withheld(dict({"decision": "commit-refused",
                                "refusalKind": kind}, **extra))
    hook = kinds("hook", resumable=True)
    hook_spent = kinds("hook", resumable=False)
    verdict = kinds("verdict", verdict=True)
    staged = kinds("foreign-staged")
    unheld = kinds("unheld-index-rows")
    closed = kinds("not-running")
    unknown = kinds("no-such-kind")
    tests_missing = kinds("close-evidence", resumable=True,
                          closeEvidence=["tests-add-missing"])
    records_only = kinds("close-evidence", resumable=True,
                         closeEvidence=["records-only"])
    why = M.withheld_why({"decision": "commit-refused",
                          "refusalKind": "no-such-kind"}, "rerun")
    check("dc31 withheld of a commit-refused reads its refusalKind: a hook "
          "withholds rerun and keeps resume, a verdict keeps rerun and "
          "override, foreign-staged keeps rerun alone, unheld-index-rows keeps "
          "reindex, not-running and an unrowed kind keep block alone, and "
          "close-evidence resumes only over a missing tests.add file: %r"
          % ([hook, hook_spent, verdict, staged, unheld, closed, unknown,
              tests_missing, records_only, why],),
          hook == ("rerun", "override", "reindex")
          and hook_spent == ("rerun", "override", "resume", "reindex")
          and verdict == ("resume", "reindex")
          and staged == ("override", "resume", "reindex")
          and unheld == ("rerun", "override", "resume")
          and closed == ("rerun", "override", "resume", "reindex")
          and unknown == closed
          and tests_missing == hook
          and records_only == closed
          and "'no-such-kind'" in why and "only block" in why)

    # Every kind the commit verb names has a row in the drive's routes, so no
    # named kind falls to the block-only default by omission.
    # A record naming no kind is offered block alone and named `unnamed`;
    # a refusal over a commit that landed keeps `rerun`, which closes on it,
    # whatever its kind - the twin is the same kind with no `landed`.
    kindless = M.withheld({"decision": "commit-refused"})
    kindless_why = M.withheld_why({"decision": "commit-refused"}, "rerun")
    landed = M.withheld({"decision": "commit-refused",
                         "refusalKind": "committed-refused", "landed": "abc123"})
    unlanded = M.withheld({"decision": "commit-refused",
                           "refusalKind": "committed-refused"})
    check("dc33 a kindless commit refusal is offered block alone and named "
          "unnamed, and a landed one keeps rerun while its unlanded twin is "
          "offered block alone: %r" % ([kindless, kindless_why, landed,
                                        unlanded],),
          kindless == ("rerun", "override", "resume", "reindex")
          and "'unnamed'" in kindless_why
          and landed == ("override", "resume", "reindex")
          and unlanded == ("rerun", "override", "resume", "reindex"))

    import _scoped_commit
    check("dc32 every refusal kind of the task commit verb has a route row, "
          "and every row names a kind it defines: %r" % (sorted(
              set(_scoped_commit.REFUSAL_KINDS) ^ set(M.COMMIT_REFUSAL_ROUTES)),),
          set(_scoped_commit.REFUSAL_KINDS) == set(M.COMMIT_REFUSAL_ROUTES)
          and set(M.COMMIT_REFUSAL_ROUTES.values()) <= set(M.ROUTE_ANSWERS))

    # A bug's fix task's no-change decision withholds the no-change answer;
    # the second direction - a decision naming no bug keeps it - is what a
    # guard withholding everywhere fails.
    fix = M.withheld({"decision": "no-change", "bugs": ["BUG-1"]})
    plain = [M.withheld({"decision": "no-change", "bugs": b}) for b in ([], None)]
    check("dc30 no-change is withheld from a no-change decision over a bug's "
          "fix task and kept for one naming no bug, and the refusal names the "
          "cancel-then-bug-close route: %r" % ((fix, plain),),
          fix == ("no-change",) and plain == [(), ()]
          and "/audit:bug close" in M.withheld_why(
              {"decision": "no-change", "bugs": ["BUG-1"]}, "no-change"))

    # A reviewer session that stated findings is unresolved: no fresh session
    # is offered over it, and a shape refusal resumes that same session. The
    # second direction - a session that stated nothing keeps redispatch and
    # re-review, and its shape refusal is asked - is what a guard withholding
    # everywhere fails.
    pend = [{"decision": d, "statedFindings": s}
            for d in ("reviewer-return-unread", "reviewer-return-refused")
            for s in (True, False)]
    got = [M.withheld(p) for p in pend]
    turn = dict(((cause, normal, stated, spent), M.decide({
        "point": "reviewer-return", "cause": cause, "endedNormally": normal,
        "statedFindings": stated, "autoSpent": spent})["arm"])
        for cause in ("no-json", "shape") for normal in (True, False)
        for stated in (True, False) for spent in (True, False))
    options, needs = M.DECISIONS["reviewer-return-unread"]
    check("dc23 while a session that stated findings is unresolved, redispatch "
          "and re-review are withheld and kept for one that stated none; a "
          "shape refusal over stated findings resumes the session once, a "
          "no-JSON message resumes one that ended normally once, and a spent "
          "resume asks: %r" % ((got, turn, options, needs),),
          got == [("redispatch",), (), ("re-review",), ("resume",)]
          and turn[("shape", True, True, False)] == "auto-resume"
          and turn[("shape", False, True, False)] == "auto-resume"
          and turn[("shape", True, False, False)] == "ask"
          and turn[("no-json", True, False, False)] == "auto-resume"
          and turn[("no-json", True, True, False)] == "auto-resume"
          and turn[("no-json", False, True, False)] == "ask"
          and [k for k, v in turn.items() if k[3] and v != "ask"] == []
          and tuple(options) == ("resume", "redispatch", "block")
          and tuple(needs) == ("block",)
          and M.verb_of("decide-reviewer-return-unread") == "judge")

    # A refused reviewer return that stated findings offers `resume` and
    # `block` - never `block` alone. The allow case (nothing stated) keeps
    # `re-review` and withholds `resume`, so a guard offering it everywhere
    # fails; a record that does not say is read as nothing stated.
    refused = M.DECISIONS["reviewer-return-refused"][0]
    offers = dict((label, tuple(a for a in refused if a not in M.withheld(p)))
                  for label, p in (
        ("stated", {"decision": "reviewer-return-refused",
                    "statedFindings": True}),
        ("none", {"decision": "reviewer-return-refused",
                  "statedFindings": False}),
        ("unsaid", {"decision": "reviewer-return-refused"})))
    check("dc23b a reviewer-return-refused decision whose pending names "
          "statedFindings offers resume and block, never block alone, and "
          "re-review is the answer it withholds; one that stated nothing "
          "offers re-review and block, with resume refused in its own words: "
          "%r" % (offers,),
          offers == {"stated": ("resume", "block"),
                     "none": ("re-review", "block"),
                     "unsaid": ("re-review", "block")}
          and "stated no findings" in M.withheld_why(
              {"decision": "reviewer-return-refused"}, "resume")
          and M.withheld_why({"decision": "review-high"}, "resume")
          == M.WITHHELD_WHY["resume"])

    # An unreadable phase-reviewer or validation return, its resume spent, is
    # a phase decision answered resume, redispatch or block. `redispatch` is
    # open only over a phase review whose record says it stated nothing - the
    # allow case a guard withholding it everywhere fails - and a record that
    # names no scope or no findings fails closed, as the answer cannot be
    # honoured for a validation pass at all.
    pru = "phase-return-unread"
    offered = dict((label, tuple(a for a in M.DECISIONS[pru][0]
                                 if a not in M.withheld(p)))
                   for label, p in (
        ("review-none", {"decision": pru, "scope": "review",
                         "statedFindings": False}),
        ("review-stated", {"decision": pru, "scope": "review",
                           "statedFindings": True}),
        ("validation", {"decision": pru, "scope": "validation",
                        "statedFindings": False}),
        ("unsaid", {"decision": pru})))
    check("dc23c phase-return-unread offers resume and block always and "
          "redispatch only over a phase review that stated none; it is a "
          "phase decision a judge answers, and block alone needs a reason: "
          "%r" % (offered,),
          offered == {"review-none": ("resume", "redispatch", "block"),
                      "review-stated": ("resume", "block"),
                      "validation": ("resume", "block"),
                      "unsaid": ("resume", "block")}
          and pru in M.PHASE_DECISIONS
          and M.DECISIONS[pru][1] == ("block",)
          and M.verb_of("decide-" + pru) == "judge"
          and M.withheld_why({"decision": pru, "scope": "validation"},
                             "redispatch") == M.VALIDATION_REDISPATCH_WHY
          and M.withheld_why({"decision": pru, "scope": "review"},
                             "redispatch") == M.WITHHELD_WHY["redispatch"])

    # A review past its send-back holding a high finding: its `resume` is a
    # writer round, open only while the record says one is left. The allow
    # case (`resumable` true) is the one a guard withholding it always fails;
    # confirm is never among its options, whatever the record says.
    left = {"decision": "review-high", "resumable": True}
    spent = {"decision": "review-high", "resumable": False}
    silent = {"decision": "review-high"}
    got = [M.withheld(p) for p in (left, spent, silent)]
    options, needs = M.DECISIONS["review-high"]
    check("dc19 review-high offers fix, resume and block and never confirm, "
          "block needing a reason; resume is withheld when no round is left "
          "and when the record does not say, and kept when one is: %r"
          % ((got, options, needs, M.verb_of("decide-review-high")),),
          got == [(), ("resume",), ("resume",)]
          and tuple(options) == ("fix", "resume", "block")
          and "confirm" not in options and tuple(needs) == ("block",)
          and M.verb_of("decide-review-high") == "judge")

    # The deferred suites are the phase gate's alone: no decision is asked of
    # a combined run of them between tasks, so neither kind nor step remains.
    gone = [k for k in ("deferred-red", "deferred-inconclusive")
            if k in M.DECISIONS] + [s for s in (
                "decide-deferred-red", "decide-deferred-inconclusive",
                "dispatch-deferred", "wait-deferred") if s in M.SIGNAL_VERBS]
    check("dc22 no decision or step of the retired deferred run is left - "
          "deferred-red, deferred-inconclusive, their decide- steps and the "
          "run's dispatch and wait: %r" % (gone,), gone == [])

    kinds = getattr(M, "STOP_KINDS", None)
    want = ("environment", "outside-edit", "verb-refusal", "answer-outcome",
            "terminal", "defect", "relayed", "owed-decision")
    check("sd1 STOP_KINDS names every drive stop kind, in order, each with a "
          "one-sentence definition, and holds no kind a stop may not declare "
          "(a membership test is what refuses one): %r" % (kinds,),
          isinstance(kinds, dict) and tuple(kinds) == want
          and all(isinstance(d, str) and d.strip().endswith(".")
                  for d in kinds.values())
          and "stopped" not in kinds and "unknown" not in kinds)

    _clause_gap_cases(check)
    _clause_gap_prose_cases(check)
    _answer_cases(check)


def _clause_gap_cases(check):
    """The `clause-gap` point: which writer clause gaps the drive answers
    itself. Every combination of the four facts is enumerated, so a rule that
    resumes on a readable answer, on a second no-JSON message or past the
    budget answers some row wrongly."""
    got = dict(((nj, s, r, a), _gap(nj, s, r, a))
               for nj in (True, False) for s in (True, False)
               for r in (True, False) for a in (True, False))
    resumed = sorted(k for k, v in got.items() if v == "auto-resume")
    asked = sorted(k for k, v in got.items() if v == "ask")
    check("dc20 only a message with no readable JSON, from a recorded session "
          "with a round left and no automatic resume yet on this start, is "
          "resumed by the drive; a readable answer leaving a clause uncovered, "
          "or a second no-JSON message, is asked of the writer's decision; no "
          "session or no round left is the plain decision: %r" % (got,),
          resumed == [(True, True, True, False)]
          and got[(False, True, True, False)] == "ask-writer"
          and got[(True, True, True, True)] == "ask-writer"
          and got[(False, True, True, True)] == "ask-writer"
          and asked == sorted(k for k in got if not (k[1] and k[2])))

    # A declined clause: every combination of the six facts, so a rule that
    # asks a human on the first decline, never asks one, or asks one past the
    # budget in place of the plain decision answers some row wrongly.
    every = dict(((nj, s, r, a, d, ds), _gap(nj, s, r, a, d, ds))
                 for nj in (True, False) for s in (True, False)
                 for r in (True, False) for a in (True, False)
                 for d in (True, False) for ds in (True, False))
    human = sorted(k for k, v in every.items() if v == "ask-human")
    check("dc34 a clause the writer declined is asked of the writer the first "
          "time and of a human once a declined round was dispatched this "
          "start - only with a session and a round left, and never over the "
          "one automatic no-JSON resume; with no decline the arms are the "
          "four-fact table's: %r" % (human,),
          human == sorted(k for k in every if k[1] and k[2] and k[4] and k[5]
                          and not (k[0] and not k[3]))
          and every[(False, True, True, False, True, False)] == "ask-writer"
          and every[(False, True, True, False, True, True)] == "ask-human"
          and every[(False, True, False, False, True, True)] == "ask"
          and all(every[k + (False, ds)] == got[k]
                  for k in got for ds in (True, False)))
    offered, needs = M.DECISIONS["clauses-uncovered-writer"]
    plain = {"decision": "clauses-uncovered-writer"}
    waivable = dict(plain, **{M.WAIVABLE_KEY: [{"n": 2, "text": "t"}]})
    check("dc35 clauses-uncovered-writer offers accept with a reason, withheld "
          "unless the record names a clause to waive, and in its own words: "
          "%r" % ((offered, needs, M.withheld(plain), M.withheld(waivable)),),
          "accept" in offered and "accept" in needs
          and M.withheld(plain) == ("accept",) and M.withheld(waivable) == ()
          and M.withheld_why(plain, "accept") == M.WITHHELD_WHY["accept"])


def _comment_above(source, opening):
    """The `#` block directly above the first line opening with `opening`, as
    one line of words."""
    lines = [line.strip() for line in source.splitlines()]
    end = next(i for i, line in enumerate(lines) if line.startswith(opening))
    start = end
    while start and lines[start - 1].startswith("#"):
        start -= 1
    return " ".join(" ".join(l.lstrip("#") for l in lines[start:end]).split())


def _clause_gap_prose_cases(check):
    """When the module says a clause gap is read. The drive reads it before it
    launches the task gate and again at the filing (`writer_answer`), so a
    sentence placing it at a green gate claims a run that has not happened."""
    said = (_comment_above(inspect.getsource(M), '"clauses-uncovered-writer":'),
            " ".join(M._clause_gap_turn.__doc__.split()))
    wanted = ("read before the task gate is launched",
              "again at the filing (`writer_answer`)")
    check("dc21 the decision row's comment and `_clause_gap_turn` both say the "
          "clause gap is read before the task gate is launched and again at "
          "the filing, and neither places it at a green gate: %r" % (said,),
          all(w in s for s in said for w in wanted)
          and not any("green gate" in s.lower() for s in said))


def _answer(computed, answered):
    return M.decide({"point": "answer", "computed": computed,
                     "answered": answered})


def _answer_cases(check):
    """The `answer` point: the decision the drive just computed, against the
    one a recorded answer was given to. Only the computed one is ever handed
    back to print - a recorded decision is an identity an answer binds to,
    never a decision of its own."""
    gap = {"decision": "scope-gap", "task": "P1.1", "start": None,
           "why": "vitest does not collect lib/store.test.ts"}
    same = [_answer(dict(gap), dict(gap)) for _ in range(2)]
    check("dc14 decide over the same facts gives the same decision twice: the "
          "decision computed is the one the answer was given to, so the answer "
          "applies, and the decision handed back is the computed one: %r"
          % (same,),
          same[0] == same[1] and same[0]["arm"] == "apply"
          and same[0]["decision"] == gap)

    # The facts changed: the task was started since the answer's decision was
    # asked, so the decision computed now is another start's - and another
    # decision altogether once the gap is gone.
    moved = dict(gap, start="2026-11-29T00:00:00Z")
    red = {"decision": "gate-red", "task": "P1.1", "start": None, "why": "x"}
    other = {"decision": "scope-gap", "task": "P1.2", "start": None, "why": ""}
    got = [_answer(c, gap) for c in (moved, red, other)]
    check("dc15 over changed facts the old decision is not reused: a decision "
          "at another start, another decision, or the same one about another "
          "task is not the one answered, so the answer is not applied and the "
          "decision handed back is the one computed now: %r" % (got,),
          [g["arm"] for g in got] == ["not-applied"] * 3
          and [g["decision"] for g in got] == [moved, red, other])

    words = dict(gap, why="different words, the same decision")
    asked = [_answer(gap, None), _answer(words, gap)]
    check("dc16 with no answer the computed decision is asked; and the words a "
          "decision is put in are not its identity - the same decision, "
          "subject and start in other words still takes the answer: %r"
          % (asked,),
          asked[0]["arm"] == "ask" and asked[0]["decision"] == gap
          and asked[1]["arm"] == "apply" and asked[1]["decision"] == words)

    try:
        _answer(None, gap)
        nothing = None
    except (KeyError, ValueError) as exc:
        nothing = str(exc)
    check("dc17 no decision computed is no decision to answer or print: the "
          "point refuses rather than handing back the recorded one: %r"
          % (nothing,),
          nothing is not None)

    # An answer drops the identity and keeps the stop: the one record that is
    # open and the one that is history differ in that field alone, so a reader
    # of the stop's presence, or of its decision, gets one of the two wrong.
    parked = {"decision": "gate-red", "task": "P1.1", "start": "s"}
    stop = {"decision": "gate-red", "subject": "P1.1", "basis": "red"}
    opened = {M.DRIVE_KEY: {"stop": dict(stop, **{M.PARKED_FIELD: parked})}}
    answered = {M.DRIVE_KEY: {"stop": dict(stop),
                              "answer": {"word": "retry"}}}
    blank = {M.DRIVE_KEY: {"stop": dict(stop, **{M.PARKED_FIELD: {}})}}
    shapes = [M.open_stop(p) for p in (opened, answered, blank, {}, None,
                                       {M.DRIVE_KEY: "x"}, {M.DRIVE_KEY: {"stop": 1}})]
    check("dc18 a stop is open only while it holds the identity an answer is given "
          "to: the open one is returned whole, and an answered one, one with an "
          "empty identity, no drive record and a record of the wrong shape are "
          "None: %r" % (shapes,),
          shapes[0] == opened[M.DRIVE_KEY]["stop"] and shapes[1:] == [None] * 6)


def _owed_cases(check):
    """`owed_kind`: every step but a done and a stop owes one thing a caller
    can act on, and a step owing nothing it carries is refused."""
    kinds = [(s, M.owed_kind(s, True, [], []) if M.verb_of(s) in
              ("ask", "judge", "review") else None)
             for s in sorted(M.SIGNAL_VERBS)]
    check("do1 every step asking an answer owes one, with its record: %r"
          % ([k for k in kinds if M.verb_of(k[0]) in ("ask", "judge", "review")
              and k[1] != M.OWED_ANSWER],),
          all(k == M.OWED_ANSWER for s, k in kinds
              if M.verb_of(s) in ("ask", "judge", "review")))
    refused = []
    for step in ("decide-phase-tree", "decide-gate-red", "decide-triage"):
        try:
            M.owed_kind(step, False, ["a run"], ["a prompt"])
        except ValueError as exc:
            refused.append(str(exc))
    check("do2 THE RED TWIN: a step asking an answer with no decision record is "
          "refused, whatever runs or prompts it carries: %r" % (refused,),
          len(refused) == 3
          and all("carries no decision record" in r for r in refused))
    got = (M.owed_kind("wait-writer", False, ["python3 x"], []),
           M.owed_kind("dispatch-wave", False, ["python3 x"], ["brief"]),
           M.owed_kind("dispatch-writer", False, [], ["brief"]),
           M.owed_kind("wait-ci", False, [], []),
           M.owed_kind("follow-browser", False, [], []),
           M.owed_kind("stop-index-lock", False, [], []),
           M.owed_kind("done-task", False, [], []),
           M.owed_kind("stopped", False, [], []))
    check("do3 a wait or dispatch owes its run: lines, its prompts when it has "
          "any, or its OWED_WITHOUT_RUN kind; done and stop owe nothing: %r"
          % (got,),
          got == (M.OWED_RUN, M.OWED_PROMPT, M.OWED_PROMPT, "poll", "recipe",
                  "poll", None, None))
    bare = []
    for step in ("wait-writer", "dispatch-gate", "wait-gate"):
        try:
            M.owed_kind(step, False, [], [])
        except ValueError as exc:
            bare.append(str(exc))
    check("do4 THE RED TWIN: a wait or dispatch with no run: line, no prompt "
          "and no OWED_WITHOUT_RUN row is refused: %r" % (bare,),
          len(bare) == 3 and all("owes nothing" in b for b in bare))
    try:
        wave = M.owed_kind("dispatch-wave", False, [], [],
                           ["dispatch-reviewer-session", "follow-browser"])
    except ValueError as exc:
        wave = "refused: %s" % (exc,)
    try:
        M.owed_kind("dispatch-wave", False, [], [],
                    ["dispatch-reviewer-session", "dispatch-gate"])
        empty = None
    except ValueError as exc:
        empty = str(exc)
    check("do4w a wave carrying no run: line and no prompt owes what a member "
          "owes in OWED_WITHOUT_RUN, and a wave none of whose members has a "
          "row is still refused: %r" % ((wave, empty),),
          wave == "recipe" and empty is not None and "owes nothing" in empty)
    check("do5 every OWED_WITHOUT_RUN row names a dispatch or wait step: %r"
          % (M.owed_gaps(),), M.owed_gaps() == [])
    kept = dict(M.OWED_WITHOUT_RUN)
    try:
        M.OWED_WITHOUT_RUN["decide-triage"] = ("poll", "a wrong row")
        M.OWED_WITHOUT_RUN["no-such-step"] = ("poll", "a wrong row")
        wrong = M.owed_gaps()
    finally:
        M.OWED_WITHOUT_RUN.clear()
        M.OWED_WITHOUT_RUN.update(kept)
    check("do6 THE RED TWIN: a row naming a decide step or no step is named: %r"
          % (wrong,),
          len(wrong) == 2 and any(w.startswith("no-such-step") for w in wrong)
          and any(w.startswith("decide-triage") for w in wrong))


def _all_cases(check):
    _cases(check)
    _owed_cases(check)


def _selftest():
    return _harness.run(_all_cases)


if __name__ == "__main__":
    safe_stdio()
    if "--selftest" in sys.argv[1:]:
        raise SystemExit(_selftest())
    sys.stderr.write("usage: test__decide.py --selftest\n")
    raise SystemExit(2)
