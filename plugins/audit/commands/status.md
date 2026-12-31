---
description: 'Audit pipeline: print manifest status — phases, tasks, bugs, the ready-now list and what each pending task is waiting on; or, with --gate, turn that same state into a CI pass/fail verdict over conditions you pick with --fail-on. Read-only, no locks, no mutations.'
argument-hint: '[--gate] [--fail-on <c1,c2,...>] [--phase <id>] [--view active|archived|all] [--json] [--section <key>] [--timeline <id>] [--color auto|always|never]'
allowed-tools: Bash
---

# /audit:status — pipeline status report

Run

```
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/status/audit-status.py" $ARGUMENTS
```

The script finds the manifest itself — the configured `manifestPath`, else
`docs/audit/audit-plan.json` — and when there is none it exits 2 naming where it looked;
relay that rather than searching for one.

**Print its stdout verbatim. Do NOT re-format, summarize, re-tabulate, or "improve" it.**

**Print it in your own reply, inside a fenced block.** Running the command is not delivering it:
a tool result is collapsed behind the tool call, so the reader cannot see it and "the output
above" points at nothing. A live run ended with the report the operator had asked for sitting
one click away, and the model believing it had answered.

It already renders the whole report: an overall line with a progress bar, the usage
line when metering is on, one aligned table across every phase (markers `[x]` done ·
`[~]` in_progress · `[!]` blocked · `[=]` held · `[ ]` pending), what each pending task is waiting
on, a `tests` column carrying the verdict of the run that last exercised each task
exactly as the manifest recorded it — shown only when a task in view has recorded
one, so a plan that has never run a gate renders exactly as it did before the column
existed, and `-` inside it means no run was recorded, which is not a failure — a `time`
column under the same rule for a task's timing record (its whole window, first start
to completion, in hours or days once past an hour — a reopened task's window keeps its
first start, so the time it sat closed is inside it; `-` not recorded, `open` not
finished, `no window` for a record with no first start or a completion before it, `not
readable` for stages that cannot be read), the phase head then giving the median window
and the split by stage over the phase's done tasks — a cancelled or unfinished one is left
out and named under `leftOut` — with the unattributed share, each figure's basis under
`--json --section timing` (which also carries each task's `timelines` entry and each phase's
`phaseSteps`, below) — the
ready-now list with a copy-pasteable `/audit:run <id>`, open bugs, parked
proposals when `/audit:init` parked any (plus a one-line footer counting free-form
legacy proposals, which `/audit:propose list` still reads), a `BY AREA` rollup when the
plan tags areas (per tag: phases and done/total tasks, ` - <owner>` when the area
declares its advisory owner, an `untagged` footer, and — only when a phase actually
carries several tags — the caveat that such a phase counts under each), a
RESUMABLE line when a phase was interrupted, and an UNFINISHED block when a phase
lock is still held while that phase has ready work of its own left — or when how
much it has left could not be counted from the copy that holds it live.

**A phase in flight elsewhere is shown as its live copy holds it, on every surface.**
In flight means either a `phase-<id>` lock is on disk for it, whether its holder is
there or gone, or — with no lock — `git worktree list` shows its branch checked out in
another worktree and that branch's tip is not an ancestor of this checkout's `HEAD`.
Such a phase is read once, through one reader, from the copy that holds it live (the
order is under *Each line counts its own phase* below), and that copy is what the
READY NOW list, the phase table, the progress counts, `--short` and `--json` all show —
so tasks a linked worktree has finished are counted done and are not listed as ready.
A row read from a copy other than this checkout's own says which, on a `copy:` line
under the phase in the table, on a line in READY NOW, and under `copy` on the phase's
row in `--json`. When the live copy cannot be read, the row says it shows this
checkout's copy and that this may not be current. An unfinished phase whose unmerged
branch exists with no lock and no worktree holding it is not read, and its row says
so: the branch exists and was not read. A branch with no commit of its own past `HEAD`
reads as merged by that rule, so a linked worktree whose work is still only
uncommitted, with no lock, shows this checkout's copy until its first commit.

