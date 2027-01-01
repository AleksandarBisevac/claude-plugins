#!/usr/bin/env python3
"""
What the drive decides, as one table and one pure function: every decision the
drive can wait on, the answers each offers and the ones that need `--reason`,
the verb each printed step is, the code each outcome of `next` has, and the
process exit it leaves.

WHY A MODULE OF ITS OWN. `drive-phase.py` reads its facts lazily, and some of
those reads act - a mark is spent, a journal row written, git asked - so it
cannot hand everything to one gather-then-decide step (its own section
`deciding a step on facts` says why). What it can hand over is every decision
made on values it already holds, and that is what lives here: `decide(facts)`
takes plain values and answers an arm, opening no file and starting no process,
so each row of the table is a case in `tests/test__decide.py` with no fixture
behind it. The drive gathers the facts at each point, asks, and performs the
arm it is given; the branch that answered inline is gone from it.

ONE CODE PER OUTCOME, AND A PROCESS EXIT THAT IS NOT IT. `next` used to exit 0
for a dispatch, a decision and a finished phase alike, so a caller reading the
code alone could not tell an instruction to act from one to stop and ask. Each
verb a step prints now has a code of its own (`EXIT_CODES`); `done`, `stop` and
a usage refusal keep the codes the script's other verbs already exit with.
Those codes are what `next --outcome-exit` exits with, for a script. The exit
`next` leaves by default is `process_exit` of the outcome instead - 0 for every
outcome the drive goes on from, 1 a stop, 2 a usage refusal - because Claude
Code shows a non-zero Bash exit as a failed tool call and runs no PostToolUse
hook after it, and the model runs `next` after nearly every step. Neither set
of codes is a compatibility promise.

A FACT THE CALLER DID NOT GIVE RAISES `KeyError`, and a point the table does
not know raises `ValueError`: neither is answered with a default, since a
default here is a decision nobody made.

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

# --- the decisions and their answers -------------------------------------------
# Each decision's options, and the ones that need `--reason`. A decision with no
# options is one only the plan can change; nothing here answers it.
DECISIONS = {
    "gate-red": (("retry", "rerun", "block"), ("block",)),
    # A red gate on a task whose writer session is recorded, with a resume
    # round left: `resume` sends the failing lines to that session.
    "gate-red-writer": (("resume", "retry", "rerun", "block"), ("block",)),
    # A red gate whose base commit fails every case it fails: no session can
    # fix it, so none is offered. `override` goes on over the red on the
    # human's reason: the drive goes the task's ordinary way on - whatever
    # proof it owes, its reviewer, its close - and the close's commit carries
    # the reason as its override (`gate_override`); nothing is committed by
    # the answer itself. `_autonomy` never takes it: no row of `DRIVE_ANSWERS`
    # names it.
    "gate-red-base": (("block", "rerun", "override"), ("block", "override")),
    # A red gate whose base could not be known - the base run left no reading,
    # or one naming no base run: no session is sent unasked, since nothing
    # says the task introduced it. `measure-base` drops the start's base mark
    # so the base is measured again; `resume` and `retry` are the way past a
    # base that can never be measured, offered and never recommended - both
    # refused while the start's base mark says the base can still be measured
    # (`base_refusal`) - and `resume` is refused where the red carries no
    # writer session. `override` goes on over the red on the human's
    # reason, as it does for `gate-red-base`. Its signal
    # is `ask` (`SIGNAL_VERBS`): two of its options spend a writer round or an
    # attempt on a red nothing blames on the task, so the pipeline commands put
    # it to the human; nothing here checks who answers.
    "gate-red-base-unknown": (("rerun", "measure-base", "block", "resume",
                               "retry", "override"), ("block", "override")),
    # A task's gate whose runs came back cancelled `CANCELLED_BOUND` times in a
    # row (`cancelled_gate`), or were replaced by another run's record that many
    # times (`replaced_gate`): `rerun` launches it once more with the counts
    # started again, `block` stops the task with the reason. No attempt is
    # spent either way: a cancel is not the work's fault.
    "gate-cancelled": (("rerun", "block"), ("block",)),
    # A task's gate the drive measured again and still cannot charge: runs
    # of one start that reached no verdict `CANCELLED_BOUND` times - a step
    # stopped at its bound, one that could not run (`settle_unmeasured` in
    # the drive) - or a red naming no failing check that the drive's own
    # rerun repeated and the base showed too, or could not show
    # (`unattributed_decision`). The work may cause either, and so may the
    # machine: the line names what each run recorded, and the human reads
    # it. A red naming no check that the base does not show is the work's,
    # and its writer is sent without asking. `rerun` measures it once more,
    # `override` goes on over the run on the human's reason, as over a red at
    # base, `block` stops the task. `_autonomy` never takes it: no row of
    # `DRIVE_ANSWERS` names it.
    "gate-unmeasured": (("rerun", "override", "block"), ("override", "block")),
    # The same count reached by the phase's gate: `rerun` launches it once
    # more, `decline` is the human's no to signing the phase off over a gate
    # that never reached a verdict, as for sign-off's other decisions.
    "phase-gate-cancelled": (("rerun", "decline"), ("decline",)),
    # A task's red-first proof whose background children ended with no
    # outcome `CANCELLED_BOUND` times in a row in one writer round at one HEAD
    # (`proof_lost_stop`): `rerun` launches it once more with the count
    # started again, `block` stops the task with the reason. No attempt or
    # round is spent: a lost child is not the work's fault.
    "proof-lost": (("rerun", "block"), ("block",)),
    "no-executor-return": (("resume", "retry", "block"), ("block",)),
    # A writer session round that left no result - the runner could not run
    # it, or it ended with no result event: nothing to prove or file.
    # `retry` starts a fresh session and spends an attempt.
    "no-writer-result": (("retry", "block"), ("block",)),
    # A writer session that committed the task's files past its dispatch:
    # nothing is filed until a human takes the commit out (`recheck`).
    "writer-committed": (("recheck", "block"), ("block",)),
    # HEAD moved past the dispatch by commits that are not the session's:
    # `file` proves and files the work against the new HEAD.
    "head-moved": (("file", "block"), ("block",)),
    # git named no HEAD before or after the session: the commit check could not
    # be made, so nothing is filed until `file` reads HEAD again.
    "head-unknown": (("file", "block"), ("block",)),
    # The red-first proof of a writer's work did not hold: back to its session.
    "red-refused-writer": (("resume", "block"), ("block",)),
    "red-refused": (("retry", "block"), ("block",)),
    # A writer's last message that leaves a clause unanswered, read before the
    # task gate is launched and again at the filing (`writer_answer`): back to
    # the session while a round is left, else a fresh retry. A message with no
    # readable JSON answer is resumed with no model turn, once per start
    # (`_clause_gap_turn`); a readable answer's gap is always asked, and a
    # clause declined again after a round that sent that clause back is asked
    # of a human. There `accept` waives those clauses on the human's reason -
    # the clause is not owed, or contradicts the task - and the filing goes on
    # without them; it is withheld everywhere else (`withheld`), and
    # `_autonomy` never takes it, since no row of `DRIVE_ANSWERS` names it.
    "clauses-uncovered-writer": (("resume", "accept", "block"),
                                 ("accept", "block")),
    # A writer's claim the drive's own act left bound to no tree - a widen, or
    # an integration that merged a sibling's bytes - whose own files no longer
    # hash to its digest in the tree the writer wrote: the drive cannot file it
    # again as the writer's, so the session re-answers over the tree as it
    # stands (`resume`, a round); `block` keeps the task. No `rerun`: the
    # commit would be asked over the same record and refused the same way.
    "claim-unbound-writer": (("resume", "block"), ("block",)),
    # The same claim with no writer round left, or no session recorded: only a
    # writer's new answer binds it, so `retry` starts the task afresh (an
    # attempt) and `block` keeps the task; no `rerun`, for the same reason.
    "claim-unbound": (("retry", "block"), ("block",)),
    "clauses-uncovered": (("retry", "block"), ("block",)),
    # A test file changed after the filed proof the commit is bound to.
    "tests-moved": (("retry", "block"), ("block",)),
    # The task commit verb refused: the drive stops at the refusal instead of
    # asking the same commit again. `rerun` asks it once more - the answer is
    # the changed input, a tree or a plan the human settled meanwhile - and,
    # over a refused gate verdict, which no settling of the tree records
    # anew, measures the gate first and asks the commit over that run; `override`
    # commits over a refused verdict with the human's reason, which the verb
    # carries as `Audit-Override`; `block` stops the task with the reason.
    # `override` is offered only when the refusal carried the verdict it went
    # over (`withheld`): the verb reads `--override-verdict` at its verdict
    # check alone, so a reason written for any earlier refusal would wait to
    # override a verdict nobody had seen. A review of an older writer round is
    # no refusal a new start must clear: the drive asks the reviewer again for
    # the round the task holds before it asks the commit, so no `retry` is
    # offered here.
    # Which of `rerun`, `override`, `resume` and `reindex` is open is read off
    # the refusal's kind (`COMMIT_REFUSAL_ROUTES`, through `withheld`): `resume`
    # sends the refusal's words to the recorded writer session, `reindex` runs
    # the plan's reindex verb and asks the commit again.
    "commit-refused": (("rerun", "override", "resume", "reindex", "block"),
                       ("override", "block")),
    "no-reviewer-return": (("redispatch", "not-asked"), ("not-asked",)),
    # A reviewer session's last message the drive's own filing refused for its
    # shape: the refusal is kept on the start, so the session is never filed
    # again. `re-review` dispatches a fresh session handed the refusal's words
    # after its brief; `block` blocks the task with the refusal as its reason,
    # which is why it needs no `--reason` of its own. `resume` asks that same
    # session once more with the refusal's words attached, and is offered only
    # when the session stated findings - the one case `re-review` is withheld,
    # so a human is never left with `block` alone once the automatic resume is
    # spent or its reply is refused again.
    "reviewer-return-refused": (("resume", "re-review", "block"), ()),
    # A reviewer session's last message holding no return the drive can read,
    # once its one JSON-only resume is spent (`_reviewer_return_turn`):
    # `resume` asks that same session once more for the JSON alone,
    # `redispatch` hands the review to a fresh session - withheld while the
    # session stated findings (`withheld`) - and `block` needs a reason.
    "reviewer-return-unread": (("resume", "redispatch", "block"), ("block",)),
    # A filed executor return whose stamp holds a file list other than the one
    # the task declares now: `retry` dispatches again under the new scope (an
    # attempt spent), `close` goes on with the reason recorded.
    "scope-changed": (("retry", "close", "block"), ("close", "block")),
    # A task review of the round after its send-back that still holds a high
    # finding or a regression no fix task carries yet: no confirm and no
    # commit is offered over it, so it is asked before the high-risk point.
    # `fix` files the review's findings on the phase with a fix task for each
    # one it holds, the triage's own path, and closes nothing; `resume` sends
    # them to the recorded writer session as a round, under the cap every
    # resume counts against, and is withheld once that cap is spent
    # (`withheld`); `block` stops the task with the reason.
    "review-high": (("fix", "resume", "block"), ("block",)),
    "high-risk": (("confirm", "block"), ("block",)),
    "no-change": (("no-change", "retry"), ("no-change",)),
    # A wave member's integration onto the phase tree: refused by name (a
    # conflict, a lockfile, a dirty phase tree), or owed a word on paths the
    # task changed and never declared.
    "integration-refused": (("redo", "block"), ("block",)),
    # A member's tree the mover would not bring to the phase head - its work
    # changes a file that moved there. Measured at the base the phase has left,
    # its gate would charge the task with reds the phase has since fixed, so no
    # gate runs there: `redo` is the same recut integration-refused offers.
    "tree-behind": (("redo", "block"), ("block",)),
    # Every other way the mover declines - a tree not at its recorded base, one
    # with no marker or gone, a nested repository, an ignored file in the head's
    # way, a git that could not say. No gate runs there either, and a recut is
    # no remedy: it would take down what it cannot carry. A human settles it.
    "tree-not-moved": (("block",), ("block",)),
    "undeclared-change": (("widen", "discard", "block"), ("block",)),
    # Before the start: a test the task declares and its runner will never
    # collect (`scope_gap`).
    "scope-gap": (("widen", "block"), ("block",)),
    "review-answer": (("continue",), ("continue",)),
    "stalled": ((), ()),
    # `accept` settles the reviewer answers a human decides and `decline` is
    # their no, and `re-review` dispatches the phase review again over fix
    # tasks it never saw; the triage refuses each where it has nothing to act
    # on (`answer_refusal`). Every decision a human can say no to takes
    # `decline`, which hands back to the work (`decline_answer`). `carry` hands
    # the open low findings to the task or bug `--to` names, recorded at
    # sign-off: the answer the triage recommends for a low. `leave` keeps the
    # findings `--fix` names open with the human's reason, which sign-off
    # records as each one's disposition - no fix task made to be cancelled.
    "triage": (("sign-off", "fix", "carry", "leave", "accept", "decline",
                "re-review"),
               ("sign-off", "leave", "accept", "decline")),
    # At `review.maxRounds` with a round still wanted: `carry` hands every open
    # finding to `--to` and signs off with `--reason` as the summary;
    # `one-more-round` raises this phase's cap by one; `sign-off` accepts the
    # open findings open, as the triage's does.
    "round-cap": (("carry", "one-more-round", "sign-off"), ("carry", "sign-off")),
    "no-phase-review-return": (("redispatch",), ()),
    # A phase reviewer's, or a validation pass's, last message holding no
    # return the drive can read, once its one JSON-only resume is spent
    # (`_reviewer_return_turn`): `resume` asks that same session once more for
    # the JSON alone, `redispatch` hands the phase review to a fresh session -
    # withheld while the session stated findings, and always for a validation
    # pass, which no fresh session may replace (`withheld`) - and `block` stops
    # the phase on the human's reason.
    "phase-return-unread": (("resume", "redispatch", "block"), ("block",)),
    "invariant-breach": (("accept", "decline"), ("accept", "decline")),
    "gate-coverage": (("accept", "decline"), ("accept", "decline")),
    "runtime-boot": (("booted", "not-reachable", "decline"),
                     ("booted", "not-reachable", "decline")),
    "not-fast-forward": (("no-ff", "leave"), ("leave",)),
    # The checkout `next` runs in does not hold the phase's branch: `go-there`
    # and `block` when another worktree holds it, `make-tree` and `here` when
    # the branch would be cut here for a phase of waves or rooted task trees.
    # The drive offers only the pair its reading opens and writes nothing
    # while it is asked.
    "phase-tree": (("go-there", "block", "make-tree", "here"), ("block",)),
}
# The decisions sign-off owns, answered by `apply_phase_answer`.
# What a drive stop is, by whether its condition holds again on the next
# `next`. A stop whose condition persists is owed as a decision with an answer
# that changes an input to it; `owed-decision` marks one not yet converted.
STOP_KINDS = {
    "environment": "git, a file, a process or a launch failed or was "
                   "unreadable at this call; the next `next` asks again.",
    "outside-edit": "the remedy is an edit only a human can make outside the "
                    "plugin's records - config, the work tree, a command the "
                    "plan names; the words name that edit and never a "
                    "plugin verb.",
    "verb-refusal": "refuses the caller's own invocation - submit, --slice - "
                    "and is not printed by `next` as a step.",
    "answer-outcome": "an answer could not be carried out, and the decision "
                      "is recomputed with its answers on the next `next`.",
    "terminal": "the step stands, and nothing re-asks it.",
    "defect": "an input the drive built itself is malformed; only a code "
              "fix clears it.",
    "relayed": "a sub-verb's refusal in its own words and remedy; "
               "persistence is the verb's.",
    "owed-decision": "a stop whose condition persists, not yet converted to "
                     "a decision.",
}


PHASE_DECISIONS = ("triage", "round-cap", "no-phase-review-return",
                   "phase-return-unread",
                   "invariant-breach", "gate-coverage", "runtime-boot",
                   "not-fast-forward", "phase-gate-cancelled")

# --- the verbs and their exit codes --------------------------------------------
# Every step the drive prints maps to one verb (`signal_verb_gaps()` in the drive
# names a step that maps to none). `judge` is a decision the orchestrator answers
# itself, `ask` one it puts to the human first, `review` the phase review's
# triage, `wait` a step something outside the drive must finish before the next
# `next`.
VERBS = ("dispatch", "wait", "ask", "judge", "review", "done", "stop")
SIGNAL_VERBS = {
    "dispatch-wave": "dispatch", "dispatch-writer": "dispatch",
    "resume-writer": "dispatch", "sendback-writer": "dispatch",
    "decide-gate-red-writer": "judge",
    "decide-gate-red-base": "ask", "decide-gate-red-base-unknown": "ask",
    "decide-gate-cancelled": "ask", "decide-phase-gate-cancelled": "ask",
    "decide-gate-unmeasured": "ask",
    "decide-proof-lost": "ask",
    "wait-writer": "wait", "decide-writer-committed": "ask",
    "dispatch-gate": "dispatch", "wait-gate": "wait",
    "dispatch-base": "dispatch", "wait-base": "wait",
    "dispatch-attribution": "dispatch", "wait-attribution": "wait",
    "dispatch-proof": "dispatch", "wait-proof": "wait",
    "dispatch-reviewer-session": "dispatch", "wait-reviewer-session": "wait",
    "dispatch-validation": "dispatch", "wait-validation": "wait",
    "decide-head-moved": "judge", "decide-head-unknown": "judge",
    "decide-red-refused-writer": "judge",
    "decide-red-refused": "judge", "decide-tests-moved": "judge",
    "decide-commit-refused": "judge",
    "decide-clauses-uncovered-writer": "judge", "decide-clauses-uncovered": "judge",
    "decide-claim-unbound-writer": "judge",
    "decide-claim-unbound": "judge",
    "decide-integration-refused": "judge", "decide-undeclared-change": "judge",
    "decide-tree-behind": "judge", "decide-tree-not-moved": "ask",
    "decide-scope-gap": "judge", "decide-gate-red": "judge",
    "decide-no-executor-return": "judge", "decide-scope-changed": "judge",
    "decide-no-writer-result": "judge",
    "decide-no-reviewer-return": "judge", "decide-no-change": "judge",
    "decide-reviewer-return-refused": "judge",
    "decide-reviewer-return-unread": "judge",
    "decide-phase-return-unread": "judge",
    "decide-no-phase-review-return": "judge", "decide-runtime-boot": "judge",
    "decide-high-risk": "ask", "decide-review-answer": "ask",
    "decide-review-high": "judge",
    "decide-stalled": "ask", "decide-round-cap": "ask",
    "decide-invariant-breach": "ask", "decide-not-fast-forward": "ask",
    "decide-gate-coverage": "ask", "decide-phase-tree": "ask",
    "decide-triage": "review",
    "follow-browser": "wait", "stop-index-lock": "wait", "wait-ci": "wait",
    "done": "done", "done-chain-next": "done", "done-task": "done",
    "ado-echo": "done",
    "stop-blocked": "stop", "stop-lock": "stop", "stopped": "stop",
}

# The code each outcome of `next` has: every verb above, and a usage refusal.
# `done`, `stop` and `usage` are the codes the script's other verbs exit with
# (`drive-phase.py`'s `E_OK`, `E_STOPPED`, `E_USAGE`); every other verb is an
# instruction to act and takes a code no other outcome shares. `next` exits with
# it only under `--outcome-exit`; its default exit is `process_exit`.
EXIT_CODES = {"done": 0, "stop": 1, "usage": 2, "dispatch": 3, "wait": 4,
              "ask": 5, "judge": 6, "review": 7}

# --- what a step owes its caller -----------------------------------------------
# Every step the drive prints, but a `done` and a `stop`, owes its caller one
# thing, and the signal says which as data (`owed_kind`): an answer to the
# decision record it carries, the `run:` lines it carries, the prompts a model
# sends, or - for the few steps that carry none of those - the one thing named
# here. A loop outside the plugin reads the kind and never the words.
OWED_ANSWER, OWED_RUN, OWED_PROMPT = "answer", "run", "prompt"
# The steps that owe neither an answer, a `run:` line nor a prompt: each with
# the kind it owes instead and what that is.
OWED_WITHOUT_RUN = {
    "wait-ci": ("poll", "the CI run at the phase head: `next` again later, "
                "which reads it"),
    "stop-index-lock": ("poll", "the plan's index lock, held by another "
                        "live run: `next` again once it is free"),
    "follow-browser": ("recipe", "the browser recipe its `next:` names, run "
                       "in the task's tree, then `next`"),
}


def owed_kind(step, has_decision, runs, prompts, member_steps=()):
    """What `step` owes its caller: None for a `done` or a `stop`; for a step
    asking an answer (`ask`, `judge`, `review`) `OWED_ANSWER`, which needs its
    decision record (`has_decision`); for a dispatch or a wait `OWED_PROMPT`
    when it carries prompts - a model sends them, beside any `run:` line -
    `OWED_RUN` when it carries `run:` lines, else its `OWED_WITHOUT_RUN` kind,
    or - a wave, whose `member_steps` are its members' steps - the first such
    kind one of its members owes. A step owing nothing it carries is a
    ValueError: a print no caller can act on is a defect, never a step."""
    verb = verb_of(step)
    if verb in ("done", "stop"):
        return None
    if verb in ("ask", "judge", "review"):
        if not has_decision:
            raise ValueError("step %s asks for an answer and carries no "
                             "decision record" % (step,))
        return OWED_ANSWER
    if prompts:
        return OWED_PROMPT
    if runs:
        return OWED_RUN
    if step in OWED_WITHOUT_RUN:
        return OWED_WITHOUT_RUN[step][0]
    held = [OWED_WITHOUT_RUN[m][0] for m in member_steps
            if m in OWED_WITHOUT_RUN]
    if held:
        return held[0]
    raise ValueError("step %s is a %s with no run: line, no prompt and no "
                     "row in OWED_WITHOUT_RUN, so it owes nothing a caller "
                     "can act on" % (step, verb))


def owed_gaps():
    """Each `OWED_WITHOUT_RUN` row naming no step, or a step whose verb is not
    a dispatch or a wait. Empty is the one answer that holds."""
    return ["%s: %s" % (s, "no such step" if s not in SIGNAL_VERBS else
                        "verb %s owes an answer or nothing" % (SIGNAL_VERBS[s],))
            for s in sorted(OWED_WITHOUT_RUN)
            if SIGNAL_VERBS.get(s) not in ("dispatch", "wait")]


# --- the gate's runs ------------------------------------------------------------
# How many cancelled runs in a row one gate takes before the drive asks instead
# of launching it again - and, counted the same way, how many replaced ones: the
# drive's `UNMEASURED_BOUND`'s count, for its reason - the first cancel is
# relaunched, since a session cut off once or a Bash bound met once says nothing
# about the work, and a second in a row is a cause outside it that another
# launch would only meet again. No attempt is spent below it, since a cancel is
# not the work's fault.
CANCELLED_BOUND = 2

# --- deciding ------------------------------------------------------------------
# How a commit refusal is answered, by the kind the task commit verb names it
# with (its `refusalKind`): `resume` - the writer can change what was refused;
# `reindex` - the plan's reindex verb can; `verdict` - the gate is measured
# again, or the verdict overridden; `changed` - asking again is open, and
# refused while the inputs it re-reads are unchanged since the refusal;
# `block` - no answer of the drive changes it. A kind with no row here is
# offered `block` alone. `close-evidence` routes by its cause: a missing
# tests.add file is the writer's, a records-only diff is no work to commit.
COMMIT_REFUSAL_ROUTES = {
    "hook": "resume", "close-evidence": "resume",
    "unheld-index-rows": "reindex",
    "verdict": "verdict",
    "foreign-staged": "changed", "ignored-declared": "changed",
    "unreadable-status": "changed", "lock": "changed", "timeout": "changed",
    "stage": "changed", "head-moved": "changed", "git-refused": "changed",
    "journal-row": "changed",
    "not-running": "block", "done-closed": "block", "attempt": "block",
    "trailer": "block", "return-unread": "block", "committed-refused": "block",
    "git-missing": "block"}
# The answers each route leaves open besides `block`.
ROUTE_ANSWERS = {"resume": ("resume",), "reindex": ("reindex",),
                 "verdict": ("rerun", "override"), "changed": ("rerun",),
                 "block": ()}


def commit_refusal_route(pending):
    """The route of a commit-refused record: the row of its `refusalKind`, the
    route `close-evidence` takes by its `closeEvidence` cause, and `block` for
    a kind with no row or a record naming no kind."""
    kind = (pending or {}).get("refusalKind")
    if kind == "close-evidence" and "tests-add-missing" not in (
            (pending or {}).get("closeEvidence") or ()):
        return "block"
    return COMMIT_REFUSAL_ROUTES.get(kind, "block")


def commit_refusal_why(pending, answer):
    """The words a commit-refused `answer` its route does not open is refused
    with, naming the refusal's kind."""
    kind = (pending or {}).get("refusalKind") or "unnamed"
    route = commit_refusal_route(pending)
    if route == "resume" and answer == "resume":
        return WITHHELD_WHY["resume"]
    if route == "verdict" and answer == "override":
        return WITHHELD_WHY["override"]
    if kind not in COMMIT_REFUSAL_ROUTES:
        return ("the refusal's kind %r has no row in the drive's routes, so "
                "only block answers it" % (kind,))
    return ("the refusal is of kind %r, which %s answers" % (kind, " or ".join(
        ROUTE_ANSWERS[route] + ("block",))))


