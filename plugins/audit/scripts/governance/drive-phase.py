#!/usr/bin/env python3
"""The step driver: a phase's run, with the main loop left only the judgement.

WHY IT EXISTS. A task used to take eight or more main-loop requests, and most of
them were a script's job done by the model: run a verb, read its output, type the
next command. The main loop is the dearest place in the pipeline to spend a round
trip, because every request re-reads everything the session has said. So one
entry point now does every step that is due and needs no judgement, and prints
exactly one instruction for the model. Under `--signal` it is one line of at
most `SIGNAL_BYTES`, `audit <phase> <verb> <subject> [did] | <basis> | next:
<command>`, its verb one of `VERBS`, and `next <phase> --explain <subject>`
prints the block the line stands for: the dispatch with its brief and prompt,
a decision with its options (answered with `--answer <option>`), a stop's own
words. An agent is dispatched with `DISPATCH_PROMPT` and its id, and the
command it names, `brief --manifest <manifest> --project-dir <project> --role
<role> <id>`, prints the brief written for it from wherever the agent stands.

The command body is the loop: run `next`, do what it prints, run `next` again.
A task then costs four requests - dispatch the executor, `next` (the recorded
gate, the stamp grade, the reviewer's brief), dispatch the reviewer, `next` (the
findings, the commit, the close, and the next task's start and brief).

SIGN-OFF IS THE SAME LOOP, AND ITS LAST STEP IS ONE STEP. Once every task is
closed, `next` prints the phase reviewer's dispatch with the brief
`audit-lookup.py brief --role phase` wrote - when a review skill resolves or a
task is owed its answers there - and the reviewer files through `submit
--head`. The `next` after it records the review's findings in one `finding`
call and prints one `decide triage`: each open finding with its options, and
what a fix task is predicted to cost, with the basis of that figure. Answered
`fix`, each named finding becomes a task through `audit-task.py add --fixes`,
which the drive then runs like any other, and the triage is printed again.
The triage also puts to a human what the review answered that only a human
settles - a task that diverges, a red-first not proved - and refuses
`sign-off` until `accept` gives their reason. Every decision a human can say
no to - those answers, the runtime boot, the gate's banners, an invariant
breach - takes `decline`, which keeps their words and hands back to the work;
an accept or a boot holds only at the HEAD it was given at. The triage lists
a fix task closed after the review's head with `re-review` beside it, and
dispatches the review again when a task added since is owed its answers.
Answered `sign-off` with the summary, one `next` runs the phase gate, the
invariants check, the sign-off verb, the commit, the landing and the lock
release, and prints `done`. A red phase gate stops that step before the
sign-off verb: the verdict is never recorded over it.

THE SIGN-OFF CAN BE SENT BEFORE THE TRIAGE IS PRINTED. The phase reviewer's
dispatch also prints the call to send after the review files, `next <phase>
--answer sign-off --reason <the summary>`. That call is taken only once every
task is terminal (`advance_admissible`); it is applied only where the triage
it answers would offer nothing else - a `clean` review, no finding open, no
answer waiting on a human, no fix task closed after the review's head
(`advance_applies`). Anywhere else that triage is printed as before and the
did-line says the answer was not applied, so a finding or a human's answer
still stops at the triage, and the main loop can still hold the landing by
not sending the call.

EVERY STEP IS AN EXISTING VERB, CALLED AS A SUBPROCESS. An entry point may not
import another entry point, so each verb is resolved by basename through
`_loader.script_path` and run: `audit-lock.py`, `audit-task.py` (start, block,
finding, done), `audit-lookup.py brief`, `run-test-gate.py --record`,
`stamp-verification.py compare` and `commit-task-work.py`; at sign-off
`derive-phase-gate.py`, `verify-invariants.py`, `audit-task.py signoff` and
`add --fixes`, `commit-task-work.py --state` and
`close-phase.py`. Nothing here
re-decides what a verb decides; the driver reads exit codes and the one line a
verb prints, and a verb that refuses stops the drive with its own words printed
whole - the refusal and the remedy it names - and exit 1.

THE RECORDED GATE STAYS BEFORE THE REVIEWER. The reviewer reads the run the
driver recorded rather than making its own, which is why a task takes four
requests and not three: the gate cannot be folded into the reviewer's dispatch
without the reviewer being briefed before the measurement it is handed exists.

ONE TASK AT A TIME IN THE PHASE TREE, IN ID ORDER. A recorded gate run while
sibling executors edit the same tree measures their half-finished work, so two
tasks never share it; `next_task` is the one place the serial choice is made.

SEVERAL AT ONCE ONLY IN TREES OF THEIR OWN - A WAVE. `executor.waveWidth` above 1
(an int, or `auto`: the core count less two) lets `next` open a wave when no task
is in progress and `_wave.select` picks two or more ready tasks whose declared
paths - their `files` and their honoured `outputs` patterns - are disjoint, so
two tasks whose outputs overlap are kept apart as two whose files do. Each
member is started and given a detached worktree at the phase HEAD (`manage-worktrees.py task-add`), and one print dispatches every
member's writer session together. Each `next` walks the members in id order through
the same `advance`, with the gate measured in the member's tree (`run-test-gate.py
--tree`) and its stamp graded there; before the close, `integrate-task.py`
carries the tree's bytes into the phase tree, a re-gate runs on the phase tree
when the integration overlapped a sibling or cannot say, and the close is the
serial one. A member's decision is parked while a sibling still has a step due,
so a red sibling holds back no green one. A closed member's tree is taken down
when it holds nothing the phase tree lacks; when every member is terminal or
blocked the wave ends and the next is selected. An absent width, or 1, never
reaches any of this: the drive is the serial one, row for row.

WHERE A FILED MEMBER'S WORK LIVES BETWEEN FILING AND CLOSE: in its tree, and also
in `refs/audit/carry/<taskId>`, a commit on the tree's HEAD that `submit` writes
(in a scratch index, so the tree is untouched). The ref stays in this
repository: the driver pushes it to `origin` only where the config sets
`ci.pushCarry` to true, because a push publishes unfinished work to a remote the
operator never named, and a driver that pushes of its own accord is not one to
leave running. A hand-off that moves machines carries the records and not
the trees, so with the key set the next `next` with no wave recorded reopens one
over the in-progress tasks whose return is filed and whose carry exists here or
on `origin`, and a tree cut for a filed member starts from its carry; without it
the same reopening finds the carries of this clone only, and a carry made on
another machine is not there to find. A `submit` that did not push says so on its
did-line, and why: the work is then in this repository's ref alone. A task's
carry is taken down when it is terminal, on `origin` too only under the key.

WHAT THE DRIVER KEEPS is on the plan, never in a file of its own: a task's marks
are notes on the task, the stop and its answer, the wave in flight and what
sign-off holds between two calls - the reviewer answers a human accepted
included (`_fr.SETTLED_FIELD`), which the sign-off verb and close-phase read
there too - are the phase's `drive` record (`what the drive records on the
phase`), and the rest is derived from the plan and git where it is read. A
decision printed once is printed again until it is answered, so a `next` with
no answer never walks past it. `done` releases the lock only when this driver
took it, removes the drive's file under `stateDir/drive/`, and spends the
phase's sign-off record.

WHERE THE TEXT COMES FROM. Every line the model is shown is rendered from
`STEPS`, one entry per step, so the rule a step applies can be printed at that
step rather than read from a reference document beforehand.

WHERE THE PER-TASK REVIEWER IS DECIDED: `reviewer_due`, alone. A task whose
own red-first did not come back `proved` - could-not-prove, not-attempted,
failed or absent - gets its reviewer before it closes under every
`review.perTask` key, because nothing else read its diff against its text.
Past that, `always` dispatches it, `signals` only where `signals_fired` names a
signal, and `phase` does not: there the close records `deferred` and the phase
review answers the task at sign-off, which refuses until it has - with a
per-task review or without one. Under every key the recorded gate runs before
the reviewer or the close.

A SESSION'S RETURN IS FILED BY THE DRIVE, NOT BY AN AGENT. No agent runs a
filing command: the drive reads a session's last message itself and files it
through `submit`, which runs the three verbs filing takes in order - the stamp,
the red-first proof in a throwaway tree, the filing verb:

  * the return is the session's last message, and its shape is checked first, with the fields
    `submit` fills set aside, so a malformed one costs no red run and writes
    nothing;
  * an executor's red-first block is `stamp-verification.py red`'s, run with
    the test command given after `--` - owed on a task that owes a red-first
    proof (`_filed_returns.owes_red_first`: `tdd`, its stored `expectRedFirst`
    not false), and refused there without one; a `tdd` task whose
    `expectRedFirst` is false needs none and is filed `not-attempted` with
    that as the basis;
  * an executor's `stamp` is `stamp-verification.py take`'s, taken after the
    red run, the last claim; a take that names no tree (no `audit-stamp:`
    line, or a stamp git could put no HEAD in) is refused as a missing stamp;
  * the filing is `audit-task.py file-return`'s. An executor's return is the
    writer's claim record on the task, and a second filing in one start
    REPLACES it as the next round - the record a close binds is the newest
    round's. A reviewer's return is a file written once - a second filing for
    one start, or for one head of a phase review, is refused there and the
    first stays as filed. Both go to the same verb unchanged.

A TASK ID IN THE PHASE'S PLACE DRIVES THAT ONE TASK. `next <taskId>` starts
it, runs the same steps and prints `done <taskId>` once it is closed, leaving
its siblings and the phase's sign-off alone - the run `/audit:run` and
`/audit:next` make, which execute exactly one task.

THE WRITER IS A HEADLESS SESSION, NEVER AN AGENT. With
`executor.writerBudgetUsd` set - and `executor.writerModel`, or else each
task's own model through the shipped model table - the executor's
dispatch is `dispatch-writer`: `brief --role writer` writes the plain prompt, the
print names `run-agent-session.py --role writer`, the task and the model, and
`--explain` prints the whole command as its `run:` line. Each dispatch names a
record file of its own (`session_record`) the runner appends its one line to on
every run, and each step notes every outcome it has not seen once on the task
through `audit-task.py note` - the session id and the cost the session's own
result printed, every path spelled as a committed row may say it
(`note_sessions`); a note the verb refuses is said on the step and not asked
again, since no step waits on a note. While the latest dispatch's record holds
nothing the step is `wait-writer`: the session is running or was never
started, and only the main loop knows which - `auto`, when it is the main loop,
knows only of the children it started itself (`auto_answer`). Every gate the drive runs - the
task gate on this path or the Agent one, a re-gate, sign-off's phase gate - is
chosen one way (`gate_in_background`): one whose recorded mean is past the
Bash tool's foreground bound, or that no run has measured, is no call inside
`next` but a step of its own: `dispatch-gate` prints the recorded gate run as
a `run:` line for the background, `wait-gate` holds until a row of it exists,
and that row is read back (`read_back`): a red is acted on as the row records
it, asked nothing again, and a green is asked again through the same recorded
gate, which repeats each step that grades the tree while nothing it graded has
moved and measures an entry naming a path its identity leaves out; one
measured under the bound runs inline. A red's base measurement is chosen the
same way, as `dispatch-base` and `wait-base`, read back off the start's mark
(`base_reading_for`): a red waits for its base, so no decision about it exists
while its base run measures. A red task gate on a task with a
recorded session asks `gate-red-writer`, whose recommended `resume` sends the
gate's failing lines to the latest session, a round spent and no attempt; once
`MAX_RESUME_ROUNDS` are spent the plain `gate-red` is asked, after a note naming
each resumed run, and its `retry` starts a fresh session.

THE PER-TASK REVIEWER IS A SESSION UNDER THE SAME KEYS, AND ITS STREAM IS READ.
Its dispatch names `run-agent-session.py --role reviewer`, on the model
`review.model` names through the shipped model table when it is set and the
writer's otherwise, and its prompt
says the session files nothing: the drive files its last message through
`submit` (`reviewer_session_step`). It counts the `tool_use` blocks in the
saved stream first (`stream_tool_calls`), because a review of code no tool
opened is a guess. None is recorded on the task as cannot-tell and the reviewer
is dispatched once more (`MAX_REVIEWER_REDISPATCH`) - by `advance`, after the
stored gate run is asked whether it still answers the gate, as before a first
dispatch; a second such stream stops
with a note naming both sessions and dispatches no third; a stream nobody can
count in is a stop of its own, never read as a count of none. Nothing enforces
that a session opened the RIGHT files, only that it opened some.

A TASK REVIEW THE WRITER CAN ACT ON GOES BACK BEFORE THE COMMIT, ONCE PER START.
A filed review holding a finding above `CARRY_SEVERITY`, intent `diverges` or
`cannot-tell`, or red-first `not-proved` is not closed on: `advance` sends it to
the task's writer session (`sendback_dispatch`) through the route the phase
review's hand-back takes (`findings_dispatch`), its low findings filed to the
phase first, and notes the start (`REVIEW_SENT_BACK`). The fix round is filed,
gated and proved as any writer round, the reviewer is due again for it, and that
review closes the task whatever it holds: its findings are filed for sign-off's
triage, and only an intent a human settles is asked after the close
(`review-answer`). A `cannot-tell` naming the task's description is never sent
back - no writer round supplies it - and is asked after the close.

THE WRITER RUNS NO `submit`, SO THE DRIVE RUNS ITS VERBS (`writer_settle`), once
per dispatch whose record holds a session's result; a round that produced none
proves nothing and files nothing, and meets `no-writer-result`, naming the record
and the stream it read. Each dispatch
keeps the commit HEAD named when it was printed. Commits descending from it that
touch the task's files are `writer-committed`, naming the commit: `recheck` once
a human has taken it out, or `block`. Any other move is `head-moved`, and a HEAD
git cannot name on either side is `head-unknown`; both take `file`, which reads
HEAD again. Nothing is filed before any of them is answered.
Otherwise the work is proved - `stamp-verification.py red` with `red_args`, the
arguments `submit` builds, over the red half of `_suite_command.suite_plan`
(`writer_test_text`), the command that runs the task's `tests.add` suites, in a throwaway at HEAD with the
task's test files copied over it - and the proof is HELD until the recorded
gate is green: a resume round may change the work, and the filing - the task's writer's claim record,
which each filing replaces - carries the proof made over the bytes it is filed
with. Only a task that
`_filed_returns.owes_red_first` names owes the red; any other is `not-attempted`
with its mode, or for a `tdd` task its false `expectRedFirst`, as the basis, and a tdd
task for whose `tests.add` suites no command can be named or derived is
`could-not-prove` with that basis.
THE INVARIANT: the held proof records what it was made over - the HEAD its
throwaway ran at, the `testDigest` of the task's declared test files (locked) and
the `implementationDigest` of its declared implementation files, the ones the fix
run read - and `tree_since_proof` is the one reading of whether those three still
match. A proof that left its fix leg to the task gate (`red --fix-by-gate`) made
no fix run, so it read no implementation: a change there is not its drift, its
block carries no implementation digest, and the filing binds it to the green
gate run that ran the proof's own command - itself, joined with the affected
suites, or under the plan's bare recorded spelling (`gate_binding`) - or has the helper
make the leg first (`fix_leg_proof`). That run is asked at the filing whether
it still holds for the tree being filed - the gate resolving as it did, the
declared files matching the digest it recorded of them (`held_green_moved`) -
and one that does not is measured again first (`regate_moved_green`). Every
settle and `file_writer_return` itself ask it: a HEAD or a declared file the
proof read that moved is proved again before anything is filed, the changed test files
noted on the task - those whose code digest (`testCodeDigest`, held beside the
proof) did not move noted as changed outside their code (comments only), since
the helper replays the task leg for them; the lock itself stays on bytes. A file
the task does not declare is not in that reading: one
the diff touches is caught at the close, where `commit-task-work.py`'s
`attempt_refusal` refuses by name a path changed during the attempt that no
in_progress task declares. On the writer path that refusal, when it is the
whole of what the commit refused, SETS THE PATHS ASIDE (`writer_commit`): the
writer's prompt is plain's and names no scope, so its edit outside the task is
kept as a patch under the drive's state directory, put back to HEAD and noted on
the task;
the proof is asked again (`prove_and_hold`), the gate is measured again - the
ledger records no list of what a run read - and the commit is asked once more.
Only a path the commit's own attribution shows clean at the start
(`attempt.cleanAtStart`: absent from the start snapshot, so HEAD's bytes are the
ones the attempt began from) is put back; one dirty before the attempt, or with
no snapshot to tell, keeps the refusal, named with that reason. A plugin-owned
path (`_manifest_io.PLUGIN_OWNED_IN_CLAUDE`), or one the writer's answer cites
for a clause, is never set aside either: the refusal stops at the decision
`commit-refused` with why. The executor path keeps the refusal, at the same
decision. A red the
helper will not grade (a test that passes without the fix, a test file gone),
or a re-proof that no longer proves what the held proof did, is
`red-refused-writer`, whose `resume` sends the helper's words to the session;
nothing is filed and the lock stays. At the green gate the stamp is taken and
`audit-task.py file-return` files a return built here: the diff's paths, the
proof's block with its HEAD and digest, every re-proof, the stamp, why no
`casesAdded` is bound (`casesAddedBasis`), and the last session's final message
in `writerClaim` - kept as the session wrote it except that `file-return` scrubs
machine paths from every committed return - a claim the gate and the reviewer
grade. A `claims:` paragraph of that message is filed as `claims` too
(`_filed_returns.claims_block`), which the task commit puts in its message. `close_task` refuses the commit with `tests-moved`, naming the files,
while a test file differs from the locked digest: the filing and its review were
of other bytes, so `retry` (a new start) is the way on. A file added under a
declared test directory after the lock is not among the locked paths and is not
compared. THE LAST MESSAGE IS ALSO READ FOR CLAUSE COVERAGE, at the green gate and
before the stamp (`_clause_coverage.check`): its closing JSON object must answer every
clause `task_clauses` numbers, and a `delivered` answer must cite a path the diff
touches. A gap - an unanswered or malformed clause, a path outside the diff, or no
JSON object at all - files nothing and asks `clauses-uncovered-writer`, whose `resume`
sends the uncovered clauses to the session as a round of `MAX_RESUME_ROUNDS`; past
them, or with the writer setting no longer reading (`executor.writerBudgetUsd`
gone), it is the plain
`clauses-uncovered` (and `red-refused` for the red), whose `retry` is the way on.
What the writer wrote stays a claim: only whether each clause was answered and
whether the cited file changed is checked.
Without `executor.writerBudgetUsd` nothing is dispatched: the preflight
stops the run before a task starts.

UNDER A WRITER SESSION A PHASE-REVIEW FINDING BLOCKS ONLY ONCE A SECOND PASS
CONFIRMS IT (`review_findings_step`, run before the triage), and a finding is a
note only on positive evidence: it is low, or that pass withdrew it or confirmed
it as a kind other than correctness or requirement (`sort_findings`). Every
other open finding no pass has judged at HEAD goes to a validation session
(`dispatch-validation`, the reviewer's runner role) whose stream must show a
tool call and whose last message must answer each finding once, `confirmed` or
`withdrawn` with a kind - anything less validates nothing and stops. Its prompt
names the phase's base and each task's commit, and a withdrawal - or `other` -
of a med-or-worse finding is taken only when the stream read a file that
finding cites (`unread_demotions`); otherwise the drive stops. A verdict is
read only while HEAD is the commit it was given at. The triage leaves a note
out, and sign-off records it `--accept-open` with the note as its reason. A
confirmed blocking finding re-opens every task whose own diff - in the
coordinates the phase brief showed it, a deleted line or file included
(`finding_owners`) - holds a cited line; that task's next writer dispatch
resumes its last session when the session's saved stream was last written under
`CACHE_LIFE_SECONDS` ago in the same tree, else starts a fresh session on the
task's brief and the findings. The finding is fixed (`resolve-finding`) only
when the pass re-reads it at the fix's commit and withdraws it. One confirmed in
lines no task's diff holds stops for a human. No fix task is added. A finding
spends a round per filed review or per hand-back, and one still confirmed at
`review.maxRounds` stops the phase and is noted on its task. The commit a re-open
cleared and the findings it was for are read off the journal's re-open row
(`reopen_record`), so deleting the state directory loses neither.

Usage:
  drive-phase.py next <phaseId|taskId> [manifest] [--project-dir DIR]
                 [--answer OPTION] [--reason TEXT] [--fix FINDING[,FINDING]]
                 [--verbose] [--signal | --explain ID] [--outcome-exit]
  drive-phase.py brief <id> --role executor|reviewer|phase [manifest]
                 [--project-dir DIR]
  drive-phase.py restore <taskId> [manifest] [--project-dir DIR]

Exit codes:
  `next` exits 0 for every outcome the drive goes on from - the verb of the
  step it printed (`dispatch`, `wait`, `ask`, `judge`, `review`, `done`) - and
  1 for a stop, 2 for a usage refusal (`_decide.process_exit`): Claude Code
  reads a non-zero Bash exit as a failed tool call and runs no PostToolUse
  hook after it, and the model runs `next` after nearly every step. The verb
  is in the printed line. With `--outcome-exit` it exits with the code
  `_decide.EXIT_CODES` gives that outcome instead, no two outcomes sharing one,
  for a script that branches on the code alone; `done`, `stop` and `usage` keep
  the 0, 1 and 2 below either way. The plan's index lock held by a live run is
  a wait, not a stop. `auto` exits with its own codes.
  0  for `brief` and `--explain`, the text was printed; for `restore`, the task tree's work was put back from its
     copy, or a copy holding nothing to put back was dropped and the tree is
     settled
  1  a verb refused, or a filed return will not read: the drive stopped and the
     words that stopped it are printed; for `restore`, the work was not put back and the copy
     stays
  2  usage error - no manifest, no such phase, an answer no pending decision
     offers, or an option that needs --reason given none; for `brief`, no
     brief written for the id's current start; for `--explain`, nothing to
     explain for the id; for `restore`, no wave tree recorded for the task, or
     no copy beside it to restore from

This module carries no `--selftest` of its own; its cases live in
`tests/test_drive_phase.py`.

Stdlib only, Python 3.8 compatible.
"""
import argparse
import datetime
import hashlib
import json
import os
import pathlib
import re
import shlex
import shutil
import signal as _signals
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

import _claude_home  # noqa: E402  (a usage error names this copy and a newer installed one)
import _skill_places  # noqa: E402  (resolve_skill: whether the session runner finds a skill)
import _loader  # noqa: E402  (script_path: every verb resolved by basename, never
#                              loaded - the subprocess boundary is why no edge to
#                              any of them is counted by `_deps`; load_hooks_config
#                              for `stateDir`)
import _manifest_io as _mio  # noqa: E402  (loader, phase resolver, TERMINAL)
import _manifest_phases as _phases  # noqa: E402  (FINDING_FIELDS: what a finding is)
import _manifest_rules as _rules  # noqa: E402  (bound_validator: the plan revalidated with the drive's record in place)
import _evidence_io as _evio  # noqa: E402  (project_config_for, evidence_dir)
import _excerpt  # noqa: E402  (a failing verb's output is quoted both ends, never head-cut)
import _invariants  # noqa: E402  (is_record_path: which changed paths are records)
import _journal_io  # noqa: E402  (read_all: a high-risk answer given before the run; file_hash: the one file digest)
import _commit_trail  # noqa: E402  (task_verdicts: the verdict commits git holds for a task an interrupted run left edits in)
import _suite_command as _suites  # noqa: E402  (which command runs a task's added suites)
import _filed_returns as _fr  # noqa: E402  (where a filed return lives, and its read;
#                                            the per-task review key a task holds;
#                                            the drive's working directory, needs_human)
import _config_rules  # noqa: E402  (review_per_task_mode: the config's reading now)
import _areas  # noqa: E402  (resolve_review_skill: whether the phase review has a skill, and the one a phase-scope reviewer session starts with; resolve_skills: what a session starts with)
import _status_facts  # noqa: E402  (ready_tasks: the one readiness rule)
import _verdict_binding as _vb  # noqa: E402  (phase_binding: whether a held phase
#                                              gate run is still the one sign-off binds)
import _wave  # noqa: E402  (select: which ready tasks may run together)
import _doctor_setup  # noqa: E402  (hooks_task_binding: whether the loaded hooks bind a task tree)
import _runner_collects  # noqa: E402  (collects: whether a runner takes a test path)
import _gate_derive  # noqa: E402  (entry_collector: what collects a gate entry's tests)
import _affected_tests as _affected  # noqa: E402  (already_wide: whether the suites a change can break join a task's gate)
import _tree_stamp  # noqa: E402  (parse_stamp, declared_scope: the scope a filing was made under)
import _clause_coverage as _cc  # noqa: E402  (check: whether the writer answered every clause)
import _scope_companions  # noqa: E402  (derive: the runner config a widen declares)
import _branch  # noqa: E402  (parent_branch: the branch a landed phase's checkout stands on)
import _worktrees  # noqa: E402  (task_trees: which tree each member and each kept key stands in, off git's list and the markers; read_provenance, write_record: a kept tree's marker; advance_task_tree: a member's tree brought to the phase head)
import _scoped_commit  # noqa: E402  (plugin_owned_rels: the one table of what the plugin owns under .claude/)
import _proc_group  # noqa: E402  (shell_invocation, stop_and_drain: the lint probe and the base run as one stoppable tree)
import _locks  # noqa: E402  (pid_alive: whether the run a base tree's mark names still runs; acquire/release: the one claim on a base launch; lock_dir, claim_path, read_lock, held_by_us: whether this drive holds the phase lock)
import _task_outputs  # noqa: E402  (covers: the one rule for whether a declared path covers a changed one)
import _task_timing as _timing  # noqa: E402  (make_stage: the one shape of a timing stage)
import _usage_core  # noqa: E402  (parse_ts: the one reading of an ISO stamp)
import _decide  # noqa: E402  (decide: every decision made on values the drive holds, and next's exit code)
from _decide import (  # noqa: E402  (the decision table, the verbs, the no-verdict bound)
    CANCELLED_BOUND, DECISIONS, PHASE_DECISIONS, SIGNAL_VERBS, VERBS)

E_OK, E_STOPPED, E_USAGE = 0, 1, 2
PREFIX = "[drive-phase]"
# The bound every print that is not a stop stays inside. A stop prints a verb's
# own words whole, so it is the one print that may run longer.
INSTRUCTION_BYTES = 300

# THE STOP NOTE: what the drive writes on a task when it hands the task to an
# executor and stops. It names the role, the kind of hand-out (`agent`: an
# Agent the main loop dispatches; `session`: a headless writer session), the
# start it belongs to (the task's `startedAt`) and a digest of the scope the
# brief went out under, and it is the only record that a hand-out was made: a
# resume reads it off the plan, so a lost state directory neither dispatches a
# second executor beside the first one's edits nor forgets the brief went out
# under an older scope, nor offers to message an agent that was a session.
# `audit-status.py` reads the note by the same shape (`_stop_note_of`, pinned
# by `sn4`) and prints it beside the RESUMABLE line. A second note, written
# once per set of untrusted paths (`untrusted_said`), keeps a live writer's
# waits from naming them again on every poll.
STOP_NOTE_PREFIX = "drive stop: "
STOP_NOTE = (STOP_NOTE_PREFIX
             + "handed out the %s (%s) for the start of %s over scope %s")
_STOP_NOTE_RE = re.compile(r"^drive stop: handed out the (\w+) \((agent|session)\) "
                           r"for the start of (\S+) over scope (\S+)$")
# The reviewer's hand-out names the writer round it was handed
# (`_filed_returns.claim_identity`, as compact JSON), since a filing since then
# is a round that reviewer was never shown (`reviewer_out`).
REVIEW_NOTE = (STOP_NOTE_PREFIX
               + "handed out the reviewer (%s) for the start of %s over round %s")
_REVIEW_NOTE_RE = re.compile(r"^drive stop: handed out the reviewer "
                             r"\((agent|session)\) for the start of (\S+) "
                             r"over round (\S+)$")
UNTRUSTED_NOTE = (STOP_NOTE_PREFIX
                  + "named the untrusted edits for the start of %s (%s)")
_UNTRUSTED_NOTE_RE = re.compile(r"^drive stop: named the untrusted edits for the "
                                r"start of (\S+) \((\w+)\)$")

# THE WRITER AS A HEADLESS SESSION. A task's writer is never an Agent carrying
# the executor body: the main loop runs `run-agent-session.py --role writer` on
# the prompt `brief --role writer` wrote, on `executor.writerModel` or the task's
# own model, and the session's own result prices it. Without
# `executor.writerBudgetUsd` the preflight stops the run; there is no Agent path.
# The effort is one value for every writer, so two writers' costs compare like
# with like; routing it by task is not done here.
WRITER_RUNNER = "run-agent-session.py"
WRITER_EFFORT = "high"
WRITER_BUDGET_KEY = "writerBudgetUsd"
# What a dispatch says with no writer setting: there is no Agent to fall back to.
NO_SESSION_STOP = ("executor.%s is not set, so %%s has no session to run in; "
                   "the drive dispatches no Agent - set it and run next again"
                   % (WRITER_BUDGET_KEY,))
# How often a red task gate goes back to the session that wrote the task before
# the plain gate-red is asked, whose `retry` starts a fresh one.
MAX_RESUME_ROUNDS = 2
# THE PER-TASK REVIEWER AS A SESSION, under the same two keys: the runner is
# given the reviewer's agent body, and the drive files the reviewer's return
# itself from the session's last message - after reading the saved stream. A
# stream with no tool call is a review of nothing opened, and a session that
# could run `submit` itself would have made one call, so the check could not
# tell a read from a filing. Its dispatches are kept beside the writer's under
# a key of their own.
REVIEWER_KEY = "reviewerSession"
# THE SESSIONS A START RAN ARE RECORDED ON THE TASK, in the plan, under this key:
# one entry per outcome a runner recorded - role, session id (null for one that
# left no result), model, dispatch sequence, round, cost, the record and stream
# it was read from, the commit HEAD named at its dispatch, and its start and
# length - replaced whole when a new start records its first. Written through
# the drive record's locked write (`write_drive_record`) and scrubbed as that
# record is, so a path in it is project-relative or the outside-repo token.
# An outcome reaches the task when a step reads it (`note_sessions`); until
# then it is only in the runner's record, beside the hand-out the drive wrote
# when it printed the dispatch (`handout_path`). The drive reads sessions from
# here, never from a state file of its own, and every reading of the dispatches
# is rebuilt from the hand-outs, the records and this key (`writer_state`), so
# none loses a session a record or a hand-out of the current start shows. A path
# read back from here is never opened - the record it names is recomputed
# (`session_record`) and read again.
SESSIONS_KEY = "sessions"
# How many times a reviewer that opened nothing is dispatched once more.
MAX_REVIEWER_REDISPATCH = 1
# A session handed its whole brief could answer from the prompt alone, and a
# review whose stream holds no tool call is read as one of nothing
# (`session_outcome`): so the rule says what is already shown, what one read is
# owed, and what a review with none is recorded as. It is the one place a
# reviewer session is told it files nothing and runs no submit block - the
# phase brief it is handed still ends on one, and the drive files the return.
REVIEWER_SESSION_RULE = (
    "This session files nothing: do not run a submit block the brief ends on. "
    "In a task's brief the diff shows each changed function whole. Before you "
    "judge, open at least one file it does not show: a caller, a dependant or "
    "a contract on the changed path that the task text or the diff names. You "
    "may open any other file you decide you need. A review that opens no file "
    "is recorded cannot-tell and run again. End your last message with the "
    "return object as one JSON object and nothing after it - the drive files "
    "it.")
# The one line the runner prints for a session that produced a result; anything
# else it prints (could-not-run, io-error, a usage refusal) carries no session.
_SESSION_LINE = re.compile(r"^session=(\S+) subtype=(\S+) is_error=(\S+) "
                           r"total_cost_usd=(\S+) exit=(\S+) stream=(.*)$")
# The most failing lines a resume prompt carries, and the width of each.
RESUME_LINES, RESUME_LINE_BYTES = 40, 300

# The words the did-line uses for a task the driver started or closed. They are
# what `did_tasks` reads back, and what `tools/stream-cost.py` reads a driver
# session's task cycle from - the driver's own start and close happen in its
# subprocesses, where the session's stream cannot see them.
STARTED, CLOSED = "started", "closed"
# The did-line words for the steps after the task cycle, read back by
# `did_events` - stream-cost's sign-off, fix-task and close spans. A fix task
# added inside the driver, its landing and its lock release happen in
# subprocesses too, so a session's stream sees no planning verb, no landing and
# no release of its own.
FIX_ADDED = "fix task"            # "fix task <id> added for <finding>"
SIGNED = "signed off"
LANDED = "landed"                 # "landed (<close-phase's line>)"
RELEASED = "lock released"


# --- the text of every step ------------------------------------------------------
# One entry per step: `line` is the instruction the model is shown, `rule` the
# lines of the rule that applies at that step, printed under it. A step whose
# rule is empty prints its line alone.
#
# THIS IS WHERE A FOLLOWED RULE LIVES NOW. No pipeline command makes the main loop
# read reference prose first (`tools/measure-context.py --gate` holds that), so a
# rule the model must follow at a step is stated here, at that step, or in the
# prompt of the agent that acts on it. The README's followed table names each
# rule's step, and `_refs.followed_anchor_drift()` holds that every step it names
# is here with a rule that is not empty. A rule printed on a success step costs
# bytes inside `INSTRUCTION_BYTES` on every task, so each is one short line.
# A wave's dispatches are one print, one line per member: sent together, each
# member works in its own tree, and the next `next` reads every return.
WAVE_RULE = ("dispatch every member together in one message (--explain <id> "
             "prints each); then next")
UNBLOCK_RULE = ("A blocked task moves only on a human's yes, then next again; "
                "each task's remedy is named above.")
# The remedy line under a blocked stop, one entry per blocked task, rendered by
# `blocked_remedy` from the task's attempts.
REMEDY_HEAD = "remedy (audit-task.py): "
# The triage's rule when a reviewer's answer waits on a human; printed only then,
# so a clean review's triage carries no line it does not need.
ANSWERS_RULE = ("Each [accept] line is the human's to settle (AskUserQuestion): "
                "accept on their yes, decline on their no, with their words.")
# What a `decline` hands back when no task is open to run: the remedy is work,
# and work enters the plan as a task.
DECLINE_REMEDY = ("Add the task that answers it: audit-task.py add \"<the fix>\" "
                  "--phase %s --files <files>, then next %s")
# The call the phase reviewer's dispatch prints to send once it files: the
# triage's `sign-off`, answered before the triage is printed. It is applied only
# where that triage would admit no other answer (`advance_applies`); anywhere
# else the triage prints and the did-line says the answer was not applied.
ADVANCE_ANSWER = "sign-off"
ADVANCE_NOT_APPLIED = "sign-off answered in advance, not applied: %s"
WRITER_RULE = "Run --explain's run: line in background Bash; next when done."
# The one statement of whose money a session spends. The run: line is a separate
# process with its own --budget-usd, which an orchestrator capped by its own
# --max-budget-usd compared with what it had left and stopped on. The text is
# printed by --explain above the run: line of every session dispatch, not in
# the dispatch print, which it would carry past `INSTRUCTION_BYTES`; it is
# quoted verbatim in the command docs that describe that dispatch, and `sn4d`
# reads them against this constant.
SESSION_BUDGET_RULE = ("The session is its own process under its own --budget-usd, "
                       "set by executor.writerBudgetUsd; it is not drawn from this "
                       "session's budget, so launch the run: line as printed.")
STEPS = {
    "dispatch-writer": {
        "line": "dispatch run-agent-session.py --role writer --task %(task)s "
                "--model %(model)s (%(why)s) prompt=%(prompt)s",
        "rule": (WRITER_RULE,)},
    "resume-writer": {
        "line": "dispatch run-agent-session.py --role writer --task %(task)s "
                "--model %(model)s (%(why)s) --resume %(session)s "
                "prompt=%(prompt)s",
        "rule": (WRITER_RULE,)},
    "sendback-writer": {
        "line": "dispatch run-agent-session.py --role writer --task %(task)s "
                "--model %(model)s (%(why)s) with the task review's findings "
                "prompt=%(prompt)s",
        "rule": (WRITER_RULE,)},
    "wait-writer": {
        "line": "wait %(task)s: the writer session has written no record at "
                "%(record)s yet",
        "rule": ("Started: wait for it to exit, then next. Not started: run the "
                 "run: line --explain prints, in the background.",)},
    "dispatch-gate": {
        "line": "dispatch run-test-gate.py %(scope)s --record: the %(which)s "
                "gate, measured in the background",
        "rule": (WRITER_RULE,)},
    "wait-gate": {
        "line": "wait %(task)s: the gate was handed out at %(since)s; no "
                "run recorded for it since",
        "rule": ("Started: wait for it to exit, then next. Killed or not "
                 "started: run the run: line --explain prints, in the "
                 "background.",)},
    "dispatch-base": {
        "line": "dispatch drive-phase.py base-run %(task)s: the base of red run "
                "%(run)s, measured in the background",
        "rule": (WRITER_RULE,)},
    "wait-base": {
        "line": "wait %(task)s: the base measurement was handed out "
                "at %(since)s; no reading left since%(waited)s",
        "rule": ("Started: wait for it to exit, then next. Not started: run "
                 "the run: line --explain prints, in the background.",)},
    "dispatch-reviewer-session": {
        "line": "dispatch run-agent-session.py --role reviewer --task %(task)s "
                "--model %(model)s (%(why)s) prompt=%(prompt)s",
        "rule": (WRITER_RULE,)},
    "wait-reviewer-session": {
        "line": "wait %(task)s: the reviewer session has written no record at "
                "%(record)s yet",
        "rule": ("Started: wait for it to exit, then next. Not started: run the "
                 "run: line --explain prints, in the background.",)},
    "dispatch-validation": {
        "line": "dispatch run-agent-session.py --role reviewer --task %(phase)s "
                "--model %(model)s (%(why)s) validates %(ids)s prompt=%(prompt)s",
        "rule": (WRITER_RULE,)},
    "wait-validation": {
        "line": "wait %(task)s: the validation session has written no record at "
                "%(record)s yet",
        "rule": ("Started: wait for it to exit, then next. Not started: run the "
                 "run: line --explain prints, in the background.",)},
    "decide-gate-red-writer": {
        # The why opens with the gate's own red line and the run clause names
        # the recorded run, so the line says neither again: with the session
        # and round the why carries, the print stays inside `INSTRUCTION_BYTES`.
        "line": "decide gate-red-writer %(task)s: %(why)s%(run)s",
        "rule": ("recommended: resume - failing lines to its session, a round "
                 "spent, no attempt; retry spends an attempt.",)},
    "dispatch-wave": {
        "line": "dispatch run-agent-session.py for %(task)s: one run: line per member",
        "rule": (WAVE_RULE,)},
    "decide-integration-refused": {
        "line": "decide integration-refused %(task)s: %(why)s",
        "rule": ("redo recuts its tree at the phase HEAD with the work carried "
                 "over and spends no attempt; block keeps the tree and tells "
                 "the human.",)},
    "decide-tree-behind": {
        "line": "decide tree-behind %(task)s: no gate runs at the base the phase "
                "has left - %(why)s",
        "rule": ("redo recuts its tree at the phase HEAD with the work applied "
                 "three-way and spends no attempt; work that does not apply "
                 "there is refused by name and nothing moves; block keeps the "
                 "tree and tells the human.",)},
    "decide-tree-not-moved": {
        "line": "decide tree-not-moved %(task)s: no gate runs at the base the "
                "phase has left, and no recut is offered - %(why)s",
        "rule": ("A recut would take down what it cannot carry: block keeps the "
                 "tree and its work, and a human settles what the mover named.",)},
    "decide-undeclared-change": {
        "line": "decide undeclared-change %(task)s: changed outside its files: "
                "%(why)s",
        "rule": ("widen declares them and re-gates; discard drops them; block "
                 "keeps the tree. Never drop one silently.",)},
    "decide-scope-gap": {
        "line": "decide scope-gap %(task)s: %(why)s",
        "rule": ("widen declares the runner config beside the task's files and "
                 "selects again; block keeps the task and tells the human.",)},
    "follow-browser": {
        "line": "follow %(task)s: run `%(recipe)s` in %(tree)s, then next %(phase)s",
        "rule": ("It needs a browser: the orchestrator runs it, never an agent.",)},
    "decide-gate-red-base": {
        "line": "decide gate-red-base %(task)s: recorded gate red, every failing "
                "case red at base too (%(why)s)%(run)s",
        "rule": ("No writer session is sent: the base commit fails the same "
                 "cases. block stops the task with the reason; rerun measures "
                 "the gate again; the owner may commit over it with "
                 "commit-task-work.py --override-verdict and a reason.",)},
    "decide-gate-red-base-unknown": {
        "line": "decide gate-red-base-unknown %(task)s: recorded gate red, and "
                "whether its base is red too is not knowable (%(why)s)%(run)s",
        "rule": ("No writer session is sent and no round is spent: nothing says "
                 "the task introduced the red. measure-base measures the base "
                 "again; rerun measures the gate again; block stops the task "
                 "with the reason; the owner may commit over it with "
                 "commit-task-work.py --override-verdict and a reason.",
                 "resume (the recorded writer session, a round spent) and retry "
                 "(a fresh start, an attempt spent) are the way past a base "
                 "that can never be measured, and are never recommended: "
                 "nothing is sent "
                 "until one is answered, and both are refused while the base "
                 "can still be measured.")},
    "decide-gate-cancelled": {
        "line": "decide gate-cancelled %(task)s: the gate's %(why)s",
        "rule": ("No verdict was reached and no attempt is spent: something "
                 "outside the work stops the gate. rerun launches it once more "
                 "with the count started again; block stops the task with the "
                 "reason. Find what kills the run first.",)},
    "decide-phase-gate-cancelled": {
        "line": "decide phase-gate-cancelled %(phase)s: the phase gate's %(why)s",
        "rule": ("No verdict was reached: something outside the work stops the "
                 "gate. rerun launches it once more with the count started "
                 "again; decline keeps the human's no for the summary and signs "
                 "nothing off. Find what kills the run first.",)},
    "decide-gate-red": {
        "line": "decide gate-red %(task)s: recorded gate red (%(why)s)%(run)s",
        "rule": ("rerun spends no attempt (GATE COULD NOT RUN); retry spends "
                 "an attempt; past maxAttempts, block and tell the human.",)},
    "decide-writer-committed": {
        "line": "decide writer-committed %(task)s: the writer session committed "
                "the task's files (%(why)s); nothing was filed",
        "rule": ("The drive commits a writer's work: a human takes the commit "
                 "out of history, keeping its changes, then recheck files them; "
                 "block keeps the task.",)},
    "decide-head-moved": {
        "line": "decide head-moved %(task)s: HEAD moved past the dispatch "
                "(%(why)s) by commits touching none of its files; nothing was "
                "filed",
        "rule": ("file proves and files the work against the new HEAD; block "
                 "keeps the task.",)},
    "decide-head-unknown": {
        "line": "decide head-unknown %(task)s: git named no HEAD to check the "
                "session's commits against (%(why)s); nothing was filed",
        "rule": ("file reads HEAD again and, when git names it, proves and "
                 "files the work; block keeps the task.",)},
    "decide-red-refused-writer": {
        "line": "decide red-refused-writer %(task)s: the red-first proof of the "
                "writer's work did not hold (%(why)s); nothing was filed",
        "rule": ("recommended: resume - the helper's words go to the session that "
                 "wrote it and no attempt is spent; block keeps the task.",)},
    "decide-clauses-uncovered-writer": {
        "line": "decide clauses-uncovered-writer %(task)s: the writer's last "
                "message leaves acceptance clauses unanswered (%(why)s); "
                "nothing was filed",
        "rule": ("recommended: resume - the uncovered clauses go to the session "
                 "that wrote it and no attempt is spent; block keeps the task.",)},
    "decide-clauses-uncovered": {
        "line": "decide clauses-uncovered %(task)s: the writer's last message "
                "leaves acceptance clauses unanswered (%(why)s); nothing was "
                "filed",
        "rule": ("retry starts a fresh session and spends an attempt; block keeps "
                 "the task.",)},
    "decide-red-refused": {
        "line": "decide red-refused %(task)s: the red-first proof of the writer's "
                "work did not hold (%(why)s); nothing was filed",
        "rule": ("retry starts a fresh session and spends an attempt; block keeps "
                 "the task.",)},
    "decide-tests-moved": {
        "line": "decide tests-moved %(task)s: test files changed after the filed "
                "proof: %(why)s; the commit is refused",
        "rule": ("The filing and its review cover other bytes: retry starts the "
                 "task again and spends an attempt; block keeps the task.",)},
    "decide-commit-refused": {
        "line": "decide commit-refused %(task)s: commit-task-work.py refused the "
                "task's commit - %(why)s",
        "rule": ("The commit is not asked again until an answer: the verb's "
                 "own words say which check refused. rerun asks it once more, "
                 "for when the tree or the plan was settled meanwhile - over a "
                 "refused gate verdict it measures the gate first, and the "
                 "commit is asked over that run; override "
                 "is offered only when the refusal is the gate verdict's, and "
                 "commits over it with the reason recorded on the commit as "
                 "Audit-Override and in the journal; block stops the task "
                 "with the reason.",)},
    "decide-no-writer-result": {
        "line": "decide no-writer-result %(task)s: %(why)s",
        "rule": ("Nothing is proved or filed: retry starts a fresh session "
                 "and spends an attempt; block keeps the task.",)},
    "decide-no-executor-return": {
        "line": "decide no-executor-return %(task)s: no return the drive holds "
                "was filed by this start's writer session - it ended on none, "
                "or its record or its tree was lost",
        "rule": ("recommended: resume - a session round, no attempt; retry "
                 "spends an attempt and recuts work that may be finished.",)},
    "decide-scope-changed": {
        "line": "decide scope-changed %(task)s: the filing was made under a "
                "different file list: %(why)s",
        "rule": ("retry dispatches the executor again under the scope the task "
                 "holds now and spends an attempt; close goes on over the gate "
                 "just run under that scope, with --reason recorded; block "
                 "needs a reason.",)},
    "decide-no-reviewer-return": {
        "line": "decide no-reviewer-return %(task)s: the reviewer was dispatched "
                "and filed no return for this start",
        "rule": ()},
    "decide-high-risk": {
        "line": "decide high-risk %(task)s: risk is high, so a human confirms "
                "before its commit",
        "rule": ("Ask the human (AskUserQuestion); confirm only on their yes, "
                 "else block with their reason.",)},
    "decide-no-change": {
        "line": "decide no-change %(task)s: the commit found nothing to commit",
        "rule": ()},
    "decide-review-answer": {
        "line": "decide review-answer %(task)s: %(why)s - a human action item",
        "rule": ("Ask the human (AskUserQuestion); continue only on their yes, "
                 "their words verbatim as --reason.",)},
    "decide-stalled": {
        "line": "decide stalled %(phase)s: no task is ready - %(why)s",
        "rule": (UNBLOCK_RULE,)},
    "decide-triage": {
        "line": "decide triage %(phase)s: %(why)s",
        "rule": ("Fix tasks come first: their edits invalidate a gate taken "
                 "before them. Then: gate, invariants, verdict, commit, landing.",)},
    "decide-round-cap": {
        "line": "decide round-cap %(phase)s: %(why)s",
        "rule": ("Ask the human once (AskUserQuestion): carry every open finding "
                 "to a task or bug of the plan, one more review round, or sign "
                 "off accepting them open.",)},
    "decide-no-phase-review-return": {
        "line": "decide no-phase-review-return %(phase)s: the phase reviewer was "
                "dispatched for head %(why)s and filed no return",
        "rule": ()},
    "decide-invariant-breach": {
        "line": "decide invariant-breach %(phase)s: %(why)s",
        "rule": ("verify-invariants.py found a breach; signing off over it is a "
                 "human's decision, and the reason is kept in the summary",)},
    "decide-not-fast-forward": {
        "line": "decide not-fast-forward %(phase)s: the parent moved, so "
                "nothing merged (%(why)s)",
        "rule": ("Ask the human; never rebase - it rewrites the task commit SHAs.",)},
    "decide-runtime-boot": {
        "line": "decide runtime-boot %(phase)s: meta.runtimeBoot is set and the "
                "phase touched %(why)s",
        "rule": ("Cold-boot per meta.runtimeBoot: primary screen, one navigation "
                 "away and back. Unreachable: ask the human.",)},
    "decide-gate-coverage": {
        "line": "decide gate-coverage %(phase)s: the green phase gate printed "
                "%(why)s",
        "rule": ("A gate that ran none of this work, or beside a changed tree, may "
                 "grade nothing: ask the human; the reason is kept.",)},
    "done": {
        "line": "done %(phase)s: %(why)s",
        "rule": ("Say where it landed: on another parent, the development branch "
                 "lacks it.",)},
    # Printed ONLY when the plan's own readiness names a phase beyond the one
    # that just finished - never a guess, and never for the phase that just
    # closed, which has nothing left ready. A phase boundary is a context
    # boundary: everything the next phase needs is on disk (manifest, journal,
    # evidence, drive state, briefs), so nothing is lost by starting it clean.
    "done-chain-next": {
        "line": "chain: clear context, then re-enter with /audit:phase %(phase)s "
                "for a fresh start",
        "rule": ()},
    "done-task": {
        "line": "done %(task)s: %(why)s",
        "rule": ()},
    "ado-echo": {
        "line": "ado echo owed: %(items)s",
        "rule": ("Update each item's board state only: never create one, never ask, "
                 "no retry; a failure is one report line - /audit:sync push mends it.",)},
    "stop-blocked": {
        "line": "[drive-phase] %(phase)s: stopped - %(task)s is blocked: %(why)s",
        "rule": (UNBLOCK_RULE,)},
    "stop-lock": {
        "line": "",
        "rule": ("Held by a live run: stop, never take it over. Looks abandoned: "
                 "ask the human before --takeover.",)},
    "stop-index-lock": {
        "line": "",
        "rule": ("The plan's index lock is held by a live run: wait and run next "
                 "again; never --takeover or edit the plan by hand.",)},
    "stopped": {
        "line": "",
        "rule": ("Relay these words and act on the remedy they name; never edit "
                 "the plan or the journal by hand to get past them.",)},
}
# Every rule line a step prints: what a wave print carries of a member's lines
# past its first, so a member's own reason stays on its `--explain`.
STEP_RULES = frozenset(rule for entry in STEPS.values() for rule in entry["rule"])

# The decisions whose `resume` goes to the recorded writer session, each with
# the kind of round it spends; every kind spends the one `MAX_RESUME_ROUNDS`.
RESUME_KINDS = {"gate-red-writer": "red gate",
                "red-refused-writer": "red-first proof",
                "clauses-uncovered-writer": "clause coverage"}
# The decisions whose `resume` is the writer's: the ones above, and a red whose
# base is unknown, which spends a red gate's round when the owner answers it.
RESUME_ROUTES = dict(RESUME_KINDS, **{"gate-red-base-unknown": "red gate"})

# Each decision's options, the ones that need `--reason`, and the decisions
# sign-off owns are `_decide.DECISIONS` and `_decide.PHASE_DECISIONS`.
# A decision's own answer line, printed under it: not a step, since it is never
# printed alone.
ANSWER_LINE = "answer: next %(phase)s --answer %(options)s%(reason)s"
# The line a decision whose base is unmeasured prints for the answers it does
# not offer (`base_refused`).
BASE_HELD_LINE = ("not offered until the base is measured: %s - it spends, and "
                  "the red is not known to be the task's")

# --- the signal: one line per step -------------------------------------------------
# `next --signal` prints each step as ONE line,
#   audit <phase> <verb> <subject> [what it did] | <basis> | next: <command or wait>
# so the main loop reads a line where it read a block, and the block is printed by
# `next <phase> --explain <subject>`. Every step maps to one verb of `VERBS`
# (`_decide.SIGNAL_VERBS`, which also says what each verb is for and the code
# `--outcome-exit` leaves for it); `signal_verb_gaps()` names a step that maps to none, and `sn1`
# in `test_drive_phase.py` fails on it, so a step cannot ship without a signal.
SIGNAL_BYTES = 200
EXPLAIN_BYTES = 2048
SIGNAL_HEAD = "audit "
# The prompt every dispatch sends: one fixed sentence, the role and the id last,
# so two prompts differ by nothing but the id. It names the manifest absolutely
# and the project: an agent's shell may stand in a wave member's own tree, which
# holds a committed copy of the manifest and none of the briefs, with no
# CLAUDE_PROJECT_DIR to say where they are. `commands/phase.md` states it in
# these words, and `sn4` holds the two together.
DISPATCH_PROMPT = ('Follow the brief this prints: python3 "%(script)s" brief '
                   '--manifest "%(manifest)s" --project-dir "%(project)s" '
                   '--role %(role)s ')
EXPLAIN_SUFFIX = ".explain"

# --- sign-off's constants -------------------------------------------------------
# The triage print holds one line per open finding, so it is bounded per line
# rather than as a whole: a review with many findings is a longer decision, not a
# cut one.
TRIAGE_LINE_BYTES = 160
# What a fix task is predicted to cost, in USD-equivalent: the sign-off with a
# fix task less the sign-off without, in two benchmark sessions of the plugin's
# own cost work. A prediction for a task of that benchmark's size, never a
# measurement of this project's - and the printed basis says only that, since
# the document the range came from is not part of an install.
FIX_TASK_PREDICTED = (0.1045, 0.1192)
FIX_TASK_PRICE_BASIS = ("a benchmark prediction for a small task, not this "
                        "project's measurement")
# The severity a finding is carried at by default rather than fixed, and whose
# fix closes on its own green gate with no re-review. Every other word - and a
# finding with none - owes the review a look at its fix: an unknown severity
# is not a low one.
CARRY_SEVERITY = "low"
# The phase's sign-off record (`SIGNOFF_FIELD`): which open findings a `carry`
# answer handed to which task or bug (recorded at sign-off as `--carried`),
# which a `leave` answer kept open and in whose words (recorded as
# `--accept-open`), and how many rounds `one-more-round` answers added to the
# cap. The rounds spent are the filed phase returns (`review_rounds`).
CARRIED_FIELD = "carried"
LEFT_FIELD = "leftOpen"
EXTRA_ROUNDS_FIELD = "extraRounds"
# A PHASE-REVIEW FINDING UNDER A WRITER SESSION BLOCKS ONLY ONCE IT IS VALIDATED.
# A second reviewer session re-reads the code each finding cites and answers
# `confirmed` or `withdrawn`, with the finding's kind; only a confirmed finding
# of a blocking kind goes back to a writer, and every other finding is a note.
# The verdicts are kept on the pass's hand-out, under `VERDICTS_FIELD`, and a
# pass is a node of one HEAD (`validation_node`), so they are read only while
# HEAD is still that commit: a fix round moves the code they judged.
VALIDATE_KEY = "validationSession"
VERDICTS_FIELD = "findingVerdicts"
# The tools whose `tool_use` reads a file: a pass's withdrawal of a finding is
# taken only when its stream holds one of these over a path the finding cites.
READ_TOOLS = ("Read", "NotebookRead", "Grep")
FINDING_VERDICTS = ("confirmed", "withdrawn")
BLOCKING_KINDS = ("correctness", "requirement")
FINDING_KINDS = BLOCKING_KINDS + ("other",)
# A confirmed finding's way back: each task whose own diff holds the cited
# lines is re-opened, and the hand-back is noted on the start it re-opens
# (`REVIEW_FIX`): the findings, the head, the commit it carried, and its last
# writer session - the session id, the dispatch and start that ran it, and the
# key of the tree it ran in (`_evidence_io.tree_key`, never the path, which the
# save scrubs). It is read under the start after it (`marks_any_start`), and
# the re-open's journal row (`reopen_record`, reason `REOPEN_REASON`) says
# whether it still stands. Each writer dispatch that carries it notes so on its
# own start (`REVIEW_FIX_SENT`), so only the first resumes a session.
REVIEW_FIX = "reviewFix"
REVIEW_FIX_SENT = "reviewFixSent"
REOPEN_REASON = ("the phase review's finding(s) %s, confirmed by the validation "
                 "pass at %s, go back to this task's writer")
_REOPEN_IDS = re.compile(r"^the phase review's finding\(s\) ([^\s,]+(?:,[^\s,]+)*),"
                         r" confirmed by the validation pass")
# How long a writer session's prompt cache lives: a session last active longer
# ago than this is resumed at a full re-read, so a fresh one is started instead.
CACHE_LIFE_SECONDS = 3600
# What a triage returns when a confirmed finding re-opened a task: the drive
# goes on to that task's writer in the same step.
HANDED_BACK = object()
VALIDATE_HEAD = ("The phase review of %(phase)s at head %(head)s raised the "
                 "findings below. Re-read the code each one cites as it stands "
                 "in this tree. Confirm a finding only when that code really has "
                 "the defect and this phase's work wrote it; withdraw it "
                 "otherwise - code no task of the phase changed is pre-existing, "
                 "and a defect a fix has since removed is gone.")
VALIDATE_RULE = (
    "kind: correctness (the code does the wrong thing), requirement (it does not "
    "do what its task or the phase asked) or other (style, naming, a missing "
    "case). Open each file a finding cites with the Read tool before you answer "
    "withdrawn or other for it: the drive takes such an answer only when your "
    "session holds a Read of a file that finding cites, and a withdrawal "
    "without one is not accepted. This session files nothing: run no submit "
    "block. End your last "
    "message with one JSON object and nothing after it: {\"findings\": "
    "[{\"id\": \"<id>\", \"verdict\": \"confirmed|withdrawn\", \"kind\": "
    "\"correctness|requirement|other\", \"basis\": \"<file:line read and what "
    "it shows>\"}]}")
REVIEW_FIX_HEAD = ("The phase review raised these findings on the code your task "
                   "wrote, and a second reviewer pass re-read the cited lines and "
                   "confirmed each:")
# A TASK REVIEW THE WRITER CAN STILL ACT ON GOES BACK BEFORE THE COMMIT, once
# per start: a finding of any severity but `CARRY_SEVERITY`, intent `diverges`
# or `cannot-tell`, or red-first `not-proved` (`sendback_owed`) resumes the
# task's writer session with them, through the one route findings take to a
# writer (`findings_dispatch`). The send-back is noted on the start under
# `REVIEW_SENT_BACK`, so the review of the fix round closes the task whatever
# it holds; it is not a decision, spends no attempt and no resume round.
REVIEW_SENT_BACK = "reviewSentBack"
TASK_REVIEW_FIX_HEAD = ("The task reviewer read your round before anything was "
                        "committed and raised what follows; fix each in this "
                        "round:")
# The step a send-back is printed as, and the kind its dispatch is recorded
# with (`open_dispatch`).
SENDBACK_STEP = "sendback-writer"
SENDBACK_KIND = "task review"
# A hunk header of a task's own diff: its old side, then its new side.
_HUNK = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@", re.M)
# A cited line in a finding's `file`: `path:291-294,308` (the shape the
# reviewer is asked for), `path:L5`, `path#L5-L7`, `path line 5`, `path (lines
# 5-6)`.
_CITED = re.compile(
    r"([^\s,;:#()]+)(?::|#|,?\s+\(?lines?\s+)"
    r"(L?\d+(?:\s*[-–]\s*L?\d+)?(?:\s*,\s*L?\d+(?:\s*[-–]\s*L?\d+)?)*)")
# The gate's banners a green exit still prints, and the clause each becomes.
GATE_BANNERS = (("NO OVERLAP WITH THIS WORK", "NO OVERLAP"),
                ("TREE CHANGED OUTSIDE THIS WORK", "TREE CHANGED"))
# The first line `run-test-gate.py` prints for a verdict it repeated rather than
# measured, its literal mirrored for the same reason; the `bg` and `gc` cases
# drive the real verb, which is what goes red if it drifts.
GATE_REUSED_BANNER = "GATE VERDICT REUSED"
# The flag a read-back's second ask carries. On success `run-test-gate.py`
# prints one green line when the run had the machine to itself, and that line
# keeps none of the lines a read-back is said from - the entry naming a path
# the identity leaves out among them - so a read-back asks for the long form
# (`_output.terse_cli` prints it under this flag). `rd11` reads a read-back
# taken in a later second than its run, which is the one-line case.
READ_BACK_FORM = [_output.VERBOSE_FLAG]
# The journal row `record-risk-confirmation.py` writes, and the sentence its
# summary carries the covered ids in. An entry point may not import another,
# so both are spelled here; the `hr` cases drive the real verb, which is what
# goes red if either drifts.
RISK_CONFIRMED = "risk.confirmed"
RISK_COVERED = "%s: high-risk commits confirmed in advance for "
# The journal row `audit-task.py reopen` writes; `hr3` drives the real verb.
TASK_REOPEN = "task.reopen"
TRUNCATED = " [truncated]"
# The verdict sign-off records, and the word a phase's review status carries
# once it is recorded.
SIGNED_OFF = ("passed", "skipped")
_BRIEF_HEAD = re.compile(r"^head: ([0-9a-f]{7,40})\s*$", re.M)
# The index a phase brief past the reader budget is written as, one line per
# slice: `slice <n>/<total>: <path>`, the line `audit-lookup.py` writes.
_BRIEF_SLICE = re.compile(r"^slice (\d+)/(\d+): (.+?)\s*$", re.M)
_SLICE_SPEC = re.compile(r"^(\d+)/(\d+)$")
# The finding and preExisting lists of a sliced review are numbered afresh, and
# the intent of the slice that answered worst stands for the phase.
INTENT_WORST_FIRST = ("diverges", "cannot-tell", "matches")
# The run id a gate's output names. A green run's terse line joins its records
# with "; " (`run-test-gate.success_line`), so the id ends at a ";" as well as
# at a space - read whole, it named no run in the ledger.
_RUN_ID = re.compile(r"evidence: recorded ([^\s;]+)")
# The most a gate-red decision says about the task's base, in bytes: the task
# to run first leads, so a clip keeps the suggestion and cuts the suite list.
BASE_CLAUSE_BYTES = 100
# close-phase's lines for a landing whose `mergedAt` stamp it did not commit:
# skipped, opening with the path the stamp sits in, or a commit that failed.
_STAMP_LEFT = re.compile(r"the stamp is not committed here: (\S+)")
_STAMP_FAILED = re.compile(r"the stamp is NOT committed: (.+)")


def step_text(name, **fields):
    """The lines one step prints: its line, then its rule."""
    entry = STEPS[name]
    return [entry["line"] % fields] + list(entry["rule"])


def did_bodies(text):
    """The clauses part of every did-line in a driver's printed text: after
    `[drive-phase] <phase>: ` on a plain line, and the what-it-did words of a
    signal line, between its subject and its first ` | `."""
    out = []
    for line in (text or "").splitlines():
        if line.startswith(PREFIX):
            out.append(line.partition(": ")[2])
        elif line.startswith(SIGNAL_HEAD) and " | " in line:
            words = line.split(" | ", 1)[0].split(" ", 4)
            if len(words) == 5:
                out.append(words[4])
    return out


def join_ids(ids):
    """`ids` as one comma-joined word, each after the first that shares its
    phase written from its `.` on - `P1.4,.5,.6` - which `split_ids` reads back
    whole. The signal carries every start and close it read, and an id spelled
    out in full each time is what made several of them overflow the line."""
    phase = ids[0].split(".", 1)[0] + "." if "." in ids[0] else None
    return ",".join([ids[0]] + [i[len(phase) - 1:] if phase and i.startswith(phase)
                                else i for i in ids[1:]])


def split_ids(word):
    """The ids one `join_ids` word stands for, in order; a plain id is itself."""
    parts = [p for p in word.split(",") if p]
    phase = parts[0].split(".", 1)[0] if parts and "." in parts[0] else None
    return parts[:1] + [phase + p if phase is not None and p.startswith(".") else p
                        for p in parts[1:]]


def did_tasks(text):
    """`{"started": [...], "closed": [...]}` - the tasks a driver's printed text
    says it started and closed, in order, read off its did-lines only: one id
    after the word on a plain did-line, a `join_ids` word on a signal line."""
    found = {STARTED: [], CLOSED: []}
    pattern = re.compile(r"\b(%s|%s) ([^;,\s]+(?:,[^;,\s]+)*)" % (STARTED, CLOSED))
    for body in did_bodies(text):
        for word, tasks in pattern.findall(body):
            found[word].extend(split_ids(tasks))
    return found


def _is_fix_added(words):
    """The words of a clause `did_events` reads a fix task's addition from."""
    return " ".join(words[:2]) == FIX_ADDED and words[3:5] == ["added", "for"]


def did_events(text):
    """`{"started", "closed", "added": [ids], "signedOff", "landed", "released"}`
    - what a driver's printed text says it did, read off its did-lines only,
    one `; `-separated clause at a time."""
    found = dict(did_tasks(text), added=[], signedOff=False, landed=False,
                 released=False)
    for body in did_bodies(text):
        for clause in body.split("; "):
            words = clause.split(" ")
            if _is_fix_added(words):
                found["added"].append(words[2])
            elif clause == SIGNED:
                found["signedOff"] = True
            elif words[0] == LANDED:
                found["landed"] = True
            elif clause == RELEASED:
                found["released"] = True
    return found


# --- running a verb ----------------------------------------------------------------
def run_verb(ctx, script, args, stdin=None, record=False):
    """`(code, stdout, stderr)` of one verb run as a subprocess from the project,
    logged on `ctx` for `--verbose`.

    The run is in bytes. In text mode Windows writes `input` through a text
    wrapper that turns every "\\n" into "\\r\\n", so a return filed through
    `file-return` was CRLF there and LF elsewhere - one record, two byte
    strings. `stdin` goes as its UTF-8 bytes instead.

    TWO READINGS OF WHAT COMES BACK, by what the verb prints. A MESSAGE - a
    did-line, a refusal, a `written:` path, everything the drive parses - is
    read as text mode read it (`_verb_text`), so every caller keeps the str it
    parsed before and a Windows verb's CRLF line endings never reach a regex.
    A RECORD is printed for an agent to read as it was written, and a carriage
    return its CONTENT carries is part of it: `record=True` decodes stdout and
    translates nothing (`_record_text`). `brief <id>` is the one record verb
    the drive runs; stderr is a message either way."""
    cmd = [sys.executable, _loader.script_path(script)] + list(args)
    env = dict(os.environ)
    env["CLAUDE_PROJECT_DIR"] = ctx["project"]
    sent = stdin.encode("utf-8") if stdin is not None else None
    done = subprocess.run(cmd, cwd=ctx["project"], env=env, input=sent,
                          capture_output=True)
    out = (_record_text if record else _verb_text)(done.stdout)
    err = _verb_text(done.stderr)
    ctx["log"].append((script, list(args), done.returncode, out + err))
    return done.returncode, out, err


def run_verb_bounded(ctx, script, args, timeout, started=None):
    """`(code, stdout, stderr, why)` of one verb run as `run_verb` runs it,
    but as a process group held to `timeout` seconds - to none when `timeout`
    is None: `why` is None for a run that ended, else the sentence saying it
    timed out and its group was torn down (`_proc_group.stop_and_drain`),
    with whatever it printed by then.
    `started(pid)` is called once the process exists, before the wait, so a
    caller can record who is running before anything can kill it. A raise
    from it, or an interrupt during the wait, tears the group down before it
    surfaces, so the verb never outlives the drive that started it there."""
    cmd = [sys.executable, _loader.script_path(script)] + list(args)
    env = dict(os.environ)
    env["CLAUDE_PROJECT_DIR"] = ctx["project"]
    kwargs = {"stdout": subprocess.PIPE, "stderr": subprocess.PIPE}
    kwargs.update(_proc_group.group_kwargs())
    proc = subprocess.Popen(cmd, cwd=ctx["project"], env=env, **kwargs)
    try:
        if started is not None:
            started(proc.pid)
        raw_out, raw_err = proc.communicate(timeout=timeout)
        why = None
    except subprocess.TimeoutExpired:
        drained, confirmed = _proc_group.stop_and_drain(proc)
        raw_out, raw_err = drained.encode("utf-8"), b""
        why = ("timed out after %d s and its process group was %s" % (
            timeout, "torn down" if confirmed
            else "signalled, its teardown unconfirmed"))
    except BaseException:
        _proc_group.stop_and_drain(proc)
        raise
    code = proc.returncode if proc.returncode is not None else 124
    out, err = _verb_text(raw_out), _verb_text(raw_err)
    ctx["log"].append((script, list(args), code, out + err + (why or "")))
    return code, out, err, why


def _verb_text(raw):
    """A verb's captured bytes as the str text mode gave: UTF-8 with
    replacement, and "\\r\\n" and a lone "\\r" read as "\\n"."""
    text = _record_text(raw)
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _record_text(raw):
    """A verb's captured bytes as UTF-8 with replacement, newlines untouched."""
    return (raw or b"").decode("utf-8", "replace")


def write_record(text):
    """Print `text` and a newline on stdout as their UTF-8 bytes.

    The command line's own half of a record: stdout's text layer would write
    the "\\n" of a CRLF the record carries as "\\r\\n" on Windows, so the
    bytes go to the stream's buffer. A stream with no buffer is an in-memory
    one, which translates nothing."""
    stream = sys.stdout
    raw = getattr(stream, "buffer", None)
    if raw is None:
        stream.write(text + "\n")
        return
    stream.flush()
    raw.write((text + "\n").encode("utf-8"))
    raw.flush()


# The line `run-test-gate.py`'s recorder (`_record_run`) prints when the plan
# refused a run's record, the refusal's own sentence after it.
GATE_RECORD_REFUSED = "pointer:  NOT updated - "


def gate_record_lock_busy(text):
    """True when the gate runner's words carry its record-refusal line and that
    LINE's sentence is the busy index lock (`_evio.index_lock_busy`). Read off
    that one line, never off all the words: a suite's own output can quote the
    busy sentence while the record was refused for something else."""
    lead = GATE_RECORD_REFUSED
    return any(_evio.index_lock_busy(line.lstrip()[len(lead):])
               for line in (text or "").splitlines()
               if line.lstrip().startswith(lead))


def relay_refusal(ctx, script, code, text):
    """`(E_STOPPED, text)` for a verb that refused: the verb named, then its own
    words whole - the refusal and the remedy it gives - then the rule for a
    stop, which for a held lock is the lock's own.

    THE GATE RUNNER'S EXIT 3 IS A RUN WHOSE RECORD WAS NOT STORED, and only one
    of its causes clears by waiting: the plan's index lock held past the
    record's wait, which the runner's record-refusal line says in
    `_evio.INDEX_BUSY_HEAD`'s sentence (`gate_record_lock_busy`). That one takes
    the verb's rule; a claim that could not be written or a ledger row not
    stored is the generic stop, since no holder is there to wait for."""
    head = "%s %s: stopped - %s refused (exit %d); its own words follow" % (
        PREFIX, ctx["phase"], script, code)
    if script == "audit-lock.py":
        kind = "stop-lock"
    elif script == "audit-task.py" and code == 3:
        kind = "stop-index-lock"
    elif script == "run-test-gate.py" and code == 3 \
            and gate_record_lock_busy(text):
        kind = "stop-index-lock"
    else:
        kind = "stopped"
    ctx["stop"] = kind
    rule = STEPS[kind]["rule"]
    return E_STOPPED, "\n".join([head, (text or "").rstrip("\n")] + list(rule))


def _verb_or_stop(ctx, script, args, stdin=None):
    """`(stdout, None)` when the verb succeeded, else `(None, stop)`."""
    code, out, err = run_verb(ctx, script, args, stdin=stdin)
    if code != 0:
        return None, relay_refusal(ctx, script, code, out + err)
    return out, None


def _verb_with_text(ctx, script, args, flag, text):
    """`_verb_or_stop` for a verb whose prose flag `flag` carries `text` the
    drive built: the flag goes as `flag -` and the text on stdin, so no shell
    and no argv stands between the drive and the manifest.

    A verb reads the marks a shell leaves (a run of spaces, whitespace before
    punctuation) off every prose value that arrives on argv and refuses it - the
    right test for a line a person typed, and wrong for text assembled here,
    which holds a doubled space whenever a piece it was built from did. The
    stdin route is the one that arrives verbatim. Stdin carries ONE flag per
    call. An EMPTY text goes on argv as it is: a verb reads an empty value as
    none, which is legal. A text of whitespace alone is neither: on stdin the
    verb refuses it as holding no text, and on argv spaces or tabs are the
    leading-whitespace mark it refuses, so it is refused here with a sentence
    naming the flag, and nothing is run."""
    if not text:
        return _verb_or_stop(ctx, script, list(args) + [flag, text or ""])
    if not text.strip():
        return None, _stopped(ctx, "%s was built as %r, whitespace alone, which "
                              "holds no text for %s to write; nothing was run"
                              % (flag, text, script))
    return _verb_or_stop(ctx, script, list(args) + [flag, "-"], stdin=text)


def _task_args(ctx, verb, task_id, *extra):
    return [verb, task_id, ctx["manifest"], "--project-dir", ctx["project"]] \
        + list(extra)


# --- the drive's working files ---------------------------------------------------
def drive_dir(ctx):
    """The directory of the drive's working files (`_fr.drive_dir`)."""
    return _fr.drive_dir(ctx["stateDir"])


def write_json_atomic(path, body):
    """Write `body` as the whole JSON of `path`, or leave `path` as it was.

    The repository's one sanctioned replace (`_mio.atomic_write_text`): a
    temp file of this call's own in the same directory, swapped into place in
    one step, so a reader opens the old file or the new one and never one cut
    half-way by a full disk or a kill. A write that fails removes its temp
    file and raises. The temp name ends in `.tmp`, never `.json`, so a reader
    listing the directory's records skips it."""
    _mio.atomic_write_text(path, json.dumps(body, indent=2, sort_keys=True) + "\n")


def start_key(task):
    return _fr.return_start_key(task.get("startedAt"))


# --- a task's timing: each stage read back, carried by a write already made --------
# Every stage the drive reads back - a session from its record, a gate run, its
# selection or a base run from what records it, the commit it timed itself, a
# hand-out's wait - is queued here under the record it was read from, once, and
# rides the next write the drive makes for the task anyway: a session's note
# (`note_sessions`) or the close (`close_task`), each through `--stage`. NO WRITE
# AND NO COMMIT OF ITS OWN: a metric that adds work to the thing it measures
# measures itself. THE QUEUE IS THE CALL'S, under `TIMING_KEY` of its `ctx`: a
# stage is read again from its record by the step that next reads that record,
# and a stage the task's timing already holds is not carried twice
# (`recorded_stage`), so nothing outside the plan and the records says which
# stages reached the shard. A source that cannot be read queues nothing, and
# the summary then carries that time as unattributed rather than as a zero -
# and the step says so on its did-line (`stage_unread`), once per call, stage
# and reason: a refused write is already said, and a failed read was not.
TIMING_KEY = "timing"
STAMP_FORMAT = "%Y-%m-%dT%H:%M:%SZ"
# Where `close_task` adds up the commit verb's own runs for the commit stage,
# in milliseconds - `commit_verb` adds each - so a proof or a gate the step
# runs between two of them is not inside the figure.
COMMIT_MS = "commitMs"
# The roles whose return FILE a `task.return.filed` journal row may name: the
# executor's, filed so before the writer's claim became a record on the task
# (whose moment is the record's own `at`). A reviewer's return is filed with
# no row, so the file's modification time is all there is.
ROW_FILED_ROLES = ("executor",)


def _timing_of(ctx, task):
    """The call's timing entry for `task`: what it queued, from which sources,
    and the sentences it said."""
    return ctx.setdefault(TIMING_KEY, {}).setdefault(task["id"], {})


def queue_stage(ctx, task, source, stage):
    """Queue `stage` for `task`, once per `source` - the record it was read from
    - however many times the call reads that record back. A None stage queues
    nothing."""
    held = _timing_of(ctx, task)
    seen = held.setdefault("seen", [])
    if stage is None or source in seen:
        return
    seen.append(source)
    held.setdefault("pending", []).append(stage)


def stage_unread(ctx, task, kind, why):
    """Say on the step's did-line that `task`'s `kind` stage is not recorded,
    and `why` - once per call, stage and reason, however many reads meet it.
    Never a warning and never a stop: timing does not block a gate, a commit
    or a close."""
    return timing_said(ctx, task, "unread", "%s: %s" % (kind, why),
                       "timing: %s stage of %s not recorded - %s"
                       % (kind, task["id"], why))


def timing_said(ctx, task, bucket, key, sentence):
    """Put `sentence` on the step's did-line once per call and `key`, kept in
    `task`'s timing entry under `bucket`. True when it was said now."""
    said = _timing_of(ctx, task).setdefault(bucket, [])
    if key in said:
        return False
    said.append(key)
    ctx["did"].append(sentence)
    return True


# The Agent route's two roles, each with the stage kind its length is written
# under.
AGENT_KINDS = {"executor": "writer", "reviewer": "reviewer"}


def handed_out_at(task, role):
    """When `task`'s `role` Agent was handed out for its current start: the
    moment of the newest stop note written for that role as an Agent - the
    note made as the dispatch is printed, as a session dispatch's `at` and a
    gate's launch are stamped - or None when none was. A session's hand-out is
    timed off its own record, never off its note."""
    held = None
    for note in task.get("notes") or []:
        text = str((note or {}).get("text") or "") if isinstance(note, dict) else ""
        found = _STOP_NOTE_RE.match(text)
        if found and found.group(1) == role and found.group(2) == "agent" \
                and found.group(3) == str(task.get("startedAt")):
            held = note.get("at")
        found = _REVIEW_NOTE_RE.match(text) if role == "reviewer" else None
        if found and found.group(1) == "agent" \
                and found.group(2) == str(task.get("startedAt")):
            held = note.get("at")
    return held


def reviewer_round(task):
    """`(kind, identity)` of the newest reviewer hand-out of `task`'s current
    start (`REVIEW_NOTE`): `agent` or `session`, and the writer round it was
    handed as `claim_identity` spells it - or `(None, None)` when the reviewer
    was not handed out."""
    held = (None, None)
    for note in task.get("notes") or []:
        text = str((note or {}).get("text") or "") if isinstance(note, dict) else ""
        found = _REVIEW_NOTE_RE.match(text)
        if found and found.group(2) == str(task.get("startedAt")):
            try:
                held = (found.group(1), json.loads(found.group(3)))
            except ValueError:
                held = (found.group(1), found.group(3))
    return held


def reviewer_out(ctx, task):
    """Whether `task`'s reviewer is out for the round the plan holds now: its
    newest hand-out (`reviewer_round`) was of the writer round the task's
    record is (`_filed_returns.claim_identity`, read again - `current_task`),
    and its last session was not answered with the redispatch a session that
    opened nothing is owed (`reviewer_unread`, kept as `RESPENT_FIELD`). A
    hand-out of an older round is one no reviewer of this round was given, so
    the reviewer is dispatched for this one. A session's dispatch is out only
    while its hand-out or record is on disk: the session is what reviews, and
    one the disk holds nothing of is dispatched again, as with no note."""
    fresh, why = current_task(ctx, task)
    fresh = task if why else fresh
    kind, identity = reviewer_round(fresh)
    if kind is None or identity != _fr.claim_identity(fresh):
        return False
    held = writer_state(ctx, fresh, REVIEWER_KEY)
    if kind == "session" and not held["dispatches"]:
        return False
    return not (held["dispatches"] and held.get(RESPENT_FIELD)
                == held["dispatches"][-1]["seq"])


# The reviewer session whose redispatch is owed, kept on its hand-out: the
# reviewer is not out until the next dispatch.
RESPENT_FIELD = "respent"


def filed_moment(ctx, task, role):
    """`(stamp, what)` - when `task`'s `role` return for its current start was
    filed, and the record that says so: the writer's record on the task, or
    the reviewer's, and the moment it was recorded; else the journal row that
    filed a return file, or the filed file's own modification time, read to
    the whole second as every other stamp here. `what` says which, and for the
    file why: the journal could not be read, it holds no row for this file, or
    the role's filing writes none (`ROW_FILED_ROLES`). `(None, why)` when
    neither can be read."""
    if role == "executor":
        fresh, why = current_task(ctx, task)
        if why:
            return None, why
        record = _fr.writer_record(fresh)
        if record is not None:
            at = record.get("at")
            if _usage_core.parse_ts(at) is None:
                return None, ("%s records no readable moment (%r)"
                              % (_fr.record_where(fresh, record), at))
            return at, "%s, recorded at %s" % (_fr.record_where(fresh, record), at)
    if role == "reviewer":
        fresh, why = current_task(ctx, task)
        if why:
            return None, why
        record = _fr.reviewer_record(fresh)
        if record is not None:
            at = record.get("at")
            where = _fr.reviewer_record_where(fresh.get("id"), record)
            if _usage_core.parse_ts(at) is None:
                return None, "%s records no readable moment (%r)" % (where, at)
            return at, "%s, recorded at %s" % (where, at)
    path = _fr.return_path(ctx["evidence"], task, role)
    unread = None
    rows = None
    if role in ROW_FILED_ROLES:
        try:
            rows = _journal_io.read_all(ctx["project"], ctx.get("config"))
        except Exception as exc:                               # noqa: BLE001
            unread = "%s: %s" % (type(exc).__name__, exc)
    row = _fr.already_filed_row(rows, path, ctx["project"]) if rows else None
    if row is not None and _usage_core.parse_ts(row.get("ts")) is not None:
        return row["ts"], "journal row %s at %s" % (_fr.RETURN_FILED_ACTION,
                                                    row["ts"])
    try:
        stamp = time.strftime(STAMP_FORMAT, time.gmtime(os.path.getmtime(path)))
    except (OSError, TypeError) as exc:
        return None, "the filed %s return's time could not be read (%s: %s)" % (
            role, type(exc).__name__, exc)
    if role not in ROW_FILED_ROLES:
        why = ("no journal row files a %s return, and a modification time "
               "moves later when the file is written again - a stash, a branch "
               "switch, a copy - never earlier" % (role,))
    elif unread is not None:
        why = ("the journal, which holds the %s row of the %s's filing, could not "
               "be read (%s)" % (_fr.RETURN_FILED_ACTION, role, unread))
    else:
        why = "no journal row of %s names this file" % (_fr.RETURN_FILED_ACTION,)
    return stamp, "the filed file's modification time, %s - %s" % (stamp, why)


def proofs_inside(task, begin, end):
    """The `proof` stages on `task`'s recorded timing that began from `begin` to
    `end` (epoch seconds, both ends in): the red-first runs a submit noted while
    its Agent was out, a retried one each. Stages that do not read are left to
    the validator."""
    stages = (task.get("timing") or {}).get("stages")
    if not isinstance(stages, list):
        return []
    found = []
    for stage in stages:
        began = _usage_core.parse_ts(stage.get("startedAt")) \
            if isinstance(stage, dict) else None
        if (isinstance(stage, dict) and stage.get("kind") == "proof"
                and began is not None and begin <= began <= end
                and _timing.whole_ms(stage.get("ms")) is not None):
            found.append(stage)
    return found


def agent_stage(ctx, task, role, at):
    """`(stage, None)` for an Agent `role` handed out at `at` whose return is
    filed: from the hand-out to the filing (`filed_moment`), less the `proof`
    stages a submit noted inside that window - they are stages of their own, and
    `summarize` adds every stage, so the writer's length and theirs add up to
    the window instead of counting the proof twice (never below zero). `(None, why)`
    for a hand-out with no stamp, a filing whose time cannot be read, and a
    filing stamped more than a second before its hand-out - both stamps are
    whole seconds - since that is a clock that moved. NO WAIT STAGE ON THIS
    ROUTE: no record says when the agent began, so its wait cannot be told
    apart from its work, and the basis says the length holds both rather than
    a wait of zero being written."""
    begin = _usage_core.parse_ts(at)
    if begin is None:
        return None, "the hand-out of the %s holds no readable stamp (%r)" % (
            role, at)
    stamp, what = filed_moment(ctx, task, role)
    end = _usage_core.parse_ts(stamp)
    if end is None:
        return None, what
    if end < begin - 1:
        return None, ("the %s's filing (%s) reads before its hand-out at %s"
                      % (role, what, at))
    ms = int(round(max(0.0, end - begin) * 1000))
    proofs = proofs_inside(task, begin, end) if role == "executor" else []
    taken = sum(_timing.whole_ms(p["ms"]) for p in proofs)
    left = ""
    if proofs:
        left = (", less %d ms of %d proof stage%s noted inside it (the proof is "
                "recorded as a stage of its own)" % (
                    min(taken, ms), len(proofs), "" if len(proofs) == 1 else "s"))
    return _timing.make_stage(
        AGENT_KINDS[role], at, max(0, ms - taken),
        "hand-out to the filed return (%s)%s; the agent's own start is not "
        "recorded, so any wait before it is inside this length" % (what, left)), None


def queue_agent_stage(ctx, task, role, round_=None):
    """Queue the stage of `task`'s `role` Agent once its return is filed - only
    for an Agent this start handed out (`handed_out_at`), since a session's
    stages come off its own record - or say why it is not recorded. `round_`
    is the writer round a reviewer's return reviewed: a review of a later
    round than the first is another Agent's stage, kept apart."""
    at = handed_out_at(task, role)
    if at is None:
        return
    source = "agent:%s:%s%s" % (role, start_key(task), ":round%s" % (round_,)
                                if isinstance(round_, int) and round_ > 1 else "")
    if source in (_timing_of(ctx, task).get("seen") or []):
        return
    stage, why = agent_stage(ctx, task, role, at)
    if stage is not None:
        queue_stage(ctx, task, source, stage)
    else:
        stage_unread(ctx, task, AGENT_KINDS[role], why)


def stage_words(stage):
    """The `--stage` arguments carrying one stage."""
    return ["--stage", json.dumps(stage, sort_keys=True, separators=(",", ":"))]


def _stage_identity(stage):
    """What tells one stage from another on a task's timing: its kind, start,
    length and run - the fields no scrub of a recorded basis touches."""
    return tuple(stage.get(k) for k in ("kind", "startedAt", "ms", "runId")) \
        if isinstance(stage, dict) else None


def stage_args(ctx, task):
    """The `--stage` arguments carrying every stage the call queued for `task`
    that its timing, as the plan holds it now, does not already record - so a
    stage read again by a later call is carried once."""
    pending = _timing_of(ctx, task).get("pending") or []
    if pending:
        fresh, why = current_task(ctx, task)
        stages = ((fresh if why is None else task).get("timing") or {}).get("stages")
        held = set(_stage_identity(st) for st in stages or [])
        pending = [st for st in pending if _stage_identity(st) not in held]
    return [word for stage in pending for word in stage_words(stage)]


# The red-first proof is a stage of its own. `red_reading` times the helper's
# one run and leaves the stage under this key of the step's `ctx` - a proof is
# time spent whether or not it held, so a refused or blockless run leaves one
# too - and whoever asked for the proof takes it: the writer path queues it
# (`queue_proof_stage`), `submit` notes it (`note_proof_stage`).
PROOF_STAGE = "proofStage"
# What `submit` adds to that basis. The Agent route's writer stage runs from
# the hand-out to the filed return, a submit's proof is inside that window, and
# `agent_stage` takes it out of the writer's length.
SUBMIT_PROOF_BASIS = ("; run by the executor's submit, so on the Agent route it "
                      "lies inside the writer's hand-out-to-filing window, which "
                      "the writer stage leaves it out of")


def proof_legs_said(payload, code):
    """The sentence naming each leg of a proof as the helper reported it - the
    seconds of those it ran, and for one it did not run that it did not, with
    the helper's reason - or that no legs were reported and why."""
    if not isinstance(payload, dict):
        return "not reported - the helper printed no payload (exit %d)" % (code,)
    legs = payload.get("legs")
    if not isinstance(legs, list) or not legs:
        return "not reported - the helper's payload carries no legs"
    said = []
    for leg in legs:
        seconds = leg.get("seconds") if isinstance(leg, dict) else None
        if not isinstance(leg, dict) or not leg.get("leg"):
            said.append("an unreadable leg")
        elif leg.get("ran") is not True:
            said.append("%s not run (%s)" % (leg["leg"], _clip(
                " ".join(str(leg.get("why") or "no reason given").split()), 120)))
        elif isinstance(seconds, (int, float)) and not isinstance(seconds, bool):
            said.append("%s %.2f s" % (leg["leg"], seconds))
        else:
            said.append("%s ran, its seconds not reported" % (leg["leg"],))
    return ", ".join(said)


def proof_stage(began, ms, payload, code):
    """The `proof` stage of one helper run that began at `began` and took `ms`
    by the drive's own clock - which holds the helper's set-up and tear-down
    as well as its legs, so it is not their sum."""
    return _timing.make_stage(
        "proof", began, ms,
        "stamp-verification red, timed by the drive around its one run; legs: "
        "%s (the helper's own seconds)" % (proof_legs_said(payload, code),))


def queue_proof_stage(ctx, task):
    """Queue the proof stage `red_reading` left on `ctx` for `task`, once per
    run (source `proof:<start>`), and keep it on the writer's hand-out
    (`PROOF_STAGES`), from which every later step queues it again until a
    write has carried it (`queue_kept_stages`). Nothing for a step that made
    no proof."""
    stage = ctx.pop(PROOF_STAGE, None)
    if stage is None:
        return
    queue_stage(ctx, task, "proof:%s" % (stage["startedAt"],), stage)
    held = writer_state(ctx, task)
    held[PROOF_STAGES] = list(held.get(PROOF_STAGES) or []) + [stage]
    keep_writer(ctx, task, "writer", held)


# The proof stages a writer's hand-out keeps, queued again by each step.
PROOF_STAGES = "proofStages"


def queue_kept_stages(ctx, task, held):
    """Queue every proof stage the writer's hand-out keeps (`held`, its
    `writer_state`): one a write already carried is left out by `stage_args`."""
    for stage in held.get(PROOF_STAGES) or []:
        if isinstance(stage, dict):
            queue_stage(ctx, task, "proof:%s" % (stage.get("startedAt"),), stage)


def queue_recorded_stages(ctx, task, key="writer", held=None):
    """Queue again the stages of every outcome `task`'s dispatches under `key`
    already recorded on the task (`held["noted"]`), and the stages its
    hand-out keeps: a note that carried them may have been refused, and a
    stage a write already carried is left out by `stage_args`. `held` is the
    caller's `writer_state` reading when it has one."""
    held = writer_state(ctx, task, key) if held is None else held
    who = "writer" if key == "writer" else "reviewer"
    queue_kept_stages(ctx, task, held)
    for each in held["dispatches"]:
        seen = int(held["noted"].get(str(each["seq"])) or 0)
        for index, run in enumerate(read_sessions(each["record"])[:seen]):
            for source, stage in session_stages(each, dict(run, index=index),
                                                who, index == 0):
                queue_stage(ctx, task, source, stage)


def note_proof_stage(ctx, task):
    """Note the proof stage `red_reading` left on `ctx` on `task`, by the
    `note` verb: a submit holds no lock on the plan, which every
    member of a wave shares, and that verb's write is the locked one. A note
    the verb refuses is said on the did-line, never a stop - timing blocks
    nothing."""
    stage = ctx.pop(PROOF_STAGE, None)
    if stage is None:
        return
    stage = dict(stage, basis=stage["basis"] + SUBMIT_PROOF_BASIS)
    refused = note_task(ctx, task, "the executor's red-first proof ran for %.1f s"
                        % (stage["ms"] / 1000.0,), stage_words(stage))
    if refused is not None:
        ctx["did"].append("timing: proof stage of %s not recorded - the note was "
                          "refused (%s)" % (task["id"], refused))


def stages_carried(ctx, task, closed=False):
    """The call's queue emptied once a write carried it; `closed` drops the
    task's entry whole, since no later write of it will read what was seen."""
    if closed:
        ctx.setdefault(TIMING_KEY, {}).pop(task["id"], None)
    else:
        _timing_of(ctx, task)["pending"] = []


# A recorded length in whole milliseconds, and the whole second some length
# before a stamp: `_task_timing`'s, which builds a recorded run's stages with
# the same two readings.
_length = _timing.whole_ms
_stamp_less = _timing.stamp_less


def wait_stage(since, until, basis):
    """The wait from a hand-out stamped at `since` to the step's own start
    `until`; None when either will not read.

    BOTH ARE WHOLE SECONDS, and a start derived by subtraction (`run_start`)
    is floored, so a step that began in its hand-out's own second can read as
    starting the second before it: that is a wait under a second, written as
    0 with the basis saying so. A start further back than one second is a
    clock that moved, and no wait is written."""
    begin, end = _usage_core.parse_ts(since), _usage_core.parse_ts(until)
    if begin is None or end is None or end < begin - 1:
        return None
    if end < begin:
        return _timing.make_stage("wait", since, 0, basis + "; under a second: "
                                  "the start fell in the hand-out's own second")
    return _timing.make_stage("wait", since, int(round((end - begin) * 1000)), basis)


def session_stages(dispatch, run, kind, first):
    """`[(source, stage)]` for one session outcome read off dispatch
    `dispatch`'s record: the session itself, from the `startedAt` and
    `durationMs` its record carries, and - for the first outcome of that
    dispatch - the wait from its hand-out to the session's start. Nothing for
    a figure the record lacks."""
    record = os.path.basename(dispatch.get("record") or "")
    started, ms = run.get("startedAt"), _length(run.get("durationMs"))
    out = []
    if first and isinstance(started, str):
        out.append(("wait:%s" % (record,), wait_stage(
            dispatch.get("at"), started,
            "hand-out stamped by the drive -> startedAt in session record %s"
            % (record,))))
    if ms is not None and _usage_core.parse_ts(started) is not None:
        number = dispatch.get("round", 0) + 1 if kind == "writer" \
            else dispatch.get("seq", 0) + 1
        out.append(("%s:%s:%s" % (kind, record, run.get("index")),
                    _timing.make_stage(kind, started, ms,
                                       "durationMs in session record %s" % (record,),
                                       round=number)))
    return out


def ledger_unread(exc):
    """Why no row was read when the ledger itself would not read. It names no
    run: the launch's read and its repeat's name two runs of one measurement,
    and an unreadable ledger cannot say they are one, so the line is said once
    for the ledger rather than once for each name. Both places a run is read
    from are named, since the one read covers the ledger and the plan's
    records."""
    return ("the recorded runs - the evidence ledger and the plan's records - "
            "could not be read (%s: %s)" % (type(exc).__name__, exc))


def recorded_runs(ctx):
    """`_evidence_io.read_rows` over the plan the drive was handed - the
    drive's one read of recorded runs: the ledger's rows and the records of
    THAT plan, never of the one the project's config names, which in a
    project holding more than one plan is another plan whose task ids may
    collide with this one's."""
    return _evio.read_rows(ctx["project"], ctx["config"],
                           manifest_path=ctx["manifest"])


def ledger_row(ctx, run_id):
    """`(row, None)` - the recorded run `run_id`, a ledger row or a record -
    or `(None, why)` when the runs will not read or hold no such run, `why`
    naming both places looked (`_evidence_io.run_not_found`)."""
    try:
        read = recorded_runs(ctx)
    except Exception as exc:                                   # noqa: BLE001
        return None, ledger_unread(exc)
    row = _evio.row_by_run(read["rows"], run_id)
    if row is None:
        return None, _evio.run_not_found(ctx["project"], read, ctx["manifest"],
                                         run_id, ctx["config"])
    return row, None


def row_stages(row, kind="gate"):
    """`([(source, stage)], gaps)` for one recorded run - the plan's record of
    it, or a frozen row an earlier release wrote: the run's own length
    under `kind`, and for a gate run the time it spent choosing what to run,
    which ends where the run's own `startedAt` begins. `gaps` says why a
    `kind` stage was not built - a row that repeated another run's verdict,
    named with that run, or a row with no start or no length; a row with no
    `selectionMs` is one from before the key existed, and is no gap."""
    if not isinstance(row, dict) or not row.get("runId"):
        return [], ["the recorded run read names no run id"]
    run_id, started = str(row["runId"]), row.get(_evio.STARTED_KEY)
    if row.get(_evio.VERDICT_SOURCE) == _evio.REUSED:
        # A repeat measured nothing and records no start: a stage needs one
        # (`_task_timing.stage_problems`), and the record's rule is that a
        # missing source is named. `reusedFrom` is the key
        # `_evidence_io.measured_row` reads through to the run it repeats.
        source = (row.get("reusedFrom") or {}).get("runId")
        return [], ["run %s repeated the verdict %s rather than "
                    "measuring it, and records no start of its own"
                    % (run_id, "of run %s" % (source,) if source
                       else "of a run it does not name")]
    stages, gaps = _timing.run_stages(
        run_id, started, row.get("durationMs"), _evio.selection_ms(row),
        "run %s" % (run_id,), kind=kind)
    return [("%s:%s" % (s["kind"], run_id), s) for s in stages], gaps


def run_start(row):
    """When a run began choosing what to run: its `startedAt` less its
    selection, or its `startedAt` when it recorded none."""
    started = (row or {}).get(_evio.STARTED_KEY)
    selection = _evio.selection_ms(row)
    return _stamp_less(started, selection) if selection is not None else started


def queue_row(ctx, task, read, kind="gate", since=None):
    """Queue the stages of the row `read` holds - `(row, why)`, as `ledger_row`
    and `gate_row_read` return it - for `task`, and the wait from a hand-out
    stamped at `since` to the run's start: for a gate run, the moment its
    launch token names (`launch_moment`), so every read of the row times the
    same wait. A row that could not be read, or a stage it lacks a figure for,
    is said (`stage_unread`) rather than dropped in silence.

    A row that repeated another run's verdict measured nothing, so the stage
    is that run's (`_evidence_io.measured_row`), queued under that run's own
    source as every other read of it is, and the did-line says whose it is -
    never that the stage is not recorded while this step records it. A
    repeat whose run the ledger does not hold keeps its own gap.

    A GATE RUN'S OWN STAGES ARE NOT QUEUED HERE. `run-test-gate.py --record`
    appends a task run's gate and selection stage to the task's timing itself,
    in the locked write that records the run (`_evidence_io.write_record`), so
    queueing them too would time the run twice. What is queued for a gate run
    is the wait before it, which only the drive's hand-out stamp can say; a base
    run's stage is the drive's still."""
    row, why = read
    if row is None and why is None:
        return
    if kind == "gate" and why is None:
        since = launch_moment(row)
    measured = repeated_measured(ctx, row) if why is None else None
    repeat = row if measured is not None else None
    row = measured if measured is not None else row
    pairs, gaps = row_stages(row, kind) if why is None else ([], [why])
    if since and pairs:
        pairs = [("wait:%s:%s" % (kind, row.get("runId")), wait_stage(
            since, run_start(row), "hand-out stamped by the drive -> start of "
            "run %s" % (row.get("runId"),)))] + pairs
    said_as, built = kind, pairs
    if kind == "gate":
        # The wait is the one stage of a gate run this queues, so a gap is said
        # as the wait's - and only where a hand-out stamp asked for one.
        pairs = [(s, st) for s, st in pairs if s.startswith("wait:")]
        gaps, said_as = (gaps if since else []), "wait"
    for source, stage in pairs:
        queue_stage(ctx, task, source, stage)
    for gap in gaps:
        stage_unread(ctx, task, said_as, gap)
    own = "%s:%s" % (kind, row.get("runId")) if repeat is not None else None
    # Asked of the stages BUILT, not the ones queued: the measured run's gate
    # stage is on the task's timing whoever appended it - the recorder, for a
    # gate run - so whose it is is still this step's sentence to say.
    if repeat is not None and any(s == own and st is not None for s, st in built):
        timing_said(ctx, task, "repeats", "%s: %s" % (kind, repeat.get("runId")),
                    "timing: %s stage of %s is run %s's - run %s repeated "
                    "that run's verdict rather than measuring it"
                    % (kind, task["id"], row.get("runId"), repeat.get("runId")))


def launch_moment(row):
    """The moment a background gate run's launch token names - the hand-out's
    own stamp, which the token opens with (`launch_token`) - or None for a run
    launched with none."""
    token = str((row or {}).get(_evio.LAUNCH_KEY) or "")
    stamp = token.rsplit("-", 1)[0] if "-" in token else ""
    return stamp if _usage_core.parse_ts(stamp) is not None else None


def repeated_measured(ctx, row):
    """The row that measured the verdict `row` repeated, when `row` is a repeat
    and the ledger holds that run (`_evidence_io.measured_row`); None for a row
    that measured its own verdict, a repeat whose run is gone, and a ledger
    that will not read - each of which keeps the row's own reading."""
    if not isinstance(row, dict) or row.get(_evio.VERDICT_SOURCE) != _evio.REUSED:
        return None
    try:
        rows = recorded_runs(ctx)["rows"]
    except Exception:                                          # noqa: BLE001
        return None
    found = _evio.measured_row(rows, row)
    return found if isinstance(found, dict) and found is not row else None


# --- reading the plan -------------------------------------------------------------
def load_phase(ctx):
    """`(manifest, phase)` read fresh: every verb the driver calls writes."""
    manifest = _mio.load_manifest(ctx["manifest"])
    for phase in manifest.get("phases") or []:
        if isinstance(phase, dict) and phase.get("id") == ctx["phase"]:
            return manifest, phase
    raise ValueError("phase %s is no longer in %s" % (ctx["phase"], ctx["manifest"]))


def _tasks(phase):
    return [t for t in phase.get("tasks") or [] if isinstance(t, dict) and t.get("id")]


def next_task(manifest, phase, red_at_base=None):
    """`(task, how)`: the task the drive is on - the first in progress in id
    order - else the first ready one, which the drive starts, a task fixing a
    suite in `red_at_base` ahead of the rest (`_wave.base_red_first`). One at
    a time: a recorded gate must not run while another executor edits the
    tree."""
    tasks = _tasks(phase)
    running = [t for t in tasks if t.get("status") == "in_progress"]
    if running:
        return running[0], "running"
    ready = set(_status_facts.ready_tasks(manifest))
    waiting = _wave.base_red_first([t for t in tasks if t["id"] in ready],
                                   red_at_base)
    return (waiting[0], "ready") if waiting else (None, None)


def gate_step_names(manifest, phase, task_ids):
    """The gate entries that measure the tasks in `task_ids` (`_mio.gate_entries`,
    each under its own phase), each once in first-seen order - or `phase`'s own
    gate when none of them is in the plan. These are the step names a run of
    those gates records."""
    names, found = [], False
    for each in manifest.get("phases") or []:
        if not isinstance(each, dict):
            continue
        for task in each.get("tasks") or []:
            if isinstance(task, dict) and task.get("id") in task_ids:
                found = True
                names += [e for e in _mio.gate_entries(each, task)[0]
                          if e not in names]
    return names if found else list(_mio.gate_entries(phase)[0])


def red_at_base(ctx, task_ids=(), names=None):
    """`(suites, run_id)` - the suites the newest run that tested HEAD itself
    names as failing, which every task started from HEAD inherits.

    The run is `_evidence_io.base_run`'s: on a clean tree at HEAD, so a task
    gate red on its own uncommitted work never reorders anybody, and by no
    task in `task_ids` - the ones being ordered, none of which may vouch for
    itself. `([], None)` when no such run is recorded or the ledger cannot be
    read, so nothing is reordered on a reading nobody took.

    `names` (`gate_step_names`) are the steps of the gates in question: a run
    of none of them is passed over, and only those steps' suites are read -
    the filter `run-test-gate.base_red` applies to the same question, so a
    newer clean run of another gate cannot answer for this one."""
    head = git_head(ctx)
    if not head:
        return [], None
    try:
        rows = recorded_runs(ctx)["rows"]
    except Exception:                                          # noqa: BLE001
        return [], None
    base = _evio.base_run(rows, head, task_ids, names)
    if base is None:
        return [], None
    steps = [st for st in base.get("steps") or [] if names is None
             or isinstance(st, dict) and st.get("name") in names]
    return _evio.named_failing_suites(steps), base.get("runId")


def base_red_why(ctx, text, manifest, phase, task, reading=None):
    """The clause a gate-red decision adds about the task's base, off the row
    the gate run says it recorded - or off `reading`, a base reading taken
    since (`base_reading_for`): the base run and what it charges to the base,
    and the ready task that fixes a suite red there, to run first. "" when
    there is no base reading. Clipped, because the decision is printed whole
    into the main loop; the gate's own output and the row hold the reading
    unclipped."""
    if reading is None:
        found = _RUN_ID.search(text or "")
        if not found:
            return ""
        try:
            rows = recorded_runs(ctx)["rows"]
        except Exception:                                      # noqa: BLE001
            return ""
        reading = (_evio.row_by_run(rows, found.group(1)) or {}).get(
            _evio.BASE_RED_KEY)
    if not isinstance(reading, dict):
        return ""
    if not reading.get("run"):
        if reading.get("verdict") == "unreadable":
            return "; could not read the ledger"
        # A reading that carries a `head` key holding nothing is a run git
        # named no HEAD for; a row from before the key has no answer either way.
        if "head" in reading and not reading["head"]:
            return "; git named no HEAD for that run"
        return "; no base run recorded"
    clause = ""
    if reading.get("atBase"):
        clause = "; red at base too: %s - run %s" % (
            ", ".join(reading["atBase"]), reading["run"])
    if reading.get("introduced"):
        clause += "; red the task introduced: %s" % (
            ", ".join(reading["introduced"]),)
    ready = set(_status_facts.ready_tasks(manifest))
    fixers = [t["id"] for t in _tasks(phase) if t["id"] in ready
              and t["id"] != task["id"]
              and _wave.fixes_red_at_base(t, reading.get("atBase"))]
    if fixers:
        clause = "; run %s first%s" % (", ".join(fixers), clause)
    return _clip(clause, BASE_CLAUSE_BYTES)


def current_task(ctx, task):
    """`(task, None)` - `task` as the plan holds it NOW - or `(None, why)` when
    the plan cannot be read or no longer holds it. The writer's claim is a
    record on the task that the filing verb writes, so a task dict read before
    a filing does not hold it; every reader of it reads the plan again."""
    try:
        held = _mio.tasks_by_id(_mio.load_manifest(ctx["manifest"])).get(task["id"])
    except Exception as exc:                                   # noqa: BLE001
        return None, ("the plan %s could not be read for %s's writer's claim "
                      "record (%s)" % (ctx["manifest"], task["id"], exc))
    if not isinstance(held, dict):
        return None, "the plan no longer holds %s" % (task["id"],)
    return held, None


def journal_rows(ctx):
    """The project's journal rows a filed return or a reviewer record is held
    to, or None when the journal cannot be read - which a reader then says,
    reading what it holds as it stands, rather than refusing it."""
    try:
        return _journal_io.read_all(ctx["project"], ctx.get("config"))
    except Exception:                                          # noqa: BLE001
        return None


def filed(ctx, task, role):
    """`(body, problem)` of `task`'s `role` return for its current start: the
    executor's is the writer's record on the task as the plan holds it now
    (`current_task`), else a return file filed under the start before the
    record existed (`_fr.executor_return`); the reviewer's is its record on
    the task, else a return file an older plugin filed (`_fr.reviewer_return`,
    which sets a review of an older writer round aside, so None here).
    Each is read against the journal row its filing appended: the drive closes
    a task on what this hands back, so a return edited after it was recorded
    is a problem that stops it. One no row names reads as it stands; the close
    verb is what says so."""
    rows = journal_rows(ctx)
    fresh, why = current_task(ctx, task)
    if why:
        return None, why
    read = _fr.executor_return if role == "executor" else _fr.reviewer_return
    _where, body, problem, _unchecked = read(ctx["evidence"], fresh, rows,
                                             ctx["project"])
    return body, problem


def review_key(ctx, phase, task):
    """`(key, problem)` - `review.perTask` as this task holds it: its own
    recorded value, else its phase's, else the config's now, which is refused
    rather than defaulted when it is outside the vocabulary."""
    key, source = _fr.review_key(task, phase, None)
    if source != "config":
        return key, None
    return _config_rules.review_per_task_mode(ctx["config"])


def signals_fired(executor):
    """The computed signals that call for a per-task reviewer under `signals`,
    as clauses: a red-first proof that did not come back `proved`, and a filed
    return whose gates disagree with the recorded run - which was green, or the
    drive would have stopped at its decision. A gate the return names as
    anything but `pass` is that disagreement; a return naming no gate claims
    nothing to disagree with."""
    fired = []
    red = (executor or {}).get("redFirst") or {}
    if red.get("status") != "proved":
        fired.append("red-first %s" % (red.get("status") or "absent",))
    gates = (executor or {}).get("gates") or {}
    off = sorted(name for name, word in gates.items() if word != "pass")
    if off:
        fired.append("the return's gate(s) %s disagree with the recorded green"
                     % (", ".join(off),))
    return fired


def reviewer_due(key, executor):
    """Whether this task's reviewer is dispatched before its close - the one
    place it is decided. A red-first that did not come back `proved` owes one
    under every key: a gate-only or unprovable task has no failing test that
    read its diff against its text, and the phase review alone reads the whole
    phase at once. Past that, `always` dispatches every task's; `signals` only
    where `signals_fired` names a signal; `phase` none, since the phase review
    answers each task at sign-off."""
    red = (executor or {}).get("redFirst") or {}
    if red.get("status") != "proved":
        return True
    if key == _fr.KEY_PHASE:
        return False
    if key == "signals":
        return bool(signals_fired(executor))
    return True


# --- the steps ---------------------------------------------------------------------
def instruction(kind, lines, signal_fields=None):
    """One print: its kind, its lines, and the fields its `--signal` line is
    built from (`signal_of`)."""
    out = {"kind": kind, "lines": list(lines)}
    if signal_fields is not None:
        out["signal"] = signal_fields
    return out


def warn(ctx, text):
    """Say `text` in this step's did-line and keep it as a warning: a line
    reporting that something did not happen as it should, which `auto` must
    still show at its end when it runs past this step without a model."""
    ctx["did"].append(text)
    ctx.setdefault("warnings", []).append(text)


def did_or_warn(ctx, refused, text):
    """`text` in the did-line, and a warning as well when `refused` holds the
    refusal of a note the step owed."""
    if refused is None:
        ctx["did"].append(text)
    else:
        warn(ctx, text)


def signal_of(step, subject, basis, nxt, prompts=(), subjects=(), runs=(),
              members=(), notes=()):
    """The fields of one signal line: the step (its verb is `SIGNAL_VERBS`'),
    what it is about, the basis, the one command to run next, the prompts a
    dispatch sends, the commands it runs instead (a writer session's), every
    other id `--explain` answers for it, and - a wave's - each member's own
    step, runs and prompts, which is what `auto` reads a wave's members by.
    `notes` are lines `--explain` prints above the runs and the print does
    not carry, each once."""
    return {"step": step, "subject": subject, "basis": basis, "next": nxt,
            "prompts": list(prompts), "subjects": list(subjects),
            "runs": list(runs), "members": list(members),
            "notes": list(notes)}


def drive_target(ctx):
    """What `next` is driving: the one task a task-scoped drive names, else the
    phase."""
    return ctx.get("only") or ctx["phase"]


def explain_command(ctx, subject):
    return "next %s --explain %s" % (drive_target(ctx), subject)


def answer_command(ctx, options, needs):
    return "next %s --signal --answer %s%s" % (
        drive_target(ctx), "|".join(options),
        " --reason (%s)" % ("/".join(needs),) if needs else "")


def dispatch_prompt(ctx, role, node_id, part=None):
    """The prompt an agent is dispatched with: `DISPATCH_PROMPT`, then the id -
    and, for one slice of a phase brief cut at the reader budget, its number."""
    return DISPATCH_PROMPT % {"script": _loader.script_path("drive-phase.py"),
                              "manifest": os.path.abspath(ctx["manifest"]),
                              "project": os.path.abspath(ctx["project"]),
                              "role": role} + node_id + (
        "" if part is None else " --slice %d" % (part,))


def writer_said(ctx, task_id, setting, prompt, argv, resume=None, round_n=0,
                role="writer", step=None):
    """The dispatch of a writer session for `task_id`: the line naming the
    runner, the role, the task, the full model id `setting` names and the basis
    it was read on (`task_writer`, `reviewer_session_setting`) - the key, and
    for an alias the model table's date - and the `run:` line `--explain`
    prints, the `launch` handle `session_command` builds; the print itself
    carries neither the command nor the handle. `resume` is the recorded session a red gate goes back to, in
    round `round_n` - round 0 is a phase review's confirmed findings going
    back to it, which spends no round. `role` `reviewer` is the per-task
    reviewer's session, which is never resumed. `step` `SENDBACK_STEP` is a
    task review's findings going back to it, resumed or fresh, which spends no
    round either."""
    sendback = step == SENDBACK_STEP
    step = step or ("dispatch-reviewer-session" if role == "reviewer"
                    else "resume-writer" if resume else "dispatch-writer")
    model = setting["model"]
    lines = step_text(step, task=task_id, model=model, why=setting["basis"],
                      prompt=prompt, session=resume or "")
    basis = "%s --role %s model=%s%s" % (
        WRITER_RUNNER, role, model, "" if not resume
        else " --resume %s round %d/%d" % (resume[:8], round_n, MAX_RESUME_ROUNDS)
        if round_n else " --resume %s for the %s's findings" % (
            resume[:8], "task review" if sendback else "phase review"))
    command = session_command(ctx, argv)
    return instruction("dispatch", lines, signal_of(
        step, task_id, basis, command, runs=[command],
        notes=[SESSION_BUDGET_RULE]))


# The verb a session's `run:` line names (`session_command`).
LAUNCH_VERB = "launch"


def session_command(ctx, argv):
    """The `run:` line of a session dispatch: `launch` and the absolute path of
    the hand-out `open_dispatch` kept beside the record `argv` names - the
    project's path once, quoted, so the line starts its session from whatever
    directory the main loop's shell stands in (a wave member's tree included)
    with nothing beside the print, and its length is the plugin's path and the
    hand-out's, never the session command's every path. The whole command when
    `argv` names no record."""
    record = _argv_after(argv, "--record")
    if not record:
        return " ".join(shlex.quote(word) for word in argv)
    return " ".join(shlex.quote(word) for word in [
        "python3", _loader.script_path("drive-phase.py"), LAUNCH_VERB,
        os.path.abspath(handout_path(record))])


def run_launch(args, out):
    """Start the command the hand-out `args.handout` keeps, in place of this
    process where the platform has exec, so a background kill reaches the
    session itself. The path a `run:` line prints is absolute and read where it
    names; a relative one is read against the project - `--project-dir`, else
    `CLAUDE_PROJECT_DIR`, else the cwd, as `next` finds it. A hand-out that
    cannot be read, or keeps no command, is a usage refusal naming the path."""
    base = (args.project_dir or os.environ.get("CLAUDE_PROJECT_DIR")
            or os.getcwd())
    path = os.path.normpath(os.path.join(base, args.handout))
    held = read_handout(path)
    argv = (held or {}).get("argv")
    if not (isinstance(argv, list) and argv
            and all(isinstance(w, str) for w in argv)):
        out("%s launch: no dispatch to start at %s - %s" % (
            PREFIX, path, "it does not read as a hand-out" if held is None
            else "it keeps no command"))
        return E_USAGE
    argv = auto_argv(" ".join(shlex.quote(word) for word in argv))
    sys.stdout.flush()
    if os.name == "posix":
        os.execv(argv[0], argv)
    return subprocess.call(argv)


# The one line a wave's dispatch print names its members on, each as its id and
# its role (`wave_role`), once their own dispatch lines would carry the print
# past `INSTRUCTION_BYTES`: those lines are then `--explain`'s, so the print
# stays inside the bound however wide the wave.
WAVE_HEAD = "dispatch wave of %(width)d: %(members)s"
WAVE_MEMBERS_BYTES = 120
# The key a print carries when it left part of itself to `--explain` - a wave's
# members' own lines - so a plain `next` keeps the explanation for it.
DEFERS_TO_EXPLAIN = "defersToExplain"


def wave_role(step):
    """The role a member's step names on the wave's line: `dispatch-writer`
    and `resume-writer` are `writer`, `dispatch-reviewer-session` is
    `reviewer` - the word between the verb and any `-session`."""
    word = str(step or "").split("-", 1)[-1]
    return word[:-len("-session")] if word.endswith("-session") else word


def wave_said(ctx, members):
    """One print of every member dispatch that is due, sent together: each
    member's own dispatch line and the wave's rules while they fit
    `INSTRUCTION_BYTES`, and always for one member, whose line is the one its
    dispatch alone would print; past it, one line naming each member by id and role,
    cut at `WAVE_MEMBERS_BYTES` with the count it left out, and the members'
    own lines become notes `--explain` prints - a print with one line per
    member grows with the wave's width."""
    ids = [m["signal"]["subject"] for m in members]
    subject = ",".join(ids)
    if len(subject.encode("utf-8")) > 60:
        subject = "%s+%d" % (ids[0], len(ids) - 1)
    basis = "wave of %d: %s" % (len(ids), "; ".join(sorted(set(
        m["signal"]["basis"] for m in members))))
    named = []
    for n, member in enumerate(members):
        word = "%s %s" % (ids[n], wave_role(member["signal"].get("step")))
        rest = len(members) - n - 1
        tail = ", +%d more" % (rest,) if rest else ""
        if _width(", ".join(named + [word]) + tail) > WAVE_MEMBERS_BYTES:
            named.append("+%d more" % (len(members) - n,))
            break
        named.append(word)
    # The rules of a member with a process of its own - a session's, a gate's:
    # a run: line to launch in the background - are carried here, each once;
    # an Agent member has no process.
    carried = []
    for member in members:
        if member["signal"].get("runs"):
            carried += [ln for ln in member["lines"][1:] if ln not in carried
                        and ln in STEP_RULES]
    rules = list(STEPS["dispatch-wave"]["rule"]) + carried
    own = [m["lines"][0] for m in members]
    head = [WAVE_HEAD % {"width": len(ids), "members": ", ".join(named)}]
    fits = len(own) == 1 or _width("\n".join(own + rules)) <= INSTRUCTION_BYTES
    notes = ([] if fits else own) + [
        n for m in members for n in m["signal"].get("notes") or []]
    return dict(instruction(
        "dispatch", (own if fits else head) + rules,
        signal_of("dispatch-wave", subject, basis,
                  "one run per member, in one message: brief --role <role> <id>",
                  prompts=[p for m in members for p in m["signal"]["prompts"]],
                  subjects=ids,
                  runs=[r for m in members for r in m["signal"].get("runs") or []],
                  members=[{"step": m["signal"].get("step"),
                            "runs": list(m["signal"].get("runs") or []),
                            "prompts": list(m["signal"].get("prompts") or [])}
                           for m in members],
                  notes=[n for i, n in enumerate(notes) if n not in notes[:i]])),
                **{DEFERS_TO_EXPLAIN: not fits})


def follow_said(ctx, task_id, recipes, tree):
    """The browser recipes a task's gate owes, which the orchestrator runs."""
    lines = [STEPS["follow-browser"]["line"] % {
        "task": task_id, "recipe": recipe, "tree": tree, "phase": ctx["phase"]}
        for recipe in recipes]
    nxt = ("%s in %s, then next %s --signal" % (recipes[0], tree, drive_target(ctx))
           if len(recipes) == 1 else explain_command(ctx, task_id))
    return instruction("follow", lines + list(STEPS["follow-browser"]["rule"]),
                       signal_of("follow-browser", task_id, "browser recipe owed "
                                 "in %s" % (tree,), nxt))


def done_said(ctx, why, next_phase):
    lines = step_text("done", phase=ctx["phase"], why=why)
    if next_phase:
        lines = lines + step_text("done-chain-next", phase=next_phase)
    return instruction("done", lines, signal_of(
        "done", ctx["phase"], why,
        "/clear, then /audit:phase %s" % (next_phase,) if next_phase else "wait"))


def done_task_said(ctx, task_id, why):
    return instruction("done", step_text("done-task", task=task_id, why=why),
                       signal_of("done-task", task_id, why, "wait"))


def stalled_said(ctx, tasks, why):
    """No task is ready: the open tasks' remedies, put to the human."""
    lines = blocked_stop("decide-stalled", tasks, phase=ctx["phase"], why=why)
    remedy = blocked_remedy(tasks)
    return instruction("decide", lines, signal_of(
        "decide-stalled", ctx["phase"], "stalled: %s%s" % (
            why, "; %s" % (remedy[0],) if remedy else ""),
        explain_command(ctx, ctx["phase"])))


def decision(ctx, name, task, why, extra=None):
    """Record `name` as the decision the drive waits on, and its instruction -
    or, for a task decision offering `retry` while the writer setting does
    not read, the stop naming the key, as the preflight says it
    (`writer_preflight`): `retry` re-starts the task through that preflight,
    so a decision offering it would offer an answer `apply_answer` refuses,
    and the offered answer would never leave the decision."""
    problem = writer_setting(ctx["config"])[1] if task else None
    if problem and "retry" in DECISIONS.get(name, ((),))[0]:
        return _stopped(ctx, problem)
    return park(ctx, dict({"decision": name,
                                  "task": task["id"] if task else None,
                                  "start": start_key(task) if task else None,
                                  "why": why}, **(extra or {})))


# --- the drive's record on the phase ---------------------------------------------
# Every stop at a decision and every answer is written on the phase, in its
# shard, through `_evidence_io.write_plan_file` - the one locked save of a plan
# file - with the plan revalidated with the record in place. A record that
# cannot be written raises, and `drive` turns that into a stop.
#
# THE RECORD IS HISTORY, NEVER THE DECISION. No decision is kept as truth: every
# `next` computes the decision again from the plan, git and the records, and
# prints only what it computed (`park`). The stop holds, under `PARKED_FIELD`,
# the identity of the decision it printed - `_decide.IDENTITY`, the decision,
# its task and its start - which is what an answer is given to: the answer is
# applied when the drive computes that same decision again, and said not to be
# when it computes another or none (`answer_meets`). An answer, or a `next` that
# computed no such decision, drops the field: an open stop is one that still
# holds it, and nothing reads it as a decision to print. The record is written
# scrubbed of machine paths (`_manifest_io.scrubbed_plan`), which costs nothing
# here, since nothing the drive sends on is ever taken off it.
DRIVE_KEY = _decide.DRIVE_KEY
PARKED_FIELD = _decide.PARKED_FIELD
# The open-stop reading is shared with `audit-status.py`, which cannot import
# this file, so it lives in `_decide`; the name stays here for the calls below.
open_stop = _decide.open_stop
# The basis is the decision's own sentence, cut so one stop stays a line.
STOP_BASIS_BYTES = 300


def _drive_holder(phase, task_id):
    """`(holder, key, empty, problem)`: where in `phase` a drive-written record
    sits - the phase's `drive` record, or task `task_id`'s session record -
    and the value it starts from when absent; `problem` when no such task."""
    if task_id is None:
        return phase, DRIVE_KEY, {}, None
    tasks = [t for t in phase.get("tasks") or []
             if isinstance(t, dict) and str(t.get("id")) == str(task_id)]
    if not tasks:
        return None, None, None, "no task %s in phase %s" % (task_id, phase.get("id"))
    return tasks[0], SESSIONS_KEY, [], None


def _put_drive(body, sharded, phase_id, change, task_id=None):
    """`write_plan_file`'s change: `(body | None, problem | None, record)` with
    the phase's `drive` record - or task `task_id`'s session record - replaced
    by what `change` makes of a copy of it; no change is no save."""
    phases = [body] if sharded else [
        p for p in (body.get("phases") or [])
        if isinstance(p, dict) and str(p.get("id")) == str(phase_id)]
    if not phases or not isinstance(phases[0], dict):
        return None, "no phase %s in this plan file" % (phase_id,), None
    holder, key, empty, problem = _drive_holder(phases[0], task_id)
    if problem:
        return None, problem + " in this plan file", None
    held = holder.get(key)
    held = held if isinstance(held, type(empty)) else empty
    made = change(json.loads(json.dumps(held)))
    if made == held:
        return None, None, held
    holder[key] = made
    return body, None, made


def _event_ids(ctx, subject):
    """The `ids` of a drive row about `subject`: the phase, and the task when
    the subject is one."""
    ids = {"phaseId": str(ctx["phase"])}
    if subject and str(subject) != str(ctx["phase"]):
        ids["taskId"] = str(subject)
    return ids


def _drive_rows(ctx, before, record, answered, prompts=()):
    """`(action, ids, details)` for what a write of the phase's drive record
    added to its history, `before` the record it replaced. A stop is one that
    is open (holds `PARKED_FIELD`) and differs from the one held, so closing a
    stop appends none. An answer is one this write put there (`answered`), and
    it names the stop `before` held. Neither carries `at`: a row has its `ts`.
    An answer also cites, in `parent`, the owner-prompt row in `prompts`
    (journal rows) that named its word for that stop, or carries `parent` null
    and `basis` saying no owner prompt did - the answer then came from the
    session."""
    rows = []
    stop = record.get("stop")
    if isinstance(stop, dict) and PARKED_FIELD in stop \
            and stop != before.get("stop"):
        rows.append((_journal_io.DRIVE_STOP_ACTION,
                     _event_ids(ctx, stop.get("subject")),
                     {"decision": stop.get("decision"),
                      "subject": stop.get("subject"),
                      "options": stop.get("options"),
                      "basis": stop.get("basis")}))
    answer = record.get("answer")
    if answered and isinstance(answer, dict):
        asked = before.get("stop")
        asked = asked if isinstance(asked, dict) else {}
        rows.append((_journal_io.DRIVE_ANSWER_ACTION,
                     _event_ids(ctx, asked.get("subject")),
                     dict({"word": answer.get("word"),
                           "reason": answer.get("reason"),
                           "decision": asked.get("decision"),
                           "subject": asked.get("subject")},
                          **_owner_cite(ctx, asked, answer.get("word"),
                                        prompts))))
    return rows


def _owner_cite(ctx, asked, word, prompts):
    """`{"parent": <row>}` naming the owner-prompt row that typed `word` for
    the stop `asked`, or `{"parent": None, "basis": <why>}` when no row in
    `prompts` did - read by the hooks' own matcher
    (`_config.owner_prompt_row`), the one reader of the rows the prompt hook
    writes."""
    hc = _loader.load_hooks_config(modname="audit__config")
    ref = hc.owner_prompt_row(prompts, ctx["phase"], asked, word)
    if ref:
        return {"parent": ref}
    return {"parent": None, "basis": hc.OWNER_PROMPT_NONE}


def _journal_drive(ctx, rows):
    """Append `rows`, each with the actor `append_event` derives. The record is
    already written, so a row that is not appended is warned of, never raised;
    a journal switched off writes none and says nothing."""
    config = ctx.get("config")
    if config is None:
        config = _journal_io.load_config(ctx["project"])
    if not _journal_io.enabled(config):
        return
    for action, ids, details in rows:
        path, why = _journal_io.append_event(ctx["project"], action, ids,
                                             details, config=config)
        if not path:
            warn(ctx, "%s on phase %s is not in the journal: %s"
                 % (action, ctx["phase"], why))


def write_drive_record(ctx, change, what, task_id=None):
    """Put what `change(record)` makes of phase `ctx["phase"]`'s `drive` record
    - or, given `task_id`, of that task's session record (`SESSIONS_KEY`) - on
    the phase, in the file that holds it, under the plan-file lock, scrubbed of
    machine paths and revalidated; raise ValueError naming `what` when it was
    not written. A new stop or answer in the phase's record is appended to the
    journal as well (`_drive_rows`): the record keeps only the newest of each,
    and every caller writes through here. Returns the record as written."""
    try:
        path, sharded = _evio._phase_file(ctx["manifest"], ctx["phase"])
    except (OSError, ValueError) as exc:
        raise ValueError("the plan %s could not be read, so %s was not written "
                         "on phase %s (%s)" % (ctx["manifest"], what,
                                               ctx["phase"], exc))
    if not path or not os.path.exists(path):
        raise ValueError("no file holds phase %s, so %s was not written on it"
                         % (ctx["phase"], what))
    validator = _rules.bound_validator()
    key = DRIVE_KEY if task_id is None else SESSIONS_KEY
    # The record as the lock found it, and whether `change` put an answer
    # there. The latter is read by identity, not equality: the same word and
    # reason given within one stamp compare equal to the answer before them.
    seen = {"before": {}, "answered": False}

    def scrubbed(held):
        if task_id is None:
            seen["before"] = json.loads(json.dumps(held))
            earlier = held.get("answer")
        made = change(held)
        if task_id is None:
            seen["answered"] = made.get("answer") is not earlier
        return _mio.scrubbed_plan(path, {key: made})[key]

    def checked(body):
        new, problem, record = _put_drive(body, sharded, ctx["phase"], scrubbed,
                                          task_id)
        if new is None or problem:
            return new, problem, record

        def put(plan):
            held = [p for p in plan.get("phases") or []
                    if isinstance(p, dict) and str(p.get("id")) == str(ctx["phase"])]
            if not held:
                return "no phase %s in the assembled plan" % (ctx["phase"],)
            holder, _key, _empty, missing = _drive_holder(held[0], task_id)
            if missing:
                return missing + " in the assembled plan"
            holder[key] = record
            return None
        refused = (_evio.added_findings(ctx["manifest"], put, validator,
                                        _rules.SCHEMA_CODE_PREFIX)
                   if not validator.unreadable else "; ".join(
                       str(u) for u in validator.unreadable))
        if refused:
            return None, "the plan with it would not validate (%s)" % (refused,), None
        return new, None, record
    got = _evio.write_plan_file(
        ctx["project"], path, checked,
        "recording %s on phase %s" % (what, ctx["phase"]),
        outcome="%s was not written on the phase" % (what,),
        repair="run next again once the plan lock is free")
    if got["reason"]:
        raise ValueError("%s could not be written on phase %s: %s"
                         % (what, ctx["phase"], got["reason"]))
    if got["releaseRefused"]:
        warn(ctx, "%s written on phase %s: %s" % (what, ctx["phase"],
                                                   got["releaseRefused"]))
    if task_id is None:
        prompts = (_journal_io.read_all(ctx["project"])
                   if seen["answered"] else ())
        _journal_drive(ctx, _drive_rows(ctx, seen["before"], got["answer"],
                                        seen["answered"], prompts))
    return got["answer"]


# --- what the drive records on the phase, beside its stop ---------------------------
# A PHASE-LEVEL FACT NO VERB RECORDS IS RECORDED ON THE PHASE, in its `drive`
# record beside the stop, through `write_drive_record`: the wave in flight
# (`WAVE_FIELD` - its id, base, members, width, the members it holds a tree for,
# the ones retired and the record paths its refresh named) and how many waves the
# phase opened (`WAVES_FIELD`), and what sign-off holds between two `next` calls
# (`SIGNOFF_FIELD`): the head the phase review was dispatched at
# (`REVIEW_HEAD_FIELD`) and the head whose findings the plan records
# (`FINDINGS_AT_FIELD`), the green gate run it may reuse, the lint probe's word,
# and each answer a human gave there - the reviewer answers they accepted
# included (`_fr.SETTLED_FIELD`), which the sign-off verb and the landing read
# from the same record. So deleting the state directory between two calls
# loses none of them. The sign-off verb spends the record when it records the verdict, all of
# it but what the landing reads (`_fr.LANDING_FIELDS`); the landing spends the
# rest, and so does `finish` once the drive is through with the phase, a wave
# left behind with it. Every other phase-level fact is derived where it is read:
# the review rounds from the filed phase returns, a finding's validation verdict
# from the validation session's hand-out, the notes the sort makes from that
# verdict, and the cap's note from the notes the task already carries.
WAVE_FIELD = "wave"
WAVES_FIELD = "waves"
SIGNOFF_FIELD = _fr.SIGNOFF_FIELD
REVIEW_HEAD_FIELD = _fr.REVIEW_HEAD_FIELD
FINDINGS_AT_FIELD = "findingsAt"


def _record_part(record, field):
    """The dict `record` holds under `field`, `{}` when none."""
    held = record.get(field) if isinstance(record, dict) else None
    return held if isinstance(held, dict) else {}


def drive_held(ctx):
    """The phase's `drive` record as the plan holds it now, `{}` when none."""
    return _record_part(load_phase(ctx)[1], DRIVE_KEY)


def drive_wave(phase):
    """The wave `phase`'s `drive` record holds in flight, `{}` when none."""
    return _record_part(phase.get(DRIVE_KEY), WAVE_FIELD)


def held_wave(ctx):
    """The wave in flight as the plan holds it now."""
    return _record_part(drive_held(ctx), WAVE_FIELD)


def put_wave(ctx, wave, what, opened=None):
    """Record `wave` as the wave in flight - none when it is empty - and, given
    `opened`, the count of waves the phase opened."""
    def change(record):
        made = dict(record)
        made.pop(WAVE_FIELD, None)
        if wave:
            made[WAVE_FIELD] = wave
        if opened is not None:
            made[WAVES_FIELD] = opened
        return made
    write_drive_record(ctx, change, what)


def signoff_held(ctx):
    """What sign-off holds on the phase as the plan holds it now."""
    return _record_part(drive_held(ctx), SIGNOFF_FIELD)


def hold_signoff(ctx, what, **fields):
    """Put `fields` in the phase's sign-off record, a value of None taking its
    field away."""
    def change(record):
        held = record.get(SIGNOFF_FIELD)
        held = dict(held) if isinstance(held, dict) else {}
        held.update(fields)
        held = dict((k, v) for k, v in held.items() if v is not None)
        made = dict(record)
        made.pop(SIGNOFF_FIELD, None)
        if held:
            made[SIGNOFF_FIELD] = held
        return made
    write_drive_record(ctx, change, what)


def spend_drive_record(ctx):
    """The drive is through with the phase: what sign-off held and any wave
    left are taken off its `drive` record, so the next cycle - a review run
    again, a landing asked again after a `leave` - asks each question afresh.
    No write when neither is there."""
    def change(record):
        return dict((k, v) for k, v in record.items()
                    if k not in (SIGNOFF_FIELD, WAVE_FIELD))
    write_drive_record(ctx, change, "the sign-off record spent")


def decision_identity(pending):
    """What of `pending` an answer is given to: `_decide.IDENTITY`, and nothing
    the decision says - its words are computed again with it."""
    return dict((k, pending.get(k)) for k in _decide.IDENTITY)


def stop_record(ctx, pending, rendered):
    """The `stop` a decision writes: when, which decision, about what, the
    sentence it stands on - its `STOP_BASIS` when it carries words the plan
    may not keep, else its `why`, else its own first line - the answers it
    takes now, and the identity an answer to it is given to
    (`decision_identity`)."""
    basis = " ".join(str(pending.get(STOP_BASIS) or pending.get("why")
                         or "").split()) \
        or " ".join(((rendered or {}).get("lines") or [""])[0].split())
    return {"at": _utc_stamp(), "decision": pending["decision"],
            "subject": pending.get("task") or ctx["phase"],
            "basis": _clip(basis, STOP_BASIS_BYTES),
            "options": list(answers_open(decision_mark(ctx, pending), pending)),
            PARKED_FIELD: decision_identity(pending)}


def kept_stop(held, stop):
    """`stop`, dated when the drive first stopped at that decision: a stop
    `held` already records for the same decision keeps its `at`, so the same
    decision computed again over the same facts leaves the record as it was
    and costs no write."""
    if isinstance(held, dict) and held.get("at") \
            and _decide.same_decision(held.get(PARKED_FIELD), stop[PARKED_FIELD]):
        return dict(stop, at=held["at"])
    return stop


class AnswerMet(BaseException):
    """The decision the drive just computed is the one this `next`'s answer
    was given to (`answer_meets`). Raised at the point the decision comes
    out, wherever in a step that is, and caught in `drive_locked`, which
    applies the answer to it. A BaseException, so no `except Exception` a step
    takes on the way can read it as a failure of its own."""

    def __init__(self, pending):
        BaseException.__init__(self, pending.get("decision"))
        self.pending = pending


# The answer a `next` carries, while the drive computes the decision it was
# given to: `{word, asked, spent}`, `asked` the open stop's identity.
ANSWER_GIVEN = "answerGiven"
# Set while one wave member is stepped: its decision is computed and held, by
# member, under `MEMBER_DECISIONS` for the rest of the walk, which prints the
# first one once nothing else is due (`walk_wave`).
MEMBER_STEP = "memberStep"
MEMBER_DECISIONS = "memberDecisions"
# The failing steps a `rerun` answered this call reaches, for a wave member
# red on one of them too: its gate is measured again in the same call
# (`rerun_along`, asked by `gate_step` before a red is decided on).
RERUN_ALONG = "rerunAlong"
# The identity of the decision this `next` printed, which `set_aside_unmet`
# leaves open on the phase.
PRINTED_DECISION = "printedDecision"


def answer_meets(ctx, pending):
    """Whether this `next`'s answer is the answer to `pending`, the decision
    the drive just computed. Asked once, at the first decision computed - the
    one the drive would print - and spent there: an answer given to another
    decision is not applied, and a did-line says so."""
    given = ctx.get(ANSWER_GIVEN)
    if not given or given.get("spent"):
        return False
    given["spent"] = True
    arm = _decide.decide({"point": "answer", "computed": pending,
                          "answered": given["asked"]})["arm"]
    if arm == "apply":
        return True
    ctx["did"].append(answer_not_applied(given, pending))
    return False


def answer_not_applied(given, pending=None):
    """The did-line of an answer the decision it was given to no longer meets:
    `pending` is the decision computed instead, None when none was."""
    asked = given["asked"]
    named = "%s on %s" % (asked.get("decision"), asked.get("task") or "the phase")
    now = ""
    if pending:
        computed = "%s on %s" % (pending["decision"],
                                 pending.get("task") or "the phase")
        now = ("; it comes out again over what changed" if computed == named
               else "; %s comes out now" % (computed,))
    return "--answer %s not applied: the %s it was given to no longer comes " \
        "out%s" % (given["word"], named, now)


def park(ctx, pending):
    """Print `pending`, the decision the drive just computed, and record it on
    the phase as the stop an answer is given to - or apply this `next`'s
    answer to it (`answer_meets`, raising `AnswerMet`). While a wave member is
    stepped, the decision is held for the walk instead and nothing is written.

    NEVER None. Every caller of a decision reads None as "nothing is asked, go
    on" - `gate_step` as a green gate, `integrate_member` as an integration
    that may close - so a decision that came out is always an instruction. A
    decision that should not stand is not computed: what would make it stale
    is measured before it is decided on (`rerun_along`)."""
    if answer_meets(ctx, pending):
        raise AnswerMet(pending)
    member = ctx.get(MEMBER_STEP)
    if member is not None:
        ctx.setdefault(MEMBER_DECISIONS, {})[member] = pending
        return render_decision(ctx, pending)
    rendered = render_decision(ctx, pending)
    stop = stop_record(ctx, pending, rendered)
    write_drive_record(ctx, lambda held: dict(held, stop=kept_stop(
        held.get("stop"), stop)), "the %s stop" % (pending["decision"],))
    ctx[PRINTED_DECISION] = decision_identity(pending)
    return rendered


def unpark(ctx, answer=None, reason=None):
    """The open stop is over: answered with `answer` (and `reason`), which is
    written on the phase beside the stop, or set aside when `answer` is None.
    The stop keeps its account and loses the identity it held."""
    def change(held):
        stop = held.get("stop")
        if isinstance(stop, dict) and PARKED_FIELD in stop:
            held["stop"] = dict((k, v) for k, v in stop.items() if k != PARKED_FIELD)
        if answer is not None:
            held["answer"] = {"word": answer, "reason": (reason or "").strip(),
                              "at": _utc_stamp()}
        return held
    write_drive_record(ctx, change, "the answer %s" % (answer,) if answer
                       else "the decision set aside")


# Why a `no-executor-return` over a session whose hand-out and record are gone
# is asked: the decision's line says this instead of "filed no return".
SESSION_RECORD_LOST = ("the writer session's record was lost - its hand-out and "
                       "record under the state directory are gone, so whether "
                       "it ran and what it returned cannot be read")


# Why a `no-executor-return` over a member whose tree went before its return
# was filed is asked (`tree_lost`): its work was carried nowhere.
TREE_LOST = ("the tree of %s was lost before the writer session's return was "
             "filed, and its work was carried nowhere, so it cannot be recovered")


def session_no_return_rule(pending):
    """The rule lines of a `no-executor-return` whose executor was a headless
    writer session: there is no agent id to message, so the line says what
    is on offer instead - the recorded session resumed, or a fresh start;
    for a session whose record was lost (`no_return_facts`), that it is not
    known to have filed nothing."""
    if pending.get("treeLost"):
        return ["No tree is cut and no claim filed over one the writer did not "
                "write. retry starts a fresh writer session in a new tree and "
                "spends an attempt; block keeps the task."]
    if pending.get("lost"):
        return ["The executor was a writer session, not an Agent, and nothing "
                "says it filed nothing: its record went with the state "
                "directory. retry dispatches a fresh writer session "
                "and spends an attempt, leaving the edits in the tree as they "
                "are; block keeps the task."]
    if pending.get("session"):
        return ["The executor was a writer session, not an Agent: resume sends "
                "the recorded session %s a round (it spends no attempt); retry "
                "spends an attempt and recuts work that may be finished." % (
                    str(pending["session"])[:8],)]
    return ["The executor was a writer session, not an Agent, and no session of "
            "this start recorded a result to resume: retry starts it afresh and "
            "spends an attempt, leaving the edits it made in the tree; block "
            "keeps the task."]


def render_decision(ctx, pending):
    """The instruction for `pending`, offering what is open now
    (`answers_open`) against the base mark of the start it was asked for
    (`decision_mark`). With no mark, a decision that stands on one fails
    closed."""
    name = pending["decision"]
    if name == "triage":
        return render_triage(ctx, pending)
    if name == "round-cap":
        return render_round_cap(ctx, pending)
    every, needs = DECISIONS[name]
    held = decision_mark(ctx, pending)
    # An answer the drive would refuse is not offered; the refusal stays, since
    # a decision printed earlier can be answered after its mark moved.
    options = answers_open(held, pending)
    needs = tuple(n for n in needs if n in options)
    lines = step_text("decide-%s" % (name,), task=pending.get("task"),
                      phase=ctx["phase"], why=pending.get("why") or "",
                      run=verdict_said(pending))
    if name == "no-executor-return" and pending.get("kind") == "session":
        head = (["decide no-executor-return %s: %s" % (pending.get("task"),
                                                       pending.get("why"))]
                if pending.get("lost") else lines[:1])
        lines = head + session_no_return_rule(pending)
    held_back = [o for o in every if base_refused(held, pending, o)]
    if held_back:
        lines.append(BASE_HELD_LINE % ", ".join(held_back))
    if options:
        lines.append(ANSWER_LINE % {
            "phase": ctx["phase"], "options": "|".join(options),
            "reason": (" (%s needs --reason)" % ("/".join(needs),)) if needs else ""})
    subject = pending.get("task") or ctx["phase"]
    return instruction("decide", lines, signal_of(
        "decide-%s" % (name,), subject, "%s: %s" % (name, pending.get("why") or ""),
        answer_command(ctx, options, needs) if options
        else explain_command(ctx, subject)))


# Words that make a gate entry a test run, for the entries `entry_collector` cannot
# classify. A tuple matches as a contiguous run of words' basenames; a bare word
# matches a command's basename (`./node_modules/.bin/mocha`). Everything else in a
# gate - validate, lint, report, screenshots - runs no suite and cannot be the one
# that collects a path no known runner takes.
#
# The browser runner is one of them, and more: it takes the languages vitest
# takes, and its config (`testDir`, `testMatch`) is not read here, so a spec
# vitest leaves out may be its. Only its `test` subcommand runs tests -
# `playwright install` does not.
PLAYWRIGHT_TOKEN = ("playwright", "test")
TEST_RUNNER_TOKENS = (("-m", "unittest"), ("-m", "pytest"), ("node", "--test"),
                      PLAYWRIGHT_TOKEN,
                      "mocha", "tap", "ava", "jasmine", "karma")


def _bases(command):
    """`(words, basenames)` of a gate entry, quotes stripped."""
    words = [w.strip("\"'") for w in str(command or "").split()]
    return words, [w.rsplit("/", 1)[-1] for w in words]


def _carries(base, token):
    """Whether the basenames `base` hold `token`: a tuple as a contiguous run,
    a bare word anywhere."""
    if isinstance(token, tuple):
        return any(tuple(base[i:i + len(token)]) == token
                   for i in range(len(base)))
    return token in base


def can_run_tests(command):
    """Whether an unclassified gate entry could run tests: it carries a known
    test-runner token, or names a suite FILE (a word whose last segment has an
    extension and reads as a suite - a directory such as `tests`
    handed to a linter is not one)."""
    words, base = _bases(command)
    if any(_carries(base, token) for token in TEST_RUNNER_TOKENS):
        return True
    return any("." in b and _phases.is_suite_path(w) for w, b in zip(words, base))


def runs_playwright(command):
    """Whether a gate entry runs the browser runner's tests."""
    return _carries(_bases(command)[1], PLAYWRIGHT_TOKEN)


def _playwright_language(path):
    """Whether `path` is in a language the browser runner reads - the one
    vitest and jest read (`_runner_collects.JS_EXTENSIONS`)."""
    name = str(path or "").replace("\\", "/").rsplit("/", 1)[-1]
    return "." in name and name.rpartition(".")[2] in _runner_collects.JS_EXTENSIONS


def scope_gap(ctx, task):
    """The task-start preflight: ask the runner of the task's gate whether it
    collects each declared `tests.add` path. A definite NOT_COLLECTED is the
    `scope-gap` decision, unless the task already declares the runner config
    (a widen was answered); COULD_NOT_TELL prints one line and the start goes
    on. None, or the result to return before any start."""
    manifest, phase = load_phase(ctx)
    task = _mio.tasks_by_id(manifest).get(task["id"]) or task
    tests = task.get("tests") if isinstance(task.get("tests"), dict) else {}
    paths = [p for p in (_phases.tests_add_path(e) for e in tests.get("add") or []
                         if isinstance(e, str)) if p and _phases.is_suite_path(p)]
    build = (manifest.get("meta") or {}).get("buildCommands")
    build = build if isinstance(build, dict) else {}
    entries, _source = _mio.gate_entries(phase, task)
    runners = []
    unclassified = []
    for entry in entries:
        runner = _gate_derive.entry_collector(build.get(entry, entry))
        if runner is None:
            if can_run_tests(build.get(entry, entry)):
                unclassified.append(entry)
        elif runner not in runners:
            runners.append(runner)
    for path in paths:
        if not runners:
            continue
        takers = _runner_collects.runners_taking(path, runners)
        if not takers and unclassified:
            # The runners this reading knows are not the gate's whole set: an
            # entry it cannot classify (`node --test`, `python3 -m unittest`) may
            # be the one that runs this suite, so "no runner takes it" is not
            # known - say so once and let the start go on.
            warn(ctx, "could not tell whether the gate runs %s: no known "
                              "runner (%s) takes it and the entry %s is not one "
                              "this reading classifies" % (
                                  path, ", ".join(runners), _clip(unclassified[0], 60)))
            continue
        if not takers:
            # The gate names runners and none of them reads this path's language.
            return E_OK, decision(
                ctx, "scope-gap", task,
                "no runner in this gate takes %s (the gate runs %s); no runner "
                "config file exists to widen" % (path, ", ".join(runners)),
                extra={"config": None})
        answers = [(r, _runner_collects.collects(path, r, ctx["project"]))
                   for r in takers]
        if any(a["answer"] == _runner_collects.COLLECTED for _r, a in answers):
            continue
        if any(a["answer"] == _runner_collects.COULD_NOT_TELL for _r, a in answers):
            warn(ctx, "could not tell whether %s collects %s: %s" % (
                answers[0][0], path, _clip(answers[0][1]["basis"], 100)))
            continue
        runner, got = answers[0]
        browser = [e for e in unclassified if runs_playwright(build.get(e, e))]
        if browser and _playwright_language(path):
            # A definite no from the runners this reading knows, beside a
            # browser runner whose config it does not read: the spec may be
            # that runner's, so the gate's answer is not known.
            warn(ctx, "could not tell whether the gate runs %s: %s does "
                              "not collect it, and the entry %s runs playwright, "
                              "whose config this reading does not read" % (
                                  path, runner, _clip(browser[0], 60)))
            continue
        found = _scope_companions.derive(
            {"tests": [path], "runner": runner, "files": task.get("files") or []},
            ctx["project"])["companions"]
        config = found[0]["path"] if found else None
        if config is None and any(
                f == c for f in task.get("files") or []
                for c in _scope_companions_configs(runner)):
            continue
        why = "%s does not collect %s (%s); %s" % (
            runner, path, _clip(got["basis"], 100),
            "widen adds %s" % (config,) if config
            else "no runner config file exists to widen")
        return E_OK, decision(ctx, "scope-gap", task, why,
                              extra={"config": config})
    return None


def _scope_companions_configs(runner):
    """The file names a runner reads its configuration from."""
    return {"vitest": _runner_collects.VITEST_CONFIGS + _runner_collects.VITE_CONFIGS,
            "jest": _runner_collects.JEST_CONFIGS,
            "pytest": _runner_collects.PYTEST_CONFIG_FILES}.get(runner, ())


def settle_stale_gate(ctx, task):
    """Settle `task`'s gate when the plan itself calls it stale, before the
    task starts: `audit-task.py settle`, the one writer of a derived value,
    rewrites the phase's wide gate a task stored before the project recorded
    how to run a subset (`_phases.stale_spelled_gates` names which tasks), under
    the verb's own lock and revalidation. `--task` scopes the call to this task:
    the verb then writes this task's phase shard alone, where a call over the
    whole plan rewrote every other phase's stale gate in this tree with a
    did-line naming only this task. Asked of the task about to start,
    because a started task keeps the gate its attempt is graded against - a
    settle after the start is a settle of nothing - and so a task with an
    attempt is never named.

    A SETTLE THE VERB REFUSES IS SAID, NOT HIDDEN, AND NEVER STOPS THE START:
    the task then starts with the wide gate it holds, which measures more than
    it needs and never less, and the start verb judges the plan as it always
    did. The words the verb gave go in the warning whole."""
    manifest, _phase = load_phase(ctx)
    lead = "task %s: " % (task["id"],)
    if not any(str(f).startswith(lead)
               for f in _phases.stale_spelled_gates(manifest)):
        return
    before = _mio.tasks_by_id(manifest).get(task["id"], {}).get("tests") or {}
    code, out, err = run_verb(ctx, "audit-task.py", [
        "settle", ctx["manifest"], "--task", task["id"],
        "--project-dir", ctx["project"]])
    if code != 0:
        warn(ctx, "%s's gate was not settled to the narrow one before its "
                  "start: audit-task.py settle refused (exit %d): %s" % (
                      task["id"], code, _clip(" ".join((out + err).split()), 160)))
        return
    after = _mio.tasks_by_id(load_phase(ctx)[0]).get(task["id"], {}).get(
        "tests") or {}
    if after.get("gate") == before.get("gate"):
        ctx["did"].append("%s's gate did not move: audit-task.py settle exited 0 "
                          "and the task still holds %s"
                          % (task["id"], before.get("gate")))
        return
    ctx["did"].append("%s's stale wide gate settled before its start: %s -> %s"
                      % (task["id"], before.get("gate"), after.get("gate")))


def start_task(ctx, task):
    """Start (or re-start) `task` through the verb; None, or the stop - the
    writer preflight's first (`writer_preflight`), so a task whose writer could
    not run is never started and spends no attempt."""
    stop = writer_preflight(ctx, task)
    if stop is not None:
        return stop
    settle_stale_gate(ctx, task)
    _out, stop = _verb_or_stop(ctx, "audit-task.py", _task_args(ctx, "start", task["id"]))
    if stop is None:
        ctx["did"].append("%s %s" % (STARTED, task["id"]))
    return stop


def dispatch(ctx, phase, task, role, tree=None):
    """Write `role`'s brief through `audit-lookup.py` and hand back the dispatch:
    for the executor under `executor.writerModel`, the writer session's, run in
    `tree` when the task has one of its own - and never into a tree a move's
    copy stands beside (`unsettled_stop`): an agent's edits there are what the
    next move reads as newer work and holds the tree over."""
    stop = unsettled_stop(ctx, task, tree)
    if stop is not None:
        return stop
    session, problem = task_writer(ctx, task) if role in (
        "executor", "reviewer") else (None, None)
    if problem or not session:
        return _stopped(ctx, problem or NO_SESSION_STOP % (task["id"],))
    writer = session if role == "executor" else None
    # A reviewer here is always a session, which files nothing: its brief is
    # written without the return section an Agent reviewer's keeps.
    out, stop = _verb_or_stop(ctx, "audit-lookup.py", [
        ctx["manifest"], "brief", task["id"], "--role",
        "writer" if writer else role, "--project", ctx["project"]]
        + ([] if writer else ["--session"]))
    if stop is not None:
        return stop
    found = re.search(r"written: (.+)$", out.strip())
    if not found:
        return relay_refusal(ctx, "audit-lookup.py", 0,
                             "%s\n(the driver found no `written:` path in this)"
                             % (out,))
    # The hand-out note is this step's one write of the task, so it carries
    # every stage the step queued before it - a background gate's wait read
    # just before a reviewer is handed out, say - which no later step reads
    # again once the green it was read from holds.
    if role == "executor":
        refused = note_task(ctx, task, stop_note_text(
            task, role, "session" if writer else "agent"), stage_args(ctx, task))
        if refused is not None:
            return _stopped(ctx, "the hand-out of %s's brief could not be "
                            "recorded on the task (%s), and without it a resume "
                            "cannot tell the executor was handed anything; "
                            "nothing was dispatched" % (task["id"], refused))
    else:
        refused = note_task(ctx, task, REVIEW_NOTE % (
            "session" if session else "agent", task.get("startedAt"),
            json.dumps(round_now(ctx, task)[_fr.VERDICT_CLAIM_FIELD],
                       sort_keys=True, separators=(",", ":"))),
            stage_args(ctx, task))
        if refused is not None:
            return _stopped(ctx, "the hand-out of %s's reviewer brief could not "
                            "be recorded on the task (%s), and without it the "
                            "next step cannot tell the reviewer was handed "
                            "anything; nothing was dispatched"
                            % (task["id"], refused))
    stages_carried(ctx, task)
    brief = project_relative(ctx, found.group(1).strip())
    fix, spent, why_fix = (standing_review_fix(ctx, task) if writer
                           else (None, None, None))
    if why_fix is not None:
        return _stopped(ctx, "%s, so whether %s's writer takes a phase review's "
                        "findings is not known" % (why_fix, task["id"]))
    if spent:
        ctx["did"].append(_clip(spent, 160))
    if fix is not None:
        return review_fix_dispatch(ctx, phase, task, writer, os.path.abspath(
            os.path.join(ctx["project"], found.group(1).strip())), fix, tree)
    if writer:
        prompt = os.path.abspath(os.path.join(ctx["project"], found.group(1).strip()))
        _record, argv = open_dispatch(ctx, task, 0, lambda record: writer_argv(
            ctx, task, writer, prompt, record, tree), tree)
        return writer_said(ctx, task["id"], writer, brief, argv)
    return reviewer_dispatch(ctx, phase, task, session, brief, tree)


# --- the writer's session ----------------------------------------------------------
def writer_setting(config):
    """`(setting, problem)` - `_config_rules.writer_session_setting`, the one
    reading of `executor.writerModel` and `executor.writerBudgetUsd`."""
    return _config_rules.writer_session_setting(config)


def task_writer(ctx, task):
    """`(writer, problem)`: the writer setting with the model `task`'s writer
    runs on and the basis it was read on - `executor.writerModel` when set,
    else the task's own `model` through the shipped model table
    (`_config_rules.writer_model`). `(None, problem)` for a setting or a model
    that does not read; `(None, None)` only where no setting is given at all."""
    setting, problem = writer_setting(ctx["config"])
    if problem or not setting:
        return None, problem
    held = _mio.tasks_by_id(load_phase(ctx)[0]).get(task["id"]) or task
    model, basis, problem = _config_rules.writer_model(setting, held.get("model"))
    if problem:
        return None, "%s's writer has no model to run on: %s" % (task["id"], problem)
    return dict(setting, model=model, basis=basis), None


def preflight_problem(ctx, task):
    """What keeps `task`'s run from having every session it will need, or None:
    its writer (`task_writer` - no `executor.writerBudgetUsd`, a writer model
    that is no full id, a task model the model table lacks), its per-task
    reviewer and the phase reviewer (`reviewer_session_setting` - a
    `review.model` the table lacks, or none with no writer model at phase
    scope). Asked before the task starts, because the reviewers are otherwise
    only read after the writer has spent."""
    writer, problem = task_writer(ctx, task)
    if problem or not writer:
        return problem
    phase = load_phase(ctx)[1]
    for session in (writer, writer_setting(ctx["config"])[0]):
        _setting, problem = reviewer_session_setting(phase, session)
        if problem:
            return problem
    return None


def writer_preflight(ctx, task):
    """THE PREFLIGHT, asked before a task starts: None when every session its
    run will need could run, else the stop naming what keeps one from running
    (`preflight_problem`)."""
    problem = preflight_problem(ctx, task)
    return _stopped(ctx, problem) if problem else None


def sessions_dir(ctx):
    """Where the runner keeps each session's stream, under `stateDir`."""
    return os.path.join(ctx["stateDir"], "sessions")


def session_record(ctx, task, seq, role="writer"):
    """The file the runner appends its outcome to for dispatch `seq` of `task`'s
    current start - one per dispatch, so a brief issued again or a resume never
    shares a file with the dispatch before it. A reviewer's carries its role,
    so it never shares one with a writer's of the same sequence."""
    return os.path.join(sessions_dir(ctx), "drive", "%s.%s.%s%d.jsonl" % (
        re.sub(r"[^A-Za-z0-9._-]", "_", task["id"]), start_key(task),
        "" if role == "writer" else role + ".", seq))


def session_skills(ctx, task, phase_review=False):
    """The skills `task`'s session starts with: `_areas.resolve_skills` over the
    plan as it stands now - the one resolver, so the writer, the reviewer and the
    executor subagent are given the same names. A session reviewing at phase
    scope (`phase_review`) also starts with the review skill
    `_areas.resolve_review_skill` resolves, the one the phase brief names, when
    the session runner can find it (`runner_review_skill`); a per-task reviewer
    never does, since `mode: task` takes no review skill."""
    manifest, phase = load_phase(ctx)
    skills = _areas.resolve_skills(manifest, phase, task)
    if not phase_review:
        return skills
    review, _left_out = runner_review_skill(ctx, manifest, phase)
    return skills + [review] if review and review not in skills else skills


def runner_review_skill(ctx, manifest, phase, who="validation session"):
    """`(skill, left_out)`: the review skill `phase` resolves when the session
    runner would find it in the project, else `(None, why)` - one line naming
    the skill, the session `who` it is left out of and the runner's reason -
    or `(None, None)` when none resolves.

    The runner refuses to start over a `--skill` it cannot find, and it looks
    only in the user's skills, the tree's `.claude/skills` and its own plugin's
    `skills/`; a skill another plugin ships, or one bundled with Claude Code, is
    loadable by an Agent's Skill tool and not by the runner. So the question is
    put to `_skill_places.resolve_skill`, the runner's own resolver, with the
    runner's own home and plugin, and a skill it does not find is left out
    rather than handed to a session that would never start."""
    skill, _basis = _areas.resolve_review_skill(manifest, phase)
    if not skill:
        return None, None
    hit = _skill_places.resolve_skill(
        skill, ctx["project"], _claude_home.claude_home(), _output.PLUGIN_ROOT,
        _skill_places.plugin_name(_output.PLUGIN_ROOT))
    if hit["found"]:
        return skill, None
    why = hit["problem"] or (
        "not found - looked in %s" % (", ".join(hit["places"]),) if hit["places"]
        else "not found - a plugin-qualified name is read only from that "
        "plugin's own skills/, and the runner is plugin %s"
        % (_skill_places.plugin_name(_output.PLUGIN_ROOT) or "(name unread)",))
    return None, ("review skill %s left out of the headless %s: the session "
                  "runner cannot load it (%s), and it refuses to start over a "
                  "skill it cannot find" % (skill, who, why))


def writer_argv(ctx, task, writer, prompt, record, tree=None, resume=None,
                role="writer", phase_review=False, purpose=None):
    """The command that runs `task`'s writer session - or its reviewer's, under
    `role` - in the task's own tree when it has one, else the project; its
    scratch and its stream under `stateDir`, and one `--skill` per skill the task
    resolves to, which the runner discloses in the session's system prompt by
    name, description and checklist; the body is the Skill tool's to load.
    `phase_review` is `session_skills`'s, for a reviewer at phase scope.

    The session's journal row goes to `--project`, `ctx["project"]` made
    absolute even when the session runs in a member's tree, since the runner
    would otherwise take the checkout of whatever directory it was started in.
    `--purpose` says what the row's session was for: `purpose` when given, else
    read off `role` and `phase_review`."""
    purpose = purpose or ("writer" if role == "writer" else
                          "phase-review" if phase_review else "task-review")
    skills = [flag for name in session_skills(ctx, task, phase_review)
              for flag in ("--skill", name)]
    argv = ["python3", _loader.script_path(WRITER_RUNNER), "--role", role,
            "--task", task["id"],
            "--tree", member_project(ctx, tree) or ctx["project"],
            "--scratch", os.path.join(sessions_dir(ctx), "scratch", task["id"]),
            "--state-dir", ctx["stateDir"], "--model", writer["model"],
            "--effort", WRITER_EFFORT, "--budget-usd", writer["budget"],
            "--prompt-file", prompt, "--record", record,
            "--project", os.path.abspath(ctx["project"]),
            "--purpose", purpose] + skills
    return argv + (["--resume", resume] if resume else [])


def reviewer_session_setting(phase, session):
    """`(setting, problem)`: the writer session's setting with the reviewer's
    model - the phase's `review.model` through the shipped model table when it
    is set, else the writer's own: a task's resolved model for a per-task
    reviewer, `executor.writerModel` at phase scope. `(None, problem)` for a
    `review.model` the table lacks, or with neither to run on."""
    model = (phase.get("review") or {}).get("model")
    if model not in (None, ""):
        full, basis, problem = _config_rules.resolve_model(model, "review.model")
        if problem:
            return None, problem
        return dict(session, model=full, basis=basis), None
    if session.get("model"):
        return dict(session, basis=session.get("basis")
                    or "executor.writerModel"), None
    return None, ("review.model is unset for %s and no executor.writerModel "
                  "names a model, so its reviewer session has none to run on"
                  % (phase.get("id"),))


def reviewer_dispatch(ctx, phase, task, session, brief, tree=None):
    """The dispatch of `task`'s per-task reviewer as a session: its prompt is
    the brief the dispatch wrote (`brief`, project-relative) whole, then
    `REVIEWER_SESSION_RULE`, written to the task's scratch the way a writer's
    prompt is its brief - so the session is handed its input and runs no
    command to get one; the command names the reviewer role."""
    setting, problem = reviewer_session_setting(phase, session)
    if problem:
        return _stopped(ctx, problem)
    try:
        with open(os.path.join(ctx["project"], brief), "r",
                  encoding="utf-8", newline="") as fh:
            brief_text = fh.read()
    except OSError as exc:
        return _stopped(ctx, paths_last(
            "%s's reviewer brief could not be read, so the reviewer session "
            "has no input; nothing was dispatched" % (task["id"],),
            [("brief", brief), ("read", exc)]))
    seq = writer_state(ctx, task, REVIEWER_KEY)["seq"]
    prompt = os.path.join(sessions_dir(ctx), "scratch", task["id"],
                          "reviewer-%s.%d.prompt" % (start_key(task), seq))
    os.makedirs(os.path.dirname(prompt), exist_ok=True)
    with open(prompt, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("%s\n\n%s\n" % (brief_text.rstrip("\n"),
                                   REVIEWER_SESSION_RULE))
    _record, argv = open_dispatch(
        ctx, task, 0, lambda record: writer_argv(
            ctx, task, setting, prompt, record, tree, role="reviewer"),
        tree, REVIEWER_KEY)
    return writer_said(ctx, task["id"], setting, brief, argv,
                       role="reviewer")


# THE DISPATCH BOOKKEEPING IS READ OFF THE DISK, EVERY TIME. Each dispatch's
# hand-out is written before its command is printed and its record when its
# session ends, and each outcome a step read is on the task (`SESSIONS_KEY`), so
# every dispatch of the current start, its sequence, round, command and HEAD,
# and which of its outcomes were noted are rebuilt from those
# (`dispatches_on_disk`, `task_sessions`); the drive keeps no state file.
# What none of them says - the proof held for the green gate, the digest it
# locked, a re-proof, the cap's note asked for, a reviewer's redispatch counted,
# the findings a validation was asked about - is kept on the newest hand-out,
# under `KEPT_FIELD` (`keep_writer`), and the newest kept copy wins.
KEPT_FIELD = "kept"
# The fields `writer_state` rebuilds from the disk, which a kept copy never
# overrides: a dispatch handed out after the copy was kept is still counted.
DERIVED_FIELDS = ("seq", "dispatches", "noted", "resumes")


def writer_state(ctx, task, key="writer"):
    """The drive's bookkeeping of `task`'s writer dispatches under `key` for its
    current start: every dispatch (its sequence number, resume round, record
    file, command and HEAD) and the outcomes of each already noted, rebuilt
    from the hand-outs, the records and the task's session record; the resume
    rounds spent (the highest round); and what the newest hand-out keeps
    (`keep_writer`) - whether the cap's note was asked for, the last dispatch
    settled after its session, the proof held for the green gate, the test
    digest it locked and each re-proof. For the reviewer, the redispatch cap
    is read off the records (`restored_unread`) unless a kept copy holds it.
    The task is read again (`current_task`): a step that noted an outcome
    since the caller read it holds a task dict without it."""
    role = "writer" if key == "writer" else "reviewer"
    if ctx.get("manifest"):
        fresh, why = current_task(ctx, task)
        task = task if why else fresh
    entries = [e for e in task_sessions(task, role) if _timing._is_count(e.get("seq"))]
    on_disk = dispatches_on_disk(ctx, task, role)
    seqs = sorted(set(on_disk) | set(e["seq"] for e in entries))
    last = dict((e["seq"], e) for e in entries)
    dispatches, kept = [], {}
    for seq in seqs:
        handout = on_disk.get(seq, (None, False))[0] or {}
        entry = last.get(seq) or {}
        rebuilt = {"seq": seq, "record": session_record(ctx, task, seq, role),
                   "round": restored_round(handout, entry),
                   "head": handout.get("head") or entry.get("head"),
                   "argv": handout.get("argv")
                   if isinstance(handout.get("argv"), list) else None}
        rebuilt.update((k, handout[k]) for k in ("at", "kind", _fr.VERDICT_CLAIM_FIELD)
                       if handout.get(k))
        dispatches.append(rebuilt)
        if isinstance(handout.get(KEPT_FIELD), dict):
            kept = handout[KEPT_FIELD]
    held = {"seq": seqs[-1] + 1 if seqs else 0, "dispatches": dispatches,
            "noted": dict((str(seq), len([e for e in entries if e["seq"] == seq]))
                          for seq in seqs),
            "resumes": max([d["round"] for d in dispatches] + [0]),
            "capNoted": False, "settled": None, "lock": None, "reproofs": [],
            "proof": None}
    if key == REVIEWER_KEY:
        held.update(restored_unread(task, dispatches))
    held.update((k, v) for k, v in kept.items() if k not in DERIVED_FIELDS)
    return held


def keep_writer(ctx, task, key, held):
    """Keep what `held` - `writer_state`'s reading, changed - says beyond what
    the disk rebuilds, on the newest hand-out of `task`'s dispatches under
    `key`: the next reading takes it from there - and the HEAD that dispatch
    is read as made at, which a `file` answer over a moved HEAD rewrites.
    Nothing to keep it on when no dispatch was handed out, which no caller does
    before its first dispatch."""
    dispatches = held.get("dispatches") or []
    if not dispatches:
        return
    path = handout_path(dispatches[-1]["record"])
    body = read_handout(path) or dict((k, dispatches[-1].get(k)) for k in (
        "seq", "round", "argv", "head", "at", "kind") if dispatches[-1].get(k)
        is not None)
    if dispatches[-1].get("head"):
        body["head"] = dispatches[-1]["head"]
    body[KEPT_FIELD] = dict((k, v) for k, v in held.items()
                            if k not in DERIVED_FIELDS)
    write_json_atomic(path, body)


def open_dispatch(ctx, task, round_n, build, tree=None, key="writer",
                  kind=None):
    """Allocate the next dispatch of `task`'s writer: its record file, and the
    command `build(record)` makes for it, kept so a wait can print it again,
    beside the commit HEAD names in the tree it runs in - what a session that
    commits is told apart by - and, for a resume round, the `kind` of round it
    is (`RESUME_KINDS`). Returns `(record, argv)`."""
    seq = writer_state(ctx, task, key)["seq"]
    record = session_record(ctx, task, seq, "writer" if key == "writer" else "reviewer")
    argv = build(record)
    # `at` is the hand-out, stamped as a gate's launch is: the gap from it to
    # the session's own start is the wait `session_stages` reads.
    entry = {"seq": seq, "round": round_n, "record": record, "argv": argv,
             "head": tree_head(ctx, tree), "at": _utc_stamp()}
    if kind:
        entry["kind"] = kind
    if key == REVIEWER_KEY:
        # The writer round the reviewer is handed, which `reviewer_out` reads.
        entry.update(round_now(ctx, task))
    # ON DISK BEFORE IT IS PRINTED: the runner writes the record only when its
    # session ends, so without the hand-out a session still running leaves
    # nothing the dispatch could be read back from (`writer_state`).
    os.makedirs(os.path.dirname(record), exist_ok=True)
    _mio.atomic_write_text(handout_path(record),
                           json.dumps(entry, indent=2, sort_keys=True) + "\n")
    return record, argv


# The file the drive writes beside a dispatch's record when it hands the
# dispatch out; `session_record`'s stem, so one listing finds both.
HANDOUT_SUFFIX = ".dispatch.json"


def handout_path(record):
    """The hand-out beside `record`: the dispatch as `open_dispatch` kept it -
    sequence, round, command, HEAD, stamp and kind - written before the command
    is printed, so it stands while the session runs and after it ends."""
    return record[:-len(".jsonl")] + HANDOUT_SUFFIX


def dispatches_on_disk(ctx, task, role):
    """`{seq: (handout, has_record)}` for every dispatch of `task`'s current
    start under `role` that left a hand-out or a record in the drive's sessions
    directory - `handout` the dict its hand-out holds, or None when there is
    none or it does not read as one, which still counts the dispatch: a file
    the drive cannot read is not a dispatch that never happened. `{}` when the
    directory does not exist yet."""
    stem = os.path.basename(session_record(ctx, task, 0, role))[:-len("0.jsonl")]
    shape = re.compile(r"^%s(\d+)(%s|\.jsonl)$" % (re.escape(stem),
                                                   re.escape(HANDOUT_SUFFIX)))
    where = os.path.join(sessions_dir(ctx), "drive")
    try:
        names = os.listdir(where)
    except FileNotFoundError:
        return {}
    found = {}
    for name in names:
        hit = shape.match(name)
        if not hit:
            continue
        seq = int(hit.group(1))
        handout, has_record = found.get(seq, (None, False))
        if hit.group(2) == ".jsonl":
            has_record = True
        else:
            handout = read_handout(os.path.join(where, name))
        found[seq] = (handout, has_record)
    return found


def read_handout(path):
    """The dispatch a hand-out holds, or None when it cannot be read or is not
    a dispatch."""
    try:
        with open(path, "r", encoding="utf-8") as fh:
            body = json.load(fh)
    except (OSError, ValueError):
        return None
    return body if isinstance(body, dict) else None


# The list of skills a session invoked, under the name the session runner
# records it by and a phase reviewer's return names it by: one word for
# the reading on both routes.
INVOKED_FIELD = "skillsInvoked"
# What a phase reviewer's return says the Skill tool answered when the review
# skill its brief named would not load: the honest alternative to naming it in
# `INVOKED_FIELD`, which `submit` files and raises to triage.
UNAVAILABLE_FIELD = "skillUnavailable"


def read_sessions(path):
    """Each outcome the runner appended to one record, in order, as `{"session",
    "cost", "stream", "line", "exit", "declared", "invoked"}` - `session` and
    `cost` None for an outcome that carries no session; `declared` the names of
    the skills the session was started with (`[]` for none), `invoked` the
    runner's `skillsInvoked`, or None when the line carries no such list. Reading
    stops at a line that does not parse: the runner may be part-way through
    writing it. `[]` when there is no record yet (the run has not happened, or is
    running)."""
    try:
        with open(path, "r", encoding="utf-8") as fh:
            raw = fh.read()
    except OSError:
        return []
    runs = []
    for text in raw.split("\n"):
        if not text.strip():
            continue
        try:
            body = json.loads(text)
        except ValueError:
            break
        if not isinstance(body, dict):
            break
        line = str(body.get("line") or "")
        hit = _SESSION_LINE.match(line)
        skills = body.get("skills")
        invoked = body.get(INVOKED_FIELD)
        runs.append({"session": hit.group(1) if hit else None,
                     "cost": hit.group(4) if hit else None,
                     "stream": hit.group(6).strip() if hit else None,
                     "line": line, "exit": body.get("exit"),
                     "declared": [str(s.get("name")) for s in skills
                                  if isinstance(s, dict) and s.get("name")]
                     if isinstance(skills, list) else [],
                     "invoked": [str(n) for n in invoked]
                     if isinstance(invoked, list) else None,
                     "startedAt": body.get("startedAt"),
                     "durationMs": body.get("durationMs")})
    return runs


def _bare_skill(name):
    """A skill name without its plugin qualifier: `audit:x` and `x` are one
    skill to the Skill tool's caller, who may spell either."""
    return name.rsplit(":", 1)[-1]


def resumed_session(argv):
    """The session id a dispatch's command resumes (the word after `--resume`),
    or None for a dispatch that starts a fresh session."""
    argv = list(argv or [])
    return next((argv[i + 1] for i, a in enumerate(argv[:-1]) if a == "--resume"),
                None)


def session_reading(prior, run, resumed):
    """`run` (`read_sessions`) with `carried`: the skills invoked in its
    session's whole context up to this round, or None when that is not known.

    A RESUMED SESSION'S CONTEXT IS THE SESSION IT RESUMES. The runner reads one
    round's stream, which holds that round's events alone, while a skill an
    earlier round loaded is still loaded - so a resumed round's own reading,
    judged alone, names every skill it did not call again as never invoked.
    `carried` joins the readings of the earlier rounds `prior` holds for the
    resumed session (`resumed`, from `resumed_session`) with this round's own;
    a fresh dispatch starts a new context, so its own reading is all of it. Keyed
    by the session id rather than the round, so a re-dispatch that starts over
    is never met by an earlier session's calls. When an earlier round of that
    session has no reading, or none is held, `carried` is None."""
    own = run.get("invoked")
    if not resumed:
        return dict(run, carried=own)
    known = [p.get("carried", p.get("invoked")) for p in prior or []
             if p.get("session") == resumed]
    if own is None or not known or any(k is None for k in known):
        return dict(run, carried=None, resumed=resumed)
    joined = []
    for names in known + [own]:
        joined += [n for n in names if n not in joined]
    return dict(run, carried=joined, resumed=resumed)


def uninvoked_skills(run):
    """`(names, why)` for one read outcome (`read_sessions`, or
    `session_reading` of one): the declared skills its session never invoked
    through the Skill tool, in declared order, and None; `([], None)` when it
    declared none or invoked every one; `(None, why)` when it declared some and
    there is no reading to judge by - its record carries no `skillsInvoked`, or
    it resumed a session whose earlier rounds' readings are not all held -
    which is not a session that invoked none. The reading is `carried` when the
    outcome has one, else its own `invoked`."""
    declared = run.get("declared") or []
    if not declared:
        return [], None
    own = run.get("invoked")
    if own is None:
        return None, ("whether its declared skills (%s) were invoked is not "
                      "recorded: its record carries no skillsInvoked"
                      % (", ".join(declared),))
    invoked = run.get("carried", own)
    called = set(_bare_skill(n) for n in (invoked if invoked is not None else own))
    missing = [n for n in declared if _bare_skill(n) not in called]
    if invoked is None and missing:
        return None, ("whether its declared skills (%s) were invoked is not "
                      "recorded: it resumed session %s, and no reading of every "
                      "earlier round of that session is held"
                      % (", ".join(missing), run.get("resumed")))
    return missing, None


def skills_said(run):
    """The clause a session's note ends with about its declared skills - the ones
    never invoked by name, or that no reading of them was recorded - or "" when
    there is nothing to say (none declared, or every one invoked)."""
    missing, why = uninvoked_skills(run)
    if why:
        return "; %s" % (why,)
    if missing:
        return "; declared skill(s) never invoked through the Skill tool: %s" % (
            ", ".join(missing),)
    return ""


def session_note(round_n, run, who="writer"):
    """The note one session leaves on its task: the cost its own result printed,
    or - for a run that produced no result - the runner's words, with no cost,
    then `skills_said` of its declared skills. `note_task` scrubs any path it
    still holds."""
    if run["session"]:
        return ("%s session %s round %d: total_cost_usd=%s (from its own "
                "result; stream %s, runner exit %s)%s" % (
                    who, run["session"], round_n, run["cost"],
                    os.path.basename(run["stream"]), run["exit"], skills_said(run)))
    return ("%s session round %d produced no result, so no cost is recorded: "
            "%s (runner exit %s)%s" % (who, round_n, _clip(run["line"], 200),
                                       run["exit"], skills_said(run)))


def note_task(ctx, task, text, stages=()):
    """Note `text` on `task` through the verb, every path in it spelled the way
    a committed row may say it (`redacted_free_text`: project-relative inside
    the project, a token outside it), since the verb refuses a machine path.
    `stages` are `stage_args`' words, carried by the same write. None, or the
    verb's refusal - which the caller records and goes past: a note is a record
    of a session, and no step waits on it."""
    clean = _journal_io.redacted_free_text(ctx["project"], text)
    code, out, err = run_verb(ctx, "audit-task.py", _task_args(
        ctx, "note", task["id"]) + ["--text", "-"] + list(stages), stdin=clean)
    if code == 0:
        return None
    return _clip(" ".join((out + err).split()) or "exit %d" % (code,), 160)


def note_sessions(ctx, task, key="writer"):
    """Note each outcome the task's writer records - or its reviewer's, under
    `key` - hold that the last step had not seen - once, whether the verb took
    the note or refused it. Each note carries the session's stages and every
    stage queued before it (`session_stages`, `stage_args`); a refused note
    leaves them queued for the next write."""
    who = "writer" if key == "writer" else "reviewer"
    held = writer_state(ctx, task, key)
    queue_recorded_stages(ctx, task, key, held)
    for each in held["dispatches"]:
        seen = int(held["noted"].get(str(each["seq"])) or 0)
        runs = read_sessions(each["record"])
        resumed = resumed_session(each.get("argv"))
        for run in runs[seen:]:
            run = session_reading(session_rounds(ctx, task, who, resumed), run,
                                  resumed)
            # On the task before the note: a record that cannot be written
            # raises, and the outcome is read again by the next step.
            record_session(ctx, task, session_entry(task, each, run, who))
            for source, stage in session_stages(each, dict(run, index=seen), who,
                                                seen == 0):
                queue_stage(ctx, task, source, stage)
            refused = note_task(ctx, task, session_note(each["round"], run, who),
                                stage_args(ctx, task))
            if refused is None:
                stages_carried(ctx, task)
            seen += 1
            label = (run["session"] or "with no result")[:13]
            did_or_warn(ctx, refused, "%s session %s round %d %s%s" % (
                who, label, each["round"], "noted" if refused is None
                else "not noted (%s)" % (refused,), skills_said(run)))


# --- the sessions a start ran, on the task ------------------------------------
# The runner's line for a session that left no result names the stream it saved
# (`could_not_run_line`); an io-error line names none.
_NO_RESULT_STREAM = re.compile(r" - stream (.+?), stderr .*, claude exit \S+$")


def _argv_after(argv, flag):
    """The word after `flag` in `argv`, or None."""
    argv = list(argv or [])
    return next((argv[i + 1] for i, a in enumerate(argv[:-1]) if a == flag), None)


def _cost_number(text):
    """A cost the runner printed, as a number, or None when it is not one."""
    try:
        value = float(text)
    except (TypeError, ValueError):
        return None
    return value if value == value and value >= 0 else None


def session_entry(task, dispatch, run, role):
    """The `SESSIONS_KEY` entry for one outcome `run` (`read_sessions`) read
    off `dispatch`'s record: `sessionId` is null for an outcome that carries
    no session, and the stream such an outcome saved is read off the runner's
    words. Every other field is left out when it is not known, never written
    as a guess. Paths go in as they are; the write scrubs them."""
    stream = run.get("stream")
    if not stream:
        hit = _NO_RESULT_STREAM.search(str(run.get("line") or ""))
        stream = hit.group(1).strip() if hit else None
    entry = {"role": role, "start": start_key(task), "seq": dispatch["seq"],
             "round": dispatch.get("round", 0), "sessionId": run.get("session"),
             "record": dispatch["record"]}
    found = {"model": _argv_after(dispatch.get("argv"), "--model"),
             "cost": _cost_number(run.get("cost")), "stream": stream,
             "head": dispatch.get("head"), "startedAt": run.get("startedAt"),
             "ms": _length(run.get("durationMs"))}
    entry.update((k, v) for k, v in found.items() if v is not None)
    return entry


def record_session(ctx, task, entry):
    """Put `entry` on `task`'s session record in the plan: the entries of the
    start it belongs to are kept and every earlier start's are dropped, so a
    new start replaces the record whole. The record as written - scrubbed - is
    also put on `task`, the step's own copy of the plan's task, so what this
    step reads next is what the plan holds."""
    def change(held):
        return [e for e in held
                if isinstance(e, dict) and e.get("start") == entry["start"]] + [entry]
    written = write_drive_record(ctx, change, "%s's %s session record" % (
        task["id"], entry["role"]), task_id=task["id"])
    task[SESSIONS_KEY] = written
    return written


def task_sessions(task, role=None):
    """The entries of `task`'s session record that belong to its current start
    - of `role` alone, when given - in the order they were recorded."""
    held = task.get(SESSIONS_KEY) if isinstance(task, dict) else None
    return [e for e in (held if isinstance(held, list) else [])
            if isinstance(e, dict) and e.get("start") == start_key(task)
            and (role is None or e.get("role") == role)]


def session_rounds(ctx, task, role, session):
    """Every earlier outcome of `session`, the session a dispatch resumes - read
    again from the records the task's session record names, each record path
    recomputed rather than taken off the plan. [] for a fresh dispatch."""
    if not session:
        return []
    seqs = sorted(set(e["seq"] for e in task_sessions(task, role)
                      if e.get("sessionId") == session and _timing._is_count(e.get("seq"))))
    return [run for seq in seqs
            for run in read_sessions(session_record(ctx, task, seq, role))
            if run.get("session") == session]


def session_stream(ctx, task, entry):
    """The stream `entry`'s session saved, as the runner printed it - read
    again from the record recomputed for the entry's dispatch, never taken off
    the plan, whose copy may be the outside-repo token. None when the record
    holds no such session."""
    role = entry.get("role") or "writer"
    if not _timing._is_count(entry.get("seq")):
        return None
    hits = [r.get("stream") for r in read_sessions(session_record(
        ctx, task, entry["seq"], role)) if r.get("session") == entry.get("sessionId")]
    return hits[-1] if hits and entry.get("sessionId") else None


def session_runs(task, role="writer"):
    """The task's sessions of its current start as the cap's note reads them
    (`cap_note`): each one's session, cost, stream, round, and for one that
    left no result the record that says so."""
    return [{"session": e.get("sessionId"), "cost": e.get("cost"),
             "stream": e.get("stream") if e.get("sessionId") else None,
             "round": e.get("round"),
             "line": "its record %s holds no result" % (e.get("record"),)}
            for e in task_sessions(task, role)]


def restored_round(handout, entry):
    """The resume round of a dispatch rebuilt from the disk: its hand-out's,
    else the task's entry for it, else 0 - a record with neither is one an
    earlier driver left without a hand-out. A session's prompt is its log and
    decides nothing, so a resume prompt beside a record is not read as one."""
    for source in (handout, entry):
        if _timing._is_count(source.get("round")):
            return source["round"]
    return 0


def restored_unread(task, dispatches):
    """The reviewer's redispatch cap rebuilt from its
    records: every dispatch before the last whose session opened no file
    (`stream_tool_calls` read 0) was answered with the redispatch, so each is
    one spent; the last is counted as already noted cannot-tell only when the
    task's notes name its session so, else its step notes it. `{"unread",
    "unreadSessions", "redispatched"}`."""
    notes = "\n".join(str((n or {}).get("text") or "") for n in task.get("notes") or []
                      if isinstance(n, dict))
    unread, sessions, spent = [], [], 0
    for at, dispatch in enumerate(dispatches):
        runs = read_sessions(dispatch["record"])
        run = runs[-1] if runs else {}
        if not run.get("session") or stream_tool_calls(run.get("stream"))[0] != 0:
            continue
        earlier = at < len(dispatches) - 1
        spent += 1 if earlier else 0
        if earlier or ("reviewer session %s opened no file" % (run["session"],)) in notes:
            unread.append(dispatch["seq"])
            sessions.append(run["session"])
    return {"unread": unread, "unreadSessions": sessions, "redispatched": spent}


def writer_no_result(ctx, task):
    """Whether the latest writer dispatch's record holds outcomes and none of
    them carries a session's result: a round that left nothing to prove."""
    held = writer_state(ctx, task)
    if not held["dispatches"]:
        return False
    runs = read_sessions(held["dispatches"][-1]["record"])
    return bool(runs) and not any(r.get("session") for r in runs)


def no_writer_result(ctx, task):
    """The `no-writer-result` decision on `task`: its latest writer round left
    no result, named by the record and the stream the task's session record
    holds for it - as written, so project-relative or the outside-repo token."""
    held = writer_state(ctx, task)
    seq = held["dispatches"][-1]["seq"]
    mine = [e for e in task_sessions(task, "writer") if e.get("seq") == seq]
    entry = mine[-1] if mine else {}
    record = entry.get("record") or project_relative(
        ctx, held["dispatches"][-1]["record"])
    return decision(ctx, "no-writer-result", task, (
        "writer session round %s left no result - record %s, stream %s" % (
            entry.get("round", held["dispatches"][-1].get("round", 0)), record,
            entry.get("stream") or "none named by the runner")),
        extra={"record": record, "stream": entry.get("stream")})


def writer_wait(ctx, task):
    """The wait printed while the latest writer dispatch has written no record:
    the session is running, or has not been started. Its command is printed
    again, since only the main loop knows which of the two it is. A model main
    loop knows by having launched it; `auto` is a main loop with no model, and
    what it knows is the children it started itself and saw exit, so a wait on
    one of those is a stop and a wait on any other command - which another
    session may be running - is the model's (`auto_answer`). None once a record
    holds an outcome, or the task's own session record has noted one for the
    latest dispatch, or when no writer was dispatched."""
    held = writer_state(ctx, task)
    if not held["dispatches"]:
        return None
    last = held["dispatches"][-1]
    if read_sessions(last["record"]):
        return None
    # The record file lives in the state directory, which a fresh clone or a
    # cleaned checkout does not have; the outcome noted on the task is in the
    # plan, so a round it notes has ended and is never waited on again.
    if held["noted"].get(str(last["seq"])):
        return None
    return wait_said(ctx, task["id"], project_relative(ctx, last["record"]),
                     last.get("argv") or [])


def wait_said(ctx, task_id, record, argv, step="wait-writer"):
    """The wait on a writer session - or the reviewer's, under `step` - that
    has written no record at `record`, with its command printed again as the
    `run:` line."""
    command = session_command(ctx, argv) if argv else ""
    return instruction("wait", step_text(step, task=task_id,
                                         record=record), signal_of(
        step, task_id, "no record at %s yet" % (record,),
        "wait for the session to exit, then next %s --signal" % (
            drive_target(ctx),), runs=[command] if command else []))


# --- the reviewer's session ----------------------------------------------------------
def stream_tool_calls(stream):
    """`(count, None)` - the `tool_use` blocks the assistant events of a saved
    stream hold - or `(None, why)` when the stream cannot be read or holds no
    assistant message to count in: a stream nobody can count in is not a stream
    with none, and reads as neither a read nor an unread."""
    try:
        with open(stream, "r", encoding="utf-8") as fh:
            raw = fh.read()
    except (OSError, TypeError) as exc:
        return None, "its stream could not be read (%s)" % (exc.__class__.__name__,)
    calls, seen = 0, False
    for line in raw.splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        message = event.get("message") if isinstance(event, dict) else None
        content = message.get("content") if isinstance(message, dict) else None
        if event.get("type") != "assistant" or not isinstance(content, list):
            continue
        seen = True
        calls += len([b for b in content
                      if isinstance(b, dict) and b.get("type") == "tool_use"])
    if not seen:
        return None, "its stream holds no assistant message to count calls in"
    return calls, None


def return_object(text):
    """The JSON object a session's last message ends with, or None: the whole
    text when it parses, else what lies between its first `{` and last `}` -
    the fence or the sentence around it is the model's, not part of the return."""
    if not isinstance(text, str):
        return None
    for candidate in (text.strip(), text[text.find("{"):text.rfind("}") + 1]):
        try:
            body = json.loads(candidate)
        except ValueError:
            continue
        if isinstance(body, dict):
            return body
    return None


def session_outcome(held):
    """`(kind, what)` - what the last dispatch `held` (a `writer_state` with at
    least one dispatch) ran to, read off its record and its saved stream: the
    one reading every reviewer session goes through, the per-task reviewer's,
    the phase reviewer's and the validation pass's, so the tool check over the
    stream is made in one place.

      `wait`        the record is empty: the session has not ended; `what` is
                    the dispatch, whose command a wait prints again;
      `no-result`   the run left no session id; `what` is the run;
      `uncountable` the stream cannot be counted in; `what` is `(run, why)`;
      `unread`      the stream holds no tool call - a review of nothing
                    opened; `what` is the run;
      `read`        the session opened something; `what` is `(run, text)`,
                    `text` its last message, None when the stream holds none."""
    last = held["dispatches"][-1]
    runs = read_sessions(last["record"])
    if not runs:
        return "wait", last
    run = runs[-1]
    if not run["session"]:
        return "no-result", run
    calls, why = stream_tool_calls(run["stream"])
    if calls is None:
        return "uncountable", (run, why)
    if calls == 0:
        return "unread", run
    text, _why = session_last_message(run["stream"])
    return "read", (run, text)


def reviewer_unread(ctx, task, run, seq):
    """What a reviewer session whose stream holds no tool call leads to: a
    note on the task that its review is cannot-tell (once per session), then
    None with the `dispatched-reviewer` mark spent, so the reviewer is
    dispatched once more - and, when that one also opened nothing, a stop that
    names both sessions and dispatches no third.

    THE REDISPATCH IS NOT MADE HERE. `advance` makes it, past its own question
    of whether the stored gate run still answers the gate, the order a first
    dispatch follows: a gate or a tree that moved while the first session ran
    is measured again before a second reviewer is shown that run."""
    held = writer_state(ctx, task, REVIEWER_KEY)
    if seq not in held.get("unread", []):
        refused = note_task(ctx, task, (
            "reviewer session %s opened no file - its saved stream %s holds no "
            "tool call - so its review is recorded as cannot-tell and filed "
            "nothing" % (run["session"], os.path.basename(run["stream"]))))
        held["unread"] = list(held.get("unread", [])) + [seq]
        held["unreadSessions"] = list(held.get("unreadSessions", [])) \
            + [run["session"]]
        keep_writer(ctx, task, REVIEWER_KEY, held)
        warn(ctx, "reviewer session %s opened no file: cannot-tell%s" % (
            run["session"][:8], "" if refused is None
            else " (not noted: %s)" % (refused,)))
    if held.get("redispatched", 0) < MAX_REVIEWER_REDISPATCH:
        held["redispatched"] = held.get("redispatched", 0) + 1
        held[RESPENT_FIELD] = seq
        keep_writer(ctx, task, REVIEWER_KEY, held)
        return None
    return _stopped(ctx, "%s's reviewer sessions %s opened no file, so no review "
                    "is on record (cannot-tell) and there is no third dispatch. "
                    "The task's notes name them; read the changed code and "
                    "file the reviewer's return by hand, or block the task." % (
                        task["id"], " and ".join(held["unreadSessions"])))


def reviewer_session_step(ctx, manifest, task):
    """`(reviewer, stop)` for a dispatched reviewer that has filed nothing: when
    it ran as a session, the wait while its record is empty, the stop for a
    stream with no tool call once its redispatch is spent, and - for one that
    opened files - its last message filed as the return through `submit`, read
    back as `filed` reads it. `(None, None)` when no session was dispatched or
    the last one produced no result or no return object, which the caller asks
    about as the plain no-reviewer-return - and when a stream with no tool call
    is owed its redispatch, which `reviewer_unread` leaves to the caller with
    the `dispatched-reviewer` mark spent."""
    held = writer_state(ctx, task, REVIEWER_KEY)
    if not held["dispatches"]:
        return None, None
    note_sessions(ctx, task, REVIEWER_KEY)
    kind, what = session_outcome(held)
    if kind == "wait":
        return None, wait_said(ctx, task["id"], project_relative(
            ctx, what["record"]), what.get("argv") or [], "wait-reviewer-session")
    if kind == "no-result":
        return None, None
    if kind == "uncountable":
        return None, _stopped(ctx, "%s's reviewer session %s left a stream the "
                              "drive cannot count tool calls in (%s), so whether "
                              "it opened a file is not known and nothing was "
                              "filed" % (task["id"], what[0]["session"], what[1]))
    if kind == "unread":
        return None, reviewer_unread(ctx, task, what,
                                     held["dispatches"][-1]["seq"])
    body = return_object(what[1])
    if body is None:
        return None, None
    code, said = submit(ctx, manifest, argparse.Namespace(
        id=task["id"], role="reviewer", head=None, slice=None, shown=None), None,
        json.dumps(body, indent=2) + "\n")
    if code != E_OK:
        return None, (code, said)
    reviewer, problem = filed(ctx, task, "reviewer")
    if problem:
        return None, _stopped(ctx, problem)
    return reviewer, None


def recorded_session(task):
    """The session id a resume goes to: the latest writer outcome of `task`'s
    current start that carried one, read off the task's session record. None
    when no session of this start produced a result - which a caller asks as
    the decision that has no session to send to, never as a resume."""
    for entry in reversed(task_sessions(task, "writer")):
        if entry.get("sessionId"):
            return entry["sessionId"]
    return None


def failing_lines(row, text=None):
    """The lines of a red gate a writer acts on, read off the run's recorded
    `row`: the verdict lines of the gate's output `text`, then each step the
    row holds red and unmuted - its name and exit, the failing cases the gate
    read for it, and the basis the gate wrote beside them, which is also what
    says no case was readable. A derived step's name holds spaces and commas
    and is carried whole.

    THE ROW, NOT THE RENDERED TEXT, because the gate's one reader already chose
    the cases and bounded them there; a second reading of the terminal output
    is a second answer, and a tail of it handed over as the failure is a list
    with nothing to fix in it. With no row to read (`row` None) the lines say
    so and carry no tail either."""
    lines = [ln.strip() for ln in (text or "").splitlines() if "GATE " in ln]
    if not isinstance(row, dict):
        lines.append("no failing case readable: this gate run has no row in "
                     "the evidence ledger to read its failing cases from")
        row = {}
    for step in row.get("steps") or []:
        if not isinstance(step, dict) or step.get("exit") == 0 \
                or step.get("muted"):
            continue
        name = step.get("name")
        lines.append("  %s  exit %s" % (name, step.get("exit")))
        lines += ["      %s" % (case,) for case in step.get("failing") or []]
        lines.append("      basis: %s" % (
            step.get("failingBasis")
            or "no failing case readable from step %s" % (name,),))
    if len(lines) > RESUME_LINES:
        lines = lines[:RESUME_LINES - 1] + [
            "(%d more line(s) not shown; the run's row holds them)"
            % (len(lines) - RESUME_LINES + 1,)]
    return [_clip(ln.rstrip(), RESUME_LINE_BYTES) for ln in lines]


def gate_row(ctx, text):
    """The ledger row of the run a gate's output `text` names - the run that
    measured it, for a repeated verdict, when that one is still there - or None
    when the output names no run, the ledger will not read, or no row carries
    the id."""
    return gate_row_read(ctx, text)[0]


def gate_row_read(ctx, text):
    """`gate_row` with why it holds no row: `(row, None)`, `(None, why)` when
    the ledger will not read or holds no row of the run the output names, and
    `(None, None)` when the output names no run - a gate that recorded no run
    has no stage to lose, so `queue_row` says nothing of it."""
    found = _RUN_ID.search(text or "")
    if not found:
        return None, None
    try:
        read = recorded_runs(ctx)
    except Exception as exc:                                   # noqa: BLE001
        return None, ledger_unread(exc)
    rows = read["rows"]
    row = _evio.row_by_run(rows, found.group(1))
    if row is None:
        return None, _evio.run_not_found(ctx["project"], read, ctx["manifest"],
                                         found.group(1), ctx["config"])
    return _evio.measured_row(rows, row) or row, None


GATE_RED_HEAD = "The task gate the drive ran after your session is red. Its failing lines:"


NO_RETURN_RESUME_HEAD = ("The drive found your earlier session ended without "
                         "a return for this task:")
NO_RETURN_RESUME_LINE = ("Its edits are still in the tree. Check them against the "
                         "task, finish what is missing, and answer for every "
                         "acceptance clause.")


def resume_prompt(lines, head=None):
    return "\n".join([head or GATE_RED_HEAD, ""] + list(lines) + [
                         "", "Fix what fails. Leave the changes uncommitted: the "
                         "drive commits them. End with the same JSON object, one "
                         "entry per acceptance clause."]) + "\n"


def resume_writer(ctx, task, pending, tree=None):
    """`--answer resume` on a red gate: the failing lines go to the recorded
    session as its prompt, in the next round, and no attempt is spent - never
    into a tree a move's copy stands beside (`unsettled_stop`), asked before
    the prompt is written or the dispatch opened, as `dispatch` asks."""
    stop = unsettled_stop(ctx, task, tree)
    if stop is not None:
        return stop
    writer, problem = task_writer(ctx, task)
    if problem or not writer:
        return _stopped(ctx, problem or NO_SESSION_STOP % (task["id"],))
    held = writer_state(ctx, task)
    round_n = held["resumes"] + 1
    prompt = session_record(ctx, task, held["seq"])[:-len(".jsonl")] + ".prompt.md"
    try:
        os.makedirs(os.path.dirname(prompt), exist_ok=True)
        with open(prompt, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(resume_prompt(pending.get("failing") or [], pending.get("prompt")))
    except OSError as exc:
        return _stopped(ctx, paths_last(
            "the resume prompt for %s could not be written" % (task["id"],),
            [("why", exc), ("prompt", prompt)]))
    _record, argv = open_dispatch(ctx, task, round_n, lambda record: writer_argv(
        ctx, task, writer, prompt, record, tree, resume=pending["session"]), tree,
        kind=RESUME_ROUTES.get(pending["decision"]))
    held = writer_state(ctx, task)
    held["resumes"] = round_n
    keep_writer(ctx, task, "writer", held)
    return writer_said(ctx, task["id"], writer,
                       project_relative(ctx, prompt), argv,
                       resume=pending["session"], round_n=round_n)


# --- a stored gate verdict, shown only while its basis holds -----------------------
# The decisions that stand on one recorded gate run. Each carries the run under
# `verdict` (`verdict_taken`); none is kept past the `next` that computed it, so
# the next one computes it again over the run as the ledger holds it. The two
# green marks a step closes on (`gated`, `regated`) are kept, and each is asked
# `verdict_basis` before it is closed on (`stored_green`), so no stored verdict
# outlives a change of what its gate resolves to or of the tree it was taken in.
GATE_VERDICT_DECISIONS = ("gate-red", "gate-red-writer", "gate-red-base",
                          "gate-red-base-unknown")


def verdict_taken(ctx, text, tree=None):
    """The record a gate run's output names, kept beside a verdict the drive
    shows later: `{runId, at, tree, failing}` - the run id, the moment the run
    it stands on was measured (its source's, for a repeat), the tree the drive
    ran it in (None for the project), and the steps that did not exit 0. A run
    that printed no id, or a ledger that will not read, keeps what it has:
    `verdict_basis` says that the basis is missing."""
    found = _RUN_ID.search(text or "")
    held = {"runId": found.group(1) if found else None, "at": None,
            "tree": tree or None, "failing": []}
    measured = gate_row(ctx, text) or {}
    held["at"] = measured.get("ts")
    held["failing"] = _evio.red_step_names(measured)
    return held


def verdict_basis(ctx, manifest, task_id, held):
    """`(word, why)` - THE ONE CHECK a stored task-gate verdict passes before it
    is shown or closed on: the run `held` names, read back from the ledger,
    against the gate `task_id` resolves to now (`_evidence_io.gate_digest` over
    its entries and `meta.buildCommands`) and the tree the drive ran it in
    (`_evidence_io.stored_verdict_moved`, which says why the bytes in it are
    not asked here)."""
    if not isinstance(held, dict):
        return _evio.STORED_UNKNOWN, "no run was recorded with it"
    task = _mio.tasks_by_id(manifest).get(task_id) or {}
    phase = next((p for p in manifest.get("phases") or [] if isinstance(p, dict)
                  and any(isinstance(t, dict) and t.get("id") == task_id
                          for t in p.get("tasks") or [])), {})
    entries, _source = _mio.gate_entries(phase, task)
    build = (manifest.get("meta") or {}).get("buildCommands")
    where = member_project(ctx, held.get("tree"))
    if where and not os.path.isdir(where):
        return _evio.STORED_MOVED, "the tree it was measured in is gone"
    measured_in = (None if not where or os.path.realpath(where)
                   == os.path.realpath(ctx["project"]) else where)
    try:
        rows = recorded_runs(ctx)["rows"]
    except Exception as exc:                                   # noqa: BLE001
        return _evio.STORED_UNKNOWN, "the ledger could not be read (%s)" % (exc,)
    return _evio.stored_verdict_moved(rows, held.get("runId"), {
        "gateDigest": _evio.gate_digest(entries, build),
        "tree": _evio.tree_key(measured_in) if measured_in else None})


def note_basis(ctx, task_id, what, held, word, why):
    """Say once per run why a stored verdict about `task_id` was measured again
    (`word` moved) or shown with its basis unestablished (unknown)."""
    seen = ctx.setdefault("basisNoted", {})
    key = (task_id, what, (held or {}).get("runId") if isinstance(held, dict) else None)
    if key in seen:
        return
    seen[key] = why
    ctx.setdefault("did", []).append(
        "%s's %s no longer stands - %s; measured again" % (task_id, what, why)
        if word == _evio.STORED_MOVED else
        "%s's %s: whether it still answers its gate is not established - %s"
        % (task_id, what, why))


def stored_green(ctx, manifest, task, kind):
    """`holds`, `moved` or None: whether the green `kind` names (`gated`, the
    start's newest run; `regated`, the re-gate on the phase tree) holds for
    `task`'s start, asked through `verdict_basis`. A moved one is said once
    and read as none, so the step measures again; a basis nobody can establish
    reads as unknown and still holds, said once."""
    held = green_of(ctx, task, kind)
    if not held:
        return None
    word, why = verdict_basis(ctx, manifest, task["id"], held)
    if word == _evio.STORED_HOLDS:
        return word
    note_basis(ctx, task["id"], "stored green", held, word, why)
    return word if word == _evio.STORED_MOVED else _evio.STORED_HOLDS


def green_of(ctx, task, kind="gated"):
    """The green `stored_green` asks about: the start's newest run, green
    (`held_run`), or - `regated` - the re-gate on the phase tree an integrated
    member's newest run is (`regate_held`)."""
    return regate_held(ctx, task) if kind == "regated" else held_run(
        ctx, task, GATE_PASSED)


def age_words(at):
    """How long ago the stamp `at` was, in its largest whole unit (`12s`,
    `4m`, `3h`, `2d`); None when it names no moment."""
    moment = _evio.stamp_moment(at) if at else None
    if moment is None:
        return None
    secs = max(0, int(ci_now() - moment))
    for unit, size in (("d", 86400), ("h", 3600), ("m", 60)):
        if secs >= size:
            return "%d%s" % (secs // size, unit)
    return "%ds" % (secs,)


def verdict_said(pending):
    """The clause a gate-verdict decision's line ends with: the run it stands
    on and its age, or that no run was recorded with it. "" for any other."""
    if pending.get("decision") not in GATE_VERDICT_DECISIONS:
        return ""
    held = pending.get("verdict")
    if not isinstance(held, dict) or not held.get("runId"):
        return "; no run recorded with it"
    age = age_words(held.get("at"))
    return "; run %s, %s" % (held["runId"], "%s old" % (age,) if age
                             else "age unknown")


def rerun_along(ctx, task, text, tree=None):
    """Whether the red `task`'s gate just gave (`text`, its run's output) is
    reached by a `rerun` answered on a sibling this call: it failed on a step
    the answered red failed on too. A reached red is not decided on - `task`'s
    gate is marked to be measured with `--no-reuse` and its stored red spent,
    so `gate_step` measures it again in this same call, once per call. A red
    only on other steps is not reached: it is asked, never replayed, and never
    passed over."""
    along = ctx.get(RERUN_ALONG)
    if not along or task["id"] in [along["task"]] + along["reached"]:
        return False
    common = set(along["failing"]) & set(
        verdict_taken(ctx, text, tree).get("failing") or [])
    if not common:
        return False
    measure_fresh(ctx, task)
    along["reached"].append(task["id"])
    ctx["did"].append("rerun reaches %s too: red on the same step (%s)"
                      % (task["id"], ", ".join(sorted(common))))
    return True


# --- a red's base, measured once per start -----------------------------------------
# A TASK GATE RUNS ON HEAD PLUS THE WORK, so its own row is never a run of the base
# and a ledger of task runs answers `no-base` for every red: a red the base commit
# carries for a reason no change of the task's touches - the host, say - went back
# to the writer, who could not fix it. So the drive takes the base run the reading
# lacks, once per start: the red steps of the recorded run, through
# `run-test-gate.py --base-of`, in a detached tree at the run's HEAD (the throwaway
# `stamp-verification` builds the same way, made outside the repository and taken
# down again), and decides on the reading taken again over it. The tree is the
# commit alone - no `executor.worktreeSetup`, no ignored dependency directory - so
# a step needing those fails there differently, which reads as not reproduced.
#
# THE BASE RUN IS A GATE STEP, CHOSEN AS EVERY GATE IS. `gate_in_background` reads
# the recorded mean of its steps - the red ones of the recorded run - and past the
# foreground bound, unmeasured, or under `auto` it is a step of its own:
# `dispatch-base` prints this script's `base-run` as the `run:` line - the tree
# built, `run-test-gate.py --base-of --record` run with no bound, the tree taken
# down, the reading kept in the launch's own record, which `next` folds into
# the start's mark - `wait-base` holds while that run has not finished, and the
# red is decided from what the run left.
# Measured under the bound, it runs inside `next`, held to the bound; a run past
# it there is stopped and handed to the background, never read.
#
# A BASE NOBODY CAN KNOW STOPS THE DRIVE. A measurement that left no reading - the
# tree could not be built, the run failed or answered nothing, or it was killed -
# or a reading with no base run behind it (`base_behind`) is
# `gate-red-base-unknown`, and no writer round is spent on a red nothing says the
# task introduced. A base run that ran and was compared goes to the writer as it
# always did when its cases cannot be charged either way (`not-knowable` naming a
# run): the base answered, only not case by case.
#
# THE IDENTITY IS THE CODE THE RED RAN ON, NOT THE COMMIT HEAD NAMES. The base
# tree is built at the red row's own recorded head - the commit its run sat on,
# which never moves - and HEAD is asked only whether it still holds that code
# (`code_moved`): a HEAD that differs from the red's head only inside the paths
# the recorder writes (`_evidence_io.recorded_paths`) is the same code, since the
# drive's own record commit of the red lands there before a background base run
# starts. A HEAD that moved anything else, or that git cannot compare, is a red
# HEAD has left: it keeps reading `no-base` and goes to the writer, as a red with
# no base reading always did, and the next gate runs at the new HEAD.
#
# A BASE NO COMMAND CAN RUN IS NOT A BASE NOBODY KNOWS. `--base-of` spells a
# derived step again for the failing suites its row names; where it cannot - the
# runner named no failing suite, the plan has no path-scoped spelling, a step
# keeps only a digest - it runs nothing and names each red step in `notRun`
# with its reason (`base_unrunnable`). That is structural, like a moved HEAD: no
# later measurement can answer it either, so stopping on it would stop every
# such red for good with nothing for `measure-base` to change. So it is
# `measurable` False and keeps reading `no-base`, and the red goes to the writer
# as a red with no base reading always did. The unknown stop stays for a base
# run that was started and then cut, killed, failed, or left no row.
#
# THE MARK IS WRITTEN FIRST, WHEREVER THE RUN IS. It is on disk before the run,
# naming the tree and every process that may be measuring in it, so a `next` or a
# background run killed during it is not followed by a second measurement, and
# the tree a kill leaves (no `finally` runs under SIGKILL) is removed at the next
# drive (`sweep_base_trees`), through the same removal question the run's own
# teardown asks.
#
# ONE WRITER PER FILE. The start's base mark (`base_file`) is `next`'s alone, so
# a second writer of that file would lose a write whenever the two interleave -
# and a background base run beside a `next` is the ordinary case under
# `wait-base` and in waves. So the background run writes its progress and its
# answer to a record of its own,
# keyed by the task and the launch (`base_progress_path`), and `next` folds that
# record into the start's mark each time it reads the mark (`base_mark`). Every
# write of either file replaces it whole (`write_json_atomic`).
#
# THE MARK DECIDES ONLY ITS OWN RED. A reading taken for one red run is applied
# to that run, or to a repeat of it, and to no other; another red of the same
# start is decided by its own row's reading, and is unknown where that names no
# base run. A mark whose base could not be measured at all (`measurable` False)
# is no mark to any other red (`unmeasurable_elsewhere`): that red's base is
# measured on its own, and the first such red goes to the writer as no-base.
#
# TWICE MOVED IN ONE START IS A STOP. Only a base unmeasurable because HEAD no
# longer held the red's code counts: the mark records that reason (`moved`,
# from `code_moved`), and a red whose steps cannot be re-run at the base
# (`base_unrunnable`) never sets it - that red goes to the writer every time
# until the start reaches the bound below, bounded by the writer rounds as it
# always was, since no stop would change what it measures. The start's mark
# carries how many earlier reds of the start had a moved-code base
# (`UNMEASURED_BEFORE`, counted by `unmeasured_before` from the mark it
# replaces); once the start counts `UNMEASURED_BOUND` of them
# (`unmeasurable_bound`), a red whose own reading names no base run
# (`base_behind`) stops as `gate-red-base-unknown`, never another automatic
# round, so neither `next` nor `auto` can loop gate - moved HEAD - gate; one
# whose reading does name a base run is decided by it, unmeasured. That one
# predicate is asked twice: of a mark just decided, and in the due branch
# BEFORE any measurement is launched, inline or in the background, so a
# sibling that keeps moving the code cannot keep relaunching.
# The count lives on the mark, so a new start (`base_held` reads only the
# current start's base launch file) counts from zero, and `measure-base`, which drops the
# mark, is the owner's own answer rather than a round the drive took.
BASE_MEASURE_VERDICTS = ("no-base", "not-knowable")
BASE_TREE_PREFIX = "audit-base-"
BASE_PROGRESS_DIRNAME = "base-runs"
BASE_MEASURE_SECONDS = _evio.FOREGROUND_BOUND_MS // 1000
BASE_RUN_VERB = "base-run"
# The start's base mark counts the bases before its own that were never
# measured here - a red whose code moved under it, or a measurement that
# stopped without a reading - and, of those, the ones that stopped.
UNMEASURED_BEFORE = "unmeasuredBefore"
STOPPED_BEFORE = "stoppedBefore"
# How many such bases one start takes before it asks instead.
UNMEASURED_BOUND = 2
# What a start's measurements counted, carried across `measure-base`, which
# drops the mark that held the count (`tried_before`).
BASE_TRIED = "baseTried"
# THE START'S BASE MARK IS ITS BASE LAUNCH'S OWN FILE, beside the gate's launch
# (`launch_path`) and named the same way, by the task and its start: `{"value":
# the mark, or null once dropped, BASE_TRIED: what the start counted}`. One
# writer, `next`; the background run writes its own record (`base_progress_path`),
# which `base_mark` folds in. A file of an earlier start is that start's mark,
# read only to give back what it named (`base_any_start`).
BASE_SUFFIX = ".base.json"


def base_file(ctx, task_id, start):
    """The base launch file of `task_id`'s start `start` (a `start_key`)."""
    return os.path.join(sessions_dir(ctx), "drive", "%s.%s%s" % (
        re.sub(r"[^A-Za-z0-9._-]", "_", str(task_id)), start, BASE_SUFFIX))


def _base_body(path):
    """What a base launch file holds, {} when there is none or it does not read
    as one."""
    body = read_handout(path)
    return body if isinstance(body, dict) else {}


def base_held(ctx, task):
    """The base mark of `task`'s current start, or None."""
    return _base_body(base_file(ctx, task["id"], start_key(task))).get("value")


def base_entries(ctx, task_id):
    """`[(start, value)]` - every base launch file of `task_id`, by start."""
    stem = "%s." % (re.sub(r"[^A-Za-z0-9._-]", "_", str(task_id)),)
    try:
        names = sorted(os.listdir(os.path.join(sessions_dir(ctx), "drive")))
    except FileNotFoundError:
        return []
    return [(name[len(stem):-len(BASE_SUFFIX)], _base_body(os.path.join(
        sessions_dir(ctx), "drive", name)).get("value")) for name in names
        if name.startswith(stem) and name.endswith(BASE_SUFFIX)]


def phase_base_marks(ctx):
    """`[(task id, start, mark)]` - every base mark the phase's tasks hold, of
    any start, that names one: what the sweep of trees left behind and of
    claims given back reads."""
    try:
        tasks = _tasks(load_phase(ctx)[1])
    except (OSError, ValueError):
        return []
    return [(t["id"], start, value) for t in tasks
            for start, value in base_entries(ctx, t["id"]) if value is not None]


def base_any_start(ctx, task):
    """The newest base mark `task` holds, whatever start it was made under -
    for giving back what a replaced mark named."""
    held = [value for _start, value in sorted(base_entries(ctx, task["id"]))
            if value is not None]
    return held[-1] if held else None


def put_base(ctx, task, value, tried=None):
    """Write `value` as the base mark of `task`'s current start, keeping what
    the start counted unless `tried` replaces it."""
    path = base_file(ctx, task["id"], start_key(task))
    body = _base_body(path)
    body["value"] = value
    if tried is not None:
        body[BASE_TRIED] = tried
    os.makedirs(os.path.dirname(path), exist_ok=True)
    write_json_atomic(path, body)


# --- every wait for a base run has an exit ----------------------------------------
# A LAUNCH WHOSE RECORDED PID READS PRESENT IS NOT WAITED ON FOR EVER. A pid is
# a number the system hands out again, and a pid whose state cannot be read
# (another user's process, a sandbox refusing `ps`) reads present
# (`_locks.liveness`, "unverified"), so a run killed outright could hold its red
# until an unrelated process exited. Two facts end that wait, each said as
# the reason the launch is read as cut short (`base_liveness`):
#
#   the process holding a recorded pid started after the record named it
#   (`process_started`, against `PIDS_AT`, the moment of the write that named
#   the pids, with `START_SLACK_SECONDS` for the two clocks' granularity):
#   it is not the run's. Linux gives the start in /proc, every other POSIX
#   system through `ps -o lstart=`; Windows gives the drive none, and a start
#   that cannot be read decides nothing - the bound below is the exit there;
#
#   the wait has passed the bound the run's own steps set (`run_bound`): the
#   gate runner holds every step it runs to its step timeout
#   (`STEP_TIMEOUT_SECONDS`), so a run of N red steps measures for at most N of
#   them, and `_evidence_io.FOREGROUND_BOUND_MS` - the bound the drive already
#   keeps a gate in the foreground by - is allowed for the tree it builds and
#   removes around them. No mean decides it: the recorded mean is what sent
#   the base to the background, and a bound under the runner's own would cut
#   short a run that is slow and still measuring.
#
# A launch read as cut short is read as a killed one is: its tree removed, its
# claim given back - forced, since the present pid holding the claim is not
# the run's - and the base-unknown decision asked. Nothing is killed: a run
# past the step timeout the runner holds it to is measuring nothing. The wait
# says how long it has waited and when the bound falls (`base_wait_said`).
STEP_TIMEOUT_SECONDS = 3600
PIDS_AT = "pidsAt"
RAN_AT = "ranAt"
BOUND_KEY = "boundSeconds"
BOUND_BASIS_KEY = "boundBasis"
# Why a launch whose pids read present was read as cut short, on its mark.
CUT_BY_KEY = "cutBy"
START_SLACK_SECONDS = 1
PS_SECONDS = 5


def run_bound(steps, what="red"):
    """`(seconds, basis)` - how long a run of `steps` gate steps (`what`
    names them) can go on measuring before the runner's own step timeout has
    stopped every one of them, and the sentence saying so."""
    steps = max(1, int(steps or 0))
    allowed = _evio.FOREGROUND_BOUND_MS // 1000
    return (steps * STEP_TIMEOUT_SECONDS + allowed,
            "%d %s step(s), each held to the gate runner's %d s step timeout, "
            "and %d s - the foreground bound - for what runs around them"
            % (steps, what, STEP_TIMEOUT_SECONDS, allowed))


def process_started(pid):
    """`(moment, basis)` - the epoch second the process holding `pid` started,
    and what says so; `(None, why)` where the platform gives no start this
    drive reads, or the reading failed. Linux: the start field of
    /proc/<pid>/stat, in clock ticks after the boot time /proc/stat names.
    Other POSIX systems: `ps -o lstart=` in the C locale. Windows: none."""
    if os.name == "nt":
        return None, "Windows gives this drive no process start time"
    stat = os.path.join(os.sep, "proc", str(pid), "stat")
    if os.path.isdir(os.path.join(os.sep, "proc", "self")):
        try:
            with open(stat, encoding="utf-8", errors="replace") as fh:
                ticks = int(fh.read().rpartition(")")[2].split()[19])
            with open(os.path.join(os.sep, "proc", "stat"),
                      encoding="utf-8") as fh:
                boot = [int(ln.split()[1]) for ln in fh
                        if ln.startswith("btime ")][0]
            return (boot + ticks / float(os.sysconf("SC_CLK_TCK")),
                    "/proc/%s/stat" % (pid,))
        except (OSError, ValueError, IndexError) as exc:
            return None, "/proc/%s/stat could not be read (%s)" % (pid, exc)
    try:
        done = subprocess.run(["ps", "-o", "lstart=", "-p", str(int(pid))],
                              capture_output=True, timeout=PS_SECONDS,
                              env=dict(os.environ, LC_ALL="C", LANG="C"))
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        return None, "ps could not be run (%s)" % (exc,)
    text = done.stdout.decode("utf-8", "replace").strip()
    try:
        return (time.mktime(time.strptime(" ".join(text.split()),
                                          "%a %b %d %H:%M:%S %Y")),
                "ps -o lstart= -p %s" % (pid,))
    except ValueError:
        return None, "ps -o lstart= -p %s answered %r (exit %d)" % (
            pid, _clip(text, 60), done.returncode)


def bound_deadline(held):
    """The epoch second the bound of the base launch `held` falls - its
    `BOUND_KEY` after the moment its run said it ran, else after its
    hand-out - or None for a launch that recorded no bound, or whose run has
    not started: a run nobody started is not measuring, and its `run:` line
    is the way out."""
    held = held if isinstance(held, dict) else {}
    since = held.get(RAN_AT) or held.get("at")
    moment = _evio.stamp_moment(since) if since else None
    bound = held.get(BOUND_KEY)
    if not held.get("ran") or moment is None \
            or not isinstance(bound, (int, float)) or isinstance(bound, bool):
        return None
    return moment + bound


def base_liveness(held):
    """`(running, cut)` - the pids the base mark `held` names whose run may
    still be going, and why a mark whose pids read present is read as cut
    short (None when it is not): each pid but this process's that `_locks`
    does not read as gone, less one whose process started after the write
    that named it; and none once the launch's bound has fallen
    (`bound_deadline`)."""
    held = held if isinstance(held, dict) else {}
    present = [pid for pid in held.get("pids") or []
               if pid != os.getpid() and _locks.pid_alive(pid) is not False]
    if not present:
        return [], None
    named = _evio.stamp_moment(held[PIDS_AT]) if held.get(PIDS_AT) else None
    later = []
    if named is not None:
        for pid in present:
            began, _basis = process_started(pid)
            if began is not None and began > named + START_SLACK_SECONDS:
                later.append((pid, began))
    running = [pid for pid in present if pid not in dict(later)]
    if not running:
        return [], ("pid %s is held by a process started at %s, after the "
                    "launch named it at %s, so it is not the run's" % (
                        ", ".join("%s" % (p,) for p, _b in later),
                        _utc_of(later[0][1]), held.get(PIDS_AT)))
    deadline = bound_deadline(held)
    if deadline is not None and ci_now() >= deadline:
        return [], ("pid %s still reads present at %s, past the bound of "
                    "%d s that fell at %s - %s - so the run is measuring "
                    "nothing" % (", ".join("%s" % (p,) for p in running),
                                 _utc_of(ci_now()), held.get(BOUND_KEY),
                                 _utc_of(deadline),
                                 held.get(BOUND_BASIS_KEY) or "its basis was "
                                 "not recorded"))
    return running, None


def _utc_of(moment):
    """The epoch second `moment` as the drive's stamps spell one."""
    return datetime.datetime.fromtimestamp(
        moment, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def base_measure_due(ctx, task, row, runs, elsewhere=None):
    """Whether the red run `row` - standing for the red runs `runs`
    (`red_runs`) - is to have its base measured: its reading has no comparable
    base run, names the head it ran at, and the start holds no base mark that
    could decide it (`unmeasurable_elsewhere`) - or holds a finished one taken
    for another red while `elsewhere` (`base_need`) says the base recorded for
    this red's commit and step set was measured for another red too
    (`decided_elsewhere`)."""
    reading = (row or {}).get(_evio.BASE_RED_KEY)
    held = base_held(ctx, task)
    return (isinstance(reading, dict) and bool((row or {}).get("runId"))
            and reading.get("verdict") in BASE_MEASURE_VERDICTS
            and bool(reading.get("head"))
            and (held is None or unmeasurable_elsewhere(held, runs)
                 or decided_elsewhere(held, runs, elsewhere)))


def decided_elsewhere(held, runs, elsewhere):
    """Whether the start's base mark `held` is a finished measurement taken for
    a red other than `runs` while `elsewhere` names the base recorded for them
    as measured for another red: that base carried the recorder's writes of
    its own red, so a base is owed for this one."""
    return (elsewhere is not None and isinstance(held, dict)
            and bool(held.get("done")) and not (mark_reds(held) & set(runs)))


# --- when a base run is needed at all ------------------------------------------
# A BASE RUN IS NEEDED ONLY WHEN A RED COULD PREDATE THE TASK, and that is three
# facts of the records, never a guess: the task gate is red; some failing suite
# of it is not a file this task's `tests.add` created - one absent at the base
# commit, whose cases cannot predate the task (`own_red`); and no clean-tree run
# of every red step at that commit is recorded (`_evidence_io.base_unmeasured`,
# over the one reader, which gives back a base run kept on a red's record in the
# plan as it gave back its ledger row). Where one of the last two is not so, no
# base run is started and the decision names which (`base_need`).
#
#   known                           assumed  base run  the red is decided on
#   every failing suite created     nothing  none      its own row's reading,
#     by tests.add, absent at base                       said as the task's own
#   every red step measured at the  nothing  none      that run: the row's own
#     commit, the row reads it                           reading
#   ...measured, the row's reading  nothing  none      `--base-of --kept-only`,
#     predates the kept run                              read again, nothing run
#   anything else - a suite named   nothing  one, per  the measured reading, as
#     by no runner, a file git        commit            before; while a background
#     cannot place at the base,                         one runs, the red waits
#     a step the base never ran                         for it (`wait-base`)
#
# A file git cannot answer for, a head it cannot resolve, or a red step whose
# runner named no suite is not a created file: the red then may predate the
# task, so the base is measured rather than the red charged to the task. The
# question is asked of the RUNNER's path, from the directory the gate ran in,
# spelled from the checkout's top through `_config.plan_to_git`: only a regular
# file there that no path of the base commit's tree names under the
# filesystem's own comparison, and that git's rename and copy detection pairs
# with no base file, is created (`absent_at`). A symlink runs its target's
# cases, a renamed or copied base file holds its cases, and a case-insensitive
# filesystem reads another letter case as the base's file, so each measures; a
# suite list cut at its bound may hold an old suite past the cut, so it
# measures too.
#
# A BASE RUN THAT IS SKIPPED, UNREAD OR STILL RUNNING NEVER CHANGES WHO A RED
# IS CHARGED TO, and never costs the task anything a measured base would not
# have. A red waits for its base: while the start's base mark is launched and
# not ended, `base_gate` prints `wait-base` and nothing else, so no decision
# about the red exists to answer. Once it ends, the red is read back over what
# it measured. And the one place answers are applied refuses every answer that
# spends (`ANSWER_SPENDS`) while the start's own base mark says its base is
# unmeasured (`base_refusal`), whatever decision is staged there.
#
# THESE SITES DECIDE BY THEIR OWN CONDITION, and none of them can charge a red
# to the task: a red whose every failing suite the task created is read on its
# own row's reading (`own_red`); a kept base that would not read back falls to
# what this start measured, else is unknown in the refusal's words
# (`kept_reading`); and a red of a later start at a commit an earlier start's
# launch still measures joins that launch and waits on it (`running_at`).
# None of them takes an answer, so none can spend.


# WHAT EACH ANSWER SPENDS of the task: an answer that starts the task again
# (`start_task`) spends an attempt of `meta.maxAttempts`; a `resume` of a red,
# a refused proof or an unanswered clause sends the writer's session a round,
# which MAX_RESUME_ROUNDS counts rather than the attempts; every other spends
# none. Keyed by the answer, and by `(decision, answer)` where one word has a
# cost of its own there (`answer_spends`); none does now, since every `resume`
# sends a writer session a round. The rule lines of STEPS say the same in words, and the
# drive's suite holds each such word to this table through a reading built
# from these words; the lines are not built from it, since each sits in a
# sentence about its own decision.
SPENDS_ATTEMPT = "an attempt"
SPENDS_ROUND = "a session round"
ANSWER_SPENDS = {
    "accept": None, "block": None, "booted": None, "carry": None,
    "close": None, "confirm": None, "continue": None, "decline": None,
    "discard": None, "file": None, "fix": None, "leave": None,
    "measure-base": None, "no-change": None, "no-ff": None, "not-asked": None,
    "not-reachable": None, "one-more-round": None, "override": None,
    "re-review": None,
    "recheck": None, "redispatch": None, "redo": None, "rerun": None,
    "resume": SPENDS_ROUND, "retry": SPENDS_ATTEMPT, "sign-off": None,
    "widen": None}
# The key the start's base mark carries while a red decided over it is
# unknown and its base can still be measured - stopped before a reading, or
# measured for another red (`base_still_open`). A base settled as
# unmeasurable for this red, or a start past UNMEASURED_BOUND, is measured as
# far as it ever will be, and the mark carries none.
BASE_OPEN_KEY = "baseOpen"


def answer_spends(answer, decision=None):
    """What `answer` to `decision` spends of the task (`ANSWER_SPENDS`), None
    for nothing: the pair's own entry where the table holds one, else the
    answer's. An answer the table does not hold raises KeyError."""
    if (decision, answer) in ANSWER_SPENDS:
        return ANSWER_SPENDS[(decision, answer)]
    return ANSWER_SPENDS[answer]


def decision_mark(ctx, pending):
    """The base mark of the start `pending` was asked for, read off its base
    launch file by the task and start the decision names - None when it holds
    none."""
    if not (pending or {}).get("task") or (pending or {}).get("start") is None:
        return None
    return _base_body(base_file(ctx, pending["task"], pending["start"])).get("value")


def base_open_of(held, pending):
    """Which way the base `held` - the start's own mark - leaves the red of
    `pending` unmeasured: `running` while its launch has not ended, `unknown`
    while a red decided over it is unknown and its base can still be measured
    (`BASE_OPEN_KEY`), `unrecorded` for an unknown red with no mark to say
    what its base stands on - which fails closed - else None."""
    if not isinstance(held, dict):
        return ("unrecorded" if (pending or {}).get("decision")
                == "gate-red-base-unknown" else None)
    if held.get("background") and not held.get("done"):
        return "running"
    return "unknown" if held.get(BASE_OPEN_KEY) else None


def base_refused(held, pending, answer):
    """Whether `answer` to `pending` is one the drive refuses: it spends, and
    the start's base mark `held` leaves the base unmeasured (`base_open_of`).
    The one predicate the refusal and the printed decision both ask."""
    return answer_spends(answer, (pending or {}).get("decision")) is not None \
        and base_open_of(held, pending) is not None


def answers_open(held, pending):
    """The answers of `pending` the drive takes now, in DECISIONS' order: none
    the base mark `held` refuses (`base_refused`), and no resume of an unknown
    red that records no writer session to send it to - the one list the
    printed decision, the base's refusal and the session refusal name."""
    options, _needs = DECISIONS[pending["decision"]]
    gone = _decide.withheld(pending)
    return tuple(o for o in options if not base_refused(held, pending, o)
                 and o not in gone
                 and not (o == "resume" and not pending.get("session")
                          and (pending["decision"] == "gate-red-base-unknown"
                               or pending["decision"] == "no-executor-return")))


def base_still_open(ctx, task, text, unknown):
    """Whether the base of a red decided unknown can still be measured, so its
    start's mark carries `BASE_OPEN_KEY`: not when the red is known, and not
    for a base measured as unmeasurable for this red or a start past the
    bound, which nothing measures again."""
    if unknown is None:
        return False
    held = base_held(ctx, task)
    return not (unmeasurable_bound(held) or (unmeasurable(held) and mark_reds(
        held) & red_runs(text, None)))


def base_refusal(ctx, pending, answer):
    """The refusal of `answer` to `pending` while the start's base mark leaves
    the base of its red unmeasured (`base_refused`), else None: nothing is
    written, the decision still waits. Its words say which way the base
    stands - read off the mark as it is now - which answers are open, and when
    the others open."""
    mark = decision_mark(ctx, pending)
    if not base_refused(mark, pending, answer):
        return None
    options, _needs = DECISIONS[pending["decision"]]
    known = base_open_of(mark, pending)
    held = mark if isinstance(mark, dict) else {}
    if known == "running" and not held.get("ran"):
        stands = "its base run, handed out at %s, has not started" % (
            held.get("at"),)
    elif known == "running" and base_running(held):
        stands = "its base run, launched at %s, is still measuring" % (
            held.get("at"),)
    elif known == "running":
        stands = "its base run stopped before it left a reading"
    elif known == "unrecorded":
        stands = "no base mark of this start says what its base stands on"
    else:
        stands = "its base is not measured"
    later = [o for o in options if base_refused(mark, pending, o)]
    when = ("once that base run ends with a reading" if known == "running"
            else "once the base is measured%s" % (
                " (--answer measure-base)" if "measure-base" in options
                else ""))
    return ("--answer %s refused, nothing spent: it spends %s, and %s's red is "
            "not known to be the task's - %s. Open now: %s; %s opens %s" % (
                answer, answer_spends(answer, pending.get("decision")),
                pending.get("task"), stands,
                "|".join(answers_open(mark, pending)), "|".join(later), when))


def red_decision_name(ctx, task, reading, unknown):
    """The decision a red task gate is asked, read off what decides it: red at
    base (`gate-red-base`), a base nobody can know (`gate-red-base-unknown`),
    the resume of the recorded writer session while a round is left
    (`gate-red-writer`), else plain `gate-red`, whose retry spends an attempt.
    The one reading `gate_red_decision` takes."""
    if (reading or {}).get("verdict") == "base-only":
        return "gate-red-base"
    if unknown is not None:
        return "gate-red-base-unknown"
    if recorded_session(task) is not None \
            and writer_state(ctx, task)["resumes"] < MAX_RESUME_ROUNDS:
        return "gate-red-writer"
    return "gate-red"


# The key a start's base mark names the red it JOINED under - the red of a later
# start at the commit an earlier start's base run was still measuring - and the
# status of that red, which `base_gate` reads back once the run ends.
JOINED_KEY = "joinedFor"
JOINED_STATUS_KEY = "joinedStatus"
JOINED_UNREAD = ("the base run %s this red joined measured run %s's red; a base "
                 "run is read back only against the red it was launched for, so "
                 "this red was not read against it")


def mark_reds(held):
    """The red runs the base mark `held` measures for: the one it was launched
    for and the one a later start joined it with."""
    held = held if isinstance(held, dict) else {}
    return set([held.get("of"), held.get(JOINED_KEY)]) - set([None])


def running_at(ctx, task, row):
    """An earlier start's background base launch still measuring the commit
    the red run `row` ran at - folded with what its run recorded - else None.
    A mark of THIS start, or one naming no commit, is none."""
    prior = base_any_start(ctx, task)
    if base_held(ctx, task) is not None \
            or not (isinstance(prior, dict) and prior.get("background")):
        return None
    folded, _final = fold_progress(ctx, task["id"], prior)
    head = ((row or {}).get(_evio.BASE_RED_KEY) or {}).get("head")
    if base_waiting(folded) and head and folded.get("head") \
            and _evio.same_head(folded["head"], head):
        return folded
    return None


def join_base(ctx, task, row, held):
    """Make `held`, the running launch `running_at` found, this start's base
    mark, measuring the red run `row` too: no second run of that commit is
    started, and the launch's own `base-run` folds into this mark as into the
    first."""
    joined = dict((k, v) for k, v in held.items() if k != "decided")
    # The earlier start's round is not this one's: the mark is this start's
    # now, taken over the round its red was measured on.
    joined.update(round_now(ctx, task), **{JOINED_KEY: row.get("runId"),
                                           JOINED_STATUS_KEY: row.get("status")})
    put_base(ctx, task, joined)
    ctx["did"].append("%s's red %s joins the base run %s at %s for run %s, %s; "
                      "no second run is started" % (
                          task["id"], row.get("runId"),
                          "launched" if held.get("ran") else "handed out",
                          held.get("at"), held.get("of"),
                          "still measuring its commit" if held.get("ran")
                          else "not started yet"))


# What the skip of a red whose failing suites the task created knows: the
# files are the task's and the base commit lacks them. What they import or
# load - and so where their cases come from - is not read.
OWN_RED_WHY = ("no base run is started: every failing suite (%s) is a file "
               "this task's tests.add created - absent at base %s; where its "
               "cases come from is not read")
KEPT_BASE_WHY = ("no base run is started: every red step was measured at base "
                 "%s already (%s), and a second run of them there measures "
                 "the same")
# The key a reading `base_reading_for` hands the decision carries the sentence
# above under, in memory only: the row's own reading is never rewritten.
NOT_MEASURED_KEY = "notMeasured"


def own_red(ctx, task, row, tree=None):
    """The sentence saying no base run is owed because every failing suite of
    the red run `row` is a file `task`'s `tests.add` created - named by it, in
    the directory the gate ran in (`member_project` of `tree`), and absent at
    the run's head by the runner's own path (`absent_at`) - else None: a red
    step whose runner named no suite or whose suite list was cut, a suite
    `tests.add` does not name, a file present at that commit, or any answer
    git gives but a clean not-found is a red that may predate the task."""
    added = _fr.tests_add_files(task)
    head = ((row or {}).get("testedState") or {}).get("head")
    red = [st for st in (row or {}).get("steps") or []
           if _evio._counts_as_failed(st)]
    if not (added and head and red) or any(
            not _evio.named_failing_suites([st]) or _evio.suites_cut(st)
            for st in red):
        return None
    suites = sorted(set(_evio.named_failing_suites(red)))
    if any(_evio.resolve_named(s, added)[0] is None for s in suites):
        return None
    where = member_project(ctx, tree) or ctx["project"]
    if not all(absent_at(where, head, s) for s in suites):
        return None
    return OWN_RED_WHY % (", ".join(suites), head[:12])


def absent_at(where, head, path):
    """Whether the runner's `path` - a file in `where`, the directory the gate
    ran in - is a file the task CREATED since commit `head`: a regular file
    (a symlink runs its target's cases, so it measures), whose repository
    path no file of `head`'s tree has under the filesystem's own comparison
    (`folds_case`: a case-insensitive filesystem reads another letter case as
    the same file), and which git's rename and copy detection pairs with no
    file of `head` (`created_since`). False for every other answer, and for
    every git answer but a clean one: an unknown head, a path outside the
    repository, git that would not start."""
    full = os.path.join(where, path)
    if os.path.islink(full) or not os.path.isfile(full):
        return False
    code, out, _err = carry_git(where, ["rev-parse", "--show-toplevel"],
                                _own_index_env())
    if code != 0:
        return False
    top = out.decode("utf-8", "replace").strip()
    hc = _loader.load_hooks_config(modname="audit__config")
    # The runner's path, spelled from `where`, as git spells it from the top.
    rel = hc.plan_to_git(path.replace(os.sep, "/"), top, where)
    code, out, _err = carry_git(where, ["ls-tree", "-r", "--full-tree",
                                        "--name-only", "-z", head])
    if code != 0 or rel is None:
        return False
    fold = folds_case(full, where, path)
    key = (lambda name: name.casefold()) if fold else (lambda name: name)
    names = set(key(n.decode("utf-8", "replace"))
                for n in out.split(b"\0") if n)
    return key(rel) not in names and created_since(where, top, head, rel, key)


def folds_case(full, where, path):
    """Whether the filesystem holding `full` (`where`/`path`) reads `path`
    spelled in the other letter case as the same file - asked of the file
    itself. A path with no letter to swap cannot differ in case, and reads
    as not folding."""
    other = os.path.join(where, path.swapcase())
    if other == full:
        return False
    try:
        return os.path.samefile(full, other)
    except OSError:
        return False


def created_since(where, top, head, rel, key):
    """Whether git, asked with rename and copy detection over a scratch copy
    of the index holding `rel` as an intent to add, lists the path `rel` - as
    git spells it from `top`, the checkout's top - as ADDED since `head`, not
    the far end of a rename or a copy of a file `head` holds. Each path git
    prints is spelled from `where` (`_config.git_to_plan`) and compared with
    `rel` spelled the same way, under `key`, the filesystem's own comparison.
    The real index is never written. False for every other answer, and for
    any git or filesystem failure."""
    code, out, _err = carry_git(where, ["rev-parse", "--git-path", "index"],
                                _own_index_env())
    if code != 0:
        return False
    index = out.decode("utf-8", "replace").strip()
    index = index if os.path.isabs(index) else os.path.join(where, index)
    scratch = tempfile.mkdtemp(prefix="drive-created-")
    try:
        copy = os.path.join(scratch, "index")
        if os.path.isfile(index):
            shutil.copyfile(index, copy)
        env = dict(_own_index_env(), GIT_INDEX_FILE=copy)
        # Matched as the filesystem compares, so a file spelled on disk in
        # another letter case than the runner's is the one added.
        magic = "top,icase" if key("A") == key("a") else "top"
        code, _out, _err = carry_git(where, [
            "add", "-N", "--", ":(%s)%s" % (magic, rel)], env)
        if code != 0:
            return False
        code, out, _err = carry_git(where, [
            "diff", "-M", "-C", "--find-copies-harder", "--name-status", "-z",
            head, "--"], env)
    except OSError:
        return False
    finally:
        shutil.rmtree(scratch, ignore_errors=True)
    if code != 0:
        return False
    hc = _loader.load_hooks_config(modname="audit__config")
    return created_in(out.decode("utf-8", "replace").split("\0"),
                      hc.git_to_plan(rel, top, where), key,
                      lambda name: hc.git_to_plan(name, top, where))


def created_in(fields, path, key, spell):
    """Whether the `--name-status -z` listing `fields` holds `path` as added:
    an `A` entry naming it, and no rename or copy whose far end it is - each
    path the listing names spelled as `path` is (`spell`) and compared under
    `key`."""
    added, at = False, 0
    while at < len(fields) and fields[at]:
        status = fields[at]
        width = 3 if status[:1] in ("R", "C") else 2
        names = fields[at + 1:at + width]
        if names and key(spell(names[-1])) == key(path):
            added = status == "A"
            if not added:
                return False
        at += width
    return added


def base_need(ctx, task, row, tree=None):
    """`(why_not, stale, elsewhere)` - why no base run is owed for the red run
    `row`, or None when one is; `stale`, True when the reason is a
    measurement recorded after the row's own reading was taken, so the
    reading is to be taken again over it (`kept_reading`); and `elsewhere`,
    the sentence saying a base run is owed because the one recorded for the
    red's commit and step set was measured for another red (`measured_for`)
    and the row's reading names suites that base left not comparable for
    that reason alone (`_evidence_io.BASE_UNCARRIED_KEY`), else None - a
    `not-knowable` of any other cause a second base run of the same commit
    and step set answers no differently. The table above is the rule; `tree`
    is the member tree the gate ran in, None for the project."""
    reading = (row or {}).get(_evio.BASE_RED_KEY)
    own = own_red(ctx, task, row, tree)
    if own is not None:
        return own, False, None
    head = ((row or {}).get("testedState") or {}).get("head")
    try:
        rows = recorded_runs(ctx)["rows"]
    except Exception:                                          # noqa: BLE001
        return None, False, None
    missing = _evio.base_unmeasured((row or {}).get("steps"), head,
                                    (row or {}).get("taskId"), rows)
    if missing is None or missing:
        return None, False, None
    runs = kept_base_runs(
        [st for st in row.get("steps") or [] if _evio._counts_as_failed(st)],
        head, row.get("taskId"), rows)
    newest = runs[-1] if runs else {}
    if (reading or {}).get(_evio.BASE_UNCARRIED_KEY) \
            and not any(measured_for(run, row, rows) for run in runs):
        measured = sorted(set(str(run[_evio.BASE_OF_KEY]) for run in runs
                              if run.get(_evio.BASE_OF_KEY)))
        return None, False, ELSEWHERE_BASE_WHY % (
            row.get("taskId"), runs_named(runs),
            ", ".join(measured) or "no run it names")
    stale = not (base_behind(reading) and newest.get("runId")
                 and str(reading.get("run")) == str(newest.get("runId")))
    return KEPT_BASE_WHY % (str(head)[:12], runs_named(runs)), stale, None


def kept_base_runs(red, head, task_id, rows):
    """The base runs that measured the red steps `red` at commit `head`, once
    each, newest last (`_evidence_io.oldest_first`) - the runs the base
    reading (`run-test-gate.base_red`) reads them against: the whole-step run
    `_evidence_io.base_row_for` finds for a step it answers by name, and for a
    declared step answered suite by suite (`_evidence_io._suites_unmeasured`)
    the per-suite run of each suite it named (`suite_base_run`). The two
    readers ask one rule, so this names the runs `base_unmeasured` counted."""
    base = _evio.base_row_for(red, head, task_id, rows)
    base_steps = [st for st in (base or {}).get("steps") or []
                  if isinstance(st, dict)]
    found = []
    for step in red:
        if _evio.base_step(base_steps, step) is not None or \
                _evio._suites_unmeasured(step, head, task_id, rows) is None:
            found += [base] if base is not None else []
            continue
        found += [run for run in (
            _evio.suite_base_run(rows, head, task_id, step, suite)
            for suite in _evio.named_failing_suites([step]))
            if run is not None]
    by_id = {}
    for run in found:
        by_id[str(run.get("runId"))] = run
    return _evio.oldest_first(list(by_id.values()))


def runs_named(runs):
    """`run <id>` or `runs <id>, <id>` for the base runs `runs`, each run
    whose row records no id said as that - or that no run was found."""
    ids = [str(run["runId"]) if run.get("runId") else "a run recording no id"
           for run in runs]
    if not ids:
        return "no run this ledger names"
    return "%s %s" % ("run" if len(ids) == 1 else "runs", ", ".join(ids))


# A base run recorded for the red's commit and step set that was measured for
# another red carried the recorder's writes as they stood for that red, not the
# ones this red's tree held, so it charges this red nothing
# (`run-test-gate.uncarried`) and a base is measured for this red.
ELSEWHERE_BASE_WHY = ("%s's red read not-knowable against base %s, "
                      "measured for run %s, which did not carry the recorder's "
                      "writes this red's tree held; its base is measured for it")


def measured_for(base, row, rows):
    """Whether the base run `base` was measured for the red run `row`: its
    `baseOf` names `row`'s run or the run `row` repeats
    (`_evidence_io.measured_row`)."""
    measured = str((base or {}).get(_evio.BASE_OF_KEY) or "")
    if not measured:
        return False
    source = _evio.measured_row(rows, row) or {}
    return measured in (str((row or {}).get("runId") or ""),
                        str(source.get("runId") or ""))


def kept_reading(ctx, phase, row):
    """The red run `row` read again against the base run already measured for
    its commit and step set - `run-test-gate.py --base-of --kept-only`, which
    runs nothing - or None, beside the reason, when it did not answer."""
    code, out, err = run_verb(ctx, "run-test-gate.py", [
        ctx["manifest"], phase["id"], "--base-of", row["runId"], "--kept-only",
        "--json", "--project-dir", ctx["project"]])
    try:
        answer = json.loads(out) if code == E_OK else None
    except ValueError:
        answer = None
    reading = (answer or {}).get(_evio.BASE_RED_KEY) \
        if isinstance(answer, dict) else None
    if not isinstance(reading, dict):
        return None, ("its kept base was not read again: run-test-gate.py "
                      "--base-of --kept-only exited %d (%s)"
                      % (code, _clip((err or out or "").strip(), 160)))
    return reading, None


def unmeasurable(held):
    """Whether the base mark `held` is a finished measurement that could not
    be taken at all - HEAD no longer held the code the red ran on, or no red
    step could be run again at the base (`measure_base`'s `measurable`
    False)."""
    return (isinstance(held, dict) and bool(held.get("done"))
            and held.get("measurable") is False)


def moved_unmeasurable(held):
    """Whether `held` is unmeasurable (`unmeasurable`) because HEAD no longer
    held the code its red ran on (`moved`, set from `code_moved`) - never a
    red whose steps could not be re-run at the base."""
    return unmeasurable(held) and held.get("moved") is True


def stopped_unread(held):
    """Whether `held` is a finished measurement of a base that could be
    measured and left no reading with a base run behind it - the run failed,
    answered nothing, or was killed or cut short (`unknowable`)."""
    return (isinstance(held, dict) and bool(held.get("done"))
            and held.get("unknowable") is True
            and held.get("measurable") is not False)


def unmeasured_before(prior):
    """How many bases of this start were never measured, up to and including
    the start's mark `prior`: what it counted before itself
    (`UNMEASURED_BEFORE`), and itself when its code moved
    (`moved_unmeasurable`) or its measurement stopped without a reading
    (`stopped_unread`). `base_held` answers None for a mark of an earlier
    start, so a new start counts from zero."""
    if not isinstance(prior, dict):
        return 0
    return (int(prior.get(UNMEASURED_BEFORE) or 0)
            + (1 if moved_unmeasurable(prior) or stopped_unread(prior) else 0))


def stopped_before(prior):
    """Of `unmeasured_before(prior)`, the measurements that stopped without a
    reading (`STOPPED_BEFORE`, and `prior` itself)."""
    if not isinstance(prior, dict):
        return 0
    return (int(prior.get(STOPPED_BEFORE) or 0)
            + (1 if stopped_unread(prior) else 0))


def tried_before(ctx, task):
    """`{UNMEASURED_BEFORE, STOPPED_BEFORE}` for a new base mark of `task`'s
    start: counted off the mark it replaces, or - once `measure-base` has
    dropped that mark - off what the answer carried (`BASE_TRIED`), so a base
    that stops on every measurement reaches the bound the owner's own
    re-measuring would otherwise reset. A new start counts from zero."""
    prior = base_held(ctx, task)
    if isinstance(prior, dict):
        return {UNMEASURED_BEFORE: unmeasured_before(prior),
                STOPPED_BEFORE: stopped_before(prior)}
    carried = _base_body(base_file(ctx, task["id"], start_key(task))).get(BASE_TRIED)
    carried = carried if isinstance(carried, dict) else {}
    return {UNMEASURED_BEFORE: int(carried.get(UNMEASURED_BEFORE) or 0),
            STOPPED_BEFORE: int(carried.get(STOPPED_BEFORE) or 0)}


def unmeasurable_bound(held):
    """Whether the start whose mark is `held` has reached `UNMEASURED_BOUND`
    bases never measured (`unmeasured_before`): the drive then asks instead
    of measuring again, and opens the answers that spend. The one predicate
    both the due branch and the decided mark ask."""
    return unmeasured_before(held) >= UNMEASURED_BOUND


def bound_said(held):
    """The unknown sentence of a start past `unmeasurable_bound`: the base was
    never measured, and by how many tries of each kind."""
    stopped = stopped_before(held)
    moved = unmeasured_before(held) - stopped
    tries = ["%d measurement(s) of it stopped without a reading" % (stopped,)
             ] if stopped else []
    if moved:
        tries.append("%d red(s) of it had their code moved under the base"
                     % (moved,))
    return ("%s; this start's base was never measured - %s - so the drive "
            "asks rather than measuring again, and the answers that spend "
            "are open"
            % ((held or {}).get("said") or "its base was not measured",
               " and ".join(tries)))


def unmeasurable_elsewhere(held, runs):
    """Whether `held` is an unmeasurable mark (`unmeasurable`) taken for a red
    run other than `runs`. Such a mark says nothing about any other red: the
    head has moved since, or the work has, so the other red may be runnable
    at its base where the first was not. It is read as no mark at all."""
    return unmeasurable(held) and not (mark_reds(held) & set(runs))


def measure_base(ctx, phase, row, tree=None, placed=None, started=None,
                 bound=BASE_MEASURE_SECONDS):
    """`{reading, said, kept, cut, measurable}` - the red run `row` read
    against a run of its red steps at its base, measured in a detached tree
    at that commit and recorded; the did-line saying what was done; the
    holder of a tree the teardown kept (None when nothing was kept); why a
    run held to `bound` seconds was stopped there (None when it ended - and
    always with `bound` None, which holds it to none); whether a base run
    could be taken at all, False when HEAD no longer holds the code the run
    ran on (`code_moved`) and when the run answered that no red step can be
    run again at the base (`base_unrunnable`); and `moved`, True for the first
    of those two reasons only. The tree is built at the red
    run's own recorded head, never at HEAD: a commit of nothing but the
    recorder's paths moves HEAD and leaves that code as it was. `reading` is None, beside the reason, when no base
    run answered: the tree
    could not be built outside the repository, the run was stopped, or it did
    not answer. `placed(holder)` is called once the holder exists and before
    any tree is built in it, `started(pid)` once the run's process does, so
    the caller can record both before anything can kill the run."""
    want = (row.get(_evio.BASE_RED_KEY) or {}).get("head")
    moved = code_moved(ctx, want, tree_head(ctx, tree))
    if moved is not None:
        return {"reading": None, "kept": None, "cut": None, "measurable": False,
                "moved": True,
                "said": "%s's base not measured: %s" % (row.get("taskId"),
                                                        moved)}
    holder = tempfile.mkdtemp(prefix=BASE_TREE_PREFIX)
    try:
        if placed is not None:
            placed(holder)
        # At the red's own head, never at HEAD: a record commit since moved
        # HEAD without moving the code, and the red's head is the commit its
        # run sat on - the base `--base-of` measures.
        reading, said, cut, measurable = _base_in(ctx, phase, row, want,
                                                  holder, started, bound,
                                                  red_tree=tree)
    finally:
        kept, left = remove_base_tree(ctx, holder)
    if kept is not None:
        said += "; its tree %s is kept: %s" % (holder, kept)
    elif left:
        said += "; its tree %s is left behind" % (holder,)
    return {"reading": reading, "said": said, "cut": cut,
            "measurable": measurable, "moved": False,
            "kept": holder if kept is not None else None}


def code_moved(ctx, since, now):
    """None when HEAD `now` holds the code `since` held: the same commit, or
    one that differs from it only inside the paths this plugin's recorder
    writes (`_evidence_io.recorded_paths` - the plan, the journal, the filed
    returns), as a record commit does. Else the sentence saying how HEAD
    moved, or why that could not be told: a head nobody names, or git unable
    to compare the two, is never read as the same code.

    THE ONE READING of "did HEAD move under this run" wherever the run's
    subject is the code rather than the commit. git prints the paths from the
    checkout's top and the recorder names them from the project, so each
    printed path is spelled the plan's way first (`_config.git_to_plan`): a
    project nested in a larger repository leaves out its own records, and a
    path outside the project, spelled with `../`, is never one of them."""
    if not since or not now:
        return "the red run was at %s and HEAD is %s now" % (
            since or "an unrecorded head", now or "unknown")
    if _evio.same_head(since, now):
        return None
    hc = _loader.load_hooks_config(modname="audit__config")
    top = hc.checkout_top(ctx["gitRoot"]) or ctx["gitRoot"]
    code, out, err = carry_git(top, [
        "diff", "--name-only", "--no-renames", "-z", since, now])
    if code != 0:
        return ("the red run was at %s and HEAD is %s now, and git could not "
                "compare the two (%s)" % (since[:12], now[:12], err))
    recorded = _evio.recorded_paths(ctx["project"], ctx["manifest"],
                                    ctx["config"])[0]
    changed = [hc.git_to_plan(p, top, ctx["project"])
               for p in out.decode("utf-8", "replace").split("\0") if p]
    code_paths = [p for p in changed
                  if not any(p == r or p.startswith(r.rstrip("/") + "/")
                             for r in recorded)]
    if not code_paths:
        return None
    return ("the red run was at %s and HEAD is %s now, moved outside the "
            "recorder's paths: %s" % (since[:12], now[:12],
                                      _clip(", ".join(code_paths), 160)))


def remove_base_tree(ctx, holder):
    """`(kept, left)` - take a base measurement's tree down: `kept` the reason
    a tree was not removed because the shared removal question said it is not
    settled, `left` whether the holder is still on disk after the removal.

    THE ONE QUESTION every remover asks, asked of this tree too: nothing but a
    base run ever stood in it, so a move's copy beside it would be a defect to
    keep in view, never work to delete. git's registration is removed even
    when the directory is already gone, and a tree that was never registered
    makes git refuse, which removes nothing."""
    path = os.path.join(holder, "tree")
    if os.path.isdir(path):
        asked = _worktrees.tree_unsettled(path)
        if asked["unsettled"] is not False:
            return _clip(asked["why"] or "", 300), True
    # `--force` twice: git locks a tree it is still building, and a build cut
    # short leaves that lock on a tree that is this run's own.
    carry_git(ctx["gitRoot"], ["worktree", "remove", "--force", "--force", path])
    shutil.rmtree(holder, ignore_errors=True)
    return None, os.path.exists(holder)


def _base_in(ctx, phase, row, head, holder, started=None,
             bound=BASE_MEASURE_SECONDS, red_tree=None):
    """`measure_base`'s run itself, in the tree it builds under `holder`:
    `(reading, said, cut, measurable)` - `measurable` False only when the run
    answered that no red step of `row` can be run again at the base
    (`base_unrunnable`). `red_tree` is the member tree the red ran in, None
    for the project: the base carries the recorder's writes of the tree the
    red read (`--recorder-from`)."""
    path = os.path.join(holder, "tree")
    if _worktrees.within_tree(ctx["gitRoot"], holder):
        return None, ("%s's base not measured: the temp directory %s is inside "
                      "the repository" % (row.get("taskId"), holder)), None, True
    code, _out, err = carry_git(ctx["gitRoot"], [
        "worktree", "add", "--detach", "--quiet", path, head])
    if code != 0:
        return None, ("%s's base not measured: git could not build a tree at %s "
                      "(%s)" % (row.get("taskId"), head[:8], err)), None, True
    code, out, err, cut = run_verb_bounded(ctx, "run-test-gate.py", [
        ctx["manifest"], phase["id"], "--base-of", row["runId"], "--record",
        "--json", "--project-dir", ctx["project"],
        "--recorder-from", member_project(ctx, red_tree) or ctx["project"],
        "--tree", member_project(ctx, path)], bound, started)
    if cut is not None:
        return None, ("%s's base not measured inside next: run-test-gate.py "
                      "--base-of %s" % (row.get("taskId"), cut)), cut, True
    try:
        answer = json.loads(out)
    except ValueError:
        answer = None
    # No red step can be run again at the base: structural, as a moved HEAD
    # is, so not measurable and never the unknown stop - the red keeps its
    # `no-base` reading and goes to the writer.
    unrunnable = base_unrunnable(answer)
    if unrunnable is not None:
        return None, ("%s's base cannot be re-run at %s, so no base reading "
                      "is owed: %s" % (row.get("taskId"), head[:8],
                                       _clip(unrunnable, 240))), None, False
    reading = (answer or {}).get(_evio.BASE_RED_KEY) \
        if isinstance(answer, dict) else None
    if code != E_OK or not isinstance(reading, dict):
        return None, ("%s's base not measured: run-test-gate.py --base-of "
                      "exited %d (%s)" % (row.get("taskId"), code,
                                          _clip((err or out).strip(), 160))), \
            None, True
    return reading, "%s's base measured at %s in run %s: %s" % (
        row.get("taskId"), head[:8], answer.get("runId"),
        reading.get("verdict")), None, True


def base_unrunnable(answer):
    """The reasons, joined, when `run-test-gate.py --base-of`'s JSON `answer`
    ran nothing because no red step of the run can be run again at its base
    (every one in `notRun`, each with its reason); None for any other answer,
    a run that ran a step or an answer that is not that shape included."""
    if not isinstance(answer, dict) or answer.get("steps") != []:
        return None
    left = [n for n in answer.get("notRun") or [] if isinstance(n, dict)]
    if not left:
        return None
    return "; ".join("%s: %s" % (n.get("name"), n.get("reason")) for n in left)


def base_behind(reading):
    """Whether the base reading `reading` stands on a base run: a measurement
    that answered, and was read against what it recorded. `no-base` and a
    ledger nobody could read name none."""
    return isinstance(reading, dict) and bool(reading.get("run"))


def base_running(held):
    """The pids the base mark `held` names whose run may still be going
    (`base_liveness`)."""
    return base_liveness(held)[0]


def base_waiting(held):
    """Whether the base mark `held` is a measurement launched to the background
    that is still to be waited on: not finished, and either not started yet
    or started by a process that may still run."""
    return (isinstance(held, dict) and bool(held.get("background"))
            and not held.get("done")
            and (not held.get("ran") or bool(base_running(held))))


def take_base(ctx, phase, task, row, tree, keep, bound):
    """`measure_base` under the start's mark, written through `keep(**changes)`
    before anything can kill the run - the process measuring, the tree, the
    base run's own process - and once more with what the run answered:
    `done`, the reading and its parts, `measurable`, `moved` (why it was not),
    and `unknowable` when a
    base was measurable and the run left no reading with a base run behind it
    (`base_behind`). A run stopped at `bound` is not finished: its
    mark keeps `cut`, the reason, for the caller to hand the base to the
    background. The outcome is `measure_base`'s."""
    pids = [os.getpid()]
    at = _utc_stamp()
    keep(ran=True, done=False, said="measuring", pids=list(pids),
         **{RAN_AT: at, PIDS_AT: at})
    got = measure_base(ctx, phase, row, tree,
                       placed=lambda holder: keep(tree=holder),
                       started=started_keeper(ctx, task["id"], keep, pids),
                       bound=bound)
    ctx["did"].append(got["said"])
    if got["cut"] is not None:
        keep(tree=None, pids=[], said=got["said"], cut=got["cut"])
        return got
    fresh = got["reading"] if isinstance(got["reading"], dict) else None
    verdict = (fresh or {}).get("verdict")
    changes = {"done": True, "tree": None, "pids": [], "said": got["said"],
               "measurable": got["measurable"],
               "moved": got.get("moved") is True, "reading": fresh,
               "unknowable": bool(got["measurable"]) and not base_behind(fresh),
               "verdict": verdict, "run": (fresh or {}).get("run"),
               "atBase": list((fresh or {}).get("atBase") or []),
               "introduced": list((fresh or {}).get("introduced") or [])}
    if got["kept"] is not None:
        changes["kept"] = got["kept"]
    keep(**changes)
    return got


def mark_keeper(ctx, task, held):
    """`keep(**changes)` over the start's base mark `held`: each call
    updates it and writes it back (`put_base`)."""
    def keep(**changes):
        held.update(changes)
        put_base(ctx, task, dict(held))
    return keep


def started_keeper(ctx, task_id, keep, pids):
    """`started(pid)` for a base run: `pid` added to `pids` and written through
    `keep`. A write that fails is said as a warning naming the pid, never
    raised: the callback runs while the run's process is alive, and what it
    owes is the record, not the run."""
    def started(pid):
        pids.append(pid)
        try:
            # The moment of the write that names it: a process holding one
            # of these pids that started after it is not this run's.
            keep(pids=list(pids), **{PIDS_AT: _utc_stamp()})
        except (OSError, ValueError) as exc:
            warn(ctx, "%s's base run pid %s was not recorded on its mark "
                      "(%s: %s); a drive killed now cannot name that process"
                 % (task_id, pid, type(exc).__name__, exc))
    return started


def fresh_keeper(ctx, task, launch):
    """`keep(**changes)` for a background base run: each call lays `changes`
    over the run's own record (`base_progress_path`, keyed by the task and the
    launch `launch`) and writes that record whole. The run writes no other
    file - `next` folds the record into the start's mark when it reads it
    (`base_mark`) - and a launch dropped by `measure-base`, or launched again,
    carries another key, so what this run writes after that no mark reads."""
    path = base_progress_path(ctx, task["id"], launch)

    def keep(**changes):
        write_json_atomic(path, dict(read_base_progress(path), **changes))
    return keep


def launch_key(held):
    """The key a base launch's own record is filed under: its `launch` id, or
    the moment of a launch marked before launches carried one."""
    held = held if isinstance(held, dict) else {}
    return held.get("launch") or held.get("at")


def base_progress_path(ctx, task_id, launch):
    """The record the background base run of `task_id`'s launch `launch`
    writes, among the drive's working files, in a directory of its own."""
    name = _lock_alphabet("%s.%s.%s" % (ctx["phase"], task_id, launch))
    return os.path.join(drive_dir(ctx), BASE_PROGRESS_DIRNAME, name + ".json")


def _lock_alphabet(text):
    """`text` in the alphabet a lock name may carry, one character for one -
    so the spelling of a prefix is the prefix of the spelling."""
    return re.sub(r"[^A-Za-z0-9._-]", "-", text)


def read_base_progress(path):
    """The base run's record at `path`, `{}` when it has written none; a record
    that will not read raises ValueError naming it."""
    try:
        with open(path, "r", encoding="utf-8") as fh:
            body = json.load(fh)
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as exc:
        raise ValueError("a base run's record %s cannot be read (%s); remove it "
                         "and answer measure-base" % (path, exc))
    return body if isinstance(body, dict) else {}


def fold_progress(ctx, task_id, held):
    """`(mark, final)` of `fold_reading`, its liveness reading dropped."""
    mark, final, _running = fold_reading(ctx, task_id, held)
    return mark, final


def fold_reading(ctx, task_id, held):
    """`(mark, final, running)` - the base mark `held` with its background
    run's own record laid over it; that record's path when nothing will write
    it again (else None): the run said it was done, or it ran and no process it
    named is alive; and the liveness reading that decided it (`base_running`),
    None when none was taken. A mark that is not a background launch, or that
    `next` has closed, is returned as it is.

    A run seen dead is read once more after the death was seen: a run that
    wrote its answer and exited between the first read and the liveness
    check left that answer in the file. One whose pids read present and were
    read as not its own, or past its bound (`base_liveness`), is final the
    same way, the reason kept on the mark under `CUT_BY_KEY`."""
    if not (isinstance(held, dict) and held.get("background")) or held.get("done"):
        return held, None, None
    path = base_progress_path(ctx, task_id, launch_key(held))
    progress = read_base_progress(path)
    final, running = bool(progress.get("done")), None
    if not final and progress.get("ran"):
        # Read over the mark and the record together: the bound is the
        # launch's, the pids and the moments the run's.
        running, cut = base_liveness(dict(held, **progress))
        if not running:
            progress = read_base_progress(path)
            if cut is not None and not progress.get("done"):
                progress = dict(progress, **{CUT_BY_KEY: cut})
            final = True
    return dict(held, **progress), (path if final else None), running


def base_mark(ctx, task):
    """The start's base mark as `next` reads it: folded with what its
    background run recorded (`fold_progress`) and written back (`put_base`).
    A record nothing will write again is written into the mark and then
    removed, so what it said outlives it."""
    held, final = fold_progress(ctx, task["id"],
                                base_held(ctx, task))
    if not (isinstance(held, dict) and held.get("background")):
        return held
    put_base(ctx, task, held)
    if final is not None:
        drop_progress(ctx, final, bool(held.get(CUT_BY_KEY)))
    return held


def drop_progress(ctx, path, cut=False):
    """Remove a base run's record once the start's base mark holds what it said,
    and give back the claim on its launch (`claim_launch`) - a run killed
    after it recorded that it ran leaves one - through `_locks.release`,
    which refuses a claim recording another process that still runs. With
    `cut` - the launch was read as cut short while its pids read present
    (`CUT_BY_KEY`) - the release is forced: the process holding that pid is
    not the run's, or the run is past the bound its steps set. One left
    behind is folded again and changes nothing."""
    try:
        os.remove(path)
    except OSError:
        pass
    _locks.release(ctx["project"], base_lock_name(path), force=bool(cut),
                   out=lambda _line: None)


def base_lock_name(path):
    """The `_locks` name of the claim on the launch whose own record is `path`
    (`base_progress_path`): the record's name, which already carries the
    phase, the task and the launch in the lock alphabet."""
    return _locks.BASE_PREFIX + os.path.splitext(os.path.basename(path))[0]


def claim_launch(ctx, name):
    """None once this call holds `name`, the claim on one base launch, else
    the sentence saying why it does not - another run holds it, with the
    lock library's basis, or no claim could be made - which refuses the run.

    THE CLAIM IS A `_locks` LOCK, judged and taken over by its rules alone. A
    holder that is gone, or an empty claim, is taken over at once
    (`reclaim`), so a run killed between its claim and its first record never
    keeps the next one out; a live holder is refused at once, a holder whose
    state the probe could not read counts as live, and a claim naming no
    holder that can be probed is judged by the library's age bound. It is
    held for THIS call
    (`per_call`): a second `base-run` in the same process or session is
    refused like any other."""
    if not _locks.available(ctx["project"]):
        return ("no claim can be taken in %s - it is not a git repository, "
                "where the lock library keeps its claims" % (ctx["project"],))
    said = []
    code = _locks.acquire(ctx["project"], name, note="%s %s" % (
        BASE_RUN_VERB, name), wait=0, per_call=True, reclaim=True,
        out=said.append)
    if _locks.took(code):
        return None
    return " ".join(ln.strip() for ln in said) or "the lock answered %d" % (code,)


def release_launch(ctx, name):
    """Give back the claim `claim_launch` took -> None, or the sentence saying
    it was not this run's to give back any more: taken over while it measured,
    so another run may have measured beside it."""
    said = []
    code = _locks.release(ctx["project"], name, out=said.append)
    if code == 0:
        return None
    return " ".join(ln.strip() for ln in said) or "the lock answered %d" % (code,)


def release_replaced(ctx, task_id, held):
    """Give back the claim on the launch the base mark `held` names, once that
    launch is replaced - dropped by `measure-base`, or launched again over the
    mark. Only that launch's own `base-run` takes such a claim over, and a
    replaced launch is never run again, so a claim its run left when it was
    killed before it recorded that it ran would otherwise stay for good.
    Through `_locks.release`, which refuses a claim recording another process
    that still runs: a run still measuring keeps its claim, and gives it back
    itself when it ends - or, killed first, the drive's sweep gives it back
    (`release_orphaned_launches`). `held` is the mark whatever start it was taken
    under (`base_any_start`). A mark that is not a background launch names
    no claim, and nothing is released for it."""
    if not (isinstance(held, dict) and held.get("background")):
        return
    name = base_lock_name(base_progress_path(ctx, task_id, launch_key(held)))
    _locks.release(ctx["project"], name, out=lambda _line: None)


def base_argv(ctx, task):
    """The background base measurement's command, every path absolute: the
    orchestrator's shell may stand anywhere."""
    return ["python3", _loader.script_path("drive-phase.py"), BASE_RUN_VERB,
            task["id"], os.path.abspath(ctx["manifest"]),
            "--project-dir", os.path.abspath(ctx["project"])]


def launch_base(ctx, task, row, tree, why, cut=None):
    """Mark the launch of the base measurement of the red run `row` on the
    start's mark - the moment, the command, the tree it is measured from - and
    print its dispatch with `why` it goes to the background. `cut` is why an
    inline run of it was stopped, kept for the reader."""
    argv = base_argv(ctx, task)
    at = _utc_stamp()
    replaced = base_any_start(ctx, task)
    # The bound the wait on it is held to: the red steps it re-runs, each to
    # the runner's step timeout (`run_bound`).
    bound, basis = run_bound(len(_evio.red_step_names(row)))
    held = dict({"of": row.get("runId"), "status": row.get("status"),
                 # The commit it measures, which a later start's red at that
                 # commit joins rather than measuring again (`running_at`).
                 "head": (row.get(_evio.BASE_RED_KEY) or {}).get("head"),
                 "said": "launched", "verdict": None,
                 "run": None, "atBase": [], "introduced": [],
                 "background": True,
                 "at": at, "launch": "%s-%s" % (at, os.urandom(4).hex()),
                 "argv": argv, "memberTree": tree or None,
                 "ran": False, "done": False,
                 BOUND_KEY: bound, BOUND_BASIS_KEY: basis},
                **dict(tried_before(ctx, task), **round_now(ctx, task)))
    if cut is not None:
        held["cut"] = cut
    put_base(ctx, task, held)
    # After the new mark is written, so a run of the replaced launch that takes
    # the claim from here on reads its launch as replaced and measures nothing.
    release_replaced(ctx, task["id"], replaced)
    return base_said(ctx, task["id"], row.get("runId"), argv, why)


def base_said(ctx, task_id, run_id, argv, why=None):
    """The dispatch of `task_id`'s base measurement of the red run `run_id`."""
    return background_dispatch(
        "dispatch-base", task_id, argv,
        step_text("dispatch-base", task=task_id, run=run_id),
        "the base of run %s, measured in the background" % (run_id,), why)


def base_wait_said(ctx, task_id, since, argv, held=None):
    """The wait on a base measurement handed out at `since` - the moment the
    drive printed its dispatch, never a process it saw start - that has left
    no reading yet, with its command printed again as the `run:` line. Given
    the launch's mark `held`, it says how long it has waited and when the
    bound falls past which the launch is read as cut short
    (`bound_deadline`), with that bound's basis on a line of its own."""
    waited, basis = wait_words(held, since)
    lines = step_text("wait-base", task=task_id, since=since, waited=waited)
    if basis:
        lines = lines[:1] + [basis] + lines[1:]
    return background_wait(
        "wait-base", task_id, lines,
        "no base reading for %s since %s%s" % (task_id, since, waited),
        "wait for the base run to exit, then next %s --signal"
        % (drive_target(ctx),), argv)


def wait_words(held, since):
    """`(clause, basis)` for a wait on the base launch `held` handed out at
    `since`: how long it has waited and when its bound falls - or that no
    bound runs, and why - and the line saying what the bound stands on.
    `("", None)` with no mark to read, the wait's line as it was."""
    if not isinstance(held, dict):
        return "", None
    age = age_words(since) or "an unknown time"
    deadline = bound_deadline(held)
    if deadline is not None:
        return ("; waited %s, cut short at %s" % (age, _utc_of(deadline)),
                "  bound: read as cut short at %s unless it leaves a reading "
                "first - %d s after it started: %s" % (
                    _utc_of(deadline), held.get(BOUND_KEY),
                    held.get(BOUND_BASIS_KEY)))
    if not held.get("ran"):
        return "; waited %s, not started" % (age,), None
    return "; waited %s, no bound recorded on this launch" % (age,), None


def cut_short(ctx, task, held):
    """Close the start's mark of a base run that stopped before it left a
    reading - killed, or never able to write its answer, or read as cut short
    while its pids read present (`CUT_BY_KEY`, said as the reason) - as
    unknowable: no reading charges the red to either side. The mark, as
    written."""
    said = ("%s's base not measured: %s" % (
        task["id"], held.get(CUT_BY_KEY) or "the run measuring it stopped "
        "before it left a reading"))
    ctx["did"].append(said)
    held = dict(held, done=True, unknowable=True, measurable=True, said=said)
    put_base(ctx, task, held)
    return held


def red_runs(text, row):
    """The run ids a red gate's output `text` stands for: the run it names,
    and the run that measured it when that one is a repeat (`gate_row`)."""
    found = _RUN_ID.search(text or "")
    named = [found.group(1)] if found else []
    return set(named + [(row or {}).get("runId")]) - set([None])


def cut_before_ran(held):
    """Whether `held` is a mark an earlier version of the drive wrote for a
    measurement that left no base run: it carries neither `ran` nor
    `background`, and its own reading names no run (`base_behind`)."""
    return ("ran" not in held and "background" not in held
            and not base_behind(held))


def base_reading_for(ctx, phase, task, text, tree=None):
    """`(print, reading, unknown)` - what a red gate is decided on. `print` is
    the base measurement's dispatch, or the wait on it, while it is a step of
    its own; the other two are then None. Else `reading` is the recorded
    run's own, or the one a measurement for this start left on the start's
    mark, read once; `unknown` is the sentence saying why the base cannot be
    known, else None.

    A measurement is due once per start (`base_measure_due`), and again for
    another red when the one taken could not be taken at all
    (`unmeasurable_elsewhere`), which is read as no mark; a start that counts
    `UNMEASURED_BOUND` moved-code bases is unknown (`unmeasurable_bound`) -
    asked of the decided mark, and in the due branch before anything is
    launched - so the drive asks rather than looping; there a red whose own
    reading names a base run (`base_behind`) is decided by that reading,
    with nothing measured. Its reading
    decides only the red it was measured for, or a repeat of that red
    (`red_runs`); any other red of the start is decided by its own row's
    reading, and is unknown where that names no base run. A measurement that
    could not know the base leaves its own red unknown too, unless the row
    has a reading that charges it, so a rerun never falls through to the
    writer."""
    row = gate_row(ctx, text)
    reading = (row or {}).get(_evio.BASE_RED_KEY)
    reading = reading if isinstance(reading, dict) else None
    runs = red_runs(text, row)
    # Folded first: a background run that finished unmeasurable says so only
    # in its own record, and the due question reads the start's mark.
    held = base_mark(ctx, task)
    unread, elsewhere = None, None
    # A red this start's own measurement was taken for is decided by that
    # measurement every time it is decided, never re-read against a kept base.
    measured_here = (isinstance(held, dict) and held.get("done")
                     and held.get("of") in runs)
    if row is not None and not measured_here and (reading or {}).get("verdict") \
            in BASE_MEASURE_VERDICTS:
        why_not, stale, elsewhere = base_need(ctx, task, row, tree)
        if elsewhere is not None:
            ctx["did"].append(elsewhere)
        again, said = (kept_reading(ctx, phase, row) if why_not and stale
                       else (reading, None))
        if said is not None:
            # Measured, and not read back: the sentence about that measurement
            # is not said, and the red falls to what this start measured.
            ctx["did"].append(said)
            unread = said
        elif why_not is not None:
            if stale:
                ctx["did"].append("%s's red read again against the base kept "
                                  "for its commit" % (task["id"],))
            settle_mark(ctx, task)
            return None, dict(again, **{NOT_MEASURED_KEY: why_not}), None
    step, use, unknown = measured_reading(ctx, phase, task, row, reading,
                                          runs, tree, elsewhere)
    if unread is not None and step is None and unknown is None \
            and not base_behind(use):
        return None, use, unread
    return step, use, unknown


def measured_reading(ctx, phase, task, row, reading, runs, tree=None,
                     elsewhere=None):
    """`base_reading_for`'s answer once no measurement already recorded for
    the red's commit has decided it: the base measured for this start - due,
    running, joined or ended - or the row's own `reading`. `runs` are the red
    runs the gate's output stands for (`red_runs`); `elsewhere` is
    `base_need`'s sentence for a base recorded for another red."""
    if base_measure_due(ctx, task, row, runs, elsewhere):
        before = base_held(ctx, task)
        if unmeasurable_bound(before):
            # Past the bound nothing is measured again; a red whose own
            # reading already stands on a base run is decided by it, as the
            # decided-mark branch below decides one, and only a red with no
            # base run of its own is the unknown stop.
            if base_behind(reading):
                return None, reading, None
            return None, reading, bound_said(before)
        running = running_at(ctx, task, row)
        if running is not None:
            join_base(ctx, task, row, running)
        else:
            due, why = gate_in_background(ctx, _evio.red_step_names(row))
            if due:
                return launch_base(ctx, task, row, tree, why), None, None
            held = dict({"of": row.get("runId"), "verdict": None, "run": None,
                         "atBase": [], "introduced": []},
                        **dict(tried_before(ctx, task), **round_now(ctx, task)))
            got = take_base(ctx, phase, task, row, tree,
                            mark_keeper(ctx, task, held),
                            BASE_MEASURE_SECONDS)
            if got["cut"] is not None:
                return launch_base(ctx, task, row, tree, "its run "
                                   "inside next %s" % (got["cut"],),
                                   got["cut"]), None, None
    held = base_mark(ctx, task)
    if not isinstance(held, dict) or unmeasurable_elsewhere(held, runs):
        return None, reading, None
    if base_waiting(held):
        return base_wait_said(ctx, task["id"], held.get("at"),
                              held.get("argv") or [], held), None, None
    if held.get("ran") and not held.get("done"):
        # Its processes were seen gone after the fold above was read: fold
        # again, since what such a run wrote last is final now.
        held = base_mark(ctx, task)
    if held.get("ran") and not held.get("done"):
        held = cut_short(ctx, task, held)
    mine = held.get("of") in runs
    joined = not mine and held.get(JOINED_KEY) in runs
    held, fresh = decided_mark(ctx, task, held)
    use = fresh if (fresh is not None and mine) else reading
    if base_behind(use):
        return None, use, None
    if joined:
        # The base this red joined measured another red of its commit; this
        # one is read against it only through the recorded run, which no
        # reader answered here.
        return None, use, (held.get("said") if held.get("unknowable") else
                           JOINED_UNREAD % (held.get("run"), held.get("of")))
    if not mine:
        return None, use, ("the base measured for this start was taken for "
                           "run %s, not for this red (%s), and this red's own "
                           "reading names no base run" % (
                               held.get("of"),
                               ", ".join(sorted(runs)) or "no run named"))
    # The bound first: a measurement that stopped without a reading counts
    # toward it, and past it the decision says the base was never measured.
    if unmeasurable_bound(held):
        return None, use, bound_said(held)
    if held.get("unknowable") or cut_before_ran(held):
        return None, use, held.get("said") or "no base reading was left"
    return None, use, None


def decided_mark(ctx, task, held):
    """`(mark, fresh)` - the start's finished base mark `held` decided on: the
    reading its measurement left (`fresh`, None when it left none) taken once,
    the mark written as decided and the base run's own stage queued for the
    time record - a launched one waited from its hand-out - each time it is
    read: the queue is the call's, and a stage the task's timing already
    records is not carried twice (`stage_args`). A mark already decided is
    returned as it is, with the reading it left: the reading is the same fact
    each time the red it was measured for is decided again."""
    fresh = held.get("reading") if isinstance(held.get("reading"), dict) else None
    if base_behind(fresh):
        queued = _timing_of(ctx, task)
        before = (len(queued.get("seen") or []), len(queued.get("pending") or []))
        queue_row(ctx, task, ledger_row(ctx, fresh["run"]), "base",
                  since=held.get("at") if held.get("background") else None)
        keep_base_stage(ctx, task, list(zip(
            (queued.get("seen") or [])[before[0]:],
            (queued.get("pending") or [])[before[1]:])))
    if held.get("decided"):
        return held, fresh
    held = dict(held, decided=True)
    put_base(ctx, task, held)
    return held, fresh


# The stages of the base run the start measured, as the first read of its row
# built them, kept on its base launch file: the green record that replaces the
# red takes the base run's row with it, so the close that carries them cannot
# read that row again (`queue_base_stage`).
BASE_STAGES = "stages"


def keep_base_stage(ctx, task, pairs):
    """Keep `pairs` - `[(source, stage)]` the base run's row queued - on `task`'s
    current start's base launch file, once."""
    path = base_file(ctx, task["id"], start_key(task))
    body = _base_body(path)
    pairs = [list(pair) for pair in pairs]
    if pairs and body.get(BASE_STAGES) != pairs:
        body[BASE_STAGES] = pairs
        os.makedirs(os.path.dirname(path), exist_ok=True)
        write_json_atomic(path, body)


def queue_base_stage(ctx, task):
    """Queue again the base run's stages `task`'s current start kept
    (`keep_base_stage`)."""
    held = _base_body(base_file(ctx, task["id"], start_key(task))).get(BASE_STAGES)
    for pair in held if isinstance(held, list) else []:
        if isinstance(pair, list) and len(pair) == 2 and isinstance(pair[1], dict):
            queue_stage(ctx, task, pair[0], pair[1])


def settle_mark(ctx, task):
    """Decide the start's base mark once its measurement has ended
    (`decided_mark`), for a red decided with no base run of its own: the
    measurement an earlier red launched still owes its stage to the time
    record. A mark still measuring, or none, is left."""
    held = base_held(ctx, task)
    if isinstance(held, dict) and held.get("done"):
        decided_mark(ctx, task, held)


def red_run_row(rows, run_id, task_id):
    """The row a base launched for red run `run_id` of task `task_id` measures:
    that run's own (`measured_row` for a repeat), else - a later record of the
    task replaced it, since a task keeps one run - the task's newest run when
    it is red, the red the subject holds now. None when the task's newest run
    is not red, or there is none: never a lookup by an id the record replaced.

    THE TASK IS MATCHED BY ITS ID WHATEVER THE ROW'S SCOPE SAYS: a task with no
    gate of its own runs its phase's, and its record reads back with scope
    "phase" (`record_row`'s `gateSource`), so a scope filter would miss it. A
    base run is the one row of the task's that is not its run. The newest is
    the module's one order (`newest_row`), never the order rows were read in.
    """
    row = _evio.row_by_run(rows, run_id)
    if row is not None:
        return _evio.measured_row(rows, row) or row
    newest = _evio.newest_row([
        r for r in rows if isinstance(r, dict)
        and r.get("taskId") == task_id and r.get("scope") != _evio.BASE_SCOPE])
    if newest is None or not _evio.row_is_red(newest):
        return None
    return _evio.measured_row(rows, newest) or newest


def red_status(ctx, held, task_id=None):
    """The status of the red run a base launch was measured for: the one the
    launch recorded, else the recorded run's (`red_run_row`) - None when
    neither says."""
    if held.get("status"):
        return held["status"]
    try:
        rows = recorded_runs(ctx)["rows"]
    except Exception:                                          # noqa: BLE001
        return None
    return (red_run_row(rows, held.get("of"), task_id) or {}).get("status")


def base_gate(ctx, phase, task, tree=None):
    """`(print, measured)` while a base measurement launched to the background
    is not decided on yet: the wait on it, or - once its run has ended - the
    verdict of the red run it was launched for, read back (`read_back`) as a
    background gate's is: that run's red as its row records it, asked nothing
    again (`recorded_red`), and a row of a word no repeat copies as recorded
    (`unrepeatable_red`). The record-gate call is handed over for a green, which
    `read_back` asks again - never with a rerun's `--no-reuse`. `(None, None)`
    otherwise.

    A RED WAITS FOR ITS BASE: while the run has not ended, the wait is all
    this prints, so no decision about the red exists to be answered and no
    writer round runs over an unmeasured base. A mark a later start JOINED
    reads back that start's red (`JOINED_KEY`), never the earlier start's."""
    held = base_mark(ctx, task)
    if not (isinstance(held, dict) and held.get("background")
            and not held.get("decided")):
        return None, None
    if base_waiting(held):
        return base_wait_said(ctx, task["id"], held.get("at"),
                              held.get("argv") or [], held), None
    run_id, status = ((held[JOINED_KEY], held.get(JOINED_STATUS_KEY))
                      if held.get(JOINED_KEY) else
                      (held.get("of"), red_status(ctx, held, task["id"])))
    # The ask again names only the start's own `MEASURED_MARK`s: a run another
    # start joined was not measured by this drive, so it is measured here.
    return None, read_back(ctx, run_id, status,
                           lambda verbose: record_gate(ctx, phase, task, tree,
                                                       verbose=verbose),
                           "gate %s" % (task["id"],))


def base_run(ctx, task_id):
    """`(code, text)` for `base-run`: the base measurement `next` launched for
    `task_id`'s current start, taken with no bound - the background's command,
    which no foreground bound holds - its outcome kept in the launch's own
    record for `next` to fold into the start's mark (`fresh_keeper`). E_USAGE
    when no launch is marked for the current start, another process holds the
    launch's claim (`claim_launch`), or this one already ran; E_STOPPED when
    it left no reading.

    THE CLAIM COMES BEFORE THE RAN CHECK, AND THE MARK IS READ AGAIN UNDER
    IT. Two processes started for one launch both read a record that does not
    yet say it ran, so the ran check alone lets both measure; the claim lets
    one, and the second reads what the first recorded once it holds the
    claim. The claim is given back when this run ends, however it ends short
    of a kill, and a kill leaves it to the next run's takeover."""
    manifest, phase = load_phase(ctx)
    task = _mio.tasks_by_id(manifest).get(task_id)
    if task is None:
        return E_USAGE, "%s %s: no task %s" % (PREFIX, ctx["phase"], task_id)
    held, _final = fold_progress(ctx, task_id,
                                 base_held(ctx, task))
    if not (isinstance(held, dict) and held.get("background")):
        return E_USAGE, ("%s %s: no base measurement is launched for %s's "
                         "current start; next launches one" % (
                             PREFIX, ctx["phase"], task_id))
    launch = launch_key(held)
    name = base_lock_name(base_progress_path(ctx, task_id, launch))
    holder = claim_launch(ctx, name)
    if holder is not None:
        return E_USAGE, ("%s %s: %s's base measurement for launch %s is not "
                         "this run's: %s; this run measures nothing, and "
                         "--answer measure-base launches it again if that one "
                         "is gone"
                         % (PREFIX, ctx["phase"], task_id, launch, holder))
    try:
        code, text = measure_launch(ctx, phase, task, launch)
    finally:
        lost = release_launch(ctx, name)
    if lost is not None:
        text = ("%s; WARNING: the claim on launch %s was not this run's when "
                "it ended (%s), so another run may have measured beside it"
                % (text, launch, lost))
    return code, text


def measure_launch(ctx, phase, task, launch):
    """`(code, text)` of `base_run` once it holds the claim on `launch`: the
    mark read again under the claim, refused when it is no longer that launch
    or the launch already ran, else measured."""
    task_id = task["id"]
    held, _final = fold_progress(ctx, task_id,
                                 base_held(ctx, task))
    if not (isinstance(held, dict) and held.get("background")
            and launch_key(held) == launch):
        return E_USAGE, ("%s %s: %s's base launch %s was replaced while this "
                         "run took its claim (%s now); this run measures "
                         "nothing" % (PREFIX, ctx["phase"], task_id, launch,
                                      launch_key(held)))
    if held.get("ran"):
        return E_USAGE, ("%s %s: %s's base measurement already ran (%s); "
                         "this run measures nothing - %s" % (
                             PREFIX, ctx["phase"], task_id, held.get("said"),
                             ran_open(ctx, task, held)))
    keep = fresh_keeper(ctx, task, launch)
    try:
        read = recorded_runs(ctx)
    except Exception as exc:                                   # noqa: BLE001
        rows, why = [], ledger_unread(exc)
    else:
        rows = read["rows"]
        why = "the red run is not found - %s" % (_evio.run_not_found(
            ctx["project"], read, ctx["manifest"], held.get("of"),
            ctx["config"]),)
    row = red_run_row(rows, held.get("of"), task_id)
    if row is None:
        said = "%s's base not measured: %s" % (task_id, why)
        keep(ran=True, done=True, unknowable=True, measurable=True, said=said)
        return E_STOPPED, "%s %s: %s" % (PREFIX, ctx["phase"], said)
    got = take_base(ctx, phase, task, row, held.get("memberTree"), keep, None)
    code = E_OK if isinstance(got["reading"], dict) else E_STOPPED
    return code, "%s %s: %s" % (PREFIX, ctx["phase"], got["said"])


def ran_open(ctx, task, held):
    """What is open to the owner of a base launch `held` whose run already
    ran: `measure-base`, where the decision the phase holds open on the task
    offered it when it was printed (`open_stop`) - an answer the next `next`
    applies only if it computes that decision again - else the next call,
    which waits while that run may still be measuring and decides the red
    once it has ended or is read as cut short. Never an answer no decision
    offered."""
    try:
        stop = open_stop(load_phase(ctx)[1])
    except (OSError, ValueError):
        stop = None
    if (stop is not None and stop[PARKED_FIELD].get("task") == task["id"]
            and "measure-base" in (stop.get("options") or [])):
        return "--answer measure-base takes it again"
    deadline = bound_deadline(held)
    return ("next %s reads what that run left: it waits while the run may "
            "still be measuring%s, and asks once it has ended or is read as "
            "cut short" % (drive_target(ctx), "" if deadline is None else
                           " (to %s, its bound)" % (_utc_of(deadline),)))


def sweep_base_trees(ctx):
    """Remove the base tree a killed drive of this phase left: a mark that
    still names its tree was written by a measurement that never finished,
    since a finished one drops the name. A tree whose recorded run is still
    alive - another `next`, a background `base-run`, or the base run either
    started - is left and said; any other is removed through
    `remove_base_tree`. A base tree no mark of this phase names is another
    run's and is never touched. Each answer is a did-line, and the marks are
    written once when any changed. A background run's own record is folded
    in first (`fold_reading`), since the tree and the processes are named
    there; one nothing will write again is removed once the mark holds it.

    ONE LIVENESS READING PER RUN DECIDES BOTH THE FOLD AND THE REMOVAL. A
    reading can flip between two asks - a pid exiting between `_locks`' kill
    probe and its `ps`, or a `ps` that times out, both read as alive - and a
    fold that read alive keeps the run's record while a second reading of
    dead clears the tree from this state alone: the next fold lays the
    record's tree and pids back, and the mark names a tree that is gone. So
    the fold's reading is the sweep's; only a mark the fold took no reading
    of is read here, and a run read dead by the fold is the record it spends."""
    spent = []
    for task_id, start, value in phase_base_marks(ctx):
        value, final, running = fold_reading(ctx, task_id, value)
        path = base_file(ctx, task_id, start)
        if final is not None:
            spent.append((final, bool((value or {}).get(CUT_BY_KEY))))
            write_json_atomic(path, dict(_base_body(path), value=value))
        holder = value.get("tree") if isinstance(value, dict) else None
        if not holder:
            continue
        if running is None:
            running = base_running(value)
        if running:
            ctx["did"].append("%s's base tree %s is left: the run that measured "
                              "it may still be going (pid %s)" % (
                                  task_id, holder,
                                  ", ".join("%s" % (p,) for p in running)))
            continue
        there = os.path.exists(holder)
        kept, left = remove_base_tree(ctx, holder)
        value = dict(value)
        value.pop("tree", None)
        value.pop("pids", None)
        if kept is not None:
            value["kept"] = holder
            said = "kept: %s" % (kept,)
        elif left:
            said = "left behind"
        else:
            # A directory already gone was removed by nobody here; git's
            # registration of it, if any, is what the removal took down.
            said = "removed" if there else "already gone from disk"
        ctx["did"].append("%s's base tree %s, left by a drive stopped while it "
                          "measured, %s" % (task_id, holder, said))
        write_json_atomic(path, dict(_base_body(path), value=value))
    for path, cut in spent:
        drop_progress(ctx, path, cut)
    release_orphaned_launches(ctx)


def release_orphaned_launches(ctx):
    """Give back each base-run claim of this phase whose launch no mark of the
    phase names, once `_locks` reads its holder as gone; each one given back,
    or refused, is a did-line.

    A launch replaced while its run still measured keeps its claim then
    (`release_replaced`), and a run killed after that leaves it with no launch
    to reclaim it. A claim the current mark names is left: that launch's own
    `base-run` reclaims it. A holder not read as gone - live, on another host,
    unprobed - keeps its claim, and the release itself refuses a claim that
    changed since it was read."""
    named = set()
    for task_id, _start, held in phase_base_marks(ctx):
        if isinstance(held, dict) and held.get("background"):
            named.add(base_lock_name(base_progress_path(ctx, task_id,
                                                        launch_key(held))))
    prefix = _locks.BASE_PREFIX + _lock_alphabet("%s." % (ctx["phase"],))
    ld = _locks.lock_dir(ctx["project"])
    for row in _locks.collect(ctx["project"]):
        name = row["name"]
        if not name.startswith(prefix) or name in named or not ld:
            continue
        if not _locks.holder_gone(row["info"], _locks.claim_path(ld, name)):
            continue
        said = []
        code = _locks.release(ctx["project"], name, out=said.append)
        ctx["did"].append(
            "base-run claim %s, of a launch no mark names, given back: %s"
            % (name, row["basis"]) if code == 0 else
            "base-run claim %s, of a launch no mark names, left: %s"
            % (name, " ".join(ln.strip() for ln in said)
               or "the lock answered %d" % (code,)))


def gate_red_lines(text):
    """The lines of a gate run's output that hold its verdict - every line
    holding GATE but the banner a repeated verdict opens with. The verdict is
    a line after that banner, and a gate run inside `next` that repeated a red
    opens with it, so a reader taking the first GATE line would name the
    banner as the red. A background red is read off its row
    (`recorded_red`) and carries no banner."""
    return [ln for ln in (text or "").splitlines()
            if "GATE" in ln and not ln.startswith(GATE_REUSED_BANNER)]


# The red run a task gate's decision stands on, kept for the start it was
# measured in (`verdict_taken`): what the gate-red decisions are computed from
# again on every `next` while `verdict_basis` holds it (`stored_red`), with no
# gate run - as the green mark `gated` is closed on. An answer to one of those
# decisions, a green gate, a `rerun` mark or a newer writer round
# (`spend_older_round`) spends it, so what follows them is measured.
# The base a wave member's tree stood at when its red was measured.
RED_BASE_FIELD = "memberBase"


def red_outdated(ctx, manifest, task_id, held):
    """Why the red run `held` names is not the verdict on the work now - or
    None when it is, and when that cannot be established (a basis nobody can
    read keeps the run, as `verdict_basis` does): the declared files' bytes
    differ from the ones the run read (`_verdict_binding.digest_binding`, the
    committer's own comparison), the question a stored green's filing asks
    too (`held_green_moved`). A newer writer round is not asked here: it spent
    the red before the step read it (`spend_older_round`)."""
    task = _mio.tasks_by_id(manifest).get(task_id) or {}
    try:
        rows = recorded_runs(ctx)["rows"]
    except Exception:                                          # noqa: BLE001
        return None
    measured = _evio.measured_row(rows, _evio.row_by_run(rows, held.get("runId")))
    if not isinstance(measured, dict):
        return None
    answer = _vb.digest_binding(
        ctx["project"], ctx["manifest"], task_id, list(task.get("files") or []),
        ctx["config"], measured, "run %s" % (held.get("runId"),),
        "the drive measures the gate again",
        digest_root=member_project(ctx, held.get("tree")) or ctx["project"])
    if answer.get("arm") == _vb.ARM_DIGEST_MOVED:
        return ("the declared files read other than run %s read them - one "
                "was edited after it" % (held.get("runId"),))
    return None


def stored_red(ctx, manifest, task):
    """The red run `task`'s current start stands on - its newest run, red
    (`held_run`) - while its basis holds (`verdict_basis`) and it is still the
    verdict on the work (`red_outdated`), else None: a run that no longer
    answers the gate as it is now, or the tree it was measured in, or the work
    an edit has replaced, is said once and the gate is measured again - and so
    it is under a `rerun`. A basis nobody can establish keeps the run, as a
    stored green's does. A wave member's tree moved to another base since -
    advanced, or recut - is another tree, whatever its key: the red is not
    read, and nothing is asked."""
    held = held_run(ctx, task, "failed")
    if held is None:
        return None
    if held.get(RED_BASE_FIELD) and member_base(ctx, task) \
            and not _evio.same_head(held[RED_BASE_FIELD], member_base(ctx, task)):
        return None
    word, why = verdict_basis(ctx, manifest, task["id"], held)
    if word != _evio.STORED_MOVED:
        outdated = red_outdated(ctx, manifest, task["id"], held)
        if outdated is not None:
            word, why = _evio.STORED_MOVED, outdated
    if word == _evio.STORED_HOLDS:
        return held
    note_basis(ctx, task["id"], "stored red", held, word, why)
    return None if word == _evio.STORED_MOVED else held


# --- a start's gate verdict: its newest run, read off the task ---------------------
# THE VERDICT IS THE TASK'S NEWEST RUN. `run-test-gate.py --record` writes each run
# a task's gate makes to the task's `lastRun`, replacing the one before, so the
# green the close commits on and the red a decision is asked over are read off
# that record: a run of the current start (its attempt, and a moment no earlier
# than the start) that grades the writer round the task holds
# (`_filed_returns.run_current`), with no launch of the gate out for the start
# (`read_launch`) - a launched run replaces it. Two recorded answers set a run
# aside, each a note naming the run (`note_mark`): `rerun` - measure the gate
# again with `--no-reuse` while that run is still the newest - and `spent`, a
# verdict an answer was given over, which is not read again.
RERUN_MARK = "rerun"
# THE RUNS THIS DRIVE MEASURED ON A START, each `RUNID:DIGEST` as the gate
# printed it (`evidence: recorded` then `record`), read off the drive's own
# subprocess. They are the only runs a later gate run of the start may repeat
# (`--reuse-only`): a row the drive did not see recorded is measured.
MEASURED_MARK = "measured"
# A BACKGROUND RUN'S OWN WORD on what it recorded: the launched command carries
# `--receipt PATH` (`receipt_path`, named by its launch token), and the gate
# writes `RUNID:DIGEST` there after its record - the drive does not see that
# subprocess's output, and the plan's row of it is a file a session can
# rewrite after the run.
RECEIPT_FLAG = "--receipt"
RECEIPTS_DIR = "gate-receipts"
_RECORDED = re.compile(r"evidence: recorded ([^\s;]+)[\s;]*record "
                       r"(sha256-[0-9a-f]+)")
SPENT_MARK = "spent"


def plan_task(ctx, task):
    """`task` as the plan holds it now (`current_task`), or as the caller held
    it when the plan will not read."""
    fresh, why = current_task(ctx, task)
    return task if why else fresh


def newest_run_id(task):
    """The run id of `task`'s newest recorded gate run, or None."""
    run = task.get(_fr.LAST_RUN_FIELD)
    return run.get("runId") if isinstance(run, dict) else None


def start_run(task):
    """`task`'s newest recorded gate run when it is of the current start and
    grades the writer round the task holds, else None."""
    run = task.get(_fr.LAST_RUN_FIELD)
    if not isinstance(run, dict) or not run.get("runId"):
        return None
    if _timing._is_count(run.get("attempt")) and run["attempt"] != task.get("attempts"):
        return None
    if str(run.get("at") or "") < str(task.get("startedAt") or ""):
        return None
    return run if _fr.run_current(task, run["runId"]) else None


def held_run(ctx, task, status):
    """The verdict `task`'s current start holds of `status` (`passed` - its
    green, `failed` - its red): its newest run (`start_run`) with no launch out
    and not set aside by a `rerun` or a `spent` answer naming it, in the shape a
    shown verdict keeps (`verdict_taken`: run id, moment measured, the tree it
    ran in, the failing steps), beside the writer round it grades and, for a
    member's red, the commit its tree stood at. None when it holds none."""
    fresh = plan_task(ctx, task)
    run = start_run(fresh)
    if run is None or read_launch(ctx, fresh) is not None:
        return None
    if run.get("status") != status and not (status == GATE_PASSED and run.get(
            "status") == GATE_EMPTY):
        return None
    asked = ctx.get(FRESH_ASKED) or {}
    if run["runId"] in _fr.start_marks(fresh, RERUN_MARK) \
            or run["runId"] in _fr.start_marks(fresh, SPENT_MARK) \
            or asked.get(task["id"], False) == run["runId"]:
        return None
    source = run.get("reusedFrom") if isinstance(run.get("reusedFrom"), dict) else {}
    _row, measured, _why = held_and_measured(ctx, run["runId"])
    tested = ((measured or run).get("testedState") or {})
    held = {"runId": run["runId"], "at": source.get("ts") or run.get("at"),
            "tree": (member_tree(ctx, task["id"]) or None)
            if (tested.get("tree") or {}).get("key") else None,
            "failing": _evio.red_step_names(measured) if measured
            else [str(f) for f in run.get("failed") or []]}
    held.update(round_now(ctx, fresh))
    if tested.get("head"):
        held[RED_BASE_FIELD] = tested["head"]
    return held


def note_mark(ctx, task, kind, value=None):
    """Record `kind` - `value` after it - on `task`'s current start as a note
    (`_filed_returns.mark_note_text`), the one place a human's answer or a
    notice given once is kept. None once recorded, else the stop naming it.

    A STEP DECIDES FROM WHAT IT JUST LEARNED AND RECORDS IT, and a record that
    failed is a stop, never a different decision: the next call reads the
    plan, and a mark missing there would have it decide as if nothing had
    been answered or refused. So a refused note, and a note the save's scrub
    would rewrite (which `mark_note_text` writes none of), stop the step
    before it goes on."""
    fresh = plan_task(ctx, task)
    text = _fr.mark_note_text(ctx["project"], fresh, kind, value)
    if _journal_io.redacted_free_text(ctx["project"], text) != text:
        return _stopped(ctx, "the %s mark of %s would not survive the save's "
                        "path scrub as written, so it was not noted, and "
                        "nothing is decided without it" % (kind, task["id"]))
    refused = note_task(ctx, fresh, text)
    if refused is not None:
        return _stopped(ctx, "the %s mark of %s could not be noted on its start "
                        "(%s), and nothing is decided without it; next asks "
                        "again once the refusal is cleared"
                        % (kind, task["id"], refused))
    return None


def task_mark(ctx, task, kind):
    """The newest `kind` value noted on `task`'s current start (`note_mark`),
    read off the plan as it stands; None when none was."""
    return _fr.start_mark(plan_task(ctx, task), kind)


def rerun_owed(ctx, task):
    """Whether a `rerun` was answered over `task`'s newest run and no run has
    been recorded since - noted on the start (`ask_rerun`), or asked of this
    call (`measure_fresh`): the next run is measured afresh (`--no-reuse`)."""
    fresh = plan_task(ctx, task)
    newest = newest_run_id(fresh)
    asked = ctx.get(FRESH_ASKED) or {}
    return newest in _fr.start_marks(fresh, RERUN_MARK) or (
        task["id"] in asked and asked[task["id"]] == newest)


# The runs this call was asked to measure again, `{task id: the run it was
# asked over, None for a start with no run yet}`: a measurement the same call
# makes needs no record, and a start with no run has none to set aside.
FRESH_ASKED = "freshAsked"


def measure_fresh(ctx, task):
    """Ask this call's next run of `task`'s gate to measure afresh, over the
    run it holds now - which `held_run` no longer reads as its verdict."""
    ctx.setdefault(FRESH_ASKED, {})[task["id"]] = newest_run_id(plan_task(ctx, task))


def ask_rerun(ctx, task):
    """Answer `rerun` over `task`'s newest run (`rerun_owed`): asked of this
    call, and noted on the start for a later one. None, or the stop a failed
    note is. A start with no run recorded notes nothing - there is no run to
    set aside, and its first run is measured afresh by this call."""
    measure_fresh(ctx, task)
    fresh = plan_task(ctx, task)
    run_id = newest_run_id(fresh)
    if run_id is None or run_id in _fr.start_marks(fresh, RERUN_MARK):
        return None
    return note_mark(ctx, fresh, RERUN_MARK, run_id)


def spend_run(ctx, task):
    """Set `task`'s newest run aside as its verdict (`held_run`): an answer was
    given over it. None, or the stop a failed note is."""
    fresh = plan_task(ctx, task)
    run_id = newest_run_id(fresh)
    if not run_id or run_id in _fr.start_marks(fresh, SPENT_MARK):
        return None
    return note_mark(ctx, fresh, SPENT_MARK, run_id)


# THE STORED VERDICTS OF A START THAT A WRITER ROUND OUTDATES, each taken over one
# writer's claim record (`_filed_returns.verdict_current`). The green and the red
# are the task's newest run, which a filing outdates by naming it
# (`_filed_returns.run_current`), and the reviewer's dispatch names the round it
# was handed (`reviewer_out`), so each is read as outdated where it is read. The
# base launch a red's base run is measured and waited on under carries its round
# too, and is dropped here, before the step reads any, so no base run owed for
# an older red is waited on.


def spend_older_round(ctx, task):
    """`task` as the plan holds it now, with the start's base launch dropped
    (`drop_base`) when it was launched for a writer round the task no longer
    holds - said on a did-line. The writer's record is read off the plan as it
    stands (`current_task`); a plan that will not read again is asked about
    as the step holds the task."""
    fresh = plan_task(ctx, task)
    if not _fr.verdict_current(fresh, base_held(ctx, task)):
        drop_base(ctx, task)
        ctx["did"].append("%s round %s: older base run spent" % (
            task["id"], (_fr.claim_identity(fresh) or {}).get("round")))
    return fresh


def round_now(ctx, task):
    """`{VERDICT_CLAIM_FIELD: identity}` - the writer round a verdict taken now
    is about: the record the plan holds for `task` as it stands, read again
    (`current_task`) because a filing or a re-binding made earlier in this
    step is not on a task dict read before it; the task as held when the plan
    will not read."""
    fresh, why = current_task(ctx, task)
    return {_fr.VERDICT_CLAIM_FIELD: _fr.claim_identity(task if why else fresh)}


def reviewed_round(reviewer):
    """The writer round a task's reviewer return says it reviewed, or None."""
    return ((reviewer or {}).get(_fr.REVIEWED_RECORD_FIELD) or {}).get("round")


def drop_base(ctx, task):
    """Drop the start's base mark, so the red's base is due again: what the
    start's measurements counted is kept (`BASE_TRIED`), so a base that stops
    on every measurement still reaches `UNMEASURED_BOUND`, and the dropped
    launch's claim is given back (`release_replaced`). A tree the mark still
    names belongs to a run that may still be measuring, and what that run
    writes after is its own launch's record, which no mark reads once its
    launch is gone (`fresh_keeper`)."""
    dropped = base_any_start(ctx, task)
    put_base(ctx, task, None, tried_before(ctx, task))
    release_replaced(ctx, task["id"], dropped)


def gate_red_decision(ctx, manifest, phase, task, text, tree=None):
    """The decision a red task gate asks: red at base (`gate-red-base`) when
    the base commit fails every case it fails, so no session is sent; a base
    nobody can know (`gate-red-base-unknown`), which sends none either; else
    resume of the recorded writer session while a round is left, carrying the
    failing lines; past the last round, the plain gate-red, after a note on the
    task naming each resumed run. Every one carries the run it stands on
    (`verdict_taken`). While the base measurement is a step of its own, its
    dispatch or the wait on it is printed instead."""
    said = gate_red_lines(text)
    step, reading, unknown = base_reading_for(ctx, phase, task, text, tree)
    if step is not None:
        return step
    head = (said[0].strip() if said else "exit 1")[:80]
    note = base_note(reading)
    why = head + (("; " + note) if note and not base_behind(reading) else (
        base_red_why(ctx, text, manifest, phase, task, reading)
        + ("; " + note if note else "")))
    verdict = {"verdict": verdict_taken(ctx, text, tree)}
    # Read off the start's mark by `base_refusal` when the decision is
    # answered, and by the printed decision, which offers no answer that
    # refusal would refuse.
    open_mark(ctx, task, not base_behind(reading)
              and base_still_open(ctx, task, text, unknown))
    name = red_decision_name(ctx, task, reading, unknown)
    if name == "gate-red-base":
        return decision(ctx, "gate-red-base", task, why, extra=verdict)
    session = recorded_session(task)
    held = writer_state(ctx, task)
    if name == "gate-red-base-unknown":
        extra = dict(verdict)
        if session is not None and held["resumes"] < MAX_RESUME_ROUNDS:
            # What `--answer resume` sends, should the owner answer it.
            extra.update(session=session,
                         failing=failing_lines(gate_row(ctx, text), text))
        return decision(ctx, "gate-red-base-unknown", task, "%s; %s" % (
            head, _clip(unknown, 200)), extra=extra)
    if session is None:
        return decision(ctx, "gate-red", task, why, extra=verdict)
    if name == "gate-red-writer":
        return decision(ctx, "gate-red-writer", task, "%s; session %s, "
                        "round %d/%d" % (why, session[:8], held["resumes"] + 1,
                                         MAX_RESUME_ROUNDS),
                        extra=dict(verdict, session=session,
                                   failing=failing_lines(gate_row(ctx, text),
                                                         text)))
    if not held["capNoted"]:
        refused = note_task(ctx, task, cap_note(
            ctx, dict(held, runs=session_runs(task)), session))
        if refused is not None:
            warn(ctx, "the resume cap was not noted (%s)" % (refused,))
        held["capNoted"] = True
        keep_writer(ctx, task, "writer", held)
    return decision(ctx, "gate-red", task, "%s; still red after %d "
                    "resume rounds, named in the task's notes" % (
                        why, MAX_RESUME_ROUNDS), extra=verdict)


def base_note(reading):
    """What a red's decision says of its base beyond the reading: why no base
    run was started (`NOT_MEASURED_KEY`, `base_need`) - else None."""
    if isinstance(reading, dict) and reading.get(NOT_MEASURED_KEY):
        return str(reading[NOT_MEASURED_KEY])
    return None


def open_mark(ctx, task, still_open):
    """Put `BASE_OPEN_KEY` on the start's base mark when `still_open` - a red
    decided unknown over a base that can still be measured - and take it off
    otherwise, so what `base_refusal` reads is what the latest red of the
    start was decided on. A start with no mark has nothing to carry it: an
    unknown red there fails closed (`base_open_of`)."""
    held = base_held(ctx, task)
    if not isinstance(held, dict) or bool(held.get(BASE_OPEN_KEY)) == still_open:
        return
    held = dict((k, v) for k, v in held.items() if k != BASE_OPEN_KEY)
    if still_open:
        held[BASE_OPEN_KEY] = True
    put_base(ctx, task, held)


def cap_note(ctx, held, session):
    """The note naming every resumed run when the gate is still red after the
    last round: each run's stream and cost, a run with no result by the
    runner's words, and a round whose record never appeared by that record,
    project-relative. Each round is named by the kind it was (`RESUME_KINDS`),
    since a refused red-first proof and an unanswered clause spend the same
    budget as a red gate does."""
    named = []
    for round_n in range(1, MAX_RESUME_ROUNDS + 1):
        kinds = [d["kind"] for d in held.get("dispatches") or []
                 if d.get("round") == round_n and d.get("kind")]
        label = "round %d%s" % (round_n, " (%s)" % (kinds[-1],) if kinds else "")
        runs = [r for r in held.get("runs") or [] if r.get("round") == round_n]
        for run in runs:
            named.append("%s: stream %s, total_cost_usd=%s" % (
                label, os.path.basename(run["stream"]), run["cost"])
                if run.get("stream") else
                "%s: no result (%s)" % (label, _clip(run["line"], 120)))
        if not runs:
            records = [d["record"] for d in held.get("dispatches") or []
                       if d.get("round") == round_n]
            named.append("%s: %s" % (label, "no record at %s" % (
                project_relative(ctx, records[-1]),) if records
                else "never dispatched"))
    return ("writer session %s: the task gate is still red after its resume "
            "rounds (rounds of any kind - %s - spend the same budget): %s; a "
            "retry starts a fresh session" % (
                session, ", ".join(RESUME_KINDS.values()), "; ".join(named)))


# --- after the writer's session: prove, hold, file at the green gate -------------
# The writer runs no `submit`, so the drive runs its verbs. A resume round may
# change the test files, so the proof is HELD on the newest hand-out until the
# recorded gate is green and filed then: the return always carries the proof made
# over the bytes it is filed with. The filing replaces the task's writer's claim
# record (`_fr.WRITER_CLAIM_FIELD`); the key below is the session's own last
# message INSIDE that return, a different thing under the same word.
WRITER_CLAIM_FIELD = _fr.SESSION_MESSAGE_FIELD
DIFF_PATHS_FIELD = "diffPaths"
REPROOFS_FIELD = "reproofs"
# Why a drive-filed return binds no case to a `tests.add` entry: the binding is
# a judgement by index the writer would make, and a printed label alone does
# not say which entry it answers.
CASES_BASIS_FIELD = "casesAddedBasis"
CASES_BASIS = ("absent: a writer session names no case per tests.add entry, and "
               "the drive binds no printed label to an entry by itself; every "
               "entry is listed among the gaps")
CLAUSES_UNCOVERED_HEAD = ("The clause coverage the drive checked after your session "
                          "did not hold. What it found:")
RED_REFUSED_HEAD = ("The red-first proof the drive ran after your session did not "
                    "hold. The helper's words:")


def tree_head(ctx, tree=None):
    """The commit HEAD names in `tree` (the task's own worktree), else in the
    project's repository; None when git cannot say."""
    if not tree:
        return git_head(ctx)
    try:
        done = subprocess.run(["git", "-C", tree, "rev-parse", "HEAD"],
                              capture_output=True, text=True, encoding="utf-8",
                              errors="replace", timeout=60)
    except (OSError, subprocess.SubprocessError):
        return None
    return done.stdout.strip() if done.returncode == 0 else None


def head_move(ctx, manifest, task, since, now, tree=None):
    """`"writer"` when HEAD's move from `since` to `now` is commits descending
    from `since` that touch a path the task declares - what the session left;
    `"other"` for any other move (a sibling's commit in a shared checkout, a
    branch switched); None when git cannot say.

    DECLARED IS THE ONE READING, `_config.declared_git_rels` over `manifest`:
    the task's `files` entries with their line range dropped, and the commits'
    paths its own honoured `outputs` cover - each matched by
    `_task_outputs.covers`. An equality and prefix test over the raw entries
    read `a.py:10-20` as covering nothing and never asked the outputs half, so
    the writer's own commit was offered as somebody else's move."""
    where = tree or ctx["gitRoot"]
    hc = _loader.load_hooks_config(modname="audit__config")
    top = hc.checkout_top(where) or where
    project = member_project(ctx, tree) or ctx["project"]
    try:
        above = subprocess.run(["git", "-C", top, "merge-base", "--is-ancestor",
                                since, now], capture_output=True, timeout=60)
        if above.returncode == 1:
            return "other"
        if above.returncode != 0:
            return None
        done = subprocess.run(["git", "-C", top, "log", "--format=", "--name-only",
                               "--no-renames", "%s..%s" % (since, now)],
                              capture_output=True, timeout=60)
    except (OSError, subprocess.SubprocessError):
        return None
    if done.returncode != 0:
        return None
    touched = sorted(set(p for p in done.stdout.decode(
        "utf-8", "replace").splitlines() if p.strip()))
    declared = hc.declared_git_rels(manifest, project, top, also=[task["id"]],
                                    only=task["id"], changed=touched)
    hit = any(_task_outputs.covers(d, p) for p in touched for d in declared)
    return "writer" if hit else "other"


def writer_test_text(manifest, phase, task):
    """`(command, basis)` - the command that runs the task's `tests.add` suites,
    the red half of `_suite_command.suite_plan` (THE ONE ANSWER the writer's
    prompt is rendered from, so the drive derives no command of its own):
    the resolved gate command naming one of them cut to the task's own suites,
    else the one command derived for them from a declared step - or `(None,
    basis)` saying why there is none, several derived commands included. A
    command that could not be cut comes with a basis saying it runs uncut. A task that owes no red-first proof
    (`_filed_returns.owes_red_first`: not `tdd`, or its stored
    `expectRedFirst` false) is `(None, None)`, whatever its `tests.add` names."""
    tests = task.get("tests") if isinstance(task.get("tests"), dict) else {}
    added = _fr.tests_add_files(task)
    if not _fr.owes_red_first(task):
        return None, None
    if not added:
        return None, ("%s is %s and its tests.add names no file, so no test "
                      "command could be derived" % (task["id"], tests.get("mode")))
    command, _how, basis = _suites.suite_plan(manifest, phase, task)["red"]
    return command, basis


def writer_test_command(manifest, phase, task):
    """`(argv, basis)` - `writer_test_text`'s command split into words, with
    the basis it carries when the command runs uncut (`basis` None otherwise)
    - or `(None, basis)` as it answers, `(None, None)` for a task owing no
    proof."""
    cmd, basis = writer_test_text(manifest, phase, task)
    if cmd is None:
        return None, basis
    added = _fr.tests_add_files(task)
    try:
        return shlex.split(cmd), basis
    except ValueError as exc:
        return None, ("the command that runs %s does not split into words "
                      "(%s), so no test command could be derived"
                      % (", ".join(added), exc))


def session_last_message(stream):
    """`(text, None)` - the `result` text of the last result event the session's
    stream holds, as the session wrote it - or `(None, why)`."""
    try:
        with open(stream, "r", encoding="utf-8") as fh:
            raw = fh.read()
    except (OSError, TypeError) as exc:
        return None, "its stream could not be read (%s)" % (exc.__class__.__name__,)
    text = None
    for line in raw.splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if isinstance(event, dict) and event.get("type") == "result":
            text = event.get("result")
    if not isinstance(text, str):
        return None, "its stream holds no result text"
    return text, None


def diff_paths(ctx, phase, tree=None):
    """The paths the tree changed against HEAD, untracked ones included, with
    the plan's own records left out (`_invariants.record_rels`), each spelled
    as the plan spells it (`_config.git_to_plan`, read from the checkout's top):
    the writer's diff as the return names it. None when git cannot say."""
    where = tree or ctx["gitRoot"]
    hc = _loader.load_hooks_config(modname="audit__config")
    top = hc.checkout_top(where) or where
    project = member_project(ctx, tree) or ctx["project"]
    try:
        done = subprocess.run(["git", "-C", where, "status", "--porcelain", "-z",
                               "--untracked-files=all", "--no-renames"],
                              capture_output=True, timeout=60)
    except (OSError, subprocess.SubprocessError):
        return None
    if done.returncode != 0:
        return None
    records = _invariants.record_rels(ctx["manifest"], phase, ctx["project"],
                                      ctx["gitRoot"], config=ctx["config"])
    paths = [item[3:].decode("utf-8", "replace") for item in done.stdout.split(b"\0")]
    return sorted(set(hc.git_to_plan(p, top, project) for p in paths
                      if p and not _invariants.is_record_path(p, records)))


def _git_run(where, argv):
    """`(returncode, stdout bytes, None)` of one git call in `where`, or `(None,
    None, why)` when git could not be run at all."""
    try:
        done = subprocess.run(["git", "-C", where] + list(argv),
                              capture_output=True, timeout=60)
    except (OSError, subprocess.SubprocessError) as exc:
        return None, None, exc.__class__.__name__
    return done.returncode, done.stdout, None


def carried_paths(ctx, phase, task, tree=None):
    """`(paths, left, None)` - the paths changed by each commit `task` carried
    before a re-open cleared it, read off the journal's `task.reopen` rows
    (`reopen_record`) and spelled as `diff_paths` spells them, the plan's own
    records left out - or `(None, None, why)` when the journal cannot be read
    or git cannot be run. `([], [], None)` for a task never re-opened. A
    re-opened task's first commit is already in HEAD, so `diff_paths` alone
    never shows the files it wrote.

    A carried commit counts only while `git merge-base --is-ancestor <sha>
    HEAD` says it is in HEAD's history: one a reset took out, or a sha git does
    not know, delivers nothing at this HEAD. It is left out and named in
    `left`, one `"<sha12> <reason>"` each, never counted and never a stop."""
    carried, _handed, why = reopen_record(ctx, phase)
    if why is not None:
        return None, None, why
    shas = sorted(sha for sha, tid in carried.items() if tid == task["id"])
    if not shas:
        return [], [], None
    where = tree or ctx["gitRoot"]
    hc = _loader.load_hooks_config(modname="audit__config")
    top = hc.checkout_top(where) or where
    project = member_project(ctx, tree) or ctx["project"]
    records = _invariants.record_rels(ctx["manifest"], phase, ctx["project"],
                                      ctx["gitRoot"], config=ctx["config"])
    paths, left = set(), []
    for sha in shas:
        code, _out, why = _git_run(where, ["merge-base", "--is-ancestor", sha, "HEAD"])
        if why is not None:
            return None, None, "git could not be run (%s)" % (why,)
        if code == 1:
            left.append("%s not in HEAD's history" % (sha[:12],))
            continue
        if code != 0:
            left.append("%s unknown to git (merge-base exit %d)" % (sha[:12], code))
            continue
        code, out, why = _git_run(where, [
            "diff-tree", "--root", "-r", "-z", "--no-commit-id", "--name-only",
            "--no-renames", sha])
        if why is not None:
            return None, None, "git could not be run (%s)" % (why,)
        if code != 0:
            left.append("%s unlisted by git (diff-tree exit %d)" % (sha[:12], code))
            continue
        paths.update(hc.git_to_plan(p, top, project)
                     for p in out.decode("utf-8", "replace").split("\0")
                     if p and not _invariants.is_record_path(p, records))
    return sorted(paths), left, None


def locked_paths_now(ctx, lock, tree=None):
    """The locked digest's own paths hashed as the tree holds them now -
    `_journal_io.file_hash`, the sha256 of the bytes in the spelling
    `stamp-verification.py red` reports them in (`testDigest`) - relative to
    the checkout's top of `tree`, else of the project's repository. Only the
    per-file hashes are compared, so the digest over the list is not
    recomputed here; the `wf3` twin is what holds the two readings equal on an
    unchanged file. A file added under a declared test directory after the
    lock is not among its paths, so it is not compared."""
    where = tree or ctx["gitRoot"]
    hc = _loader.load_hooks_config(modname="audit__config")
    top = hc.checkout_top(where) or where
    files = []
    for entry in lock.get("files") or []:
        rel = entry.get("path") if isinstance(entry, dict) else None
        if not isinstance(rel, str):
            continue
        files.append({"path": rel, "sha256": _journal_io.file_hash(
            os.path.join(top, *rel.split("/")))})
    return {"files": files}


def changed_tests(lock, now):
    """The test paths whose bytes differ between the digest a proof locked and
    `now`, sorted: a path in either that the other lacks counts as changed."""
    def files(d):
        return dict((f.get("path"), f.get("sha256"))
                    for f in (d or {}).get("files") or [] if isinstance(f, dict))
    was, cur = files(lock), files(now)
    return sorted(p for p in set(was) | set(cur) if was.get(p) != cur.get(p))


def lock_moved(ctx, task, tree=None):
    """The test files changed since the digest the task's red proof locked,
    sorted; `[]` when nothing was locked or nothing moved."""
    lock = writer_state(ctx, task).get("lock")
    if not isinstance(lock, dict):
        return []
    return changed_tests(lock, locked_paths_now(ctx, lock, tree))


def unowed_red_first(task):
    """The `not-attempted` block, without its time, of a task that owes no
    red-first proof (`_filed_returns.owes_red_first`), its basis naming which
    stored field says so - or None for a task that does owe one."""
    if _fr.owes_red_first(task):
        return None
    tests = task.get("tests") or {}
    if tests.get("mode") == "tdd":
        basis = ("tests.expectRedFirst is false on this tdd task: it names no "
                 "case to prove a red by, so no red-first proof is owed")
    else:
        basis = ("tests.mode %s: only a tdd task owes a red-first proof"
                 % (tests.get("mode") or "unset",))
    return {"status": "not-attempted", "basis": basis}


def fix_prove_lines(task):
    """The fix prompt's instruction to prove each finding with a case failing at
    HEAD, as lines: empty for a task that owes no red-first proof."""
    if not _fr.owes_red_first(task):
        return []
    return ["Prove each with a case that fails on the code at HEAD."]


def writer_prove(ctx, manifest, phase, task, tree=None, by_gate=True):
    """`(block, payload, None)` - the red-first block for the writer's work: the
    helper's over the derived test command, carrying the digest it was proved
    over and the HEAD its throwaway ran at; `could-not-prove` naming the basis
    where no command can be derived; `not-attempted` where the task owes no
    red-first proof (`unowed_red_first`) - or `(None, None, why)` with the
    helper's own words when it gave no block or refused. `by_gate` asks the
    helper to leave the fix leg to the task gate (`red --fix-by-gate`), which
    the filing binds (`gate_binding`) or, where the gate cannot stand for it,
    makes after all with `by_gate` False (`fix_leg_proof`)."""
    cmd, basis = writer_test_command(manifest, phase, task)
    if cmd is None and basis is None:
        return dict(unowed_red_first(task), at=_utc_stamp(),
                    head=tree_head(ctx, tree)), None, None
    if cmd is None:
        return {"status": "could-not-prove", "at": _utc_stamp(),
                "head": tree_head(ctx, tree), "basis": basis}, None, None
    ctx.pop(PROOF_STAGE, None)
    block, payload, why = red_reading(ctx, task, red_args(
        tree or ctx["gitRoot"], ctx["manifest"], task["id"], cmd,
        fix_by_gate=by_gate))
    if why is not None:
        return None, None, "%s (exit %d): %s" % (
            "the helper refused" if why[0] == "refused" else
            "the helper gave no block", why[1], " ".join(str(why[2]).split()))
    block = dict(block, source=_fr.HELPER_SOURCE) if payload else dict(block)
    if basis is not None:
        # The command ran uncut, over suites the task did not add: the block,
        # and so the return it is filed in, says so beside the helper's basis.
        block["basis"] = "; ".join(str(x) for x in (block.get("basis"), basis) if x)
    ran_at = ((payload or {}).get("throwaway") or {}).get("head") \
        if isinstance(payload, dict) else None
    block["head"] = ran_at or tree_head(ctx, tree)
    digest = payload.get("testDigest") if isinstance(payload, dict) else None
    if isinstance(digest, dict):
        block["testDigest"] = digest
    impl = payload.get("implementationDigest") if isinstance(payload, dict) else None
    # A FIX LEG LEFT TO THE GATE READ NO IMPLEMENTATION, so its block names
    # none: the bytes the helper hashed are the round's it was asked in, and
    # the gate run the filing binds is the one whose recorded digest of the
    # declared files matches them as filed (`held_green_moved`, re-gated when
    # it does not) - a digest from here would name other bytes than those once
    # a later round moved only the implementation.
    if isinstance(impl, dict) and not by_gate_proof(block):
        block["implementationDigest"] = impl
    return block, dict(payload or {}, implementationDigest=impl), None


def hold_proof(ctx, task, block, payload=None):
    """Hold `block` as the proof the writer's return is filed with, beside what
    it was proved over: the HEAD, the test digest (locked, bytes), the digest
    of the implementation files the fix run read, the test files' code digest
    the helper keyed the task leg on (`testCodeDigest`), which only words a
    later re-proof (`comment_only`) and moves no lock, and what a gate run must
    show to stand for a fix leg the proof left to it (`fixLegOwes`, the task
    leg's own counts - `gate_binding` reads them)."""
    held = writer_state(ctx, task)
    impl = (payload or {}).get("implementationDigest")
    test_code = (payload or {}).get("testCodeDigest")
    owes = (payload or {}).get(FIX_LEG_OWES)
    held["proof"] = {"block": block, "printed": ctx.get("printed"),
                     "head": block.get("head"),
                     "implementation": impl if isinstance(impl, dict) else None,
                     "testCode": test_code if isinstance(test_code, dict) else None,
                     FIX_LEG_OWES: owes if isinstance(owes, dict) else None}
    digest = block.get("testDigest")
    held["lock"] = dict(digest, at=block.get("at")) if isinstance(digest, dict) \
        else None
    keep_writer(ctx, task, "writer", held)


# The key `stamp-verification.py red --fix-by-gate` puts its task leg's counts
# under in the payload, and the held proof keeps them under: what a gate run
# must show to stand for the fix leg (`step_standing`). One spelling, in
# `_filed_returns`, which the helper reads as well.
FIX_LEG_OWES = _fr.FIX_LEG_OWES


def by_gate_proof(block):
    """Whether `block` is a proof whose fix leg the helper left to the task gate
    (`red --fix-by-gate`: `fixLeg: task-gate`)."""
    return (isinstance(block, dict)
            and block.get(_fr.FIX_LEG_FIELD) == _fr.FIX_LEG_BY_GATE)


def proof_test_paths(block):
    """The test files `block` was proved over, as its `testDigest` names them,
    sorted; `[]` when it names none."""
    digest = block.get("testDigest") if isinstance(block, dict) else None
    return sorted(set(
        f["path"] for f in (digest or {}).get("files") or []
        if isinstance(f, dict) and isinstance(f.get("path"), str)))


def _is_count(value):
    """Whether `value` is a count a row or a payload holds: an int, not a bool."""
    return isinstance(value, int) and not isinstance(value, bool)


# THE SHAPES A STEP RUNNING THE PROOF'S COMMAND IS RECORDED IN (`proof_steps`).
# EXACT: the command itself, kept verbatim or as its digest. JOINED: the
# command and the affected suites run as one call over the union of their
# paths, recorded under one name (`_evidence_io.step_parts` reads its head as
# the command) with only the union's digest kept. BARE: the plan's recorded
# spelling with its `{paths}` word taken out (`_affected_tests.is_bare_entry`),
# which runs every suite the spelling over the proof's paths would. A joined
# or bare step's total spans files the proof never ran, so it stands only on
# the proof files' own printed counts (`step_standing`).
STEP_EXACT, STEP_JOINED, STEP_BARE = "exact", "joined", "bare"
# A step that ran the gate entry whole when the proof ran it cut to the task's
# own suites (`gate_binding`): its total spans suites the proof never ran, so
# it is read file by file like a joined step, never as one file's count.
STEP_WHOLE = "whole"


def proof_steps(row, command, phase=None, meta=None):
    """`[(step, shape)]` - the steps of the recorded run `row` that ran
    `command`, in step order, each with the shape it ran it in: EXACT when the
    step's command is `command` - the row keeps a command the plan publishes
    verbatim and any other as its digest (`_journal_io.command_facts`), so
    either spelling is matched - JOINED when the step's name opens with
    `command` and carries affected steps after it (`_evidence_io.step_parts`),
    BARE when the step is a declared one whose verbatim command is the bare
    form of the plan's recorded spelling and `command` is that spelling over a
    list of paths (`_affected_tests.entry_paths`). A plan recording no
    spelling of its own has no bare form, so its sweeps are no shape here."""
    digest = _journal_io.command_facts(command)["commandSha256"]
    spelled = _affected.entry_paths(command, phase, meta) is not None
    out = []
    for s in (row or {}).get("steps") or []:
        if not isinstance(s, dict):
            continue
        head, derived = _evio.step_parts(s.get("name") or "")
        if s.get("command") == command or s.get("commandSha256") == digest:
            out.append((s, STEP_EXACT))
        elif derived and head == command:
            out.append((s, STEP_JOINED))
        elif (spelled and not derived and head is not None
              and _affected.is_bare_entry(s.get("command"), phase, meta)):
            out.append((s, STEP_BARE))
    return out


def spelled_proof_paths(command, phase, meta, proved):
    """`(paths, None)` - the paths the proof's `command` hands the plan's
    recorded spelling (`_affected_tests.entry_paths`), when each test file the
    proof was made over (`proved`) is among them under one key
    (`_evidence_io.sweep_path_key`) - or `(None, why)`. A joined or bare step is
    read file by file over these, so a command that names no list of paths, or
    one that leaves a proved file out, gives nothing to read."""
    paths = _affected.entry_paths(command, phase, meta)
    if not paths:
        return None, ("the proof's command `%s` hands the plan's recorded "
                      "spelling no list of paths, so which file's printed count "
                      "stands for its cases is not known" % (command,))
    keys = set(_evio.sweep_path_key(p) for p in paths)
    left = [p for p in proved if _evio.sweep_path_key(p) not in keys]
    if left:
        return None, ("the proof's command `%s` does not name %s, which the "
                      "proof was made over" % (command, ", ".join(left)))
    return list(paths), None


def _keyed_counts(counts, pick=min):
    """`counts` (`{path: n}`) keyed under `_evidence_io.sweep_path_key`, a value
    that is no count kept as None. Two spellings of one file keep the count
    `pick` chooses - the lower of what a step printed (`min`), the higher of
    what the task leg owes (`max`) - so a collision never makes a file read as
    having run more than it showed, or owing less than it did."""
    out = {}
    for path, n in (counts or {}).items():
        key = _evio.sweep_path_key(path)
        n = n if _is_count(n) else None
        if key in out:
            n = None if None in (n, out[key]) else pick(n, out[key])
        out[key] = n
    return out


def _file_counts_standing(said, printed, paths, owes):
    """Why the joined, bare or whole step or steps (`said`), whose printed
    per-file counts are `printed` (keyed as `_keyed_counts` keys them), cannot
    show each of the proof's files (`paths`) passing whole, or None. NO ONE-FILE SHORTCUT: the step's
    total spans suites the proof never ran, so each file is read off its own
    printed count. A file the task leg graded red needs a count no lower than
    the task leg's for it, and a file not graded red a printed count at all;
    with no file graded red, one path needs a count no lower than the task
    leg's collected - and several give no file a count to read against."""
    red = (owes or {}).get("redFiles")
    red = _keyed_counts(red if isinstance(red, dict) else {}, max)
    wanted = []
    for key in [_evio.sweep_path_key(p) for p in paths] + sorted(red):
        if key not in wanted:
            wanted.append(key)
    collected = owes["collected"]
    if not red and len(wanted) > 1:
        return ("the task leg's sweep graded no file red, so its %d collected "
                "case(s) are no one file's of %s, and %s cannot be read for each "
                "file's cases passing" % (collected, ", ".join(wanted), said))
    unknown = [k for k in wanted if printed.get(k) is None]
    if unknown:
        return ("%s printed no count of its own for %s, and its total spans "
                "suites the proof did not run, so it cannot show the proof's "
                "cases passing" % (said, ", ".join(unknown)))
    uncounted = sorted(k for k in red if red[k] is None)
    if uncounted:
        return ("the task leg's sweep recorded no count of its own for %s, so "
                "%s cannot be read against it" % (", ".join(uncounted), said))
    short = sorted(k for k in red if printed[k] < red[k])
    if short:
        return ("%s ran fewer cases than the task leg collected in %s (%s), so "
                "a failing case may be missing rather than passing" % (
                    said, ", ".join(short), ", ".join(
                        "%d of %d" % (printed[k], red[k]) for k in short)))
    if not red and printed[wanted[0]] < collected:
        return ("%s printed %d case(s) for %s and the task leg collected %d, so "
                "a failing case may be missing rather than passing"
                % (said, printed[wanted[0]], wanted[0], collected))
    return None


def file_counts_said(step, paths):
    """The proof files' own printed counts on `step`, as a basis says them."""
    printed = _keyed_counts(_evio.sweep_file_cases(step))
    return ", ".join("%s: %s case(s)" % (k, printed.get(k)) for k in
                     [_evio.sweep_path_key(p) for p in paths])


def step_standing(run_id, step, command, owes, shape=STEP_EXACT, paths=None):
    """Why the recorded step `step` of run `run_id`, which ran the proof's own
    `command` in `shape` (`proof_steps`), cannot stand for the fix leg the
    helper's `fixLegOwes` (`owes`) describes, or None. The fix leg's question -
    every case of the task's run passing on the working tree's code, none gone
    missing instead - is asked of the step the way the helper's own fix check
    asks it of a fix run (`fix_problem`): exit 0 with a verdict, and at least as
    many checks as the task's run collected - the runner's own count (`ran`),
    or for a sweep, which reports none, the total its summary line printed
    (`step_count`). Where the task leg's sweep graded files red, each of those
    files must have its own printed count on the step, no lower than the task
    leg's for it: a sweep's total spans every file it swept, so one file's
    missing case hides behind the others'. A count the step does not report,
    or a file whose count the sweep did not print (its quiet form, or a file
    past the row's cut), leaves the question open.

    A JOINED, BARE OR WHOLE STEP is read file by file over `paths`, the
    proof's own (`spelled_proof_paths`, or the proof's test files for a step
    that ran the uncut gate entry), with no one-file shortcut (`_file_counts_standing`):
    its total spans suites the proof did not run, so it is never read as one
    file's count. Paths are compared under one key
    (`_evidence_io.sweep_path_key`) and only as equal - a suffix would alias two
    files of one name in different directories."""
    said = "run %s's step `%s`" % (
        run_id, command if shape == STEP_EXACT else step.get("name") or command)
    why = _step_passed(said, step)
    if why is not None:
        return why
    collected = (owes or {}).get("collected")
    if not _is_count(collected):
        return ("the proof records no count of its task leg's cases, so %s "
                "cannot be read for a failing case gone missing" % (said,))
    ran = step_count(step)
    if ran is None:
        return ("%s reported no count of the checks it ran (%s), so a failing "
                "case may be missing rather than passing"
                % (said, step.get("measured") or "no reading"))
    if ran < collected:
        return ("%s ran %d check(s) and the task leg collected %d, so a failing "
                "case may be missing rather than passing"
                % (said, ran, collected))
    if shape != STEP_EXACT:
        if not paths:
            return ("%s ran the proof's command in another shape, and the "
                    "proof's own files are not known to read it by" % (said,))
        return _file_counts_standing(
            said, _keyed_counts(_evio.sweep_file_cases(step)), paths, owes)
    red_files = (owes or {}).get("redFiles")
    if not (isinstance(red_files, dict) and red_files
            and owes.get("files") != 1):
        return None
    red_files = _keyed_counts(red_files, max)
    printed = _keyed_counts(_evio.sweep_file_cases(step))
    unknown = sorted(p for p in red_files if printed.get(p) is None)
    if unknown:
        return ("the task leg's sweep graded %s red, and %s printed no count of "
                "its own for %s, so it cannot show each of those files' cases "
                "passing" % (", ".join(sorted(red_files)), said,
                             ", ".join(unknown)))
    short = sorted(p for p in red_files if _is_count(red_files[p])
                   and printed[p] < red_files[p])
    if short:
        return ("%s ran fewer cases than the task leg collected in %s (%s), so "
                "a failing case may be missing rather than passing" % (
                    said, ", ".join(short), ", ".join(
                        "%d of %d" % (printed[p], red_files[p]) for p in short)))
    return None


def whole_steps_standing(run_id, steps, owes, paths):
    """Why the `STEP_WHOLE` steps `steps` of run `run_id` - each running whole
    one gate entry the proof's command was cut and joined from - cannot stand
    TOGETHER for the fix leg `owes` describes, or None. Each step must have
    passed as `step_standing` asks it of one (`_step_passed`); their counts
    are added, since each ran other suites than the next, and the proof's
    files (`paths`) are read off every step's printed per-file counts at once
    (`_file_counts_standing`): no step's total is any file's count, and one
    step alone shows only the files it ran. A file two steps printed is read
    at the lower of its counts."""
    said = "run %s's steps %s" % (run_id, ", ".join(
        "`%s`" % (s.get("name"),) for s in steps))
    for step in steps:
        why = _step_passed("run %s's step `%s`" % (run_id, step.get("name")), step)
        if why is not None:
            return why
    collected = (owes or {}).get("collected")
    if not _is_count(collected):
        return ("the proof records no count of its task leg's cases, so %s "
                "cannot be read for a failing case gone missing" % (said,))
    counts = [step_count(s) for s in steps]
    if None in counts:
        return ("%s reported no count of the checks they ran, so a failing "
                "case may be missing rather than passing" % (said,))
    if sum(counts) < collected:
        return ("%s ran %d check(s) and the task leg collected %d, so a failing "
                "case may be missing rather than passing"
                % (said, sum(counts), collected))
    if not paths:
        return ("%s ran the proof's command in another shape, and the proof's "
                "own files are not known to read it by" % (said,))
    printed = {}
    for step in steps:
        for key, n in _keyed_counts(_evio.sweep_file_cases(step)).items():
            printed[key] = n if printed.get(key) is None else min(printed[key], n)
    return _file_counts_standing(said, printed, paths, owes)


def _step_passed(said, step):
    """Why the recorded `step` (`said`) did not pass as a fix leg's run must -
    a copy of another run's step, a non-zero exit or an outcome, suites muted -
    or None."""
    if _evio.step_repeated(step):
        return "%s repeated another run's measurement rather than ran" % (said,)
    if step.get("outcome") or step.get("exit") != 0:
        return "%s did not pass (exit %s%s)" % (
            said, step.get("exit"), ", %s" % (step["outcome"],)
            if step.get("outcome") else "")
    if step.get("muted"):
        return "%s passed with suites muted" % (said,)
    return None


def step_count(step):
    """How many checks a recorded step says it ran: its runner's own count
    (`ran`), else the total a sweep's summary line printed
    (`_evidence_io.SWEEP_CASES_KEY`), else None - never a count inferred."""
    if _is_count(step.get("ran")):
        return step["ran"]
    kept = step.get(_evio.SWEEP_CASES_KEY)
    total = kept.get("total") if isinstance(kept, dict) else None
    return total if _is_count(total) else None


def held_green_moved(ctx, manifest, task, tree=None):
    """Why the green run the `gated` mark holds for `task`'s start no longer
    holds for the tree being filed (`tree`, else the project) - or None when it
    does, and when no run is held or its row cannot be read, which
    `gate_binding` names as binding nothing.

    TWO QUESTIONS, both asked at the filing rather than at the gate: the gate
    as it resolves now and the tree the run was measured in, through
    `stored_green` (which spends a moved mark); and the declared files as they
    stand now against the declared-work digest the run recorded
    (`testedState.scopeDigest`), through `_verdict_binding.digest_binding`, the
    committer's own comparison. The first deliberately reads no bytes
    (`_evidence_io.stored_verdict_moved`), so the second is the only one that
    sees an implementation file edited after the green run - an edit a
    fix-by-gate proof never reads and so never counts as its drift
    (`tree_since_proof`). A run whose digest cannot be compared does not hold
    either: what it read is not established."""
    held = held_run(ctx, task, GATE_PASSED)
    run_id = held.get("runId") if isinstance(held, dict) else None
    if not run_id:
        return None
    if stored_green(ctx, manifest, task, "gated") != _evio.STORED_HOLDS:
        return ("run %s no longer answers the gate as it resolves now, or was "
                "measured in another tree" % (run_id,))
    try:
        rows = recorded_runs(ctx)["rows"]
    except Exception:                                          # noqa: BLE001
        return None
    measured = _evio.measured_row(rows, _evio.row_by_run(rows, run_id))
    if not isinstance(measured, dict):
        return None
    answer = _vb.digest_binding(
        ctx["project"], ctx["manifest"], task["id"],
        list(task.get("files") or []), ctx["config"], measured,
        "run %s" % (run_id,), "the drive measures the gate again",
        digest_root=member_project(ctx, tree) or ctx["project"])
    if answer.get("state") == "bound":
        return None
    if answer.get("arm") == _vb.ARM_DIGEST_MOVED:
        return ("run %s read the declared files other than they stand now - "
                "one was edited after it" % (run_id,))
    return ("whether run %s read the declared files as they stand now is not "
            "established (%s)" % (run_id, _clip(str(answer.get("sentence")
                                                    or ""), 200)))


def regate_moved_green(ctx, manifest, phase, task, tree=None):
    """Measure `task`'s gate again when the green run held for the filing no
    longer holds for the tree being filed (`held_green_moved`): the run is
    noted spent (`spend_run`) and the gate step runs. None when the held run
    holds, or once the new run is green; else the decision or stop the gate
    step returns - a red re-gate files nothing."""
    held = held_run(ctx, task, GATE_PASSED)
    moved = held_green_moved(ctx, manifest, task, tree)
    if moved is None:
        return None
    ctx["did"].append("%s: the green gate run %s held for the filing does not "
                      "hold for the tree being filed (%s); the gate is measured "
                      "again" % (task["id"], held.get("runId")
                                 if isinstance(held, dict) else None, moved))
    stop = spend_run(ctx, task)
    if stop is not None:
        return stop
    return gate_step(ctx, manifest, phase, task, tree)


def held_and_measured(ctx, run_id):
    """`(row, measured, None)` - the recorded run `run_id` and the run that
    measured what it says: `row` itself, or for a repeated verdict the run its
    `reusedFrom` names (`_evidence_io.measured_row`, the one reader of that
    key) - or `(row or None, None, why)`. A repeat whose run the ledger does
    not hold measured nothing anyone can read, so it is refused by name rather
    than read as the run it copied."""
    try:
        read = recorded_runs(ctx)
    except Exception as exc:                                   # noqa: BLE001
        return None, None, "run %s: %s" % (run_id, ledger_unread(exc))
    row = _evio.row_by_run(read["rows"], run_id)
    if row is None:
        return None, None, "run %s: %s" % (run_id, _evio.run_not_found(
            ctx["project"], read, ctx["manifest"], run_id, ctx["config"]))
    measured = _evio.measured_row(read["rows"], row)
    if not isinstance(measured, dict):
        source = (row.get("reusedFrom") or {}).get("runId")
        return row, None, (
            "run %s repeated the verdict of %s, which the ledger does not hold: "
            "a repeat whose source is gone names no tree"
            % (run_id, "run %s" % (source,) if source else "a run it does not "
               "name"))
    return row, measured, None


def gate_binding(ctx, manifest, phase, task, proof, tree=None):
    """`(runId, clause, None)` - the recorded task-gate run that measured the
    green the writer's return is filed over, when it stands for the fix leg the
    held fix-by-gate `proof` left to it, and the basis clause saying what that
    run showed - or `(None, None, why)`.

    THE HELD GREEN MAY BE A REPEAT, AND THE RUN READ IS THE ONE IT REPEATS.
    The `gated` mark names the run the drive's own gate step recorded, and on
    the writer path that step asks after a background run that already
    measured the tree, so it repeats that run's verdict: its row ran nothing,
    its steps are copies marked as such and it records no coverage or HEAD.
    The steps, the coverage and the HEAD are therefore read off the measured
    row (`held_and_measured`), both rows must be green, and the id bound is
    the measured run's - the clause names both. A repeat whose source the
    ledger does not hold refuses. A part-reused row is its own measured row,
    and a step it copied stays refused (`step_standing`).

    IT HOLDS FOR THE TREE BEING FILED FIRST (`held_green_moved`): the gate it
    ran under is the one the task resolves to now, and the declared files -
    the implementation among them - are the bytes it recorded reading. The
    filing re-gates a run that does not (`regate_moved_green`) before it asks
    here, so a run refused for this reason is one that moved again since. The
    measured run's recorded HEAD must be the one the proof was made at
    (`_evidence_io.same_head`): a run at another commit read other tests.

    IT STANDS WHEN IT RAN THE PROOF'S OWN COMMAND: a step of the measured run
    that ran the command the helper proved the red with (`writer_test_text`)
    - or, when no step ran that command, the steps that ran each gate entry
    it was made from whole (`_suite_command.suite_plan`'s `binding`, every
    entry naming an added suite), read together: each such step is read file
    by file, `STEP_WHOLE`, since its total spans suites the cut dropped, and
    they stand only when every proof file has its own printed count across
    them; a binding entry with no step of the run refuses, naming it, and the
    helper makes the fix leg - in one of the shapes `proof_steps` reads - the
    command itself, the command joined with the affected suites into one
    call, or the plan's bare recorded spelling - passing as `step_standing` reads it, and when the run named
    each test file the proof was made over, whole: among the declared files
    its coverage recorded (`observations.coverage`), matched as
    `_evidence_io.listed_by` matches a suite. A gate entry left to the phase
    gate (`executor.phaseGateOnly`), or spelled in any other way, is no step
    of the run and binds nothing. A joined or bare step's total spans suites
    the proof never ran, so it stands only on each proof file's own printed
    count, over the paths the proof's command hands the recorded spelling
    (`spelled_proof_paths`) - the count the helper's own fix leg would have
    read off a run of the command alone. A row keeps no coverage per step, so
    the file is read off the run's whole reading."""
    block = proof.get("block") or {}
    paths = proof_test_paths(block)
    if not paths:
        return None, None, "the proof names no test file it was made over"
    command, why = writer_test_text(manifest, phase, task)
    if command is None:
        return None, None, why or "the task owes no red-first proof"
    held = held_run(ctx, task, GATE_PASSED)
    run_id = held.get("runId") if isinstance(held, dict) else None
    if not run_id:
        return None, None, ("no recorded green task-gate run is held for %s"
                            % (task["id"],))
    moved = held_green_moved(ctx, manifest, task, tree)
    if moved is not None:
        return None, None, moved
    row, measured, why = held_and_measured(ctx, run_id)
    if measured is None:
        return None, None, why
    source = str(measured.get("runId") or run_id)
    repeated = source != run_id
    # Every refusal read off the measured row names the held repeat as well,
    # so the reader can follow the mark to the run that was read.
    said = ("run %s (whose verdict held run %s repeated)" % (source, run_id)
            if repeated else "run %s" % (run_id,))
    for which in ([row, measured] if repeated else [row]):
        if which.get("status") != _evio.RUN_PASSED:
            return None, None, "run %s is %s, not %s%s" % (
                which.get("runId"), which.get("status") or "of no status",
                _evio.RUN_PASSED, " - the run whose verdict run %s repeated"
                % (run_id,) if which is measured and repeated else "")
    head = (measured.get("testedState") or {}).get("head")
    if not _evio.same_head(head, proof.get("head")):
        return None, None, (
            "%s was measured at HEAD %s and the proof was made at %s, so it "
            "did not run the tests the proof read"
            % (said, head or "it did not record", proof.get("head")
               or "a HEAD it does not name"))
    meta = (manifest or {}).get("meta")
    steps = proof_steps(measured, command, phase, meta)
    # The proof ran the gate entries naming the task's suites cut and joined
    # into one command; the recorded run keeps each entry whole, as a step of
    # its own, and only every one of those steps together ran every suite.
    binding = _suites.suite_plan(manifest, phase, task)["binding"]
    if not steps and binding and binding != [command]:
        found = [(entry, [s for s, shape in proof_steps(measured, entry, phase, meta)
                          if shape == STEP_EXACT]) for entry in binding]
        absent = [entry for entry, ran in found if not ran]
        if absent:
            return None, None, (
                "%s ran no step of the gate entry %s, which the proof's command "
                "`%s` was made from, so it did not show every proof file "
                "passing" % (said, ", ".join("`%s`" % (e,) for e in absent), command))
        steps = [(s, STEP_WHOLE) for _entry, ran in found for s in ran]
        command = binding[0] if len(binding) == 1 else command
    if not steps:
        return None, None, ("%s ran no step of the proof's command `%s` - "
                            "neither the command itself, nor joined with the "
                            "affected suites, nor the plan's bare recorded "
                            "spelling (left to the phase gate, spelled another "
                            "way, or not in the task's gate) - so it did not "
                            "show the proof's tests passing" % (said, command))
    owes = proof.get(FIX_LEG_OWES)
    spelled = None
    if any(shape == STEP_WHOLE for _s, shape in steps):
        spelled = paths
    elif any(shape != STEP_EXACT for _s, shape in steps):
        spelled, why = spelled_proof_paths(command, phase, meta, paths)
        if spelled is None:
            return None, None, ("%s ran the proof's command joined or bare, "
                                "and %s" % (said, why))
    # Whole steps stand together or not at all: each ran other suites than
    # the next, so no one of them shows every proof file passing.
    whole = any(shape == STEP_WHOLE for _s, shape in steps)
    whys = [whole_steps_standing(source, [s for s, _shape in steps], owes, spelled)] \
        if whole else [step_standing(source, step, command, owes, shape, spelled)
                       for step, shape in steps]
    why = next((w for w in whys if w is not None), None)
    if why is not None:
        return None, None, why
    named = (measured.get("observations") or {}).get("coverage")
    if not isinstance(named, list):
        return None, None, ("%s recorded no coverage of the declared files, "
                            "so whether it ran %s is not known"
                            % (said, ", ".join(paths)))
    missing = [p for p in paths if not _evio.listed_by(p, named)]
    if missing:
        return None, None, "%s did not name %s" % (said, ", ".join(missing))
    counts = [step_count(s) for s, _shape in steps]
    ran = sum(counts) if whole else min(counts)
    return source, (
        "; fix leg: the task gate's green run %s, held for this start%s, ran the "
        "proof's command `%s` %s, exit 0 over %d check(s) - "
        "no fewer than the task leg's %d collected - and named %s, its "
        "recorded digest of the declared files matching them as filed" % (
            source, " as run %s, which repeated its verdict" % (run_id,)
            if repeated else "", command, " and ".join(
                _shape_said(step, shape, spelled) for step, shape in steps),
            ran, owes["collected"], ", ".join(paths))), None


def _shape_said(step, shape, paths):
    """How a binding's basis says one step ran the proof's command."""
    if shape == STEP_JOINED:
        return ("joined with the affected suites as step `%s`, printing %s"
                % (step.get("name"), file_counts_said(step, paths)))
    if shape == STEP_BARE:
        return ("under the plan's bare recorded spelling `%s`, printing %s"
                % (step.get("command"), file_counts_said(step, paths)))
    if shape == STEP_WHOLE:
        printed = _keyed_counts(_evio.sweep_file_cases(step))
        return ("whole as step `%s`, a gate entry the proof ran cut to the "
                "task's own suites, printing %s" % (step.get("name"), file_counts_said(
                    step, [p for p in paths if _evio.sweep_path_key(p) in printed])))
    return "as a step of its own"


def fix_leg_proof(ctx, manifest, phase, task, why, tree=None):
    """Replace the held fix-by-gate proof with one whose fix leg the helper
    makes, as an executor's proof makes it, because the task gate cannot stand
    for that leg (`why`, `gate_binding`'s), which the block's basis then says.
    None once it is held - a block that cannot prove included, filed as a
    first proof that could not prove is - else the decision a helper that gave
    no block or refused asks (`red_refused`)."""
    block, payload, refused = writer_prove(ctx, manifest, phase, task, tree,
                                           by_gate=False)
    queue_proof_stage(ctx, task)
    if refused is not None:
        return red_refused(ctx, task, refused)
    block = dict(block, basis="%s; the fix leg was made here because the task "
                 "gate could not stand for it: %s" % (
                     str(block.get("basis") or ""), why))
    hold_proof(ctx, task, block, payload)
    ctx["did"].append("%s: red-first fix leg made by the helper, %s - %s"
                      % (task["id"], block.get("status"), why))
    return None


def tree_since_proof(ctx, task, tree=None):
    """`(drift, changed_tests)` - how the tree the work would be filed or
    committed with differs from what the held proof was made over, in the
    three things the proof records - HEAD, a declared test file, a declared
    implementation file - as phrases, and the test files among them. `([],
    [])` when those match, or no proof is held. A file the task does not
    declare is not read here; `commit-task-work.py`'s `attempt_refusal` is what
    refuses one the attempt changed, and on the writer path `settle_aside`
    sets it aside instead. THE ONE READING every filing and every
    re-proof decision asks.

    A proof whose fix leg is the task gate's (`by_gate_proof`) read no
    implementation file - only the fix leg does - so a change to one is no
    drift of it. That edit is the bound gate run's question instead: the
    filing binds a run only while the declared files match the digest it
    recorded (`held_green_moved`), and measures the gate again when they do
    not (`regate_moved_green`)."""
    proof = writer_state(ctx, task).get("proof")
    if not isinstance(proof, dict):
        return [], []
    drift = []
    now = tree_head(ctx, tree)
    if proof.get("head") != now:
        drift.append("HEAD %s, proved at %s" % ((now or "unknown")[:12],
                                                (proof.get("head") or "unknown")[:12]))
    tests = lock_moved(ctx, task, tree)
    drift.extend(changed_tests_said(tests))
    impl = None if by_gate_proof(proof.get("block")) else proof.get("implementation")
    moved = changed_tests(impl, locked_paths_now(ctx, impl, tree)) \
        if isinstance(impl, dict) else []
    if moved:
        drift.append("implementation changed: %s" % (", ".join(moved),))
    return drift, tests


def red_refused(ctx, task, why):
    """The decision a red-first proof that did not hold asks - the helper gave
    no block (a test passing without the fix), refused (a test file gone), or a
    re-proof no longer proves: back to the session that wrote it while a round
    is left, else a fresh retry. Nothing is filed and no lock moves."""
    session = recorded_session(task)
    if (session and writer_state(ctx, task)["resumes"] < MAX_RESUME_ROUNDS):
        return decision(ctx, "red-refused-writer", task, _clip(why, 160),
                        extra={"session": session, "failing": [_clip(why, 2000)],
                               "prompt": RED_REFUSED_HEAD})
    return decision(ctx, "red-refused", task, _clip(why, 160))


def clauses_uncovered(ctx, task, result, clauses, left=()):
    """The decision a writer's unanswered clause asks, at a green gate: back to
    the session that wrote it while a round is left - the round counts toward
    `MAX_RESUME_ROUNDS`, as every resume does - else a fresh retry. Nothing is
    filed and the held proof stays. `left` names each carried commit
    `carried_paths` left out, which the reason carries after the gaps."""
    why = _clip(_cc.gap_summary(result), 160)
    if left:
        why = "%s; carried commit(s) left out: %s" % (why, _clip("; ".join(left), 160))
    session = recorded_session(task)
    if (session and writer_state(ctx, task)["resumes"] < MAX_RESUME_ROUNDS):
        return decision(ctx, "clauses-uncovered-writer", task, why, extra={
            "session": session, "prompt": CLAUSES_UNCOVERED_HEAD,
            "failing": _cc.resume_text(result, clauses).splitlines()})
    return decision(ctx, "clauses-uncovered", task, why)


TESTS_DRIFT = "test files changed"
COMMENTS_ONLY = "outside their code (comments only)"


def changed_tests_said(changed, quiet=()):
    """The drift phrases for the test files `changed`: one for those whose code
    moved, one for `quiet` - those whose bytes moved and whose code did not."""
    loud = [p for p in changed if p not in quiet]
    return ((["%s: %s" % (TESTS_DRIFT, ", ".join(loud))] if loud else [])
            + (["%s %s: %s" % (TESTS_DRIFT, COMMENTS_ONLY, ", ".join(quiet))]
               if quiet else []))


def comment_only(before, after, changed):
    """The paths of `changed` whose code digest (`testCodeDigest`, the helper's
    reading of a Python test file without its comments) is the same in the
    held proof's `before` and the re-proof's `after`, sorted. A path either
    lacks, or holds no digest for, is not among them: this side never reads a
    file's code itself, so a reading the helper did not give is not assumed."""
    def files(d):
        return dict((f.get("path"), f.get("sha256"))
                    for f in (d or {}).get("files") or [] if isinstance(f, dict))
    was, cur = files(before), files(after)
    return sorted(p for p in changed if was.get(p) and was.get(p) == cur.get(p))


def task_leg_word(payload):
    """`replayed` or `ran` for the re-proof's task leg as the helper's `legs`
    report it, or None when they do not say."""
    for leg in (payload or {}).get("legs") or []:
        if isinstance(leg, dict) and leg.get("leg") == "task":
            if leg.get("reused") is True:
                return "replayed"
            if leg.get("ran") is True:
                return "ran"
    return None


def note_reproof(ctx, task, when, changed, block, quiet=(), leg=None):
    """Keep a re-proof over changed test files, for the return and the task;
    `quiet` names those that changed outside their code (`comment_only`) and
    `leg` what the helper did with the task leg (`task_leg_word`)."""
    held = writer_state(ctx, task)
    held["reproofs"] = list(held["reproofs"]) + [
        {"when": when, "changed": list(changed), "status": block.get("status"),
         "at": block.get("at")}]
    keep_writer(ctx, task, "writer", held)
    said = " (%s: %s)" % (COMMENTS_ONLY, ", ".join(quiet)) if quiet else ""
    refused = note_task(ctx, task, "%s after the red proof (%s): %s%s; re-proved "
                        "red over them%s: %s - %s" % (
                            TESTS_DRIFT, when, ", ".join(changed), said,
                            "" if leg is None else ", task leg %s" % (leg,),
                            block.get("status"),
                            _clip(str(block.get("basis") or ""), 300)))
    ctx["did"].append("red-first re-proved %s over %s%s%s" % (
        block.get("status"), ", ".join(changed), said,
        "" if refused is None else " (not noted: %s)" % (refused,)))


def prove_and_hold(ctx, manifest, phase, task, when, tree=None):
    """Prove the work as the tree holds it now and hold that proof - unless it
    is already held over this very tree and proved (or owed none). A proof
    that no longer proves what the held one did, or that the helper will not
    grade, is `red_refused`. None, or the decision."""
    held = writer_state(ctx, task)
    proof = held.get("proof")
    drift, changed = tree_since_proof(ctx, task, tree)
    was = ((proof or {}).get("block") or {}).get("status") \
        if isinstance(proof, dict) else None
    if isinstance(proof, dict) and not drift and was in ("proved", "not-attempted"):
        return None
    block, payload, why = writer_prove(ctx, manifest, phase, task, tree)
    queue_proof_stage(ctx, task)
    if why is not None:
        return red_refused(ctx, task, why)
    if was == "proved" and block.get("status") != "proved":
        return red_refused(ctx, task, "the re-proof (%s) is %s: %s" % (
            "; ".join(drift) or "the held tests", block.get("status"),
            " ".join(str(block.get("basis") or "").split())))
    # Which changed test files moved outside their code is known only now: the
    # helper read the code the task leg was keyed on, and the held proof kept
    # the code it read before (`comment_only`). The drift is worded with it.
    quiet = comment_only((proof or {}).get("testCode") if isinstance(proof, dict)
                         else None, (payload or {}).get("testCodeDigest"), changed)
    if quiet:
        plain = changed_tests_said(changed)
        drift = [x for d in drift
                 for x in (changed_tests_said(changed, quiet) if d in plain else [d])]
    hold_proof(ctx, task, block, payload)
    if changed:
        note_reproof(ctx, task, when, changed, block, quiet,
                     task_leg_word(payload))
    ctx["did"].append("red-first %s%s" % (block.get("status"), (
        " again (%s)" % ("; ".join(drift),)) if proof else ""))
    return None


def writer_settle(ctx, manifest, phase, task, tree=None):
    """What follows a writer session whose record holds a result, once per
    dispatch: a move of HEAD stops it - `writer-committed` naming the commit
    when the session committed the task's files, `head-moved` otherwise, and
    `head-unknown` when git names no HEAD on either side - and nothing is
    filed; else the work is proved and the proof held (`prove_and_hold`) when
    nothing is filed for the start yet, or when the round ran after the filing
    (`refile_owed`) - a resume round after a gate gone red past the filing,
    whose work the record does not hold. None when the drive goes on - also
    when the latest run produced no result, which `no-writer-result` meets."""
    held = writer_state(ctx, task)
    if not held["dispatches"]:
        return None
    last = held["dispatches"][-1]
    if held.get("settled") == last["seq"]:
        return None
    if not writer_round_done(ctx, task):
        return None
    now = tree_head(ctx, tree)
    if not (last.get("head") and now):
        return decision(ctx, "head-unknown", task, "HEAD %s, %s at the "
                        "dispatch" % ((now or "unknown")[:12],
                                      (last.get("head") or "unknown")[:12]),
                        extra={"head": now})
    if now != last["head"]:
        whose = head_move(ctx, manifest, task, last["head"], now, tree)
        if whose == "writer":
            return decision(ctx, "writer-committed", task, "commit %s on "
                            "the dispatch's %s" % (now[:12], last["head"][:12]),
                            extra={"commit": now})
        return decision(ctx, "head-moved", task, "HEAD %s, %s at the "
                        "dispatch" % (now[:12], last["head"][:12]),
                        extra={"head": now})
    if already_filed(ctx, task) is None or refile_owed(ctx, task):
        stop = prove_and_hold(ctx, manifest, phase, task,
                              "resume round %d" % (last["round"],), tree)
        if stop is not None:
            return stop
    held = writer_state(ctx, task)
    held["settled"] = last["seq"]
    keep_writer(ctx, task, "writer", held)
    return None


def refile_owed(ctx, task):
    """Whether the writer's return filed for `task`'s start was filed BEFORE the
    latest writer round, which then ended with a result - a resume round after
    a gate that went red past the filing. Its work is not what the record
    holds, so it is proved and filed again (`writer_settle`, `_writer_turn`);
    else the commit binds a record about bytes the round replaced. The filing
    the drive made names the dispatch it filed over (`FILED_SEQ`); a filing
    with none named - made by hand, or before the mark existed - is compared
    by time, the round's hand-out after the filing's moment."""
    held = writer_state(ctx, task)
    if not held["dispatches"] or not writer_round_done(ctx, task):
        return False
    last = held["dispatches"][-1]
    filed_seq = held.get(FILED_SEQ)
    if isinstance(filed_seq, int) and not isinstance(filed_seq, bool):
        return last["seq"] > filed_seq
    stamp, _what = filed_moment(ctx, task, "executor")
    filed_at = _usage_core.parse_ts(stamp) if stamp else None
    handed = _usage_core.parse_ts(last.get("at")) if last.get("at") else None
    return filed_at is not None and handed is not None and handed > filed_at


# The writer state's mark of the dispatch a drive's filing was made over.
FILED_SEQ = "filedSeq"


def writer_round_done(ctx, task):
    """Whether the latest writer dispatch's record holds a session's result: a
    round that produced none - the session could not run, or ended with no
    result - files nothing and proves nothing."""
    held = writer_state(ctx, task)
    if not held["dispatches"]:
        return False
    return any(r.get("session") for r in read_sessions(held["dispatches"][-1]["record"]))


def writer_holds(ctx, task):
    """Whether a writer's proof is held for `task`'s current start, waiting on
    the green gate to be filed, and the latest round ended with a result."""
    return (isinstance(writer_state(ctx, task).get("proof"), dict)
            and writer_round_done(ctx, task))


def writer_return(task, paths, block, stamp, claim, claim_why, reproofs=()):
    """The return the drive files for a writer session: the diff's paths, the
    red-first block, the stamp, every re-proof over changed test files, and the
    last session's final message as the writer's CLAIM - which the recorded
    gate and the reviewer grade, never a verdict itself. `file-return` scrubs
    machine paths from it as from every committed return. A `claims:`
    paragraph of that message is also set as `claims`, which the task commit
    puts in its message."""
    tests = task.get("tests") if isinstance(task.get("tests"), dict) else {}
    added = [a for a in tests.get("add") or []
             if isinstance(a, str) and a.split(":", 1)[0].strip() in paths]
    body = {
        "gates": {},
        "outcome": {
            "technical": "Filed by the drive at the writer's green gate: the diff "
                         "touches %s; red-first %s. The session's last message %s "
                         "%s as the writer's claim, not a verdict: the recorded "
                         "gate and the reviewer grade the work." % (
                             ", ".join(paths) or "no path", block.get("status"),
                             "is kept in" if claim_why is None
                             else "is absent (%s) from" % (claim_why,),
                             WRITER_CLAIM_FIELD),
            "descriptive": "%s written by a headless writer session and filed by "
                           "the drive" % (task["id"],)},
        "testsAdded": added,
        "redFirst": block,
        "stamp": stamp,
        WRITER_CLAIM_FIELD: claim,
        DIFF_PATHS_FIELD: list(paths),
        REPROOFS_FIELD: list(reproofs)}
    claims = _fr.claims_block(claim)
    if claims is not None:
        body["claims"] = claims
    return body


def file_writer_return(ctx, manifest, phase, task, tree=None):
    """Take the stamp and file the writer's return through `audit-task.py
    file-return` with the held proof, once the recorded gate is green; None
    when it is filed, else the stop."""
    # THE INVARIANT: a return is filed only with a proof made over the HEAD and
    # the declared test files it is filed with, and over the declared
    # implementation files too when the proof made its own fix leg. A HEAD or
    # such a file that moved since the held proof is proved again first (or
    # goes back to the writer). A proof that left its fix leg to the task gate
    # read no implementation, so a change there is not its drift: it is filed
    # bound to the green gate run that ran its own command, carrying no
    # implementation digest, or has the helper make the leg first. That run
    # must hold for the tree being filed - the gate resolving as it did, and
    # the declared files matching the digest the run recorded - and one that
    # no longer does (an edit while the helper ran) is measured again before
    # anything binds (`regate_moved_green`). An undeclared file is
    # commit-task-work's to refuse, which the writer's close meets by setting
    # it aside (`settle_aside`).
    stop = prove_and_hold(ctx, manifest, phase, task, "before the filing",
                          tree)
    if stop is not None:
        return stop
    drift, _changed = tree_since_proof(ctx, task, tree)
    if drift:
        return _stopped(ctx, "the tree of %s moved while its proof ran (%s), so "
                        "nothing was filed; next proves it again"
                        % (task["id"], "; ".join(drift)))
    # A FIX LEG LEFT TO THE GATE IS FILED ONLY BOUND TO IT: the green run this
    # return is filed over must have run each of the proof's test files, and
    # its id goes on the block (`_filed_returns.fix_leg_problem` refuses the
    # block without one). A run that cannot stand for the leg has the helper
    # make it instead, so the return still files a whole proof.
    bound = said = None
    held_proof = writer_state(ctx, task).get("proof") or {}
    if by_gate_proof(held_proof.get("block")):
        stop = regate_moved_green(ctx, manifest, phase, task, tree)
        if stop is not None:
            return stop
        bound, said, why = gate_binding(ctx, manifest, phase, task,
                                        held_proof, tree)
        if bound is None:
            stop = fix_leg_proof(ctx, manifest, phase, task, why, tree)
            if stop is not None:
                return stop
    held = writer_state(ctx, task)
    proof = held.get("proof") or {}
    block = proof.get("block") or {}
    if bound is not None:
        # The bound run is what read the implementation, so a digest of it
        # held from the round the proof was asked in - which `writer_prove`
        # no longer puts on such a block, but a proof held before it stopped
        # may carry - is not filed as though the proof had read those bytes.
        block = dict([(k, v) for k, v in block.items()
                      if k != "implementationDigest"],
                     basis=str(block.get("basis") or "") + said,
                     **{_fr.FIX_LEG_RUN_FIELD: bound})
        ctx["did"].append("%s: red-first fix leg bound to the task gate's run %s"
                          % (task["id"], bound))
    paths = diff_paths(ctx, phase, tree)
    if paths is None:
        return _stopped(ctx, "git could not list what the writer session of %s "
                        "changed, so nothing was filed" % (task["id"],))
    claim, why = writer_claim(ctx, task)
    # CLAUSE COVERAGE, after the proof and before the stamp: a clause the
    # writer left unanswered, or answered with a file the diff does not touch,
    # goes back to the session instead of being filed in silence. A message the
    # stream could not give is a gap of every clause, never covered. A
    # re-opened task's clauses are read against the commits it carried that
    # HEAD still holds, as well as this start's diff: what such a commit
    # delivered is its own work. A carried commit HEAD does not hold is named.
    carried, left, why_carried = carried_paths(ctx, phase, task, tree)
    if carried is None:
        return _stopped(ctx, "%s, so the clauses of %s cannot be read against the "
                        "commit it carried, and nothing was filed"
                        % (why_carried, task["id"]))
    clauses = _cc.task_clauses(_fr.described(task, phase, manifest))
    covered = _cc.check(clauses, claim, sorted(set(paths) | set(carried)),
                        root=member_project(ctx, tree) or ctx["project"])
    if not covered["covered"]:
        return clauses_uncovered(ctx, task, covered, clauses, left)
    if left:
        said = ("clause coverage left out the carried commit(s) %s, so no clause "
                "was covered by them" % ("; ".join(left),))
        refused = note_task(ctx, task, said)
        did_or_warn(ctx, refused, "%s: %s%s" % (
            task["id"], said, "" if refused is None
            else " (not noted: %s)" % (refused,)))
    if covered["declined"]:
        ctx["did"].append("%s: the writer reports clause %s as not delivered"
                          % (task["id"], ", ".join(str(n) for n in covered["declined"])))
    line, stop = take_stamp(ctx, task, tree) if tree else take_stamp(ctx, task)
    if stop is not None:
        return stop
    body = writer_return(task, paths, block, line, claim, why, held["reproofs"])
    put_claim_digest(ctx, task, body, tree)
    # Filed at the green gate, over the run that graded these bytes: that run
    # grades this round too, so the filing names it as the run it is filed
    # over rather than one it outdates (`_filed_returns.run_current`).
    green = held_run(ctx, task, GATE_PASSED)
    if green is not None:
        body[_fr.FILED_OVER_FIELD] = green["runId"]
    cmd, _basis = writer_test_command(manifest, phase, task)
    printed = proof.get("printed") if cmd else None
    body[_fr.GAPS_FIELD] = case_binding_gaps(task, None, printed, cmd)
    body[_fr.UNCHECKED_FIELD] = (_fr.case_binding_unchecked(task, cmd)
                                 if cmd and printed is not None else [])
    body[CASES_BASIS_FIELD] = CASES_BASIS
    out, stop = _verb_or_stop(ctx, "audit-task.py", [
        "file-return", task["id"], "--role", "executor", ctx["manifest"],
        "--project-dir", ctx["project"]], stdin=json.dumps(body, indent=2) + "\n")
    if stop is not None:
        return stop
    held = writer_state(ctx, task)
    if held["dispatches"]:
        held[FILED_SEQ] = held["dispatches"][-1]["seq"]
        keep_writer(ctx, task, "writer", held)
    if tree:
        carry_work(ctx, task, tree, held_wave(ctx).get("records"))
    ctx["did"].append("%s writer return filed by the drive as the task's %s, "
                      "red-first %s; stamp taken after the gate"
                      % (task["id"], recorded_round(out), block.get("status")))
    return None


def brief_scope(task):
    """What an executor's brief was written over: the task's `files` and
    `tests`, in one canonical spelling. A brief printed under one scope and
    then overtaken by a widening was never the dispatch of the scope the task
    holds now."""
    return json.dumps({"files": list(task.get("files") or []),
                       "tests": task.get("tests")
                       if isinstance(task.get("tests"), dict) else {}},
                      sort_keys=True)


def scope_digest(task):
    """A short digest of the scope an executor's brief is written over
    (`brief_scope`), as the stop note carries it."""
    return hashlib.sha256(brief_scope(task).encode("utf-8")).hexdigest()[:12]


def stop_note_text(task, role, kind):
    """The stop note for handing `task` to `role`, as `kind` (`agent` or
    `session`), at its current start."""
    return STOP_NOTE % (role, kind, task.get("startedAt"), scope_digest(task))


def hand_out(task, role="executor"):
    """`(kind, scope digest)` of the newest stop note `task` carries for `role`
    at the start it holds now - the brief's - or None when none was written:
    the task was never handed out for this start. A note of an earlier start
    is history."""
    held = None
    for note in task.get("notes") or []:
        found = _STOP_NOTE_RE.match(str((note or {}).get("text") or "")
                                    if isinstance(note, dict) else "")
        if found and found.group(1) == role \
                and found.group(3) == str(task.get("startedAt")):
            held = (found.group(2), found.group(4))
    return held


def handed_out(task, role="executor"):
    """The scope digest of the newest hand-out `task` carries for `role` at its
    current start (`hand_out`), or None when none was written."""
    held = hand_out(task, role)
    return held[1] if held else None


def dispatch_out(ctx, task, role):
    """Whether `role`'s dispatch for `task`'s current start is out: the
    executor's read off the task's stop note, the reviewer's off its hand-out
    and the round it was handed (`reviewer_out`)."""
    if role == "executor":
        return handed_out(task, role) is not None
    return reviewer_out(ctx, task)


def no_return_facts(ctx, task):
    """The fields a `no-executor-return` decision carries: the kind of hand-out
    its executor had (read off the stop note, never guessed from the config,
    which may have changed since) and, for a session, the recorded session an
    answer of `resume` goes to - None when no outcome of this start carried one
    or its resume rounds are spent."""
    kind = (hand_out(task) or ("agent", None))[0]
    if kind != "session":
        return {"kind": kind, "session": None}
    held = writer_state(ctx, task)
    session = (recorded_session(task) if held["resumes"] < MAX_RESUME_ROUNDS
               else None)
    # `lost`: the stop note says a session was handed out, and neither a
    # hand-out nor a record of this start is left - on disk or on the task -
    # so the state directory went after the dispatch and what the session
    # returned cannot be read. That is a record lost, not a writer that filed
    # nothing, and the decision says which.
    return {"kind": kind, "session": session, "lost": not held["dispatches"]}


def stale_brief(task):
    """Whether `task`'s executor brief was handed out under a scope the task no
    longer holds - a widening between the hand-out and any return. A task
    never handed out says nothing about which scope it was printed under."""
    held = handed_out(task)
    return held is not None and held != scope_digest(task)


def untrusted_key(session):
    """What a wait's naming of untrusted edits is remembered by: the session
    that said it, so every poll of one session within a start is quiet - the
    paths a running writer has changed so far are no part of it, or each new
    file would write a note of its own - while a session that resumes the run
    hears it again. A caller with no session id is one caller."""
    return hashlib.sha256(("%s" % (session or "",)).encode("utf-8")
                          ).hexdigest()[:12]


def untrusted_named(task, digest):
    """Whether `task` carries a note saying the edits behind `digest` were named
    untrusted at its current start."""
    for note in task.get("notes") or []:
        found = _UNTRUSTED_NOTE_RE.match(str((note or {}).get("text") or "")
                                         if isinstance(note, dict) else "")
        if found and found.group(1) == str(task.get("startedAt")) \
                and found.group(2) == digest:
            return True
    return False


def untrusted_said(ctx, phase, task, tree=None, once=False):
    """Say that the edits left in `tree` (the phase's own when None) by an
    executor handed `task` and never heard from are untrusted: no filed return
    and no commit carrying a verdict stands behind them. They are named and
    left where they are - never discarded, never committed here - against the
    verdict commits git holds for the task. Nothing when the task was not
    handed out for this start, has a return, or the tree holds no change; a
    tree git cannot list is said so, never read as an unchanged one.

    `once` is a step that repeats while a session may still be running (a
    wait): the disk cannot say whether it runs or was killed, so the line says
    it is running or not started and its changes not yet filed - untrusted
    until they are - and says it once for each start and calling session
    (`untrusted_key`), a note on the task being the memory - so a poll is quiet
    and the session that resumes the run is told - and a refused note is
    warned and the line said anyway. A decision says it on every print, since
    it is what its human answers over, and says the executor filed no
    return."""
    if handed_out(task) is None or _fr.writer_record(task) is not None:
        return
    paths = diff_paths(ctx, phase, tree)
    if paths is not None and not paths:
        return
    digest = untrusted_key(os.environ.get("CLAUDE_CODE_SESSION_ID"))
    if once and untrusted_named(task, digest):
        return
    found, why = _commit_trail.task_verdicts(ctx["gitRoot"])
    verdict = (found or {}).get(task["id"])
    if found is None:
        basis = "git could not be asked for its verdict commits (%s)" % (why,)
    elif verdict is None:
        basis = "no commit carries a verdict for %s" % (task["id"],)
    else:
        basis = "its newest verdict commit is %s (%s)" % (
            verdict["sha"][:7], verdict.get("status") or "no gate word")
    where = "its tree" if tree else "the project tree"
    lead = ("the writer session is still running or not started" if once
            else "the executor handed it filed no return")
    if paths is None:
        ctx["did"].append(
            "%s: %s, and git could not list the changes in %s, so whatever it "
            "holds is untrusted - left as it is, never discarded; %s"
            % (task["id"], lead, where, basis))
    else:
        ctx["did"].append(
            "%s: %s; its %d changed path(s) in %s are %s - left as they are, "
            "never discarded; %s: %s%s" % (
                task["id"], lead, len(paths), where,
                "not yet filed, so untrusted until they are" if once
                else "untrusted", basis, ", ".join(paths[:5]),
                " (+%d more)" % (len(paths) - 5) if len(paths) > 5 else ""))
    if once:
        refused = note_task(ctx, task, UNTRUSTED_NOTE % (task.get("startedAt"),
                                                        digest))
        if refused is not None:
            warn(ctx, "the naming of %s's untrusted edits was not noted (%s), "
                 "so a poll says it again" % (task["id"], refused))


def scope_change(executor, task):
    """`(was, now)` when the stamp on `executor`'s filing holds a file list other
    than the one `task` declares now, else None. A filing with no readable stamp
    says nothing about the scope it was made under, so it is no change."""
    stamp, problem = _tree_stamp.parse_stamp((executor or {}).get("stamp"))
    if problem is not None:
        return None
    was = list(stamp.get("scope") or [])
    now = _tree_stamp.declared_scope(task.get("files"))
    return None if was == now else (was, now)


def scope_change_why(was, now):
    """The two lists a scope change is between, as the decision's one clause."""
    added = [f for f in now if f not in was]
    dropped = [f for f in was if f not in now]
    return _clip("filed under %d files, now %d; added [%s]; dropped [%s]" % (
        len(was), len(now), ", ".join(added), ", ".join(dropped)), 180)


def scope_run_current(ctx, manifest, phase, task):
    """`(word, why)` - whether `task`'s green gate run for this start
    (`held_run`) was measured under the file list the task declares now, what
    a `close` at scope-changed stands on, asked as the commit's binding asks it
    (`_tree_stamp.field_state`): `agrees` when the declared-work digest the run
    recorded (`testedState.scopeDigest`) is the one the list gives now
    (`claim_digest`), `moved` when it is not or no green is held, and
    `not-declared` for a task declaring no files, or a gate with no entries,
    which no digest binds. `unanswerable` when a side is None - `why` says
    which, and whether a run of the gate could answer it (`settled`): not when
    the digest cannot be taken now, nor when the run recorded none over the
    list as it stands (`scopeListDigest`), which a run of the same list records
    the same way."""
    fresh = plan_task(ctx, task)
    entries, _source = _mio.gate_entries(phase, fresh)
    if not entries or not fresh.get("files"):
        return _tree_stamp.NOT_DECLARED, None
    held = held_run(ctx, fresh, GATE_PASSED)
    if held is None:
        return _tree_stamp.MOVED, "no green is held for the start"
    _row, measured, _why = held_and_measured(ctx, held["runId"])
    tested = (measured or {}).get("testedState") or {}
    digest, basis = claim_digest(ctx, fresh, held.get("tree"))
    word = _tree_stamp.field_state("scopeDigest", tested.get("scopeDigest"),
                                   digest, True)
    if word != _tree_stamp.UNANSWERABLE:
        return word, None
    if digest is None:
        return SCOPE_SETTLED, ("the declared-work digest cannot be taken now (%s)"
                               % (basis,))
    excluded, _dropped = _evio.recorded_paths(ctx["project"], ctx["manifest"],
                                              ctx.get("config"))
    listed = _tree_stamp.scope_list_digest(fresh.get("files"), excluded=excluded)
    why = "run %s recorded no declared-work digest (%s)" % (
        held["runId"], tested.get("scopeBasis") or "no basis recorded")
    if listed is not None and tested.get("scopeListDigest") == listed:
        return SCOPE_SETTLED, why + ", over the files the task declares now"
    return word, why


# `scope_run_current`'s word for a question no run of the gate can answer.
SCOPE_SETTLED = "unanswerable-settled"


def scope_gate(ctx, manifest, phase, task, tree=None):
    """Measure `task`'s gate under the scope it holds now, before scope-changed
    offers `close`: None once a green run of that list is held, else the
    decision or stop the gate step returns.

    A GREEN RECORDED UNDER THE OLD LIST IS NOT ONE TO CLOSE ON. The commit binds
    the run's declared-scope digest, so a `close` accepted over it was refused
    three steps later with a sentence about digests, and the orchestrator
    re-recorded the gate by hand. The run is measured afresh (`--no-reuse`): a
    repeated verdict stands on the run it repeats, which recorded the old
    list - asked of this call alone, so a first run still in the background
    notes nothing on each poll (`measure_fresh`).

    A DIGEST NO RUN CAN TAKE IS A STOP THAT SAYS WHY, never a run on every
    `next`: a run that recorded none over the list as it stands is what the
    next run of it records too, and the commit refuses a verdict it cannot
    bind (`scope_run_current`)."""
    word, why = scope_run_current(ctx, manifest, phase, task)
    if word in (_tree_stamp.AGREES, _tree_stamp.NOT_DECLARED):
        return None
    if word == SCOPE_SETTLED:
        return _stopped(ctx, "%s: whether its green was measured under the files "
                        "it declares now is not established - %s; a run of the "
                        "gate would answer the same, and a close over it is "
                        "refused by the commit for the same reason"
                        % (task["id"], why))
    if word == _tree_stamp.UNANSWERABLE:
        ctx["did"].append("%s: %s, so the gate is measured again" % (task["id"], why))
    measure_fresh(ctx, task)
    return gate_step(ctx, manifest, phase, task, tree)


# The scope a human - or a widening the drive made on a recorded basis - accepted
# the task's filing is closed under, noted on its start (`note_mark`).
SCOPE_ACCEPTED = "scopeAccepted"


def accept_scope(ctx, task, why):
    """Record that the scope `task` holds now is the one its filing is closed
    under, so the drive does not ask about it again within this start."""
    held = plan_task(ctx, task)
    return note_mark(ctx, held, SCOPE_ACCEPTED, {
        "scope": _tree_stamp.declared_scope(held.get("files")), "why": why})


def project_relative(ctx, path):
    """`path` from the project root when it lies inside it, else as given. The
    agent works from the project root, and a print whose size grew with where
    the project happens to sit on disk could not keep `INSTRUCTION_BYTES`."""
    full = os.path.abspath(os.path.join(ctx["project"], path))
    rel = os.path.relpath(full, ctx["project"])
    return path if rel.startswith("..") else rel.replace(os.sep, "/")


def member_project(ctx, tree):
    """The project's directory inside `tree`, a checkout of the git root: `tree`
    itself where the project IS the git root (or `tree` is None), else `tree`
    with the project's place under `ctx["gitRoot"]` appended.

    A member's worktree is a checkout of the whole repository, so for a project
    nested under its git root its top is not where the project's files, the
    gate's commands or the project-relative record paths are. Everything that
    reads a task's declared `files` or runs the gate's commands reads them from
    here. The stamp helper is handed the checkout's top instead and finds the
    project itself: it prefixes the project's offset under its git root (read
    off the manifest it is given) onto the task's declared entries, so the
    paths it digests, copies and names are checkout-relative while the plan's
    stay project-relative."""
    if not tree:
        return tree
    rel = os.path.relpath(ctx["project"], ctx["gitRoot"])
    if rel == "." or rel == ".." or rel.startswith(".." + os.sep):
        return tree
    return os.path.join(tree, *rel.split(os.sep))


def record_gate(ctx, phase, task, tree=None, no_reuse=False, verbose=False):
    """`(code, stdout, stderr)` of the task's recorded gate run - measured in
    the project's directory inside `tree` (`member_project`) when the task runs
    in a tree of its own, and recorded in the project's ledger either way.
    `no_reuse` measures even where an earlier verdict on the same tree could be
    repeated: what a `rerun` asks for. `verbose` asks for the long form
    (`READ_BACK_FORM`), which a read-back reads. The runs it may repeat are
    the start's `MEASURED_MARK`s, every one read off a run this drive started
    - its own subprocess's output, or a background run's receipt - and every
    run it records is noted as one."""
    named = [] if no_reuse else measured_names(ctx, task)
    got = run_verb(ctx, "run-test-gate.py",
                   gate_args(ctx, phase, task, tree, no_reuse, named=named)
                   + (READ_BACK_FORM if verbose else []))
    keep_measured(ctx, task, got[1])
    return got


def receipt_path(ctx, token):
    """Where the background run launched under `token` writes what it recorded
    (`RECEIPT_FLAG`) - in the drive's state directory, named by the token with
    every character a file name may not hold replaced."""
    return os.path.join(state_root(ctx), RECEIPTS_DIR,
                        re.sub(r"[^A-Za-z0-9._-]", "_", str(token)))


def launched_name(ctx, launched, run_id):
    """`[RUNID:DIGEST]` the background run of the launch mark `launched` wrote
    to its receipt (`receipt_path`) when it recorded `run_id` - the run's own
    output, never the plan's row of it, which a session can rewrite after the
    run - and the receipt removed once read. `[]` when there is no receipt, it
    does not read, or it names another run: the ask after it then measures,
    which costs time and never repeats a row this drive did not see recorded.
    The plan's row is compared against the digest by the gate itself
    (`_evidence_io.reuse_refusal`)."""
    token = (launched or {}).get("launch")
    if not token or not run_id:
        return []
    path = receipt_path(ctx, token)
    try:
        with open(path, "r", encoding="utf-8") as fh:
            named, _bad = _evio.parse_reuse_only(fh.read().split())
    except (OSError, ValueError):
        return []
    try:
        os.remove(path)
    except OSError:
        pass
    return ["%s:%s" % (run_id, named[run_id])] if run_id in named else []


def recorded_pairs(text):
    """`RUNID:DIGEST` for every run a gate's output says it recorded."""
    return ["%s:%s" % pair for pair in _RECORDED.findall(text or "")]


def measured_names(ctx, task):
    """The `MEASURED_MARK` values noted on `task`'s current start."""
    return [value for value in _fr.start_marks(plan_task(ctx, task),
                                               MEASURED_MARK)
            if isinstance(value, str)]


def keep_measured(ctx, task, text):
    """Note each run `text` (this drive's own gate subprocess's output) says
    it recorded as a `MEASURED_MARK` on `task`'s start (`keep_pairs`)."""
    keep_pairs(ctx, task, recorded_pairs(text))


def keep_pairs(ctx, task, pairs):
    """Note each `RUNID:DIGEST` in `pairs` - read off a run this drive started -
    as a `MEASURED_MARK` on `task`'s start, once. A note that could not be
    written is not a stop: the run it would have named is then measured
    again, which costs time and never repeats a row nobody named."""
    held = set(measured_names(ctx, task))
    for pair in pairs:
        if pair in held:
            continue
        held.add(pair)
        note_task(ctx, plan_task(ctx, task),
                  _fr.mark_note_text(ctx["project"], plan_task(ctx, task),
                                     MEASURED_MARK, pair))


def gate_args(ctx, phase, task, tree=None, no_reuse=False, absolute=False,
              named=()):
    """The arguments of the task's recorded gate run - one spelling for the
    run the drive makes from the project and the command it hands the
    orchestrator, whose shell may stand anywhere: `absolute` makes each path
    absolute. `named` is the runs a repeat may come from (`--reuse-only`); the
    command handed out names none, so a hand run measures."""
    where = member_project(ctx, tree)
    fix = os.path.abspath if absolute else (lambda path: path)
    return ([fix(ctx["manifest"]), phase["id"], "--task", task["id"], "--record",
             "--project-dir", fix(ctx["project"])]
            + (["--tree", fix(where)] if where else [])
            + (["--no-reuse"] if no_reuse else [])
            + [arg for name in named for arg in ("--reuse-only", name)])


def task_gate(ctx, phase, task, tree=None):
    """The task's recorded gate run, measured afresh when a `rerun` answer
    marked this start - the mark is spent on this one run, so a later plain run
    may repeat a verdict again. A rerun the gate answered by repeating the red
    it was asked about would hand the same decision straight back."""
    kw = {}
    if tree:
        kw["tree"] = tree
    if rerun_owed(ctx, task):
        kw["no_reuse"] = True
    return record_gate(ctx, phase, task, **kw)


def owed_followers(ctx, text):
    """`(runId, records)` - the `followersOwed` of the row a gate run's output
    says it recorded; `[]` when it names no row, or the ledger cannot be read
    (the red then stands as the decision it always was)."""
    found = _RUN_ID.search(text or "")
    if not found:
        return None, []
    return found.group(1), run_followers(ctx, found.group(1))


def run_followers(ctx, run_id):
    """The `followersOwed` records of the ledger row `run_id` names, each with a
    path; `[]` when there is no such row or the ledger cannot be read."""
    try:
        rows = recorded_runs(ctx)["rows"]
    except Exception:                                          # noqa: BLE001
        return []
    # A repeated verdict's row names the run that measured it, and the
    # followers are that run's: a red a gate run inside `next` repeated
    # reaches here as one, and so does a background row that repeated one,
    # whose own id `recorded_red` names.
    row = _evio.row_by_run(rows, run_id)
    row = _evio.measured_row(rows, row) or row or {}
    return [f for f in row.get(_evio.FOLLOWERS_KEY) or []
            if isinstance(f, dict) and isinstance(f.get("path"), str)]


def widen_task(ctx, task, paths, basis):
    """Declare `paths` beside the task's files with `basis` noted, and accept
    that scope so no scope-changed decision asks about it. None, or the stop."""
    manifest, _phase = load_phase(ctx)
    files = list((_mio.tasks_by_id(manifest).get(task["id"]) or task).get("files") or [])
    new = [p for p in dict.fromkeys(paths) if p not in files]
    if not new:
        return None
    _out, stop = _verb_or_stop(ctx, "audit-task.py", _task_args(
        ctx, "scope", task["id"], "--files", ",".join(files + new)))
    if stop is not None:
        return stop
    _out, stop = _verb_with_text(
        ctx, "audit-task.py", _task_args(ctx, "note", task["id"]), "--text",
        "files widened by %s: %s" % (", ".join(new), basis))
    if stop is not None:
        return stop
    stop = accept_scope(ctx, task, basis)
    if stop is not None:
        return stop
    ctx["did"].append("%s widened by %s (%s)" % (task["id"], ", ".join(new), basis))
    return None


def follow_red_gate(ctx, phase, task, text, tree=None):
    """`(print, gate)` for a red gate whose row owes followers, once per start.

    Every follower path joins the task's files first, the row that owed it
    noted as the basis, so neither the task's commit nor its integration asks
    about it. A generated follower is then regenerated by its recipe in the
    task's tree and the gate measured again: `gate` is that `(code, out, err)`.
    A recipe that needs a browser is `print`, the orchestrator's instruction;
    a recipe that fails is `print`, a stop; a re-gate the gate's recorded mean
    sends to the background (`chosen_task_gate`) is `print`, its dispatch, and
    the next call reads its row back. `(None, None)` when nothing was owed or
    nothing could be regenerated - the red stands."""
    run_id, owed = owed_followers(ctx, text)
    files = set(plan_task(ctx, task).get("files") or [])
    if not owed or all(f["path"] in files for f in owed):
        return None, None
    stop = widen_task(ctx, task, [f["path"] for f in owed], "owed by %s on run %s"
                      % (", ".join(sorted(set(str(f.get("owner")) for f in owed))), run_id))
    if stop is not None:
        return stop, None
    # A recipe is printed by a gate step, which runs in the project directory,
    # so its paths are project-relative: it runs where the project is, inside
    # the member tree when the task has one.
    where = member_project(ctx, tree) or ctx["project"]
    made = [f for f in owed if f.get("recipe") and not f.get("needsBrowser")]
    for follower in made:
        code, said = _evio.run_recipe(follower["recipe"], where)
        if code != 0:
            return _stopped(ctx, "the recipe for %s %s: %s" % (
                follower["path"], "could not run" if code is None else "exited %d"
                % (code,), _excerpt.reason_of(*said) or "no output")), None
        ctx["did"].append("%s regenerated by its recipe" % (follower["path"],))
    browser = [f for f in owed if f.get("recipe") and f.get("needsBrowser")]
    if browser:
        return follow_said(ctx, task["id"], [f["recipe"] for f in browser],
                           project_relative(ctx, where)), None
    if not made:
        return None, None
    return chosen_task_gate(ctx, phase, task, tree)


def moved_fields(result):
    """The fields a stale comparison names as moved, each with the paths a moved
    `content` names."""
    moved = []
    for field in (result or {}).get("fields") or []:
        if field.get("state") != "moved":
            continue
        paths = field.get("paths") or []
        moved.append("%s: %s" % (field["field"], ", ".join(paths[:2])
                                 + (" +%d" % (len(paths) - 2) if len(paths) > 2 else ""))
                     if paths else field["field"])
    return moved


def grade_stamp(ctx, stamp, tree=None):
    """The did-line clause for the executor's stamp, graded against the tree it
    was taken in as it stands now - the task's own tree in a wave, else the
    phase tree: current, stale with the fields that moved, or why it could not
    be graded."""
    if not isinstance(stamp, str) or not stamp.strip():
        return "stamp not graded (the return carries none)"
    code, out, err = run_verb(ctx, "stamp-verification.py", [
        "compare", "--project", tree or ctx["gitRoot"], "--stamp", stamp, "--json"])
    try:
        result = json.loads(out)
    except ValueError:
        return "stamp not graded (compare exit %d: %s)" % (
            code, _excerpt.reason_of(err, out) or "no output")
    verdict = result.get("verdict")
    if verdict == "stale":
        return "stamp stale (moved %s)" % ("; ".join(moved_fields(result)) or "?",)
    if verdict == "current":
        return "stamp current"
    return "stamp %s (git could not answer; not unchanged)" % (verdict,)


def unsuppliable_intent(reviewer):
    """Whether the reviewer's `cannot-tell` names, in `intent.missing`, the
    task's description - an input the task's text holds or lacks, which no
    writer round can supply, so sending the task back would buy nothing."""
    intent = (reviewer or {}).get("intent") or {}
    missing = intent.get("missing") if isinstance(intent.get("missing"), list) else []
    return intent.get("answer") == "cannot-tell" and any(
        "description" in str(m).lower() for m in missing)


def sendback_owed(reviewer):
    """`(findings, intent)` of a task reviewer's return the writer can still
    act on: every finding whose severity is not `CARRY_SEVERITY` (an unknown
    one is not low), and the intent clause (`review_items`) unless it is a
    `cannot-tell` no writer round can answer (`unsuppliable_intent`)."""
    findings = [f for f in (reviewer or {}).get("findings") or []
                if isinstance(f, dict) and f.get("severity") != CARRY_SEVERITY]
    intent = "" if unsuppliable_intent(reviewer) else review_items(reviewer)
    return findings, intent


def review_items(reviewer):
    """What in the reviewer's return only a human can settle, as one clause."""
    intent = (reviewer or {}).get("intent") or {}
    items = []
    if intent.get("answer") in ("diverges", "cannot-tell"):
        items.append("intent %s" % (intent["answer"],))
    if intent.get("redFirst") == "not-proved":
        items.append("red-first not-proved")
    return ", ".join(items)


# `claim_section`, `case_binding_gaps` and `floor_contradicted_clause` live in
# `_filed_returns.py`, not here - ONE HOME for logic the reviewer brief
# (`audit-lookup.py`) and this driver both need, below both in the layer
# graph. Two entry points may not runtime-load each other
# (`_deps.layer_violations()`), which is what putting the first version of
# `claim_section` here and loading it FROM `audit-lookup.py` tripped - a
# same-layer edge neither module's own layer may carry. Aliased here, not
# re-defined, so this file's own cases (`test_drive_phase.py`) and anything
# that reads `M.claim_section` off this module keep working unchanged.
claim_section = _fr.claim_section
case_binding_gaps = _fr.case_binding_gaps
floor_contradicted_clause = _fr.floor_contradicted_clause


# --- CI at a cadence --------------------------------------------------------------
# A phase that runs for days used to meet CI only when it landed, so what it
# broke on another platform surfaced after the work on top of it was done.
# `ci.cadence` asks earlier: at a close that makes it due the driver pushes the
# phase tip to `ci/<phase>` and dispatches the workflow there, and it never
# waits - the verdict is read at the NEXT close (and at sign-off, so the last
# run is not dropped). The drive only finds the run; `full-gate.py --ci-run`
# reads it, records it on the phase as `ci` and files the bug a red one owes -
# the one path from CI to the plan, so nothing here files a bug. At a close
# whatever is not concluded or not readable is a did-line; just before the
# sign-off commit every outcome is recorded (`ci_settle`), so that commit
# carries what CI had said by then and a CI read never leaves a phase with no
# way on. Absent, the driver makes no CI call at all.
#
# WHAT IS OUT IS READ FROM GIT AND THE PHASE, never from a file of the drive's:
# `refs/audit/ci/<phase>` (`CI_REF_NS`) names a blob holding the cadence's mark
# (`ci_marked`) - the commit the last dispatch pushed, the moment of that
# dispatch, and the tasks already done then. The first close under a cadence
# writes it with no commit, the moment the phase started and the tasks done
# before that close (`ci_after_close`); each dispatch writes it again
# (`ci_dispatch`). A run is left out while the phase's `ci` records no
# conclusion for the commit the mark names (`ci_left_out`), and the cadence
# counts from the mark: the closes since are the done tasks it does not list,
# the hours since run from its moment (`ci_since`).
CI_TIMEOUT = 120
CI_REF_NS = "refs/audit/ci/"
CI_LIST_FIELDS = "databaseId,headSha,status,conclusion,url"


def ci_run(ctx, argv):
    """`(code, stdout, stderr)` of one git or `gh` call, from the git root. The
    one seam to a remote: it never raises, never reads stdin and never prompts
    for credentials, so a missing `gh` or a refused push is a code, not a hang."""
    env = dict(os.environ)
    env["GIT_TERMINAL_PROMPT"] = "0"
    env["GH_PROMPT_DISABLED"] = "1"
    try:
        done = subprocess.run(argv, cwd=ctx["gitRoot"], env=env, text=True,
                              encoding="utf-8", errors="replace",
                              stdin=subprocess.DEVNULL, capture_output=True,
                              timeout=CI_TIMEOUT)
    except (OSError, subprocess.SubprocessError) as exc:
        return 127, "", "%s: %s" % (type(exc).__name__, exc)
    return done.returncode, done.stdout, done.stderr


def ci_now():
    return datetime.datetime.now(datetime.timezone.utc).timestamp()


def ci_started(phase):
    """The epoch second the phase's `startedAt` names, or None."""
    try:
        moment = datetime.datetime.strptime(
            str(phase.get("startedAt") or ""), "%Y-%m-%dT%H:%M:%SZ")
    except ValueError:
        return None
    return moment.replace(tzinfo=datetime.timezone.utc).timestamp()


def ci_due(cadence, since, now):
    """Whether a dispatch is owed: `closes` task closes since the last one, or
    `hours` of phase time since it - `since` is `ci_since`'s `(closes, at)`.
    Either is enough; one left unset never is."""
    closes, hours = cadence.get("closes"), cadence.get("hours")
    if closes and since[0] >= closes:
        return True
    return bool(hours and now - (since[1] if since[1] is not None else now)
                >= hours * 3600)


def ci_ref(phase_id):
    """The ref a dispatch points at the commit it pushed for `phase_id`."""
    return CI_REF_NS + _lock_alphabet(str(phase_id).lower())


def ci_marked(ctx, phase_id):
    """The cadence's mark for `phase_id` - `{"sha", "at", "done"}`, the blob
    `ci_ref` names - or None when no close under a cadence wrote one here, or
    the blob does not read as one."""
    code, out, _err = carry_git(ctx["gitRoot"], [
        "cat-file", "blob", ci_ref(phase_id)])
    try:
        mark = json.loads(out.decode("utf-8", "replace")) if code == 0 else None
    except ValueError:
        mark = None
    return mark if isinstance(mark, dict) else None


def ci_dispatched(ctx, phase_id):
    """The commit the last dispatch of `phase_id` pushed, as its mark names it
    (`ci_marked`), or None when no dispatch was made here."""
    return str((ci_marked(ctx, phase_id) or {}).get("sha") or "") or None


def ci_done(phase):
    """The ids of `phase`'s done tasks, sorted - what a mark lists."""
    return sorted(str(t["id"]) for t in _tasks(phase) if t.get("status") == "done")


def ci_mark(ctx, phase_id, mark):
    """Write `mark` as a blob and point `ci_ref` at it: `(True, "")`, or
    `(False, why)` when git would not write either. A local ref, never
    pushed."""
    code, out, err = carry_git(ctx["gitRoot"], ["hash-object", "-w", "--stdin"],
                               stdin=json.dumps(mark, sort_keys=True).encode("utf-8"))
    blob = out.decode("utf-8", "replace").strip() if code == 0 else ""
    if blob:
        code, _out, err = carry_git(ctx["gitRoot"], ["update-ref", ci_ref(phase_id),
                                                     blob])
    return (True, "") if blob and code == 0 else (
        False, err or "exit %d" % (code,))


def ci_unmark(ctx, phase_id):
    """Take `ci_ref` away once the phase is through: a did-line when git would
    not, so a ref left behind is said rather than found later. Asked only
    under a `ci.cadence`, the one setting that dispatches; a ref a cadence
    since taken out of the config left stays, read by nothing."""
    cadence, _problem = _config_rules.ci_cadence_setting(ctx.get("config"))
    if cadence is None or ci_marked(ctx, phase_id) is None:
        return
    code, _out, err = carry_git(ctx["gitRoot"], ["update-ref", "-d",
                                                 ci_ref(phase_id)])
    if code != 0:
        ctx["did"].append("%s left in place (%s)" % (
            ci_ref(phase_id), err or "exit %d" % (code,)))


def ci_left_out(ctx, phase):
    """`{"sha", "branch"}` of the run the last dispatch left out, or None: the
    commit the mark names (`ci_dispatched`) while the phase's `ci` records no
    conclusion for that commit - the record `full-gate.py --ci-run` writes once
    a run of it completed."""
    sha = ci_dispatched(ctx, phase["id"])
    if not sha:
        return None
    held = phase.get("ci") if isinstance(phase.get("ci"), dict) else {}
    recorded = str(held.get("sha") or "")
    if recorded and sha.startswith(recorded) and "conclusion" in held:
        return None
    return {"sha": sha, "branch": ci_branch(phase)}


def ci_since(ctx, phase):
    """`(closes, at)` since the mark (`ci_marked`): the done tasks it does not
    list - each a close made under the cadence after it - and its moment, the
    last dispatch's or, before any, the phase's start. `(0, None)` with no
    mark: no close has been made under a cadence."""
    mark = ci_marked(ctx, phase["id"])
    if mark is None:
        return 0, None
    listed = set(str(t) for t in mark.get("done") or [])
    at = mark.get("at")
    return (len([t for t in ci_done(phase) if t not in listed]),
            float(at) if isinstance(at, (int, float)) else None)


def ci_branch(phase):
    return "ci/%s" % (str(phase["id"]).lower(),)


# `full-gate.py`'s exit for a run whose core it could not read (its `E_UNREAD`;
# an entry point is not imported, so `cib1` holds the two equal). The one exit
# that is not a stop: nothing was written, and the drive goes on without it.
CI_UNREAD_EXIT = 6
# Added to every CI stop: the run is read again at the next `next`, and the
# phase has a way on that needs no CI's word at all.
CI_WAY_ON = ("The drive reads this run again at the next `next`; to go on "
             "without CI's word, take `ci.cadence` out of the audit config.")
# How much of a tool's words a basis quotes: one line, cut by `_clip`.
CI_SAID_BYTES = 200


def _ci_said(text):
    """The first non-blank line of `text`, folded and bounded, or "no output"."""
    lines = [" ".join(ln.split()) for ln in str(text or "").splitlines()
             if ln.strip()]
    return _clip(lines[0], CI_SAID_BYTES) if lines else "no output"


def ci_recorded(ctx, run, args, basis=None):
    """`full-gate.py`'s CI verb over `args`: `(code, said, stop)` - its exit,
    its last line with the prefix taken off, and the stop a refusal makes.

    Exit 0 is the did-line `CI <sha>: <said>`. `CI_UNREAD_EXIT` is no stop:
    the caller decides what an unread run is worth. Every other exit stops on
    the verb's own words, which name the next step, and `CI_WAY_ON` after
    them. `basis`, when given, goes on stdin as `--basis -`."""
    argv = [ctx["manifest"]] + list(args) + ["--project-dir", ctx["project"]]
    if basis is None:
        code, out, err = run_verb(ctx, "full-gate.py", argv)
    else:
        code, out, err = run_verb(ctx, "full-gate.py", argv + ["--basis", "-"],
                                  stdin=basis)
    lines = [ln.strip() for ln in (out or "").splitlines() if ln.strip()]
    said = lines[-1] if lines else _ci_said(err) if err else (
        "full-gate.py said nothing")
    if said.startswith("[full-gate] "):
        said = said[len("[full-gate] "):]
    if code == 0:
        ctx["did"].append("CI %s: %s" % (run["sha"][:7], _clip(said, 120)))
        return code, said, None
    if code == CI_UNREAD_EXIT:
        return code, said, None
    kind, text = relay_refusal(ctx, "full-gate.py", code, out + err)
    return code, said, (kind, "%s\n%s" % (text, CI_WAY_ON))


def _ci_unread_why(said, run_id):
    """What `full-gate.py`'s refusal of an unread run says was wrong - the
    text between its `cannot read CI run <id>: ` and `; nothing was written` -
    else its whole line, bounded."""
    head = "cannot read CI run %s: " % (run_id,)
    body = said[len(head):] if said.startswith(head) else said
    return _clip(body.split("; nothing was written")[0], CI_SAID_BYTES)


def ci_settle(ctx, phase, cadence, at_commit=False):
    """Find the run the last dispatch left out, without waiting for it, and hand
    it to the verb that records it: `(done, stop)`. `done` is False while it is
    unread or still going, so nothing is dispatched on top of it.

    The drive files nothing itself: a listed run goes to `full-gate.py
    --ci-run`, which records it on the phase and files a red one's bug. At a
    close, a run still going, not listed, or unreadable (the list or the run)
    is a did-line and nothing is recorded. `at_commit` is the read made just
    before the sign-off commit, and there every outcome leaves a record, so
    the commit says what CI had said by then: a run still going is recorded
    as not reported, and a run not listed, a list that cannot be read, or a
    run listed and not readable goes through `--ci-unreported` with a basis
    saying which read failed in the tool's own words (and `--run` when the
    list named the run). Only a refusal of the record itself, a usage error
    or a lock stops, with the words that name the next step. The run is the
    one `ci_left_out` reads off git and the phase."""
    run = ci_left_out(ctx, phase)
    if not run:
        return True, None
    phase_id = phase["id"]
    sha7 = run["sha"][:7]

    def unreported(basis, run_id=None):
        argv = ["--ci-unreported", run["sha"], "--phase", phase_id]
        if run_id:
            argv += ["--run", str(run_id)]
        return False, ci_recorded(ctx, run, argv, basis=basis)[2]
    code, out, err = ci_run(ctx, [
        "gh", "run", "list", "--workflow", cadence["workflow"], "--branch",
        run["branch"], "--limit", "10", "--json", CI_LIST_FIELDS])
    try:
        rows = json.loads(out) if code == 0 else None
    except ValueError:
        rows = None
    if not isinstance(rows, list):
        why = _ci_said(err or out or "exit %d" % (code,))
        if at_commit:
            return unreported(
                "the run list of %s on %s could not be read when the sign-off "
                "commit read it (gh exited %d: %s), so whether CI reported on "
                "%s is not known" % (cadence["workflow"], run["branch"], code,
                                     why, run["sha"]))
        ctx["did"].append("CI %s unread: %s" % (sha7, _clip(why, 80)))
        return False, None
    mine = [r for r in rows if isinstance(r, dict) and r.get("headSha") == run["sha"]]
    if not mine or mine[0].get("databaseId") in (None, ""):
        what = "not listed yet" if not mine else "unread: listed with no run id"
        if at_commit:
            return unreported(
                ("no run of %s on %s for %s was listed when the sign-off "
                 "commit read it" if not mine else "the run list named a run "
                 "of %s on %s for %s with no run id when the sign-off commit "
                 "read it") % (cadence["workflow"], run["branch"], run["sha"]))
        ctx["did"].append("CI %s %s" % (sha7, what))
        return False, None
    row = mine[0]
    run_id = str(row.get("databaseId"))
    finished = row.get("status") == "completed"
    if not finished and not at_commit:
        ctx["did"].append("CI %s still running" % (sha7,))
        return False, None
    code, said, stop = ci_recorded(ctx, run, ["--ci-run", run_id,
                                              "--phase", phase_id])
    if stop is not None:
        return False, stop
    if code == CI_UNREAD_EXIT:
        why = _ci_unread_why(said, run_id)
        if at_commit:
            return unreported(
                "run %s of %s on %s was listed, and reading it when the "
                "sign-off commit read it failed: %s" % (
                    run_id, cadence["workflow"], run["branch"], why),
                run_id)
        ctx["did"].append("CI %s unread: run %s: %s" % (sha7, run_id,
                                                         _clip(why, 80)))
        return False, None
    if not finished:
        return False, None
    return True, None


def ci_dispatch(ctx, phase, cadence):
    """Push the phase tip to its `ci/` branch and dispatch the workflow there;
    the run is left out for the next close by pointing `ci_ref` at the commit
    pushed. A failed push or dispatch is said and tried again at the next
    close, since nothing was left out to read; a ref git would not write is
    said too, and the next close then dispatches again."""
    sha = git_head(ctx)
    branch = ci_branch(phase)
    if not sha:
        ctx["did"].append("CI not dispatched: HEAD unreadable")
        return
    code, out, err = ci_run(ctx, ["git", "-C", ctx["gitRoot"], "push", "origin",
                                  "+%s:refs/heads/%s" % (sha, branch)])
    if code == 0:
        code, out, err = ci_run(ctx, ["gh", "workflow", "run",
                                      cadence["workflow"], "--ref", branch])
    if code != 0:
        ctx["did"].append("CI not dispatched: %s" % (_clip(
            (err or out or "exit %d" % (code,)).strip(), 80),))
        return
    marked, why = ci_mark(ctx, phase["id"], {"sha": sha, "at": ci_now(),
                                             "done": ci_done(load_phase(ctx)[1])})
    if not marked:
        ctx["did"].append("CI dispatched on %s at %s, and %s not written (%s): "
                          "the next close does not read it" % (
                              branch, sha[:7], ci_ref(phase["id"]), why))
        return
    ctx["did"].append("CI dispatched on %s at %s" % (branch, sha[:7]))


def ci_after_close(ctx, phase, task=None):
    """What `ci.cadence` owes a close of `task`: the verdict of the run left
    out, then - when the cadence says so and nothing is out - a new dispatch.
    The stop, or None. No cadence, no call. The first close under a cadence
    marks where it counts from (`ci_mark`): the tasks done before this close,
    so a close made before the cadence was set is never counted."""
    cadence, problem = _config_rules.ci_cadence_setting(ctx["config"])
    if problem:
        ctx["did"].append("ci.cadence unread: %s" % (_clip(problem, 100),))
        return None
    if cadence is None:
        return None
    # Read fresh: the close just made is on the plan now, and the closes since
    # the last dispatch are counted off it (`ci_since`).
    _manifest, phase = load_phase(ctx)
    if ci_marked(ctx, phase["id"]) is None:
        closed = str((task or {}).get("id") or "")
        marked, why = ci_mark(ctx, phase["id"], {
            "sha": None, "at": ci_started(phase) or ci_now(),
            "done": [t for t in ci_done(phase) if t != closed]})
        if not marked:
            ctx["did"].append("%s not written (%s): this close is not counted"
                              % (ci_ref(phase["id"]), why))
    settled, stop = ci_settle(ctx, phase, cadence)
    if stop is not None:
        return stop
    if settled and ci_due(cadence, ci_since(ctx, phase), ci_now()):
        ci_dispatch(ctx, phase, cadence)
    return None


def ci_before_signoff(ctx, phase, at_commit=False):
    """Sign-off reads the run the last close left out, so a verdict that arrived
    after the final close is not dropped: once when sign-off begins, as a close
    reads it, and once more - `at_commit` - just before the sign-off commit,
    where a run CI has not concluded is recorded as not reported, so the commit
    carries the run whatever CI had said by then. The stop, or None. The run
    left out is `ci_left_out`'s reading of `phase`; at the commit the phase is
    read fresh, since a record the read as sign-off began made is on the plan
    by then and the run it concluded is no longer out."""
    cadence, _problem = _config_rules.ci_cadence_setting(ctx["config"])
    if cadence is None:
        return None
    if at_commit:
        phase = load_phase(ctx)[1]
    if ci_left_out(ctx, phase) is None:
        return None
    return ci_settle(ctx, phase, cadence, at_commit=at_commit)[1]


# --- a writer's edit outside the task's files -------------------------------------
# The writer's prompt is plain's and states no scope, so a writer session may edit
# a file the task does not declare. On the writer path that edit is SET ASIDE
# before the commit instead of refusing the whole task: kept as a patch under the
# drive's state directory, put back to HEAD, named in a note. Which paths those are is
# `commit-task-work.py`'s own answer - the `attempt.during` of its `--json`
# refusal, paths changed during the attempt that no in_progress task declares -
# so the drive holds no second reading of "undeclared". The executor path keeps
# the refusal: an agent's brief names the task's files.
SET_ASIDE_DIR = "set-aside"
_COMMITTED = re.compile(r"\bcommitted ([0-9a-f]{7,40})\b")


COMMIT_OVERRIDE = "commitOverride"


def commit_args(ctx, task, override=None):
    """The arguments every `commit-task-work.py` run of `task` takes;
    `override`, the reason a human gave to commit over a refused gate verdict,
    adds `--override-verdict` with it - the verb's own flag, which becomes the
    commit's `Audit-Override` trailer. The reason is joined to the flag in one
    argument (`--override-verdict=<reason>`): a reason a human typed with a
    leading dash is a value there, where as an argument of its own the verb's
    parser would read it as an option."""
    args = [ctx["manifest"], task["id"], "--project", ctx["project"],
            "--subject", str(task.get("title") or task["id"])]
    return args + ["--override-verdict=%s" % (override,)] if override else args


# --- a refusal's words, kept off the plan ------------------------------------------
# A verb's refusal names what it saw - an untracked file's name, a commit hook's
# output - and the plan is committed and pushed. So a refusal's mark holds what
# the decision is computed from and a digest of the words (`WORDS_DIGEST`), and
# the words themselves are written in this working tree's own git directory,
# beside the start records `_scoped_commit` keeps there, under a name made from
# the task, its start and the mark's kind (`kept_words_marker`). The decision
# prints them from the verb's answer as given, and on a later `next` from that
# record when it holds words of the same digest, else says they are kept nowhere
# here (`WORDS_NOT_KEPT`). No decision reads the record, so a clone without it
# decides alike; and the stop the decision writes on the phase carries its
# `STOP_BASIS`, never the words. A close drops the records (`drop_kept_words`).
WORDS_DIGEST = "digest"
STOP_BASIS = "stopBasis"
WORDS_NOT_KEPT = "the verb's words are not kept in this clone"


def words_digest(words):
    """A digest of `words`, any JSON: what a mark keeps in their place."""
    return hashlib.sha256(json.dumps(words, sort_keys=True).encode(
        "utf-8")).hexdigest()[:16]


def kept_words_marker(task, kind):
    """The record `kind`'s words for `task`'s current start are kept under,
    as `_scoped_commit.start_record_path` reads one: a name of hex digits,
    which spells no path."""
    seed = "\0".join((str(task.get("id")), str(task.get("startedAt")), kind))
    return {"record": hashlib.sha256(seed.encode("utf-8")).hexdigest()[:32]}


def keep_words(ctx, task, kind, words):
    """Write `words` where `kind`'s record for `task`'s start lives; "" once
    written, else why not."""
    where, why = _scoped_commit.start_record_path(
        ctx["gitRoot"], kept_words_marker(task, kind))
    if where is None:
        return why
    try:
        _mio.atomic_write_text(where, json.dumps(
            {WORDS_DIGEST: words_digest(words), "words": words}, sort_keys=True))
    except OSError as exc:
        return "the record could not be written (%s)" % (type(exc).__name__,)
    return ""


def kept_words(ctx, task, kind, digest):
    """`(words, why)` - the words `kind`'s record for `task`'s start holds when
    their digest is `digest`, else None and why not."""
    where, why = _scoped_commit.start_record_path(
        ctx["gitRoot"], kept_words_marker(task, kind))
    if where is None:
        return None, why
    try:
        with open(where, "r", encoding="utf-8") as fh:
            record = json.load(fh)
    except FileNotFoundError:
        return None, "no record of them is here"
    except (OSError, ValueError) as exc:
        return None, "their record does not read (%s)" % (type(exc).__name__,)
    words = record.get("words") if isinstance(record, dict) else None
    if digest is None or words is None or words_digest(words) != digest:
        return None, "the record here holds other words"
    return words, ""


def drop_kept_words(ctx, task):
    """Remove every refusal's record of `task`'s start, the task closed: the
    did-line naming each that stayed. Git is asked for the directory once."""
    first, _why = _scoped_commit.start_record_path(
        ctx["gitRoot"], kept_words_marker(task, COMMIT_REFUSAL))
    if first is None:
        return
    for kind in (COMMIT_REFUSAL, INTEGRATION_REFUSAL):
        where = os.path.join(os.path.dirname(first), "%s.json" % (
            kept_words_marker(task, kind)["record"],))
        try:
            os.remove(where)
        except FileNotFoundError:
            pass
        except OSError as exc:
            ctx["did"].append("%s: the %s words' record stayed in the git "
                              "directory (%s)" % (task["id"], kind,
                                                  type(exc).__name__))


def words_or_not_kept(ctx, task, kind, digest, remedy):
    """The words `kind`'s record holds for `task`'s start (`kept_words`), or
    the sentence saying they are kept nowhere here, and `remedy`."""
    words, why = kept_words(ctx, task, kind, digest)
    if words is not None:
        return words
    return "%s (%s); %s" % (WORDS_NOT_KEPT, why, remedy)


# The verb's refusal of a task commit, kept for the start it refused: what the
# commit-refused decision is computed from on every `next` until an answer -
# `rerun`, or `override` with a reason - spends it and the commit is asked
# again (`refused_commit`). It holds the exit code, the run it refused over,
# whether it is the verdict's refusal and the words' digest - never the words.
COMMIT_REFUSAL = "commitRefusal"


def commit_refused(ctx, task, code, text, verdict=False):
    """The decision a refused task commit stops at, `commit-refused`: the verb's
    own words, whole - the refusal and the remedy it names are what the human
    answers over - collapsed to one line, which the signal line bounds as it
    does every reason. The refusal is recorded for the task's start
    (`COMMIT_REFUSAL`), so the commit is asked again only on an answer and a
    refusal is never met by the next `next` asking the same question of the
    same tree; this call decides from the refusal it was just given, and a
    refusal that could not be recorded is the stop `note_mark` names. The
    words are kept off the plan (`keep_words`); one that could not be kept is
    a did-line, never a stop, since no decision reads them.
    `verdict` is whether the refusal carried the gate verdict it refused over
    (`carries_verdict`): `override` is offered only then (`_decide.withheld`)."""
    words = " ".join((text or "").split())
    held = {"code": code, WORDS_DIGEST: words_digest(words),
            "verdict": bool(verdict), "run": newest_run_id(plan_task(ctx, task))}
    stop = note_mark(ctx, task, COMMIT_REFUSAL, held)
    if stop is not None:
        return stop
    unkept = keep_words(ctx, plan_task(ctx, task), COMMIT_REFUSAL, words)
    if unkept:
        ctx["did"].append("%s: the commit refusal's words are printed now and "
                          "not kept for a later next: %s" % (task["id"], unkept))
    return refusal_decision(ctx, task, held, words)


def refusal_decision(ctx, task, held, words=None):
    """The commit-refused decision over the refusal `held` records, printing
    `words` - else the ones kept off the plan for it (`words_or_not_kept`)."""
    if words is None:
        words = words_or_not_kept(
            ctx, plan_task(ctx, task), COMMIT_REFUSAL, held.get(WORDS_DIGEST),
            "answer rerun to ask the commit again and read them")
    return decision(ctx, "commit-refused", task,
                    "exit %d: %s" % (held["code"], words),
                    extra={"code": held["code"], "verdict": held["verdict"],
                           STOP_BASIS: "exit %d: the task's commit was refused%s"
                           % (held["code"], " at its gate verdict"
                              if held["verdict"] else "")})


def refused_commit(ctx, task):
    """The commit-refused decision `task`'s current start owes, computed from
    the refusal its commit recorded (`COMMIT_REFUSAL`) while no answer has
    spent it and no run has been recorded since the one it refused over;
    else None."""
    fresh = plan_task(ctx, task)
    held = _fr.start_mark(fresh, COMMIT_REFUSAL)
    if not isinstance(held, dict) or held.get("run") != newest_run_id(fresh):
        return None
    return refusal_decision(ctx, task, held)


def carries_verdict(answer):
    """Whether a refused `commit-task-work.py --json` answer is the verdict
    check's: it carries the verdict it refused over (`verdict.state` refused),
    which the verb sets on that arm and on no check before it. False for an
    answer that was not read (None), or one that committed."""
    if not isinstance(answer, dict) or answer.get("committed"):
        return False
    verdict = answer.get("verdict")
    return isinstance(verdict, dict) and verdict.get("state") == "refused"


def committed_sha(out):
    """The commit a `commit-task-work.py` run printed it made, or None."""
    found = _COMMITTED.search(out or "")
    return found.group(1) if found else None


def commit_verb(ctx, args):
    """`run_verb` of `commit-task-work.py` with `args`, its length added to
    `ctx[COMMIT_MS]` when the close is timing the commit - so the commit stage
    holds the verb's own runs and nothing the step does between them."""
    clock = time.monotonic()
    try:
        return run_verb(ctx, "commit-task-work.py", args)
    finally:
        if isinstance(ctx.get(COMMIT_MS), list):
            ctx[COMMIT_MS].append((time.monotonic() - clock) * 1000.0)


def refusal_answer(ctx, task, override=None):
    """The JSON answer (`_scoped_commit.answer`'s shape) of a `commit-task-work.py
    --json` run, asked after a refusal to read WHICH arm refused; None when its
    stdout holds no object. A refusal stages nothing, so the run asks the same
    question of the same tree - and a refusal that came and went commits here,
    which the answer then says."""
    _code, out, _err = commit_verb(
        ctx, commit_args(ctx, task, override) + ["--json"])
    try:
        answer = json.loads(out)
    except ValueError:
        return None
    return answer if isinstance(answer, dict) else None


HELD_ASIDE = "dirty before the attempt, or no start snapshot to tell"


def undeclared_split(answer):
    """`(clean, held)` - the git-root paths a refused commit names as changed
    during the attempt with no in_progress task declaring them, when that is the
    WHOLE of its refusal (`attempt.during`, with no declared file older than the
    start - `declaredPredates` - or of mixed age - `mixed` - beside them), split
    by the commit's own `attempt.cleanAtStart`: `clean` the ones HEAD's bytes
    were the start of, which alone may be put back to HEAD, and `held` the rest
    - dirty before the attempt, or with no snapshot to tell - never reverted. An
    answer naming no `cleanAtStart` shows none clean. `([], [])` for any other
    refusal: one from another arm carries no `attempt`."""
    if not isinstance(answer, dict) or answer.get("committed") \
            or not answer.get("refused"):
        return [], []
    attempt = answer.get("attempt")
    if not isinstance(attempt, dict) or attempt.get("declaredPredates") \
            or attempt.get("mixed"):
        return [], []
    during = sorted(set(p for p in attempt.get("during") or []
                        if isinstance(p, str) and p.strip()))
    shown = attempt.get("cleanAtStart")
    shown = set(shown) if isinstance(shown, list) else set()
    return ([p for p in during if p in shown],
            [p for p in during if p not in shown])


def plugin_owned_paths(ctx, paths):
    """The git-root paths among `paths` under a row of
    `_manifest_io.PLUGIN_OWNED_IN_CLAUDE`, placed under the project's
    `.claude/` and the checkout's. The commit leaves these out already; the
    set-aside asks the same table again because a revert is not undone by a
    refusal that follows it. The table and its placement are
    `_scoped_commit.plugin_owned_rels`, the same the commit and the close ask,
    and where git cannot say whether the configuration file is tracked this
    reader asks with `UNKNOWN_PROTECTS`: it reverts what is not placed, so an
    unknown must not leave the file unplaced."""
    _others, named = _scoped_commit.split_plugin_owned(
        paths, _scoped_commit.plugin_owned_rels(
            ctx["project"], ctx["gitRoot"], _scoped_commit.UNKNOWN_PROTECTS))
    return [path for path, _why in named]


def writer_claim(ctx, task):
    """`(text, None)` - the last session's final message, the writer's claim -
    or `(None, why)`. The session is the task's record's; its stream is read
    from the record recomputed for it (`session_stream`)."""
    ran = [e for e in task_sessions(task, "writer") if e.get("sessionId")]
    return session_last_message(session_stream(ctx, task, ran[-1]) if ran else None)


def aside_specs(ctx, plan_paths):
    """`(hooks config, top, specs)` - the checkout's top and each of
    `plan_paths` as the pathspec git reads from there (`_config.plan_to_git`);
    `specs` None when one lies outside the checkout, which no set-aside
    touches."""
    hc = _loader.load_hooks_config(modname="audit__config")
    top = hc.checkout_top(ctx["gitRoot"]) or ctx["gitRoot"]
    specs = [hc.plan_to_git(p, top, ctx["project"]) for p in plan_paths]
    return hc, top, (None if any(s is None for s in specs) else specs)


def aside_plan_paths(ctx, paths):
    """`paths` as the refused commit names them - from the checkout's top - in
    the plan's spelling (`_config.git_to_plan`), sorted."""
    hc = _loader.load_hooks_config(modname="audit__config")
    top = hc.checkout_top(ctx["gitRoot"]) or ctx["gitRoot"]
    return sorted(set(hc.git_to_plan(p, top, ctx["project"]) for p in paths))


def aside_gap(ctx, phase, task, plan_paths):
    """Why setting `plan_paths` aside would open a clause gap, or None: the
    writer's answer read again (`_clause_coverage.check`) against the diff
    without them and the commits the task carried. A clause whose `delivered`
    answer cites one of them is work the writer claims, and a revert would turn
    it into a gap nobody was told of."""
    claim, _why = writer_claim(ctx, task)
    now = diff_paths(ctx, phase)
    carried, _left, why = carried_paths(ctx, phase, task)
    if now is None or carried is None:
        return ("what the tree changed, or the commits %s carried, could not be "
                "read (%s), so whether a clause cites them is not established"
                % (task["id"], why or "git could not list the diff"))
    read = _fr.described(task, phase, _mio.load_manifest(ctx["manifest"]))
    result = _cc.check(_cc.task_clauses(read), claim,
                       sorted((set(now) - set(plan_paths)) | set(carried)),
                       root=ctx["project"])
    if result["covered"]:
        return None
    return "the writer's answer cites a path set aside for a clause (%s)" % (
        _clip(_cc.gap_summary(result), 200),)


def set_aside_file(ctx, task):
    """Where one set-aside of `task` is kept: the drive's state directory, a file
    per set-aside, never one written before."""
    base = os.path.join(ctx["stateDir"], SET_ASIDE_DIR, ctx["phase"], "%s-%s" % (
        task["id"], datetime.datetime.now(datetime.timezone.utc).strftime(
            "%Y%m%dT%H%M%SZ")))
    path, n = base + ".patch", 1
    while os.path.exists(path):
        n += 1
        path = "%s-%d.patch" % (base, n)
    return path


def _git_literal(where, argv, env=None):
    """`(returncode, stdout, stderr)` of one git call over literal pathspecs - a
    path holding `*` names that path - or `(None, b"", why)`."""
    try:
        done = subprocess.run(["git", "-C", where, "--literal-pathspecs"] + list(argv),
                              capture_output=True, env=env, timeout=60)
    except (OSError, subprocess.SubprocessError) as exc:
        return None, b"", exc.__class__.__name__.encode("utf-8")
    return done.returncode, done.stdout, done.stderr


def _git_said(argv, code, err):
    return "git %s %s (%s)" % (argv[0], "could not be run" if code is None
                               else "exited %d" % (code,),
                               _clip(" ".join(err.decode("utf-8", "replace").split()),
                                     160))


def aside_patch(ctx, plan_paths):
    """`(patch bytes, None)` - the binary diff from HEAD of `plan_paths`, a new
    file included, from the checkout's top, in the form `git apply` takes back
    there - or `(None, why)`. Read through a scratch copy of the index: a new
    file has no diff against the index, and staging it in the real one is the
    very stage the commit refuses."""
    _hc, top, specs = aside_specs(ctx, plan_paths)
    if specs is None:
        return None, "a path lies outside the checkout, where git cannot name it"
    code, out, err = _git_literal(top, ["rev-parse", "--git-path", "index"])
    if code != 0:
        return None, _git_said(["rev-parse"], code, err)
    index = out.decode("utf-8", "replace").strip()
    index = index if os.path.isabs(index) else os.path.join(top, index)
    scratch = tempfile.mkdtemp(prefix="drive-aside-")
    try:
        copy = os.path.join(scratch, "index")
        if os.path.isfile(index):
            shutil.copyfile(index, copy)
        env = dict(os.environ, GIT_INDEX_FILE=copy)
        for argv in (["add", "-A", "--"] + specs,
                     ["diff", "--cached", "--binary", "--no-renames", "HEAD", "--"]
                     + specs):
            code, out, err = _git_literal(top, argv, env=env)
            if code != 0:
                return None, _git_said(argv, code, err)
        return out, None
    except OSError as exc:
        return None, "the scratch index could not be made (%s)" % (exc,)
    finally:
        shutil.rmtree(scratch, ignore_errors=True)


def set_aside(ctx, task, plan_paths):
    """Keep `plan_paths` as one patch under the drive's state directory, check that it
    reverses to the tree as it stands, then put each back to HEAD - checked
    out where HEAD holds it, removed where the writer created it. `(patch path,
    None)`, or `(None, why)`. Before the first revert the patch is made,
    written and checked to reverse to the tree, and HEAD's listing read; a
    failure there reverts nothing. A removal that fails after the checkout
    names the paths already put back, and the written patch holds them all."""
    patch, why = aside_patch(ctx, plan_paths)
    if why is not None:
        return None, why
    if not patch.strip():
        return None, "git shows no change of them against HEAD"
    hc, top, specs = aside_specs(ctx, plan_paths)
    path = set_aside_file(ctx, task)
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as fh:
            fh.write(patch)
    except OSError as exc:
        return None, "the patch could not be written to %s (%s)" % (
            project_relative(ctx, path), exc)
    for argv in (["apply", "--check", "-R", path],
                 ["ls-tree", "-r", "-z", "--name-only", "HEAD", "--"] + specs):
        code, out, err = _git_literal(top, argv)
        if code != 0:
            return None, _git_said(argv, code, err)
    # `ls-tree` prints from its cwd, the top it ran in.
    held = set(hc.git_to_plan(p, top, ctx["project"], cwd=top)
               for p in out.decode("utf-8", "replace").split("\0") if p)
    tracked = [s for p, s in zip(plan_paths, specs) if p in held]
    if tracked:
        argv = ["checkout", "-q", "HEAD", "--"] + tracked
        code, _out, err = _git_literal(top, argv)
        if code != 0:
            return None, _git_said(argv, code, err)
    for plan, spec in zip(plan_paths, specs):
        if plan in held:
            continue
        try:
            os.remove(os.path.join(top, *spec.split("/")))
        except FileNotFoundError:
            pass
        except OSError as exc:
            return None, "%s could not be removed (%s), after %s was put back" % (
                plan, exc, ", ".join(tracked) or "nothing")
    return path, None


def settle_aside(ctx, phase, task, paths, code, text):
    """Set `paths` aside (`set_aside`), note them on the task, and stand the
    work on the tree that leaves: prove again where the proof's own reading
    moved (`prove_and_hold`), and measure the gate again, as the ledger records
    no list of what a gate run read and a reverted path may be one of them.
    None when the commit may be asked again, else the stop or the decision.
    Nothing is reverted, and the refusal `text` stops at the decision
    `commit-refused` with why, when one of `paths` is plugin-owned or a clause
    the writer answered cites it."""
    owned = plugin_owned_paths(ctx, paths)
    plan_paths = aside_plan_paths(ctx, paths)
    why = (("%s %s plugin-owned state, which no set-aside reverts"
            % (", ".join(owned), "is" if len(owned) == 1 else "are"))
           if owned else aside_gap(ctx, phase, task, plan_paths))
    patch = None
    if why is None:
        patch, why = set_aside(ctx, task, plan_paths)
    if why is not None:
        return commit_refused(ctx, task, code, "%s\n%s %s not set "
                              "aside: %s" % (text.rstrip("\n"), PREFIX,
                                             ", ".join(plan_paths), why))
    rel = project_relative(ctx, patch)
    said = ("set aside before the commit, outside the task's files: %s - the "
            "writer's change kept as %s (`git apply` it from the checkout's top to "
            "take it back) and put back to HEAD; the drive proves and gates the "
            "declared work again, then asks the commit again"
            % (", ".join(plan_paths), rel))
    refused = note_task(ctx, task, said)
    did_or_warn(ctx, refused, "%s: %s%s" % (
        task["id"], said, "" if refused is None
        else " (not noted: %s)" % (refused,)))
    manifest, phase_now = load_phase(ctx)
    task_now = _mio.tasks_by_id(manifest).get(task["id"]) or task
    stop = prove_and_hold(ctx, manifest, phase_now, task_now,
                          "after the set-aside")
    if stop is not None:
        return stop
    measure_fresh(ctx, task_now)
    return gate_step(ctx, manifest, phase_now, task_now)


def writer_commit(ctx, phase, task, override=None):
    """`(sha, None)` for a commit made, `(None, None)` when there was nothing to
    commit, else `(None, decision)`: the writer path's `commit-task-work.py`,
    asked with `override` (`commit_args`) when a human answered a refusal with
    one. A refusal is read again through `--json` (`refusal_answer`); one whose
    whole reason is paths no in_progress task declares (`undeclared_split`) sets
    aside those clean at the start (`settle_aside`) and asks the commit once
    more. A path dirty before the attempt, or with no snapshot to tell, is never
    put back: the refusal is named after the clean ones are set aside and the
    work gated again, so a later close stands on that gate. Any other refusal
    stops at the decision `commit-refused` (`commit_refused`), the verb's own
    words in it."""
    code, out, err = commit_verb(ctx, commit_args(ctx, task, override))
    if code == 0:
        return committed_sha(out), None
    answer = refusal_answer(ctx, task, override)
    if isinstance(answer, dict) and answer.get("committed") and answer.get("commit") \
            and not answer.get("refused"):
        return str(answer["commit"]), None
    clean, held = undeclared_split(answer)
    said = ("\n%s %s not set aside: %s" % (
        PREFIX, ", ".join(aside_plan_paths(ctx, held)), HELD_ASIDE)) if held else ""
    if not clean:
        return None, commit_refused(ctx, task, code,
                                    (out + err).rstrip("\n") + said,
                                    verdict=carries_verdict(answer))
    stop = settle_aside(ctx, phase, task, clean, code,
                        (out + err).rstrip("\n") + said)
    if stop is not None:
        return None, stop
    # Asked again, so a refusal now names what the tree still holds.
    code, out, err = commit_verb(ctx, commit_args(ctx, task, override))
    if code != 0:
        return None, commit_refused(
            ctx, task, code, (out + err).rstrip("\n") + said,
            verdict=carries_verdict(refusal_answer(ctx, task, override)))
    return committed_sha(out), None


def executor_commit(ctx, task, override=None):
    """`(sha, None)` for a commit made, else `(None, decision)`: the executor
    path's `commit-task-work.py`, asked with `override` (`commit_args`). A
    refusal is read again through `--json` (`refusal_answer`) to learn which
    check refused: a commit that refusal's re-ask made is the commit, and any
    other stops at the decision `commit-refused`, offering override only for
    the verdict check's (`carries_verdict`)."""
    code, out, err = commit_verb(ctx, commit_args(ctx, task, override))
    if code == 0:
        return committed_sha(out), None
    answer = refusal_answer(ctx, task, override)
    if isinstance(answer, dict) and answer.get("committed") and answer.get("commit") \
            and not answer.get("refused"):
        return str(answer["commit"]), None
    return None, commit_refused(ctx, task, code, out + err,
                                verdict=carries_verdict(answer))


def _attempt_start_moment(rows, task):
    """The moment of the newest `task.start` row of `task`'s current attempt,
    or None. It is the row `_scoped_commit.start_head_of` reads its head from,
    found by the same three fields."""
    moment = None
    for row in rows or []:
        details = row.get("details") if isinstance(row, dict) else None
        if (row.get("action") == "task.start" and isinstance(details, dict)
                and details.get("taskId") == task.get("id")
                and details.get("attempt") == task.get("attempts")):
            moment = _journal_io.row_moment(row)
    return moment


def _attempt_nonces(rows, task, began):
    """The `Audit-Row` nonces of `task`'s rows written at or after `began` (the
    attempt's start moment, epoch seconds), each once, in journal order, leaving
    out every nonce a withdrawal row took back. `>=` and not `>`: the trail's
    grain is a second, so a row written in the start's own second is on the
    attempt's side of it, and an earlier attempt's row in that second is kept
    out by the span, not by this."""
    withdrawn = _invariants.withdrawn_nonces(rows)
    nonces = []
    for row in rows:
        details = row.get("details") if isinstance(row, dict) else None
        if not isinstance(details, dict) or details.get("taskId") != task["id"]:
            continue
        moment = _journal_io.row_moment(row)
        if moment is None or moment < began:
            continue
        nonce = str(details.get(_invariants.NONCE_KEY) or "")
        if nonce and nonce not in withdrawn and nonce not in nonces:
            nonces.append(nonce)
    return nonces


def own_commit(ctx, task):
    """The SHA of the commit the drive already made of `task`'s work this
    attempt, or None: an in_progress task with no recorded commit, and a commit
    that
    - carries the `Audit-Row` trailer of a journal row of this attempt naming the
      task (`_attempt_nonces`; a row a withdrawal took back names none), in the
      last paragraph where the writer puts it (`trailer_carriers`), under the
      subject header a task commit opens with (`type(<taskId>): `, which a
      squash or a commit that absorbed the message does not), and
    - is the NEWEST commit of the attempt's span that changed a declared file
      (`_scoped_commit.attempt_span`, the one reader of that span).

    WHY THE COMMIT STEP CANNOT BE THE ONLY ANSWER. A close refused after the
    commit landed leaves the work committed and the task open; the commit step,
    asked again, finds nothing to commit and says so - which reads as a task
    that changed nothing. None here is "no such commit found", including when
    the start head or the journal cannot be read: the caller then keeps the
    decision it always made, and never claims a commit it could not name.

    WHY ONLY THE NEWEST ONE. A later commit that changed a declared file again
    - a revert is the plain case - means the tree no longer holds what the
    carrier committed, and closing on the carrier would record work that is not
    there. `attempt_span` is also what answers a start head that is no ancestor
    of HEAD (a rebase or a reset since): `touched` is then None, the span is
    unread, and a listing of everything since the merge base is never taken for
    the attempt's commits."""
    if task.get("status") != "in_progress" or task.get("commit"):
        return None
    try:
        rows = _journal_io.read_all(ctx["project"], ctx.get("config"))
    except Exception:                                          # noqa: BLE001
        return None
    start = _scoped_commit.start_head_of(rows, task)
    began = _attempt_start_moment(rows, task)
    if not start or began is None:
        return None
    names = [name for name, _rel in _scoped_commit.declared_work(
        task, ctx["project"], ctx["gitRoot"])]
    touched, _why = _scoped_commit.attempt_span(
        ctx["gitRoot"], ctx["project"], None, task, names, start)
    if not touched:
        return None
    carried, _why = _invariants.trailer_carriers(
        ctx["gitRoot"], _attempt_nonces(rows, task, began))
    if not carried:
        return None
    held = set(c["sha"] for found in carried.values() for c in found
               if c["inLast"] and _opens_task_header(c["subject"], task["id"]))
    newest = touched[0][1]
    return newest if newest in held else None


def _opens_task_header(subject, task_id):
    """Whether `subject` opens with a task commit's header, `<type>(<taskId>): `.

    The type is the plan's `meta.commit.type`, any non-empty string - a space or
    a parenthesis included - so it is not spelled as a pattern here: the scope
    `(<taskId>): ` must stand after a non-empty lead holding no `: `, which is
    the separator that ends a header. A subject naming the task only after
    another header's separator is not its commit."""
    scope = "(%s): " % (task_id,)
    at = (subject or "").find(scope)
    return at > 0 and ": " not in subject[:at]


# --- deciding a step on facts ---------------------------------------------------
# WHY THERE IS NO SINGLE decide(). The drive reads its facts lazily, and some of
# those reads act: `stored_green` spends a moved `gated` mark, `standing_use`
# writes a journal row, `own_commit` runs git log. One decide() fed by a
# gather-everything step would make every one of those reads on every step -
# spending and writing where the drive did not. So the drive's planners are here - `_advance_plan`, `_triage_plan`,
# `_pending_turn` and `_close_plan` - each asked at a named
# point and answering `(arm, detail)` from a facts dict; its caller reads the
# facts it always read and performs the arm. Every other branch on plain
# values is decided inline where it acts. Among them are `advance`'s stored-green
# check on a filed return, `integrate_member`, `kept_tree_stop` and the redo
# patch, the writer's wait and settle, the triage's head checks ahead of its
# advance point, `drive_task`'s status arms, `gate_step`'s exit-code arms,
# `answer_refusal`'s checks and sign-off's own steps; these name examples, not
# the whole set, and a branch added later is decided where it acts as well.
# A fact is a value or a zero-argument callable, and `_fact` calls the callable only when the planner
# reaches it: the read happens where it always happened, and an arm that never
# reaches it never makes it. Where a step acts between two branches (a session
# stepped, a return filed, a decision dropped), the planner is asked once per
# point, in the order the step reaches them - so a planner is right about each
# arm on its facts, and the order the arms are reached in is the caller's.

def _fact(facts, name):
    """The fact `name`, read now: a callable is called, a value is returned
    as it is. A fact the caller did not give raises `KeyError` - a planner
    never answers on a fact it was not handed."""
    held = facts[name]
    return held() if callable(held) else held


def _at_point(points, planner, point, facts):
    """`points[point](facts)`; a point the planner does not know raises
    `ValueError` rather than answering an arm nobody asked for."""
    turn = points.get(point)
    if turn is None:
        raise ValueError("%s has no point %r (it knows %s)"
                         % (planner, point, ", ".join(sorted(points))))
    return turn(facts)


def _writer_turn(facts):
    """The executor's return: filed (go on), a writer's proof held whose return
    is to be filed, a brief printed under an older scope to issue again, a
    writer round that left no result, a dispatch nobody answered, or the first
    dispatch. A return filed before the latest round ended (`refileOwed`) is
    filed again. Asked again once a writer's return was filed, with
    `writerHolds` False."""
    if _fact(facts, "executorFiled") and not _fact(facts, "refileOwed"):
        return "go-on", None
    if _fact(facts, "writerHolds"):
        return "file-return", None
    if _fact(facts, "staleBrief"):
        return "redispatch-stale", None
    if _fact(facts, "writerNoResult"):
        return "no-writer-result", None
    if _fact(facts, "dispatched"):
        return "no-executor-return", None
    return "dispatch", None


def _scope_turn(facts):
    """A filing stamped under another file list (`changed`, `(was, now)` or
    None) is the scope-changed decision unless its accept names the list the
    task holds now."""
    changed = _fact(facts, "changed")
    if changed is None:
        return "go-on", None
    accepted = _fact(facts, "accepted")
    if isinstance(accepted, dict) and accepted.get("scope") == changed[1]:
        return "go-on", None
    return "decision", changed


def _reviewer_turn(facts):
    """The reviewer: not due or filed (go on), dispatched and not yet stepped
    (step its session), stepped with the mark still standing and nothing filed
    (no-reviewer-return), or never dispatched - or its mark spent by the step -
    which is a dispatch made only once the recorded gate is past."""
    if not _fact(facts, "due") or _fact(facts, "reviewerFiled"):
        return "go-on", None
    if not _fact(facts, "dispatched"):
        return "dispatch", None
    if not _fact(facts, "stepped"):
        return "session-step", None
    return "no-reviewer-return", None


def _gate_turn(facts):
    """Whether the recorded gate step runs: never over a stored green that
    holds, and always with none held for the start - before the reviewer and
    past a filed one alike. A green is what the close commits on, so with
    none held there is nothing to go on from: a red that stands is read back
    by the step with no run, so the decision it asked is asked again, and a
    red spent by a newer writer round, an edit, an answer or a moved gate - or
    no red at all - is measured, once, and the green that run marks then
    holds."""
    if _fact(facts, "green") == _evio.STORED_HOLDS:
        return "go-on", None
    return "gate", None


def _risk_turn(facts):
    """A high-risk commit not yet confirmed this start: answered in advance,
    let through by the standing approval (whose use is its did-line), or the
    decision. `standing` is read only when no answer was given in advance,
    because reading it writes the journal row of its use."""
    if _fact(facts, "risk") != "high" or _fact(facts, "confirmed"):
        return "skip", None
    if _fact(facts, "inAdvance"):
        return "in-advance", None
    said = _fact(facts, "standing")
    if said is None:
        return "decision", None
    return "standing", said


def _close_turn(facts):
    """Which intent basis the close is asked with: the signals key with no
    review of the round the task holds recorded in the shard (`reviewed`), a
    fix task under the phase key - whose diff owes a re-review, unless its own
    filed review read it, or closes on its own gate - or none, where `done` records the
    answer the shard's review gave."""
    key = _fact(facts, "key")
    if key == "signals" and not _fact(facts, "reviewed"):
        return "signals", ("review.perTask signals: no signal fired - red-first "
                           "proved and the return's gates agree with the "
                           "recorded green")
    if key == _fr.KEY_PHASE and _fact(facts, "isFix"):
        # A fix task closes `not-asked`, the answer the landing takes from one;
        # its diff is the triage's to put to a re-review (`fixes_after`) where
        # it owes one and no review of its own is filed, and a fixed low whose
        # gate never went red owes none.
        named = ", ".join(str(f) for f in _fact(facts, "fixes") or [])
        if _fact(facts, "owes") and _fact(facts, "reviewed"):
            return "fix-reviewed", (
                "a fix task for %s: the phase review raised the finding, and "
                "the fix's own diff was read by the task's reviewer, filed for "
                "the round it holds before the close" % (named,))
        if _fact(facts, "owes"):
            return "fix-rereview", (
                "a fix task for %s: the phase review raised the finding; the "
                "fix's own diff is unreviewed unless sign-off re-reviews it"
                % (named,))
        return "fix-own-gate", (
            "a fix task for %s, every finding it fixes raised low and its gate "
            "never red: it closes on its own green gate, and no re-review is "
            "owed" % (named,))
    return "plain", None


def _sendback_turn(facts):
    """A filed task review the writer can still act on (`owed`, its findings
    and intent clause) goes back to the writer once per start: `send-back`,
    unless this start already sent it back (`sent`) - then the review of the
    fix round closes the task. A review whose only clause is a `cannot-tell`
    no writer can answer (`unsuppliable`) is `unsuppliable`: the close asks
    it."""
    if not _fact(facts, "reviewerFiled") or _fact(facts, "sent"):
        return "go-on", None
    findings, intent = _fact(facts, "owed")
    if findings or intent:
        return "send-back", (findings, intent)
    if _fact(facts, "unsuppliable"):
        return "unsuppliable", None
    return "go-on", None


ADVANCE_POINTS = {"writer": _writer_turn, "scope": _scope_turn,
                  "reviewer": _reviewer_turn, "gate": _gate_turn,
                  "sendback": _sendback_turn,
                  "risk": _risk_turn, "close": _close_turn}


def _advance_plan(point, facts):
    """`(arm, detail)` at one point of `advance`, in the order it asks them:
    `writer`, `scope`, `reviewer`, `gate`, `sendback`, `risk`, `close`."""
    return _at_point(ADVANCE_POINTS, "_advance_plan", point, facts)


def _advance_said(facts):
    """Whether a sign-off sent in advance applies (`advance`), was sent and
    does not (`not-applied`, which the drive notes before it reads the
    rounds), or was not sent (`none`)."""
    if not _fact(facts, "advance"):
        return "none", None
    if _fact(facts, "advanceApplies"):
        return "advance", None
    return "not-applied", None


def _triage_tail(facts):
    """The triage's last word: a rounds read that failed (`rounds` is
    `(rounds, cap, problem)`), the round-cap decision when another round is
    wanted, the cap is spent and no answer waits on a human, else the
    triage - each with the sentence it is printed with."""
    rounds, cap, problem = _fact(facts, "rounds")
    if problem:
        return "stop", problem
    still, after = _fact(facts, "still"), _fact(facts, "after")
    answers = _fact(facts, "answers")
    if rounds >= cap and round_wanted(still, after) and not answers:
        return "round-cap", {"rounds": rounds, "cap": cap, "why": (
            "%d of %d review round(s) spent; %d finding(s) open%s" % (
                rounds, cap, len(still), "; %d fix(es) unreviewed" % (
                    len(after),) if after else ""))}
    return "triage", {"why": "%s; %s%s" % (
        _fact(facts, "said"), "%d finding(s) open" % (len(still),) if still
        else "no finding open", "; %d answer(s) for a human" % (len(answers),)
        if answers else "")}


TRIAGE_POINTS = {"advance": _advance_said, "tail": _triage_tail}


def _triage_plan(point, facts):
    """`(arm, detail)` at one point of `triage`: `advance`, then `tail`."""
    return _at_point(TRIAGE_POINTS, "_triage_plan", point, facts)


def _pending_route(facts):
    """What `next` does with its answer: apply a sign-off in advance while no
    decision waits (refused without a reason), refuse any other answer while
    none does, or carry it to the decision it was given to (`asked`, the
    phase's open stop) - which the drive then computes again or does not. With
    no answer, the drive runs. The arm is a route, never a decision: what is
    printed is what the drive computes."""
    answer = _fact(facts, "answer")
    if answer is None:
        return "drive", None
    asked = _fact(facts, "asked")
    if (answer == ADVANCE_ANSWER and asked is None and not _fact(facts, "only")
            and not _fact(facts, "fixes") and not _fact(facts, "carryTo")
            and _fact(facts, "admissible")):
        if not (_fact(facts, "reason") or "").strip():
            return "advance-no-reason", None
        return "advance", None
    if asked is None:
        return "answer-nothing", None
    return "answer", None


PENDING_POINTS = {"route": _pending_route}


def _pending_turn(point, facts):
    """`(arm, detail)` at the one point of `drive_locked`, `route`."""
    return _at_point(PENDING_POINTS, "_pending_turn", point, facts)


def _findings_turn(facts):
    """A reviewer's findings not yet filed this start are filed."""
    if _fact(facts, "findings") and not _fact(facts, "marked"):
        return "file", None
    return "go-on", None


def _lock_turn(facts):
    """A test file changed since the red proof locked its digest is the
    tests-moved decision naming it."""
    changed = _fact(facts, "changed")
    return ("tests-moved", changed) if changed else ("go-on", None)


def _commit_route(facts):
    """The writer's own commit when a session is recorded to resume, else the
    commit verb."""
    if _fact(facts, "session"):
        return "writer-commit", None
    return "commit-verb", None


def _commit_turn(facts):
    """The commit the close is made on: the one the step named, else the one
    this attempt already made (`own`, a git log, read only then), else the
    no-change decision."""
    sha = _fact(facts, "sha")
    if not sha:
        sha = _fact(facts, "own")
    if not sha:
        return "no-change", None
    return "close", sha


def _answer_turn(facts):
    """A reviewer answer only a human settles (`items`, one clause) is the
    review-answer decision after the close - only once the start's one
    send-back was made (`sentBack`), or for a `cannot-tell` no writer round can
    answer (`unsuppliable`). An answer neither covers reached the close past
    the send-back `advance` owes it: `unsent`, which the close stops on."""
    items = _fact(facts, "items")
    if not items:
        return "go-on", None
    if _fact(facts, "sentBack") or _fact(facts, "unsuppliable"):
        return "review-answer", items
    return "unsent", items


CLOSE_POINTS = {"findings": _findings_turn, "lock": _lock_turn,
                "route": _commit_route, "commit": _commit_turn,
                "answer": _answer_turn}


def _close_plan(point, facts):
    """`(arm, detail)` at one point of `close_task`, in the order it asks them:
    `findings`, `lock`, `route`, `commit`, `answer`."""
    return _at_point(CLOSE_POINTS, "_close_plan", point, facts)


def _writer_facts(ctx, task, executor, holds, owed):
    """The `writer` point's facts: whether a filed return is owed again, the
    brief's staleness and the dispatch mark are read only when the planner
    reaches them."""
    return {"executorFiled": executor is not None, "writerHolds": holds,
            "refileOwed": owed,
            "staleBrief": lambda: stale_brief(task),
            "writerNoResult": lambda: writer_no_result(ctx, task),
            "dispatched": lambda: dispatch_out(ctx, task, "executor")}


def _reviewer_facts(ctx, task, due, reviewer, stepped):
    """The `reviewer` point's facts; the dispatch mark is read when reached."""
    return {"due": due, "reviewerFiled": reviewer is not None,
            "dispatched": lambda: dispatch_out(ctx, task, "reviewer"),
            "stepped": stepped}


# --- a task's close and advance: the facts read, the arm performed ------------
def close_carrying(ctx, task, args, send=None):
    """Close `task` through `audit-task.py done <args>`, carrying every stage
    queued for it (`stage_args`) - the one way the drive closes a task, so no
    route of a close leaves the queue behind. `send(argv)` runs the verb when
    the close carries a prose value, which goes on stdin through a
    `_verb_with_text` call the caller writes; else `_verb_or_stop`. None once
    closed, the queue dropped with the task's timing entry; else the stop.
    Every stage is read again from its record by the close asked again - the
    sessions', the kept proofs', the base run's - but the commit's length was
    timed by this call alone, and no write may come between a commit and its
    close: a refused close says its commit stage is not recorded."""
    for key in ("writer", REVIEWER_KEY):
        queue_recorded_stages(ctx, task, key)
    queue_base_stage(ctx, task)
    done_args = _task_args(ctx, "done", task["id"], *args) + stage_args(ctx, task)
    if send is None:
        _out, stop = _verb_or_stop(ctx, "audit-task.py", done_args)
    else:
        _out, stop = send(done_args)
    if stop is not None:
        if any(st.get("kind") == "commit"
               for st in _timing_of(ctx, task).get("pending") or []):
            stage_unread(ctx, task, "commit", "the close that was to carry it "
                         "was refused, and only that call timed the commit")
        return stop
    stages_carried(ctx, task, closed=True)
    drop_kept_words(ctx, task)
    return None


def close_task(ctx, phase, task, intent_basis=None):
    """Findings, commit and close for a task whose returns are filed; None when
    the drive goes on, else the instruction or stop to print. The review it
    closes on is the one past the start's send-back (`advance`), so what it
    still holds is filed to the phase, and only an intent a human settles is
    asked after the close."""
    reviewer, problem = filed(ctx, task, "reviewer")
    if problem:
        return E_STOPPED, "%s %s: stopped - %s" % (PREFIX, ctx["phase"], problem)
    findings = (reviewer or {}).get("findings") or []
    filing, _none = _close_plan("findings", {
        "findings": findings, "marked": lambda: findings_held(load_phase(ctx)[1],
                                                              findings)})
    if filing == "file":
        _out, stop = _verb_or_stop(ctx, "audit-task.py", [
            "finding", phase["id"], ctx["manifest"], "--project-dir", ctx["project"],
            "--findings-file", "-"], stdin=json.dumps(findings))
        if stop is not None:
            return stop
        ctx["did"].append("%d finding(s) of %s filed" % (len(findings), task["id"]))
    # THE DIGEST THE RED PROOF LOCKED BINDS THE COMMIT: a test file changed
    # after the filed proof is not the test that was watched failing, nor the
    # one the review read, so the commit is refused; only a new start proves
    # and files it again.
    moved, changed = _close_plan("lock", {"changed": lock_moved(ctx, task)})
    if moved == "tests-moved":
        return decision(ctx, "tests-moved", task, ", ".join(changed),
                        extra={"changed": changed})
    route, _none = _close_plan("route", {
        "session": lambda: recorded_session(task)})
    # THE RECORD COMMIT IS TIMED HERE, as the commit verb's own runs added up
    # (`commit_verb`): no record of it holds a length, and the close below is
    # the write that carries it. Not around the whole step - a set-aside
    # proves and gates again between two runs, and that gate is a stage of
    # its own, so a span around both counted it twice.
    # AN OVERRIDE IS ONE ASK'S: a human's reason for committing over a refused
    # verdict goes to this commit only - it is spent on the start before the
    # commit is asked with it, so neither a refusal that follows nor a commit
    # a stop cut short is ever carried by a reason given for another.
    refused = refused_commit(ctx, task)
    if refused is not None:
        return refused
    order = _fr.mark_order(plan_task(ctx, task), (COMMIT_REFUSAL, COMMIT_OVERRIDE))
    override = (order[-1][1] if order and order[-1][0] == COMMIT_OVERRIDE
                else None) or None
    if override is not None:
        stop = note_mark(ctx, task, COMMIT_OVERRIDE, False)
        if stop is not None:
            return stop
    began, ctx[COMMIT_MS] = _utc_stamp(), []
    if route == "writer-commit":
        sha, stop = writer_commit(ctx, phase, task, override)
    else:
        sha, stop = executor_commit(ctx, task, override)
    runs = ctx.pop(COMMIT_MS)
    if stop is not None:
        return stop
    if sha:
        queue_stage(ctx, task, "commit:%s" % (sha,), _timing.make_stage(
            "commit", began, int(round(sum(runs))),
            "commit-task-work.py's own %d run(s), timed by the drive and added "
            "up, commit %s" % (len(runs), sha[:12])))
    # A close refused after the commit landed leaves the work committed: close
    # on that commit through the same verb and checks, rather than offer
    # no-change (a false outcome) or retry (the work redone). `own` is a git
    # log, made only when the step named no commit.
    closing, sha = _close_plan("commit", {"sha": sha,
                                          "own": lambda: own_commit(ctx, task)})
    if closing == "no-change":
        return decision(ctx, "no-change", task, "")
    extra = ["--commit", sha, "--from-return"]
    if intent_basis is None:
        stop = close_carrying(ctx, task, extra)
    else:
        stop = close_carrying(
            ctx, task, extra + ["--intent", "not-asked"],
            lambda argv: _verb_with_text(ctx, "audit-task.py", argv,
                                         "--intent-basis", intent_basis))
    if stop is not None:
        return stop
    ctx["did"].append("%s %s at %s" % (CLOSED, task["id"], sha[:7]))
    stop = ci_after_close(ctx, phase, task)
    if stop is not None:
        return stop
    asked, items = _close_plan("answer", {
        "items": review_items(reviewer),
        "sentBack": lambda: task_mark(ctx, task, REVIEW_SENT_BACK),
        "unsuppliable": unsuppliable_intent(reviewer)})
    if asked == "unsent":
        return _stopped(ctx, "%s closed with the reviewer's %s, which go back to "
                        "its writer before the commit and were never sent; the "
                        "close stands, so settle them at sign-off" % (
                            task["id"], items))
    if asked == "review-answer":
        manifest, _phase = load_phase(ctx)
        closed = _mio.tasks_by_id(manifest).get(task["id"]) or task
        # Decided from the items this close read; the note is what the next
        # call computes the same decision from (`review_answer_owed`).
        stop = note_mark(ctx, closed, REVIEW_ASKED)
        if stop is not None:
            return stop
        return decision(ctx, "review-answer", closed, items)
    return None


# The close that found a reviewer answer only a human settles: the fact the
# review-answer decision is computed from on every `next` after it, until a
# `continue` answers it (`review_answer_owed`). The answer it waits on is not
# kept here - only that this start's close asked.
REVIEW_ASKED = "reviewAsked"


def review_answer_owed(ctx, task):
    """The review-answer decision `task` owes, computed now: its close asked
    one (`REVIEW_ASKED`, for its current start), no `continue` has answered
    it, and its filed reviewer return still holds what only a human settles
    (`review_items`). None otherwise."""
    if not task_mark(ctx, task, REVIEW_ASKED):
        return None
    reviewer, problem = filed(ctx, task, "reviewer")
    items = "" if problem else review_items(reviewer)
    if not items:
        return None
    return decision(ctx, "review-answer", task, items)


def review_answers_owed(ctx, phase):
    """The first review-answer decision a task of `phase` owes
    (`review_answer_owed`), in plan order, else None."""
    for task in _tasks(phase):
        if _fr.start_mark(task, REVIEW_ASKED):
            said = review_answer_owed(ctx, task)
            if said is not None:
                return said
    return None


# A high-risk task's confirmation for its start - the human's answer, one given
# in advance, or a standing approval's use - noted on the start (`note_mark`),
# so a standing approval's journal row is written once.
CONFIRMED = "confirmed"


def advance(ctx, manifest, phase, task, tree=None):
    """The next due step for the task the drive is on; None when the drive goes
    on to the next task, else what to print. `tree` is the task's own worktree
    when it runs in a wave: its gate is measured there, its stamp graded there,
    and its bytes are integrated into the phase tree before the close. A
    serial step (`tree` None) on a task whose kept tree stands is stopped
    instead: it would run the task in the phase tree, without its work - and
    so is a step over a tree whose redo left the work in a patch, on either
    path: a wave dropped since the redo leaves its member to the serial step,
    and the patch is still the only place its work may be."""
    if tree is None:
        stop = kept_tree_stop(ctx, task)
        if stop is not None:
            return stop
    if os.path.lexists(redo_patch(ctx, task["id"])):
        return redo_left(ctx, task["id"], tree)
    rebound = rebind_owed(ctx, task, tree, HAND_ACT)
    if rebound is not None:
        return rebound
    # Before anything reads the session: a writer session that ended since the
    # last step leaves its cost on the task whatever the step does next, and a
    # session that has written nothing yet is waited for rather than graded -
    # neither as a writer that returned nothing nor by a gate over its tree.
    # The dispatches are read off the hand-outs and records on disk and the
    # task's session record (`writer_state`), so a session handed out is
    # settled - or waited on - rather than dispatched again.
    note_sessions(ctx, task)
    waiting = writer_wait(ctx, task)
    if waiting is not None:
        untrusted_said(ctx, phase, task, tree, once=True)
        return waiting
    settled = writer_settle(ctx, manifest, phase, task, tree)
    if settled is not None:
        return settled
    executor, problem = filed(ctx, task, "executor")
    if problem:
        return E_STOPPED, "%s %s: stopped - %s" % (PREFIX, ctx["phase"], problem)
    if executor is not None:
        queue_agent_stage(ctx, task, "executor")
    turn, _none = _advance_plan("writer", _writer_facts(
        ctx, task, executor, lambda: writer_holds(ctx, task),
        lambda: refile_owed(ctx, task)))
    if turn == "file-return":
        # A WRITER'S RETURN IS FILED AT ITS GREEN GATE, with the proof held
        # since its session: a red gate goes back to the session, and the
        # return then carries the proof of the bytes it is filed with.
        if stored_green(ctx, manifest, task, "gated") != _evio.STORED_HOLDS:
            stop = gate_step(ctx, manifest, phase, task, tree)
            if stop is not None:
                return stop
        stop = file_writer_return(ctx, manifest, phase, task, tree)
        if stop is not None:
            return stop
        executor, problem = filed(ctx, task, "executor")
        if problem:
            return E_STOPPED, "%s %s: stopped - %s" % (PREFIX, ctx["phase"], problem)
        turn, _none = _advance_plan("writer", _writer_facts(
            ctx, task, executor, False, lambda: refile_owed(ctx, task)))
    if turn == "redispatch-stale":
        # The brief went out before a scope widening, so no executor holds
        # the task as it stands: it is issued again, with no decision and
        # no attempt spent, rather than graded as one that returned nothing.
        ctx["did"].append("%s's brief issued again: its scope changed after "
                          "the last one was printed" % (task["id"],))
        return dispatch(ctx, phase, task, "executor", tree)
    if turn == "no-writer-result":
        untrusted_said(ctx, phase, task, tree)
        return no_writer_result(ctx, task)
    if turn == "no-executor-return":
        untrusted_said(ctx, phase, task, tree)
        facts = no_return_facts(ctx, task)
        return decision(ctx, "no-executor-return", task,
                        SESSION_RECORD_LOST if facts.get("lost") else "", facts)
    if turn == "dispatch":
        return dispatch(ctx, phase, task, "executor", tree)
    key, problem = review_key(ctx, phase, task)
    if problem:
        return E_STOPPED, "%s %s: stopped - %s" % (PREFIX, ctx["phase"], problem)
    # ONE PLACE, FIRST: every verdict the start stored over a writer round the
    # task no longer holds is spent before any step reads one.
    fresh = spend_older_round(ctx, task)
    # A filed review binds the commit, so it is read under every key - under
    # `phase` too, where an unproved red-first dispatches one, and under
    # `signals` once a signal asked for it - and not only while one is due:
    # unread, the review just filed would read as never dispatched and be
    # dispatched again on every `next`. What `filed` hands back is a review of
    # the round the task holds (`_fr.reviewer_return` sets an older one
    # aside); `asked` is whether the shard holds any for the start.
    reviewer, problem = filed(ctx, task, "reviewer")
    if problem:
        return E_STOPPED, "%s %s: stopped - %s" % (PREFIX, ctx["phase"], problem)
    asked = reviewer is not None or _fr.reviewer_record(fresh) is not None
    # Before the gate mark is read: a gate recorded under the old scope does
    # not make the new one decided, and the close refuses a changed list
    # three steps later with a sentence about digests.
    turn, changed = _advance_plan("scope", {
        "changed": scope_change(executor, task),
        "accepted": lambda: task_mark(ctx, task, SCOPE_ACCEPTED)})
    if turn == "decision":
        stop = scope_gate(ctx, manifest, phase, task, tree)
        if stop is not None:
            return stop
        return decision(ctx, "scope-changed", task,
                        scope_change_why(*changed),
                        extra={"was": changed[0], "now": changed[1]})
    # A review this start already asked is owed again for the round the task
    # holds, whatever the signals of that round say: the commit binds it.
    due = reviewer_due(key, executor) or asked
    if reviewer is not None:
        queue_agent_stage(ctx, task, "reviewer", reviewed_round(reviewer))
    review_turn, _none = _advance_plan("reviewer", _reviewer_facts(
        ctx, task, due, reviewer, False))
    if review_turn == "session-step":
        reviewer, stop = reviewer_session_step(ctx, manifest, task)
        if stop is not None:
            return stop
        # A session that opened no file spends the dispatch mark, so its
        # redispatch is the one below, past the stored gate's own check.
        review_turn, _none = _advance_plan("reviewer", _reviewer_facts(
            ctx, task, due, reviewer, True))
        if review_turn == "no-reviewer-return":
            return decision(ctx, "no-reviewer-return", task, "")
    # THE RECORDED GATE RUNS ONCE PER START, BEFORE THE REVIEWER OR THE CLOSE,
    # whatever the key: a task whose review is carried to the phase still owes
    # the measurement its close and its commit are bound to - and again, past a
    # filed reviewer, whenever no green holds for the start: one that moved,
    # one spent, or a red standing in its place, which the step reads back.
    # `stored_green` spends a moved mark, so it is read here and nowhere else.
    turn, _none = _advance_plan("gate", {
        "green": lambda: stored_green(ctx, manifest, task, "gated")})
    if turn == "gate":
        stop = gate_step(ctx, manifest, phase, task, tree)
        if stop is not None:
            return stop
        ctx["did"].append(grade_stamp(ctx, executor.get("stamp"), tree)
                          if tree else grade_stamp(ctx, executor.get("stamp")))
    if tree:
        stop = stray_step(ctx, task, executor, tree)
        if stop is not None:
            return stop
    if review_turn == "dispatch":
        return dispatch(ctx, phase, task, "reviewer", tree)
    turn, owed = _advance_plan("sendback", {
        "reviewerFiled": reviewer is not None,
        "sent": lambda: task_mark(ctx, task, REVIEW_SENT_BACK),
        "owed": lambda: sendback_owed(reviewer),
        "unsuppliable": lambda: unsuppliable_intent(reviewer)})
    if turn == "send-back":
        return sendback_dispatch(ctx, phase, task, reviewer, owed, tree)
    if turn == "unsuppliable":
        ctx["did"].append("%s's review is not sent back: its cannot-tell names "
                          "the task's description, which no writer round "
                          "supplies" % (task["id"],))
    # `standing` writes the journal row of the approval's use, so it is read
    # only when no answer was given in advance.
    turn, said = _advance_plan("risk", {
        "risk": task.get("risk"),
        "confirmed": lambda: task_mark(ctx, task, CONFIRMED),
        "inAdvance": lambda: task["id"] in confirmed_in_advance(ctx, phase["id"]),
        "standing": lambda: standing_use(ctx, phase, task, tree)})
    if turn == "decision":
        return decision(ctx, "high-risk", task, "")
    if turn != "skip":
        stop = note_mark(ctx, task, CONFIRMED)
        if stop is not None:
            return stop
        ctx["did"].append("high-risk %s confirmed in advance" % (task["id"],)
                          if turn == "in-advance" else said)
    if tree:
        said = integrate_member(ctx, phase, task)
        if said is not None:
            return said
    _turn, basis = _advance_plan("close", {
        "key": key, "reviewed": reviewer is not None,
        "isFix": lambda: _fr.is_fix_task(task, phase),
        "fixes": task.get("fixes") or [],
        "owes": lambda: owes_rereview(phase, task, gate_went_red(ctx)
                                      if fixes_only_lows(phase, task) else set())})
    return close_task(ctx, phase, task, intent_basis=basis)


def gate_step(ctx, manifest, phase, task, tree=None):
    """The task's recorded gate, once per start: None when it is green (and
    marked so), else the decision or stop a red or unrun gate asks."""
    if tree:
        stop = advance_member(ctx, task, tree)
        if stop is None:
            stop = refresh_member_records(ctx, task, tree)
        if stop is not None:
            return stop
    said, measured = base_gate(ctx, phase, task, tree)
    if said is None and measured is None:
        red = stored_red(ctx, manifest, task)
        if red is not None:
            measured = recorded_red(ctx, red["runId"], task["id"], said=False)
        else:
            said, measured = chosen_task_gate(ctx, phase, task, tree,
                                              manifest)
    if said is not None:
        return said
    code, out, err = measured
    # The run that measured the verdict, a repeat's included (`gate_row`
    # reads through to it), queued once per run whatever reads it again.
    queue_row(ctx, task, gate_row_read(ctx, out + err))
    arm = _decide.decide({"point": "gate", "code": code})["arm"]
    if arm == "red" and rerun_along(ctx, task, out + err, tree):
        # Measured now, never read as green: the red stood on a run the
        # sibling's rerun says to take again.
        said, measured = chosen_task_gate(ctx, phase, task, tree, manifest)
        if said is not None:
            return said
        code, out, err = measured
        queue_row(ctx, task, gate_row_read(ctx, out + err))
        arm = _decide.decide({"point": "gate", "code": code})["arm"]
    if arm == "red":
        followed, again = follow_red_gate(ctx, phase, task, out + err, tree)
        if followed is not None:
            return followed
        if again is not None:
            code, out, err = again
            queue_row(ctx, task, gate_row_read(ctx, out + err))
            arm = _decide.decide({"point": "gate", "code": code})["arm"]
    if arm == "red":
        return gate_red_decision(ctx, manifest, phase, task, out + err,
                                 tree)
    if arm == "refused":
        return relay_refusal(ctx, "run-test-gate.py", code, out + err)
    # The green is the run just recorded on the task (`held_run`), and a
    # commit refusal recorded over the run it replaced no longer stands
    # (`commit_refused`): the close asks the commit again over this one.
    # A green gate leaves no red unknown: what a later decision of the start
    # is refused for is read off the mark, so the unknown red's key goes.
    open_mark(ctx, task, False)
    banners = gate_banners(out + err) + deferred_said(ctx, task["id"])
    ctx["did"].append("gate %s green%s" % (task["id"], " (%s)" % (
        "; ".join(banners),) if banners else ""))
    return None


def deferred_said(ctx, task_id):
    """`[clause]` naming how many suites the task's recorded run deferred to
    the phase gate and where the list is (`_evidence_io.DEFERRED_KEY` on its
    record), or `[]` when it deferred none. The record is the run the green
    was read from: a task holds one record, its newest run's."""
    record = dict(_evio.deferred_records([load_phase(ctx)[1]])).get(task_id)
    record = record if isinstance(record, dict) else {}
    count = len(record.get(_evio.DEFERRED_KEY) or []) + int(
        record.get(_evio.DEFERRED_DROPPED_KEY) or 0)
    widen = bool(record.get(_evio.DEFERRED_WIDEN_KEY))
    if not count and not widen:
        return []
    return ["%s deferred to the phase gate, listed under %s.%s.%s" % (
        " and ".join((["%d suite(s)" % (count,)] if count else [])
                     + (["a widening"] if widen else [])),
        task_id, _evio.RECORD_KEY,
        _evio.DEFERRED_KEY if count else _evio.DEFERRED_WIDEN_KEY)]


# --- every gate inside next: inline, or a background step -------------------------
# A gate run inside `next` lives exactly as long as the orchestrator's Bash call
# does, and the CLI moves a foreground call past its bound to the background and
# then kills it: the measurement was lost and the next call took it again. So a
# gate whose recorded mean is past `_evidence_io.FOREGROUND_BOUND_MS`, or that no
# run has measured, is a step of its own (`gate_in_background`, asked by every
# site: the task gate on either path, the re-gate after a follower's recipe, the
# re-gate on the phase tree, and sign-off's phase gate). The first call prints it
# as a dispatch whose `run:` line the orchestrator runs in the background, and
# writes the launch - its moment, command and token - as a hand-out on disk
# before it prints it (`write_launch`), so the drive knows the launch it is
# waiting on from that hand-out; a call before the run the
# token names has recorded waits; a call after reads it back (`read_back`): a red is
# the row's own verdict, asked nothing again, and a green is asked again through
# the same run-test-gate call, which on unchanged content repeats every step
# that grades the tree and measures again only an entry naming a path its
# identity leaves out, saying which on a did-line clause. A gate measured under
# the bound runs inline and costs the main loop no turn, and so does a gate of no
# steps, which runs nothing. The words a row's `status` takes are
# `run-test-gate.py`'s, mirrored because an entry point may not import another;
# `bg3`, `bg3g` and `bg4` drive the real verb on each, `rd1`-`rd7` a gate holding
# an entry that names the plan, `gs1`-`gs4` the words no repeat copies, and
# `ge4`-`ge5` the empty gate's, which that verb exits 0 on - its green.
LAUNCH_SUFFIX = ".gate.json"


def launch_path(ctx, task=None):
    """The hand-out of the background gate launched for `task`'s current
    start - or, with `task` None, for the phase's gate - beside the session
    hand-outs and named apart from them: a new start reads none."""
    if task is None:
        name = "%s.phase%s" % (_lock_alphabet(ctx["phase"]), LAUNCH_SUFFIX)
    else:
        name = "%s.%s%s" % (re.sub(r"[^A-Za-z0-9._-]", "_", task["id"]),
                            start_key(task), LAUNCH_SUFFIX)
    return os.path.join(sessions_dir(ctx), "drive", name)


def read_launch(ctx, task=None):
    """The launch `launch_path` names as a dict, or None when none was handed
    out - or its file does not read as one, which is said as a warning: the
    gate is then launched again under a token of its own."""
    path = launch_path(ctx, task)
    try:
        with open(path, "r", encoding="utf-8") as fh:
            body = json.load(fh)
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as exc:
        warn(ctx, "the gate launch %s does not read (%s); launched again"
                  % (path, exc))
        return None
    return body if isinstance(body, dict) else None


def write_launch(ctx, task, body):
    """Write the launch `body` whole as `launch_path`'s hand-out - before its
    dispatch is printed, so it stands while the run does."""
    write_json_atomic(launch_path(ctx, task), body)


def spend_launch(ctx, task=None):
    """Remove the hand-out once its run's verdict is read back, or an answer
    asks for the gate once more. A file already gone is nothing to spend."""
    try:
        os.remove(launch_path(ctx, task))
    except FileNotFoundError:
        pass
GATE_REPEATABLE = _evio.MEASURED_STATUSES
GATE_PASSED = _evio.RUN_PASSED
GATE_EMPTY = "empty-gate"
GATE_CANCELLED = "cancelled"
# A gate's launch mark counts the cancelled runs of that gate in a row before
# it; a mark built with no count (a first launch, or one after a verdict, which
# spends the mark) starts at zero. How many in a row one gate takes before the
# drive asks instead of launching it again is `_decide.CANCELLED_BOUND`, and
# `_decide.decide` makes that choice.
CANCELLED_BEFORE = "cancelledBefore"
# ...and the launches of that gate in a row whose run another run's record
# replaced before its verdict was read back (`replaced_gate`), counted on the
# mark the same way and asked at the same bound: a gate whose every run is
# replaced by a sibling's is a cause outside the work that another launch
# would only meet again.
REPLACED_BEFORE = "replacedBefore"


def runnable_entries(manifest, entries):
    """The gate `entries` `run-test-gate.py` runs: every one but those that
    declare themselves review-only (`_phases.review_only_entry`, the rule the
    runner splits them out by), which it says and never runs - so no run ever
    times them."""
    build = (manifest.get("meta") or {}).get("buildCommands")
    return [e for e in entries or () if not _phases.review_only_entry(e, build)]


def task_gate_steps(manifest, phase, task_id, left=()):
    """`(names, joins)` - the steps `run-test-gate.py --task` runs for the task
    as far as they are known before it runs, and why more may join them.

    `names` are its gate's entries (`_mio.gate_entries`, the runner's own
    reading of whose gate it is) less the review-only ones the runner says and
    never runs (`_phases.review_only_entry`), and less the ones the runner
    leaves to the phase gate: `left` is `executor.phaseGateOnly`, and which
    entries it leaves out is `_config_rules.phase_gate_only_split` against
    `_evidence_io.phase_gate_steps` - the runner's own reading. To a gate that
    runs anything the runner adds the suites the task's change can break,
    found by a gathering it runs itself - unless the gate is its phase's,
    already carries the phase's wide gate (`_affected_tests.already_wide`, the
    runner's own test, asked of the declared entries before any is left out,
    as the runner asks it), or belongs to a task whose gate runs a suite it
    declares under `tests.add` (`_affected_tests.defers_arms`) in a phase
    declaring a gate entry, under a plan recording the subset spelling
    (`_affected_tests.defers_everything`) - the runner's own two tests, under
    which every suite and widening the selection could add is left to the
    phase gate, whose run runs it.
    `joins` is None in those cases, else the reason
    the steps that join are not known here. `phase` answers for a task the
    plan does not hold.

    The runner's step list itself is not asked for: it is built inside the
    run, after a gathering that may run the project's own listings, and
    `next` must not pay for that in the foreground it is protecting."""
    owner, task = phase, None
    for each in manifest.get("phases") or []:
        found = [t for t in ((each.get("tasks") or []) if isinstance(each, dict)
                             else []) if isinstance(t, dict) and t.get("id") == task_id]
        if found:
            owner, task = each, found[0]
            break
    entries, source = _mio.gate_entries(owner, task)
    declared = runnable_entries(manifest, entries)
    names = declared
    if left:
        # Asked only when the project names something, as the runner asks it:
        # an absent or empty setting reads nothing more than it did before.
        names = [name for name, _command in _config_rules.phase_gate_only_split(
            _evio.resolved_commands(manifest, declared),
            _evio.phase_gate_steps(manifest, owner), left)["kept"]]
    if not declared or source != "task" \
            or _affected.already_wide(declared, _mio.gate_entries(owner)[0]):
        return names, None
    if _affected.defers_arms(task, [command for _name, command
                                    in _evio.resolved_commands(manifest, declared)]) \
            and _affected.defers_everything(
                _evio.phase_gate_steps(manifest, owner), owner,
                manifest.get("meta")):
        return names, None
    return names, ("run-test-gate.py adds to it the affected suites - the ones "
                   "this task's change can break - and which those are is known "
                   "only once the run gathers them")


def gate_in_background(ctx, names, joins=None):
    """`(due, why)` - whether a gate of the steps `names` goes to the
    background, and the reason it does: steps whose duration nobody can know
    before it runs join it (`joins`, `task_gate_steps`' reason), its recorded
    mean (`_evidence_io.gate_mean_ms`) is past the foreground bound, or there
    is none to weigh. `(False, None)` for a gate measured under the bound, and
    for a gate of no steps: it runs nothing, so nothing in it can outlive the
    bound. Inside `auto` (`ctx["auto"]`) the Bash bound means nothing and the
    gate that runs anything is a child auto can stop, so it is always a step
    of its own; `next`'s choice is not touched by that."""
    if not names:
        return False, None
    if ctx.get("auto"):
        return True, AUTO_GATE_WHY
    if joins:
        return True, joins
    try:
        rows = recorded_runs(ctx)["rows"]
    except Exception as exc:                                   # noqa: BLE001
        return True, ("the recorded runs - the evidence ledger and the plan's "
                      "records - could not be read (%s), so its duration is "
                      "unknown" % (type(exc).__name__,))
    reading = _evio.gate_mean_ms(rows, names)
    if reading is None:
        return True, "no recorded run has measured every step of it"
    if not _evio.outlives_foreground(reading[0]):
        return False, None
    return True, ("its recorded mean, %.0f s over %d run(s), is past the %.0f s "
                  "the Bash tool keeps a command in the foreground"
                  % (reading[0] / 1000.0, reading[1],
                     _evio.FOREGROUND_BOUND_MS / 1000.0))


def chosen_task_gate(ctx, phase, task, tree=None, manifest=None):
    """`(print, None)` while the task's gate is a background step being
    launched or waited on, else `(None, (code, stdout, stderr))` - its verdict,
    measured inline (`task_gate`) when the gate's recorded mean is under the
    foreground bound, or read back from the row its background run recorded
    (`background_gate`). A launch already marked is always read back. The
    gate's steps are read off `manifest`, the plan as loaded from disk when
    the caller holds none."""
    if not isinstance(read_launch(ctx, task), dict):
        if manifest is None:
            manifest = _mio.load_manifest(ctx["manifest"])
        # A setting the reader cannot use leaves nothing out here; the runner
        # refuses it by name, so the refusal reaches the operator either way.
        left, _problem = _config_rules.phase_gate_only_setting(ctx.get("config"))
        names, joins = task_gate_steps(manifest, phase, task["id"], left)
        due, why = gate_in_background(ctx, names, joins)
        if not due:
            return None, task_gate(ctx, phase, task, tree)
        return launch_gate(ctx, phase, task, tree, why=why), None
    return background_gate(ctx, phase, task, tree)


def gate_said(ctx, subject, argv, phase_gate=False, why=None):
    """The dispatch of `subject`'s recorded gate - a task's, or with
    `phase_gate` the phase's - its command whole as the `run:` line
    `--explain` prints, and `why` (`gate_in_background`'s reason) under it."""
    scope = subject if phase_gate else "--task %s" % (subject,)
    return background_dispatch(
        "dispatch-gate", subject, argv,
        step_text("dispatch-gate", scope=scope,
                  which="phase" if phase_gate else "task"),
        "run-test-gate.py %s --record, in the background" % (scope,), why)


def gate_wait_said(ctx, task_id, since, argv, unread=None):
    """The wait on a gate handed out at `since` - the moment the drive
    printed its dispatch, never a process it saw start - that has recorded no
    row yet, with its command printed again as the `run:` line. `unread` is
    `(sentence, deadline, bound, basis)` while the subject's own record
    cannot be read (`unread_launch`): the wait then names that record and
    when its bound falls."""
    lines = step_text("wait-gate", task=task_id, since=since)
    basis = "no gate row for %s since %s" % (task_id, since)
    if unread is not None:
        sentence, deadline, bound, why = unread
        cut = ("asked as gate-cancelled - cut short at %s unless a run is read "
               "first, %d s after the hand-out: %s" % (
                   _utc_of(deadline), bound, why) if deadline is not None
               else "no bound: the hand-out names no moment")
        lines = lines[:1] + ["  waiting on: %s" % (sentence,),
                             "  bound: %s" % (cut,)] + lines[1:]
        basis += "; its record could not be read%s" % (
            "" if deadline is None else ", cut short at %s" % (
                _utc_of(deadline),))
    return background_wait(
        "wait-gate", task_id, lines, basis,
        "wait for the gate to exit, then next %s --signal" % (drive_target(ctx),),
        argv)


def background_dispatch(step, subject, argv, lines, basis, why=None):
    """The one shape of a gate step left to the background - a task's gate,
    the phase's, a red's base: its command whole as the `run:` line the
    signal's `next` names, and `why` it is not run inline under the step's
    first line."""
    command = " ".join(shlex.quote(word) for word in argv)
    if why:
        lines = lines[:1] + ["  in the background because %s" % (why,)] + lines[1:]
    return instruction("dispatch", lines, signal_of(step, subject, basis, command,
                                                    runs=[command]))


def background_wait(step, subject, lines, basis, nxt, argv):
    """The wait on a gate step left to the background, with its command
    printed again as the `run:` line - the one `auto` ran, or the one a
    killed or never-started run is started with."""
    command = " ".join(shlex.quote(word) for word in argv)
    return instruction("wait", lines, signal_of(step, subject, basis, nxt,
                                                runs=[command]))


# THE RUN A LAUNCH STARTED IS FOUND BY ITS TOKEN. The drive hands each
# background gate a fresh `--launch` token, which the run keeps on its record
# (`_evidence_io.run_record`), and reads back the run of the subject carrying
# that token (`_evidence_io.run_by_launch`) - never "a run it had not seen
# before", which a sibling's run of the same subject also is. A relaunch mints
# a new token, so a cancelled run's token never answers for its successor.
LAUNCH_FLAG = "--launch"


def launch_token():
    """A token no other launch carries: the moment, and four random bytes."""
    return "%s-%s" % (_utc_stamp(), os.urandom(4).hex())


def with_launch(argv, token, receipt=None):
    """`argv` with its `--launch` value, if any, replaced by `token` - a NEW
    list, so a relaunch printed again from a mark carries its own token - and,
    given `receipt`, its `RECEIPT_FLAG` value replaced by that path."""
    out = _without_flag(argv, LAUNCH_FLAG) + [LAUNCH_FLAG, token]
    if receipt is None:
        return out
    return _without_flag(out, RECEIPT_FLAG) + [RECEIPT_FLAG, receipt]


def _without_flag(argv, flag):
    """`argv` with every `flag VALUE` pair left out, as a NEW list."""
    out, skip = [], False
    for word in argv or []:
        if skip:
            skip = False
            continue
        if word == flag:
            skip = True
            continue
        out.append(word)
    return out


def new_gate_row(ctx, launched, key):
    """`((runId, status), None)` - the run of the subject `key` that carries the
    launch token of `launched`, on its ledger row or its record - `(None,
    None)` while no run carries it (or the mark holds no token), `(None, why)`
    when the runs cannot be read.

    A LAUNCHED RUN WHOSE RECORD ANOTHER RUN REPLACED, with no ledger row of it
    left, answers `((None, REPLACED), replacement)`: `replacement` is
    `(the launched run's entry, the row of the run that replaced it)`
    (`_evidence_io.replaced_by`), so the caller says which run replaced it
    rather than waiting for a run that has already ended."""
    token = launched.get("launch") if isinstance(launched, dict) else None
    if not token:
        return None, None
    try:
        read = recorded_runs(ctx)
    except Exception as exc:                                   # noqa: BLE001
        return None, ledger_unread(exc)
    rows = read["rows"]
    # The subject that holds a run (`holder_key`): a task's run on its
    # phase's gate is the task's, as its record is.
    mine = [r for r in rows if _evio.holder_key(r) == key]
    found = _evio.run_by_launch(mine, token)
    if found and found.get("runId"):
        return (found.get("runId"), found.get("status")), None
    replaced = _evio.replaced_by(mine, token)
    if replaced is not None:
        return (None, REPLACED), replaced
    cut = _evio.launch_cut(mine, token, launched.get("at"))
    if cut is not None:
        return (None, REPLACED), (None, cut)
    lost = _evio.newest_or_unreadable(rows, read.get("unreadableRecords"),
                                      key[0], key[1])
    if lost.get("unreadable"):
        return (None, UNREAD), lost.get("sentence")
    return None, None


# The status `new_gate_row` answers for a launched run another run's record
# replaced with no ledger row of it left to read back.
REPLACED = "replaced"
# ...and for a launched run no readable run carries while the subject's own
# record cannot be read (`_evidence_io.newest_or_unreadable`): the run may be
# held there, so the wait names that record and is held to the bound the
# gate's steps set (`unread_launch`), as a base launch's wait is.
UNREAD = "unread"


def unread_launch(ctx, phase, task, launched, sentence):
    """The step for a launched gate - a task's, or the phase's with `task`
    None - whose run no readable run carries while the subject's own record
    cannot be read (`sentence` says which, and how to repair it): the wait
    on it, naming that record, until the bound the gate's own steps set
    (`run_bound`, from the launch's hand-out) falls; past it, the
    `gate-cancelled` ask (`phase-gate-cancelled` for the phase), naming the
    record and the bound. The counts on the launch mark are carried as they
    are: no run was seen cancelled or replaced."""
    manifest, current = load_phase(ctx)
    if task is None:
        steps = len(runnable_entries(manifest, _mio.gate_entries(current)[0]))
    else:
        left, _problem = _config_rules.phase_gate_only_setting(ctx.get("config"))
        steps = len(task_gate_steps(manifest, current, task["id"], left)[0])
    bound, basis = run_bound(steps, "gate")
    at = launched.get("at")
    moment = _evio.stamp_moment(at) if at else None
    deadline = None if moment is None else moment + bound
    subject = task["id"] if task else phase["id"]
    if deadline is None or ci_now() < deadline:
        return gate_wait_said(ctx, subject, at, launched.get("argv") or [],
                              unread=(sentence, deadline, bound, basis))
    name = "gate-cancelled" if task else "phase-gate-cancelled"
    return decision(ctx, name, task, (
        "launch %s has no run that can be read back, and its bound of %d s "
        "fell at %s (%s): %s" % (launched.get("launch"), bound,
                                 _utc_of(deadline), basis, sentence)),
        {CANCELLED_BEFORE: int(launched.get(CANCELLED_BEFORE) or 0),
         "runId": None})


def replaced_gate(ctx, task, launched, replacement, relaunch):
    """The step after a launched gate's run was replaced - a task's gate, or
    the phase's with `task` None: say the run the launch started was
    recorded and then replaced on the plan, by which run, and that no ledger
    row of it is left to read its verdict back from - or, with no entry in
    `replacement`, that the launch was cut from the bounded list of replaced
    launches the record names (`_evidence_io.launch_cut`) - then launch the
    gate again through `relaunch(cancelled, replaced)`, the only way to a
    verdict of this launch's own.

    COUNTED, as a cancelled run is (`cancelled_gate`): the mark's cancelled
    count is carried across the relaunch, raised by one when the replaced run
    was itself cancelled, and the replacements in a row are counted beside
    it; at `CANCELLED_BOUND` of either the drive asks instead, under the same
    decision. No attempt is spent: the run ended, and what it found is not
    lost work of the task's."""
    entry, row = replacement
    subject = task["id"] if task else "the phase"
    cancelled = int((launched or {}).get(CANCELLED_BEFORE) or 0) + (
        1 if (entry or {}).get("status") == GATE_CANCELLED else 0)
    replaced = int((launched or {}).get(REPLACED_BEFORE) or 0) + 1
    if entry is None:
        said = ("the run launch %s started is not among the launched runs run "
                "%s's record names as replaced - that list is full, and every "
                "run it names ended after this launch - so it was cut from the "
                "list and its verdict cannot be read back"
                % ((launched or {}).get("launch"), row.get("runId")))
    else:
        said = ("the run it launched (%s, %s at %s) was replaced on the plan "
                "by run %s (%s, launch %s) before its verdict was read back, "
                "and no ledger row of it is left to read"
                % (entry.get("runId"), entry.get("status"), entry.get("at"),
                   row.get("runId"), row.get("status"),
                   row.get(_evio.LAUNCH_KEY) or "none"))
    counts = ("%d replaced and %d cancelled in a row, asked at %d of either"
              % (replaced, cancelled, CANCELLED_BOUND))
    if _decide.decide({"point": "no-verdict", "cancelled": cancelled,
                       "replaced": replaced})["arm"] == "rerun":
        warn(ctx, "gate of %s: %s (%s) - launched again"
             % (subject, said, counts))
        return relaunch(cancelled, replaced)
    name = "gate-cancelled" if task else "phase-gate-cancelled"
    return decision(ctx, name, task, "%s (%s)" % (said, counts),
                    {CANCELLED_BEFORE: cancelled, REPLACED_BEFORE: replaced,
                     "runId": (entry or {}).get("runId")})


def unrepeatable_red(run_id, status):
    """The red a background row of a word no repeat may copy stands for: a
    verdict the row itself carries, never measured again here."""
    return (1, "GATE RED: run %s recorded %s in the background\n"
            "  evidence: recorded %s\n" % (run_id, status, run_id), "")


def recorded_red(ctx, run_id, label, said=True):
    """`(code, out, err)` for a row that recorded a red verdict: the red as that
    row holds it - its failed steps on a `GATE RED` line, each step's failing
    lines under it, and the run on the `evidence: recorded` line every reader
    of a red keys on - with nothing asked again. A did-line clause says the
    red was read back from the row, unless `said` is False: a stored red the
    drive computes its decision from again (`stored_red`) is no news."""
    row, why = ledger_row(ctx, run_id)
    failed = list((row or {}).get("failed") or [])
    lines = ["GATE RED: %s" % (", ".join(failed) if failed else
                               "run %s recorded failed in the background%s"
                               % (run_id, "" if why is None else " (%s)" % (why,)))]
    for step in (row or {}).get("steps") or []:
        if isinstance(step, dict) and step.get("failing"):
            lines.append("  %s:" % (step.get("name"),))
            lines.extend("      %s" % (ln,) for ln in step["failing"])
    lines.append("  evidence: recorded %s" % (run_id,))
    if said:
        ctx["did"].append("%s red read back from run %s, not asked again"
                          % (label, run_id))
    return 1, "\n".join(lines) + "\n", ""


# The lines `run-test-gate.py` prints for an entry naming a path its content
# identity leaves out (`left_out_line`): such an entry is measured on every ask,
# so measuring it again on a read-back is no failure to repeat. Mirrored because
# an entry point may not import another; `rd1`, `rd2`, `rd5` and `rd11` drive
# the real verb, which is what goes red if either drifts.
GATE_LEFT_OUT = ("[run-test-gate] %s names ",
                 "[run-test-gate] %s cannot be read for the paths it names")


def grades_left_out(text, name):
    """True when the gate's output `text` says the entry the step `name` ran
    names a path its identity leaves out (`GATE_LEFT_OUT`). A joined step's
    name is the declared entry with the affected steps after it, and the
    runner's sentence names the declared entry alone, so the entry is read
    off the name by `_evidence_io.step_parts`; a step that ran no declared
    entry is matched by its whole name."""
    entry = _evio.step_parts(name)[0]
    names = set([str(name)] + ([entry] if entry else []))
    return any(ln.startswith(form % (n,)) for ln in (text or "").splitlines()
               for form in GATE_LEFT_OUT for n in names)


def step_seconds(step, name=str):
    """`"<name> (1.2 s)"` for a measured step, `not timed` when its row keeps
    no duration; `name` spells the step's name (`signal_step_name` for the
    signal's form)."""
    ms = step.get("durationMs")
    took = ("%.1f s" % (ms / 1000.0,) if isinstance(ms, (int, float))
            and not isinstance(ms, bool) else "not timed")
    return "%s (%s)" % (name(step.get("name")), took)


# A step's name is its gate entry's command text, which nothing bounds. On the
# one-line signal a read-back clause is carried in a form of its own: each name
# cut to this width - its head and its tail, where an entry's own words sit -
# with the did field's clause separator taken out of it, so a long command
# does not push the clause off the line and one holding `; ` is not read as two
# clauses. The plain did-line and `--explain` name every step whole. `rd8` and
# `rd9` hold both on the real read-back.
SIGNAL_STEP_BYTES = 28
# Where a step keeps the signal's form of a did-line clause that has one:
# `{clause: form}`, read by `signal_line`.
SIGNAL_FORMS_KEY = "signalForms"


def signal_step_name(name):
    """`name` as the signal carries it: on one line, with no ` | ` (`_flat`)
    and no `; `, and past `SIGNAL_STEP_BYTES` cut to its head and its tail
    around `...`."""
    flat = _flat(name).replace("; ", ";")
    data = flat.encode("utf-8")
    if len(data) <= SIGNAL_STEP_BYTES:
        return flat
    head = (SIGNAL_STEP_BYTES - 3) // 3
    tail = SIGNAL_STEP_BYTES - 3 - head
    return (data[:head].decode("utf-8", "ignore") + "..."
            + data[-tail:].decode("utf-8", "ignore"))


def say_clause(ctx, clause, form=None):
    """Put `clause` on the step's did-line, and `form` - its signal form, when
    it has one - where `signal_line` reads it."""
    ctx["did"].append(clause)
    if form is not None:
        ctx.setdefault(SIGNAL_FORMS_KEY, {})[clause] = form


def repeat_reason(rows, run_id, row):
    """Why the gate's second ask measured a step that grades the tree, off the
    identities the gate itself recorded: the second row records none (its
    `reuseBasis` says why), or it moved from what run `run_id` recorded, or -
    the same identity - the gate kept the reason to itself."""
    now = row.get(_evio.REUSE_KEY)
    if not now:
        return "the gate recorded no tree identity: %s" % (row.get("reuseBasis"),)
    then = (_evio.row_by_run(rows, run_id) or {}).get(_evio.REUSE_KEY)
    if then != now:
        return ("the tree identity the gate recorded moved since run %s (%s -> %s)"
                % (run_id, str(then)[-12:], str(now)[-12:]))
    return ("the gate recorded the tree identity run %s did, and printed no "
            "reason for measuring it again" % (run_id,))


def repeat_said(ctx, run_id, text, label):
    """`(clause, form)` for the second ask that read back the background row
    `run_id`, from the row that ask recorded: None when it repeated the whole
    verdict (`GATE_REUSED_BANNER`, the line the runner prints for it). The
    clause says which steps it repeated and which it measured again, with
    their seconds; `did not repeat on this tree` only when a measured step
    grades the tree - one the gate did not say names a path its identity
    leaves out (`grades_left_out`) - with the gate's reason (`repeat_reason`).
    `form` is the signal's shorter form of it, each name cut by
    `signal_step_name`; None for the clause that names no step."""
    if GATE_REUSED_BANNER in text:
        return None
    found = _RUN_ID.search(text or "")
    try:
        read = recorded_runs(ctx)
    except Exception as exc:                                   # noqa: BLE001
        rows, why = [], ledger_unread(exc)
    else:
        rows = read["rows"]
        why = _evio.run_not_found(ctx["project"], read, ctx["manifest"],
                                  found.group(1) if found else "",
                                  ctx["config"])
    row = _evio.row_by_run(rows, found.group(1)) if found else None
    if row is None:
        return ("%s measured again inside next: run %s did not repeat on this "
                "tree, and what the second ask measured is unknown - %s"
                % (label, run_id, why if found else "it named no run")), None
    steps = [s for s in row.get("steps") or [] if isinstance(s, dict)]
    repeated = [str(s.get("name")) for s in steps if _evio.step_repeated(s)]
    measured = [s for s in steps if not _evio.step_repeated(s)]
    timed = ", ".join(step_seconds(s) for s in measured) or "nothing"
    short = ", ".join(step_seconds(s, signal_step_name)
                      for s in measured) or "nothing"
    if any(not grades_left_out(text, s.get("name")) for s in measured):
        return ("%s measured again inside next: run %s did not repeat on this "
                "tree - %s - measured again: %s"
                % (label, run_id, repeat_reason(rows, run_id, row), timed),
                "%s did not repeat on this tree: measured %s" % (label, short))
    return ("%s read back from run %s: %smeasured again: %s" % (
        label, run_id, "%s repeated, not run again - " % (", ".join(repeated),)
        if repeated else "", timed),
        "%s read back: measured %s%s" % (
            label, short, ", %d repeated" % (len(repeated),) if repeated else ""))


def read_back(ctx, run_id, status, repeat, label):
    """`(code, out, err)` for the background row `run_id` of `status`, the one
    reading the task gate and the phase gate share.

    A RED IS THE LAUNCHED RUN'S OWN; A GREEN IS ASKED AGAIN, AND THE SECOND
    ASK'S VERDICT IS THE ONE ACTED ON. A red is that
    row's red (`recorded_red`), asked nothing again, so it reaches the base
    measurement and the decision as an inline red does: a second ask could
    come back green and replace a red nobody was shown. A green is asked
    again through `repeat(verbose)`, the recorded gate's own call, which
    repeats what it can on this tree - every step grading the tree when
    nothing moved - and measures the rest: an entry naming a path its identity
    leaves out (the plan) is measured on every ask, so a second ask on the same
    content is no free repeat. It is asked with `verbose` True, the long form
    (`READ_BACK_FORM`), because the one-line green leaves out the lines that
    say why a step was measured. `repeat_said` puts what it repeated and what
    it measured on a did-line clause naming `label`, with the signal's shorter
    form of it.
    An empty gate's row, the runner's own
    green, is asked again by the same call, which over a gate still empty runs
    nothing and over one given steps since measures them; it has no verdict to
    have repeated, so it says none. Any other word is the red the row carries
    (`unrepeatable_red`)."""
    if status not in GATE_REPEATABLE and status != GATE_EMPTY:
        return unrepeatable_red(run_id, status)
    if status != GATE_EMPTY and status != GATE_PASSED:
        return recorded_red(ctx, run_id, label)
    code, out, err = repeat(True)
    said = None if status == GATE_EMPTY else repeat_said(ctx, run_id, out + err,
                                                         label)
    if said is not None:
        say_clause(ctx, *said)
    return code, out, err


def launch_gate(ctx, phase, task, tree, argv=None, why=None,
                cancelled=0, replaced=0):
    """Mark the launch of `task`'s gate - the moment, the command and the
    launch token the command carries (`LAUNCH_FLAG`) - and print its dispatch
    with `why` it goes to the background. `argv` is a launch printed again,
    under a token of its own; a first one carries a `rerun` owed over the
    newest run as `--no-reuse` (`rerun_owed`). `cancelled` is the count of cancelled runs in a row the
    launch it replaces carried forward (`cancelled_gate`), and `replaced` the
    count of replaced runs in a row (`replaced_gate`)."""
    spent = argv is None
    if spent:
        argv = ["python3", _loader.script_path("run-test-gate.py")] + gate_args(
            ctx, phase, task, tree, no_reuse=rerun_owed(ctx, task),
            absolute=True)
    token = launch_token()
    argv = with_launch(argv, token, receipt_path(ctx, token))
    write_launch(ctx, task, {
        "at": _utc_stamp(), "argv": list(argv), "launch": token,
        CANCELLED_BEFORE: int(cancelled), REPLACED_BEFORE: int(replaced)})
    return gate_said(ctx, task["id"], argv, why=why)


def cancelled_gate(ctx, task, launched, run_id, relaunch):
    """The step after a gate's launch came back as a cancelled run `run_id` -
    a task's gate, or the phase's with `task` None. THE ONE DECISION for both:
    the cancelled runs in a row are the launch mark's count plus this one;
    below `CANCELLED_BOUND` the gate is launched again through `relaunch(n)`,
    which carries `n` onto the new mark, and no attempt is spent; at the bound
    the drive asks instead (`gate-cancelled`, `phase-gate-cancelled`), and the
    ask stays open - every later `next` prints it again - until it is answered.
    A run of the gate that ends in any verdict spends the mark, and its count
    with it."""
    count = int((launched or {}).get(CANCELLED_BEFORE) or 0) + 1
    subject = task["id"] if task else "the phase"
    if _decide.decide({"point": "no-verdict", "cancelled": count,
                       "replaced": 0})["arm"] == "rerun":
        warn(ctx, "gate of %s: run %s was cancelled before a verdict (%d in a "
                  "row, asked at %d); launched again"
                  % (subject, run_id, count, CANCELLED_BOUND))
        return relaunch(count)
    name = "gate-cancelled" if task else "phase-gate-cancelled"
    return decision(ctx, name, task,
                    "run %s was cancelled before a verdict, %d in a row (asked "
                    "at %d)" % (run_id, count, CANCELLED_BOUND),
                    {CANCELLED_BEFORE: count, "runId": run_id})


def background_gate(ctx, phase, task, tree):
    """`(print, None)` while the gate is to be launched or waited on, else
    `(None, (code, out, err))` - the verdict of the row the launched run
    recorded, read back by `read_back`: a red as the row holds it, a green
    asked again through `record_gate`. A cancelled row holds no verdict, so
    the gate is launched again; a row of another word that no repeat may copy
    is decided from as it stands, never measured again here."""
    launched = read_launch(ctx, task)
    if not isinstance(launched, dict):
        return launch_gate(ctx, phase, task, tree), None
    if not launched.get("launch"):
        # A mark from a drive that handed out no token: its run cannot be told
        # from any other run of the task, so it is launched again, the command
        # it printed now under a token.
        warn(ctx, "gate %s was launched with no launch token, so the run it "
                  "started cannot be named; launched again" % (task["id"],))
        return launch_gate(ctx, phase, task, tree,
                           launched.get("argv") or None), None
    found, why = new_gate_row(ctx, launched, ("task", task["id"]))
    if found is not None and found[1] == UNREAD:
        return unread_launch(ctx, phase, task, launched, why), None
    if found is not None and found[1] == REPLACED:
        return replaced_gate(
            ctx, task, launched, why,
            lambda cancelled, replaced: launch_gate(
                ctx, phase, task, tree, launched.get("argv"),
                cancelled=cancelled, replaced=replaced)), None
    if why is not None:
        return _stopped(ctx, why), None
    if found is None:
        return gate_wait_said(ctx, task["id"], launched.get("at"),
                              launched.get("argv") or []), None
    run_id, status = found
    if status == GATE_CANCELLED:
        return cancelled_gate(
            ctx, task, launched, run_id,
            lambda count: launch_gate(ctx, phase, task, tree,
                                      launched.get("argv"),
                                      cancelled=count)), None
    spend_launch(ctx, task)
    queue_row(ctx, task, ledger_row(ctx, run_id), since=launched.get("at"))
    # The run's own receipt names it, and a start mark keeps that name for a
    # re-ask over the same tree after this one.
    keep_pairs(ctx, task, launched_name(ctx, launched, run_id))
    return None, read_back(ctx, run_id, status,
                           lambda verbose: record_gate(ctx, phase, task, tree,
                                                       verbose=verbose),
                           "gate %s" % (task["id"],))


def gate_banners(text):
    """The clauses for the banners a green gate printed - a run that named none
    of the work's paths, a tree changed outside the work - in a fixed order."""
    lines = (text or "").splitlines()
    return [clause for banner, clause in GATE_BANNERS
            if any(ln.startswith(banner) for ln in lines)]


def confirmed_in_advance(ctx, phase_id):
    """The task ids a `risk.confirmed` row of this phase names - the answer to
    the high-risk gate given before the run, for exactly the tasks it covered.
    A clipped summary's last id may be cut, so it is not read as covered, and a
    journal that cannot be read covers nothing: the gate then asks, as it would
    with no answer given. The answer covers open work as it stood when it was
    given, so a `task.reopen` row after it takes the task back out: its next
    run is a commit nobody confirmed.

    "After" is what the trail can show, read through `_journal_io.last_words`:
    a confirmation and a re-open written by two writers in the same second
    have no recorded order, and the confirmation then does not cover the task
    - the gate asks again, where reading either order as the fact could
    commit a re-opened task unasked."""
    try:
        rows = _journal_io.read_all(ctx["project"])
    except Exception:                                          # noqa: BLE001
        return set()
    head = RISK_COVERED % (phase_id,)

    def words_of(row):
        if row.get("action") == TASK_REOPEN:
            return [(str((row.get("details") or {}).get("taskId")), TASK_REOPEN)]
        return [(tid, RISK_CONFIRMED) for tid in _confirmed_ids(row, phase_id, head)]

    return set(tid for tid, words in _journal_io.last_words(rows, words_of).items()
               if words == set([RISK_CONFIRMED]))


def _confirmed_ids(row, phase_id, head):
    """The task ids one `risk.confirmed` row of `phase_id` names, `[]` for any
    other row. A clipped summary's last id may be cut, so it is left out."""
    summary = str(row.get("summary") or "")
    if row.get("action") != RISK_CONFIRMED or str(row.get("target")) != phase_id \
            or not summary.startswith(head):
        return []
    ids = summary[len(head):]
    clipped = ids.endswith(TRUNCATED)
    ids = [i.strip() for i in ids[:-len(TRUNCATED)].split(",")] if clipped \
        else [i.strip() for i in ids.split(",")]
    return [i for i in (ids[:-1] if clipped else ids) if i]


def standing_use(ctx, phase, task, tree=None):
    """The did-line for a high-risk commit the owner's standing approval lets
    through, once its journal row is written; None when no approval is armed,
    or when the row could not be written - the decision is then asked, as it
    is with none armed, because an unrecorded use is the gate skipped rather
    than answered. The row names the task, the digest of its declared files
    as they stand before the commit, and the arming row it used; a digest
    that cannot be taken is the same refusal, said on the did-line.

    The reading of the trail is the hooks' own (`_config.standing_approval`),
    the module whose prompt hook writes the arming rows."""
    try:
        rows = _journal_io.read_all(ctx["project"])
        cfg_mod = _loader.load_hooks_config(modname="audit__config")
        approval = cfg_mod.standing_approval(rows)
    except Exception as exc:                                   # noqa: BLE001
        ctx["did"].append("standing approval not read for %s (%s: %s)"
                          % (task["id"], type(exc).__name__, exc))
        return None
    if not approval["armed"]:
        return None
    excluded, _dropped = _evio.recorded_paths(ctx["project"], ctx["manifest"],
                                              ctx["config"])
    # `excluded` and the declared `files` are both project-relative, so the
    # digest reads them where the project is in the member's tree, not at the
    # top of its checkout.
    digest, basis = _tree_stamp.scope_digest(
        member_project(ctx, tree) or ctx["project"], task.get("files"),
        excluded=excluded)
    if digest is None:
        ctx["did"].append("standing approval not used for %s: its scope digest "
                          "could not be taken (%s)" % (task["id"], basis))
        return None
    entry = cfg_mod.standing_use_entry(task["id"], phase["id"], digest, approval)
    entry["target"] = _output.posix_rel(ctx["manifest"], ctx["project"])
    written, why = _journal_io.append_from_cli_why(ctx["project"], entry)
    if not written:
        ctx["did"].append("standing approval not used for %s: its journal row "
                          "was not written (%s)" % (task["id"], why))
        return None
    return ("high-risk %s commits under the standing approval armed %s"
            % (task["id"], approval["since"]))


# --- waves: ready disjoint tasks, each in a tree of its own ---------------------
# The journal actions a wave writes. Free strings, as every action is; the `wv`
# cases pin the sequence one wave writes.
WAVE_START, WAVE_DONE = "wave.start", "wave.done"
TASK_WORKTREE = "task.worktree"
TASK_INTEGRATED, TASK_INTEGRATION_REFUSED = "task.integrated", "task.integration.refused"
# `integrate-task.py`'s exit codes and its state file's name. An entry point may
# not import another, so they are mirrored here; the `wv` (an integration),
# `wd1` (a refusal) and `wt8` (an undeclared path) cases drive the real verb,
# which is what goes red if either drifts.
INTEGRATE_REFUSED, INTEGRATE_DECIDE = 1, 3
INTEGRATION_STATE = "audit-wave-integration.json"
# `manage-worktrees.py task-add`'s exit when the tree was made and its declared
# setup failed in it: could-not-run, never a red.
SETUP_FAILED = 6
TASK_TREE_ADVANCED = "task.tree.advanced"
# Returned by `wave_step` when no wave applies, so the serial step runs; None
# already means "a step was taken, go round again".
NO_WAVE = object()


def wave_width(config):
    """`(width, basis, problem)` - how many tasks run at once, and the words
    that say why: `executor.waveWidth` as `_config_rules.wave_width_setting`
    reads it, with `auto` resolved to the core count less two (at least 1). A
    value outside the vocabulary is `(None, None, problem)`, never 1."""
    value, problem = _config_rules.wave_width_setting(config)
    if problem:
        return None, None, problem
    executor = (config or {}).get("executor")
    if value != _config_rules.WAVE_WIDTH_AUTO:
        said = ("executor.waveWidth %d" % (value,)
                if isinstance(executor, dict) and "waveWidth" in executor
                else "executor.waveWidth absent, so 1")
        return value, said, None
    cores = os.cpu_count()
    if not cores:
        return 1, "auto: the core count is unknown, so 1", None
    return max(1, cores - 2), "auto: %d cores less two" % (cores,), None


def hooks_width(ctx, width, basis):
    """`(width, basis)` for opening a wave: the asked width where the hooks
    Claude Code loads carry the task-tree binding (or no record says which
    copy that is, which the print says), and 1 - with the copy and the file
    that lack it - where a record names a copy whose hooks do not. A wave's
    trees are judged by that binding, so a copy without it would hold an
    executor to a tree it cannot tell from the project's."""
    seen = _doctor_setup.hooks_task_binding(
        ctx["project"], ctx["config"], _loader.load_hooks_config(
            modname="audit__config"))
    if seen["verdict"] == "lacks":
        ctx["did"].append("the hooks Claude Code loads lack the task-tree binding, "
                          "so this phase runs at width 1: %s" % (seen["why"],))
        return 1, "width 1: the loaded hooks lack the task-tree binding"
    if seen["verdict"] == "unestablished":
        ctx["did"].append("task-tree binding not established for the loaded "
                          "hooks: %s" % (_clip(seen["why"], 300),))
    return width, basis


def _id_key(task_id):
    """A task id in natural order: `P1.10` after `P1.9`, not after `P1.1`."""
    return [(0, int(part), "") if part.isdigit() else (1, 0, part)
            for part in re.split(r"[.]", str(task_id))]


def wave_row(ctx, action, summary, details):
    """One journal row for a wave step, written the way a plugin script run
    from Bash writes one. A row the journal would not take is said on the
    did-line rather than dropped."""
    entry = {"action": action, "summary": summary, "details": details,
             "target": _output.posix_rel(ctx["manifest"], ctx["project"]),
             "actor": {"sessionId": os.environ.get("CLAUDE_CODE_SESSION_ID"),
                       "via": "cli"}}
    written, why = _journal_io.append_from_cli_why(ctx["project"], entry)
    if not written:
        warn(ctx, "journal row %s not written (%s)" % (action, why))


def tree_path(ctx, task_id):
    """`--path` for a task's tree when `executor.worktreeRoot` names a root -
    `<root>/<repo>-<taskId>`, a relative root read from the git root - else None,
    and `task-add` places it beside the git root."""
    return _worktrees.configured_tree_path(ctx["gitRoot"], ctx["config"], task_id)


# --- which trees stand: git and the markers, nothing the drive keeps -------------
# A member's tree, its base and every tree a wave or a redo kept are read off
# `git worktree list` and the marker in each tree (`_worktrees.task_trees`), so
# the drive names every one of them with nothing of its own to read. Which of them
# a member works in is the member's status in the shard: an in-progress task's
# tree is its own, any other's is kept. The wave's `held` names the members
# this wave cut or adopted a tree for - an act, not a fact about the trees: a
# wave rebuilt after a loss holds none and adopts each tree again by its marker,
# which is the same tree.
def marked_trees(ctx):
    """`{key: {"path", "base", "record"}}` - the phase's task trees as git and
    their markers name them, keyed by the key each marker carries: a task id,
    or the key a redo keeps an old tree under (`ASIDE_KEY`). Raises ValueError
    when git will not list the worktrees of a repository: which trees stand is
    then not known, and the drive stops on it rather than reading it as none.
    A git root in no repository (`_worktrees.in_a_repository`) holds none.

    A key two trees carry belongs to the one standing where the drive cuts it
    (`cut_path`), the other being a duplicate; with neither there, nothing says
    which is the task's, and a ValueError names both paths rather than let the
    order git lists them choose."""
    read = _worktrees.task_trees(ctx["gitRoot"], ctx["phase"], config=ctx["config"])
    if read["trees"] is None and not _worktrees.in_a_repository(ctx["gitRoot"]):
        return {}
    if read["trees"] is None:
        raise ValueError("git would not list the worktrees of %s, so which task "
                         "trees stand is not known (%s)" % (ctx["gitRoot"],
                                                            read["error"]))
    unresolved = _worktrees.unresolved_trees_words(
        ctx["gitRoot"], ctx["config"], read["duplicates"])
    if unresolved:
        raise ValueError(unresolved)
    return read["trees"]


def member_tree(ctx, task_id):
    """The tree whose marker names `task_id`, or None when none stands."""
    entry = marked_trees(ctx).get(str(task_id))
    return entry["path"] if entry else None


def member_base(ctx, task):
    """The base the marker of `task`'s tree records - the commit its work is
    read against, which a move of the tree rewrites - or None for a task with
    no tree of its own."""
    entry = marked_trees(ctx).get(str(task["id"]))
    return entry.get("base") if entry else None


def add_tree(ctx, task):
    """`(path, None)` - the task's tree, made detached at the wave's base, or
    the one already marked for it adopted at the base it was cut from - or
    `(None, stop)`. The tree and its base are its marker's, which `task-add`
    writes; the wave records only that it holds the member (`held`). A tree
    whose setup did not complete is not held: the next step asks `task-add`
    again, which finds it by its marker and runs the setup again before
    anything is dispatched. Once a redo of the task has kept a tree, every tree
    cut for it goes to a fresh path beside the first (`recut_path`), never
    where one stands.

    Every later reader takes the tree off git's list (`member_tree`), in the
    platform's own spelling (`_worktrees.native_spelling`) - the spelling
    `os.path.abspath` gives the verb's answer here."""
    wave = held_wave(ctx)
    args = ["task-add", ctx["manifest"], task["id"], "--base", wave["base"],
            "--project", ctx["project"], "--json"]
    where = recut_path(ctx, task["id"]) or tree_path(ctx, task["id"])
    if where:
        args += ["--path", where]
    code, out, err = run_verb(ctx, "manage-worktrees.py", args)
    try:
        made = json.loads(out)
    except ValueError:
        made = {}
    path = made.get("path") if isinstance(made, dict) else None
    if code == SETUP_FAILED and path:
        return None, _stopped(ctx, "the tree of %s is made, and its setup did "
                              "not complete - could not run, not red, and no "
                              "attempt is spent; the next run sets it up again: "
                              "%s" % (task["id"], _clip(made.get("error") or "", 200)))
    if code != 0 or not path:
        return None, relay_refusal(ctx, "manage-worktrees.py", code, out + err)
    base = made.get("base") or wave["base"]
    if task["id"] not in wave.setdefault("held", []):
        wave["held"].append(task["id"])
        put_wave(ctx, wave, "the tree of %s held by the wave" % (task["id"],))
    setup = (made.get("setup") or {}).get("status") or "none"
    adopted = "adopted, " if made.get("adopted") else ""
    wave_row(ctx, TASK_WORKTREE, "%s: a worktree of its own at %s (%ssetup %s)" % (
        task["id"], base[:12], adopted, setup), {
            "taskId": task["id"], "phaseId": ctx["phase"], "commit": base,
            "mode": "%ssetup %s" % (adopted, setup)})
    ctx["did"].append("tree for %s%s" % (task["id"], " adopted at %s" % (path,)
                                         if adopted else ""))
    return path, None


def shown_tree(tree):
    """A tree as a stop names it to a reader: in the platform's own spelling
    (`_worktrees.native_spelling`), the way every path the platform builds
    beside it is spelled. A command carrying the tree carries it as the tree
    verb (`add_tree`) or git's list (`member_tree`) gave it."""
    return _worktrees.native_spelling(tree) if isinstance(tree, str) else tree


def reopen_integration(ctx, task_id):
    """Let `integrate-task.py` carry a task's tree again after a new start: its
    state calls (task, base) done once, so the entry is marked reopened. The
    paths stay, so the bytes the last integration placed are still read as
    this task's, not as a stray change in the phase tree."""
    try:
        # A path, so a byte that is not UTF-8 is kept as the same byte
        # (surrogateescape) rather than replaced by one that names another file.
        done = subprocess.run(["git", "-C", ctx["gitRoot"], "rev-parse",
                               "--git-path", INTEGRATION_STATE],
                              capture_output=True, text=True, encoding="utf-8",
                              errors="surrogateescape", timeout=60)
    except (OSError, subprocess.SubprocessError):
        return
    rel = done.stdout.strip()
    path = rel if os.path.isabs(rel) else os.path.join(ctx["gitRoot"], rel)
    try:
        with open(path, "r", encoding="utf-8") as fh:
            body = json.load(fh)
    except (OSError, ValueError):
        return
    entry = ((body.get("tasks") if isinstance(body, dict) else None) or {}).get(task_id)
    if not isinstance(entry, dict) or entry.get("status") != "done":
        return
    entry["status"] = "reopened"
    _mio.atomic_write_text(path, json.dumps(body, indent=2, sort_keys=True) + "\n")


def refresh_member_records(ctx, task, tree):
    """Bring a member tree's record paths to the phase tree's committed records
    before anything reads them there. None, or the stop.

    The tree was cut at the wave's base, and the phase tree goes on committing
    records after that, so a check the member's gate runs over the plan, the
    journal or the evidence would read a plan the phase tree no longer holds -
    red for nothing the member did. `integrate-task.py --refresh-records` does
    it over `record_paths`, the one set the integration already treats as
    record, so a refreshed record is never carried back as the member's work.
    The set it names is kept on the wave: retiring a tree reads it too."""
    code, out, err = run_verb(ctx, "integrate-task.py", [
        ctx["manifest"], task["id"], "--project", ctx["project"],
        "--refresh-records", "--json"])
    try:
        answer = json.loads(out)
    except ValueError:
        answer = None
    if code != 0 or not isinstance(answer, dict):
        return relay_refusal(ctx, "integrate-task.py", code, out + err)
    records = [p for p in answer.get("records") or [] if isinstance(p, str)]
    wave = held_wave(ctx)
    if wave and wave.get("records") != records:
        put_wave(ctx, dict(wave, records=records), "the wave's record paths")
    ctx["did"].append("records of %s at %s" % (
        task["id"], (answer.get("head") or "?")[:7]))
    return None


def member_records(ctx):
    """The record paths of a member's tree - `record_rels` asked now, beside any
    the wave cached: the drive's own refresh, never the task's work. The mover
    and the recut read this one set, so neither carries what the other leaves."""
    _manifest, phase = load_phase(ctx)
    return list(dict.fromkeys(_invariants.record_rels(
        ctx["manifest"], phase, ctx["project"], ctx["gitRoot"])
        + list(held_wave(ctx).get("records") or [])))


def restore_command(ctx, task_id):
    """The command that puts `task_id`'s work back from the copy beside its
    tree: this script's `restore`, spelled by `_worktrees.restore_command`,
    the one spelling every remover's refusal names too."""
    return _worktrees.restore_command(task_id, ctx["manifest"], ctx["project"])


def unsettled_said(ctx, task_id, tree, left, detail=None):
    """The words of a stop over `task_id`'s tree that `left`
    (`_worktrees.tree_unsettled`) or a move named not settled: where the work
    is, what the move said, and the verb that puts the work back - the task and
    the verb before any path (`paths_last`), the tree spelled as the copy is
    (`_worktrees.native_spelling`)."""
    tree = shown_tree(tree)
    if left.get("unsettled") is None:
        return paths_last("whether the tree of %s is settled is not known. Nothing "
                          "runs in that tree until it can be asked" % (task_id,),
                          [("why", _clip(left.get("why") or "", 300)),
                           ("tree", tree)])
    return paths_last("the tree of %s is not settled. Nothing runs in that tree "
                      "while the copy of its work stands: restore puts the work "
                      "back from it and takes it down" % (task_id,),
                      [("why", left.get("why") or "a copy of its work stands "
                        "beside it"),
                       ("move", _clip(detail, 400) if detail else ""),
                       ("tree", tree), ("restore", "`%s`" % (
                           restore_command(ctx, task_id),))])


def unsettled_stop(ctx, task, tree):
    """None when `tree` - the task's own, or None for a step in the phase
    tree - is settled, else the stop `unsettled_said` words: the reading
    (`_worktrees.tree_unsettled`) the drive's dispatch, resume and integration
    take before they act in a task tree. `ut5` in `tests/test__worktrees.py`
    names a function that removes a worktree or opens a writer session in a
    tree without asking whether the tree is settled - here, through
    `_worktrees.tree_unsettled` or `_worktrees.refuse_unsettled` - earlier in
    the source than that site, itself or through every caller it has earlier
    than its call; one that asks only after the removal or the dispatch is
    named too.
    A tree whose directory is gone is no stop here: nothing can run in it, the
    verb that would is the one to refuse it by name, and its retirement runs
    no removal that could reach the copy (`retire_member`)."""
    if not tree or not os.path.isdir(tree):
        return None
    left = _worktrees.tree_unsettled(tree)
    if left["unsettled"] is False:
        return None
    return _stopped(ctx, unsettled_said(ctx, task["id"], tree, left))


def advance_member(ctx, task, tree):
    """Bring a member's tree to the phase HEAD before its gate is measured,
    when the phase has moved past the base the tree was cut at. None, or the
    stop.

    A tree measured at its old base charges the task with a red the phase has
    since fixed, and a rerun there measures the same base again. The move is
    `_worktrees.advance_task_tree`: a checkout of the head carrying the
    uncommitted work, never a rebase - the tree holds no commit to rewrite -
    refused by name when the task changed a file that moved, checked byte for
    byte after, and recorded in the tree's marker, whose base is what the
    integration diffs the work against. The record paths - `record_rels` asked
    now, beside any the wave cached - are the drive's own refresh, not the
    task's work: a tree adopted by a later wave holds refreshed records before
    this wave has cached a single one. A move not made leaves the tree where it
    was and is no gate input; nothing is measured at the base the phase has
    left. The refusal's `kind` - a field, never its words - picks the decision:
    work that moved under the tree (`REFUSED_WORK_MOVED`) is `tree-behind`,
    whose `redo` is `recut_tree`; every other refusal, and a move git could
    not describe, is `tree-not-moved`, which offers `block` alone, since a
    recut would take down what it cannot carry. An answer that `kept` a copy
    of the work beside the tree - a move not put back or not recorded, newer
    work the copy does not account for, a
    copy that would not come down, or one nobody can read - stops the drive:
    the tree is read again after the move through `_worktrees.tree_unsettled`,
    the reading the drive's dispatch, resume, integration and retirement take
    too, and the stop
    names where the work is and the verb that puts it back (`unsettled_said`).
    The base it moves from is the one the tree's marker records
    (`member_base`), and the move writes the new one there."""
    base = member_base(ctx, task)
    head = git_head(ctx)
    if not base or not head or base == head:
        return None
    records = member_records(ctx)

    def is_record(rel):
        return _invariants.is_record_path(rel, records)
    said = _worktrees.advance_task_tree(tree, task["id"], head, at=_utc_stamp(),
                                        is_record=is_record)
    # Could-not-ask is the move's own to answer: a tree git cannot describe was
    # refused by the move already, and is `tree-not-moved` below.
    left = _worktrees.tree_unsettled(tree)
    if said["kept"] or left["unsettled"] is True:
        return _stopped(ctx, unsettled_said(ctx, task["id"], tree, left,
                                            said["error"]))
    if not (said["advanced"] or said["already"]):
        refusal = said["refusal"] or {}
        return decision(ctx, "tree-behind" if refusal.get("kind") ==
                        _worktrees.REFUSED_WORK_MOVED else "tree-not-moved", task,
                        _clip("the tree of %s stays at %s, not moved to the phase "
                              "head %s: %s" % (task["id"], base[:12], head[:12],
                                               refusal.get("why") or said["error"]
                                               or "no reason given"), 400))
    if said["already"]:
        return None
    moved = [p for p in said["moved"] if not is_record(p)]
    base = said["from"] or base
    wave_row(ctx, TASK_TREE_ADVANCED, "%s: tree moved from %s to %s with its work; "
             "%d file(s) moved under it" % (task["id"], base[:12], head[:12],
                                            len(moved)), {
                 "taskId": task["id"], "phaseId": ctx["phase"], "commit": head,
                 "parent": base, "changes": [{"id": p, "field": "path"}
                                             for p in moved]})
    ctx["did"].append("tree of %s moved from %s to the phase head %s, its work "
                      "carried" % (task["id"], base[:7], head[:7]))
    return None


def _path_digest(tree, rel):
    """`_journal_io.file_hash` of `rel` in `tree`: None when there is no such
    file. The driver opens no file to hash it itself - `_filed_returns`'
    `file_digest_sites` reads this module for such a site and a case fails on
    one."""
    return _journal_io.file_hash(os.path.join(tree, *rel.split("/")))


def _shot_follow(tree, paths, recipes):
    """The mark a browser follow leaves: each path's bytes in `tree` as the
    follow found them, so the next drive can tell whether the recipe ran. The
    tree itself is not kept: the mark is a note on the task, whose save scrubs a
    machine path out of it, and the member's tree is git's to name again
    (`member_tree`)."""
    return {"paths": list(paths), "recipes": list(recipes),
            "before": dict((p, _path_digest(tree, p)) for p in paths)}


def _after_shot_follow(ctx, task, followed):
    """`(word, stop)` on the drive after a browser follow. Every path whose
    bytes moved since the follow is the recipe's work and is widened on that
    basis; a path whose bytes did not move was not vouched for by anything, so
    the whole set is the undeclared-change decision, as it would be with no
    owner at all."""
    tree = member_tree(ctx, task["id"]) or ctx["gitRoot"]
    paths = followed.get("paths") or []
    before = followed.get("before") or {}
    still = [p for p in paths if _path_digest(tree, p) == before.get(p)]
    if still:
        return None, decision(ctx, "undeclared-change", task, _clip(
            "%s (bytes unchanged since the follow asked for `%s`)" % (
                ", ".join(still), "`, `".join(followed.get("recipes") or [])), 120),
            extra={"paths": paths})
    word = {"answer": "widen", "paths": paths,
            "basis": "written by `%s` on the drive's follow" % (
                "`, `".join(followed.get("recipes") or []),)}
    stop = note_mark(ctx, task, UNDECLARED, word)
    if stop is not None:
        return None, stop
    return word, None


def claimed_strays(ctx, tree, paths):
    """The plan-spelled `paths` a follower owner in `tree` claims, read by
    `_evidence_io.claimed_followers` - the integration's own reading - over the
    paths as git spells them in the member's checkout."""
    hc = _loader.load_hooks_config(modname="audit__config")
    spelled = dict((hc.plan_to_git(p, ctx["gitRoot"], ctx["project"]), p)
                   for p in paths)
    spelled.pop(None, None)
    if not spelled:
        return set()
    return set(spelled[r["path"]] for r in _evio.claimed_followers(tree, sorted(spelled))
               if r["path"] in spelled)


def stray_step(ctx, task, executor, tree):
    """The undeclared-change decision for the paths a wave member's submit
    named outside its files, asked once per start at the step after its gate
    and before its reviewer is dispatched; None when nothing is left to ask.

    ASKED HERE, NOT AT THE INTEGRATION. The integration's own question came
    after the review round and the risk confirmation, so a reviewer read a diff
    whose scope was still open and the orchestrator answered with the executor
    long gone. Left out: a path the task has since declared - a red gate's
    follow widens what its row owes (`follow_red_gate`) - and a path the gated
    run's own row names in `followersOwed` (`run_followers`), and a path a
    follower owner in the member's tree claims (`claimed_strays`): the
    integration reproduces that owner's recipe, or prints its browser follow,
    and asking first would put a question to the orchestrator the integration
    settles itself. The owners are asked once per start: a start whose owners
    left nothing to ask is noted so (`STRAYS_SETTLED`), since asking them runs
    their commands. A `widen` answer is applied here, so
    the reviewer reads the scope as widened; `discard` is the integration's to
    carry out, over these paths alone (`integrate_member`)."""
    word = task_mark(ctx, task, UNDECLARED)
    if word:
        if word.get("asked") != STRAYS_ASKED or word.get("answer") != "widen":
            return None
        return widen_task(ctx, task, word.get("paths") or [],
                          "named outside its files at its executor's submit, "
                          "widened by the answer")
    named = [p for p in (executor or {}).get(STRAYS_FIELD) or []
             if isinstance(p, str)]
    if not named or task_mark(ctx, task, STRAYS_SETTLED):
        return None
    held = held_run(ctx, task, GATE_PASSED)
    run_id = held.get("runId") if isinstance(held, dict) else None
    owed = set(f["path"] for f in run_followers(ctx, run_id)) if run_id else set()
    files = set(task.get("files") or [])
    left = [p for p in named if p not in files and p not in owed]
    claimed = claimed_strays(ctx, tree, left) if left else set()
    if claimed and not [p for p in left if p not in claimed]:
        return note_mark(ctx, task, STRAYS_SETTLED)
    left = [p for p in left if p not in claimed]
    if not left:
        return None
    return decision(ctx, "undeclared-change", task, "%s (named when its "
                    "executor filed)" % (_clip(", ".join(left), 120),),
                    extra={"paths": left, "asked": STRAYS_ASKED})


def _integrate_run(ctx, args):
    """`(code, out, err, answer)` of one `integrate-task.py` run, `answer` its
    parsed `--json` reading or None when stdout is not JSON."""
    code, out, err = run_verb(ctx, "integrate-task.py", args)
    try:
        answer = json.loads(out)
    except ValueError:
        answer = None
    return code, out, err, answer


# A start whose follower owners claimed every path its submit named outside its
# files: the owners are not asked again for it (`stray_step`).
STRAYS_SETTLED = "straysSettled"
# The refusal `integrate-task.py` gave a wave member, kept for the start it
# refused with the facts the integration read (`integration_facts`): the
# integration-refused decision is computed from that record on every `next`
# while those facts are the same, and the integration is not run again - nor
# its refusal journaled again - until one of them has moved.
INTEGRATION_REFUSAL = "integrationRefusal"


def integration_facts(ctx, task):
    """One identity over what an integration of `task` reads: the phase tree's
    HEAD and content, the member tree's HEAD and content, the base the tree was
    cut at and the files the task declares - with the record paths the drive
    itself writes on every `next` left out (the wave's `records`). None when
    any of it cannot be read: a refusal is then never reused, and the
    integration runs again."""
    tree = member_tree(ctx, task["id"])
    if not tree:
        return None
    records = [p for p in held_wave(ctx).get("records") or []
               if isinstance(p, str)]
    parts = [sorted(str(f) for f in task.get("files") or []),
             member_base(ctx, task)]
    for top, project in ((ctx["gitRoot"], ctx["project"]),
                         (tree, member_project(ctx, tree))):
        head = _scoped_commit.head_sha(top)
        digest, _basis = _tree_stamp.content_digest(project, excluded=records)
        if head is None or digest is None:
            return None
        parts.append([head, digest])
    return _tree_stamp.identity_of(parts)


def refused_integration(ctx, task):
    """The integration-refused decision `task`'s current start owes, computed
    from the refusal its integration recorded (`INTEGRATION_REFUSAL`) while the
    facts it was read over still hold; else None, the record spent once they
    have moved, and the integration is asked again."""
    held = task_mark(ctx, task, INTEGRATION_REFUSAL)
    if not isinstance(held, dict):
        return None
    now = integration_facts(ctx, task)
    if now is None or now != held.get("facts"):
        return None
    return integration_refused(ctx, task, held.get("refused") or {})


def refusal_kept(refused):
    """What the plan keeps of `integrate-task.py`'s refusal `refused`: its
    kind, the tasks it names, how many paths and their digest - never the
    paths, nor the reason that spells them (`keep_words` keeps those)."""
    paths = [str(p) for p in refused.get("paths") or []]
    return {"kind": refused.get("kind"),
            "tasks": [str(t) for t in refused.get("tasks") or []],
            "pathCount": len(paths), WORDS_DIGEST: words_digest(paths)}


def integration_refused(ctx, task, kept, paths=None):
    """The integration-refused decision over `kept`, the refusal as the plan
    keeps it (`refusal_kept`), naming `paths` - else the ones kept off the plan
    for it (`words_or_not_kept`)."""
    if paths is None:
        paths = words_or_not_kept(
            ctx, plan_task(ctx, task), INTEGRATION_REFUSAL, kept.get(WORDS_DIGEST),
            "%s path(s)" % (kept.get("pathCount"),))
    named = paths if isinstance(paths, str) else ", ".join(paths) or "no path"
    tasks = ", ".join(kept.get("tasks") or [])
    return decision(ctx, "integration-refused", task, _clip(
        "%s, %s (tasks %s)" % (kept.get("kind"), named, tasks), 140),
        extra={STOP_BASIS: "%s, %s path(s) (tasks %s)" % (
            kept.get("kind"), kept.get("pathCount"), tasks)})


# What a member's integration and the questions around it leave on its start,
# each noted there (`note_mark`): the human's word on undeclared paths, the
# browser follow printed and the bytes it found, the verb's refusal with the
# facts it was read over, and the integration itself - whether it re-gates and
# the followers it widened - which a later start of the task reads as an
# integration to reopen (`integrated_before`).
UNDECLARED = "undeclared"
SHOT_FOLLOW = "shotFollow"
INTEGRATED = "integrated"


def integrated_before(task):
    """Whether an earlier start of `task` noted an integration
    (`INTEGRATED`): the phase tree may hold that start's bytes."""
    return any(_fr.start_marks(dict(task, startedAt=start), INTEGRATED)
               for start in set(note_starts(task)) - set([task.get("startedAt")]))


def note_starts(task):
    """The starts `task`'s mark notes name, in note order."""
    starts = []
    for note in task.get("notes") or []:
        text = note.get("text") if isinstance(note, dict) else None
        hit = _fr._MARK_NOTE_RE.match(text) if isinstance(text, str) else None
        if hit:
            starts.append(hit.group(2))
    return starts


def regate_held(ctx, task):
    """The re-gate on the phase tree an integrated member holds: its
    integration (`INTEGRATED`) re-gates, and its newest run is green and is not
    the run the integration found it standing on (`over`) - the member's own
    gate, measured in its tree. Asked of the run, not of the tree it names: a
    run of an empty gate records no tree."""
    integrated = task_mark(ctx, task, INTEGRATED)
    held = held_run(ctx, task, GATE_PASSED)
    if not isinstance(integrated, dict) or integrated.get("regate") is False \
            or held is None or held["runId"] == integrated.get("over"):
        return None
    return held


def integrate_member(ctx, phase, task):
    """Carry a wave member's tree into the phase tree once per start, and
    re-gate on the phase tree where the integration overlapped a sibling, cannot
    say whether it did, or widened the scope. A follower the integration
    reproduced is widened on its owner's basis; undeclared paths only a browser
    recipe writes are the orchestrator's follow, and on the next drive the paths
    whose bytes that run moved are widened - one it left unmoved makes the set
    the undeclared-change decision. None when the close may run, else the
    decision or the stop. Nothing is integrated from a tree a move's copy
    stands beside (`unsettled_stop`): what it holds is not yet known to be the
    work."""
    held = task_mark(ctx, task, INTEGRATED)
    if held is None:
        stop = unsettled_stop(ctx, task, member_tree(ctx, task["id"]))
        if stop is not None:
            return stop
        refusal = refused_integration(ctx, task)
        if refusal is not None:
            return refusal
        if integrated_before(plan_task(ctx, task)):
            reopen_integration(ctx, task["id"])
        word = task_mark(ctx, task, UNDECLARED) or {}
        followed = None if word else task_mark(ctx, task, SHOT_FOLLOW)
        if followed:
            stop = note_mark(ctx, task, SHOT_FOLLOW, False)
            if stop is not None:
                return stop
            word, stop = _after_shot_follow(ctx, task, followed)
            if stop is not None:
                return stop
        if word.get("answer") == "widen":
            stop = widen_task(ctx, task, word.get("paths") or [],
                              word.get("basis") or "widened by the integration answer")
            if stop is not None:
                return stop
        args = [ctx["manifest"], task["id"], "--project", ctx["project"], "--json"]
        # The verb applies its word to every undeclared path it finds, and an
        # answer given before the review was given for the paths the submit
        # named: it is passed only when the verb's own question is within them.
        early = word.get("asked") == STRAYS_ASKED
        if word.get("answer") and not early:
            args += ["--undeclared", word["answer"]]
        code, out, err, answer = _integrate_run(ctx, args)
        if early and code == INTEGRATE_DECIDE and isinstance(answer, dict) and set(
                (answer.get("decision") or {}).get("paths") or []) <= set(
                    word.get("paths") or []):
            code, out, err, answer = _integrate_run(
                ctx, args + ["--undeclared", word["answer"]])
        if not isinstance(answer, dict):
            return relay_refusal(ctx, "integrate-task.py", code, out + err)
        if code == INTEGRATE_DECIDE:
            asked = answer.get("decision") or {}
            paths = asked.get("paths") or []
            shots = [r for r in asked.get("browser") or [] if r.get("path") in paths]
            if shots and len(shots) == len(paths) and not word:
                # Bytes a browser wrote cannot be reproduced here: the recipe is
                # the orchestrator's to run in the member's tree. Nothing is
                # widened yet - the next drive reads which bytes that run moved.
                recipes = sorted(set(r["recipe"] for r in shots))
                stop = note_mark(ctx, task, SHOT_FOLLOW, _shot_follow(os.path.join(
                    ctx["gitRoot"], answer.get("tree") or ctx["gitRoot"]), paths, recipes))
                if stop is not None:
                    return stop
                return follow_said(ctx, task["id"], recipes, project_relative(
                    ctx, answer.get("tree") or ctx["gitRoot"]))
            return decision(ctx, "undeclared-change", task,
                            _clip(", ".join(paths), 120), extra={"paths": paths})
        if code == INTEGRATE_REFUSED:
            refused = answer.get("refused") or {}
            kept = refusal_kept(refused)
            paths = [str(p) for p in refused.get("paths") or []]
            # The journal is committed beside the plan: the row counts the
            # paths and names only the tasks, as the mark does.
            wave_row(ctx, TASK_INTEGRATION_REFUSED, "%s: integration refused "
                     "(%s): %d path(s)" % (task["id"], kept["kind"],
                                           kept["pathCount"]), {
                         "taskId": task["id"], "phaseId": ctx["phase"],
                         "mode": kept["kind"],
                         "changes": [{"id": t, "field": "task"}
                                     for t in kept["tasks"]]})
            # The facts are read after the row is written, so a journal the
            # records leave out cannot read as a fact the refusal moved.
            stop = note_mark(ctx, task, INTEGRATION_REFUSAL, {
                "refused": kept, "facts": integration_facts(ctx, task)})
            if stop is not None:
                return stop
            unkept = keep_words(ctx, plan_task(ctx, task), INTEGRATION_REFUSAL,
                                paths)
            if unkept:
                ctx["did"].append("%s: the refused paths are named now and not "
                                  "kept for a later next: %s" % (task["id"], unkept))
            # Decided over the refusal just given, never over the record read
            # back: facts that cannot be read would spend it and read as an
            # integration that may close.
            return integration_refused(ctx, task, kept, paths)
        if code != 0:
            return relay_refusal(ctx, "integrate-task.py", code, out + err)
        followers = [f for f in answer.get("followers") or [] if isinstance(f, dict)]
        stop = widen_task(ctx, task, [f["path"] for f in followers],
                          "written byte for byte at integration by %s" % ("; ".join(
                              "`%s` (%s)" % (f["recipe"], f["owner"]) for f in followers),))
        if stop is not None:
            return stop
        # A widened scope is a change to what the gate covered, so it re-gates.
        regate = True if word.get("answer") == "widen" or followers \
            else answer.get("regate")
        held = {"regate": regate, "followers": [f["path"] for f in followers],
                "over": newest_run_id(plan_task(ctx, task))}
        stop = note_mark(ctx, task, INTEGRATED, held)
        if stop is not None:
            return stop
        wave_row(ctx, TASK_INTEGRATED, "%s: %d path(s) integrated%s" % (
            task["id"], len(answer.get("paths") or []),
            "; overlaps %s" % (", ".join(answer.get("overlapWith") or []),)
            if answer.get("overlapWith") else ""), {
                "taskId": task["id"], "phaseId": ctx["phase"],
                "commit": answer.get("base"), "parent": answer.get("headBefore"),
                "mode": "regate %s" % ({True: "true", False: "false"}.get(
                    regate, "unknown"),),
                "changes": [{"id": p, "field": "path"}
                            for p in answer.get("paths") or []]})
        ctx["did"].append("integrated %s%s" % (task["id"], " (already)"
                                               if answer.get("already") else ""))
    if held.get("regate") is not False and stored_green(
            ctx, load_phase(ctx)[0], task, "regated") != _evio.STORED_HOLDS:
        said, measured = chosen_task_gate(ctx, phase, task,
                                          manifest=load_phase(ctx)[0])
        if said is not None:
            return said
        code, out, err = measured
        if code == 1:
            said = gate_red_lines(out + err)
            return decision(ctx, "gate-red", task, (
                "re-gate on the phase tree: %s" % (
                    said[0].strip() if said else "exit 1",))[:80],
                extra={"verdict": verdict_taken(ctx, out + err)})
        if code != 0:
            return relay_refusal(ctx, "run-test-gate.py", code, out + err)
        ctx["did"].append("re-gate %s green" % (task["id"],))
    return None


def _file_bytes(root, rel):
    """What `rel` holds under `root`, read the way taking the tree down would
    lose it: a link's target, a file's bytes; None when neither stands there."""
    path = os.path.join(root, *rel.split("/"))
    try:
        if os.path.islink(path):
            return ("link", os.readlink(path))
        with open(path, "rb") as fh:
            return fh.read()
    except OSError:
        return None


def tree_holds_only_integrated(ctx, tree, records=(), followers=()):
    """True when every path the tree's work changed holds the bytes the phase
    tree holds - none of that work would be lost with the tree; False when one
    differs; None when git could not say. The paths are those of the work
    commit `carry_commit` builds, so a file git status does not look at - one
    marked assume-unchanged, one force-added over an ignore rule - is compared
    too. A path under `records` is left out: those bytes are the phase tree's
    own committed records, put there by the refresh, and the phase tree's
    working copy of them moves on with every row it writes. So is a path in
    `followers`, one the integration took as a follower its owner's recipe
    writes: the phase tree's copy is that recipe's output over the phase tree -
    a sibling's change merged in moves it - so a member's copy differing from
    it is a stale render, not work the phase tree lacks. What a commit of the
    files cannot hold - a nested repository, a staged state - is
    `tree_undescribed`'s, which `remove_task_tree` asks beside this."""
    skip = set(followers or ())
    sha, _why = carry_commit(tree, records, "retire")
    if sha is None:
        return None
    code, out, _err = carry_git(tree, ["diff", "--name-only", "-z", "--no-renames",
                                       "--ignore-submodules=none", "%s^" % (sha,),
                                       sha])
    if code != 0:
        return None
    for rel in (_git_path(n) for n in out.split(b"\0") if n):
        if rel in skip or _invariants.is_record_path(rel, records):
            continue
        if _file_bytes(tree, rel) != _file_bytes(ctx["gitRoot"], rel):
            return False
    return True


# --- taking a task tree down: one remover, and it keeps the tree on any doubt -----
def _same_content(where, a, b):
    """True when commits `a` and `b` of `where` hold one tree, False when they
    do not, None when git could not say."""
    named = []
    for rev in (a, b):
        code, out, _err = carry_git(where, ["rev-parse", "--verify", "--quiet",
                                            "%s^{tree}" % (rev,)])
        if code != 0 or not out.strip():
            return None
        named.append(out.strip())
    return named[0] == named[1]


def _head_held(ctx, tree):
    """`(held, why)` - whether the commit `tree` stands on is one the phase
    head holds, so taking the tree down loses no commit made there."""
    code, out, err = carry_git(tree, ["rev-parse", "--verify", "HEAD"])
    at = out.decode("utf-8", "replace").strip() if code == 0 else ""
    if not at:
        return False, "git named no HEAD in it (%s)" % (err or "exit %d" % (code,),)
    head = git_head(ctx)
    if not head:
        return False, "git named no HEAD in %s to hold its commit" % (ctx["gitRoot"],)
    code, _out, err = carry_git(ctx["gitRoot"], ["merge-base", "--is-ancestor",
                                                 at, head])
    if code == 0:
        return True, ""
    if code == 1:
        return False, ("it stands on %s, a commit the phase head %s does not hold"
                       % (at[:12], head[:12]))
    return False, ("whether the phase head holds the commit it stands on could "
                   "not be read (%s)" % (err or "exit %d" % (code,),))


def remove_task_tree(ctx, tree, marker, records=(), followers=(), carried=None):
    """`(removed, why)` - THE ONE PLACE THE DRIVE FORCE-REMOVES A TASK TREE. It
    takes `tree` down only when nothing in it would be lost - True beside ''
    once it is gone - and on any doubt keeps it: False beside the reason, which
    the caller says on a did-line, and the drive goes on. A reading that failed
    is a doubt, never a clean tree: a kept tree costs disk, a removed one can
    cost the only copy of work.

    Asked in order, all before anything is touched:
    - no copy a move kept, and no tombstone of one, stands beside the tree
      (`_worktrees.tree_unsettled`): the copy lives in the tree's admin
      directory, which the removal deletes, and it may be the only record of
      the work;
    - the work commit `carry_commit` builds holds every file it looks at as the
      tree holds it;
    - `tree_undescribed`, the strict reading, names nothing that commit cannot
      hold: no submodule checked out, at whatever commit, no link directory
      holding a file, no repository of its own below the top, no staged state
      the work lacks, no submodule repository kept in the tree's own git
      directory;
    - what the work holds is carried - its tree is the tree of the commit
      `carried` names, the work a recut verified in the tree that replaced this
      one, or, for a recut tree a refused redo undoes, what its setup wrote
      (`undo_recut`) - or integrated: `tree_holds_only_integrated`, the record
      paths and `followers` aside;
    - the commit the tree stands on is one the phase head holds;
    - the tree's marker names `marker` - the task, or the key a tree a redo
      kept is recorded under - and this process does not stand inside it.
    IGNORED FILES ARE NOT ASKED AFTER AND GO WITH THE TREE: a removal deletes
    every file in it git is told to ignore, whatever wrote it."""
    if not os.path.isdir(tree):
        return False, "no directory stands at it"
    left = _worktrees.tree_unsettled(tree)
    if left["unsettled"] is not False:
        return False, _clip(left["why"], 600)
    sha, why = carry_commit(tree, records, marker)
    if sha is None:
        return False, "its work could not be read whole: %s" % (_clip(why, 300),)
    untold, why = tree_undescribed(tree, records, {"commit": sha}, strict=True)
    if untold is None:
        return False, "what it holds could not be read: %s" % (_clip(why, 300),)
    if untold:
        return False, _clip("; ".join(untold), 400)
    if not (carried and _same_content(tree, sha, carried) is True):
        clean = tree_holds_only_integrated(ctx, tree, records, followers)
        if clean is not True:
            return False, ("it holds bytes the phase tree lacks" if clean is False
                           else "whether the phase tree holds its bytes could "
                           "not be read")
    held, why = _head_held(ctx, tree)
    if not held:
        return False, why
    mine = _worktrees.read_provenance(tree, expect_task=str(marker))
    if mine.get("ours") is not True:
        # The basis opens with the marker's absolute path, so under a long temp
        # or project path its clip cuts off the task the marker names - the one
        # fact a reader of the kept line needs - and that goes before it.
        # Only a marker this plugin wrote names a task of its: another tool's
        # record keeps the plain wording, whatever taskId it carries.
        rec = mine.get("record") or {}
        named = (rec.get("taskId")
                 if rec.get("createdBy") == _worktrees.PROVENANCE_MARK else None)
        said = ("names %s, not %s" % (named, marker)
                if named and str(named) != str(marker)
                else "does not name %s" % (marker,))
        return False, "its marker %s (%s)" % (
            said, _clip(mine.get("basis") or "", 200))
    if _worktrees.within_tree(tree, os.getcwd()):
        return False, "this process stands inside it"
    code, _out, err = carry_git(ctx["gitRoot"], ["worktree", "remove", "--force",
                                                 tree])
    if code != 0:
        return False, "git worktree remove refused it (%s)" % (
            err or "exit %d" % (code,),)
    return True, ""


def retire_member(ctx, task):
    """Take down a closed member's tree, and each tree a redo of it set aside,
    through `remove_task_tree`, which keeps a tree on any doubt; a kept tree is
    named with why on a did-line and the drive goes on. A blocked member's tree
    is kept for whoever unblocks it. The tree is the one git lists with a
    marker naming the task (`member_tree`); `retired` keeps a tree removal
    refused from being offered again on every walk of the same wave. None."""
    wave = held_wave(ctx)
    if task["id"] in (wave.get("retired") or []):
        return None
    if task.get("status") not in _mio.TERMINAL:
        return None
    tree = member_tree(ctx, task["id"])
    held = _fr.start_mark(task, INTEGRATED) or {}
    followers = (held.get("followers") if isinstance(held, dict) else None) or ()
    records = wave.get("records") or ()
    if tree is None and not asides_of(ctx, task["id"]):
        return None
    put_wave(ctx, dict(wave, retired=list(wave.get("retired") or [])
                       + [task["id"]]), "%s retired from the wave" % (task["id"],))
    if tree is not None:
        removed, why = remove_task_tree(ctx, tree, task["id"], records, followers)
        if removed:
            ctx["did"].append("tree of %s removed" % (task["id"],))
        else:
            ctx["did"].append("tree of %s kept at %s (%s)" % (task["id"], tree, why))
    retire_asides(ctx, task["id"], records, followers)
    return None


# A tree a redo set aside - kept where it stands (`keep_old_tree`) - carries a
# marker naming a key built from the task it came from rather than the task, so
# `task-add` never adopts it as the task's tree, and git's list read with the
# markers (`marked_trees`) finds it under that key. Status offers a forced
# remover to this shape alone, and holds its own copy of it (audit-status.py
# `_ASIDE_KEY_RE`, which `kt9c` pins to this one).
ASIDE_KEY = "%s set aside %d"
_ASIDE_KEY_RE = re.compile(r"^(.+) set aside (\d+)$")


def asides_of(ctx, task_id):
    """`[(key, path)]` - the trees a redo of `task_id` set aside, by key, as
    the markers of the trees git lists name them (`marked_trees`)."""
    found = []
    for key, entry in sorted(marked_trees(ctx).items()):
        hit = _ASIDE_KEY_RE.match(key)
        if hit and hit.group(1) == str(task_id):
            found.append((key, entry["path"]))
    return found


def _aside_counts(ctx, task_id):
    """`(counts, why)` - the n of every key a redo of `task_id` keeps a tree
    under: the key the marker of each tree git lists, whose directory stands,
    carries, whatever phase it names - the key `task-add` reads. None beside
    the reason when git could not list its worktrees."""
    listed = _worktrees.list_worktrees(ctx["gitRoot"])
    if listed.get("error"):
        return None, "git could not list its worktrees (%s)" % (listed["error"],)
    keys = []
    for row in listed.get("trees") or []:
        path = row.get("path")
        if path and os.path.isdir(path):
            keys.append(str((_worktrees.read_provenance(path).get("record") or {})
                            .get("taskId") or ""))
    counts = []
    for key in keys:
        hit = _ASIDE_KEY_RE.match(key)
        if hit and hit.group(1) == str(task_id):
            counts.append(int(hit.group(2)))
    return counts, ""


def retire_asides(ctx, task_id, records=(), followers=()):
    """Offer each tree a redo of `task_id` set aside to `remove_task_tree` once
    the task is closed, and name each on a did-line, removed or kept."""
    for key, path in asides_of(ctx, task_id):
        removed, why = remove_task_tree(ctx, path, key, records, followers)
        if removed:
            ctx["did"].append("set-aside tree of %s removed from %s" % (task_id, path))
        else:
            ctx["did"].append("set-aside tree of %s kept at %s (%s)"
                              % (task_id, path, why))


# --- a redo keeps the old tree where it stands ------------------------------------
# A redo moves no tree. The old tree stays at its own path with git's record of
# it untouched, and only its marker is rewritten, to the key it is kept under
# (`ASIDE_KEY`), so `task-add` - which adopts a tree by its marker - never takes
# it for the task's again, and git's list read with the markers names it under
# that key from the moment the marker is written. The recut tree is cut at a
# fresh path beside it (`recut_path`), and its marker names the task. Where the
# task's first tree was cut and the highest redo that cut beside it are read off
# the kept trees' own paths: a redo keeps the tree it replaces before it cuts.
_RECUT_SUFFIX_RE = re.compile(r"^(.*)\.redo-(\d+)$")


def _recut_origin(path):
    """`(origin, n)` - the path a task's first tree was cut at, and the redo
    that cut `path`: `<origin>.redo-<n>` is the tree the n-th redo cut, and a
    path without that suffix is the first tree itself, n 0."""
    hit = _RECUT_SUFFIX_RE.match(path or "")
    return (hit.group(1), int(hit.group(2))) if hit else (path, 0)


def recut_path(ctx, task_id):
    """Where a recut of `task_id` is cut, or None while no redo of it has kept
    a tree, when its tree goes where `tree_path` or `task-add` puts it.

    The n-th redo cuts at `<origin>.redo-<n>`, beside the task's first tree
    `<origin>`: the first redo at `.redo-1`, a second at `.redo-2`, a third at
    `.redo-3`. Both are read off the trees a redo of it keeps (`asides_of`):
    a redo keeps the tree it replaces before it cuts, so the newest kept tree
    is the highest cut, whatever older ones were taken down since. n is one
    past it, and then past every path a directory or git's record of a
    worktree still holds, so no path either holds is cut at, whoever left it
    there; a record git keeps that its listing could not name is refused by
    `git worktree add` itself."""
    kept = [p for _key, p in asides_of(ctx, task_id) if isinstance(p, str)]
    if not kept:
        return None
    origin = _recut_origin(kept[0])[0]
    cut = [n for at, n in (_recut_origin(p) for p in kept) if at == origin]
    n = max([0] + cut) + 1
    listed = _worktrees.list_worktrees(ctx["gitRoot"])["trees"]
    taken = set(os.path.realpath(r["path"]) for r in listed if r.get("path"))
    while os.path.lexists("%s.redo-%d" % (origin, n)) \
            or os.path.realpath("%s.redo-%d" % (origin, n)) in taken:
        n += 1
    return "%s.redo-%d" % (origin, n)


def record_kept(ctx, task_id):
    """Once the old tree's marker names its kept key, the wave holds no tree
    of `task_id` and the next tree it cuts for the task is cut at the phase
    HEAD, beside the kept one."""
    wave = held_wave(ctx)
    put_wave(ctx, dict(wave, held=[t for t in wave.get("held") or [] if t != task_id],
                       base=git_head(ctx) or wave.get("base")),
             "the kept tree of %s let go by the wave" % (task_id,))


def keep_old_tree(ctx, task_id):
    """`(kept, None)` - the member's tree left where it stands and recorded as
    kept, `kept` being {"key", "path"}, so a recut tree is cut beside it and
    nothing the old one holds is lost - or `(None, stop)`, nothing changed.

    Nothing is moved: git's record of the tree, its index, its submodule
    repositories and every file in it stay as they are. One write makes it
    kept: the marker rewritten to the entry's key - whole or not at all,
    `_worktrees.write_record` - which every reader of the trees reads
    (`marked_trees`, `task-add`); the wave then stops holding the task's tree
    (`record_kept`), and a run that dies before that holds a task whose tree
    git no longer names, which the next step cuts again beside the kept one.

    The key's n is one past the highest any kept tree of the task is known by
    (`_aside_counts`): the markers on disk, so no key a kept tree's marker
    still names is handed out again."""
    tree = member_tree(ctx, task_id)
    if not tree or not os.path.isdir(tree):
        return None, _stopped(ctx, paths_last(
            "the tree of %s is not where it is recorded, so there is none to keep; "
            "nothing was recut" % (task_id,),
            [("recorded at", shown_tree(tree) or "no path recorded")]))
    held = _worktrees.read_provenance(tree, expect_task=str(task_id))
    if held.get("ours") is not True:
        return None, _stopped(ctx, paths_last(
            "the tree of %s could not be kept; nothing was recut" % (task_id,),
            [("why", held.get("basis") or "its marker could not be read"),
             ("tree", shown_tree(tree))]))
    counts, why = _aside_counts(ctx, task_id)
    if counts is None:
        return None, _stopped(ctx, paths_last(
            "the tree of %s could not be kept, since no key could be chosen that "
            "no kept tree's marker carries; nothing was recut" % (task_id,),
            [("why", why), ("tree", shown_tree(tree))]))
    key = ASIDE_KEY % (task_id, max([0] + counts) + 1)
    # From here the member's bytes are the drive's to move - recut at the head,
    # its work merged in by the redo or, when the redo stopped part way, by
    # hand - so the re-binding of the writer's record is owed (`rebind_owed`),
    # noted before the marker moves so that a note refused changes nothing.
    stop = note_mark(ctx, {"id": task_id}, REBIND_OWED,
                     git_head(ctx) or held_wave(ctx).get("base"))
    if stop is not None:
        return None, stop
    _path, why = _worktrees.write_record(tree, dict(held["record"], taskId=key,
                                                    setAsideFrom=str(task_id)))
    if why:
        # Nothing was moved, so nothing is owed: the note is taken back, and
        # one that cannot be is said beside the refusal.
        unnoted = note_mark(ctx, {"id": task_id}, REBIND_OWED, False)
        return None, _stopped(ctx, paths_last(
            "the tree of %s could not be kept: its marker could not name %r; the "
            "tree and its marker are as they were, and nothing was recut"
            % (task_id, key), [("why", why), ("tree", shown_tree(tree))] + (
                [("owed re-binding left noted", unnoted[1])] if unnoted else [])))
    record_kept(ctx, task_id)
    return {"key": key, "path": tree}, None


def tree_work(tree, records, task_id):
    """`(work, why)` - what the tree changed against its base, untracked files
    included and the record paths left out, read the way `carry_commit` reads
    it, so nothing in the tree - its index included - is touched before the
    redo knows it can apply. `work` is {"base", "commit", "paths", "patch"}:
    `base` the commit under the work (the tree's HEAD), the patch binary and
    full-index, so a three-way apply finds each preimage; None beside the
    reason git could not say. Whether that commit is the whole of the tree is
    `tree_undescribed`'s question, not this one's."""
    sha, why = carry_commit(tree, records, task_id)
    if sha is None:
        return None, why
    span = ["%s^" % (sha,), sha]
    code, base, err = carry_git(tree, ["rev-parse", "--verify", span[0]])
    if code != 0:
        return None, err or "git named no base under the work"
    paths, why = _changed_between(tree, span[0], sha)
    if paths is None:
        return None, why
    code, patch, err = carry_git(tree, ["diff", "--binary", "--full-index",
                                        "--no-renames", "--ignore-submodules=none"]
                                 + span)
    if code != 0:
        return None, err or "git diff exited %d" % (code,)
    return {"base": base.decode("utf-8").strip(), "commit": sha, "paths": paths,
            "patch": patch}, ""


# Git's mode for a link to a nested repository: the record holds the nested
# commit's name, not its files, and taking the tree down deletes the objects.
GITLINK_MODE = b"160000"


def _git_path(raw):
    """A path git printed, as a str naming the same bytes: decoded the way the
    interpreter decodes a file name, so the str opens the file git named and
    `os.fsencode` gives the bytes back. Where that decoding refuses the bytes -
    on Windows, a name that is not UTF-8 - each byte that is not UTF-8 is kept
    as an escape instead of becoming a replacement character, so two such
    names stay two. No command line carries that escape back to git as the
    byte (a Windows one is UTF-16), so such a path is compared here, never
    handed back as a pathspec (`_literal_matches`)."""
    try:
        return os.fsdecode(raw)
    except UnicodeDecodeError:
        return raw.decode("utf-8", "surrogateescape")


def _shown(path):
    """`path` as a person reads it: bytes that are not UTF-8 shown as
    replacement characters, which only a message may carry."""
    return path.encode("utf-8", "surrogateescape").decode("utf-8", "replace")


def _literal_matches(names, paths):
    """Those of `names` a `:(literal)` pathspec of one of `paths` matches: the
    same path, or one below it as a directory. Matched here, never handed to
    git as pathspecs: an argument reaches git as the bytes its command line
    carries, and a Windows command line is UTF-16 that Git for Windows turns
    into UTF-8, so a path whose bytes are not UTF-8 has no spelling there - its
    pathspec matches nothing, and the path would read as unchanged."""
    wanted = set(paths)
    return [n for n in names
            if any("/".join(n.split("/")[:at]) in wanted
                   for at in range(1, n.count("/") + 2))]


def _changed_between(where, a, b, paths=None):
    """`(paths, why)` - the paths that differ between commits `a` and `b`,
    narrowed to `paths` when given (`_literal_matches`), renames read as a
    delete and an add, a link to a nested repository listed whatever git is
    told to ignore; None beside the reason git could not say."""
    code, out, err = carry_git(where, ["diff", "--name-only", "-z", "--no-renames",
                                       "--ignore-submodules=none", a, b])
    if code != 0:
        return None, err or "git diff exited %d" % (code,)
    names = sorted(_git_path(n) for n in out.split(b"\0") if n)
    return (_literal_matches(names, paths) if paths else names), ""


def recut_conflicts(ctx, patch, head):
    """`(paths, why)` - the paths a three-way apply of `patch` at `head` - a
    commit, or a tree object - leaves unmerged, [] when it applies, asked in a
    scratch index so no tree, index or ref is touched; None beside the reason
    the check could not be made. Asked at the phase head this answers for the
    head alone: the recut tree is the head put through `executor.worktreeSetup`,
    which may rewrite what it checked out, so `apply_in_recut` asks again in
    that tree."""
    scratch = tempfile.mkdtemp(prefix="audit-recut-")
    try:
        env = dict(os.environ, GIT_INDEX_FILE=os.path.join(scratch, "index"))
        code, _out, err = carry_git(ctx["gitRoot"], ["read-tree", head], env)
        if code != 0:
            return None, err or "git read-tree exited %d" % (code,)
        code, _out, err = carry_git(ctx["gitRoot"], [
            "apply", "--cached", "--3way", "--whitespace=nowarn"], env, stdin=patch)
        if code == 0:
            return [], ""
        said, listed, _e = carry_git(ctx["gitRoot"], ["ls-files", "-u", "-z"], env)
        unmerged = sorted(set(item.split(b"\t", 1)[1].decode("utf-8", "replace")
                              for item in listed.split(b"\0") if b"\t" in item))
        if said != 0 or not unmerged:
            return None, err or "git apply exited %d" % (code,)
        return unmerged, ""
    finally:
        shutil.rmtree(scratch, ignore_errors=True)


def apply_in_recut(ctx, tree, patch):
    """'' once `patch` is applied three-way in `tree`, the recut tree as its
    setup left it; else why not, with nothing of the patch written there.

    The conflict check runs first, over the tree's own index (`recut_conflicts`
    at the tree object `git write-tree` makes of it), because a three-way apply
    that conflicts writes its markers and unmerged entries into the tree, and
    `remove_task_tree` keeps a tree holding an unmerged path. Past it, the apply
    refuses before it writes anything - git applies a patch whole or not at all
    - a file the setup left differing from its index among them."""
    code, out, err = carry_git(tree, ["write-tree"], env=_own_index_env())
    if code != 0:
        return "its index could not be read as a tree (%s)" % (
            err or "git write-tree exited %d" % (code,),)
    conflicts, why = recut_conflicts(ctx, patch, out.decode("ascii", "replace")
                                     .strip())
    if conflicts is None:
        return "whether the work applies there could not be checked (%s)" % (why,)
    if conflicts:
        return "it conflicts there in %s" % (", ".join(conflicts),)
    code, _out, err = carry_git(tree, ["apply", "--3way", "--whitespace=nowarn"],
                                stdin=patch)
    return "" if code == 0 else (err or "git apply exited %d" % (code,))


def undo_recut(ctx, task_id, before, old, marked, new, records):
    """'' once a redo whose work its recut tree refused is undone: `new` taken
    down and the old tree the task's again, its marker `marked` and the wave
    `before` as they stood before `keep_old_tree` - else why it stopped,
    the redo's kept patch then naming the work as after any step that failed
    once the old tree was kept.

    `new` goes through `remove_task_tree`, the one remover, with what the tree
    holds now as `carried`: it was cut by this call under the phase lock, and
    holds nothing but what `executor.worktreeSetup` wrote into it - the setup
    writes it again in the next tree cut - since `apply_in_recut` wrote nothing
    of the work. The wave is put back before the marker: a run that dies
    between them leaves the old tree's marker naming the kept key, so git's
    list read with the markers names no tree of the task, and the next step
    cuts one beside the kept tree, as after a keeping that died half way."""
    if not isinstance(marked, dict):
        return "the marker of the old tree at %s was not read before it was kept" % (
            old["path"],)
    left, why = carry_commit(new, records, task_id)
    if left is None:
        return "what the recut tree at %s holds could not be read (%s)" % (new, why)
    removed, why = remove_task_tree(ctx, new, task_id, records, carried=left)
    if not removed:
        return "the recut tree at %s was kept (%s)" % (new, why)
    put_wave(ctx, before, "the wave as it stood before the redo of %s" % (task_id,))
    _path, why = _worktrees.write_record(old["path"], marked)
    if why:
        return "the marker of the old tree at %s could not name %s again (%s)" % (
            old["path"], task_id, why)
    # The bytes are where they were, so the re-binding the keeping noted is
    # no longer owed.
    unnoted = note_mark(ctx, {"id": task_id}, REBIND_OWED, False)
    if unnoted is not None:
        return "the re-binding the keeping noted could not be taken back (%s)" % (
            unnoted[1],)
    ctx["did"].append("recut tree of %s at %s taken down; its tree at %s is its "
                      "own again" % (task_id, new, old["path"]))
    return ""


def carry_beside_work(ctx, task_id, records, work, carry):
    """`(lost, newer, why)` - the work read from the tree against the filed
    carry ref `carry`: `lost` the paths the carry holds as work and the tree's
    work does not (a recut from the tree would drop them), `newer` those both
    hold with other bytes (the tree moved on since the filing; its bytes are
    the ones carried). `why` is set, both None, when git could not compare."""
    held, why = _changed_between(ctx["gitRoot"], "%s^" % (carry,), carry)
    if held is None:
        return None, None, why
    held = [p for p in held if not _invariants.is_record_path(p, records)]
    lost = [p for p in held if p not in work["paths"]]
    both = [p for p in held if p in work["paths"]]
    newer, why = _changed_between(ctx["gitRoot"], carry, work["commit"], both) \
        if both else ([], "")
    if newer is None:
        return None, None, why
    return lost, newer, ""


def recut_wrong(ctx, tree, task_id, records, work, moved):
    """The carried paths the recut `tree` does not hold as the work did, each
    named; [] when it holds them. A path the head did not move reads byte for
    byte as the work commit holds it - both sides read through `carry_commit`,
    one reading; a path the head moved is the three-way merge's, which git
    applied without a conflict."""
    now, why = carry_commit(tree, records, task_id)
    if now is None:
        return ["the recut tree could not be read (%s)" % (why,)]
    still = [p for p in work["paths"] if p not in moved]
    wrong, why = _changed_between(tree, work["commit"], now, still) if still \
        else ([], "")
    if wrong is None:
        return ["the recut tree could not be compared with the work (%s)" % (why,)]
    return wrong


# --- a filed member's work, carried in a ref -----------------------------------
# A wave member's bytes live in its tree until the drive integrates them. A hand
# off that moves machines takes the records and not the tree, so the plan reads
# "filed" while the work is gone. The filing therefore leaves the work in a ref
# of the repository (objects are shared with the trees) and pushes it to the
# remote, and the next tree cut for a member whose return is filed starts from it.
CARRY_NS = "refs/audit/carry/"
CARRY_REMOTE = "origin"
CARRY_IDENT = {"GIT_AUTHOR_NAME": "audit-carry", "GIT_COMMITTER_NAME": "audit-carry",
               "GIT_AUTHOR_EMAIL": "audit-carry@localhost",
               "GIT_COMMITTER_EMAIL": "audit-carry@localhost"}


def carry_ref(task_id):
    """The ref holding a task's carried work."""
    safe = re.sub(r"[^A-Za-z0-9._-]", "-", str(task_id)).strip(".-") or "task"
    return CARRY_NS + safe


def carry_git(where, argv, env=None, stdin=None):
    """`(code, stdout_bytes, stderr_text)` of one git call in `where`; code 127
    and the exception's name when git could not be started."""
    try:
        done = subprocess.run(["git", "-C", where] + list(argv), input=stdin,
                              env=env, capture_output=True, timeout=120)
    except (OSError, subprocess.SubprocessError) as exc:
        return 127, b"", exc.__class__.__name__
    return done.returncode, done.stdout, _clip(
        done.stderr.decode("utf-8", "replace").strip(), 120)


def _own_index_env():
    """The environment a git call reads the tree's own index under: the
    caller's, less any `GIT_INDEX_FILE` that would name another one."""
    return dict((k, v) for k, v in os.environ.items() if k != "GIT_INDEX_FILE")


def _index_flags(tree):
    """`(flags, why)` - {path: (skip_worktree, assume_unchanged)} for every
    entry of `tree`'s own index carrying either flag, read off `ls-files -v`
    (`S`/`s` skip-worktree, a lower-case tag assume-unchanged); None beside why
    when git could not say."""
    code, out, err = carry_git(tree, ["ls-files", "-v", "-z"], _own_index_env())
    if code != 0:
        return None, err or "git ls-files exited %d" % (code,)
    flags = {}
    for item in out.split(b"\0"):
        tag = item[:1].decode("ascii", "replace")
        if len(item) > 2 and (tag in "Ss" or tag.islower()):
            flags[_git_path(item[2:])] = (tag in "Ss", tag.islower())
    return flags, ""


def _seed_from_index(tree, env, not_checked_out):
    """Copy the stage, mode and object of every entry of `tree`'s own index into
    the scratch index `env` names, then mark skip-worktree there each path of
    `not_checked_out`, reading the tree's index and writing none of it. '' once
    seeded, else why.

    A file staged with `add -f` over an ignore rule is an entry there and
    nowhere else: `add -A` keeps an entry it finds and never adds an ignored
    file, so a scratch index seeded from HEAD loses exactly the files the agent
    forced in. The entries' flags are not copied, but for one: assume-unchanged,
    and skip-worktree on a file that is on disk, tell git not to look at the
    file, and the carry must look, because the file is what taking the tree
    down deletes; a skip-worktree entry whose file is absent is a file the tree
    does not check out, which `add -A` would otherwise read as deleted, so that
    flag is copied - `not_checked_out` is those paths. An intent-to-add entry
    is seeded as an empty file, which `add -A` replaces with the file's bytes
    or drops with the file."""
    code, entries, err = carry_git(tree, ["ls-files", "-s", "-z"], _own_index_env())
    if code != 0:
        return err or "git ls-files exited %d" % (code,)
    code, _out, err = carry_git(tree, ["update-index", "-z", "--index-info"], env,
                                stdin=entries)
    if code != 0:
        return err or "git update-index exited %d" % (code,)
    if not not_checked_out:
        return ""
    code, _out, err = carry_git(tree, ["update-index", "-z", "--skip-worktree",
                                       "--stdin"], env,
                                stdin=b"".join(os.fsencode(p) + b"\0"
                                               for p in not_checked_out))
    return "" if code == 0 else err or "git update-index exited %d" % (code,)


def tree_changed(tree):
    """`(paths, why)` - every path `git status` lists in `tree`: the tree's own
    index against HEAD, its files against that index, untracked files, ignored
    ones left out unless the index holds them, and a submodule whatever git is
    told to ignore of it. Asked without the optional index refresh, so the
    tree's index is not written. None beside why when git could not say."""
    code, out, err = carry_git(tree, ["--no-optional-locks", "status", "--porcelain",
                                      "-z", "--untracked-files=all", "--no-renames",
                                      "--ignore-submodules=none"],
                               _own_index_env())
    if code != 0:
        return None, err or "git status exited %d" % (code,)
    return sorted(set(_git_path(item[3:])
                      for item in out.split(b"\0") if item[3:])), ""


def _unheld(tree, env, paths):
    """`(paths, left, why)` - those of `paths` the scratch index `env` names does
    not hold as `tree`'s files do: a path it holds with other bytes, or lacks
    while the file stands and git does not ignore it. A path both lack - staged,
    then deleted - is held, and so is an ignored file the scratch index lacks:
    git ignores it on disk, and the index's own record of it is
    `tree_undescribed`'s to compare. A submodule checked out at the commit the
    scratch index records is held whatever its checkout holds besides - an
    edit, an untracked build file: those are the submodule's own changes, not
    the task's work, and are `left`, so the caller can say they stay in the
    tree; one checked out at another commit is not held. None, None beside why
    when git could not compare. Each listing is of the whole tree, narrowed to
    `paths` by `_literal_matches`."""
    if not paths:
        return [], [], ""
    seen = []
    for argv in (["diff", "--name-only", "-z", "--no-renames",
                  "--ignore-submodules=dirty"],
                 ["diff", "--name-only", "-z", "--no-renames",
                  "--ignore-submodules=none"],
                 ["ls-files", "-o", "--exclude-standard", "-z"]):
        code, out, err = carry_git(tree, argv, env)
        if code != 0:
            return None, None, err or "git %s exited %d" % (argv[0], code)
        seen.append(set(_literal_matches(
            [_git_path(n) for n in out.split(b"\0") if n], paths)))
    found = seen[0] | seen[2]
    return sorted(found), sorted((seen[1] - seen[0]) - found), ""


def carry_commit(tree, records, task_id):
    """`(sha, why)` - a commit on HEAD of `tree` holding everything the tree
    changed, untracked files included and the record paths left out (those are
    the phase tree's own, put there by the refresh). Built in a scratch index
    seeded from the tree's own (`_seed_from_index`), so the tree's index, HEAD
    and files are untouched; `sha` is None beside the reason git could not say.

    THE COMMIT IS CHECKED AGAINST THE TREE, NOT TRUSTED: before it is written,
    every path `tree_changed` lists, and every path the tree's index flags so
    that git status does not look at its file, the record paths aside, must
    read in the scratch index as the tree's file holds it. One that does not is
    work this commit would leave behind, and every caller of this function -
    the filing's carry, the redo's read of the work, its check of the recut
    tree - treats the commit as the whole of the files; so it is no commit at
    all, and `why` names the paths. What the files cannot show - a staged state,
    a nested repository - is `tree_undescribed`'s, asked before a recut and
    before any removal.

    A SUBMODULE'S OWN CHANGES ARE NOT THE TASK'S WORK: a checkout standing at
    the commit its link records is held whatever it holds besides (`_unheld`),
    so build output inside a submodule never stops the filing's carry. The
    commit is written then, and `why` - '' otherwise - says which submodules
    kept changes of their own in the tree; a caller that reads `why` only when
    `sha` is None loses nothing by it."""
    scratch = tempfile.mkdtemp(prefix="audit-carry-")
    try:
        env = dict(os.environ, GIT_INDEX_FILE=os.path.join(scratch, "index"),
                   **CARRY_IDENT)
        flags, why = _index_flags(tree)
        if flags is None:
            return None, why
        not_out = sorted(p for p, (skip, _assumed) in flags.items()
                         if skip and not os.path.lexists(os.path.join(tree, p)))
        why = _seed_from_index(tree, env, not_out)
        if why:
            return None, why
        code, _out, err = carry_git(tree, ["add", "-A"], env)
        if code != 0:
            return None, err or "git add exited %d" % (code,)
        code, out, err = carry_git(tree, ["diff", "--cached", "--name-only", "-z",
                                          "--ignore-submodules=none", "HEAD"], env)
        if code != 0:
            return None, err or "git diff exited %d" % (code,)
        names = [_git_path(n) for n in out.split(b"\0") if n]
        records_in = [n for n in names if _invariants.is_record_path(n, records)]
        for at in range(0, len(records_in), 100):
            code, _out, err = carry_git(tree, ["reset", "-q", "HEAD", "--"]
                                        + records_in[at:at + 100], env)
            if code != 0:
                return None, err or "git reset exited %d" % (code,)
        changed, why = tree_changed(tree)
        if changed is None:
            return None, why
        looked = sorted(set(changed) | (set(flags) - set(not_out)))
        unheld, left, why = _unheld(tree, env, [
            p for p in looked if not _invariants.is_record_path(p, records)])
        if unheld is None:
            return None, why
        if unheld:
            return None, ("git lists %s as changed in %s and a commit of its work "
                          "would not hold %s as the tree does"
                          % (_clip(", ".join(_shown(p) for p in unheld), 200), tree,
                             "it" if len(unheld) == 1 else "them"))
        code, out, err = carry_git(tree, ["write-tree"], env)
        if code != 0:
            return None, err or "git write-tree exited %d" % (code,)
        code, head, err = carry_git(tree, ["rev-parse", "HEAD"], env)
        if code != 0:
            return None, err or "git named no HEAD"
        code, out2, err = carry_git(tree, [
            "commit-tree", out.decode("utf-8").strip(), "-p",
            head.decode("utf-8").strip(), "-m", "work of %s" % (task_id,)], env)
        if code != 0:
            return None, err or "git commit-tree exited %d" % (code,)
        return out2.decode("utf-8").strip(), (
            "the changes inside submodule %s are that submodule's own, not the "
            "task's work, and were left in %s" % (
                _clip(", ".join(_shown(p) for p in left), 200), tree)
            if left else "")
    finally:
        shutil.rmtree(scratch, ignore_errors=True)


def _link_checkout(tree, rel, recorded, strict):
    """What the directory of the link `rel` holds that a commit of `tree` does
    not, as a finding; '' when nothing. A checkout - a `.git` there - standing
    at another commit than `recorded` holds a commit the link does not name,
    and one whose HEAD git cannot name is a doubt, both in either reading; one
    standing at `recorded` holds only its own changes, which the strict reading
    names because the tree's removal deletes them. A link never checked out
    holds nothing - unless, strictly read, files stand in its directory."""
    path = os.path.join(tree, *rel.split("/"))
    if os.path.lexists(os.path.join(path, ".git")):
        code, out, err = carry_git(path, ["rev-parse", "--verify", "HEAD"],
                                   _own_index_env())
        at = out.decode("utf-8", "replace").strip() if code == 0 else ""
        if not at:
            return "%s is a submodule whose checkout git could not read (%s)" % (
                _shown(rel), err or "exit %d" % (code,))
        if at != recorded:
            return ("%s is a submodule checked out at %s, a commit its link does "
                    "not record" % (_shown(rel), at[:12]))
        return ("%s is a submodule checked out in the tree, whose own changes go "
                "with the tree" % (_shown(rel),)) if strict else ""
    if not strict:
        return ""
    try:
        held = os.listdir(path)
    except FileNotFoundError:
        held = []
    except OSError as exc:
        return "%s could not be read (%s)" % (_shown(rel), exc)
    return ("%s is a link whose directory holds files no commit records"
            % (_shown(rel),)) if held else ""


def tree_undescribed(tree, records, work, strict=True):
    """`(what, why)` - what in `tree` the work commit `work["commit"]` and the
    tree's own index do not describe between them, each named; [] when they
    describe the tree whole. None beside why when it could not be read.
    IGNORED FILES ARE NOT PART OF WHAT IT DESCRIBES: git leaves a file it
    ignores out of the work, and nothing here asks after one - a tree taken
    down deletes every ignored file in it, whatever wrote it: a setup's
    install, a build's output, or a file an agent left under an ignore rule.

    Read off git's own records and the disk rather than off a listing a setting
    can narrow, so `submodule.<name>.ignore`, `diff.ignoreSubmodules` and the
    ignore rules hide nothing. `strict` is the reading a removal follows
    (`remove_task_tree`): everything taking the tree down would delete. The
    redo asks it with `strict` false, since it keeps the old tree where it
    stands rather than taking it down: there the question is only what a recut
    cannot carry, and what is left stays in the kept tree.

    - A link to a nested repository - mode 160000 in the tree's index, at its
      HEAD or in the work - whose commit differs between them, or whose
      checkout stands at another commit, is named in either reading: no commit
      of this repository carries that commit. One that is the same throughout
      and never checked out holds nothing, and is not named. Strictly, a
      checkout standing at the recorded commit is named as well, as is a
      repository the tree's own git directory keeps under `modules`, since the
      tree's removal deletes both.
    - A `.git` anywhere else below the tree's top is a repository whose objects
      live in the tree, named in either reading.
    - A path the index stages against HEAD and also holds otherwise than the
      work does is a staged state the files do not show - a deletion of a file
      still on disk, an edit whose file was put back - named strictly. The
      lenient reading leaves out the one the disk has moved past since: a path
      the work also changes against HEAD, as after the integrator's `add -A`
      and a human's edit, where the file is the work. An unmerged path is named
      in either reading. A path staged as the work holds it is carried, an
      intent-to-add entry stages nothing, and the record paths are the
      phase's, refreshed into the new tree, and are left out."""
    found = []
    held = []
    for argv, env, at in ((["ls-files", "-s", "-z"], _own_index_env(), 1),
                          (["ls-tree", "-r", "-z", "--full-tree", "HEAD"], None, 2),
                          (["ls-tree", "-r", "-z", "--full-tree", work["commit"]],
                           None, 2)):
        code, out, err = carry_git(tree, argv, env)
        if code != 0:
            return None, err or "git %s exited %d" % (argv[0], code)
        links = {}
        for item in out.split(b"\0"):
            if b"\t" not in item:
                continue
            head, name = item.split(b"\t", 1)
            fields = head.split(b" ")
            if fields[0] == GITLINK_MODE and len(fields) > at:
                links[_git_path(name)] = fields[at].decode("ascii", "replace")
        held.append(links)
    linked = sorted(set(held[0]) | set(held[1]) | set(held[2]))
    for rel in linked:
        shas = set(listed.get(rel) for listed in held)
        if len(shas) > 1:
            found.append("%s is a link to a nested repository whose commit the "
                         "work moves" % (_shown(rel),))
            continue
        what = _link_checkout(tree, rel, shas.pop(), strict)
        if what:
            found.append(what)
    if strict:
        admin = _worktrees.admin_dir(tree)
        if not admin:
            return None, "git would not name the git directory of %s" % (tree,)
        modules = os.path.join(admin, "modules")
        if os.path.isdir(modules) and os.listdir(modules):
            found.append("its git directory keeps submodule repositories at %s"
                         % (modules,))
    nested, why = _nested_repositories(tree)
    if nested is None:
        return None, why
    found.extend("%s holds a repository of its own" % (_shown(p),)
                 for p in nested if p not in linked)
    staged = []
    for against in ("HEAD", work["commit"]):
        code, out, err = carry_git(tree, [
            "diff-index", "--cached", "--name-only", "-z", "--no-renames",
            "--ita-invisible-in-index", "--ignore-submodules=none", against],
            _own_index_env())
        if code != 0:
            return None, err or "git diff-index exited %d" % (code,)
        staged.append(set(_git_path(n) for n in out.split(b"\0") if n))
    code, out, err = carry_git(tree, ["ls-files", "-u", "-z"], _own_index_env())
    if code != 0:
        return None, err or "git ls-files exited %d" % (code,)
    unmerged = set(_git_path(item.split(b"\t", 1)[1])
                   for item in out.split(b"\0") if b"\t" in item)
    passed = set()
    if not strict:
        moved, why = _changed_between(tree, "HEAD", work["commit"])
        if moved is None:
            return None, why
        passed = set(moved)
    found.extend("%s is unmerged in the tree's index" % (_shown(p),)
                 for p in sorted(unmerged)
                 if not _invariants.is_record_path(p, records))
    found.extend("%s is staged in the tree's index as neither its base nor the "
                 "work holds it" % (_shown(p),)
                 for p in sorted((staged[0] & staged[1]) - passed - unmerged)
                 if not _invariants.is_record_path(p, records))
    return found, ""


def _nested_repositories(tree):
    """`(dirs, why)` - each directory below `tree`'s top holding a `.git` of its
    own - a nested repository, a submodule's checkout - '/'-joined from the top,
    the tree's own `.git` aside. Walked on disk, links not followed, so no git
    setting or ignore rule hides one; None beside why when a directory could
    not be read, since an unread directory may hold one."""
    failed = []
    found = []
    for at, dirs, files in os.walk(tree, onerror=failed.append):
        if at != tree and (".git" in dirs or ".git" in files):
            found.append(os.path.relpath(at, tree).replace(os.sep, "/"))
            dirs[:] = []
            continue
        dirs[:] = [d for d in dirs if d != ".git"]
    if failed:
        return None, "%s could not be read (%s)" % (
            getattr(failed[0], "filename", None) or tree, failed[0])
    return sorted(found), ""


def carry_pushes(ctx):
    """Whether the project asked for carries to travel: `ci.pushCarry` is true.
    A value the config rules refuse reads as no, not as yes - the unreadable
    setting is said by `carry_work`, and the validator and the doctor name it."""
    push, _problem = _config_rules.carry_push_setting(ctx["config"])
    return push is True


def carry_remote(ctx):
    """The remote the carry travels by, or None when the carry travels by none:
    the project did not set `ci.pushCarry`, or the repository has no `origin`.
    Every contact with the remote - the push, the fetch that finds a carry made
    elsewhere, the delete that takes one down - asks here, so the opt-in is read
    in one place and a default drive starts no git call that names a remote."""
    if not carry_pushes(ctx):
        return None
    code, out, _err = carry_git(ctx["gitRoot"], ["remote"])
    names = out.decode("utf-8", "replace").split() if code == 0 else []
    return CARRY_REMOTE if CARRY_REMOTE in names else None


def carry_work(ctx, task, tree, records):
    """Leave a filed member's work in `refs/audit/carry/<id>` and push it. What
    could not be done is said on the did-line, never raised and never silent:
    the filing stands, but the work then lives in the tree alone. What the
    carry left in the tree on purpose - a submodule's own changes - is said on
    a did-line of its own."""
    sha, why = carry_commit(tree, records, task["id"])
    if sha is None:
        ctx["did"].append("work of %s not carried: %s" % (task["id"], why))
        return
    ref = carry_ref(task["id"])
    code, _out, err = carry_git(ctx["gitRoot"], ["update-ref", ref, sha])
    if code != 0:
        ctx["did"].append("work of %s not carried: update-ref %s" % (task["id"], err))
        return
    if why:
        ctx["did"].append("work of %s carried without what is not its own: %s"
                          % (task["id"], why))
    if not carry_pushes(ctx):
        _push, problem = _config_rules.carry_push_setting(ctx["config"])
        ctx["did"].append("work of %s carried in %s, local only: %s, so it does "
                          "not travel to another machine" % (
                              task["id"], ref, _clip(problem, 100) if problem else
                              "nothing is pushed unless ci.pushCarry is true"))
        return
    remote = carry_remote(ctx)
    if remote is None:
        ctx["did"].append("work of %s carried in %s, local only: the repository "
                          "has no %s, so it does not travel to another machine"
                          % (task["id"], ref, CARRY_REMOTE))
        return
    code, _out, err = carry_git(ctx["gitRoot"], ["push", "-q", remote,
                                                 "+%s:%s" % (ref, ref)])
    ctx["did"].append("work of %s carried in %s%s" % (
        task["id"], ref, (" and pushed to %s" % (remote,)) if code == 0 else
        ", local only: the push to %s failed (%s)" % (remote, err)))


def carried_commit(ctx, task_id):
    """The commit `refs/audit/carry/<id>` names here, fetched from the remote
    when this repository does not hold it; None when neither has it."""
    ref = carry_ref(task_id)
    for fetch in (False, True):
        if fetch:
            remote = carry_remote(ctx)
            if remote is None or carry_git(ctx["gitRoot"], [
                    "fetch", "-q", remote, "+%s:%s" % (ref, ref)])[0] != 0:
                return None
        code, out, _err = carry_git(ctx["gitRoot"], [
            "rev-parse", "--verify", "--quiet", ref + "^{commit}"])
        if code == 0 and out.strip():
            return out.decode("utf-8").strip()
    return None


def tree_lost(ctx, task):
    """The stop for a member whose writer session was handed out at its current
    start, whose return is not filed, and whose tree no longer stands - else
    None. A session's work reaches its carry ref only when its return is filed,
    at the green gate, so with the tree gone and nothing filed the work is
    nowhere: a tree cut again would be empty, would gate green over nothing,
    and the writer's claim would be filed over bytes the writer never wrote.
    So no tree is cut and nothing is filed; the decision is the one a session
    with no return asks, saying the tree went, offering a fresh session
    (`retry`, which restarts the task and cuts its tree anew) or `block`.
    A filed member is not asked: its carry ref is read back
    (`restore_carry`), or the did-line says it is missing. Nor is one a redo
    left mid-way, whose work is still held - in the patch the redo kept, or
    in the old tree it set aside (`ASIDE_KEY`): the walk's own redo stop
    names those."""
    held = hand_out(task)
    if held is None or held[0] != "session" or already_filed(ctx, task):
        return None
    aside = (ASIDE_KEY % (task["id"], 0))[:-1]
    if os.path.lexists(redo_patch(ctx, task["id"])) or any(
            str(key).startswith(aside) for key in marked_trees(ctx)):
        return None
    return decision(ctx, "no-executor-return", task, TREE_LOST % (task["id"],),
                    {"kind": "session", "session": None, "lost": True,
                     "treeLost": True})


def restore_carry(ctx, task, tree):
    """Put the work a filed member left in its carry ref into `tree`, a tree cut
    fresh for it. Only for a member whose return is filed for its current start,
    and only into a tree that holds nothing yet, so a carry from an earlier
    attempt, or a tree adopted with its work, is never laid over. Said on the
    did-line either way; the gate that follows is what measures the result.
    The tree is asked first: one adopted with the work in it - a wave resumed
    over the trees git lists - needs no carry, and is never said to have lost
    its work for want of one."""
    if not already_filed(ctx, task):
        return
    code, out, err = carry_git(tree, ["status", "--porcelain", "--untracked-files=all"])
    if code != 0 or out.strip():
        ctx["did"].append("tree of %s already holds changes, so no carry is laid "
                          "over them%s" % (task["id"], (": " + err) if err else ""))
        return
    sha = carried_commit(ctx, task["id"])
    if sha is None:
        where = ("here or on %s" % (CARRY_REMOTE,) if carry_pushes(ctx) else
                 "here (carries are pushed only under ci.pushCarry, so one "
                 "filed on another machine did not travel)")
        ctx["did"].append("%s is filed and its tree is new, and no %s exists %s: "
                          "the work cannot be recovered" % (
                              task["id"], carry_ref(task["id"]), where))
        return
    code, patch, err = carry_git(tree, ["diff", "--binary", sha + "^", sha])
    if code != 0:
        ctx["did"].append("carry of %s unreadable: %s" % (task["id"], err))
        return
    if patch:
        code, _out, err = carry_git(tree, ["apply", "--binary", "--whitespace=nowarn"],
                                    stdin=patch)
        if code != 0:
            ctx["did"].append("carry of %s does not apply to its tree: %s"
                              % (task["id"], err))
            return
    ctx["did"].append("work of %s restored from %s" % (task["id"], carry_ref(task["id"])))


def drop_carry(ctx, task_id):
    """Take a closed task's carry down, here and on the remote. Nothing is run
    for a task that left none."""
    ref = carry_ref(task_id)
    if carry_git(ctx["gitRoot"], ["rev-parse", "--verify", "--quiet", ref])[0] != 0:
        return
    carry_git(ctx["gitRoot"], ["update-ref", "-d", ref])
    remote = carry_remote(ctx)
    if remote is not None:
        code, _out, err = carry_git(ctx["gitRoot"], ["push", "-q", remote, ":" + ref])
        if code != 0:
            ctx["did"].append("carry of %s dropped here, not on %s (%s)" % (
                task_id, remote, err))


def redo_patch(ctx, task_id):
    """Where a redo keeps a member's work between taking its old tree down and
    verifying the recut one."""
    return os.path.join(drive_dir(ctx), "redo-%s.patch" % (task_id,))


def redo_held(ctx, task_id, tree):
    """`(held, why)` - whether `tree` already holds the work a redo pinned to
    `redo_pin`. A redo stops with its patch kept in three states, and only one
    lacks the work: stopped before the old tree was kept (that tree, at the
    work's base, still holds it), stopped between keeping it and applying the
    work (a tree at the head without it), and stopped once the recut tree
    held it but before the patch was taken away. So the tree is read the way
    `recut_wrong` reads a recut: True when no work path is left unmerged, each
    path its HEAD did not move since the work's base reads as the pinned commit
    holds it, and each it moved is changed there against that HEAD; False
    beside the paths that are not; None beside why when it could not be
    asked."""
    if not tree or not os.path.isdir(tree):
        return None, "no tree of %s stands" % (task_id,)
    pin = redo_pin(task_id)
    code, out, err = carry_git(ctx["gitRoot"], ["rev-parse", "--verify", "--quiet",
                                                pin + "^{commit}"])
    work = out.decode("utf-8", "replace").strip() if code == 0 else ""
    if not work:
        return None, "%s names no commit%s" % (pin, (" (%s)" % (err,)) if err else "")
    records = member_records(ctx)
    paths, why = _changed_between(ctx["gitRoot"], work + "^", work)
    if paths is None:
        return None, why
    paths = [p for p in paths if not _invariants.is_record_path(p, records)]
    code, out, err = carry_git(tree, ["rev-parse", "--verify", "HEAD"])
    at = out.decode("utf-8", "replace").strip() if code == 0 else ""
    if not at:
        return None, "git named no HEAD in %s (%s)" % (tree, err)
    code, out, err = carry_git(tree, ["ls-files", "-u", "-z"], _own_index_env())
    if code != 0:
        return None, err or "git ls-files exited %d" % (code,)
    unmerged = set(_git_path(item.split(b"\t", 1)[1])
                   for item in out.split(b"\0") if b"\t" in item)
    now, why = carry_commit(tree, records, task_id)
    if now is None:
        return None, why
    moved, why = _changed_between(tree, work + "^", at, paths) if paths else ([], "")
    if moved is None:
        return None, why
    still = [p for p in paths if p not in moved]
    wrong, why = _changed_between(tree, work, now, still) if still else ([], "")
    if wrong is None:
        return None, why
    touched, why = _changed_between(tree, at, now, moved) if moved else ([], "")
    if touched is None:
        return None, why
    lacking = sorted(set(wrong) | set(p for p in moved if p not in touched)
                     | (unmerged & set(paths)))
    return not lacking, ", ".join(lacking)


def redo_left(ctx, task_id, tree):
    """The stop for a member whose redo left its work in a patch: no gate, no
    integration and no further redo runs over a tree that may lack that work
    until a human has put it back or taken it away. The remedy follows what
    `redo_held` reads in the tree: an apply over a tree already holding the
    work fails on every path it names, so it is prescribed only where the tree
    lacks it, and where that could not be read the stop says how to tell.

    EACH REMEDY IS A COMMAND, NAMING THE PATCH AND THE PIN: the apply that
    finishes from the patch, in the tree it belongs in, and the two removals
    that take what the redo kept away. A serial step - no tree of the task's
    own stands - is stopped the same way, its work being nowhere the phase
    tree holds; there the apply is made in the phase tree, or the phase is
    driven at a width that runs the task in a tree again.

    The words name the task, the patch by its name, the pin and the verb, and
    every path follows them (`paths_last`)."""
    kept, pin = redo_patch(ctx, task_id), redo_pin(task_id)
    pinned = carry_git(ctx["gitRoot"], ["rev-parse", "--verify", "--quiet",
                                        pin + "^{commit}"])[0] == 0
    name = os.path.basename(kept)
    head = "a redo of %s stopped part way and its work is kept as %s%s" % (
        task_id, name, (" and in %s" % (pin,)) if pinned else
        (" alone (%s is gone)" % (pin,)))
    away = "remove %s%s" % (name, (" and %s" % (pin,)) if pinned else "")
    take = "rm %s%s" % (shlex.quote(kept), (" && git -C %s update-ref -d %s" % (
        shlex.quote(ctx["gitRoot"]), pin)) if pinned else "")

    def apply_in(where):
        return "cd %s && git apply --3way %s" % (shlex.quote(where),
                                                 shlex.quote(kept))

    def stop(named, where):
        return _stopped(ctx, paths_last(named, where + [
            ("patch", kept), ("take it away", take)]))
    if not tree:
        return stop("%s: git apply --3way finishes from it in the phase tree - "
                    "or drive the phase at executor.waveWidth 2 or more, which "
                    "runs it in a tree again - then %s, and next. That may be "
                    "its only copy, and no tree of %s's own stands, so this step "
                    "would run it in the phase tree without that work"
                    % (head, away, task_id),
                    [("phase tree", ctx["gitRoot"]),
                     ("finish", apply_in(ctx["gitRoot"]))])
    held, why = redo_held(ctx, task_id, tree)
    if held is True:
        return stop("%s; its tree already holds that work, so nothing is to be "
                    "put back: %s, then next. No path of it is unmerged there, "
                    "each path the tree's HEAD did not move reads as %s holds "
                    "it, and each it moved is changed there" % (head, away, pin),
                    [("tree", shown_tree(tree))])
    if held is False:
        return stop("%s: git apply --3way finishes from it in its tree, which "
                    "lacks it, then %s, and next; nothing runs there until a "
                    "human has, and that may be its only copy" % (head, away),
                    [("lacking", _clip(why, 200)), ("tree", shown_tree(tree)),
                     ("finish", apply_in(tree))])
    if not pinned:
        # No ref names the work commit any more, so there is nothing to read
        # the tree against: the rule is the patch's own, never a comparison
        # with refs that resolve to nothing.
        return stop("%s: git apply --3way finishes from it in its tree only "
                    "where the tree lacks the work, which could not be read, "
                    "then %s, and next; that may be its only copy. With no pin "
                    "to read the tree against, the patch alone tells: where git "
                    "apply --reverse --check of it succeeds there, the tree "
                    "already holds the work; a path the tree's HEAD moved may "
                    "hold the work merged with the phase's change and answer "
                    "neither that check nor git apply --check; there only a "
                    "reading of the file tells"
                    % (head, away),
                    [("could not read", _clip(why, 200)), ("tree", shown_tree(tree)),
                     ("check", "cd %s && git apply --reverse --check %s" % (
                         shlex.quote(tree), shlex.quote(kept))),
                     ("finish", apply_in(tree))])
    return stop("%s: git apply --3way finishes from it in its tree only where "
                "the tree lacks the work, which could not be read, then %s, and "
                "next; that may be its only copy. A path the tree's HEAD did not "
                "move since %s^ holds the work when it reads as %s holds it; one "
                "it moved holds the work "
                "merged with the phase's change, so it reads as neither side "
                "and only a reading of the file tells" % (head, away, pin, pin),
                [("could not read", _clip(why, 200)), ("tree", shown_tree(tree)),
                 ("finish", apply_in(tree))])


REDO_PIN_NS = "refs/audit/redo/"


def redo_pin(task_id):
    """The ref holding a redo's work commit until the redo has held, so the
    objects its kept patch names outlive any gc in between."""
    return REDO_PIN_NS + carry_ref(task_id)[len(CARRY_NS):]


def recut_standing(ctx, task, tree):
    """`(base, why)` - the base a member's tree records, when a recut may read
    the work from that tree: it is there, carries the marker naming the task
    and a base, and its HEAD is that base, so what it holds against HEAD is the
    whole of the work. Else None beside why, naming where the work is."""
    ref = carry_ref(task["id"])
    if not tree or not os.path.isdir(tree):
        where = ("its work is in %s alone" % (ref,) if carried_commit(ctx, task["id"])
                 else "no %s holds its work either" % (ref,))
        return None, ("the tree of %s (%s) is gone and %s; a recut would cut an "
                      "empty tree" % (task["id"], tree or "none recorded", where))
    held = _worktrees.read_provenance(tree, expect_task=str(task["id"]))
    base = (held.get("record") or {}).get("base")
    if held.get("ours") is not True or not base:
        return None, ("%s carries no marker naming %s with a base (%s)"
                      % (tree, task["id"], held.get("basis") or "no base recorded"))
    code, out, err = carry_git(tree, ["rev-parse", "--verify", "HEAD"])
    now = out.decode("utf-8", "replace").strip() if code == 0 else ""
    if now != base:
        return None, ("%s stands at %s, not at its recorded base %s, so work "
                      "committed there is not what a recut reads" % (
                          tree, now[:12] or "a HEAD git would not name (%s)" % (err,),
                          base[:12]))
    return base, ""


def keep_redo_work(ctx, task_id, work, kept):
    """Pin the work commit and write the patch whole and synced
    (`_worktrees.keep_bytes`) before the old tree is kept. '' when both are
    kept, else why. The patch's directory is made here: no other write of the
    drive's is owed before a redo, so nothing else has made it."""
    code, _out, err = carry_git(ctx["gitRoot"], ["update-ref", redo_pin(task_id),
                                                 work["commit"]])
    if code != 0:
        return "update-ref %s: %s" % (redo_pin(task_id), err or "exit %d" % (code,))
    try:
        os.makedirs(os.path.dirname(kept), exist_ok=True)
        _worktrees.keep_bytes(kept, work["patch"])
    except OSError as exc:
        return "the patch could not be written (%s)" % (exc,)
    return ""


def drop_redo_work(task_id, kept, git_root):
    """Take away what a redo kept once it has held: the patch, then the pin.
    '' when both are gone, else why - said, never raised."""
    try:
        os.remove(kept)
    except OSError as exc:
        return "%s: %s" % (kept, exc.strerror or exc)
    code, _out, err = carry_git(git_root, ["update-ref", "-d", redo_pin(task_id)])
    return "" if code == 0 else "update-ref -d %s: %s" % (redo_pin(task_id), err)


def redo_pin_spent(status, patch_stands):
    """Whether a task's redo pin has nothing left to keep: its task is
    terminal, or no patch of its stands. The pin exists so the objects a kept
    patch names outlive a gc; with no patch it names nothing anybody will
    apply, and a task no drive steps further never applies one. A blocked
    task is not such a task - `unblock` hands it back to the drive, whose step
    stops on the standing patch - so while its patch stands the pin stays."""
    return status in _mio.TERMINAL or not patch_stands


def settle_redo_pins(ctx):
    """Take down every redo pin of this phase's tasks that `redo_pin_spent`
    says is spent, each named on a did-line; one that will not go is named
    with why. Run at the end of every drive call, whichever path got the task
    there: a close, a cancel by the verb, a block - by the verb or answered
    here - of a task whose patch is gone, or a redo stopped after its patch
    was taken away and before its pin went - each left the pin behind when
    the one remover was the redo that held."""
    code, out, _err = carry_git(ctx["gitRoot"], ["for-each-ref",
                                                 "--format=%(refname)", REDO_PIN_NS])
    if code != 0 or not out.strip():
        return
    pins = set(out.decode("utf-8", "replace").split())
    try:
        _manifest, phase = load_phase(ctx)
    except (ValueError, OSError) as exc:
        ctx["did"].append("redo pins not settled: the plan could not be read (%s)"
                          % (exc,))
        return
    for task in _tasks(phase):
        pin = redo_pin(task["id"])
        if pin not in pins or not redo_pin_spent(
                task.get("status"), os.path.lexists(redo_patch(ctx, task["id"]))):
            continue
        code, _out, err = carry_git(ctx["gitRoot"], ["update-ref", "-d", pin])
        ctx["did"].append("%s taken down" % (pin,) if code == 0 else
                          "%s could not be taken down (%s)" % (pin, err))


def recut_tree(ctx, task):
    """`redo`: recut a member's tree at the phase HEAD with its work in it, and
    measure its gate again over the new tree - the one recut, for a tree the
    integration refused and for one the mover would not bring to the head. None,
    or the stop.

    THE OLD TREE IS NOT TAKEN DOWN, AND NOT MOVED, TO MAKE ROOM FOR THE NEW
    ONE. It stays at its own path (`keep_old_tree`), its marker naming the key
    it is kept under, which status lists; the new tree is cut at a fresh path
    beside it (`recut_path`), whose marker names the task from then on.
    Only once the recut tree holds the work is the kept tree offered to
    `remove_task_tree`, the one remover, which takes it down - its ignored
    files with it - only when it holds nothing else but that work, and
    otherwise keeps it and says why. So what a reading of the old tree could
    miss costs disk, never the work.

    Every refusal but one comes before the old tree is touched, and each -
    that one undone - leaves the tree, its work and its carry ref as they
    were. What the recut stands on is
    asked first (`recut_standing`): the tree is there - a tree that is gone is
    refused, naming the carry ref where the work then lives, never recut empty
    - it carries its marker, and its HEAD is the base the marker records, so
    the work read is exactly that base to the working tree. The work is read
    the way the carry reads it (`tree_work`, the record paths left out - they
    are the phase's, refreshed into the new tree), and that read refuses when
    any file it was to look at is not held by it as the tree holds it
    (`carry_commit`). `tree_undescribed`, read leniently, then names what a
    recut cannot carry - a link whose commit the work moves or whose checkout
    stands elsewhere, a repository of its own below the top, an unmerged path,
    a staged state the disk has not moved past - whatever git is told to
    ignore; any answer but none refuses the redo, naming each thing. A link
    never checked out, a submodule's own changes and an index state the disk
    supersedes stop nothing: the kept tree keeps them. A path the filed
    carry ref holds as work and
    the tree's work lacks refuses the redo (`carry_beside_work`); a three-way
    apply of the work at the head is tried in a scratch index
    (`recut_conflicts`), a conflict refusing it by name. That check answers for
    the bare head, and the recut tree is the head put through
    `executor.worktreeSetup`, which may rewrite a file the work changes - so
    the work is checked again, and applied, in the recut tree itself
    (`apply_in_recut`). The one refusal that comes after the old tree is kept is
    that one, and it is undone (`undo_recut`): the recut tree taken down, the
    old tree's marker and the drive state put back as they stood, so it too
    leaves the tree, its work and its carry ref as they were. A tree cannot be
    cut for the task before its old tree is kept, since `task-add` adopts the
    tree whose marker names the task. Past them, the work commit is pinned to `refs/audit/redo/<id>`
    and the patch written whole to a file of the state directory, both kept
    until the recut tree holds every carried path as `recut_wrong` checks it,
    so a step failing after the old tree was kept names a copy of its own;
    the stop names the file, and `advance` runs nothing in the member's tree
    while it is there. The carry ref is moved to the recut tree only once the
    work is verified there."""
    tree = member_tree(ctx, task["id"])
    ref = carry_ref(task["id"])
    kept = redo_patch(ctx, task["id"])
    if os.path.lexists(kept):
        return redo_left(ctx, task["id"], tree)
    base, why = recut_standing(ctx, task, tree)
    if base is None:
        return _stopped(ctx, paths_last(
            "redo refused for %s: nothing was recut and no attempt is spent - "
            "block, and a human settles it" % (task["id"],), [("why", why)]))
    records = member_records(ctx)
    work, why = tree_work(tree, records, task["id"])
    if work is None:
        return _stopped(ctx, paths_last(
            "the work in the tree of %s could not be read, so nothing was recut "
            "and no attempt is spent" % (task["id"],), [("why", why)]))
    if work["base"] != base:
        return _stopped(ctx, "redo refused: the work of %s was read over %s, not "
                        "its recorded base %s; nothing was recut, and its tree "
                        "and %s are as they were" % (
                            task["id"], work["base"][:12], base[:12], ref))
    untold, why = tree_undescribed(tree, records, work, strict=False)
    if untold is None:
        return _stopped(ctx, paths_last(
            "whether the work of %s describes its tree whole could not be read, "
            "so nothing was recut and no attempt is spent" % (task["id"],),
            [("why", why)]))
    if untold:
        return _stopped(ctx, "redo refused: the tree of %s holds what a recut "
                        "cannot carry - %s; "
                        "nothing was recut, and its tree and %s are as they "
                        "were - settle it in the tree and answer again, or "
                        "block" % (task["id"], _clip("; ".join(untold), 400), ref))
    head = git_head(ctx)
    if not head:
        return _stopped(ctx, paths_last(
            "git named no HEAD to recut the tree of %s at; nothing was recut"
            % (task["id"],), [("checkout", ctx["gitRoot"])]))
    moved = []
    carry = carried_commit(ctx, task["id"])
    if carry:
        lost, newer, why = carry_beside_work(ctx, task["id"], records, work, carry)
        if lost is None:
            return _stopped(ctx, paths_last(
                "the work of %s could not be compared with %s; nothing was recut"
                % (task["id"], ref), [("why", why)]))
        if lost:
            return _stopped(ctx, "redo refused: %s holds %s as the work of %s and "
                            "its tree no longer does, so a recut from the tree "
                            "would drop it; nothing was recut, and its tree and "
                            "%s are as they were"
                            % (ref, ", ".join(lost), task["id"], ref))
        if newer:
            ctx["did"].append("tree of %s holds %s newer than %s; the tree's bytes "
                              "are the ones carried" % (
                                  task["id"], _clip(", ".join(newer), 160), ref))
    if work["patch"]:
        conflicts, why = recut_conflicts(ctx, work["patch"], head)
        if conflicts is None:
            return _stopped(ctx, paths_last(
                "whether the work of %s applies at the phase head %s could not be "
                "checked; nothing was recut, and its tree and %s are as they were"
                % (task["id"], head[:12], ref), [("why", why)]))
        if conflicts:
            return _stopped(ctx, "redo refused: the work of %s conflicts at the "
                            "phase head %s in %s; nothing was recut, and its tree, "
                            "its work and %s are as they were - block, or settle "
                            "the conflict in the tree and answer again"
                            % (task["id"], head[:12], ", ".join(conflicts), ref))
        moved, why = _changed_between(ctx["gitRoot"], work["base"], head)
        if moved is None:
            return _stopped(ctx, paths_last(
                "what the phase moved since the base of %s could not be read; "
                "nothing was recut" % (task["id"],), [("why", why)]))
        why = keep_redo_work(ctx, task["id"], work, kept)
        if why:
            return _stopped(ctx, paths_last(
                "the work of %s could not be saved before its old tree was kept; "
                "nothing was recut, and its tree and %s are as they were"
                % (task["id"], ref), [("why", why)]))

    def keeping_said(where):
        return ("the redo of %s stopped %s: its work is kept as %s and %s is as "
                "it was, and no attempt is spent"
                % (task["id"], where, os.path.basename(kept), ref))

    def keeping(where, placed):
        return paths_last(keeping_said(where), placed + [("patch", kept)])

    def kept_beside(stop, where, placed):
        return stop if not work["patch"] else relayed_beside(
            ctx, stop, keeping_said(where), placed + [("patch", kept)])
    # What `undo_recut` puts back when the recut tree refuses the work: the
    # wave and the old tree's marker as they stand before the keeping.
    before = held_wave(ctx)
    marked = _worktrees.read_provenance(tree, expect_task=str(task["id"]))
    old, stop = keep_old_tree(ctx, task["id"])
    if stop is not None:
        return kept_beside(stop, "as its old tree was being kept", [])
    past, at = "once its old tree was kept", [("old tree", old["path"])]

    def after_kept(why, placed=()):
        return _stopped(ctx, keeping(past, [("why", _clip(why, 300))]
                                     + list(placed) + at))
    new, stop = add_tree(ctx, task)
    if stop is not None:
        return kept_beside(stop, past, at)
    if work["patch"]:
        refused = apply_in_recut(ctx, new, work["patch"])
        if refused:
            said = ("the work of %s does not apply in the tree recut at %s once "
                    "executor.worktreeSetup ran there" % (task["id"], head[:12]))
            told = [("refused", _clip(refused, 300))]
            undone = undo_recut(ctx, task["id"], before, old,
                                marked.get("record"), new, records)
            if undone:
                return after_kept("%s, and the recut could not be undone" % (said,),
                                  told + [("undo", undone)])
            why = drop_redo_work(task["id"], kept, ctx["gitRoot"])
            if why:
                return _stopped(ctx, paths_last(
                    "redo refused: %s; the recut tree is taken down and its old "
                    "tree is the task's again, and what the redo kept could not "
                    "be taken away; remove it by hand, then next" % (said,),
                    told + [("not taken away", why)]))
            return _stopped(ctx, paths_last(
                "redo refused: %s; the recut tree is taken down, nothing was "
                "recut, and its tree, its work and %s are as they were - block, "
                "or have the setup leave the files the work changes as it "
                "checked them out and answer again" % (said, ref), told))
        wrong = recut_wrong(ctx, new, task["id"], records, work, moved)
        if wrong:
            return after_kept("the recut tree does not hold the work as it was: "
                               "%s" % (", ".join(wrong),))
        if carry:
            carry_work(ctx, task, new, records)
    # The green measured in the old tree is no verdict on the new one, even for
    # a run that recorded no tree to tell them apart by (`verdict_basis`).
    stop = spend_run(ctx, task)
    if stop is not None:
        return stop
    if work["patch"]:
        why = drop_redo_work(task["id"], kept, ctx["gitRoot"])
        if why:
            return _stopped(ctx, paths_last(
                "the tree of %s is recut at %s and holds its work, its old tree "
                "is kept, and what the redo kept could not be taken away; remove "
                "it by hand, then next" % (task["id"], head[:12]),
                [("not taken away", why), ("old tree", old["path"])]))
    removed, why = remove_task_tree(ctx, old["path"], old["key"], records,
                                    carried=work["commit"])
    ctx["did"].append(recut_said(task["id"], held_wave(ctx)["base"], work, moved,
                                 ref if carry else None, old["path"],
                                 "" if removed else why, new))
    return rebind_owed(ctx, task, new, RECUT_ACT)


# A redo whose recut has begun owes the re-binding of the writer's record: noted
# on the start with the head it recuts at, and noted spent (false) once made.
REBIND_OWED = "rebindOwed"
# The act a re-binding names: the recut that merged the work itself, and the
# redo that stopped part way, its kept work applied - or taken away - by hand.
RECUT_ACT = ("redo: the member's tree recut at the phase head with its work "
             "merged three-way")
HAND_ACT = ("redo stopped part way: the member's tree recut at the phase head, "
            "and the patch holding its work taken away by hand - applied there, "
            "or not, as the gate and the reviewer read the tree")


def rebind_owed(ctx, task, tree, act):
    """None, or the stop: the re-binding a recut owes `task` (`REBIND_OWED`),
    made once its work stands in `tree` - at the end of the recut, or at the
    first step that finds the patch a stopped redo kept taken away - and then
    no longer owed. A task owing none is left as it is."""
    head = task_mark(ctx, task, REBIND_OWED)
    if not isinstance(head, str):
        return None
    stop = rebind_claim(ctx, task, tree, head, act)
    if stop is not None:
        return stop
    return note_mark(ctx, task, REBIND_OWED, False)


def rebind_claim(ctx, task, tree, head, act):
    """None, or the stop: after a recut - the drive's own act, merging the
    member's work three-way at the phase head - the writer's record for the
    current start is filed again over the recut tree, so the record is bound to
    the bytes the re-gate grades rather than refused by the commit as claims
    about bytes that no longer exist.

    THE DRIVE MOVED THESE BYTES, NOT THE WRITER, and the return says so in
    `_fr.REBOUND_FIELD`: the act, the head, and the digest the writer's own filing
    named. Nothing else of the writer's return is touched - its claims are its
    own words about its change, and the gate and the reviewer still grade the
    merged tree. A record whose digest already holds over the recut tree is left
    as it is; a task holding no record for its start has nothing to re-bind."""
    fresh, why = current_task(ctx, task)
    if why:
        return _stopped(ctx, paths_last(
            "the tree of %s is recut, and its writer's claim record could not be "
            "read to re-bind it to the recut tree" % (task["id"],), [("why", why)]))
    record = _fr.writer_record(fresh)
    if record is None:
        return None
    digest, basis = claim_digest(ctx, fresh, tree)
    if digest is not None and digest == record.get("scopeDigest"):
        return None
    body = dict(record.get("return") or {})
    body[_fr.REBOUND_FIELD] = {
        "act": act, "head": head, "from": record.get("scopeDigest"), "round": record.get("round"),
        "why": "the drive moved these bytes, not the writer; the claims are the "
               "writer's about its change, and the gate grades the merged tree"}
    body[_fr.TREE_DIGEST_FIELD] = digest
    body[_fr.TREE_SCOPE_FIELD] = [str(f) for f in fresh.get("files") or []]
    out, stop = _verb_or_stop(ctx, "audit-task.py", [
        "file-return", task["id"], "--role", "executor", ctx["manifest"],
        "--project-dir", ctx["project"]], stdin=json.dumps(body, indent=2) + "\n")
    if stop is not None:
        return stop
    ctx["did"].append("%s writer's claim re-bound to the recut tree by the drive "
                      "(%s) as the task's "
                      "%s%s" % (task["id"], act.split(":", 1)[0], recorded_round(out),
                                "" if digest is not None else
                                " - with no declared-work digest (%s)" % (basis,)))
    return None


def recut_said(task_id, at, work, moved, carry, old="", kept_why="", new=""):
    """The did-line of a recut that held: where the recut tree was cut, each
    carried path under what it got - a path the head moved merged three-way,
    one it did not verified byte for byte - and a claim only where a path was
    carried that way; then the old tree, at its own path, removed or kept,
    with why."""
    merged = [p for p in work["paths"] if p in moved]
    compared = [p for p in work["paths"] if p not in moved]
    parts = (["merged three-way (%s)" % (_clip(", ".join(merged), 120),)] * bool(merged)
             + ["verified byte for byte (%s)" % (_clip(", ".join(compared), 120),)]
             * bool(compared)
             + ["none of %s left behind" % (carry,)] * bool(carry and work["paths"]))
    where = ""
    if old:
        where = ("; old tree at %s kept (%s)" % (old, kept_why)
                 if kept_why else "; old tree at %s removed: it held nothing "
                 "but the work the recut tree holds" % (old,))
    return "tree of %s recut at %s%s, %s%s" % (
        task_id, at[:12], " in %s" % (new,) if new else "",
        "its work carried over: %s" % ("; ".join(parts),)
        if work["paths"] else "with no work to carry", where)


def open_wave(ctx, picked, width, basis):
    """Record a wave of `picked` at the phase HEAD, and its `wave.start` row."""
    base = git_head(ctx)
    if not base:
        return _stopped(ctx, paths_last("git named no HEAD, so a wave has no "
                                        "commit to cut its trees from",
                                        [("checkout", ctx["gitRoot"])]))
    opened = drive_held(ctx).get(WAVES_FIELD)
    number = (opened if isinstance(opened, int) and not isinstance(opened, bool)
              else 0) + 1
    wave = {"id": "%s-w%d" % (ctx["phase"], number), "base": base,
            "tasks": list(picked), "width": width, "widthBasis": basis, "held": []}
    put_wave(ctx, wave, "wave %s" % (wave["id"],), opened=number)
    wave_row(ctx, WAVE_START, "%s: %s at width %d (%s), base %s" % (
        wave["id"], ", ".join(picked), width, basis, base[:12]), {
            "phaseId": ctx["phase"], "commit": base, "basis": basis,
            "mode": "width %d" % (width,),
            "changes": [{"id": t, "field": "task"} for t in picked]})
    ctx["did"].append("wave of %s at width %d (%s)" % (", ".join(picked), width, basis))
    return None


def close_wave(ctx, manifest):
    """Every member is terminal or blocked: the `wave.done` row, and the wave
    dropped so the next one is selected. A member's tree still standing - a
    blocked member's, or one holding bytes the phase tree lacks - is named and
    left where it stands, its marker naming the task: git's list read with the
    markers is the record of it (`marked_trees`), and `task-add` adopts it by
    that marker when a later wave runs the task."""
    wave = held_wave(ctx)
    by_id = _mio.tasks_by_id(manifest)
    ended = [(t, (by_id.get(t) or {}).get("status")) for t in wave["tasks"]]
    trees = marked_trees(ctx)
    kept = dict((t, trees[t]["path"]) for t in wave["tasks"] if t in trees)
    put_wave(ctx, {}, "wave %s closed" % (wave["id"],))
    for task_id in sorted(kept, key=_id_key):
        if task_id not in (wave.get("retired") or []):
            ctx["did"].append("tree of %s kept for a later wave at %s" % (
                task_id, kept[task_id]))
    wave_row(ctx, WAVE_DONE, "%s: %s" % (wave["id"], ", ".join(
        "%s %s" % pair for pair in ended)), {
            "phaseId": ctx["phase"], "commit": wave.get("base"),
            "changes": [{"id": t, "field": "status", "to": s} for t, s in ended]})
    ctx["did"].append("wave %s done" % (wave["id"],))


def step_member(ctx, task_id):
    """One member's due steps until it prints something or stops moving:
    `("dispatch", instruction)`, `("decided", instruction)`, `("idle", None)`,
    `("stop", stop)` or `("dropped", why)`. A member at a decision is stepped
    again on every walk, so its decision is computed from the facts as they
    are each time (`park` holds it for the walk while `MEMBER_STEP` names it).

    A MEMBER IS STARTED ONLY WHILE IT IS READY. The wave was picked from the
    ready tasks when it opened, and a blocker added before a member started
    makes `start` refuse it - a stop that would hold every sibling. Such a
    member is `dropped` with what it waits on, and runs once it is ready."""
    for _ in range(8):
        manifest, phase = load_phase(ctx)
        task = _mio.tasks_by_id(manifest).get(task_id) or {}
        status = task.get("status")
        if status in _mio.TERMINAL:
            drop_carry(ctx, task_id)
            stop = retire_member(ctx, task)
            return ("stop", stop) if stop is not None else ("idle", None)
        if status == "blocked":
            return "idle", None
        if status != "in_progress":
            waits = not_ready_why(manifest, task)
            if waits is not None:
                return "dropped", waits
            stop = start_task(ctx, task)
            if stop is not None:
                return "stop", stop
            continue
        tree = member_tree(ctx, task_id)
        if not tree:
            lost = tree_lost(ctx, task)
            if lost is not None:
                return "decided", lost
        if not tree or task_id not in (held_wave(ctx).get("held") or []):
            # A tree the wave does not hold yet - a kept one, or one a lost
            # state left - is adopted by its marker, which `task-add` reads.
            tree, stop = add_tree(ctx, task)
            if stop is not None:
                return "stop", stop
            restore_carry(ctx, task, tree)
        ctx[MEMBER_STEP] = task_id
        try:
            said = advance(ctx, manifest, phase, task, tree=tree)
        finally:
            ctx.pop(MEMBER_STEP, None)
        if said is None:
            continue
        if isinstance(said, tuple):
            return "stop", said
        if said["kind"] == "decide":
            return "decided", said
        return "dispatch", said
    return "idle", None


def wave_preflight(ctx):
    """EVERY MEMBER IS PREFLIGHTED BEFORE ANY STARTS. A member not yet started
    whose sessions could not run is the stop, asked before the walk starts a
    sibling: started one by one, the first member would hold an attempt and a
    dispatch record while the walk returned on the second's stop, so its run
    line was never printed. None when every unstarted member would run."""
    manifest = load_phase(ctx)[0]
    held = _mio.tasks_by_id(manifest)
    for task_id in sorted(held_wave(ctx)["tasks"], key=_id_key):
        task = held.get(task_id) or {}
        if task.get("status") != "pending" or not_ready_why(manifest, task):
            continue
        stop = writer_preflight(ctx, task)
        if stop is not None:
            return stop
    return None


def walk_wave(ctx):
    """Every member's due steps in id order: one print of every dispatch that
    is due, else - when nothing else is - the first decision a member came to
    on this walk, else None once the wave is through.

    NO MEMBER'S DECISION OUTLIVES THE WALK THAT COMPUTED IT. The member whose
    decision this `next`'s answer was given to is stepped first, so the answer
    is met - or found not to be - before any sibling is sent anywhere; every
    other member's decision is computed again on the next walk."""
    stop = wave_preflight(ctx)
    if stop is not None:
        return stop
    sent, decided = [], []
    given = (ctx.get(ANSWER_GIVEN) or {}).get("asked") or {}
    for task_id in sorted(held_wave(ctx)["tasks"], key=lambda t: (
            t != given.get("task"), _id_key(t))):
        kind, said = step_member(ctx, task_id)
        if kind == "stop":
            return said
        if kind == "dispatch":
            sent.append(said)
        if kind == "decided":
            decided.append((task_id, said))
        if kind == "dropped":
            wave = held_wave(ctx)
            put_wave(ctx, dict(wave, tasks=[t for t in wave["tasks"]
                                            if t != task_id]),
                     "%s dropped from the wave" % (task_id,))
            ctx["did"].append("%s dropped from wave %s, not started: %s" % (
                task_id, wave.get("id"), said))
    held = ctx.pop(MEMBER_DECISIONS, {})
    if sent:
        return wave_said(ctx, sent)
    if decided:
        task_id, said = min(decided, key=lambda pair: _id_key(pair[0]))
        return park(ctx, held[task_id]) if task_id in held else said
    manifest, _phase = load_phase(ctx)
    by_id = _mio.tasks_by_id(manifest)
    if all((by_id.get(t) or {}).get("status") in _mio.TERMINAL + ("blocked",)
           for t in held_wave(ctx)["tasks"]):
        close_wave(ctx, manifest)
    return None


def carried_members(ctx, phase):
    """The ids of the in-progress tasks that were wave members whose state this
    machine lacks: each one's executor return is filed for its current start and
    its work waits in a carry ref. Asked only where no wave is recorded and the
    width allows one - a carry is left only by a wave member, so a drive that
    never ran a wave asks nothing of the remote."""
    return sorted((t["id"] for t in _tasks(phase)
                   if t.get("status") == "in_progress" and already_filed(ctx, t)
                   and carried_commit(ctx, t["id"])), key=_id_key)


def kept_tree(ctx, task):
    """The tree a closed wave left standing for `task`,
    else None: the one git lists whose marker names the task (`member_tree`).
    A blocked member's finished work stays in that tree after its wave
    closes, so a run of the task anywhere else - the phase tree above all -
    measures and commits bytes that are not its work."""
    return member_tree(ctx, task.get("id"))


def kept_members(ctx, phase):
    """The ids of the in-progress tasks whose own tree stands, by git's list
    and the markers: each is a wave member whose wave the drive no longer
    records - its state lost mid-wave, or a member blocked or left behind and
    then started again by hand - which makes a task `in_progress` with no wave
    recorded to run it in. A tree without a marker naming its task is not a
    tree any reader here can see; `task-add` writes the marker before
    anything else goes into a tree, so only a hand can make one."""
    trees = marked_trees(ctx)
    return sorted((t["id"] for t in _tasks(phase)
                   if t.get("status") == "in_progress" and t["id"] in trees),
                  key=_id_key)


def cut_path(ctx, task_id):
    """Where a tree cut for `task_id` lands: `tree_path` when
    `executor.worktreeRoot` names a root, else the place `task-add` composes
    (`_worktrees.default_tree_path`)."""
    return tree_path(ctx, task_id) or _worktrees.default_tree_path(
        ctx["gitRoot"], task_id)


def unmarked_tree(ctx, task):
    """`(path, why)` of a worktree git lists at the place a cut for `task`
    lands (`cut_path`) whose marker does not name the task, or None. No marker
    names such a tree for the task, so it is found by where it stands: a tree
    a closed wave kept whose marker was lost, still holding the task's work."""
    where = cut_path(ctx, task["id"])
    listed = _worktrees.list_worktrees(ctx["gitRoot"])
    for row in listed["trees"] or []:
        path = row.get("path")
        if row.get("isMain") or not path or not os.path.isdir(path):
            continue
        if not _worktrees.same_tree(path, where):
            continue
        held = _worktrees.read_provenance(path, expect_task=str(task["id"]))
        if held.get("ours") is not True:
            return path, _clip(held.get("basis") or "its marker does not name the task", 160)
    return None


def kept_tree_stop(ctx, task):
    """The stop for a serial step on a task whose kept tree stands, or None.
    Every serial step runs in the phase tree, so it is never taken for such a
    task: the work in the tree would be left out of the gate and the close. A
    tree standing where the task's cut lands with no marker naming the task
    stops it too (`unmarked_tree`): a wave would refuse to cut beside it, and
    the serial step would run the task without its work."""
    path = kept_tree(ctx, task)
    if path is None:
        unmarked = unmarked_tree(ctx, task)
        if unmarked is None:
            return None
        return _stopped(ctx, paths_last(
            "%s: the kept tree holding the task's work from an earlier wave "
            "carries no marker naming the task, so a wave would cut a fresh "
            "tree beside it rather than adopt it, and the serial step would run "
            "the task in the phase tree without that work. Carry the tree's diff "
            "into the phase tree and remove the tree, then drive the phase again"
            % (task["id"],),
            [("%s's tree" % (task["id"],), "%s (%s)" % (
                shown_tree(unmarked[0]), unmarked[1]))]))
    return _stopped(ctx, paths_last(
        "%s has a kept tree holding its work from an earlier wave, and this "
        "step would run it in the phase tree instead - dispatched, gated and "
        "closed without that work. Drive the phase (next %s) at "
        "executor.waveWidth 2 or more, which runs it in that tree when its "
        "marker names the task, or carry the tree's diff into the phase tree "
        "and remove the tree" % (task["id"], ctx["phase"]),
        [("kept tree", shown_tree(path))]))


def wave_step(ctx, manifest, phase, width, basis):
    """The wave's step: walk the one open, else open one when no task is in
    progress and `_wave.select` picks two or more ready tasks. NO_WAVE when
    neither applies, so the serial step runs."""
    if not held_wave(ctx):
        if width < 2:
            return NO_WAVE
        carried = carried_members(ctx, phase)
        if carried:
            ctx["did"].append("wave resumed over %s: no wave is recorded here, and "
                              "their filed work waits in carry refs" % (
                                  ", ".join(carried),))
            return open_wave(ctx, carried, width, basis)
        # AHEAD OF THE IN-PROGRESS TEST BELOW: a hand `start` on a blocked
        # member makes it in_progress with no wave, and that test would hand it
        # to the serial step, in the phase tree, while its work sits in its tree.
        kept = kept_members(ctx, phase)
        if kept:
            trees = marked_trees(ctx)
            ctx["did"].append("wave resumed over %s: no wave is recorded here, "
                              "and its work waits in the tree git lists for it "
                              "(%s)" % (", ".join(kept), ", ".join(
                                  trees[t]["path"] for t in kept)))
            return open_wave(ctx, kept, width, basis)
        if any(t.get("status") == "in_progress" for t in _tasks(phase)):
            return NO_WAVE
        ready = set(_status_facts.ready_tasks(manifest))
        picked = _wave.select(sorted((t for t in _tasks(phase) if t["id"] in ready),
                                     key=lambda t: _id_key(t["id"])), width,
                              red_at_base=red_at_base(
                                  ctx, sorted(ready), gate_step_names(
                                      manifest, phase, ready))[0])["wave"]
        if len(picked) < 2:
            return NO_WAVE
        by_id = _mio.tasks_by_id(manifest)
        for task_id in picked:
            stop = scope_gap(ctx, by_id[task_id])
            if stop is not None:
                return stop
        return open_wave(ctx, picked, width, basis)
    return walk_wave(ctx)


# --- answering a decision ---------------------------------------------------------
def answer_refusal(ctx, pending, answer, reason, fixes=()):
    """A usage refusal for an answer this decision does not take, or None.
    What it names as open is read against the base mark of the start it
    was asked for (`answers_open` over `decision_mark`)."""
    if pending is None:
        return "no decision is pending for %s, so --answer %s answers nothing" % (
            ctx["phase"], answer)
    options, needs = DECISIONS[pending["decision"]]
    if answer not in options:
        return "decision %s offers %s, not %r" % (
            pending["decision"], "|".join(options) or "no option", answer)
    if answer in _decide.withheld(pending):
        return ("decision %s offers %s here, not %r: %s"
                % (pending["decision"], "|".join(
                    o for o in options if o not in _decide.withheld(pending)),
                   answer, _decide.WITHHELD_WHY[answer]))
    if answer in needs and not (reason or "").strip():
        return "--answer %s needs --reason: it is recorded with the %s" % (
            answer, "phase" if pending.get("task") is None else "task")
    if answer == "resume" and pending["decision"] == "gate-red-base-unknown" \
            and not pending.get("session"):
        return ("no writer session is recorded for this red with a round left, "
                "so --answer resume has none to send to; answer %s" % (
                    "|".join(answers_open(decision_mark(ctx, pending),
                                          pending)),))
    if pending["decision"] == "scope-gap" and answer == "widen" \
            and not pending.get("config"):
        return ("no runner config file exists to widen, so --answer widen has "
                "nothing to declare; answer block")
    # `leave` at the triage names its findings with --fix, as `fix` does; at
    # the not-fast-forward decision it leaves the branch unmerged and takes none.
    triage_leave = pending["decision"] == "triage" and answer == "leave"
    if answer == "fix":
        return fix_refusal(pending, fixes)
    elif fixes and not triage_leave:
        return "--fix belongs to --answer fix, or to a triage's --answer leave"
    if answer == "carry" and not (ctx.get("carryTo") or "").strip():
        return ("--answer carry needs --to <task or bug id>: the carried "
                "finding is recorded as now held there")
    if answer != "carry" and ctx.get("carryTo"):
        return "--to belongs to --answer carry"
    if triage_leave:
        return leave_refusal(pending, fixes)
    if pending["decision"] == "triage":
        return triage_refusal(pending, answer)
    return None


def carry_target_refusal(ctx, manifest, phase, answer):
    """`--answer carry --to <id>` refused for a target the sign-off verb would
    refuse, or a task of the phase being signed off - which would run before
    the sign-off rather than carry anything past it. None when it may carry."""
    if answer != "carry":
        return None
    target = ctx["carryTo"].strip()
    mine = set(t.get("id") for t in _tasks(phase))
    bugs = set(str(b.get("id")) for b in manifest.get("bugs") or []
               if isinstance(b, dict))
    if target in mine:
        return ("--to %s is a task of %s itself, which runs before this sign-off "
                "rather than carrying the finding past it: name a task of a "
                "later phase, or a bug" % (target, phase["id"]))
    if target not in _mio.tasks_by_id(manifest) and target not in bugs:
        return ("--to %s names no task or bug of this plan: add the task that "
                "will hold the carried finding first (/audit:task add --phase "
                "<a later phase>), then carry to its id" % (target,))
    return None


def carry_ids(pending):
    """The findings a `carry` answer hands on: the open lows at a triage - the
    answer it recommends for them - and every open finding at the round cap."""
    found = pending.get("findings") or []
    if pending.get("decision") == "round-cap":
        return [f.get("id") for f in found]
    return [f.get("id") for f in found if f.get("severity") == CARRY_SEVERITY]


def fix_takes(finding):
    """Whether `--answer fix` takes `finding`: it names no fix task yet. The
    verb refuses a second task for a finding that names one - landed never, or
    still to run - so the triage's offer (`finding_lines`, `render_triage`) and
    its refusal (`fix_refusal`) both ask this, and one never offers what the
    other refuses."""
    return not finding.get("fixTask")


def fix_refusal(pending, fixes):
    """`--answer fix` refused for the findings it names, or None. A finding
    that already names a fix task - landed never, or still to run - is open,
    but the verb refuses it a second task: it is said to name one, and to be
    dispositioned at sign-off, never to be "not open" when it is."""
    found = list(pending.get("findings") or []) + list(pending.get("handed") or [])
    named = dict((f.get("id"), f.get("fixTask")) for f in found if not fix_takes(f))
    open_ids = [f.get("id") for f in pending.get("findings") or [] if fix_takes(f)]
    taken = [f for f in fixes if f in named]
    unknown = [f for f in fixes if f not in open_ids and f not in named]
    if fixes and not taken and not unknown:
        return None
    said = ["--answer fix names the findings to fix with --fix, from the open "
            "ones no fix task names: %s" % (", ".join(open_ids) or "none",)]
    said += ["%s already names a fix task (%s), so it is dispositioned at "
             "sign-off rather than given a second" % (f, named[f]) for f in taken]
    if unknown:
        said.append("not open: %s" % (", ".join(unknown),))
    return "; ".join(said)


def leave_refusal(pending, fixes):
    """A triage's `--answer leave` refused for the findings `--fix` names, or
    None: it leaves only findings the triage offers a word on, and names at
    least one."""
    offered = [f.get("id") for f in pending.get("findings") or []]
    unknown = [f for f in fixes if f not in offered]
    if fixes and not unknown:
        return None
    said = ["--answer leave names the findings to leave open with --fix, from "
            "the ones this triage offers: %s" % (", ".join(offered) or "none",)]
    if unknown:
        said.append("not offered here: %s" % (", ".join(unknown),))
    return "; ".join(said)


def triage_refusal(pending, answer):
    """A triage answer refused for what this triage holds, or None: sign-off
    while a reviewer answer waits on a human, and `accept` or `re-review` where
    there is nothing for it to act on."""
    answers = pending.get("answers") or []
    if answer == "sign-off" and answers:
        return ("sign-off waits on %d reviewer answer(s) a human settles: answer "
                "accept --reason <their word on each> first" % (len(answers),))
    if answer in ("accept", "decline") and not answers:
        return ("no reviewer answer waits on a human here, so %s settles nothing"
                % (answer,))
    if answer == "re-review" and not pending.get("fixesAfter"):
        return "no fix task closed after the review's head is unreviewed, so " \
               "there is no diff to re-review"
    if answer == "carry" and not carry_ids(pending):
        return "no open low finding is offered here, so carry hands on nothing"
    return None


def keep_record(ctx, phase):
    """Commit a failed run's record - the plan, the journal and the filed
    returns, never the task's files - through the commit verb's state commit.
    A blocked task gets no task commit, so nothing else would carry the record
    that says why it stopped. None, or the stop."""
    out, stop = _verb_or_stop(ctx, "commit-task-work.py", [
        ctx["manifest"], phase["id"], "--state", "--project", ctx["project"],
        "--json"])
    if stop is not None:
        return stop
    made, left = _state_answer(out)
    ctx["did"].append("record committed at %s" % (made[:7],) if made
                      else "record: nothing to commit")
    ctx["did"].extend(left)
    return None


def _state_answer(out):
    """`(sha or None, lines)` off a state commit's `--json` answer: the commit
    it made, and one did-line per part of the index it left uncommitted
    (`indexLeft`), so a committed record is never reported as carrying an
    index it left behind."""
    try:
        answer = json.loads(out)
    except ValueError:
        return None, []
    return answer.get("commit"), ["index left uncommitted: %s" % (_clip(
        line, 160),) for line in answer.get("indexLeft") or []]


def apply_answer(ctx, manifest, phase, pending, answer, reason,
                 fixes=()):
    """Act on an answer to the pending decision; None when the drive goes on.
    THE ONE PLACE AN ANSWER IS APPLIED, and so the one place the drive refuses,
    before anything is written, every answer that spends while the start's
    base mark leaves the base of the task unmeasured (`base_refusal`): the
    decision still waits, and nothing is charged to the task."""
    refused = base_refusal(ctx, pending, answer)
    if refused is not None:
        return E_USAGE, "%s %s: %s" % (PREFIX, ctx["phase"], refused)
    task = _mio.tasks_by_id(manifest).get(pending.get("task")) if pending.get("task") else None
    unpark(ctx, answer, reason)
    if task is not None and pending["decision"] in GATE_VERDICT_DECISIONS:
        # Answered: what follows is measured, never read off the red again.
        if answer != "rerun":
            stop = spend_run(ctx, task)
            if stop is not None:
                return stop
    if pending["decision"] in ("gate-cancelled", "phase-gate-cancelled") \
            and answer == "rerun":
        # The launch mark goes, and its count of cancelled runs with it: the
        # next `next` launches the gate once more, counting from zero. No
        # attempt is spent and no `--no-reuse` is asked - a cancelled run left
        # no verdict a repeat could copy.
        spend_launch(ctx, task)
        ctx["did"].append("gate of %s to be launched once more"
                          % (task["id"] if task else phase["id"],))
        return None
    if pending["decision"] in PHASE_DECISIONS:
        return apply_phase_answer(ctx, manifest, phase, pending, answer,
                                  reason, fixes)
    if pending["decision"] == "commit-refused" and answer in ("rerun", "override"):
        # The commit is asked again, by the close the step reaches next: with
        # the human's reason as the verb's `--override-verdict` for an
        # override, as it was asked the first time for a rerun. Nothing is
        # committed here, and no attempt is spent.
        stop = note_mark(ctx, task, COMMIT_REFUSAL, False)
        if stop is None and answer == "override":
            stop = note_mark(ctx, task, COMMIT_OVERRIDE, reason.strip())
        if stop is not None:
            return stop
        measure = answer == "rerun" and bool(pending.get("verdict"))
        if measure:
            # A REFUSAL OVER THE RECORDED VERDICT IS NOT CHANGED BY ASKING
            # AGAIN: the verb reads the ledger's newest verdict, and nothing
            # since has recorded another. So the green the close stood on is
            # spent and the gate is measured afresh (`--no-reuse`, through the
            # mark `task_gate` spends) before the commit is asked: a green run
            # marks the start and the close asks the commit over it, a red one
            # is the gate-red decision. One run per answer - the next `next`
            # finds the new green held, or the red standing.
            stop = ask_rerun(ctx, task)
            if stop is not None:
                return stop
        ctx["did"].append("%s: %s%s" % (
            task["id"], "the gate is measured again before the commit is "
            "asked again" if measure else "the commit is asked again",
            " over the refused verdict (%s)" % (_clip(reason, 80),)
            if answer == "override" else ""))
        return None
    if answer == "block":
        _out, stop = _verb_with_text(
            ctx, "audit-task.py", _task_args(ctx, "block", task["id"]),
            "--reason", reason)
        if stop is not None:
            return stop
        ctx["did"].append("blocked %s" % (task["id"],))
        return keep_record(ctx, phase)
    if answer == "close":
        if scope_run_current(ctx, manifest, phase, task)[0] not in (
                _tree_stamp.AGREES, _tree_stamp.NOT_DECLARED):
            # Nothing is accepted over a run of another list: the step goes
            # on, measures the gate under this one, and asks again.
            ctx["did"].append("%s: scope change not accepted - no gate run "
                              "stands under the files it declares now"
                              % (task["id"],))
            return None
        stop = accept_scope(ctx, task, reason)
        if stop is not None:
            return stop
        ctx["did"].append("%s: scope change accepted (%s)" % (
            task["id"], _clip(reason, 80)))
        return None
    if answer == "recheck":
        # The settle runs again: a commit a human took out of history leaves
        # HEAD back at the dispatch, and the work is proved and held as usual.
        return None
    if answer == "file":
        # HEAD moved by commits that are not the session's, or git could not
        # name it: the dispatch is read as made at HEAD as it is now, and the
        # work is proved against that (the filing re-proves whatever moved).
        held = writer_state(ctx, task)
        tree = member_tree(ctx, task["id"])
        if held["dispatches"]:
            held["dispatches"] = held["dispatches"][:-1] + [
                dict(held["dispatches"][-1], head=tree_head(ctx, tree))]
            keep_writer(ctx, task, "writer", held)
        return None
    if answer == "resume" and pending["decision"] in RESUME_ROUTES:
        # The task is not re-started, so no attempt is spent; the gate is not
        # marked as run, so the next `next` measures the session's fix. A
        # clause gap is asked at a GREEN gate, whose mark is spent here for it.
        stop = spend_run(ctx, task)
        if stop is not None:
            return stop
        return resume_writer(ctx, task, pending,
                             member_tree(ctx, task["id"]))
    if answer == "resume" and pending["decision"] == "no-executor-return":
        # A session executor that returned nothing goes back to its recorded
        # session as a round, like a red gate's writer: there is no Agent to
        # message, and `answers_open` offers this only with a session recorded.
        return resume_writer(ctx, task, dict(
            pending, failing=[NO_RETURN_RESUME_LINE],
            prompt=NO_RETURN_RESUME_HEAD), member_tree(ctx, task["id"]))
    if answer == "measure-base":
        # The start's base mark is dropped (`drop_base`), so the red's base is
        # due again: the gate's verdict is repeated rather than measured, its
        # base measured inline or as a step of its own, and no attempt is spent.
        drop_base(ctx, task)
        ctx["did"].append("%s's base measurement dropped, to be taken again"
                          % (task["id"],))
        return None
    if answer == "rerun":
        # The gate is not marked as run for this start, so the drive measures
        # again - with `--no-reuse`, through the mark `task_gate` spends - and
        # the task is not re-started, so no attempt is spent. A wave member
        # red on the same steps is measured with it, never replayed
        # (`rerun_along`, asked by `gate_step` before its red is decided on).
        stop = ask_rerun(ctx, task)
        if stop is not None:
            return stop
        ctx[RERUN_ALONG] = {"task": task["id"], "reached": [], "failing": list(
            (pending.get("verdict") or {}).get("failing") or [])}
        return None
    if answer == "redo":
        # The work was fine and the phase tree refused it, so no attempt is
        # spent: the tree is recut at the phase HEAD with the work in it, and
        # the gate is measured again over the new tree.
        return recut_tree(ctx, task)
    if answer == "retry":
        stop = start_task(ctx, task)
        # The human's own words beside `--answer retry` are what the NEXT
        # attempt's brief quotes - noted on the start that is ABOUT TO BEGIN
        # (read after `start_task` re-stamps it), never on the one that just
        # ended, so the brief for the new attempt finds them and an unrelated
        # later retry cannot be read as belonging to this one.
        if stop is None and (reason or "").strip():
            manifest2, _phase2 = load_phase(ctx)
            task2 = _mio.tasks_by_id(manifest2).get(task["id"])
            if task2 is not None:
                return note_mark(ctx, task2, _fr.RETRY_REASON_MARK, reason)
        return stop
    if pending["decision"] == "scope-gap":
        # Declared before the start: the selection runs again, because the
        # config may belong to a sibling's files, and the preflight now sees
        # the config declared.
        files = list(task.get("files") or [])
        if pending["config"] not in files:
            files.append(pending["config"])
        _out, stop = _verb_or_stop(ctx, "audit-task.py", _task_args(
            ctx, "scope", task["id"], "--files", ",".join(files)))
        if stop is None:
            ctx["did"].append("%s widened by %s" % (task["id"], pending["config"]))
        return stop
    if answer in ("widen", "discard"):
        # Integration asks again with the human's word; a widened scope is
        # declared before it, and the gate is taken again over it after. An
        # answer to the question asked before the review keeps that mark, so
        # its word reaches only the paths it was given for (`integrate_member`).
        word = {"answer": answer, "paths": list(pending.get("paths") or [])}
        if pending.get("asked"):
            word["asked"] = pending["asked"]
        return note_mark(ctx, task, UNDECLARED, word)
    if answer == "redispatch":
        # A reviewer session reads the tree it runs in, and records that tree's
        # HEAD: a wave member's is its own, as the first dispatch ran it.
        return dispatch(ctx, phase, task, "reviewer",
                        member_tree(ctx, task["id"]))
    if answer == "not-asked":
        return close_task(ctx, phase, task, intent_basis=reason)
    if answer == "confirm":
        return note_mark(ctx, task, CONFIRMED)
    if answer == "no-change":
        stop = close_carrying(
            ctx, task, ["--no-change"],
            lambda argv: _verb_with_text(ctx, "audit-task.py", argv, "--reason", reason))
        if stop is None:
            ctx["did"].append("%s %s (no change)" % (CLOSED, task["id"]))
        return stop
    if answer == "continue":
        # The human's word on a per-task reviewer answer, kept for the summary
        # on the phase, as the triage's answers are; the close's ask is answered.
        hold_signoff(ctx, "the continue answer", continued=list(
            signoff_held(ctx).get("continued") or []) + ["%s %s: %s" % (
                pending.get("task"), pending.get("why") or "", reason)])
        return note_mark(ctx, task, REVIEW_ASKED, False)
    return None


def runnable_tasks(manifest, phase_id):
    """The ids of `phase_id`'s tasks the drive can run now, in plan order: ready
    by `_status_facts.ready_tasks`, the one readiness rule, or already in
    progress. The question every step asks before it decides anything that
    stands on the phase's tasks - a sign-off decision, a wave member's start."""
    ready = set(_status_facts.ready_tasks(manifest))
    phase = next((p for p in manifest.get("phases") or []
                  if isinstance(p, dict) and p.get("id") == phase_id), {})
    return [t["id"] for t in _tasks(phase)
            if t["id"] in ready or t.get("status") == "in_progress"]


def not_ready_why(manifest, task):
    """None when `task` is ready to start, else why not: it is not pending, or
    the refs `_status_facts.unmet_refs` names for it, its phase's among them."""
    if task.get("id") in _status_facts.ready_tasks(manifest):
        return None
    if task.get("status") != "pending":
        return "it is %s, not pending" % (task.get("status") or "without a status",)
    # A task's own entry already carries its phase's refs, each marked
    # `(phase)`, so the phase's entry is not read again beside it.
    waits = _status_facts.unmet_refs(manifest).get(task.get("id")) or []
    return "waits on %s" % (", ".join(waits) or "nothing the plan names",)


# --- the drive ---------------------------------------------------------------------
# The note a drive takes the phase lock under, and the one fact that makes a
# claim the drive's to give back: `audit-lock.py` records the note of the
# acquire that WROTE the claim and leaves it as it was on a re-entry, so a lock
# the operator took by hand keeps the operator's note, and a drive that only
# re-entered it never releases it.
DRIVE_LOCK_NOTE = "drive-phase next %s"
# Set on the context when this call's acquire was refused: the claim on disk
# is another run's, whatever its note says.
LOCK_REFUSED = "lockRefused"


def take_lock(ctx):
    """Take or re-enter the phase lock; None, or the stop."""
    _out, stop = _verb_or_stop(ctx, "audit-lock.py", [
        "acquire", "phase-%s" % (ctx["phase"],), "--project", ctx["gitRoot"],
        "--note", DRIVE_LOCK_NOTE % (ctx["phase"],)])
    if stop is not None:
        ctx[LOCK_REFUSED] = True
    return stop


def lock_held(ctx):
    """Whether this drive holds the phase lock it took, read off the lock file
    - so a drive gives back the lock it took, and never one it did not.

    The claim is the drive's when it carries `DRIVE_LOCK_NOTE`, which only a
    drive's own acquire writes, and it is this run's when the lock library
    reads it as this session's (`_locks.held_by_us`) or when neither the claim
    nor this run names an identity at all - a drive from a terminal or a CI job,
    whose claim no session or pid can be matched against and which the library
    releases for any caller naming none. A refused acquire of this call makes
    the claim another run's (`LOCK_REFUSED`)."""
    if ctx.get(LOCK_REFUSED):
        return False
    where = _locks.lock_dir(ctx["gitRoot"])
    if not where:
        return False
    info = _locks.read_lock(_locks.claim_path(where, "phase-%s" % (ctx["phase"],)))
    if not info or info.get("note") != DRIVE_LOCK_NOTE % (ctx["phase"],):
        return False
    if _locks.held_by_us(info)["ours"] is True:
        return True
    return (not info.get("sessionId") and not info.get("pid")
            and _locks.anonymous_caller())


def release_lock(ctx):
    """Give back the phase lock when this session holds it (`lock_held`);
    None, or the stop. The one release every way out of a drive goes
    through."""
    if not lock_held(ctx):
        return None
    _out, stop = _verb_or_stop(ctx, "audit-lock.py", [
        "release", "phase-%s" % (ctx["phase"],), "--project", ctx["gitRoot"]])
    if stop is not None:
        return stop
    ctx["did"].append(RELEASED)
    return None


def _next_chain_phase(ctx):
    """The phase id the plan's own readiness names next, once this phase's
    `done` is on disk - `None` when nothing is ready, read as "no chain to
    continue" rather than as a phase named `none`.

    Reads the manifest FRESH, after sign-off's own write, through the same
    `ready_by_phase` every other surface derives its ready list from - never
    a second readiness rule kept only for this message. The phase that just
    finished holds no ready task of its own any more (it is done), so the
    first key is always a DIFFERENT phase; nothing here excludes `ctx["phase"]`
    by name, because the set it reads already cannot contain it."""
    try:
        manifest = _mio.load_manifest(ctx["manifest"])
    except Exception:
        return None
    for phase_id in _status_facts.ready_by_phase(manifest):
        if phase_id:
            return phase_id
    return None


def finish(ctx, why):
    """The phase is through: give back a lock this drive took and spend the
    drive's record of the phase (`spend_drive_record`)."""
    stop = release_lock(ctx)
    if stop is not None:
        return stop
    spend_drive_record(ctx)
    ci_unmark(ctx, ctx["phase"])
    return done_said(ctx, why, _next_chain_phase(ctx))


# --- sign-off --------------------------------------------------------------------
def signed_off(phase):
    return (phase.get("review") or {}).get("status") in SIGNED_OFF


def git_head(ctx):
    """The commit HEAD names in the project's repository, or None - asked of git
    again only once a ref has moved (`_scoped_commit.head_sha`)."""
    return _scoped_commit.head_sha(ctx["gitRoot"])


def owed_tasks(ctx, phase):
    """`(ids, problem)` - the tasks a phase review owes its answers: each one
    whose commit no filed phase return answers yet."""
    live, problem = None, None
    if any(t.get("commit") and _fr.review_key(t, phase, None)[1] == "config"
           for t in _tasks(phase)):
        live, problem = _config_rules.review_per_task_mode(ctx["config"])
    if problem:
        return [], problem
    answered = _fr.answered_entries(_fr.phase_returns(
        ctx["evidence"], phase["id"], phase, journal_rows(ctx)))
    return [t["id"] for t in _tasks(phase)
            if _fr.owed_answer(t, phase, live, answered)], None


def review_due(ctx, manifest, phase):
    """`(due, problem)` - whether sign-off dispatches the phase reviewer: a
    review skill resolves for the phase, or a task is owed its answers there."""
    skill, _basis = _areas.resolve_review_skill(manifest, phase)
    if skill:
        return True, None
    owed, problem = owed_tasks(ctx, phase)
    return bool(owed), problem


def human_answers(ctx, phase):
    """`[{"key", "who", "what", "note"}]` - every reviewer answer in a filed
    phase return that only a human settles, by `_fr.needs_human`: the one
    predicate the sign-off verb refuses over too, so the triage and the verb
    run by hand cannot disagree about which answers wait on a human. Under
    `always` the per-task reviewer's `review_items` raise the same answers at
    each close; the triage is where every key meets them before the landing."""
    return _fr.needs_human(_fr.phase_returns(ctx["evidence"], phase["id"],
                                             phase, journal_rows(ctx)))


def is_ancestor(ctx, commit, head):
    """True when `commit` is in `head`'s history, False when it is not, None
    when git cannot say."""
    try:
        done = subprocess.run(["git", "-C", ctx["gitRoot"], "merge-base",
                               "--is-ancestor", str(commit), str(head)],
                              capture_output=True, text=True, encoding="utf-8",
                              errors="replace", timeout=60)
    except (OSError, subprocess.SubprocessError):
        return None
    return {0: True, 1: False}.get(done.returncode)


def own_review_filed(ctx, task):
    """Whether `task`'s own reviewer is filed for the writer round it holds, as
    the close reads it (`filed`). A review that does not read, or one of an
    older round, is not one."""
    body, problem = filed(ctx, task, "reviewer")
    return body is not None and not problem


def fixes_after(ctx, phase, head):
    """The fix tasks whose diff NO REVIEW READ - the one meaning of
    "unreviewed" that the triage, the round cap, the `re-review` answer and the
    sign-off summary take from this list. Listed: a recorded fix task closed
    `not-asked` under the phase key, at a commit the phase review's `head` does
    not hold, that owes a re-review (`owes_rereview`) and has no review of its
    own filed (`own_review_filed`). The close passes `not-asked` for every fix
    task under that key, so the answer alone does not say no one read it. One
    git could not place is not held by the head: an unknown is not a reviewed
    diff."""
    unseen = [t for t in _tasks(phase)
              if t.get("commit") and _fr.is_fix_task(t, phase)
              and (t.get("intentCheck") or {}).get("answer") == "not-asked"
              and review_key(ctx, phase, t)[0] == _fr.KEY_PHASE
              and is_ancestor(ctx, t["commit"], head) is not True]
    red = gate_went_red(ctx) if any(fixes_only_lows(phase, t)
                                    for t in unseen) else set()
    return [t["id"] for t in unseen if owes_rereview(phase, t, red)
            and not own_review_filed(ctx, t)]


def fixes_only_lows(phase, task):
    """Whether every finding fix task `task` names was raised `low`. A finding
    the review does not hold, or one with no severity, is not a low one."""
    severity = dict((str(f.get("id")), f.get("severity"))
                    for f in (phase.get("review") or {}).get("findings") or []
                    if isinstance(f, dict))
    fixes = task.get("fixes") or []
    return bool(fixes) and all(severity.get(str(fid)) == CARRY_SEVERITY
                               for fid in fixes)


def owes_rereview(phase, task, red):
    """Whether fix task `task`'s diff owes a review: one
    of its findings was med or high, or its own gate went red on the way -
    `red` is `gate_went_red`'s set, None where the ledger could not be read,
    which owes one: an unread ledger is not a green one. A fixed low whose gate
    was only ever green closes on that gate."""
    if not fixes_only_lows(phase, task):
        return True
    return red is None or task.get("id") in red


def gate_went_red(ctx):
    """The ids of the tasks whose recorded gate ever came back `failed` in
    the project's evidence ledger and the plan's records, or None when the
    runs cannot be read whole.

    A RUN WITHHELD FROM ITS TASK still ran: the question is whether the gate
    ever went red, so a withheld red is the task's (`measured_ids`). A record
    that would not read may hold a red, so its task is counted; and a ledger
    line or a plan file lost whole may hold one for any task, which is None -
    an unread red owes the review its look, as an unread ledger does."""
    try:
        read = recorded_runs(ctx)
    except Exception:                                          # noqa: BLE001
        return None
    records = set(_evio.unreadable_record_label(e)
                  for e in read.get("unreadableRecords") or [])
    if read.get("unreadable") or [f for f in read.get(
            "unreadablePlanFiles") or [] if f not in records]:
        return None
    red = set()
    for row in read["rows"]:
        task = _evio.measured_ids(row)["taskId"]
        if task and (row.get("status") == "failed"
                     or _evio.is_unreadable_row(row)):
            red.add(task)
    return red


def dispatch_phase_review(ctx, phase):
    """Write the phase brief through `audit-lookup.py` and hand back the phase
    reviewer's dispatch, remembering the head the brief names: under a writer
    setting that reads (`writer_setting`) a reviewer session at phase level for the
    brief - one per slice of a brief cut at the reader budget - and the
    reviewer Agent otherwise."""
    session, problem = writer_setting(ctx["config"])
    if problem or not session:
        return _stopped(ctx, problem or NO_SESSION_STOP % (phase["id"],))
    out, stop = _verb_or_stop(ctx, "audit-lookup.py", [
        ctx["manifest"], "brief", phase["id"], "--role", "phase",
        "--project", ctx["project"]])
    if stop is not None:
        return stop
    found = re.search(r"written: (.+)$", out.strip())
    brief = found.group(1).strip() if found else ""
    try:
        with open(os.path.join(ctx["project"], brief), "r",
                  encoding="utf-8") as fh:
            text = fh.read()
    except OSError:
        text = ""
    head = _BRIEF_HEAD.search(text)
    if not head:
        return relay_refusal(ctx, "audit-lookup.py", 0,
                             "%s\n(the driver found no brief naming a head in "
                             "this)" % (out,))
    hold_signoff(ctx, "the phase review's head", **{REVIEW_HEAD_FIELD: head.group(1)})
    cut = _BRIEF_SLICE.findall(text)
    if not cut:
        return phase_review_session_dispatch(ctx, phase, head.group(1),
                                             session, [None], fresh=True)
    # A brief past the reader budget: a slice return left by an earlier dispatch
    # at this head is dropped, so this round is the one the last slice completes.
    for held in slice_return_paths(ctx, phase["id"], head.group(1)):
        os.remove(held)
    return phase_review_session_dispatch(
        ctx, phase, head.group(1), session,
        [(int(n), int(total)) for n, total, _path in cut], fresh=True)


# --- the phase review as a reviewer session ------------------------------------
# Under a writer session the phase reviewer is what the per-task reviewer is: a
# headless session `run-agent-session.py --role reviewer` runs, at phase level,
# with the review skill the phase resolves (`session_skills`), whose return the
# drive files from the session's last message once the saved stream shows a
# tool call (`session_outcome`). A brief cut into slices is one session per
# slice, each kept under a key of its own, so one slice's redispatch spends
# nothing of another's. The dispatches are read back from the hand-outs and
# records on disk every time (`writer_state`), as
# the per-task reviewer's are, so a deleted state directory never hands a new session a
# record an earlier one wrote, and a session still out is waited on.
PHASE_REVIEW_KEY = "phaseReviewSession"
# The fields of a phase reviewer node's state that count one round's
# redispatches: a new round - a brief written again - starts them afresh.
PHASE_REVIEW_ROUND_FIELDS = ("redispatched", "unread", "unreadSessions", "refused")


def phase_review_node(phase, head, part=None):
    """The record a phase reviewer session is kept under: the phase, at the
    brief's HEAD, and for slice `part` (`(n, total)`) that slice of that many
    - a review at a moved HEAD, another slice, or the same number of a brief
    cut another way is a record of its own."""
    return {"id": phase["id"], "startedAt": "review-%s%s" % (
        head, "" if part is None else "-slice%dof%d" % part)}


def phase_review_key(part):
    """The state key `part`'s sessions are kept under."""
    return PHASE_REVIEW_KEY if part is None else "%s.slice%dof%d" % (
        (PHASE_REVIEW_KEY,) + tuple(part))


def phase_review_held(ctx, phase, head, part):
    """`(node, key, held)` for `part`'s sessions at `head`, read off the
    disk (`writer_state`)."""
    node, key = phase_review_node(phase, head, part), phase_review_key(part)
    return node, key, writer_state(ctx, node, key)


def phase_review_session_dispatch(ctx, phase, head, session, parts,
                                  fresh=False, refused=None):
    """The phase reviewer sessions for the brief at `head`, one per `parts`
    entry - None for a whole brief, `(n, total)` for a slice: each prompt is
    the Agent dispatch's own words for that brief, then
    `REVIEWER_SESSION_RULE` - and, for a session dispatched again over a
    return the filing refused, what the refusal said (`refused`) - written
    beside the sessions; each command names the reviewer role at phase level,
    on the reviewer session's model, with the review skill the phase resolves
    when the session runner can load it - and a warning naming one it cannot
    (`runner_review_skill`), which is left out rather than handed to a session
    that would refuse to start. Each dispatch's sequence goes on past every
    record on disk; `fresh` - a new round of the review - starts its
    redispatch counts afresh. A writer setting that does not read is a stop
    that says so, never a session on a default."""
    if not session:
        return _stopped(ctx, "the phase reviewer session for %s cannot be "
                        "dispatched: the writer setting no longer reads "
                        "(%s); set executor.%s again" % (
                            phase["id"], writer_setting(ctx["config"])[1]
                            or "executor.%s is not set" % (WRITER_BUDGET_KEY,),
                            WRITER_BUDGET_KEY))
    setting, problem = reviewer_session_setting(phase, session)
    if problem:
        return _stopped(ctx, problem)
    said = []
    for part in parts:
        node, key, held = phase_review_held(ctx, phase, head, part)
        if fresh:
            for field in PHASE_REVIEW_ROUND_FIELDS:
                held.pop(field, None)
            keep_writer(ctx, node, key, held)
        seq = held["seq"]
        prompt = os.path.join(sessions_dir(ctx), "scratch", phase["id"],
                              "review-%s%s.%d.prompt" % (
                                  head[:12], "" if part is None
                                  else ".slice%dof%d" % part, seq))
        os.makedirs(os.path.dirname(prompt), exist_ok=True)
        told = ([] if not refused else [
            "The previous reviewer session's return was not filed - the drive's "
            "filing refused it, in these words:", refused,
            "Review again and end your last message with a return object that "
            "answers this."])
        with open(prompt, "w", encoding="utf-8", newline="\n") as fh:
            fh.write("\n\n".join([dispatch_prompt(
                ctx, "phase", phase["id"], None if part is None else part[0]),
                REVIEWER_SESSION_RULE] + told) + "\n")
        _record, argv = open_dispatch(
            ctx, node, 0, lambda record, node=node, prompt=prompt: writer_argv(
                ctx, node, setting, prompt, record, role="reviewer",
                phase_review=True), None, key)
        said.append(writer_said(ctx, phase["id"], setting,
                                project_relative(ctx, prompt), argv,
                                role="reviewer"))
    _skill, left_out = runner_review_skill(ctx, load_phase(ctx)[0], phase,
                                           "phase reviewer session")
    if left_out:
        warn(ctx, left_out)
    return said[0] if len(said) == 1 else wave_said(ctx, said)


def phase_review_parts(ctx, phase, head):
    """`[None]` for a phase brief at `head` written whole, else one `(n,
    total)` per slice it was cut into, read off the record the brief wrote."""
    slices, _why = slices_record(ctx, phase["id"], head)
    if not slices:
        return [None]
    return [(n, len(slices)) for n in range(1, len(slices) + 1)]


def phase_review_shown(ctx, phase, head, part):
    """The `--shown` value the brief - or slice `part` of it - printed on its
    filing command, read off the record it wrote; None when none is held."""
    if part is None:
        pairs, _why = _fr.read_shown_brief(state_root(ctx), phase["id"], head)
    else:
        slices, _why = slices_record(ctx, phase["id"], head)
        mine = (slices or [])[part[0] - 1:part[0]]
        pairs = [(e.get("id"), e.get("commit")) for e in
                 (mine[0].get("shown") or []) if isinstance(e, dict)] \
            if mine and isinstance(mine[0], dict) else None
    return _fr.shown_argument_of(pairs) if pairs else None


def phase_review_resumed(ctx, phase):
    """The head of phase reviewer sessions dispatched at HEAD that the phase's
    sign-off record does not name - one a drive that kept it elsewhere left -
    read back from their hand-outs and records on disk and recorded, or None
    when none was dispatched there. An unrecorded head is not a review never
    dispatched: dispatching again would start a second session beside one
    still out, and the step waits on that one or files what it returned."""
    head = git_head(ctx)
    if not head:
        return None
    found = [held for part in phase_review_parts(ctx, phase, head)
             for _node, _key, held in [phase_review_held(ctx, phase,
                                                         head, part)]
             if held["dispatches"]]
    if not found:
        return None
    hold_signoff(ctx, "the phase review's head", **{REVIEW_HEAD_FIELD: head})
    ctx["did"].append("phase reviewer sessions at %s read back from disk"
                      % (head[:7],))
    return head


def phase_review_body(run, body):
    """`body` with `INVOKED_FIELD` read off the runner's record of `run` - the
    skills its stream shows the session called through the Skill tool - when
    the runner read one: a headless session's word on which skills it used is
    its stream's, not its message's (`skipped_review_skill`). Unchanged when the
    record carries no reading."""
    if not isinstance(body, dict) or run.get("invoked") is None:
        return body
    return dict(body, **{INVOKED_FIELD: list(run["invoked"])})


def _said_text(said):
    """The words of a stop or instruction `submit` returned, as one text."""
    if isinstance(said, dict):
        return "\n".join(said.get("lines") or [])
    return str(said or "")


def phase_review_redispatch(ctx, phase, head, part, node, key, held,
                            why, refused=None):
    """The one redispatch a phase reviewer session that produced no filed
    review is owed - it opened no file, or its return was refused - with the
    reason warned, or the stop once it is spent, naming every such session."""
    if held.get("redispatched", 0) >= MAX_REVIEWER_REDISPATCH:
        return None
    held["redispatched"] = held.get("redispatched", 0) + 1
    keep_writer(ctx, node, key, held)
    warn(ctx, why)
    return phase_review_session_dispatch(
        ctx, phase, head, writer_setting(ctx["config"])[0], [part],
        refused=refused)


def phase_review_session_step(ctx, manifest, phase, head):
    """`(filed, said)` for a phase review at `head` that has filed nothing.
    `(True, None)` once the sessions' returns are filed - each slice's held
    and the last one filing the phase return, through `submit` as an Agent's
    would, its skills read off the runner's record (`phase_review_body`).
    `(None, said)`: the wait while a session's record is empty; its one
    redispatch when its stream holds no tool call, or when the filing refused
    its return - the refusal recorded against that dispatch and handed to the
    next session; then a stop naming the unread sessions, or the
    no-phase-review-return decision naming the refusal, whose `redispatch`
    starts a new round; or the stop for a stream the drive cannot count in.
    `(None, None)` when no session was dispatched at this head - the Agent
    route - or one ended with no result or no return object, which the caller
    asks as no-phase-review-return."""
    parts = phase_review_parts(ctx, phase, head)
    nodes = [(part,) + phase_review_held(ctx, phase, head, part)
             for part in parts]
    if not any(held["dispatches"] for _part, _node, _key, held in nodes):
        return None, None
    for part, node, key, held in nodes:
        if part is not None and os.path.exists(
                slice_return_paths(ctx, phase["id"], head, part[0])):
            continue
        if not held["dispatches"]:
            return None, None
        named = phase["id"] if part is None else "%s slice %d/%d" % (
            phase["id"], part[0], part[1])
        seq = held["dispatches"][-1]["seq"]
        refusal = [r for r in held.get("refused") or [] if r.get("seq") == seq]
        if refusal:
            return None, refused_review_decision(ctx, phase, head, named,
                                                 refusal[0])
        kind, what = session_outcome(held)
        if kind == "wait":
            return None, wait_said(ctx, phase["id"], project_relative(
                ctx, what["record"]), what.get("argv") or [],
                "wait-reviewer-session")
        if kind == "no-result":
            return None, None
        if kind == "uncountable":
            return None, _stopped(ctx, "%s's phase reviewer session %s left a "
                                  "stream the drive cannot count tool calls in "
                                  "(%s), so whether it opened a file is not "
                                  "known and nothing was filed" % (
                                      named, what[0]["session"], what[1]))
        if kind == "unread":
            held["unreadSessions"] = list(held.get("unreadSessions", [])) \
                + [what["session"]]
            again = phase_review_redispatch(
                ctx, phase, head, part, node, key, held,
                "%s's phase reviewer session %s opened no file - its saved "
                "stream holds no tool call - so its review is cannot-tell and "
                "nothing was filed" % (named, what["session"][:8]))
            if again is not None:
                return None, again
            return None, _stopped(ctx, "%s's phase reviewer sessions %s opened "
                                  "no file, so no review is on record "
                                  "(cannot-tell) and there is no third "
                                  "dispatch; read the phase's diff and file the "
                                  "phase reviewer's return by hand" % (
                                      named, " and ".join(held["unreadSessions"])))
        run, text = what
        body = phase_review_body(run, return_object(text))
        if body is None:
            return None, None
        code, said = submit(ctx, manifest, argparse.Namespace(
            id=phase["id"], role="reviewer", head=head,
            slice=None if part is None else "%d/%d" % part,
            shown=phase_review_shown(ctx, phase, head, part)), None,
            json.dumps(body, indent=2) + "\n")
        if code != E_OK:
            # The session has ended: a refusal telling it to end on another
            # return reaches nobody, so the refusal is recorded against this dispatch
            # and the next session is handed it.
            ctx.pop("stop", None)
            words = _clip(_said_text(said).strip(), 1200)
            held["refused"] = list(held.get("refused") or []) + [
                {"seq": seq, "session": run["session"], "why": words}]
            keep_writer(ctx, node, key, held)
            again = phase_review_redispatch(
                ctx, phase, head, part, node, key, held,
                _clip("%s's phase reviewer session %s ended on a return the "
                      "filing refused, so nothing was filed: %s" % (
                          named, run["session"][:8], words), 300), words)
            if again is not None:
                return None, again
            return None, refused_review_decision(ctx, phase, head, named,
                                                 held["refused"][-1])
        ctx["did"].append("%s's phase reviewer session %s filed "
                          "(total_cost_usd=%s)" % (named, run["session"][:8],
                                                   run["cost"]))
    return True, None


def refused_review_decision(ctx, phase, head, named, refusal):
    """The no-phase-review-return decision over a session's return the filing
    refused once its redispatch is spent: the refusal named in a warning, and
    the decision's own answers - `redispatch` starts a new round."""
    warn(ctx, _clip("%s's phase reviewer session %s ended on a return the "
                    "filing refused, and its redispatch is spent: %s" % (
                        named, str(refusal.get("session") or "?")[:8],
                        refusal.get("why") or "no words kept"), 300))
    return decision(ctx, "no-phase-review-return", None, head[:12])


# --- a phase review cut into slices ---------------------------------------------
def state_root(ctx):
    """The state directory the briefs and the drive's working files sit under: the one
    `next` resolved, or - for `submit`, which resolves no phase first - the
    hooks' own reading of it for this project."""
    if "stateDir" not in ctx:
        hc = _loader.load_hooks_config(modname="audit__config")
        ctx["stateDir"] = str(hc.state_dir(pathlib.Path(ctx["project"]),
                                           ctx["config"] or {}))
    return ctx["stateDir"]


def slice_return_paths(ctx, phase_id, head, number=None):
    """The slice returns held for the phase brief at `head`, in slice order -
    or, with `number`, the one path that slice's return is held at."""
    base = _fr.shown_brief_path(state_root(ctx), phase_id, head)[:-len(".json")]
    if number is not None:
        return "%s.slice%d.return.json" % (base, number)
    folder, name = os.path.split(base)
    try:
        names = sorted(n for n in os.listdir(folder)
                       if n.startswith(name + ".slice") and n.endswith(".return.json"))
    except OSError:
        return []
    return [os.path.join(folder, n) for n in names]


def slices_record(ctx, phase_id, head):
    """`(slices, None)` - the `slices` list the phase brief at `head` recorded
    beside its shown set - or `(None, why)` when it was not written as slices."""
    path = _fr.shown_brief_path(state_root(ctx), phase_id, head)
    try:
        with open(path, "r", encoding="utf-8") as fh:
            body = json.load(fh)
    except (OSError, ValueError) as exc:
        return None, "the record of the brief at head %s cannot be read (%s)" % (
            head[:12], exc)
    slices = body.get("slices") if isinstance(body, dict) else None
    if not isinstance(slices, list) or not slices:
        return None, ("the phase brief at head %s was not written as slices, so "
                      "`--slice` has nothing to file against" % (head[:12],))
    return slices, None


def aggregate_slice_returns(bodies):
    """The one phase return the slice returns `bodies` make, in slice order:
    their findings and pre-existing findings numbered afresh (every slice
    numbers from one), their `tasks` entries joined, the verdict `findings` when
    any slice found something, the intent of the slice that answered worst
    - its notes and missing inputs joined - standing for the phase, and the
    skills the slices named as invoked, each once, where any named one, and
    each distinct reason a slice gave for a review skill it could not load."""
    def joined(key):
        items = [item for body in bodies for item in body.get(key) or []]
        return [dict(item, id=n) for n, item in enumerate(items, 1)]

    def rank(intent):
        word = intent.get("answer")
        return (INTENT_WORST_FIRST.index(word) if word in INTENT_WORST_FIRST
                else len(INTENT_WORST_FIRST))

    intents = [body.get("intent") or {} for body in bodies]
    intent = dict(min(intents, key=rank))
    intent["note"] = " | ".join("slice %d: %s" % (n, one.get("note") or "")
                                for n, one in enumerate(intents, 1))
    if any("missing" in one for one in intents):
        intent["missing"] = sorted(set(m for one in intents
                                       for m in one.get("missing") or []))
    findings = joined("findings")
    out = {"findings": findings, "intent": intent,
           "verdict": "findings" if findings or any(
               body.get("verdict") == "findings" for body in bodies) else "clean",
           "tasks": [entry for body in bodies for entry in body.get("tasks") or []]}
    if any("preExisting" in body for body in bodies):
        out["preExisting"] = joined("preExisting")
    named = [str(n) for body in bodies for n in body.get(INVOKED_FIELD) or []]
    if named:
        out[INVOKED_FIELD] = [n for i, n in enumerate(named) if n not in named[:i]]
    said = [r for r in (unavailable_reason(body) for body in bodies) if r]
    if said:
        out[UNAVAILABLE_FIELD] = " | ".join(
            r for i, r in enumerate(said) if r not in said[:i])
    return out


def take_slice(ctx, phase, args, body):
    """`(aggregated, None)` once this slice's return is the last of its brief's,
    `(None, None)` while others are outstanding, or `(None, stop)` when the
    return is refused - nothing held then. A slice return is held to what its
    slice recorded: the `--shown` set it was briefed with and an entry for each
    task it is owed, no other."""
    spec = _SLICE_SPEC.match(args.slice or "")
    head = whole_head(ctx, args.head)
    if not spec or not head:
        return None, _stopped(ctx, "`--slice` is `<n>/<total>` and goes with the "
                              "`--head` the slice's brief prints. Nothing filed.")
    number, total = int(spec.group(1)), int(spec.group(2))
    record, why = slices_record(ctx, phase["id"], head)
    if record is None:
        return None, _stopped(ctx, "%s. Nothing filed." % (why,))
    if total != len(record) or not 1 <= number <= total:
        return None, _stopped(ctx, "slice %s names no slice of the %d that brief "
                              "was written as. Nothing filed." % (args.slice, len(record)))
    mine = record[number - 1]
    held = slice_return_paths(ctx, phase["id"], head, number)
    if os.path.exists(held):
        return None, _stopped(ctx, "slice %d/%d of the review at head %s is "
                              "already filed and stays as filed. Nothing filed."
                              % (number, total, head[:12]))
    given, bad = (_fr.parse_shown(args.shown) if args.shown is not None
                  else (None, None))
    recorded = [(e.get("id"), e.get("commit")) for e in mine.get("shown") or []]
    refusal = bad or _fr.shown_brief_refusal(
        recorded, given, _fr.shown_brief_path(state_root(ctx), phase["id"], head),
        head)
    problems = [refusal] if refusal else []
    entries = [e for e in body.get("tasks") or [] if isinstance(e, dict)]
    answered = sorted(str(e.get("id")) for e in entries)
    if answered != sorted(mine.get("owed") or []):
        problems.append("the `tasks` entries answer %s and slice %d/%d is owed "
                        "%s" % (", ".join(answered) or "no task", number, total,
                                ", ".join(mine.get("owed") or []) or "no task"))
    problems += submitted_shape("reviewer", body, [])
    if problems:
        return None, _stopped(ctx, "the slice return does not file. Nothing "
                              "filed:\n%s" % ("\n".join("  " + p for p in problems)))
    write_json_atomic(held, body)
    ctx["did"].append("slice %d/%d of the phase review held" % (number, total))
    bodies = []
    for n in range(1, total + 1):
        try:
            with open(slice_return_paths(ctx, phase["id"], head, n), "r",
                      encoding="utf-8") as fh:
                bodies.append(json.load(fh))
        except (OSError, ValueError):
            return None, None
    ctx["did"].append("all %d slices in, one phase return aggregated" % (total,))
    return aggregate_slice_returns(bodies), None


def filed_at_head(ctx, phase):
    """HEAD, recorded as the phase review's head, when a return is already
    filed there; None when none is.

    A SIGN-OFF RECORD NAMING NO HEAD DOES NOT MEAN NO REVIEW: the sign-off verb
    can be run by hand after the review filed, or the review filed before the
    head was recorded on the phase. The filing verb refuses a second review at
    the same head, so dispatching again would pay for a review whose return can
    never be filed, while the triage read the first one anyway."""
    head = git_head(ctx)
    review, problem = (_fr.phase_return_at(ctx["evidence"], phase, head)
                       if head else (None, None))
    if review is None and problem is None:
        return None
    hold_signoff(ctx, "the phase review's head", **{REVIEW_HEAD_FIELD: head})
    ctx["did"].append("phase review filed at %s read" % (head[:7],))
    return head


def _finding_key(finding):
    """A finding as `finding` records it, less the id the plan allocates."""
    return tuple((finding.get(field) or "").strip()
                 if isinstance(finding.get(field), str) else ""
                 for field in _phases.FINDING_FIELDS if field != "id")


def findings_held(phase, found):
    """True when the phase's recorded review already holds every finding in
    `found` - as many times as `found` lists it - so recording them again
    would double them: `finding` appends, it does not deduplicate. False for
    an empty `found`, which has nothing to mark."""
    found = [f for f in found if isinstance(f, dict)]
    if not found:
        return False
    held = [_finding_key(f) for f in (phase.get("review") or {}).get("findings")
            or [] if isinstance(f, dict)]
    for key in [_finding_key(f) for f in found]:
        if key not in held:
            return False
        held.remove(key)
    return True


def record_findings(ctx, phase, found):
    """Every finding of the phase review, recorded in ONE `finding` call; None,
    or the stop."""
    _out, stop = _verb_or_stop(ctx, "audit-task.py", [
        "finding", phase["id"], ctx["manifest"], "--project-dir", ctx["project"],
        "--findings-file", "-"], stdin=json.dumps(found))
    return stop


def open_findings(phase):
    """The phase review's findings still open, in plan order. What open means
    is `_manifest_phases.open_findings` and nothing here restates it: a finding
    whose fix task never landed (closed --no-change, cancelled) is open to the
    verb, so it is offered for a disposition the verb will accept."""
    return [f for f in _phases.open_findings(phase) if f.get("id")]


# The fields of an open finding the triage carries in its pending decision.
TRIAGE_FINDING_KEYS = ("id", "severity", "file", "issue", "fixTask")


def live_fix_task(phase, finding):
    """The task the finding's `fixTask` names while it is still to run -
    pending or in progress - else None. A fix task that never landed (closed
    --no-change, cancelled) leaves the finding open for a disposition; a live
    one is the finding's answer, still being carried out."""
    tid = finding.get("fixTask")
    if not tid:
        return None
    return next((t for t in _tasks(phase) if t.get("id") == tid
                 and t.get("status") in ("pending", "in_progress")), None)


def triage_findings(phase):
    """`(offered, handed)` - the open findings the triage offers a word on,
    and those already handed to a live fix task, which it offers neither `fix`
    nor a sign-off disposition: their answer is the task, and the drive runs
    it before the triage comes back."""
    offered, handed = [], []
    for finding in open_findings(phase):
        entry = dict((k, finding.get(k)) for k in TRIAGE_FINDING_KEYS)
        (handed if live_fix_task(phase, finding) else offered).append(entry)
    return offered, handed


def _clip(text, width):
    data = (text or "").encode("utf-8")
    if len(data) <= width:
        return text or ""
    return data[:max(width - 3, 0)].decode("utf-8", "ignore") + "..."


def render_triage(ctx, pending):
    """The triage decision: each open finding with its options, a fix task's
    predicted price with its basis, each reviewer answer a human settles, each
    fix task no review saw, and how to answer. Sign-off is not offered while an
    answer waits on a human."""
    found = pending.get("findings") or []
    answers = pending.get("answers") or []
    after = pending.get("fixesAfter") or []
    head = step_text("decide-triage", phase=ctx["phase"], why=pending.get("why") or "")
    lines = head[:1] + finding_lines(found, pending)
    lows = carry_ids(pending)
    for a in answers:
        lines.append(_clip("  %s %s - %s" % (a.get("who"), a.get("what"),
                                             a.get("note") or "no note"),
                           TRIAGE_LINE_BYTES - len(" [accept]")) + " [accept]")
    if after:
        lines.append(_clip("  %s: fix task(s) closed after the review's head %s, "
                           "their diff unreviewed [re-review|sign-off]" % (
                               ", ".join(after), pending.get("head") or "?"),
                           TRIAGE_LINE_BYTES))
    if found:
        lines.append(_clip("  a fix task: %.2f-%.2f USD-eq predicted (%s)" % (
            FIX_TASK_PREDICTED + (FIX_TASK_PRICE_BASIS,)), TRIAGE_LINE_BYTES))
    if lows:
        lines.append(_clip("answer: next %s --answer carry --to <task or bug id> "
                           "(recommended for the low finding(s): %s)" % (
                               ctx["phase"], ", ".join(lows)), TRIAGE_LINE_BYTES))
    fixable = [f.get("id") for f in found if fix_takes(f)]
    if fixable:
        lines.append(_clip("answer: next %s --answer fix --fix <id>[,<id>] (of: "
                           "%s)" % (ctx["phase"], ", ".join(fixable)),
                           TRIAGE_LINE_BYTES))
    if found:
        lines.append("answer: next %s --answer leave --fix <id>[,<id>] --reason "
                     "<why it stays open>" % (ctx["phase"],))
    if after:
        lines.append("answer: next %s --answer re-review" % (ctx["phase"],))
    if answers:
        lines.append("answer: next %s --answer accept|decline --reason <the "
                     "human's word on each>" % (ctx["phase"],))
    else:
        lines.append("answer: next %s --answer sign-off --reason <the summary>%s" % (
            ctx["phase"], " (a finding left is kept as recorded)" if found else ""))
    parts = (["%d finding(s) open" % (len(found),)] if found else ["no finding open"])
    if answers:
        parts.append("%d answer(s) a human settles" % (len(answers),))
    if after:
        parts.append("%s closed after the review's head" % (", ".join(after),))
    clean = not (found or answers or after)
    return instruction("decide", lines + head[1:]
                       + ([ANSWERS_RULE] if answers else []), signal_of(
        "decide-triage", ctx["phase"], "triage: %s" % ("; ".join(parts),),
        "next %s --signal --answer sign-off --reason <the summary>"
        % (ctx["phase"],) if clean else explain_command(ctx, ctx["phase"])))


def finding_lines(found, pending, offer=True):
    """One line per open finding with the answers it takes - a low offers
    `carry` first, the answer the triage recommends for it; none with `offer`
    False, where the decision's own answer line is the only one - then one per
    finding handed to a fix task still to run, one per finding a `carry`
    answer already handed on and one per finding a `leave` answer kept open.
    `fix` is offered only where `fix_takes` says the answer takes it. The
    options are appended after the bound, so a long issue is cut and its
    options never are."""
    lines = []
    for f in found:
        words = ((["carry"] if f.get("severity") == CARRY_SEVERITY else [])
                 + (["fix"] if fix_takes(f) else []) + ["leave"])
        options = " [%s]" % ("|".join(words),) if offer else ""
        lines.append(_clip("  %s %s %s - %s" % (
            f.get("id"), f.get("severity"), f.get("file"), f.get("issue")),
            TRIAGE_LINE_BYTES - len(options)) + options)
    for f in pending.get("handed") or []:
        lines.append(_clip("  %s %s - handed to %s, which runs before sign-off"
                           % (f.get("id"), f.get("severity"), f.get("fixTask")),
                           TRIAGE_LINE_BYTES))
    for f in pending.get("carried") or []:
        lines.append(_clip("  %s - carried to %s, recorded so at sign-off"
                           % (f.get("id"), f.get("to")), TRIAGE_LINE_BYTES))
    for f in pending.get("noted") or []:
        lines.append(_clip("  %s - a note, not a block: %s" % (f.get("id"), f.get("why")),
                           TRIAGE_LINE_BYTES))
    for f in pending.get("left") or []:
        lines.append(_clip("  %s - left open, recorded so at sign-off: %s"
                           % (f.get("id"), f.get("why")), TRIAGE_LINE_BYTES))
    return lines


def render_round_cap(ctx, pending):
    """The round cap's one question: the findings still open, each fix no
    review saw, what the rounds cost and on what basis, and the three answers
    on one line."""
    head = step_text("decide-round-cap", phase=ctx["phase"],
                     why=pending.get("why") or "")
    lines = head[:1] + finding_lines(pending.get("findings") or [], pending,
                                     offer=False)
    after = pending.get("fixesAfter") or []
    if after:
        lines.append(_clip("  %s: fix task(s) closed after the review's head %s, "
                           "their diff unreviewed" % (
                               ", ".join(after), pending.get("head") or "?"),
                           TRIAGE_LINE_BYTES))
    lines += list(pending.get("cost") or [])
    lines.append("answer: next %s --answer carry --to <task or bug id> --reason "
                 "<the summary> | one-more-round | sign-off --reason <the "
                 "summary>" % (ctx["phase"],))
    return instruction("decide", lines + head[1:], signal_of(
        "decide-round-cap", ctx["phase"], "round-cap: %s" % (pending.get("why") or "",),
        explain_command(ctx, ctx["phase"])))


def filed_review_rounds(ctx, phase):
    """How many phase reviews `phase` has filed: one return per round, keyed on
    the head its brief named, so the count survives the state directory."""
    return len(_fr.phase_returns(ctx["evidence"], phase["id"], phase))


def review_rounds(ctx, phase):
    """`(rounds, cap, problem)` - the phase reviews filed so far, counted off
    the filed returns, and the cap sign-off stops at: `review.maxRounds`,
    raised by each `one-more-round` the phase's sign-off record counts."""
    base, problem = _config_rules.review_max_rounds(ctx["config"])
    if problem:
        return None, None, problem
    extra = extra_rounds(_fr.phase_signoff(phase))
    return filed_review_rounds(ctx, phase), base + extra, None


def extra_rounds(held):
    """The `one-more-round` answers sign-off record `held` counts, 0 for none."""
    extra = held.get(EXTRA_ROUNDS_FIELD)
    return extra if isinstance(extra, int) and not isinstance(extra, bool) \
        and extra > 0 else 0


# The `--by task` key `audit-usage.py` files a row under when it names no task:
# the phase's own turns - its reviews and the main loop's - rather than a task's.
NO_TASK_KEY = "--"


def rounds_cost_lines(ctx, phase):
    """What the review rounds have cost so far, read from the usage ledger by
    phase through `audit-usage.py --phase --json` - the one reader every cost
    surface prices through: the phase's rows with no task (its reviews and the
    main loop's own turns) and its fix tasks' rows, with the rate basis beside
    the figure, the tokens no rate covers said to be unpriced, and a ledger
    that is absent or unreadable said so."""
    code, out, err = run_verb(ctx, "audit-usage.py", [
        ctx["manifest"], "--phase", phase["id"], "--json", "--project-dir",
        ctx["project"]])
    try:
        usage = json.loads(out) if code == 0 else None
    except ValueError:
        usage = None
    if not isinstance(usage, dict):
        return ["  rounds' cost: not known - audit-usage.py exit %d: %s" % (
            code, _clip(_excerpt.reason_of(err, out) or "no output", 80))]
    fixers = set(t.get("id") for t in _tasks(phase) if _fr.is_fix_task(t, phase))
    slots = [slot for key, slot in (usage.get("byTask") or {}).items()
             if key == NO_TASK_KEY or key in fixers]
    rows = sum(slot.get("msgs") or 0 for slot in slots)
    tokens = sum(slot.get("tokens") or 0 for slot in slots)
    unpriced = sum(slot.get("unpricedTokens") or 0 for slot in slots)
    if not slots:
        return ["  rounds' cost: not known - the usage ledger%s attributes "
                "nothing to %s's reviews or fix tasks" % (
                    "" if usage.get("ledgerDir") else " (none found)",
                    phase["id"])]
    if unpriced and unpriced >= tokens:
        return ["  rounds' cost: unpriced - %d token(s) over %d message(s), on "
                "models no rate covers" % (unpriced, rows)]
    cost = sum(slot.get("costUSD") or 0.0 for slot in slots)
    return ["  rounds' cost so far: %.2f USD-eq over %d message(s) of the "
            "phase's reviews, main loop and fix tasks%s" % (
                cost, rows, "; %d token(s) unpriced" % (unpriced,)
                if unpriced else ""),
            "  priced at %s" % (usage.get("rateBasis")
                                or "a rate basis audit-usage.py did not name",)]


def round_wanted(still, after):
    """Whether the triage would ask for another review round: a fix closed
    since the last review owes one, or a med-or-worse finding is still open,
    whose fix would. Open lows are carried, which needs no round."""
    return bool(after) or any(f.get("severity") != CARRY_SEVERITY for f in still)


def _answered_open(held, field, phase):
    """`{finding id: value}` of the answers sign-off record `held` holds under
    `field` whose finding is still open - one fixed or dispositioned since is
    no longer answered there."""
    held = held.get(field) if isinstance(held.get(field), dict) else {}
    open_ids = set(f.get("id") for f in open_findings(phase))
    return dict((fid, to) for fid, to in held.items() if fid in open_ids)


def carried_now(held, phase):
    """`{finding id: target}` of the `carry` answers whose finding is still
    open."""
    return _answered_open(held, CARRIED_FIELD, phase)


def left_now(held, phase):
    """`{finding id: the human's reason}` of the triage's `leave` answers whose
    finding is still open: what the triage offers no word on again and
    sign-off records as accepted open in those words."""
    return _answered_open(held, LEFT_FIELD, phase)


def triage(ctx, manifest, phase):
    """The phase review, its findings and the triage: the dispatch, a decision,
    or a stop. A review filed at the marked head is dispatched afresh when a
    task added since is owed its answers - the sign-off verb would refuse a
    triage over a review that never saw it.

    ITS FINDINGS ARE RECORDED ONCE: `finding` appends rather than
    deduplicates, so the head whose findings were recorded is kept on the
    sign-off record (`FINDINGS_AT_FIELD`), and a review the plan's review
    already holds whole (`findings_held`) - recorded before that head was kept
    - is not recorded again either. The plan alone cannot say it: a fix task
    closing rewrites its finding there, so the held findings stop matching the
    return they came from."""
    held = signoff_held(ctx)
    head = held.get(REVIEW_HEAD_FIELD)
    if not head:
        due, problem = review_due(ctx, manifest, phase)
        if problem:
            return _stopped(ctx, problem)
        head = filed_at_head(ctx, phase) if due else None
        if due and not head:
            head = phase_review_resumed(ctx, phase)
        if due and not head:
            return dispatch_phase_review(ctx, phase)
    review = None
    if head:
        review, problem = _fr.phase_return_at(ctx["evidence"], phase, head,
                                              journal_rows(ctx))
        if problem:
            return _stopped(ctx, problem)
        if review is None:
            took, said = phase_review_session_step(ctx, manifest, phase,
                                                   head)
            if said is not None:
                return said
            if took:
                manifest, phase = load_phase(ctx)
                review, problem = _fr.phase_return_at(
                    ctx["evidence"], phase, head, journal_rows(ctx))
                if problem:
                    return _stopped(ctx, problem)
        if review is None:
            return decision(ctx, "no-phase-review-return", None, head[:12])
        found = review.get("findings") or []
        if found and held.get(FINDINGS_AT_FIELD) != head:
            if not findings_held(phase, found):
                stop = record_findings(ctx, phase, found)
                if stop is not None:
                    return stop
                ctx["did"].append("%d finding(s) of the phase review filed"
                                  % (len(found),))
            hold_signoff(ctx, "the head whose findings are recorded",
                         **{FINDINGS_AT_FIELD: head})
            manifest, phase = load_phase(ctx)
        owed, problem = owed_tasks(ctx, phase)
        if problem:
            return _stopped(ctx, problem)
        if owed:
            ctx["did"].append("phase review again: %s owed" % (", ".join(owed[:3]),))
            return dispatch_phase_review(ctx, phase)
    held = review_findings_step(ctx, phase, review)
    if held is not None:
        return held
    manifest, phase = load_phase(ctx)
    still, handed = triage_findings(phase)
    answered = signoff_held(ctx)
    carried = carried_now(answered, phase)
    noted = noted_now(ctx, phase, git_head(ctx), review is not None)
    left = left_now(answered, phase)
    still = [f for f in still if f.get("id") not in carried
             and f.get("id") not in noted and f.get("id") not in left]
    # A settlement counts for the content it was given for: an answer settled
    # by name alone is put to the human again, so its accept records the
    # signature the sign-off verb honours.
    settled = _fr.settlement_block(answered.get(_fr.SETTLED_FIELD),
                                   "of phase %s's sign-off" % (phase["id"],))
    answers = [a for a in human_answers(ctx, phase)
               if (a["key"], a["sha256"]) not in settled["pairs"]]
    after = fixes_after(ctx, phase, head) if head else []
    said = ("the phase review returned `%s`" % ((review or {}).get("verdict")
                                                 or "no verdict",)
            if review is not None else "no phase review is due")
    extra = {"findings": still, "handed": handed, "answers": answers,
             "fixesAfter": after, "head": (head or "")[:12],
             "carried": [{"id": fid, "to": to}
                         for fid, to in sorted(carried.items())],
             "noted": [{"id": fid, "why": why} for fid, why in sorted(noted.items())]}
    if left:
        extra["left"] = [{"id": fid, "why": why} for fid, why in sorted(left.items())]
    reason = ctx.pop("advance") if ctx.get("advance") is not None else None
    sent, _none = _triage_plan("advance", {
        "advance": reason is not None,
        "advanceApplies": lambda: advance_applies(review, extra)})
    if sent == "advance":
        ctx["did"].append("sign-off answered in advance")
        return apply_phase_answer(ctx, manifest, phase, dict(
            extra, decision="triage", task=None, start=None, why=said),
            ADVANCE_ANSWER, reason, ())
    if sent == "not-applied":
        ctx["did"].append(ADVANCE_NOT_APPLIED % (
            "the triage below has more than one answer",))
    tail, told = _triage_plan("tail", {
        "rounds": lambda: review_rounds(ctx, phase),
        "still": still, "after": after, "answers": answers, "said": said})
    if tail == "stop":
        return _stopped(ctx, told)
    if tail == "round-cap":
        # THE LOOP STOPS HERE, ONCE: another round is wanted and the cap is
        # spent, so the human is asked whether it is worth one - with what is
        # open and what the rounds cost - rather than offered `fix` and
        # `re-review` again. A reviewer answer waiting on a human is settled
        # at the triage first: no answer here would settle it.
        return decision(ctx, "round-cap", None, told["why"], extra=dict(
            extra, rounds=told["rounds"], cap=told["cap"],
            cost=rounds_cost_lines(ctx, phase)))
    return decision(ctx, "triage", None, told["why"], extra=extra)


def advance_applies(review, triage_fields):
    """Whether a triage holding `triage_fields` admits `sign-off` as its one
    answer, so a sign-off sent before it was printed can be applied: a filed
    review whose verdict is `clean`, no finding open, no reviewer answer
    waiting on a human, and no fix task closed after the review's head. Each
    of those is what `fix`, `accept`, `decline` or `re-review` would act on
    (`answer_refusal`, `triage_refusal`); with none of them, those four are
    refused and only `sign-off` is left."""
    return (review is not None and review.get("verdict") == "clean"
            and not triage_fields.get("findings")
            and not triage_fields.get("answers")
            and not triage_fields.get("fixesAfter"))


def advance_admissible(phase):
    """Whether a sign-off sent with no decision pending is taken as an answer in
    advance: every task of the phase is terminal and the phase is not signed
    off yet, so the next step is the triage it answers. Anywhere else no
    triage is due, and the call is refused as answering nothing."""
    return (not signed_off(phase)
            and all(t.get("status") in _mio.TERMINAL for t in _tasks(phase)))


def fix_tests(fid, finding):
    """The `tests` block a fix task over `finding` is added with, or None to
    leave the mode to the verb. A finding whose `file` names only test files -
    a missing case, a pin over code already at HEAD - is resolved by adding a
    case, which passes at HEAD with or without the fix: no red can be shown
    first, so it is `regression`, its red shown by restoring the old code in a
    scratch copy. The verb would give a test file that does not exist yet
    `tdd`, which the red-first helper rightly refuses."""
    paths = _phases.gate_entry_paths(finding.get("file") or "")
    if not paths or not all(_fr.is_test_path(p) for p in paths):
        return None
    return {"mode": "regression",
            "add": ["%s: the case %s asks for, locking the behaviour at HEAD"
                    % (p, fid) for p in paths]}


def add_fix_tasks(ctx, phase, fixes):
    """A task for each named finding, every one in ONE `audit-task.py add
    --from-file -` call; None, or the stop.

    THE BATCH GOES ON STDIN, WHERE NO VALUE IS A FLAG. A finding's issue and
    resolution are free text, and passed one call each as `--description` the
    argv prose check refused a text holding ` :400` part-way through, leaving
    some findings with a task and the rest without. The batch form writes each
    task's `fixes` and each finding's `fixTask` as `--fixes` does, scopes each
    task from every path its finding names, and lands whole or not at all."""
    by_id = dict((f.get("id"), f) for f in open_findings(phase))
    tasks = []
    for fid in fixes:
        found = by_id.get(fid) or {}
        task = {"title": _clip("fix %s: %s" % (fid, found.get("issue") or ""), 80),
                "description": "%s\n\nResolution asked: %s" % (
                    found.get("issue") or "", found.get("resolution") or ""),
                "fixes": [fid]}
        tests = fix_tests(fid, found)
        if tests:
            task["tests"] = tests
        tasks.append(task)
    out, stop = _verb_or_stop(ctx, "audit-task.py", [
        "add", ctx["manifest"], "--project-dir", ctx["project"], "--from-file",
        "-", "--json"], stdin=json.dumps({"phase": {"id": phase["id"]},
                                          "tasks": tasks}))
    if stop is not None:
        return stop
    try:
        added = json.loads(out).get("tasks") or []
    except ValueError:
        added = []
    for i, fid in enumerate(fixes):
        ctx["did"].append("fix task %s added for %s"
                          % (added[i] if i < len(added) else "?", fid))
    return None


# --- a phase-review finding, validated and handed back to its writer ----------
def finding_list(ids):
    """Finding ids as one comma-joined word, `none` for no id: a finding id
    holds no `.`, so `join_ids`' shortening never applies to one."""
    return ",".join(str(i) for i in ids) or "none"


def cited_ranges(file_field):
    """`[(path, first, last)]` - every line range a finding's `file` cites, in
    the spellings a reviewer writes: `path:291-294,308`, `path:L5`,
    `path#L5-L7`, `path line 5`, `path (lines 5-6)`. A path with no line, or a
    word that is no path, cites no line."""
    out = []
    for hit in _CITED.finditer(str(file_field or "").replace("\\", "/")):
        path = hit.group(1)
        if "." not in path and "/" not in path:
            continue
        for part in hit.group(2).replace("L", "").split(","):
            bounds = [int(b) for b in re.split(r"\s*[-–]\s*", part.strip()) if b]
            if bounds and min(bounds) >= 1:
                out.append((path, min(bounds), max(bounds)))
    return out


def commit_hunks(ctx, sha, path, cache=None):
    """`((new, old), None)` - the line ranges `sha`'s own diff of `path` shows,
    on its new side and its old side, in the coordinates of that diff (`git
    show`, the comparison a phase brief prints for the task, three lines of
    context) - or `(None, why)` when git could not say. `cache` keeps one
    answer per `(sha, path)` for the call that passes it."""
    key = (sha, path)
    if cache is not None and key in cache:
        return cache[key], None
    # The cite is project-relative and git reads a pathspec from the checkout's
    # top: one base, through the plan's own pair, or a nested project's path
    # names nothing. A path outside the checkout is in no task's diff.
    top = ctx.get("gitRoot") or ctx["project"]
    spec = _loader.load_hooks_config(modname="audit__config").plan_to_git(
        path, top, ctx["project"])
    if spec is None:
        return ([], []), None
    try:
        done = subprocess.run(
            ["git", "-C", top, "show", "--format=", "--no-color",
             "--no-ext-diff", "--no-renames", sha, "--", spec],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=60)
    except (OSError, subprocess.SubprocessError) as exc:
        return None, "git show could not run (%s)" % (exc,)
    if done.returncode != 0:
        return None, "git show %s -- %s exited %d: %s" % (
            sha[:12], path, done.returncode, _clip(done.stderr.strip(), 160))
    new, old = [], []
    for hit in _HUNK.finditer(done.stdout):
        for side, start, count in ((old, hit.group(1), hit.group(2)),
                                   (new, hit.group(3), hit.group(4))):
            count = 1 if count is None else int(count)
            if count:
                side.append((int(start), int(start) + count - 1))
    if cache is not None:
        cache[key] = (new, old)
    return (new, old), None


def task_commits(phase, carried):
    """`{sha: task id}` - each commit a task of the phase records, and each
    one `carried` names: a commit a task held before a re-open cleared it."""
    held = dict(carried or {})
    held.update((str(t["commit"]), t["id"]) for t in _tasks(phase) if t.get("commit"))
    return held


def reopen_record(ctx, phase):
    """`(carried, handed, None)` off the journal's `task.reopen` rows for the
    phase - `carried` `{sha: task id}`, the commit each re-open cleared, and
    `handed` `{finding id: [task id, ...]}`, one entry per hand-back the drive
    made, read off the reason it writes - or `(None, None, why)` when the
    journal cannot be read. The journal, because the commit a task carried
    is then nowhere else."""
    try:
        rows = _journal_io.read_all(ctx["project"])
    except Exception as exc:                                   # noqa: BLE001
        return None, None, "the journal could not be read (%s)" % (exc,)
    ids = set(t.get("id") for t in _tasks(phase))
    carried, handed = {}, {}
    for row in rows:
        details = row.get("details") if isinstance(row.get("details"), dict) else {}
        tid = details.get("taskId")
        if row.get("action") != TASK_REOPEN or tid not in ids:
            continue
        carried.update((str(c.get("from")), tid) for c in details.get("changes") or []
                       if isinstance(c, dict) and c.get("field") == "commit"
                       and c.get("from"))
        mine = _REOPEN_IDS.match(str(details.get("reason") or ""))
        for fid in (mine.group(1).split(",") if mine else []):
            handed.setdefault(fid, []).append(tid)
    return carried, handed, None


def _overlap(first, last, ranges):
    return sum(max(0, min(last, b) - max(first, a) + 1) for a, b in ranges)


def finding_owners(ctx, commits, finding, cache=None):
    """`(owners, None)` - the tasks whose own diff, as the phase brief showed
    it, holds a line the finding cites, the most cited lines first and then by
    id - or `(None, why)` when git could not say. The cite is read in each
    task's own coordinates, not HEAD's: a later task that moved the lines
    leaves them the earlier task's. A diff's new side is read first; its old
    side - a deleted line, a deleted file - only when no new side holds the
    cite. `[]` when no task's diff holds it, which is no evidence about the
    finding: the caller validates it like any other."""
    ranges = cited_ranges(finding.get("file"))
    new_counts, old_counts = {}, {}
    for sha, tid in sorted(commits.items()):
        for path, first, last in ranges:
            hunks, why = commit_hunks(ctx, sha, path, cache)
            if hunks is None:
                return None, why
            new_counts[tid] = new_counts.get(tid, 0) + _overlap(first, last, hunks[0])
            old_counts[tid] = old_counts.get(tid, 0) + _overlap(first, last, hunks[1])
    counts = new_counts if any(new_counts.values()) else old_counts
    return sorted([t for t, n in counts.items() if n],
                  key=lambda t: (-counts[t], _id_key(t))), None


def held_verdicts(ctx, phase, head):
    """`{finding id: verdict}` the validation pass at `head` gave, read off what
    its newest hand-out keeps (`keep_writer`). A pass at another HEAD is
    another node (`validation_node`), so no verdict is read over code it did
    not judge."""
    held = writer_state(ctx, validation_node(phase, head), VALIDATE_KEY).get(
        VERDICTS_FIELD)
    return dict((fid, v) for fid, v in held.items() if isinstance(v, dict)) \
        if isinstance(held, dict) else {}


def finding_note(phase, handed, finding, verdict, head):
    """Why `finding` is a note and not a block - it is low, or the validation
    pass at `head` withdrew it and no fix it was handed back to holds it, or
    confirmed it as a kind that does not block - else None. `verdict` is the
    pass's word on it (`held_verdicts`), None where no pass judged it."""
    if finding.get("severity") == CARRY_SEVERITY:
        return "a low finding: only a confirmed correctness or requirement " \
            "finding blocks"
    if verdict is None:
        return None
    if verdict.get("verdict") == "withdrawn":
        if fixed_by(phase, handed, finding["id"]):
            return None
        return "the validation pass withdrew it at %s: %s" % (
            head[:12], verdict.get("basis"))
    if verdict.get("kind") not in BLOCKING_KINDS:
        return "the validation pass confirmed it as %s, which does not block: " \
            "%s" % (verdict.get("kind"), verdict.get("basis"))
    return None


def fixed_by(phase, handed, fid):
    """The task a withdrawn finding was fixed by: the last task it was handed
    back to, once that task is done again at a commit of its own - the pass
    then re-read the fix and found the defect gone. None otherwise, and the
    withdrawal is a note."""
    tasks = dict((t["id"], t) for t in _tasks(phase))
    tid = (handed.get(fid) or [None])[-1]
    task = tasks.get(tid) or {}
    return tid if task.get("status") == "done" and task.get("commit") else None


def sort_findings(ctx, phase, head, record):
    """`(sorted, None)` over the open findings no live fix task holds, or
    `(None, why)` when git could not place a confirmed one. `record` is
    `(commits, handed)`: `task_commits` and `reopen_record`'s hand-backs.

    ONE RULE: A FINDING IS A NOTE ONLY ON POSITIVE EVIDENCE - it is low, or the
    validation pass withdrew it, or confirmed it as a kind that does not block.
    The drive failing to place a finding is never a reason: a finding no pass
    has judged at `head` is a `candidate`, whatever it cites. `sorted` holds
    `notes` `{id: why}`, `candidates`, `fixed` `[(finding, task id)]` - withdrawn
    once handed back and re-checked - `blocking` `[(finding, owners)]`, each
    confirmed as a blocking kind in a task's diff, and `unowned`: confirmed as a
    blocking kind in lines no task's diff holds, which only a human settles."""
    commits, handed = record
    out = {"notes": {}, "candidates": [], "fixed": [], "blocking": [], "unowned": []}
    cache, verdicts = {}, held_verdicts(ctx, phase, head)
    for finding in open_findings(phase):
        fid = finding["id"]
        if live_fix_task(phase, finding):
            continue
        verdict = verdicts.get(fid)
        note = finding_note(phase, handed, finding, verdict, head)
        if note is not None:
            out["notes"][fid] = note
        elif verdict is None:
            out["candidates"].append(finding)
        elif verdict.get("verdict") == "withdrawn":
            out["fixed"].append((finding, fixed_by(phase, handed, fid)))
        else:
            owners, why = finding_owners(ctx, commits, finding, cache)
            if owners is None:
                return None, "%s: %s" % (fid, why)
            out["blocking" if owners else "unowned"].append(
                (finding, owners) if owners else finding)
    return out, None


def noted_now(ctx, phase, head, reviewed):
    """`{finding id: why}` of the open findings the sort makes notes of at
    `head` (`finding_note`), over the verdicts the validation pass gave at that
    HEAD, so a note is never shown over code it did not judge. `{}` without a
    writer session, the only route that makes a note - a finding is then
    offered as the triage always offered it - and `{}` unless `reviewed`: a
    phase return is filed at the review's head, which is what the sort reads."""
    writer, problem = writer_setting(ctx.get("config"))
    if problem or not writer or not reviewed or not head:
        return {}
    _carried, handed, why = reopen_record(ctx, phase)
    if why is not None:
        return {}
    verdicts = held_verdicts(ctx, phase, head)
    return dict((f["id"], note) for f in open_findings(phase)
                if not live_fix_task(phase, f)
                for note in [finding_note(phase, handed, f, verdicts.get(f["id"]),
                                          head)] if note is not None)


def read_verdicts(body, ids):
    """`(verdicts, problems)` - `{id: {"verdict", "kind", "basis"}}` from a
    validation session's return object - and what keeps it from answering:
    no `findings` list, an entry for a finding it was not asked about, a word
    outside the vocabulary, a finding answered twice - never the last entry
    winning - or a finding left with no verdict."""
    if not isinstance(body, dict) or not isinstance(body.get("findings"), list):
        return {}, ["its last message ends with no JSON object holding a "
                    "`findings` list"]
    got, problems, seen = {}, [], []
    for entry in body["findings"]:
        fid = str((entry or {}).get("id")) if isinstance(entry, dict) else None
        if fid not in ids:
            problems.append("an entry for %s, which it was not asked about" % (fid,))
            continue
        if fid in seen:
            problems.append("two entries for %s" % (fid,))
            got.pop(fid, None)
            continue
        seen.append(fid)
        verdict, kind = entry.get("verdict"), entry.get("kind")
        if verdict not in FINDING_VERDICTS or (verdict == "confirmed"
                                               and kind not in FINDING_KINDS):
            problems.append("%s answered verdict %r kind %r, not %s with a kind "
                            "of %s" % (fid, verdict, kind, "|".join(FINDING_VERDICTS),
                                       "|".join(FINDING_KINDS)))
            continue
        got[fid] = {"verdict": verdict, "kind": kind,
                    "basis": _clip(str(entry.get("basis") or "no basis given"), 200)}
    missing = [fid for fid in ids if fid not in got]
    if missing:
        problems.append("no verdict for %s" % (", ".join(missing),))
    return got, problems


def stream_reads(stream, project):
    """The project-relative paths a saved stream's `tool_use` blocks read a file
    at: `Read` and `NotebookRead` by their path, `Grep` by a `path` naming a
    file - an absolute path read as the project's own. Empty for a stream
    that cannot be read: no read is shown, and nothing is taken on one."""
    try:
        with open(stream, "r", encoding="utf-8") as fh:
            raw = fh.read()
    except (OSError, TypeError):
        return set()
    out = set()
    for line in raw.splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        message = event.get("message") if isinstance(event, dict) else None
        content = message.get("content") if isinstance(message, dict) else None
        for block in content if isinstance(content, list) else []:
            if not (isinstance(block, dict) and block.get("type") == "tool_use"
                    and block.get("name") in READ_TOOLS):
                continue
            given = block.get("input") if isinstance(block.get("input"), dict) else {}
            for key in ("file_path", "notebook_path", "path"):
                path = given.get(key)
                if isinstance(path, str) and path:
                    if os.path.isabs(path):
                        path = os.path.relpath(os.path.realpath(path),
                                               os.path.realpath(project))
                    out.add(os.path.normpath(path).replace(os.sep, "/"))
    return out


def cited_paths(file_field):
    """Every path a finding's `file` names - with a line or without one."""
    paths = set(path for path, _f, _l in cited_ranges(file_field))
    paths.update(word for word in re.findall(r"[^\s,;:#()]+",
                                             str(file_field or "").replace("\\", "/"))
                 if "." in word or "/" in word)
    return set(os.path.normpath(p).replace(os.sep, "/") for p in paths)


def unread_demotions(candidates, verdicts, reads):
    """The ids of the med-or-worse candidates whose verdict would demote them -
    `withdrawn`, or confirmed as a kind that does not block - while `reads`
    holds no path the finding cites. A low finding is a note without any pass,
    so it needs no read; a confirmation of a blocking kind demotes nothing."""
    out = []
    for finding in candidates:
        verdict = verdicts.get(finding["id"]) or {}
        demotes = (verdict.get("verdict") == "withdrawn"
                   or verdict.get("kind") not in BLOCKING_KINDS)
        if (finding.get("severity") != CARRY_SEVERITY and demotes
                and not cited_paths(finding.get("file")) & set(reads)):
            out.append(finding["id"])
    return out


def validation_node(phase, head):
    """The record a validation pass's sessions are kept under: the phase, at
    one HEAD - a pass at a moved HEAD is a new one."""
    return {"id": phase["id"], "startedAt": "validate-%s" % (head,)}


def validation_dispatch(ctx, phase, head, candidates):
    """The validation session's dispatch: its prompt - every candidate, then
    `VALIDATE_RULE` - written beside the sessions, the reviewer's runner role on
    the reviewer session's model, and the ids it was asked about kept."""
    session, problem = writer_setting(ctx["config"])
    setting, problem = (reviewer_session_setting(phase, session) if session
                        else (None, problem))
    if problem:
        return _stopped(ctx, problem)
    node = validation_node(phase, head)
    ids = [f["id"] for f in candidates]
    seq = writer_state(ctx, node, VALIDATE_KEY)["seq"]
    prompt = os.path.join(sessions_dir(ctx), "scratch", phase["id"],
                          "validate-%s.%d.prompt" % (head[:12], seq))
    lines = [VALIDATE_HEAD % {"phase": phase["id"], "head": head[:12]}, "",
             "phase base: %s" % (phase.get("baseRef")
                                 or "not recorded (phase.baseRef is absent)",),
             "task commits (git show <commit> is a task's own diff):"]
    lines += ["  %s %s" % (t["id"], t.get("commit") or "no commit")
              for t in _tasks(phase)]
    lines.append("")
    for f in candidates:
        lines += ["- %s %s %s: %s" % (f["id"], f.get("severity"), f.get("file"),
                                      f.get("issue")),
                  "  resolution asked: %s" % (f.get("resolution") or "none",)]
    os.makedirs(os.path.dirname(prompt), exist_ok=True)
    with open(prompt, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(lines + ["", VALIDATE_RULE]) + "\n")
    _record, argv = open_dispatch(ctx, node, 0, lambda record: writer_argv(
        ctx, node, setting, prompt, record, role="reviewer", phase_review=True,
        purpose="validation"), None, VALIDATE_KEY)
    _skill, left_out = runner_review_skill(ctx, load_phase(ctx)[0], phase)
    if left_out:
        warn(ctx, left_out)
    held = writer_state(ctx, node, VALIDATE_KEY)
    held["asked"] = ids
    keep_writer(ctx, node, VALIDATE_KEY, held)
    return validation_said(ctx, phase["id"], setting, ids,
                           project_relative(ctx, prompt), argv)


def validation_said(ctx, phase_id, setting, ids, prompt, argv):
    """The validation session's dispatch print: the runner, the phase, the
    model `setting` names and its basis, the finding ids it validates, and the
    command as its `run:` line."""
    command = session_command(ctx, argv)
    model = setting["model"]
    return instruction("dispatch", step_text(
        "dispatch-validation", phase=phase_id, model=model, why=setting["basis"],
        ids=finding_list(ids), prompt=prompt), signal_of(
        "dispatch-validation", phase_id, "%s --role reviewer model=%s; "
        "validates %s" % (WRITER_RUNNER, model, finding_list(ids)),
        command, runs=[command], notes=[SESSION_BUDGET_RULE]))


def validation_step(ctx, phase, head, candidates):
    """`(True, None)` once the pass at `head` answered for every candidate -
    each verdict held with that HEAD - else `(None, said)`: the dispatch, the
    wait while its record is empty, the dispatch once more for a stream with
    no tool call, or the stop. A pass that opened no file re-read nothing, and
    one whose return does not answer every finding validates none of them."""
    node = validation_node(phase, head)
    held = writer_state(ctx, node, VALIDATE_KEY)
    ids = [f["id"] for f in candidates]
    if not held["dispatches"] or not set(ids) <= set(held.get("asked") or []):
        return None, validation_dispatch(ctx, phase, head, candidates)
    kind, what = session_outcome(held)
    if kind == "wait":
        return None, wait_said(ctx, phase["id"], project_relative(
            ctx, what["record"]), what.get("argv") or [], "wait-validation")
    if kind == "no-result":
        return None, _stopped(ctx, "the validation session for %s produced no "
                              "result (%s), so no finding was validated" % (
                                  finding_list(ids), _clip(what["line"], 160)))
    if kind == "uncountable":
        return None, _stopped(ctx, "validation session %s left a stream the drive "
                              "cannot count tool calls in (%s), so whether it "
                              "re-read the cited code is not known"
                              % (what[0]["session"], what[1]))
    if kind == "unread":
        if held.get("redispatched", 0) < MAX_REVIEWER_REDISPATCH:
            held["redispatched"] = held.get("redispatched", 0) + 1
            held["asked"] = []
            keep_writer(ctx, node, VALIDATE_KEY, held)
            warn(ctx, "validation session %s opened no file" % (
                what["session"][:8],))
            return None, validation_dispatch(ctx, phase, head, candidates)
        return None, _stopped(ctx, "validation sessions for %s opened no file, so "
                              "none of them re-read the cited code and no finding "
                              "was validated; there is no third dispatch" % (
                                  finding_list(ids),))
    run, text = what
    got, problems = read_verdicts(return_object(text), ids)
    if problems:
        return None, _stopped(ctx, "validation session %s validated nothing: %s"
                              % (run["session"], "; ".join(problems)))
    reads = stream_reads(run["stream"], ctx["project"])
    unread = unread_demotions(candidates, got, reads)
    if unread:
        # A demotion stands on the code the pass read: one that read none of a
        # finding's cited files re-read nothing of it, and its verdict is not
        # taken - never a note, never held: the drive stops for a human.
        return None, _stopped(ctx, "validation session %s withdrew or set aside "
                              "%s without reading a file it cites (it read: %s), "
                              "so that verdict is not taken and nothing was "
                              "validated; a human settles it" % (
                                  run["session"], finding_list(unread),
                                  ", ".join(sorted(reads)) or "nothing"))
    verdicts = held_verdicts(ctx, phase, head)
    verdicts.update((fid, dict(v, head=head, session=run["session"],
                               cost=run["cost"])) for fid, v in got.items())
    held = writer_state(ctx, node, VALIDATE_KEY)
    held[VERDICTS_FIELD] = verdicts
    keep_writer(ctx, node, VALIDATE_KEY, held)
    ctx["did"].append("validation session %s: %d confirmed, %d withdrawn "
                      "(total_cost_usd=%s)" % (
                          run["session"][:8],
                          len([v for v in got.values() if v["verdict"] == "confirmed"]),
                          len([v for v in got.values() if v["verdict"] == "withdrawn"]),
                          run["cost"]))
    return True, None


def last_writer_session(ctx, task):
    """`{"session", "seq", "startedAt", "treeKey"}` of the latest writer
    session of `task`'s current start that produced a result, or None - noted
    before a re-open starts the task again. The session is the task's
    record's, named with the dispatch and the start that ran it, so its stream
    is read again from that record (`fix_stream`); the tree is the key of the
    one its dispatch's command named, None when that command is not on disk."""
    ran = [e for e in task_sessions(task, "writer") if e.get("sessionId")]
    if not ran:
        return None
    argv = next((d.get("argv") for d in writer_state(ctx, task)["dispatches"]
                 if d.get("seq") == ran[-1].get("seq")), None)
    tree = _argv_after(argv, "--tree")
    return {"session": ran[-1]["sessionId"], "seq": ran[-1].get("seq"),
            "startedAt": task.get("startedAt"),
            "treeKey": _evio.tree_key(tree) if tree else None}


def fix_stream(ctx, task, fix):
    """The stream the session a hand-back names saved, read again from the
    record of the dispatch that ran it (`session_stream`), or None."""
    entry = {"role": "writer", "seq": fix.get("seq"), "sessionId": fix.get("session")}
    return session_stream(ctx, dict(task, startedAt=fix.get("startedAt")), entry)


def hand_back(ctx, phase, head, blocking):
    """Each confirmed finding back to every task whose own diff holds its
    cited lines (`blocking` is `[(finding, owners)]`): the task re-opened, so
    the drive starts it and its writer takes the findings, noted on the start
    the re-open closes (`REVIEW_FIX`): its findings, the commit it carried and
    its last writer session, read before the re-open. The re-open row the verb
    journals is what makes the note a hand-back (`reopen_record`,
    `standing_review_fix`), so a re-open the verb refused leaves a note no
    step carries. No fix task is added. None, or the stop."""
    by_task = {}
    for finding, owners in blocking:
        for tid in owners:
            by_task.setdefault(tid, []).append(finding["id"])
    tasks = dict((t["id"], t) for t in _tasks(phase))
    for tid in sorted(by_task, key=_id_key):
        task = tasks.get(tid) or {}
        if task.get("status") != "done":
            return _stopped(ctx, "the confirmed finding(s) %s cite lines %s's diff "
                            "holds, and %s is %s, so there is no closed task to "
                            "re-open for its writer" % (
                                finding_list(by_task[tid]), tid, tid,
                                task.get("status")))
        held = review_fix(task)
        carried, _handed, why = reopen_record(ctx, phase)
        if why is not None:
            return _stopped(ctx, "%s, so whether %s was handed back before is "
                            "not known" % (why, tid))
        # A hand-back the journal shows taken - its re-open cleared the
        # commit it names (`reopen_record`) - whose task closed again at no
        # commit of its own.
        if held is not None and task.get("commit") in (None, held.get("from")) \
                and carried.get(str(held.get("from"))) == tid:
            # Its last hand-back closed at no commit of its own: re-opening it
            # again would run the same writer over the same findings without end.
            return _stopped(ctx, "%s was re-opened for %s and closed again at no "
                            "new commit, so the finding(s) %s are still open and "
                            "%s is not re-opened again; fix them by hand or settle "
                            "each at sign-off" % (
                                tid, finding_list(held.get("findings") or []),
                                finding_list(by_task[tid]), tid))
        session = last_writer_session(ctx, task) or {}
        # Noted before the re-open, on the start it closes: a hand-back the
        # verb then refuses is not one the journal shows (`standing_review_fix`).
        stop = note_mark(ctx, task, REVIEW_FIX, dict(
            session, findings=by_task[tid], head=head,
            **{"from": task.get("commit")}))
        if stop is not None:
            return stop
        _out, stop = _verb_with_text(
            ctx, "audit-task.py", _task_args(ctx, "reopen", tid), "--reason",
            REOPEN_REASON % (finding_list(by_task[tid]), head[:12]))
        if stop is not None:
            return stop
        ctx["did"].append("%s re-opened for %s" % (tid, finding_list(by_task[tid])))
    return None


def review_fix(task):
    """The handed-back findings every writer dispatch of `task` takes while the
    hand-back stands - a retry under a start of its own and a brief issued
    again included - or None when there is none: the newest hand-back noted
    on the task (`REVIEW_FIX`), whatever start it was noted on. It is bound to
    its round: None once the task records a commit other than the one the
    hand-back cleared, which only a later close can write."""
    noted = _fr.marks_any_start(task, REVIEW_FIX)
    held = noted[-1][1] if noted else None
    if not isinstance(held, dict):
        return None
    if task.get("commit") and task.get("commit") != held.get("from"):
        return None
    return held


def standing_review_fix(ctx, task):
    """`(fix, spent, None)` - `review_fix`, while the newest `task.reopen` row
    the journal holds for `task` is the drive's hand-back (its reason in
    `REOPEN_REASON`'s shape). A re-open clears the commit `review_fix` reads,
    so a human's re-open after the fix round closed is told apart here: that
    start is not the hand-back's round, and `spent` says why its findings are
    not carried. `(None, None, why)` when the journal cannot be read.

    "Newest" is `_journal_io.last_words`'s: re-opens written by two writers in
    one second have no recorded order, so the hand-back is carried only when
    every re-open that could be the newest is one."""
    fix = review_fix(task)
    if fix is None:
        return None, None, None
    try:
        rows = _journal_io.read_all(ctx["project"])
    except Exception as exc:                                   # noqa: BLE001
        return None, None, "the journal could not be read (%s)" % (exc,)

    def words_of(row):
        details = row.get("details") if isinstance(row.get("details"), dict) else {}
        if row.get("action") == TASK_REOPEN and details.get("taskId") == task["id"]:
            return [(task["id"], str(details.get("reason") or ""))]
        return []

    reasons = _journal_io.last_words(rows, words_of).get(task["id"]) or set()
    others = sorted(r for r in reasons if not _REOPEN_IDS.match(r))
    if reasons and not others:
        return fix, None, None
    if not reasons:
        newest = "absent from the journal"
    elif len(reasons) > 1:
        newest = ("one of the re-opens two writers wrote in the same second, "
                  "one for '%s'" % (_clip(others[0], 60),))
    else:
        newest = "a re-open for '%s'" % (_clip(others[0], 60),)
    return None, ("%s's hand-back of %s is not carried: the newest re-open of it "
                  "is %s, not the drive's hand-back" % (
                      task["id"], finding_list(fix.get("findings") or []),
                      newest)), None


def _fix_dispatched(task, fix):
    """The starts whose dispatch already carried `fix`'s findings, each noted
    on its own start (`REVIEW_FIX_SENT`, naming the commit the hand-back
    cleared)."""
    return [start for start, value in _fr.marks_any_start(task, REVIEW_FIX_SENT)
            if isinstance(value, dict) and value.get("of") == fix.get("from")]


def warm_session(ctx, task, fix, tree=None):
    """`(session, why)` - the writer session a fix round resumes, its last
    activity (its saved stream's last write) under `CACHE_LIFE_SECONDS` ago in
    the tree this round runs in - or `(None, why)` a fresh one starts."""
    if not fix.get("session"):
        return None, "no writer session of the task's last start is recorded"
    here = member_project(ctx, tree) or ctx["project"]
    if fix.get("treeKey") and fix["treeKey"] != _evio.tree_key(here):
        return None, ("its session %s ran in another tree, where a resume would "
                      "not find it" % (fix["session"][:8],))
    try:
        idle = time.time() - os.path.getmtime(fix_stream(ctx, task, fix) or "")
    except OSError as exc:
        return None, ("the last write of session %s's stream cannot be read (%s)"
                      % (fix["session"][:8], exc.__class__.__name__))
    said = "session %s was last active %d min ago; the cache lives %d min" % (
        fix["session"][:8], max(idle, 0) // 60, CACHE_LIFE_SECONDS // 60)
    return (fix["session"] if idle < CACHE_LIFE_SECONDS else None), said


def findings_dispatch(ctx, task, writer, brief, lines, head, last, tree=None,
                      fresh=None, mark=None, what="", step=None, kind=None):
    """THE ONE ROUTE FINDINGS TAKE TO A TASK'S WRITER - the phase review's
    hand-back (`review_fix_dispatch`) and the task reviewer's send-back
    (`sendback_dispatch`) both. `lines` are the findings as the prompt lists
    them under `head`. The writer session `last` names is resumed while it is
    warm (`warm_session`, by tree key, so a wave member's goes to its own
    tree), prompted with the findings alone; otherwise - a cold session, or
    `fresh` naming why none is tried - a fresh session is given the task's
    brief, then the findings. `mark` `(kind, value)` is noted before the
    hand-out, its value carrying the session resumed and the did-line, so a
    dispatch is never made that a later step cannot tell was made."""
    if fresh:
        session, why = None, fresh
    else:
        session, why = warm_session(ctx, task, last, tree)
    prompt = session_record(ctx, task, writer_state(ctx, task)["seq"])[
        :-len(".jsonl")] + ".prompt.md"
    try:
        with open(brief, "r", encoding="utf-8") as fh:
            text = fh.read()
    except OSError as exc:
        return _stopped(ctx, paths_last("the writer brief could not be read",
                                        [("why", exc), ("brief", brief)]))
    os.makedirs(os.path.dirname(prompt), exist_ok=True)
    with open(prompt, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(resume_prompt(lines, head) if session else
                 "%s\n\n%s\n\n%s\n" % (text.rstrip("\n"), head, "\n".join(lines)))
    said = "%s go to %s (%s)" % (what, "a resume of session %s" % (
        session,) if session else "a fresh writer session", why)
    if mark is not None:
        stop = note_mark(ctx, task, mark[0], dict(mark[1], resumed=session,
                                                  said=said))
        if stop is not None:
            return stop
    _record, argv = open_dispatch(ctx, task, 0, lambda record: writer_argv(
        ctx, task, writer, prompt, record, tree, resume=session), tree, kind=kind)
    ctx["did"].append(_clip(said, 120))
    return writer_said(ctx, task["id"], writer, project_relative(ctx, prompt),
                       argv, resume=session, step=step)


def writer_finding_lines(findings):
    """Each finding as a findings prompt lists it - its id when it has one,
    severity, file and issue, then the resolution asked - the one shape both
    routes to a writer use (`findings_dispatch`)."""
    lines = []
    for found in findings:
        lines += ["- %s%s %s: %s" % ("%s " % (found["id"],) if found.get("id")
                                     else "", found.get("severity"),
                                     found.get("file"), found.get("issue")),
                  "  resolution asked: %s" % (found.get("resolution") or "none",)]
    return lines


def sendback_lines(findings, intent, reviewer):
    """The send-back prompt's lines: each finding (`writer_finding_lines`), then
    the intent answer with its note."""
    lines = writer_finding_lines(findings)
    if intent:
        note = ((reviewer or {}).get("intent") or {}).get("note")
        lines.append("- %s: %s" % (intent, note or "the reviewer gave no note"))
    return lines


def sendback_dispatch(ctx, phase, task, reviewer, owed, tree=None):
    """A task review the writer can still act on, back to the task's writer
    session before the commit (`_sendback_turn`): the low findings filed to
    the phase first - they are never sent, and the fix round's review sets
    this return aside - then the start noted (`REVIEW_SENT_BACK`) and the
    findings dispatched through `findings_dispatch`."""
    findings, intent = owed
    writer, problem = task_writer(ctx, task)
    if problem or not writer:
        return _stopped(ctx, problem or NO_SESSION_STOP % (task["id"],))
    stop = unsettled_stop(ctx, task, tree)
    if stop is not None:
        return stop
    lows = [f for f in (reviewer or {}).get("findings") or []
            if isinstance(f, dict) and f.get("severity") == CARRY_SEVERITY]
    if lows and not findings_held(load_phase(ctx)[1], lows):
        _out, stop = _verb_or_stop(ctx, "audit-task.py", [
            "finding", phase["id"], ctx["manifest"], "--project-dir",
            ctx["project"], "--findings-file", "-"], stdin=json.dumps(lows))
        if stop is not None:
            return stop
        ctx["did"].append("%d low finding(s) of %s filed" % (len(lows), task["id"]))
    out, stop = _verb_or_stop(ctx, "audit-lookup.py", [
        ctx["manifest"], "brief", task["id"], "--role", "writer", "--project",
        ctx["project"]])
    if stop is not None:
        return stop
    found = re.search(r"written: (.+)$", out.strip())
    if not found:
        return relay_refusal(ctx, "audit-lookup.py", 0,
                             "%s\n(the driver found no `written:` path in this)"
                             % (out,))
    sent = ["%s %s" % (f.get("severity"), f.get("file")) for f in findings]
    what = "%s's task review (%s)" % (task["id"], "; ".join(
        sent + ([intent] if intent else [])))
    return findings_dispatch(
        ctx, task, writer, os.path.abspath(os.path.join(
            ctx["project"], found.group(1).strip())),
        sendback_lines(findings, intent, reviewer), TASK_REVIEW_FIX_HEAD,
        last_writer_session(ctx, task) or {}, tree,
        mark=(REVIEW_SENT_BACK, {"findings": len(findings), "intent": intent}),
        what=what, step=SENDBACK_STEP, kind=SENDBACK_KIND)


def review_fix_dispatch(ctx, phase, task, writer, brief, fix, tree=None):
    """A re-opened task's writer dispatch, carrying the confirmed findings:
    the first one `--resume`s its last session while that is warm
    (`warm_session`), prompted with the findings alone; otherwise - a cold
    session, or any dispatch after the first, which a resume would hand only
    the findings and not the brief it was re-issued for - a fresh session
    whose prompt is the task's own brief - its text - and then the findings.
    `fix` is the entry `standing_review_fix` found standing."""
    carried = _fix_dispatched(task, fix)
    _manifest, phase = load_phase(ctx)
    held = dict((f.get("id"), f) for f in (phase.get("review") or {}).get("findings")
                or [] if isinstance(f, dict))
    lines = writer_finding_lines([dict(held.get(fid) or {}, id=fid)
                                  for fid in fix.get("findings") or []])
    lines += fix_prove_lines(task)
    fresh = ("a dispatch of start %s already carried them, so this one starts "
             "afresh with the task's brief" % (carried[-1],)) if carried else None
    return findings_dispatch(
        ctx, task, writer, brief, lines, REVIEW_FIX_HEAD, fix, tree, fresh=fresh,
        mark=(REVIEW_FIX_SENT, {"of": fix.get("from")}),
        what=finding_list(fix.get("findings") or []))


def resolve_fixed(ctx, fixed):
    """Each handed-back finding the validation pass re-read at the fix's commit
    and withdrew, recorded fixed by `resolve-finding --fix-task`, which writes
    that task's own commit on it - never on a new commit alone. None, or the
    stop."""
    for finding, tid in fixed:
        _out, stop = _verb_or_stop(ctx, "audit-task.py", [
            "resolve-finding", finding["id"], ctx["manifest"], "--project-dir",
            ctx["project"], "--fix-task", tid])
        if stop is not None:
            return stop
        ctx["did"].append("%s fixed by %s, re-checked" % (finding["id"], tid))
    return None


def cap_stop(ctx, phase, blocking, rounds, cap):
    """The stop once `review.maxRounds` rounds are spent with a confirmed
    finding open: never a sign-off over it and never another round. Each task
    whose diff holds a finding's lines gets a note naming them, once: a task
    already carrying that note's words is not noted again."""
    said = ["%s %s %s - %s" % (f["id"], f.get("severity"), f.get("file"),
                               _clip(f.get("issue") or "", 80))
            for f, _owners in blocking]
    tasks = dict((t["id"], t) for t in _tasks(phase))
    for tid in sorted(set(t for _f, owners in blocking for t in owners
                          if t in tasks), key=_id_key):
        text = "review round %d of %d spent with the confirmed finding(s) still " \
            "open on this task's lines: %s" % (rounds, cap, "; ".join(
                s for (_f, owners), s in zip(blocking, said) if tid in owners))
        noted = _journal_io.redacted_free_text(ctx["project"], text)
        if any(isinstance(n, dict) and n.get("text") == noted
               for n in tasks[tid].get("notes") or []):
            continue
        refused = note_task(ctx, tasks[tid], text)
        if refused is not None:
            warn(ctx, "%s not noted: %s" % (tid, refused))
    return _stopped(ctx, "review.maxRounds is %d and %d review round(s) are spent, "
                    "so no writer takes these confirmed finding(s) and the phase is "
                    "not signed off: %s. Raise review.maxRounds for another round, "
                    "or settle each at sign-off with audit-task.py signoff "
                    "--accept-open <id>=<the human's reason>." % (
                        cap, rounds, "; ".join(said)))


def review_findings_step(ctx, phase, review):
    """Under a writer session, what the phase review's open findings lead to
    before the triage: sorted (`sort_findings`), every finding no pass has
    judged at this HEAD through the validation pass - a handed-back one
    included, which is fixed only when the pass re-reads it and withdraws it -
    then the stop for a confirmed finding no task's diff holds, the stop past
    the cap, or each confirmed blocking finding handed back to its tasks.
    None when the triage goes on as before: no writer session, no review
    filed, or nothing confirmed left open.

    A ROUND, for one finding, is a filed phase review or a hand-back of it,
    whichever count is higher, so the cap holds under every `review.perTask`:
    a key that files no second review still spends a round on each re-open."""
    writer, problem = writer_setting(ctx["config"])
    if problem or not writer or review is None:
        return None
    head = git_head(ctx)
    if not head:
        return _stopped(ctx, "git named no HEAD, so no finding can be judged at it")
    carried, handed, why = reopen_record(ctx, phase)
    if why is not None:
        return _stopped(ctx, "%s, so the commits a re-opened task carried and the "
                        "findings handed back are not known" % (why,))
    record = (task_commits(phase, carried), handed)
    found, why = sort_findings(ctx, phase, head, record)
    if why is None and found["candidates"]:
        done, said = validation_step(ctx, phase, head, found["candidates"])
        if done is None:
            return said
        found, why = sort_findings(ctx, phase, head, record)
    if why is not None:
        return _stopped(ctx, "git could not read a task's own diff for a confirmed "
                        "finding, so whose lines it cites is not known: %s" % (why,))
    stop = resolve_fixed(ctx, found["fixed"])
    if stop is not None:
        return stop
    if found["unowned"]:
        return _stopped(ctx, "the validation pass confirmed %s as blocking, and no "
                        "task's own diff holds a line it cites (or it cites none in "
                        "a form the drive reads), so no writer can take it: a human "
                        "decides - add a task that fixes it, or settle it at "
                        "sign-off with audit-task.py signoff --accept-open "
                        "<id>=<the human's reason>" % (
                            "; ".join("%s %s %s" % (f["id"], f.get("severity"),
                                                    f.get("file"))
                                      for f in found["unowned"]),))
    blocking = found["blocking"]
    if not blocking:
        return None
    filed_rounds, cap, problem = review_rounds(ctx, phase)
    if problem:
        return _stopped(ctx, problem)
    rounds = max([filed_rounds] + [1 + len(handed.get(f["id"]) or [])
                                   for f, _owners in blocking])
    if rounds >= cap:
        return cap_stop(ctx, phase, blocking, rounds, cap)
    stop = hand_back(ctx, phase, head, blocking)
    return HANDED_BACK if stop is None else stop


# --- sign-off's last step: the gate, the verdict, the landing -------------------
def derive_phase_gate(ctx, phase):
    """None once the phase's gate is ready to run - derived first when
    `meta.phaseGate.mode` asks for a derived gate - else the failed
    derivation's `(code, stdout, stderr)`. The derivation takes no bound from
    here: `derive-phase-gate.py` has no such flag, and each listing it spawns
    is held to that file's own per-observation timeouts instead."""
    manifest = _mio.load_manifest(ctx["manifest"])
    if ((manifest.get("meta") or {}).get("phaseGate") or {}).get("mode"):
        code, out, err = run_verb(ctx, "derive-phase-gate.py", [
            ctx["manifest"], phase["id"]])
        if code != 0:
            return code, out, err
    return None


def phase_gate_args(ctx, phase, absolute=False):
    """The arguments of the phase's recorded gate run, held to
    `SIGNOFF_STEP_SECONDS` through `run-test-gate.py --timeout` - one spelling
    for the run made here and the command handed the orchestrator (`absolute`,
    as `gate_args`)."""
    fix = os.path.abspath if absolute else (lambda path: path)
    return [fix(ctx["manifest"]), phase["id"], "--record", "--project-dir",
            fix(ctx["project"]), "--timeout", str(SIGNOFF_STEP_SECONDS)]


def run_phase_gate(ctx, phase, verbose=False, also=()):
    """`(code, stdout, stderr)` of the phase's recorded gate run, over the gate
    as the plan holds it now; `verbose` and `also` as `record_gate`'s - the
    runs named are the sign-off's phase mark and a background run's receipt,
    both read off runs this drive started."""
    return run_verb(ctx, "run-test-gate.py", phase_gate_args(ctx, phase)
                    + [arg for name in also for arg in ("--reuse-only", name)]
                    + (READ_BACK_FORM if verbose else []))


def phase_gate(ctx, phase, verbose=False, also=()):
    """`run_phase_gate`, derived first (`derive_phase_gate`)."""
    failed = derive_phase_gate(ctx, phase)
    if failed is not None:
        return failed
    return run_phase_gate(ctx, phase, verbose, also=also)


def launch_phase_gate(ctx, phase, head, argv=None, why=None,
                      cancelled=0, replaced=0):
    """Mark the launch of the phase's gate at `head` - the moment, the command
    and the launch token it carries (`LAUNCH_FLAG`) - and print its dispatch.
    `cancelled` and `replaced` are `launch_gate`'s: the cancelled and the
    replaced runs in a row carried."""
    if argv is None:
        argv = ["python3", _loader.script_path("run-test-gate.py")] + \
            phase_gate_args(ctx, phase, absolute=True)
    token = launch_token()
    argv = with_launch(argv, token, receipt_path(ctx, token))
    write_launch(ctx, None, {"head": head, "at": _utc_stamp(),
                             "argv": list(argv), "launch": token,
                             CANCELLED_BEFORE: int(cancelled),
                             REPLACED_BEFORE: int(replaced)})
    return gate_said(ctx, phase["id"], argv, phase_gate=True, why=why)


def chosen_phase_gate(ctx, phase, head, named=()):
    """`(print, None)` while the phase's gate is a background step being
    launched or waited on, else `(None, (code, stdout, stderr))` - its verdict,
    measured inline when the derived gate's recorded mean is under the
    foreground bound, or read back from the row its background run recorded,
    as `chosen_task_gate` reads a task's. A launch at another head is
    forgotten: its run measured a tree the phase no longer is - and so is a
    launch marked with no launch token, whose run cannot be named. `named` is
    the sign-off's phase mark (`held_names`): the runs this drive saw the
    phase gate record at `head`, the only ones a run here may repeat, beside
    a background run's own receipt."""
    launched = read_launch(ctx)
    if not isinstance(launched, dict) or launched.get("head") != head \
            or not launched.get("launch"):
        spend_launch(ctx)
        failed = derive_phase_gate(ctx, phase)
        if failed is not None:
            return None, failed
        manifest, current = load_phase(ctx)
        due, why = gate_in_background(ctx, runnable_entries(
            manifest, _mio.gate_entries(current)[0]))
        if not due:
            return None, run_phase_gate(ctx, phase, also=named)
        return launch_phase_gate(ctx, phase, head, why=why), None
    found, why = new_gate_row(ctx, launched, ("phase", phase["id"]))
    if found is not None and found[1] == UNREAD:
        return unread_launch(ctx, phase, None, launched, why), None
    if found is not None and found[1] == REPLACED:
        return replaced_gate(
            ctx, None, launched, why,
            lambda cancelled, replaced: launch_phase_gate(
                ctx, phase, head, launched.get("argv"),
                cancelled=cancelled, replaced=replaced)), None
    if why is not None:
        return _stopped(ctx, why), None
    if found is None:
        return gate_wait_said(ctx, phase["id"], launched.get("at"),
                              launched.get("argv") or []), None
    run_id, status = found
    if status == GATE_CANCELLED:
        return cancelled_gate(
            ctx, None, launched, run_id,
            lambda count: launch_phase_gate(ctx, phase, head,
                                            launched.get("argv"),
                                            cancelled=count)), None
    spend_launch(ctx)
    also = list(named) + launched_name(ctx, launched, run_id)
    return None, read_back(ctx, run_id, status,
                           lambda verbose: phase_gate(ctx, phase, verbose,
                                                      also=also),
                           "phase gate")


def red_gate_stop(ctx, phase, out, err):
    """The stop for a red phase gate: its own GATE lines, the invariants run
    beside it, and the remedy. Nothing after the gate has run."""
    said = gate_red_lines(out + err)[:3]
    run_id = _RUN_ID.search(out + err)
    code, inv_out, inv_err = run_verb(ctx, "verify-invariants.py", [
        ctx["manifest"], phase["id"], "--project", ctx["project"]])
    breaches = [ln.strip() for ln in (inv_out + inv_err).splitlines()
                if ln.strip().startswith("BREACH")][:3]
    lines = ["%s %s: stopped - the phase gate is red, so the sign-off verb did not "
             "run" % (PREFIX, ctx["phase"])] + ["  " + ln.strip() for ln in said]
    lines.append("  invariants: %s" % (
        "; ".join(breaches) if breaches else "exit %d, no breach printed" % (code,)))
    lines.append("  fix it in a new task: audit-task.py add \"<the fix>\" --phase "
                 "%s --files <files>%s, then next %s" % (
                     phase["id"], " --failing-from %s" % (run_id.group(1),)
                     if run_id else "", ctx["phase"]))
    return E_STOPPED, "\n".join(lines)


# --- sign-off's lint probe --------------------------------------------------------
# The project's own mutation probe of its guarded lints, run at sign-off over the
# files the phase changed. THE PLAN NAMES IT: `meta.buildCommands.lintProbe` is
# the command, and the driver appends `--changed <paths>`; a plan naming none
# runs none, and the did-line says `lintProbe unset`. A file at some
# conventional path is not a command anybody declared, so none is looked for.
# The probe answers a fixed protocol: `--changed <paths>` runs the rows of the
# lints living in those paths, in both directions; exit 0 with its summary lines
# (`ran none` when no path held a lint), exit 1 with a `ROW NOT PROVEN:` line per
# row that was not proven, any other exit a refusal.
# The key is `_manifest_vocab`'s, reached through `_manifest_phases`: it is also
# the name a new phase's default gate skips, and one spelling cannot be renamed
# on one side only.
LINT_PROBE_KEY = _phases.LINT_PROBE_KEY
LINT_PROBE_NOT_PROVEN = "ROW NOT PROVEN"
_LINT_PROBE_NONE = "ran none"
_LINT_PROBE_SUMMARY = re.compile(r"^\d+ of \d+ |%s" % (_LINT_PROBE_NONE,))
# The words a finished probe run is held with and said by. A hold carries its
# word, because the held run is reported by what it did: a run that ran none,
# met again at its HEAD, is still not a proof.
_LINT_PROBE_WORDS = ("green", _LINT_PROBE_NONE)
# The bound the drive holds each sign-off step that runs a project's own
# commands to: the phase gate (handed to `run-test-gate.py` as `--timeout`) and
# the lint probe. One number, so a probe is never given longer than the gate the
# same sign-off already waited on, and a hung one ends the step as a stop.
SIGNOFF_STEP_SECONDS = 3600


def phase_changed_paths(ctx, phase):
    """`(paths, unread)` - every file a task of the phase declares and every
    path a recorded task commit changed, spelled as the plan spells them, and
    the commits git could not read, the plan's own records left out as
    `diff_paths` leaves them. An unread commit is said aloud by the caller:
    its paths are missing from what the probe is handed."""
    paths = set(_posix_rel(f) for t in _tasks(phase) for f in t.get("files") or [])
    hc = _loader.load_hooks_config(modname="audit__config")
    top = hc.checkout_top(ctx["gitRoot"]) or ctx["gitRoot"]
    records = _invariants.record_rels(ctx["manifest"], phase, ctx["project"],
                                      ctx["gitRoot"], config=ctx["config"])
    unread = []
    for task in _tasks(phase):
        sha = task.get("commit")
        if not sha:
            continue
        code, out, _why = _git_run(ctx["gitRoot"], [
            "diff-tree", "--no-commit-id", "--name-only", "-r", "-z", "--root",
            str(sha)])
        if code != 0:
            unread.append(str(sha)[:12])
            continue
        changed = [p.decode("utf-8", "replace") for p in out.split(b"\0") if p]
        paths.update(hc.git_to_plan(p, top, ctx["project"]) for p in changed
                     if not _invariants.is_record_path(p, records))
    return sorted(p for p in paths if p), unread


def checkout_status(ctx):
    """`{path: (letters, digest)}` - the checkout's `git status` entries,
    untracked files included: each path spelled as the plan spells it, its two
    status letters and the digest of its bytes - or None when git cannot say.
    The digest is `_journal_io.file_hash`'s, the one place this plugin hashes a
    file it opens; its None for a path holding no readable file (deleted, a
    directory) is equal to itself, so an entry absent on both sides compares
    equal and one that appeared does not.

    THE BYTES AS WELL AS THE LETTERS: a file already modified before a run
    keeps ` M` whatever the run writes into it, so the letters alone cannot see
    a probe that left a mutation in a file somebody had been editing."""
    code, out, _why = _git_run(ctx["gitRoot"], [
        "status", "--porcelain", "-z", "--untracked-files=all", "--no-renames"])
    if code != 0:
        return None
    hc = _loader.load_hooks_config(modname="audit__config")
    top = hc.checkout_top(ctx["gitRoot"]) or ctx["gitRoot"]
    entries = [e.decode("utf-8", "replace") for e in out.split(b"\0") if e]
    return dict((hc.git_to_plan(e[3:], top, ctx["project"]),
                 (e[:2], _journal_io.file_hash(os.path.join(top, e[3:]))))
                for e in entries)


def status_moved(before, after):
    """The paths whose status letters or bytes differ between two
    `checkout_status` readings, an entry present in only one included, sorted."""
    return sorted(p for p in set(before) | set(after)
                  if before.get(p) != after.get(p))


def _probe_summary(text):
    """The probe's summary lines, else its last line: what a green run proved."""
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    said = [ln for ln in lines if _LINT_PROBE_SUMMARY.search(ln)]
    return "; ".join(said or lines[-1:]) or "printed nothing"


def lint_probe_command(manifest):
    """The command `meta.buildCommands.lintProbe` resolves to
    (`_evidence_io.resolved_commands`, `meta.nodePreamble` in front), or None
    when the plan names no probe."""
    build = (manifest.get("meta") or {}).get("buildCommands")
    named = build.get(LINT_PROBE_KEY) if isinstance(build, dict) else None
    if not isinstance(named, str) or not named.strip():
        return None
    return _evio.resolved_commands(manifest, [LINT_PROBE_KEY])[0][1]


def run_lint_probe(project, command, timeout):
    """`(exit, text, None)` of the probe run under the POSIX shell from the
    project, its whole process tree stopped at `timeout` seconds; `(exit, text,
    why)` when it timed out or could not be started, `why` saying which and the
    exit `run-test-gate.py` records for the same two (the killed tree's own,
    else 124; 127) - a code for the `--verbose` log, never a verdict.

    Whether a timed-out probe's teardown is confirmed is
    `_proc_group.stop_and_drain`'s answer, and one it does not confirm takes
    the wording `stamp-verification.py red` gives it."""
    argv, env, refusal = _proc_group.shell_invocation(command)
    if argv is None:
        return 127, "", "could not be started: %s" % (refusal,)
    kwargs = {"stdout": subprocess.PIPE, "stderr": subprocess.STDOUT}
    kwargs.update(_proc_group.group_kwargs())
    try:
        proc = subprocess.Popen(argv, cwd=project, env=env, **kwargs)
    except OSError as exc:
        return 127, "", "could not be started: %s" % (exc,)
    try:
        out, _err = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        drained, confirmed = _proc_group.stop_and_drain(proc)
        text = _verb_text(drained.encode("utf-8"))
        code = proc.returncode if proc.returncode is not None else 124
        return code, text, (
            "timed out after %d s (SIGNOFF_STEP_SECONDS, the bound of a sign-off "
            "step) and its process group was torn down%s" % (
                timeout, "" if confirmed else " (not confirmed)"))
    except BaseException:
        _proc_group.stop_and_drain(proc)
        raise
    return proc.returncode, _verb_text(out), None


def lint_probe(ctx, phase, head):
    """Run the lint probe the plan names over the phase's changed files: None
    when it proved every row it ran, or ran none, or the plan names no probe -
    each said on the did-line - else the stop. A finished run is held at `head`
    with its word, so a decision answered after it does not run minutes of
    mutation again, and the held run is said by what it did.

    THE CHECKOUT IS COMPARED AROUND THE RUN, letters and bytes, because the
    probe is whatever command the plan names, and an exit 0 says nothing about
    what it wrote: the source repository's probe mutates only worker trees
    outside the checkout, so there the comparison sees no change by
    construction, but a probe that mutates the checkout and strands a row is
    the failure this exists for, and the sign-off verb must never bind a tree
    a probe left behind. What moved is named and never prescribed away - the entry may be
    another session's edit made while the probe ran."""
    command = lint_probe_command(_mio.load_manifest(ctx["manifest"]))
    if command is None:
        ctx["did"].append("%s unset" % (LINT_PROBE_KEY,))
        return None
    held = signoff_held(ctx).get("lintProbe")
    if head and isinstance(held, dict) and held.get("head") == head \
            and held.get("word") in _LINT_PROBE_WORDS:
        ctx["did"].append("lint probe %s (held)" % (held["word"],))
        return None
    paths, unread = phase_changed_paths(ctx, phase)
    args = ["--changed"] + paths
    before = checkout_status(ctx)
    try:
        code, text, why = run_lint_probe(
            ctx["project"], "%s %s" % (command, " ".join(
                shlex.quote(a) for a in args)), SIGNOFF_STEP_SECONDS)
    finally:
        after = checkout_status(ctx)
    ctx["log"].append((LINT_PROBE_KEY, args, code, text))
    moved = (None if before is None or after is None
             else status_moved(before, after))
    if why is not None:
        return _stopped(ctx, "the lint probe (meta.buildCommands.%s) %s, so the "
                        "sign-off verb did not run%s; fix the command or what it "
                        "waits on, then next %s" % (
                            LINT_PROBE_KEY, why,
                            "; the checkout changed while it ran: %s"
                            % (_clip(", ".join(moved), 200),) if moved else "",
                            ctx["phase"]))
    if moved is None:
        return _stopped(ctx, "git could not read the checkout's status around "
                        "the lint probe, so whether it restored the tree is "
                        "unknown and the sign-off verb did not run")
    if moved:
        return _stopped(ctx, "the checkout changed while the lint probe ran (%s) "
                        "- a mutation it did not restore, or another session's "
                        "edit; the sign-off verb did not run. Put back only what "
                        "the probe left, then next %s"
                        % (_clip(", ".join(moved), 200), ctx["phase"]))
    if code == 1:
        rows = [ln.strip() for ln in text.splitlines()
                if ln.strip().startswith(LINT_PROBE_NOT_PROVEN)]
        return _stopped(ctx, "the lint probe found a guarded lint the phase "
                        "changed that is not proven, so the sign-off verb did "
                        "not run:\n%s\n  fix it in a new task: audit-task.py add "
                        "\"<the fix>\" --phase %s --files <files>, then next %s"
                        % ("\n".join("  " + r for r in rows[:5])
                           or "  (exit 1, no %s line printed)"
                           % (LINT_PROBE_NOT_PROVEN,),
                           phase["id"], ctx["phase"]))
    if code != 0:
        return _stopped(ctx, "the lint probe (meta.buildCommands.%s) refused "
                        "(exit %d): %s" % (LINT_PROBE_KEY, code,
                                           _clip(_probe_summary(text), 200)))
    word = _LINT_PROBE_NONE if _LINT_PROBE_NONE in text else "green"
    if head:
        hold_signoff(ctx, "the lint probe's word", lintProbe={"head": head,
                                                              "word": word})
    # THE VERDICT WORD, NOT THE PROBE'S LINES: a success print is bounded, and
    # the summary lines alone outgrow it. They stay in the `--verbose` log.
    ctx["did"].append(_clip("lint probe %s%s" % (
        word, "; paths of %s unread" % (", ".join(unread),) if unread else ""),
        120))
    return None


def runtime_boot_root(manifest, phase):
    """`(due, root)` - whether sign-off owes a runtime boot: `meta.runtimeBoot`
    is set and a file of the phase lies under its `appRootPath` (every file,
    when it names none)."""
    boot = (manifest.get("meta") or {}).get("runtimeBoot")
    if not isinstance(boot, dict):
        return False, None
    root = str(boot.get("appRootPath") or "").strip().strip("/")
    if not root or root == ".":
        return True, "the app (no appRootPath, so every file counts)"
    files = [_posix_rel(f) for t in _tasks(phase) for f in t.get("files") or []]
    return any(f == root or f.startswith(root + "/") for f in files), root


def _posix_rel(path):
    text = str(path).replace("\\", "/")
    return text[2:] if text.startswith("./") else text


def held_at(held, key, head):
    """The human's words a head-bound answer (`bootConfirmed`,
    `coverageAccepted`, `breachAccepted`) holds in sign-off record `held` while
    HEAD is still the commit it was given at, else None. A task closed after it
    is a commit, so the boot, the gate's banners and the breach it answered
    were of a tree that is gone, and the question is asked again."""
    held = held.get(key)
    if not isinstance(held, dict) or held.get("head") != head:
        return None
    return held.get("reason")


def bound_at(reason, head):
    """A head-bound answer as sign-off records it (`held_at`)."""
    return {"reason": reason, "head": head}


# The triage's `sign-off` (or the round cap's `carry`), bound to the head it was
# given at (`bound_at`): while it holds, sign-off goes on to the step that answer
# runs rather than asking the triage again (`sign_off`); a `decline` drops it.
SIGNOFF_ANSWERED = "signOffAnswered"
# The green phase gate run sign-off holds for reuse (`green_phase_gate`).
GATE_HELD = "phaseGate"


def coverage_held(held, phase, head):
    """The human's words on a gate banner while the run they were shown is still
    the run sign-off reads, else None: the same HEAD, the same held run id, and
    the gate the phase declares now. HEAD alone is not the run - a gate
    retargeted, a declared file edited or a run recorded by hand at the same
    head is another run, whose banners nobody was asked about."""
    accepted = held.get("coverageAccepted")
    if not held_at(held, "coverageAccepted", head):
        return None
    run = (held.get(GATE_HELD) or {}).get("runId")
    if accepted.get("runId") != run \
            or accepted.get("gate") != _mio.gate_entries(phase, None)[0]:
        return None
    return accepted.get("reason")


def coverage_bound(held, phase, reason, head):
    """A gate banner's accept, bound to the run sign-off record `held` holds
    (`coverage_held`)."""
    return {"reason": reason, "head": head,
            "runId": (held.get(GATE_HELD) or {}).get("runId"),
            "gate": _mio.gate_entries(phase, None)[0]}


def signoff_summary(held, phase, head):
    """The summary the sign-off verb records: the one the triage was answered
    with, then every answer a human gave on the way - each kept in their
    words, a `decline` included, and the reviewer answers the sign-off record
    `held` says they accepted - with a head-bound answer kept only while it
    still holds at `head`, and a gate banner's accept only while it answers the
    run the verdict stands on."""
    parts = [held.get("summary") or ""]
    settled = held.get(_fr.SETTLED_FIELD)
    reasons = (settled.get("reasons") or []) if isinstance(settled, dict) else []
    if reasons:
        parts.append("Reviewer answers accepted: %s" % ("; ".join(reasons),))
    if held.get("declined"):
        parts.append("Declined on the way: %s" % ("; ".join(held["declined"]),))
    if held.get("continued"):
        parts.append("Per-task reviewer answers continued over: %s"
                     % ("; ".join(held["continued"]),))
    if held.get("unreviewedFixes"):
        parts.append("Fix task(s) %s signed off with their diff unreviewed."
                     % (", ".join(held["unreviewedFixes"]),))
    for key, said in (("bootConfirmed", "Runtime boot: %s"),
                      ("coverageAccepted", "Gate banner accepted: %s"),
                      ("breachAccepted", "Invariant breach accepted: %s")):
        reason = (coverage_held(held, phase, head) if key == "coverageAccepted"
                  else held_at(held, key, head))
        if reason:
            parts.append(said % (reason,))
    return " ".join(p for p in parts if p)


def held_gate_binds(ctx, phase, held, head):
    """Whether the green run `held` names may be reused at `head`: recorded at
    that head, and still the run the sign-off verb would bind - the newest
    phase verdict, measured under the gate the phase declares now, over its
    declared files as they stand (`_verdict_binding.phase_binding`, the
    question the verb asks). HEAD alone is not that: a gate retargeted, a
    declared file edited or a run recorded by hand leaves HEAD where it was,
    and a reused run the verb then refuses is a sign-off that loops."""
    if not (isinstance(held, dict) and held.get("runId")
            and held.get("head") == head):
        return False
    manifest = _mio.load_manifest(ctx["manifest"])
    bound = _vb.phase_binding(
        ctx["project"], ctx["manifest"], manifest, phase,
        _vb.phase_files([phase]), "the drive measures again",
        "the phase declares no gate")
    return (bound.get("state") == "bound"
            and (bound.get("row") or {}).get("runId") == held["runId"])


# THE SIGN-OFF'S PHASE MARK: the `RUNID:DIGEST` of each phase gate run this
# drive saw recorded at the held head, kept on the held green so a later pass
# over an unchanged phase tip names them (`--reuse-only`) instead of measuring.
HELD_NAMES = "named"


def held_names(held, head):
    """The `HELD_NAMES` of the held green `held` when it was held at `head`,
    else `[]` - a run at another tip measured another tree."""
    if not isinstance(held, dict) or not head or held.get("head") != head:
        return []
    return [name for name in held.get(HELD_NAMES) or []
            if isinstance(name, str)]


def drop_held_gate(ctx):
    """Forget the held green run, so the next sign-off measures again: a step
    after the gate refused, and the run it was asked over is not reused."""
    hold_signoff(ctx, "the held phase gate dropped", **{GATE_HELD: None})


def green_phase_gate(ctx, phase, head):
    """`(banners, None)` for a green phase gate, or `(None, stop)`. A green run
    held from an earlier pass is reused, banners and all, while
    `held_gate_binds` says the verb would still bind it: the answer a human
    gave was about that run, and the verdict binds to it. Otherwise the gate
    runs again and its banners are the ones read. A run that printed no run id
    is not recorded for reuse, so the next pass measures."""
    held = signoff_held(ctx).get(GATE_HELD)
    if held_gate_binds(ctx, phase, held, head):
        ctx["did"].append("phase gate green (reused %s)" % (held["runId"],))
        return list(held.get("banners") or []), None
    named = held_names(held, head)
    drop_held_gate(ctx)
    said, measured = chosen_phase_gate(ctx, phase, head, named=named)
    if said is not None:
        return None, said
    code, out, err = measured
    if code == 1:
        return None, red_gate_stop(ctx, phase, out, err)
    if code != 0:
        return None, relay_refusal(ctx, "run-test-gate.py", code, out + err)
    banners = gate_banners(out + err)
    run_id = _RUN_ID.search(out + err)
    if run_id and head:
        hold_signoff(ctx, "the green phase gate", **{GATE_HELD: {
            "head": head, "runId": run_id.group(1), "banners": banners,
            HELD_NAMES: sorted(set(named) | set(recorded_pairs(out + err)))}})
    ctx["did"].append("phase gate green")
    return banners, None


def run_signoff(ctx, phase):
    """The runtime boot's answer, the phase gate, the invariants and the
    sign-off verb - None when the verdict is recorded, else the decision or the
    stop."""
    head = git_head(ctx)
    due, root = runtime_boot_root(_mio.load_manifest(ctx["manifest"]), phase)
    if due and not held_at(signoff_held(ctx), "bootConfirmed", head):
        return decision(ctx, "runtime-boot", None, _clip(root, 60))
    banners, stop = green_phase_gate(ctx, phase, head)
    if stop is not None:
        return stop
    held = signoff_held(ctx)
    # The decision names the banners and, once accepted, the summary keeps
    # them; the did-line stays plain, since the final print carries the landing.
    # Its start is the run the banners were read from: an accept given over
    # one run is not applied to the banners of another, measured since.
    if banners and not coverage_held(held, phase, head):
        return decision(ctx, "gate-coverage", None, "; ".join(banners),
                        extra={"start": (held.get(GATE_HELD) or {}).get("runId")})
    if not held_at(held, "breachAccepted", head):
        code, out, err = run_verb(ctx, "verify-invariants.py", [
            ctx["manifest"], phase["id"], "--project", ctx["project"]])
        if code == 1:
            first = [ln.strip() for ln in (out + err).splitlines()
                     if ln.strip().startswith("BREACH")]
            return decision(ctx, "invariant-breach", None,
                            _clip(first[0] if first else "exit 1", 140))
        if code != 0:
            drop_held_gate(ctx)
            return relay_refusal(ctx, "verify-invariants.py", code, out + err)
        ctx["did"].append("invariants clean")
    stop = lint_probe(ctx, phase, head)
    if stop is not None:
        return stop
    summary = signoff_summary(held, phase, head)
    args = ["signoff", phase["id"], ctx["manifest"], "--project-dir",
            ctx["project"], "--verdict", "passed"]
    # THE HUMAN'S WORDS ARE THE DISPOSITION. A `sign-off` answered over an
    # open finding - one no fix task landed for - is the human accepting it
    # open, and the verb refuses a sign-off that leaves one unsaid, so each is
    # recorded with the reason the answer carried. A finding handed to a fix
    # task still to run is not offered one: that task is its answer. One a
    # `carry` answer handed on is recorded as carried to the id it named. One
    # the sort left a note at this HEAD (`noted_now`) never blocked, and is
    # recorded with its note as the reason rather than the summary's words, and
    # one a `leave` answer kept open with the reason that answer carried.
    carried = carried_now(held, phase)
    # The triage that took the answer read a return at the review's head, so a
    # head recorded is a return filed there.
    noted = noted_now(ctx, phase, head, bool(held.get(REVIEW_HEAD_FIELD)))
    left = left_now(held, phase)
    for finding in triage_findings(phase)[0]:
        args += (["--carried", "%s=%s" % (finding["id"], carried[finding["id"]])]
                 if finding["id"] in carried else
                 ["--accept-open", "%s=a note, not a block - %s" % (
                     finding["id"], noted[finding["id"]])]
                 if finding["id"] in noted else
                 ["--accept-open", "%s=%s" % (finding["id"], left[finding["id"]])]
                 if finding["id"] in left else
                 ["--accept-open", "%s=%s" % (finding["id"], summary)])
    if held.get(REVIEW_HEAD_FIELD):
        args += ["--review-outcome", "phase review filed at head %s"
                 % (held[REVIEW_HEAD_FIELD][:12],)]
    _out, stop = _verb_with_text(ctx, "audit-task.py", args, "--summary", summary)
    if stop is not None:
        drop_held_gate(ctx)
        return stop
    ctx["did"].append(SIGNED)
    return None


def commit_signoff(ctx, phase):
    """The sign-off committed through the commit verb's state commit - the
    phase's file and, in a sharded plan, the index beside it, in one commit;
    `(sha or None, None)`, or `(None, stop)`; what of the index it left
    uncommitted is added to the did-lines (`_state_answer`)."""
    out, stop = _verb_or_stop(ctx, "commit-task-work.py", [
        ctx["manifest"], phase["id"], "--state", "--project", ctx["project"],
        "--subject", "sign-off", "--json"])
    if stop is not None:
        return None, stop
    made, left = _state_answer(out)
    ctx["did"].extend(left)
    return made, None


def land(ctx, phase):
    """`(said, None)` - what the landing did, in a did-line clause - or `(None,
    stop)`. Only a merge close-phase made is said with `LANDED`."""
    if not phase.get("branch"):
        return "no branch recorded, so nothing to land", None
    held = signoff_held(ctx)
    if held.get("leave"):
        return _clip("left unmerged: %s" % (held["leave"],), 100), None
    args = [ctx["manifest"], phase["id"], "--project", ctx["project"]]
    if held.get("noFf"):
        args.append("--no-ff")
    code, out, err = run_verb(ctx, "close-phase.py", args)
    if code == 3:
        return None, decision(ctx, "not-fast-forward", None, "exit 3")
    if code != 0:
        return None, relay_refusal(ctx, "close-phase.py", code, out + err)
    if "NOT MERGED" in out:
        return "meta.merge.auto is false, so the merge is handed to a human", None
    first = (out.strip().splitlines() or [""])[0]
    if first.startswith("[close-phase] "):
        first = first[len("[close-phase] "):]
    said = "%s (%s)" % (LANDED, _clip(first, 60))
    left, failed = _STAMP_LEFT.search(out), _STAMP_FAILED.search(out)
    if left:
        said += ("; stamp left uncommitted in %s - re-run close-phase there once "
                 "it is clean" % (_clip(left.group(1), 60),))
    elif failed:
        said += "; stamp left uncommitted: %s" % (_clip(failed.group(1), 80),)
    return said, None


def finish_signoff(ctx, phase):
    """The commit, the landing and the lock release after a recorded verdict;
    the `done` instruction, or the decision or stop that held it. The phase's
    CI run is read and recorded first, so the sign-off commit carries it."""
    stop = ci_before_signoff(ctx, phase, at_commit=True)
    if stop is not None:
        return stop
    sha, stop = commit_signoff(ctx, phase)
    if stop is not None:
        return stop
    if sha:
        ctx["did"].append("committed %s" % (sha[:7],))
    said, stop = land(ctx, phase)
    if stop is not None:
        return stop
    ctx["did"].append(said)
    return finish(ctx, "signed off (%s)" % (
        (phase.get("review") or {}).get("status") or "passed",))


def signoff_step(ctx, phase):
    """The one step a `sign-off` answer runs."""
    if not signed_off(phase):
        stop = run_signoff(ctx, phase)
        if stop is not None:
            return stop
        _manifest, phase = load_phase(ctx)
    return finish_signoff(ctx, phase)


def apply_phase_answer(ctx, manifest, phase, pending, answer, reason,
                       fixes):
    """Act on an answer to one of sign-off's decisions."""
    name = pending["decision"]
    held = signoff_held(ctx)
    if answer == "fix":
        return add_fix_tasks(ctx, phase, fixes)
    if answer == "carry":
        ids = carry_ids(pending)
        hold_signoff(ctx, "the carry answer", **{CARRIED_FIELD: dict(
            dict(held.get(CARRIED_FIELD) or {}),
            **dict((fid, ctx["carryTo"].strip()) for fid in ids))})
        ctx["did"].append("carried %s to %s" % (", ".join(ids) or "nothing",
                                                ctx["carryTo"].strip()))
        if name == "triage":
            return None
    if name == "triage" and answer == "leave":
        hold_signoff(ctx, "the leave answer", **{LEFT_FIELD: dict(
            dict(held.get(LEFT_FIELD) or {}),
            **dict((fid, reason.strip()) for fid in fixes))})
        ctx["did"].append(_clip("left %s open: %s" % (", ".join(fixes),
                                                      reason.strip()), 160))
        return None
    if answer == "one-more-round":
        hold_signoff(ctx, "the one-more-round answer",
                     **{EXTRA_ROUNDS_FIELD: extra_rounds(held) + 1})
        ctx["did"].append("one more review round allowed")
        if not pending.get("fixesAfter"):
            return None
        answer = "re-review"
    if answer in ("redispatch", "re-review"):
        return dispatch_phase_review(ctx, phase)
    if answer == "not-reachable":
        # The question stays open: the next `next` asks it again, and nothing
        # signs the phase off until a human answers booted.
        park(ctx, pending)
        return _stopped(ctx, "the runtime boot was not confirmed (%s), so the "
                        "phase is not signed off; answer booted once a human "
                        "has booted it, or decline with what failed"
                        % (_clip(reason, 120),))
    if answer == "decline":
        return decline_answer(ctx, phase, name, reason)
    if name == "triage" and answer == "accept":
        hold_signoff(ctx, "the accepted reviewer answers", **{
            _fr.SETTLED_FIELD: _fr.settlement_after(
                held.get(_fr.SETTLED_FIELD), pending.get("answers") or [],
                reason)})
        ctx["did"].append("%d reviewer answer(s) accepted"
                          % (len(pending.get("answers") or []),))
        return None
    head = git_head(ctx)
    if answer in ("sign-off", "carry"):
        # At the round cap `carry` signs off too, its reason the summary.
        given = {"summary": reason,
                 "unreviewedFixes": list(pending.get("fixesAfter") or []),
                 SIGNOFF_ANSWERED: bound_at(reason, head)}
    elif answer == "accept" and name == "gate-coverage":
        given = {"coverageAccepted": coverage_bound(held, phase, reason, head)}
    elif answer == "accept":
        given = {"breachAccepted": bound_at(reason, head)}
    elif answer == "booted":
        given = {"bootConfirmed": bound_at(reason, head)}
    elif answer == "no-ff":
        given = {"noFf": True}
    elif answer == "leave":
        given = {"leave": reason}
    else:
        given = {}
    hold_signoff(ctx, "the %s answer" % (answer,), **given)
    return signoff_step(ctx, phase)


def decline_answer(ctx, phase, name, reason):
    """A human's no to one of sign-off's decisions: their words are kept for
    the summary, the decision is dropped, and the green gate it was asked over
    is no longer reused. The drive goes on to any task still open - the remedy
    a human added, before or after answering: `drive_locked` takes a decline
    sent to a decision set aside for that task here too - and with none, stops
    naming how to add one."""
    declined = list(signoff_held(ctx).get("declined") or [])
    hold_signoff(ctx, "the decline answer", **{
        "declined": declined + ["%s: %s" % (name, reason)], GATE_HELD: None,
        SIGNOFF_ANSWERED: None})
    ctx["did"].append("%s declined" % (name,))
    if any(t.get("status") not in _mio.TERMINAL for t in _tasks(phase)):
        return None
    return _stopped(ctx, "the human declined %s; their words are kept for the "
                    "summary. %s" % (name, DECLINE_REMEDY % (phase["id"],
                                                             phase["id"])))


def stamp_committed(ctx, phase):
    """Whether the `mergedAt` the working copy holds for `phase` is the one HEAD
    holds - in the plan's own file or, in a sharded plan, the phase's shard. A
    stamp HEAD does not hold, or one that cannot be read there, is not committed
    - the first file of the two HEAD holds the phase in answers, so an index stub
    carrying an older stamp never speaks for a shard that does not: this is asked so that the landing is run again, never so that it is skipped."""
    base = os.path.dirname(os.path.abspath(ctx["manifest"]))
    shard = os.path.join(base, *_mio.shard_rel_path(phase["id"]).split("/"))
    for path in (shard, ctx["manifest"]):
        if not os.path.isfile(path):
            continue
        code, out, _err = carry_git(os.path.dirname(os.path.abspath(path)), [
            "show", "HEAD:./%s" % (os.path.basename(path),)])
        try:
            body = json.loads(out.decode("utf-8", "replace")) if code == 0 else {}
        except ValueError:
            continue
        held = body if body.get("id") == phase["id"] else next(
            (p for p in body.get("phases") or []
             if isinstance(p, dict) and p.get("id") == phase["id"]), None)
        if held:
            return held.get("mergedAt") == phase.get("mergedAt")
    return False


def landing_open_why(ctx, manifest, phase):
    """The sentence saying why a phase whose plan records it as landed may not
    be settled, or None: its branch still stands (or git would not say), the
    checkout is not on the parent, or the stamp is in the working copy only.
    A trigger for asking `close-phase.py` again, never an answer: the landing
    verb settles what it can and says the rest, so a repaired state costs one
    run and an unrepairable one stops again with the verb's own words."""
    branch = phase.get("branch")
    parent = _branch.parent_branch(manifest.get("meta"), phase)["branch"]
    if _worktrees.ref_exists(ctx["gitRoot"], branch)["exists"] is not False:
        return "%s still stands or git would not say" % (branch,)
    code, out, _err = carry_git(ctx["gitRoot"], [
        "symbolic-ref", "--short", "-q", "HEAD"])
    on = out.decode("utf-8", "replace").strip()
    if code != 0 or on != parent:
        return "the checkout is on %s, not %s" % (on or "no branch", parent)
    if not stamp_committed(ctx, phase):
        return "the landing stamp is in the working copy and in no commit"
    return None


def sign_off(ctx, manifest, phase):
    """Every task is terminal: the phase review, the triage, or - for a phase
    already signed off - the rest of the one step.

    A PHASE THE PLAN RECORDS AS LANDED IS NOT THEREFORE SETTLED: a landing that
    stopped unsettled has already written its stamp, so the step after the stop
    would read `mergedAt` and report it landed without asking the landing again.
    `landing_open_why` is the question; the answer is the landing's."""
    if signed_off(phase):
        if phase.get("mergedAt") or not phase.get("branch"):
            if (phase.get("mergedAt") and phase.get("branch")
                    and landing_open_why(ctx, manifest, phase)):
                said, stop = land(ctx, phase)
                if stop is not None:
                    return stop
                ctx["did"].append(said)
            return finish(ctx, "already signed off (%s)%s" % (
                phase["review"]["status"], ", and landed"
                if phase.get("mergedAt") else ""))
        return finish_signoff(ctx, phase)
    stop = ci_before_signoff(ctx, phase)
    if stop is not None:
        return stop
    # A phase gate launched in the background was launched by a sign-off
    # answer, at this head: the step it interrupted goes on from its row. At
    # another head that answer was about other code, so the triage asks again.
    launched = read_launch(ctx)
    if isinstance(launched, dict):
        if launched.get("head") == git_head(ctx):
            return signoff_step(ctx, phase)
        spend_launch(ctx)
    # A triage answered `sign-off` at this head goes on to the step that answer
    # runs, whose own decisions are computed there again; at another head the
    # answer was about other code, so the triage asks again.
    if held_at(signoff_held(ctx), SIGNOFF_ANSWERED, git_head(ctx)):
        return signoff_step(ctx, phase)
    return triage(ctx, manifest, phase)


def stalled_why(manifest, phase):
    unmet = _status_facts.unmet_refs(manifest)
    open_tasks = [t for t in _tasks(phase) if t.get("status") not in _mio.TERMINAL]
    parts = []
    for task in open_tasks[:3]:
        waits = unmet.get(task["id"]) or []
        parts.append("%s %s%s" % (task["id"], task.get("status"),
                                  (" on " + ",".join(waits[:2])) if waits else ""))
    more = len(open_tasks) - 3
    return "; ".join(parts) + (" +%d more" % (more,) if more > 0 else "")


# The ceiling a task records nothing usable for: the new-task template's.
# `audit-task.py`'s `_attempt_ceiling` is the rule `start` and `unblock` refuse
# by, and an entry point may not import another, so it is mirrored here; the
# `bk` cases run each printed remedy through the real verb, which is what goes
# red if the two disagree.
DEFAULT_MAX_ATTEMPTS = 3


def attempts_spent(task):
    """Whether `task` has spent the attempts it may take - the line past which
    `start` refuses it and `unblock` is the only verb that takes it back; below
    it `start` runs the task, and `unblock` would clear a block without
    running it."""
    ceiling = task.get("maxAttempts")
    if isinstance(ceiling, bool) or not isinstance(ceiling, int) or ceiling < 1:
        ceiling = DEFAULT_MAX_ATTEMPTS
    return (_mio.recorded_attempt(task) or 0) >= ceiling


def blocked_remedy(tasks):
    """The remedy line for each blocked task among the first three of `tasks`
    (the ones a stalled print names): `unblock` with the human's words once
    its attempts are spent, else `start`. Empty when none is blocked."""
    said = [('unblock %s --reason "<their words>"' if attempts_spent(t)
             else "start %s") % (t["id"],)
            for t in tasks[:3] if t.get("status") == "blocked"]
    return [REMEDY_HEAD + "; ".join(said)] if said else []


def blocked_stop(name, tasks, **fields):
    """A blocked print's lines: its line, each blocked task's remedy, then the
    rule under it."""
    lines = step_text(name, **fields)
    return lines[:1] + blocked_remedy(tasks) + lines[1:]


def finish_task(ctx, task):
    """A task-scoped drive is through: give back a lock this drive took. What
    the drive knows of a task is on the task and its records."""
    stop = release_lock(ctx)
    if stop is not None:
        return stop
    closed = any(d.startswith("%s %s" % (CLOSED, task["id"])) for d in ctx["did"])
    why = "%s%s" % ("" if closed else "already ", task.get("status") or "?")
    if task.get("commit"):
        why = "%s at %s" % (why, str(task["commit"])[:7])
    return done_task_said(ctx, task["id"], why)


def drive_task(ctx):
    """The steps of the one task `ctx["only"]` names: start it, advance it, and
    finish when it is terminal. Its siblings and sign-off are not touched."""
    for _ in range(8):
        manifest, phase = load_phase(ctx)
        task = _mio.tasks_by_id(manifest).get(ctx["only"]) or {}
        arm = _decide.decide({"point": "status", "status": task.get("status"),
                              "terminal": _mio.TERMINAL,
                              "known": _phases.STATUS})["arm"]
        if arm == "finish":
            return _as_result(review_answer_owed(ctx, task)
                              or finish_task(ctx, task))
        if arm == "stop-unknown":
            return _stopped(ctx, "%s has status %r, which the plan's vocabulary "
                                 "does not hold, so the drive will not start it"
                            % (ctx["only"], task.get("status")))
        if arm == "stop-blocked":
            ctx["stop"] = "stop-blocked"
            return E_STOPPED, "\n".join(blocked_stop(
                "stop-blocked", [task], phase=ctx["phase"], task=task["id"],
                why=_clip(str(task.get("blockedReason") or "no reason recorded"), 120)))
        if arm == "start":
            stop = scope_gap(ctx, task) or start_task(ctx, task)
            if stop is not None:
                return stop
            continue
        said = advance(ctx, manifest, phase, task)
        if said is not None:
            return _as_result(said)
    return E_STOPPED, ("%s %s: stopped - the drive of %s made no progress; run "
                       "with --verbose to see each verb's answer"
                       % (PREFIX, ctx["phase"], ctx["only"]))


def drive(ctx, answer=None, reason=None, fixes=()):
    """`(code, instruction_or_text)` for one `next`. The lock is kept only while
    a decision is PENDING (handed to the human, the next `--answer` must find
    it) or a dispatch is OUT (a task started whose executor or reviewer return
    is not filed yet); every other non-zero return after it was taken
    gives it back here, the one exit every arm shares, so no refusal strands it.
    The one exception is a usage refusal whose plan cannot be read to tell
    whether a dispatch is out: the lock is kept, because releasing it could let
    a second session take a phase whose executor may still be running, and the
    next drive over a readable plan gives it back."""
    stop = take_lock(ctx)
    if stop is not None:
        return stop
    try:
        sweep_base_trees(ctx)
        code, said = drive_locked(ctx, answer, reason, fixes)
        settle_redo_pins(ctx)
    except ValueError as exc:
        code, said = E_STOPPED, "%s %s: stopped - %s" % (PREFIX, ctx["phase"], exc)
    except BaseException:
        # Not a stop this driver knows: give the lock back, then let it surface.
        if lock_held(ctx):
            release_lock(ctx)
        raise
    give, kept_why = lock_to_give_back(code, ctx)
    if kept_why:
        said = "%s\n%s" % (said, kept_why)
    if not give:
        return code, said
    refused = release_lock(ctx)
    if refused is not None:
        return code, "%s\n%s" % (said, refused[1])
    return code, said


def lock_to_give_back(code, ctx):
    """`(give_back, note)`: whether a drive that returned `code` still holds a
    lock nobody will answer for - the lock is taken and the return is a stop,
    or a usage refusal with no decision open on the phase and no dispatch out
    to keep it for - and a line to print when the lock was kept for want of an
    answer."""
    if not lock_held(ctx):
        return False, None
    if code == E_STOPPED:
        return True, None
    if code != E_USAGE:
        return False, None
    held, why = lock_held_for(ctx)
    if why:
        return False, "%s %s: phase lock kept - the plan could not be read to tell " \
                      "whether a decision is open or a dispatch is out (%s); a " \
                      "later next releases it" % (PREFIX, ctx["phase"], why)
    return not held, None


def lock_held_for(ctx):
    """`(held, why)`: whether the phase lock has somebody to answer for - a
    decision open on the phase (`open_stop`), whose answer the next `next`
    carries, or a task dispatched whose return is not filed: an in-progress
    task handed out for its current start (`dispatch_out`), with no filed return
    of that role. A phase that has vanished has neither. `why` names the read
    error when the plan could not be read, in which case `held` is False and
    means nothing."""
    try:
        _manifest, phase = load_phase(ctx)
    except ValueError:
        return False, None
    except OSError as exc:
        return False, "%s: %s" % (type(exc).__name__, exc)
    if open_stop(phase) is not None:
        return True, None
    for task in _tasks(phase):
        if task.get("status") != "in_progress":
            continue
        for role in ("executor", "reviewer"):
            if (dispatch_out(ctx, task, role)
                    and filed(ctx, task, role) == (None, None)):
                return True, None
    return False, None


def drive_locked(ctx, answer, reason, fixes):
    """The body of `drive`, run with the phase lock held.

    THE DECISION IS COMPUTED, NEVER READ BACK. The drive runs from the plan,
    git and the records as they are, and prints the decision it comes to - no
    stored one. An answer is carried to the decision it was given to, the
    phase's open stop (`open_stop`), and applied only where the drive computes
    that same decision again (`answer_meets`, which raises `AnswerMet`); one
    the drive does not compute again is not applied, and a did-line says so.
    An open stop the drive did not come to again is set aside, so the record
    never holds one open past the facts that gave it."""
    _manifest, phase = load_phase(ctx)
    stop = open_stop(phase)
    route, _none = _pending_turn("route", {
        "asked": stop, "answer": answer, "reason": reason,
        "only": ctx.get("only"), "fixes": fixes, "carryTo": ctx.get("carryTo"),
        "admissible": lambda: advance_admissible(phase)})
    if route == "answer-nothing":
        return E_USAGE, "%s %s: %s" % (PREFIX, ctx["phase"], answer_refusal(
            ctx, None, answer, reason))
    if route == "advance-no-reason":
        return E_USAGE, "%s %s: --answer %s needs --reason: it is recorded " \
                        "with the phase" % (PREFIX, ctx["phase"], answer)
    if route == "advance":
        ctx["advance"] = reason
        code, said = drive_phase(ctx, phase)
        if ctx.pop("advance", None) is not None:
            ctx["did"].append(ADVANCE_NOT_APPLIED % ("no triage was reached",))
        return code, said
    given = None
    if route == "answer":
        given = {"word": answer, "asked": dict(stop[PARKED_FIELD]), "spent": False}
        ctx[ANSWER_GIVEN] = given
    code, said = drive_answering(ctx, answer, reason, fixes)
    if given is not None and not given["spent"]:
        ctx["did"].append(answer_not_applied(given))
    if stop is not None and code != E_USAGE:
        set_aside_unmet(ctx, stop)
    return code, said


def drive_on(ctx):
    """The drive from wherever the plan stands: the one task `only` names,
    else the phase."""
    if ctx.get("only"):
        return drive_task(ctx)
    return drive_phase(ctx, load_phase(ctx)[1])


def drive_answering(ctx, answer, reason, fixes):
    """`drive_on`, applying this `next`'s answer where the drive computes the
    decision it was given to: refused there as `answer_refusal` refuses it -
    over the decision computed now, never the one recorded - else applied,
    and the drive goes on from what the answer left."""
    try:
        return drive_on(ctx)
    except AnswerMet as met:
        pending = met.pending
    manifest, phase = load_phase(ctx)
    refused = (answer_refusal(ctx, pending, answer, reason, fixes)
               or carry_target_refusal(ctx, manifest, phase, answer))
    if refused:
        return E_USAGE, "%s %s: %s" % (PREFIX, ctx["phase"], refused)
    said = apply_answer(ctx, manifest, phase, pending, answer, reason,
                        fixes)
    if said is not None:
        return _as_result(said)
    return drive_on(ctx)


def set_aside_unmet(ctx, stop):
    """Drop the identity `stop` held open when this `next` did not come to
    that decision again - it was answered, or the facts give another or none -
    so the record holds no stop open past the facts that gave it. A stop the
    drive replaced with another, or printed again, is left as it is."""
    held = open_stop(load_phase(ctx)[1])
    if held is None or not _decide.same_decision(held[PARKED_FIELD],
                                                 stop[PARKED_FIELD]):
        return
    if _decide.same_decision(ctx.get(PRINTED_DECISION), stop[PARKED_FIELD]):
        return
    unpark(ctx)


def drive_phase(ctx, phase):
    """The steps of the whole phase, from wherever its tasks stand: start and
    advance each in turn - or, at a width above 1, a wave of them at once -
    then sign-off once every one is terminal."""
    width, basis, problem = wave_width(ctx["config"])
    if problem:
        return _stopped(ctx, problem)
    if width > 1 and not drive_wave(phase):
        width, basis = hooks_width(ctx, width, basis)
    for _ in range(4 * len(_tasks(phase)) + 4):
        manifest, phase = load_phase(ctx)
        owed = review_answers_owed(ctx, phase)
        if owed is not None:
            return _as_result(owed)
        if width > 1 or drive_wave(phase):
            said = wave_step(ctx, manifest, phase, width, basis)
            if said is None:
                continue
            if said is not NO_WAVE:
                return _as_result(said)
        idle = not any(t.get("status") == "in_progress" for t in _tasks(phase))
        ready = sorted(_status_facts.ready_tasks(manifest)) if idle else []
        task, how = next_task(manifest, phase, red_at_base(
            ctx, ready, gate_step_names(manifest, phase, ready))[0]
            if idle else None)
        if task is None:
            if all(t.get("status") in _mio.TERMINAL for t in _tasks(phase)):
                said = sign_off(ctx, manifest, phase)
                if said is HANDED_BACK:
                    continue
                return _as_result(said)
            return E_OK, stalled_said(
                ctx, [t for t in _tasks(phase)
                      if t.get("status") not in _mio.TERMINAL],
                stalled_why(manifest, phase))
        if how == "ready":
            stop = scope_gap(ctx, task) or start_task(ctx, task)
            if stop is not None:
                return stop
            continue
        said = advance(ctx, manifest, phase, task)
        if said is not None:
            return _as_result(said)
    return E_STOPPED, ("%s %s: stopped - the drive made no progress over every "
                       "step the plan allows; run with --verbose to see each "
                       "verb's answer" % (PREFIX, ctx["phase"]))


def _as_result(said):
    """An instruction is exit 0; a stop is already `(code, text)`."""
    return said if isinstance(said, tuple) else (E_OK, said)


# --- submit: the agent's own last act ----------------------------------------
STAMP_TOKEN = "audit-stamp:"
# What a placeholder stands in for while the shape is checked before the fields
# `submit` fills exist: the check is about what the AGENT sent.
_FILLED_LATER = {"stamp": "filled by submit",
                 "redFirst": {"status": "proved", "basis": "filled by submit"}}


def paths_last(named, where):
    """The words of a stop that carries paths: `named` - what the stop is about,
    its task, patch, pin and verb, with no path in it - then each `(label,
    text)` of `where` that holds anything, a path or a command spelled with
    one, after it.

    WHY THE ORDER IS THE RULE. Every reader that shortens a stop keeps its
    head: the signal line's basis is `stop_basis` cut by `_fit`, `--explain`
    keeps a long text's first line cut at a fixed width, and a suite's
    diagnostic prints a slice. A temp or project path is as long as the
    machine makes it - spaced and linked on a runner - so one in front of the
    named words pushes them past any of those cuts, and the reader is left
    with a path and no task. `ps1` in `tests/test_drive_phase.py` walks every
    `_stopped` call of this module and names one whose words read a path-like
    name without coming through here - directly, or through a function every
    return of which is a call of this - unless an excuse with its reason
    covers it; the names it reads as path-like are its own list, so a path
    under another name passes it. `sd14` holds the redo stop to the order
    under a long spaced root."""
    placed = ["%s: %s" % (label, text) for label, text in where if text]
    return "%s - %s" % (named, "; ".join(placed)) if placed else named


def relayed_beside(ctx, stop, named, where):
    """A verb's stop `(code, text)` with `named` and `where` put in front of
    it: `named` leads, then each placed clause, then the verb's own words whole
    as the last one, under the one stop prefix. The code is the verb's, and
    `ctx["stop"]` - the kind the verb set - is not touched. A verb's stop can
    open on a long path, so words added after it sit past a head-keeping clip
    (`paths_last`)."""
    code, text = stop
    lead = "%s %s: stopped - " % (PREFIX, ctx["phase"])
    said = text[len(lead):] if text.startswith(lead) else text
    return code, lead + paths_last(named, list(where) + [("verb said", said)])


def _stopped(ctx, why):
    ctx["stop"] = "stopped"
    return E_STOPPED, "%s %s: stopped - %s" % (PREFIX, ctx["phase"], why)


def submit_target(manifest, target):
    """`(task, phase)` the id names - a task with its phase, or `(None, phase)`
    for a phase id - or `(None, None)` when it names neither."""
    for phase in manifest.get("phases") or []:
        if not isinstance(phase, dict):
            continue
        if phase.get("id") == target:
            return None, phase
        for task in _tasks(phase):
            if task["id"] == target:
                return task, phase
    return None, None


def skipped_review_skill(manifest, phase, body):
    """None when `body`, a phase reviewer's return, names the review skill
    `_areas.resolve_review_skill` resolves for `phase` in `INVOKED_FIELD`, or
    says in `UNAVAILABLE_FIELD` what the Skill tool answered when the skill
    would not load - or when no skill resolves - else the refusal `submit`
    stops with.

    The drive itself reads no reviewer's Skill calls - a headless session's
    runner reads them off its stream (`uninvoked_skills`) - so the return is
    where that reviewer says it used the skill its brief named, and a
    return that says neither that nor why it could not is refused rather than
    filed as a review the skill never shaped. A plugin-qualified name meets a
    bare one, as for a headless session."""
    skill, basis = _areas.resolve_review_skill(manifest, phase)
    if not skill:
        return None
    named = body.get(INVOKED_FIELD) if isinstance(body, dict) else None
    listed = [str(n) for n in named] if isinstance(named, list) else []
    if _bare_skill(skill) in [_bare_skill(n) for n in listed]:
        return None
    if unavailable_reason(body):
        return None
    held = ("is absent" if named is None else
            "is not a list" if not isinstance(named, list) else
            "is empty" if not listed else "names only %s" % (", ".join(listed),))
    return ("the phase return for %s does not name the review skill %s (basis: "
            "%s) as invoked: its `%s` %s, and it has no `%s`. Invoke %s through "
            "the Skill tool and review with it, then end your last message on a "
            "return object listing it in `%s` - or, when the Skill tool would "
            "not load it, on one whose `%s` holds what the Skill tool said. "
            "Nothing filed."
            % (phase.get("id"), skill, basis, INVOKED_FIELD, held,
               UNAVAILABLE_FIELD, skill, INVOKED_FIELD, UNAVAILABLE_FIELD))


def unavailable_reason(body):
    """The non-blank text a return holds in `UNAVAILABLE_FIELD`, stripped, else
    None - a blank or non-string value says nothing about why the skill did
    not load, so it is no answer."""
    said = body.get(UNAVAILABLE_FIELD) if isinstance(body, dict) else None
    return said.strip() if isinstance(said, str) and said.strip() else None


def unavailable_skill_finding(manifest, phase, body, plan_path):
    """`body` with one med finding added when the phase resolves a review skill
    and the return says, in `UNAVAILABLE_FIELD`, that it could not be loaded -
    the finding naming the skill, its basis and the reason, cited at
    `plan_path`, where the name is declared - and its verdict `findings`; else
    `body` unchanged.

    A review skill that cannot load where the reviewer runs - a misspelt name,
    one not installed on this machine or in CI - would otherwise get every phase
    return refused, and a refusal no reviewer can answer is no gate. Filing the
    return and raising the gap to triage puts the decision with a human: fix
    the name, install the skill, or accept a review without it."""
    skill, basis = _areas.resolve_review_skill(manifest, phase)
    reason = unavailable_reason(body)
    if not skill or not reason:
        return body
    findings = list(body.get("findings") or [])
    ids = [f.get("id") for f in findings if isinstance(f, dict)]
    numbered = [i for i in ids if isinstance(i, int) and not isinstance(i, bool)]
    findings.append({
        "id": max(numbered) + 1 if numbered else len(findings) + 1,
        "severity": "med", "file": plan_path,
        "issue": "the review skill %s (basis: %s) could not be invoked, so this "
                 "phase review was not shaped by it; the reviewer reported: %s"
                 % (skill, basis, reason),
        "resolution": "make %s loadable where the phase reviewer runs (the name "
                      "as declared, the skill installed), then review again - or "
                      "accept this review without it" % (skill,)})
    return dict(body, findings=findings, verdict="findings")


def submitted_shape(role, body, fills, task=None):
    """The ways `body` falls short of `role`'s shape, judged with each field in
    `fills` set aside: those are `submit`'s to supply, not the agent's. `task`
    is passed through for a reviewer in `mode: task`, so an unsupported
    `matches` is refused rather than filed."""
    if not isinstance(body, dict):
        return _fr.return_problems(role, body, task)
    held = dict(body)
    held.update((name, _FILLED_LATER[name]) for name in fills)
    return _fr.return_problems(role, held, task)


def string_fields(value, field=""):
    """`[(field, string)]` for every string leaf under `value`, each field named
    the way a reader finds it again: `outcome.technical`, `testsAdded[0]`."""
    if isinstance(value, str):
        return [(field or "the return", value)]
    if isinstance(value, dict):
        return [pair for key, item in value.items()
                for pair in string_fields(
                    item, "%s.%s" % (field, key) if field else str(key))]
    if isinstance(value, list):
        return [pair for index, item in enumerate(value)
                for pair in string_fields(item, "%s[%d]" % (field, index))]
    return []


def machine_path_refusal(project, body):
    """None when no string in `body` carries a machine path, else the refusal.

    The same predicate `audit-task.py add` refuses a description with,
    `_journal_io.check_free_text`, asked of every string in the return: a filed
    return lands in a committed, hash-chained directory, and the writer's own
    scrub would otherwise rewrite what the agent claimed without telling it. The
    first field's refusal carries the remedy; the rest are named after it, and
    no value is ever echoed."""
    refusals = [(field, why) for field, why in
                ((field, _journal_io.check_free_text(project, field, text))
                 for field, text in string_fields(body)) if why]
    if not refusals:
        return None
    others = [field for field, _why in refusals[1:]]
    return refusals[0][1] + ((" Also: %s." % (", ".join(others),)) if others else "")


def already_filed(ctx, task):
    """What says `task`'s executor return for its current start is on the
    record, else None: the writer's record on the task as the plan holds it
    now (`_fr.record_where`), else a return file filed under the start before
    the record existed (`role_return_filed`). A plan that cannot be read is
    said, never read as nothing recorded."""
    fresh, why = current_task(ctx, task)
    if why:
        return why
    record = _fr.writer_record(fresh)
    if record is not None:
        return _fr.record_where(fresh, record)
    return role_return_filed(ctx, task, "executor")


def role_return_filed(ctx, task, role):
    """The project-relative path of `task`'s `role` return FILE for its current
    start when one is filed - on disk, or when a `task.return.filed` journal
    row already names it, EVEN WITH THE FILE DELETED (an executor once
    filed a placeholder, deleted it, and filed again, and nothing recorded
    either filing) - else None. No executor return is filed as a file now
    (`already_filed` asks the record first); one a start already holds is
    still found here."""
    path = _fr.return_path(ctx["evidence"], task, role)
    if not path:
        return None
    if os.path.exists(path):
        return project_relative(ctx, path)
    try:
        rows = _journal_io.read_all(ctx["project"], ctx["config"])
    except Exception:                                          # noqa: BLE001
        return None
    why = _fr.refiling_refusal(rows, path, ctx["project"])
    return ("%s: %s" % (project_relative(ctx, path), why)) if why else None


def _utc_stamp():
    return datetime.datetime.now(datetime.timezone.utc).strftime(
        "%Y-%m-%dT%H:%M:%SZ")


def declares_test(task):
    """Whether `task` names a test file - in `files` or as a `tests.add` case -
    for the red-first helper to copy over HEAD."""
    tests = task.get("tests") or {}
    named = [str(f) for f in task.get("files") or []] + [
        str(a).split(":", 1)[0] for a in tests.get("add") or []]
    return any(_fr.is_test_path(p.strip()) for p in named)


def red_args(project, manifest, task_id, cmd, cases=(), introduces=(),
             deps_from=None, fix_by_gate=False):
    """The arguments of `stamp-verification.py red` for `task_id` over `cmd`, in
    the tree `project`: the one spelling `submit` runs for an executor and the
    drive runs after a writer session, so the two proofs cannot differ by how
    they were asked for - but for `fix_by_gate`, which the writer path alone
    passes: its return is filed only over a green task gate that can stand
    for the fix leg (`gate_binding`), while an executor's return has no such
    gate behind it when `submit` files it."""
    extra = []
    for flag, values in (("--case", cases), ("--introduces", introduces)):
        for value in values:
            extra += [flag, value]
    if deps_from:
        extra += ["--deps-from", deps_from]
    extra.append("--derive-introduces")
    if fix_by_gate:
        extra.append("--fix-by-gate")
    return ["red", "--project", project, "--manifest", manifest, "--task",
            task_id, "--json"] + extra + ["--"] + list(cmd)


def red_block(ctx, task, args, cmd, tree=None):
    """`(block, None)` - the helper's `redFirst` block for `task` - or
    `(None, stop)`. A test that passed without the fix gets no block from the
    helper, and so no filing: the work is to fix the test. `tree` is the
    task's own worktree in a wave, whose test files and HEAD the red run reads."""
    block, _payload, stop = red_run(ctx, task, red_args(
        tree or ctx["gitRoot"], ctx["manifest"], task["id"], cmd, args.case,
        args.introduces, args.deps_from))
    return block, stop


def red_run(ctx, task, argv):
    """`(block, payload, None)` for one `stamp-verification.py red` run over
    `argv` (`red_args`) - the helper's block and its whole payload, which
    carries the test files' digest - or `(None, None, stop)`: the helper's
    refusal relayed whole, or the sentence that it gave no block."""
    block, payload, why = red_reading(ctx, task, argv)
    if why is None:
        return block, payload, None
    kind, code, text = why
    if kind == "refused":
        return None, None, relay_refusal(ctx, "stamp-verification.py", code, text)
    return None, None, _stopped(ctx, "the red-first helper gave no block (exit "
                                "%d): %s Nothing filed." % (code, text))


def red_reading(ctx, task, argv):
    """`(block, payload, None)` - as `red_run` - or `(None, None, why)`, `why`
    being `("refused", exit, the helper's words)` or `("no-block", exit, its
    note)`: what each caller turns into its own stop or decision."""
    ctx.pop(PROOF_STAGE, None)
    began, clock = _utc_stamp(), time.monotonic()
    code, out, err = run_verb(ctx, "stamp-verification.py", argv)
    ms = int(round((time.monotonic() - clock) * 1000))
    try:
        payload = json.loads(out)
    except ValueError:
        ctx[PROOF_STAGE] = proof_stage(began, ms, None, code)
        if not declares_test(task):
            # A PROOF THE PLAN GAVE NOTHING TO MAKE WITH. A tdd task naming no
            # test file - a fix task over a finding that names only source -
            # has no case to copy over HEAD, and the helper refuses before
            # anything runs. That is `could-not-prove` with its words, filed so
            # the reviewer reads it, rather than a stop no return can pass.
            return {"status": "could-not-prove", "at": _utc_stamp(),
                    "basis": "%s declares no test file in `files` or `tests.add`, "
                             "so no red could be run; the helper said: %s"
                             % (task["id"], " ".join((out + err).split()))}, {}, None
        return None, None, ("refused", code, out + err)
    ctx[PROOF_STAGE] = proof_stage(began, ms, payload, code)
    block = payload.get("redFirst") if isinstance(payload, dict) else None
    printed = payload.get("printed") if isinstance(payload, dict) else None
    ctx["printed"] = printed if isinstance(printed, list) else None
    if not isinstance(block, dict):
        return None, None, ("no-block", code, (payload.get("note") if isinstance(
            payload, dict) else None) or "no note")
    return block, payload, None


def take_stamp(ctx, task, tree=None):
    """`(line, None)` - the `audit-stamp:` line for the tree now, over the task's
    declared files - or `(None, stop)` when the take names no tree. The tree is
    the task's own worktree in a wave, else the phase tree."""
    code, out, err = run_verb(ctx, "stamp-verification.py", [
        "take", "--project", tree or ctx["gitRoot"], "--manifest", ctx["manifest"],
        "--task", task["id"], "--json"])
    try:
        taken = json.loads(out)
    except ValueError:
        taken = {}
    line = taken.get("line") if isinstance(taken, dict) else None
    head = ((taken.get("stamp") or {}) if isinstance(taken, dict) else {}).get("head")
    if code != 0 or not isinstance(line, str) or not line.startswith(STAMP_TOKEN):
        return None, _stopped(ctx, "the stamp is missing - `stamp-verification.py "
                              "take` exited %d with no %s line: %s Nothing filed."
                              % (code, STAMP_TOKEN, _excerpt.reason_of(err, out)))
    if not head:
        return None, _stopped(ctx, paths_last(
            "the stamp is missing - git named no HEAD, so the stamp binds the "
            "claims to no tree. Nothing filed.",
            [("tree", tree or ctx["gitRoot"])]))
    return line, None


def submit_tree(ctx, phase, task):
    """`(tree, None)` - the worktree whose marker names `task`, as git lists it
    (`member_tree`), or None when the task runs in the phase tree - or
    `(None, stop)` when the driver's open wave holds a tree for the task and
    git lists none: it is gone. Never read from the agent's working directory:
    an agent's shell does not stay where it was put. A tree a redo keeps
    carries a marker naming the redo's key rather than the task, so it is
    never the one a return is filed against. When git will not list its
    worktrees, which tree the task works in is not known, and that stops the
    filing rather than reading as the phase tree."""
    try:
        tree = member_tree(ctx, task["id"])
    except ValueError as exc:
        return None, _stopped(ctx, "%s. Nothing filed." % (exc,))
    if tree:
        return tree, None
    if task["id"] in (drive_wave(phase).get("held") or []):
        keys = [key for key, _path in asides_of(ctx, task["id"])]
        if keys:
            return None, _stopped(ctx, (
                "the wave holds a tree for %s, and git lists none whose marker "
                "names it: its marker now names %s, the key a redo keeps an old "
                "tree under, so the redo stopped part way. next %s cuts the "
                "task's tree again beside it; file there. Nothing filed."
                % (task["id"], ", ".join(keys), ctx["phase"])))
        return None, _stopped(ctx, "the wave holds a tree for %s, and git lists "
                              "none whose marker names it: it is gone. Nothing "
                              "filed." % (task["id"],))
    return None, None


# A wave member's changed paths its task does not declare, as `submit_strays`
# named them, filed in its executor return: the return is the member's alone and
# written once, where the plan is shared by every member submitting at once,
# none of them under the drive's lock. `stray_step` reads it back.
STRAYS_FIELD = "undeclaredPaths"
# The mark of an undeclared-change answer to that early question, so the
# integration applies the word only to the paths it was given for.
STRAYS_ASKED = "submit"


def submit_strays(ctx, manifest, phase, task, tree):
    """`(paths, basis, why)` - the changed paths of `task`'s attempt that it
    does not declare, spelled as the plan spells them, beside the basis that
    dated them; `paths` None beside why when git would not list the tree.

    ASKED WHERE THE COMMIT ASKS IT, while the executor is still there to say
    why. The commit refuses such a path (`commit-task-work.py`
    `attempt_refusal`), and it reached that refusal after the gate and the
    review had both run: a round lost each time, and the orchestrator's to
    repair by hand. So the question is the commit's own, through the same
    function on the same basis - `_scoped_commit.undeclared_changes` over the
    plan gate's reading of "declared" (`_config.declared_git_rels`, both
    halves: the `files` entries and the changed paths an honoured `outputs`
    pattern covers, listed off the tree being judged) and the attempt's start
    snapshot, a change dirty before the start being no change of this
    attempt's. A member's tree holds its task's work alone, so there every
    changed path past the records is the task's, and only what the task
    itself declares counts - the plan gate's reading of a bound tree
    (`_config.task_binding`), its outputs matched against the member tree's
    own changes. The caller refuses the serial filing on an
    answer; a member's is told and filed with the paths in its return, and
    the drive asks about them by name after its gate, before its review
    (`stray_step`)."""
    hc = _loader.load_hooks_config(modname="audit__config")
    records = list(dict.fromkeys(_invariants.record_rels(
        ctx["manifest"], phase, ctx["project"], ctx["gitRoot"])
        + list(drive_wave(phase).get("records") or [])))
    if tree:
        where = member_project(ctx, tree) or tree
        owned = hc.declared_git_rels(manifest, ctx["project"], ctx["gitRoot"],
                                     also=[task["id"]], only=task["id"],
                                     tree=tree)
        changes, why = _scoped_commit.undeclared_changes(
            tree, where, ctx["config"], None, None, owned, records)
        top, project = tree, where
    else:
        record, _none = _scoped_commit.start_snapshot(task)
        owned = hc.declared_git_rels(manifest, ctx["project"], ctx["gitRoot"],
                                     also=[task["id"]])
        changes, why = _scoped_commit.undeclared_changes(
            ctx["gitRoot"], ctx["project"], ctx["config"], record,
            task.get("startedAt"), owned, records)
        top, project = ctx["gitRoot"], ctx["project"]
    if changes is None:
        return None, None, why
    found = changes["strays"] if tree else changes["during"]
    paths = [hc.git_to_plan(p, top, project) for p in found]
    return paths, ("the tree's changes against its base" if tree
                   else changes["basis"]), ""


def strays_refusal(task, paths, basis):
    """The refusal of an executor return whose attempt changed paths its task
    does not declare: which, on what basis, and the two ways on - each worded
    as what the writer ends its last message on, since no submit command is
    left for a writer to run."""
    spelled = ",".join(paths)
    return ("%s changed %s outside its files (basis: %s). Nothing filed: its "
            "commit would refuse %s after the gate and the review, so it is "
            "settled now, while you can say why. Take the edit out and end your "
            "last message on your return again - or end it on this refusal "
            "with the reason each path is part of %s, and the orchestrator "
            "widens the scope with it (/audit:task scope %s --files +%s, the "
            "reason as a note)" % (task["id"], ", ".join(paths), basis,
                                      "it" if len(paths) == 1 else "them",
                                      task["id"], task["id"], spelled))


_HEX_SHA = re.compile(r"^[0-9a-f]{7,40}$")


def whole_head(ctx, head):
    """`head` as the whole commit id a phase return is keyed on and the driver
    looks it up under, when git resolves a shorter spelling of it to exactly one
    commit; `head` unchanged otherwise, so an unknown or ambiguous one is still
    the filing verb's refusal."""
    if not isinstance(head, str) or not _HEX_SHA.match(head) or len(head) == 40:
        return head
    try:
        done = subprocess.run(
            ["git", "-C", ctx["gitRoot"], "rev-parse", "--verify", "--quiet",
             head + "^{commit}"], capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=60)
    except (OSError, subprocess.SubprocessError):
        return head
    found = done.stdout.strip()
    return found if done.returncode == 0 and found.startswith(head) else head


def agreed_commits(phase, entries):
    """`entries` (a phase return's per-task answers) with each commit spelled as
    the plan records it, where the two are the same commit written at different
    lengths: the plan keeps twelve characters and git prints forty, and a
    prefix of one is the other. An entry naming another commit, or a task the
    phase does not hold, is left as typed for the verb to refuse."""
    recorded = dict((t["id"], t.get("commit")) for t in _tasks(phase))
    out = []
    for entry in entries:
        said = entry.get("commit") if isinstance(entry, dict) else None
        want = recorded.get(entry.get("id")) if isinstance(entry, dict) else None
        if (isinstance(said, str) and isinstance(want, str) and said != want
                and _HEX_SHA.match(said) and _HEX_SHA.match(want)
                and (said.startswith(want) or want.startswith(said))):
            entry = dict(entry, commit=want)
        out.append(entry)
    return out


def submit(ctx, manifest, args, cmd, text):
    """`(code, instruction_or_text)` for one `submit`."""
    task, phase = submit_target(manifest, args.id)
    if phase is None:
        return E_USAGE, "%s submit: no task or phase %r in %s" % (
            PREFIX, args.id, ctx["manifest"])
    ctx["phase"] = phase["id"]
    try:
        body = json.loads(text)
    except ValueError as exc:
        return _stopped(ctx, "the return on stdin does not parse as JSON (%s). "
                        "Nothing filed." % (exc,))
    machine = machine_path_refusal(ctx["project"], body)
    if machine:
        return _stopped(ctx, "the %s return for %s: %s" % (
            args.role, args.id, machine))
    if task is None and args.role == "reviewer":
        # Asked of each slice's return as well as a whole one: every slice's
        # brief carries the same review-skill section.
        skipped = skipped_review_skill(manifest, phase, body)
        if skipped:
            return _stopped(ctx, skipped)
    owed = task is not None and _fr.owes_red_first(task)
    executor = task is not None and args.role == "executor"
    if executor and owed and not cmd:
        return _stopped(ctx, "%s is a tdd task, so its red-first block is the "
                        "helper's: name the test command after `--`. Nothing "
                        "filed." % (task["id"],))
    # A tdd task that owes nothing (`expectRedFirst` false) and is given no
    # command: the driver files the not-attempted block itself, since no helper
    # ran and a typed block would claim a proof nothing made.
    unowed = (executor and not cmd and isinstance(body, dict) and
              (task.get("tests") or {}).get("mode") == "tdd" and not owed)
    if unowed:
        body["redFirst"] = dict(unowed_red_first(task), at=_utc_stamp())
    fills = (["stamp"] + (["redFirst"] if cmd else [])) if executor else []
    problems = (submitted_shape(args.role, body, fills,
                                _fr.described(task, phase, manifest))
               if task is not None else [])
    if problems:
        return _stopped(ctx, "the %s return for %s does not have the shape its "
                        "role declares. Nothing filed:\n%s" % (
                            args.role, args.id,
                            "\n".join("  " + p for p in problems)))
    if args.role == "reviewer" and isinstance(body.get("findings"), list):
        floored = floor_contradicted_clause(body["findings"])
        if floored != body["findings"]:
            body["findings"] = floored
            text = json.dumps(body, indent=2) + "\n"
            ctx["did"].append("a contradicted-clause finding was raised to med")
    if executor:
        # NO "ALREADY FILED" REFUSAL: the executor's return is the writer's
        # record on the task, and each round's submit REPLACES it - a fix round
        # after review files its own claims and proof over the tree it changed.
        tree, stop = submit_tree(ctx, phase, task)
        if stop is not None:
            return stop
        strays, basis, why = submit_strays(ctx, manifest, phase, task, tree)
        if strays and not tree:
            return _stopped(ctx, strays_refusal(task, strays, basis))
        if strays:
            # A member's paths are settled by name before its review
            # (`stray_step`), from the list filed here, so the filing goes on
            # and the executor is told while it is there.
            body[STRAYS_FIELD] = strays
            ctx["did"].append("%s changed outside %s's files; the drive asks "
                              "widen, discard or block for it after %s's gate, "
                              "before its review" % (", ".join(strays),
                                                     task["id"], task["id"]))
        if strays is None:
            # Not a pass: the commit asks the same question again, and says so
            # when it cannot either.
            ctx["did"].append("changed paths not compared with %s's files: %s"
                              % (task["id"], why))
        if cmd:
            block, stop = (red_block(ctx, task, args, cmd, tree) if tree
                           else red_block(ctx, task, args, cmd))
            note_proof_stage(ctx, task)
            if stop is not None:
                return stop
            body["redFirst"] = dict(block, source=_fr.HELPER_SOURCE)
            ctx["did"].append("red-first %s" % (block.get("status"),))
        if not cmd and isinstance(body.get("redFirst"), dict):
            # No helper ran, so the mark is not ours to leave on a typed block.
            body["redFirst"].pop("source", None)
        line, stop = take_stamp(ctx, task, tree) if tree else take_stamp(ctx, task)
        if stop is not None:
            return stop
        body["stamp"] = line
        ctx["did"].append("stamp taken")
        put_claim_digest(ctx, task, body, tree)
        # The changed paths are the drive's reading of the tree, like the
        # digest - never a list the agent typed.
        body[DIFF_PATHS_FIELD] = diff_paths(ctx, phase, tree)
        if body[DIFF_PATHS_FIELD] is None:
            ctx["did"].append("%s: git would not list the tree's changed paths, "
                              "so the record names none (null, not an empty "
                              "diff)" % (task["id"],))
        printed = ctx.get("printed") if cmd else None
        gaps = case_binding_gaps(task, body.get(_fr.CASES_FIELD), printed,
                                 list(cmd) if cmd else None)
        unchecked = (_fr.case_binding_unchecked(task, list(cmd))
                     if cmd and printed is not None else [])
        if unchecked:
            ctx["did"].append(
                "tests.add: %d entr%s not checked against a printed case: %s"
                % (len(unchecked), "y was" if len(unchecked) == 1 else "ies were",
                   "; ".join(unchecked)))
        # The drive's own reading, filed beside the claim: the reviewer's brief
        # prints these and not a recomputation that could not see the output.
        # The unchecked entries ride with the gaps: ids no one compared with a
        # printed label are as much the reviewer's to know as ids that failed.
        body[_fr.GAPS_FIELD] = gaps
        body[_fr.UNCHECKED_FIELD] = unchecked
        if gaps:
            ctx["did"].append(
                "tests.add: %d entr%s not bound to a printed case: %s"
                % (len(gaps), "y is" if len(gaps) == 1 else "ies are",
                   "; ".join(gaps)))
        elif printed is None and (task.get("tests") or {}).get("add"):
            ctx["did"].append(
                "tests.add: the case ids were not checked against what the "
                "suite printed - %s" % (
                    "no test command was given" if not cmd else
                    "its runner prints no per-case labels the drive reads"))
        text = json.dumps(body, indent=2) + "\n"
    head = args.head
    if args.slice is not None and (task is not None or args.role != "reviewer"):
        return _stopped(ctx, "`--slice` files one slice of a phase review: give a "
                        "phase id and `--role reviewer`. Nothing filed.")
    if args.slice is not None:
        whole, stop = take_slice(ctx, phase, args, body)
        if stop is not None:
            return stop
        if whole is None:
            return E_OK, instruction("filed", [])
        body, text = whole, json.dumps(whole, indent=2) + "\n"
        pairs, _why = _fr.read_shown_brief(state_root(ctx), phase["id"],
                                           whole_head(ctx, args.head))
        args.shown = _fr.shown_argument_of(pairs) if pairs else None
    if task is None and args.role == "reviewer":
        head = whole_head(ctx, head)
        if isinstance(body, dict) and isinstance(body.get("tasks"), list):
            body["tasks"] = agreed_commits(phase, body["tasks"])
            text = json.dumps(body, indent=2) + "\n"
        raised = unavailable_skill_finding(
            manifest, phase, body, project_relative(ctx, ctx["manifest"]))
        if raised is not body:
            body, text = raised, json.dumps(raised, indent=2) + "\n"
            ctx["did"].append("the review skill could not be invoked (%s); a med "
                              "finding was raised for triage" % (
                                  unavailable_reason(body),))
    extra = ["--head", head] if head else []
    if args.shown is not None:
        extra += ["--shown", args.shown]
    # The executor's return is the writer's record (`file-return`); the
    # reviewer's - a task's or a phase's - is recorded in the shard by the
    # finding verb, never written as a file.
    verb = "file-return" if args.role == "executor" else "finding"
    out, stop = _verb_or_stop(ctx, "audit-task.py", [
        verb, args.id, "--role", args.role, ctx["manifest"],
        "--project-dir", ctx["project"]] + extra, stdin=text)
    if stop is not None:
        return stop
    if executor:
        if tree:
            carry_work(ctx, task, tree, drive_wave(phase).get("records"))
        ctx["did"].insert(0, "%s executor return filed as the task's %s"
                             % (args.id, recorded_round(out)))
        return E_OK, instruction("filed", [])
    recorded = re.search(r"as `(\w+)`", out or "")
    ctx["did"].insert(0, "%s %s return filed%s" % (
        args.id, args.role, (", recorded as `%s` in the shard"
                             % (recorded.group(1),)) if recorded else ""))
    return E_OK, instruction("filed", [])


def recorded_round(out):
    """The words the filing verb's report gives the record it wrote - its field
    and round, and the round it replaced - or the field alone when the report
    names no round."""
    said = re.search(r"as `(\w+)`, (round \d+ of start [^\s;]+)( - it replaces "
                     r"round \d+)?", out or "")
    if said is None:
        return "`%s` record" % (_fr.WRITER_CLAIM_FIELD,)
    return "`%s` record, %s%s" % (said.group(1), said.group(2),
                                  said.group(3) or "")


def claim_digest(ctx, task, tree=None):
    """`(digest, basis)` - the declared-work digest of the tree a return for
    `task` is filed over, taken with the gate's own arithmetic: the task's
    declared files under the project's directory in that tree (a member's own
    in a wave), the paths the recorder writes left out
    (`_evidence_io.recorded_paths`) - what `_verdict_binding.digest_binding`
    compares a gate row's digest against. A close holds the writer's record
    to the digest the gate graded, so the two must be the same arithmetic."""
    return _vb.declared_digest_of(
        ctx["project"], ctx["manifest"], ctx.get("config"),
        member_project(ctx, tree) or ctx["project"])(task.get("files") or [])


def put_claim_digest(ctx, task, body, tree=None):
    """Put `claim_digest` on `body` under `_fr.TREE_DIGEST_FIELD`, and the task
    files it was taken over under `_fr.TREE_SCOPE_FIELD`, taken just after the
    stamp; a digest that could not be taken is said on the did-line, never left
    out in silence - the close refuses a record bound to none. The run the
    filing is filed over (`_fr.FILED_OVER_FIELD`) is the drive's word beside
    them, none until the drive names one: a value the return carried is
    dropped here, so no agent can make an older run read as current."""
    digest, basis = claim_digest(ctx, task, tree)
    body[_fr.TREE_DIGEST_FIELD] = digest
    body[_fr.TREE_SCOPE_FIELD] = [str(f) for f in task.get("files") or []]
    body[_fr.FILED_OVER_FIELD] = None
    if digest is None:
        ctx["did"].append("%s: the declared-work digest was not taken (%s), so a "
                          "close cannot bind the record to the tree its gate "
                          "grades and refuses it" % (task["id"], basis))


def echo_steps(ctx):
    """Whether each verb's run is printed above the instruction."""
    return ctx["verbose"]


def _ado_on(meta):
    """Whether the plan's board takes the echo: `meta.ado` present, and neither
    `enabled` nor `echo` set false."""
    ado = (meta or {}).get("ado")
    return (isinstance(ado, dict) and ado.get("enabled") is not False
            and ado.get("echo") is not False)


def ado_echo_moved(ctx):
    """The ids whose transition this call owes the board: what an `auto` left
    owed and no `next` has printed yet, then every task this call closed or
    blocked and the phase it signed off."""
    moved = [str(i) for i in (ctx.get("owed") or {}).get("echo") or []]
    for did in ctx["did"]:
        word = did.split(" ", 1)
        if word[0] in (CLOSED, "blocked") and len(word) > 1:
            moved.append(word[1].split(" ", 1)[0])
        elif did == "signed off":
            moved.append(ctx["phase"])
    return [i for n, i in enumerate(moved) if i not in moved[:n]]


def ado_echo_lines(ctx):
    """The echo owed for this call's transitions: `ado_echo_moved`'s ids that
    carry an `ado` link - the board update the main loop makes, since no verb
    here sends one. Empty when the plan has no board or nothing linked moved."""
    moved = ado_echo_moved(ctx)
    if not moved:
        return []
    try:
        manifest = _mio.load_manifest(ctx["manifest"])
    except Exception as exc:                                   # noqa: BLE001
        return ["ado echo: not judged - the plan could not be read (%s)" % (exc,)]
    if not _ado_on(manifest.get("meta")):
        return []
    nodes = dict(_mio.tasks_by_id(manifest))
    nodes.update((p.get("id"), p) for p in manifest.get("phases") or []
                 if isinstance(p, dict))
    linked = [i for i in moved if ((nodes.get(i) or {}).get("ado") or {}).get("id")]
    if not linked:
        return []
    return step_text("ado-echo", items=", ".join(linked))


def render(ctx, code, said, bound=False):
    """The text of one `next`: the did-line, then the instruction or the stop.
    `bound` fits the did-line of a session's or a gate's dispatch, and of the
    triage, inside `INSTRUCTION_BYTES` (`fits_did`, `fitted_did`); the text
    `--explain` keeps is rendered without it, so it holds the did-line whole."""
    lines = []
    if echo_steps(ctx):
        for script, args, rc, text in ctx["log"]:
            lines.append("$ %s %s  -> exit %d" % (script, " ".join(args), rc))
            lines.extend("  " + ln for ln in text.rstrip("\n").splitlines())
    owed = ctx.get("owed") or {}
    rest = []
    if isinstance(said, dict):
        rest.extend(said["lines"])
        rest.extend(ado_echo_lines(ctx))
    else:
        rest.append(said)
        # A stop's own print has never carried the echo; an echo `auto` left is
        # a transition no other print will report once this one settles it.
        rest.extend(ado_echo_lines(ctx) if owed.get("echo") else ())
    rest.extend("warning: %s" % (w,) for w in owed.get("warnings") or [])
    if ctx["did"]:
        lines.append(fitted_did(ctx, said, rest) if bound and fits_did(said)
                     else "%s %s: %s" % (PREFIX, ctx["phase"], "; ".join(ctx["did"])))
    return "\n".join(lines + rest)


def fits_did(said):
    """Whether `said`'s did-line is fitted to the bound: a single dispatch
    with a process of its own (`runs`) - a wave's own lines are `wave_said`'s
    to bound - and the triage, the prints a session's filing
    rides on - its record, its round, its cost - which the instruction under
    it leaves almost no room for. Every other print keeps its did-line whole."""
    fields = said.get("signal") if isinstance(said, dict) else None
    return bool(fields) and bool(
        (said.get("kind") == "dispatch" and fields.get("runs")
         and fields.get("step") != "dispatch-wave")
        or fields.get("step") == "decide-triage")


def fitted_did(ctx, said, rest):
    """The did-line of the print whose other lines are `rest`, inside
    `INSTRUCTION_BYTES`: every clause when they fit; else every warning
    (`warn`) and the others in order while they fit, then how many were left
    out and the `--explain` that prints the did-line whole. Only the clauses
    are cut, so a print whose own lines fill the bound overruns it by that
    last clause rather than losing an instruction."""
    head = "%s %s: " % (PREFIX, ctx["phase"])
    items = list(ctx["did"])
    room = INSTRUCTION_BYTES - _width(head) - sum(_width(r) + 1 for r in rest)
    if _width("; ".join(items)) <= room:
        return head + "; ".join(items)
    subject = (said.get("signal") or {}).get("subject") or drive_target(ctx)
    warned = set(ctx.get("warnings") or [])

    def tail(left):
        return "%d more: --explain %s" % (left, subject)

    keep = set(i for i, item in enumerate(items) if item in warned)
    for i, item in enumerate(items):
        if i in keep:
            continue
        trial = keep | set([i])
        shown = [items[j] for j in sorted(trial)] + [tail(len(items) - len(trial))]
        if _width("; ".join(shown)) <= room:
            keep = trial
    shown = [items[j] for j in sorted(keep)]
    return head + "; ".join(shown + [tail(len(items) - len(keep))])


# --- the signal and its explain ----------------------------------------------------
def _width(text):
    return len(text.encode("utf-8"))


def _flat(text):
    """One line, its ` | ` separators taken by the signal itself."""
    return " ".join(str(text or "").replace(" | ", " / ").split())


def _fit(text, width):
    """`text` inside `width` bytes, cut with `...`; nothing when no room is left
    for a cut that says it was cut."""
    if _width(text) <= width:
        return text
    return _clip(text, width) if width >= 4 else ""


def signal_verb_gaps():
    """Every step `SIGNAL_VERBS` gives no verb of `VERBS`, and every entry of it
    naming no step. Empty is the one answer that holds."""
    out = ["%s: no verb" % (s,) for s in sorted(STEPS) if s not in SIGNAL_VERBS]
    out += ["%s: verb %r is not one of VERBS" % (s, v)
            for s, v in sorted(SIGNAL_VERBS.items()) if v not in VERBS]
    out += ["%s: has a verb and is no step" % (s,)
            for s in sorted(SIGNAL_VERBS) if s not in STEPS]
    return out


def did_word_clause(clause):
    """A did-line clause as the signal carries it: the words `did_events` reads
    and no more - a start or a close and its id, a fix task's added-for words,
    a landing - and any other clause whole."""
    words = _flat(clause).split(" ")
    if clause.startswith(FIX_ADDED + " "):
        return " ".join(words[:6])
    if words[0] in (STARTED, CLOSED):
        return " ".join(words[:2])
    return LANDED if words[0] == LANDED else " ".join(words)


def read_clauses(clauses):
    """`(read, rest)` of the did-line clauses as the signal carries them. `read`
    is every one `did_events` reads, losslessly and compactly: the starts as
    one `join_ids` word, the closes as another, each fix task's added-for words,
    then a sign-off, a landing and a release once each. `rest` is every other
    clause, in order, as `did_word_clause` gives it."""
    said = [did_word_clause(c) for c in clauses if _flat(c)]
    ids, order, fixes, flags, rest = {STARTED: [], CLOSED: []}, [], [], [], []
    for clause in said:
        words = clause.split(" ")
        if words[0] in ids and len(words) == 2:
            order += [] if ids[words[0]] else [words[0]]
            ids[words[0]].append(words[1])
        elif _is_fix_added(words):
            fixes.append(clause)
        elif clause in (SIGNED, LANDED, RELEASED):
            flags += [] if clause in flags else [clause]
        else:
            rest.append(clause)
    read = ["%s %s" % (word, join_ids(ids[word])) for word in order]
    return read + fixes + [f for f in (SIGNED, LANDED, RELEASED) if f in flags], rest


def fit_rest(rest, width):
    """The clauses `did_events` does not read, inside `width` bytes, whole or not
    at all: in order while they fit, and `+N` for the ones left out. A clause is
    never cut, since a cut id would be read back as another task's."""
    def text(keep):
        left = len(rest) - len(keep)
        return "; ".join([rest[i] for i in keep] + (["+%d" % (left,)] if left else []))
    keep = []
    for i in range(len(rest)):
        if _width(text(keep + [i])) <= width:
            keep.append(i)
    return text(keep) if _width(text(keep)) <= width else ""


def signal_line(ctx, verb, subject, clauses, basis, nxt):
    """The one line: the head, then every did-clause `did_events` reads, never
    dropped; then the next command whole or, when it cannot fit beside them
    with room for the start of the basis, the `--explain` that prints it; then
    the other did-clauses while they fit, and the basis in what is left.

    The read clauses are what a session's cost is attributed by afterwards -
    `tools/stream-cost.py` reads them off this line in the transcript, and the
    `.explain` file is overwritten by the next signal - so the basis and the
    `next:` field shrink for them instead. Inside `SIGNAL_BYTES` whenever those
    clauses and the shorter of the two commands fit beside the head; a step
    whose read events alone are longer prints them whole past the bound, since
    a dropped one would move a span with nothing saying so. A clause the step
    gave a signal form of its own (`SIGNAL_FORMS_KEY`) is carried in that form;
    `--explain` prints the did-line whole."""
    subject = _fit(_flat(subject) or ctx["phase"], 60)
    head = "audit %s %s %s" % (ctx["phase"], verb, subject)
    forms = ctx.get(SIGNAL_FORMS_KEY) or {}
    read, rest = read_clauses([forms.get(c, c) for c in clauses])
    did = "; ".join(read)
    fixed = _width(head) + (_width(did) + 1 if did else 0) + _width(" |  | next: ")
    nxt = _flat(nxt) or "wait"
    explain = explain_command(ctx, subject)
    if fixed + _width(nxt) > SIGNAL_BYTES - 40 and _width(explain) < _width(nxt):
        nxt = explain
    room = SIGNAL_BYTES - fixed - _width(nxt)
    basis = _flat(basis)
    joint = 2 if did else 1
    more = fit_rest(rest, room - min(_width(basis), 40) - joint)
    if more:
        room -= _width(more) + joint
    auto = "; ".join(read + ([more] if more else []))
    return "%s%s | %s | next: %s" % (head, " " + auto if auto else "",
                                     _fit(basis, room), nxt)


def stop_basis(text):
    """A stop's first two lines, the driver's prefix dropped."""
    lines = [ln.strip() for ln in (text or "").splitlines() if ln.strip()]
    if not lines:
        return "the drive stopped and printed nothing"
    if lines[0].startswith(PREFIX):
        lines[0] = lines[0].partition(": ")[2]
    return " / ".join(lines[:2])


def step_of(ctx, said):
    """The step one `next` printed: its signal's own, else `stopped` for an
    instruction that carries none, else the stop the drive named
    (`ctx["stop"]`) or `stopped`."""
    fields = said.get("signal") if isinstance(said, dict) else None
    if fields is not None:
        return fields["step"]
    if isinstance(said, dict):
        return "stopped"
    return ctx.get("stop") or "stopped"


def next_exit(ctx, code, said, outcome_exit=False):
    """The exit code of one `next`, from the outcome `_decide` says it ended on
    - a usage refusal, else the verb of the step it printed: that outcome's own
    code under `--outcome-exit` (`outcome_exit`), else its `process_exit`, so a
    step the model is meant to act on never reads as a failed Bash call."""
    answer = _decide.decide({"point": "exit", "step": step_of(ctx, said),
                             "usage": code == E_USAGE})
    if outcome_exit:
        return answer["exit"]
    return _decide.process_exit(answer["arm"])


def signal(ctx, code, said):
    """`{"line", "subjects", "explain", "step", "verb", "subject", "prompts",
    "runs"}` for one `next --signal`: the line, the ids `--explain` answers for
    it, the whole text the line stands for, and the step's own fields, which
    `auto` reads instead of parsing the line."""
    fields = said.get("signal") if isinstance(said, dict) else None
    target = drive_target(ctx)
    step = step_of(ctx, said)
    if fields is not None:
        subject = fields["subject"]
        basis, nxt = fields["basis"], fields["next"]
    elif isinstance(said, dict):
        subject, nxt = target, explain_command(ctx, target)
        basis = "the drive printed a %s step that carries no signal" % (
            said.get("kind"),)
    else:
        subject = target
        basis = stop_basis(said)
        nxt = ("wait" if _decide.verb_of(step) == "wait"
               else explain_command(ctx, target))
    full = render(ctx, code, said)
    echo = ado_echo_lines(ctx)
    if echo:
        basis = "%s; %s" % (basis, echo[0])
    carried = (ctx.get("owed") or {}).get("warnings") or []
    if carried:
        basis = "%s; warning: %s" % (basis, carried[0])
    prompts = list((fields or {}).get("prompts") or [])
    runs = list((fields or {}).get("runs") or [])
    notes = list((fields or {}).get("notes") or [])
    verb = _decide.verb_of(step)
    return {"line": signal_line(ctx, verb, subject, ctx["did"], basis, nxt),
            "step": step, "verb": verb, "subject": subject,
            "prompts": prompts, "runs": runs,
            "subjects": [subject] + list((fields or {}).get("subjects") or []),
            "members": list((fields or {}).get("members") or []),
            "warnings": list(ctx.get("warnings") or []),
            "explain": "\n".join([full] + ["prompt: %s" % (p,) for p in prompts]
                                 + notes + ["run: %s" % (r,) for r in runs])}


def names_subject(line, subject):
    """Whether `line` names `subject` as a word of its own - `P1.1` in
    `--task P1.1` or `briefs/P1.1/`, never inside `P1.10`."""
    return re.search(r"(?<![\w.])%s(?![\w])(?!\.\d)" % (re.escape(subject),),
                     line) is not None


def explain_text(lines, member=None):
    """`lines` inside `EXPLAIN_BYTES` where it can be: every `run:` line and the
    session budget sentence whole wherever they stand - a session the main loop
    cannot read the line of is a session it cannot start - and, given a wave
    `member` (`--explain <id>` over a wave's kept text), every line naming it,
    so the member's own dispatch line a wide wave left to `--explain`
    (`wave_said`) is printed when asked for by its id; lines that alone
    run past the bound carry the text past it; every `answer:` line, each cut
    to 300 bytes, so the options always print; the first line - the did-line a
    print may have cut (`fitted_did`) - with all the room those leave, and never
    less than 300 bytes; the others in order while they fit, and a last line
    says how many were left out or shortened."""
    text = "\n".join(lines)
    if _width(text) <= EXPLAIN_BYTES:
        return text
    whole = set(i for i, ln in enumerate(lines)
                if ln.startswith("run: ") or ln == SESSION_BUDGET_RULE
                or (member and i and names_subject(ln, member)))
    answers = set(i for i, ln in enumerate(lines)
                  if ln.startswith("answer:")) - whole - set([0])
    shown = dict((i, _fit(lines[i], 300)) for i in answers)
    shown.update((i, lines[i]) for i in whole)
    budget = EXPLAIN_BYTES - 80 - sum(_width(v) + 1 for v in shown.values())
    if 0 not in shown:
        shown[0] = _fit(lines[0], max(300, budget - 1))
        budget -= _width(shown[0]) + 1
    for i, line in enumerate(lines):
        if i not in shown and _width(line) + 1 <= budget:
            shown[i] = line
            budget -= _width(line) + 1
    cut = len(lines) - len(shown) + sum(1 for i in shown if shown[i] != lines[i])
    return "\n".join([shown[i] for i in sorted(shown)] + [
        "... %d line(s) cut or shortened to stay inside %d bytes" % (
            cut, EXPLAIN_BYTES)])


def explain_path(ctx):
    return os.path.join(drive_dir(ctx), ctx["phase"] + EXPLAIN_SUFFIX)


def write_explain(ctx, said):
    """Keep the text the last signal stands for; None, or why it was not kept."""
    path = explain_path(ctx)
    try:
        write_json_atomic(path, {"subjects": said["subjects"],
                                 "text": said["explain"]})
    except OSError as exc:
        return "the text --explain prints was not kept at %s (%s)" % (path, exc)
    return None


def read_explain(ctx):
    try:
        with open(explain_path(ctx), "r", encoding="utf-8") as fh:
            body = json.load(fh)
    except (OSError, ValueError):
        return None
    return body if isinstance(body, dict) else None


def explain(ctx, subject):
    """`(code, text)` - the step a signal about `subject` stands for: the text
    the last signal kept, else the stop the phase holds open on `subject`, as
    history - when the drive stopped, at what, on what basis, and the answers
    it offered then. Neither is a decision computed now: the next `next`
    computes it, and applies an answer only to the decision it comes to again.
    Read only: no lock is taken and nothing is written."""
    kept = read_explain(ctx)
    if kept and subject in (kept.get("subjects") or []):
        return E_OK, explain_text(str(kept.get("text") or "").splitlines(),
                                  subject if len(kept["subjects"]) > 1 else None)
    manifest = _mio.load_manifest(ctx["manifest"])
    phase = next((p for p in manifest.get("phases") or [] if isinstance(p, dict)
                  and p.get("id") == ctx["phase"]), {})
    stop = open_stop(phase)
    if stop is not None and subject == stop.get("subject"):
        return E_OK, explain_text([
            "%s %s: the drive stopped at the %s decision on %s at %s: %s" % (
                PREFIX, ctx["phase"], stop["decision"], subject,
                stop.get("at"), stop.get("basis") or "no basis recorded"),
            "it offered %s then; next %s computes the decision again, and "
            "applies an answer only if that decision still comes out" % (
                "|".join(stop.get("options") or []) or "no answer",
                drive_target(ctx))])
    return E_USAGE, ("%s %s: nothing to explain for %s - no decision waits on "
                     "it and the last signal named %s" % (
                         PREFIX, ctx["phase"], subject,
                         ", ".join((kept or {}).get("subjects") or ["nothing"])))


def run_brief(args, out):
    """`brief <id> --role <role>`: print the brief the drive wrote for that dispatch,
    as `audit-lookup.py brief --read` reads it for the id's current start - a
    record, so read back with its bytes as they are (`run_verb`).

    A TASK STARTED BY THE VERB HAS NO DISPATCH TO HAVE WRITTEN ITS BRIEF. An
    executor brief missing for a task in progress is written here through the
    call the drive's dispatch makes, then read back the same way; a task that
    has not started has no current start, and still gets none."""
    if args.manifest and args.manifest_named and args.manifest != args.manifest_named:
        out("drive-phase.py: two manifests named, %s and --manifest %s"
            % (args.manifest, args.manifest_named))
        return E_USAGE
    args.manifest = args.manifest or args.manifest_named
    try:
        manifest, ctx = project_context(args)
    except Exception as exc:                                   # noqa: BLE001
        out("drive-phase.py: %s" % (exc,))
        return E_USAGE

    def read():
        return run_verb(ctx, "audit-lookup.py", [
            ctx["manifest"], "brief", args.id, "--role", args.role, "--read",
            "--project", ctx["project"]] + (
                [] if args.slice is None else ["--slice", str(args.slice)]),
            record=True)
    code, said, err = read()
    started = (_mio.tasks_by_id(manifest).get(args.id) or {}).get("status") \
        == "in_progress"
    if code != 0 and args.role == "executor" and started:
        wcode, wsaid, werr = run_verb(ctx, "audit-lookup.py", [
            ctx["manifest"], "brief", args.id, "--role", "executor",
            "--project", ctx["project"]])
        if wcode != 0:
            out("drive-phase.py: no brief to print - none was written for %s's "
                "current start, and writing it was refused: %s"
                % (args.id, (werr or wsaid).strip()))
            return E_USAGE
        code, said, err = read()
    if code != 0:
        out("drive-phase.py: no brief to print - %s" % ((err or said).strip(),))
        return E_USAGE
    out(said.rstrip("\n"))
    return E_OK


# --- auto: the drive's steps run with no model in the loop ---------------------------
# `next` prints one instruction and leaves the main loop to do it; `auto` is that
# loop for the steps that hold no decision: a `dispatch` whose whole instruction
# is a `run:` command, repeated until a step needs somebody. It reads the same
# step result `next --signal` builds, and classifies by `SIGNAL_VERBS` alone
# (`auto_answer`), so every branch a model took on a `judge` or `ask` stays the
# model's or the human's: nothing here answers a decision.
#
# EVERY RUN IS A CHILD OF THIS PROCESS IN A GROUP OF ITS OWN, started from an argv
# split off the printed command and never handed to a shell, with its output in
# `.auto.log` beside the state rather than on stdout, which is the answer's. A
# stop signal only sets a flag (`auto_arm`): a verb inside `drive` runs to its end,
# and the wait on a child sees the flag and tears the group down, so the task stays
# in progress with its state whole for `next` to resume.
AUTO_DONE, AUTO_STOP, AUTO_NEEDS_MODEL = E_OK, E_STOPPED, 3
# How many times one command - the same step, subject and run: lines - is run in
# one `auto` before the next sight of it is a stop. A resumed session or a
# re-gate carries a command of its own, or is short of this; the same words past
# it are a drive making no progress.
AUTO_REPEAT_BOUND = 3
AUTO_POLL_SECONDS = 0.1
AUTO_LOG_SUFFIX = ".auto.log"
AUTO_OWED_SUFFIX = ".auto-owed.json"
AUTO_GATE_WHY = "auto runs every gate as a child it can stop"


def one_next(ctx, answer=None, reason=None, fixes=()):
    """`(code, said)` of one drive; a ValueError is a stop, worded as `drive`
    words one."""
    try:
        return drive(ctx, answer=answer, reason=reason, fixes=fixes)
    except ValueError as exc:
        return E_STOPPED, "%s %s: stopped - %s" % (PREFIX, ctx["phase"], exc)


def auto_next(args):
    """`(ctx, code, said)` of one step of `next --signal`, its text kept where
    `--explain` reads it. A context of its own per step, as a `next` of its own
    would have: `ctx["did"]` and `ctx["log"]` are one step's."""
    ctx = context(args)
    ctx["auto"] = True
    ctx["carryTo"] = None
    ctx["owed"] = read_auto_owed(ctx)
    code, said = one_next(ctx)
    said = signal(ctx, code, said)
    problem = write_explain(ctx, said)
    if problem:
        sys.stderr.write("drive-phase.py: %s\n" % (problem,))
    return ctx, code, said


def auto_member_runs(member):
    """Whether a wave's member is a dispatch `auto` may start itself: a `run:`
    command and nothing a model sends. A member that waits, or owes a recipe,
    is no dispatch, whatever step the wave as a whole was printed as."""
    return (SIGNAL_VERBS.get(member.get("step")) == "dispatch"
            and bool(member.get("runs")) and not member.get("prompts"))


def auto_answer(said, ran):
    """What `auto` does with one step: `done` and `stop` end it; `run` executes
    the step's commands; `needs-model` ends it on a step somebody must act on;
    `child-exited` ends it on a wait for a child it already ran to exit.

    A wait on a command this run never started is `needs-model`: another
    session may be running it, and only a main loop that knows can say so.
    A dispatch naming an Agent, alone or beside a session in one wave, has no
    process of its own to run, so the model sends it - and the wave's `run:`
    lines with it, since half a wave is no step of the drive's. A wave is read
    by its members, because the one signal step `dispatch-wave` it is printed
    as says nothing about what each of them needs: a wave with no `members`
    recorded fails the same way, to the model."""
    verb = said["verb"]
    if verb in ("done", "stop"):
        return verb
    if verb == "dispatch":
        if said["step"] == "dispatch-wave" and not (
                said.get("members") and all(
                    auto_member_runs(m) for m in said["members"])):
            return "needs-model"
        return "run" if said["runs"] and not said["prompts"] else "needs-model"
    if verb == "wait" and said["runs"] and all(r in ran for r in said["runs"]):
        return "child-exited"
    return "needs-model"


def auto_argv(command):
    """The argv of a printed `run:` command, split as the POSIX shell that
    `shlex.quote` wrote it for would - no shell involved - with the drive's own
    `python3` word as this interpreter, so a run starts the Python running the
    drive."""
    argv = shlex.split(command)
    return [sys.executable] + argv[1:] if argv[:1] == ["python3"] else argv


def auto_arm(interrupted):
    """Install the stop handlers; return what they displaced. Each signal only
    appends its name to `interrupted`: a raise would land inside a verb's write
    in `drive`, and no child is signalled here but by the wait that watches
    `interrupted`.

    SIGHUP joins `INTERRUPT_SIGNALS` here and nowhere else: the terminal closing
    reaches this process alone, every child being in a session of its own, so
    with no handler this process dies and the children run on. It is a POSIX
    signal, absent on Windows, so it is armed only where it exists."""
    def note(signum, _frame):
        interrupted.append(_signals.Signals(signum).name)
    names = [n for n in _proc_group.INTERRUPT_SIGNALS + ("SIGHUP",)
             if hasattr(_signals, n)]
    return [(getattr(_signals, name),
             _signals.signal(getattr(_signals, name), note))
            for name in names]


def auto_log_path(ctx):
    return explain_path(ctx)[:-len(EXPLAIN_SUFFIX)] + AUTO_LOG_SUFFIX


def auto_run(ctx, commands, interrupted):
    """`(results, confirmed)`: `(command, exit code or None, problem or None)`
    for each of `commands`, started together - a wave's members are - each a
    child in its own process group. On a stop signal every group still live is
    torn down, and `confirmed` is whether each teardown could be confirmed."""
    path = auto_log_path(ctx)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    env = dict(os.environ, CLAUDE_PROJECT_DIR=ctx["project"])
    children, confirmed = [], True
    with open(path, "ab") as log:
        for command in commands:
            try:
                children.append((command, subprocess.Popen(
                    auto_argv(command), cwd=ctx["project"], env=env,
                    stdin=subprocess.DEVNULL, stdout=log, stderr=log,
                    **_proc_group.group_kwargs()), None))
            except (OSError, ValueError) as exc:
                children.append((command, None, "could not start: %s" % (exc,)))
        try:
            while any(p is not None and p.poll() is None for _c, p, _w in children):
                if interrupted:
                    break
                time.sleep(AUTO_POLL_SECONDS)
        finally:
            for _command, proc, _why in children:
                if proc is not None and proc.poll() is None:
                    confirmed = _proc_group.tear_down(proc) and confirmed
    return ([(c, p.returncode if p is not None else None, w)
             for c, p, w in children], confirmed)


def auto_report(ctx, said, results):
    """Say on stderr each run that did not exit 0; the step `next` prints after
    it is what decides what that meant."""
    where = project_relative(ctx, auto_log_path(ctx))
    for _command, code, problem in results:
        if code != 0:
            sys.stderr.write("%s auto: %s %s: %s; output in %s; back through next\n"
                             % (PREFIX, said["step"], said["subject"],
                                problem or ("run was not reaped" if code is None
                                            else "run exited %d" % (code,)), where))


def auto_owed_path(ctx):
    return explain_path(ctx)[:-len(EXPLAIN_SUFFIX)] + AUTO_OWED_SUFFIX


def read_auto_owed(ctx):
    """What the last needs-model `auto` left for a model, or {}: an unreadable
    file is {} because the record of what was owed is gone either way, and the
    drive runs on what the plan says."""
    try:
        with open(auto_owed_path(ctx), "r", encoding="utf-8") as fh:
            body = json.load(fh)
    except (OSError, ValueError):
        return {}
    return body if isinstance(body, dict) else {}


def auto_leave_owed(ctx, echo, warnings):
    """Keep what a needs-model ending owes a model for the `next` that model
    runs: this ending's stdout does not reach it under the hook, and `next`
    says nothing of a transition a previous call made. What an earlier `auto`
    left and no `next` has printed stays owed. Says on stderr when it could not
    be kept."""
    path = auto_owed_path(ctx)
    earlier = (ctx.get("owed") or {}).get("warnings") or []
    kept = list(earlier) + [w for w in warnings if w not in earlier]
    try:
        write_json_atomic(path, {"echo": list(echo), "warnings": kept})
    except OSError as exc:
        sys.stderr.write("drive-phase.py: what this ending owes was not kept at "
                         "%s (%s)\n" % (path, exc))


def settle_auto_owed(ctx):
    """Drop what `auto` left owed, once `next` has said it. Says on stderr when
    the file stays, because the next `next` then says the same echo again."""
    if not ctx.get("owed"):
        return
    try:
        os.remove(auto_owed_path(ctx))
    except OSError as exc:
        sys.stderr.write("drive-phase.py: what auto left owed was printed and "
                         "not cleared (%s)\n" % (exc,))


def auto_final_text(said_text, warned):
    """The ending's lines with the warnings of the steps before it, under its
    first line - `explain_text` keeps the head first when the bound cuts."""
    lines = said_text.splitlines()
    fresh = [w for w in warned if w not in said_text]
    return lines[:1] + ["warning: %s" % (w,) for w in fresh] + lines[1:]


def auto_end(ctx, out, said, name, words, warned=()):
    """Answer stop on a stop of auto's own, named `name`, its text kept where
    `--explain` reads it."""
    text = "\n".join(auto_final_text(
        "%s %s: stopped - %s: %s" % (PREFIX, ctx["phase"], name, words), warned))
    problem = write_explain(ctx, {"subjects": said["subjects"], "explain": text})
    if problem:
        sys.stderr.write("drive-phase.py: %s\n" % (problem,))
    out(explain_text(text.splitlines()))
    return AUTO_STOP


def auto_ended(ctx, out, said, warned, code):
    """Answer `code` with the step's whole text and the earlier warnings, kept
    where `--explain` reads it, which is only rewritten when they added to it."""
    lines = auto_final_text(said["explain"], warned)
    text = "\n".join(lines)
    if text != said["explain"]:
        problem = write_explain(ctx, dict(said, explain=text))
        if problem:
            sys.stderr.write("drive-phase.py: %s\n" % (problem,))
    out(explain_text(lines))
    return code


def auto_needs_model(ctx, out, said, echo, warned):
    """Answer needs-model: the step's signal line, the echo it owes and the
    warnings gathered, inside the bound, and left for the `next` a model runs."""
    if echo or warned:
        auto_leave_owed(ctx, ado_echo_moved(ctx) if echo else (), warned)
    lines = ([said["line"]] + list(echo)
             + ["warning: %s" % (w,) for w in warned])
    out(explain_text(lines) if len(lines) > 1 else said["line"])
    return AUTO_NEEDS_MODEL


def auto_steps(args, out, interrupted):
    """The loop: one `next`, what it says done, until a step ends it."""
    ran, seen, warned = set(), {}, []
    while True:
        ctx, _code, said = auto_next(args)
        warned += [w for w in said.get("warnings") or [] if w not in warned]
        echo = ado_echo_lines(ctx)
        if echo:
            # Whatever this step is, only a model can make the board update, and
            # a later step's call has no record of this one's transition to owe.
            return auto_needs_model(ctx, out, said, echo, warned)
        answer = auto_answer(said, ran)
        if answer in ("done", "stop"):
            return auto_ended(ctx, out, said, warned,
                              AUTO_DONE if answer == "done" else AUTO_STOP)
        if answer == "needs-model":
            return auto_needs_model(ctx, out, said, (), warned)
        again = "next %s --signal resumes it" % (drive_target(ctx),)
        if answer == "child-exited":
            return auto_end(ctx, out, said, "auto-child-exited", (
                "the child for %s %s exited and the drive still waits on what "
                "it should have written; %s" % (said["step"], said["subject"], again)),
                warned)
        if interrupted:
            return auto_end(ctx, out, said, "auto-interrupted", (
                "%s arrived before %s %s started; %s" % (
                    interrupted[0], said["step"], said["subject"], again)), warned)
        key = (said["step"], said["subject"], tuple(said["runs"]))
        if seen.get(key, 0) >= AUTO_REPEAT_BOUND:
            return auto_end(ctx, out, said, "auto-no-progress", (
                "%s %s came back with the same command after %d runs of it; %s"
                % (said["step"], said["subject"], AUTO_REPEAT_BOUND, again)), warned)
        seen[key] = seen.get(key, 0) + 1
        results, confirmed = auto_run(ctx, said["runs"], interrupted)
        ran.update(said["runs"])
        auto_report(ctx, said, results)
        if interrupted:
            return auto_end(ctx, out, said, "auto-interrupted", (
                "%s arrived while %s %s ran; its process group was torn down%s; "
                "the task stays in progress and %s" % (
                    interrupted[0], said["step"], said["subject"],
                    "" if confirmed else " (not confirmed)", again)), warned)


def run_auto(args, out):
    """`auto`: exit `AUTO_DONE`, `AUTO_STOP` or `AUTO_NEEDS_MODEL`, or `E_USAGE`
    when it could not run at all - a usage error, or a crash, which is never
    read as one of the three answers."""
    interrupted = []
    previous = auto_arm(interrupted)
    try:
        return auto_steps(args, out, interrupted)
    except ValueError as exc:
        sys.stderr.write("drive-phase.py: %s\n" % (exc,))
        return E_USAGE
    except Exception as exc:                                   # noqa: BLE001
        sys.stderr.write("drive-phase.py: auto crashed - %s: %s\n"
                         % (type(exc).__name__, exc))
        return E_USAGE
    finally:
        _proc_group.disarm_interrupt(previous)


# --- the command line -------------------------------------------------------------
def add_drive_target(parser):
    """The target forms `next` and `auto` both take."""
    parser.add_argument("phase", help="the phase id, or a task id to drive that "
                                      "one task")
    parser.add_argument("manifest", nargs="?", default=None,
                        help="the manifest (default: the project's configured one)")
    parser.add_argument("--project-dir", dest="project_dir", default=None)
    parser.add_argument("--task", dest="task_only", action="store_true",
                        help="the one-task form `/audit:run` passes: a phase id is "
                             "refused, naming /audit:phase, and no task is picked")


def build_parser():
    parser = argparse.ArgumentParser(
        prog="drive-phase.py", add_help=True, allow_abbrev=False,
        description="Run every step of a phase that needs no judgement and print "
                    "one instruction; --signal prints it as one line.")
    sub = parser.add_subparsers(dest="action",
                                parser_class=_output.IntermixedParser)
    sub.required = True
    nxt = sub.add_parser("next", help="perform the due steps, print one instruction")
    add_drive_target(nxt)
    nxt.add_argument("--answer", default=None,
                     help="answer the pending decision with one of its options")
    nxt.add_argument("--reason", default=None,
                     help="the reason an option that records one needs; for "
                          "the triage's sign-off, the phase's summary")
    nxt.add_argument("--fix", action="append", default=[],
                     metavar="FINDING[,FINDING]",
                     help="with --answer fix: the findings to fix, each "
                          "becoming a task through `add --fixes`")
    nxt.add_argument("--to", dest="carry_to", default=None, metavar="ID",
                     help="with --answer carry: the task of a later phase, or "
                          "the bug, that now holds the carried findings")
    nxt.add_argument("--verbose", action="store_true",
                     help="print each verb's run above the instruction")
    nxt.add_argument("--signal", action="store_true",
                     help="print the step as one line of at most %d bytes; "
                          "--explain prints the text it stands for" % (SIGNAL_BYTES,))
    nxt.add_argument("--outcome-exit", action="store_true",
                     help="exit with the code of the outcome the step ended on "
                          "(_decide.EXIT_CODES) rather than 0 for every step "
                          "the drive goes on from - for a script, never for a "
                          "model's Bash call")
    nxt.add_argument("--explain", default=None, metavar="ID",
                     help="print, within %d bytes, the step the last signal "
                          "about ID stands for, or the decision waiting on it; "
                          "drives nothing" % (EXPLAIN_BYTES,))
    aut = sub.add_parser(
        "auto", help="run the drive's mechanical steps itself, with no model, "
                     "until a step needs one",
        description="Run every step of the drive that needs no judgement "
                    "itself - every dispatch whose whole instruction is a run: "
                    "command, each a child of this process in its own group - "
                    "and end on the first that needs somebody. Exit %d: done, "
                    "stdout the text --explain prints. Exit %d: stop, stdout "
                    "its text - SIGTERM, SIGINT or SIGHUP ends a running child's "
                    "group and answers this, the task left in progress. Exit "
                    "%d: a step needs a model or the human, or owes the board "
                    "an echo, stdout its signal line with what it owes; next "
                    "continues from it. A step repeating "
                    "the same command %d times with no progress is a stop. "
                    "Exit %d: could not run." % (
                        AUTO_DONE, AUTO_STOP, AUTO_NEEDS_MODEL,
                        AUTO_REPEAT_BOUND, E_USAGE))
    add_drive_target(aut)
    aut.add_argument("--verbose", action="store_true",
                     help="print each verb's run above the instruction")
    brf = sub.add_parser("brief", help="print the brief written for an agent's "
                         "dispatch: the dispatch prompt runs this")
    brf.add_argument("id", help="the task id, or the phase id for `--role phase`")
    brf.add_argument("--role", required=True, choices=("executor", "reviewer", "phase"))
    brf.add_argument("manifest", nargs="?", default=None,
                     help="the manifest (default: the project's configured one)")
    brf.add_argument("--manifest", dest="manifest_named", default=None,
                     metavar="PATH", help="the manifest, named where the id "
                     "must come last - the dispatch prompt's spelling")
    brf.add_argument("--slice", type=int, default=None, metavar="N",
                     help="with `--role phase`: the slice of a brief cut at the "
                          "reader budget that this reviewer holds")
    brf.add_argument("--project-dir", dest="project_dir", default=None)
    brf.add_argument("--verbose", action="store_true")
    bsr = sub.add_parser(BASE_RUN_VERB, help="measure the base of a red task "
                         "gate that next launched to the background: the "
                         "run: line of its dispatch-base step")
    bsr.add_argument("id", help="the task id the dispatch named")
    bsr.add_argument("manifest", nargs="?", default=None,
                     help="the manifest (default: the project's configured one)")
    bsr.add_argument("--project-dir", dest="project_dir", default=None)
    bsr.add_argument("--verbose", action="store_true",
                     help="print each verb's run above the result")
    lch = sub.add_parser(LAUNCH_VERB, help="start the session a dispatch "
                         "handed out: the run: line of a session dispatch")
    lch.add_argument("handout", help="the hand-out the run: line names, "
                     "relative to the project")
    lch.add_argument("--project-dir", dest="project_dir", default=None)
    lch.add_argument("--verbose", action="store_true")
    rst = sub.add_parser("restore", help="put a wave task tree's work back from "
                         "the copy a killed move left beside it, as a stop names")
    rst.add_argument("id", help="the task id whose tree the stop named")
    rst.add_argument("manifest", nargs="?", default=None,
                     help="the manifest (default: the project's configured one)")
    rst.add_argument("--project-dir", dest="project_dir", default=None)
    rst.add_argument("--verbose", action="store_true",
                     help="print each verb's run above the result")
    return _claude_home.attach_usage_hint(parser)


def project_context(args):
    """`(manifest, ctx)` - what every action resolves once - or raises
    ValueError naming why not."""
    project = os.path.abspath(args.project_dir or os.environ.get("CLAUDE_PROJECT_DIR")
                              or os.getcwd())
    named = args.manifest
    # A brief prints the manifest relative to the project, and an agent's shell
    # may stand anywhere - a wave member's own tree holds a committed copy of
    # the same relative path - so a relative path is always read from the
    # project it names, never from the cwd.
    if named and not os.path.isabs(named):
        named = os.path.join(project, named)
    found = _mio.resolve_manifest(project, named)
    if not found.get("path"):
        raise ValueError(found.get("problem") or "no manifest at %s" % (
            ", ".join(p for p, _w in found.get("looked") or []),))
    manifest_path = os.path.abspath(found["path"])
    manifest = _mio.load_manifest(manifest_path)
    # The session's directory only STARTS the search for a manifest; once one is
    # found, the project is --project-dir when typed and otherwise the one the
    # manifest belongs to, so the evidence lands where the gate and the report
    # read it whatever directory the run was started from.
    project, config = _evio.project_config_for(
        manifest_path, os.path.abspath(args.project_dir) if args.project_dir
        else None)
    return manifest, {
        "project": project, "manifest": manifest_path, "phase": None,
        "config": config,
        "gitRoot": os.path.abspath(os.path.join(
            project, (config or {}).get("gitRoot") or ".")),
        "evidence": _evio.evidence_dir(project, config),
        "verbose": bool(args.verbose), "log": [], "did": []}


def task_phase(manifest, task_id):
    """The id of the phase holding task `task_id`, or None."""
    for phase in manifest.get("phases") or []:
        if isinstance(phase, dict) and any(
                isinstance(t, dict) and t.get("id") == task_id
                for t in phase.get("tasks") or []):
            return phase.get("id")
    return None


def phase_form_refusal(manifest, config, phase_id):
    """The one line `next --task` answers a phase-shaped id with: it names
    `/audit:phase <id>` and the tasks that verb would run, in waves when
    `executor.waveWidth` is above 1 and one at a time otherwise."""
    phase = next((ph for ph in manifest.get("phases") or []
                  if isinstance(ph, dict) and ph.get("id") == phase_id), {})
    ready = set(_status_facts.ready_tasks(manifest))
    running = [t["id"] for t in _tasks(phase) if t.get("status") == "in_progress"]
    would = running + [t["id"] for t in _tasks(phase) if t["id"] in ready]
    width, _basis, _problem = wave_width(config)
    how = ("in waves of up to %d" % (width,) if width and width > 1
           else "one at a time")
    return ("%s is a phase, and /audit:run runs exactly one task: run "
            "`/audit:phase %s` to run %s %s, or name one task id%s" % (
                phase_id, phase_id, ", ".join(would) or "its tasks", how,
                "" if would else " (none is ready now)"))


def context(args):
    """Everything one `next` resolves once, or raises ValueError naming why not.
    A task id in the phase's place scopes the drive to that one task."""
    manifest, ctx = project_context(args)
    phase_id, problem = _mio.resolve_phase_id(manifest, args.phase)
    if not problem and getattr(args, "task_only", False):
        raise ValueError(phase_form_refusal(manifest, ctx["config"], phase_id))
    ctx["only"] = None
    if problem:
        phase_id = task_phase(manifest, args.phase)
        if phase_id is None:
            raise ValueError("%s; and no task has the id %r" % (problem, args.phase))
        ctx["only"] = args.phase
    hc = _loader.load_hooks_config(modname="audit__config")
    ctx.update(phase=phase_id, stateDir=str(
        hc.state_dir(pathlib.Path(ctx["project"]), ctx["config"] or {})))
    return ctx


def restore_tree(ctx, task_id):
    """`(code, text)` for `restore`: the work of `task_id`'s wave tree put back
    from the copy a killed move left beside it (`_worktrees.restore_copy`),
    under the phase lock - released again unless a drive held it before. The
    tree is the one git lists whose marker names `task_id` (`member_tree`): a
    member's tree, one a wave ended without removing, or - under its key - one
    a redo set aside, which is what status names this verb for; the next
    `next` measures what was put back. A copy the verb drops, having nothing to
    put back, settles the tree and exits 0 saying so; E_USAGE is kept for a
    tree with no copy to act on."""
    tree = member_tree(ctx, task_id)
    if not tree:
        return E_USAGE, ("%s %s: nothing restored - git lists no tree whose "
                         "marker names %s" % (PREFIX, ctx["phase"], task_id))
    held_before = lock_held(ctx)
    stop = take_lock(ctx)
    if stop is not None:
        return stop
    try:
        records = member_records(ctx)
        said = _worktrees.restore_copy(tree, task_id, is_record=lambda rel: (
            _invariants.is_record_path(rel, records)))
    finally:
        refused = None if held_before else release_lock(ctx)
    if said["restored"] is True:
        code, text = E_OK, ("%s %s: the work of %s put back into %s from its copy "
                            "(%s)%s; `next` goes on from here" % (
                                PREFIX, ctx["phase"], task_id, shown_tree(tree),
                                ", ".join(said["paths"]) or "no path",
                                " - %s" % (said["error"],) if said["error"] else ""))
    elif said.get("dropped") is True:
        # A drop settles the tree, so it is an outcome the drive goes on from -
        # never the usage exit a state with no copy to act on answers with.
        code, text = E_OK, ("%s %s: the copy beside %s was dropped - %s; "
                            "`next` goes on from here" % (
                                PREFIX, ctx["phase"], shown_tree(tree),
                                said["error"]))
    elif said["restored"] is None:
        code, text = E_USAGE, "%s %s: nothing restored - %s" % (
            PREFIX, ctx["phase"], said["error"])
    else:
        code, text = E_STOPPED, "%s %s: stopped - %s" % (
            PREFIX, ctx["phase"], said["error"])
    if refused is not None:
        text = "%s\n%s" % (text, refused[1])
    return code, text


def run_restore(args, out):
    args.phase, args.task_only = args.id, False
    try:
        ctx = context(args)
    except Exception as exc:                                   # noqa: BLE001
        sys.stderr.write("drive-phase.py: %s\n" % (exc,))
        return E_USAGE
    if ctx["only"] != args.id:
        out("drive-phase.py: restore takes a task id; %s is a phase" % (args.id,))
        return E_USAGE
    code, text = restore_tree(ctx, args.id)
    out(text)
    return code


def run_base_run(args, out):
    """`base-run <task>`: `base_run` for the one task id the command names."""
    args.phase, args.task_only = args.id, False
    try:
        ctx = context(args)
    except Exception as exc:                                   # noqa: BLE001
        sys.stderr.write("drive-phase.py: %s\n" % (exc,))
        return E_USAGE
    if ctx["only"] != args.id:
        out("drive-phase.py: %s takes a task id; %s is a phase"
            % (BASE_RUN_VERB, args.id))
        return E_USAGE
    try:
        code, text = base_run(ctx, args.id)
    except ValueError as exc:
        code, text = E_STOPPED, "%s %s: stopped - %s" % (PREFIX, ctx["phase"], exc)
    out(text)
    return code


def main(argv, out=print, stdin=None):
    argv = list(argv)
    if "--" in argv:
        # No verb takes a command after `--` any more: the one that did filed
        # an agent's return, and no agent files one.
        sys.stderr.write("drive-phase.py: no verb takes a command after `--`\n")
        return E_USAGE
    parser = build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return E_USAGE if exc.code else E_OK
    if args.action == "brief":
        return run_brief(args, out)
    if args.action == "restore":
        return run_restore(args, out)
    if args.action == BASE_RUN_VERB:
        return run_base_run(args, out)
    if args.action == "auto":
        return run_auto(args, out)
    if args.action == LAUNCH_VERB:
        return run_launch(args, out)
    try:
        ctx = context(args)
    except Exception as exc:                                   # noqa: BLE001
        sys.stderr.write("drive-phase.py: %s\n" % (exc,))
        return E_USAGE
    if args.explain:
        if args.answer is not None or args.signal:
            out("drive-phase.py: --explain only reads; it takes no --answer "
                "and no --signal")
            return E_USAGE
        try:
            code, text = explain(ctx, args.explain)
        except (ValueError, OSError) as exc:
            code, text = E_USAGE, "%s %s: nothing explained - %s" % (
                PREFIX, ctx["phase"], exc)
        out(text)
        return code
    ctx["carryTo"] = args.carry_to
    ctx["owed"] = read_auto_owed(ctx)
    fixes = [f.strip() for given in args.fix for f in given.split(",") if f.strip()]
    code, said = one_next(ctx, answer=args.answer, reason=args.reason, fixes=fixes)
    exit_code = next_exit(ctx, code, said, args.outcome_exit)
    if not args.signal:
        text = render(ctx, code, said, bound=True)
        if isinstance(said, dict) and said.get("signal") is not None and (
                said.get(DEFERS_TO_EXPLAIN) or text != render(ctx, code, said)):
            # The print left part of itself to --explain - a did-line it cut,
            # a wave's members' own lines - so --explain answers for it as for
            # a --signal one; any other plain print keeps no drive state.
            problem = write_explain(ctx, signal(ctx, code, said))
            if problem:
                sys.stderr.write("drive-phase.py: %s\n" % (problem,))
        out(text)
        settle_auto_owed(ctx)
        return exit_code
    said = signal(ctx, code, said)
    problem = write_explain(ctx, said)
    if problem:
        sys.stderr.write("drive-phase.py: %s\n" % (problem,))
    out(said["line"])
    settle_auto_owed(ctx)
    return exit_code


def success_line(lines):
    """None, always: the driver's print IS the instruction, already inside
    `INSTRUCTION_BYTES`, and a cut one would hand the model part of it."""
    return None


if __name__ == "__main__":
    from _output import safe_stdio  # same dir; sys.path[0] when run as a command
    safe_stdio()
    if _output.own_args(sys.argv[1:])[:1] == ["brief"]:
        # A record, not a step: `terse_cli` would hold it and print it again
        # through stdout's text layer, which is the translation it must not get.
        sys.exit(main(sys.argv[1:], out=write_record))
    sys.exit(_output.terse_cli(main, sys.argv[1:], success_line, keep_verbose=True))