**The gate, the bug counts and RESUMABLE read this checkout**, because they certify it
or advise about it. A bug stays open until its fix lands here; when a live copy
elsewhere shows the fix done, the BUGS block names that copy on the line under the bug,
and `--json` lists it under `bugs.elsewhere`.

**RESUMABLE and UNFINISHED are two lines about two different facts**, and each can
be true without the other. RESUMABLE reads the phase status this checkout's plan wrote
down, and is not printed for a phase whose lock is held by a live holder — that is a
run going on, not one to resume; UNFINISHED reads the lock on disk. A phase left
`in_progress` by a command that died is not the same state as a lock nobody gave back,
and one heading over both pieces of evidence is how a reader stops trusting either.

This used to be prose telling you how to lay the rollup out. That cost tokens on every
call and produced a different layout each time — the same self-defeating shape
`/audit:usage` already refuses. You do **not** need to read the manifest either: the
renderer reads it in-process, so the per-task detail that once required a second read
is in the output already.

Pass `$ARGUMENTS` through unchanged. `--json` emits the machine-readable rollup
instead, for CI or another tool.

`--section <key>` (with `--json` only) prints **one top-level key** of that same
payload rather than all of it — a projection, never a reshape, so the bare `--json`
output is unchanged and no key stops being emitted. It exists because a caller that
needs one array should not have to carry the whole rollup to reach it; the orchestrator's
budget check reads `--json --section usage`. A key this payload does not have is a usage
error (exit 2) naming the sections it does have, rather than `null`: `usage` is absent
exactly when metering is off, and `null` cannot tell that apart from a plan that recorded
nothing.

`--timeline <id>` prints where a task's or a phase's wall time went. For a task: every
recorded stage with its start, end, the time it holds and the time it recorded, a wait's
reason (`queued` behind which sibling or barrier, `decision` on which stop), then the time
per step and an `unattributed` row for the part of the window no stage covers — so the rows
add up to the window, and a gap is shown as a gap, never as zero. Each moment goes to the
innermost stage covering it, which is why a stage's held time can be less than what it
recorded. For a phase: per step the median and mean over the done tasks that recorded it, its
share of their summed windows, the `unattributed` row, the overhead ratio (wall - writer) /
writer, and one line per task. Steps come from the session records, the gate's runs and the
drive's own work in each `next` call (`integrate`, `claim`, `judge`, `explain`, `ciPoll`, the
rest as `drive`). It is a human render, refused beside `--json`, `--gate` and `--short`.

## What the default shows, and how to see the rest

**The table lists the work in hand, not the whole plan.** By default it shows the phases
that are `in_progress`, `blocked` or still `pending`, and folds the finished ones —
`done` and `cancelled` — into a single line that says how many phases and how many task
rows it left out, and which flag brings them back. A plan whose phases are *all*
finished opens on everything instead, because a completed plan greeting its reader with
an empty table would be the fold's own failure. Those are the same three views and the
same default the HTML report's toggle and the panel's Overview select already use.

This matters more the longer a plan runs: the render is printed verbatim, so its length
is paid on every call, and a plan's archive only ever grows.

```
/audit:status                 # the work in hand (default)
/audit:status --view all      # every phase — the pre-2.1.2 render, byte for byte
/audit:status --view archived # only what is finished
```

`--phase <id>` scopes the **human render** to one phase - the table lists that phase
alone, and the render says so on a line of its own. `--view <segment>` scopes it to a
segment. **Totals stay whole-plan under both**: the overall line, the usage line and the
bug counts are the project's, not the view's, because a scoped table that silently
rescoped them would misreport the project. **And neither scopes the other modes** -
`--gate` evaluates its conditions over the whole manifest and `--json` emits the whole
rollup, whatever `--phase` or `--view` says, so `--phase P3 --gate` still gates on a task
in P7 and `--view active --gate` still trips on a task in a finished phase. That last
reading has already been got wrong here. An id no phase carries is a usage error
(exit 2) naming the ids there are, and so is a `--view` value that is not one of the
three. When both are given `--phase` wins: it names one phase, which is narrower than any
segment.

**There is no `--view pending`, deliberately.** `active` already means active *and* pending
— both are work nobody has finished, which is the question this table is read for — and
the views are one vocabulary shared with the report's toggle and the panel's select. A
fourth spelling here would be a fourth only here.