# Why an answer is withheld, each in the words an answer to it is refused
# with: a `commit-refused`'s `override`, and a `review-high`'s `resume`.
WITHHELD_WHY = {
    "override": "the verb's answer to its refusal names no gate verdict, and "
                "its --override-verdict goes over a refused verdict and over "
                "no other check",
    "resume": "no writer session is recorded for this start with a round "
              "left under the cap every resume counts against",
    "redispatch": "the reviewer session it names stated findings and is "
                  "unresolved, and a fresh session would replace them unread",
    "re-review": "the reviewer session it names stated findings and is "
                 "unresolved, and a fresh session would replace them unread",
    "no-change": "the task is the fix task of a bug, and `done --no-change` "
                 "refuses one: cancel the task, then record the verdict on "
                 "the bug with /audit:bug close",
    "accept": "no clause the writer declined again after a round sent it "
              "back is asked of a human here, so accept waives nothing"}
# The key a `clauses-uncovered-writer` marked for a human names the clauses
# `accept` may waive under (the drive's `WAIVABLE_KEY`); read here, where the
# answers offered are decided.
WAIVABLE_KEY = "waivable"
# The `redispatch` of a `phase-return-unread` over a validation pass is
# withheld for a different cause than a session that stated findings: no fresh
# session replaces a validation pass's.
VALIDATION_REDISPATCH_WHY = ("the return is a validation pass's, and no fresh "
                             "session replaces one: `resume` asks the same "
                             "session again, `block` stops the phase")
