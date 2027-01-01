# Configuration keys read by the step driver

`README.md`'s Configuration table states every key in one row; this page holds
the detail for the keys whose behaviour needs more than a row.

## `ci.cadence` — CI before landing

A phase that runs for days used to meet CI only when it landed, so a regression
it introduced on another platform surfaced after the work on top of it was
done. `ci.cadence` asks earlier.

```json
{ "ci": { "cadence": { "closes": 3, "hours": 6 }, "workflow": "ci.yml" } }
```

- `closes` — dispatch at every N-th task close since the last dispatch.
- `hours` — dispatch at the first close after H hours of phase time since the
  last dispatch (the phase's `startedAt` before the first one).
- Name one or both; either is enough. Neither, a `closes` below 1 or an `hours`
  at or below 0 is **refused** (`/audit:doctor` and the validator name it), never
  read as "landing only".
- `ci.cadence` absent: the driver makes no CI call at all, as before the key
  existed.

A due dispatch goes out at the close that makes it due. The suites a task gate
deferred to the phase gate do not hold it: nothing runs them before sign-off, and
CI runs every suite anyway.

`ci.preflight`, when set, is a list of `audit-status --fail-on` conditions -
the ones the project's CI status step fails on. Before each dispatch the driver
runs `audit-status.py --gate --ci-job --fail-on <conditions>` locally; a failing
gate is a stop carrying its words, and nothing is dispatched. Anything but a
non-empty list of strings is refused rather than read as no preflight.

What the driver does when a dispatch goes out:

1. pushes the phase tip to `ci/<phase id, lower-cased>` (`git push origin
   +<sha>:refs/heads/ci/<phase>`; the branch is a throwaway the driver owns);
2. dispatches `ci.workflow` on that branch (`gh workflow run <workflow> --ref
   ci/<phase>`) and **does not wait** — the drive goes on to the next task;
3. at the **next close**, and when sign-off begins so a verdict after the last
   close is not dropped, finds the run for that commit (`gh run list`, one
   call). A completed run is handed to `full-gate.py --ci-run <run> --phase
   <P>`, the one path from CI to the plan, which reads it (`gh run view`) and
   records it on the phase as `ci` - `runId`, `sha` (the head the run graded),
   `conclusion` and `at`:
   - `failure`, `timed_out` or `startup_failure`: it also opens, or updates,
     the phase's one `ci.red` record - the head, the run, the conclusion, the
     failing jobs with their failing steps, and `openedBy`, the run that turned
     the phase red - and files **no bug**. The sign-off and the landing are
     held while it is open, and so is a release, through this repository's
     release guard;
   - a green conclusion: recorded, and an open `ci.red` is closed (`closedBy`);
     any other conclusion: recorded, `ci.red` untouched;
   - the failed jobs are read in a second call, for a red run only: a `gh`
     that cannot list them still has the run recorded, and `ci.red` says the
     failed jobs could not be read (`failingWhy`), in `gh`'s words;
   - the same run read again: nothing is written;
   - still running, not listed yet, a list that cannot be read, or a run whose
     id, head, status or conclusion cannot be read (`full-gate.py` exits 6):
     said in the did-line, nothing recorded, the run read again at the next
     close, and nothing new is dispatched on top of it.
4. just before the sign-off commit it reads a run still held once more, and
   every outcome leaves a record, so the commit says what CI had said by then:
   - concluded: recorded as above;
   - still running: recorded with its run id, a `basis` naming its status and
     no `conclusion`;
   - not listed yet, or a list that cannot be read (no `gh`, no credentials):
     recorded through `full-gate.py --ci-unreported` with the head and a basis
     naming the workflow, the branch and, for an unread list, `gh`'s words;
   - listed but not readable: recorded the same way with the run's id
     (`--run`) and a basis saying which read failed, in `gh`'s words.
   The sign-off goes on in every one of these. It stops only when the record
   itself is refused (the plan would not validate with it), on a usage error,
   or on the plan lock; the stop prints `full-gate.py`'s words, which name the
   repair or the rerun, then that the next `next` reads the run again and that
   taking `ci.cadence` out of the config goes on without CI.

A red run files no bug, so no open bug holds a task's gate over CI's verdict:
the tasks that fix the red can pass their own gates. `ci.red` is read by no
status gate; the drive reads it and holds the sign-off and the landing, and
this repository's release guard refuses a release while any phase holds one
open.

`--ci-job` remains for a plan that still holds a bug an earlier release filed
for a red run (reporter `full-gate.py --ci-run`): **the workflow's own
`audit-status.py --gate` step may pass it**, and that step alone sets such a
bug aside. Every other gate - a task's, sign-off's, yours - counts it. A plan
whose own `gate` build command is that step, `--ci-job` included, behaves the
same way: `run-test-gate.py` runs it as declared for a phase or sign-off run,
and for a task's gate drops the flag (printing a line that says so), instead of
failing on a usage error. `/audit:status`'s `--ci-job` paragraph says what the
flag refuses.

After the sign-off commit nothing reads CI again: a run that ends red after
it, or one whose word could not be read at it, stays in the plan as a record
with a basis and files no bug.

A push or dispatch that fails (no remote, no `gh`, no credentials) is said in
the did-line and tried again at the next close. The driver never prompts for
credentials and never reads stdin on these calls.

## `executor.taskGateAlways` — suites a task's gate never defers

A list of suite paths, project-relative, each spelled as the affected selection
names it (`tests/test__deps.py`). When a task's gate defers the suites its change
can break to the phase gate, a selected suite this key names runs in the task's
own gate instead, so a writer whose change breaks a tree-wide registry suite hears
of it in its own run. The run prints a line naming the key and the suites it kept;
the record still lists them under `deferred`, because the phase gate owes them a
run over the final tree. A suite the selection did not pick is not added - except
when the selection widened (a test-support change) and the task's gate deferred the
widening: a widening is the selection picking every suite, so every suite this key
names runs in the task's gate then.

Absent or empty: nothing changes - every deferred suite stays deferred. A value
that is not a list of non-empty strings stops the task's gate with a line naming
the key, rather than reading as absent.

## `executor.taskGateRequired` — suites every task's gate runs

A list of suite paths, spelled as for `executor.taskGateAlways`. Each one runs in
every task's gate whether or not the affected selection picked it - for registry
suites and tree-wide scanners, which a change can turn red through no import the
selection follows. The run prints a line naming the key and the suites it added. A
suite already in the task's run - one its own gate entry runs whole, or one the
selection kept - is not run twice; an entry running only part of it (a node id, `-k`,
a sweep's `--block`) does not count, and the whole suite is added. A deferred suite
stays on the record's `deferred` list. A
suite the task's own change edited, which the selection named, joins the same way
whether or not this key is set, and the line names it as edited. A task whose gate already runs the phase's wide gate, or
whose selection widened to the phase gate without deferring, runs that gate instead.

Absent or empty: nothing changes. A value that is not a list of non-empty strings
stops the task's gate with a line naming the key, rather than reading as absent.

## `executor.taskGateBlockShare` — when a task gate's cut is most of a suite

A number above 0 and at most 1. A task's gate runs a changed module's own staged
suite as the blocks the change can be related to - the suite's changed cases, the
blocks naming what changed in the module or in a module it or the suite imports, and
the blocks naming the first caller of a changed name no block names - each with that
relation printed. A change it cannot relate runs the suite whole, said, and so does a
cut holding more than this share of the suite's blocks. A cut suite is recorded as
owed to the phase gate the way a deferred suite is, so the phase gate's run runs it
whole and sign-off refuses a run that did not; a plan recording no subset spelling
cuts nothing.

Absent: 0.5. A value that is not a number above 0 and at most 1 stops the task's
gate with a line naming the key, rather than reading as absent.

## `executor.gateResources` — gate steps that share a machine resource

An object mapping a resource name to the gate entry names that hold it, such as
`{"emulator": ["e2e", "e2e-android"]}`. A gate step whose entry holds a resource
takes one lock per resource, in sorted order, for the length of that step only -
the locks live in the repository's shared git directory, so the exclusion holds
for a wave, a hand run, a second drive and a base run alike, from any worktree.
A step derived from a declared entry (the affected suites joining a task's run)
holds that entry's resources. A step that waited records `waited`
(`resource`, `seconds`, `holder`), and the wait is not counted against the
step's timeout; while it waits, the drive reads the run as waiting for the
resource rather than as cancelled. Steps that hold nothing overlap as before.

Absent or empty: nothing changes. A value of any other shape stops the gate with
a line naming the key, rather than reading as absent.

## `executor.commitSeconds` — how long one commit may run

The seconds one `git commit` the plugin makes may run, the project's `pre-commit` and
`commit-msg` hooks included. When it is spent, git and the hook it started are torn
down, the commit is refused and the staging is restored, so no hook keeps running
holding `index.lock`. Absent: the built-in 600 (`_scoped_commit.COMMIT_SECONDS`).
`commit-task-work.py --commit-timeout` wins over it. A landing's state commit runs
under it, and `close-phase.py` holds that commit verb to a longer backstop derived
from it, so the bound that tears the hook down is the one that fires.

A value that is not a positive number is refused by the validator. There is no upper
cap: a large value only lengthens a wait.

## `readerDocs` — documents a section heading is owed to

A list of paths or glob patterns, relative to the checkout's top, naming the
documents that read a section heading. When a task changes a heading, each
document this key names that refers to it is owed by the task's change, the same
way a file naming a changed path is. Absent or empty: no heading is owed.

## `fixChangelogFragment` — the changelog fragment a fix task declares

A path pattern, relative to the checkout's top, in which `{id}` is replaced by
the new task's id - `changelog.d/{id}.fixed.md` in a project whose rule is one
fragment per task. Every task scoped from findings - `/audit:task add --fixes`
and the fix tasks the drive adds for a `fix` answer - gets that
path in its files, and its notes carry a `scope:` line naming the key. A pattern
without `{id}` names one fixed path. Absent or empty: a fix task declares only
what its findings name, as before the key existed. The drive still keeps the
introducing task's fragment out of a fix task's scope.

A task also declares its own fragment without this key: every task may write
`changelog.d/<its id>.<kind>.md` for each kind the release tool reads
(`_task_outputs.implicit_outputs`), so the plan gate and the task commit never
refuse a task's own fragment and no task has to list it.

## `executor.autonomy` — the decisions the drive answers itself

`true` (the default) or `false`; any other value is refused by the validator.
On, every decision the drive comes to is first asked of `_autonomy.verdict`,
and one whose default needs no judgement is answered by the drive in the same
`next`: the did field names the decision, the answer and its reason, the answer
is journaled and kept on the phase's `drive.answer` record as any answer is,
and the count of the drive's own answers by decision and subject is kept under
`drive.autoAnswered`. Past `_autonomy.AUTO_ANSWER_BOUND` answers on one subject
the decision is printed instead, and so is any answer the verbs would refuse.
A widen - and a reader a start refusal owes - is answered only for paths on the
allowlist `_autonomy.widen_class` reads, and never for one another task holds:
running, picked into the wave, or holding a tree. One widen is taken at the edit
instead, inside a writer session: the plan gate (`require-plan.py`) runs
`audit-task.py scope --in-session`, which widens the running task by a source
file in the directory of a source file it declares - the real path, no
symbolic link on it - held by no other live task, off the drive's never list
and no module a hook runs or imports, at most `_autonomy.SESSION_WIDEN_BOUND`
times per task, counted on the task in the plan; `false` turns that off too,
and the edit is refused as before. A sign-off is taken only over a
clean review (or none due), or once the review's only findings are carried lows. A phase's tree
is made (`phase-tree`'s `make-tree`) only for the branch the plan composes from the phase's
parent, with no worktree holding it and nothing at the path it would be made at; `here` is
never the drive's. `false` prints every decision, as
before the key existed; the decision record (`next --signal --json`) carries the
default and its reason either way.

## `review.carryLowsTo` — where the drive carries open low findings

A task or bug id of the plan, or `null` (the default). Set, a triage whose only
open findings are `low` is answered `carry` to it by the drive under
`executor.autonomy`; unset, that triage is printed for a human. Anything but a
non-empty string or `null` is refused by the validator.

## `review.taskReviewRisk` — which tasks get a per-task reviewer

A list of the task risk words `audit-task.py add --risk` records - `low`, `med`, `high` -
each at most once; `["med", "high"]` when unset. The step driver dispatches a task's own
reviewer only when the task's recorded `risk` is on the list (`reviewer_due`, through
`_config_rules.task_review_skip`), under every `review.perTask` value and whatever its
red-first proof came back as - proved, not attempted, or `could-not-prove`. A task whose risk is not on it closes without one: the drive
notes the reason once on the task's start (`reviewSkipped`, journaled with the note), a close
under `always` or `signals` records the intent `not-asked` with that reason as its basis, and
under `phase` the close records `deferred` and the phase review answers the task at sign-off
as it answers every other. A task with no risk recorded is reviewed, because a missing risk is
no basis for a skip. `["low", "med", "high"]` reviews every task, the behaviour before the
key existed; `[]` reviews none. Anything else is refused by the validator and stops the drive
by name rather than being read as the default.

## `review.taskReviewModel` — the model a per-task reviewer runs on

A full model id (`claude-<family>-<version>`), an alias (`fable`, `haiku`, `opus`, `sonnet`)
passed on for Claude Code to resolve, or `writer`: the task's own resolved writer model. Set, it
names the model of every per-task reviewer session over the phase's `review.model`, which then
names only the phase reviewer's (`reviewer_session_setting`, through
`_config_rules.task_review_model_setting`); the dispatch's basis names the key. Unset - the
default - the per-task reviewer runs on the phase's `review.model`, else the writer's, as before
the key existed. It matters because every phase `audit-task.py` adds (`add-phase`, a batch,
`seed`) starts with `review.model: sonnet`, so without the key a task written on `opus` is
reviewed on `sonnet`. The
phase reviewer and the validation session never read it. Any other value - an empty string,
`null`, a misspelt alias - is refused by the validator and by the preflight before a writer
starts, never read as the unset case; `writer` on a task with no resolved writer model is
refused the same way.

## `usage.ledgerDir` — the record a commit's co-author trailer is read from

The commits the driver makes through `commit-task-work.py` follow one trailer
rule, and it reads the usage ledger the metering hook writes under this key
(default `.claude/usage`), through the same `hooks/_config.ledger_dir` the
writer uses:

- **A task commit**, on a plan whose `meta.commit.coauthor` is set, carries one
  `Co-Authored-By: <model id> <noreply@anthropic.com>` line per model the
  ledger recorded as the task's executor since its start - rows labelled with
  the task from the executor's own Agent description, by the plugin's executor
  agent. Nothing recorded is no trailer, said on a `degraded:` line; the
  plan's line itself is never written. `meta.commit.coauthor` unset is no
  trailer, as it always was.
- **The driver's own state commits** - `--state` after a block, at sign-off and
  at a landing - carry **no** co-author trailer, whatever the plan says: they
  hold the plan's record, which the plugin's verbs wrote, and no model's work.

`usage.enabled: false` writes no ledger rows, so a task started while it is off
commits with no trailer.

## `journal.enabled` — which rows the trail holds

One key, three values, and the default is the middle one:

| Value | The verbs' own rows | Each Edit, Write and Bash call |
|---|---|---|
| unset (default) | written | an edit tool's write of the plan or the config: a light row (actor, `stateHash`, no field diff), no pre-image of the plan; a Bash or MCP write of the plan: not recorded; an unsandboxed Bash run: recorded |
| `true` | written | recorded, as every release before 4.0.0 did unset |
| `false` | not written | not recorded |

The verbs' own rows are what the driver reads: a task's start, a close, a bug
filed, and the row whose nonce a task commit's `Audit-Row` trailer carries - how
`drive-phase.py` finds a commit it already made of a task. They are written
whenever the key is not `false` (`_journal_io.enabled`). The per-call rows are
`journal-writes.py`'s: a `manifest.edit` or `config.edit` row per write, the
`task.complete`, `task.commit` and `phase.signoff` rows derived from it, and a
`bash.unsandboxed` row for a Bash call run outside the sandbox. The hook keeps a
pre-image of each target it records under `stateDir`, which is what grew a busy
checkout's state directory into gigabytes; they are made only when the key is
`true` (`_config.journal_records_calls`).

What turning it on restores: every row and pre-image an unset key used to make
before 4.0.0, verified by `audit-journal.py verify` as before. Removing the key
from a config that set it `true` is recorded as the switch going off, by the
config edit's own last row. With it unset, a plan file changed by an edit tool or
a shell command rather than by a verb has no row explaining it, and
`audit-journal.py verify` warns that it changed since the last row that recorded
it until a verb's next row records its state again.

Each session start also clears `stateDir` of what is no longer read: the
plugin's own state files of every session whose end the usage hook recorded,
and, while calls are not recorded, every pre-image but the running session's - except a
still-running session's copy of the config, which an edit that turns recording off reads to
record that it did.