## Gate mode (`--gate`, `--fail-on`)

The same rollup, turned into a pass/fail signal — this is the half of the command a
pipeline runs with no Claude session involved. **The gate reads this checkout's own
copy of every phase**: a phase in flight elsewhere is shown from its live copy in the
human render and in `--json`, but every condition is evaluated over this checkout's
files, so a fix that exists only in another worktree still fails `open-bugs`, and work
another worktree has running does not trip `in-progress` here. `--gate` prints one
`GATE FAILED: <condition> (<detail>)` line per tripped condition and exits **1**, or
`GATE PASSED: <conditions>` and exits **0**. `docs/examples/azure-pipelines.yml` runs
exactly this to block a merge on manifest state.

**With `--json` those lines go to stderr instead**, so stdout stays parseable — it used
to print the JSON and then the `GATE ...` line on the same stream, which is not JSON and
which nothing could pipe into `jq`. The verdict is not lost by the move: `.gate` in the
payload carries `conditions`, `failed` and `passed` in full, and the exit code says the
same. Without `--json` stdout is unchanged, which is what the pipeline above reads.

`--fail-on <c1,c2,...>` chooses the conditions, and it **replaces** the default set
(`invalid,open-high-bugs,blocked-tasks`) rather than adding to it — `--fail-on in-progress`
gates on in-progress work and on nothing else. `--help` prints the names with their
meanings, rendered from the same tuple the gate evaluates:

- `invalid` — the structural validator reports findings
- `open-high-bugs` — a bug of high-or-worse severity is not yet closed
- `open-bugs` — **any** bug is not yet closed (`fixed`, `wontfix` or `not_a_bug`; the
  first is derived from the fix task, the other two are human verdicts)
- `blocked-tasks` — any task has status `blocked`
- `in-progress` — any phase or task is `in_progress` (release-freeze gates)
- `over-budget` — a phase is at or past 100% of its `budgetUSD`
- `budget-80` — a phase is at or past 80% of its `budgetUSD`
- `invariant-breach` — a started phase breaks one of the orchestrator's invariants,
  checked **after the fact** by `scripts/governance/verify-invariants.py` against git,
  the phase shard, the journal and the usage ledger. With an `invariants-baseline.json`
  beside the manifest, only a breach the baseline does not hold trips it — the gate and
  `verify-invariants.py` read the baseline through the same `_invariants` functions, so
  they count the same breaches; the JSON block keeps the full list as `allBreaches`, and a
  baseline that cannot be read trips the gate like a check that did not run
- `failing-tests` — a task or phase whose recorded `testEvidence.status` cannot sign
  work off: `failed`, `gate-mutated` (exit 0 as well — every command passed and the
  gate rewrote the declared files it was grading, so the verdict is about bytes the
  gate produced), `no-checks` (exit 0, and still not a verdict — the gate ran and
  found nothing to check), `timed-out`, `cancelled` (both stopped rather than
  answered) or `could-not-run` (no verdict for a reason that is not the work's: the
  runner never started, never reached a check, or the OS ended it). `passed` and
  `empty-gate` do not trip it. A task or phase whose own status is `cancelled` is
  left out — its pointer is history and stays on the record — and the gate's
  output names each one, e.g. `P9.1 (cancelled; its failed pointer is history)`; the
  word `cancelled` on a pointer is read on any subject still alive
- `no-test-evidence` — a `done` task **or phase** carrying no `testEvidence` at
  all **that could have carried one**. A task or phase whose gate is EMPTY carries
  one too once `run-test-gate.py --record` has run it: an `empty-gate` pointer. Both scopes, exactly like `failing-tests`: a
  phase's sign-off gate records a run of its own, and no task's pointer stands in
  for it. Work that finished before the *evidence boundary* is excused rather than
  failed — see below. A cancelled task or phase is never a gap, pointer or not
- `stranded-skills` — a skill the plan **names** that a clone of this repository
  would not load: one in somebody's home directory, or from a plugin the
  **committed** `.claude/settings.json` does not declare in both of its keys.
  Graded from the repository alone and never from a home directory, so the verdict
  is the same on every runner as on the author's laptop — which is the point, since
  the machine that wrote the plan is the one machine where every name resolves