# The `resume` of a `reviewer-return-refused` is withheld for a different cause
# than a `review-high`'s, so its words are not `WITHHELD_WHY["resume"]`'s.
REFUSED_RESUME_WHY = ("the reviewer session it names stated no findings, so a "
                      "fresh session replaces nothing: `re-review` is offered "
                      "in its place")


# The `override` of a red at base is withheld for a cause of its own: it binds
# to the run it goes over, and a decision naming no run has none to bind to.
GATE_OVERRIDE_WHY = ("the decision names no recorded gate run, and an "
                     "override goes over the one run it names: rerun "
                     "measures the gate so one is recorded")
# The decisions whose `override` goes on over a gate run the work is not
# charged with: a red at base, or a run nothing measured charges to anybody.
GATE_OVERRIDE_DECISIONS = ("gate-red-base", "gate-red-base-unknown",
                           "gate-unmeasured")


def withheld_why(pending, answer):
    """The words `answer` is refused with for the withheld answer of `pending`:
    `WITHHELD_WHY`'s, except a refused reviewer return's `resume`
    (`REFUSED_RESUME_WHY`) and a red at base's `override`
    (`GATE_OVERRIDE_WHY`)."""
    if (pending or {}).get("decision") == "commit-refused":
        return commit_refusal_why(pending, answer)
    if (pending or {}).get("decision") in GATE_OVERRIDE_DECISIONS \
            and answer == "override":
        return GATE_OVERRIDE_WHY
    if (pending or {}).get("decision") == "reviewer-return-refused" \
            and answer == "resume":
        return REFUSED_RESUME_WHY
    if (pending or {}).get("decision") == "phase-return-unread" \
            and answer == "redispatch" and pending.get("scope") == "validation":
        return VALIDATION_REDISPATCH_WHY
    return WITHHELD_WHY[answer]


def withheld(pending):
    """The answers `pending`'s own record says cannot be honoured, as a tuple,
    in `WITHHELD_WHY`'s order: of a `commit-refused`, every one of `rerun`,
    `override`, `resume` and `reindex` its route (`commit_refusal_route`) does
    not open, `override` too when the refusal did not carry the gate verdict
    (`verdict` false or absent), and `resume` too when the record does not say
    a writer session has a round left (`resumable`), and never `rerun` while
    the record names a commit that landed (`landed`); of a
    `review-high`, `resume` when the record does not say a writer session is
    there with a round left (`resumable` false or absent); of a
    `reviewer-return-refused`, `re-review` when the session stated findings
    (`statedFindings`) and `resume` when it did not; of a
    `phase-return-unread`, `redispatch` unless the record says its `scope` is
    the phase `review` and `statedFindings` is false; of a red at base
    (`GATE_OVERRIDE_DECISIONS`), `override` when the record's `verdict` names
    no run; of a `no-change`,
    `no-change` when the record names the bugs the task fixes (`bugs`); of a
    `clauses-uncovered-writer`, `accept` unless the record names the clauses
    it may waive (`WAIVABLE_KEY`). A record that does
    not say is read as the answer not open, so it fails closed; any other
    decision withholds nothing. Pure: the one reading both the printed offer
    and the refusal of an answer ask."""
    decision = (pending or {}).get("decision")
    if decision == "commit-refused":
        route = commit_refusal_route(pending)
        open_now = set(ROUTE_ANSWERS[route])
        if route == "verdict" and not pending.get("verdict"):
            open_now.discard("override")
        if route == "resume" and not pending.get("resumable"):
            open_now.discard("resume")
        # A refusal over a commit that was made closes on that commit by
        # `rerun`, whatever its kind.
        if pending.get("landed"):
            open_now.add("rerun")
        return tuple(a for a in ("rerun", "override", "resume", "reindex")
                     if a not in open_now)
    if decision == "review-high":
        return () if pending.get("resumable") else ("resume",)
    if decision in GATE_OVERRIDE_DECISIONS:
        verdict = pending.get("verdict")
        return () if isinstance(verdict, dict) and verdict.get("runId") \
            else ("override",)
    # A reviewer session that stated findings is never replaced by a fresh one
    # while its return is unresolved: the fresh session is handed nothing of
    # it, so the findings would be lost with no decision naming them.
    if decision == "reviewer-return-unread":
        return ("redispatch",) if pending.get("statedFindings") else ()
    if decision == "reviewer-return-refused":
        return ("re-review",) if pending.get("statedFindings") else ("resume",)
    # The phase's own: a fresh session is offered only over a phase review that
    # says it stated none, so a record that names neither fails closed.
    if decision == "phase-return-unread":
        open_over = (pending.get("scope") == "review"
                     and pending.get("statedFindings") is False)
        return () if open_over else ("redispatch",)
    # A fix task's no-change close would store its bug fixed with no fix commit.
    if decision == "no-change":
        return ("no-change",) if pending.get("bugs") else ()
    # A waiver is a human's word on a clause the writer declined twice; with
    # no such clause named there is nothing for it to waive.
    if decision == "clauses-uncovered-writer":
        return () if pending.get(WAIVABLE_KEY) else ("accept",)
    return ()