- `unfinished-run` — a **phase lock still held while that phase has ready tasks
  of its own**, counted from the copy that holds the phase live: a run that stopped
  mid-phase. A held lock whose count could not be taken from that copy trips it too. `/audit:phase P5` means *execute every ready task,
  then sign off*, and a run that commits one wave, names the next and stops has
  done neither — see below
- `provisional` — a **merged phase `meta.fullGate` has not yet certified whole**:
  no green, measured, clean, verbatim full run is yet known to settle this
  phase's merge, by its head containing it or its recorded identity holding
  there — see below
- `stale-full-run` — the sharper claim inside `provisional`: a full run
  **happened after this phase merged and still does not contain it** — a plan
  actively falling behind its own third place, not merely one that has not
  reached it yet — see below
- `unknown-full-run` — a **merged phase whose full-run answer is `unknown`**:
  the question could not be asked at all — no `mergedHead` recorded, git could
  not establish ancestry, or the evidence ledger could not be read or located —
  and the gate line names each phase with the basis saying which — see below
- `trail-gap` — an event the plan holds after `meta.trailSince` (a session, gate
  run, CI run, drive stop or answer, writer's claim) has no journal row, or a
  journal file could not be opened or its directory could not be listed (the
  gate line names the file and the reason). Opt-in. Events before the boundary, a plan with no
  boundary, and `journal.enabled` false are printed as `trail-gap:` lines and do
  not fail it

`--ci-job`, with `--gate`, says **this gate is the CI job's own status step**, grading
the plan a `ci.cadence` dispatch pushed. There, and only there, both bug conditions set
aside a bug an earlier release filed for a red CI run — the reporter
`_status_facts.CI_BUG_REPORTER`, which `full-gate.py --ci-run` no longer writes: a red run now
opens the phase's `ci.red` record and files no bug, and no status gate reads that record, so
a task gate is not red for it, while the drive and this repository's release guard hold the
sign-off, the landing and a release on it. A `GATE: ... set aside` line names each bug
the flag sets aside with why, and `--json` carries them as `gate.setAside`. **Every other gate
counts such a bug**: a task's, sign-off's and yours, and a release check reading the plan's
open bugs counts it too. The verb refuses `--ci-job` beside `--task` (a task's gate is never
CI's own step) and without `--gate`. Which command carries it is the CI job's to decide —
this repository's `tools/verify.sh` passes it when `CI=true` — and nothing stops a plan's
own gate step from carrying it. Such a step sets those bugs aside wherever the gate step
runs as declared - a phase or sign-off run of `run-test-gate.py` - saying so on its
`set aside` line. A **task's** gate is never CI's own step, so when `run-test-gate.py`
scopes a lone `audit-status.py --gate` step to a task (it appends `--task`) it takes
`--ci-job` out of the command it runs and prints a line saying so: the task's gate counts
the bug, as every other gate does, instead of meeting the usage refusal above. The step
recorded for the task keeps the command the plan declared.

The mark is one no hand-filed bug carries: `bug-add` refuses that reporter from
`--reported-by`, and writes it only under `--ci-run <run> --phase <P>`, for a run that
phase's `ci` records red — the record `full-gate.py --ci-run` writes. `full-gate.py` itself
no longer asks for it.

`--task <id>`, with `--gate`, grades **one task's gate**. `open-high-bugs` then sets aside
the open high bugs linked to that task or to a not-yet-finished task of its phase — the
bugs that phase is open to fix — and a `GATE TASK <id> (--task)` line names each one with
the reason, or says none was set aside and why; `--json` carries them as `gate.exempted`.
Every other condition counts as it does without the flag. The flag is the only way in:
no environment variable sets it, since one would be inherited by every other `--gate`
run in the same shell or CI job, sign-off included. `run-test-gate.py --task` adds it
for you to a gate step that is one `audit-status.py --gate` invocation.

Neither budget condition is in the default, deliberately: spend is a signal, not a
defect, and a phase at 105% may be entirely justified. Opt in when a budget is a
commitment rather than an estimate.

**Neither test-evidence condition is in the default either, and both refuse to read a
silence as a failure.** A manifest written before the field existed, a task nobody has
run and a block somebody deleted are one state — *no run was recorded* — so a plan
that has never recorded a run trips neither condition and a default holding them would
fail every build on the day the plugin was upgraded. `no-test-evidence` is the way to
ask for the opposite reading, and it asks it of every subject the plan already calls
`done` — a phase as readily as a task, because a phase is signed off by a gate run of
its own. A `status` word this build does not recognise trips nothing: the enum may gain
members, so it is reported as itself rather than folded into `failed`.

**Nor is `stranded-skills`, for a reason of its own.** A plan naming a skill only its
author has is a *correct observation about a repository nobody may ever clone*, and
`/audit:doctor` already says so at exit 0. A team that wants it enforced is a team that
will type it. What it does not do is pass quietly: a scan that could not run, or one
that had nothing it could grade, **fails** the condition rather than clearing it — the
same three-state reading `invariant-breach` uses, and for the same reason.

**The evidence boundary is what makes `no-test-evidence` usable for a plan adopted
mid-flight.** A project that starts using the plugin part-way through carries tasks
that were finished before the recorder existed, and without a boundary every one of
them fails this condition with no setting that helps — `--phase` scopes the human
render, and says so in its own help, not the gate. The boundary is the earliest
moment anything says recording existed at all: the **earlier** of
`meta.evidenceSince.at` and the first run in the evidence file beside the plan.
Earlier, because excused work is *before* the boundary, so the earlier value is the
safer one — delete the key and the file still answers, archive the file and the key
still answers. Work that finished before it is **excused**, and the gate prints the
basis it excused on, on a passing run as well as a failing one.

**The other states are named apart because the repairs differ.** A subject the plan
cannot date — no `completedAt` on a task, no `mergedAt` on a phase — fails in its
own sentence, because the repair there is to set the stamp rather than to run the
gate. A plan where *nothing* says when recording began excuses everything in it,
which is the state a mid-flight adopter is in before anything has run. And when a
source of the boundary could not be **read** — an unparseable plan, a torn line in
the evidence file — work excused on it **fails** instead of passing: the unreachable
source may have held an earlier moment, which would make the excuse wider than it
should be, and a widened excuse turns a build green where nobody is looking.

**No backfill is offered, and that is a decision rather than an omission.** A gate
run today measures one tree once, so writing a pointer onto every historical subject
would manufacture claims out of a single measurement — the shape recorded evidence
exists to remove, not one to add. `scripts/governance/run-test-gate.py --record` is for a
subject or a few; it is not a history tool.

**Neither condition resolves a pointer** against the evidence file beside the plan;
`no-test-evidence` opens it only to date the boundary above. That is
`/audit:doctor`'s and `--fail-on invariant-breach`'s. The `tests` column carries a
task's word, and a phase's is a `tests <word>` clause on its head line. A subject
whose own run record cannot be read is `unreadable` there, in `testEvidence` and
in both conditions, never its pointer's word, and `--short` names it; the
validator and the doctor still only warn.

A phase that carries a recorded CI run also prints a **ci word** on its head line,
`ci <conclusion> (run <id>)`, or `ci <conclusion> (no run id recorded)` when the id is
absent or blank. A record that cannot be read prints `ci unreadable - <why>` instead: its
own `basis` when it has one, else `no conclusion recorded`, and a record that is not an
object says so. A phase with no `ci` record prints no word at all. The same string is the
`ciWord` key of that phase's entry in `--json`, which is likewise absent without a record.

### `provisional` / `stale-full-run` / `unknown-full-run` — the third place

`meta.fullGate` names a THIRD gate beyond a task's own and a phase's sign-off
gate — the full suite, coverage, an end-to-end pass. `phase.mergedHead` is what
lets a **merged** phase be asked whether that third gate ran clean on exactly
its own work: the oldest commit on the parent's first-parent chain that
contains the phase branch's tip - the commit on that chain that brought the tip
in: the tip itself for a fast-forward, the merge commit for a direct merge, the
parent's merge of an intermediate branch for a nested one - so a full run's own
head containing it, or a recorded content identity holding at it, is the fact that makes "this
phase's tests passed" a claim about *this* phase rather than about whatever else has landed
since. The second route is the one a `--no-ff` merge made after the run needs: the run's head is
not in the merge's ancestry, but git names no path differing outside the identity's recorded
paths. A phase read whole that way carries a basis naming the run, the match and the reuse limit
— the environment, the clock, the network and flaky checks were not measured again. A phase that also
carries `phase.mergedHeadAt` had its head recorded after the fact, with its
branch gone: it is then the parent's head at that moment, which contains the
merge and is stricter than it, so a run that contains the merge but not that
head reads `provisional` unless its identity holds at that head. The `tests` column names it the same way it names a task's or phase's
own gate — `whole`, `provisional (since <mergedAt>)`, or `unknown - <basis>` —
and it is the **same word** `whole` that a task's own gate and a phase's
sign-off gate use for "tests passed", never a second spelling invented for
this place. With no `meta.fullGate` declared at all, the column renders
exactly as it always has — a basis with no claim is noise, so there is no
"not declared" text anywhere.

**`provisional` is the plain reading:** this merged phase's tests have not yet
been certified whole by the third place. That covers every reason short of a
settling green run — nothing has ever been recorded, the newest recorded run
does not measure this plan's declared gate, or it does but neither its head
contains this phase's merge nor its recorded identity holds there. `stale-full-run` is the sharper claim inside
it: a full run was recorded **after** this phase merged - after
`mergedHeadAt` when the phase carries one, because a run recorded between the
merge and that moment can contain the merge and not the later head - and **still** does not settle it — the plan is not merely unmeasured, a chance to measure it has
already come and gone. `unknown` never counts as either: it means ancestry
could not be answered - no `mergedHead` is recorded, one is and git could
not say whether a run's head contains it, or the evidence ledger itself could
not be read or located - which is a different gap than either condition claims.
`unknown-full-run` is the condition that claims it: each such phase is named
with the basis `full_status` wrote, so the line says which of those causes it
was.

**Each of them is opt-in and out of the `--gate` default, for `no-test-evidence`'s own
reason.** A plan that has never recorded a full run, or that names no
`meta.fullGate` at all, carries no whole-bearing row anywhere — a default
holding any of them would fail every such build the day the plugin
shipped it. A team that wants the third place enforced is a team that types
`--fail-on provisional` (or `stale-full-run`, or `unknown-full-run`) on
purpose. A plan naming no `meta.fullGate` trips none of them.

### `unfinished-run` — a run that stopped mid-phase

**The state was always knowable, which is the whole point.** A phase whose lock is
**held** while the plan still has **ready** work is a run that has not finished, and
both halves are facts the plan and the lock file already carry. Nothing is cached and
nothing new is written down. This exists because a real run committed its first wave
of parallel tasks, wrote *"next up is wave 2 — P5.4, P5.10, P5.11, P5.18"* and ended
the turn: the lock was still held, the manifest was valid, every remaining task was
ready with its dependencies satisfied, no budget was declared and no guard had fired.
Nothing had refused anything. It sat idle until a human asked a day later.

**Three states, and the third is why this is worth having:**

| lock | ready list | verdict |
|---|---|---|
| held | the phase's own, non-empty | **UNFINISHED** — a run stopped mid-phase |
| absent | empty | finished |
| absent | non-empty | **not running** — the ordinary state of every planned phase |

That last row is the one that decides whether the signal is worth anything. A plan
with ready work and no lock is every planned phase there has ever been, so a reading
that tripped there would fire on every plan in the world and be muted the same day.
The lock is the half that decides; the phase's **own** ready work is what says the
run had somewhere left to go. A lock held with **nothing of its own** ready is silent
too, whatever the rest of the plan has ready — that run had nowhere to go, so a lock
still on disk there is a sign-off in flight or a lock to give back, which is
`/audit:doctor`'s question.

**Each line counts its own phase, from the copy that holds that phase live, and
names that copy.** A phase run on its own branch records its progress there, so the
development branch's copy of its shard goes stale the moment the run starts. The
copy read is, in order:

- this checkout's own file, when it has the phase's branch checked out;
- the file in the worktree that has the branch checked out, uncommitted edits
  included — a run marks tasks done there before any commit carries them, so the
  branch tip lags it;
- the branch's committed copy (`git show`), when no worktree has it out;
- this checkout's copy, when no branch of that name exists — it is then the only
  copy there is.

The count printed is the one from the copy named. **The note below only asks about
the branch's committed copy** — when no worktree holds the branch out and `git show`
is the copy read. A linked worktree's file is already live, uncommitted edits
included, so there is nothing that copy could be missing; the note is silent there
and the count is live. When the copy read IS the branch's committed tip, and this
checkout's copy of the phase's file changed after the branch forked, in a way that
moves readiness — a task's status, its `dependsOn` or `blockedBy`, a task added or
removed, the phase's own status or `blockedBy` — the line says so: the count is still
the branch's, and it may be missing that change. It is a question about content, not
commits: a landed edit to a title or a description moves nothing, and neither does a
`--no-ff` merge that brought the file no content, so neither earns the note.

**A count nobody could take from the live copy is never a silent zero.** Zero is the
silent row only when it was counted from the copy that holds the phase live. A branch
that exists but whose copy could not be read falls back to this checkout's copy, and
the line says the branch exists, that its copy could not be read, and that the count
may not be current — and it prints, and trips the condition, even when that count is
zero. So does a count that may be missing a readiness change above, one taken while
git could not say whether the file changed, one taken while git could not say which
worktree has the branch out, and one taken from this checkout or the branch because
the linked worktree that has the branch out could not be read. A zero that prints
this way says nothing about work left, so its repair is to re-read the count from the
copy named or to check the branch — never to pick the waves up. A held lock for a phase this
checkout's plan does not hold carries **no** count at all: a run of that phase exists
somewhere this checkout's index never learned of, so the line names the phase, says
this plan holds no such phase, and the condition fails rather than passing on a zero
nobody counted.

**A stale lock counts as readily as a live one, and that is a decision.** The
liveness verdict resolves every uncertainty *towards* live — a false "dead" costs two
writers and a corrupted shard — so `gone` is not an absence of information, it is the
positive finding that the holder was probed and is not there. A rule that graded only
live locks would fall silent exactly as the abandonment became certain, which is a
day in, which is when anyone finally looks. What liveness changes is the **repair**,
so the sentence says which: a live holder means the run is either working or sitting
idle mid-procedure, and `/audit:phase <id>` picks the remaining waves up; a holder
that is gone means nothing is going to finish it, so `/audit:resume` continues it on its
own, and what its preflight acquire (`reference/orchestrator.md` → *Concurrency lock*) meets
depends on whose lock it is. A **different session** meets the dead holder as exit 4 and takes
the lock over through that same acquire once the human confirms it. The **same session**
resumed under a new process meets its own lock: the acquire re-records it under the process
`CLAUDE_PID` names and answers that the hold is this call's now, so that run releases it at the
end. That needs `CLAUDE_PID` exported to the acquire: with none, there is no live process to
re-record under, so the session's own lock reads dead and meets exit 4 like any other dead holder
(`_locks.acquire`, which asks `_locks._holder_pid` for the pid). A start's own yielding lock is
superseded by that acquire under its note rather than re-recorded. Either way the
`audit-task.py start` it then runs (`reference/orchestrator.md` → *Branch-per-phase*) reuses that
already-held lock rather than taking it over a second time — and a hand-typed start that is the
one to re-record an orchestrator's lock from a dead pid reports it as re-recorded under its own
note, not as the start's take, because sign-off and a phase cancel release only a lock carrying
the start's note.
`start`'s own takeover of a dead holder's lock is for the hand-typed case, with no preflight
acquire ahead of it. This is the current reading: a claim write now ties to this same lock, so
"no lock held" is no longer read as "anyone may take the claim" the way it once was — the
lock's own liveness is what a takeover checks.
A zero that prints is the exception, under either holder: it is not from the live copy, so it says to re-read
the count from the copy named, or to check the branch.

**Only a `phase-<id>` lock is a run.** The `index` lock is what a structural write
takes and gives back inside one command, so a reading that counted it would trip on
`/audit:task add`; the `usage` lock is the ledger backfill, which is not a run
either. Any lock whose name is not a phase's is skipped rather than graded.

**It is out of the `--gate` default, and for a reason of its own.** A lock lives in
the shared git dir rather than in the working tree, so it is never committed and
never cloned: a fresh checkout in CI holds none, and a default carrying this would
grade a question that checkout cannot answer. It is for the surface that can see the
lock — the operator's terminal, and a runner that keeps its clone between jobs.
**A project with no git repository is an answer rather than a failure**: locks live
in the git dir, so no repository really does mean no locks, and the condition is
silent. A lock directory that could not be *read* is the other thing entirely and
**fails** the condition, the same three-state reading `invariant-breach` uses.

**This command still takes no lock.** It reads which ones are held — a
`rev-parse` and a directory listing, the same read `/audit:doctor` already makes, made
once per invocation — and never acquires, releases or takes over one. In a git
repository every invocation also pays `git worktree list`, `git config user.name` and
one `git for-each-ref` over the local branches, then a `git merge-base --is-ancestor`
per phase no lock names whose branch another worktree has out, or whose unfinished
phase has a branch at all. Per phase read: a `git rev-parse --verify` for its branch,
a read of its copy (the worktree's file, or `git show` of the branch) and, for the
branch's copy, one `git diff --quiet <branch>...HEAD` of the phase's file; only when
that says the file changed, a `git merge-base` and a `git show` of each copy, to
compare what readiness reads. Each runs with a timeout, and the per-phase calls grow
with the phase branches that exist, not with the plan.

`invariant-breach` is out of the default for a different reason: it reads git several
times per started phase, and a default that slow is a default somebody replaces. What
it buys is the half of this plugin's rules that no hook can enforce — a task commit
staging only its own files, no push or forced update or stash on the phase branch,
every committed manifest state still validating, a `risk: "high"` task off `haiku`, and
`phase.baseRef` on the branch the phase forks from. **A missing basis does not trip
it**: a phase whose branch was deleted at sign-off has no reflog left to read, and the
verdict for that check is the word `no-basis` in the output rather than a failed build.
A block that was never computed *does* trip it — a gate cannot report a clean bill of
health over checks that did not run. Run the checker directly for the detail:

```
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/governance/verify-invariants.py" <manifestPath> --all
```

Three things to get right when building the invocation:

- **`--fail-on` without `--gate` gates nothing.** The conditions are parsed and then
  ignored; you get the human report and exit 0. Pass both, always.
- A name that is not on the list is a **usage error** — exit 2, and the message names
  the known set. Nothing is silently dropped, so never guess a condition: run it and
  read the exit code.
- `--gate --json` prints the rollup (with a `gate` block naming `conditions`, `failed`
  and `passed`) on stdout and the `GATE …` lines on **stderr**, so stdout is one JSON
  document. Parse stdout alone; the verdict is in `.gate` and in the exit code.

Preflight is not needed here — this command takes no lock and mutates nothing. Reading the
standing approval adds nothing to the first-sighting record the drive keeps in untracked
`.claude/state/standing-first-seen.json`. Read
`${CLAUDE_PLUGIN_ROOT}/reference/orchestrator.md` only if the human then asks you to
act on what the output says.

## If the output reports a problem

- **INVALID MANIFEST** — relay it and stop. `/audit:doctor` names the findings.
- **RESUMABLE** — offer `/audit:resume`. It names a phase this checkout's plan says is
  running while no live holder has its lock.
- **UNFINISHED** — a phase run stopped with work of its own still ready, or a held
  lock whose ready work could not be counted from the copy that holds it live. Each
  line names the phase, the copy its count came from (or why there is no count),
  and — for a counted row — the command that picks it up, which depends on whether
  the lock's holder is still there; a printed zero instead says to re-read the count
  from the copy named or to check the branch. Relay it; do not delete the
  lock without confirming with the human that no run is live.
- **nothing ready** — the plan is either complete or fully blocked. The `waiting on`
  column says which, per task, so do not guess.

Do not modify anything. Related: `/audit:doctor`, `/audit:next`, `/audit:run`,
`/audit:phase`, `/audit:report`, `/audit:usage`, `/audit:init`, `/audit:task`,
`/audit:bug`, `/audit:sync`.