def verb_of(step):
    """The verb `step` is printed as; a step no verb names is a stop."""
    return SIGNAL_VERBS.get(step, "stop")


def _exit_turn(facts):
    """The outcome one `next` ends on and its exit code: a usage refusal is
    `usage` whatever step it printed, else the printed step's verb."""
    outcome = "usage" if facts["usage"] else verb_of(facts["step"])
    return {"arm": outcome, "exit": EXIT_CODES[outcome]}


def process_exit(outcome):
    """The exit `next` leaves by default for `outcome`: 1 a stop, 2 a usage
    refusal, and 0 for every outcome the drive goes on from - an instruction
    the model is meant to act on is not a failed call. An outcome the table
    does not know raises `ValueError` rather than exiting 0."""
    if outcome not in EXIT_CODES:
        raise ValueError("no exit for outcome %r (the outcomes are %s)"
                         % (outcome, ", ".join(sorted(EXIT_CODES))))
    if outcome in ("stop", "usage"):
        return EXIT_CODES[outcome]
    return 0


def _status_turn(facts):
    """What the drive of one task does with its status: a terminal one is
    finished, a blocked one stops, one in progress is advanced, any other the
    plan's vocabulary (`known`) holds is started - and one it does not hold
    stops the drive, since starting a task whose state nobody can read is a
    write made on a guess."""
    status = facts["status"]
    if status not in facts["known"]:
        return {"arm": "stop-unknown"}
    if status in facts["terminal"]:
        return {"arm": "finish"}
    if status == "blocked":
        return {"arm": "stop-blocked"}
    if status == "in_progress":
        return {"arm": "advance"}
    return {"arm": "start"}


def _gate_turn(facts):
    """A gate run's exit: 0 is green, 1 is red, and any other is the runner's
    refusal, relayed as a stop - never a red, which would send the work back
    over a run that judged nothing."""
    code = facts["code"]
    if code == 0:
        return {"arm": "green"}
    if code == 1:
        return {"arm": "red"}
    return {"arm": "refused"}


def _no_verdict_turn(facts):
    """A gate run that reached no verdict - cancelled, or replaced before it
    was read back - counted in a row with this one (`cancelled`, `replaced`),
    or recorded with no verdict, counted over the start (`unmeasured`): run
    again below `CANCELLED_BOUND` of each, else ask, since the same
    no-verdict again is no longer chance and a human reads whose it is. A
    red-first proof child that ended with no outcome is counted as
    `cancelled` here too."""
    if all(facts[k] < CANCELLED_BOUND
           for k in ("cancelled", "replaced", "unmeasured")):
        return {"arm": "rerun"}
    return {"arm": "ask"}


def _clause_gap_turn(facts):
    """A writer's last message that leaves acceptance clauses uncovered, read
    before the task gate is launched and again at the filing (`writer_answer`):
    `auto-resume` sends it back to the session that wrote it with no model turn,
    `ask-writer` asks `clauses-uncovered-writer`, `ask-human` asks it marked
    for a human, `ask` asks the plain `clauses-uncovered`.

    WHY ONE CAUSE IS ANSWERED HERE AND THE OTHER IS ASKED. A message holding no
    readable JSON answer (`noJson`) has graded nothing - the writer answered no
    clause at all, most often by ending on prose - and the only answer a model
    could give that decision is the recommended `resume`. A readable answer
    that leaves a clause uncovered is a claim the writer made, and whether to
    send it back is a judgement, so it is still asked. The automatic resume is
    taken once per start (`autoSpent` once one was dispatched) and inside the
    writer's resume budget (`session` recorded, `roundsLeft`): a second message
    with no JSON says the session is not going to produce one, and asking is
    the way on.

    A CLAUSE THE WRITER DECLINED GETS ONE ROUND BACK, THEN A HUMAN. `declined`
    says a gap is a `delivered: false` answer; the first decline of a clause
    is asked of the writer like any other (and under `executor.autonomy` the
    drive answers it `resume`), while a clause declined again after a round
    that sent that same clause back (`declinedSpent`, counted per clause by
    the caller) is `ask-human`: the writer has said twice it will not deliver
    the clause, and a third round would only hear the same reason."""
    if not (facts["session"] and facts["roundsLeft"]):
        return {"arm": "ask"}
    if facts["noJson"] and not facts["autoSpent"]:
        return {"arm": "auto-resume"}
    if facts["declined"] and facts["declinedSpent"]:
        return {"arm": "ask-human"}
    return {"arm": "ask-writer"}


def _reviewer_return_turn(facts):
    """A reviewer session's return the drive could not file - per task, at
    phase scope or a validation pass: `cause` `no-json` when the parser found
    no return in its last message, `shape` when the role's shape refused the
    one it found. `auto-resume` sends the same session one JSON-only prompt
    (the shape refusal attached for `shape`), `ask` asks a decision.

    WHY THE SAME SESSION. A fresh reviewer is handed nothing of the first, so
    what the first stated is lost; the session that wrote the message is the
    one that can put it in the shape. The resume is taken once per start
    (`autoSpent`), and only over a session that ended normally
    (`endedNormally`) for `no-json` - resuming one stopped at its cap reloads
    its context and spends budget nobody asked for. A `shape` refusal is
    resumed only for a session that stated findings (`statedFindings`); one
    that stated none is asked about as it was, `re-review` still open."""
    if facts["autoSpent"]:
        return {"arm": "ask"}
    if facts["cause"] == "shape":
        return {"arm": "auto-resume" if facts["statedFindings"] else "ask"}
    return {"arm": "auto-resume" if facts["endedNormally"] else "ask"}


# --- an answer and the decision it was given to -----------------------------------
# A DECISION IS NEVER KEPT AS TRUTH. Every `next` computes the decision from the
# plan, git and the records as they are; what is recorded of an earlier one - the
# phase's `drive.stop` - is history, and the one use of it is as the decision an
# answer was given to. That answer is applied only when the decision computed
# now is that one: the same decision, about the same subject, at the same start.
# The words a decision is put in are not part of it, since they are recomputed
# with it; a decision whose identity differs is another question, and the
# answer is not applied to it.
IDENTITY = ("decision", "task", "start")
# Where the drive writes its record on a phase, and the field of its `stop`
# that holds the identity an answer is given to. An answer drops that field
# (`unpark` in `drive-phase.py`) and keeps the stop as history.
DRIVE_KEY = "drive"
PARKED_FIELD = "parked"


def open_stop(phase):
    """The stop phase `phase` holds open - one still holding the identity an
    answer is given to - else None. History, read for the answer and for
    what `--explain` shows; never a decision to print. The one reading of
    "open", for the drive and for `audit-status.py`, which may not import it."""
    record = phase.get(DRIVE_KEY) if isinstance(phase, dict) else None
    stop = record.get("stop") if isinstance(record, dict) else None
    if not (isinstance(stop, dict) and isinstance(stop.get(PARKED_FIELD), dict)
            and stop[PARKED_FIELD].get("decision")):
        return None
    return stop


def same_decision(one, other):
    """Whether two decisions are one: the same decision, about the same task,
    asked at the same start (`IDENTITY`)."""
    return all(isinstance(d, dict) for d in (one, other)) and all(
        one.get(k) == other.get(k) for k in IDENTITY)


def _answer_turn(facts):
    """The decision the drive just computed (`computed`) against the one a
    recorded answer was given to (`answered`, None when no answer was given):
    `ask` it, `apply` the answer to it, or say the answer is `not-applied`.
    The decision handed back is always the computed one; one that is not a
    decision raises, since no decision computed is nothing to ask or answer."""
    computed = facts["computed"]
    if not (isinstance(computed, dict) and computed.get("decision")):
        raise ValueError("the answer point needs the decision computed now, "
                         "not %r" % (computed,))
    answered = facts["answered"]
    if answered is None:
        return {"arm": "ask", "decision": computed}
    arm = "apply" if same_decision(computed, answered) else "not-applied"
    return {"arm": arm, "decision": computed}


POINTS = {"exit": _exit_turn, "status": _status_turn, "gate": _gate_turn,
          "no-verdict": _no_verdict_turn, "clause-gap": _clause_gap_turn,
          "reviewer-return": _reviewer_return_turn,
          "answer": _answer_turn}


def decide(facts):
    """The decision at `facts["point"]`, made on `facts` alone: a dict holding
    `arm` (and, at `exit`, the exit code). Opens no file, starts no process."""
    point = facts.get("point")
    turn = POINTS.get(point)
    if turn is None:
        raise ValueError("decide has no point %r (it knows %s)"
                         % (point, ", ".join(sorted(POINTS))))
    return dict(turn(facts), point=point)
