# Changelog

All notable changes to the `quality-gates` marketplace and its `audit` plugin.
Format: [Keep a Changelog](https://keepachangelog.com/en/1.1.0/); versions are the
`audit` plugin's `plugin.json` version, tagged `v<version>` on this repo.

## [4.0.0]

### Breaking — an unset `journal.enabled` no longer records every call
- **A config that does not set `journal.enabled` records no Edit, Write or Bash call and
  keeps no pre-image file; `"journal": {"enabled": true}` restores the previous behaviour
  exactly.** The key is still read and `true` and `false` mean what they meant; absence used
  to mean "record every call" and now means "record the verbs' rows only". The rows the
  plugin's own verbs write - a task started or closed, a bug filed, the row a task commit's
  `Audit-Row` trailer names - are written as before, so the drive still finds a task's
  commit. The hook's own rows stop: the per-call `manifest.edit` and `config.edit` rows, the
  `task.complete`, `task.commit` and `phase.signoff` rows it derived from them, and the
  `bash.unsandboxed` row. What you see the first time: a plan file changed by an edit tool
  or a shell command rather than by a verb is reported by `audit-journal.py verify` as
  changed since the last row that recorded it, a warning `/audit:doctor` reports as
  out-of-band drift, until a verb's next row on that file records its state again. Removing
  a `true` from the config is journalled as the switch going off, like setting `false`.
  This is a MAJOR change: COMPATIBILITY.md section 2 records it as a broken "absence keeps
  meaning the documented default" promise.
- **The next session start clears what ended sessions left in `stateDir`.** The usage hook
  now records a session's end, and the next session start removes the plugin's own state
  files of every session whose end was recorded, and - while calls are not recorded - every
  pre-image file but the running session's and a still-running session's copy of the config,
  which its edit may still need to record the switch being turned off. The age-out of
  week-old state reads the same list of names. A session that died without ending keeps its
  files until the week-old age-out removes them. A name the plugin does not write, a
  directory, and the usage ledger's cursors are never touched. Writing a call's start record
  no longer imports `tempfile`, so with calls not recorded the journal hook imports nothing
  beyond what loading it already imported.

### Changed — `/audit:doctor` reports the trail without a ledger
- **Two rows, `run trail` and `frozen ledger`, report what the trail is made of now that no run
  appends a row.** `run trail` counts the run records the plan holds, the rows of a frozen
  ledger beside them when there is one, and the tasks whose commits carry an `Audit-Task`
  verdict in their trailers, each count naming the store it was read from. `frozen ledger`
  verifies the evidence directory of an earlier release when it is present - a row edited,
  deleted or reordered is a finding naming the file - and says `no frozen ledger` at OK when
  there is none, which is the normal state of a plan that only ever ran this release. An absent
  ledger is never reported as failed; only a ledger git still tracks whose directory has been
  removed is a finding. A git that cannot be asked for the trailers is a warning.

### Breaking — a recorded task or phase run writes no evidence row
- **`run-test-gate.py --record` keeps a task, phase or base run only as its record in the
  plan.** It appends no row to the evidence directory, writes no `test.evidence.recorded` row
  into the journal and chains nothing; `evidence: recorded <runId>` is printed once the record
  is in the shard. Exit 3 now means that record was not written, and the line beside it says
  no file holds the run. A `--full` run appends no row either (below). Rows an earlier release wrote are never rewritten or deleted, are still read beside the
  records and keep verifying. `testEvidence` is the pointer to the subject's record (or, for a
  done task, the run its commit names) rather than a cache of the evidence file; deleting the
  block is still safe. A count over recorded runs sees one run per task and per phase from this
  release on. A plan that states no `meta.evidenceSince` is stamped in the same locked write
  as its first record - from the earliest run the plan and its ledger hold, that record's run
  included - so no outcome leaves a record beside an undated boundary, and a stamp the plan
  already states is never moved by a record. A plan holding records with no stamp (an earlier
  release's, or a hand edit) and no ledger row as early as its earliest record reads its
  boundary as not established: work finished after that record is a gap no excuse covers, and
  `--fail-on no-test-evidence` refuses any excuse for work before it, rather than excusing
  every gap as a plan that never recorded anything.
- **`record-outside-run.py` is removed.** Nothing invoked it but a manual step in the
  orchestrator reference, and an outside suite has no subject to hold a record. Outside rows
  an earlier release wrote are still read by the `machine:` and `claimed:` lines.
- **What reads recorded runs follows the one run a subject keeps.** The `evidence-committed`
  invariant counts a pointer as backed when its holder's own committed record names the run,
  as well as when a committed older row does: a pointer HEAD cannot back is still a breach,
  and a run kept only as its record is backed by that record. `commit-task-work.py` binds the
  newest recorded run: a red record
  refuses the commit, and a record that replaced the red is what is bound. A task commit in a
  project with no evidence directory prints no `degraded:` line about it, since a project that
  never had a ledger is the ordinary state now. The drive measures the base of the red the
  subject holds now - the record, or the run it repeats - never of a red id a later record
  replaced, whether the task runs its own gate or its phase's, and a base measured for a red
  the newest record repeats is kept on that record. `--base-of` a launched run a later run
  replaced says so and names the red the subject holds now, or says no red of it stands.

### Breaking — the evidence directory is part of the tree again, and a commit carries only its returns
- **What this plugin's recorders write is the plan, its shards, the journal and the filed
  returns' folder (`returns/` in `evidence.dir`) - not the rest of the evidence directory,
  which no run writes any more.** Every reader that leaves the recorders' output out of a tree
  follows: the gate's reuse key, the steps it measures for naming a left-out path, a stamp's
  `content` field and the drive's code-moved check now read the evidence directory's frozen
  rows as part of the tree. **In a project whose evidence directory holds rows an earlier
  release wrote, the first run after the upgrade measures every step**, because the key no
  longer leaves the evidence directory out and no run recorded before the upgrade matches it;
  the runs after it repeat as before.
- **A task commit and `commit-task-work.py --state` stage the filed returns' folder and not the
  evidence directory**, so a ledger file changed in the working tree stays there, and
  `verify-invariants.py`'s `commit-scope` and `audit-state-scope` report a commit carrying a
  path under the evidence directory outside that folder as a breach. A commit that only
  appended rows to a ledger file - what an earlier release's recorder and commit verb made -
  is read as before. `close-phase.py` asks the returns' folder, not the whole directory,
  whether git ignores it or holds a change another session left there.
- **The plan's meta keys a recorded run writes itself include the full run's record.** A
  `--full --record` run's `meta.lastFullRun` and `meta.lastMeasuredFullRun` are left out of
  the plan's meta in the reuse key beside `meta.evidenceSince`, so a full run no longer makes
  the next task or phase run on the same tree measure every step.

### Breaking — a full run is the plan's full-run record, and `--writer` is gone
- **`run-test-gate.py --full --record` keeps the newest full run of any verdict as the plan's
  full-run record, `meta.lastFullRun` in the index, and appends no row.** Red, dirty and
  uncounted runs are kept as well as the ones a phase can hold, in a run record's shape and
  byte bound, with the steps, observations and selection miss that `full-gate.py
  --learn-from` and the SELECTION MISS remedy's `couple --basis-run` read. The newest measured
  full run is kept beside it as `meta.lastMeasuredFullRun`, in the shape a phase holds a run,
  so a red run replacing a green one still has its selection miss bounded by that green run.
  Both are written in one save of the index, which also stamps `meta.evidenceSince` when the
  plan states none; a record that could not be written is exit 3 on either verdict.
  `phases[].fullGateRuns` is unchanged and still certifies. `--learn-from` and `--basis-run`
  resolve the full-run record or an older full run's frozen evidence row; a full run a newer
  one replaced is no longer resolvable by its id, and the refusal says so. The schema adds
  `meta.lastFullRun`, `meta.lastMeasuredFullRun` and the record's `selectionMiss`,
  `selectionMissDropped` and `dirtyOutsideDropped`; `validate-manifest` checks both keys and
  says a full-run record its reader would refuse as it says a subject's record.
- **`--writer` is removed from `run-test-gate.py` and `full-gate.py`, and
  `import-evidence.py` is removed.** Both existed for a CI build's own ledger file, and no run
  writes one any more: `--writer` is an unknown flag (exit 2), and the example pipeline
  records with `--full --record` alone. A red full run is learned from in a checkout that
  keeps its plan. **A full run recorded in CI no longer reaches the plan:** the build still
  fails on a red run and its own status gate reads the run, but the record stays in the
  build's throwaway checkout, so the release guard and a sign-off depend on a full run
  recorded into the plan and committed (`full-gate.py <manifest>`, the pre-push hook, or
  `/audit:review <phase> --full`).
- **Two branches that each record a full run merge without a conflict on it.** The plan's
  merge driver keeps, for `meta.lastFullRun` and for `meta.lastMeasuredFullRun` each, the
  side whose run is the later by its `at`, whole; two different runs of the same moment, or a
  run with no readable moment, are still one conflict. `phases[].fullGateRuns` merges as before.
  The refusal for a run id nothing holds - from `--learn-from`, `--basis-run`, `--caught`,
  `--failing-from` and `--base-of` alike - now ends saying a run a newer one replaced is no
  longer held, since the plan keeps only the newest run of each subject.

### Breaking — the examples keep their frozen ledger as history, and the demo generator writes none
- **A committed example keeps the evidence ledger an earlier release wrote, and it is never
  rewritten, migrated or extended by this plugin.** `examples/acme-store/evidence/` stays as it
  is: those rows are history, `tools/check-example-ledgers.py` still holds every one of them
  to the schema's vocabulary and to its own observations, and it now resolves a plan's cached
  `testEvidence` pointer against the records the plan holds - a task's or phase's `lastRun`
  and the full-run record - as well as against those rows, so a plan with records and no
  ledger at all is a tree it answers for, and a pointer naming a run neither holds is still
  not a finding.
- **`tools/demo/gen-demo-manifest.py` carries records, as the release writes them, and writes
  no ledger.** The demo plan holds the newest run of each subject as its `lastRun` record, and
  its one full run as `meta.lastFullRun` with `meta.lastMeasuredFullRun` beside it, each built
  through the recorder's own `run_record`; no `evidence/` directory is written, with
  `--single-file` too. A plan keeps the newest run of a subject and nothing older, so the demo
  report no longer shows an `Earlier runs` disclosure for the stuck task, and `meta.evidenceSince`
  is dated from the earliest run the plan holds. **`docs/demo-large.html` is rendered from this
  generator, so it is re-rendered with the command `tools/check-rendered-artifacts.py` prints
  for it.**

### Breaking — a plan file that writes a key twice is refused
- **Every plan file is now parsed through one door, which refuses a key written twice
  anywhere in it; no verb keeps one copy silently any more.** A merge resolved by keeping
  both sides leaves an object writing one key twice - a task's `lastRun`, a phase's `tasks`,
  the index's `phases`, a title, a bug. JSON's reader kept the last copy and every save wrote
  that one back, so one unrelated verb rewrote the file with the other copy gone and the gate
  could then repeat an older green over a newer red. Now every read that answers from the
  plan (`/audit:status`, the report, `/audit:doctor`, the panel, every verb) refuses the file
  in its own channel, naming the file, the key's JSON pointer and the hand step; every save
  through `_manifest_io` refuses to write over it before its first write; the run-record
  reader also treats a phase's `tasks` or the index's `phases` written twice as making every
  record under it unreadable; `validate-manifest.py` names every key written twice, in the
  index and each shard, as a finding (exit 1); and the merge driver neither merges a side
  holding the shape by record nor leaves a clean line merge holding it, and `resolve` checks
  every text it writes. The way through is to delete by hand the copy that is not meant. A
  plan writing each key once reads and saves byte for byte as before. The plan gate does not
  read a plan that will not read as no plan: a key written twice, a conflict left in a plan
  file (which opened the gate before this release) or a missing shard keeps it denying past the
  session's free file, naming the file and the hand step, while an edit to the plan's own files
  stays allowed. `ado-connect.py` and `check-ado-item.py` read the index through the same door,
  and so does the reader `/audit:status` and the panel use for a phase in flight in another
  worktree. A merge whose BASE alone writes a key twice - committed, then repaired on both
  branches - still merges: the base is read only to compare, and its key written twice reads as
  unknown there, so equal sides merge and differing sides conflict on the whole value; no record
  under it is offered for renumbering. The price of "unknown, never guessed": such a merge
  can stop where 3.9.0 finished it clean - one side changed the value, or deleted the record
  holding it, the other kept it - and the conflict says the base writes the key twice; keep
  by hand the side meant, and the merge completes.
  This is a
  MAJOR change: COMPATIBILITY.md section 1 records it as a broken "validation stays
  additive" promise and says why no warning release came first.

### Added
- **A phase's CI run is recorded on the phase, and the sign-off commit carries it.** The
  optional phase key `ci` holds the run id, the head the run graded (`sha`), its `conclusion`
  and when it was read. `full-gate.py --ci-run RUNID --phase P` reads the run from GitHub and
  writes it under the plan lock, revalidating the plan with the record in place; a run whose
  id, head, status or conclusion cannot be read is refused with exit 6, nothing written. The
  drive hands each run its CI cadence finds to that verb, and reads it once more just before
  the sign-off commit, where every outcome is recorded: a run still going with a `basis` and
  no `conclusion`, and a run not listed, a run list `gh` cannot read, or a run listed and not
  readable through `--ci-unreported` (with `--run` when the run is known) and a basis quoting
  `gh` - so the commit says what CI had said rather than saying nothing, and a missing or
  logged-out `gh` never stops a sign-off. The drive stops only on a refused record, a usage
  error or the plan lock, and the stop says the run is read again at the next `next` and that
  taking `ci.cadence` out goes on without CI. A plan without the key validates and behaves
  exactly as before.
- **A full run's answer for a phase is kept in the plan, and a phase certified whole stays
  whole.** A recorded full run (`full-gate.py`, or `run-test-gate.py --full --record`) is now
  also written to the optional phase key `fullGateRuns` of every phase that has started and does
  not already read whole: the run's id, moment, head and the count and digest of the commands it
  ran - never a verdict, since whether the phase is whole is asked of git again on every read.
  A phase holds at most two runs, the one that answers best for it and the newest, and one that
  reads whole is never replaced, so a later red or dirty full run changes no byte of the plan.
  `/audit:status`, the report, the panel, `/audit:doctor` and the release guard read these runs
  beside any ledger rows, so a project with no evidence directory still reads a certified phase
  as whole. The plan is revalidated with the runs in place before anything is written; a refusal
  writes nothing and the run exits 3. A plan without `meta.fullGate` never carries the key and
  is unchanged. When no run that could certify a phase is held, the basis now says exactly that
  rather than that no full run was ever recorded.
- **A task can record where its wall time went.** The optional task key `timing` holds
  `firstStartedAt` and a list of `stages` - each a `kind` (writer, gate, selection, base,
  reviewer, commit or wait), a start, a length in milliseconds and the record the length was
  read from. `/audit:task start` sets `firstStartedAt` once and a restart no longer loses it;
  `move`, `reopen` and `cancel` keep the record. A stage with an unknown kind, a negative length
  or no basis is a validation finding naming the task and the stage. The published schema
  refuses what that check refuses - a malformed stamp, an empty or blank `basis` or `runId` -
  so a record an external validator passes is one the plugin passes. A plan without the key
  validates and behaves exactly as before.
- **The step driver fills a task's timing as it runs it.** Each writer and reviewer session,
  each recorded gate run with the time it spent choosing what to run, a red's base
  measurement, the record commit, and the wait between a handed-out step and its start are
  appended to the task's `timing`, each read off its own record. An executor or reviewer
  dispatched as an agent is timed from its hand-out to its filed return, with a basis saying
  the agent's own start is not recorded. When that time is a returned file's modification
  time, the basis says why - the journal could not be read, or names no row for the file, or the
  role's filing writes none - and that such a time can move later but never earlier. The
  commit stage is the commit verb's own runs added up, so a set-aside's second gate between
  them counts once, as the gate stage it is. They ride the session notes and every close the
  driver makes, the no-change answer's included, so a task costs no extra commit and no extra
  write. A session whose record holds no duration adds no stage, and that time shows as
  unattributed; a stage whose source cannot be read - the ledger or a row, a row with no start
  or length, an agent hand-out with no stamp - adds none either, and the step's did-line says
  which stage and why, once. `/audit:task note` and `done` take the stages on a repeatable
  `--stage`, and the journal row of each names the timing change.
- **`/audit:status` prints where a task's wall time went.** When a task in view carries a
  timing record, the table grows a `time` column holding the task's whole window from its
  first start to its completion, in hours or days once past an hour - `-` for no record, `open`
  for one not finished, `no window` for a record with no first start or a completion before
  it, `not readable` for stages that cannot be read. A reopened task's window keeps its first
  start, so the time it sat closed is inside it. The phase head gives the median window and the
  split by stage over its done tasks, with the unattributed share named; a cancelled or
  unfinished task is left out and named. `--json` carries the same figures under `timing`: per
  task the summary, per phase the aggregate, each with the record it was read from; a task
  without a record has no entry. A plan that never recorded a stage renders and serializes
  exactly as before. `--gate` reads no timing figure, only the validator's verdict on the
  record, so a malformed record can trip the default `invalid` condition.
- **A task's verdict is in its commit.** The commit `commit-task-work.py` makes for a task now
  carries `Audit-Task: <task id>`, and - for the run its verdict binding bound, or the run an
  override went over - `Audit-Gate: <status> <gate digest>` and `Audit-Run: <runId>`, plus
  `Audit-Override: <reason>` verbatim when the commit is made over its verdict. The values are
  the binding's own answer, so a commit made in the phase tree after a wave member's work was
  integrated names the run that graded the phase tree. A task no gate measures carries
  `Audit-Task` alone, which reads as no verdict recorded, never as passed. An override reason
  holding a line break is refused before anything is staged, naming the line, because git
  reads a trailer as one line and would join it with a space. `Audit-Row` and the co-author
  trailer are unchanged, and a refusal over bytes the bound run did not grade is unchanged.
  `_commit_trail.py` reads the trailers back through git's own trailer parser, from git alone:
  a clone with no evidence directory reads the same task, status, digest and run. A commit with
  no `Audit-Task` - every earlier commit and every hand-made one - reads as before. The report
  reads a done task's verdict at its recorded commit from the trailers, and says so in the
  badge's sentence; the status rollup takes the same reading when its caller hands it one.
  `COMPATIBILITY.md` section 3 makes those names read keys, and says what is not promised.
- **The newest run of a task or a phase is one record in its shard.** After
  `run-test-gate.py --record`, the subject carries `lastRun`: the run's id, moments and
  durations, its verdict and where the verdict came from, the identity and gate it was
  measured under, the state it tested, the banners and the machine and attribution lines it
  printed, and each step with its failing lines at the row's cap - a copied step carrying its
  source's verdict fields forward. It is replaced on every run, never appended, and
  `testEvidence` is written from it in the same write; deleting the pointer and running
  `--reconcile` restores it from the record. The evidence row is still written, unchanged,
  under the same run id. `--launch <token>` stores a token on the record, so a caller that
  started the run in the background can find exactly that run. A task run's gate and
  selection stages are appended to the task's `timing` by the recorder, in the same write,
  and the step driver no longer queues them a second time. A group sign-off copies the
  carrier's record to each member with its pointer. A plan without the key validates and
  reads as before.

### Changed
- **Every function that writes a file is placed in a table, and a plan writer names the case
  proving it reads behind the index lock** (contributors). `_deps.plan_writer_violations()`
  fails a function that decides a path it writes and that no table classifies - a plan writer
  with its case, a writer the state lint holds, or a writer of something else saying what - so a
  new save helper is caught at its caller whatever it is named. Every row names the callees its
  function writes through, so a write added through another one is red; a row for a writer of
  something else counts its writes and may not cover one whose path is the plan's; a plan row's
  case must name the function it proves; every parameter a helper forwards to a write is judged
  at each call; a call whose path the lint cannot locate is reported at its caller with the
  reason, never skipped; and each caller of the evidence module's locked write has a case of its
  own landing another writer's change as it asks for the lock.
- **`audit-task.py seed` refuses a plan another writer created while it waited for the lock**,
  with nothing written, instead of writing over it; a directory or a symbolic link already at the
  plan's path is refused too, and named as what it is.
- **`merge-manifest.py resolve` refuses a write made while the merge was stopped even when that
  file was staged, or was typed inside a conflict's marker block.** It compares each plan file
  with what git's merge left there as git itself answers it (`git merge-tree --write-tree`, read
  through checkout's filters), no longer with the index, which `git add` moves; before, a stray
  write that was staged passed as what the merge left and was overwritten, and so did any edit to
  a file that still held conflict markers. A conflicted file is now written over only as git left
  it: a marker line may differ only by a label git would have written there (a name for the
  commit that marker stands for), so a note typed on a marker line is refused too, and a
  `conflict-marker-size` attribute or a `diff3`/`zdiff3` conflict style is read as git writes
  it. Its refusal names, for each file, the commands that put it back,
  which discard what it holds. Where git cannot answer (before 2.38 there is no `--write-tree`),
  the merge is rebuilt from its commits instead, and the refusal says so: that rebuild cannot know
  a merge base git built from several, merge-ort's histogram diff or an `-X` option, so a file
  git merged otherwise is refused, never written over. With the driver configured, `git merge -X
  ours` stops on the plan as without the option and `resolve` completes; without it the option
  decides every hunk and the merge does not stop. A plan file replaced by a symbolic link is
  refused rather than replaced, and a committed plan file that cannot be read (a byte order mark)
  is refused with a sentence instead of a traceback.
- **`repair-tests-add.py --apply` refuses when every entry it found changed in the plan before
  its lock**, as `repair-commits.py --apply` does, instead of saving the plan unchanged and
  reporting it repaired: exit 1 and `REFUSED: ... nothing was written - re-run to look again`.
- **A plan write whose lock holder died while it waited says the lock looks abandoned**, with the
  steps to release it, instead of saying the lock was not free; the drive waits only on the gate
  runner's own record-refusal line naming a busy lock, not on that sentence anywhere in its
  output.
- **The bug a red CI run owes is filed in one place, and names the failed jobs.**
  `full-gate.py --ci-run` files it, titled with the branch, commit and run as before; the drive
  no longer files one itself. Reading the same run again files nothing: a bug with that title,
  in any status, is the one it owes. The jobs are read apart from the run, so a `gh` that cannot
  list them still has the bug filed, saying the failed jobs could not be read, in `gh`'s words.
- **A red's base is measured only when the red could predate the task, once per commit and step
  set, and a red waits for it.** No base run starts for a red whose every failing suite is a file
  the task's `tests.add` created (absent at the base commit), nor for one whose red steps a
  clean-tree run of that commit already measured; the decision says which, and the first says
  that where those suites' cases come from is not read. A base run is kept on the red task's
  `lastRun` record, beside its reading (`baseRed.baseRuns`), so a later red at that commit reads
  it from the plan - `run-test-gate.py --base-of` answers from it with nothing run, and
  `--kept-only` asks for that answer alone. A base measured in the background holds its red
  (`wait-base`): no decision about the red exists until that run ends, so nothing can be answered,
  no writer round runs and no gate turns green over an unmeasured base. A later start of the same
  task at a commit whose base is still running joins that run rather than starting a second, and
  waits on it too. One table says what each answer costs - `retry` an attempt, `resume` a session
  round - and the one place answers are applied refuses both while the start's own base mark says
  its base is unmeasured, nothing spent; the printed decision does not offer them, and an unknown
  red with no mark to say what its base stands on is refused the same way. The own-files skip asks
  git of the runner's path at the base commit, under the filesystem's own comparison of names and
  with rename and copy detection, and measures a symlink, any answer but a clean not-found and a
  cut suite list; a kept base that cannot be read back is never sent to the writer as measured; a
  base step that reached no verdict measures nothing. A base measured inside `next`, under the
  foreground bound, still decides before any round.
- **Every reader of recorded runs reads the plan's records beside the ledger, and answers the
  same from either.** The run a task's or a phase's `lastRun` record holds is read as its ledger
  row would be, one entry per run, the ledger's row winning where both hold it: the verdict a
  task commit, a sign-off, `/audit:task done` and a phase landing stand on - the landing reading
  the branch's own shards at its tip - the repeat a gate run may make of an earlier run, the base
  reading and the gate's recorded mean, `/audit:task add --failing-from` and `couple
  --basis-run`, which now refuse an unknown run naming both places they looked. A record that
  repeated another run carries that run with it (`lastRun.repeatedRun`), so a repeat is followed
  to the run that measured it with no ledger row at all; a task commit binds to such a repeat
  from the record only while that carried run is there, and refuses as before when it is in
  neither place. `import-evidence.py` refuses only a run the ledger already holds as a row: a
  ledger file carrying a run the plan holds only as a record - the ordinary state of a plan that
  travels with git while its evidence files do not - is imported, and the run is then read once,
  as its row. Every reader is handed the plan its command was handed, never the one the config
  names (`read_rows` refuses a call naming none), so in a project holding more than one plan a
  run recorded for one is not reused for, bound to or found from another whose task ids
  collide. The published schema describes every field a record carries, `repeatedRun`
  included; nothing it accepted is refused. A record now carries every field its ledger row
  carries but the few `RECORD_NOT_CARRIED` names with a reason - the followers a red owes, the
  reach reading, the observations (what the run moved, the coverage comparison) - so a run held
  only as a record answers the drive, the gate's repeat, the panel and the report as its row
  would; a record over its byte bound drops the coverage paths first and says so. A repeat's
  record holds each field equal to the run it carries once, in that run, and a whole repeat's
  steps are derived from it rather than copied, so a repeat does not weigh twice its source -
  and the published schema accepts that stored form and no other: a record holds its `steps`,
  or names them in `sharedWithRepeated` (a list) beside the `repeatedRun` they are given back
  from, never both, which `validate-manifest` checks with the `oneOf` and `contains` keywords
  its schema reader reads. A record that is not that shape - written by hand, or by another
  build - is said by every reader rather than raised on: its run is not read, and the plan file,
  the subject and the first field that is wrong are named by `/audit:status` (and its `--json`,
  under `unreadableRecords`), the report's warning line, the panel's state payload and
  `/audit:doctor`; a task commit or a
  landing whose subject's newest record is one is refused rather than bound to an older run,
  and so is one whose record stores a field in the run it carries that the run no longer
  gives back. Where a record sits is its identity: a scope, a task id, a phase id or a moment
  written into it by hand never names another subject. Recording the gate again replaces such
  a record; and the step names a count's basis samples are cut to the sample budget like every name
  after them, so a gate whose step is a long command no longer copies that command into the
  sentence whole. A missing
  evidence directory is said in a sentence naming it, never as a count of zero files, and every
  refusal of an unknown run names both places it looked; a plan shard that will not read is
  named with its file by every reader of the plan's records - a task commit or a landing whose
  subject's shard will not read is refused rather than bound to an older row. The step driver
  hands each background gate a launch token (`--launch`), on the run's ledger row as on its
  record, and reads back the run carrying it, never the newest run it had not seen - a
  sibling's run of the same task is not its own; when another run's record replaced the
  launched run's and no ledger row of it is left, the driver says which run replaced it and
  launches the gate again rather than waiting - counted as a cancelled run is, the cancelled
  count carried across the relaunch, and asked at the same bound when the replacements in a row
  reach it - and a launch cut from the bounded list of replaced launches is said as cut and
  launched again the same way; a launch marked by an earlier drive, with no
  token, is not read back but launched or chosen again.
- **A recorded run the plan holds no record of exits 3, red or green.** The record write
  waits behind another writer of the plan file rather than skipping it, and a record it still
  cannot write is exit 3 with a `record:` line naming the ledger file the run's row went to
  and saying to re-run the gate once the plan's index lock is free - where a red run used to
  exit 1 and a green one 0 with the pointer left behind. A run without `--record` is
  unchanged; `--help` says green or red.
- **A gate's record and a verb's write of the same plan file no longer lose each other.**
  The record, the evidence pointer, `--reconcile` and the evidence boundary used to take the
  phase lock, which no verb takes for its own write, so a `note`, `scope` or `done` landing
  while a gate recorded wrote its stale read back over the record, or the record over the
  note. All four now write through one helper under the lock every verb and the panel take
  (`index`), reading the file only once they hold it. What you see: a phase another session
  holds no longer refuses a gate's record; a verb that reaches the plan while a record is
  being written waits for that one write inside its own lock wait; a dead holder of the lock
  is not taken over, and the refusal says so before naming `audit-lock.py release index
  --force` and the re-run.
- **A gate that keeps being killed no longer loops the drive.** A background gate whose run
  was cancelled (SIGTERM, a Bash bound, a session cut off) used to be launched again on
  every `next`, without end. It is still launched again, under a new launch token and with
  no attempt spent, but once `CANCELLED_BOUND` runs of that gate in a row were cancelled
  the drive asks instead: `gate-cancelled` (`rerun` launches it once more with the count
  started again, `block` blocks the task with the reason), or `phase-gate-cancelled` for
  the phase's gate (`rerun`, or `decline`). The ask stays open, and launches nothing, until
  it is answered; a run that reaches any verdict clears the count. A gate the drive
  launched records its cancelled run under the plan's index lock, which the drive does not
  hold across a background run, so the first `next` after a killed run reads it back.
- **A group sign-off's copy of a repeated run carries the run it repeated** when the ledger
  or the plan holds it, rather than saying it could not.
- **A repeated verdict's record says where its steps came from.** A whole repeat carries the
  run it repeated under `repeatedRun` and that run's steps, each naming it, read from the run's
  ledger row or, when the ledger has none, from the record it replaces; when neither holds the
  run, `repeatedRunUnread` names it and says the steps are not carried. A repeat has no
  `startedAt` and its own `durationMs`. `--reconcile` now rewrites `lastRun` from a ledger run
  newer than it, so the pointer and the record name one run afterwards.
- **`executor.phaseGateOnly` now reaches a task's recorded gate, not only the writer's prompt.**
  A command the key names is left out of a task's recorded run (`run-test-gate.py --task`)
  when the phase's own `testGate` runs it, whichever arm proposed it - a declared entry or a
  step the affected selection added - and the run prints a line for each. The evidence row
  lists each under `leftToPhaseGate` with the key as its basis; the reuse identity is taken
  over the steps that ran, the `gateDigest` stays the declared gate's, and the verdict binding
  reads the list as part of the declaration, so such a row binds a commit. A task gate of
  nothing but such commands records `no-checks`, never `passed`. A named command the phase
  gate does not hold still runs, with a line saying it would otherwise run nowhere, and the
  writer's prompt lists it with the same reason. The writer's prompt, the recorded run and the
  drive's view of a task's gate steps all ask one function, so the three leave out the same
  commands. The phase gate runs every entry, and an absent or empty key changes nothing.
  `COMPATIBILITY.md` records this as a change to what a set key does.
- **A task's own suites and the suites its change can break run as one call.** When a task's
  gate entry is exactly the plan's recorded subset spelling (`meta.phaseGate.derived.spelling`)
  over a list of paths, the affected suites spelled the same way join it: the runner is called
  once over the union, the entry's paths first and each suite once, instead of once for the
  entry and once per arm after it. The evidence row records one step named for the entry
  followed by each affected step's name (`<entry> + affected/<arm>: <suites>`), so the row
  still says which suites were declared and which arm added the rest; the verdict binding
  reads that step as the entry and binds it, the base measurement of a red reads each failing
  suite against the part that ran it, and the reuse identity is the one the two calls would
  have had. Anything left to the phase gate by `executor.phaseGateOnly` is left out before the
  join. A gate entry in any other spelling, a build key, the same runner with an option, a step
  the selection widened onto the phase gate, or a run with no affected suite runs exactly as
  before. A gate entry spelled the way such a step
  is named cannot bind, and the binding says so.

### Fixed
- **`/audit:status` gives no passing word to a task or phase whose own run record cannot be
  read.** A subject measured green whose `lastRun` then stopped reading - a key the merge kept
  twice, a moment that names no moment, steps that are not a list - still read `tests passed`
  in the table and on the phase head line, beside the banner saying the record could not be
  read, and `--gate --fail-on failing-tests` passed: the word was read from the pointer, not
  the record. The word now comes from the run-record read wherever it is printed: such a
  subject reads `unreadable` in the table, on the head line and in `--json`'s `testEvidence`
  (counted in `byStatus`, listed in `failing` with the record's `file`, `field` and `why`),
  `--short` prints the banner, `failing-tests` trips on it with the read's own sentence -
  file, field and the step that gets out - and `no-test-evidence` names it as a done subject
  with no run. The validator and `/audit:doctor` still report the record as a warning and the
  default gate holds neither test condition, so its verdict is unchanged; a plan whose records
  all read renders and gates exactly as before. COMPATIBILITY.md section 1 records the new word
  as additive.
- **The report and the panel give no passing word to a task or phase whose own run record
  cannot be read.** The same subject still read `passed` on the other two surfaces, which took
  the word from the pointer. The report now reads the plan's run records once, before it
  prints a tests word, and hands that answer to both rollups and to the evidence load: the
  subject's evidence cell in the page and its tests column in the Markdown twin read
  `unreadable`, the cell's note is the reader's own sentence for the record (file, field, and
  the step that gets out), its earlier runs are not listed, and the phase's roll-up counts it
  under that word. The panel's state payload hands the same answer to its rollup, so the
  subject is counted `unreadable` in `testEvidence.byStatus` and listed in `testEvidence.failing`
  with the record's `file`, `field` and `why`. `/audit:status`, the report and the panel now ask
  one door for the read (`_evidence_io.plan_unreadable_records`), and a check over every
  `.py` under `scripts/` and `tools/` fails by file and line for a caller of the rollup that
  does not hand it that answer. What is left, for a change to the page sources and their
  browser gate: the panel's Overview badge still comes from the pointer and the ledger's run
  (`overview.js`), neither page has a tint or a label of its own for the word
  (`TEV_LABELS`, the badge CSS, `EVWORD`), and neither shows the reader's sentence as text on
  the page - it is in the badge's tooltip in the report and in the state payload for the
  panel. A plan whose records all read renders, and serves its payload, byte for byte as before.
- **The Overview and the report page draw a subject whose own run record cannot be read as
  unreadable, and say why in text on the page.** Both pages still showed the pointer's `passed`
  or the generic fallback for it: the panel's badge read the pointer and the older run the
  ledger holds, and the report's evidence cell kept the read's sentence in the badge's tooltip
  alone. The panel's Overview now reads the roll-up's `testEvidence.failing` rows the status
  facts call `unreadable` and gives the subject's badge, the phase's roll-up count and the
  sign-off line that word, with the read's own sentence (`evidence.unreadablePlanSaid`: file,
  subject, field and the `--record` step) once in the phase's detail; the report's cell, the
  bug row of the task that fixed it and the phase's sign-off mark carry the same sentence as
  text under the badge, and the badge wears the amber of `ledger-unreadable` rather than the
  grey of an absence. The word is one row, `_ui_theme.EVIDENCE_WORD` (`Run record
  unreadable`): the report's `TEV_LABELS` takes it from there, the panel's `label()` reads it
  out of `LABELS`, and `test__panel_page.py` holds the panel's `EVWORD` equal to the report's
  words. The panel's pill wears the same warn tint as `ledger-unreadable`, not the muted ink of
  an absence. A plan whose records all read renders the same page body and Markdown as before;
  the report's inline stylesheet gains one selector and the `.tevnote` rule, so the committed
  rendered pages carry that difference.
- **A run record merges as one value, so a merge never reads a red back as passed.** The plan's
  merge driver merged a run record field by field: with a red on the base, a green recorded on
  one branch and a newer red on the other, it conflicted on the run id, the moment and the
  duration alone, and keeping one side there left that side's run id beside the other side's
  status - and a key only one side wrote stayed on the other side's run. A record and the pointer
  beside it are now one value: changed on both sides, they are one conflict on the whole record,
  rendered as one marker block, and either side kept is that side's run byte for byte. The same
  holds for the other values the plan holds as one account of one event - a CI run, a merge
  stamp with its head, a sign-off's verdict, a review verdict, a task's start (its status,
  moment, attempt or block reason) and its close (its status, commit, outcome, verification and
  red-first proof), a gate derivation with its basis, a finding's disposition and the task fixing
  it, a bug's status with its fixing task and commit, a decision, a proposal materialized or
  dropped, a sync's work-item link - each named in one table the merge reads. Two accounts that
  share a key merge as one only when both sides changed one of them and a shared key moved: a
  start against a close is one conflict, and so is a start that moves the status beside a
  re-recorded red-first proof - the status is a key of the close too, so landing both would pair
  one side's status with the other side's proof, a close neither side wrote - while a retry that
  moves no status beside a re-recorded red-first proof, a fix beside a bug's notes edit, and a
  finding's resolution beside its newly linked fixing task each merge clean. The suite holds that table to the schema, so an object value added to the
  schema later must be classified before the build is green; and it holds the groups of sibling
  keys to the code that writes them, so a function writing several keys of one record together
  must merge as one unit or carry its reason. That scan reads constant keys only: a key computed
  at run time, a record written by two functions, or one a person writes (a decision) is in the
  table because its writers were read. A parked phase inside a proposal now merges as a phase, field by field
  as before. Every conflict, not only these, is now one block spanning its whole value. Changed
  on one branch only is still that branch's value. `merge-manifest.py resolve` now names, by file
  and path, a record in a hand-resolved plan file that is neither side's nor the base's, in its
  refusal, counting a side it renumbered as that side, in any plan file. It cannot see a record
  edited after it ran.
- **Every wait for a base run has an exit.** A background base measurement whose recorded process
  id read present - a process the drive may not inspect, or one the system had handed that id
  again - was waited on for ever. The wait now says how long it has waited and when its bound
  falls (the red steps times the gate runner's step timeout, plus the foreground bound), and the
  launch is read as cut short past that bound, or at once when the process holding the id started
  after the launch named it (read on Linux and macOS; Windows gives no start time, so the bound is
  its exit): its tree is removed, its claim given back, and the base-unknown question asked.
  Nothing is killed. Running the printed `base-run` line again after its run ran names what is
  open instead of an answer no decision offers. A measurement that stops without a reading now
  counts toward the per-start bound, across `measure-base`, so a second one asks with the base
  said never measured and `resume` and `retry` open. A launched gate whose run can be held only
  in a run record that will not read is waited on with that record named, to its bound, then
  asked as `gate-cancelled`. `resume` on `no-executor-return` is priced as what it is - no
  attempt and no round - and the decision rules say which answers spend.
- **A subject whose own run record will not read is never answered from an older run.**
  `--reconcile` wrote an older ledger run over a malformed newer record, so the status gate's
  `failing-tests` condition passed over a red; it now refuses that subject - `REFUSED:` naming the
  record's file and field - leaves its record and pointer exactly as they are, still reconciles
  every other subject, and exits 1. The rule is now held by the read itself rather than by the
  readers that remember to ask: a subject whose own record will not read has, among the runs
  any reader is given, a row standing for that record as its newest, and its older runs are no
  longer that subject's - so a reader that filters runs by hand cannot answer from them either.
  What that changes where you look: the gate's repeat no longer reuses the older green
  (`run-test-gate.py` measures); a group member whose red is held only as a record that will not
  read stops its landing; `close-phase.py` refuses a phase whose newest record will not read,
  and refuses too when the plan at the branch tip cannot be read, the plan's path given relative
  or through a symlink alike, and when a ref it asks whether the plan is committed cannot be
  resolved; `audit-task.py done` refuses through the same binding; `audit-lookup.py run latest`
  misses naming the record, and `/audit:doctor`'s pointer check names it. `/audit:status` and its
  `--gate` still read the subject's pointer, and the report's test column still shows that pointer
  as `dangling`. The remedy printed is the `run-test-gate.py ... --record` command that measures
  the subject again.
- **A record is read only as the run record its writer writes.** A reader is handed a subject's
  record through one table of fields, each with the shape the writer gives it - its words for
  `status` and `gateSource`, its own UTC stamp for a moment, counts, lists and objects of their own
  fields. A field outside that shape makes the record unreadable, named by file and field; a key
  the table does not name is ignored, so a record a newer plugin wrote with one more field still
  reads; and the writer stores what the same table holds. The shape is the writer's on purpose: a
  bare date, a lowercase stamp or a word the writer never writes is refused, and no released
  version ever wrote a run record, so nothing on a user's disk is refused by it. A task or phase
  that writes any key twice - its record's own key included, as a merge keeping both sides leaves
  it - holds no readable record, and `run-test-gate.py` refuses to rewrite such a file rather than
  keep one copy: delete the copy not meant by hand and record the subject again. The plan's other
  writers (`audit-task.py`, the drive, `close-phase.py`) still save the last copy of a key written
  twice, and a phase writing its `tasks` key twice is still read from the last copy; both are
  being changed separately. `validate-manifest.py` warns on each record its reader refuses, naming
  the file and the field - a phase writing its `tasks` key twice is not warned on; the release
  guard refuses a plan writing any key twice for itself.
- **A green is never repeated over a newer run of its subject on the other gate.** After a task's
  gate moved between its own and its phase's, an older green on one was repeated over a newer red
  on the other; the subject's newest run now decides whether anything is repeated.
- **A run is held by the subject it measured.** A task's run on its phase's gate is the task's
  record, saying the gate came from the phase; the phase's record is written only by a run of the
  phase. A task's green therefore never replaces the phase's record, and a phase whose last own
  run was red cannot land on it. The binding and the member check at landing choose a subject's
  runs through one selection.
- **`audit-usage --json`'s plan-cost tally counts a run withheld from its subject.** A run
  withheld because its subject's newest record will not read still ran, so it is counted under the
  work it measured, and the row standing for the record is no run.
- **A gate recorded in a repository with no commit yet writes a record its own reader reads.**
  The record wrote the untaken head as `null`, which the published record refuses, so the run read
  as an unreadable record; the head is now left out.
- **A base run kept on a task's red is no longer read as its phase's verdict.** The verdict
  binding counted it among the phase's own runs, so a newer red base run refused a phase whose own
  run was green, and a newer green one could bind a phase whose own run was red; the phase's own
  run decides now.
- **A share cannot rewrite a verdict.** A record whose `sharedWithRepeated` names a field the
  writer never shares (`runId`, `status`, `at` and the rest of `NEVER_SHARED_KEYS`), or a field the
  record also holds, does not read; the record holding `steps` beside a `steps` share is told to
  drop one of the two rather than that it "matches more than one" shape. `validate-manifest.py`
  says the same, as a warning in 3.x, and the published schema now types the run a repeat carries
  (`repeatedRun`) and each kept base run (`baseRed.baseRuns`) as run records (a warning in 3.x).
- **The release guard reads the plan's structure or refuses.** A key written twice in one object,
  a `meta`, `phases`, phase, `tasks`, task, `bugs` or bug entry of the wrong JSON type, a
  `meta.fullGate` the plugin's reader would not take whole, and a phase recording a `mergedHead`
  with no `mergedAt` a reader can place are each refused as UNKNOWN, named by file and place - a
  shard that will not parse by its own path, in the refusal and the arming message alike. A
  deny it cannot write on stdout - stdout closed when the hook starts included - exits 2, and the
  arming message catches every kind of error the guard's reading can end in.
- **A run record written while a repair was running is no longer lost.** `repair-commits.py
  --apply` and `repair-tests-add.py --apply` read the plan before taking the index lock and saved
  that read under it, so a gate's record, a pointer or a verb's change made in between was
  written back out. Both now read the plan again inside the lock and save only that read: a
  commit is cleared only where the fresh read still names the lost SHA, and an entry is rewritten
  only where its text still matches. Exit codes, the report mode and the refusal texts are as
  they were.
- **`--reconcile` keeps the run a repeat repeated when that run is held only as the record it
  replaces.** A repeat's ledger row reconciled onto a subject whose record was the run it
  repeated (a clone whose ledger never had that run) wrote the "steps not carried" marker over
  the only copy of it; the record writer and reconcile now look for a repeat's source through
  one helper, in the ledger, the plan's records and the record being replaced.
- **A layout change no longer drops a write made while it ran.** `/audit:layout` takes the index
  lock by hand around the converter, so a gate of the same session is answered as the lock's
  holder and could record mid-conversion; the converter then saved its earlier read. It now
  compares the plan with that read just before saving and refuses, naming the change, when they
  differ - the write stands and a rerun converts.
- **`merge-manifest.py resolve` no longer overwrites a plan write made while the merge was
  stopped.** It builds every plan file from git's commits, so a gate's run record landing in a
  shard the merge left clean was replaced without a word. Under the index lock and before its
  first write it now refuses, writing nothing, when a file holds anything but the merge's
  conflict markers, what git's merge left, or what `resolve` itself writes there - so a run
  stopped part way still completes when run again. The refusal names each file and the command
  that puts it back (which discards the write), and says how a discarded run record comes back.
  The "written:" line now names files relative to the work tree when the plan is reached
  through a symlinked directory, where it printed `../` paths.
- **A record refused because the index lock stayed busy stops a drive with the wait rule**
  ("wait and run next again") a verb's busy lock already had, instead of the generic stop. A
  lock directory that cannot be written is now said as that - not as a lock "not free within"
  its wait - and still refuses the record, for every writer through the evidence helper.
- **A task added before the project recorded how to run a subset gets the narrow gate once it
  does.** Such a task stored the phase's whole gate, saying no spelling was known, and recording
  the spelling later changed nothing for it, so it ran the whole gate on its turn. `/audit:phase
  settle` now rewrites the gate of a task not yet started whose stored gate was the derivation's
  fallback and whose derivation now gives a narrower one, with the basis it gives; the validator
  warns about each such task and names the verb, and `record-listing` prints the tasks its new
  spelling leaves stale. A gate somebody declared or cleared, a started task, and a task put back
  to pending after an attempt keep their gate.
- **A derived phase gate whose `meta.phaseGate.derived.runner` is blank once trimmed shows the
  default `gate` entry** instead of printing and recording the blank, the way the validator
  already read that value.
- **A gate step listing a suite named after the evidence or journal module is repeated again,
  and a step that names the plan is measured however its command spells it.** The test-gate
  runner leaves the plan, its shards, the evidence ledger and the journal out of the identity a
  repeat must match, because a recorded run rewrites them, so a step whose command names one of
  them is measured on every run rather than repeated. It found that name anywhere in the
  command, so `tests/test__evidence_io.py` read as the evidence directory and a green sweep was
  measured again on every unchanged tree. Now a step names a left-out path when its command's
  text holds the path's last component as a whole name - anywhere in the text, in any letter
  case, whatever quotes or backslashes surround it. A letter or digit running on into it through
  `.`, `_`, `-`, `+`, `@` or `~` makes it part of a longer name, and a left-out directory that exists
  on disk counts only with a path separator beside its name, so `-k journal` is not the journal
  directory. The same
  search measures a step naming the directory that holds the plan's shards, either spelling of a
  plan that is a symlink, or any script this plugin ships, because the plugin's own readers find
  the plan through the project's config with no path given (`audit-status.py --gate`). Each step
  is read under the command its entry declares and under the command that runs, so a step the
  change widened onto the phase gate is read by the command it runs, not by its name. A gate
  command that is not a string is measured, with that reason printed. What the reading cannot
  see is listed beside `UNREADABLE` in `run-test-gate.py`, and `PLUGIN-BUILD-GUIDE.md`'s
  `run-test-gate.py` section carries the same list; a step relying on one of those can still
  repeat a green.
- **A step that reads the plan's meta without naming the plan is measured again once that meta
  changes.** The identity a repeat must match now holds the plan's `meta` as it stands when the
  gate is asked, so an edit to any meta block measures every step, whether the gate would have
  repeated whole or in part. Before, a suite reading the live plan's meta, run by a sweep that
  names no plan, repeated its green over a meta it no longer described. The evidence boundary a
  recorded run stamps into meta itself is left out, so the run after a plan's first recorded run
  still repeats. A run recorded by an earlier build was keyed without the meta, so it is measured
  once more rather than repeated. The plan's phases, tasks and bugs stay outside the key, because
  a recorded run rewrites them.
- **A recorded gate measures again only the steps that grade the plan.** A gate holding an entry
  that names the plan or one of its records (above) was measured whole on every run, so a
  validator beside a sweep paid for the sweep twice. Now only those entries run; every other
  entry repeats from the newest run that measured it under the same identity - the tree's
  content, the declared gate and files, and the plan's meta - as a whole gate already did. The
  row says which steps were repeated and from which run (`reusedFrom` on each copied step,
  `verdictSource: part-reused` on the row), keeps no duration for a copied step, and its verdict
  is the worse of the two halves - so a red step is repeated as red rather than measured again
  until it comes back green. The run prints a line naming the repeated steps and the run they
  came from, and the measured steps with their times. A gate in which no entry names such a path
  repeats whole as before, and `--no-reuse` measures every step.
- **A base tree left by a killed background base run is removed once, and the drive's record
  stops naming it.** The drive's sweep asked whether the run that measured the tree was still
  alive twice - once to fold the run's own record into the drive's state, once to decide the
  removal - and a reading that flipped between the two (a process exiting between the probes, or
  a `ps` that timed out, which reads as alive) kept the run's record while clearing the tree from
  the state alone, so the next drive laid the removed tree back on its record and swept it
  again. One reading per run per sweep now decides both: a run read alive leaves its tree and its
  record as they are and says so, and the sweep that reads it dead removes the tree once and
  clears it from the record.
- **The drive acts on the verdict its background gate recorded, and says what the read-back
  measured.** A gate the drive sent to the background was read back by asking the recorded gate
  again, and the drive printed that the run did not repeat on this tree whenever the reuse banner
  was missing - true of no gate holding an entry that names the plan, which is measured on every
  ask. Worse, a red background run could be followed by a green second ask, and the task closed
  with the red never shown. Now a red background run - a task's gate or the phase gate at
  sign-off - is the verdict acted on as its row records it, with nothing asked again, and goes to
  the base measurement and the decision as an inline red does. A green one is still asked again,
  for the gate's long output, since its one-line green keeps none of the lines that say why a
  step was measured. The did-line names the steps repeated and the steps measured again with
  their seconds, saying `did not repeat on this tree` only when a measured step is one the gate
  did not say names a path its identity leaves out - a joined step read by its declared entry -
  with the reason read off the identities the gate recorded.

### Added
- **A project can declare a fast pre-gate, and the writer is told to pass it before returning.** `meta.buildCommands.preGate` is one command - several joined with `&&`, as the map's other entries are - that tells a writer in seconds whether its change is broken at all. The writer's prompt lists it ahead of the gate's own list, and the executor's brief carries it as a `Pre-gate` section (under `executor.runsGate: never` the section says the executor runs no gate, the pre-gate included, rather than listing it as a check to report). The command is spelled through `meta.nodePreamble` as a gate entry is. A `preGate` that cannot be run - blank, not a string, or a `review-only:` read - is said so in one sentence instead of reading as none declared, and a plan that declares none gets both briefs byte for byte as before. It is an ordinary `buildCommands` entry, so the plan schema, `/audit:task build-command` and the validator already carry it; a near-miss spelling (`pregate`, `pre-gate`) is an ordinary entry, and `executor.preGate` in the config is still reported as an unknown key. A plan that already uses the name `preGate` for a command of its own will see that command listed as a pre-gate.
- **A task's gate runs the project's pre-gate first, and a red there stops it.** When the plan declares `meta.buildCommands.preGate`, a task's gate run takes that command ahead of its own steps and records it first. If it comes back red, the gate's own steps are not started: each is recorded by name as not run, with the reason, and the run is red on the pre-gate - so a broken change costs one fast check rather than the whole gate. A green pre-gate never stands in for the gate: every declared step still runs and decides the verdict. A `preGate` value that cannot be run is recorded as a step that could not run, so the run never reads green over it. The pre-gate runs once: a new phase's default gate no longer includes the `preGate` key, a gate that already names it runs it in place without a separate stage, and the phase gate and the full gate run only what they declare. A green task run that led with the pre-gate still binds the task's commit, because the leading pre-gate step is not read as an entry of the task's gate.
- **A task's timing can carry a `proof` stage, so the red-first run has a column of its own.** `timingStage.kind` gains `proof` beside `writer`, `gate`, `selection`, `base`, `reviewer`, `commit` and `wait`; a plan that records one validates, and `/audit:status` totals it as its own kind. The list only grows, as `COMPATIBILITY.md` allows.
- **A gate's sweep step keeps where its time went.** The recorded per-file counts of a sweep step now carry each file's printed seconds, and the slots it held when more than one, absent when the row printed none; a `sweepBasis` sentence on the step names the three longest files. It is measurement only - no status or verdict reads it - so a gate's 250 seconds can be read off its own record instead of re-run to be found.
- **A task can be held with a reason, and a held task is outside both the ready set and the gate's blocked count.** `/audit:task hold <id> --reason "<why>"` sets the new `held` status and records the reason in `blockedReason`; `/audit:task release <id> --reason "<what changed>"` returns it to `pending` and drops the reason. Each writes a journal row (`task.hold`, `task.release`) carrying the reason. A held task is skipped by the ready set, so `/audit:status` does not list it under READY NOW; `--gate --fail-on blocked-tasks` does not count it, and it is not finished work either, so a task waiting on it keeps waiting and a phase over it cannot sign off. `start` refuses a held task, `--force` included, and says to release it first; `block` and `unblock` refuse one and name `release`. The validator asks a held task for its reason, where a blocked task may still have none. `held` is an additive value of the status enum: a plan that holds nothing validates and behaves as before, and an older plugin refuses a plan carrying the word (`COMPATIBILITY.md` lists it under what is not promised). `/audit:status` prints a held task as `Held` under the marker it gives a word it has no glyph for; this change does not teach the report, the panel or the ADO `stateMap` the word.
- **A red gate run names a step that took more than twice its last recorded time.** When a run goes red, each step is compared with the same step in the previous run of the same subject that reached a verdict - the task's own record for a task run, the phase's own gate for a phase run - and a step over twice that time prints `step <name> took <s> s, <k>x its last recorded <s'> s` under the `GATE RED` line. The reading is carried on the run's record and ledger row as `stepTime` (a `slower`, `within` or `no-basis` word, the steps named with both durations, and the basis); a run with no earlier record to compare with says the comparison has no basis rather than printing nothing, and a green run prints and carries nothing. A cancelled or killed earlier run, a step copied from an earlier run and a step whose last time was under a millisecond are not compared. The record shape is outside the compatibility promise.
- **A held task shows as held on every surface that names a task's status.** `/audit:status` prints it under its own `[=]` marker with the recorded reason on the line beneath, where it used to fall back to `[?]`. The report and the panel word it `Held` and draw it in a violet of its own (`--st-held`, with an ink, in the theme editor's status group) instead of the unknown style; the panel sorts it after pending and before done, and its touched-tasks line counts it. The ADO state map maps `held` to `Active` by default, as it does `blocked`, and `meta.ado.stateMap` may name it. `/audit:task`'s description, argument hint and the verb reference describe `hold` and `release`, and the journal reference lists `task.hold` and `task.release`.
- **A writer or reviewer session the runner starts is refused what a subagent is refused.** `run-agent-session.py` marks the session it starts with `AUDIT_WRITER_SESSION` set to its role, and the hooks ask one new question of that mark, `_config.writer_role`. A top-level `claude -p` session carries no `agent_id`, so until now its edits to the plan passed as the orchestrator's; now `require-plan` refuses it the manifest and its shards and gives it the stop-and-report plan-gate refusal, and `guard-secrets-read` refuses its shell writes to the plan, exactly as for a subagent. The mark can only add restriction: any value counts, a blank one counts as none, and an orchestrator session with no mark gets every verdict it got before.
- **A decision the drive stops at, and the answer it takes, are written on the phase.** Each time the drive stops at a decision it writes `drive.stop` on the phase in the plan (in its shard on a sharded plan): when, which decision, about which task or phase, the sentence it stands on and the answers it takes. An answer to the decision waiting writes `drive.answer` with the word, the reason and when; sign-off given in advance, and an answer to a decision the drive set aside as no longer standing, write none. Both go through the plan's locked write and are revalidated before saving. `--answer` and `--explain` now read the waiting decision from the phase, so deleting `.claude/state/drive/<phase>.json` between a stop and its answer no longer loses the decision. The record holds no machine path: a decision that depends on a path outside the checkout, such as a task's worktree, is measured again once the state file is gone, rather than answered: the record holds that value as `<outside-repo>`, and a decision carrying it is set aside, not offered. If the record cannot be written, the drive stops and says so rather than printing a decision it could not find again. Two branches that each wrote a record merge to the later one. The key is additive: a plan without it validates and reads as before.
- **A task's writer and reviewer sessions are recorded on the task, and the session a resume goes to is read from there.** With `executor.writerModel` set, the step driver now writes each session a task's current start runs onto the task in the plan, as `sessions` - its role, session id, model, dispatch sequence, round, cost, the runner's record and stream, the commit it was dispatched at, and its start and length - through the same locked, scrubbed write the drive's phase record uses, and replaces the list when a new start records its first. The driver reads sessions from there and keeps no copy in `.claude/state/drive/`: a red gate answered `resume` after that file was deleted resumes the same session. A session reaches the task when a step reads its outcome, so one still running, or finished and not yet read, is not on it; the drive's state file lost at such a moment is rebuilt from the files each dispatch leaves on disk, as the fixed entry for that loss says. A writer round whose session left no result is now its own decision, `no-writer-result`, naming the record and the stream it read and taking `retry` or `block`, where it used to be asked as `no-executor-return`. Two branches that each recorded sessions of one task merge to the newer start's list, each session once, and the timing summary `/audit:status --section timing` prints reads a session's length from the record when the task's timing record holds no stage of it. The key is marked `readOnly` in the plan schema, so the help drawer leaves it out, and `COMPATIBILITY.md` lists it as not promised: the driver is its only reader.
- **Every journal row names the kind of actor that wrote it.** `actor.kind` is one word of a closed list - `owner`, `panel`, `drive`, `session`, `ci`, `shell` - read off the writing process's environment and never off the payload, with `actor.role` (`writer`, `reviewer`, `main`) when the process proves one. A hook call inside a runner-started writer or reviewer session is now recorded as that session's role rather than as the orchestrator's; the panel and the owner's standing-approval prompt name their own kind, and a caller's word off the list is replaced by the derived one.
- **A drive started by a typed run verb marks its origin.** `drive-without-model` hands `drive-phase.py auto` `AUDIT_DRIVE_ORIGIN=owner-prompt`, so the journal rows written under that drive carry `actor.kind` `drive` instead of reading as the owner's session. A writer or reviewer session the drive starts is still recorded as its own role.
- The journal has one builder for session, gate, CI and drive events: the actions `session.ran`, `full.run`, `phase.ci`, `drive.stop` and `drive.answer`, with the fields they carry (cost, budget, verdict, excerpts of the last message and of a failing tail) added to what a row's `details` keeps. A row written inside a runner-started writer or reviewer session no longer names its agent `main`.
- **Every agent session the plugin starts leaves a row in the plan's journal.** A writer or reviewer run now appends one `session.ran` row saying what it was for, what it ran on, under which budget, what it cost and how it ended, a run that ended with no result of its own included (that row carries no cost). `run-agent-session.py` takes `--project` and `--purpose` for it; a row that cannot be written is said on stderr and changes no exit code.
- The journal row each recorded gate run of a task or phase writes (`task.testEvidence` /
  `phase.testEvidence`) now keeps the run's verdict and why: `status`, the `failed` step names, a
  `failTail` excerpt of the failing lines, `gateDigest`, `durationMs` and `scope`. A red run stays
  readable after a later run replaces it as the subject's `lastRun`.
- Each full run recorded in the plan now appends a `full.run` journal row (run id, status, head,
  scope, duration), and each CI record written on a phase appends a `phase.ci` row (run id, sha as
  `head`, conclusion or basis). The plan keeps only the newest of each; the rows keep the earlier
  ones. With `journal.enabled` false no row is written, and a failed append is not reported.
- Each stop the drive makes at a decision now appends a `drive.stop` journal row (decision, subject,
  options, basis), and each answer applied to one appends a `drive.answer` row (word, reason, the
  decision answered), both with who wrote them. The plan keeps only the newest of each; the rows keep
  the earlier ones, with long values clipped. With `journal.enabled` false no row is written, and a
  failed append is warned of. `--answer sign-off` given in advance still appends no `drive.answer`.
- A plan records from when its trail is complete: `meta.trailSince`, an ISO time that `audit-task.py start` stamps when the plan has none and leaves alone afterwards. On a sharded plan that first start also writes the index.
- Whether the trail is complete is computed from the plan and the journal: `_trail_audit.trail_gaps()` names every session, gate run, CI run, drive stop or answer, and writer's claim the plan holds with no journal row, sets apart the gaps older than `meta.trailSince`, and says so when the plan held no event to look for.
- `/audit:doctor` names every session, gate run, CI run, drive stop, answer and writer's claim
  the plan holds with no journal row: a finding after `meta.trailSince`, a counted warning before
  it, and a warning when `journal.enabled` is false. `--gate --fail-on trail-gap` (opt-in) fails
  on any such finding.
- Merging two plan branches that each stamped `meta.trailSince` keeps the earlier stamp instead
  of conflicting.
- **A session the runner starts says which task or phase it is for.** `AUDIT_SESSION_SUBJECT` is set in its environment to the `--task` value, and `_config.session_subject` reads it, so a hook inside the session has what it needs to attribute the session's spend. The `session.ran` journal row of an interrupted or failed session now names the session too, read from the first stream event that carries a `session_id`.
- **`/audit:usage --by phase` shows what each phase's sessions recorded as their cost.** A `session record` column reads the journal's `session.ran` rows, writers, reviewers, phase review and validation alike, and counts each session once, by its last row, because a resumed session's recorded cost is cumulative. A cost the rows cannot give whole is shown as `unknown` with the reason under the table. The column covers the whole phase: `--since` and the filters do not narrow it.
- **A committed journal row stays.** `COMPATIBILITY.md` gains the promise (section 4): the plugin neither removes nor rewrites a committed journal row, archiving moves a file with `git mv`, and the one rewrite is `audit-journal.py merge`, which you run on a conflicted file and which re-chains the diverged rows. `tools/check-git-pipeline.py` checks it along a phase's drive, sign-off, merge and worktree removals.
- `SECURITY.md`, the plugin README and `COMPATIBILITY.md` list what 4.0.0 adds to the trail:
  the new journal actions, `actor.kind` and `actor.role`, the `details` keys and
  `meta.trailSince`. `SECURITY.md`'s *Fail modes* says the trail rows are fail-open, which
  writers report a failed append, and which missing rows `/audit:doctor` finds.
- **The trail tells the owner's typed answer to a drive stop apart from the session's.** When the owner's own prompt carries one of an open drive stop's option words, the prompt hook appends an `owner.prompt` journal row (actor kind `owner`) holding the word and the stop it answers - the phase, the stop's decision and the journal row that opened the stop - and never the prompt text. The `drive.answer` row the drive writes then cites that row (`parent`), or says no owner prompt named the word, so the answer is not shown to be the owner's.
- `/audit:task trail-since --at <ISO UTC> --reason "<why>"` moves `meta.trailSince`, the time
  from which the audit trail claims to be complete, and appends a `plan.trailSince` journal row
  with the old and new time, the reason, and how many events with no row the move excuses or
  brings back into grading. It refuses a future or unparseable time, and refuses to move the
  boundary where no row can be written.
- **A task reviewer's return the drive refuses for its shape is now a decision, `reviewer-return-refused`, not a stop on every later `next`.** When the drive's own filing refuses what a reviewer session returned (a `matches` whose note quotes no clause of the task, say), it keeps the refusal on the task's start and never files that session again. `re-review` dispatches a fresh reviewer session whose prompt carries the refusal after its brief; `block` blocks the task with the refusal as its reason. A second refused return under the same start asks again, naming both sessions. A refused return typed into `submit` by hand is still a stop.
- **The drive runs the suites a task gate deferred before it starts the next task, and a red there is charged to the tasks that deferred it.** A task gate is narrowed to the suites its change reaches and defers the rest to the phase gate; a deferred suite that was red used to surface only at sign-off, or as an unattributed red on a later task. Now, while another task is ready, the drive runs the suites the phase's done tasks deferred at the phase head in the background (`dispatch-deferred`, `wait-deferred`), and on a red asks the new `deferred-red` decision of the first task charged: `fix` adds a fix task for each failing suite, started alone and ahead of every other ready task, or `block` blocks the ready tasks with the reason. A green run records those tasks' records as checked, so nothing is run again until a task defers it anew.
- **`/audit:usage --place-sessions` places the sessions plugin 3.6 through 3.9 ran on their tasks, once, and says what it placed.** Those releases recorded no `session.ran` row for a writer or reviewer session, so its spend sat in `unattributed`. The command reads each session's stream file under the state directory (`--state-dir` names another), rewrites that session's unattributed ledger rows onto the task the file names and onto its phase from the plan, and prints per task the sessions, rows and tokens it placed. A session the plan or the journal already claims is skipped, every stream it could not place is named with the reason, and a second run places nothing and opens no month file.
- **`/audit:status` now prints a phase's recorded CI conclusion on its head line.** A phase carrying a `ci` record gets a `ci <conclusion> (run <runId>)` word beside its `tests` and `full` words, and `--json` carries the same string as `ciWord` on that phase; a run that ended red after sign-off used to be visible only in the plan file. A phase with no `ci` key prints nothing, and a record that is not an object or holds no conclusion prints `ci unreadable - <why>`, with the record's own `basis` when it has one.

### Changed
- **A task writes its changelog entry as a fragment of its own, and the release assembles `CHANGELOG.md` from them.** A fragment is `changelog.d/<task-id>.<kind>.md` holding the entry's bullets, `kind` being one of the section words this changelog opens sections with (`breaking`, `added`, `changed`, `deprecated`, `removed`, `fixed`, `security`, `documentation`, `compatibility`), so two tasks no longer share `CHANGELOG.md` and the drive can plan them as one wave. `tools/release.py run` appends the fragments under `## [Unreleased]`'s own text, which it leaves as written, when it renames that heading to the version - each kind under a `### <Kind>` heading, kinds in the order above, task ids in numeric order inside a kind - and the release commit deletes the fragments it assembled. A fragment naming no kind or an unknown one, an empty one, or one writing a heading of its own is refused by `release.py changelog-check`, which `tools/verify.sh --only lint` runs, and so is an assembled section that no longer ends with what the fragments assemble to. `CONTRIBUTING.md`'s release step states the rules.
- **The per-module facts a build-guide section used to carry by hand can be printed instead: `python3 tools/lints/_deps.py --render-index`.** One line per `scripts/` module - layer, entry point or helper, whether its suite exists, and every module that imports or runtime-loads it - read off the code on each call, so nothing is committed to the guide for a task to keep current. `PLUGIN-BUILD-GUIDE.md` §1b points at the command; the hand-written rationale under each module's own heading stays, and a task that changes what it says still declares the guide.
- **The module map is printed, not committed: `PLUGIN-BUILD-GUIDE.md` §1a points at `python3 tools/lints/_deps.py --render` instead of carrying its output.** A committed copy went stale on every import change, so each such task had to edit the guide and regenerate the block, which kept two tasks that touch different code from running as one wave. What existed only to keep the copy current is gone: the drift lint over the fence, `--write-map`, and `_deps.py`'s answer to `--follower-for` (the follower protocol itself, and its other owners, are unchanged). `--render` stays pinned by cases that it is deterministic, names every module the layer table places, and is what the command prints; a further case holds §1a to a pointer with no fenced block of its own.
- **A base measured suite by suite is recorded under its own step name and reused suite by suite.** A base run over the suites a red named is kept as one step of the declared entry's name joined to the suites it ran, so it answers a later red for exactly those suites and never for one it did not run, and two base runs at one commit over different suites together answer a red naming both; a whole-step base still answers every suite, and a red naming no suite is still measured whole.
- **A red declared step's base is measured over the suites the red named, not the whole step.** When a task gate's step is the bare form of the plan's recorded spelling (the runner called with no path) and its runner named the failing suites, `run-test-gate.py --base-of` runs that spelling over those suites alone and records it under the per-suite base step's name; the reading then answers the step suite by suite, each suite by the base step that ran it, and a base never answers for a suite it did not run. A red naming no suite, naming more than its row carries, or naming a suite that is not a file of the base tree by its repository-relative path is still measured whole. A reading that took several base runs names them all, and a suite is charged to the task only when every one of them carried the recorder's writes the red's tree held.
- **The drive settles a stale wide gate before it starts the task that holds it.** When the plan itself calls a task's gate stale - stored before the project recorded how to run a subset - the drive runs `audit-task.py settle` for that task just before its start, so the attempt is graded against the narrow gate and not the wide one; a settle the verb refuses is said in a warning and never stops the start.
- **A task gate's affected selection is computed once per tree identity, so a second ask over the same tree no longer pays for it again.** `run-test-gate.py` keeps the answer of the selection (which suites a task's change can break) under a key made of the tree's content identity - the one the gate's own reuse identity is taken over, with the recorder's own writes left out - the paths the selection was asked about (which a task's declared files decide), the plan's meta (`meta.phaseGate` among it), the names of the task's own gate entries, and the bytes of the modules that make the selection. A later ask over the same key reads the kept answer and runs none of the project's listings; a change to any of those asks again, a write the recorder itself makes between two asks does not, and an answer measured while the tree moved is not kept. The answer lives in `<git common dir>/audit-selection`, outside the tree it judges, so keeping one moves neither the tree's identity nor what `git status` reports, and the newest few are kept. Nothing is kept for a caller that names no project and no plan, and a kept answer that cannot be read is a selection measured as before.
- **A task's re-gate after a red runs that red's suites first, and a red there stops it.** When the task's previous recorded run was red, the next measured run of its gate takes each red step's failing suites ahead of the gate, narrowed the way a base run narrows them. If they come back red, the gate's own steps are not started: each is recorded by name as not run, and the run is red on those suites alone - so a fix that did not fix costs the suites that were red, not the whole gate. If they come back green, the whole gate runs, measured rather than repeated in part, and the verdict, the counts and the declared gate the commit binds are the gate's own. A red step that can only run whole, or whose runner named no suite, runs in its place in the gate, and the run says so. The drive's sentence for a red answered by a kept base now names the per-suite base runs that measured it instead of a run id nobody recorded.
- **This repository's own pre-gate is its register-citation scan.** `python3 tools/lints/_deps.py --register-citations [PATH ...]` reads the tree (or only the named files) for a comment, docstring or document citing a private register id and exits 1 on a finding, 0 when what it read is clean, and 2 when it read none of the paths it was given, saying which it did not scan; `docs/audit/audit-plan.json` names it as `meta.buildCommands.preGate`, and `CLAUDE.md` states the rule it holds.
- **A green red-first stage vouches for nothing the gate did not run.** The suites a re-gate takes first no longer feed the row's coverage: a declared file only that stage named is no longer reported as reached by the gate, and a follower only its output printed is no longer owed by a row with no step that printed it. A stopped re-gate's row keeps the red-first step that stopped it and its output, and the declared gate read back from that row no longer counts the step as an entry of the plan's gate. The red-first stage a run carries in `--json` is now `redFirstStage`, no longer sharing a name with the filed return's red-first block. A kept selection is now keyed on the bytes of the modules that read the recorded collection, the plan's vocabulary, the step grammar and the hooks' configuration reader too, so an upgrade touching only one of them is asked again; and the selection store removes the temp files a killed writer left behind.
- **A runner spelled with the recorded `{paths}` slot takes only the kinds of suite its collection rule reads.** The writer's and the executor's brief used to read the plan's recorded runner spelling as a runner that takes a suite of any extension, so with a task adding a `.mjs` suite the brief counted the bare sweep as running it, or told the writer to run the sweep over it, which the sweep refuses. A spelled runner now takes the kinds `_runner_collects` names for it (the project's sweep and `pytest` read `.py`, `vitest` and `jest` read JavaScript and TypeScript); a suite of another kind is named with the reason no command could be given, and a runner whose collection rule is not known is handed no suite, with a line saying its kind is not known.
- **Starting a task settles only that task's stale gate.** `audit-task.py settle` takes `--task ID`: it narrows that one task's stored wide gate and writes only the shard of the phase the task sits in, leaving every other phase's stale gate, the phase and bug values and the stale index stubs to the call over the whole plan. The drive's settle before a start now passes it, so driving one phase no longer rewrites a sibling phase's shard in its own tree with a did-line that names only the task being started; and a settle that exits 0 while the task's gate did not move is reported as the gate not moving, not as a settle from a gate to itself.
- **The settle verb's task scope is documented where the verb is.** The reference's `settle` section and the build guide's `audit-task.py settle` and `settle_stale_gate` text now say what `settle --task ID` does: it settles that one task's stale wide gate, writes only its phase's shard, leaves the phase and bug values and the stale index stubs to the whole-plan call, refuses an unknown task, and prints `nothing to settle` when the gate does not narrow; and that the drive reports a gate that did not move.
- **The drive times the red-first proof as a stage of its own, and the helper reports what each of its runs cost.** The writer path queues a `proof` stage around its one `stamp-verification.py red` run - its length the drive's own measure, its basis naming each leg's seconds, and the leg it did not run with the reason - also when the helper refused or printed no block; `submit` notes the same stage on the task, since it holds no lock on the drive's state. The helper's `--json` payload gains `legs` (baseline, task and fix always listed, each with its seconds or the reason it was not run) and `run.seconds`, the task run's own.
- **A red-first leg whose exact inputs did not change is replayed, not run again.** `stamp-verification.py red` keeps each finished leg under a key over HEAD, the command, the leg, the bytes of the files laid over HEAD, stubs, overlays, the dependency plan, its own code, the interpreter and the environment - in `audit-red-legs` under git's common directory, newest entries only, and only when the inputs read after the leg equal those read before it. A hit replays the leg's code and text and says so in the payload's `legs` (`reused`, `key`, `recordedAt`, zero seconds); the throwaway tree is built only when a leg misses, so a re-proof after an edit that did not touch a leg's inputs - the baseline above all - costs nothing for that leg.
- **A comment-only edit to a task's tests no longer reruns the red-first task leg.** The task leg runs HEAD's implementation under the task's test files, so `stamp-verification.py red` now keys it on those files' code - a Python file's tokens without comments and blank lines; any other file, or one that does not tokenize, by its bytes - and replays it after an edit that touched only comments. The fix leg and every lock stay on bytes. The proof's basis names the code digest it was keyed on and what that reading cannot see (a test reading its own comments or line numbers), the payload carries it as `testCodeDigest`, and the drive's re-proof note says when the test files changed outside their code (comments only) and whether the task leg was replayed.
- **The red-first helper can leave the fix run to the task gate.** `stamp-verification.py red --fix-by-gate` runs the baseline and the task's run and makes no fix run; a red is still `proved`, and its block adds `fixLeg: task-gate` with a basis saying no fix run was made there. Such a block is filed only with the green gate run that showed the fix bound to it (`fixLegRunId`); an executor return carrying one without it is refused. Without the flag nothing changes.
- **A writer's red-first proof makes two runs, not three, when its task gate ran the proof's own tests and reported how many cases it ran.** On the writer path the drive asks the helper for `red --fix-by-gate` and files that proof over the green recorded task-gate run that stands for the fix run, binding that run's id to the block (`redFirst.fixLegRunId`). A run stands for it when it holds a step of the proof's own command that ran in that run rather than being reused from an earlier one, exited 0, had no suites muted, and reported at least as many cases as the proof's task run collected, and when its coverage named each test file the proof was made over. Which runners report a count decides which gates can bind: pytest, jest, vitest, mocha and Playwright through their own summary lines, and the selftest sweep through the totals it prints, where each file the proof's task run graded red needs a count of its own from the sweep's per-file lines. A house suite run directly, and unittest, report no count the gate reads, so they do not bind. Any other run has the helper make the fix run after all, and that proof is filed instead; when that fix run cannot prove, for example because it timed out, the return is filed as `could-not-prove` with the reason. A bound proof's basis says what the gate run showed, and it carries no implementation digest from a round that no fix run read. A change to a declared implementation file alone no longer re-proves a proof whose fix run is the gate's. `submit` (the executor path) keeps the fix run. The helper sizes its deadline, and judges whether the runs fit it, for the two runs `--fix-by-gate` makes rather than three.
- **The red-first proof makes HEAD's baseline run and the task's run at once.** `stamp-verification.py red` runs the two in throwaways of their own - each reset to HEAD with its own home, temp and owner record - and the fix run after both, so the first two legs of a proof cost a little more than one leg's wall time rather than two: two sweeps of `tests/test_stamp_verification.py` side by side took 1.22x and 1.24x one sweep's wall time, measured twice with a gap on a 10-cpu darwin host on 2026-11-27. A stop signal tears down both legs' process groups before either throwaway is removed, the payload's `throwaway.trees` names both, and `MAX_TIMEOUT` leaves room for removing two throwaways rather than one. A leg replayed from the store builds no throwaway, as before. What the two legs cannot keep from each other - state reached by an absolute path or through the git directory the throwaways share - is named in the guide's limits.
- **A task's re-gate after a red can run last round's red suites beside the gate rather than before it, and runs each of them once.** Where the two cannot share state (see the entry on where the stage runs), the red-first stage now runs in a thread of its own while the gate's steps run, and the suites it runs are taken out of every gate step that is the plan's recorded spelling over a path list still holding another path without them - so a re-gate after a one-suite red costs about the longer of that suite and the rest of the gate, where it used to cost the suite alone and then the whole gate with the suite inside it again. A step that cannot be spelled without them keeps them, said once by `run-test-gate.py`. A red there still stands for the whole gate: the gate step in flight is torn down, and every gate step is recorded as not run, stopped by the stage - a step that had already answered says so, with its exit, and its answer is set aside. A green stage a gate step was narrowed for stays a step of the row, at its head, since its answer is part of that step's; the declared gate the commit binding reads is unchanged.
- **A task's second gate no longer re-reads every Python file to pick its affected suites.** The gathering now keeps what it reads of each Python source - whether it parses, its imports, and what each test runner's cases walk - in the selection store under git's own directory, keyed by the file's content and by the code that read it, and the next gathering reads only the files whose content changed. A runner's walk is kept with every module and name it was followed through, so editing a helper a runner calls reads that runner again, and a kept reading is used only when its digests are the sources' own, so the selection equals a cold one. The whole-answer key is unchanged.
- **A task's writer stage on the Agent route no longer counts the red-first proof a second time.** The executor's submit runs the proof inside the writer's hand-out-to-filing window and notes it as a `proof` stage; the drive now takes the proof stages noted inside that window out of the writer stage's length and says so in its basis, so `/audit:status` per-kind totals and the unattributed time add up to the window. The helper also lists a leg that never reached its command (no time left, the reset or the dependency link failed) as `ran: false` with its problem, not as a run of zero seconds.
- **A gate step that runs the selftest sweep records the cases the sweep printed, so a writer's red-first proof can bind to it.** The step in the run's ledger row and record now carries `sweepCases`: the total off the sweep's `files ok, N cases` summary line, and each file's own count off its `ok` line or, for a file the sweep graded red, off the suite's own tally the sweep reprints. A file whose count the sweep did not print (its quiet form prints no line for a passing file) is left out rather than given a share of the total, and the list is cut at the row's path bound with `filesDropped` saying how many files were left out. The step's `ran` stays empty for a sweep and its verdict is unchanged; the drive reads these counts only to decide whether the task gate's run can stand for a proof's fix run.
- **A green task gate that ran the proof's test file inside a joined step, or under the bare recorded sweep, now stands for the fix leg.** The drive bound the fix leg only to a step whose command was the proof's command itself, so a task gate that joined the proof's command with the affected suites into one call, or ran the plan's recorded spelling with no paths, was read as running some other command, and the proof's fix leg was run again. Such a step now binds when it printed a count for each of the proof's own test files: a file the task leg graded red needs no fewer cases than the task leg collected in it, any other proof file needs a printed count, and with no file graded red a single proof file needs no fewer cases than the task leg collected. The step's total is not used for this, because it includes suites the proof never ran. Several proof files with no file graded red, a missing count, a lower count, a step headed by another command, and a plan that records no spelling of its own all still have the helper make the fix leg, and the reason is stated. File paths are compared with backslashes read as `/` and a leading `./` dropped, and must match exactly.
- **Each outcome of `drive-phase.py next` has a code of its own, which `next --outcome-exit` exits with, and the drive's decisions made on values alone live in one pure module, `_decide.py`.** `next` still exits 0 for every outcome the drive goes on from - a dispatch, a wait, an ask, a judgement, the review and a finished phase - 1 for a stop and 2 for a usage refusal, since Claude Code reads a non-zero Bash exit as a failed tool call and runs no PostToolUse hook after it. A script that needs to tell a dispatch from a decision by the code alone passes `--outcome-exit`, which exits with `_decide.EXIT_CODES`' code for the verb of the step printed (`dispatch`, `wait`, `ask`, `judge`, `review`, `done`, `stop`) or for a usage refusal, no two outcomes sharing one and `done`, `stop` and `usage` keeping the codes the script's other verbs already exit with. The plan's index lock held by a live run is now a wait rather than a stop (see Fixed). Neither set of codes is a compatibility promise. The decision table (every decision, its answers, the ones that need `--reason`), each step's verb and the no-verdict bound moved there, and `decide(facts)` - which opens no file and starts no process - now answers what the drive does with a task's status (a status the plan's vocabulary does not hold stops the drive instead of being started), a gate run's exit, a gate run that reached no verdict, and the exit of `next`; the branches of `drive-phase.py` that answered those inline are gone.
- **A record the plugin writes for itself no longer spends the help drawer's budget, and the drive's record is typed again.** A plan-schema shape the plugin keeps for itself carries `readOnly: true` - the JSON Schema annotation for a value its owning authority manages, which every validator reading the schema ignores - and `GET /api/help` leaves the marked node and everything under it out of what it serves, so adding such a record costs the payload nothing. Marked: a run's record (`lastRun`), the evidence pointer (`testEvidence`), the full gate runs (`fullGateRun`, `fullGateRuns`), the CI run (`ci`), the drive's record (`drive`), task timing, the parallel-run `claim`, the sync's work-item link (`adoLink`), the red-first and intent answers, `meta.evidenceSince` and the ADO connector's three caches. `phase.drive.stop` (`at`, `decision`, `subject`, `basis`, `options`) and `phase.drive.answer` (`word`, `reason`, `at`) declare each field's type again. The mark is checked both ways in `tests/test__help_lints.py`: a mark on a config key, a panel lever, a field that opens a concept page, a field of the starter plan or a `$ref` mount is refused, and a record the merge replaces by the newer of two branches' copies that is left unmarked is named. The help payload's cap and headroom live in one place.
- **The writer's claims and red-first proof are a record on the task, replaced every round, and the commit and `done` read it.** `audit-task.py file-return --role executor` (reached through `drive-phase.py submit` and the drive's own filing) no longer writes a once-per-start return file: it writes the task's `writerClaim` record through the plan's locked write, scrubbed and revalidated - the return with its claims, red-first block and changed paths, the round, the moment, and the declared-work digest and files of the tree the drive stamped - and appends a `task.writerClaim` journal row naming the record as written. A second submit in the same start is the next round instead of a refusal, so a fix round files its own claims over the tree it changed; a writer session whose round ends after the filing - a gate gone red past it - has that round proved and filed again rather than leaving the record on replaced bytes. A return typed straight into `file-return` with no declared-work digest has one taken by the verb, so the documented direct form records a claim a close can bind. A reviewer's return names the record it reviewed, and `done` and the commit refuse a review of a round the writer has since replaced, naming both rounds. `commit-task-work.py` takes the commit's claims paragraph from the record and, before staging anything, refuses a record whose digest is not the one the bound gate run graded (a task whose files grew since is asked over the record's own files), or that names none; `done` asks the same, and both say on a `claims:` line what the paragraph stood on - the record bound, re-bound by the drive (naming the act), not compared, a return file's claims filed before the record existed, or no record for the start. A recut re-binds the record to the recut tree, saying so in the return and in every binding line. The reviewer's brief, the retry brief and the drive read the record; an executor return file a start filed before the record existed is still read, through the row that filed it. The schema declares `writerClaim` `readOnly`, and `COMPATIBILITY.md` lists it as not promised.
- **Under a session writer the phase review is a reviewer session at phase level, not an Agent.** With `executor.writerModel` set, sign-off prints the `run:` line for `run-agent-session.py --role reviewer --task <phaseId>` - one per slice of a brief cut at the reader budget - on `phase.review.model` when that is a full model id and the writer's model otherwise, starting with the review skill the phase resolves when the session runner can load it (one it cannot is left out, and the dispatch warns naming it). The drive files the session's last message as the phase return, with the head and shown set the brief recorded, only when the saved stream holds a tool call - the rule the per-task reviewer session already follows, now one reading (`session_outcome`) for the per-task reviewer, the phase reviewer and the validation pass. A session that opened no file is dispatched once more, and a second such session stops the drive naming both. The skills the return names are read off the session's stream where the runner recorded them. A return the filing refuses is not submitted again - the session has ended - but handed, with the refusal's words, to one more session, and a second refusal is the `no-phase-review-return` decision. A lost drive state reads the phase reviewer sessions back from disk, so one still running is waited on and never doubled. Without a writer session the phase reviewer is the reviewer Agent, as before.
- **A reviewer's return is recorded in the plan's shard, not filed as a file under the evidence directory.** `audit-task.py finding <id> --role reviewer` - which `drive-phase.py submit --role reviewer` and `file-return --role reviewer` both reach - writes the task reviewer's return on the task (`reviewerRecord`, once per start) and the phase reviewer's on the phase (`reviewerRecords`, once per head), through the plan's locked write, scrubbed of machine paths and revalidated, with one `review.return` journal row per write. Triage, `done --commit`, sign-off, the commit and `close-phase.py` read them there, so deleting the returns directory after a phase review no longer turns the next drive step into `no-phase-review-return`. A phase record is read under the name its file would have had, so a sign-off's read set and the triage's settlements keep naming the same answer; a reviewer return file an older plugin filed is still read. Both records are `readOnly` in the schema, and the manifest merge unions `reviewerRecords` by head.
- **A task's gate leaves the affected suites to the phase gate when the task's gate runs its own `tests.add` suite, and the phase gate runs them.** In a phase declaring a gate entry, under a plan recording `meta.phaseGate.derived.spelling`, `run-test-gate.py --task` takes out of such a task's run every suite the affected selection picks (the related listing, the Python import walk, the tree walks, the e2e arms) and leaves a widening to the phase gate too; with no recorded spelling the suites join the task's run as before. What was left is said once per arm (the count, the first paths, the first basis) and listed on the run's record under `deferred` / `deferredWiden`, and the drive's green line names the count and where the list is. The guarantee is kept at sign-off, over the gate as it stands then (a `meta.phaseGate.mode: enforce` sign-off re-derives it): the phase gate's own run reads every suite its tasks' records deferred and runs, as a step of its own, each no entry of it runs - the recorded spelling called bare, or over a path list holding the suite, counts; a `-k` selection, a node id or a linter naming it does not. `audit-task.py signoff --verdict passed` refuses a run that did not run each, and a sign-off with no run behind it (`--no-evidence-reason`, a phase gate of no entry, or `--verdict skipped`, whose summary counts) unless its reason names each deferred suite; a group's carrier run answers for every member. A task whose gate runs no `tests.add` suite is gated as before. A change in what the task gate and the phase gate run, so it is a 4.0.0 entry in `COMPATIBILITY.md`; no config key restores the old selection.
- **A drive that loses its state file mid-wave loses nothing of the wave.** Each member's tree and the base it was cut at are read from `git worktree list` and the marker `task-add` writes in each tree (`_worktrees.marked_trees`, `task_trees`). A tree a redo kept is one whose marker names its kept key. A background gate's launch is a hand-out on disk under `.claude/state/sessions/drive/`, written before the command is printed. The phase lock is the drive's to give back when its lock file carries the note the drive's own acquire wrote, so a lock the operator took by hand survives a drive that only re-entered it, and a drive run from a terminal or CI with no session id gives back the lock it took. What CI left out, and what the cadence counts from, is a mark under the local ref `refs/audit/ci/<phase>`: the commit the last dispatch pushed, that dispatch's moment and the tasks done then, read against the phase's `ci` record. A close made before the cadence was set is no longer counted. The drive's state file no longer holds these facts, and `next` after a lost state file names the same member trees and waits on the gate it launched under the same token. `/audit:status` lists kept trees from git, and the brief's tree and base lines come from the same reading. A redo that dies between keeping the old tree and recording it now cuts the task's tree again beside the kept one, restores the work from its carry ref and offers the redo. Previously it settled from the state it had not yet written.
- **A resume decides from the plan and git, so a deleted `.claude/state` changes nothing it names, and a killed writer's edits are called untrusted.** When the drive hands a task to an executor it writes a stop note on the task (`drive stop: handed out the executor (<agent|session>) for the start of <startedAt> over scope <digest>`) before it prints the brief; that note, not a `dispatched-executor` mark in the state file, is what says an executor was handed the task and under which scope, so the next `next` after a lost state asks `no-executor-return` where it used to dispatch a second executor. A step that waits on a session which wrote nothing, or asks `no-writer-result` or `no-executor-return`, now names the paths the tree changed since the hand-out as untrusted, against the verdict commits git holds for the task, and leaves them where they are. `/audit:status` prints the phase's stop while it is open (an answered one prints nothing) and each in-progress task's stop note under the RESUMABLE line. The note says whether the executor was an Agent or a headless writer session, so a killed session writer's `no-executor-return` stops offering to message an agent it never had: it offers `resume` only when a session of the start recorded a result to send a round to, else `retry|block`. A wait describes the edits as a writer session still running or not started whose changes are not yet filed, and says it once for each start and calling session (a second note on the task is the memory), a tree git cannot list is said so, and a decision names them on every print. A refused stop note stops the dispatch, since a resume could not tell it was made; the journal, where it is on, gains a `task.note` row per hand-out. **Limit:** a run in flight across the upgrade holds only the old `dispatched-executor` mark in its state file and no stop note, and the new drive reads no mark, so the first `next` after the upgrade dispatches the executor once more for that start; finish or `retry` an in-flight task before upgrading.
- **The drive keeps nothing about a task in its state file: what it held per task is derived from the plan and git, or noted on the task's start.** The green and the red a start holds are its newest recorded gate run (`lastRun`), read as standing only while it is of the current start, no `rerun` or `spent` note names it, and no writer record filed after it outdates it - a writer record now names the run it was filed past (`writerClaim.outdatesRun`, null when the drive filed it over that run's own green). The writer's and the reviewer's dispatches are rebuilt from their hand-outs and records on every reading, and what a reading adds is kept on the newest hand-out; the reviewer's dispatch is the stop note it was handed out under, naming the writer round it reviews. A human's answer or a once-only notice - a high-risk confirm, an accepted scope change, an undeclared-change answer, a screenshot follow-up, a commit refusal and its override, an integration refusal, a review answer asked, a retry's reason - is a `drive mark:` note on the task's current start, written through `audit-task.py note`, and `audit-lookup.py brief` reads the retry reason from there. A redo's recut path is read off the trees it keeps, the re-binding a recut owes and a phase review's hand-back are notes on the task as well, and a commit override is spent by the commit it was given for. The base mark of a red's base run is kept on the start's base launch file beside its gate launch file. A note the drive could not write is a stop that names it, never a different decision; a note's value is spelled so the save's path scrub leaves it as written, and one that does not read back is an error naming the mark. A scope change whose gate run recorded no declared-work digest over the list as it stands is a stop saying so, instead of a gate run on every `next`. Deleting the drive's state (`.claude/state`) between two `next` calls no longer repeats a dispatch or an ask for a task; what the drive holds of the phase itself is recorded on the phase in the plan, and no per-phase state file is kept at all.
- **A lost drive state file no longer changes how a wave or a sign-off goes on: what the drive holds of the phase between two `next` calls is recorded on the phase, beside its stop.** The wave in flight, the count of waves opened and what sign-off holds - the head the phase review was dispatched at, the head whose findings the plan records, the green phase gate a later step may reuse, the lint probe's word, the summary and every answer a human gave at sign-off - are written to the phase's `drive` record in the plan (`wave`, `waves`, `signOff`), and the verdict spends the sign-off part, keeping only what the landing reads. The review rounds, a finding's validation verdict, the notes the sort makes from it and the round cap's note are derived where they are read, from the filed returns, the validation pass's hand-out and the task's own notes. The reviewer answers a human accepted are on the phase's sign-off record too (`signOff.answersAccepted`), read from the plan by the sign-off verb and `close-phase.py`, and the sign-off verb's refusal while a reviewer answer waits reads the head the phase review was dispatched at from the plan; no per-phase state file is written or read.
- **CI sweeps every suite on Python 3.8, the oldest interpreter the plugin publishes support for, as well as on 3.12.** A Linux `floor` leg of the `selftests` matrix runs `verify.sh --only selftests-floor`, `tools/gate-parity.py` fails the build when that cell's interpreter is not the one `vermin -t=` pins, and the README's requirement sentence says which interpreters are exercised. Before this, a behavioural difference between interpreters - argparse before 3.12 refusing a positional after an option, which broke every `submit` - was invisible to a CI that ran 3.12 only and to vermin, which reads syntax and the stdlib surface.
- **Without `executor.writerModel` every writer runs as a headless session on its task's own model, and every run that writes needs `executor.writerBudgetUsd`.** A task's `model` alias resolves through one shipped, dated table (`_config_rules.MODEL_TABLE`, `MODEL_TABLE_DATE`), and every session dispatch prints the model's basis beside it - the alias and the table's date, or `executor.writerModel` when that key is set, which still applies to every task. A task model the table lacks, and a config naming no `executor.writerBudgetUsd`, each stop the drive before the task starts, naming the alias or the key; the budget refusal recommends an amount and names the measured sessions it rests on, and there is no default. A phase's `review.model` resolves through the same table rather than being dropped for the writer's model when it is an alias. `executor.driveWithoutModel` now takes effect on every config, and the prompt hook passes an unreadable config on, saying so. `/audit:init` asks for the budget. This is a 4.0.0 change: `COMPATIBILITY.md` section 2 states all three.
- **The repository's own tooling no longer names the executor agent.** `tools/measure-context.py --gate` measures the reviewer alone (its pipeline has no executor row and `AGENT_CEILINGS` holds one agent), `tools/lints/_refs.py` drops `return_shape_drift()` and reads the red-first vocabulary and the runner list from the reviewer's brief, the schema and `reference/execute-task.md` only, and the demo ledger generator and the usage benchmark fixture write task rows with no `agentType`, as a writer session records them. The docstring examples in `usage_ledger.py` and `_policy.py` name the reviewer. `tests/test__refs.py` holds `tools/`, `scripts/usage/` and `_policy.py` free of the removed agent's name by `git grep`.
- **The reference documents, the README and the guides describe only the writer session.** `reference/execute-task.md`, `reference/phase-signoff.md`, `reference/verbs-in-full.md`, `reference/orchestrator.md`, `README.md`, `PLUGIN-BUILD-GUIDE.md` and `SECURITY.md` no longer describe an executor Agent, the executor brief, `drive-phase.py submit` or `executor.writerModel` as the condition for a headless writer: the writer is always a session, on the task's own model when `executor.writerModel` is unset. `audit-task.py file-return` and `done --from-return` are described as the drive's steps, which is what they are. `tests/test__refs.py` (`ed1`-`ed4`) holds `reference/` and the README free of those descriptions.
- **The drive tells each session where its plan lives and what it is for.** Every writer and reviewer session the drive dispatches is given `--project` (the drive's project, for a wave member too) and `--purpose` (`writer`, `task-review`, `phase-review` or `validation`), so its journal row lands in that project's journal and says what the session was for.
- The handbook's section "What the trail records" describes the 4.0.0 trail: the row
  kinds, what each actor kind proves, how cost is totalled per session, task and phase,
  which session output stays local, what each `journal.enabled` setting records, and how
  a missing row is reported.
- **An Edit of the plan or the config is in the trail again under the default.** With
  `journal.enabled` unset, the `journal-writes` hook now appends a light `manifest.edit` or
  `config.edit` row for each edit-tool write — who made it and the state it left, with no
  field diff and no pre-image of the plan — and records `bash.unsandboxed` runs as a digest.
  `true` keeps the full diff with pre-images; `false` still records nothing.
- **A task whose own red-first did not come back `proved` gets its own reviewer before it closes, under every `review.perTask` key.** Could-not-prove, not-attempted, failed or no proof at all: nothing else read that task's diff against its text, so `reviewer_due` now dispatches the per-task reviewer for it under `phase` too, where before only the phase review at sign-off read it. Under `phase` the review is additive - the close still records `deferred` and the phase review still answers every task - and a filed review is read under every key, so it is not dispatched a second time. A fix task under `phase` whose own review was filed names that review in its close basis instead of calling its diff unreviewed. A dispatch's hand-out note now carries the timing stages its step queued, so a background gate's wait read just before a reviewer is handed out is no longer dropped.
- **The phase brief and the key reference for `review.perTask` no longer say that `phase` means a task goes without a review of its own.** The step driver gives a task whose red-first proof did not come back `proved` one under every value, so the phase brief now says what the key does decide: the phase review still owes each listed task its three answers, and a per-task review, where one ran, does not answer for it.
- **The settings help, the config schema and the reference documents state what `review.perTask: phase` does now.** A task whose red-first did not come back `proved` is reviewed on its own before it closes, and the phase review still answers every task at sign-off. Documentation only.
- **The derivation of the command that runs a task's added suites has its own module.** It moved, unchanged, from `audit-lookup.py` to `_suite_command.py`, below the entry points, so another of them can read the same functions; the writer's prompt is composed from it. The unused `audit-lookup.red_command` wrapper is removed; `_filed_returns.red_command` stays the one reader.
- **The task reviewer is asked first what the diff left unchanged.** The task reviewer's brief now opens, before the intent question and the test and gate records, with the backticked identifiers and paths the task text spells, split into those the diff's added or removed lines mention (or whose file it changes or adds) and those they do not. Each unchanged one has to be answered, and makes the intent answer `diverges` unless the text says to keep it or the reviewer cites the lines that reach it without spelling it. The same section asks which existing contracts sit on the changed path and whether the diff keeps each. A text spelling no name, and a diff that could not be read, are each said.
A task reviewer session now starts without the operator's MCP servers and without the skill and slash-command listing it never uses, and a phase review or a validation session starts without the MCP servers while keeping the Skill tool its review skill needs. `run-agent-session.py` picks the flags from one table keyed by the session's purpose, reads an absent `--purpose` off the role the way the journal row does, and refuses a purpose the table does not hold; the writer's argv is unchanged.
- **A start with a writer session holds as its verdict only a gate run the drive measured.** The newest recorded run used to be read as the start's green or red whoever recorded it, so a recorder run a writer made, or a row written onto the task, skipped the drive's gate. The drive's own inline runs now name what they recorded through the recorder's receipt, as a background run already did, because the default summary line can clip the record line away.
- **A writer session no longer starts with the MCP servers of the operator's own setup and account.** It is run with `--strict-mcp-config`, so the mail, calendar and deployment connectors a writer has no use for, and their instructions, are not in every request's context; its skills and the Skill tool are unchanged. The new key `executor.sessionMcp` says what a writer does start with: absent, no server; a list of project-relative paths to MCP config JSON files, those servers only (the drive passes them as `--mcp-config`, and a path that leaves the project or a file that is not there stops the task before it starts); or the word `inherit`, the old behaviour. The project's own `.mcp.json` is not passed unless it is named in the key, because Claude Code asks for approval before starting a project's servers and handing the file over would skip that. A reviewer still gets no server whatever the key says. A project whose writers relied on an operator server must now name it, or set `inherit`; a token comparison between a writer and a plain session, whose session keeps the operator's servers, differs by this on purpose.
- **The drive reads a writer's answer before it launches the task gate.** A writer round whose last message holds no readable JSON answer, or leaves an acceptance clause unanswered, is now resumed (or asked) before the gate runs, instead of after a full gate run over a tree the resumed round was about to replace - which then ran the gate a second time. The gate runs once, after an answer that reads; the decisions, their words and their answers are unchanged, and a resume that changes the tree is still gated, since a resume spends the start's newest run and the resumed round's tree is measured before anything is filed. The answer is read once more at the filing, over the tree being filed.
- **Under `auto`, a writer task's red-first proof can run beside its task gate instead of ahead of it, and no proof is made again over a tree a held proof already covers.** The proof works in its own throwaway tree at HEAD and the gate in the task's tree, so the step after a writer round launches the gate with the proof as a second `run:` line (the new `drive-phase.py prove-beside` verb). A proof made there makes its own fix leg, so the filing never has to make that leg after the gate; on the serial schedule the proof makes that leg up front when the task's gate holds no step of the proof's command in any shape the binding reads, so it is not made after the gate either - that fix leg was the proof the measured runs made after a green gate that had changed nothing. What only the gate's run can show - a step that repeated another run's measurement, say - still leaves the leg to be made after it. A held `could-not-prove` that recorded the test files' digest (and the implementation's, when it made its own fix leg) now covers a tree that has not moved, as `proved` always did; one that recorded neither is proved again. When the proof does not hold - or its child ends without an outcome - `auto` tears the gate's run down, the gate's launch is spent, and a run that ended first and recorded is marked spent on the start, so it never stands as the task's verdict. A `next` over a proof child still running waits on it, and a proof whose child never started is made in the step without spending the gate's launch. A refusal asks the same `red-refused` / `red-refused-writer` decision as today. Every verdict and decision word is unchanged. To keep the two from oversubscribing the cores, the proof goes beside the gate only off CI, into the two cores the selftest sweep leaves idle, and never when the proof's command, or one of the gate's commands other than the sweep, is a runner known to start a worker pool (pytest-xdist, jest or vitest without their one-process flag, and the others `PLUGIN-BUILD-GUIDE.md` lists). The gate launched beside a proof is passed `run-test-gate.py --share-cores`, so it sets no unattended mark and the sweep keeps those two cores idle rather than taking every core; a gate launched with no proof beside it keeps the mark. A proof that runs the selftest sweep goes beside the gate capped at one job (`--jobs 1`) when every suite it names has no `STAGES` table; a sweep naming a staged suite stays ahead of the gate, because the red-first helper only narrows a sweep to the new cases' blocks when it names suites alone, and the step says so. A proof the cap put at one job that ends `could-not-prove` is not held: the next step makes it at the command's own width, so the cap can cost time but never the verdict. Wave members keep the proof ahead of the gate. A command of a shape nothing recognises is taken as one process per leg, which nothing measures. Under `next` the proof stays ahead of the gate. `PLUGIN-BUILD-GUIDE.md` states the new order.
- A task's gate reach is now kept beside its affected selection, under the same content key: the
  tree's content digest with the recorder's paths left out, the plan's meta, the bytes of the code
  that makes the answer, and the entries, suites, declared files and path-scoped spelling the reach
  reads. A drive's read-back over the content its launch measured - one that measures an entry
  naming the plan included - reads both back and runs no listing; any file with other bytes asks
  again. The kept-answer store holds twice as many entries, since each task run now keeps two.
- A gate the drive runs unattended now says so: `run-test-gate.py` sets
  `AUDIT_GATE_UNATTENDED=true` for a run passed `--launch` or `--receipt`, and a project's own
  runner may read it to take every core. It is not `CI=true`. A run also passed `--share-cores`
  sets nothing: the drive passes that flag to a task gate it launches with a red-first proof
  beside it, so the proof keeps the cores the runner leaves idle. This repository's sweep reads
  the mark for its job count alone.
- The driven writer is now told which gate commands the drive runs after its session, and asked
  not to run them. A staged suite whose `tests.add` entries name their blocks is handed with
  `--stage <block>` rather than whole, for the writer's own check; red-first still runs the suite.
- **Under `auto`, a task reviewer that red-first makes due now runs beside the task gate instead of after it, and a review that sends the task back costs one gate rather than two.** When the held red-first proof is anything but `proved`, or a send-back owes the review again, the writer's return is filed before the gate (the reviewer's brief carries it), and one `dispatch-gate` step launches the gate with the reviewer's session as its second `run:` line (the new `drive-phase.py review-beside` verb). If that review sends the task back, `auto` stops the gate's run. The run ends with no verdict, is never read back as the task's evidence, and leaves a `gate.stopped` journal row with the run's id and the reason; the task then goes back to its writer, and the fix round is gated once, with its re-review beside it. A clean review stops nothing: the task waits for the gate. A red gate decides as it did, whichever finished first, and so does a reviewer that left no return, which is asked about only after the gate's verdict. A red-first proof that itself runs beside the gate starts the review the same way once it is held. The brief of a reviewer beside the gate says the gate is measuring the tree it reads and is deliberately not an input, and prints no earlier run; the reviewer's rules no longer count that run's absence as a reason for `cannot-tell`. Every verdict and decision word is unchanged. Wave members, a proof whose fix leg is the gate's, and every step under `next` keep the gate first and the reviewer after it. `PLUGIN-BUILD-GUIDE.md` and `reference/execute-task.md` state the new order.
- **A red-first proof whose suite is a staged one now runs beside a narrow task gate, cut to the blocks holding the task's new cases, instead of ahead of it.** The drive used to read such a proof as a sweep over a pool of workers and keep it ahead of the gate, while the red-first helper then ran only the blocks holding the new cases, one process per suite - the shape the drive already lets a fix leg run beside the gate in. The drive now asks the helper's own reading of what it will run (`_suite_command.narrow_command`, which `stamp-verification.py` now imports rather than holding a copy), over the same inputs the helper reads: the tree it is handed, where the project sits under its checkout, and each declared test directory as the files git lists in it. When that is a cut to blocks, the proof goes beside the gate; a staged suite the helper would run whole - a new case outside every block, say - stays ahead of the gate, and the step says why, with the helper's own reason. A writer round already filed no longer sends its fix leg beside a later gate of the same round, so an integration re-gate of that round runs one gate. Every verdict is unchanged.
- **The start check owes a file that parses a declared module.** A Python file with one function that holds the module's full path as a string literal and parses source in it (`ast.walk`, or a call whose name ends in `parse`) is a reader of the new kind `parses`, so `start` asks for it to be declared or waived: such a suite asserts on the module's structure while quoting none of its lines.
- **A red CI run now opens one phase-level record instead of filing a high bug.** `full-gate.py --ci-run` used to file one `high` bug per red run, and an open high bug fails every task gate, so the tasks fixing the red could not pass their own gates while each further red run added another bug. A red run now opens, or updates, the phase's `ci.red` record - the head, the run, the conclusion and the failing jobs with their failing steps - and a green run closes it. No status gate reads `ci.red`; the drive holds sign-off and landing while it is open, and the release guard refuses a release while any phase holds one open. `--ci-job` and the `full-gate.py --ci-run` reporter remain only for a plan that still holds a bug an earlier release filed. `reference/config.md`, `/audit:status`, the README and the `bug-add` refusals say so.
- **A task's gate entry runs what it names, whether the plugin derived it or you declared it.** The suites a task adds are handed to the command that runs them: the sweep gets only the suites it sweeps, a `.test.mjs` goes to a vitest entry built from `meta.buildCommands.vitest`, and a path no command of the plan runs (a document, a fixture, a stylesheet) goes to none, with the basis naming each one left out and why. `/audit:task add`, `add --from-file` and `scope` also refuse, before writing anything, a gate entry that hands the sweep a path it does not run or runs a suite of the sweep as a program without `--selftest`, and the refusal names the entry, the path and the spelling that would run it. A project with no sweep is asked neither.
- **A gate that runs on the phase checkout now waits for `executor.worktreeSetup` to have run there.** `/audit:worktree add` copies the `.worktreeinclude` files and runs the setup in the checkout it makes, as `task-add` does for a task tree, and records the outcome in that checkout's git directory. The new `phase-setup` verb runs it in a checkout that already exists (one made by hand, or before the setup was declared) whenever that record is absent, names another command or records a failure. The drive asks it before the re-gate after an integration and before the phase gate at sign-off. A setup that fails or times out exits 6, could-not-run: the gate is not run, so a missing install is no longer read as the task's red. With no setup declared nothing runs.

### Removed
- **The step driver keeps no state file: `.claude/state/drive/<phase>.json` is neither written nor read, and a task's start snapshot no longer lives under `.claude/state`.** No decision `drive-phase.py next` makes reads a per-phase state file or a per-task start record any more. On the Agent executor route, with each executor's and reviewer's return filed before the deletion, deleting the whole `.claude/state` between two `next` calls changes no outcome. That does not hold for a session-runner writer or reviewer that is out when the directory goes: its records and hand-outs under `.claude/state/sessions/drive/` go with it, and the drive's working files - a signal's explanation, a redo's held patch, a base run's progress record - are still written and read under `.claude/state/drive/`. What `/audit:task start` records of the tree's dirty paths - the record that tells a commit its own change from older dirt - is now written by the same write that starts the task. The task carries only a marker (`startSnapshot`): the attempt, the moment, a count of the dirty paths and the random name of the record. The plan is committed and pushed, so it names no file and holds nothing computed from a file's bytes. The record itself - each dirty path with a digest of its bytes - is kept in this clone, under `git rev-parse --git-path audit-start-records`, which git never commits. A clone that does not hold it - a fresh one, another machine - dates each change by its mtime and says that the start's record is missing there. It used to be a file under `.claude/state/attempts/`, which a deleted state directory took with it. A state file or a start record an earlier version left under `.claude/state` is ignored, never read as a fact. A session's prompt is its log: a resume prompt beside a session record no longer decides that record's round.
- **Removed (4.0.0):** `audit-lookup.py brief --role executor` (exits 2, naming the writer prompt). `audit-task.py file-return` and `done --from-return` stay: the drive files every writer's claim and closes every task through them.
- **Removed (4.0.0):** the `audit:audit-executor` agent. A task's writer is a headless session with no agent definition, so `agents/audit-executor.md` is deleted; a `policy` rule naming `audit:audit-executor` matches no call from 4.0.0 on. The commands (`/audit:next`, `/audit:run`, `/audit:phase`, `/audit:review`, `/audit:resume`) describe only a session's `run:` line and no longer list `Agent` in `allowed-tools`, and `audit-reviewer`'s description no longer says it is dispatched as an Agent.
- **The drive no longer dispatches an Agent at any step, and `drive-phase.py submit` is gone.** Every writer, per-task reviewer, phase reviewer and wave member is a `run-agent-session.py` session, printed as a `run:` line; a config whose policy still names the old executor agent gets a session too. No agent files a return any more: the drive reads a session's last message itself, so the `submit` subcommand, the hand-back lines it printed and the `resume` that asked an executor Agent to run its submit block are removed.
- **A writer session is no longer handed the gate's commands.** A writer the drive dispatches is given the suites its task adds and runs those, where its prompt used to list the gate's commands. The drive measures the gate once, after the session, and that measurement is the one the task is judged on.

### Fixed
- **The drive no longer charges a task with a red that its own record writes caused.** The base run, the time record and the start the drive writes into the plan sit uncommitted in the tree a task gate reads, so a project check that reads the plan could go red on them alone; the red was then read against a base that did not hold those writes and charged to the task, which blocked it for a human. A base run (`run-test-gate.py --base-of`) now lays the recorder's own paths (the plan, its shards, the journal and the filed returns) over its tree from the tree the red ran in (`--recorder-from`, the project when not given), and still reads as its commit's clean tree, its dirty basis counting those writes. A recorder path the red's task declares in its own `files` is not laid: an edit the task made there is its work, so that path keeps the base commit's content - and a recorder write inside it is then read as the task's. Only a base that carried the writes the red's tree held can charge a suite to the task: one measured for that red, or any base when the red's tree held no recorder write, which the run's record now keeps. Against any other base, a suite it would charge to the task reads not comparable (`not-knowable`), the reading keeps which suites that rule moved, a kept base answers no such red, and the drive measures the base for that red - and only for that one: a `not-knowable` of any other cause is not measured again. A red the recorder's writes alone cause then reads as red at base too (`gate-red-base`). A red the task's work causes beside it is still the task's when it fails a case the recorder's writes leave passing; one failing the same case is read as red at base, since the reading compares failing cases and that case fails at base too. The cost is one more base measurement for each red that a kept base would have charged to the task.
- **The executor brief reads the runner spelling the plan records, so a suite is named as a command instead of "no command known".** A plan that records how its runner takes suite paths (`meta.phaseGate.derived.spelling`, with its `{paths}` slot) now makes the bare gate runner one the brief knows takes a suite of any kind, so the task's suite is handed to it as a command of its own; a plan that records no spelling still gets the sentence naming why no command is known.
- **Two test cases that failed only on Windows now hold there; the gate's narrowing was never cut.** The re-gate case that runs a one-suite red beside the rest recorded a path missing its first character, because its fake runner logged every call by appending to one shared file, and the red-first stage and the gate step it runs beside log at the same time: on Windows an append is a seek to the end and then a write, so the shorter record overwrote the head of the longer. Each call is now logged in a file of its own, and a new case checks that a step narrowed under a Windows-shaped command (a quoted interpreter path, forward or back slashes) keeps every remaining path whole. The proof-stage timing case measured less than its helper's wait because Windows' monotonic clock moves in coarse ticks; the helper now waits on that same clock, so the drive's measure is at least the wait, and the upper bound is unchanged.
- **An interrupted red-first proof no longer stores its torn-down baseline as a finished leg.** A SIGINT, SIGTERM or error on the proof's main thread tears down the baseline running beside the task leg; that run's exit came back with no problem, so the leg store kept it, and every later proof at that HEAD replayed a red baseline and could not prove until HEAD moved. A torn-down run now ends with no exit code and a problem saying it was stopped, so it is never kept. A leg is also keyed on the commit its throwaway checked out rather than the HEAD read before the throwaway existed, so a HEAD that moves in between keeps nothing; and the fix leg is always run and never kept, because its linked dependencies are keyed by their plan, not their contents, and a replayed pass of it over an upgraded dependency would turn a red into `proved`.
- **A task's re-gate runs last round's red suites beside the gate only where the two cannot share state.** The red-first stage ran beside the gate's steps in the same working tree on every re-gate, so a gate step that keeps the stage's suites - the bare spelling, or a path list holding only them - ran the same suite twice at once, and any runner keeping state in the tree (a test database, a coverage file, a fixed port, a cache directory) could collide with itself and fail the gate on a spurious red. The stage now runs beside the gate only when no remaining gate step keeps its suites and the red run recorded the selftest sweep's own summary for them - read off the evidence ledger, not off the command's path - since the sweep runs each suite in scratch directories of its own; everywhere else it runs ahead of the gate as it did before, and a red there starts none of the gate's steps. `run-test-gate.py` prints which of the two it chose and why. The limit is documented: another runner printing the sweep's summary line would be trusted to isolate its children too.
- **A writer's red-first proof whose fix run is left to the task gate is filed only over a gate run that still holds for the tree being filed.** The helper runs for minutes after the green gate, and an implementation file edited in that window was neither drift of the proof (it read no implementation) nor a reason to measure the gate again, so the return could be filed with `redFirst.fixLegRunId` naming a run over the old implementation. At the filing the drive now asks whether the held run still answers the gate as it resolves now, and whether the task's declared files match the digest that run recorded of them - the same comparison the commit makes. A run that does not hold is measured again before anything is bound, and a red re-gate files nothing.
- **A green task gate the drive repeated now stands for the fix leg it was left.** On the writer path the drive leaves the task gate to a background run and then asks the gate itself, which repeats that run's verdict instead of measuring again; the green it holds is that repeat. The drive read the fix leg's evidence off the repeat - steps it copied, and no coverage or HEAD of its own - so no such gate ever bound, and the proof's fix leg was run again every time. The drive now follows a repeat to the run that measured the verdict and reads the steps, the coverage and the HEAD from that run. Both runs must be green, that run's HEAD must be the one the proof was made at, and the bound `fixLegRunId` is that run's id, with the basis naming both runs. A repeat whose source run is no longer recorded, a source that did not pass, a source measured at another HEAD, or a step a part-reused run copied, still has the helper make the fix leg, and the reason is stated.
- **A task's own test file keeps its case count when a full sweep prints more files than a row keeps.** The record cut a sweep's per-file counts at the row's bound after sorting by path, so a task's test file usually sorted past it and the drive refused the step as having printed no count. A task-scope run now names the task's declared test files and those lead the list, so the cut falls on the other files; the paths are compared with backslashes read as `/` and a leading `./` dropped.
- **A stop signal during a red-first proof no longer leaves a run of the command alive.** The signal's exception is raised on the main thread between any two bytecodes, so one landing while the task's run was being started - inside the process start, after the fork, or on its return - left that run held by nothing, in a session of its own, still running after the helper exited. Every run is now started from a thread of its own into a holder the stop reads under a lock, so the stop either cancels the start or waits for it and tears the run down.
- **A task commit under a slow `pre-commit` hook now runs under a time limit the caller carries, and a hook that overruns it is stopped whole.** `git commit` used to share the one fixed limit of every git read and was killed alone: the hook it had started kept running, and a git killed uncatchably left `.git/index.lock` behind. The commit now runs in a process group of its own under `commit-task-work.py --commit-timeout SECONDS` (or the built-in limit when none is given), and an overrun kills the whole group. The refusal then says what state the repository is in: HEAD unmoved with the index put back, or HEAD already moved because a hook after the commit was what ran long (the commit exists and the index is left alone), and an `index.lock` still present is named by its path and not removed.
- **A red run's step times are read against the run that timed each step itself, `meta.ado.stateMap.task` accepts `held`, and `hold` refuses a blocked task.** A repeated run copies a step from an earlier one with no time of its own, so after a green run, a repeated green run and a red one the step-time reading used to find nothing to compare and say `no-basis`; each step is now read against the newest earlier run of the same subject that timed that step, and the reading's basis names the run per step. The slow-step line rounds its ratio up to one decimal, so a step named for taking more than twice its last time no longer prints `2.0x`. The plan schema's task `stateMap` took no `held` key although the reference says it may name one; it now does, on the task side only. `/audit:task hold` on a blocked task is refused, naming `unblock`: it used to overwrite the block's reason, and `release` then returned the task to `pending` with the block cleared and no `unblock` on record.
- **A writer or reviewer session's prompt no longer arms what the owner's words arm.** That session's prompt is its brief, which the plan and the model wrote, but its payload names no agent, so `_config.owner_prompt` read it as the owner's: a task description carrying `#no-plan` armed the plan-first bypass, `#approve-high-risk` armed the standing high-risk approval, `#release-with-bugs` armed the release bypass, and the prompt hook parsed a verb out of it. `owner_prompt` now answers nothing when the runner's writer-session mark is set, and every keyword reader goes through it. The sweep also drops that mark from what a suite inherits, so a sweep run from inside a writer session no longer turns the hooks' orchestrator cases red.
- **`drive-phase.py next` no longer exits like a failure when the plan's index lock is held by a live run.** That step tells the model to wait and run `next` again, yet it exited 1, the code of a stop, so Claude Code showed it as a failed tool call and ran no PostToolUse hook after it. It is now a wait and exits 0, like every other step the drive goes on from; under `--outcome-exit` it exits with the code of a wait.
- **A refused task commit is a decision the drive stops at, not a stop that `next` retries.** When `commit-task-work.py` refuses a task's commit - on the plain route or the writer's - the drive now prints `decide commit-refused`, offering `rerun` (ask the commit once more), `override` (commit over a refused gate verdict, with `--reason` carried to `--override-verdict` and so into the commit's `Audit-Override` trailer) and `block` (stop the task with the reason), and does not run the same commit again until one is answered. It used to relay the refusal as a stop, and the next `next` asked the identical commit of the identical tree.
- **`commit-refused` offers `override` only when the refusal is the gate verdict's.** `commit-task-work.py` reads `--override-verdict` at its verdict check alone, after every other check, so a reason given for a refusal from an earlier one (an undeclared path, missing close evidence) waited to override a verdict nobody had seen. The drive now asks the verb which check refused and offers `rerun|block` for any refusal that carries no refused verdict, and refuses `--answer override` there. The reason also reaches the verb as one argument, `--override-verdict=<reason>`, so one that starts with a dash is not read as a flag.
- **A parked decision whose record lost a machine path is measured again, never answered.** With the drive's state file gone, `--answer` reads the decision from the phase, where a value standing on a path outside the checkout is written as `<outside-repo>`. A decision carrying that marker in any value is now set aside and measured again; before, one such as a refused red-first proof was still offered `resume`, and the writer session was sent the scrubbed lines.
- **The drive no longer prints a decision it kept from an earlier call; every `next` works the decision out again, and an answer is applied only to the decision it was given to.** A decision used to be stored in the drive's state and printed again while a per-decision check said it still applied, so a check that missed a change printed a stale question: a scope-gap kept repeating after `audit-task.py scope <id> --gate-drop vitest` had removed the gap. Now each `next` runs from the plan, git and the records as they are and prints the decision it comes to. The phase's `drive.stop` record stays as history and is what `--explain` shows when the last signal kept no text for the subject. An `--answer` is applied only when the drive comes to the same decision again (same decision, same task, same start; for the phase gate's coverage question, the same gate run). Otherwise it is not applied, and one line says so, naming the answer and the decision it was given to. A wave member's decision is worked out again on every walk instead of being kept in the state file, and the member an answer names is stepped first, before any other member is sent anything. Decisions that an act raises once are now worked out from what that act recorded: a red gate from the run it stands on (spent once the gate, the tree or the member's base has moved), commit-refused from the verb's refusal kept for the start (until a green gate is measured again on that start), review-answer from the close that asked it until `continue` answers it, and sign-off's later steps from the triage's `sign-off` kept for the head it was given at. Changed behaviour: an answer to a decision that no longer comes out used to be refused (exit 2) in some cases. It is now reported as not applied, and the drive goes on (exit 0). A sign-off decision whose phase gained a runnable task is no longer kept in waiting: the task runs, and the decision is asked again once it is closed.
- **A `rerun` answered on one wave member measures a sibling red on the same step again before anything else happens to it, and an integration the phase tree refused is not tried again on every `next`.** When two wave members were red on the same step and `rerun` was answered on one, the sibling's gate was treated as green: its red work was integrated into the phase tree, its commit was attempted and refused, and the next question offered `override` over work nobody had measured. The sibling is now measured again with `--no-reuse` in the same `next`, so nothing of it is integrated or committed while it is red. A commit refusal recorded before a green gate measured later on the same start no longer stands: the close asks for the commit again. A member whose integration the phase tree refused used to run the integration again, and journal another `task.integration.refused` row, on every `next`. Now the refusal is kept with the facts it was read over: the phase tree's and the member tree's HEAD and content, the member's base and its declared files. The decision is worked out from that record, and the integration runs again only once one of those facts has changed.
- **A lost drive state file no longer dispatches a writer or reviewer session twice.** With `executor.writerModel` set, a session reaches the task's `sessions` only when a step reads its outcome, and the drive rebuilt a lost `.claude/state/drive/<phase>.json` from that list alone, with its dispatch counter back at zero: a reviewer still running was dispatched a second time onto the same record, a reviewer that had finished had a new dispatch printed onto the record holding its outcome - which was then read as the new one's result - and a writer that had finished was dispatched again in the same tree. Each dispatch now leaves a hand-out beside its record, `<record>.dispatch.json` under `.claude/state/sessions/drive/`, written before its command is printed, and a lost state file is rebuilt for the writer and the reviewer from every hand-out and record of the current start and from the task: a finished outcome no step had read is read and the drive goes on, a dispatch whose record holds no outcome is waited on by that record with its command printed again, the counter goes on past the highest dispatch found, and the reviewer's redispatch cap is read back from its records rather than reset. Whether a session with no outcome yet is running, was never started, or died before writing is not on disk, so the drive waits in all three cases, as it does with its state intact.
- **A task commit's co-author trailer names the model the task's writer session ran on, and the task's cost is read off its sessions.** The trailer was read from the usage ledger, which keeps hours, so an earlier start of the same task inside the start's hour could be read as the current one, and a drive's writer session, which is not an Agent, left no row to read at all. `commit-task-work.py` now reads the writer sessions on the task's record whose start is the task's current start, and only when none of them carries a model does it fall back to the ledger, saying on a `degraded:` line that the ledger named it. The usage ledger gains `session_cost`, which sums, over the distinct sessions of a start, the cost each session's last entry recorded (a resumed session's recorded cost is cumulative, so it is counted once, not once per resume), and reports the cost as unknown, with the sessions whose last entry carries none, when any has none - never as the sum of the rest, and never as zero.
- **`/audit:usage --by task` and its TOP TASKS table show the cost a task's sessions recorded.** Under the table, a `session-record cost` block lists each task whose current start carries session records with the sum of what its sessions last recorded and the basis of that sum, under a heading that says it covers the whole start and not the window, beside the table's token-priced figure; a task with a session that recorded no cost shows `unknown` and which session, never the sum of the rest. A task with no session record keeps the ledger's reading alone, and `--no-cost` drops the block.
- **A resumed session's cost is counted once, as the last total it recorded.** After `--resume` the runner's `total_cost_usd` is the whole session's so far, and the drive writes one entry per outcome with the same `sessionId`, so a writer at 1.00 resumed once to 1.50 cumulative read as 2.50 when `usage_ledger.session_cost` summed every entry. It now takes, per `sessionId` within the start, the cost of the session's last entry (highest `seq`, then `round`) and sums across the distinct sessions; an entry with no `sessionId` is a session of its own, and a session whose last entry recorded no cost still makes the task's cost unknown, with the basis, while an earlier entry without one is superseded by a later total. The basis sentence says the figure is per-session cumulative. The `session-record cost` heading of `/audit:usage` now says the figure covers the whole start and not the window, since `--since` and the filters never reached it.
- **A landing ends with the checkout on the parent and no landing record left uncommitted, or says plainly why not.** A landing run from a checkout holding uncommitted work fast-forwarded the parent and printed `landed` while HEAD stayed on the merged branch (the next phase then refused to start), and the stamp of a landing that could not be committed stayed in the working copy for every later landing to step around. Once a landing has finished, `close-phase.py` now asks the repository: the checkout that ran it is switched to the parent when that moves no file (HEAD already at the parent's commit) or when it holds no uncommitted work, and the branch deletion that switch frees is carried out; an earlier landing's stamp is committed by its own audit-state commit beside this one's, behind the same guard that refuses to carry another session's changes. A checkout that cannot be switched safely, or a stamp - this phase's own as much as an earlier one's - that shares a file with a change no landing wrote, prints `landing NOT settled` with the reason and exits 1, so the drive stops with it instead of reporting the phase landed; a stamp left for another tree to commit is that tree's own work and is said, not refused. The journal rows an earlier landing wrote about its own phase are committed with its stamp, whoever appended them. A re-run over an already-contained branch from a checkout standing on it, with the parent moved on and uncommitted work in the checkout, now exits 1 too: the switch would carry that work onto a commit it never saw. A checkout holding uncommitted work used to be left on the branch with a hand-over; it is now switched.
- **A red gate after the review stays a decision that can be answered, and a commit refused over a review of another record offers `retry`.** Once the reviewer had filed and the gate's stored green moved, the drive measured the gate once, printed `gate-red-writer`, and never read that red again: the next `next` went on to the high-risk question, `--answer resume` was "not applied", and the close ended at `commit-refused` on the lost verdict. The gate step now runs past a filed review whenever a red of the start still stands, so the decision is computed again on every `next`. A writer that is resumed after the review files its work as a new record, and the commit then refuses the review as being of the earlier round; `commit-refused` offered only `rerun|block` there, and `rerun` repeats that refusal. It now also offers `retry` (start the task again, spending an attempt) when the reviewer return is of another record than the writer's the task holds, read from the same check the commit verb makes and recorded with the refusal; every other refusal still offers what it did.
- **`next` after a landing that stopped unsettled asks the landing again.** A landing that ended `landing NOT settled` had already written its `mergedAt` stamp, so the next `next` read the phase as landed and never ran `close-phase.py` again - the unsettled checkout or stamp was raised once and then forgotten. When the plan records a phase as landed but its branch still stands (or git would not say), the checkout is not on the parent, or the stamp is in the working copy and not in HEAD (read in the phase's own shard first in a sharded plan), the drive runs the landing again and a refusal stops it with the verb's own words, on every `next` until the landing answers settled; a phase that is settled is not asked.
- **A red gate measured before a newer writer round is no longer offered as the verdict on that round.** After the task gate went red and the executor filed another round over a fixed tree, the next `next` read the earlier red back from the ledger and asked retry, rerun or block, so a human had to answer `rerun` by hand; a green over a moved tree was already measured again without asking. A stored red now stands only for the writer's claim record it was taken beside and the declared files' bytes its run read: a newer round, or a declared file edited after the run, spends it and the next call runs the gate again with no answer asked. A red over the same record and the same bytes is still asked again from the ledger, with no gate run.
- **Past a filed reviewer, a gate with no green held is measured, and `rerun` on a commit refused over the gate verdict measures it.** Once the reviewer had filed, the drive went on to the close whenever no green and no standing red were held for the start - so after a red was spent by a newer writer round or an edit to a declared file, the gate was skipped, the drive printed that the red was "measured again" with no run, and the commit was refused over that same red; `--answer rerun` then asked the same commit again, forever, and after a hand edit the only ways out were committing over the red or blocking the task. With no green held, the step now runs the gate step before the reviewer and past one alike: a red that still stands is asked again from the ledger with no run, and a spent one is measured once, the green it marks then holding. `rerun` answered to a commit refused over the gate verdict measures the gate (with `--no-reuse`) before the commit is asked again; `rerun` on any other refusal still asks the commit once more.
- **The token-logging guard refuses a bearer header value only when it is printed.** Building an Authorization header from a token variable (a header object, a fetch, a curl line, a Markdown example) is no longer refused as "logs a full auth token". Still refused: a bearer value inside a JS logger call (the shared `console.*` / `Sentry.*` / `remoteLog` list, or a `logger.<method>(` / `log.<method>(` call), on one line or spread over several, and one after a shell `echo`, `printf` or `logger` at a command position. Newly allowed: the header on its own, a bearer value on a later line after the logger call has closed, and a no-brace dollar name inside a JS string (which logs literal text). Not seen: a value after a nested call inside the same logger call (the token pattern has the same blind spot), a logger call fed from a variable built earlier, and an Edit whose new text sits inside a logger call opened outside it. Both patterns share one logger list.
- **A writer round filed after a stored verdict spends it, in one place.** The drive used to keep a green, a pending base run or a review taken over an older writer round after the executor filed a newer one, and each showed differently: a green over round 1 went straight to the high-risk ask with no gate run, the drive waited on a base run for round 1's red after round 2 was filed, and a review of round 1 was never asked again - the commit then refused it and only `retry` (an attempt spent) got past. Now every stored verdict of a start carries the writer round it was taken over, and the first step of each turn spends any older one: the gate is measured again, an owed base run for the older red is dropped, and the reviewer is dispatched for the round the task holds. A task's reviewer record is now kept once per writer round rather than once per start, so that second review is accepted. A review of an older round is set aside wherever it is read, so neither `done` nor the commit binds it: when the reviewer files nothing for the new round, `not-asked` with its reason closes the task instead of ending at a commit refusal that no answer got past. The close records the answer of the review in the shard instead of passing `not-asked` from the `signals` reading. `commit-refused` no longer offers `retry`: `rerun`, `override` and `block` remain.
- **Two trees carrying one task key are told apart by where the key's tree is cut, never by the order git lists them.** A stray tree whose marker named a task's plain key made the tree `git worktree list` printed last the task's, and that order differs between platforms, so a redo could keep the wrong tree on Linux while it passed on macOS. The tree standing at the path the task's tree is cut at (`<root>/<repo>-<task>` under `executor.worktreeRoot`, else beside the git root) is now the key's tree and every other tree carrying the key is reported as a duplicate. When neither stands there, the drive stops naming both paths instead of choosing, and `/audit:run`'s brief says the task's tree is not known.
- **`task-add` adopts the tree the drive would, a wait is worded as a running writer, and the brief says why a tree is not known.** With two trees marked for one task, `manage-worktrees.py task-add` took the first one `git worktree list` printed, while the drive took the one standing where the task's tree is cut, so one run could work in two different trees; both now go through the same decision, and when neither tree stands there `task-add` refuses in the drive's own words, naming both paths. A step waiting on a writer session that has not filed describes its changed paths as not yet filed rather than as the work of an executor that filed nothing, and writes one note for each start instead of one for each new set of paths. `/audit:run`'s brief now says "git would not list the worktrees of <root>" when git refuses and the drive's two-trees sentence when two trees carry the key, instead of "could not be told apart" for both.
- **A printed `drive-phase.py submit <id> --role executor <manifest> ...` parses on the Python 3.8 floor, and so does every other spelling that puts an optional positional after an option.** Before 3.12 argparse refused the manifest an executor's brief prints after `--role` ("unrecognized arguments"), on the interpreters the plugin publishes support for and macOS ships. The flat parsers (`audit-usage.py`, `audit-status.py`, `verify-invariants.py`, `run-test-gate.py`, `set-priority.py`, `audit-lock.py`) now read their argv intermixed, `drive-phase.py` and `manage-worktrees.py` build their verbs with `_output.IntermixedParser`, and a lint refuses a new optional positional read the old way.
- **The suite no longer reports windows red over cases that assumed a POSIX-only kill and a POSIX path spelling.** On the windows runner the killed-writer cases of the drive (`rfs4`-`rfs8`, `rfs11`) read a state their stub cannot make there - it kills the session runner with `SIGKILL`, a name windows does not have - so they now skip on a platform without it, and a new case (`rfs12`) reads the same untrusted-edits report over a session handed out and never started, which every platform can make. The duplicate-tree message names each tree in the platform's own spelling, as every other path the drive prints, and `tu1` now expects that spelling through `native_spelling` instead of a forward-slash literal (`tu2` pins it under the windows path rules). Nothing in the shipped scripts changed.
The reviewer answers a human accepts at sign-off are recorded on the phase's sign-off record in the plan (`drive.signOff.answersAccepted`), not in the drive's state file, so deleting `.claude/state` after an accept no longer puts the same answers to the human again, drops them from the summary or makes `audit-task.py signoff` refuse; the sign-off verb and `close-phase.py` read them from the plan copy of every checkout they asked before. The sign-off record is now spent with what it answered: the verdict - run by the drive or by hand - takes off everything but what the landing reads, the landing's stamp takes off the rest in the commit that stamps the merge, and the drive takes off what is left when it is through with the phase, so a `leave` answer no longer stops every later landing and a hand-run sign-off no longer leaves its summary, declines or extra rounds for a later cycle. The sign-off verb's refusal while a reviewer answer waits reads the head the phase review was dispatched at from the plan, so it no longer claims the driver reads the return at the current head when the plan names another. A wave resumed over the trees git lists no longer says its adopted work cannot be recovered. A settlement an earlier driver kept only in its state file is not read: the triage asks that answer again.
- **A CI run is no longer red only because of the bug the CI cadence filed for an earlier run, so the cadence stops filing a bug per run.** `full-gate.py --ci-run` files a high bug for each red run it reads; the next close committed that bug, CI's `status --gate` step failed on `open-high-bugs` over the plan holding it, and reading that red run filed another - a loop that went on while every test job was green. The bug now carries the cadence's mark, the reporter `full-gate.py --ci-run` (`_status_facts.CI_BUG_REPORTER`), and the CI job's own status step - `audit-status.py --gate --ci-job`, which `tools/verify.sh` passes when `CI=true` - sets such a bug aside under `open-high-bugs` and `open-bugs`, naming it on a `GATE: ... set aside` line and in `--json` as `gate.setAside`. The run's colour is the code's again: a run red on code still files its bug, and a bug any other reporter filed is counted as before. Every other gate counts the cadence's bug, so a red run still holds the phase. A CI bug filed before this change carries no reporter, so it is counted everywhere until it is closed.
- **The suites the Python 3.8 floor leg runs now pass on 3.8 as they do on newer interpreters.** The floor leg found three readings that only 3.8 gets wrong: `tools/reach-diff.py` placed a site at an `ast.keyword`, which carries no line before 3.9 (it is now placed by its value, which has one on every version); the detect-plan-skip suite's reader of a subscript's key missed the `ast.Index` wrapper 3.8 puts round a literal key, so a payload read by subscript went unseen (the key is now unwrapped by the class's name, as the repository's other AST readers do); and the stamp-verification suite parsed a decorator holding a walrus, which is not 3.8 syntax (the row now runs from 3.9, beside the 3.10 match rows). Nothing a user runs changes.
- **`/audit:task cancel` spends a task's start record as `done` does.** The marker the start wrote on the task is taken off the cancelled task in the cancel's own write, and the record of the tree's dirty paths it names is then removed from the clone, so a cancelled task keeps no start record in the committed plan.
- **The worktree suite's writer-session and removal cases read the drive as it is now.** After the drive state file and the `state` parameter of every drive function were deleted, the case that pins "every verb that opens a writer session in a task tree asks first" kept reading the tree argument of `open_dispatch` at its old position, so it read the phase-level dispatches' key as a tree and named them; it now reads the position off the function's own parameters, and fails loudly when the parameter is gone. The case for resuming a writer session beside a move's copy now pins what the drive can still change - the plan's bytes and the state directory - instead of the deleted state dict. Nothing a user runs changes.
- **The start record's writer and the snapshot suite's tree removal satisfy the lints that were red.** `take_start_snapshot` writes the task's start record under git's own directory, and the table of writers of something other than the plan now says so, with the reason a reader checks; the suite that deletes the plugin's state directory removes it with the harness's tree removal, which retries behind a permission pass where a bare removal leaves git's read-only objects behind on windows. Nothing a user runs changes.
- **A red CI run holds a phase's sign-off again, and a bug filed by hand can no longer pass a gate as the CI cadence's own.** The set-aside that ends the CI cadence's bug-per-run loop had applied in every `audit-status --gate`, so the gate a task and sign-off run no longer failed on the bug filed for a red run, and a phase could sign off and land over it. It now applies in the CI job's own status step alone, asked with the new `--ci-job` flag (refused beside `--task` and without `--gate`); every other gate counts the bug. And the mark it reads was a reporter anyone could type: `bug-add --reported-by "full-gate.py --ci-run"` filed a high bug that the set-aside passed over while the gate said it was filed for a red CI run. `bug-add` now refuses that reporter from `--reported-by` and writes it only under the new `--ci-run RUNID --phase P`, for a run that phase's `ci` records red - the path `full-gate.py --ci-run` files through.
- **A refusal the drive keeps on a task's start no longer puts the verb's words in the committed plan.** A refused task commit's or integration's note holds the exit code, the run, the refusal's kind and a digest of the words, and the stop written on the phase and the journal's integration row name no path; the words - an untracked file's name, a commit hook's output - are printed when the verb refuses and, on a later `next`, read back from a file in the working tree's own git directory, which the task's close removes. A clone without that file still reaches the same decision and says the words are not kept there.
- **A refusal of a landing over an unsettled review names the settlement that works, and a local `verify.sh` is no longer red for want of the oldest interpreter.** `close-phase.py`'s refusal told a human to record a settlement in a driver's state of a checkout, which nothing reads any more; it now says to answer the drive's sign-off triage with `accept`, which records the settlement in `drive.signOff.answersAccepted` of the plan. `tools/verify.sh`'s `selftests-floor` slice is still required where `CI=true` - a floor interpreter that does not run is a red step there - but elsewhere it is skipped when `FLOOR_PYTHON` (default `python3.8`) does not run, each skipped step named in the run and its summary with the reason and the closing line saying the run was not every gate CI runs; `tools/gate-parity.py` holds both directions. The fragments for the drive's state file now describe the shipped behaviour, and two sentences of `PLUGIN-BUILD-GUIDE.md` that placed a task's timing queue and a lock in the drive's state say where they are.
- **A plan whose `gate` step is the CI job's status command (`--ci-job`) no longer fails every task gate with a usage error.** `run-test-gate.py` scopes a lone `audit-status.py --gate` step to a task by appending `--task`, and `audit-status.py` refuses `--ci-job` beside `--task`, so each task's gate exited 2 instead of giving a verdict. A task-scoped run now takes `--ci-job` out of the command it runs and prints a line saying so, so the task's gate counts the bug the CI cadence filed, as every gate but the CI job's own step does; a phase or sign-off run still runs the step as declared. `/audit:status`'s and the configuration reference's wording of what such a step does now matches, and the `/audit:status` row of the README lists `--ci-job`.
A wave now checks every member's writer and reviewer settings before any member starts, and a run checks the per-task and phase reviewer's `review.model` before its writer starts, so a refused setting no longer leaves a started task with an attempt spent and no run line printed. A dated id of the older version-first naming is refused under that name rather than as no model id, and the documents no longer describe the executor Agent as the default.
A writer session's `run:` line is now a short handle - `drive-phase.py launch <hand-out>`, the
dispatch file the drive already writes, relative to the project - instead of the runner's whole
command, so `next --explain` prints every wave member's line however deep the project's temp path
sits (a Windows runner's or a spaced path used to push later members past the print's byte bound,
and the main loop could not start them). `--explain` never cuts a `run:` line, and the session
budget sentence moved from the dispatch print to `--explain`, above the `run:` lines, so a session
dispatch print stays inside the bound every print that is not a stop keeps.
A session's `run:` line now carries the absolute path of its hand-out, so `drive-phase.py launch`
starts the session from whatever directory the main loop's shell stands in - a wave member's tree
included. The relative path the line used to print was resolved against the cwd, and from anywhere
but the project the session was refused and never started. The note on P197.23 said every session
dispatch print stayed inside its bound; two did not: the phase reviewer's dispatch and the triage
carried the session's filing on their did-line, and a wave printed one line per member however wide
it ran. Those did-lines now keep what fits and point at `--explain` for the rest, and a wave too
wide for its members' own lines names each member by id and role on one line, with the lines in
`--explain`.
- **A writer-session drive no longer offers an answer it then refuses, and no longer asks about a writer whose record it lost.** With no `executor.writerBudgetUsd`, a task decision offering `retry` (a red-first proof that did not hold, a clause left unanswered) used to print `--answer retry|block`; every `retry` then hit the preflight's refusal, so the decision could never be left that way. Such a decision is now the preflight's own stop naming the key. A writer session whose hand-out and record under `.claude/state/sessions` were deleted between its end and the next `next` used to be asked as an executor that filed no return. The decision now says the session's record was lost, so nothing says it filed nothing, and offers a fresh session (`retry`) or `block`. `next --explain <id>` over a wave too wide for one print now prints that member's own dispatch line whole. Before, the kept `run:` lines could use up the text's bound by themselves and leave that line out, while the wave's rule said `--explain <id>` prints each.
- **A wave member whose tree is lost before its writer session's return is filed is now a stop, not an empty commit attempt.** A session's work reaches its carry ref only when its return is filed at the green gate, so a member whose tree went while its gate was red had no carry: the drive cut an empty tree, gated it green, filed the writer's claim over that empty tree and only the commit refused it. The drive now cuts no tree and files nothing; it asks `no-executor-return`, saying the tree was lost and its work cannot be recovered, and offers `retry` (a fresh session in a new tree) or `block`. The `gate-red-writer` decision's print is also shortened to fit the bound every drive print keeps; it still names the failing line, the session and its round, the recorded run, and every answer.
The `no-reviewer-return` and `no-phase-review-return` stops no longer print a `drive-phase.py submit` block that exited 2 when followed - the drive reads a reviewer session's last message itself. The refusals a session's return meets now say what the session ends its last message on instead of telling it to submit again, and the `no-executor-return` stop names the writer session it covers - one that ended on no return, or whose record or tree was lost - rather than a dispatched executor.
`audit-task.py file-return` and `done --from-return` are back, with the record half of the filed returns and the filed-returns folder as a record place: the drive files every writer's claim and closes every task through them, and the removal had left its close, wave and carry steps red. Only the executor brief (`audit-lookup.py brief --role executor`) stays removed.
- **The example ledger derives again, and the reference pins read the writer-session sentences.** `examples/acme-store/.claude/usage` is regenerated by `tools/demo/gen-demo-usage.py` after the executor's removal. `reference/execute-task.md` states the skills resolution (`then task.skills, deduped, area first`) and the `executor.maxHours` default in the sentence naming the key, now saying that no run reads it; `tests/test_audit_task.py` `wd12` and `ic6` read the writer-session wording of the widening recovery and of the reviewer's filing instead of the removed executor's.
- **The reference now says what the drive does with skills and `executor.maxHours`.** `reference/execute-task.md` described a task's skills as resolved but never handed to the session; the drive passes each resolved name to the session runner, which discloses it by name, description and checklist and loads the body through the Skill tool, and nothing checks whether the writer applied one. `executor.maxHours` (in `hooks/_config.py` and the config schema) is described as validated and shown in the panel, read by no run, no longer as read by the orchestrator at a continuation decision.
- **A task's timing no longer reports an overrun its own stamps cannot tell from rounding.** The window runs between two whole-second stamps while most stages are timed in milliseconds, so stages that fit inside the task's real window could sum past the stamps' difference and read as an overrun. The window is now read at its stamps' resolution: an excess under one step is reported as no overrun, with the window taken as the stages' sum and the basis saying so, and the summary carries the step as `windowResolutionMs`; an excess of a whole step or more is still an overrun.
- **The spend of a session started for a task or phase lands on it.** The metering hook reads `AUDIT_SESSION_SUBJECT` when it writes, and the usage ledger rows carry attribution `session` with that task, or that phase, instead of `unattributed`. `/audit:usage --backfill` runs outside the session and does not know the subject, so it re-attributes the sessions it re-reads without it.
- **The report and `/audit:usage` place spend recorded without a task.** A usage row left `unattributed` is placed, at read time, on the task or phase whose `sessions[]` entry or `session.ran` journal row names its session, and shows with attribution `session`. The ledger is not rewritten. A session recorded for more than one task or phase stays unattributed. The panel's Usage tab does not do this.\n
- **A task commit carries the writer's claims again.** The drive lifts the last `claims:` paragraph out of a writer session's last message and files it as the return's `claims`, which `commit-task-work` puts in the commit message. With none, the claims line says the session's message held none.
- **The trail check no longer reads every drive decision as a gap.** It matched a held `drive.stop` or `drive.answer` by the row's `ts` equal to the held `at`, but the drive stamps `at` before the write that appends the row, so the two never agreed and each real stop and answer was reported missing. A drive row is now matched by the decision it records - a stop by its decision and subject, an answer by its word - stamped no earlier than the held `at`. The check's description of a `session.ran` row's `record` path now says what the session writer logs: the repo-relative path the plan holds, with an absolute path ending in it still matched.
- The trail completeness reader reads a task's and a phase's `lastRun` through the same projection every other reader uses. A record that reader refuses still owes a journal row for the run it names; its time is then taken from the run id's stamp, if it opens with one.
- **The one-line commit answer no longer says `bound` over a commit with no claims.** For a writer's record carrying none, `commit-task-work`'s default line now says `claims: none ...` and why. A session message that does hold a `claims:` paragraph the record was filed without is no longer described as holding none.
- **The one-line commit answer keeps its claims word and its verdict whole when the commit carries the index part.** The line is shorter around them: it says `index part`, no longer mentions the journal row (a row outside the commit still prints the long form), and the words for a record with no claims are `none held`, `none, unread`, `none, left out` and `none`. A verdict sentence too long on its own is still cut and marked, after the claims word.
- **The tests of the audit trail's completeness check now cover the `lastRun` a real gate run writes.** Their only `lastRun` fixture was one the record reader refuses, so a change that stopped reporting an accepted record's run, or a phase's, would have passed them while real gate runs with no journal row went unreported. Task and phase records built by the recorder's own writer are now each required to name their gap, the record's own time is what `meta.trailSince` is held against, and a refused record is still required to owe its run's row. No behaviour changed.
- A drive stop's journal row is found by the moments the two stamps name, not by the order of their text.
- **Switching the trail off leaves the trail's last row.** The write that sets
  `journal.enabled` to false now appends its `config.edit` row, judged under the
  config it replaced; before, the row was built and then refused. Calls that
  follow, under false, still write nothing.
- The 4.0.0 lists of new journal rows now include `review.return`, `task.hold` and
  `task.release`. The plugin README also says that `full.run` names no task or phase, and
  that `task.testEvidence` and `phase.testEvidence` are 3.9.0 rows to which 4.0.0 adds the
  verdict keys.
- The README no longer says `/audit:doctor` and `--fail-on trail-gap` find every new trail event
  with no row. It lists the events they look for, and says that `review.return`, `task.hold`,
  `task.release` and `owner.prompt` rows are not checked.
A gate run measured at a task's base now appends a `base.run` journal row, red or green: run
id, task, phase, verdict and the base commit. It left no row before, so `/audit:doctor`'s
*trail complete* check reported each such run. Runs measured before this change still have none.
- **Red-first runs the command the writer's prompt derives for a task's added tests.** A `tdd` task whose gate entry was a runner naming no file - the plan's bare selftests sweep - was told in its prompt to run that runner over its new suite, while red-first found no gate command naming the file and could not prove. Both now read `_suite_command.suite_command`: the gate command naming a `tests.add` file first, else the derived command, byte for byte the prompt's. `_filed_returns.red_command` is removed. A recorded green run of the bare sweep binds that proof only under the plan's recorded spelling; with none, the fix leg is made by the helper as before.
- **A bug-fix task with no description is read with its bug's or finding's report.** The writer's prompt said no description was recorded and the reviewer's task section was empty, so the reviewer had nothing to grade the diff against. A task with an empty `description` now carries, labelled with its source, the title, description, repro, expected and actual of the bug its `bugId` names, and the issue and resolution of each review finding its `fixes` names, in the writer's, the task reviewer's and the phase reviewer's briefs. The driver numbers acceptance clauses and checks a reviewer's `matches` quote against the same text, so a `matches` quoting none of the report is now refused. A link naming nothing is named in the brief. A task with its own description is unchanged.
Red-first now runs only the suites a task's `tests.add` names. A gate entry naming the task's suite among every other suite of the gate is cut to the task's own before red-first runs it, so the red leg no longer runs - and times out on - the whole gate; the writer's prompt lists that same command from the same call. When the task's suites go to more than one runner, red-first reports that no one command runs them instead of silently running only the first.
- **A name spelled only in a new file is no longer listed as unchanged.** The task reviewer's brief split the task text's names over the diff alone, which does not show a declared file git does not track yet, so a name such a file defines was listed as unchanged and the reviewer was told to answer `diverges` for work the task did. Any line of an untracked declared file now counts, read where the diff is read. A file that cannot be read as text - binary, not UTF-8, longer than the read's cap, not a regular file, or not openable - is named in that section as unread and counts as spelling nothing.
Red-first's red leg runs every suite a task adds, or says which it cannot: gate entries naming them are cut (a bare basename and a command behind `meta.nodePreamble` included) and joined into one command when they share a runner, and the proof is graded only against counts those suites printed - a recorded step that ran the uncut entry is read file by file, never as one file's total. The writer's prompt no longer lists a command made from an entry `executor.phaseGateOnly` leaves to the phase gate; it says the drive runs that proof itself. A command that runs uncut carries why into the proof block and the filed return.
- **Cutting a gate command down to a task's own suites no longer corrupts an option's value.** A word directly after an option written without `=` (`-c pytest.ini`, `--config vitest.config.ts`, `--ignore tests/old.py`) was read as a suite path and dropped, so red-first and the writer's prompt ran `pytest -c tests/test_a.py`. Such a word now stays where it is; a command whose task suites stand only where an option's value may runs uncut, with a basis saying why.
- **Only a task that owes red-first is told the drive runs its suites.** A task in `regression` mode whose suite-naming gate step `executor.phaseGateOnly` leaves to the phase gate was told the drive would run the cut after its session, though nothing does; it is now told only that the step is left to the phase gate.
- **An untracked file's CRLF line endings read as LF in the reviewer brief's names split.** A line ending is not content, so the text of an untracked declared file now reaches the split with `\r\n` normalised to `\n`, on every platform.
A task reviewer brief keeps its `## Your return` section and its submit command for the reviewer an orchestrator spawns by path, and drops them only for the reviewer session the drive starts (`audit-lookup.py brief --role reviewer --session`). The session rule now says each changed function is shown whole in the diff before it asks for one read of a caller, a dependant or a contract on the changed path, and it tells both the task and the phase reviewer session that they file nothing and run no submit block.
- **Red-first over a sweep naming several staged suites runs only the blocks holding the task's new cases in each, so a task with cases in two suites gets its red proof inside the deadline.** The narrowing applied only when the new cases sat in one staged suite; a task declaring cases in two or more suites ran the whole command, which over the drive's own suite timed out and came back could-not-prove, dispatching a reviewer. Each leg now runs, per suite holding a new case, that suite's `--stage` blocks one after the other, and a suite the command names that holds none is not run. The task leg is red when any narrowed suite failed a case, the fix leg green only when every one passed, and a fix left to the task gate owes each failing suite its own count. When one suite's new case cannot be placed in a block (a helper several blocks call, a suite without a `STAGES` table), the whole command runs as before and the basis names that suite; otherwise it names the blocks run in each.
- **A prose count written into a test's expected string no longer reaches CI unseen.** The drive-phase suite asserted two printed tallies as literals carrying a present-tense count, which the prose-number scan refuses, and the task's own gate never ran the suite that holds that scan; the expected strings are now built from the count, asserting what they did before. The scan also has a command a plan's pre-gate can name: `python3 tools/lints/_deps.py --prose-numbers [--root DIR] [PATH ...]` reads the `.py` and `.md` number scans over the named paths only (the whole tree with none), exits 1 on a finding and 0 when clean, and exits 2 on unusable arguments or when paths were named and none was read, saying each name it did not read.
A task review of the round after its send-back that still holds a high finding or a regression is no longer answered by a high-risk confirm: the drive asks `review-high` first, whose answers send the findings to work - `fix` files them as a fix task of the phase and leaves the task unclosed, `resume` sends them to the writer session as a round under the per-task resume cap, `block` stops the task with a reason - and `confirm` is offered only once no such finding is left uncarried. And a blocked task's uncommitted changes in files it declares now hold the tree: `next` starts no other task while they stand, and names the task and the files, with reverting them, carrying them as a patch and cancelling, or unblocking as the ways on.
- **Red-first keeps its narrowing when the writer adds cases to a declared test file the command does not name.** The proof's command is derived from the task's `tests.add` entries, and a new case in a staged suite the task declares but the command does not run used to send the whole command to the legs, so two large suites timed out at the deadline and the proof came back `could-not-prove` for one extra file. Such a suite now runs its own blocks, by the same rule as the command's suites, as one more run after theirs, and the proof's basis names it as added because it holds new cases the command did not name. The legs, the basis and the fix leg's per-file comparison read it as any other suite of the run. A declared suite whose new case no block holds, or that is new at HEAD or has no table of blocks, still sends the whole command, and the basis names it; a file the task does not declare is not read at all, so a case in it narrows nothing.
- **A blocked task's hold on the tree reads the files it declares the way every other reader does.** The drive's check for uncommitted work in a blocked task's declared files compared each dirty path with the task's raw `files` entries by hand, so a declared file with a line range (`a.py:10-20`) was read as covering nothing and a path was matched in the plan's spelling against git's. It now reads the task's declared set through the one declared-files reader (`_config.declared_git_rels`) and matches each dirty path, spelled from the checkout's top as git prints it, with the one covering rule; a declared directory still covers the files under it. The stop's wording is unchanged.
A writer session that backgrounds a command and answers before the command's notice wakes it again is read as answered. The drive used to read only the session's last result event, which after such a wake is the reply to the notice with no JSON object in it, so every clause of an answered round came back as `no-json`. It now reads the newest result of the round whose JSON object clause coverage can read, and the last result only when none holds one, so a round that answered nothing still reads as `no-json`; a resumed session's earlier round is never read for the current one. A reviewer session's return is picked the same way.
- **A red that sits only in the plan's own records is no longer blamed on the base commit.** A base run carries the recorder's writes (the plan, its shards, the journal and the filed returns) into its tree, so a check that reads those records can be red at the base while the base commit's code is green. The drive still stops at `gate-red-base`, with no writer round and the same answers (`block`, `rerun`, or the owner's `commit-task-work.py --override-verdict`). When every failing line of the red names at least one path, and every path it names lies in the plan's own records, the decision and its did-line now say the red is in the plan's own records and name those paths, instead of saying the base commit fails the same cases. A failing line that names no path, or that names any path outside the records, keeps the old wording. So does a red step whose failing list was cut, or a red with no recorded row: none of them shows that the red is the records'. An absolute path in a failing line is treated as what a scan reported, not as where it failed, so it is not counted.
- **The writer the drive dispatches is handed a command that actually runs the suite its task adds.** When no command in the plan can be handed a single suite, the driven writer prompt names the suite run as its own program, and that command now holds in three cases where it used to fail. A suite the task has not written yet gets the command too, so long as the project's own sweep will run it - either because the gate starts the sweep or because the sweep's directories hold the path. Before, the prompt said no command could run that suite. The command starts with the interpreter exactly as the gate spells it, up to the script: `py -3 …` and `python3 -X utf8 …` keep their prefix, which they used to lose. The command also carries `--selftest` whenever the project's sweep runs the suite, including a gate that reaches the sweep through a wrapper such as `sh tools/verify.sh`, and whenever the suite's main block hands its command line to the staged harness. Before, such a suite was handed a command that printed its usage and exited 2. Finally, a command that `executor.phaseGateOnly` names is never handed, so the prompt can no longer tell the writer to run something it also says is left to the phase gate.
- **A red is read as the plan's own records' only from the file a failing line reports.** The check that decides whether a red sits in the plan's own records (and is therefore not the base commit's) used to take every path-shaped word of a failing line, including a fixture path a case description quotes, so a real code red could be reported as the records' red with no writer round. It now reads only the path a line puts in a location slot - `path:LINE`, or the `FOUND path` a scan prints - and a line that reports no such path keeps the base wording. A single-file report such as `scan.py:41` now counts as reported too.
- **A widen answered after the writer's claim was filed no longer strands a green task at its commit.** A widen - the drive's answer, or a scope change it applies on a `close` - declares files beside the ones the claim was filed over, and a wave member's integration can merge a sibling's bytes into a file the member declares; either moved the declared-work digest of the tree the commit stands on, and `commit-task-work.py` then refused the claim on every ask while the drive offered only rerun (refused the same way) or block, so the work could only be saved, the task cancelled and the work redone. Before the commit is asked, and once the task's newest gate run graded the tree as it stands, the drive now files the claim again from the same session return over that tree, as the next round of the start, with a `reboundByDrive` block naming the act, who made it, when and the digest it left, and a `task.writerClaim.refiled` journal row saying why - but only when the files the claim was filed over still hash to its digest in the tree the writer wrote (a wave member's own tree, else the project). When they do not, the writer's own bytes moved too, and the new decision `claim-unbound-writer` offers `resume` (the session answers again; no attempt is spent) or `block`, never a rerun.
- **The drive's mark notes are plain JSON, so a committed plan, shard or journal no longer carries a run of `\uXXXX` escapes a path scanner reads as a UNC share.** A mark's value used to be written with every dash, colon, slash, tilde and percent sign escaped, so a timestamp alone put text like `2026-12-08T18:…` into committed files, and a scanner of the UNC-path shape flagged the drive's own notes as a machine path. The value's strings are still scrubbed of machine paths first; the note is now plain JSON whenever the save's path scrub leaves it as written, and only a value that scrub would still rewrite - a machine path in a dict key - keeps the escaped spelling. Marks written the old way read back to the same values.
- **The drive re-files a writer's claim only over bytes it moved itself, and an owner's override answers one commit ask only.** For a wave member carried into the phase tree, the drive used to check the claim against the member's own tree alone. So a hand edit to a claimed file in the phase tree, followed by a green rerun, had the writer's claim re-filed over bytes the writer never wrote, and those bytes were committed. Now the phase tree must hold, at every claimed file, exactly what the integration's three-way merge writes there. If it holds anything else, or the file cannot be read that exactly, the claim is left as it is, the drive's output names the file, and the commit's refusal is the answer. Separately, an `override` given for a refused commit is now spent before the close asks anything else. Before this, a `claim-unbound-writer` resume could carry the override to a later commit over code the owner never saw.
- **A hand edit committed on the phase branch no longer gets a writer's claim re-filed over it, and a sibling's uncommitted integration is named as that.** The drive re-checked an integrated member's claimed files by merging against the phase tree's HEAD *now*. So a hand edit to a claimed file that was also committed, followed by a green rerun, read as the integration's own bytes, and the claim was re-filed over bytes the writer never wrote. The integration now records the HEAD it merged on. If a commit the drive did not make has changed a claimed file since then, the claim is left as it is, and the drive's output names that commit. Where a sibling's integration wrote a claimed file and is not committed yet, the drive's output now says `uncommitted sibling integration` instead of reporting a hand edit. Either way the claim is not re-filed, and the commit's refusal is the answer.
- **Whether a task's suite runs as its own program is now one answer, in the suite plan.** The driven writer prompt could hand a writer a suite started as its own program (`python3 tests/test_x.py --selftest`), but red-first read a different derivation that never learned this, so it reported that no command to run the suite was given. The derivation now lives in `_suite_command.suite_plan`. Given the project to read, its `red` answer is that command when the plan gives none, no gate step names the suite and the task adds exactly one suite. The command keeps the gate's interpreter prefix and adds the option a staged suite needs. The driven prompt now only renders the plan's answer, and the plain prompt the measurement reads is unchanged. Red-first asks the suite plan with the task tree it runs in, so it gets the same command (see the fragment beside this one).
- **A writer round whose last message holds no readable JSON answer no longer stops the drive for a model turn.** `next` and `auto` resume the writer session themselves, once per task start and within the writer's resume rounds, and record the `clauses-uncovered-writer` stop and its `resume` answer in the journal as an answered decision is recorded, the answer's reason saying the drive gave it. A second such message on the same start, a spent resume budget, or a readable answer that leaves a clause uncovered is still asked.
- **Red-first now runs a self-running suite's own command, as the driven prompt hands it.** The drive asked the suite plan for red-first's command without the task tree, so a suite no gate command names but that runs as its own program (`python3 tests/test_x.py --selftest`) reached the writer's prompt while red-first still reported that no command to run it is given. Every suite-plan call the drive makes for red-first now passes the project inside the task tree, and the red-first helper runs that command the way it runs any other: in its throwaway, with the same environment dropped, a red read case by case on HEAD's implementation and each failing case passing on the task's. The driven prompt's line for such a suite, when `executor.phaseGateOnly` leaves it to the phase gate, no longer says it comes from a gate command: it names the suite's own program and the setting.
- **The drive resumes a writer by itself only when the session ended on a message of its own.** A writer session stopped at its cost cap, at a turn limit, by an error or a kill, or whose stream cannot be read also leaves no readable JSON answer, and resuming a capped session reloaded that session's context and spent budget nobody asked for. Such a gap is now asked as `clauses-uncovered-writer`, and the step says why the session ended short. Inside a wave walk the drive no longer answers a member's decision itself, so a sibling's open stop is no longer overwritten.
- **A task's gate reach counts the suites a path-less test sweep runs.** A task gate whose sweep step names no path - `python3 tools/sweep-selftests.py` on its own, which runs the whole tree - printed `gate reach: <file> -- the affected-test derivation selects suites for it, and the gate runs none of them` for a file that very step's suites read, whenever the plan recorded no path-scoped spelling to compare that step with. The reach now takes a step calling a suite runner with no path and no option that may select cases as running every suite that runner's own collection rule takes - the sweep's `SWEEP_DIRS`, pytest's configuration, read as text with nothing started - and, where that reading cannot tell, every suite of a kind the plan spells the runner with. A suite outside the runner's collection is still reported unrun, and a path-less step that is no known suite runner, or the sweep carrying an option such as `--only`, still runs nothing by this reading. Suites stay named at the path the derivation read them at in the tree being measured.
- **A refused proof made after a beside launch no longer leaves the gate's launch standing, and a proof that ran at its own width beside the gate is no longer thrown away as capped.** When the red-first proof child beside the task gate left its proof to the next step, or never started, and the proof made in that step then did not hold, the gate launched beside it was not spent: after the writer's fix the gate step could read that launch back and apply a run made over the refused tree to the new one. The step now spends any gate launch still standing for the task before its decision, as it already did for a refused child - also when a drive killed during that proof left the launch without its mark - so the gate is launched afresh. And a proof command with no selftest sweep in it - which the one-job cap leaves unchanged - that ended `could-not-prove` beside the gate was discarded as the cap's doing and run again, unchanged, after the gate; it is now held as the step would hold it, under the same re-proof check.
- A writer round filed after a task review sent it back is gated again whenever
  its declared files moved, whatever the red-first proof's status. The filing
  asked whether the held green still matched the tree only for a proof that
  left its fix leg to the gate, so a fix round over a could-not-prove,
  not-attempted or self-fix-leg proof was filed over the first round's green,
  reviewed ungated, and refused at the close on `scopeDigest`.
- A timestamp on a day or at a time the calendar does not have is no longer rolled over into a
  later one, and a timestamp with no `Z` or offset is no longer read as UTC: both now read as no
  timestamp. A hand-written stamp of either kind in a plan therefore reads as unreadable, and in a
  task's `timing` record it is now a manifest validation finding. The timing reader's gap and
  validation lines say which of the two it is, or that the text does not parse.
- **The merge driver's advice for a conflict on a whole value names the command that compares it, and its "record(s) changed" count no longer counts a record over a base that holds no value there.** A conflict on a run record, a sign-off verdict or a CI record left only "run validate-manifest.py on the plan", which cannot tell a value assembled by hand from both sides from one side's; the advice now names `merge-manifest.py resolve <plan> --renumber ours|theirs`, which with no id collision renumbers nothing, writes nothing, and names every whole value in the plan files that neither side nor the base holds. Two sides identical over a base that writes a key twice reported `ours 1, theirs 1 record(s) changed`; that record is no longer counted. The `check_plan_text` calls over text the driver and `resolve` render are described as a belt for the renderer, which cannot write a key twice, and not as a guard.
- **`/audit:doctor` no longer describes a plan that will not read as a missing or empty one on these rows.** A pinned plan gate (`planGate`, or legacy `enforce`) names the unreadable plan beside the pin; `buildCommands` and `branch naming` no longer say there is no manifest; `gate economy`, `shadow recall`, `full run` and `coupling` no longer say their setting is undeclared. The `run trail` row names a ledger or plan file it could not read, so its figures are not taken as complete. Each of these is a WARNING. The command page now describes the `run trail` and `frozen ledger` rows.
- **A key written twice with one copy spelled with escapes is now reported as that.** JSON reads `title` and `\u0074itle` as one key, so the plan was refused as writing `/title` twice while a search of the file found one `title`. The refusal and `validate-manifest.py`'s finding now add that a copy is spelled with escapes; two literal copies get the same sentence as before.
- **The invariant check no longer reads one copy of a key a committed plan writes twice, and an append after a torn ledger line is no longer a breach.** `evidence-committed` now reports a committed phase file writing a key twice as something it has no basis on, naming the file and the key. A commit appending rows to a ledger whose parent copy ended in a torn line is read against the complete lines only; `commit-scope` and `audit-state-scope` say so beside their verdict instead of reporting a breach.
- This repository's own maintainer tools read the plan as the plugin does: `tools/orchestrator-state.py` says the manifest could not be read when a shard will not read or writes a key twice, instead of listing what the other phases hold, and `tools/plan-window.py` refuses a key written twice and resolves shard refs the plugin's way.
- **The release refuses a fragment withdrawn after `finalize-changelog`** (contributors).
  `finalize-changelog` keeps what it assembled in the run's state file, and `commit` refuses
  when one of those files is gone while its entry still stands in the section. A directory or
  a file that is not UTF-8 under `changelog.d/` is refused by name instead of raising, a
  stray name is called "not a fragment", and `changelog-check --version` on an already
  tagged section says it is released rather than edited after finalize.
- `audit-journal.py show` filters by `--action`, `--task`, `--since` and `--session` before `--limit` is applied, and every `audit-journal.py` command refuses by name, with exit 2, a flag it does not read instead of accepting and ignoring it. `show` also refuses an empty filter value and a `--since` stamp that names no moment.
- `merge-manifest.py install` (and `uninstall`) no longer draw a BLOCKED report from the
  bash-write guard while a phase is running: the block they write into `.gitattributes` is
  plugin-owned output, like the manifest and the journal. Only a change that is exactly that
  block added or removed is let through - any other edit of `.gitattributes` is still reported.
- **A bug no task holds is committed with the next commit that carries the plan.** A task commit used to leave such a row behind, so a bug closed by hand stayed open in every commit after the close until a state commit carried the whole index. `bug add` and `bug close` say so. It also means a newly filed bug with no task reaches the branch with the next task commit, so a filed bug your status gate fails on turns CI red there.
- **A guard that runs past its hook timeout now refuses the call instead of letting it through.** Claude Code lets a PreToolUse call go on when its hook times out unless the registration sets `"onFailure": "block"`, so every guard the plugin registers - the secrets, edits, history-rewrite and capability guards and the plan gate's deny tier - refused nothing once it was slow enough. Each now carries the key; the hooks that only record or remind, and the prompt hook that holds a drive, carry none. With the key, a guard that exits nonzero on an error it does not catch, or whose command cannot start, also refuses rather than allows. `SECURITY.md`'s fail-mode table gains an *On timeout* column, and `tools/gate-parity.py` holds that column and each registration's `onFailure` to `hooks.json`, naming a refusing handler added without the key.
- **`/audit:doctor` no longer reads another project's install record for a shared plugin cache.** The `plugin files` row picks the record of the project it is asked about, then the user-scope one. When a later install rewrote the shared directory it compares with that newer commit and names the install, and a shallow marketplace clone that lacks the commit gets `git -C <clone> fetch --unshallow` as its fix.
- **A CI run that timed out or never started no longer leaves the drive saying only "add a task that fixes it".** At the head CI graded red, the stop for an open `ci.red` whose conclusion is `timed_out` or `startup_failure` now names a commit with no change (`git commit --allow-empty`) as the way on, since a green run at the same head would not close the record; a `failure` still points at a fix task.
- Spend with no phase no longer sets the scale of the phase and task bars. The By phase list, the
  Phase composition stacks, the Markdown twin's By phase table and the panel's By phase and By task
  lists leave the unattributed bucket out of the bars and say it once beside them: its tokens, its
  share of all spend, the main-loop and subagent split, the part dated before the plan's first
  recorded task start (named a first-run backfill of older transcripts, and omitted when there is
  none) and `/audit:usage --attr unattributed`. A ledger that is entirely unattributed draws no
  phase bars and says so.
- The report's browser gate reads a worked-by cell's name apart from the basis label beside it, so
  the names are compared with the ledger and the author chip while the label is checked on its own.
  A plan can set `meta.reportGitAuthors` to `false` to keep git out of the "worked by" cell: its
  authors then come from the usage ledger and the shared journal, and the cell says git authorship
  is switched off. The worked example sets it, so its report no longer shows the author of a commit
  of this repository's own history, and `tools/check-rendered-artifacts.py` refuses a committed
  example page carrying an address its own fixture does not.
- **The drive's run of what closed tasks deferred to the phase gate now reads those records the way the phase gate's sign-off does.** A task that deferred a widening, whose list was cut, or whose record was not the record's shape used to be skipped there, and was folded into `checked` on a green run as if everything it deferred had run. It is now answered by the plan's recorded spelling called bare (every suite), a red of it is charged to the tasks that deferred it, and the suite commands come from `_affected_tests.signoff_steps` instead of a second spelling of the same shape.
- **A deferred-suite run that is red together and green alone is no longer folded as green.** The drive runs the suites a task gate deferred all at once and, on a red, each again alone to charge the failure to the suite that failed. When every suite then passed alone, each was recorded with exit 0, the result read as green and the records were marked checked, so the combined failure vanished without a word. The run's own exit is now recorded against every suite, its tail saying it was red only in the run of all of them, so the failure is filed and `deferred-red` is asked as for any other red.
- **`/audit:task build-command` refuses a key spelled like a joined step at write time.** A key such as `x + affected/arm: tests/t.py` is read back as a declared entry plus affected steps, so no verdict binds a gate that names it; the verb now says so in the plan validator's words instead of answering with the one-word rule, and writes nothing.
- **A writer's resume, re-filing and integration records now say what they did and why.** The drive's no-JSON reason keeps its closing instruction however long the note after the JSON is; a no-executor-return resume no longer stamps the hand-out kind on its dispatch; a capped session's did-line names the cap even when its result event holds no text; a combined widen-and-integration re-filing journals both halves; an integration the verb found already in place records no HEAD, so a claim over it is not re-filed; a task whose declared files are all recorder paths no longer stops at scope-settled; and `finish` spends the drive's record before it gives the lock back.
- **A fix task its own reviewer read is no longer listed as unreviewed.** A fix task closed after the phase review's head, owing a re-review, was listed at triage, in the round cap's question and in the sign-off summary as a diff no review saw, even when its own per-task reviewer had filed a review for the round it holds. The list now leaves such a task out, so the triage offers no `re-review` for it, the round cap's question does not name it, and the sign-off summary does not carry it as an unreviewed fix. A review that does not read, or one filed for an older round, is not a review of the task, and a fix task whose commit git could not place is still listed.

### Security
- **A recorded gate verdict is repeated only from a run its caller names.** The plan is a
  file a session can rewrite, so a `lastRun` with a matching identity and a green status
  was repeated as the start's green whoever wrote it. `run-test-gate.py` now prints the
  digest of every record it writes (`record <digest>`), taken over the record as the plan's
  save stores it, and a task or phase run repeats a verdict only when
  `--reuse-only RUNID:DIGEST` names that run and the record as read still has that digest;
  otherwise it measures, and says which row it did not repeat and why - not named, or
  rewritten after it was recorded. The drive names only the runs it started: read off its
  own gate subprocess's output, or, for a gate it launched to the background, off the
  `--receipt` file that run writes. A start's first gate run therefore measures, its later
  runs over an unchanged tree repeat only the drive's own run, and sign-off keeps the runs
  it saw recorded at the phase tip for its next pass. A gate run by hand measures unless it
  names a run.

## [3.9.0]

### Fixed
- **The configured review skill now runs at phase sign-off.** Since 3.2.0 the phase reviewer's
  brief never named `reviewSkill` and the headless phase validation never passed it, so sign-off
  ran without the skill and nothing said so. The phase brief now names the skill resolved for the
  phase (`phase.reviewSkill`, then the area's, then `meta.reviewSkill`), and the headless
  validation session is given it whenever the session's runner can find it; when the runner
  cannot, the dispatch leaves it out and warns. A phase return must now account for the skill:
  `drive-phase.py submit` refuses a phase review that neither names it in `skillsInvoked` nor
  carries `skillUnavailable` with a reason. A reviewer that could not load the skill files an
  honest `skillUnavailable` return, which is accepted and raises a `med` finding, so a skipped
  skill is visible at triage instead of silent. `/audit:doctor`'s remedy text says the same.
- **The report's filters say what they are doing.**
  - *Clear lifts every filter.* Clear, the shareable link, the stored view and the counters all
    iterate one registry of filter axes, so no axis can be left behind by one of them.
  - *An empty view names its reason.* When the filters hide every match, the empty state says
    how many matches they hide and offers **Show all**, and focus lands where the reader can act.
  - *The counter states its basis*, naming the view it counts.
  - *A link restores only filters a control shows.* A report link carrying a value no control on
    that page can show is not applied, so a page never filters by something the reader cannot
    see or clear.
  - *The side-nav marks the section a jump lands on*, at every page size, including the last
    sections of a short page.
  - On a phone the filters leave the table room; every header filter names its scope; the filter
    controls are announced and visibly focused.
- **The report's layout holds under any font.** The filter bar, its counter and the phases table
  stay within the space stated for each page size whatever font the browser substitutes, with the
  wrapping designed rather than accidental. Chips and ids no longer break inside a word in any
  table, and the More-filters disclosure arrow is one shared, decorative rule on the report and
  the panel.
- **The drive no longer loops on a red gate.** Recording a red commits the drive's own state rows,
  and that commit used to make every later base run refuse because "HEAD has moved", so `next`
  re-ran the red gate without end. The base run now checks the code the red ran on, and HEAD
  counts as moved only when it changed something outside the paths the recorder writes. A second
  base in one start that cannot be measured because the code really moved stops as the
  `gate-red-base-unknown` ask, checked before any base run is launched.
- **Taking over or releasing a lock claim is serialised by a kernel mutex in the lock
  directory.** Every create, removal and rewrite of a claim runs under `flock` (POSIX) or
  `msvcrt.locking` (Windows) on the lock directory's `.mutex` file, released by the kernel
  however the holder exits, so two takers can no longer both believe they hold a claim. A
  takeover removes only the claim it judged. A filesystem that refuses kernel locks outright
  (`ENOLCK`, `EOPNOTSUPP`, `ENOTSUP`, `ENOSYS`) keeps the behaviour from before the mutex existed
  and says so on a `mutex:` line in the answer; any other error from the lock call is an error,
  never a silent skip.
- **A refused `ps` is a third answer, not "alive" or "dead".** Under a sandbox that refuses
  `/bin/ps`, a process whose state cannot be read is `unverified`: it counts as live, its basis
  names the refusal, and a lock holder is not taken over on it.
- `audit-task.py start` compares the plan directory and the project directory on one path
  resolution, so a symlinked checkout is no longer read as two places.
- The simulated-Windows test cases no longer reach for the POSIX-only `os.killpg` when the suite
  runs on a real Windows host.

### Changed
- **The cost phase: a task run through the plugin spends less before the writer does any work.**
  - *The writer's skills are disclosed, not appended whole.* The writer's system prompt carries
    each declared skill's name, its description and its `## Checklist` section when it has one,
    instead of every `SKILL.md` in full; the session record names the skills the writer actually
    invoked, and a resumed writer is not warned about a skill it invoked in an earlier round.
  - *A slow gate step is left to the drive.* A gate step whose recorded mean outlives the Bash
    tool's foreground bound is not handed to the writer to run; the brief names it once, with its
    mean and how many runs measured it, and says the drive's gate runs it.
  - *Every gate the drive runs inside `next` is chosen one way.* A gate whose recorded mean
    outlives that bound, or that no run has measured, is dispatched to the background
    (`dispatch-gate`, then `wait-gate`) and decided from its recorded row, so the CLI moving a
    long command to the background can no longer kill it into a second measurement; a
    measured-fast gate runs inline.
  - *The red excerpt is the failing cases.* The gate row and the drive's resume prompt read
    failing cases through one reader and say so when no case can be read, instead of quoting
    the tail of the output.
  - *A task's dependants include the documents that describe it.* The brief's `Who depends on
    this` section also lists prose that names a decision, step or config key one of the task's
    files defines.
  - *The writer is always told which tests to run.* Every `tests.add` suite a task declares is
    run by a command the writer brief lists, or the brief names the suite and says why it could
    give no command; a suite counts as run only by a command that really runs it.
- **The base of a red gate is measured, and an unknown base stops instead of resuming the
  writer.** When a task gate is red and no comparable base run is recorded, the drive measures
  the red steps once per start at the base commit, in a detached tree it removes afterwards, in
  the background when the step is slow or unmeasured. Red at base is decided only on cases both
  runs name.
  - A red whose base fails every case it fails stops as `gate-red-base`, with no writer session
    sent: `block`, `rerun`, or the owner commits over it with a reason.
  - A base nobody can know - the base run left no reading, failed or was killed - stops as
    `gate-red-base-unknown`, an `ask` the owner answers, with no session sent and no round
    spent: `measure-base`, `rerun`, `block`, or commit over it. Before this release that red was
    read as introduced by the task and sent back to the writer.
  - One launch has one base run, and a claim left by a base run that died is taken over by the
    next one, so a killed base run never wedges the drive.
- The drive's wait wording says a step was handed out rather than launched, and its documents
  state the base-measure bound.

### Added
- **A typed `/audit:run <id>` or `/audit:phase <id>` runs the drive with no model request when
  the writer is a headless session.** A new UserPromptSubmit hook, `drive-without-model.py`,
  starts `drive-phase.py auto` when `executor.writerModel` is set; on done and on stop it blocks
  the prompt, which ends the turn at no cost and shows the drive's answer. A step that needs a
  model or the human lets the prompt go on, and the command continues the drive from where it
  stands. `executor.driveWithoutModel: false` turns it off. Plan mode passes through, and so does
  `/audit:next`: a prompt the hook acts on names its own target, and that one's would be chosen
  from state the drive itself changes. The drive runs from the session's directory with no
  `CLAUDE_PROJECT_DIR` and no `--project-dir`, so it resolves the tree the command resolves, and
  the setting is read from that tree. A hook that cannot start never blocks a prompt. Esc during
  the drive stops `auto` and its children on POSIX and blocks the prompt with a line naming
  `/audit:resume`. **On Windows every verb passes through and the command runs as it does with no
  hook**: no process there can be sent a signal another process can catch, so Esc would end only
  the launcher while `auto` and its writers kept spending, and the hook stays out of the way until
  a real run proves a stop there.
- **`drive-phase.py auto` runs the drive's mechanical steps itself** and ends with a distinct
  answer on done, on stop, and on a step that needs a model; it is what the prompt hook above
  starts. A wave runs under `auto` only when every member is a dispatch with a command, a step
  that owes a board echo goes to the model, and an unreaped child or a closed terminal ends the
  drive with an answer that says so.
- The report's browser gate runs a wide-font pass locally, so a layout that holds only under the
  developer's own font fails before CI.

### Known limits
- **The prompt hook passes through on Windows.** `/audit:run` and `/audit:phase` there run as
  they did with no hook, with a model request, until a real run proves that Esc can stop the
  drive and its writers.

## [3.8.0]

### Added
- **`scope --files +a,b` adds to the files a task holds, and `scope --waive "<path>: <why>"`
  answers a reader with a reason.** The `+` spelling appends instead of restating the held list (a
  `+` value beside a plain one is refused), and a waiver is recorded as a dated note carrying
  `waives`, append-only like the list.
- **`scope --gate-add CMD` grows a task's `tests.gate` without restating it, and a `scope` call
  that passed a gate flag says what the gate now holds.** `--gate-add` is repeatable, keeps every
  entry the task holds, appends each new entry once and an entry already held not at all, and is
  refused beside `--gate`, `--gate-set`, `--gate-drop` or `--gate-clear`. It is accepted on a
  started task as well as a pending one. A `scope` that passed one of those flags and wrote ends
  its success line with `; tests.gate now holds [...]`, and its `--json` result carries the same
  list as `gateNowHolds`; a call that changes nothing still answers `already reads that way`.
- **`drive-phase.py restore <taskId>` puts a task tree's work back from the copy a move left
  beside it.** When the wave drive moves a task's worktree onto a newer phase head it keeps a copy
  of the uncommitted work beside the tree until the move is recorded, so a drive killed in
  between leaves that copy as the only record of the work. The new verb, run by a human, checks
  the tree out at the base the copy was taken at, writes the work and the git index back, and
  drops the copy once the tree reads as it did before the move. A copy that is no longer needed
  is renamed to a tombstone and then deleted, so a process killed between the two leaves only
  the tombstone: what remains of a copy whose move was already settled, holding nothing to put
  back. With no copy and only a tombstone, the verb clears the tombstone. It refuses with nothing
  written and
  the copy kept when the copy will not read, when the tree's marker does not name the task at
  the copy's base, or when any path - one the copy holds included - carries bytes that are
  neither the copy's nor a commit's, which is work made after the kill. Exit 0 is restored, or a
  copy holding nothing to put back dropped with the tree settled; 1 refused; 2 no tree recorded
  for the task or no copy beside it. Every stop and refusal over a
  tree with a copy or a tombstone beside it names the command; one made because git would not
  name the tree's git directory names none, since whether a copy stands there is not known.
- **A triage can leave a finding open: `--answer leave --fix <ids> --reason "<why>"`.** The
  drive records the reason, stops offering those findings, shows them as `left open`, and
  sign-off records each as accepted open with that reason. An id the triage does not offer, or
  no `--fix` at all, is refused by name. A finding whose fix task was cancelled is offered
  `leave` (or `carry`) and no longer `fix`, so the offer and the refusal of `fix` agree.
- **The executor brief says where each declared file is documented.** A section `Where your
  files are documented` lists every Markdown heading in the repository that names a file the
  task declares, in full or by its basename, with its line and whether that document is among
  the task's files - so an edit that would make a document out of the task's scope stale is
  visible before it is made rather than at submit. A search git could not run says so.
- **A task's measured gate run says which declared files no suite of that run reaches.** A
  passed gate run is evidence only for the files its suites read, so `run-test-gate.py --task`,
  on a task with a `tests.gate` of its own and not under `--own` (the run an executor iterates
  with), on a measured run only, asks each declared file of the
  affected-test derivation -
  the recorded listings, the tree's suites, the Python imports - over the facts it already
  gathers for its affected steps, and compares the answer with what the run carries: the task's
  gate and the affected suites that joined it. Beside the verdict it prints one `gate reach:
  <path> -- <why>` line per file no suite of the run reaches, and a run with such a line is never
  clipped to its one-line short form; the evidence row and the `--json` result carry the same
  answer as `gateReach`, every field of it bounded: each gap's selected suites a capped path
  list with the cut counted, each reason held to a value's length - a widening's own cause (a
  failed listing's command, its exit and the consequence) kept as `cause` beside the fixed
  clause and bounded alone, so the clause never cuts it - and the step names left to
  `steps`. A repeated verdict reads no reach of its own: it prints the reading of the run it
  repeats, each line naming that run, carries it on its row and `--json`, and says
  `gate reach not asked:` when that run's row holds no reading. It is advisory: a reading that
  fails leaves the verdict alone and says
  `gate reach not asked:` with the reason, recorded as `gateReachNotAsked`. A stop signal during
  the gathering or the reading prints one `GATE CANCELLED:` line naming the signal, records
  nothing and exits 1, as a stopped run does. The manifest verbs
  (`add`, `add --from-file`, `scope`, `done`) do not read it and start no project command. A past
  task's recorded gate is not rewritten.

### Changed
- **`audit-task.py scope <id> --gate CMD` refuses a list that leaves out an entry the task's
  `tests.gate` holds, unless `--replace` is passed.** It used to exit 0 and replace the whole
  list, and a call that lost an entry read exactly like one that meant to. It now **exits 2** and
  writes nothing, naming the held list, the entries the call leaves out and both repairs: append
  with `--gate-add CMD`, or pass the same `--gate` list with `--replace` to drop them on purpose. A
  `--gate` list naming every held entry lands as spelled, `--gate-set` on a pending task still
  replaces, and `--replace` with no `--gate` on `scope` is refused rather than ignored.
  `COMPATIBILITY.md` records the exit-code move among what is not promised.
- **`audit-task start` refuses a first start while a file the task changes has an unanswered
  reader.** A reader `_impact.owed` finds for a declared file - its suite, a code file quoting a
  passage of it beside its path, a document heading naming its path - must be in the task's
  `files` or waived; the refusal names each reader and both answers, `scope <id> --files
  +<reader>` and `scope <id> --waive "<reader>: <why>"`. A scan git could not complete is passed
  only by `--force --reason`, on the row. It asks only for the readers the edit can reach: a
  passage counts when it lies inside the part of the file the task edits - the `:<range>` a
  `files` entry carries, or, for a Markdown document declared whole, the sections whose heading
  names another declared path - and a file added with `scope --files +<reader>` before the start,
  to answer a reader, is not asked for readers of its own unless the task's title, description
  or `tests.add` names it as an edit. A task that removes a file says so with `--introduces
  delete:<path>` or `rename:<path>` on `add` or `scope`, and the start then demands each code file
  importing that file - a Python `import`, a `find_script`/`load_script`/`script_path` call
  passing its basename, a relative JS/TS import.
- **The guards read a house-form message as text.** A commit or tag message, a `gh pr`/`gh issue`
  body or title, or an audit-task description, outcome, reason, title or note written as
  `"$(cat <<'EOF'` ... `EOF` `)"` no longer has its prose refused for naming a command: the
  history-rewrite and secrets-read guards, and this repository's uncommitted-work and release
  guards, pass the command through `_config.lift_house_bodies` before they read it, and it
  removes such a body only when the whole command leaves no doubt - never when the body holds a
  `)` or a line ending in a backslash, a `)` follows the message anywhere in the command, the
  audit-task script is any file but the plugin's own, the message is piped or redirected, or
  another clause runs something it does not list. Those refusals answer the ways macOS's bash 3.2
  was measured to read past the body's end; they are not a proof that no shell reads it another
  way. Any other command comes back unchanged, so every other heredoc is read as it was.
- **A phase lock your own process took under an earlier session id is named as yours.** `acquire`
  and `release` still refuse it, and the refusal now says the claim is the caller's own process
  under that earlier session and prints the whole `audit-lock.py release` command, with the
  session and the pid, that lets it go; a dead drive's lock is not read as a live run.
- **A `tdd` or `regression` task can no longer be given the empty gate.** `scope --gate-clear`,
  `add --gate-clear` and `--tests-mode tdd` over a gate already cleared are refused with nothing
  written, because such a task owes a case of its own and nothing would run it: it closed with
  `run-test-gate` answering empty and the record reading `cleared` as though somebody had chosen
  that. This holds for a mode `add` derived from the title as much as one passed. The refusal
  names both remedies - `--gate <command that runs its case>`, or `--tests-mode gate-only` when
  the task owes no case - and `done` asks the same of a plan that already holds the state. `done`
  asks it of the gate that would actually run the task, not of the stored `cleared` basis, so a
  `tdd` or `regression` task declaring no gate of its own in a phase whose `testGate` is empty is
  refused at the close as well - it used to close green with its close resting on its commit alone
  - and the line names `/audit:phase retarget <phaseId> --gate <command>` beside the task's own
  remedy. `scope` and `add` leave that route to the close, since a phase's gate is the phase's to
  change.
  The README's `/audit:task` row and `reference/verbs-in-full.md` say so where they describe
  `--gate-clear`.
- **A task commit's `Co-Authored-By` trailer names the model the usage ledger recorded, or
  nothing.** On a plan whose `meta.commit.coauthor` is set, a task commit carries one
  `Co-Authored-By: <model id> <noreply@anthropic.com>` line per model the ledger recorded as the
  task's executor since its current start. With none recorded - metering off, a ledger that will
  not read, work done outside the plugin's executor agent - it carries no trailer and says so on
  a `degraded:` line. **The text of `meta.commit.coauthor` is no longer written:** it used to be
  appended whichever model did the work, so a plan that names a human pair, a bot or another
  model there will see that name leave its task commits after upgrading. The key now only asks
  for the trailer; unset or blank still means none. The drive's record commits (`--state`, after
  a block, at sign-off, at a landing) carry no trailer at all, whatever the plan says.
  `reference/config.md` (`usage.ledgerDir`) states the rule and `COMPATIBILITY.md` records it
  under the key's promise.
- **`/audit:worktree task-remove` and `remove --path` refuse a task tree with a move's copy of
  the work, or its tombstone, beside it, `--force` included.** Removing the tree deletes the copy
  with it, and that copy may be the only record of the work. Both verbs now exit 1 over such a
  tree, naming the copy's files and the `drive-phase.py restore <taskId>` command that puts the
  work back; they refuse as well when git will not say where the tree's copy would be kept, since
  the question cannot then be asked, and that refusal names no command. The drive asks
  the same before it dispatches, resumes or integrates in a task tree and before it takes one
  down, and stops - with the restore command when a copy or a tombstone stands, and with none
  when the question could not be asked; `/audit:status` offers that command, and no remover,
  for a kept tree with a copy or a tombstone beside it. `COMPATIBILITY.md` records the forced removal that now stops.
- **A task commit stages the changed paths its own `outputs` patterns cover.** A path a running
  task's `outputs` pattern covers was opened by the plan gate and then refused by the task commit
  as undeclared, one gate run late. The commit, the close's check for uncommitted leftovers, the
  drive's `submit`, a wave member's integration and sign-off's commit-scope invariant now read one
  meaning of declared - a running task's `files` plus the changed paths its `outputs` patterns
  cover, a pattern the validator refuses covering nothing - and the commit stages the paths the
  task's own patterns cover beside its `files`. So the integration no longer asks widen, discard
  or block for a member's own output, where a discard would have dropped it, and the commit-scope
  invariant accepts that output in a task commit instead of refusing it on history already
  landed. A path another running task's pattern covers is counted as declared and left for that
  task's commit.
- **A wave runs tasks side by side only when what each may write is disjoint, `outputs`
  included.** The wave drive read a task's `files` alone, so two tasks whose `outputs` patterns
  reach one path could be edited in two trees at once; it now reads both halves, the honoured
  `outputs` patterns beside the `files`. A `files` entry is compared as the literal path it names,
  whatever characters it holds (`app/[slug]/page.tsx`), and only an `outputs` entry is read as a
  pattern; two wildcard segments are taken to meet, so a wave may hold back a task it need not.
- **The plan gate no longer opens an edit through a `fileIndex` row alone.** A `fileIndex` row
  naming a running task for a path its `files` do not list used to open the edit, after which the
  task commit refused the path as undeclared. The plan gate now treats it as undeclared like any
  other path, the commit refuses it by name, and `/audit:task scope <id> --files +<path>` is the
  repair. `fileIndex` is still written from `files`, and `/audit:task reindex` re-derives it, so a
  plan whose index agrees with its tasks sees no difference. `COMPATIBILITY.md` names it under
  what a guard refuses.
- **`submit` refuses an executor's edit to a file the task does not declare.** On the serial path
  the executor's `drive-phase.py submit` names each changed path outside the task's declared set
  that changed since the start, with `/audit:task scope <id> --files +<paths>` as the answer, and
  files nothing; dirt from before the start is not counted. A wave member's filing names such
  paths on its line instead of refusing, and the drive asks widen, discard or block for them once
  per start, after the member's gate and before its reviewer is dispatched, so the reviewer reads
  a settled scope; a `widen` answer is applied there, a `discard` is carried out by the
  integration over those paths alone, and a path a follower owner in the member's tree claims is
  still left to the integration, which reproduces that owner's recipe or prints its browser
  follow. When a
  task's scope changed during its run, the drive re-runs the gate under the new scope before it
  offers `close`, and `--answer close` is taken only over such a run.
- **The drive runs a ready task before it asks anything else.** `/audit:phase run` no longer
  re-offers a triage or a sign-off decision while a task of the phase is ready or started: it sets
  the decision aside, says which task it runs, and refuses an `--answer` to the set-aside decision
  by naming that task; a blocked or waiting task leaves the decision standing. A wave member that
  stopped being ready before it started is dropped from the wave with the reason, instead of
  stopping the walk, and a task started by `/audit:task start` gets its executor brief written
  when the drive first asks for it.
- **A task's gate run adds every runner whose walk covers a suite the task edits.** Beside the
  related, Python-import and e2e arms, `run-test-gate.py --task` reads which directories each
  runner walks - the Python tests, and every Python file the recorded all-runners listing
  names - and joins those that cover an edited suite as `affected/walk: <suites>`; a listing that cannot
  answer widens the run to the phase gate and says so. A test-support change no longer widens to
  the phase gate when the task's own gate already declares the selection's command with no paths,
  since that call runs every suite the support file can reach.
- **The red-first helper proves a fix that lives in a test-support module.** When a task changes
  a helper or fixture module under a test directory that HEAD already has, the helper re-runs the
  task's cases with HEAD's copy of that module only when the run with the task's copy laid over
  HEAD was green, and names the held module in the basis; a support module new at HEAD is never
  held. The case ids it binds come from the run that printed them. `add` defaults a task whose
  only `tests.add` entries are support modules to `regression`, and an explicit `--tests-mode tdd`
  over that shape is kept with a note saying why.
- **Every `audit-task.py` flag that repeats is read by one reader, so a comma means one thing
  per flag.** The id and path lists (`--files`, `--blocked-by`, `--depends-on`, `--verified-by`,
  `--fixes`, `--introduces`, `--sources`, `--phases`, and now `signoff --accept`) split on
  commas. `--tests-add`, `--gate`, `--gate-add`, `--gate-set`, `--waive`, `--accept-open` and
  `--carried` take one entry per flag: a value whose every comma part reads as a whole entry (a
  file, a `meta.buildCommands` key, a waiver, a `<findingId>=<text>` pair) is refused before any
  write, naming the repeated spelling. It used to be stored as one entry - `add --tests-add
  a.py,b.py` wrote the path `a.py,b.py`, and `add-phase --gate a,b,c` one gate command no shell
  can find. A comma inside one entry of those flags is kept. `--gate-drop` passes the reader
  unchanged, so an entry a plan stored joined before the reader existed can still be dropped; a
  value the gate does not hold is refused by the drop itself, and one joining entries the gate
  holds separately is refused naming one `--gate-drop` per entry. `add --from-file` reads each
  list key of the batch the way the flag that writes it does: an item at an id or path key
  (`files`, `outputs`, `skills`, `dependsOn`, `blockedBy`, `fixes`, `phase.blockedBy`,
  `phase.area`) is split on its commas as its flag splits them - except a `dependsOn` or
  `blockedBy` item that is one of the batch's task keys whole, which names that task, comma
  included - and an item at a key whose flag takes one entry (`tasks[0].tests.add`,
  `tasks[0].tests.gate`, `phase.testGate`) that reads as several entries is refused before any
  write, naming its field path. `phase.area` written as one string is split the same way, as
  `--area` splits it.
- **A fix task whose finding leads with a test file is `regression`, not `tdd`.** That finding
  is a fix to the test, so a red run - the strengthened test over HEAD's code - has nothing to
  go red against; the task's note says to show the red by mutation.

### Fixed
- **`scope --gate-add` on a task with no gate of its own keeps the phase gate that grades it.**
  It wrote the added entry alone, so the gate measuring the task shrank to it; it now appends
  to the phase's `testGate` entries, and `--gate-drop` drops from them. A gate cleared on
  purpose is not seeded.
- **A task verb's short output keeps the warning for a gate entry that is a directory.** Without
  `--verbose` the short form kept only the warnings naming the id the verb wrote, so this one,
  which names the entry, never reached an operator; it is kept now.
- **The wide-gate warning prescribes a call `scope` accepts.** Narrowing takes
  `--gate "<command>" --replace`; declaring the wide gate restates the phase's entries.
- **A task whose work is its own `outputs` can close.** The close's evidence check read the
  task's `files` alone, so a `files: []` task with an `outputs` pattern was refused as carrying
  no change over the commit that held its work; it now reads both halves, as the task commit
  does.
- **HEAD is read one way.** An empty loose ref file - left by a crash - is asked of git instead of
  being answered from a packed ref it no longer agrees with, and `/audit:doctor` and the brief's
  lookup read HEAD as the commit verbs do. A pathspec the batch matcher cannot reproduce - a
  directory spelled with a trailing slash, or any path while `GIT_ICASE_PATHSPECS` is set - is
  asked of git on its own. A task start whose recorded head two
  writers tied within one second reads as cannot-tell rather than as either head.
- **The hooks' remembered git location asks git again only when it must.** After a timeout or
  a git that will not run it asks once, not twice; a second question goes only to git's
  refusal of a top it cannot give, inside what is left of the timeout. A bare repository made
  between a directory and its top, or a change to the checkout's `.git/config`, drops the
  remembered answer. A standing high-risk approval armed and revoked within the same second, by
  two sessions, reads as not armed.
- **A task-tree move killed part way through its checkout on a `core.autocrlf=true` checkout (the
  Git for Windows default) can be finished or restored.** Moved files are compared with what a
  checkout writes for them under the tree's attributes, not with the raw blob, so a file the
  killed checkout had already written no longer reads as differing and holds the tree.
- **A redo whose recut tree's setup refuses the work is undone.** The recut tree is taken down,
  the drive's state and the old tree's marker are put back, and the redo is refused by name with
  the old tree, its work, its base and its carry ref as they were. A redo's pin and patch are
  dropped on every drive call once the task is terminal, blocked or has no patch standing.
- **A kept task tree's refusal names the task its marker records** before the clipped reason, so
  a long temporary or project path no longer hides which task the marker names.
- **Every brief that files a return ends on its submit block, and so does the reviewer's agent
  definition.** What the command is owed is said before the block, with the sentence that a
  return printed as the final message files nothing; the reviewer's definition, which closed
  on a sentence about the submit, now ends on the command and that sentence. A lint holds every
  agent definition naming `drive-phase.py submit` to that ending.
- **The executor brief's documented-headings section lists a heading only where it names the
  file.** A basename two tracked files share (`README.md`), a declared directory's last
  component and another file's path under that directory no longer each add a row per heading;
  a directory is named by its path with the slash.

## [3.7.0]

### Added
- **Sign-off probes a guarded lint when the phase changed one.** A plan that names a command in
  `meta.buildCommands.lintProbe` (set with `/audit:task build-command`) has it run once at
  sign-off, after the invariants and before the verdict, from the project under the POSIX shell,
  with `--changed` and every file the phase's tasks declare or their commits changed appended
  (the plan's own records left out). The probe is the project's own tool, so it answers a small
  protocol: exit 0 with `ran none` when no changed file held a lint, exit 1 with a
  `ROW NOT PROVEN:` line per row it could not prove - which stops the sign-off, quoting the
  rows, with a fix task as the remedy - and any other exit is a refusal. The run is held to the
  same bound the phase gate is handed, a probe still running then has its process tree stopped,
  and a plan naming none skips the step and says `lintProbe unset`. The drive reads
  `git status` and the bytes of every listed file before and after the run and stops, naming
  what moved, when either differs, so a probe that left the checkout changed is never the tree
  the verdict binds; a finished run is held at its HEAD with its word (`green` or `ran none`)
  and a decision answered after it does not pay for the run again.
- **A kept task tree's status row says what `--force` destroys, and how to save it first.**
  `/audit:status` lists a tree a redo set aside with the forced remover and a warning naming
  the uncommitted, untracked and ignored files it deletes, the submodules checked out in it
  and, with the tree's git directory, the submodule repositories kept there, so a commit only
  one of them holds is lost, and a commit on the tree's detached HEAD is left on no ref for gc.
  Under it are `save first:` commands that pin the HEAD and push each submodule's HEAD and
  branches to `refs/kept-trees/` in the repository's shared refs, which outlive the tree.
  `--force` is offered to that kind of tree alone: a key that is a task of the plan keeps
  `/audit:worktree task-remove`, a key that is neither a redo's nor a task of the plan gets
  git's unforced remover, and when the plan could not be read such a key is offered
  `task-remove` for when it reads, with nothing forced.
- **Red-first through a sweep-shaped command.** When the command runs `sweep-selftests.py` over
  named suites, a sweep that passes with the task's new cases red at HEAD is read as the proof
  (the quiet sweep prints only its summary, which is now read as a tally), each red case is
  attributed to the file whose block printed it, and a file the task adds that does not exist
  at HEAD is laid over as an empty file: the sweep grading it red for printing no contract is
  its cases not existing, which is red for every case it adds. A file graded red in the task's
  run is also checked against its own count in the fix run, so a failing case that went missing
  is not hidden behind other files' totals.
- **The red-first deadline is sized from what the command costs.** A figure in
  `.github/sweep-costs.json` is slot-seconds, not wall time, so for a sweep naming suites the
  table times the helper turns the recorded figures into the wall time the sweep's own schedule
  gives them: each block or suite one job, costliest first onto whichever worker frees next,
  over the workers the sweep starts (its `--jobs`, else every core under `CI=true`, else all
  cores but two). With no `--timeout`, the deadline is the allowance the sweep itself gives a
  job before it calls it hung, taken over the wall time the proof's runs need - the baseline,
  the task's run and the fix run - when that is longer than the default and never longer than
  the host's Bash limit allows. A proof whose runs need more wall time than the deadline is
  refused before any run starts, with a basis naming what the runs need and the deadline, and
  each run is started only when the time left covers the wall time it needs, so a run is never
  left short to time out for want of time. What is held back for the fix run is the wall time
  one run takes, never more than half the deadline. The basis names the deadline and where it
  came from, what was held back and how its wall time was read, and any suite the table has no
  cost for - there is no stand-in figure for a measurement nobody made. `--timeout`, when
  given, is used as given, and the fit is still checked against it.
- **A task's gate does not count the high bugs its own phase is open to fix** - shipped in
  3.6.0 with no line here, so it is recorded now. `audit-status.py --gate --task <id>` sets
  aside, under `open-high-bugs` alone, the open high bugs linked to that task or to a
  not-yet-finished task of its phase, and names each with the reason in a `GATE TASK` line
  (`gate.exempted` under `--json`); `run-test-gate.py --task` adds the flag to a gate step
  that is one `audit-status.py --gate` invocation. Only the flag sets it, never the
  environment, so sign-off, CI and every other `--gate` run count every open high bug as
  before.

### Changed
- **One commit verb writes the index and the shard together.** A commit carrying a phase's shard
  (`commit-task-work.py <manifest> <taskId>`) now carries the part of the manifest index that
  phase owns - its tasks' fileIndex rows, the bug links its shard completes, its stub's mirrored
  fields - derived from the shard and laid over the index of the parent the commit is made on, so
  a task added mid-phase, a scope widened during an attempt or a task moved away is committed by
  the next commit with no other command run; an unrelated index edit stays in the working tree,
  and another session's index commit landing in between is kept. `verify-invariants`'
  `commit-scope` accepts such a commit only when its index is its parent's with that part derived
  the same way, and `audit-state-scope` no longer calls the index in a state commit a breach.
  The `--state` form (see Removed) asks the index file on disk whether the plan is sharded, and a
  file it cannot read counts as sharded, so it takes the index lock there and a structural write
  such as `/audit:task add` cannot land between its read and its staging. It commits the phase's
  shard from the same bytes its index part was derived from, makes a root commit when the branch
  has no commit yet, and under `--json` keeps stdout one object on every path, the lock's own
  lines going to stderr and a refusal being the answer object with its `lockCode`.
- **A task tree follows the phase head, and is recut with its work when it cannot.** When the
  phase moves past the base a task's tree was cut at, the drive brings the tree to the phase head
  before its gate is measured - a checkout of the head carrying the uncommitted work, never a
  rebase - so a red the phase has since fixed is not charged to the task. The move is refused by
  name when the task changed a file that moved, checked byte for byte afterwards and undone from
  a copy when the tree does not answer as the work alone, and it is recorded in the tree's
  marker. A tree the mover refuses for that reason, or the integration refused, is recut at the
  head with its work applied (three-way for a file the head moved, verified byte for byte for
  the rest) and gated there, never gated at the base the phase has left; a recut refuses, and
  leaves the tree and its carry ref as they were, when the work cannot be read whole or a
  submodule, a nested repository or an unmerged path is in the way. The paths git prints for a
  tree's work are read the way the interpreter reads a file name, so the bytes of a name that
  is not UTF-8 are kept and two such names stay two; the drive matches a tree's paths against
  them itself rather than handing them to git as pathspecs, because a Windows command line
  cannot carry those bytes back to git and a pathspec would match nothing and read the path as
  unchanged.
- **No drive step destroys a task tree it cannot prove empty of work.** A redo moves no tree: the
  old tree stays at its own path under a kept marker recorded in the drive state that
  `/audit:status` lists, and the recut tree is cut at a fresh path beside it. Every forced
  removal of a task tree goes through one function, which takes the tree down only when its
  work commit holds every file it looks at, nothing it holds is outside that commit (no
  submodule checked out, no repository of its own below the top, no staged state the work
  lacks), its work is carried or already in the phase tree, the commit it stands on is held by
  the phase head and its marker names the tree; on any doubt, or a reading that failed, it
  keeps the tree and says why on the did-line. What it takes down is what git is told to
  ignore as well.
- **Starting a task charges it only with changes that are not its own or an echo.** A start that
  is not already `in_progress` is refused when a declared file holds an uncommitted change that
  another unfinished, started task declares too, and the journal's status rows decide who was
  running when. A repeated row for a state already reached folds into the chain, a row folds as
  the journal hook's echo of the row before it only inside the tool call that wrote that row
  (and a derived row only straight after its own edit row), and the hook now records when its
  call began and a run id on the rows it writes, so a later call's real restart keeps its
  charge while the drive's own duplicate rows still release it. A change
  that is the starting task's own filed work is taken out of the charge on stated evidence, and
  only when every other declarer works in a task tree of its own; anything the journal cannot
  say keeps the charge. The refusal names the path and the task and spells two ways past that no
  guard of this plugin refuses - finish the task, unblocking it first when it is blocked, or
  commit the change on its own with `git -C <root> add` and `commit` spelled out - and a
  `commit-task-work.py` commit refuses a pending, blocked or cancelled task, and a done one
  closed against a commit, which have no attempt left to carry.
- **Build commands that run at sign-off are not defaulted into a phase's gate.** A new phase's
  derived gate leaves `lintProbe` out, as it leaves review-only keys, and says so in its basis;
  `always` cannot put it back. The validator warns (`phases.signoff_only_gate.in-gate`) when a
  phase's `testGate`, a task's `tests.gate` or `meta.phaseGate.always` names it, since the probe
  would then run on every gate that names it rather than once over what the phase changed.
- **Every reader of a runner's output reads it through one normalisation.** A child on Windows
  ends its lines with CRLF and the bytes of a run are kept as they came, so every pattern
  anchored at the end of a line matched nothing there. The tally, case, summary and sweep
  readers, the per-runner readers behind them, the gate runner's own and the red-first
  helper's reading of a run's last exception line now read the text through `plain_text`, which
  strips terminal control sequences and turns CRLF and a lone CR into a line feed, so the same
  output reads the same on every platform.
- **An agent session removes the temp directory it was given when it ends.**
  `run-agent-session.py` makes a `TMPDIR` for each session and used to leave it in the
  machine's temp; it is now removed when the run ends - on success, on a failing or missing
  result, on a budget stop and on SIGINT or SIGTERM, which are armed from before the directory
  is made. A removal that fails is named on stderr and leaves the exit code as the session made
  it; a SIGKILL still leaves the directory.

### Removed
- **`commit-audit-state.py` and `commit-manifest-index.py`.** Both are folded into
  `commit-task-work.py`: `commit-task-work.py <manifest> <phaseId> --state` commits a phase's
  manifest file, journal, evidence and index - never a task's files - carrying the whole index
  when the plan it then records validates and otherwise only the part that phase owns, naming
  what it left (`indexLeft`, which `close-phase.py` and the step driver print). `/audit:resume`,
  the step driver, `close-phase.py` and the sign-off commands `audit-task.py` prints all call
  it. Commits of the retired index class in history are
  still read and graded.

### Fixed
- **Cancelling a fix task releases the findings bound to it.** `/audit:task cancel` takes the
  cancelled task - or each task a phase cancel takes with it - off every review finding that
  names it as the fix task and carries no commit, in whichever phase reviewed the finding, so a
  fix task moved to another phase releases its findings too. The cancel prints the released
  findings and journals each as a `fixTask` change. Such a finding used to stay bound to a task
  that fixes nothing, refused by `add --fixes` and by the drive's `fix` answer until the plan
  was edited by hand. A finding a commit already settled keeps its fix task.
- **A gate derived from a task's `files` hands each runner only what it takes.** With no
  `tests.add`, every task's gate - not only a fix task's - is pointed at the paths among its
  `files` that a command of its spelling takes, and each command of a gate entry is read on its
  own: a suite always, a source file only where that command relates sources to their tests
  in its runner's language (`jest --findRelatedTests`, `vitest related`), a document,
  workflow, config, setup or fixture file never - a `conftest.py`, a `playwright.config.ts` or
  a `fixtures/` file under a test directory is no suite. Each command is handed only the paths
  its own slot takes, so the e2e command beside a related-tests one is not handed a source
  file, and a command left with none is dropped. An option's argument (`--config
  jest.config.js`, `-c setup.cfg`) stays where it stands, before the slot or after it, and each
  command of a chained entry keeps its own program. When nothing is left the gate is the
  phase's own (`gateBasis: files-no-suite`). A gate derived from `tests.add` - or from a run's
  failing suites unioned with it - also runs every suite the task's `files` declare, which the
  basis names, so a suite the work edits is run by the gate that grades it, and every derived
  gate names each suite once, in the order first named: a `tests.add` with one entry per case
  naming the same file used to give a slot that file twice, which the validator refuses, so
  `add` refused the gate it had derived itself.
- **`/audit:task scope` re-derives a derived gate.** `scope --files` or `--tests-add` on a task
  that has never started, whose gate the derivation wrote, derives the gate again from the
  scope the call ends with, as `add` would. A gate a task declared, and the gate of a task that
  has started - one put back to pending after an attempt included - are left as they are.
- **Skill checks grade the copy a session loads.** The panel's `portability: strict` refusal
  makes the same call doctor's portability row does, so where the machine scan's verdict is
  about another copy of a skill than the one a session resolves - or about none - the loaded
  file is graded by the tier it was found in, and a personal copy is refused. Doctor names a
  skill that sits in a skills directory a session reads under another directory name, and says
  to rename the directory or name the skill by it. The validator's `no skills resolve` warning
  names the plan default (`meta.defaultSkills`, set with `audit-task.py default-skills`) beside
  the task and area levels, and a non-empty plan default counts as the feature being in use. A
  brief with no skill says which levels it read, or that the task opted out with
  `skills: null`.
- **A brief's dependants no longer count a document as a user of a private name.** A document
  naming a module's internals describes them rather than calls them, so the brief's *Who
  depends on this* section counts a private name only in code files that reference the module.
- **The drive files and dispatches against the right tree and run.** `submit` refuses a return
  against a task tree whose marker a redo that stopped early already keeps, and says to run
  `next` to settle it first. A reviewer session that opened no file is dispatched once more
  only after the stored gate run is asked whether it still answers the gate, as before a first
  dispatch. A task's own commit is recognised by its `<type>(<taskId>): ` header whatever
  `meta.commit.type` the plan sets, a space or a parenthesis in it included.
- **A red-first run whose throwaway build times out removes the throwaway.** The git calls
  that build and reset the throwaway tree now each run in a process group, as a test run does,
  so a build stopped on its timeout has its group killed and its output drained before the
  removal starts, and the removal forces past the lock `git worktree add` holds on a tree it
  has not finished building. Such a run used to report the throwaway left behind.
  A registration whose directory was made without its `.git` file is still refused by git, and
  is still reported left behind.
- **A timed-out teardown is reported confirmed only when it is.** The red-first helper, the
  gate runner (`run-test-gate.py`) and sign-off's lint probe judge a stopped run in one place,
  and call its teardown confirmed only when the kill was confirmed, the drain read its output
  to the end of the pipe and the root process has exited. A `taskkill` that returned has only
  asked for the kill on Windows, and a process outside the killed tree can still hold the
  pipe, so either used to read as a clean teardown. One that is not confirmed is said so: the
  helper and the probe add `not confirmed` to the timeout, the gate runner records
  `teardown: unconfirmed`.

## [3.6.0]

### Removed
- **`--selftest` on every shipped module.** A hook, script or entry point under `hooks/` or
  `scripts/` no longer answers the flag with a pointer to a suite it does not carry: given
  `--selftest` it treats it as any other unknown argument, which for an entry point is an ordinary
  usage error. The cases are unchanged and live in the source repository's `tests/`; the sweep
  that runs them now asks of every shipped module only whether a suite or a named exemption
  exists for it.
- **`render-report.py --bench`.** The report benchmark is a maintainer's tool, not part of the
  renderer, and it is `tools/bench-report.py` in the source repository now. Handed `--bench`,
  `render-report.py` reads it as a manifest path that does not resolve.
- **Development code from the installed plugin.** The demo fixture generators, the ledger
  benchmark and the lint half of `_output.py`, `_ui_theme.py`, `_help.py` and `_config_rules.py`
  moved out of `plugins/audit/` to `tools/demo/`, `tools/_usage_bench.py` and `tools/lints/`, so
  an install no longer carries them.

## [3.5.0]

### Added
- **A push to `main` of an already-verified commit runs only the guard.**
  `tools/ci-verified.py` asks GitHub whether a run of `ci.yml` already passed that exact
  commit - every job `success`, a skipped job counting as not passed - and when one did, every
  other job is skipped and the `verified` job names the run. Another commit's run, another
  workflow's run, the asking run, an unreadable job list and a question it could not ask each
  refuse, and a refusal runs everything.
- **`audit-task.py build-command <key> --command "<cmd>"`** adds a `meta.buildCommands` key to a
  plan that exists, where there was no verb and the key was a hand edit. A key the plan already
  holds is refused unless `--replace` is given, and `--remove` drops a key only when no gate
  entry, whether a phase's or a task's, and none of `meta.fullGate`, `meta.phaseGate.always` and
  `meta.phaseGate.exclude` names it. The command text is refused where it would be a machine path,
  as the panel's own writer refuses it, and `--reason` is journaled as `buildcommand.change`.
- **A declared test is bound to its case by id.** An executor return carries `casesAdded`, one
  case id per `tests.add` entry by index - the word a suite prints first on the case's `PASS` /
  `FAIL` line - and `drive-phase.py submit` reports an entry with no id, and an id the suite did
  not print, as `testsAddGaps` on the filed return. Ids it could not compare with a printed label
  (a runner that prints none) ride beside the gaps as `testsAddUnchecked`, and the reviewer's
  brief prints both. No title wording is read, and the gaps report: they do not refuse the filing.
  An id is graded only against the suite that holds it, so a task whose entries span suites is not
  charged with another suite's labels.
- **The validator warns on a directory in a task's `files`** (`rules.files.directory-entry`),
  since an entry covers every file under it - including the ones another task lists. It also warns
  on a gate entry spelled with the reserved `affected/` prefix (`rules.gate.reserved-entry`),
  which a recorded row reads back as a derived step so no verdict ever binds that gate.
- **A red gate is read against its base.** A task gate that is red only where the run recorded at
  its base is red says so - the base run, the suites it charges to the base and those it charges
  to the work, kept on the committed row as `baseRed` - and a ready task whose `tests.add` names a
  suite red at HEAD is selected first, at any run width.
- **`done` closes only on evidence.** A task commit carries the task's change: when no declared
  file changed, or a file `tests.add` names was never written, the close is refused naming the
  evidence and the verb that repairs it (`done --commit <sha>` when the work already sits in an
  earlier commit since the task's start, a kept task worktree to bring in, or `--no-change` for a
  task whose answer was that nothing needed to change). The earlier-commit span is the HEAD the
  start recorded and nothing softer, and a head that is not an ancestor of HEAD claims nothing. A
  restarted task whose kept worktree stands is stopped rather than run in the phase tree.
- **Machine-built text reaches a verb on stdin.** The drive hands a prose value it assembled to
  the verb as `<flag> -` with the text on stdin, so a verb's check for the marks a shell leaves in
  a typed line never judges text no shell touched. A verb that exits before it reads its stdin no
  longer breaks the write.
- **One pair of functions converts between git's paths and the plan's.** `git_to_plan` and
  `plan_to_git` in `hooks/_config.py` are the only door from a path git names (from the checkout's
  top, or from the current directory) to the plan's spelling and from a plan entry to a pathspec,
  for a project that is its checkout, a member project under it, or one with `meta.gitRoot` below
  it. Every site that listed paths through git routes through them, and a lint names any listing
  call that does not.
- **The shared PreToolUse payloads and timestamps have one home each.** `_config.deny_payload` /
  `ask_payload` build every hook's decision, `_config.local_stamp()` the local-time stamp the
  bypass file and the free-file slot carry, `_utc_stamp.utc_stamp` the UTC one the scripts write,
  and `_scoped_commit.commit_message` the claims-and-co-author commit message every committing
  verb builds; the copies in the hooks and verbs are gone, and `detect-plan-skip.py` stamps its
  bypass file through `local_stamp()`.

### Changed
- **CI is one executable description of the gate set.** `tools/verify.sh` groups every gate
  into named slices - `--only <slice,...>`, `--shard I/N` for a sweep slice, `--list` printing
  each slice, its tier and its steps from the same calls a run makes, `--loud` (the default
  under `CI=true`) - and names the interpreter it resolved. Every job in
  `.github/workflows/ci.yml` is setup plus one `tools/verify.sh --only` call, so the workflow
  carries no inline shell: the launcher, policy and TDD-nudge drives, the sharded-layout,
  doctor, scale-demo and ui-parse checks moved into the runner, and the inline fresh-render,
  Usage-section and `os.kill` measurement steps are gone (`check-rendered-artifacts.py`
  already compares the rendered artifacts byte for byte). The ubuntu code-page and spaced
  legs are one stress slice run in one execution; the Windows code-page cells stay, as
  their own slice, until the Windows intermittents are shown gone from the plain cells. The
  report slice no longer drives `docs/index.html`, which the manifests slice proves a byte
  copy of the acme report.
- **A `tier` workflow input.** A dispatch with no input - the drive's CI cadence,
  `tools/release.py ci <ref>` - runs the per-run tier; `tools/release.py`'s release dispatch
  passes `-f tier=release`, which adds a Windows re-sample job drawing the suites with an
  intermittent record at the counts verify.sh's `RESAMPLE` table gives them.
- **A newer run on the same ref cancels an older one** on every ref but `main`. On `main` a
  running run is never cancelled, but a run still queued is replaced when a newer push to
  `main` queues behind it.
- **The prose lints read the files git tracks.** `_output.prose_scan_set()` asks
  `git ls-files` first, so an agent's untracked scratch document is nobody's finding, and
  falls back to the `.gitignore` derivation where git cannot answer - an export with no
  `.git`, or a directory inside another repository's work tree - returning a `basis` that
  says which set a verdict was read from. `doc_prose_numbers()` takes a `repo_root`.
- **The sweep runner binds `_output.remove_tree`** instead of keeping a copy that a lint
  compared statement for statement with the home.
- **`unblock` has two arms, told apart by the attempts spent against `maxAttempts`.** A blocked
  task goes back to `pending` with its `blockedReason` removed - its attempts reset when they
  reached the ceiling, kept as recorded when they had not (a task held on purpose, or blocked
  early) - and a task that is not blocked is unblocked only when its attempts reached the ceiling.
  A pending or running task with attempts left, a done or cancelled task and a phase id are
  refused. The reason is journaled as `task.unblock`, and `commands/task.md` and the README say
  so.
- **The task-start scope preflight asks a runner only what it can answer.** It asks a runner only
  about the paths of the language it takes (a Python suite goes to the project's sweep or pytest,
  never to vitest, whose `NOT_COLLECTED` about a file it could never take stopped a task whose
  suite the sweep runs), reads the sweep's `SWEEP_DIRS` as code and says why it cannot when it
  cannot, and answers `could-not-tell` for a gate entry only when that entry could run tests - a
  validate, lint or report entry no longer makes the preflight give up.
- **A gate entry is checked for shape where it is written.** `add`, `scope` and `retarget` refuse
  an entry that is the path of a plan (`scope --gate-set a b <manifest>` used to take the manifest
  as a third entry, and a manifest positional after the flag is now left alone), and `add` and
  `scope` also refuse one naming a suite twice in a command or running a suite file as a program
  with another suite behind it (`python3 a/test_x.py a/test_y.py`, where the second never runs as
  a suite); the validator warns on the same entries already in a plan. A chained command, a
  repeated tool path and two node ids of one file are read as the legal entries they are.
- **The sweep grades every leg by the plain rules.** The code-page leg used to drop the contract
  and migrated-file rules, so a suite that caught its own `UnicodeEncodeError` and exited 0
  without its contract was green there; every leg now shares one grade, `--encoding cp1252
  --spaced` runs both conditions in one execution, and the heading a leg prints names every
  condition it ran under.
- **`tools/prove-gates.py` checks its rows against the suites' labels.** It reads each suite's
  `check()` labels from source - one built with `%` or `+` keeps its fixed part - and reports a
  row whose selector no label could carry, so a case id that lost its title's space is caught
  instead of the row reading as attributed.
- **The panel browser check's poll-window waits derive from the panel's poll interval**, settled
  by repeated measurement first, and `capture-screenshots.mjs` is checked for routing every
  poll-dependent wait through `waitForPoll` or `sleepPollWindow`.
- **A committed screenshot is recorded stale by a digest over what its surface's page receives.**
  `_surface_digest.py` hashes the report's stylesheet and script and the panel's page as the
  browser gets them, with the plugin's version taken out, and `capture-screenshots.mjs` writes
  that digest beside each picture while the screenshot-staleness check compares against it. A
  Python docstring or `#` comment in `_ui_theme.py` no longer owes a recapture, because the
  digest used to be taken over the raw bytes of the sources; a comment inside the CSS it emits,
  a token or a markup change is part of the page and still does.

### Fixed
- **`done` refuses a missing or swallowed `--technical`.** `--technical` with no value, or one
  that took the manifest path the call meant as its positional, is refused with a `REFUSED:` line
  on stderr and a non-zero exit, nothing written - it used to reach argparse's bare usage block or
  record the path as the account of the close. Under `--json` the refusal stays the one `{ok:
  false, refused}` object.
- **A task whose gate carries derived affected steps can be committed.** The steps a run adds
  beside a gate are named `affected/<arm>: <suites>` and told apart from the declared gate in one
  place, so the verdict that measured them binds the gate it was run under.
- **A project nested under its git root is read as the member project.** The stamp helper prefixes
  the project's offset onto a task's declared entries, so the paths it digests, copies and names
  are the checkout's while the plan's stay the project's; the follower recipes and the phase gate
  run where the project is; integration compares changed paths and declared files on one base, so
  a declared file is no longer an outside path and a checkout-root file of the same name is no
  longer covered; and `git diff --name-only --relative` keeps a changed suite spelled from the
  project.
- **Red-first reads Playwright's `Error: No tests found.` as red** (BUG-25), as it already did for
  jest and vitest, so a task whose declared Playwright spec does not exist yet is a proved red and
  not a `could-not-prove`.
- **`/audit:usage` compares like with like** (BUG-24). The CLI's cost figure is each session's
  cumulative cost, so under `--since`, `--until`, `--phase`, `--task`, `--model`, `--author`,
  `--area` or `--attr` - any flag that cuts the ledger down to part of it - the comparison is
  replaced by one line naming the flags that withheld it and why, in the terminal view, the HTML
  report and its Markdown twin, instead of a gap between two different quantities.
- **The plan-gate refusal states only what is true.** It no longer names a task that has not
  started, or a finished one, as a file's owner when only a directory entry reaches the file: it
  says the entry covers the file and opens nothing until the task is started, or never for a
  terminal task. The edit path and the Bash-write path of the gate read a task's coverage through
  one function, so the two agree. A base-red reading that cannot be made no longer crashes a gate
  run whose verdict is decided - it reads `unreadable` and says why - and a run whose HEAD git
  could not name says so.
- **`commands/panel.md` describes the help drawer the panel ships** instead of saying there is
  none.

### Removed
- **The gate-set comparisons `tools/gate-parity.py` no longer needs.** With one description
  there is nothing to compare: the gate-set comparison across the runner, the workflow and
  the root documents, and its exemption table, the
  report-target and sweep-leg comparisons with their shell reader, and the per-step
  `!cancelled()` guard check go, with their cases and `tools/prove-gates.py` rows. What stays
  is what the workflow says about the slices: every slice a job names is one `verify.sh --list`
  prints, every per-run slice has a job outside the release tier, and a sharded slice's
  matrix runs every part on every runner. `CONTRIBUTING.md` and `PLUGIN-BUILD-GUIDE.md` point
  at `verify.sh --list` instead of listing the commands.
- **Lints with no measured catch, with their cases and `tools/prove-gates.py` rows.** The
  drift and violation checks `rule_drift`, `panel_route_violations`,
  `shared_concern_violations`, `tool_navigability_violations`, `ui_navigability_violations`,
  `tracker_dependency_violations`, `uncalled_helper_claims`, `layer_mention_drift`,
  `agent_doc_drift`, `schema_inline_drift`, `schema_subset_drift`, `source_drift`,
  `redundant_constants`, `phase_id_doc_drift`, `absolute_reach_violations`,
  `command_reach_violations`, `discovery_projection_drift`, `doc_link_drift`,
  `handbook_drift`, `render_target_drift`, `signoff_fix_route_drift`, `sweep_doc_drift`,
  `cr_violations`, `declared_asset_drift`, `scratch_isolation`, `isolation_drift`,
  `sweep_roots_drift`, `revisit_trigger_drift` and `removal_helper_drift` are gone, with the
  registries and helpers only they read. The rules they held are author-enforced now and the
  documents that cited them say so: one concern has one home under `ui/shared/`, a layer number
  is written only in `LAYERS`, `ui/` assets of 400 lines owe a section marker per 400 lines,
  and a file added under `ui/` is declared in `_ui_theme.UI_ASSETS` by its author.
- **The falsifier, which 3.4.0 added.** The drive no longer applies a planned test's mutation:
  there is no falsifier stage between the green gate and the close, no `falsifier` decision
  (`retry`, `accept`, `block`) and no note recording a survivor. `audit-task.py scope` loses
  `--falsifiers`, and an executor return that still carries a `falsifiers` field is filed with the
  field read by nothing, so an agent body older than this change is not refused. The executor's
  brief and the validator's `rules.falsifier.*` warnings go with it. `tests.falsifiers` stays in
  the plan schema as a retired key read by nothing, so a plan that carries one keeps validating
  with no warning; its removal from the schema is a 4.0.0 item beside `meta.muted`.

## [3.4.0] - 2026-10-16

This release has two halves. The first makes a phase cheaper to drive: a task's gate runs its own
checks plus only the suites its change can break, with the wide gate kept for sign-off; sign-off
converges instead of looping, because a re-review reads only what changed and the rounds are
capped; the drive speaks in one line per step; and a chained run starts each phase in a fresh
context. The second makes every cost figure say what it rests on: rates are dated and stamped
on each row when it is written, a model with no price reads `unpriced` instead of a guessed
dollar figure, and the CLI's own per-session estimate is printed beside the plugin's reading.
**One default changes behaviour:** with a plan that holds phases and none running, the plan gate
now refuses an edit past the session's free file before it lands (see *Changed*);
`planGate: "warn"` keeps the 3.3.0 behaviour.

### Added
- **Affected-test task gates.** A task's recorded gate now also runs every suite its change can
  break, read from the task's own diff (a rename counts as both its paths): the project's
  recorded related listing (`meta.phaseGate.derived.listing.related`), a Python import graph,
  the e2e runner's changed listing (`listing.e2eChanged`), and every e2e spec when nothing
  recorded can say which ones a source change reaches. Each joins as a step named
  `affected/<arm>: <suites>`, so the evidence row says which arm chose it. A listing that cannot
  answer widens the task's run to the phase gate with the reason printed, never to an empty
  selection, and the phase's sign-off gate stays the wide one, run once per phase.
  **`audit-task.py record-listing`** is the one writer of `meta.phaseGate.derived` (its listing
  pair, spelling and version check); a hand edit of that block is refused.
- **`review.maxRounds` in `.claude/audit.config.json`** caps how many phase reviews a sign-off
  dispatches. At the cap, with a fix unreviewed or a `med`+ finding still open, the drive stops
  once at `decide round-cap`, printing the open findings and the rounds' spend with its rate basis
  (or `unpriced`), and asks for one answer: carry every open finding, one more round, or sign off
  accepting them open. The count is read from the filed phase returns, so a lost driver state
  re-derives it; a value below 1 is refused rather than read as the default. The panel's Settings
  tab edits it.
- **A planned test's "must fail if" line is applied by the drive.** `tests.falsifiers` in the
  plan, keyed by the `tests.add` entry it falsifies, names a `{file, find, replace, command}`
  mutation (optional `timeout`). Once the executor has filed and the task's gate is green, the
  drive runs each one in a throwaway copy of the tree: the command must pass on the unmutated
  copy and fail on the mutant. A test that survives its mutant, and a falsifier that could not run
  (a `find` the file does not hold, a copy that is not green, a timeout), each stop the close at
  the `falsifier` decision before a reviewer is spent. The field is optional; a malformed entry is
  a `rules.falsifier.*` validator warning, not a finding, so every plan that validated still does.
- **Dated price rows.** A `usage.pricing[model]` entry may now be a list of
  `{"effectiveFrom", "rates"}` rows alongside the flat rate row, which keeps meaning "in effect
  for every date". The shipped table gains **Sonnet 5.5** and **Haiku 5.5**, with Haiku 5.5's
  published long-prompt tier priced per message by that message's own prompt size.
- **Every usage row is stamped with the rate it was priced at** - the rate itself, its
  `effectiveFrom` and the table's source and `asOf` - so a later price change never rewrites
  what an old row claims it cost. An older unstamped row is priced at the rate in effect on its
  own date, not today's, and every rate phrase states the mix of stamped and re-priced rows and
  the global-routing basis every rate assumes.
- **The CLI's own cost figure, beside the plugin's.** The meter records the per-session estimate
  Claude Code writes into the main transcript, and `/audit:usage`, the HTML report, its Markdown
  twin and the panel's browse dialog print it beside the plugin's reading wherever the two differ,
  each with its basis. Neither is called the bill, and a comparison that failed says why rather
  than reading as agreement.
- **A new session says once when its model has no price.** `meter-usage.py` now also runs on
  `SessionStart`: with no network call, it names a model the price table does not cover and the
  `usage.pricing` remedy, and is silent otherwise. Claude Code's `<synthetic>` turn is not a model
  and is never named.
- **`/audit:doctor` reports unpriced models and the git-instructions setting.** It names every
  model the ledger holds tokens for that no price row covers (and points at `/audit:usage
  --backfill` for rows already written unpriced), reads where the effective
  `includeGitInstructions` setting comes from (env var, local, project or user settings; a plugin
  cannot set it), and under `--transcript` adds `dispatch cache`: whether each later subagent
  dispatch started from a predecessor's cache, ordered by when each dispatch began.
- **A phase boundary is a context boundary.** When a phase finishes and another is ready, the
  drive's `done` carries `chain: clear context, then re-enter with /audit:phase <next>`, stated as
  a step of `/audit:phase`. `/audit:status` names the orchestrator's live context size (or
  `unknown`, with the reason) and, past the model's long-prompt threshold, what one more request
  that size costs at the dated table.
- **A standing high-risk approval.** Type `#approve-high-risk` in your own prompt and a
  `risk: "high"` task commits without a mid-run question, each commit journaled with the task and
  its scope digest, until you type `#revoke-high-risk`. Only the prompt hook arms it - no command,
  no file, no agent. `/audit:doctor` and `/audit:status` (text and `--json`) show whether it is
  armed, since when and how many commits used it; `--confirm-high-risk` works as before beside it.
- **`--parent-branch NAME` on `/audit:phase add` and `retarget`** (and `parentBranch` in a batch
  phase), validated as an existing local branch and journaled, so the remedy `start` names when a
  phase forks from another branch is a verb rather than a hand edit the plan gate refused.
- **Generated followers are records, not surprises.** A gate step that finds a generated file
  stale (the module map, a README pin, a rendered artifact) prints the path and the recipe that
  regenerates it, the evidence row records it as `followersOwed`, and the drive regenerates or
  widens the task by it in the task's own commit. At integration, an undeclared path that a
  follower's recipe reproduces byte for byte is integrated as that follower instead of raising an
  undeclared-change decision; a browser-only follower is widened only when the recipe was seen to
  move its bytes.
- **A wave member's gate reads the phase tree's records, carried whole**: the index and every
  phase shard it names, at one project commit, so record-only commits or a task added to a sibling
  phase mid-wave no longer turn every member's validate step red.

### Changed
- **The plan gate denies past the free file when the plan holds phases and none is running.** The
  ladder is now observe (no manifest) -> warn (a manifest holding no phase) -> deny past the
  session's free file (phases, none running) -> deny (a phase running). In that third step the
  refusal lands **before** the edit and names the commands that add a phase and start it.
  **On upgrade:** a project with a plan but no running phase, which used to get an advisory after
  each edit, now gets refusals; start a phase first, or pin `planGate: "warn"` to keep the old
  behaviour. `planGate` and its precedence over `enforce` are unchanged (COMPATIBILITY.md promises
  the key and that precedence; the ladder is a default, which it does not freeze). A crash while
  reading a phase falls to warn, never to deny. `/audit:doctor` names which step of the ladder put
  the active tier there.
- **An unrecognized model is unpriced, not priced at a guess.** The shipped table no longer
  carries a `_default` row, so a model with no row of its own shows its tokens and `unpriced`
  instead of an Opus-tier figure, and every total says how many tokens it leaves out and on which
  models. A `_default` your project declares, in either row shape, is still honoured.
  **On upgrade:** totals that used to include a guessed figure for such a model now leave it out
  and say so; add a `usage.pricing` row to price it.
- **Every cost surface prints `unpriced` instead of a free-looking `$0.00`** - `/audit:usage`'s
  tables, the report's ranked lists, range line and Markdown tables, and the panel's ranked lists
  (including the `other` row) and browse dialog.
- **The usage meter counts each message at its largest usage.** A subagent's repeats of one
  message grow their output count, with or without a stop reason; the ledger now keeps a running
  per-field tally for every message still in its ring, across scans, and adds only the excess, so
  subagent spend is no longer under-counted.
- **Sign-off converges.** A re-review is owed only for a fix whose finding was `med` or `high`, or
  whose own gate went red; a fixed `low` closes on its green gate, and the triage recommends
  `--answer carry --to <task or bug id>` for an open `low`. A low finding naming a contradicted
  task clause is floored to `med` before it is filed.
- **The phase reviewer's brief carries each owed task's diff, computed once**, plus every path the
  phase changed outside every task's declared files. A re-review shows every task the earlier
  round did not review and none it did: `file-return --role reviewer` takes `--shown`, the tasks
  the brief showed, recorded beside `tasks` as `shown` so the next round leaves them out (optional;
  a return filed without it reads as before).
- **The intent check grades the diff against the task's own text.** The reviewer brief quotes the
  task clause, carries `tests.add` with per-test questions, and ends on the executor's return,
  labelled as the claim under review; a `matches` answer quoting none of the task's description
  is refused, and a `tests.add` case with no filed counterpart is named when the executor files.
  The executor brief says to title each case with its `tests.add` clause verbatim or file a
  `tests.addMap` entry, and a house case label (`<id> <clause>`) counts as that clause.
- **The drive speaks in one line per step.** `drive-phase.py next --signal` prints
  `audit <phase> <verb> <subject> ... | <basis> | next: <command>` with the verbs `dispatch`,
  `wait`, `ask`, `judge`, `review`, `done` and `stop`; `--explain <subject>` prints the whole
  step. An agent is dispatched with one fixed prompt that runs `drive-phase.py brief`, which
  prints its brief byte for byte on every platform; briefs open with a stable shared prefix.
  `/audit:phase`, `/audit:run`, `/audit:next`, `/audit:resume` and `/audit:review` use the signal
  form, and `/audit:phase add`'s flag-to-key map moved to `audit-task.py add-phase --help`.
- **New behaviour is planned `tdd`.** A task added with no `tests.mode` is classified from its
  own text - `tdd` unless its title leads with a refactor or config word - with the basis noted on
  the task; an explicit mode always wins. `/audit:init` synthesis follows the same rule, and the
  executor drafts a `tdd` task's tests from the task text before reading the code they will run
  against. **On upgrade:** a feature task added without a mode, which used to fall through to a
  weaker discipline, now owes a red-first proof.
- **A fix task made from findings carries its test.** `add --fixes` reads paths from a
  `path:symbol` spelling, adds the suite that tests each declared source, and writes one
  `tests.add` clause per finding naming a real test file, never a stylesheet.
- **Every agent the plugin ships runs at `effort: high`.** `audit-executor`, `audit-explorer` and
  `guide` were below it; each agent's `model` is unchanged, and a case refuses an agent shipped
  lower.
- **A filed return is bound to the journal.** `submit` writes a journal row carrying the return's
  digest, refuses a second filing for the same start by that row (naming it), and refuses an
  outcome that is only a placeholder or an empty `testsAdded` while `tests.add` is not. Every
  closer reads the return through that row, so a return edited or deleted after filing cannot
  close its task.
- **A retry brief quotes what the retry is about**: the operator's own `--reason`, every failing
  file a red sweep step recorded, and the retried attempt's filed return rather than stale task
  fields. A restart in the same second as the start it replaces gets its own identity, so it never
  reads the previous start's return, marks or brief.
- **A scope widened after an executor filed is a decision**, `decide scope-changed`, naming both
  file lists, instead of a close that fails later.
- **A plan, shard, journal or evidence path is never a task's own declared work.** Fix-task
  derivation drops them, `scope` refuses to add one, and the commit, integration, the drive and
  the attempt check share one answer to which paths are records.
- **A commit carrying a plan record leaves a committed plan that validates.** A task close and
  `commit-audit-state` both refuse a shard whose `fileIndex` rows HEAD lacks, naming the rows and
  the index-first remedy, and a drive that widens a task by a follower commits the index first so
  the task still closes in the same run. An index-validity breach names the journaled command that
  last wrote the index.
- **The red-first helper proves red on the runners real projects use**: Playwright and vitest JSON
  and line reporters, and a JavaScript missing-export error (node ESM and rollup/vite spellings)
  on a symbol the task introduces. A Playwright line-reporter failure no longer counts as proof
  of an assertion; the helper asks for the JSON reporter.
- **The write scrub and the committed-PII check answer "is this a home path" with one
  predicate.** A repository's own relative `home/...` paths are kept, shallow cut home paths are
  caught, and escaped control characters are no longer read as Windows paths or shares.
- **Every text file and subprocess the plugin reads or writes names UTF-8**, in the scripts and
  the hooks, held by a lint, so a legacy Windows code page or a non-UTF-8 locale cannot change
  what the plugin writes or reads back. A filed return has the same LF bytes on every platform.
- **The help drawer's payload is smaller and the same on every platform**: a schema definition
  mounted at several paths is carried once with an alias, and no path in it is spelled with the
  host's separator.
- **Releases of this marketplace are cut by `tools/release.py`**, one resumable step at a time,
  stopping on the first red. It verifies after the release commit, waits on the CI run for the
  commit it pushed, and re-asks the release guard's open-bug question before every remote step;
  the guard treats `tools/release.py ... --push` as a publishing command, so `#release-with-bugs`
  governs it the same way.
- **CI's sweep isolates git further.** Every git process a suite starts runs with background
  maintenance off, set once in the runner's environment (including the receiving side of a local
  push); fixture git calls go through one helper that reports git's own stderr, cannot wait on
  stdin and names where a timed-out call was; and `--encoding cp1252` also pins a non-UTF-8
  locale wherever that is faithful to the platform asked about, printing which half ran.

### Fixed
- **No report table can widen the page at any width.** Every table sits in a contained frame that
  scrolls its own overflow; on desktop, a table measured to fit its frame is released so its
  column headers stay sticky, re-measured on resize and on content change (expand, filters, view
  switch). Without JavaScript, or in forced colors, the frame stays contained.
- **Windows sharing races no longer lose a write.** A sharing denial on a lock, its breaker, an
  unlink or an atomic replace is waited out within the operation's deadline by one shared helper,
  so concurrent journal appends, panel drops and plan writes survive it, and a usage-ledger month
  rewrite lets go of its own handle before the replace instead of waiting on itself.
- **A timed-out red-first run's throwaway tree is removed** within the shared sharing wait, with a
  bounded retry, rather than left behind.
- **Process teardown survives a `PermissionError` from `killpg`** on macOS and judges the kill by
  the group being gone; a killed process's liveness is read by one polling helper that counts a
  zombie as gone.
- **The plan-first bypass is armed only by the owner's own prompt**, through the same reader the
  standing approval uses; a keyword arriving in another payload field or from a subagent arms
  nothing.
- **A signal line keeps every start, close, fix, sign-off, landing and release event** even when
  ids are long, and the dispatch prompt names the manifest and project, so a brief prints from a
  wave tree with no `CLAUDE_PROJECT_DIR`.

### Documentation
- Every user-facing statement of the plan-gate ladder - the README, QUICKSTART, SECURITY.md, the
  config schema, the panel's Settings help and the build guide - names the deny-past-the-free-file
  step the same way, derived from one ladder table where it is code, and a case fails if any
  document says a plan with phases and nothing running only warns.
- The README's cost section recommends `includeGitInstructions: false` in the project's own
  `.claude/settings.json`, says what each cost figure rests on, and states that the driver commits
  and the executors never do.
- The build guide no longer carries absolute layer numbers; the layer lint now reads every
  Markdown document and names the module, the stated layer and the real one.
- The register-citation lint reads JavaScript, shell, CSS, YAML, TOML and HTML comments as well as
  Python, and the citations it found are restated as constraints.

## [3.3.0] - 2026-10-13

This release has two halves. A phase can now run its ready, disjoint tasks as a **wave**: each task
in its own worktree, gated there, and folded into the phase tree one at a time, with conflicts and
undeclared overlaps refused by name. It is off unless you ask for it: `executor.waveWidth` absent
or `1` reproduces the 3.2.0 drive exactly. The other half is a sweep of the places where the
records the plugin writes, or the verdicts it gives, were not true - a coverage rule that differed
between the plan gate and the hooks, a task commit that swept in older dirt, a stopped drive that
left a lock, a scrub that rewrote a gate command - each closed at the shared reader or writer
rather than at the one place it was seen.

### Added
- **Waves: `executor.waveWidth` in `.claude/audit.config.json`** (a number, or `auto`; absent = 1).
  With a width above 1, `drive-phase.py` runs a phase's ready tasks whose files are disjoint
  together, each in a detached task worktree created at the phase head outside the project and
  marked with its task, each gated in its own tree (`run-test-gate.py --tree DIR` measures there
  and records in the project), and each folded into the phase tree serially by `integrate-task`,
  which refuses a conflict or an undeclared change by name. A wave survives a crash during tree
  setup, a blocked member keeps its tree into a later wave, a wave reviewer reads its own task's
  diff, and a discarded change keeps its named tree. A wave executor's brief states its tree, its
  base and the rule that it never commits. The panel's Settings tab edits the key as a number or
  `auto`, and saves a number as a number. A wave keeps to one task per tree even when the width
  allows more: **when the installed hooks are shown to lack the task-tree binding, the phase drops
  to width 1** and says why, rather than running tasks in trees nothing would bind. A change that
  integration refused is offered a redo that spends no attempt, and a discarded change's kept tree
  is named in status every time, not once.
- **A task worktree gets its environment.** A `.worktreeinclude` file lists what is copied into a
  task tree, and the optional `executor.worktreeSetup` command runs there (a failing setup is
  "could not run", and spends no attempt). `/audit:doctor` reports both. **`executor.worktreeSetup`
  must not rewrite git-tracked files:** a setup that does surfaces as an undeclared change at
  integration and the task is refused, so install dependencies or copy ignored files there, and
  nothing tracked.
- **The plan gate binds a task worktree to its task.** The task is read from the phase tree's plan
  by the tree's marker; a marker it cannot prove refuses every edit in that tree, and the phase
  tree refuses a file a bound worktree holds.
- **A task's companion files are derived, not guessed.** A task's dependency manifest and lockfile,
  locale files and runner config are derived from its intent and the repository layout (Node and
  Python), each with its basis and every absence reported. `audit-task.py add` and `scope` take
  `--introduces`, `/audit:init` synthesis writes them, and a fix task is scoped from every path
  and every test its finding names, gated by the runner that fits (vitest for unit tests,
  playwright for end-to-end specs). A fix task that would declare no path is refused rather than
  created, and its gate runs the test its finding asks for.
- **The plugin can tell whether a runner collects a test path** - collected, not collected, or
  could not tell - by asking vitest, jest or pytest for its own listing, else reading its config.
  `audit-task.py start` uses it: a declared test the runner will never collect stops at
  `decide scope-gap` before an executor is spent.
- **A review-only offered gate entry is never run as a command.** A `buildCommands` value starting
  `review-only:`, and `claimsMatchCode`, reach the reviewer as a claim to check; the gate does not
  execute them.
- **A first `/audit:phase add` creates the plan.** On a repository with no plan, one verb call
  creates it with the phase and no placeholder task; `seed` takes `--no-task`.
- **Every cross-file plan fact has a verb that writes it whole**: `fileIndex`, `bugs[]` and the
  bug-task link. A task commit that links a bug records a manifest that validates.
- **The finding schema names `status`, `acceptedReason` and `carriedTo`**, `task move` rewrites
  `carriedTo`, and `done` journals the rewrite it made to a finding.
- **Redactions are journaled.** Every plan save that redacts a machine path writes a `plan.redact`
  row.
- **A mutating gate sweep announces itself** with a marker in the git directory; the sweep refuses
  to read a tree that is mid-mutation, and the orchestrator-state report says so.
- **`check-committed-pii.py` reads filed returns**, and a release check holds the Azure example's
  pin: the example pins a tag that holds every script it calls, and the release set refuses a
  stale or unverifiable pin.
- **`scope` takes `--gate-set` and `--gate-drop` on a pending task**, so a task's gate can be
  replaced without removing and re-adding the task.
- **A wave executor's `submit` files against the project's plan** from wherever its shell stands.

### Changed
- **One coverage rule.** A declared entry covers itself and everything under it, with or without a
  trailing slash, and the plan gate, the guards, the TDD nudge, commit-scope, staging,
  `run-test-gate` and scope widening all ask the same predicate (`covers()`). A declared directory
  no longer reads as a breach in one place and as covered in another, and the red-first fix tree
  lays a declared directory over, not only files.
- **A task commit carries exactly its attempt.** Older uncommitted changes in a declared file are
  refused rather than swept in; a close also refuses while an undeclared git-tracked file changed
  during the attempt; a file made during the attempt outside every running task's scope
  is refused by name (and a bash-created non-source file outside every running scope - an image
  or config copied in with `cp` - is refused with a blocking decision naming the scope remedy,
  where source files keep their notice). `done` refuses while a task's work sits uncommitted, and
  `start` refuses a task with no files. Paths with spaces or non-ASCII bytes are matched.
- **The write scrub no longer rewrites a gate, build or config command.** Every door that writes
  one refuses a machine path and names the field; elsewhere, every string written into a committed
  plan, journal or evidence row is scrubbed of machine paths at the write, and committed executor
  and reviewer returns are scrubbed at their one writer. A machine path containing a space is
  scrubbed whole, and a quoted preload is named. **On upgrade:** a gate command that held
  a machine path will now be refused where it used to be silently rewritten - replace the path
  with a project-relative one.
- **Closing a fix task records the fix on its findings, and sign-off records every open
  finding's disposition.** The driver and the verb share one definition of an open finding. A bug
  whose files are all test files materializes as a regression task, not `tdd`.
- **A single-checkout landing leaves you on the branch it landed on.** A clean checkout ends on the
  parent with the stamp committed there and the branch deleted; a dirty checkout stays put and is
  told the `git switch` to run. A landing over a git-ignored evidence or journal directory is
  refused before the merge instead of merging and then exiting 1. A layout migration's restore
  points go to the ignored `.claude/audit-backups` directory, not beside the plan.
- **`/audit:run` given a phase id refuses** with one line naming `/audit:phase`, instead of driving
  a phase or picking a task.
- **`validate-manifest.py` applies the published schema to the whole plan** - as warnings in 3.x,
  as findings under `--strict` - and never raises; a list or object id is a named finding.
- **A fix batch lands whole from stdin**, a `rerun` re-measures, a hand-added fix task satisfies
  the triage, and a fix task that would declare no path is refused. A retry brief names the red
  step and what it printed, and an executor that returned nothing is resumed without spending an
  attempt.
- **The red-first helper reads more reds as reds**: a JavaScript missing-module failure, a
  house-runner abort and an inline suite, and a reused gate verdict is always the newest
  measurement for its tree. `rerun` never repeats a red that a newer run superseded.
- **A printed brief survives a scope widening**, so an executor sent a brief before `scope` widened
  its files is not left holding a stale one.
- **A failing tool's output is excerpted head and tail, with the failure lines kept and the
  elision counted**, through one helper behind every refusal reason in the scoped commit, the
  Azure DevOps calls and the phase close (a refusal reason that used to cut at a fixed width now
  keeps its tail and marks the elision); the journal keeps the output whole, and `tools/verify.sh` names the failing
  test.
- **Timestamps are ordered by the moment they name**, not their spelling, everywhere the ledger and
  journal order rows.
- **The plan gate's free-file budget is per task attempt for subagents**: a dispatched agent gets
  its own free file, and a refusal names who spent the slot and when.
- **`run-test-gate` resolves its project the way every other verb does.** A hand-run gate no longer
  records into `docs/audit/docs/audit`; the report, the status read, `commit-task-work` and the
  manifest commands share the one resolver.
- **Every reader of a manifest's project asks the one resolver**, so a run named by its manifest
  is no longer sited by the session directory.
- **Every text write states its newline**, in the hooks as well as the scripts, so no file the
  plugin writes carries a platform newline.
- **Documentation says which tree a wave task works in**, and the stale parallel-tasks paragraph is
  replaced.
- **CI is proportionate to one plugin: about ten minutes instead of half an hour.** Every sweep leg
  (plain, legacy code page, spaced path) runs as its own job in cost-balanced shards on every core,
  one slot budget sizes the sweep and a staged suite's blocks together, each file's time limit is
  calibrated from recorded Windows timings (and named by the sweep before the job limit), and every
  independent step runs after a failure so a red run lists every failure at once.

### Fixed
- **The release guard finds `git` and `gh` past assignments, wrappers, global options and
  `sh -c`**, so a publishing command is no longer missed because of how it was spelled.
- **On Windows a stamp's manifest label reads back as the native path**, and a binding refusal
  names the worktree in the native form.
- **A drive that stops releases the phase lock it took**, and an index-lock refusal has its own
  followed rule.
- **A `--record` gate run that stored nothing exits 3** rather than 0, and a reused verdict repeats
  the `NO OVERLAP` / `TREE CHANGED` banners of the run it reuses.
- **The history guard reads `git` where the shell runs it.** Prose that names an operation is no
  longer refused, a quoted `<<` no longer hides the command after it, and a quoted heredoc body
  that `cat` pipes to a plain script run is treated as that script's input.
- **The shared command readers read as the shell does.** A quoted or escaped target containing a
  space is the whole path, candidates an outer wrapper already found are kept, a `cd` target the
  shell would split differently is not guessed at, and a plan-gate refusal is signed by the plan
  gate.
- **The manifest-diff hook never journals another session's verb write as its own.** Ambiguous
  cases name both candidates and order no stop.
- **The sign-off's tip-only remedy no longer states a worktree list it did not read or an add git
  refuses.**
- **The red-first helper reads `for`/`with` replacements and bare annotations correctly**, `submit`
  derives introduced symbols itself, and only blocks `submit` marked count as the helper's.
- **Stubs recognise `--selftest` in any position before `--`**, keeping the forwarded-command
  boundary; a script's own selftest is read only from its own arguments.
- **`covering_key` loads its rule once per process**, and not at all for an empty map.
- **Scripts find their directory on a backslash-only `$0`**, committed demo and plan writers emit
  LF, and the Windows lock-break denial retries instead of refusing.
- **The panel's `api()` gives up on a silent server after 60 s** and reads it as no answer instead
  of hanging; its gate-catches payload says when the evidence ledger was unreadable instead of
  reporting an empty history.
- **A long unbroken token in a task title wraps in the HTML report** instead of widening the page.
- **The red-first helper's own suite waits for its child honestly**, so it is green inside a
  throwaway tree too.
- **The loader probe no longer writes into the shared `scripts/` tree**, so parallel suites cannot
  race it, and suites pass with a space and a symlink in `TMPDIR` and in the interpreter path.
- **Copies are graded where the host's `cp` puts them.** One reader says where `cp`, `mv` and
  `install` write, both shell-write hooks ask it the same question, and on macOS and the BSDs a
  `cp -r src/ dest/` into an existing directory lands as its contents, as it does there. A copy is
  named as the writer only of files its source holds, so a peer's file beside it is never blamed.
- **close-phase reads the returns at the verdict's own commit**, so a return merged in after the
  verdict still reads as unseen.
- **A fullGate is counted by its runnable entries everywhere.** A review-only entry is never run
  as a command and never records a red full run; `not_declared` means no runnable entry.
- **A triage's fix tasks are added whole from stdin**, including findings whose text holds a
  spaced code span.
- **A drive stop raised after the phase lock is taken releases the lock.**
- **The bash-write guard's out-of-scope record is read by the commit check.**
- **The example-pin check passes across a release**: the pending tag is accepted.
- **The branch-history invariant reads git's own reflog action, never prose.** The action is
  parsed as a command and its flags: `rebase`, `reset`, `filter-branch`, and a `pull` carrying
  `--rebase` (any value but a false one) or `-r` alone are rewrites. A commit subject or a branch
  name that mentions a rebase or a reset no longer reports a history rewrite on a linear branch,
  which in 3.2.0 put a human decision in front of any sign-off whose history used the word.
- **A drive keeps the phase lock only while it owes something to work in flight**: a pending
  decision or an executor dispatch that has not returned. A mistyped `--answer` otherwise gives
  the lock back, and a plan the drive cannot read keeps it with a printed reason until a later
  `next`.
- **A first plan is written once, under its real name, already holding its phase**, so no reader
  sees an empty plan, no crash leaves one behind, and every journal row names the real path.
- **The HTML report wraps an unbroken token anywhere in its content column**, so a long path or
  branch name in the live plan's notes no longer scrolls the page sideways on a phone.
- **gate-parity's exemption check no longer counts a side's own name as the gate making the
  comparison**, and the prove-gates rows a full run left unproven are proven again.
- **Windows, end to end.** The red-first helper reads a Windows interpreter's abort and an inline
  suite's hunks whatever the line ends (both sides compared in LF), a dead pid reads as dead through
  one liveness rule shared by the phase locks, the sweep marker and the panel, a timed-out step's
  teardown is confirmed by the process (and on POSIX its whole group) being gone rather than by the
  kill command's exit code, a home path holding a space is scrubbed whole and a relative one never
  becomes a root, and a wave task's submit block names the plan by an absolute native path.
- **The report's bugs table no longer widens the page** on a long unbroken token at narrow widths.

### Documentation
- The wave-driver documentation says what the code does, and the `/audit:worktree` row no longer
  says a second tree is refused.
- `CLAUDE.md` states the under-ten rule for numbers in prose; a layer number written in prose is
  checked against `_deps.LAYERS` or not written, and no prose states a count a command prints.
- No layer position is written in prose: the module map prints the layers, and a lint refuses a
  layer number beside a layer word, as a numeral or a word.
- ruff's whitespace-around-operator rule is on, so an assignment cannot lose its spaces again.
- The layer lint also refuses an absolute layer position written as an ordinal (`the bottom
  layer`), keeping relational wording (`the lowest layer both can reach`) allowed.

## [3.2.0] - 2026-10-09

This release is about what the pipeline costs per task, and that cost dropped sharply. A step
driver (`drive-phase.py`) now runs the mechanical steps the main loop used to carry out by hand,
agents are spawned with briefs computed for them and hand back a single line, and a phase is
signed off in one call. The per-task review moved into the phase review: `review.perTask`
defaults to `phase`, which changes behaviour for a config that does not set the key - see
*Changed* and `COMPATIBILITY.md`. The measured figures, and what each one was measured against,
are in `docs/research/pipeline-cost-results.md`.

### Added
- **`drive-phase.py submit` ends on the hand-back instruction**: its last line tells the agent to hand back the filed line above it, or the refusal above it verbatim, as its whole reply, so the agents' prompts no longer state the hand-back.
- **A clean phase review's sign-off can be sent with its dispatch.** The phase reviewer's dispatch also prints `next <phase> --answer sign-off --reason <the summary>` to send once the review files; when the triage would offer nothing but `sign-off` - a `clean` review, no finding open, no answer waiting on a human, no fix task after the review's head - that one call is taken as the triage's `sign-off` answer, so the sign-off steps run as they would after it.
- **`audit-task.py add --from-file -` reads the planning batch off stdin**, through the same checks and single revalidated write as a file; `/audit:phase add` now passes the plan as a quoted heredoc, so planning writes no scratch file, and an empty stdin is refused rather than read as nothing.
- **`audit-status.py` and `render-report.py` take the manifest as an optional argument.**
  Given none, they find it themselves through one shared resolver,
  `_manifest_io.resolve_manifest`: the `manifestPath` that `.claude/audit.config.json` names
  under the project (`CLAUDE_PROJECT_DIR`, else the working directory), else
  `docs/audit/audit-plan.json` there. An absolute `manifestPath` is used as given, the way the
  hooks already read it. `audit-usage.py` asks the same resolver, so the three scripts behind the
  first-contact commands agree on which plan is the project's.
- **`review.perTask` in `.claude/audit.config.json`: `always`, `phase` or `signals`.** It says
  where a task's three review answers - does the diff do what the task asked, was its new test
  seen red, would an inherited test pass with the behaviour deleted - are given: by a reviewer
  per task (`always`), by the phase review at sign-off (`phase`), or per task only where the
  red-first proof did not come back `proved` or the filed return disagrees with the recorded
  gate (`signals`). `audit-task.py start` records the value on the phase at its first start and
  on each task, so a key switched mid-phase changes nothing for a phase already under way. The
  panel's Settings tab has a control for it. **Its default is `phase`, which changes behaviour
  for a config that does not set the key** - see *Changed*.
- **`audit-task.py add --fixes <findingId>[,<findingId>]`** writes `task.fixes` and each
  finding's `fixTask` in the write that adds the task, refusing a finding of another phase or
  one already naming a task. Under `phase` such a task closes only `--intent not-asked` with
  its basis: a close with no `--intent` is refused, because the phase review owes a fix task no
  answer and the `deferred` it would record could never be answered.
- **A phase review files its return:** `audit-task.py file-return <phaseId> --role reviewer
  --head <sha>`, with a `tasks` array holding one entry per task owed its answers. The phase
  reviewer's brief (`audit-lookup.py brief <phaseId> --role phase`) now prints the phase's
  `openChoices`, the head it was computed at, the tasks owed their answers and the filing
  command. `_refs.phase_return_key_drift()` holds the entry's keys in
  `agents/audit-reviewer.md` equal to the ones the filing verb reads.
- **The step driver signs a phase off.** Once every task is closed, `drive-phase.py next`
  prints the phase reviewer's dispatch, records the filed review's findings in one `finding`
  call, and prints one `decide triage` listing each open finding with its options and the
  predicted price of a fix task, with the basis of that figure. `--answer fix --fix <id>` adds a
  task per finding through `audit-task.py add --fixes` and drives it; `--answer sign-off --reason
  <summary>` runs the phase gate, `verify-invariants.py`, the sign-off verb, the commit, the
  landing and the lock release as one step. A red phase gate stops that step before the sign-off
  verb, and the next `next` prints the triage again.
- **The invariants report a landing whose stamp is uncommitted.** A new `landing-committed`
  check compares a landed phase's `status` and `mergedAt`, as the working tree holds them, with
  what HEAD commits, and names the file and both values when they differ. `verify-invariants.py`
  and `/audit:status --gate --fail-on invariant-breach` both run it.
- **`drive-phase.py next <taskId>` drives one task.** It starts the task, runs the same steps a
  phase drive does and prints `done <taskId>` once the task is closed, leaving its siblings and
  sign-off alone; a task already closed is reported at once, and a blocked one stops the drive
  with its recorded reason. `/audit:run` and `/audit:next` run through it.
- **A red recorded gate offers `rerun`** beside `retry` and `block`: it measures again without
  re-starting the task, so a gate that could not run spends no attempt. Answering `block` now
  commits the failed run's record through `commit-audit-state.py`.
- **`tools/measure-context.py --gate`** holds what each pipeline entry makes the main loop read
  before any work under the pipeline-cost design's ceilings, and refuses a pipeline command
  that reads a reference file first. CI and `tools/verify.sh` run it.
- **`_refs.followed_anchor_drift()`** holds every row of the README's followed table to a step
  text the driver prints or a bullet of an agent prompt.
- **`audit-task.py unblock <taskId> --reason "<the human's words>"`** resets the attempts of a
  task that has spent them, after a human says try again: a blocked task goes back to
  `pending`, and the reason goes on a `task.unblock` journal row. A task with attempts left is
  refused, since `start` still runs it. The step driver's stop on a blocked task names it.
- **An agent's return is filed, and a close can read it.** `audit-task.py file-return <taskId>
  --role executor|reviewer` files the return from stdin, once per task, role and start;
  `done --from-return` takes the outcome, `verifiedBy` and `redFirst` from the executor's filed
  return. `audit-lookup.py <manifest> brief <id> --role executor|reviewer|phase` writes an
  agent's whole spawn brief to a file and prints its path.
- **`audit-task.py add --from-file <path>`** adds a phase and its tasks from one planning file
  in one write, saving the request as typed and its open choices on the phase.
- **`/audit:doctor --transcript <path>`** reports one session's main-loop cache TTL trade: its
  longest gap between main-loop requests, its one-hour cache writes, and what those writes would
  have cost at a five-minute TTL.

### Changed
- **The phase reviewer no longer types the answers a script can derive.** Filing the phase review fills each owed task's red-first answer from the executor's helper-made block, and its inherited-tests answer as `not-asked` when every gate entry resolves and every gate command is one of these runners followed by nothing but a flag from a known no-selection set or `./...`: any first word on its own (`pytest`, `make`); `python -m <module>`; an interpreter and a script file only when `meta.buildCommands` declares exactly that pair as a command (`python3 tools/sweep-selftests.py`); `go test`, `cargo test`, `npm test`, `npm t`, `yarn test`, `pnpm test`; `npm|yarn|pnpm run test`; `npx <tool>`, or `npx vitest run`. Any other command - a package script other than `test` (`npm run test:unit`), an undeclared script file (`node scripts/test.js`), any operand - leaves that answer to the reviewer; a typed `not-proved` or `flagged` is kept over a computed answer with its basis and the override recorded under `computedOverridden`, and any other typed answer that disagrees is refused; the phase brief now lists the existing test files the phase's diff modifies, and the intent answer stays the reviewer's.
- **`/audit:phase` runs a phase's tasks one at a time, in id order.** It used to run a wave's
  tasks in parallel where their files were disjoint. The step driver records each task's gate
  before the next task starts, because a gate run while a sibling executor edits the same tree
  measures that sibling's unfinished work. The cost is wall clock: a wide phase now takes time
  in proportion to its task count. The README's `/audit:phase` row says so.
- **The phase review's answers that only a human settles stop the sign-off, in the step driver
  and in the sign-off verb.** The driver's triage lists each task the review answered `diverges`
  or `cannot-tell`, each red-first `not-proved` and each inherited-test `flagged`, and a phase
  intent of `diverges` or `cannot-tell` - under every `review.perTask` value, not only `phase` -
  and refuses `sign-off` until `--answer accept --reason` settles them; the reason goes into the
  summary. `audit-task.py signoff` (`/audit:phase signoff`) reads the same answers and the same
  settlement, and exits 2 writing nothing while one is unsettled, so the verb run by hand does
  not sign off what the triage would have stopped. A task added after the review's head gets a fresh phase
  review, and a fix task closed after it is listed as unreviewed, with `--answer re-review`
  beside `sign-off` (whose summary then names it). Sign-off also asks again what it had stopped
  asking: a `meta.runtimeBoot` boot when the phase touched its app root (`booted` or
  `not-reachable`, each with a reason), a phase gate that printed `NO OVERLAP` or `TREE CHANGED`
  (`accept --reason`; a task gate's did-line now carries the banner too), an invariant breach
  (`accept --reason`), and a parent that moved (`no-ff`, or `leave --reason`, never a rebase).
  The triage, the runtime boot, the gate banner and the invariant breach each also take
  `decline --reason`, which keeps the human's words for the summary and hands back to the work.
  A boot, and an accept of an invariant breach, is bound to the HEAD it was given at and asked
  again once a commit moves it; an accept of a gate banner is bound to the run it was shown, so a
  gate retargeted or measured again at the same HEAD asks again, and the summary drops the words
  once the run they answered is not the one the verdict stands on; a green phase gate recorded at an unchanged HEAD is
  reused rather than run again, so an accept there does not pay for a second gate run - but only
  while the sign-off verb would still bind it: the newest phase verdict, measured under the gate
  the phase declares now, over its declared files as they stand. A gate retargeted, a declared
  file edited or a run recorded by hand at the same HEAD measures again, and a refusal after the
  gate drops the held run, so sign-off no longer loops on a run the verb refuses. Under
  `always` and `signals`, a per-task reviewer's `diverges` or `cannot-tell` is `decide
  review-answer`, whose `continue` now takes `--reason`, and whose print says to ask the human
  and pass their words verbatim; the summary keeps it. With no phase review marked in its state,
  the driver reads a phase return already filed at the current head instead of dispatching a
  second review, and records its findings only where the plan's review does not already hold
  them. The sign-off verb's refusal over an unsettled answer says what `drive-phase.py
  next` will do - where a review skill resolves or a task is owed its answers - and, for a group
  member, to answer only `accept` and sign the group off again.
  `audit-task.py file-return <phaseId>` refuses a phase return where the copy of the plan it
  reads records a sign-off verdict, exiting 2 and writing nothing. `close-phase.py` refuses, under every `review.perTask` value, the
  landing of a phase whose filed phase return - in the evidence of any worktree git lists, at the
  branch tip or on the target branch - holds an answer only a human settles, or will not parse,
  while no sign-off verdict is recorded on the tip's copy of the plan (the copy on disk for an
  unversioned plan). A verdict now covers what its sign-off read, wherever that sits: sign-off,
  single or group, records in `review.readReturns` the content signature of every filed phase
  return it read - its checkout's evidence and the branch tip's committed returns, the tip's
  through the same stop on an unsettled answer - and rewrites the field whole on each sign-off.
  The landing refuses a return holding such an answer whose signature is not in that set unless
  a known checkout's driver settlement settles that answer, so one filed after the verdict is refused in a
  sibling worktree, in the parent's checkout, in the signing checkout after it switched away and
  back, or brought to the tip by a merge of the target, and a copy of a return the verdict read
  lands wherever it sits. A human's settlement binds the answer it settled, not the return's
  name: the driver's `--answer accept` records, beside each settled answer's key, the content
  signature of the return it sits in (`answersAccepted.signatures`, added beside the `keys`
  an older reader reads), and the sign-off verb and a landing over a verdict recording what it
  read honour a settlement only for a return carrying that signature. A different answer filed
  later under the same name - a name is the phase and the head, so two checkouts filing at one
  head share it - is not settled by it, and one filed under a name the verdict read is refused
  whatever any record says. A settlement recorded by key alone, before this release, settles
  nothing on that path: the sign-off's refusal says so, and the driver's triage puts the answer
  to the human again, whose accept records the signature. The sign-off verb asks the
  settlement records of every worktree git lists and does not report prunable - the set the
  landing honours, through one helper - so a sign-off run from the parent checkout no longer
  refuses a return the tip commits that was settled where the branch is checked out. A
  settlement record that cannot be read refuses only a sign-off with an answer still waiting,
  named in that refusal, and a waiting answer only the tip commits names the checkout whose
  triage lists it: the worktree holding the branch, or the `git worktree add` that makes one. A verdict recorded without the field keeps the reading by place: a
  tip's verdict settles the returns the tip commits and those in the worktree holding the
  branch, the target branch's committed tree and the worktree holding it are read from the
  branch's own checkout, an `evidence.dir` several checkouts share is settled by the signing
  checkout's driver settlement, and under a plan stored outside the project each return is
  settled by the settlement of the checkout holding it - a return the tip or the target commits
  by any known checkout's.
  A verdict on the worktree's copy that the tip
  lacks is refused with the remedy of committing it, and a refusal over a recorded verdict names
  restoring the record or reporting it rather than filing and signing off again, which both refuse.
  Its refusal of a green whose declared files changed since names the declared files holding
  uncommitted changes, and says to commit or revert them before recording again. A
  high-risk task covered by a `--confirm-high-risk` answer commits without asking again. A
  blocked task's stop names its remedy per task: `audit-task.py start <id>` while it has attempts
  left, `audit-task.py unblock <id> --reason` once they are spent. `tools/stream-cost.py` reads the driver's did-words for a fix task added, the landing
  and the lock release, so a driven sign-off with a fix task is no longer counted as task cycle.
- **No pipeline command makes the main loop read reference prose first.** `/audit:run`,
  `/audit:next`, `/audit:resume`, `/audit:phase`, `/audit:review` and `/audit:task` are cut to
  the step driver's loop and each verb's own command line. The rule a step needs is printed by
  `drive-phase.py` at that step - the dispatch's description, the high-risk confirmation, which
  answer to a red gate spends an attempt, the sign-off order and its reason, a held lock, any
  other stop, and an ADO echo a linked item is owed - and the agents carry theirs in their
  prompts. The README's followed table names each rule's step or prompt. What each verb writes
  and refuses, and why, moved from the command bodies into `reference/verbs-in-full.md`, a
  reference the plugin ships and no command reads first. The reference files stay as documentation, and now say that the
  driver performs their steps. `python3 tools/measure-context.py --gate` prints each entry's
  size against its ceiling.
- **`close-phase.py` commits the stamp it writes.** The phase's `mergedAt` and stored `done`
  used to stay as uncommitted edits in the parent's tree after a landing. They are now committed
  there through `commit-audit-state.py` (and `commit-manifest-index.py` in a sharded plan), with
  the subject `landed on <parent>`. When the parent is checked out nowhere and the main tree holds
  the phase branch, the commit goes on that branch and the parent is fast-forwarded to it. A stamp
  in a tree holding any other branch is left uncommitted, and the output says so. A re-run commits
  a stamp an earlier landing left uncommitted. If a commit verb refuses, the run exits 1.
- **The phase reviewer's brief names the filing command even when no task is owed its
  answers**, with an empty `tasks` list, so the step driver can read the review from the filed
  return.
- **Without a `review.perTask` key, no reviewer runs per task any more.** The default is `phase`.
  `audit-task.py done --commit <sha>` records the task's intent as `deferred` and refuses every
  `--intent` word, writing nothing - `not-asked` included, except on a task `add --fixes`
  recorded as a fix task. The step driver (`drive-phase.py`) dispatches no per-task reviewer
  and still records each task's gate before its close. The phase review answers each task at
  sign-off; `/audit:phase signoff` writes those answers onto each task's `intentCheck` and
  **refuses, under `--verdict skipped` as under `passed`, while a task that records a commit
  lacks them**, and `close-phase.py` refuses its own merge on the same reading - of the plan it
  is handed, of the copy on disk in the worktree holding the branch, and of the copy the branch
  tip brings in. Where a task's key reads `phase`, it also refuses a tip whose copy records no
  sign-off verdict, since a task's close reaches the branch only with the sign-off commit, and
  a tip whose copy cannot be read when the plan is versioned (inside the git root, not
  ignored, and committed at the parent or at the phase's `baseRef`); a plan git never commits
  is asked through its copy on disk instead. It does not ask a task that no longer records its commit, a merge made by hand or through a
  pull request, or who filed the phase return; the plugin README's followed table names each.
  A phase already under way when you upgrade reads the new default too. **To keep a reviewer
  per task, set `"review": {"perTask": "always"}`** in `.claude/audit.config.json` - before
  upgrading if a phase is in flight. That is not the last release's behaviour: a close with a
  commit is still held to the filed-return rule in the next entry. This ships in a minor release by the maintainer's decision;
  `COMPATIBILITY.md` records it as a named exception to the promise that a new key never
  changes behaviour for a config that does not set it.
- **A close with a commit needs the review behind it, under every `review.perTask` value.**
  `audit-task.py done --commit <sha>` used to accept a typed `--intent matches`, or no `--intent`
  at all. Under `always` and `signals` it now exits 2, writing nothing, unless the reviewer's
  return is filed for the task's current start, or the close says `--intent not-asked
  --intent-basis "<why>"`. `COMPATIBILITY.md` records the change.
- **The plugin's verbs print one success line by default**, naming what was done and the record
  written; `audit-task.py` follows it with any gate basis, `ready now` command and warning about
  the id it wrote. `--verbose` prints the text each printed before, and a script that read the
  old lines passes it.
- **A stamp no longer goes stale when the only paths that moved are ones this plugin's recorders
  write** - a filed return, a recorded gate. This loosens `stamp-verification.py compare`:
  a change to those paths between a stamp and its comparison is not reported.
- **`done --no-change` is refused when one of the task's declared files changed since its
  start**: a commit since the HEAD its `task.start` row records touching one, or an uncommitted
  change to one. Without that row the span starts at the phase's `baseRef`, cut by `startedAt`,
  and leaves out a commit another task records as its own. Each declared file is read relative
  to the git root, as the task commit stages it, so a repository in a subdirectory of the
  project (`gitRoot`) is asked the same question; a declared file outside the git root is named
  as not asked. A task with no commit is never asked for review answers, so the claim is
  checked against git instead.
- **`close-phase.py` leaves the stamp uncommitted when the tree holds other pending changes**
  to the plan file, the journal or the evidence that this landing did not write, and says so.
  The audit-state commit stages each of those whole, so committing there would carry another
  session's work under a subject saying the phase landed.
- **`/audit:status`, `/audit:report` and `/audit:usage` refuse when the config names a manifest
  they cannot use.** A `.claude/audit.config.json` that does not parse, or whose `manifestPath`
  names a file that does not exist, makes each of them exit 2 and print the same refusal
  (`_manifest_io.describe_unresolved`): every place it looked, what it found there, and the ways
  forward. None of them falls back to `docs/audit/audit-plan.json` in that case, because that
  is a different plan from the one the project points at. For `/audit:usage` this replaces
  rendering with no plan, which read `meta.usage` off nothing and so showed equivalent cost for a
  project whose plan sets `showCost: false`. With no config and no plan at the default location,
  `/audit:usage` still renders the ledger and says it has no plan, and `/audit:status` and
  `/audit:report` exit 2 naming where they looked. A plan that is found but cannot be loaded -
  it does not parse, a shard of a sharded plan is missing, or an explicit argument names a file
  that is not there - makes all three exit 2 with the same `cannot read/parse <path>` line;
  `/audit:usage` used to render that case with an empty plan, whose `showCost` defaults to on.
- **`/audit:usage` prints no dollar figure when `showCost` is false.** The cost-band thresholds
  and the routing advice's re-priced figures were printed regardless of the setting, unlike the
  totals beside them. With `showCost` off the band line names its basis and says the thresholds
  are withheld, and the routing advice states its saving as a share.
- **`/audit:usage --json` keeps its cost fields beside `showCost`, which the payload now carries
  at top level.** `showCost` is a render setting - the schema describes it as rendering
  equivalent API cost alongside token counts - so a machine consumer deciding whether to print a
  dollar figure needs the setting next to the data, not withheld with it.

- **The first-contact commands no longer hand their script a `<manifestPath>` placeholder.**
  `/audit:status`, `/audit:usage`, `/audit:report` and `/audit:next` used to leave the model to
  fill the manifest path in, and a command that reads no reference stating the default got a
  guess, said out loud. The scripts now find the manifest themselves, and
  `_refs.manifest_placeholder_drift` reports a command line that hands a self-resolving script
  the placeholder, including one written over backslash-continued lines.

- **`audit-task.py done` and `close-phase.py` refuse to close over a verdict that no longer
  holds** — except where there is no measurement to vouch for in the first place: no run is
  recorded under the gate, the newest row answers `empty-gate`, the phase's branch has already
  landed, or the newest green is stale behind a sign-off's `--no-evidence-reason`; none of those
  refuse. Both used to exit 0 over a newest gate verdict that had gone red, or that no longer
  covered the declared files' current content; `done` now exits 2 and `close-phase` exits 1,
  naming the refusal `_verdict_binding.close_refusal` found. Both take
  `--override-verdict "<why>"` to close anyway, which journals the override as
  `audit.verdict.close-overridden` rather than closing silently — unless the override itself
  cannot be recorded: with `journal.enabled` false, `done` still exits 2 and `close-phase` still
  exits 1, refusing rather than closing with nothing to show for the exception; if the journal
  row fails to write, `done` rolls back every write and exits 1 instead of 2, and `close-phase`
  exits 1 having merged or written nothing. A sign-off given no `--no-evidence-reason` now drops
  an earlier `review.noEvidenceReason` instead of letting it outlive the sign-off that recorded
  it and excuse a later landing over a verdict that one no longer backs.

- **A panel URL without its session token now answers 403.** The panel page carries the
  per-launch token substituted into it, so `GET /` is held to the same token check every API
  call already was; before, a request that passed only the host check was handed the page and
  the token in it. The refusal is plain text, because a person reads it in a browser tab: it
  says where the full URL is (`/audit:panel status` for whether the panel runs,
  `.claude/audit-panel.json` for the URL itself, or a relaunch) and echoes no token. The URL
  `--status` prints is redacted and does not open the page; `commands/panel.md` says so, and
  that the browser was opened with the full one.

- **One price table per project, chosen the same way on every surface, and every printed cost
  priced at read time by the table its phrase names.**
  - *One precedence.* The report and its Markdown twin, `/audit:usage` and its `--backfill`,
    `/audit:status`, the panel and the meter hook all ask `usage_ledger.resolve_pricing`: the
    plan's `meta.usage.pricing` when it declares a non-empty table, else the config's
    `usage.pricing`, else the shipped table. **The meter and the panel used to read only the
    config**, so on a project that declares a table in both places they now price at the plan's
    table where they priced at the config's.
  - *The plan's table is laid over the shipped one.* A table in `meta.usage.pricing` used to be
    taken as written, so a model it did not name was priced at that table's own fallback; it is
    now laid over the shipped table model by model, the way the config's table already was, and
    a model it does not name keeps its shipped row.
  - *The shipped rates changed.* The shipped table carries the official rates as of its
    `pricingAsOf` (2026-10-06) with the page they were read from, adding rows for models it did
    not name and lowering `claude-sonnet-5`'s; a project that declares no table sees its costs
    move with it.
  - *Costs are priced at read time.* A ledger row still stores the cost it was priced at when
    written, and the ledger is never rewritten, but every surface now prints the resolved
    table's price for each row's tokens rather than the stored figure, so changing a table
    reprices what is printed. A row that cannot be priced again keeps its stored figure, and
    the rate phrase beside the cost counts those rows; the meter hook's outlier advisory and
    session line carry no rate phrase and instead say how many of those rows the figure they
    print rests on.
  - *One date for the price table on a page.* The report's stale-price notice is dated from the
    table the resolver chose and names it in the same words as the cost line; a
    `meta.usage.pricingAsOf` beside no `meta.usage.pricing` no longer raises a notice about a
    table that priced nothing. The report's usage payload drops its separate `pricingAsOf` and
    the panel's drops both `pricingAsOf` and `pricingAsOfDeclared`, neither of which any panel
    script read — the date beside a panel cost is `pricingBasis.asOf`, the same resolved answer
    the report and the meter hook already name theirs from.

  **Against `COMPATIBILITY.md`.** No precedence that document had written down changes: its list
  under *When two keys can express the same thing, which one wins is written down* named only
  `planGate` over `enforce`, and this release adds the pricing order to it. But its version
  table names *a changed precedence* as what a MAJOR carries, and on the meter and the panel
  which of the plan's and the config's tables wins did change, as did how a plan table that
  omits a model is priced. The shipped-rate change is the case its *Not promised* list names
  (*That a default value is frozen*), and printed output is outside the document. Whether this
  release is therefore a major is the operator's call, and is not decided here.

### Fixed
- **The executor brief prints a test command that can run.** Under `executor.runsGate: own-tests` it printed `run-test-gate.py ... --own --quiet` even when no gate entry of the task's own selects its `tests.add` file, a run that can only answer that it has nothing to run; it now prints that command only when the task's own gate selects its tests, else the gate's command naming the test file, else that no entry names it. The briefs also no longer repeat the hand-back instruction `submit` already prints.
- **A task whose intent reads `deferred` is listed as still owed its phase review.**
  `_status_facts.intent_unanswered` counted `deferred` as an answer, so `/audit:status` and the
  sign-off verb's output dropped such a task from the list of done tasks with no intent answer.
- **The meter's outlier advisory no longer counts a kept ledger row from outside the task
  it is warning about.** It used to sum `ledger["kept"]` over every row the ledger holds, so a
  row that kept its stored figure on some unrelated task inflated the "N ledger row(s) keep the
  cost stored when written" clause beside a figure that never summed that row at all. It now
  counts only the warned task's own rows, plus — on the relative basis — the completed tasks
  `cost_bands()` read to calibrate its percentiles; the absolute basis reads no task's history
  at all, so it extends no further than the task itself. The session line was already scoped to
  the session's own rows and is unchanged; a case now locks that in.
- **The panel's Usage-tab CSV export drops `costUSD`, header and cell together, when `showCost`
  is off** — the same rule `report/exports.js`'s `usageCsv` already applies, so a file saved
  from either surface never carries a dollar figure the screen was configured to withhold. The
  `/api/usage` payload keeps its cost data regardless: it is the page's own, token-protected
  data source read over localhost by the same tab about to render it, never a file a reader
  saves and hands around.
- **The Settings help for `usage.pricingAsOf` said an unset field leaves BOTH the report and
  the Usage tab calling the rates undated, which is true only when the project's own
  `usage.pricing` table is the one in force.** It now says what `rate_basis_phrase` actually
  does: the field dates this project's own table and nothing else, it is printed only when that
  table is the one that priced the rows, and "rates undated" is never said of the shipped
  table, which already carries its own date.

- **A stamp now goes stale when a sibling rewrites a file the task does not declare.**
  `stamp-verification.py compare` answered `current`, exit 0, after an already-dirty undeclared
  file was rewritten: the three identity fields record HEAD, the declared files' contents and
  WHICH paths were dirty, never the other files' bytes. A stamp is now version 2 and carries a
  `content` field, which is `_tree_stamp.content_digest` over the tree with the paths this
  plugin's recorder writes left out (`_evidence_io.recorded_paths`, derived again at compare
  time from the manifest the stamp stores). It also carries a bounded per-path list of the
  dirty set, so a stale answer prints a `moved:` line naming the path that moved; over the
  bound (`_tree_stamp.DIRTY_PATHS_LIMIT`) the list is not kept and the line says so. A
  version-1 token still compares, on its three fields, and says that it carries no content
  field. Gate rows are unchanged: `dirtyDigest` and the row shape `tested_state` writes do not
  move. `reference/execute-task.md` lists the new field and its limits.

- **A launch killed while writing the pidfile no longer leaves its token in an untracked
  file.** The pidfile is written to an `audit-panel.json.tmp-*` sibling and renamed into
  place; a launch killed between the two left the sibling behind, outside every ignore rule.
  The panel's own `.claude/.gitignore` rows now cover that name, and the next launch or
  `--stop` removes any such file, warning on one it cannot. A pidfile an older build left at a
  wider mode is narrowed to owner-only when `--status` or a launch that finds a panel already
  running reads it, on POSIX; the docstring claiming owner-only now limits that claim to POSIX.

- **The demo recorder's after-take report names both places it searched when nothing was left
  behind, and states an isolated take's config removal only after checking it.** An empty report
  used to name only the config directory, dropping the trust file entirely whenever
  `CLAUDE_CONFIG_DIR` is unset and the two sit apart - the global config's trust entries live
  beside `HOME`, everything else the take writes under `HOME/.claude`. It now names both. Under
  an isolated take the report used to assert the kit's config was "removed" before the kit's own
  cleanup ever ran; `tools/capture-demo-gif.py` now removes that take's own config directory and
  checks it is gone before printing the line, and says so when a removal cannot complete instead
  of claiming one happened.

- **A verb that writes a phase shard no longer copies `priority` into it (BUG-17).**
  `audit-task.py start`, and every other verb that writes one phase shard, wrote the assembled
  phase back whole, so the index-only `priority` field landed in the shard body, where nothing
  reads it, and `validate-manifest.py` warned about it on every later run. Every writer that
  turns an assembled phase into a shard body now goes through one function,
  `_manifest_io.shard_body`, which leaves the index-only fields to the index. The panel's
  write-back is one of those writers.

- **The HTML report no longer scrolls sideways when a plan holds long free text (BUG-22).**
  The carrier was a one-line evidence chip holding an accepted commit's reason. Plain-text chips
  and wide detail cells now wrap, and title words are no longer split in the middle of a word.
  `tools/check-report-interactive.mjs` now plants very long content into every rendered table of
  every report it checks. What remains open is stated: a task title holding an unbroken token
  longer than the window still widens the page.

- **Windows: cost records appended while `--backfill` rewrites a month are no longer lost.**
  Windows refuses to replace a file another process holds open, and the rewrite's retry erased
  any row the metering hook appended in the meantime. Appends and the rewrite now share a
  per-month lock file beside the month's ledger (`usage_ledger.lock_month`). A rewrite that
  cannot carry the rows appended during it reports that month as failed instead of as written,
  and `--backfill` exits non-zero naming it. A filesystem that refuses locks outright does not
  stall the metering hook: the append goes ahead without the lock, and a busy lock is waited on
  only for a bounded time (`MONTH_LOCK_WAIT_S`).
- **Windows: the audit trail, the evidence rows and the cost ledgers are written with LF on
  every platform, and a phase lands on Windows with its landing record committed.** These files
  were appended in text mode, so Windows wrote CRLF into the committed journal, and
  `close-phase` then judged the journal changed and skipped the landing record. A journal an
  older version committed with CRLF still lands, and its hash chain still verifies.
- **Windows: `close-phase` reads a committed symlink from git.** Under git's Windows default a
  symlink is checked out as a plain file holding the target's path, so the landing check
  fingerprinted that text and refused a phase whose gate had been green as moved. Links are now
  identified by their mode in the committed tree and followed to the file they name. Declared
  paths are passed to git literally (`--literal-pathspecs`), so a file whose name starts with
  `:` is not read as a pathspec.
- **Windows: `examples/panel.sh` finds its own folder when launched through a backslash path.**
  It used to fall back to the working directory, miss `panel-server.py` and exit with an error.
- **Windows: the red-first helper reports native paths, and links dependencies as directory
  junctions when symlinks are not allowed.** It took git's forward-slash top-level path as a
  filesystem path, so the basis it printed named a path in mixed separators. Without symlink
  privilege it now uses junctions and hard links, copying across volumes, names the link kind in
  the basis, and removes its own junctions before removing the throwaway tree, reporting any it
  could not remove.
- **Every text file in the repository checks out with LF on every platform.** Only a few paths
  were pinned before, so a Windows checkout with git's default line-ending conversion loaded the
  plugin's command and agent text with CR bytes. A repo-wide `* text=auto eol=lf` rule in
  `.gitattributes` now pins them, binary files untouched, and `tools/measure-context.py` fails
  naming any tracked text file that would not check out with LF.
- **For contributors: the selftest sweep and CI hold on Windows.** Suites that wrote CRLF
  fixtures, assumed POSIX file modes, wrote without naming an encoding, or left read-only git
  objects behind were fixed; the slowest suites run their blocks side by side through one stage
  runner in `plugins/audit/tests/_harness.py`; every CI job has a time bound that
  `tools/gate-parity.py` checks; and the screenshot gate fails with the last step it reached
  instead of hanging silently.

## [3.1.0] - 2026-10-05

### Added
- **A sign-off's review findings are recorded by a verb: `audit-task.py finding`,
  `resolve-finding` and `correct`.** The findings sign-off step 1 records were a hand edit of
  the phase shard: no lock, no journal row, and a severity outside the vocabulary written with
  nothing to refuse it. `finding <phaseId> --findings-file PATH|-` records a review's whole
  findings array in one write, and `--severity low|med|high --file <path> --issue TEXT
  --resolution TEXT` records one; each finding takes the schema's shape with the id allocated
  as `<phaseId>-R<n>`, a missing field or an unknown severity is refused before any write (a
  batch whole), each finding journals `review.finding`, and a phase that has already landed is
  refused. `resolve-finding <findingId> --fix-task <taskId> [--commit <sha>]` records the task
  and commit that fixed it - the fix task must be done, and its own recorded commit is the one
  written - and journals `review.resolve`; `reopen` of that task takes the commit back off the
  finding. `correct <phaseId> [--review-outcome TEXT] [--summary TEXT]` rewrites a signed-off
  phase's text with a `review.correct` row and reads no `--verdict`. Every writer of
  `review.outcome`, `signoff --review-outcome` on both paths included, ends it with a
  `[findings: ...]` severity tally derived from `review.findings`, whose last clause counts the
  findings with a recorded fix commit and nothing else, so a typed count cannot disagree with
  the list. A journal row shortens a long outcome from the middle, so the tally stays visible.
  `reference/phase-signoff.md` step 1 names the verbs.
- **Phases built on one branch sign off as a group: `audit-task.py signoff P1,P2 --branch <name>`.**
  Phases whose work sits on one combined branch record no `branch` or `baseRef`, so the single
  sign-off had no diff to review and `close-phase.py` no name to land. `--plan` prints the whole
  sign-off with the command each step runs; `--bind` records each member's branch and the point it
  left the parent as `baseRef` first, so the sign-off's invariants run grades them; the review is
  scoped by the tasks' commits, and every commit the branch carries past its fork must be one of
  them or a member's journaled audit-state or index commit; one gate run owns every member's files;
  the record writes every member in one write, all or nothing, and gives the non-carrier members the
  carrier's evidence pointer with `gradedBy`, which `--fail-on no-test-evidence` and the evidence
  rows read; and one `close-phase.py --branch` per phase lands it, every one but the last keeping
  the branch. A `--branch` that is the members' parent is refused.
- **`run-test-gate.py --also <phase,...>`** makes one phase-scope run own the union of the named
  phases' files, so a rewrite of a file only another member declares reads `gate-mutated` instead of
  passing beside it. Additive: without it nothing changes.
- **A phase's gate has a declared default and a declared way to narrow it: `meta.phaseGate`.**
  `/audit:phase add` (and a task's own derivation) used to default to every `meta.buildCommands`
  key with no way to keep one out short of retargeting every phase by hand afterward.
  `{always, exclude}` fixes the DEFAULT rather than one phase's gate: `always` puts named keys
  first, `exclude` leaves named keys out (an entry in both stays IN — `always` outranks
  `exclude`), and absence is today's behaviour exactly. `meta.gateBudgetMs` is the matching
  advisory cost budget, read by `/audit:doctor`'s new gate-economy row against a gate that has
  never failed, naming the entries costing more than the budget and the retarget/exclude/always
  remedy for each.
- **`/audit:doctor`'s gate-economy row**, printed after `gate patterns`: a gate `gate patterns`
  already calls a candidate to drop, graded on its recorded cost against `meta.gateBudgetMs`. No
  budget declared is an OK row saying so; an unmeasured step is named on its own line rather than
  folded into a passing count.
- **`/audit:phase retarget --gate-drop <entry>` and `--gate-set <entry> ...`.** `--gate-set`
  replaces a phase's gate with an explicit list and refuses the empty one (`--gate-clear` is the
  declared route to that); `--gate-drop` removes one named entry from the current gate rather than
  restating the rest of it. `--gate` still REPLACES the gate outright, as it always has.
- **`PHASE GATE RAN NO SUITE` and the `excluded:` line.** A phase-scope gate run now says when
  none of the steps it actually ran carries a recognised test runner's summary
  (`suiteReader`), and names only the `meta.buildCommands` keys `meta.phaseGate.exclude` left out
  of THIS run — never the whole declared list, so a phase whose `testGate` still runs a
  since-excluded key is not told it skipped a suite it in fact ran. Neither line moves the exit
  code; `validate-manifest.py` gains the matching 'phase gate runs no suite' warning.
  `tests.gateBasis` gains `gate-only-no-suite`, for a `gate-only` task whose own files name no
  suite path to narrow to.
- **`/audit:task add --failing-from <runId>`** gates a fix task on the suite(s) a red run's own
  steps NAMED as failing, unioned with whatever the task also declares in `--tests-add`, in the
  phase's path-scoped spelling. `tests.gateBasis` records `failing-from-run:<runId>`; a run that
  named no suite falls through to the ordinary derivation, with the reason printed first.
- **`--failing-from` pins each named suite to one path from the project root before it gates
  on it.** A runner may name a suite relative to its own directory, and that spelling, written
  into a gate run from the root, opens no file. Each spelling is normalized first: an absolute
  path inside the project is made relative to it, and one outside the project is refused, so a
  machine's own path is never written into a plan. It is then resolved against the tracked files
  (`git ls-files`) by `_evidence_io.resolve_named`, which answers only for a single match — so a
  spelling that exists from the root but has deeper tracked twins is ambiguous. When git cannot
  list the files, a spelling that exists from the root is kept as written. A suite that matches
  no file or several, lies outside the project, resolves to a path holding a control character,
  or is off disk while git cannot list the files, narrows nothing: the gate becomes the entry of
  each step the run failed on, so the failure the task fixes is always inside its gate, and with
  no step name recorded it is the phase's wide `testGate`. The reason is printed on the add's
  `gate:` line.
- **`run-test-gate.py <m> <P> --task <T> --own [--quiet]`** runs a task's own tests through the
  same bracket and coverage answer as the recorded run, writes no row and no pointer, ever, and
  keeps its whole output on disk under `<logsDir>/gate-raw/`, in a file named from the run id
  (printed as `raw log:`) rather than spending a subagent's context on it. `--record` and `--reconcile` are refused
  alongside it — there is nothing here for either to act on.
- **`audit-lookup.py <manifest> run <runId|latest> [--phase <id> | --task <id>] [--json]`** —
  the bounded evidence-ledger row a background gate's verdict is read back from, never re-derived
  from a truncated terminal. A gate expected to outlast the Bash tool's foreground bound runs
  under `run_in_background`; the row is written before the run's own banner prints
  (`evidence: recorded <runId>`), so the verdict is durable the moment that line exists.
- **`stamp-verification.py red` proves a red-first without touching the shared tree.** The executor
  brief used to prove a red by undoing the fix in the working tree for the length of the run, which a
  host refused beside a sibling's uncommitted work. `red --manifest M --task T -- <cmd>` checks HEAD
  out with `git worktree add --detach` into a temp directory, copies the task's test files over it,
  runs the command there, removes the throwaway in a `finally` and checks git no longer lists it, and
  prints the `redFirst` block the executor returns. `--introduces SYM` is where "the task introduces
  the symbol" is decided. The executor, reviewer and `execute-task.md` briefs point at it.
- **`/audit:task` has verbs for what operators were hand-editing.** `move <taskId> --to <phaseId>`
  performs the procedure `commands/task.md` used to describe as Edits: the new id from the
  allocator `next-id task` prints, every reference rewritten (dependencies, `fileIndex`, a bug's
  `taskId`, parked proposals), `movedFrom`, a `task.move` row, revalidated and rolled back on
  findings, in both layouts. `block <taskId> --reason` sets a task blocked with the reason in a new
  `blockedReason` field and a `task.block` row (the next `start` clears it), for a dependency no id
  can name. `note <taskId> --text` appends a dated `{at, text}` entry to a new `notes[]` - the one
  addition a started task takes, since `scope --description` refuses one. `reopen` is now listed in
  `commands/task.md` beside them.
- **A close whose answer was "nothing needed to change", and an intent question skipped on
  purpose.** `done --no-change --reason` closes a started task with no commit, recording the reason
  and the HEAD it examined in `outcome.noChange`; `/audit:doctor`'s no-SHA warning leaves such a task
  out and names it on its own line. `done --intent not-asked --intent-basis TEXT` records an intent
  question deliberately not put, and is refused without its basis. Sign-off and `/audit:status` (on
  a phase whose sign-off is due) now name the done tasks carrying no intent answer at all, which
  nothing read before.
- **`add --dry-run`** builds the task and validates the plan with it in memory, and writes nothing.
- **The manifest merges by record: `/audit:layout merge-driver install`.** Every writer appends at a
  list tail, so two branches that each add a different phase, task, bug or `fileIndex` row conflicted
  on the same lines — in both layouts, because sharding keeps a phase RUN in its own file while every
  added record still lands in the index. A field report measured the conflict on every branch that
  ran a task, in a single-file plan of a few hundred phases where a human cannot tell that hunk from a
  real one. The new git merge driver (`scripts/manifest/merge-manifest.py`, over
  `_manifest_merge.py`) matches records by `id`, merges `fileIndex` rows as sets, and produces the
  same bytes whichever way the merge runs, because phase order is execution order. What stays a
  conflict is what a person must decide — one field changed two ways, a delete against a change, the
  same id minted on both sides (never renumbered) — and it is shown as a marker block around that
  record alone. A merged single-file plan is revalidated, and only a finding neither side had fails
  it. `install` writes two `.gitattributes` lines, one git config key per clone and a shim under the
  git dir that survives upgrades; every failure path — a moved plugin, a driver that dies before
  writing, unreadable JSON — leaves git's own line merge with markers, because a git merge driver
  that fails without writing leaves the file as your side with no markers at all. `status` and
  `uninstall` read and undo each piece.

- **Ids two branches cannot both mint.** Every allocator is max+1, so two branches from one base
  minted the same next bug, task or proposal id, and the record merge can only report that - which
  side keeps it depends on which was published first. Off the development branch those ids now carry
  a three-character branch suffix (`BUG-12-k7m`, `P60.6-k7m`, `PROP-3-k7m`); on the development
  branch, on any branch a phase names as its parent, and on the branch `origin/HEAD` names, ids are
  exactly what they were, and a repository with no trunk branch at all mints none. The number
  ignores the suffix, so ids keep their order. `audit-task next-id bug|prop` prints the id for the
  two records written by hand, so the model no longer computes max+1 itself. The bug and proposal
  patterns are widened, so every existing manifest still validates; **an older plugin does not
  accept a suffixed id**, so a team should upgrade together.
- **Phases are minted on the development branch, and `/audit:phase add --park` is how a phase
  branch defers one.** A phase id is a branch, lock and shard name, so it is the one id with no
  suffix; new work found on a phase branch is parked as a proposal (`PROP-<n>-<suffix>`, its phase
  id reserved) and materialized after the branch merges. A live `add` on a phase branch is never
  refused - the first one on a branch warns and names `--park`, once, read from the `phase.add`
  journal rows, which now record the branch. On a phase branch the parked proposal reserves a
  placeholder (`P<n>-<suffix>`), so two branches parking one each no longer reserve the same
  `P<n>` - found by probe, where the merged plan carried a clash the driver reported as a
  conflict. `/audit:propose materialize` mints the real id and renames the placeholder and every
  reference to it across the plan. Sign-off lists the proposals a phase branch parked once it
  lands, with the `materialize` command for the parent branch.
- **`merge-manifest.py resolve <plan> --renumber ours|theirs`** (`/audit:layout merge-driver
  resolve`) for the collision a suffix cannot prevent - two clones minting on the development
  branch. It renumbers each id both sides minted on the side the user names, with every
  reference, and merges again; in the sharded layout it reads the three plans from the merge's
  commits, because a phase minted on both sides may conflict only in its shard.
- **With several phases running, `/audit:task add` without `--phase` takes the phase whose
  branch is checked out**, instead of refusing - three developers on three phase branches.
- **`/audit:doctor` measures what the layout has cost, instead of a phase-count threshold.** The
  `merge driver` line replays the repository's recent merges whose two sides both changed the
  plan with `git merge-tree` and git's own line merge, says how many conflicted in it, and warns
  with the install command when that number is not zero and the driver is absent. A field report
  asked for a hint at "say, 50 phases"; the number that decides it is the conflicts, and the
  history holds it.
- **`audit-task next-id bug|prop|task --phase <id>`** gives the records the model writes by hand
  (a bug, a parked proposal, a fix task, a moved task) the allocator's id, suffix included.
- **`/audit:phase signoff <phaseId> --verdict passed|skipped --summary TEXT`** records a phase's
  sign-off - the verdict, the review outcome, the summary, the claim released, a `phase.verdict`
  journal row - under the index lock with revalidate-or-roll-back. It refuses open work, a
  task-less phase, a second sign-off and a closed phase. `reference/phase-signoff.md` runs it where
  it used to say "set `phase.status = done`".

- **`/audit:version`** says which build is running and whether a newer one is published: the
  running copy's version, what its marketplace offers and whether that marketplace auto-updates,
  every installed copy by project (older ones marked), and the newest GitHub release - each line
  naming where it was read, and a source that could not be read saying why. When a newer release
  is out it prints the update commands and exits 1. The release check is the plugin's one
  outbound request (`SECURITY.md` -> *Outbound network*); `--offline` skips it.

- **`/audit:phase settle` stores every derived value a plan carries stale.** A phase's status and
  a linked bug's `fixed`/`fixedIn` are derived, and nothing stored them, so every signed-off phase
  kept `in_progress` or `pending` on its shard and index stub and every fixed bug kept `triaged` -
  right for every surface that derives, wrong for an older plugin's hooks, `jq`, an agent or a
  teammate reading the file. `audit-task.py settle` stores the derived phase `status`, bug `status`
  and `fixedIn`, and re-mirrors any index stub fallen behind its shard, under the index lock with
  revalidate-or-roll-back and one `plan.settle` journal row. It only moves a value towards what the
  derivation already answers: a stored `done`/`cancelled` and a person's `wontfix`/`not_a_bug` are
  never touched. `validate-manifest` now WARNS - never refuses - about a stored value its
  derivation disagrees with and about a stale stub, naming the command - one warning per record
  with an id-free body, so a plan carrying dozens collapses to a line per kind of move with a
  count and the `--verbose` pointer; `audit-lookup` answers a
  bug's and a phase's status from the derivation and prints `stored X, derived Y (basis)` where
  they differ.
- **`verify-invariants.py` and the invariant gate can count only what is new.** A long history
  carries breaches nobody will repair, and printing all of them on every run buried the one made
  today - an operator was left grepping for the day's SHAs. `--write-baseline` records the current
  breaches in `invariants-baseline.json` beside the manifest; once that file exists a run prints the
  new breaches and how many baselined ones are still reported, and exits 1 only on a new one.
  `/audit:status --gate --fail-on invariant-breach` reads the same baseline through the same
  `_invariants` functions, so the gate and the CLI give one verdict; its JSON keeps the full list
  as `allBreaches`, and its text names the baseline and what it counted on both paths. An entry
  is matched on its phase, check, subject and commit SHA - keys every check now returns beside its
  sentence, with the SHA resolved to the full id through git and a validator finding keyed on
  the code of the rule that raised it (every validator finding now carries one, and a lint fails a
  finding site without it), its locus and the ids it quotes, an allowed-values list left out -
  never on the printed sentence, so a reworded message or a
  count that moves between runs does not bring the flood back. An entry that no
  longer matches is printed with what git says about its commit and stays in the file; one whose
  check had a gap this run, or whose phase was not examined, is set aside with that reason rather
  than called repaired, and one read from a clone's own evidence (a reflog, the stash, a
  remote-tracking ref, the gitignored usage ledger) carries that clone's id - a random token kept
  in its git common dir, published whole, so it moves with the clone and no two clones share it (a
  byte copy of the git dir is the same clone); a write with a local breach and no id is refused -
  and goes stale
  only there. A rebase, squash or amend re-reports its breaches as new beside the old
  unmatched entries, and the output says so. `--write-baseline` refuses while a phase it covers is
  in flight, takes the `index` lock around its read-then-write and refuses a hold it did not take
  itself, keeps every set-aside entry and
  names each one it removes, and exits 0 once written (2 when refused, and 2 when a check raises); the baseline is a human's commit on the development branch, outside
  any phase commit. An unreadable baseline, one in the sentence-keyed shape an earlier build of
  this change wrote, or an explicit `--baseline` that is not there is exit 2 and trips the gate.
- **User tooling can share the cross-worktree lock: `audit-lock.py acquire user-<name>`.** The
  lock under the git common dir spans every worktree of a clone, but it refused every name except
  `index`, `usage` and `phase-<id>`, so a guard driving one backend from several worktrees had to
  invent a lockfile each worktree saw only in its own tree. `_locks.valid_name` now admits a
  namespaced `user-<name>` under rules `_locks.USER_NAME_RULES` states, printed by a refused
  `acquire` or `release`: lower case, digits, `-` and `_`, bounded length, and never a name whose
  own part is itself a lock name, so `user-index` or `user-phase-p1` cannot pass for the plugin's.
  A user lock excludes by holder: a second acquire from the same session and pid - which is what
  parallel subagents of one Claude Code session look like - is refused rather than answered as
  re-entry. `/audit:worktree` documents it as the lock worktree tooling shares, with a one-shell
  POSIX-shell recipe that runs under sh, bash and zsh - a test runs it under each where installed,
  and skips Git Bash on Windows, whose `$$` is not the pid the lock probes - and `/audit:doctor`
  advises an abandoned user lock by its own `--takeover` path.
- **A phase's sign-off gate can be DERIVED from what its own tasks already declare, rather than
  running the wide gate every time: `meta.phaseGate.mode` and `derive-phase-gate.py`.** With
  `mode` set to `"shadow"` or `"enforce"`, `derive-phase-gate.py <manifestPath> <phaseId>` narrows
  a path-scoped sibling task's own gate to a test-file set built from that task's `tests.add`, any
  `meta.coupling` entry whose sources overlap the phase's touched files, an import-graph listing
  (verified against the runner's own version answer, so a listing checked on one machine is never
  trusted on another), the paths changed since `phase.baseRef`, and the newest recorded failure's
  named suites — writing the result on `phase.testGateDerived` and `phase.testGateBasis`.
  **`shadow` records the derived gate beside the wide one and changes nothing about what signs a
  phase off; `enforce` runs the derived gate instead.** `run-test-gate.py` reads what
  `derive-phase-gate.py` wrote: an `enforce`-mode run prints a `NARROWED sign-off` line reporting
  the measured narrower set; when the derived step's own output did not name every suite the
  phase recorded, that step reads `could-not-run` with a `DERIVED RUN NAMED k OF N LISTED SUITES`
  basis rather than trusting its exit code, and the `NARROWED sign-off` line changes with it —
  it says the run certifies nothing about the derived gate, in place of the measured wording,
  never beside it; a `shadow`-mode run over a real failure prints how many of the failing suites
  the derived set would have listed. `meta.coupling` is learned and dropped by
  `audit-task.py couple --test <path> --sources <path,path> --basis-run <runId> --basis-head <sha>`
  and `uncouple --test <path>`, journaled as `coupling.learned`/`coupling.dropped`; a derivation
  run is journaled as `phase.gateDerived`. `/audit:doctor`'s new shadow-recall row reads the
  evidence ledger for two recall figures over every shadow run — suite-weighted test recall and
  run-weighted change recall — as the basis for deciding when a shadow phase is ready for
  `"enforce"`; nothing switches the mode for you.
- **The derived gate's own observations are configured under `meta.phaseGate.derived`, beside
  `spelling` (covered in its own bullet below).** `derived.listing.related` is a command carrying
  `{paths}`, filled with the shell-quoted union of the phase's own tasks' `files`, that lists —
  never runs — the suites related to those paths; `derived.listing.all` lists every suite the
  runner would collect, with no path filter, which is what "the full suite" means for this
  runner. Neither listing executes a test, and both are timed: the cost of each is recorded on
  `phase.testGateDerived`. `derived.runner` names a `meta.buildCommands` key, carried through
  only as the display label the printed `DERIVED` line and `testGateDerived` name the gate under
  — never resolved or run for a listing itself.
- **`audit-task.py couple` refuses a `--basis-head` git does not have and a `--phases` id the plan
  does not hold.** A SHA git cannot be asked about at all is written anyway and reported
  unverified, rather than refused, since a refusal there would be a claim about the SHA that
  nothing checked.
- **`meta.phaseGate.derived.spelling` is a second shape source for the narrowed gate, read only
  when no task in the phase carries a path-scoped gate entry of its own.** A sibling task's own
  entry is preferred over it — the runner has already accepted that one — so `spelling` is read
  second, never in its place. The template must carry a literal `{paths}` placeholder; one that
  does not is ignored, with the reason printed. Once read, `{paths}` is filled with the resolved
  test paths. A spelling shape left with no test path to substitute turns the gate wide under
  basis `derived-empty` too, with its own reason printed — a spelling carries no task gate behind
  it the way a sibling entry does, so an empty substitution is never narrowed to nothing silently.
  The printed `DERIVED` line and `testGateDerived` both name which of the two sources — the
  sibling task or the spelling — supplied the shape.
- **A gate re-pointed through a sibling's entry runs a path holding a space or a quote.** A
  derived phase gate, and a new task's gate built in the phase's path-scoped spelling, re-point
  a sibling task's own entry at other test paths; each substituted path is now quoted for the
  shell the gate runs in (`shlex.quote`), so it stays one word instead of splitting into words
  the runner cannot open. The sibling's entry is read as that shell reads it
  (`_manifest_phases.shell_words`), so a path it already quotes is recognised as a path and
  replaced, and every other word keeps its exact spelling. A path needing no quotes comes back
  byte for byte, so every unquoted gate reads and re-points exactly as before.
- **An ALL-listing naming no suite turns the derived gate wide, with `phase.testGateBasis:
  derived-empty`.** When the ALL listing ran, exited clean and named no suite, the derivation
  widens to the phase's ordinary wide gate before anything else runs — coupling, the related
  (import-graph) listing, changed-since and last-failed are none of them consulted in that case,
  since a listing that already said "nothing" is not evidence for a narrower guess; the basis
  line says why. This is one of two ways `derived-empty` is reached — the other is the
  spelling-sourced shape left with nothing to substitute, in the bullet above.
- **`meta.fullGate`, `phase.mergedHead` and `phase.mergedHeadAt`: a third gate beyond a task's
  own and a phase's sign-off gate, and the commit ancestry is asked about for a phase's merge.**
  `meta.fullGate` names the `meta.buildCommands` keys the whole product is measured against —
  the full suite, coverage, an e2e pass — never narrowed to one phase's or one task's files.
  `phase.mergedHead` is written into a plan only by `close-phase.py` (the demo generator stamps
  its own fixture) and has two readings, which
  `phase.mergedHeadAt` tells apart: without it, the commit on the parent's first-parent chain
  that brought the phase branch's tip in — the tip for a fast-forward, the merge commit for a
  direct merge, the parent's merge of an intermediate branch for a nested one — recovered from
  git rather than read off the parent's head, so a hand merge closed later records the same
  commit a close at the merge would have; with it, the parent's head at that moment, recorded
  after the fact with the branch gone. All three are additive: absent means today's behaviour
  exactly, and nothing is ever provisional for lack of any of them. `_manifest_vocab.VERIFIED`
  is the one word every surface renders for "tests passed" at each place a gate can mean that —
  a task's own gate, a phase's sign-off gate, and the full run — and `FULL_STATUS` is the
  vocabulary a merged phase's full-gate status answers with.
- **`close-phase.py` records the `mergedHead` a merge was recorded without.** A re-run over a
  phase whose `mergedAt` is set and whose `mergedHead` is not writes the head once, journals
  `phase.mergedHead.recorded`, and never replaces a head already recorded. With the branch still
  there it is the recovered commit above. With the branch gone it is the parent's head, written
  with `mergedHeadAt` and only when every task commit the phase records is contained in it — a
  rewound parent, a squash merge or a phase recording no task commit is refused, and the phase
  stays unknown. That check proves the parent's head holds the phase's recorded work and nothing
  more: a wrong parent holding every recorded task commit passes it, and work no task recorded
  is not asked about. A recovered commit is held to every
  recorded task commit too, so a branch ref moved onto an older commit cannot record a head
  that predates the phase's work.
- **`run-test-gate.py --full [--record] [--writer NAME]` runs the declared `meta.fullGate`
  against the whole product and records a `scope: "full"` row with no phase or task subject.**
  The row is written before the summary prints, so a run cut off after measuring still leaves
  its evidence behind; `--writer` names a CI shard's own ledger file, winning over a session
  id. The commands come from `_evidence_io.resolved_commands`, the one resolver every reader of
  `meta.fullGate` shares, so a row is judged against the identical list it was measured against.
  The NARROWED sign-off line a derived-gate run prints now names `meta.fullGate` as what it
  still owes.
- **`_evidence_io.full_status` answers whether a merged phase is whole, provisional, unknown,
  or has no third place declared, from the evidence ledger alone.** Whole needs a green,
  measured, clean, verbatim full run whose head contains the phase's `mergedHead`, asked of git
  through ancestry rather than a string match; `/audit:status`, the report, the panel and
  `/audit:doctor` all read the identical answer and basis off this one function. Which phases
  are asked is one predicate too, `_evidence_io.merged_phase` — a phase carrying `mergedAt` and
  an id, never read off its status, so a done phase that never merged is not asked and a merged
  one is asked whatever it reads — so no two surfaces grade different sets.
  Full runs are walked newest first by the moment their `ts` parses to, never by comparing the
  stamps as text, and a run whose `ts` will not parse is walked last and never called the
  newest. Every answer also carries `wholeRunId` and `wholeRunTs`, naming the newest run that
  could bear whole at all, so a caller asking whether a run that counts has happened since a
  merge never re-derives which run counts. The panel's ancestry memo keeps an answer only when
  both commits are full SHA-1 or SHA-256 ids, because a branch, a tag or an abbreviated SHA can
  move, and never keeps a could-not-ask.
- **A full run whose row names no tested head cannot bear whole.** A full-scope row whose
  `testedState.head` is missing or blank is passed over when `full_status` asks whether a merged
  phase is contained, rather than answered as a could-not-ask, since no fetch or unshallow can
  supply a head the row never recorded. Beside a newer head-less run, an older run with a head
  that does not contain the merge makes the phase provisional, not unknown; an older run that
  contains it still makes the phase whole. When no full run can bear whole and the newest one is
  head-less, the phase reads provisional with a basis naming that run and giving the reason "the row names no tested head, so there
  is no commit to ask whether it contains the merge, and it cannot bear whole", and this
  repository's release guard refuses it as provisional with the full-run remedy,
  `/audit:review <phase> --full`. `wholeRunId` and `wholeRunTs` never name a head-less run. A
  green head-less run still counts as a measured full run: as the newest earlier one it is the
  bound for "merged since", so a later run's selection-miss question is reported as not asked
  rather than widened past work it already measured, and it ages a coupling in `/audit:doctor`.
- **`scripts/governance/import-evidence.py` brings a CI-recorded ledger shard into the evidence
  directory whole, after its hash chain verifies.** A same-named file with different bytes is
  refused; an identical re-import is a no-op; a shard is committed evidence, never
  authentication of who wrote it. A run is one run whichever file carries it, so a shard
  carrying a `runId` another ledger file already holds, or repeating one among its own rows,
  is refused with nothing written, naming each id and the file holding it (`duplicates` in
  `--json`). So is any import of a new file while the existing ledger cannot be read in full,
  since a run lost there could be one the shard carries again: the refusal names each file and
  the step
  that clears each cause. `_evidence_io.read_rows` gains `rowFiles`, the file each row was
  read from, at the row's own index — additive, every other key unchanged.
- **`scripts/governance/full-gate.py` is the one command a pre-push hook or a CI step reaches
  for.** It runs `run-test-gate.py --full --record` as a subprocess and exits with its code,
  exiting clean with a sentence when no `meta.fullGate` is declared so an undeclared third
  place never blocks a push. `/audit:review <phaseId> --full` runs this command.
  `docs/examples/azure-pipelines.yml` calls `run-test-gate.py --full --record` directly and only
  records; its red run is learned from after the shard is imported (see below).
- **`/audit:status --fail-on provisional` and `--fail-on stale-full-run`, opt-in conditions
  beside the existing test-evidence ones.** `provisional` trips on a merged phase the ledger
  has not yet certified whole; `stale-full-run` is the sharper claim that a run that could bear
  whole — the one `wholeRunId` and `wholeRunTs` name — was recorded after the phase landed and
  still does not contain it. A run that was red, repeated a verdict, counted nothing, ran on a
  dirty tree or ran other commands never makes a phase stale. "Landed" is `mergedHeadAt` when
  the phase carries one, since a head recorded after the fact is not the merge's own commit,
  and `mergedAt` otherwise; the sentence names which. The default gate is unchanged; the
  status table's tests column now says whether a merged phase is whole, provisional (naming
  when it merged) or unknown (naming why), and renders exactly as before for a plan with no
  `meta.fullGate`.
- **The report and the control panel each carry the VERIFIED line for a merged phase.** The
  report prints the phase's own sign-off alongside the third place's answer under each merged
  phase — its suite counts only when the sign-off recorded them — and the line wraps rather than
  widening the phase cell; the panel renders the same word and basis beside a merged phase's
  evidence, reading the identical `full_status` answer rather than recomputing it. When the
  ledger cannot be read, every merged phase reads unknown with the read failure as its basis,
  on both surfaces and in `/audit:status`, rather than carrying no line at all.
- **The scale demo shows whole, provisional and unknown.** `gen-demo-manifest.py` writes its
  fixture as a git repository, deterministic from the plan, so the demo's whole and provisional
  answers come from git's ancestry rather than from the fixture's say-so, and the earliest done
  phase records no `mergedHead` and reads unknown. `docs/demo-large.html` carries all three;
  `check-report-interactive.mjs` fails a page its fixture is built to show them on when one is
  missing, and `capture-screenshots.mjs --check` fails when any of the three is missing from the
  panel's payload, or is sent but painted without its full-run line.
- **`/audit:doctor`'s full-run row.** No `meta.fullGate` declared reads as an OK row saying so;
  a provisional merged phase is a warning naming the command that would settle it, an unknown
  one a warning naming why ancestry could not be asked, and every merged phase reading whole is
  one OK row naming the newest whole-bearing full run.
- **A committed evidence row keeps `outcomeBasis` and `derivedGap` for a step that could not
  run**, so a derived run that skipped a listed suite reads apart from a missing interpreter or
  a no-verdict signature; `audit-lookup.py run` shows both, and a passed step's row is
  unchanged.
- **`meta.muted`, a quarantine for a suite whose failure a bug already tracks, and the verbs
  that write it.** `audit-task.py mute --test <path> --reason TEXT --owner NAME --until
  <YYYY-MM-DD> --bug <bugId>` writes or extends one entry and `unmute --test <path>` lifts it;
  they are the only writers of the key, journaled as `test.muted`/`test.unmuted`. A mute naming
  no bug in `bugs[]` is a validator finding; one whose `until` (the last UTC day it holds) has
  passed is a warning naming the command to lift or extend it. `audit-task.py bug-add` writes a
  bug in the shape `/audit:bug add` documents, with the id `next-id bug` allocates and a
  `bug.add` journal row.
- **A muted suite is run and recorded, and its failure does not fail the run — only where the
  output proves the mute covers the whole failure.** The step keeps its exit and the names that
  failed, carries a `muted` marker on the evidence row, and prints a `muted:` line. The mute is
  honoured only for a direct call of a runner on `run-test-gate.py`'s `MUTE_RUNNERS` whose exit is
  its failed-tests code, whose tally equals the failures it named, and which reported nothing
  else failing; a package script, a task runner, a script file or a compound command keeps the
  gate red, and the `muted:` line says why. An expired mute, and a Playwright flaky count beside a
  muted failure, block as well. A Playwright `flaky` test is recorded on its step as an
  observation, whether the step passed or failed.
- **`meta.coupling[].lastCaught` and `audit-task.py couple --test <path> --caught <runId>`.** It
  records that an existing coupling caught a failure: the run must be a full run whose runner
  named the test failing on a step no mute excused, and the name must pin to this coupling alone
  among the coupled suites. It never creates an entry or changes its `sources`, and a catch no
  newer than the recorded one writes nothing, so `lastCaught` never moves back. Journaled as
  `coupling.caught`.
- **`/audit:doctor`'s coupling row.** A coupling naming a path git does not track, or one outside
  the repository, is a warning with the `uncouple` command; a coupling that has gone
  `UNCOUPLE_AFTER_FULL_RUNS` green measured full runs since it was last caught (or learned)
  is named a candidate for `uncouple`, with the constant printed as the basis. Nothing is ever
  removed for you.
- **`/audit:status --gate --fail-on unknown-full-run`** fails on a merged phase whose full-run
  answer is `unknown` — no `mergedHead` recorded, git unable to establish ancestry, or an evidence
  ledger that could not be read — and names each phase with the basis saying which. Previously
  `--fail-on provisional,stale-full-run` stayed green over such a plan. Opt-in; a plan with no
  `meta.fullGate` never trips it.
- **A full run records its selection misses on the row.** A suite the runner named failing at the
  third place that no derived sign-off gate listed, among the phases merged since the newest
  earlier measured full run, is kept as `selectionMiss` with its phases and sources, and the
  terminal prints a `SELECTION MISS:` line ending in the `couple` and `bug-add` commands that
  would file it, or in the reason none can be printed. A failure read only off the tail of the
  output is said to be unlearned instead, and a run with no earlier measured run to bound it, or
  one whose row names no head, says why nothing was asked.
- **A red full run through `full-gate.py` files what it taught, and still blocks the push.** For
  each selection miss the runner named it runs `couple` and `bug-add`, and for each coupled suite
  the runner named failing it runs `couple --caught`; a name that fits several coupled suites
  credits none of them. It learns nothing from a tail-read failure, from a run the runner did not
  record, or from a green run, does not re-file a miss an open bug already tracks, and does not
  couple a miss whose sources the row cut. The exit stays the runner's.
- **A red full run recorded elsewhere is learned from after it is imported.** CI records into
  its own shard and throws its checkout away, so `full-gate.py <manifest> --learn-from <runId>`
  runs no gate and applies the same learning to that row once it is in this checkout's ledger;
  `import-evidence.py` prints that command, never runs it, for each imported row that is full
  scope and red. It refuses a run id the ledger does not hold (naming any file it could not read
  in full), a row that is not full scope, and a green row, exit 1; a failed learning verb is exit
  1 too, and `--writer` beside it is exit 2. The printed line runs as printed from any directory:
  `python3`, then absolute paths. A suite a row lists as its own selection miss is never
  credited as that row's catch, so learning from the same run twice, or from two rows with the
  same miss in either order, files nothing new.
- **A runner's name for a suite is pinned to one tracked path by one rule.** A runner names a
  suite from whatever directory it was started in; `_evidence_io.pin_suite` pins that spelling to
  the one file `git ls-files` lists from the project that it names, and the selection-miss
  question, `full-gate.py`'s filing of a miss, the printed remedy and `add --failing-from` all go
  through it. Whether a row lists a suite as its own miss — the reading `full-gate.py`'s catch
  credit and `couple --caught`'s refusal share — is pinned the same way (`own_miss`). A name that
  fits no tracked file, or several, is never counted as listed: the full run prints
  `SELECTION MISS not asked of <name>: <why>`, naming the candidates, and `full-gate.py` still
  files that miss's bug with no `--files` and no coupling. A ledger read with losses bounds
  nothing: no miss is asked, and a `SELECTION MISS not asked:` line names the file. The remedy is
  printed as `python3 <path to audit-task.py> … <manifest> --project-dir <project>`, every path
  absolute and shell-quoted, so it runs as printed from any directory.
- **A mute does not hold in its own bug's fix task, or once its bug is closed.** A task run
  (`run-test-gate.py … --task <id>`) does not honour a mute whose bug names that task as its
  `taskId`, so a fix task's gate shows its own failure; and no run honours a mute whose bug is
  closed by its effective status, which `validate-manifest.py` warns about
  (`rules.muted.bug-closed`) with the `unmute` command. The step's `muted:` line gives the reason
  the failure blocks.
- **`import-evidence.py` takes its project from the manifest.** Without `--project-dir`, the shard
  lands in the manifest's own project (`_panel_write.project_of_manifest`), never the directory
  the command was typed in; with it, a manifest that does not sit under it is refused, exit 2, so
  one project's plan is never paired with another's ledger. `full-gate.py` finds its project the
  same way and hands it to `run-test-gate.py`, so a red run is learned from the ledger it was
  recorded into; a row it cannot find while some ledger file was read with losses names that file
  rather than calling the run absent.
- **The `--learn-from` command `import-evidence.py` prints names the manifest and the project in
  one resolved spelling, whatever the call shape.** A relative manifest, an absolute one, one
  reached through a link, and a `--project-dir` typed in another spelling of the same directory
  all print one pair. The manifest file's own name is not followed, so a manifest that is itself
  a link keeps its name. The manifest printed always sits under the printed `--project-dir`,
  including when a directory between them is a link out of the project (`<T>/docs/audit`
  pointing elsewhere), and that pair typed back as `--project-dir` is accepted rather than
  refused.
- **A run that muted a coupled suite does not age that coupling.** `/audit:doctor` counts only
  the green measured full runs in which no mute excused the coupled test, since a muted failure is
  not a pass. The relearn command it prints for an entry it cannot age carries `--basis-run` and
  `--basis-head`, the flags `couple` refuses to learn without, and `--phases`, which `couple`
  accepts but does not require.

### Changed
- **Every reader of the evidence ledger decodes it one strict way, and the ledger module and the
  verdict binding order its rows by moment.** A byte that is not UTF-8 makes that file unreadable
  everywhere — named, or refused by a merge or an import — instead of being replaced and read as
  clean. In `_evidence_io` and `_verdict_binding`, "newest" is decided by the moment a `ts` names
  rather than by its spelling, and a subject row whose `ts` names no moment blocks the verdict it
  could be, rather than sorting first. Not every reader does yet: the derived gate's newest red
  phase run (`_gate_derive`), the report's evidence view and the doctor's newest whole-bearing
  run still compare `ts` as text.
- **`ruff` also selects W605, an invalid escape sequence in a string.** Python 3.12
  and later warn about one on every run of the file, and the file then fails to
  compile under `-W error`; the build now refuses it by name.
- **`signoff --verdict passed` needs the gate run it rests on**, on the single-phase path and the
  group's alike, graded by the SAME rule a task commit is bound by - now one module,
  `_verdict_binding`, that `commit-task-work.py` and the sign-off both call. The phase's newest
  ledger row must be `passed`, under the gate it declares now, over its declared files as they
  stand with the recorder's own writes left out; a verdict the gate repeated is graded against the
  run it repeats, so a re-run on an unchanged tree signs off. Otherwise the verb refuses naming
  the run and the gate call, or takes `--no-evidence-reason "<why>"`, recorded on
  `review.noEvidenceReason` and shown on the evidence badge. `--verdict skipped` needs neither.
- **A group sign-off accounts for merges and takes an accepted commit.** A merge commit is
  accounted when its parents are all accounted for, or on the parent side, and its tree is exactly
  the automatic merge of those parents; a merge carrying content of its own is refused, naming
  `git diff <recomputed tree> <sha>`, which shows a dropped change `git show --cc` hides. A merge
  that cannot be recomputed (an octopus merge, or a git before 2.38) is refused as not asked, never
  as an edit, and its review command is `git show -m <sha>`. A merge above a refused one is judged
  as if that one were accounted: a clean one is named as waiting on it, any other is refused with
  its own reason. `--accept` refuses a hex-spelled name that resolves through a ref.
  Any other unrecorded commit can be taken into the review with `--accept <sha> --reason "<why>"`,
  which takes a hex SHA or unique hex prefix (never a ref) resolving to exactly one commit, is recorded on every member and is shown beside the
  sign-off in the report and the panel. The group-only flags are refused on a single phase's
  sign-off, a group gate run never repeats a solo run over the same files, a carrier whose gate
  declares no entry copies no run onto the members, and a group run's coverage basis names the
  files it owned for each other member.
  A journal that cannot be read is said as that; a task commit missing from the branch names
  `repair-commits.py`. `--bind` and the copied pointer each leave a journal row, the group run's
  ledger row names the members it owned (`groupWith`), and the report and panel render a copied
  pointer as the carrier's run.
- **`close-phase.py`'s refusal for a phase with no recorded branch whose composed name is not a
  branch exits 1**, not the 4 an unanswerable ancestry gave before: git answered, and the command
  is what has to change (`--branch`).

- **A task commit is bound to the task's newest gate verdict.** `commit-task-work.py` ignored the
  evidence the orchestrator records one step earlier, so a task whose last gate went red, or whose
  declared files were edited after a green one, committed as if it had passed. It now refuses
  unless the task's newest evidence row (the rows carrying its task id, so a task measured by its
  phase's gate counts and a sign-off run does not) is `passed`, was measured under the gate the
  task declares now, and its `testedState.scopeDigest` still matches the declared files being
  committed; the refusal says whether the declared list or the files' contents moved, and a
  verdict the recorder repeated is graded against the run it names. "The gate declared now" is the
  row's steps and their dropped count and a new `gateDigest` on the row - the entries beside what
  `meta.buildCommands` resolves them to - so a build-command edit after a green is a changed gate.
  A task whose gate was cleared, or whose own gate and phase gate are both empty, commits and says
  it is bound to no verdict, in a sentence that says which - unless a red was recorded under its
  gate after the last green: neither emptying the gate nor the `empty-gate` row `--record` writes
  for it retires that red, only a green or an override with its reason. With no such red the
  `empty-gate` row binds, and the same row under a gate that declares entries now is refused as a
  changed gate.
  An unparseable evidence line refuses only when it could be this task's row, and
  names its file and line. `--override-verdict "<reason>"` commits anyway and writes an
  `audit.task.verdict-overridden` journal row naming the commit, the run and the reason, and is
  refused while the journal is off. `reference/execute-task.md` step 4c says so.
- **The declared-work digest a gate row records is taken over a normalised scope.** A
  `:line-range` entry is hashed as the file it names and a directory as the files git lists under
  it - both used to hash as "missing" on every run, so an edit after a green gate compared as
  agreement - and the paths the recorder itself writes (the manifest, its shards, the ledger, the
  trail) are left out, so a task declaring its own manifest file is not made stale by its own
  recording. A declared directory git lists no file under is hashed as a defined empty entry
  rather than making the digest unanswerable on every run. Rows gain
  `testedState.scopeListDigest`, the digest of the declared list. **A row
  recorded before this upgrade for a task declaring a `:line-range` entry, a directory or its
  manifest file reads as stale** and needs its gate recording again.
- **Which gate measures a task is one function, `_manifest_io.gate_entries()`.** `run-test-gate`,
  `commit-task-work`, the panel's gate badge, the report's gate-configured read, the demo
  generator and the validator's wide-gate check each had their own reading; the report counted
  an all-blank task gate as a gate and the demo generator did not fall back from one to the
  phase's. At phase scope the report's evidence view and the demo generator now read a phase's
  own `testGate` through `_manifest_io.declared_gate_entries()` too, so an all-blank one is no gate
  there either.
- **All three scoped commits stage, commit and undo through one sequence.** `commit-audit-state`
  and `commit-manifest-index` now stage each path by what git holds for it, commit with the
  allow-list as the pathspec (`commit-audit-state` committed the whole index), refuse a record
  path git ignores by name, and put the index back as they found it on any refusal after staging,
  where they used to leave it staged. The index read they share lists both halves of a staged
  rename, so a rename from outside either allow-list into it is refused naming its source. A
  directory git ignores as a whole but holding tracked files is staged through its tracked
  members instead of refused asking for `-f`; a directory holding nothing git would commit is
  skipped and named rather than failing the commit's pathspec; the index restore works in a SHA-256
  repository; and the one commit a pathspec cannot make - a file taken out of the index and then
  ignored - is a real `git commit` against a temporary index built from the HEAD read before
  staging, so it carries exactly the allowed paths and runs the project's `pre-commit` and
  `commit-msg` hooks like any other commit; if HEAD moved underneath it the command exits 1 naming
  both SHAs and resets nothing.
- **One `redFirst` vocabulary.** The reviewer graded with `not-applicable` and `not-proved` while
  the executor and the schema said `proved|could-not-prove|not-attempted`, and the reviewer brief
  misquoted what the executor sends. The schema enum is now the one source: the reviewer echoes the
  executor's word when its basis holds, `not-attempted` replaces `not-applicable`, and `not-proved`
  stays as a declared reviewer-only grade. `_refs.red_first_vocabulary_drift()` fails the build when
  either return shape strays from that.
- **The Claude Code record readers moved to `scripts/status/_claude_home.py`**, so `/audit:version`
  and `/audit:doctor` read `installed_plugins.json` and `known_marketplaces.json` through one module
  instead of two.
- **Under `--json`, every `audit-task.py` refusal is one JSON object**, `{ok: false, exit, refused,
  findings}`, where it used to be prose on the stdout a caller was about to parse.
- **The list flags repeat.** `--files`, `--blocked-by`, `--depends-on` and `--verified-by` take the
  flag more than once and still split each value on commas, and `--help` says so on each, with an
  example - the separator used to be guessed.
- **The argv gap refusal is short and says what it most likely saw.** It is the heredoc to retype,
  the marked span and one line of cause; for a leading, doubled or trailing space it names backtick command
  substitution as likely and points at the shell's `command not found` lines, and for every other
  shape it says the check cannot tell substitution from code quoted into the brief.
- **The start that enters a phase warns about an empty `testGate` or a missing `desiredOutcome`**,
  and `add`/`scope --gate` warn about a gate entry that is a directory rather than a command. Both
  are warnings, never refusals.
- **The orchestrator sets `blocked` through `audit-task.py block`**, so the reason is recorded; a
  cross-session dependency goes there and into `note` rather than into a description.
- **The gate says whose gate graded the work, and how wide it was.** Under `--task` the preamble
  names the task and the phase, and a `graded by:` line sits directly under the verdict banner -
  the task's own `tests.gate`, or the phase's gate pointed at the task's files - while the
  `GATE RED:` / `GATE GREEN:` literals the orchestrator keys on are unchanged (`NO CHECK RAN:`
  counts as a banner too). The coverage basis
  gains one `breadth:` clause when the run named suites the task neither declares nor is named
  after, with both counts; it refuses nothing. A repeated verdict's first line now carries the
  `--no-reuse` spelling.
- **`validate-manifest.py` names three more states, as warnings.** A `testGate` or `tests.gate`
  entry whose every comma-separated part is a `meta.buildCommands` key - one string the shell
  runs as a single command it cannot find - with the split spelling; a phase in flight (running,
  or with its sign-off due) with no `desiredOutcome`; and one with an EMPTY `testGate`, which stays
  a designed state. Finished tasks and phases are exempt, a phase not yet started is not asked,
  and nothing is refused.
- **`/audit:task start` performs phase entry: a phase's first task cuts its branch.** Cutting the
  phase branch was prose the orchestrator ran before the verb, so every phase driven through the
  verbs rather than `/audit:run` ran on its parent with no branch - most of this repository's own -
  and sign-off could check neither its branch history nor its `baseRef`. `start` now resolves the
  parent and name, cuts the branch from the parent (or records the one `/audit:worktree add`
  checked out) and writes `branch` and `baseRef`; it **refuses** a start off the parent, on a
  detached HEAD, before the first commit, or on a name another branch holds, and a phase that
  records a branch starts only from it. **A plan whose phases were worked on `main` will see the
  next `start` in a running phase cut a branch** - from the parent, as the protocol always said.
  `/audit:doctor` names a running phase with no branch. `/audit:worktree add` now composes the
  name the same way (it ignored git user.name for a template's `{initials}`).
- **A phase's status is derived.** A stored `done` or `cancelled` still wins; otherwise a phase
  reads `done` once every task is terminal, its sign-off verdict is recorded and - for a phase
  with a branch - `close-phase.py` has stamped `mergedAt`. The status used to be a hand edit on the
  phase branch before the merge, so a phase worked on its parent branch had nothing to hand
  `close-phase` and stayed `in_progress` for ever. **A plan that already carries
  `review.status: passed|skipped` on a phase whose tasks are all finished, and is merged or has no
  branch, reads `done` after upgrading** where it read `in_progress` before - the plan gate, the
  status command, the report, the panel and readiness all follow.
- **Every task finished with no verdict recorded is "sign-off due"**, said on the status command's
  phase line, the report's meta line and Markdown heading, the panel's plan table and doctor's gate
  line - and it is **not** a running phase: the plan gate's denying tier is held only by a phase
  with work in flight. This repository's own gate had sat in deny across releases on finished,
  unsigned phases.
- **`phase.signoff` is derived from the derived status.** The journal-writes hook emits it when a
  phase REACHES done - from the signoff write on a branchless phase, from the merge stamp on a
  branched one - and now tracks `review.status`, which it used to ignore, so recording a verdict
  was no change at all. The verb's own row is `phase.verdict`, the way `task.done` sits beside the
  hook's `task.complete`.

- **The verbs that change an input of a derived status store the value it derives.** `signoff`
  stores `done` on a phase with no branch (shard and index stub); `close-phase.py`'s `mergedAt`
  stamp stores it on a branched one and re-mirrors the stub under the index lock; `/audit:task
  done` on a bug's fix task stores the bug's `fixed` and `fixedIn` in the index - the one index
  write a close makes, which the verb reports with the command that lands it. A stored terminal
  status already won inside the derivation, so no reader's answer changes at the moment it is
  written (`COMPATIBILITY.md`). Because a stored value no longer follows its inputs, the two paths
  that changed an input afterwards now move it too: `/audit:run`'s re-open is the new
  `audit-task.py reopen` verb, which refuses a task whose phase is signed off (its verdict is not
  re-decided, and a stored `done` over an open task is a plan every later verb refuses) and
  names a new task or `/audit:bug` instead; and `repair-commits.py --apply` clears a bug's
  `fixedIn` that held the commit its fix task lost. `close-phase.py` revalidates the stamp and the
  stub mirror and restores the prior bytes on a finding the write introduced, and the mirror
  answers any failure, the lock's included, with a sentence naming `settle`.
- **`manage-worktrees.py` parses each verb's flags under that verb.** One flat parser accepted
  `add --apply`, `list --force` and every other flag on every verb and ignored them; `--apply` and
  the sweep verbs now parse under `sweep` alone, and a misplaced flag is a usage error.
- **`/audit:doctor` accepts the `done` verb's own `task.done` row as a close's receipt.** The
  hook derives `task.complete` only for a close it watched, so a task closed in a linked worktree,
  or added and closed in one Bash call, was reported as edited outside the pipeline. A `task.done`
  row whose `completedAt` is the task's is now the receipt; a done task with neither row is still a
  FINDING, and the era starts at the first receipt of either kind. The hook's own `task.complete`
  now receipts only the close whose `completedAt` it carries, so a task re-opened and flipped back
  to done by hand is found whichever row the original close left.

### Fixed
- **A bug `bug-add` files with no `--repro`, `--expected` or `--actual` validates under the
  published schema.** The verb writes every key of the bug shape and an absent answer as
  `null`, which is what `commands/bug.md` documents, but `audit-plan.schema.json` typed
  `repro` as a string or a list of strings and `expected`/`actual` as strings, so the strict
  `ajv` validation refused such a plan while `validate-manifest.py`, which applies no JSON
  Schema, accepted it as it always had. The schema now admits `null` for all three:
  `expected` and `actual` are typed `["string", "null"]`, spelled like the neighbouring
  nullable keys (`severity`, `reportedBy`, `taskId`, `fixedIn`, `notes`), and `repro` gains a
  `null` arm in its `oneOf`. Cases hold the record `bug-add` writes with no answers, and the
  one it writes with every answer, against the types the schema file declares.
- **`validate-manifest.py` warns on a bug value the published schema refuses, and 4.0.0
  refuses it.** It checked a bug's required fields, id pattern, status and links but no
  value's type, so a bug with `repro: 7`, `files: "src/a.ts"` or `description: null` passed it
  and failed the strict `ajv` step. Every present bug value is now typed against the schema's
  bug item, read from `audit-plan.schema.json` at validate time rather than from a second
  table, with its patterns read the way `ajv` reads them. Such a plan validated under 3.0.1,
  so in the 3.x line a wrong value is a **warning** naming the field, the value's JSON type
  and what the schema admits, and saying the published schema refuses it and
  `validate-manifest` will from 4.0.0; the plan still validates. `COMPATIBILITY.md` carries
  the announcement beside the `tests.add` one. A path an existing check already refuses (the
  id, the status, `ado.id`, `ado.origin`) keeps that one finding and gets no second line; a
  sibling path is still warned on. The schema is an input to `validate()` like its date:
  `validate-manifest` and `audit-task` load it once per run and hand it in, and report an
  unreadable one as a finding (a broken install); a consumer that hands none gets a
  fallback read, and a warning if that read fails. A schema keyword the reader does not
  interpret is at most a warning at a user's site, and a build-time case refuses a schema
  whose bug item, through every `$ref`, uses one. A case walks every property the bug item
  declares.
- **A `cd` or `pushd` into a directory whose name holds whitespace is followed (BUG-13).**
  `_config.effective_cwd` had split the target before removing its shell quotes, so a later
  rewrite was graded from the session's directory rather than the linked worktree the shell
  entered. It now reads the directory-change words itself: balanced quotes and a backslash
  directly before whitespace both spell literal whitespace, and any other backslash stays
  literal. The reading is shared, so the history guard's Git operations, the release guard's
  release commands, `guard-secrets-read`'s relative write targets and the journal recorder's
  rows are all placed in the directory the shell entered.
- **A directory change this cannot place at all is answered unplaceable, not the session or
  the project (BUG-14).** A target held in a variable, a home shorthand, `cd -`, a bare `cd`,
  `popd`, an unbalanced quote, and a `-C` value this cannot read, all left the history guard
  judging a rewrite where the shell did not run it, and the release guard judging a release the
  same way; a payload naming no working directory at all was treated as evidence the shell never
  moved, rather than as a question still open. Both guards now refuse rather than guess. The
  release guard also judges every publishing invocation in a command, not only the first, and
  resolves a `-C` chain the way git does - each relative operand joining onto the one before it.
  The journal recorder is unchanged on purpose: it is advisory, and keeps placing its rows in the
  session's own directory when a `cd` cannot be placed.
- **Plan commands run under one POSIX `sh` on every platform, and are refused rather than
  handed to `cmd.exe`.** `run-test-gate.py` spawned gate steps through `shell=True`, which is
  `cmd.exe` on Windows and reads none of a plan's `export`, single quotes or `${VAR}` while
  still returning an exit code, and `derive-phase-gate.py` named `/bin/sh`, which Windows does
  not have. Both now start `sh -c` through `_proc_group.shell_invocation`: `/bin/sh` when it
  exists (the argv `shell=True` built, so a POSIX machine runs every command as before), else
  the `sh` on PATH, else the `sh.exe` Git for Windows installs beside `git` - never one under
  `%SystemRoot%`, where `bash.exe` is the WSL launcher. With none, the step is `could-not-run`
  and the derivation says so once, naming Git for Windows. A missing program is now read off the
  shell's own diagnostic on Windows too.
- **A shell found beside `git` gets the PATH a Git Bash would have given it.** The default Git
  for Windows install puts only `<root>\cmd` on PATH, so a shell started from beside it had no
  `grep`, `sed` or `xargs`, and its `find` and `sort` were System32's. `bin\sh.exe` is now
  preferred over `usr\bin\sh.exe`, and the child's PATH carries `<root>\usr\bin` and
  `<root>\mingw64\bin` ahead of what it inherits. A `/bin/sh` or a PATH `sh` child's environment
  is left exactly as it was.
- **`--own`'s raw log is named from the run id, not by it.** A run id's time stamp carries
  colons, which a Windows file name cannot, so every `--own` run there died before its log
  existed. Every character outside `[A-Za-z0-9._-]` now becomes `-` in the file name; the id in
  the ledger is unchanged, and the path is the one printed on the `raw log:` line.
- **The history guard and `guard-secrets-read` read the shapes BUG-12 left open.** A here-string
  fed to an interpreter is exempt as its program's input only when the interpreter names a
  program of its own, through its inline flag or a plain script operand after its options; the
  stdin marker `-`, an option whose value may be a separate word, and an operand carrying an
  expansion all leave it graded as inline evaluation. In the history guard, a quoted git phrase
  an emitter prints is now followed through:
  - the word `in` as an ordinary argument inside a `case` arm, which no longer reopens pattern
    reading;
  - a process substitution whose own command writes it into a hook or an unresolvable target;
  - a bare hook name after a `cd` into a hooks directory;
  - a program named by a variable behind a wrapper option that takes a value;
  - a pass-through filter's own redirect after the pipe;
  - a receiving group or loop that `eval`s a line it `read`.

  `SECURITY.md`'s open-residuals list drops these shapes and keeps the ones still open.
- **`run-test-gate.py` finds the project a manifest belongs to the plugin's shared way.**
  Without `--project-dir` it counted directories up from the manifest, which is right only for
  `<T>/docs/audit/<file>` and recorded a manifest kept anywhere else into a ledger outside its
  project. It now asks `_panel_write.project_of_manifest` — the nearest directory above the
  manifest holding `.claude/` or `.git`, else `<T>` for that default layout, else the manifest's
  own directory — the answer `audit-task.py` already used.
- **`stamp-verification.py red` refused a task's own case when its label was a sentence, and
  invented cases out of lines a passing suite printed.** A house `FAIL` line was keyed by its first
  word, so a new case labelled `the ...` shared its "id" with every sentence-labelled case HEAD's
  test file already held, was refused as not the task's own, and the red read `could-not-prove`
  while the run held exactly that one failing case. A house case is now named by its full label,
  with a leading id-shaped token (`me1`, `ga9b`, `pc-sd0` - the shape the harness's `case_id()`
  hands out) as its id only when present. A red is now credited only against a GREEN baseline:
  HEAD's own test files run FIRST with the same command on HEAD's implementation, before any file of
  the task's is laid over or run, and must be green - exit 0 with no failure counted, or an exit 5
  whose one runner's tally counts no case run and no failure (the unittest and pytest tallies count
  every `Ran N` and every summary line, so a red run followed by an empty one is not green, and a
  fix run whose first invocation fails is not passing). It is always made: every declared test file new at HEAD is laid over as an
  EMPTY file, so the same command reaches what the task's run reaches however it is spelled - a
  dotted module name, a shell wrapper, a file the working tree deleted - rather than a reader of the
  command's arguments deciding whether it was owed. Then the task's run (its test files on HEAD's
  implementation) must be red on an assertion, and a fix run (the task's test files on the working
  tree's implementation) green with no fewer cases. A failure is the task's own - a new case or an
  edited one - only where the runner locates it in one declared test file (a pytest node id's path or
  unittest `-v`'s module, matched by trailing components so `discover -s tests` is read, or the one
  declared script a run executes; a unittest module, exact or trailing, that an undeclared file in
  HEAD's tree also ends with is refused, since unittest resolves it through `sys.path`), the class
  the runner names there defines it (read by ast as the name's last real binding - an assignment
  to the name, a walrus, `with ... as`, a `for` target, a match capture or an import after the def
  means it is not what runs, as does a later assignment to `<chain>.<case>` or a
  `setattr(<chain>, '<case>', ...)` with that literal name, while `New.maxDiff = None` binds nothing;
  a `setattr` whose name is computed is not read), and no test file anywhere in
  HEAD's tree holds an ast-identical def under the same class chain and name; a house run's one
  script is compared whole, and one identical to a HEAD test file is refused. The stubs remove the
  new files' content and so everything it reaches; a HEAD case a new file imports, inherits or
  loads, a moved file carries or a copy repeats is therefore not credited unless the task edited
  it, and a runner that locates none is
  `could-not-prove` with each case's reason; `--case` must name a credited one. No run, and neither git call of the reset before one, starts with
  less than a second of the deadline left. Every run, including `--introduces`'s
  second run, is made in the throwaway reset to HEAD (a forced checkout and a clean of untracked and
  ignored files) with an isolated environment of its own: a new home under every name a home lookup
  reads (the table `tools/sweep-selftests.py` isolates its children with), a new TMPDIR, and
  `PYTHONNOUSERSITE=1`, so the runs differ only in the files laid over. `--introduces` requires the
  same baseline. A command red or unreadable at HEAD is `could-not-prove` with the instruction to
  narrow it to the task's cases. The guide names what this cannot see: state reached by an absolute
  path or through the shared git directory, network or service state between runs, and a flaky or
  time-dependent HEAD case.
  Seven review rounds each found another way to credit a case past a red baseline by reading two
  runs' output - a relabelled case, a quiet stop, a failfast set in the file, a file the task's run
  rewrote - and the rule removes the reading rather than adding another reader: the label matching,
  the pairing and the stop-first readers are gone. HEAD's file list is read NUL-separated, so a
  declared test file whose path git would quote (not plain ASCII) is found at HEAD; every git call
  before the throwaway's removal runs under the one deadline; and every run is made with
  `PYTHONDONTWRITEBYTECODE=1` so a swapped file cannot be shadowed by stale cached bytecode.
  `--json` records the baseline and the fix run under `run.head` and `run.fix`. The FAIL line's
  detail is set aside at every ` (`, so a detail spanning lines no longer hides the label.
  `--case` takes the id or the full label (the usage line, the flag's help and the executor brief
  say so).
  Cases are now read only from the runner whose tally the verdict was read from; when tallies of
  more than one runner appear, the test command decides if it names one (`pytest`, `-m unittest`,
  a house `--selftest`), and otherwise the red is `could-not-prove` naming every tally. So an
  `ERROR: <path> is not a directory` a passing house case printed on purpose - or a whole unittest
  transcript it echoed - is no longer a unittest case, and a line opening with `FAIL ` inside a
  unittest or pytest run is no longer a house one. A real unittest `ERROR:` is still named and
  still not credited as an assertion.
- **A `phase.merged` trail row names the parent the phase reached.** `close-phase.py` handed
  the parent over in the row's details, and the journal kept only the keys on its allow-list and
  dropped the rest without a word, so the row read `{phaseId, branch}`. `parent` is now on the
  allow-list, and `phase.mergedHead.recorded` carries it too. Rows written earlier name the parent
  in their summary only. A new check reads every writer's details by AST and names, file and
  line, any literal key the allow-list would drop. It found three more rows losing a field the
  reference documents. `ado.link` lost its work-item id, `phase.gateDerived` lost its `mode`
  and `basis`, and `task.blocked` handed over `attempts` where the trail keeps `attempt`.
  All three are kept now. The hook had keyed `task.blocked` and `ado.link` rows by that
  attempt and work-item id to withhold a row the trail already holds, but neither names one
  record: `reopen` sets attempts back to 0, and an unlink followed by a re-link keeps the same
  id. So neither row is withheld any more. A merge may repeat one, and none is lost.
- **Re-rendering a published page no longer fails the pre-commit sweep.**
  `tools/check-rendered-artifacts.py --selftest` compared every published page with what `HEAD`
  carries, and the sweep runs before the commit exists — so a change that re-rendered a page with
  the repository's own recipe was red until its own commit was made. The selftest and the new
  `--before-commit` flag now compare with a fresh render only, and say in their output that the
  commit was not asked. `--against-commit` compares with `HEAD` only; `tools/verify.sh` runs
  `--before-commit`, and so does the check `--affected` selects; `--release` adds
  `--against-commit`. A run with no flag compares both, as before. After a commit, that run and
  `--release` are where a page committed without its re-render is found. CI also runs it with no
  flag, but there the checkout is the commit, so only the fresh-render comparison can fail. The
  tool's selftest pins the calls in `tools/verify.sh` and `ci.yml` by exact line: every
  non-comment line that names the tool must, once its indentation (and in `ci.yml` a leading `- `
  and `run:`) is stripped, equal one of its call lines - no flag, `--before-commit` or
  `--against-commit` - and each run must carry its own line exactly once. The line around each
  call is pinned too: a `ci.yml` call is read only as a one-line `run:` with no deeper
  continuation or as a line in a plain `run: |` block, and a call continued from the line above
  only from the runner's `run "<label>" \` wrapper. The nearest code line before the call's
  command - above the wrapper, or above the call when there is none, skipping blank lines and
  full-line comments - may not contain `&`, `|`, a backslash or `#` anywhere (a plain `run: |`
  opener is exempt). The rule is deliberately strict: it reads no shell, so a correct but unusual
  line above a call is refused loudly rather than read. So a flag moved, dropped or put on a
  continuation line fails a case, and any other line naming the tool is refused by line. It is a
  text check, not an interpreter. It does not decide whether the line is reached at all - control
  flow above it, such as an `exit 0` or an `if false; then`, is not read. And it does not tell a
  call from an exact call line that some construct makes data rather than a command - a heredoc, a
  string opened on an earlier line, an array literal, arithmetic or another key's block text -
  which matters only if the real call is also removed. Both files are read with their line endings
  as written and split at a newline only, and only space and tab count as blanks anywhere in the
  check: a line is not indentation, a comment or the runner's wrapper because of a leading NBSP,
  form feed, Unicode separator or carriage return, since the shell treats none of those as a blank
  or a line break. While it runs, it records every git call the tool makes against the checkout,
  and fails naming the function that made one, including a call against a directory inside the
  checkout. An unknown flag, or both flags together, is now a usage error (exit 2) instead of
  running both comparisons.
- **An evidence ledger that cannot be read says so instead of reading as an empty one.** The
  report and the panel each turned a failed read into a clean read of nothing, so a task or
  phase pointing at a run read `Pointer without evidence` — a claim that the ledger does not
  hold the run, which only a read can make. Such a pointer now reads `Ledger unreadable`, amber
  on both surfaces like the other answers that measured nothing, naming the run the plan points
  at; the file and line counts beside it are unknown rather than zero. The sentence is one
  template, `_manifest_vocab.LEDGER_READ_FAILED`, which the report, the panel, the report's and
  `/audit:status`'s full-run blocks, the doctor's ledger checks and `propose-gates.py` all fill,
  with
  `LEDGER_LOCATION_FAILED` for failing to find where the ledger lives.
- **`capture-screenshots.mjs` waits for the panel to boot before it reads the panel's state.**
  It read the viewer's identity and the skill registry once the static tab strip appeared plus
  a fixed sleep, which a loaded machine could outrun: the page had not yet answered from
  `/api/state` and `/api/registry`, and the capture failed its identity and fixture-skill
  preconditions against the page's initial placeholders. It now waits until boot has rendered from the
  server's state, and fails naming that wait when it never does.
- **Parallel lock takers of one session are serialised.** The lock let any process of the
  session holding it back in as "already yours", so parallel tool calls of one run each wrote
  over the others' manifest write and every one reported success. A claim a process takes for
  its own write now records a token that the process and its children carry
  (`AUDIT_LOCK_TOKENS`), and only a carrier re-enters; any other process waits, session or not.
  A lock taken by hand with `audit-lock.py acquire` is recorded `handedOff`, and its session
  still works under it, as the documented take-then-run-the-verbs flow needs - so parallel calls
  under a hand-held hold are still not serialised, which `reference/manifest-conventions.md`
  and `reference/orchestrator.md` now say where they prescribe that hold. Two consequences to
  expect: exit 3 can now be a parallel call of your own session, and a claim of the new kind
  left by a verb that was killed answers stale (exit 4, `--takeover`) to its own session, where
  it used to answer "already yours". The panel's writes take a claim per request (`per_call`),
  so two saves on the server's threads wait for each other instead of one borrowing the other's
  claim, and `_evidence_io.lock_state` - which the gate recorder asks before writing a pointer
  or the evidence boundary - asks the same `held_by_us` rule instead of its own session test.
- **Two panel saves at once both land.** Serialising the writes was not enough: every save built
  its document from a read taken before it took the lock, so the second of two saves wrote a
  copy predating the first and that change was lost while both answered ok. A composition save
  now reads the manifest again with the lock held, and the policy, theme and `ui.theme` saves
  hand `write_config` a change it applies to the config read under the lock. `POST
  /api/proposal` holds the panel's per-call lock around the proposal run, which takes the lock
  before it reads the manifest - `materialize-proposal.py`'s run included - and no longer
  takes an ordinary claim whose token the whole server process would carry.
- **The recovery line the panel prints for a crashed panel works.** `audit-lock.py release`
  refused a claim whose holder had died, counting the dead pid as another run's, so the printed
  `release index` command always exited 3; a claim whose holder ran on this host and is gone is
  now released. The "this lock records taking over from you" note no longer prints when neither
  side names a session.
- **A review finding's `fixTask` follows its task through a move.** It is an id, so it is in
  `_id_refs.SCALAR_REFS` now and rewritten in both of a review's finding lists; the schema
  declares `fixTask` and `commit` on a finding, `validate-manifest` warns
  (`crossrefs.fix_task.unresolved`) on a `fixTask` that names no task, and the demo fixture
  carries a resolved finding beside an open one, so both shapes are documented.
- **The stable-code lint reaches every warning the phase-gate checks emit.** `_check_phase_gate`
  appended to the validator's `warnings` argument, a shape the walk behind `fc2` never followed,
  so that whole family could ship a warning with no code and stay green. It now returns its
  warnings and the caller extends, which is the shape the walk follows; the validator's output is
  unchanged.
- **`check-example-ledgers.py` judges pointers and ledgers over the same set, the working
  tree's.** It read the `testEvidence` pointers off the working-tree manifests while counting only
  the git-tracked ledgers, so a phase's second task gate in a fresh worktree went red on the first
  gate's pointer into an evidence file not yet committed. Every manifest and every ledger the
  working tree holds, tracked or not, is now read as it stands on disk: a pointer into an
  uncommitted ledger resolves, a pointer naming a run no ledger holds still fails, and an
  uncommitted edit - or a shard nothing has committed yet - caching a status its run denies or
  naming a commit git does not have is reported before the commit.
- **run-test-gate's machine line no longer calls runs recorded one after another a crowd.**
  Overlap was inclusive at both ends over whole-second stamps, so a run that started in the second
  the previous row was written always "shared this window". Windows now compare half-open at the
  end: a run ending in second t and one starting in t are sequential, windows sharing a second or
  more still overlap. Two windows meeting in one second are sequential only when one gate writer's
  chain records them one after the other and the later-written run started at or after the earlier
  one ended - so a long run written after a sub-second one is not called sequential; across
  writers - a gate run and an outside suite, or two sessions - that second is not knowable, and
  the machine line, the attribution of a red and `record-outside-run.py`'s contests line each say
  so rather than claiming nobody else ran. A ledger re-chained by `audit-journal.py merge` orders
  nothing inside the stretch it re-chained: the `evidence.merge` journal row now records where
  that stretch begins and ends (`details.relinkedAfter`, `details.relinkedThrough`), the chain
  there being the timestamp order the merge chose between two branches; rows appended after the
  merge are ordered again, and each merge's stretch is walked on its own, so an earlier merge's
  row cannot cut a later one short. When the journal cannot be read, or is disabled
  (`journal.enabled` false, so no merge could have been recorded), no chain is trusted and the
  line says why. The chain is read only for a pair the windows leave undecided, with its lookups built
  once per reader pass, so the machine line stays linear in the ledger's size.
- **`close-phase.py` stamps the landing in the tree the merge lands in, whatever manifest path it
  was given.** Run from the main checkout with the WORKTREE's manifest - the command its own
  dry-run printed - it merged, then wrote `mergedAt`, the derived status and the index stub into
  the worktree's copy, so the worktree removal refused on those writes while the journal row went
  to main. The stamp now goes to the parent branch's checkout the merge landed in, and the
  printed follow-up names that manifest. With the parent checked out in no worktree and the
  manifest inside the phase's own worktree there is no surviving copy, so it refuses before the
  ref-only fast-forward (exit 2), naming the branch to check out. A branch that already landed - a
  re-run, or a merge made by hand - is stamped in the same surviving copy, and a run with
  `meta.merge.auto` false, which writes nothing, is not refused - unless the branch is already in
  the parent (a pull request landed it): that run stamps, so with no surviving copy it is refused
  too, and neither copy is written.
- **`close-phase.py` run from the main worktree standing on the phase branch** lands it, and now
  prints the two commands that free the branch there - `git switch <parent>` (or `--detach` when
  another worktree holds the parent, saying it leaves a detached HEAD), then `git branch -d
  <branch>` - instead of telling the operator to `git worktree remove` the main tree. `--dry-run`
  words them as what the cleanup will need after the merge. `manage-worktrees.py remove` refuses
  the main tree the same way, where it used to attempt the removal, and `add` for a branch the main
  tree holds names that switch instead of telling the operator to remove the main tree.
- **A branch that is its own parent is refused by `close-phase.py`** (exit 1), recorded or passed:
  landing it lands nothing, and the cleanup planned deleting the parent branch.
- **The history guard reads the shapes SECURITY.md listed as open the way the shell does.**
  The line-continuation join decided whether `#` opens a comment from the raw character before it,
  so a `#` that a removed continuation or an escaped blank had made mid-word was read as a comment
  and the command after it went unread; it now follows the word the shell assembles, in both
  guards that share the join. A here-string's reader is found past a wrapper that runs its argument
  (`env sh <<<...`), by the step the heredoc head already used, now one shared function. A `case`
  pattern's `)` inside a double-quoted substitution no longer closes it: a `case` in command
  position carries the read past its patterns to its `esac`. A git command quoted as one phrase is
  read as a command where a text emitter prints it and that output is run - piped into a program
  that runs its stdin, written by a redirect or `tee` into a git hook, into a target the reading
  cannot resolve, or into a file the same command runs. Operators for that reading are recognised
  only outside quotes and outside comments, so a `>` inside a commit message stays text; what an
  emitter prints is read as one line; and a group, a loop, `if` or `case` carries its pipe or
  redirect to every stage inside it, on the sending side and the receiving one. A `case` is
  tracked at every nesting level. `builtin` is a wrapper.
- **`guard-secrets-read` reads a secret path split by a line continuation, and a here-string fed to
  an interpreter.** Its shell-read arm now joins continuations before it reads a verb and a path, as
  the shell does, and a here-string handed to python or node - behind a wrapper too - is graded by
  the inline-eval arm, the same capability as `-c`, with a refusal that names the here-string; one
  fed to an interpreter already running a script file, or its own inline program, is that
  script's input, decided per interpreter (`perl -c` compiles stdin and `python -E` names no
  program, so neither exempts it). Perl's `open` is a read the inline-eval arm names in its
  parenthesised forms only - two-argument, with or without a `<` mode, and three-argument with a
  mode of exactly `'<'`; the call without parentheses and a mode carrying a layer are not read,
  a residual `SECURITY.md` names.
- **A squash merge of a phase branch no longer reads as a scope breach.** A `git merge --squash`
  keeps the squashed messages, `Audit-Row` trailers included, so the row naming an index or
  audit-state commit resolved to the squash commit, and `index-scope` / `audit-state-scope` graded
  that commit's whole file list - work included - as the scoped commit's, a breach nothing made. A
  commit carrying a row's trailer is now graded as the scoped commit only when its subject opens
  with the class's header (`_invariants.INDEX_HEADER` / `STATE_HEADER`, pinned equal to each
  writer's own type and scope) and the trailer is a line of its last paragraph, indented or not.
  Any other carrier is a gap naming it and the test it failed - the header, or the trailer's
  place - never graded, and never a pass. A carrier without the header is read as a commit that
  absorbed the scoped one (a squash), and the named commit is then not in this history as a commit
  of its own unless another carrier was graded, which the gap names; a carrier with the header
  whose trailer is not last is a copy of the scoped commit (a cherry-pick or a rebase) when that
  commit was graded, and otherwise may be the scoped commit with a paragraph added after its
  trailer or a squash that kept its subject - no absence is claimed for it either way. This
  holds for a squash whose message ends with the index commit's trailer (the index commit made
  before the work), where only the subject header tells the two apart. The
  index commit's breach sentence and the docs now say it carries the index and the journal file
  holding its row; the ledger merge names the shard that would not parse, when it is a shard.
- **`audit-journal.py merge` resolves the evidence ledger too.** The ledger is hash-chained with
  the journal's own chain and, before the per-worktree writer key, was appended on two branches
  under one name, but `merge --file` accepted only a journal file, so every ledger conflict was
  resolved by hand - interleaved by timestamp and re-chained with the journal's `row_hash`. A
  `--file` in the evidence directory is now merged by the same `_journal_io.merge_rows`, with the
  same refusals (a same-second tie that disagrees, a torn tail, a row that no longer hashes to
  its contents, no shared prefix) and the same re-chain. No marker row is written into the
  ledger, whose every row is read as a recorded run; the merge is recorded by an `evidence.merge`
  journal row naming the file, whose `stateHash` also anchors the re-chained bytes. For both
  records, a same-second tie whose rows touch disjoint targets is now ordered by content instead of
  refused, and the order is written in the merge's record; a tie on one target, or on a row that
  names none, is still refused. A journal row's target is its `target`; a run's targets are the
  keys every ledger reader files it under - `latest_by_subject`'s `(scope, id)` key, now one
  function (`_evidence_io.subject_key`), and the `taskId`/`phaseId` pair a verdict is matched by -
  with the plan's moved task ids mapped onto the ids held now, so a `--task` run measured under
  its phase's gate ties with that phase's sign-off run, and a moved task's old-id run ties with
  its new-id run; a plan that cannot be read orders no ledger tie at all. The rule does not depend
  on which side is ours, and an identical tie is ordered by content too, so both branches
  resolving a conflict get the same order of rows - byte for byte the same file for the ledger,
  which takes no marker row; a journal file's marker row still records its own time, actor and
  inputs. The merge output names the journal file holding the `evidence.merge` row, which has to
  be committed with the ledger it anchors.
- **`audit-journal.py verify` chose between same-second anchor rows by file read order.** The row
  that anchors a file was whichever row naming it was read last among those at the newest second,
  so an `evidence.merge` row and a `record()` row written in one second reported the merged
  ledger as drift or not depending on how the journal directory was listed. The choice is now
  `_journal_io.newest_anchor`: the later row within one file, then an `evidence.merge` row over any
  other (its hash covers bytes that already include the runs), then the greatest row content - a
  total order the rows define. The winner is still graded, so a merge row whose hash does not
  match the file is drift as before.
- **A scoped commit carries the journal row that names it, so a phase can end with a clean tree.**
  `commit-task-work`, `commit-audit-state` and `commit-manifest-index` each appended the row naming
  their commit AFTER making it, so the row was never inside it: every run left the trail dirty on a
  tree it had just reported as committed, and the last commit of every phase left one for somebody
  to commit by hand. The row is now written first, keyed by a random nonce in a new `commitNonce`
  detail, the commit message ends with an `Audit-Row: <nonce>` trailer, and the row's file is
  staged into the same commit (`_scoped_commit.commit_with_rows`) - for the index commit, the one
  journal file the row landed in joins the index on its allow-list, and `index-scope` allows the
  journal beside the index. Readers resolve the SHA from the trailer with `git log --grep`
  (`_invariants.commits_carrying`), which an amend, a rebase, a cherry-pick (both copies are read)
  or a squash merge (whose indented bodies are read too) does not break - a fixup or reword that
  drops the trailer leaves the row naming no commit, which is a gap, never a pass; a row still
  carrying `commit` is read as before. A commit refused after its row was written - a hook, or git -
  leaves an `audit.commit.withdrawn` row naming the nonce, so no row claims a commit that does not
  exist; one whose nonce no commit carries and nobody withdrew is a gap in `audit-state-scope` and
  `index-scope`, never a pass. `commit-audit-state` now commits a journal holding only other
  writers' rows instead of declining it, since a row inside its commit ends the loop that declining
  existed to prevent. An `--override-verdict` whose row cannot be written is refused before
  anything is staged, where it used to commit and then report the missing row.
- **A correction to the `1.4.1` entry below: `/audit:phase retarget --gate` has always REPLACED
  a phase's gate, never appended to it.** That released entry said `--gate` appends; it did not,
  then or now — `--gate-clear` is the load-bearing half precisely because `--gate` replaces, so an
  emptied gate needed its own spelling. History stays as written; this line is the correction, not
  an edit of it.
- **`commit-task-work` committed a staged rename as a copy and skipped staged deletions.** It asked
  the index alone whether a declared path existed, and after `git mv` or `git rm` the old path is
  only in HEAD - so it was passed over, and the commit added the new file beside the old one. A path
  only HEAD holds now stays out of the staging call and inside the commit's pathspec, which records
  the rename or the deletion; and a staged rename whose source a task does not declare is refused by
  name instead of read as clean, because the shared index read now lists both halves.
- **`commit-task-work` could not commit a tracked file under a gitignored directory, and its
  refusal left that file staged.** `git add --` naming such a file exits 1 and stages it anyway.
  Index entries are now staged with `git add -u --`, and only a path git does not track is subject
  to the ignore rule - refused by name (`ignored; -f is yours to decide`) before anything is staged,
  including when it is the only thing uncommitted, where the command used to report "nothing
  uncommitted". `-f` is never passed. A file taken out of the index with `git rm --cached` and then
  ignored is committed as the deletion it is. Any refusal after staging now puts the allowed paths'
  index entries back from a snapshot taken before it - an entry staged at its own bytes, a
  conflict's stages and an intent-to-add path included - so a failed staging or a commit a hook
  refuses leaves the index as it was found, and a conflict resolved in the tree is staged rather
  than refused.
- **`/audit:doctor`'s `running plugin` row no longer stays yellow over a dead session's stamp.** It
  counted every stamp not naming this copy as drift and never read the stamp's age, so one ended
  session's file - which state GC keeps for days - held the row at WARNING while every newer stamp
  named the running copy, and "start a new session" could not clear it. It now grades the newest
  stamp per copy: a copy superseded by a newer stamp since is reported as history, named, aged and
  offered for pruning by path, and a live foreign stamp carries its age. Liveness is each copy's
  own age against an idle bound the row prints, never the asking session's stamp - that session
  has always just prompted - and `guard-secrets-read` now refreshes the calling session's stamp on
  Read, Grep, Bash and MCP calls, throttled, so a session mid-turn on an older copy stays a
  WARNING.
- **`/audit:doctor`'s `plugin files` row verifies a marketplace-cache install** instead of warning on
  every one that it is "not inside a git checkout". Claude Code's `installed_plugins.json` records
  the commit the cache copy was made from and the marketplace clone holds it, so the copy is
  compared byte for byte with `git archive` of that commit and each differing or missing file is
  named. Both records are undocumented Claude Code files, read fail-open, and the row says so; it is
  unverifiable only when a record, the commit or the clone is missing.
- **A compile error is no longer credited as a proved red.** The briefs graded any named command
  with a non-zero exit as `proved`; `proved` now needs at least one test collected and an assertion
  failing - a named case of the task's own - and a compile, import or collection error is
  `could-not-prove` unless the task introduces the symbol the run fails on: an identifier, a final
  import/attribute/name error naming it (never a syntax error), and a second run with the working
  tree's implementation copied in that loses the error.
- **`stamp-verification.py red` always accounts for its throwaway.** A SIGTERM left the throwaway
  registered in git and a timeout left a test runner's grandchildren writing into it. The run is
  now one process group torn down whole, SIGINT/SIGTERM raise so the cleanup runs, the default
  timeout stays under the host's Bash limit, a throwaway left by SIGKILL is reported by name on the
  next run, and the child's environment is scrubbed of what points at the shared tree. The
  teardown and the interrupt handling moved to `scripts/governance/_proc_group.py`, shared with
  `run-test-gate.py`. `pytest -q`'s unframed summary is now read as a tally.
- **The `plugin files` row names unpublished files under `hooks/` and `scripts/`**, bytecode
  included - bytecode beside a published `.py` is what Python executes - instead of calling them
  harmless; bytecode is counted rather than named only when its header records its published
  source AND its body matches a fresh compile of that source, since a matching header alone is
  what makes Python run a stale body. The `redFirst` lint now also refuses a retired word anywhere in the two briefs.
- **The running-plugin stamp refresh can no longer change `guard-secrets-read`'s verdict.** It ran
  before the decision, and a `stateDir` that was not a string made it raise, which the hook's exit
  0 turned into an allowed read of a secret file. It now runs after the verdict, with everything
  it computes inside one never-raise.
- **`red`'s environment scrub goes by path, not substring**: only a variable whose value is a path
  under the shared root, or the entries of a path list that are, are removed, so PATH survives an
  in-repo `.venv/bin`; the basis names what was dropped. One deadline now covers both runs and a
  `--timeout` past the host's limit is refused; `--case` is held to the same absent-from-HEAD test
  as a derived case; pytest collection errors and a bare AttributeError reach `--introduces`'
  second run; a leftover throwaway is `left behind` only when its owning process is gone; and the
  throwaway is never built under a TMPDIR inside the shared tree. The deadline covers the build and
  the first run too, with the teardown and removal bounded inside the host's limit, and a kept
  variable that carries a path under the shared root is named in the basis.
- **`scope` said the index was DIRTY when its bytes had not changed, and reordered a shared
  `fileIndex` row on a call that moved nothing.** It re-derived every row it held by removing and
  re-appending, and always passed `fileIndex` as changed; it now touches only the rows it claims or
  releases, and the index write is skipped when its bytes would come out identical - so the note
  appears only when there is something for `commit-manifest-index.py` to land.
- **The argv guard refused `params :id and :key`.** A colon that starts an identifier no longer
  reads as a hole. A colon before a digit after whitespace is still refused on purpose: it is
  exactly what a substituted "`path`:line" citation leaves, so a line reference after a space goes
  in on stdin.
- **A no-change close could mark a bug fixed with no fix commit.** `done --no-change` on a bug's fix
  task is refused, and names the route that works: cancel the task first, then
  `/audit:bug close <id> not_a_bug|wontfix` (which refuses while the task is in progress).
- **A moved task's old id could be minted again.** Every id in a live task's `movedFrom` chain
  (a second move keeps the first as `movedFrom.previous`, now in the schema) counts as taken, and
  `/audit:doctor` and `--reconcile` join runs recorded under an old id to the live task; the
  report's run history still lists them under the old id. A chain naming a live task's id, or an
  id two chains claim, is joined by neither and drawn as a validator warning. `move` reports the
  exact number of runs it leaves keyed to the old id.
- **`move` judged the target phase in the wrong place**: it now checks that the phase exists
  first, then the task's own status, then the phase's state, as documented, and a signed-off
  target's refusal speaks of the move. `scope`/`retarget` no-ops under `--json` print an object,
  and `start`'s ceiling refusal names `audit-task.py block`.
- **One spelling of a `fileIndex` key.** `scope`, `add` and `/audit:propose materialize` key a
  `:line-range` entry's row by its path, and `audit-lookup` looks an entry up by that path - it
  reported a ranged declaration as "not in fileIndex yet". And only a trailing `:<digit range>`
  is a line suffix now, in both copies of the rule (`_manifest_vocab`, `hooks/_config`): an
  absolute Windows entry used to strip to its drive letter.
- **A phase lock name is ASCII, and one spelling per folded name.** `phase-<id>` accepted any
  `str.isalnum()` character, so letters of every script were lock names, and `phase-P1` and
  `phase-p1` were two claims on Linux and one file on macOS and Windows. The id is now ASCII
  `[A-Za-z0-9._-]`, acquiring a spelling that differs only in case from a lock already held is
  refused on every platform, and releasing one is refused only where the filesystem folds case -
  where both spellings are two files, the exact one is released, `--force` included.
- **A finished phase no longer carries another phase's unpaired `fileIndex` rows as its own
  breach.** `manifest-revalidated`'s live pairing re-check validated the whole manifest and
  charged every unpaired row to the phase being checked, so a phase in flight elsewhere - which
  has such rows by construction - broke a phase that was done. It keeps only rows naming the
  checked phase's own tasks.
- **A gate step that never asked its question is `could-not-run`, not red.** A gate entry the
  shell could not find (exit 127 beside the shell's own `command not found` / `not found`) and
  vitest's `No test files found` were graded `GATE RED` and recorded `failed` against the task,
  and the shell's diagnostic was read for paths - `/bin/sh` became a printed path and produced a
  false `NO OVERLAP`. `run-test-gate.py` now reads each diagnostic a case holds the tool's own
  output for (sh, dash, zsh, bash and vitest - not cmd.exe, which no plan command is handed to)
  beside its exit code,
  only where the output carries no end-of-run report (`reached_a_verdict` stays the guard for a
  runner whose exit status is a count, and a bare 127 stays a failure), prints the words it read
  as the basis, and asks the coverage question only of steps that reached a verdict.
- **A jest suite that failed to run names its suite, its reason and its signal.** `failing` held
  `Test suite failed to run` with neither the suite nor the cause, so a worker killed by SIGSEGV
  was graded `failed`, recorded without a trace of the signal, and then repeated as a red on the
  same tree. Each such heading is now paired with its `FAIL <path>` and first reason line, the
  signal written FIRST so the committed row keeps it behind however long a suite path, and a run
  whose every failure is a killed worker is `could-not-run` carrying `signal` and a `signalBasis`
  naming jest's report as the channel - jest reaps its workers, so its exit stays 1. Such a step is
  run once more at a halved `--maxWorkers` where the command declares one, which is what the
  signal retry is for. One real assertion failure beside a kill stays `failed`, is not retried,
  and the list names both.
- **A task whose gate was cleared is EMPTY at task scope, as `commands/task.md` promises.**
  `--gate-clear` writes `tests.gateBasis: cleared`, and `run-test-gate.py --task` ignored it and
  ran the phase's gate against the task anyway. It now answers EMPTY, names the task and says the
  phase's `testGate` at sign-off still grades it - or that nothing does, when that gate is EMPTY
  too; a task that merely declares no gate keeps the phase fallback. Under `--record` an EMPTY
  answer, at task or phase scope, writes an `empty-gate` row and pointer, so a done task with a
  cleared gate does not trip `--fail-on no-test-evidence`; under `--json` it is a JSON object.
- **`/audit:worktree` named a phase's branch one way in `add` and another everywhere else
  (BUG-11).** `add` composed the branch with git user.name while `list`, `remove` and `sweep`
  composed it with no user name, so under a template carrying `{initials}` the worktree `add` had
  just cut was listed as a stranger and `remove` found no worktree holding the phase's branch.
  Every verb, and the panel's sweep, now names it through one `_branch.branch_of`. `commands/worktree.md` also says a new worktree
  has no installed dependencies, and that a symlinked `node_modules` resolves outside it.
- **The guide's verb check could not see a subparser.** `_deps.guide_enumeration` read verbs only
  off a `choices=` positional, so a command spelled with `add_parser` left the check with every verb
  at once; it now reads both, and the verb it had been missing (`audit-lookup.py brief`) is
  documented.
- **`commit-manifest-index` committed an index ahead of the shards it names.** `/audit:task add`
  writes a task into its phase's shard and its files into the index, and committing the index
  first recorded a plan whose `fileIndex` named a task no committed shard held - a commit that
  failed validation, reported by `verify-invariants` against every commit after it. It now
  refuses such an index before staging anything, naming each reference and the shard to commit
  first; a widened scope on a committed task still commits. The dirty-index note `audit-task`
  prints says the order, where it used to say "before or beside the next commit".
- **A merge's write derived completions the merged branch had already recorded.** The
  journal-writes hook diffs the plan whenever a Bash call moves it, and a `git merge` moves it by
  the whole of another branch's history - so every task that branch finished got a second
  `task.complete` and `task.commit`, and the completion count stopped being a count. A derived row
  is now withheld only when the journal already holds the identical record - the branch's trail
  arrives with its work - keyed by what makes it that completion (`completedAt`, the commit SHA,
  `mergedAt`, the work-item id). Git's dates and reflog are never read, so a completion made in
  the call is always recorded and an unrelated old completion of the same task is not taken for
  it. The change's own row says how many derived rows it did not repeat.
- **`close-phase` judged a landing by the phase as it stood before its own merge.** Run from the
  parent's tree - the only tree a linked worktree can be removed from - it read the parent's copy
  of the plan, where the sign-off committed on the phase branch is not yet present, and refused the
  cleanup of a signed-off phase as "sign-off has not passed". The second run that forced moved
  `mergedAt` to its own moment, and a run after a full cleanup told the operator to merge a branch
  that had merged. The cleanup is now judged by the phase as the branch holds it, a recorded
  `mergedAt` is kept, and a landed phase whose branch is gone is reported as such, exit 0. A
  phase whose parent's copy never recorded its branch is found by the name that cut it
  (git user.name's initials and a bug phase's type included).
- **Readers of the stored phase status disagreed with the derivation.** `RESUMABLE` and the usage
  line's "this phase" named the first finished phase awaiting sign-off (and billed its tokens);
  the priority note and pin warning stopped at a signed-off tier-1 pin and hid the blocked pin
  under it; `/audit:task add` without `--phase` refused over phases that only await sign-off;
  migration refused a branchless one as mid-run; cleanup after a merge refused a phase signed off
  by the verb; doctor called a merged, signed-off phase stale, and a `pending` phase awaiting
  sign-off "in_progress". Each asks the derived status, or the plan gate's own `phase_running`, now.
  A phase whose sign-off is recorded refuses new tasks and retargeting, as a done one does.
- **The shell-write guard refused writes to files a command only MENTIONED.** In-place editor
  targets were taken from every path-shaped word in the clause, the script included, and a clause
  was cut at any pipe - so a covered stream-editor call whose substitution named a file was refused
  as a write to that name, a call quoted inside another command's argument read as a command, and a
  `'s|a|b|'` script cut its own clause short. The file operands are now read with each tool's own
  grammar (`sed`; `perl`/`ruby -i`), a call inside a quoted word is text, and the clause ends at the
  first separator the shell itself sees. A clause that cannot be tokenised keeps the wider harvest.
- **A sharded save dropped `decisions` and every unknown root key.** `split_manifest` copied four
  named keys, so `/audit:layout sharded` and every other sharded save lost them, against
  COMPATIBILITY's promise that unknown root keys are tolerated.
- **The README said ids "never collide" because they are allocated under the index lock.** The lock
  is per clone; two branches can mint the same `max+1` id, and the sentence now says so. The same
  documents' "no manifest conflict" promise is scoped to a phase RUN, which is the case it held for.
- **Every hook judges a linked worktree's work against that worktree's plan.** Only `require-plan`
  re-rooted onto a worktree beside the checkout. `guard-secrets-read` skipped a `sed -i` or
  `python3 -c` write into a worktree file, or refused it naming the main checkout's running phase;
  the capability policy read the main checkout's live areas; `remind-tdd` was silent; `guard-edits`
  let a worktree's journal and bypass state be edited by hand; the journal recorder filed no
  `task.complete` / `task.commit` for a task finished in a worktree; spend was `unattributed`; and the
  history guard read the main checkout's recorded SHAs for a rebase of the worktree branch. One
  helper, `_config.tree_for`, now places each path (and each Bash command, where its shell stood after
  any `cd`) in its tree, and `_deps.hook_tree_violations()` fails the build on a hook that reads the
  plan beside `repo_root` (or an alias of it), or beside a `tree_for` asked only for `PROJECT_ONLY`
  with no target placed; the one scope that reads the project's plan on purpose is declared with
  its reason. The config and the session's own state stay with the project.
- **The bash-write guard blamed a shell command for journal rows the plugin wrote.** A peer
  session's hook rows, a plugin script's rows and a merge's journal files each drew "that shell
  command wrote into the append-only audit journal". The verdict is read from the bytes now: a file
  identical to its version at a `MERGE_HEAD` or `ORIG_HEAD` git wrote inside the window (and not a
  truncation of HEAD's own version) is the merge's, rows that chain onto the
  committed tail with verifying hashes, a plugin `via` and a fresh stamp are named as the plugin's
  writer, and everything else keeps the tamper notice. A peer session's claim file is still not read.
- **The history guard keeps refusing prose that names `git stash`, on purpose.** An exemption
  for text emitters' arguments and a data reading of a piped heredoc's far side were both tried
  in this release and both removed: each fix of them opened another pass (a later pipe stage, an
  interpreter option set in the environment, a comment ending in a backslash, a file run by name
  or by git itself). Every `git` word counts, and a piped heredoc body is graded as shell. The
  need the field report named is met without either: feed the heredoc to the script directly,
  `python3 x.py --technical - <<'EOF'`, which is data. An unquoted delimiter whose body carries
  `$(…)` or a backquote is graded wherever the body goes.
- **Commands the history and secret guards did not read.** The rest of a heredoc's own line after
  its marker (`cat <<'EOF' && …`) was dropped with the body; a here-string (`<<<`) was read as a
  heredoc and the lines after it dropped; a heredoc head that ran its body through a wrapper, an
  option value or process substitution (`env python3 -W ignore -`, `bash <(cat)`) was read as
  data; a `$(…)` inside double quotes was one word, so `echo "$(git stash)"` and
  `eval "$(echo …)"` ran unread (quotes inside it are now tracked, and an inner body that will
  not parse sends the command to the raw-text reading); a here-string fed to a shell or an
  interpreter (`sh <<<'…'`) was never read; only the first `git reset --hard` of a command was
  graded; and `xargs git` took its verb from stdin unseen - it is refused while a plan exists. A
  reset or amend reaching several worktrees now resolves its refs in the tree it runs in, and a
  backslash-newline is joined as the shell joins it, except inside a comment.
- **A session's journal hook recorded other sessions' writes, and read a stored status as a
  sign-off.** After the orchestrator stored its phases' derived statuses, a different session's
  next unrelated Bash call derived rows from the manifest digest it saw move - 105 of them
  `phase.signoff` - and filed them under itself. The Bash and MCP lanes now refresh their
  baseline before each call, so a call derives rows only from what moved while it ran; and
  `phase.signoff` is derived from the derivation's inputs on both sides of a write (the verdict,
  and with a branch the merge stamp), never from a `status` flipped by hand or stored to match the
  derivation - so a hand flip made before the verdict no longer swallows it. Such a flip is still
  recorded, as the edit it is. A move made between calls is absorbed, whoever made it: the hook
  records only what its own call wrote, and each agent of a session keeps its own baseline, so
  one agent's Pre cannot swallow another's write. A move no row explains (an editor, a terminal,
  a background job) is not lost: `audit-journal verify` warns that the file "has changed since the
  last row that recorded it", and `/audit:doctor` reports that warning as out-of-band drift; a task
  closed from the CLI records its own `task.done` row, which the doctor accepts as the receipt.
- **One session's worktrees shared a journal file.** The writer id was the session alone, so
  every linked worktree a session drove appended the same `<month>.<session>.jsonl`, and merging
  two of those branches met a file whose same-second rows disagreed. A linked worktree now writes
  `<month>.<session>.wt-<key>.jsonl`, the key taken from the worktree's own writer token; a main
  checkout keeps the name it always had, and every reader still reads both. The evidence ledger
  had the same defect - and `audit-journal merge` reads the journal directory only, so its
  conflict had no resolver - and is keyed the same way. Whether a checkout is a linked worktree
  is git's answer, asked where `gitRoot` points, and the key is kept in the worktree's own git
  dir, so a `gitRoot` subdirectory or a shared absolute `stateDir` no longer collapses it.
  **Limit:** when git cannot be asked, or the key cannot be stored there, the session-keyed name
  is used. A main checkout is answered from its `.git` directory with no git process; a
  worktree's key is kept in the process only while its `.git` file is the same file, so one
  removed and added back at the same path gets a new key; a caller that passes no config gets
  the project's own.
- **The release guard places a command's directory by what a heredoc body actually does, not by
  what consumes it or where it sits in the text (BUG-15, BUG-16).** `_shell_moves` and
  `_session_base` read a command's raw text, so a heredoc body destined for a file - never run
  by anything - was read as a real `cd` whenever it contained a line shaped like one, over-
  refusing a release or an amend with no cwd in its payload. The first fix traded that for two
  narrower ones, each closed in turn: `_config.runnable_text` keeps a shell- or code-consumed
  body but moves it to the END of the returned text, so a decoy heredoc `cd` could outrank a
  real, earlier one to a bug-holding tree; and `eval`/`source`/`.` reaching the CURRENT shell
  through a captured substitution or a direct heredoc were read as inert, so the real move was
  invisible. `effective_cwd` now reads every clause in order from the text with heredoc bodies
  removed, and answers the whole command's directory UNKNOWN - never a guessed value - whenever
  any heredoc body is graded `shell` (a named shell binary, or `eval`/`source`/`.` reached
  through a head carrying `$(…)`/a backtick), because such a body MAY reach the parent shell and
  this reading cannot tell a definite case from an ambiguous one. A bare `.`/`..` ending an
  unrelated heredoc's own head line (`git add .`, `cd ..`) is no longer mistaken for the
  dot-source builtin - that match is now anchored to the head's own command-word position,
  narrower than the named programs, which stay unanchored on purpose: `guard-secrets-read.py`
  shares the same classification for its own, oppositely-conservative question, and a redirect
  target merely ending in an interpreter's name (`cat > probe.sh`) must keep reading as a
  script there.

  Separately, `_publishers` tracked no quote state: a release-shaped phrase inside a single- or
  double-quoted string, or any heredoc body regardless of its destination, was read as a real
  `git tag`/`git push`/`gh release create` - reachable by ordinary prose describing a release
  step, not only a crafted command. It now matches only against clauses `_config.command_clauses`
  already treats as live, heredoc-stripped text, anchored to each clause's own start.

  **Known residual, accepted rather than chased:** a bare variable reference built from a
  substitution captured earlier in the same command (`x=$(cat <<'EOF'…); $x`) is unreadable by
  a lexical check, the same class this file's opening paragraph already names. Spell a
  multi-line commit or tag message with `-F <path>` rather than `-m "$(cat <<'EOF' … EOF)"` for
  any history rewrite or release - `_HEAD_INDIRECTION`'s `$(…)` check cannot tell that shape's
  heredoc apart from one actually `eval`'d, so it answers UNKNOWN for both; `CONTRIBUTING.md`
  carries the convention.

## [3.0.1] - 2026-09-18

3.0.0's own release preflight was green and its CI was not, on two platforms it cannot reach and in
a clone shallower than the one it ran in. This release is what that found, plus a field report that
arrived in the same hours — and most of it is the same defect wearing different clothes: **a check
whose answer moves with something incidental to the checkout rather than with the tree.**

### Fixed — checks that answered about the machine instead of the tree

- **A rule's exempt list named a generated file**, so the citation scan reported it missing in every
  checkout where nobody had rendered a report. The row is right — without it the scan's answer moves
  with whether a report exists — so the *case* widened: a path the repository declares ignored is
  legitimately absent, and git is asked rather than guessed at. A mistyped path is still a finding.
- **The ledger check refused in a shallow clone**, because the shipped example gained a commit that
  resolves and the runner clones shallow. The refusal is correct — a truncated clone cannot answer —
  so the workflow fetches the history instead. Teaching the check to tell "shallow cannot have it"
  from "a full clone would refuse it" was rejected: local git answers those two identically.

### Fixed — suites that only fail on a platform the preflight cannot reach

- **The case that drives the launcher under every shell the machine has could not reach one of
  them.** A multi-call shell binary resolved by bare name reads its next argument as an applet
  rather than as a script, so it refused before the launcher's first line ran and the case reported
  a shell it had never tried. Driven against a real one, in both directions.
- **Six suites left a scratch directory behind.** Each builds a real repository and removes it while
  ignoring errors; git writes its loose objects read-only, and removing a file needs write
  permission on the directory rather than on the file — so it always succeeds where this was
  written and fails where the file's own attribute is checked. The repair already existed in the
  tree and is reused; the two hooks that may not import it carry the same algorithm locally.
- **Two more fixtures spliced a path into generated shell source unquoted**, where a backslash is an
  escape rather than a separator. That is the third fixture in this release undone by the same
  assumption about what a path looks like.

### Fixed — a guard that read a real path as shell shorthand

- **A tilde anywhere in a path made the write guard withdraw**, so a platform whose temporary paths
  carry an eight-character short name put one in the third component of an absolute path and the
  guard let a shard write through. Home shorthand expands only when the tilde **opens** the word;
  anywhere else it is an ordinary character. The rule asks that structural question now, so a new
  short-name shape needs no new entry.
- Four test fixtures were comparing a version-control path, which answers in forward slashes
  everywhere, against a standard-library path, which answers in the platform's own — one directory,
  two spellings, compared as text. One spliced an unquoted path into a command it then split with
  shell rules. One handed a launcher a program name with no separator in it. One hard-coded a signal
  number that is not the same number on every platform.

### Fixed — a phase that merged but never closed

- **It won the running-plan search for ever.** The close writes the merge stamp and never the
  status, deliberately: the status is the claim that sign-off passed, and that verb holds no basis
  for it. So every reader that resolves "the phase in progress" kept returning a phase whose branch
  had landed hours earlier — and with no genuinely running phase left, the plan gate's tier resolved
  to its strictest reading rather than the advisory one, permanently. Every reader now excludes a
  phase carrying a merge stamp, the state names the stale one, the doctor prints it, and the report
  says the contradiction out loud instead of printing a merge stamp beside an "in progress" chip.
- The writer was deliberately **not** changed: a case pins that the cleanup gate must verify a done
  status rather than produce one, and writing it at the close would make that gate satisfy its own
  first precondition.

### Fixed — a declared file with a line range

- **The schema allows a `files` entry to carry a line range**, and three places built a filesystem
  path from the raw entry. Two of them reported a file that *exists* as missing, inside the advisory
  an operator is asked to trust. The third dropped a line-scoped declaration out of the gate's
  covered set — which this same release made louder, since the coverage line now reports what a run
  did not touch, so a silent drop had become a printed claim about a file the run touched exactly.

### Fixed — checks that credited what they had not proven

- **A filter term that could not narrow anything** was trusted without being tested: the check took
  the first word of the first phase's title, and a single common letter matches every row of any
  report. The candidate is now checked against every row before it is adopted, and the note says
  which word was rejected.
- **A breach printed commits multiplied by unpaired rows** under the name of one of them. It counts
  commits once per commit now and reports the unpaired rows beside them, both named.
- **The export check computed an index for a column and never read it** — the widest free-text
  column, and the one the comment above it describes a defect in. It is asserted now, against the
  text the page itself renders.
- **A refusal's one empirical sentence is pinned.** An operator reported that this gate stopped
  executors repeatedly and that none tried to route around it, crediting the sentence saying the
  three wrong moves have actually happened. Every other fragment had a case; that one did not.

### Added

- **The coverage line reports the declared files a run did not touch**, beside the ones it did — the
  half that tells you a green gate exercised the work rather than an unrelated subset. An empty
  complement is its own sentence, distinct from a task that declares no files at all.

## [3.0.0] - 2026-09-18

The major exists for one refusal that 2.3.0 promised and could not make, and the release around it
is about a single question asked of everything: **does this check actually check, and does this
claim carry the thing that makes it true?** Most of what follows is the answer coming back *no* and
being repaired.

### Breaking — the deprecation 2.3.0 announced arrives

- **A `tests.add` entry that names no file is now a FINDING**, on a task in `tests.mode: "tdd"`
  that is not `done` or `cancelled`. It was a warning through the whole 2.x line, and that
  warning's own text named this release as the one where it would refuse. `COMPATIBILITY.md`
  carried the same promise. The order is announce, then enforce; this is the enforce.
- **A plan written before the rule has a migration, and it runs on a plan carrying only this
  finding.** `scripts/manifest/repair-tests-add.py <manifest>` reports every entry the rule reaches
  and `--apply` rewrites the ones that already spell their path. Delivering the refusal broke that
  script first — it declines to touch an invalid manifest, so the entries it exists for were
  exactly the ones that stopped it. A repair that cannot run on the fault it repairs is worse than
  no repair; this rule's own finding is excluded from its two validator gates.
- **Upgrading a manifest that carries such an entry:** it becomes invalid, and the verbs that
  mutate a manifest refuse while any finding stands. The repair script the finding names is the way
  through. The scope verb older prose points at is not, because it is one of those verbs.
- **Settled tasks and other test modes are untouched.** A closed task's `tests.add` is a record of
  work already judged.

### Added — the product can be asked what it cost, and what that cost bought

- **A run's context is split into what it read for the first time and what it re-read**, with the
  highest context a run reached beside them. One total could not tell an operator whether a task
  was expensive because it did a lot or because it lived a long time, and those have opposite
  repairs. Where the recorded history cannot support the split, it says so rather than presenting a
  total as though it were one.
- **`/audit:usage --json` carries a `planCost` block** answering whether working through the plan
  costs less than working without it — as named comparisons, never one ratio. A task's own narrowed
  gate against its phase's, on the same task; a gate run that reused a verdict against the run it
  repeated; a task's spend against its siblings in the same phase. Each answers or refuses on its
  own and names its subjects when it answers. **Over every history this project has, all three
  refuse**, and the refusals say which run would supply what is missing — a single figure here
  would be the most quotable number the product could print and the least checkable.
- **An executor is handed the files its task declares** and the answer to the question it would
  otherwise search the repository for. An agent that greps a repository pays for the repository.
- **An agent's life has a configured bound** (`executor.maxHours`), because cost per turn grows
  with an agent's age rather than with its task's difficulty, and the procedure now says what an
  agent does when its context has outgrown the work left in it.
- **`/audit:status --short`** is the condensed view an automated run echoes; a person typing the
  command still gets the whole thing. **`--section <key>`** projects one key of the same payload —
  not a recomputation — and a key the payload does not have is an error naming the keys it does,
  never a `null`.
- **A task is closed by a verb** (`audit-task.py done`) rather than by two hand edits, and a task's
  commit is recorded by one. **A phase records when it started.** **A high-risk confirmation can be
  given in advance and recorded.** **A retry carries what the last attempt learned.**
- **The tracker connector is a module the core does not depend on**, proved by a lint that reads
  the real import graph rather than a list somebody maintains. A plan that enables the connector
  while naming no board is a doctor **finding** that names both missing keys — a tracker that stops
  being updated while the board still looks maintained is worse than one that errors.
- **First contact:** one command reaches the smallest honest plan, the README opens with what a
  coding agent cannot do alone, and the worked example runs a different test runner than this
  repository's own.

### Changed — the instructions cost what they are worth

- **The orchestrator's reference is split by what a command actually runs.** Executing a task and
  signing a phase off are two procedures a command either performs or does not; they are
  `reference/execute-task.md` and `reference/phase-signoff.md` now, and what stays behind is the
  vocabulary, the preflight and the pointers. Nothing was rewritten in the move.
- **Two commands carry `disable-model-invocation`**, keeping their description out of every session
  while leaving them typeable. A fenced invocation of such a command under `reference/` would be an
  instruction the pipeline is refused, and a check now says so where it is written.
- **The gate summary prints the verdict rather than an inventory**, and the per-file sweep stops
  paying for rows that passed.
- **A phase sign-off creates and starts a task before spawning a fix run.** Sign-off runs only when
  every task is `done`, and the plan gate opens a file only through a task that is running — so the
  older sequence could not work, whatever the index said.

### Fixed — guards that read a spelling instead of an operation

- **The shell-write guard decides where a write lands, not how its path was spelled.** A relative
  name was resolved against the repository root wherever the command ran, so a write into a
  directory outside the repository was refused with a message naming a repository path that does
  not exist — while the same write spelled absolutely was allowed. It reads the command's own
  working directory now, follows the directory changes the command performs, and withdraws with a
  stated reason when that cannot be established.
- **Every interpreter the refusal names is watched, in the spelling people write.** The in-place
  edit flag is read out of a bundled form, with or without a backup suffix, for each of them — the
  commonest spelling of one was going through while rarer ones were caught.
- **The plan gate judges an edit inside a worktree of the project.** It resolved the project from
  the directory the session started in and read "not under it" as "not ours" — a silent allow. An
  orchestrator hands its agents worktrees, so the gate was inert for exactly the writer it exists
  to bound. It asks git which repository a path resolves into, and refuses rather than guessing
  when no directory can be placed.
- **A refusal names a route its reader can take.** Against a file declared by a finished task the
  gate told the reader to start that task — a command that refuses — and forbade, in its last
  clause, the route sign-off actually mandates.
- **MCP writes reach the plan gate, the journal and the self-edit rule**, bound to the operation
  rather than to a tool's name. **A heredoc body is data**, not a command the history guard
  classifies. **A shard rewritten by a stream editor is refused as its edit already was.** **A
  destructive git command is refused while uncommitted work exists.** **One file gets one verdict**,
  whichever writer wrote it.
- **The advisory speaks once per session and then counts**, instead of once per file in a batch.

### Fixed — locks, and what a lock answers

- A contended lock is **waited for**; a lock you already hold is **answered**; a takeover has
  exactly one winner. A lock that could not be taken is not a lock that is held, and an interrupted
  take leaves nothing behind. A release checks the **whole** identity it was given rather than half
  of it. The panel and the usage backfill take the lock every other command takes.

### Fixed — checks that credited what they had not proven

- **The gate a task runs is derived from that task's own tests**, and a started task's gate can be
  corrected. A red that measured nothing and is not this work's is **could-not-run**, said in those
  words. A step that collected nothing says so on its row. A red gate names what failed. A signal
  death is retried once at a lowered bound and says so. A tree already measured is not measured
  again — unless the gate grades something the identity cannot see, and that hole is now closed;
  the identity also survives a path that passes through a symbolic link.
- **Cases that graded other files by a list somebody maintained now read the tree**, with a floor
  so that a walk which stops matching fails rather than reporting nothing to fix. Turning the first
  of those into a walk immediately surfaced callers the list had never named.
- **A red-first proof that could not be made says so and carries why**, and the reviewer is handed
  the claim and asked whether it holds.
- **Mutation rows that credited a case they never reached are repaired**, including one whose
  target file had drifted out of the shape the row needed — the sweep now derives that target and
  refuses loudly when the tree holds none. The script that mutates a file to prove a check **refuses
  a file it did not write**, so its own mid-run state can never be read as somebody's work.

### Fixed — the record, and what it can be asked

- The evidence ledger **carries the journal's chain**; every event **names the agent that caused
  it**; one session writes one journal file and a continued agent's spend follows it; a tracked
  journal file that has gone **turns verify red**; a verification carries the tree it was taken on.
- **One JSON encoding**, migrated once and held by a lint. **Plans written before a rule get a
  migration, not a finding.** A decision, a wrong bug, and documentation output each have a home in
  the plan. A run from outside is a row rather than a gap.
- **A verb that writes another phase's shard says which branch that phase is on** — a warning, not
  a refusal, because naming it is the whole fix. It stays silent when the phase records no branch,
  and that silence is asserted by a case rather than left untested.
- **The verb that dirties the manifest index says so and names the tool that lands it.** That tool
  existed and appeared in no document; its name reached a human only in the refusal that fires
  after the mistake.
- **A refusal on a brief marks the span it matched** instead of diagnosing a cause it never tested
  for, and every prose flag names the route that takes text no shell can rewrite.

### Fixed — the report and the panel

- The commit-sha copy button's fallback reaches its own payload; it had selected by a class
  belonging to the other caller of the shared helper, so a browser refusing clipboard access left
  the button reading as though nothing had been asked. The shipped example now carries a task with
  a commit that resolves, so the assertions that grade it actually run.
- The offered bar, what a gate caught, the record that the panel was opened, and whether a close
  matched what was asked.

### Documentation

- **No comment, docstring or document in the published tree cites the private register any more.**
  The rule that grades this was wrong about its own subject four times over — one id spelling of
  two, a linter's own codes convicted as citations, three of the places a string reaches a reader,
  and an exempt-file list borrowed from a different scan. Each was found by searching after the
  rule reported the tree clean.
- `before-you-claim` — seven evidence questions at the moment of writing, and a hook that asks a
  commit for them. `orchestrating-parallel-work` — the questions a mechanism cannot read.
- A token-efficiency audit of this project's own run is published under `docs/research/`.

## [2.3.0] - 2026-09-11

### Fixed — the recovery `orchestrator.md` prescribes for a plan-gate refusal was unreachable

- **`/audit:task scope` takes a widening on the running task the orchestrator sends you to, and in
  2.2.0 it refused one.** `reference/orchestrator.md` prescribes exactly one recovery for the
  moment the plan gate refuses a file a task genuinely needs: widen `task.files` through this verb
  and then tell the **running** executor to carry on, because a re-spawn throws away everything it
  has read. The same document's *Execute the task* step sets `task.status = "in_progress"` and
  increments `task.attempts` before it spawns anything — and 2.2.0's `scope` refused on each of
  those signals independently (`status != "pending"`, then `attempts > 0`). So the task the remedy
  names failed the gate by construction: the route the document sells as the cheap one was the one
  route an operator could not take. Reported from a live phase run, where the only escape was hand
  editing the shard and the index under the lock — the operation this verb exists to replace.

- **What the guard grades is the SHAPE of the change, no longer the call.** `files` and `tests.add`
  may GAIN entries on a task that has started; nothing may lose one, and no other field may move at
  all. That is the one change which cannot re-judge what already happened — `_invariants.commit_scope`
  reads `task.files` live, so growing the list can only turn a breach into a pass, and the plan gate
  reads the same list forward, so growing it only ever allows an edit it was refusing. Every other
  shape meets F190's refusal exactly as before, with its own sentence and its own basis.

- **The behaviour reached the tree without an entry, and this release is the remedy rather than a
  new capability.** It also reached the tree without a case naming the flow it repairs, which is the
  half being closed here: `plugins/audit/tests/test_audit_task.py` now drives the documented
  recovery end to end, with the prescription and the state read out of `orchestrator.md` rather than
  restated beside it — so a reworded prescription, or a gate tightened back, has to come past the
  case instead of drifting away from the verb it names. The paired negative sits with it: a call
  that gains a path while losing one is still refused, names the path it would drop, and writes no
  byte.

### Fixed — the audit trail could lose rows, and every gate stayed green while it did

The headline of this release, and the reason it is a release rather than a patch. `audit-journal.py
merge` — a verb this version adds, see *Added* below — built its result from the two sides it was
handed and overwrote `--file` with it. The target was never read. So a stale extract destroyed rows
at exit 0 while `verify` reported the survivors "chain cleanly", which they did. Four doors into that
loss were found by review, one round after the other, and each is closed with a case that failed
before the fix and a second case proving the guard stays quiet on a legitimate merge:

- **a stale `--ours`/`--theirs` pair** — the result is graded against the file it would replace
  with the same presence-and-order test `verify` trusts, and a merge that would lose a row is
  refused, naming the first row it cannot account for and both counts;
- **a row typed into a conflicted file while resolving it** — in neither index stage, so no union
  could hold it; a presence-only comparator asks that one question, because the conflicted file's
  order is two stages with markers between them and the order-aware test would refuse every genuine
  resolution;
- **a concurrent `append` between the grading and the write** — the read now happens under the same
  lock the write takes, so a hook appending mid-merge queues behind it instead of being deleted;
- **a torn or corrupt row in the target** — refused with the line named, the way a torn *side*
  already was.

Also from that surface: `merge --json` used to print `"ok": true` over a file it had not touched
(now it writes, and says whether it did); `--file` is constrained to the journal directory, so the
basename copied out of git's conflict message can no longer create a stray file at the project root;
and a re-run over an already-resolved conflict says what it found instead of blaming a row nobody
typed.

### Added — `audit-journal.py merge` and `sessions`

Two branches that both append to the journal used to leave a conflict you resolved by hand or lost.
`merge` re-chains the union of the two sides in timestamp order, changing no row's content and
recomputing only `prev`/`hash`, and refuses rather than guesses in every case it cannot settle: a
row whose own hash does not match, no shared prefix, a torn input, two rows at one timestamp that
disagree, a name that seeds no chain. `verify` learned the other half — a legitimately re-linked
file is a warning rather than a finding, and the warning says the check cannot tell a merge from a
splice. `sessions` maps each journal file to the session that wrote it, and a row records the
session id when it differs from the file's.

### Fixed — a test runner the operating system killed is no longer a failing test

An OOM kill, a segfault in the runner or an external `SIGKILL` came back non-zero and was graded as
the work failing — a task could land `blocked` after three attempts because a machine ran out of
memory, each attempt a full executor spawn. Both signal channels are read now (a negative exit is an
observation; the shell's `128+N` is a convention, narrowed to signals that terminate by default and
resolved on the machine that ran), the outcome is `could-not-run` with the `GATE COULD NOT RUN`
banner `orchestrator.md` keys on, and the rule there is: fix the runner, do not spend a retry.
Review found and closed two holes in the first version — a runner whose report shape the counter did
not know (`mocha --reporter json`) was excused as a crash, and `pre-commit` could never reach the
arm at all — and one more: TAP's plan line, which the classic form prints *first*, no longer counts
as the run having ended.

**And a step that timed out no longer prints `GATE GREEN` and exits 0.** In every release through
2.2.0 the human verdict line and the ledger disagreed: a step killed by the timeout was recorded
`timed-out` in the evidence row while the line an operator reads said the gate was green and the
process exited 0 — so a run that never finished could be committed as a pass unless someone read the
ledger. Two field sessions did read it, which is how this was reported. The verdict now says `GATE
TIMED OUT` and exits 1, on both the plain timeout and the `trap … TERM` spelling of it.

### Changed — `/audit:init` derives a task's gate from what the task touches

The largest source of false red gates on record was contention the plugin itself created: every task
got the phase's full suite as its gate, so a task touching four files ran the whole test suite, and
two phases in parallel put eighteen `jest` workers and as many `mongodb-memory-server` replica sets
on ten cores. Memory was never the constraint; CPU starvation made replica sets miss their election
timing and manufactured failures no diff explained. `init.md` now says what a task gate is *for* —
whether this one change did what it was asked, on every attempt — as opposed to the phase gate,
which asks whether the repository is still whole and runs once at sign-off; and it derives each
task's `tests.gate` from the files it touches, `coveringTests` and `tests.add`, against the
registered area roots, with the wide entry as the honest answer when derivation fails and the reason
written into the task. Narrowing a task's gate never narrows the phase's. Measured on the demo
generator with one seed, before and after:

    python3 plugins/audit/scripts/demo/gen-demo-manifest.py --seed 7 <out>   # then read tests.gate per task

nearly every generated task moves from the phase's `test` key to `yarn test --findRelatedTests
<its own files>`.

### Fixed — the doctor names the cause it actually found

A fabricated row spliced between committed rows and re-chained is a WARNING (see `merge` above), and
`/audit:doctor`'s only repair text for it named the wrong cause — "out-of-band drift: a git checkout,
a script, or a shell write". Each warning class now gets its own advice, a class with no advice gets
a pointer and no guessed cause, an unrecognised warning arriving beside a recognised one is no
longer dropped, and where the code cannot tell a merge from a splice it says so instead of sending
an operator to look for a merge commit that may not exist. `README.md` no longer promises a
`/audit:doctor` FINDING for that class, and no longer promises the doctor names which rows arrived
when it reports how many.

### Fixed — the plan gate says an uncovered file is uncovered once, not on every edit

From a field report that counted the same verbatim paragraph on roughly sixty files across several
hundred edits in one afternoon — with the hook asking the model to relay each one. The tier was
advisory throughout and the sentence was right exactly once. The first edit of an uncovered file
speaks the paragraph; later edits of the same file in the same session return one line; a different
file speaks again. The gate **event** is still recorded on every edit — the throttle thins what the
model relays, never what the log holds — and the decision is untouched.

### Fixed — the plugin's own commits land in repositories that enforce conventional commits

`commit-audit-state.py` and `commit-manifest-index.py` lead their subjects with a fixed lowercase
word, which is the one shape none of commitlint's `subject-case` transforms can equal, and
`header-max-length` is pinned beside it.

### Fixed — a configuration token, two checks and five sentences described mechanisms the code did not have

`hooks.json` registers each guard with `ask` or `open`; that token is `py-launch.sh`'s **fail mode
when no interpreter exists** — loud for the blocking guards, silent for the advisory ones — and not
an enforcement strength, which is how a field report and this project's own maintainer both misread
it. Nothing about the mechanism was wrong. What was: `tools/check-prohibitions.py` filtered on that
token and *wrote as its reason* that a hook launched `open` cannot return a decision (driven: it
can), and `SECURITY.md`'s per-hook fail-mode table was a description nothing compared to the wiring.
The check now asks the property it wants — does the hook's source emit a permission decision — and
binds the token to it in both directions; `gate-parity.py` compares the table to `hooks.json`,
reading the loud token, the default and the decision event off the launcher rather than restating
them. Also corrected: the guide's `KNOWN_LAYER_DEBT` denominator, rotted in five sentences the
lint deliberately cannot see (`N of the M <noun>` is author-enforced by design), and a list anchor
whose regex ran past its own function and reported a status the verb no longer refuses.

### Performance — measured, with the command that re-derives each figure

The two suites that bound the selftest sweep's wall clock re-parsed the tree per case. Following
the `_scan_edges` precedent, `config_key_reads` is memoised for the default tree (keyed by
vocabulary, since `config_read_violations` always passes one), and `_tokenize` — the hottest
function in the prose scan, entered several times per line as itself and as its neighbours — sits
behind a bounded LRU. Each memo carries the five-case pair the precedent set: same answer as
uncached, callers get their own containers, memo in use, a fixture tree not served, a fixture not
poisoning the default. Hook import latency is unchanged, which is the number that matters most
because hooks run on every tool call. Re-derive rather than trusting a figure written here:

    python3 tools/bench-hooks.py --gate
    /usr/bin/time -p python3 plugins/audit/tests/test__deps.py --selftest
    /usr/bin/time -p python3 tools/sweep-selftests.py

The journal suite got slower on purpose: it now proves the concurrent-append fix with a real second
process behind the lock, and crosses a wall-clock second deliberately so a timestamp-dependent case
runs its hard branch every time instead of when CI happens to be slow.

### Deferred — the host-wide gate lock waits for 2.4.0, as a budget rather than a mutex

A host-wide lock serialising test-gate measurements was built for this release and then removed from
it: two review rounds each found two blockers in it — a killed gate stranding a lock every other
gate on the machine then waited an hour on, a zero-byte claim no advertised escape could clear — and
its failure mode was a machine-wide stall. Every one of those was repaired and proven before the
decision; the decision is that a concurrency feature which fails review twice does not ship in a
release whose headline is that the trail can no longer lose a row. The plan-shape change above
removes most of the contention the lock existed for. What returns in 2.4.0 is a **budget** — N
concurrent measurements sized to the machine — not N=1.

### Known open

**One of these is a security gap, stated first.** `guard-secrets-read` refuses a dotenv file that a
command or tool call *names* — `cat .env.production`, `grep … .env.production`, a `Read` of it —
and does so identically in every version. It does **not** see a read that reaches the file without
naming it: a recursive `grep -r <word> ./`, the `Grep` tool over a directory with no glob, `diff` of
two env files, a `for f in .env.*` loop, `xargs cat`. Those pass silently, and an allow writes no
event. That is the mechanism consistent with both field reports of a `.env.production` read under
auto mode — not the guard's `ask` registration, which is its no-interpreter fail mode and never its
decision. It predates this release and is not made worse by it; it is the first item of the next
one, because a guard widened in an evening to cover `grep -r` is a guard that over-fires and gets
routed around. Until then the load-bearing control is the one `SECURITY.md` already names: the
sandbox and a `Read(.env*)` deny rule in `.claude/settings.json`, which `/audit:doctor` warns about
when absent.

Recorded, not fixed here: nothing yet tells an operator which copy of a guard is running when they
rely on a rule it enforces — this project's own hooks ran from a stale installed copy for most of a
day; the gates never open a browser or start a server, so a blank page survived nineteen green
phases in the field; a red gate does not yet name the failing test; `bash-write-guard` can name a
long-finished background job as a suspect for a write it could attribute by time; interpreter
heredocs whose writes stay under `docs/` are refused inconsistently; directly requested work and
documentation output have no home in the plan. The private register carries each with its
measurement, and they are the shape of the next release.

## [2.2.0] - 2026-09-09

**A minor, because the default output of a command you already run is different.** `--view all`
gives you the previous render byte for byte, and nothing about the machine surface moved: `--json`
is unchanged key for key. Two flags are new.

### Changed — `/audit:status` lists the work in hand, not the whole plan

- **The default render narrows to the live phases, and says what it folded.** `commands/status.md`
  orders the model to print this command's stdout verbatim, so the render's *length* is what every
  call costs — and a plan's archive only grows. Finished phases (`done`, `cancelled`) now fold into
  a single line naming how many phases and how many task rows are out of sight and the flag that
  brings them back. A plan whose phases are all finished opens on everything instead, because an
  empty table answers nothing.

  **`--view active|archived|all` is the flag, and `--view all` is the previous render byte for
  byte.** `active` means active *and* pending — both are work nobody has finished — so there is no
  fourth spelling. The three words, and the default rule behind them, are the report's toggle and the
  panel's Overview select — `_seg_of` moved down to `_manifest_vocab` beside the `status` tuple it
  folds so the three surfaces read one answer rather than three copies. Like `--phase`, it scopes
  the human render alone: totals stay whole-plan, `--gate` grades the whole manifest, and `--json`
  emits the whole rollup.

- **`--json --section <key>` prints one top-level key of the payload.** Additive: the bare `--json`
  output is byte-identical, no key stops being emitted and nothing is reordered, so
  `COMPATIBILITY.md`'s promise is untouched. It exists because the orchestrator's budget check read
  the entire rollup to reach one array inside `usage`, and now reads `--json --section usage`
  instead. A key the payload does not have is a usage error naming the ones it has, rather than
  `null` — `usage` is absent exactly when metering is off, and `null` cannot say which of those two
  it means.

### Fixed — from a field report: a guard people route around, and a commit commitlint refuses

- **Rule #1 stopped refusing an interpreter body that merely *contains* shell-read text.** Its
  second arm greped the whole body, so a list of example commands — a fixture, a table, a test
  case about this very guard — was graded as reading a secret. Measured: a data-only body was
  refused while the same text as prose was not. It blocked three commands in one session here, and
  both the reporter and this repository worked around it the same way — write the script to a
  scratchpad file and run it from there, **which is worse for security than what was refused**.
  That is the failure mode this project names by its own rule: a guard people learn to step around
  guards nothing.

  The arm now grades the *arguments of a call that actually shells out* — `subprocess.run`,
  `os.system`, `child_process.exec…` — and no other text in the body. `subprocess.run(["cat",
  ".env"])` is still refused. The cost is stated rather than discovered and is **one shape, not a
  class**: a command assembled into a variable escapes only in a heredoc, because the inline `-c`
  form is still caught by the outer shell lane. Both halves are asserted.

- **`commit-audit-state.py` writes `chore(audit-state): <phase> — …` instead of
  `audit-state(<phase>):`.** The old type is unknown to conventional-commit tooling, so husky +
  commitlint rejected the commit **after** the script had staged the files, leaving the caller to
  finish by hand. Taking the type from `meta.commit.type`, as suggested, would have destroyed the
  property the literal exists for; moving the literal to the **scope** keeps both — `chore` is in
  commitlint's default enum, and `git log --grep audit-state` still separates these from task
  commits for ever, because a task commit's scope is its phase id and nothing in a manifest can
  reach the scope.

### Fixed — four `/audit:usage --by` values nobody could find

- **`--by attr`, `--by branch`, `--by session` and `--by hour` all worked and none was documented.**
  Found on the first run of a new check rather than by reading: nothing in this repository compared
  a documented flag's **values** against the parser that takes them. `_refs.command_flag_drift`
  compares flag *names* between the command doc and the README — two documents, no parser — so the
  value list inside an `argument-hint` was unread text.

  `_help.command_choice_drift()` now constructs each command's parser and asks argparse itself,
  **in both directions**: a value the doc advertises and the parser refuses is a promise the product
  breaks for anyone who copies it, and a value the parser takes that the doc omits is a capability
  nobody can find. It asks argparse rather than the source because four of the five value lists in
  the plugin spell `choices=list(_cli_fmt.MODES)` or `sorted(_vocab.VIEW_SEGS)` — calls, not
  literals — which is also why `audit-doctor.py` grew a `build_parser()`: its option surface had to
  be reachable without starting a process.

### Fixed — work computed for output nobody prints

- **The usage block stopped sweeping the ledger for aggregates the terminal never shows.**
  `byModel` and `byAuthor` are `--json`-only and were a quarter of this command's whole runtime;
  `byPhase` is read for one clause that prints only while a phase is running, and `budgets` renders
  nothing unless a phase declares one. Each is now computed where something reads it. The usage
  line is pinned byte-identical, because a saving a reader can see is a change rather than a
  saving. `--json` and `--gate` still receive the whole block. The `since`/`until` window is
  deliberately still unused: narrowing it would change an all-time figure, and a number that
  quietly changes meaning is worse than one that took longer.

- **The evidence boundary is read on the paths that consume it.** It was read on every invocation
  behind a comment calling it *"a directory listing and a JSON read"*. It is not: every row of every
  recorded run is parsed so that one `min(ts)` can be taken. The human render is byte-identical
  with a boundary and without one — that, rather than the cost, is what licenses the change — so
  `--json`, `--gate` and `--discovery` still compute it and the terminal render no longer does.

## [2.1.1] - 2026-09-07

**A patch, and three of its fixes are why it should not wait.** The phase review that belonged
before 2.1.0 was run after it, and it found that the sweep could remove a worktree it had not
measured. Two field reports from live runs on other projects arrived in the same day and are
folded in. If you are on 2.1.0, take this one.

### Fixed — the sweep could delete work it never examined

- **The sweep acted on a different worktree than the one it checked.** `git worktree add --force`
  legally puts two records on one branch. Provenance and cleanliness were measured per record and
  then thrown away, so a plan could report *"keeping /a — not created by this plugin"* and remove
  `/a` in the next line, judged by `/b`'s answers. The plan now carries the record it measured,
  and the branch is not deleted while any worktree still holds it.
- **"Do not delete the directory you are standing in" was blind one directory down.** The check was
  path equality where its own docstring said *inside*, so from `<worktree>/src` it never fired.
  Reproduced: `git status` calls the tree clean, `git worktree remove` exits 0, and the directory
  and its `.env` are gone. It is containment now, with a separator boundary so `repo-P1-old` is not
  a child of `repo-P1`, and the innermost match wins.
- **A precondition that failed OPEN now fails closed.** "The caller did not establish where it is
  standing" and "the caller asked, and is outside every worktree" were one value. The panel passed
  the first one literally, so a panel served from inside a phase worktree could remove the
  directory it was being served from.
- **Provenance proved the plugin made *a* worktree, never *this* one.** The marker records the
  phase and branch it was written for and only `createdBy` was read, so `git switch` inside a phase
  worktree handed one phase's open directory to another phase's sign-off verdict. Both fields are
  compared now, and the refusal names both sides.
- **A malformed `tasks` array read as a fully settled phase.** A list of bare ids passed the
  settlement gate with a `why` that asserted *"every task is terminal"* about a list it never
  looked at. An entry it cannot read is a refusal now.

### Fixed — sign-off

- **`meta.merge.auto: false` turned a real refusal into exit 0.** A `parentBranch` this clone does
  not have came back as *"deliberately unmerged"*, with the actual reason never printed. A refusal
  outranks the switch.
- **`--no-ff` was silently dropped** when the parent is checked out nowhere — a fetch cannot make a
  merge commit — so the run fast-forwarded and reported success. It refuses and says why. This
  matters twice: `--no-ff` is the documented remedy for a not-a-fast-forward exit, and in that
  topology the remedy could never have worked.
- **`git branch -d` refused branches that had landed.** It grades from HEAD, and after a merge into
  a parent checked out nowhere HEAD is never the parent — measured on a real repository, exit 1 and
  *"not fully merged"* about a branch just proven contained, after its worktree was already gone.
  Deletion is guarded on the branch's own sha now, which refuses exactly what a force delete would
  not: a ref that moved.
- **`phase.mergedAt` is written before the cleanup, not after**, and a stamp that fails holds the
  cleanup back. A deletion is a consequence of the merge; the record of the merge must not depend
  on the consequence succeeding.
- **An already-landed phase is stamped.** The re-run the docs tell you to make after merging by
  hand removed the worktree, deleted the branch, and wrote no `mergedAt` — leaving the phase
  unsettleable for ever.
- **...and the stamp was going to a plan that did not carry the phase.** Found only because the
  failure became load-bearing: the write was redirected to the parent's worktree, whose copy had
  never heard of that phase, and the run exited 0 with `mergedAt` written nowhere.
- **`--dry-run` previews the cleanup**, computed against what the merge is about to make true, and
  says that it is conditional. It used to show the merge and nothing else while the same command
  without the flag removed the worktree and deleted the branch.

### Fixed — reported from live runs on other projects

- **`run-test-gate.py` now applies `meta.nodePreamble` itself.** The documentation named it four
  times; the script had no handling at all and spawns its own shell. Two gate runs recorded exit
  127 — a `PATH` problem — as evidence, so a committed ledger carries false failures for ever.
- **The plan-gate refusal speaks to the right audience.** A subagent was told to *"add a task
  covering this file to the manifest"* — something it may not do and has no channel to ask about.
  One executor stopped to ask its operator; in another run the same refusal produced three
  different resolutions, four of them the agent editing the manifest itself. A subagent is now told
  to stop and report, is told it will not be re-spawned, and **the manifest exemption no longer
  extends to subagents**.
- **`NO OVERLAP WITH THIS WORK` distinguishes two situations it used to render identically.** A
  runner printing suite paths while the task declares sources now matches `tests/foo.spec.ts` to
  `src/foo.ts` — one report saw this warning on 9 of 12 tasks for that reason alone. It still fires
  where it was earned: the other report called it the best thing in the plugin because eslint and
  tsc named real files and none was the Markdown that task owned. The match widens only onto
  test-shaped paths and only onto the exact stem they carry.
- **`tests.add` is unioned into `task.files`.** A tdd task creates the file it names, so a scope
  that excluded it failed the task's own commit; one operator hand-fixed 13 tasks.
- **`tdd` with no case named is warned about**, at creation and in the validator, for unfinished
  tasks only — a case named after the task is done is not a red-first case.
- **A task commit can satisfy `manifest-revalidated`.** `task.files` lives in the shard a task
  commit stages and `fileIndex` lives in the index it may not, so a scope corrected mid-run
  breached on every later commit — 39 times across 10 of 12 tasks in one run, 93 in a phase of
  another. The pairing is deferred per commit and **asked of the manifest as it stands**, so it is
  a moment that cannot be true rather than a rule that is waived.
- **`set-priority.py` no longer refuses a lock you are holding yourself.**
- **A write made by a session's first `Bash` call is journalled.** The Bash lane had no
  pre-pass, so the first shell write of a session was seeded over and lost — `audit-journal verify`
  then reported *"an edit the journal never saw"*, correctly. The offered cause (heredocs) was
  reproduced and refuted before anything moved.
- **`/audit:phase 2` resolves.** One resolver for every script: exact, case-folded, then a bare
  integer onto `P<n>` when that phase exists — and the refusal names the ids that do.
- **Rule #1 tells reading a secret from writing about one.** Naming a secret filename in a comment,
  a docstring or a printed sentence inside an interpreter body was refused as reading it. It grades
  on the paths a read call names now, keeping the shell-read matcher for a read hidden in a
  subprocess list. The refusal also names the form you actually typed rather than always saying
  `python -c`.
- **The handbook can no longer advertise a flag nothing accepts.** A flag removed properly — parser,
  tests, and a comment at each site explaining the removal — stayed "carried" because the detector
  was a text scan that found its own obituary.

### Changed

- `/audit:doctor`, the panel and every `/audit:worktree` verb keep working on **git 2.34**
  (Ubuntu 22.04 LTS): `worktree list --porcelain -z` arrived in 2.36 and there is a fallback now.
- The orchestrator reference says a widened scope **continues** the running executor rather than
  replacing it, and the executor prompt says what a gate failure in a file it does not own is.

## [2.1.0] - 2026-09-07

**The worktree and merge half of the pipeline was prose, and prose had three
things wrong.** `/audit:worktree` composed a path and recorded it nowhere, so
nothing could enumerate what it had created and nothing ever cleaned up; sign-off
steps 5c–5e were git commands the model typed. Measured on the repository that
dogfoods this plugin: 29 linked worktrees, 27 of them holding branches that had
already reached their parent.

### Added

- **`/audit:worktree` grew `list`, `remove` and `sweep`** beside `add`, and every
  verb is a script call rather than a paragraph. `sweep` is **read-only until you
  pass `--apply`** plus a verb — `--remove-worktrees`, `--delete-branches`,
  `--prune`. **Four conditions, and the first two are about permission rather than
  safety:** the plugin must have *created* the worktree (`add` records that in the
  worktree's own admin directory, where it dies with its subject), the phase must be
  *settled* — signed off, no task still open, `mergedAt` recorded — and only then
  does "branch contained in its parent" and "tree clean" decide. A worktree you
  opened yourself, or a colleague's, is indistinguishable from the plugin's by branch
  name and merge state, so nothing but an explicit record can tell them apart.
  `remove --path <dir>` is how a worktree the plugin did not create comes down: one
  directory, named by the person who wants it gone.
- **`meta.merge`** — three switches deciding what sign-off does once a phase's
  tasks are done: `auto`, `removeWorktree`, `deleteBranch`. All three are on when
  absent, so every existing plan behaves exactly as it did. **`auto: false` is the
  human-in-the-loop switch**: the phase is still reviewed, gated and committed, and
  the run stops before the merge and prints the command. It exits **0** — that is a
  choice, not a failure — and stamps nothing.
- **The panel edits where a phase lands, and shows what is left over.** The Branch
  card gained the merge target (`meta.developmentBranch`, reachable only by hand
  before), the three switches with the key that decided each, and a live worktree
  table with a Sweep button. That button is the panel's first git write and goes
  through the same path as a config save: the loopback guard, the manifest lock, a
  dry run whose rows fill the existing confirm dialog, and a journal row.
- **`/audit:doctor` reports what earlier runs left behind** — worktrees whose branch
  already reached its parent, records pointing at deleted directories, and branches
  it could not compare. It reports and never reaps: the remedy it prints is the
  read-only command.

### Fixed

- **Sign-off could not complete inside a worktree.** `git switch <parent>` fails
  there with `fatal: '<parent>' is already used by worktree at …` — so the
  documented sign-off was unavailable on exactly the runs `/audit:worktree`
  recommends. The merge now happens in the worktree that already holds the parent,
  or as a fast-forward with no checkout at all. Nothing moves your HEAD.
- **`phase.mergedAt` was written into the directory about to be deleted.** A phase
  that ran in a worktree stamped its own copy of the plan, and the surviving copy
  still read `null`. The stamp now follows the merge.
- **`git branch -d` was trusted to know whether a phase had landed.** It grades
  reachability from HEAD, not from the phase's declared parent — measured, it
  deleted a branch whose `parentBranch` was `develop` while the work had only
  reached `main`, exit 0. Deletion is now gated on
  `git merge-base --is-ancestor <branch> <parent>`.
- **`/audit:doctor` turned a question git refused into an accusation.**
  `check_branch_naming` read `merge-base --is-ancestor`'s exit code as a boolean, so
  exit 128 — a `parentBranch` this clone does not have — printed as a definite
  *"is NOT yet merged"*. It now answers contained / not-contained / **could not
  say**.
- **`phase.mergedAt`'s schema description** said "the development branch" while
  sign-off has merged into the *resolved parent* for as long as `parentBranch` has
  existed.
- **The shell-write notice went quiet for the rest of a session once agents ran.**
  `guard-bash-writes` reports a `Bash` write no tool edit and no `in_progress` task
  accounts for, and it bounds "recently" by when the guard last looked. Agents in one
  session share a state file, so a peer's look moved everyone's window forward and a
  write could land inside it unreported. Each writer now carries its own look, taken
  from the state file's own mtime — the same clock the sibling-session comparison
  reads — and a writer with none falls back to the session's floor, which is what an
  older copy's state file produces. A look that could not be established is not
  recorded at all: an unbounded window silences the guard, which is the failure this
  replaces.

### Documentation

- **The handbook's `/audit:worktree` row named a flag that does not exist**
  (`--include-strangers`, built and then removed once it was clear that adopting
  worktrees on a guessed parent is exactly what a sweep must never do), and its sweep
  card still stated the old two-condition rule without the provenance and settlement
  gates. Both are corrected, `/audit:doctor`'s card now names the residue it reports,
  and the panel section documents Sweep as its first git write and how it is fenced.
- **`SECURITY.md` gains the route.** `POST /api/worktrees/sweep` takes no path, no
  branch and no force parameter, executes only what the shared planner returned, and
  its four conditions all fail closed — removing one of them is a major.

## [2.0.1] - 2026-09-01

**A patch, and it finishes what 2.0.0 left half-done.** The portability verdict reached the
composition table, the pickers and the report — and not the Policy tab, which is the one place a
reader goes to ask what governs this project. Reported from a real repository: a project using a
handful of committed skills listed a hundred and twenty capabilities, every row reading
`policy.skills.default is allow`.

### Fixed

**The capability switchboard opens on what a clone would carry.** Every row now carries the
verdict and its basis, a row that stays on this machine is badged and dimmed, and under `strict`
the table opens narrowed — with a control that says how many are hidden and brings them back.

**What it will never hide is a row somebody wrote a rule about.** The narrowing needs two things
to be true: the capability would not survive a clone AND the policy says nothing about it. A
denied capability, an allow-listed one, and one audit itself requires all stay on screen wherever
they live — this table's job is to preview what the guard will do, and a refusal nobody can see
is a lie about that. Both halves of that condition are proven by mutation, and the browser gate
drives the real panel: it asserts the denied row survives the narrowing.

**Three empty states, not two.** "Everything discovered here stays on this machine" is its own
answer with its own repair, and the Clear-filters button would not have brought those rows back.

**The tier was being resolved in three places.** `_config_rules.portability_mode` owns the
fallback now; the doctor, the panel's write refusal and the switchboard all call it.

## [2.0.0] - 2026-08-31

**A major by this repository's own table, and by one clause of it.** `COMPATIBILITY.md`
promises that adding a config key never changes behaviour for a config that does not set it.
`portability` ships as `"strict"` and does: a repository that has never written the key gets
a control panel that offers only the skills a clone would load, and refuses to write any
other name into the plan. Nothing already written stops being read and the manifest schema is
untouched — what changes is what the panel will accept next. The promise is broken on purpose,
in the open, with the clause it breaks quoted in `COMPATIBILITY.md` beside the reason.

### Added

**A plan could name a skill that only its author has, and every surface reported health.**
An audit manifest names skills by string — `meta.reviewSkill`, `meta.areas[*].skills`,
`task.skills` — and the executor is told to load each one before it works. On the machine that
wrote the plan every name resolves, so `/audit:doctor` printed a green row; on a teammate's
clone the call fails and the task runs without the conventions it was written to follow. The
validator was quieter still: it warns only when a task resolves NO skills, so declaring an
honest empty list drew a warning while naming an unloadable skill drew nothing. Measured on a
real repository whose plan named six skills, five of them from a home directory, with four
live tasks in the phase due to run next.

**The grading, once, where discovery already is.** `_panel_discovery` now stamps every
discovered skill, subagent and MCP server with `travels` and the `travelsBasis` behind it. A
capability under `.claude/` travels; one in a home directory never does; one from a plugin
travels only when the COMMITTED `.claude/settings.json` declares it in both
`extraKnownMarketplaces` and `enabledPlugins` — and when exactly one of those is present the
message names the one that is missing, which is the trap this README has documented since a
real repository was found doing it. Matching a plugin to its declaration compares whole path
segments, because both the fetched and the checked-out marketplace layouts are live and a real
plugins tree carries backup directories a substring test would accept. Audit's own
capabilities are exempt: the plugin is the thing that runs the plan.

**Where it surfaces.** `/audit:doctor` gains a `plan portability` row — a WARNING at most,
naming each stranded name, where the plan names it, and why. `/audit:status --gate --fail-on
stranded-skills` is the CI half, deliberately out of the default gate. The panel lists every
discovered row and dims the ones that stay here, keeps them out of the pickers under `strict`,
predicts the refusal inline before a save rather than at one, and refuses the write. The
report marks a stranded name in a task's detail — graded from the repository alone, never from
a home directory, so a shared artifact still renders the same document on every machine.

**One lever, three tiers.** `portability` is `"strict"` (the default: offer only what travels,
refuse the rest), `"warn"` (diagnose everything, block nothing) or `"off"` (say nothing). The
verdict and its basis are computed at every tier that is not off; the key decides only what
each surface does about it.

### Fixed

**The policy switchboard showed a server's name where its source belongs.** For MCP rows the
panel passed the server name into the `source` column, because discovery handed back bare
strings and there was no source to pass. MCP entries now carry `project` or `user` like every
other row, and the column says which.

**A plan-skill walk existed twice as soon as it had two readers.** Which names a plan uses is
now `_areas.plan_skill_refs`, read by the doctor and by the status gate, so the two cannot
disagree about what they are grading.

**Two docstrings asserted a layer their module had already left, and a third would have.**
`_doctor_policy` opened "Layer 5" and `audit-doctor`'s module table carried a matching column;
both were true when written, and both were left behind when `_panel_discovery` moved down and
`_doctor_policy` followed it. `_deps.py`'s own comment recorded the move — nothing compared the
two documents to the table. `layer_doc_drift()` now fails the build on a docstring whose layer
disagrees with `LAYERS`, judging only a module's claim about itself so that one module citing
another's layer in prose stays legal.

**A case that could not fail, in the block that had just been written to prove a tier.**
`dp27` asserted `level != "finding"` while `Report.finding` writes `"FINDING"`, so the half of it
that named the WARNING tier was true of every row it would ever see. Repaired and then proven red
by making the row a finding on purpose.

### Consequences worth knowing before you upgrade

- **The panel will refuse a save it used to accept**, whenever a name in the patch resolves
  here and would not survive a clone. Set `portability` to `"warn"` to keep the diagnosis
  without the refusal, or `"off"` to restore the previous behaviour exactly. Both are one row
  in the Settings tab.
- **A name discovery has never seen is still accepted**, at every tier. An inventory is not a
  whitelist, and refusing an unknown name is a different feature.
- **`_panel_discovery._mcp_names` is now `_mcp_entries` and returns rows, not strings.**
  Renamed rather than widened so a caller still expecting strings fails loudly instead of
  rendering the letters of a name.
- **`check_plan_skills` takes the config pair.** Its signature now mirrors `check_policy`'s.
- **`stranded-skills` fails when it could not run.** A scan that raised, or one with nothing it
  could grade, fails the condition rather than clearing it — the same three-state reading
  `invariant-breach` uses.

## [1.9.0] - 2026-08-28

**A minor by this repository's own table**: the manifest gains keys the plugin reads, the config
gains one, `/audit:status` gains gate conditions, and none of it changes what a plan that does not
opt in already does. Adding is free; that is what makes this a minor rather than a major.

### Added

**A plan could say what should be tested and had nowhere to record what was.** `task.tests.gate`
and `phase.testGate` are declarations; the only homes for a result were `outcome.technical`, a free
string the schema itself describes as holding "test counts", and `verifiedBy[]`, which is rendered
nowhere. This repository's own dogfooded plan carried `"sweep 2173/40 green"` in that field — a
model-written number with no basis, in a repository whose build lint fails a file for exactly that
shape.

The measurement mostly existed. `run-test-gate.py` already bracketed a gate with a tree snapshot,
counted what ran, related the run to the files the work declares, and was carefully three-valued
wherever it could not know something. It performed **no disk I/O at all**, and its `--json` flag had
no caller anywhere in the tree. What was missing was memory.

**Test-execution evidence, recorded rather than described.** A gate run through `--record` appends
one line to a committed NDJSON ledger beside the manifest, and points a three-key `testEvidence`
block — `runId`, `status`, `at` — at it from the task or phase. The ledger is the source of truth;
the pointer is a cache, deletable at any moment and re-derivable by reading the ledger. **Absent
means no run has been recorded — never "failed"**, which is what makes the key free to add.

The row is assembled from named fields rather than copied, so "no program output is stored here" is
a property of the writer instead of a promise about it. A gate command is stored verbatim only where
the manifest already publishes it; anything else falls back to a digest, a byte length and a program
name. Every path passes through the structural redactor that already existed. **A gate's stdout is
not stored — not truncated, not redacted: not stored.**

**Status is kept apart from observations**, because a gate can fail *and* rewrite the tree, and a
single verdict loses one of those two facts every time both are true. `treeMutated`, `coverage` and
`ranTotal` are three-valued and read by explicit comparison: `null` is not knowable, `0` is
positively zero, `[]` is clean, and only `[]` may render as clean.

**`run-test-gate.py` gained the lifecycle it was missing.** It now tears down the whole child process
tree on timeout, `SIGINT` and `SIGTERM` rather than the shell alone; distinguishes a timeout from a
command that never started; times each step; resolves a task's own gate when asked; and records an
interrupted run instead of exiting on a traceback. An interrupted run reports `treeMutated` as *not
knowable* rather than clean, because a killed child may still have been writing.

**`testedState`** identifies the work a run was asked to judge — a digest over the declared files
taken *before* the first command, so a fix-in-place runner cannot make the evidence describe what it
produced; a digest of which paths were dirty; and `head`, which is repository HEAD at execution time
and carries a basis saying it does **not** identify the tested state, because a task gate runs before
the task commit.

**An evidence boundary, so the gate can ask whether a run was possible before asking for one.**
`--fail-on no-test-evidence` used to fail on every finished task in a plan adopted mid-flight, with
no setting that helped. The boundary is the earliest moment there is any evidence that recording
existed — the earlier of a key the recorder writes once and the ledger's own first row — so
deleting either source leaves the other answering. Work finished before it is excused, and the
excuse carries the sentence that justifies it.

**Where it surfaces.** The report gains a column and a third group in the existing drawer; the panel
gains the same on its overview; `/audit:status` gains a column and the conditions `failing-tests`
and `no-test-evidence`, both opt-in. Sentences that mean different things stay different sentences:
*No gate configured*, *No evidence*, *Before recording*, *Pointer without evidence* and *Completion
undated* have five different causes and five different repairs.

**Durability for the runs nothing else would commit.** A failing run leaves no task commit behind it,
so a narrow audit-state commit exists for the points after which no commit is coming, and stages
audit state, the trail and the evidence — never the task's own files. Two invariants grade it, and
`/audit:doctor` correlates pointers against the ledger in both directions.

**Tamper evidence by anchoring** each run into the existing hash chain rather than building a
second one, split so that a row is never written before the thing it claims exists.

**`evidence.dir`** joins the config surface, published on every side that publishes a config key.

### Fixed

**Two fields shipped that nothing produced.** `attempt` was copied by the row writer, rendered by
both surfaces, and set only by the demo generator — so the shipped example advertised a capability
the product did not have, and that drawer row was blank for every real user. `cancelled` was in the
schema enum, rendered everywhere, and named by the orchestrator document among the rows that get
written, while a Ctrl-C escaped as a traceback and recorded nothing.

**A schema-valid manifest could blank the whole report at load.** A phase or task id that collides
with a name on `Object.prototype` reached the prototype chain through a bare bracket read. Neither
`phase.id` nor `task.id` carries a pattern in the schema. Reads now go through one shared helper, and
maps built from outside keys are created prototype-free — a read guard alone does not fix the second
shape.

**An open filter panel had no height bound.** Two added chip rows took it from a tenth of the screen
to well over a third; the width had been written against the viewport all along and the height never
was.

**The tree bracket could not see inside an untracked directory.** `run-test-gate` was the only
porcelain reader in the tree without `-uall`, so with the subject directory wholly untracked a
fix-in-place runner that created files inside it left the one value that means known clean.

**`guard-bash-writes` stopped blaming the wrong writer, twice.** A command that moves the shell
withdraws the authorship half of the finding, because the payload's directory is the *session's* and
only the command moved. And agents of one session no longer inherit each other's writes: they share
a session id, so the writers are told apart by the discriminator the payload actually carries. Both
are withdrawals — the finding stays reported and the guard names nobody it cannot prove.

**Checks that could not see what they exist to catch.** The artifact gate compared the working tree,
so a render left unstaged read as clean while the commit carried the old bytes. The published
handbook was read by no gate at all, and had rotted accordingly. The case holding the whole
measurement boundary asserted nothing, because its fixture never committed and porcelain collapsed
the untracked tree to one line. Two browser-gate selectors pinned an arrangement where they meant a
property. And the meta-gate that keeps four descriptions of the gate set honest was itself proven by
nothing.

**`/audit:status --phase` is documented.** It was accepted by the parser and named by neither the
command's argument hint nor the README row, and the lint that pairs those two cannot see a flag
missing from both. Its limit is stated with it: it scopes the human render, totals stay whole-plan,
and it scopes neither `--gate` nor `--json`.

**`/audit:doctor` reports the plugin that ran the hooks**, not only the one on disk. `CLAUDE_PLUGIN_ROOT`
is fixed when a session starts, so a long-lived session keeps the copy it began with — and a guard
several releases behind was silently in force while the command asked to report it answered about the
installation. Agreement, disagreement and *not established* are three answers, and the third is not
the first.

**A GitHub Release is part of the release procedure.** The Releases page had drifted until it
presented a long-superseded version as Latest while the README pinned a far newer tag. Both surfaces
are published and they disagreed in public.

### Consequences worth knowing before you upgrade

- **A gate that writes inside a wholly untracked directory now refuses where it used to pass.** That
  is the repair, not a regression: it was signing off on work the gate itself had written.
- **`testedState.dirtyDigest` moves once** for a repository that holds an untracked directory at gate
  time, because it digests those porcelain lines and they are now per-file. The retry discriminator
  reads "the tree changed" across the upgrade boundary and self-heals from the next run.
- **Nothing changes for a plan that does not opt in.** Both new gate conditions are off by default,
  for the reason the code states beside them: a repository that has never recorded a run carries no
  pointers, so a default holding either would fail every build on upgrade day.

## [1.8.0] - 2026-08-26

**A minor rather than a patch, by this repo's own table**: the manifest gains a key the plugin
reads, which is new behaviour and not only fixes. Adding a key is always free — a plan that never
sets `phases[].adoTracked` resolves exactly as it did before — so nothing moves for anybody who
does not opt in.

### Added

**`/audit:sync status` could not tell a deliberate exclusion from drift, so an internal phase
reported as `unlinked` forever.** A phase that has no business on a shared board — an internal
refactor, a spike, work that never leaves this repository — had nowhere to say so. The only ADO
field a phase carried was `phase.ado`, the link sync writes when it creates a work item, and an
absent link means *not created yet*. The drift lens therefore grew a row no push would ever clear,
and a backlog that cannot reach zero is a lens people stop reading — which costs the rows that
were real. `phases[].adoTracked` is the missing declaration: `false` keeps the phase, and every
task that inherits from it, out of the push plan; `true` or absent is tracked, so a plan that never
writes the key produces the plan it produced before.

**The obvious spelling was `phases[].ado: false`, and it is the wrong one.** `phase.ado` is an
`adoLink` written only by sync. Overloading it would make one field hold an object when the board
has the phase and a boolean when it never will, so every reader — the validator, the panel's ADO
card, the orchestrator echo, the drift table — would have to test the type before it could read the
value, and the first one that forgot would treat `false` as a link. A declaration the operator makes
and a link the tool writes are different facts with different owners; they are different keys.

**One door answers it, and every answer carries its basis.** The rule lives in
`resolve-ado-tracked.py` and the module behind it, the same split as the parent resolver and for
the same reason: prose cannot be tested, and a second copy of a precedence is a second answer. Its
report never returns a bare boolean — it says whether the phase declared it, whether a task
inherited it and from which phase, or that nothing declared anything and the default is tracked.
**Bugs are outside it entirely** and are told so rather than answered `tracked`: a bug is not owned
by a phase, and `bug.ado` is usually written by a pull, off the board. "Nothing here is tracked" is
an answer and exits 0; there is no exit code for a phase being off the board, because that is a
normal state and not a violation.

**What a run skips is counted where the operator can see it.** The push plan gives untracked items
their own line, printed even at zero, instead of quietly lowering the create count — *nothing to
create here* and *deliberately skipped this phase* want opposite reactions, and a single number
folds them into one. `status`'s inventory reports untracked as a class beside linked and unlinked
rather than as a shortfall in the second. Absence keeping its meaning is a promise, not a
convenience: `COMPATIBILITY.md` now carries the key, so it keeps being read and `adoTracked`
absent keeps meaning tracked for the rest of the major line.

### Fixed

**The panel's phase-row menus clipped their own labels, and every check passed while they did.** A
closed `<select>` renders one line and clips it — no wrap, no ellipsis — so a label longer than the
control is a phrase cut off mid-word. The parent picker painted `use the fallback —` out of a label
three times that, which reads as a whole option meaning nothing. No substring assertion could see
it: the full literal *was* in the page, and only the paint was wrong. It took a screenshot.

The fix is one rule rather than shorter strings. `fillOptions` takes an optional character bound and
moves the full text to the option's `title`, so nothing is lost and the ellipsis makes the
truncation visible. The bound is a parameter and not a constant, because it is a property of the
control — the panel's other selects are wider, and a global bound would truncate labels that already
fit. And the fallback option was reordered to lead with the work item id: a label whose first words
are prose spends the whole budget before reaching the thing the option is about, so truncating it
loses exactly the wrong half.

**`guard-bash-writes` blamed a reader for somebody else's write, twice in one session, and the
first cause was one missing word.** `cd` was not on the read-only allowlist. Every segment of a
shell command is judged on its own, so a `cd` in front of a read left the whole command unproven —
`cd <dir> && grep -n foo FILE`, the ordinary shape in any session that works across two
repositories, came back watched and then inherited the blame for dirt it had nothing to do with.
`cd`, `pushd` and `popd` move the shell and cannot touch a file. Adding them removes an
attribution and never a refusal: `cd x && rm -rf f` is still watched, because `rm` is still not on
the list, and that direction is a case rather than a claim.

**And a background job of your own session had nobody to blame but the next command.** The guard
already asks whether a PEER session wrote the file — and cannot ask it here, because
`_other_sessions()` skips `mine` on purpose, so a detached job launched by this session has no
sibling state file to claim its writes. `PostToolUse` fires when such a job is *launched*, minutes
before it writes, so the dirt lands inside a later pass's window. The launch is now recorded —
program name only, never the command text (CWE-532, the rule `_journal_io` already holds) — and
while any launch is unaccounted for, the verdict drops its authorship claim and names them with
their age, the same shape the guard already uses for a peer session. It is **not** silenced: an
unplanned source write is worth a line whoever made it.

*Not bounded by `timeout`, which was measured rather than assumed*: a background `prove-gates.py`
launched with `timeout: 600000` ran 627 seconds and completed normally. No hook fires when a
background job ends, so no honest window exists — which is why the launches are reported with an
age instead of being silently expired.

## [1.7.0] - 2026-08-26

**A minor rather than a patch, by this repo's own table**: the test-gate runner gains a flag and a new
line of output, which is new behaviour and not only fixes.

**A gate can run, pass, and cover nothing that changed.** `run-test-gate.py` already caught a gate
that did too much (it rewrote files the task did not own and reported `Passed` *because* it had) and a
gate that did nothing (every hook skipped, exit 0, zero checks). This is the third shape and the exit
code separated it from neither: a UI suite ran, passed, and reported a real non-zero count — against a
diff that was a one-value edit to a JSON manifest. The count exists so that a zero cannot pass for
green; a non-zero count overlapping the change nowhere is the same false verdict with better cover.
The runner's output is now related to the `files` the work under test declares, and the answer is
**stated**: no overlap, real overlap with the files named, or the question could not be asked. Asked of
the phase by default — that is where the script is invoked from — and `--task <taskId>` narrows it.

**It reports and does not refuse**, which was a deliberate decision rather than a shortcut. Refusing
would decide what a gate is allowed to be, which this script declines to do for itself elsewhere, and
it would refuse on a heuristic: the overlap comes from paths a runner happens to print, and a guard
that refuses on a guess teaches people to route around it. Where the runner prints no paths the line
says the question is not knowable from its output — never that nothing overlapped.

**The secret guard convicted a whole Bash block on evidence from two different commands inside it.**
`guard-secrets-read` split a command into clauses on `;`, `|` and `&` — and not on a newline. So a
multi-line block was judged as one clause: an inline-eval marker on one line paired with a write to a
repo path on another, neither of which is a violation alone. Reduced to two lines where each half is
allowed by itself, the pair is refused, and the same pair joined with `;` was allowed all along —
which is what named the missing separator. Newlines are separators now. A line continuation still is
not one, and neither is a newline inside quotes, so the remaining shape — an interpreter invocation
and a repo path inside one quoted argument handed to another program — is still refused and is
written down as a limit rather than left to be found again.

**Two of that fix's own new cases were asserting nothing**, and only mutation found it: one credited a
code branch that, when deleted, changed no verdict, and the other asserted a fail-safe whose result
was produced by a different mechanism entirely. Both now assert on the splitter directly. A third
thing turned up the same way — a backslash in a docstring opened an invalid escape sequence, whose
`SyntaxWarning` pulled `warnings`, `linecache` and `tokenize` into a hook that must import fast. The
hook import budget caught it; the cached bytecode then hid it from the re-measure.

**`/audit:phase`'s hint now names what its verbs accept.** The same defect 1.6.0 fixed for
`/audit:task`, in the document that fix did not touch: `add` advertised two flags against a script
accepting eight, so an operator reading the hint could not discover the rest. The check that holds a
hint and its script to the same set reads **both** command documents now, and it found something on
its first run — the writer table it shares with another case had no row for the function that writes
those fields, so the check had been quiet over the gap rather than reporting one.

## [1.6.0] - 2026-08-25

**A minor rather than a patch, by this repo's own table**: `/audit:phase add` gains a flag it did not
have, which is new behaviour and not only a fix.

**A flag three verbs accepted and ignored.** `/audit:phase add --gate-clear` was taken by the shared
parser, never read by the code that decides the new phase's gate, and the phase inherited
`meta.buildCommands` while the caller was told the call had worked. That is the third verb of the
exact same shape, after `task scope` and `task add` in 1.5.0. The flag is now read, the contradictory
pair `--gate X --gate-clear` is refused rather than silently resolved, and the argument hint, the
script's usage block and the README signature all carry it.

**The check that should have caught it was asserting nothing.** It skipped any verb absent from
`commands/task.md`, so a `commands/phase.md` verb sat outside the very check that exists because of
the first two instances — and it then searched the writer's SOURCE TEXT for the flag's attribute,
which the comment explaining the repair satisfies. With the read deleted outright, the case stayed
green on prose about it. It now reads both command documents and walks the AST, so a docstring, a
`%r` inside a message and a commented-out line no longer read as a use. `getattr(args, "…")` counts
as a read too: without that a writer reading defensively would be convicted, and how to spell a read
is a style question that belongs to the style lint.

**A verb that could not run on the task it was written for.** `task scope` created the `tests` object
whether or not anything was going to be put in it, so `--files` on its own left an empty one behind —
and an absent `tests` is legal while one present without a `mode` is the single shape the schema
refuses. Nothing was ever corrupted, because the write rolled back; the verb simply exited non-zero.
The task this bites is exactly the one `scope` was added for: an imported sprint task whose own
description says *scope files/tests before running* carries no `tests` key at all. It is now created
only when something populates it, and a tests flag on a task without the object is refused **before**
the write, naming the flag that resolves it — rather than inventing a grading nobody chose on a task
being scoped precisely because its testing was never decided.

**`/audit:doctor` counted its evidence and then cut it.** A finding named some of the tasks it had
just counted, and the reader had no way to learn which name was dropped — the count was true the
whole time, which is why no existing check could see it and why reviewing the count is not a
regression test. The same run carried it twice more, in the no-SHA and ledger-coverage arms of one
function. The sweep behind this release found it across the tree, with hand-picked caps that differ
per site because their elements differ in WIDTH — which is what a character budget expresses and an
element count cannot. One shared renderer replaces all of them: a realistic set is named in full, a
pathological one still truncates with the exact remainder stated, and the first element is always
shown, because a budget that can drop everything turns a finding into a bare number. Count the sites
it now covers with:

```bash
python3 -c "import sys;sys.path.insert(0,'plugins/audit/scripts');import _output;print(len(_output.truncated_evidence_violations()))"
```

**A test was defending that bug.** One case asserted the truncated form as correct — four dead, three
named — which is how the shape survived review. Rewritten to assert every name is present and that
the dropped one specifically is reachable.

**New lint.** Inside one `%` format: `len(X)` interpolated, a bounded prefix slice of X interpolated,
and nothing in that format stating the remainder. The remainder is read structurally rather than by
grepping for the words *and N more*, because the sites that were already correct spell their tail
differently and one of them is a hook that can never import the shared renderer — a wording rule
would have convicted a compliant site. Its blind spots are documented in the function and every one
of them under-counts.

## [1.5.0] - 2026-08-25

**A minor, not a patch, by this repo's own table**: it carries new behaviour, not only fixes. And the
entry that matters most was found by the plugin running against a real project, not by reading it.

**The journal recorded nothing when a session wrote through Bash.** `journal-writes.py` derived
`task.complete`, `task.commit` and `phase.signoff` from a pre-image cached by a hook registered only
on the edit tools, so a session using shell writes lost those rows — and the chain still verified,
which is the worst pairing: tamper-evidence intact over a history missing the events it exists to
record. Measured on a live plan, most of its finished tasks carried no completion row at all. The
pre-image is now kept by the Post pass rather than owned by the Pre pass, so it is refreshed after
every recorded row and any writer's next change can be diffed against it whatever tool made it.
Deriving the rows from the chain instead — the obvious idea — was checked and rejected: `stateHash`
is a one-way digest, so it proves a file changed and cannot yield the content a diff needs. Where no
baseline exists the pass **seeds and says nothing**, because a row claiming a write it cannot
establish would be fabricated evidence in the one file whose job is to be trustworthy.

**A test gate rewrote five files that the task did not own.** `pre-commit run --all-files` as a docs
task's gate: `isort` and `black` are fix-in-place and reported `Passed` *because* they had rewritten
the tree. Then the same gate, narrowed to that task's markdown files, skipped every hook on a
Python-only config — exit 0, nothing verified. One design, both failure modes, and the exit code
separated neither from a real verdict. New `run-test-gate.py` brackets every gate with a working-tree
snapshot and refuses the commit step on any difference regardless of the gate's exit code, and reads
how many checks actually ran. `/audit:init` now prefers a read-only spelling and flags a candidate
that may write.

**A plan can be corrected, and correcting it no longer lies about what changed.** `/audit:task scope`
reaches `files`, tests, description, `risk`, `blockedBy` and `dependsOn`; `/audit:phase retarget`
reaches a phase's gate, area, outcome and description; `--gate-clear` reaches the EMPTY gate that an
import had made unreachable, on `add` as well as the other verbs. The journal rows those writes leave
now carry the true prior value — two fields wrote a literal `null`, so the trail attested a state that
was never there, and a third journalled a row for a change that had not happened.

**`doctor` grades the skills a plan names.** It already said "runner not on PATH here: that gate
cannot run on this machine" and said nothing about a review skill that does not resolve — the same
shape of machine-local dependency, one warned and one silent. A scan that fails, or an inventory that
comes back empty, is reported as unknown rather than as clean.

**The operator's own words reach the journal unchanged**, with the rule in one place and a lint that
fails the build if a command asking a human for such text does not say so. **`status` explains a
total that cannot be reached** — `cancelled` was computed, printed by the HTML report and withheld by
the terminal, so a phase read `0/5` over four runnable tasks with nothing saying why; all three
surfaces that print such a total now carry it.

**Also:** the manifest validator accepts `area.skills: null`, which the schema has always documented
and the resolver has always honoured — the validator was the only reader out of step, and CI ran both
of them. `/audit:task`'s `argument-hint` advertises the flags its script actually takes, and a new
check asserts that every flag a verb advertises is read by that verb's own writer — the parser is
global, so argparse accepts a flag a verb ignores.

## [1.4.1] - 2026-08-25

**A patch release, and the two entries a user feels are both about a guard that was quietly not
guarding.** Everything here was found the same way 1.4.0 was — by running the plugin, not by
reading it.

**The index lock leaked on every proposal write, and a refused one wrote anyway.**
`_locks.acquire` returns an integer on every path; two callers named it `handle` and tested
`isinstance(handle, dict)`, which is never true of an int. One misreading, two defects, and the
`try/finally` around it made the first look handled: the release never ran, so every `materialize`,
`drop` and `revive` left the lock on disk — and the status was never read, so an acquire that was
REFUSED fell straight into the write and changed the manifest with **no lock held**, which is the
one case the lock exists for. Downstream, that stranded lock made a later command report a live
holder and print a takeover warning on a machine running one session; the liveness probe was right
and the operator was still told to wait for a run that had finished. `repair-commits` had the same
bug. The reading now lives with the contract as `_locks.held()`, a refusal carries `_locks`' own
sentence rather than its terminal lines (those name the host), and a project with no lock scheme is
told apart from a lock that could not be taken.

**An imported phase ran with the plan gate inert.** `/audit:sync pull sprint` writes tasks with
`files: []` and told the reader to scope them before running — and no verb could: `add` creates,
`cancel` closes, `move` relocates, and the panel reaches `skills` and `model` but not `files`. Since
`files` is what `fileIndex` is built from and `fileIndex` is what the plan gate matches an edit
against, the gate had nothing to match and so failed nothing. New `/audit:task scope`, with the
index **re-derived** rather than appended to, so files a task no longer claims are released.

**A plan can be corrected now, not only created.** `/audit:phase retarget` reaches a phase's gate,
area, desired outcome and description. `--gate-clear` is the load-bearing half: `--gate` appends, so
after an import there was no spelling at all for the EMPTY gate — a designed state (sign-off on
review alone) that `/audit:phase add --gate` could already reach for a new phase. An imported phase
given a guessed gate could not pass its own sign-off, and every route out was outside the plugin.
`init` and `pull` now prefer the empty gate to a guess and print the basis: a guessed gate is worse
than no gate, because no gate says so.

**The operator's own words go into the journal unchanged.** The trail is tamper-evident and works on
whatever sentence it is given, so a paraphrased `--reason` makes the chain guarantee something its
subject never wrote. The rule lives once, in `reference/manifest-conventions.md`, and a lint fails
the build if a command that asks a human for such text does not say so.

**`status` explains a total that cannot be reached.** `cancelled` was computed, printed by the HTML
report, and withheld by the terminal — so a phase read `0/5` over four runnable tasks with nothing
saying why. All three surfaces carry it now, non-zero only.

**Also:** the panel's ADO card gained the two settings that had no control at all (`parentWorkItem`
and the conventions block, including a tag-vocabulary editor), and a browser check now walks the
rendered card against the connector's own key vocabulary so a precondition cannot ship with no path
but a hand edit. `tagVocabulary` gained an OPEN AXIS spelling (`["*"]`) for values nobody can
enumerate ahead of time, such as `release:2026-08`. A phase can be put in an area after creation.
`isDark()` was extracted to a shared part, one path spelling reaches every reader, and a hierarchy
warning now names which end of a link has no rank instead of always naming the child.

## [1.4.0] - 2026-08-25

**Everything here was found by running 1.3.0, not by reviewing it** — a live board, a running
panel, and a fault register worked through in parallel. Three entries turned out to be already
fixed and stale in the register; two of the faults were found by the repair of another.

**A path published in the platform's spelling.** `os.path.relpath` answers with the separator the
machine uses, so a phase shard was `phases/P3.json` in the index that stores it and `phases\P3.json`
in the line a Windows reader was shown. One writer already respelled its journal row and said why in
a comment; the `manifestPath` two lines above it and the `written` list it returned did not. Worst
of it was a composition response holding both spellings at once, whose unrespelled half was what
reached the **chained journal row** — a chain whose content depends on the machine that wrote it.
Every published or persisted project-relative path now goes through one helper, and a case reads
both writers' source, because on POSIX the two spellings are the same string and no behavioural
assertion can tell them apart.

**A wiring step that had never run, and could not say why it failed.** The new end-to-end step for
the TDD nudge sat skipped behind a failing sweep in every earlier round. Reached at last, it handed
native Windows Python a Git-Bash path — its neighbours never hit that, because their payloads name a
relative file and only the environment carries the root. Worse, it asserted on stdout alone against a
**fail-open** hook, so a crash and a deliberate silence were the same empty string: the failure said
`got: <>` and named nothing. Every failing branch now re-asks the decision with nothing swallowing
the error, and prints the traceback.

**Three checks that could only ever have been red on Windows.** A guard's refusal quotes the path
*as the rule matched it*, not as the payload spelled it; `str(OSError)` embeds its filename through
`repr()`, so a Windows path doubles its separators inside the message; and a new tool handed `sh` a
launcher path with no forward slash in it, which sent `py-launch.sh` looking for every hook in the
caller's directory. All three were green on the machine they were written on. Two of the repairs
were themselves written against `os.sep` first — the identity on POSIX — and survived their own
mutation locally before being rewritten to ask the same question on both platforms.

**A guard bypass that shipped.** A heredoc body piped onward — `cat <<'EOF' | bash` — was dropped
as inert data while the pipe executed it, so an environment dump inside one was allowed where the
same dump written plainly was refused. The rule the guard exists for, defeated by a rewording.
Nobody reported it: it surfaced while checking whether a narrowing being made for something else
would widen a hole, and the hole was already there. A body piped onward is now kept as shell.

**The secret guard answered differently for two spellings of one operation, and neither candidate
explanation was right.** A grid of path spellings, extensions, payloads and invocation forms showed
extension, payload text and heredoc-vs-inline all separate nothing. What separated them was how the
write's path argument was spelled: literals were collected from anywhere in the expression and
joined, so `base + '/probe.json'` resolved to a root-anchored path no command names, losing the
prefix that made the real target exempt. The same walk allowed a genuine source write spelled
`base = 'src/app'; open(base + '.ts', 'w')`.

**And it judged a markdown file by the prose inside it.** The data/code separation added in an
earlier release covered two branches and was written up as though it covered all of them, so a
heredoc body was data for one rule and a command for the next. Every branch now reads a named view,
and which view a body gets depends on its language — a shell heredoc is shell text; a program in a
language where a shell read verb is merely a word is not. No refusal was given up: those bodies
still reach the inline-eval arms, whose pattern is strictly broader, and that is pinned rather than
argued.

**`sync status`'s drift column compared nothing, on `sync status`'s own documented path.** The
translation the comparison needs was demanded only by `push`, so following `status` step by step
produced `state not compared` on every row — the honest sentence, printed once per link, which
reads as a broken command. It is a door now (`read-ado-links.py`), run between the fetch and the
drift lens, because the state map is the fourth thing prose could not be held to. The cases read
the command file itself: a suite over the module stayed green through the entire bug.

**The conformance gate refused every item it was handed by the plugin's own batch fetch.** A
fetched row spells the work item type and the parent inside `fields`, so `requireParent` fired on
items that had a parent while the type-scoped rules silently checked nothing — one refusal and two
silent passes from one input. The guard built for exactly this false accusation could not see it,
because it detected a read-back by REST decoration the batch producer strips. It now keys off the
absence of a top-level type, which no read-back shape carries either, and `--fetched` grades what
is already on the board.

**`sync.md` never named the manifest layout.** In the sharded layout the index holds each phase as a
stub, so the obvious read — the file at `manifestPath` — finds the bugs and stops. Preflight now
names the loader and the counting step names the door that walks phases, tasks and bugs.

**The panel painted, in full, the path the CLI refuses to print.** The plan-gate card rendered each
row's file cell verbatim, and the rows it renders include paths outside the repository. The
redaction now runs in the payload, through the same function the committed journal rows use, so the
path never reaches the browser. An in-repo path is untouched — a redactor that narrowed to nothing
would be the same bug wearing the opposite coat.

**The panel named its journal file after its own process id**, which the release before this one
had just made a reportable finding: the chain is seeded from the file's basename, so a name
committed there can never be corrected. The pid keeps its place in the lock identity, where a pid
the OS can vouch for is what lets a crashed panel's lock be judged dead; the journal writer falls
through to the per-checkout token. Old files keep verifying, and that is measured rather than
asserted.

**The panel's parent column showed a declaration and never the board**, so a phase somebody had
dragged under a different epic read exactly like one that agreed. There was no cached board answer
to show — `sync status` computes the verdict live and writes nothing — so the cell now carries the
third state the panel could honestly give: whether anyone ever asked, and which command would ask.

**A failed panel launch left nothing on record at all.** The recipe sent both streams to
`/dev/null`, so "it refused" and "it is gone" left identical traces. Stderr now goes to a
per-project log that the server empties the moment it is listening — an empty log is the success
sentinel — and `--status` reports the last line at the left margin, because this server's own port
refusal is one error line followed by indented advice and a plain tail reports the advice.

**A running panel serves the page it assembled at startup, and now says so.** Re-assembling per
request was measured and rejected: only the template comes off disk, so it would serve a new front
end off an old API and stamp the new version on it. The assembled build is stamped into the pidfile
and compared; where either half is missing the answer is *no basis*, never *up to date*.

**`--status` hid the panel's session token and `--stop` printed it** into the same transcript.

**The leak backstop could not be run on the repository where the leak was found.** It is a flag now
— and the walk reports what it covered as well as what it found, because "no findings" and "this
tree holds nothing of ours" were the same answer, which is what a mistyped path produces first.

**`/audit:phase add` puts one more phase into a plan that already exists.** Nothing appended to
`phases[]` before it except the ADO pull, so a plan that outlived its first round left re-running
`init` over finished work or hand-editing the index — wrong twice in the sharded layout, where a
phase is a shard file *and* an index stub. It allocates over live and parked ids alike with the same
allocator `propose materialize` uses, writes both halves, rolls a refusal back including the shard
it created, and journals the row.

**The gate set never created a git repository, and every git-reading path fails open** — so on a
fixture with no repository, a check that could not run printed what a check that found nothing
prints. The absence was invisible rather than tolerated. A new gate builds a real repository and
drives the branch resolver, the commit trail, all three arms of the history guard, the journal, the
meter and three more hooks through it. Its own isolation was a live bug: with only a repo-local
identity the branch resolver composed a branch carrying the machine owner's initials.

**The hook import budget was green on one interpreter and red on another the project promises.**
The floor was already derived; the allowance beside it was still hand-written, and on 3.9 `hashlib`
pulls a module that list does not name. Both are derived now, and the gate measures every
interpreter it can find and names the supported ones it could not reach — including, honestly, on
CI, where the runner image has no 3.8.

**Every gate proved a check goes red and none proved one stays quiet.** The allow half exists now,
built from the same table pointed the other way: the guard is weakened until it over-fires and a
known-good input must go red. Two of its rows were wrong on first writing and only the experiment
said so — one judged a helper rather than the lint, the other mutated a loop the document in
question never enters.

**A sharded save could lose a phase, silently, and the count stayed right.** Two phase ids whose
shard filenames collide wrote to one file and the second overwrote the first — measured, the round
trip returned the same phase twice with the same tasks, so nothing on any surface looked wrong. The
shard path was derived in three places; it is derived once now, the writer refuses before creating
anything, and case is folded on every platform rather than per-platform: the standard library's
platform answer is the identity on macOS, which is the wrong answer for a document that travels
between machines.

**The conformance gate refused every item the plugin's own batch fetch handed it.** A fetched row
spells the work item type and the parent inside `fields`, so `requireParent` fired on items that had
a parent while the type-scoped rules silently checked nothing — one refusal and two silent passes
from one input. The guard built for exactly that false accusation could not see it, because it
detected a read-back by REST decoration the batch producer strips. It keys off the absence of a
top-level type now, which no read-back shape carries either.

**`sync status`'s drift column compared nothing on `sync status`'s own documented path.** The
translation the comparison needs was demanded only by `push`, so following the command step by step
produced `state not compared` on all sixty-nine rows of a real board — the honest sentence, printed
once per link, reading as a broken command. It is a door now, run between the fetch and the drift
lens, because the state map is the fourth thing prose could not be held to.

**`requireParent` refused every bug create, and the validator could not see it.** The gate had no
signal for kind at all: its payload carries a type NAME while the manifest-kind-to-type map lives in
`meta.ado.types`, which the command never read. It is scoped now — `requireParent` means every item
this plugin parents — and the exemption is SPOKEN rather than silent, because a board that really
wants a parent on every card is asking for something this connector cannot give it, and that is a
sentence to print rather than a check to skip.

**Two spellings of the configured bug type did not duplicate, they disagreed.** One read it raw and
one trimmed it, so a board configured with a stray space stamped a row with one name while the
exemption written to recognise those rows looked for another. Neither file collided with the other,
and every rule in the tree passed over it — which is what the new configuration-read rule below
exists for.

**Every gate proves a check goes red, and now every guard proves it stays quiet.** The allow half is
the same table pointed the other way: the guard is weakened until it over-fires and a known-good
input must go red. Two of its first rows were wrong on writing and only the experiment said so — one
judged a helper rather than the lint, the other mutated a loop the document in question never enters.

**A rule for the defect this release kept making.** Three of the faults found while fixing the
others were one shape: two things that had to agree, with nothing comparing them. The new
configuration-read rule catches the cheapest general form — two modules reading one key through
expressions that disagree about whitespace or case. Its vocabulary is derived from the schemas this
plugin already publishes, so a key added there is watched by default, and the narrowing was measured
rather than preferred: comparing the default each reader supplies as well convicted most of the keys
two modules share, every hit a validator beside a consumer. It found a second live divergence before
it shipped — a timestamp that validates as non-empty while being whitespace, rendered as a basis with
no content on three surfaces and called undeclared on a fourth.

**Suites left fixtures where you were working.** Eight of them allocated a top-level fixture root and
never removed it; the allocation answers to `TMPDIR`, so on a developer's machine the leak vanishes
into the system temp and where that variable points at a working directory the fixture lands beside
your files. Every child now runs with its working directory, its temp variables and its home
directory pinned at a private scratch holding one planted file, and the check reports anything added
**and that file being deleted or rewritten** — the destructive half a strays-only check calls
spotless. It found a suite running the real `az extension list` on any machine with the Azure CLI,
including CI.

**Git writes loose objects read-only, and the ordinary removal cannot unlink them on Windows.** Every
caller here passed "ignore errors", so removal had never worked there and nothing said so. The rule
that now forbids it is per module and keyed on the discriminating fact, which is not that a tree
holds a repository but that something was written to one: initialising into an empty directory leaves
no read-only file, and a single staging operation does.

**A release bump owes four followers and they have an order.** The fetch pins, the rendered
artifacts, the byte copy of the example report, and every committed screenshot — each caught by a
gate, and the gates were the only place that list existed. `tools/verify.sh --release` names them in
order now, checks rather than repairs, and refuses if the tag already exists. One of the four could
previously only go red after a push: the byte-copy comparison lived in CI alone, so the local
runner's claim to run every gate CI runs was false by exactly that step.

**The screenshot capture refuses to photograph anything but its own fixture.** The scratch root is a
number on POSIX and a per-user path on Windows, and the panel paints that path into its topbar — so
a Windows re-capture would have committed the operator's name into every panel picture, on a step
every release requires. The committed-identity check says TEXT artifact now, because it cannot read a
PNG and its old headline was false about a repository that also commits screenshots of the surfaces
it scans.

**The plan-gate feed stopped carrying what it had no business carrying.** A command became a digest,
a byte length and a program name; a path outside the repository became a token; a hook that wrote a
hundred and twenty characters of the user's prompt into a row the panel paints now records the fact
and the keyword instead. The redaction runs at the writer where the value is a path, and at the
reader where the reader is the one that must not publish it.

**Also:** the manifest validator's summary counted items while its body printed collapsed lines;
`connect`'s `--json` shape and its documentation disagreed; one message served both "the sandbox
refused" and "the extension is missing"; a confirm gate asked to approve a plan it had not printed;
`propose`'s reserved-phase cell was composed in five places across Python and JavaScript and is
now composed in one, with the raw status carried beside the normalised one so a surface can name
a value outside the vocabulary instead of quietly substituting a default.

## [1.3.0] - 2026-08-24

**A user found their own username and directory layout inside a committed journal
row.** The journal is committed on purpose — it is the tamper-evident audit trail,
and the doctor warns when it is *not* committed — so this was not a stray log but a
designed artifact carrying machine identity into a repository that may go to a
client. [CWE-532](https://cwe.mitre.org/data/definitions/532.html) names "full path
names, and system information" among what must not be logged.

**The command text is no longer stored.** A row now carries the command's digest,
its byte length, and its program name; `command` is off the details allow-list, so
no writer — hook, panel, task command or the journal CLI — can put command text in a
row. This is the shape OWASP calls data minimisation: the leak channel is closed by
construction rather than by filtering.

**Filtering was tried first and it failed as a class, not in detail.** Substituting
known strings and their transforms — the mechanism `-ffile-prefix-map` and
`BUILD_PATH_PREFIX_MAP` use for build paths — was measured against adversarial
input. A username of `tmp` matched inside the placeholder the previous replacement
had just written; `al` turned `npm install` into `npm inst<user>l`; `root` rewrote
`chown root:staff`; a container with `HOME=/` turned `ls /usr/bin` into nonsense;
and a path belonging to a *different* project kept its whole layout because the repo
token never fired. A rewriter that under-redacts does it in silence, which is worse
than not having one. So transform knowledge went into **detectors**, which may
over-flag for a human to read, and out of the rewriting path entirely.

**What is answered structurally, is answered structurally.** `cwd` becomes
repo-relative, or the literal `<outside-repo>` — a containment question with both
ends of the map known, immune to how long a username is. It refuses a non-string
input rather than coercing one: a canonicalised list is not an absolute path, so it
would have joined onto the repo root and come back looking repo-relative with the
home directory still in it. An absolute in-repo `target` collapses to relative; an
out-of-repo one is deliberately left alone, because it is the drift map's key and
collapsing it would make two files collide on one entry.

**`actor.host` is gone rather than hashed.** Nothing read it — not `verify`, not the
report, not the panel, not the doctor. A field nobody reads does not need a digest,
it needs to not exist; and an unsalted hash of a hostname drawn from a naming scheme
would have looked like protection while being guessable in seconds.

**The one line that could never have been fixed later** is the journal file's own
name. Without a session id the writer id fell back to the machine's hostname, and
the chain is seeded from that basename — so a committed file name cannot be
corrected without breaking verification on every clone. It now uses a token minted
once and kept in the self-ignoring state directory, derived from nothing
identifying, and it is minted only when there is no session id.

**`tools/check-committed-pii.py` reads what git tracks**, over journals, themes and
rendered reports, and reports `path:line:detector` — never the matched text, because
a check that echoes a leak into a CI log is the same bug one layer out. A file it
cannot read is a finding rather than a skip. It arrives red on this repository's own
two pre-existing rows, and those sit in a baseline with a reason that is itself
checked and that must still match something, so the forward-only decision is
recorded in the open instead of being hidden by narrowing a detector.

**Old rows keep verifying.** The row hash sorts its keys, so a file may interleave
rows written before and after this change with no migration and no version bump —
the details version names "carries a details block", and a block with different keys
inside is still that. Reading is untouched: a reader that helpfully redacted would
break the hash and make verification a liar.

## [1.2.0] - 2026-08-24

**Every entry here was found by running 1.1.0 against a real board.** None came from a
review or a test that was written first; the release exists because the previous one met a
manifest and a project that a fixture had not.

**`sync status` took eleven minutes on sixty-two linked items, and the instruction that
caused it could not be followed.** Step 3 said "batch-fetch" and named `az boards work-item
show`, which takes one `--id` — measured: a comma list answers `invalid literal for int()`.
So there was no batch to write and the implementation fetched one at a time, paying the
CLI's start-up per item. Measured on a live board: seventy-three items serially, 38.8
seconds; the same seventy-three through one query, 0.6. The rule is now a script rather
than a paragraph, because the chunk size, the field list and the bound are the three things
prose cannot be held to. The WIQL limit is a **32,000-character cap on the query text**, not
a count of ids — bisected rather than quoted — so the chunker measures text every time.

**`sync.md` had no timeout anywhere, and a read-only command that advertises itself as safe
could block forever.** Worse than failing: a failure says what happened. Every ADO call now
carries a bound and a named outcome, with a non-interactive flag so a credential prompt is
an error rather than silence. Not through a `timeout` prefix — neither `timeout` nor
`gtimeout` exists on stock macOS, which is where this was reported.

**`explain-ado-drift` read the manifest raw and saw only the index.** On a sharded plan it
matched the two bugs the index holds and reported all sixty shard-held links as NOT IN
MANIFEST. `_STUB_KEYS` is `("id", "title")`, so a phase's own link lives in the shard body
too — a raw read loses phase links and task links together. It reads through
`_manifest_io.load_manifest` now, and an unreadable shard is a refusal naming that file
rather than a table quietly missing a phase.

**The plan gate judged files that were never in the repository.** `os.path.relpath` answers
a path in another tree with `../../..`, and nothing downstream rejected that string, so a
scratchpad file under `/private/tmp` was refused for want of plan coverage it could never
have. Three hooks shared the hole, not one: `require-plan` and the `sed -i` branch of
`guard-secrets-read` both blocked, and `remind-tdd` warned — and **spent the session's one
reminder on it**, so the next edit that genuinely deserved a nudge got silence. Out of scope
is not "unknown": the verdict is an allow that names the scope, decided before anything
else, so nothing outside the tree can be the manifest, cover a task, or consume the
session's trivial-file slot.

**A user had to hand-write Python to clean a log this plugin creates and displays.**
`/audit:logs prune` removes rows that no longer belong — paths outside the repository,
lines the panel's own reader already drops — and prints what it removed and what it kept,
at every value including zero. Removed rows are counted by class and **never echoed**:
printing the out-of-repository path to explain that it was removed writes it back into the
transcript the prune was clearing. It is its own command rather than a `doctor` flag,
because a flag that skips the whole body of a command is a different command wearing that
name — and `doctor`'s read-only contract stays true instead of being quietly amended.

**Nineteen identical warnings hid the one that mattered.** The no-skills-resolve rule fires
per task; on a real manifest that was nineteen lines differing only in an id, printed by
every mutating command. In the same session a priority pin arrived with a warning that it
was inert — and sat at position twenty of twenty. Same-shape warnings now collapse to one
line naming the count and the phases that own them, with `--verbose` for the ids. The
collapse lives in the reporter, not in the skills rule: every per-item rule has this latent,
and that one was simply the first to meet a big enough manifest. Findings do not collapse —
each one stops the command and has to be fixed. Which phase owns a task comes from the
manifest, never from splitting the id: `P0.1` implies `P0` only by a convention the
validator itself merely warns about, so a group it can only partly place never claims a
phase count.

## [1.1.0] - 2026-08-24

**A parent per phase, because one integer was the plugin overriding a product owner.**
`meta.ado.parentWorkItem` is a single work item id for the whole manifest, so every phase
an audit created was forced under one Feature. A plan that audits three subsystems usually
belongs under three different Features, and the only way to say that was to run three
manifests. A phase — and a task, when `phaseWorkItems` is false — may now declare its own
`adoParent`, and `meta.ado.parentWorkItem` becomes the fallback it always described itself
as. **Nothing is deprecated and nothing warns about it**: "all of this audit hangs under
Feature X" is a real and common intent, and a warning on a key that is still the right
answer teaches people to skip warnings, which is how a real refusal gets missed later.

**Three states, and the third is what the feature is for.** Absent falls through to the
fallback — byte-identical to the behaviour before the key existed, which is pinned by a
case that looks vacuous and is the only one that fails if `adoParent` ever becomes
load-bearing on a file that does not carry it. An object names a work item and carries the
basis beside the id (`type`, `title`, `source`, `observedAt`), because the hierarchy check,
the push plan and a picker all have to say where a parent came from and whether anybody
looked. An explicit `null` hangs under nothing **even when the fallback is set**, which is
what makes uncategorised a *declared* outcome rather than an accident. `meta.ado.tag` and
every `stateMap` value already read this way. An object and never a bare integer: two
spellings of one answer are two answers.

**Azure DevOps does not check a parent link against its own hierarchy, so the plugin does.**
Measured on a live board: work item 30 there is a Product Backlog Item whose `System.Parent`
is 31, a Task that was meant to be its child — accepted on write, never reported, still
sitting there. The new check has three tiers and they fail differently on purpose. The
**structural** tier is offline and always has a basis (an item under itself, or under
something the manifest already hangs under it) and it refuses the create. The **type-level** tier reads
this project's own backlog ranks and warns: an inverted pair is named, an **equal** pair is a
note and never a refusal — a Bug under a Product Backlog Item is rank 2 under rank 2 wherever
`bugsBehavior` is `asRequirements`, and a checker that refuses a deliberate arrangement gets
switched off. A link the **server** rejects degrades per item like the invalid-state
fallback, and never aborts a batch.

**The ranks are asked, never shipped.** `/audit:sync parents` is a new read-only subcommand
that fetches this project's backlog configuration into `meta.ado.hierarchy` and a picker's
candidate list into `meta.ado.parentCandidates` — both cached evidence, each with a
`fetchedAt` and a `basis` naming the query that re-derives it. No table ships with the
plugin, because a `Bug` is a requirement on one project and a task on the next: the same
organization runs one each way, and the payload's `bugsBehavior` is the only field that
places it. **With no cache the type check reports `not verified` and the create proceeds** —
a missing basis is a thing to say, not a thing to guess around — and both counts, refused and
uncategorised, are printed in the confirm plan **even at zero**, because a number that
appears only on bad news cannot be told apart from a number nobody computed.

**A parent is applied at CREATE only.** A changed `adoParent` on an already-linked item is
reported by `/audit:sync status` as parent drift and never silently re-parented: the board
side may have been moved by a person, and re-parenting behind them is the same override this
feature exists to undo.

### Fixed

**The parent-link call was written down once and driven with its arguments swapped, and ADO
accepted it.** Both ids are legal work items, both ends of a hierarchy link are integers, and
nothing in the response says which way round the result went — so the swap succeeded and the
board showed a child parenting its own parent. `reference/tracker-sync.md` now states the
contract with **both transports side by side** (`--id`/`--target-id` for the CLI,
`updates[].id`/`updates[].linkToId` for the MCP tool — the item being updated is the CHILD in
both), `commands/sync.md` points at that one spelling instead of carrying a second, and the
push **reads `System.Parent` back off the child** and asserts it equals the intended parent.
That read is one field on an item the push already touched, it is the only thing that would
have caught this, and a mismatch is reported per item rather than assumed away.

**A tag vocabulary said which bare tags a board allows and nothing read the list.**
`meta.ado.conventions.tagVocabulary` is `{prefix: [allowed value, ...]}`, and for every real
prefix the list restricts the value. For `"*"` — the key that admits bare, unprefixed tags —
only the key's PRESENCE was read, so `{"*": ["FE", "BE"]}` and `{"*": []}` graded identically:
a board that wrote out its bare-tag list got no restriction and no warning, and the entries
were validated as strings nothing ever consulted. The code did not do what its own schema
said, and a vocabulary author had no way to find out. `"*"` is now a key like any other — its
list restricts, and a bare tag outside it is refused with **its own sentence** rather than the
opt-in advice, which would have told the reader to add a key that is already there. The
contradiction `meta.ado.tag` draws at authoring time fires for this spelling too, where it
used to be silent: a board can no longer list what a bare tag may be, leave the connector's
own provenance tag out of it, and validate clean. An entry under `"*"` carrying a colon can
never match — a tag with a prefix is graded against that prefix and never reaches `"*"` — so
it is warned about as a setting that configures nothing.

### Compatibility

**Nothing here breaks either contract, and the parent check is split by SOURCE so that stays
true.** A loop is refused at CREATE whichever key produced the parent — a board that cannot be
built still cannot be built — but the two surfaces grade it differently on purpose, because
they answer different questions. `validate-manifest.py` grades a FILE you keep in your
repository, under the promise that a manifest which validates keeps validating for the whole
major line; `resolve-ado-parent.py` grades a PAYLOAD the connector is about to send, under no
such promise.

**`{"*": []}` keeps meaning "any bare tag", and that is why the empty list reads differently
under `"*"` than under every other key.** An empty list under a real prefix admits no value;
under `"*"` it admits any, because that is the spelling the schema, `docs/ado-connector.md`
and this plugin's own example already publish for a free-form board — reading it as "forbids
every bare tag" would change the meaning of a manifest somebody already wrote, and that is a
major rather than a fix. `"*"` absent still refuses bare tags, and a prefixed tag is graded
exactly as before. What changes is the one spelling that never did what it said, a non-empty
`"*"` list, so a board whose bare tags are all listed sees no difference at all.

So: a loop an **authored `adoParent`** puts there is a finding, and it can never fire on an
existing file, because no manifest written before this release carries that key — fully
additive. A loop reachable through **`meta.ado.parentWorkItem` alone** is a loud warning and
the manifest still validates, because that key predates the feature and a file nobody edited
must not fail its next CI run. The push refuses both, identically. The decision is made once,
inside `hierarchy_violations()`, so the two surfaces cannot drift into agreeing.

The split reads the whole **loop** rather than the row being graded, and that detail is
load-bearing: with `phaseWorkItems` on, a task inherits its parent from its phase, so a loop
created entirely by the old single `parentWorkItem` contains a `phase`-sourced task — which a
per-row test would call a finding and fail a manifest its author never touched.

**A warning that became a false alarm was removed rather than reworded.**
`meta.ado.conventions.requireParent` with no `meta.ado.parentWorkItem` used to draw one, and
that was right while one integer parented everything. It is now the commonest *good* config,
so the question moved to where the phases are visible: the validator names the items that
really have nowhere to go. What a bare `meta.ado` block can still prove stayed behind — an
**explicit** `parentWorkItem: null` beside `requireParent` says the fallback is deliberately
off, so every item owes its own declaration.

**The conformance gate could only refuse, so on a governed board nothing was creatable.**
`meta.ado.conventions.requiredFields` grades a payload before every create; a real board's
requirements are field-level — a Task owing `Microsoft.VSTS.Common.Activity` and an original
estimate, a story owing acceptance criteria and points — and the connector wrote none of
them. So the honest `conventions` block refused every create and the block that let a push
through was a deliberately weakened description of the board. `meta.ado.fields` is the other
half: what this project **supplies**, per work item type, merged into the payload before the
gate grades it. The board says what it requires, the manifest says what it provides, and the
gate grades the result.

**A template may not name a field the connector already maps**, and that is refused when the
config is written rather than when a push runs — there is no later state in which such a
setting quietly starts working. `Microsoft.VSTS.Scheduling.RemainingWork` is deliberately not
reserved: the connector writes it at DONE through `onComplete` and never at create, so a
board that requires it at create is exactly the case this key exists for. There is no
substitution language, because the fields that would carry manifest data are precisely the
ones a template may not name.

**A read-only field is refused rather than attempted, because attempting it can look like it
worked.** Measured on a live board: `System.BoardColumn` refuses out loud, while
`System.Parent`, `System.Id` and `System.CreatedBy` each created the item, reported success
and left the field unset. For the field people most want to set, "try it and report what the
server said" would report a create that worked.

**`/audit:propose list` promised a table and printed prose.** Its own command file names five
columns and then rendered them from memory, because `list` was the one proposal verb no
script produced — the same file's doctrine, *the rule is a script not this file*, already
covered `materialize`, `drop` and `revive`. The table now comes out of
`materialize-proposal.py`, the panel reads the same rows, and what stays with the model is
the conversation around the output rather than the output itself.

**A gate that had quietly stopped proving anything.** `tools/prove-gates.py` mutates the tree
to confirm each lint can actually fail, and its `navigability_violations` row targeted a file
that a refactor shrank below the 400-line threshold the rule applies at. Dropping a section
marker there stopped being a violation, so the gate reported that it asserts nothing — one
change making an unrelated gate go silent, with no test red anywhere. The row now names a
file that satisfies both of its constraints, 400+ lines **and** exactly the two markers it
needs, since the mutation removes one line and a file with fourteen markers still has
thirteen.

**A phase's priority is set by the command named for phases.** `/audit:phase priority <phaseId>
<tier|--clear>` is the spelling. The verb was `/audit:task priority`, and it took a phase id and
changed a phase: `phase.priority` is the field the schema has and there is no `task.priority` at
all, so the command list taught the exact opposite of the truth — that tasks have priorities and
phases do not. `/audit:phase cancel <phaseId> --reason "<why>"` is the same repair to the smaller
case: closing a whole phase was reachable only through a command called `task`, so a reader
looking for how to abandon a phase found nothing under the phase's own command.

**`/audit:phase` dispatches on its first token, and the rule is lexical.** `priority` and `cancel`
are the only reserved words; any other first token is a phase id, so `/audit:phase P2` and
`/audit:phase P2 --dry-run` are untouched. Deciding the verb by asking the manifest whether the
first token happens to name a phase would give one command line two meanings on two machines, and
the argument is read before the manifest is even located. `phase.id` is a free-text string in the
schema, so a hand-written manifest may carry a phase actually called `priority` — that collision
is **asked** (AskUserQuestion, both readings named) rather than resolved quietly, and there is no
arity exception, because a rule with a carve-out is a rule applied wrongly.

**Both spellings reach one writer, and neither command file carries the other's procedure.**
`scripts/manifest/set-priority.py` is unchanged and is still the only thing that writes a
priority; `scripts/manifest/audit-task.py cancel` is still the only thing that cancels. The
legacy sections delegate the way `commands/migrate.md` delegates to `commands/layout.md`, and a
case counts the invocation in both command documents so a second copy fails the build.

**The legacy spellings do not nag.** `/audit:task priority` and `/audit:task cancel <phaseId>`
behave exactly as before, warn about nothing and refuse nothing — a warning on a spelling that
still works teaches people to skip warnings, which is how a real refusal gets missed later. Each
says the new name once, in its report, and gets on with the job. The case pinning that looks
vacuous on purpose: it is the only one that fails if an alias ever starts lecturing.

### Deprecated

- **`/audit:task priority <phaseId> <tier|--clear>` is the legacy spelling of
  `/audit:phase priority`** and still does exactly that, kept so existing transcripts, runbooks
  and older documents resolve. It is gone from `/audit:task`'s `argument-hint`, which is where a
  reader is offered a spelling to learn, and documented at the end of `commands/task.md`.
- **`/audit:task cancel <phaseId>` is the legacy spelling of `/audit:phase cancel`.** Only the
  phase-id form is legacy: `/audit:task cancel <taskId>` is the current, correct spelling for a
  task, and `/audit:phase cancel` refuses a task id and names it. No removal is scheduled for
  either; when one is, it is announced here first.

## [1.0.0] - 2026-08-23

**The version number starts promising something.** `COMPATIBILITY.md` was written before
this release and deliberately did not claim it had happened; from this tag it is the
contract. Two surfaces are under it and only two -- the manifest you keep in your
repository and the config in `.claude/audit.config.json` -- because both are files *you*
own and the plugin reads, and an upgrade must never invalidate a file you wrote. A change
that would break either now waits for a major instead of riding a minor. That is the
trade, and the cost is release velocity.

Nothing in this release breaks either contract. `1.0.0` marks what the number means from
here, not a change in what the plugin does.


**The manifest layout is a choice with a name, and it goes both ways.** `/audit:layout
sharded|single-file` replaces `/audit:migrate` as the command that decides how the manifest is
stored -- an index plus one file per phase, or one file. The old name described a version upgrade,
and there was never one to do: single-file and sharded are two current shapes of one schema, a
single-file manifest does not go out of date, and installing a newer plugin never made migrating
due. The documents had already been corrected twice; the command's own name was the last thing in
the product still saying otherwise.

**`/audit:init` now asks**, at the point where the question is answerable -- after the plan is
approved, so the phase count is on screen -- and phrases it by what actually decides it: parallel
phases across separate worktrees, or a plan big enough that loading every phase to run one costs
real context, versus one session and a handful of phases. **The default is one file**, which is
what every manifest was before the question existed, so accepting it changes nothing for anyone.
Choosing sharded calls the same splitter `/audit:layout` calls, rather than hand-writing shards.

**Going back has a cost, and the command says it before it writes.** Assembling shards into one
file is not the forward path with a word swapped. It reads the index AND every shard, and those
are governed by different locks, so the index lock is not enough: a phase run holds `phase-<id>`
and writes only its own shard, and assembling underneath one yields a single file mixed from two
moments with nothing downstream to say so. `/audit:layout single-file` refuses while any `phase-*`
lock is held, names the phase worktrees and unmerged `audit/*` branches whose shard edits would
otherwise merge into a file nothing assembles, and afterwards names every shard file left on disk
-- unread, still committed, still looking authoritative -- so that `git rm` and the assembled file
land as one commit.

**`/audit:doctor` states the layout and its cost instead of nominating a fix.** The line read
`single-file layout (meta.version < 3); /audit:migrate splits it into per-phase shards`, which
turned a supported shape into a to-do every time it was read. It now names the layout, what that
layout costs (running one phase loads them all; two worktrees running phases in parallel write the
same file) and no command at all. It also stopped reading `meta.version` as the layout: the layout
is `_manifest_io.is_sharded()` -- the phase stubs -- which is the reading every writer in the
plugin already used, and the doctor held the only second copy of it. Where the stamp and the stubs
disagree, that disagreement is now a finding of its own instead of being reported as a layout.

### Deprecated

- **`/audit:migrate` is an alias for `/audit:layout sharded` and will be removed in a future
  release.** It still works and still does exactly that, kept so existing transcripts, runbooks
  and older documents resolve. When it goes, a runbook whose line says `/audit:migrate` fails at
  that line -- so anything written down is worth changing to `/audit:layout sharded` now, while
  both spellings work. No manifest is affected either way: the alias is a name, not a format.

## [0.43.0] - 2026-08-21

**A granularity that cannot differ from All is no longer offered.** The heatmap's Year and
Month buttons were dimmed-but-clickable when the whole ledger fell inside one year or one
month, which reads as broken and was reported as broken twice: pressing them repainted an
identical grid. The arithmetic was never wrong -- on a ten-day ledger, "all data", "this year"
and "this month" are the same set of hours -- so what changed is the control. The impossible
choice leaves the ladder, a selection it just invalidated is cleared, and the reason sits under
the buttons as plain text ("Year needs a ledger spanning more than one year -- this one runs
2026-04-01 to 2026-05-23") rather than as a tooltip on a control that is no longer there. Proven
against an 18-month ledger, where all five granularities draw five different grids and the
arrows step between months.

**The "N phases match outside this view" row is gone.** It offered to undo a choice the reader
had just made, next to a View select that already says "All phases". The counter still reports
`N / M phases` whenever anything is filtering, which is the same fact without the extra row; the
browser gate now asserts the row's ABSENCE and that the select still reaches those phases.

**A task's `technical` prose is trimmed to five lines**, with an ellipsis and a Show more /
Show less control -- it was pushing `model`, `skills` and `tests` off the screen. `max-height`
rather than `line-clamp`, which the Baseline snapshot lists as Limited. The control ships hidden
and the page reveals it only where the text really is cut off, because whether five lines
truncates depends on the width it is read at.

**Task details now say who did the work.** The manifest records no assignee and inventing one
would be a claim the file does not make -- but the usage ledger records an author against a
taskId on every metered turn, so `worked by` reports that instead, strongest spend first, with
`(metered on this task)` naming its basis. Rendered server-side, so it survives into the PDF and
the Markdown twin, and absent entirely when there is no ledger.

**The panel stamps the build serving it**, in the topbar beside the project path -- the same
words and the same place the report already stamps the renderer that wrote it. The plugin cache
is keyed by version, so `marketplace update` plus a reload can hand over a different build with
nothing on screen to say so. `plugin_version()` moved into `_output.py` and the report now reads
it as an alias: two surfaces stamping one fact, one implementation.

## [0.42.0] - 2026-08-21

**A control that cannot honour a choice stops offering it.** Six reports this round turned out
to be one fault wearing different clothes, and the shape is worth naming because it will
recur: two filters ANDed together, one of them offering a value the other has already made
impossible. The report's status chips offered `Pending` while the view was `Archived`, and
pressing it gave `0 / 9 phases`. The area dropdown had the same bug one control over -- found
by sweeping every control rather than by waiting for a second report -- offering an area whose
only phase the current view hides. Both now follow the view: the impossible choice is gone from
the set, and a selection the new view has just made impossible is CLEARED rather than left
pressed-but-inert, because a pressed chip filtering nothing is the same lie one step later.
Both derive their view mapping from the rendered rows rather than from a second copy of the
Python that assigns segments.

**The heatmap's granularity buttons were telling the truth and sounding like a lie.** When a
ledger fits inside one calendar year, `Year` draws the same grid as `All` -- by definition,
not by bug -- and the arrows are dead because no neighbouring period holds data. All correct,
and none of it said out loud, so three buttons drew one picture and two arrows did nothing. The
arithmetic is untouched; what changed is that a degenerate granularity is now dimmed and says
why, a dead arrow gives its reason, and the period line adds `the whole ledger falls in this
month`. A heatmap cell also stops handing its datum to the OS: `cursor:help` drew a question
mark over every cell including the empty ones, and the number arrived a second later in a
native tooltip. The cell now uses the panel's own tip layer through ONE delegated listener --
the report had already settled this for a larger grid -- and the timing is a group warm-up:
the first hover waits, every later one is immediate until the pointer leaves the heatmap.

**An unsaved setting says which one it is.** The Guards savebar counted (`Discard 1 change`)
while nothing on the form marked the field, so the count's basis was a click away in the
confirm dialog -- and the Policy tab next door had been marking its pending cells inline all
along. Two surfaces disagreeing about whether a claim shows its basis is the thing to fix, so
the edited field now carries the same `pend` vocabulary Policy uses plus an `unsaved` badge (a
word, not only a colour, so it survives forced colours). Writing that gate found an older bug
behind it: `onViewEdit` fires on the Save *click*, before the write resolves, so the last thing
it ever computed was the state just before the save -- which left **Discard offering to throw
away a change already on disk**. Both are fixed by one named read that the save path also
calls.

**Author joins the report's filter bar**, with its limit stated rather than implied: it scopes
the Usage section's per-author views and cannot filter phases, because tasks record no author
to filter by. A plan with exactly one author gets a line naming them instead of an inert
one-option dropdown.

**The ADO conformance gate checks the shape before it grades the substance.** Handed the output
of `az boards work-item show` -- the most available JSON anyone has, and the flag is called
`--item` -- it used to half-read it: `fields` matched, so the tag rules really ran, while `type`
and `parent` live elsewhere in that shape, so `requireParent` fired on an item that HAS a
parent and the answer was a confident `DOES NOT CONFORM: do NOT create this item` about a
correct, long-existing work item. A fetched payload is now refused as a usage error (exit 2)
naming what gave it away, never exit 1 -- a 1 means the item does not belong on the board, and
saying that about a payload we could not read is the confident wrong answer the gate exists to
prevent.

**And a board standard that contradicts the connector is named when it is written, not at
push time.** `meta.ado.tag` defaults to `audit-plugin`, which carries no prefix, so a
`tagVocabulary` admitting only prefixed tags refuses every item the connector creates -- and
the manifest validated clean, because each block was graded alone. Same for `requireParent`
with no `parentWorkItem`: the top of the created tree has nothing to hang under. Both are now
warnings from the one front door every surface already shares, so the validator, the doctor and
the panel's ADO card report them without three copies of the rule. Warnings rather than
findings on purpose: once every item is linked a push does only updates, the gate runs on
CREATE alone, and the contradiction lies dormant -- calling that setup invalid would fail a
working config's CI on upgrade.

## [0.41.0] - 2026-08-20

**The two surfaces stop being two codebases.** A `ui/shared/` layer now exists and holds
the rules that had been retyped into both -- a blob download whose four copies had drifted
to three revoke policies, fourteen hand-written storage guards, one agreement rule for a
count and its noun, one day-in-milliseconds constant, the clipboard's two failure paths, and
the heatmap calendar that had existed twice under the same names for as long as both heatmaps
have. `report.js` speaks the same modern dialect as the panel for the first time. And the
duplication is no longer a matter of anyone remembering: `_deps.SHARED_CONCERNS` is a
register with a home, a needle and an allowance per concern, and it fails the build when a
row spreads past its cap.

Twenty-nine fix commits landed against the panel and the report, most of them reproduced in
a browser before anything was written. Several were the same shape: a claim on screen that
the code had not established.

### Added

- **`ui/shared/`** -- `download.js`, `storage.js`, `plural.js`, `dates.js`, `calendar.js`,
  `clipboard.js`, joined into BOTH surfaces ahead of every part that reads them. The
  promotion rule is one reader stays put, two readers move up, and a shared part may not
  reach back into a surface -- which is what decides how high a helper's own primitives have
  to sit. Its `README.md` carries the rule, the four wiring steps and both feature gates,
  because the previous phrasing "anything both surfaces need goes in the shared layer" was
  in force while fifteen rules were retyped: it named a directory that did not exist, so
  complying meant inventing it and retyping was one edit.
- **`_deps.SHARED_CONCERNS`** -- twelve rows, each with the file that owns the concern, a
  needle (substring or `re:` pattern), an allowance and a reason. It is a CAP, never an
  equality, which is the whole difference between it and the three save/discard counts it
  replaced: those required the duplication to stay, so removing a copy turned them red.
  Two rows carry a declared residual and say what it is.
- **`tools/find-shared-candidates.mjs`** -- a scout that reads the assembled sources and
  reports repeated windows across files. It found the table-header duplication that five
  agents had read past, and after each extraction it surfaced the next-largest one, which is
  the argument for running it again rather than once.
- **A harness that grades its own coverage.** `tools/check-report-interactive.mjs` derives
  the set of assertions it declares from its own source and refuses to report success for
  work it did not do; the floor is never written down as a number, because a constant there
  would rot on the first added check.
- **`/audit:sync` learns a board's standard** -- the ADO connector reads what the project's
  board actually uses rather than assuming, and nested ADO vocabularies now answer to the
  schema.

### Fixed

- **One broken view took the whole panel, and then blamed the load.** `boot()` ran seven
  view renderers, the initial-tab restore, the run poller and the tip placement as a single
  sequence of bare calls. A throw in any one of them -- a malformed ledger reaching the usage
  view is the realistic one -- skipped every later view, the poller and the tips, and the
  outer catch then reported "load failed" about the one thing that had not failed. Each step
  now runs contained, and what a reader gets is the parts that are missing, by name.
- **Closing the Appearance tab discarded an unsaved theme, silently.** Every other writable
  surface registers a way to ask it what is unsaved; the theme card registered nothing, and
  its draft lives in memory only. It is the one surface whose Save has no Discard beside it,
  on the grounds that it offers an undo trail instead -- and an undo trail does not survive
  the page.
- **The Appearance pill said "unsaved" about a number that was not.** It counted the theme
  minus the shipped default, so a project wearing any theme opened claiming changes nobody
  had made. The pill, the out-of-band repaint and the save now count one set.
- **Every density or card-order save reported "not exactly what the dialog listed."** The
  change row's field read `layout · density · ` against the server's `layout · density` --
  two characters, invisible on screen, and the applied-diff keys on that field. A separate
  version of the same fault made every FIRST-TIME token edit report drift, because the panel
  showed the value on screen while the server reported the raw file entry.
- **A caret resting in a clean Composition field froze the live view.** The disk refresh and
  the deferral that holds it back each worked out which views hold unsaved edits, and
  disagreed about the ADO card: the refresh folds it into `#comp` and the deferral did not.
  One map answers both now, and the CSS selector is derived from its keys rather than typed
  a second time.
- **A malformed policy list blanked the Policy tab**, and the rule lookup matched a
  serialised list rather than a name.
- **The theme's undo trail could not express a clear**, so Redo re-applied the value Undo had
  just put back; and a clear that changed nothing counted as one unsaved change.
- **Numbers that disagreed with the Python that renders them elsewhere.** The panel's token
  formatter rounded where Python truncates. The contrast checker graded four pairs against
  Python's six. `plural(1.7, "task")` rendered `1 tasks`, because `%d` truncated while the
  agreement was decided on the raw value. `share_pct` let a NaN whole through -- NaN is
  truthy in Python -- and `fmt_share` rendered it `nan%`. Each is now held equal by a
  differential test that asks live Python, and the NaN case is pinned on both sides
  separately because JSON cannot carry it between them.
- **The panel said "1 task(s)".** Two competing conventions for one job, thirty-one sites;
  six of them put a count in front of a clause whose verb agrees too, which the literal
  `(s)` could never express -- "1 task(s) are blocked", "1 linked item stay frozen".
- **A focused control could land underneath the chrome pinned over it** (SC 2.4.11).
  Measured before anything was written: 85 of 942 focus stops across six tabs and two
  viewports were entirely covered.
- **SC 2.5.3 Label in Name: six failures, measured, now none** -- and the tooltip-only ⓘ was
  a focusable element that announced nothing (SC 4.1.2). Both are gates now rather than
  probes that vanish.
- **Reading the help edited the setting it explained.** Opening a field's explanation wrote
  to the field. Gated.
- **`--help` was treated as a filename and `--json` stopped being JSON** in `/audit:status`
  and `/audit:doctor`.
- **The shipped example carried the accessibility bug the plugin had already fixed**, because
  nothing compared a committed artifact against what its source would now produce. It is
  compared on every run now, which is what caught this release's own artifacts drifting.

### Changed

- **The assembled UI is parts, not four big files.** `panel.js` became twenty-one feature
  parts, `panel.css` twenty-three, the report's script ten and its stylesheet thirteen --
  every cut order-preserving and proven byte-for-byte identical, because the statement order
  is a machine-checked contract and a "logical" regrouping would break it.
- **The report's inline script is a `<script type="module">` and the file-spanning IIFE is
  gone.** A module's own scope is what keeps the parts' top-level names off the page.
  `import` between parts remains impossible on an opaque origin, which is why Python still
  does the joining -- the experiment that measured this is recorded in the decision record,
  along with the two claims it disproved.
- **One dialect.** `report.js` had been ES5 with `var` and hand-rolled DOM assembly against a
  modern panel, undocumented drift rather than a compatibility decision. Zero `var`, zero
  `function ()`, and JSDoc on every function across both surfaces -- with concrete types,
  never `{Object}`.
- **A theme save's change rows carry `target`, not `scope`.** Both sides spelled it the way
  nothing else in the protocol does, so the confirm dialog printed a blank target cell and
  the phase lookup collected a null for every theme row. Journal entries for `theme.save`
  record the new key.
- **`/api/theme` no longer sends a `presets` field**, which nothing read and which contradicted
  the reasoning two lines below it in the same payload.
- **Published counts in the documentation are gone, and the command that prints them stays.**
  Six figures in one table were wrong at once, twice over. A number carrying its command is
  legal here; only deleting the number stops it rotting.
- **`tools/capture-screenshots.mjs` pins its scratch root.** It read `TMPDIR`, so one host
  under two environments painted two different paths into the topbar the panel photographs --
  and fifteen committed PNGs "changed" for that reason alone.

## [0.40.0] - 2026-08-19

**The panel's dropdown stops running away, the report's table starts answering — and
`scripts/` stops being one flat pile.** Five dogfooding findings, each reproduced in a real
browser before the fix; then a restructure that moved all 48 `--selftest` blocks out of the
modules they test, grouped `scripts/` into domain directories, and gave JavaScript its first
unit test — which immediately found two formatters printing different numbers from the CLI.

### Fixed

**The panel and the report commit to WCAG 2.2 AA, and the criteria were measured before
anything was written.** Of the 55 AA criteria, 19 are N/A here; of the 36 that apply the
panel conclusively met 15 and conclusively failed 8. Every fix below was reproduced in a
browser first and re-measured after -- none of them was read off the stylesheet.

- **Two cases in the raw-URL pin lint went green by measuring nothing at a release.**
  `test__refs.py` spelled `v0.39.0` and `0.40.0` as literals in its own mutations, so
  cutting 0.40.0 turned p4's `replace()` and p6's "bump" into no-ops -- the two cases that
  exist to catch a stale README pin would have passed at the exact moment they were needed.
  Both now read the shipped version instead of naming it, and p6 bumps to a version that
  cannot collide with one.
- **A focused control could be activated but not reached, and the gate was reading a dead
  property** (SC 2.4.3, 2.4.7). The four Discard buttons carried native `disabled`, which
  removes the tab stop, so the caret landed on `BODY` after a discard. They now carry
  `aria-disabled` and keep their stop, with **one capture-phase guard** refusing activation
  for anything claiming it -- because `aria-disabled` is a promise the platform does not
  keep. `tools/capture-screenshots.mjs` read `.disabled` at **six** sites rather than the
  four this was expected to touch, and one of them (`[data-discard=policy]`) asserted a
  button is *not* dead: it would have passed vacuously for the rest of time.
- **A clipped name had no keyboard path** (SC 1.4.13). The report's `.rank` rows became tab
  stops (11 on the shipped report) and the hover layer grew `focusin`/`focusout` plus a
  `placeAt()` that positions from the element's own rect -- `place()` read `ev.clientX`,
  which a focus event has not got. Escape dismisses, and every close funnels through one
  `hide()`. The negative meant to guard this had been scanning the whole 190KB page and
  asserting nothing.
- **Contrast is a token problem, and one palette was not in the token layer** (SC 1.4.11).
  The control boundary measured **1.23** against the card surface and **1.10** against the
  page where 3:1 is required -- a field a sighted reader finds by habit and a low-vision
  reader does not find at all. Repaired with a `--field-border` token rather than per-rule
  colours; the palette that sat outside the token layer is why this had been missed.
- **Three tables named neither axis** (SC 1.3.1). The ADO connector's phase / task / bug
  stateMap grids are one builder called three times, and every cell was a `<td>` -- so the
  checkbox in row three announced as "never" with nothing saying never *what*. The manifest
  status is a `<th scope=row>` now, and a clipped `<thead>` carries the column names because
  their legend already sits in the label above each grid. Two browser-only consequences no
  substring pin can see: `table-layout:fixed` takes its column widths from the **first row**,
  which is now the header row (90 / 682 / 67 CSS px with the rule naming `:is(th,td)`, an
  even 280 / 280 / 280 without it); and Chromium folds `text-transform` into the computed
  accessible **name**, so the uppercase meant for painted text had the three headers
  announcing as "MANIFEST STATUS".
- **The i was a `<button>` inside the `<label>`, so the `<label>` named the i** (SC 1.3.1,
  3.3.2, 4.1.2). A `<button>` is a labelable element, and HTML resolves a label's control to
  its *first labelable descendant*. Measured over `element.labels` across 2335 fields:
  **20 fields on the Guards tab bound no label at all** and announced their own value --
  `"docs/audit/audit-plan.json"` where "The plan" was meant, `"80"` for "Free first touch,
  in lines" -- and three `<select>` announced nothing whatever. `closest('label')` reports
  all 20 as labelled and always did, which is why a pass dedicated to labels had missed it:
  the defect is not in the text, it is in what the browser does with the text. The `<label>`
  now holds the words and points at the control by id, with the i beside it as a sibling.
  **17 of the 20 are repaired**, and the six checkboxes that already bound a label lost the
  i's own name from theirs ("Meter token usage usage.enabled What is Meter token usage?").
- **A placeholder is not a name** (SC 3.3.2, 4.1.2). A placeholder is the accessible name of
  last resort and is gone the moment a character is typed, so a field labelled by one is
  nameless exactly while it is being used. 38 `aria-label`s, each written where no visible
  text names one field, each folding in the row's own id, and each still containing the
  visible word so SC 2.5.3 holds with it. At this release: **334 visible fields, 0 with no
  programmatic name.** The exemption table that had recorded 20 of them as already labelled
  is re-grounded on the explicit `for`-by-id association -- it previously verified that a
  source construction was still present, which stayed true throughout the defect, so it could
  not have failed.

- **The panel's Usage tab pushed the whole page sideways on a small phone** — 49px of it at
  320px, and anything narrower than 369px was affected. Two independent causes, both now
  repaired: the risk/model table is 332px intrinsic and sat in a card with **no scroll frame**,
  unlike its monthly twin; and the date-range pair does not wrap, so it kept a 313px line inside
  a 305px box. The dates now wrap below 34rem — a different layout, which beats a broken one —
  and the table is framed, with the 34rem minimum that frame carries scoped to the monthly table
  by a hook it already had, so the smaller table does not start scrolling at every width to fix
  an overflow that only existed below 369px. The rule's own comment said *"Measured at 390px"*,
  which is the whole bug: the 320px assertion that should have caught it only ever ran on one tab
  of five.
- **The composition dropdown flickered, moved the layout, and could not be clicked with a
  mouse** (F-P-1). Four causes, one report: `tr.phase:hover>td` carried a `filter`, which
  makes that cell the containing block of every `position:fixed` descendant — the phase
  row's model menu jumped ~550px on hover and grew the table's scroll box, and because
  hovering the MENU counts as hovering the row, it fled from under the pointer. The menu is
  now ONE element on `<body>` (the `#hinttip` rule, applied to the second overlay this page
  has), so no ancestor can trap, clip or restack it. Beside it: a mousedown on the menu's
  own padding, footer or scrollbar no longer blurs the input and closes it; a click on an
  already-focused input reopens the menu; and the 5s disk refresh — which fires after every
  Claude turn in the project, because the Stop hook meters the ledger — now defers while a
  menu is open or a caret sits in a clean form, exactly as it already deferred for an open
  dialog.
- **A read-only one-liner was refused as a source write** (F-P-7, reported from a live
  repo). `guard-secrets-read`'s eval-write backstop looked for a write-shaped fragment and a
  source-looking path *anywhere in the same clause*, never checking they were the same thing
  — so a `>` inside the code (`len(x) > 3`, or a redirect into `/tmp`) paired with the quoted
  name of the file being **read**, and `python3 -c "json.load(open('x.json'))…"` was blocked.
  The pattern now captures the path each write call actually names, and only that path is
  graded; the bare redirect left this heuristic entirely, since a shell redirect into source
  is the other backstop's grammar and duplicating it here is what produced the false
  positive. A guard that fires on reads teaches people to route around it, which costs more
  than the writes it catches.
- **Spend with no plan behind it read as `--`** (F-P-2). The ledger's storage keys (`--` for
  a row with no phase/task, `unattributed` for the attribution bucket) reached the screen in
  four different spellings across the panel, the report and the CLI. One word now, from the
  shared label map — **Uncategorized** — in the panel's ranked lists, browse table, chart
  legend, crosshair, filter chips and attribution select, in the report's HTML and Markdown,
  and in `/audit:usage`; the panel paints it in the warn role so a reader can find how much
  of the bill has no plan behind it. Storage keys, the `--attr unattributed` selector and the
  CSV are untouched: a file that is parsed is not a surface that is read.
- **`/audit:status` and `/audit:task add` disagreed about a cancelled blocker.** One tested
  "is it done", the other "is it done **or** cancelled" — so the same manifest gave a task
  blocked by cancelled work two answers depending on which command you asked. `cancelled`
  arrived as the second terminal state and one call site never followed it. The rule now has
  a single home, and the two commands that each declared it — plus the one that disagreed with
  both — all read it from there.
- **`/audit:status` died on a malformed blocker reference.** `blockedBy` is unvalidated input
  on the one surface whose job is to *render* a manifest the validator has already faulted
  rather than refuse it, and two different shapes killed the command outright: a non-hashable
  entry crashed inside the id lookup, and a non-string one survived the lookup only to die
  building the column. Both now appear in the "waiting on" column as what they are, and count
  as unmet — a ref naming no task can never be satisfied. Shown rather than dropped, because a
  quietly blank column would hide which entry is broken, which is worse than the crash it
  replaced.
- **The browser's numbers disagreed with the CLI's and the Markdown's, in two ways.** 6,375
  lines of JavaScript had no unit test: everything checking the front end was either a Python
  substring pin (which reads TEXT) or a browser drive (which needs the whole artifact), and
  neither can call a function with an argument — which is how both of these lived. The panel's
  `uTok` **rounded** where `_fmt.fmt_tokens` and the report's `fmtTokens` **truncate**, so 2.6
  read as `3` on the Usage tab and `2` on every other surface. And every `toFixed` in both
  files broke an exact tie **away from zero** while Python's `"%.*f"` breaks it **to even**:
  1,250 tokens at one decimal painted `1.3K` where the Markdown said `1.2K`, a cost of `0.125`
  painted `$0.13` against `$0.12`, and a 25-of-1000 share painted `3%` against `2%`. Both files
  now round through one helper whose tie test is exact rather than heuristic — a double is a
  dyadic rational, so `x` is a tie at `dp` places exactly when `x·2^(dp+1)` is an odd integer,
  while the obvious `n*10^dp === Math.round(n*10^dp)` misclassifies most values because that
  scaling is not exact — checked against exact rational arithmetic over 141,930 (value, dp)
  pairs and 199,910 random bit-pattern doubles with 0 mismatches. **No number in the shipped
  example moved**: the demo's own 405 token values and 276 cost values replay through both
  implementations with 0 differences, because that ledger holds no fractional token and no
  exact tie. Other data will. One divergence was pinned as its own case rather than folded in,
  where it would have read as the fix failing: JS `(-0).toFixed(1)` is `"0.0"`, Python's is
  `"-0.0"`.
- **A release gate's verdict depended on whether a mouse was plugged in.**
  `capture-screenshots --check` failed on macOS with `combo(a): the menu sits at 632,1012 for
  an input whose bottom/left is 628,1026` — and the menu was where it belongs. `place()`'s
  clamp had deliberately pulled it 14px left so its right edge landed flush on the viewport
  gutter, which is the clamp's entire purpose, while the assertion demanded unconditionally
  that the menu sit under its input. It failed on one machine because `scrollbar-gutter:
  stable` resolves from the host's scrollbar model — classic metrics put that input at 1011,
  overlay metrics at 1026, and macOS flips between them with whether a mouse is attached — and
  the passing state had been passing by one pixel. The fix is not a wider tolerance: a bound
  loose enough to accept this would have to accept a 14px misplacement. The check re-derives
  the clamp from measurement instead (legal if the menu is under its input, or flush against a
  gutter it could not have avoided), and the scrollbar model is now pinned at launch, which
  retires the class for all 5,600 lines of geometry assertions rather than this one instance.
- **`.claude/settings.local.json` was ignored by one developer's global git config, not by this
  repo.** Claude Code writes that file itself and it accumulates whatever paths a developer
  happened to allow — in this checkout, paths into a private sibling repo. `git check-ignore
  -v` named the reason as a personal `~/.config/git/ignore`, and `git show HEAD:.gitignore`
  contained the pattern zero times: the file was invisible on exactly one machine and
  untracked-but-offerable to `git add .` on every other. The repo carries the pattern now,
  verified in both directions with `GIT_CONFIG_GLOBAL=/dev/null`.
- **A share whose total was zero printed a number anyway, and a real slice under one percent
  printed as `0%` or `1%`.** Five sites carried `tot["tokens"] or 1` as though it were a divide
  guard: run verbatim, a part of 5 against a true total of 0 renders `500%`, and 0 of 0 renders
  `0%`. That does not prevent a wrong answer, it manufactures a large one. `_fmt.share_pct`
  returns None when the whole is zero and `fmt_share` renders a caller-named `?` instead — a
  share that could not be computed is not a share of nothing — and the usage sparkline, which
  drew a flat baseline under a y-axis labelled `1` when every value was zero, now draws
  nothing. Two of those sites are reported as **latent** rather than claimed as fixed: their
  whole is a max over the parts, so a zero peak forces every part to zero and the fabricated 1
  and the honest guard render identically (`width:0.0%` either way) — restoring `or 1` there
  turns nothing red, which is said plainly instead of dressed up. At the other end of the same
  rule, shares now carry the `<1%` floor `fmt_cost` already gives money ("$0.00 reads as
  free"), applied per site rather than everywhere: a share that stands alone as a claim floors,
  a share printed beside the two numbers it was divided from does not, and a percent CHANGE is
  not a share. The one visible instance in the shipped example is the other branch of that rule
  — `share 1%` for a row at 655,243 of 93,126,797, i.e. **0.7036%**, rounded UP past one
  percent — and the example and `docs/index.html` were re-rendered so the published demo stops
  showing it. The floor recovers `[0.05%, 1%)` and not everything, because `_usage_analytics`
  rounds every rate to one decimal before it arrives; that limit is in the docstring rather
  than left to be discovered.
- **A repeated `area` tag drew two chips in the HTML report and one on every other surface.**
  `_report_html._areas_of` was the PRE-FIX copy of `_areas.areas_of` — no trim, no dedupe — and
  still live, so `"area": ["api", "api"]` rendered twice and `[" api", "api"]` rendered twice
  in two different spellings. The two branches of one expression disagreed with each other, at
  that: `render-report._phase_rows` fed `data-area` from `/audit:status`' already-canonical
  value on the main path and from this copy on the fallback. The duplicate is gone, and the old
  case turns out to have pinned the WRONG behaviour — `["a", 1, "b", None]` is the one input on
  which the two implementations agreed, so a green selftest had been protecting the defect.
- **The panel's "my spend" filter compared against the identity it saw at startup.**
  `_VIEWER_CACHE` was populated once and never expired, and the panel runs for hours: change
  `git config user.email` mid-session and it kept answering with the name it first saw — a
  silently wrong answer, not a failure. The cache token is now built by the resolve itself
  rather than guessed beside it, from `git config --list --show-origin --name-only`, so the
  `includeIf "gitdir:…"` file that actually decides the answer is watched (and `--name-only` is
  load-bearing, since a plain `--list` prints every VALUE too). The environment is pinned by
  value rather than by stat, because no stat can see `GIT_CONFIG_COUNT`/`KEY_n`/`VALUE_n` or a
  moved `HOME`. Deliberately not a TTL: 16 watched paths revalidate in 0.05 ms against a 30 ms
  resolve, so a window short enough to be honest buys nothing.
- **Two hooks rewrote a shared file through a fixed temp name, and one Edit fans out to seven
  hook processes.** `append_gate_event`'s self-trim and `guard-capabilities`' `_mark_seen` both
  wrote `path + ".tmp"` and then `os.replace`d it, so concurrent hooks opened, truncated and
  renamed the same name. Reproduced rather than reasoned about: 12 processes × 400 rounds gave
  **1,773 corrupt reads out of 4,800** for the gate log — empty or torn — against 0 out of
  4,800 after, and a controlled A/B on the capability marker gave 1,167 out of 4,800 against 0.
  The damage was invisible from outside: a bare `except` swallowed the `FileNotFoundError` and
  `/audit:doctor` read a truncated marker as "the matchers never reach this hook", while the
  docstring directly above the gate-log bug claimed the rewrite was "atomic on POSIX and
  Windows alike", so a reader had no reason to look. `atomic_write_text()` owns the shape now
  (`mkstemp` in the TARGET's own directory, `os.replace`, `finally` cleanup) and it RAISES,
  with the fail-open boundary kept separate rather than tangled into it. Its `tempfile` import
  stays inside the function — a cold `import _config` goes 18.2 → 23.1 ms median over 40 runs
  with it hoisted, times seven processes, on every tool call — and a subprocess case pins that,
  so a future hoist to module scope goes red instead of quietly costing 34 ms per Edit. Beside
  it, `remind-tdd` created `.claude/state/` with a bare `mkdir` instead of
  `_config.ensure_local_dir()`, so it never dropped the `*` ignore marker and `/audit:doctor`
  then reported the plugin's own directory as a hygiene finding.

### Added

- **A responsive contract over 21 widths, on both surfaces.** The widths are derived from the
  `@media` rules the two stylesheets actually declare and bracket each one — 544/545, 640/641,
  832/833 (the largest single change either sheet makes), 1120/1121 and 1152/1153 for the nav and
  shell breakpoints that already disagree by 32px — plus 320, 390 and 688 for A4 portrait inside
  the print margin. At every rung: no horizontal document scroll, nothing outside its own frame,
  no control buried under another (asked as a hit test at both ends of the document, since chrome
  you can scroll away from covers nothing permanently), and nothing clipped past reading with no
  `title` anywhere in its ancestry to reach the rest. **Every check carries a vacuity guard**,
  because the assertion this replaces did not: the old 320px check ran on one tab of five and was
  green for its whole life. The ladder is defined once and imported by both tools — two lists
  drift, which is how the nav and shell breakpoints came to differ in the first place.
- **A lint against published fetch instructions rotting.** `raw_url_pin_drift()` refuses a moving
  ref in any runnable fence — `main` moves, a raw URL has no deprecation window, and a layout
  change here becomes a silent 404 in somebody else's CI — and requires the plugin README's pin to
  equal `plugin.json`'s version, which turns red at exactly the moment a release bumps one and not
  the other. Scoped to executable fences on purpose, so schema identity URLs are never touched.
- **`cancelled`** — a fifth lifecycle state for phases and tasks, and the second TERMINAL
  one. A phase can finish without being done: the feature was dropped, part of the work
  landed, the phase closes. It is the phase/task twin of a bug's `wontfix` (Linear's
  Canceled, Jira's Won't Do, GitHub's closed-as-not-planned, ADO's `Removed`, which
  `/audit:sync` now maps it to). Nothing is deleted to express it; readiness treats a
  cancelled blocker as settled so a plan cannot deadlock on work nobody will do; sign-off
  accepts a phase whose tasks are done **or** cancelled; the report files it under Archived.
- **A named View on the report's phases table** (F-P-4) — *active & pending* (the default),
  *archived* (done **and** cancelled), *all* — replacing the archive toggle nobody found. A
  search that matches rows the current view hides now says so and offers the one press that
  shows them, instead of silently lifting the gate. The view and every filter survive a
  reload, including over `file://`, where the URL fragment cannot be written.
- **A detail row per task** (F-P-4): the compact row keeps id, title, status, risk, commit
  and completion; opening it shows the parts a table cannot hold — the full outcome (both
  voices, untruncated), both timestamps, the area owner, the branch, the work item, the
  model, the skills and what the task waits on. Model, outcome and ADO left the compact row
  for it, so rows are one line again; the CSV carries every column either surface shows,
  plus the full sha and full ISO stamps.
- Table details the eye was doing without: the **sort marker on the column the table is
  already sorted by** (it used to appear only on the first click), **risk as coloured text**
  rather than a second pill competing with status, **one press that copies the whole commit
  sha**, completion **to the minute with its zone named once**, and per-phase **"N blocked" /
  "N cancelled"** counts.
- **The panel's Overview follows that table** (F-P-5): the same three views, the same
  archive rule, the same sentence when a match falls outside the view — and a phase row now
  **opens in place** with its tasks in the report's own columns. Clicking a phase used to
  jump to Composition, a tab for editing tasks and models; that is now a named button inside
  the detail rather than what a click happens to do.
- **An Appearance tab, and themes as data** (F-P-6). The panel and the report share one token
  layer, so the look is editable without touching a rule: a theme is token VALUES in a
  DTCG-shaped JSON file, and the server compiles them into the stylesheet when a page is
  served. The CSS is never stored and never uploaded, and a theme may set values and nothing
  else — no rule, no `url()`, no `@import` — because a report is a file that gets emailed and
  published. The default theme is read *out of* the shipped stylesheet and compiles back to it
  **byte for byte**, so installing this changes nothing on screen until a token changes.
  Colours are edited in light/dark pairs side by side (the parity lint refuses a colour that
  exists in one theme only), the column you are viewing is marked *previewing* and repaints as
  you type — the panel is the preview — contrast is measured and warned about but never
  refused, and the chart palette opens behind a deliberate unlock because it is validated for
  colour-vision deficiency against these surfaces. Three ways back: revert a row, undo a step
  (the trail rides the file, so it survives a reload), or reset, which removes the theme file
  rather than writing one that equals the default. Resolution is project
  (`.claude/audit.theme.json`, committed, so a team shares one look) → `~/.claude` → built-in,
  with `ui.theme` overriding the search. Reports render wearing the same theme.
  Beyond colours: **density** (one multiplier over the spacing scale; type follows at a third
  of it), the shell metrics as ordinary tokens, and a per-view **card order** moved with ↑↓ —
  a card the theme never heard of keeps its place, so an old theme cannot hide a new card.
  **Save as…** keeps a named copy in `.claude/themes/` and wears it; the theme menu lists the
  built-in beside everything saved there, and switching is a one-key config edit.
- **`/audit:task cancel <id> --reason "<why>"`** — the verb that sets the new state. It
  records the three things a hand-edit loses: the reason (into `outcome.descriptive`, or the
  phase's `summary`), the moment, and a `task.cancel`/`phase.cancel` journal row. Cancelling
  a phase releases its claim and cascades to the work still open inside it, because a pending
  task under a dropped phase is a task `/audit:next` would otherwise still offer. A blank
  reason is refused, and terminal work is never re-decided by the verb.
- **An expand control on the panel's capability table** (F-P-3): one press gives it the
  whole viewport, built by the same builder the tab uses (one filter, one set of rows), with
  Esc handled on the dialog so a search box cannot swallow it.
- **`--bench` on `render-report.py` and `_usage_analytics.py`.** There was not one
  `perf_counter` or benchmark in the tree, and yet several comments carried hard numbers, so
  no timing claim here was checkable and no regression would have been caught. It reports the
  minimum of N runs (timing noise is one-sided, so the mean measures the machine's mood) at
  three ledger sizes (a flat per-row cost is the only thing that separates linear from
  quadratic), phase by phase for a whole render. Deliberately **not** a CI threshold — a
  shared runner's noise floor is wider than the regressions worth catching. `--selftest`
  beats `--bench` in either order, so the per-file sweep can never become a benchmark run.
  First findings: everything is linear and already fast enough that tuning it would be
  pointless (~68 ms for a full pass over an 8,740-row ledger, ~74 ms for a 1,000-task
  report), and two long-standing comments were wrong — `aggregate` runs six times per report,
  not eleven, and the ledger pass leads the HTML build by 2.4×, not the "roughly 6×" that had
  been repeated without ever being measured.
- **A lint that every referenced script path must exist.** The commands, the reference prose,
  `ci.yml`, both READMEs, the guide, the schema descriptions, `tools/`, the examples and the
  dogfood manifest carry 158 references to `plugins/audit/{scripts,hooks}/*.py`, and not one of
  them was verified: `validate-manifest` checks `fileIndex` against task `files` bidirectionally
  and never stats the filesystem, and the guide's enumeration lint matches by BASENAME, so a
  section heading keeps passing after its file moves. A trial `git mv` broke eleven references
  with nothing red — one of them a path `hooks/require-plan.py` resolves at runtime, inside a
  blocking gate. `_refs.missing_references()` now stats every one, and the case that matters
  most is the anti-vacuity one: point the tree at an empty directory and all 147 checked
  references must report missing, because a lint that returns `[]` from having looked at
  nothing reads exactly like a clean tree. `tool_basename_drift()` covers the half no per-line
  regex can see — `tools/` spells its paths as `path.join(SCRIPTS, 'panel-server.py')`, nine
  sites that would have failed at RUN time rather than lint time — and its limit is stated
  rather than implied: it catches a rename or a deletion, never a move, because a tool that
  resolves by basename is genuinely unaffected by one.
- **JavaScript has unit tests, and CI runs them.** `tools/ui-tests/` on vitest, wired into the
  one job that has both Python and Node, because a suite that runs only when somebody types the
  command is barely a gate. `node --check` per assembled part rides along and catches the class
  that kills the whole inline script while every substring pin stays green. The first suite
  found the two formatting defects above. The new rounding helper exists twice — `report.js` is
  ES5, `panel.js` is not, and there is no build step to share it — so the copies are held equal
  BY A TEST over 5,410 generated rows, 1,608 of them exact ties, with an anti-vacuity case
  asserting the table really does contain rows where native `toFixed` disagrees; without that,
  a helper that returned its input unchanged would pass everything else. A comment claiming the
  two copies match is exactly what was false before.

### Changed

- **`panel.css` spacing moved into the token layer, which makes it density-responsive.**
  77 lines, **107 -> 226** `var(--sp-*)` references. Nothing about the default rendering
  changes: expanding every token back to its declared literal reproduces the previous line
  byte for byte across all 1063 lines, 0 exceptions. The consequence is the other two
  densities -- 119 declarations that used to hold still are now scaled by `layout.density`
  (compact .8, roomy 1.25), and the target-size register records default-theme measurements
  only. **72 literal rem values remain** in padding/margin/gap declarations, so this is a
  step in the migration rather than its end.
- **`_panel_state.py` 1594 -> 414, split six ways**, and `_usage_analytics.py` split on its
  own six markers. The blocker was never `_stamp`/`_settled` but `_cores()`'s positional
  four-tuple, which bundled `_manifest_rules` with three modules that have nothing to do
  with it. Differential: **0/289 probes differ**, on a corpus whose harness catches 39/39
  planted mutations, with `UI_HTML` sha256 unchanged.
- **The browser dialect is decided: modern ES, and still no build step.** `report.js` is
  strictly ES5 and `panel.js` is modern, so the same feature exists twice and cannot be
  shared -- two `isDark()`, two tooltip placers, two CSV quoters, and two token formatters
  that already disagree while both claiming to mirror the same Python function. ES modules
  stay impossible here (the opaque `file://` origin), but that restricts *loading*, not
  syntax. The decision takes effect for new code immediately; the rewrite waits behind the
  pin migration, because the pins assert text.

- **BREAKING — `validate-manifest.py` now lives at
  `plugins/audit/scripts/manifest/validate-manifest.py`.** The plugin README publishes a `curl`
  of that file from `main`, so anyone who copied
  `https://raw.githubusercontent.com/AleksandarBisevac/claude-plugins/main/plugins/audit/scripts/validate-manifest.py`
  into their CI gets a 404 the moment this lands — `main` moves, and a raw URL has no
  deprecation window. Tag-pinned consumers are unaffected until they bump, since a tag keeps
  the layout it shipped with: `docs/examples/azure-pipelines.yml` fetches from `v0.5.0`. Two
  more documented invocations moved with it — `${CLAUDE_PLUGIN_ROOT}/scripts/render-report.py`
  → `scripts/report/render-report.py`, and `scripts/audit-journal.py` →
  `scripts/governance/audit-journal.py` — which break only for someone who scripted them by
  hand and then upgrades the plugin. The schema and template URLs are untouched.
- **That published `curl` had not worked since v0.14.0 anyway — 26 releases.** Run the two
  lines the README gives, verbatim, against `v0.39.0` and the answer is `ModuleNotFoundError:
  No module named '_manifest_io'`. The validator gained sibling imports in `4f9a8a2`
  (2026-07-24, first shipped in `v0.15.0`) and stopped being a standalone file that afternoon;
  `v0.14.0`'s copy still runs alone, and none of the 26 releases since does. The move above is
  not what broke it. Today the failure at least names itself — the anchor preamble raises
  "walked to the filesystem root … without finding `_output.py`" — and the two forms that do
  work are the in-session `"${CLAUDE_PLUGIN_ROOT}/scripts/manifest/validate-manifest.py"` and,
  from a checkout, `python3 plugins/audit/scripts/manifest/validate-manifest.py <manifest>`.
  Fetching one file out of a modular tree cannot be repaired by a better URL, so **the recipe is
  removed rather than repointed** — and named in prose where it stood, because it was published
  for 26 releases and anyone who copied it deserves the reason rather than a quiet disappearance.
  What replaces it states its own cost: the JSON Schema route validates **shape**, and cannot
  express reference integrity, so a `blockedBy` naming a task that does not exist passes the
  schema and fails the validator.
- **The three `curl`s that do work are pinned to `v0.39.0` instead of `main`** — the two starter
  templates and the schema, all pure data. **The four `$id`/`$schema` URLs are deliberately left
  on `main`**, and that exclusion is load-bearing rather than an oversight: an `$id` is the
  schema's *name*, so a per-release `$id` would give every release a different schema identity
  and break `$ref` resolution and cache keys for consumers. Identity is not a download.
- **`plugins/audit/scripts/` is no longer one flat directory.** Files are grouped into
  per-domain subdirectories — `report/`, `panel/`, `manifest/` and their siblings, a migration
  still running — and the rule that makes it safe is that **the directories are labels, not
  namespaces**: a `.py` basename must still be unique across the whole of `scripts/` —
  `_deps.layer_violations()` fails the build on a duplicate — so nothing outside has to know
  which domain a file sits in. `_loader.load_script()`, `hooks/_config.find_script()` and
  `tools/` each resolve a script by basename at any depth, and each refuses rather than
  guesses: a miss names the basename AND the number of files searched ("among 0" is a tree that
  was never walked, which is a different problem from a typo), a collision names both paths,
  and a value carrying a separator is refused rather than silently stripped. The moves were
  also the one-shot proof that the new path lint works — the first domain turned 0 missing
  references into 24 the instant the files moved, and `manifest/`, the widest reference surface
  of them, into 42. CI's three copies of the selftest sweep were converted from `scripts/*.py`
  to `find` before any of it, because a flat glob skips a nested file and exits 0: not a check
  that shows up missing later, a GREEN BUILD over a partial tree. No move changed a shipped
  byte — the assembled `UI_HTML`'s sha256 is unchanged and the committed example re-renders
  clean at every step. Alongside the moves, the four longest functions in the tree came apart
  (396 → 49, 354 → 42, 178 → 56, 147 → 23 lines) with behaviour held by differential run
  rather than by suite: 65 manifests validating to the same `(findings, warnings)` pair
  including order, and 13 report fixtures rendering 2,346,326 byte-identical bytes from both
  trees.
- **Every `--selftest` block moved out of the module it tests into `plugins/audit/tests/`, all
  48 of them.** 45% of this tree — 22,363 of 49,393 lines — was test cases living inside their
  own subjects, and all 48 files carried their own copy of `check()`. The old shape's failure
  was measured rather than argued: inject one fault and the inline form printed 0 PASS lines, a
  bare traceback and **exit 0** under `2>/dev/null`, while the same fault through the shared
  `_harness.run` gives 8 PASS lines, then a NAMED failure, and exit 1 — and nine of those files
  had been printing the identical last line whether the suite passed or failed. What a new
  `.py` owes changed with it: its cases go in `plugins/audit/tests/test_<name>.py` (hyphens
  become underscores) on the shared harness, never inline; a migrated module still answers
  `--selftest` by printing where its cases went, so a stale sweep cannot read as green; and
  `_output.selftest_coverage()` classifies every file as inline / covered / both / neither
  rather than returning a boolean, because a rule with an OR in it is exactly the shape that
  lets a file with NEITHER through. Three `KNOWN_LAYER_DEBT` entries retired on the way, 20 →
  17, without a line of production code changing — those edges were a test loading a validator
  to check its own output, never production coupling. And the migration caught four suites that
  had been passing while the thing they test was gone: a `getattr(..., lambda *a: None)`
  default answering in place of a deleted production function, a `.split(end_marker)[0]` slice
  that silently widened from 4,011 to 16,507 characters and reported `ALL PASS 51/51` over the
  rest of the file, a `globals()` rebind whose "allocates nothing" case is precisely the one a
  broken counter cannot fail, and a security case still "finding" the `git config --name-only`
  flag it had stopped looking at. `.split(a)[1]` fails loud; `.split(b)[0]` fails silent.
- **CI now re-renders the shipped example instead of comparing two committed copies to each
  other.** The old check proved `docs/index.html` was a byte copy of the example report — not
  that either file still reflected the renderer. So when `render-report.py` changed and nobody
  refreshed the artifacts, both drifted together and the gate stayed green; that is exactly
  how the published demo spent a while claiming `share 1%` for a row at 0.7%. The new step
  renders into a scratch directory and diffs, which means normalizing the `generated <UTC>`
  stamp in **both** places it appears — the visible header and the base64 Markdown twin
  embedded in the page — and treating a zero hit as a failure rather than a quiet pass. The
  Markdown twin is compared now too; CI had only ever grepped a *fresh* one and never looked
  at the shipped copy.
- **One home for "every task, and which phase it came from".** Thirty-three hand-rolled task
  walks across twelve files now go through `_manifest_io`'s owners, and the duplicated
  `effective_bug_status` body — whose own docstring admitted it "mirrors" the other copy — is
  gone. Just as deliberate are the **twenty sites left alone**, each with its reason recorded
  where the code is: `validate-manifest` must not adopt a *skipping* traversal when its job is
  to report what would be skipped; `gen-demo-usage` draws one random number per phase, so
  skipping task-less phases would change every generated ledger row; `audit-status`' index
  keeps phase ids and task ids in one map, where splitting the walk lets a task win a
  duplicate-id collision that document order used to decide. That last one was caught by a
  4,000-manifest differential fuzz **after** the conversion looked right, and reverted.
- **Hooks stamp time through one helper.** The same
  `strftime("%Y-%m-%dT%H:%M:%SZ", gmtime())` was typed out in five files, and the sixth would
  eventually have been typed with `localtime` — which nothing would have caught, because the
  `Z` is a literal in the format string and the result still parses. A lock taken at 14:00
  CEST recorded as `14:00Z` makes every consumer compute a negative age. The new cases pin
  that the digits really are UTC, and force a timezone around themselves to do it: on a UTC
  box — which is every CI runner — the obvious assertions are blind to exactly this bug.
- **A constant that is both copied and never read is now a build failure.** `panel-server.py`
  declared `CONFIG_REL` and never used it while importing the module that owns it — nothing
  broke, it was just a second place the fact could drift from. The lint is narrow on purpose:
  a duplicate that *is* read stays silent (removing that one is a refactor, not a deletion),
  and the `hooks/`↔`scripts/` pair is exempt because the layer rule forbids merging it — a
  lint that demands an impossible fix is a lint people learn to skip.
- **The panel's 5-second poll stopped walking `~/.claude`.** `discover()` did 1,381 `scandir`,
  105 `listdir` and 337 front-matter reads — 154 ms cold — on every call, and it is reached
  from `policy_state`, `/api/registry` and `audit-status --discovery`. `data_fingerprint`
  includes the newest ledger mtime, which the Stop hook bumps on every turn, so during an
  active phase the panel re-fetched state, usage and policy every five seconds purely because
  someone spent tokens. Now 0 `scandir` and ~2 ms on a hit — 15× on the poll path, same answer
  — and the invalidation stamps what was actually scanned rather than the roots, because a
  plugin installed a level down moves that directory's mtime and not the root's. In the same
  pass `usage_state` stopped reading one manifest five times: 5 calls and 101 file opens become
  1 and 21 on a 19-shard fixture, payload byte-identical by `cmp` rather than by reasoning —
  and reading once is also the more correct of the two, since five reads can straddle a
  concurrent write and ship five mutually inconsistent views of one plan.

## [0.39.0] - 2026-08-15

**The ADO connector grows up: boards, sprints, and a card in the panel.** `/audit:sync`
learns the whole board: one PBI per phase with parent-linked items (`phaseWorkItems`,
auto-detecting the process's phase-level type and writing the pick back), a configurable
`stateMap` (a `null` transition = "the team moves that card by hand"; cards move via
`System.State` only — a column not backed by a state is reported as unreachable, never
faked), `onComplete.remainingWork` written on the done move, opt-in generated comments on
blocked/completed, current-sprint resolution (`sprint.team`) with drift reporting, scoped
push (`--task`/`--phase`) and a sprint pull that imports a shared sprint's PBIs as parked
proposals — filtered by `pull.areaPath`/`pull.tags`, refusing to import blind when no
filter says which items belong to this repo.

**⚠ Default-on echo.** With `meta.ado` configured, the orchestrator now best-effort
UPDATES already-linked work items on task done/blocked/reopen and phase sign-off
(state, Remaining Work, comments — update-only, never creates, never blocks a run;
`/audit:sync push` reconciles anything it missed). Existing `meta.ado` users who want
manual-only sync set `"echo": false` — one key, links and sync keep working.

The connector is visible: an **ADO card** on the panel's Composition tab (its own
`PUT /api/ado` through the one composition writer, validated by the same
`check_ado_meta` the CLI runs; dotted presence-aware change rows; an honesty banner —
unconfigured / off / unverified / linked — computed from manifest evidence only, no
network in the panel, plus an identityMap pair editor). The journal gains `task.blocked`
and `ado.link` rows (a `lastSyncedAt` bump deliberately writes no row), `/audit:doctor`
gains the operational half (transport, switches, the Scrum-vs-Agile stateMap advisory,
what the links prove), and the shared contract lives in `reference/tracker-sync.md`,
written tracker-neutrally so a future `meta.jira` mirrors the same keys 1:1. The
user-facing story — setup, every key with an example, recipes for Scrum / sprints /
shared-sprint pulls / identity mapping, the echo contract and troubleshooting — is a
new field guide at `docs/ado-connector.md`; the README section stays the summary and
links to it.

Four contract truths came back from the LIVE gate (a real ADO org, both stock
processes) and are folded in: states are applied by UPDATE, never at create (ADO
allows only the initial state at creation); phase work items carry a different
state vocabulary than tasks, so `stateMap` gains a `phase` block; both stock
processes force-clear Remaining Work at done, so the combined write degrades to
state-only with a report (and a doctor advisory); and tag writes are read-merge-
write, because `System.Tags` updates are wholesale and writing blind would erase
the team's own tags. Plus, user-requested: `meta.ado.tag` — the provenance tag is
personalizable per repo (default `audit-plugin`, `null` = none), pairing with
`pull.tags` for per-repo push/pull symmetry on shared sprints.

**A fifth lifecycle state, and a table that answers.** `cancelled` joins `done` as
terminal: a phase can finish without being done. Readiness treats a cancelled blocker as
settled, sign-off accepts done-or-cancelled, the report files it under Archived, sync maps
it to Removed, and `/audit:task cancel <id> --reason "<why>"` records the reason, the
moment and a journal row, cascading to work still open inside a cancelled phase. The
report's phases table gains a named **View** — active & pending / archived / all —
replacing an archive toggle nobody found; a search that matches rows the view hides says
so and offers the one press that shows them, and the view and every filter survive a
reload, including over `file://`. Each task gains a detail row carrying the full outcome
in both voices, both timestamps, owner, branch, work item, model, skills and what it waits
on, so model / outcome / ADO could leave the compact row and rows are one line again. The
panel's Overview follows the same shape and opens a phase in place.

**Themes as data.** A new Appearance tab, and a theme is token *values* in a DTCG-shaped
JSON file: the compiler substitutes them into the stylesheet, so the default theme compiles
back to the shipped sheet byte for byte and a theme can change values and nothing else.
Light and dark pairs sit side by side with the live column marked, contrast is warned but
never refused, charts sit behind a deliberate unlock, density is one multiplier over the
spacing scale, and Save-as writes to `.claude/themes/`. Reports render wearing the same
theme.

**Seven dogfooding findings, each reproduced before it was fixed.** The composition
dropdown flickered and fled the pointer because `tr.phase:hover>td` carried a `filter`,
making that cell the containing block of every `position:fixed` descendant; the menu is now
one element on `<body>`. Spend with no plan behind it read as `--` across four spellings on
three surfaces and is now one word from the shared label map. And `guard-secrets-read`
refused a read-only one-liner as a source write — the heuristic matched a write shape and a
source path anywhere in one clause without checking they were the same thing.

**The rules that govern an edit became something a session can read.** A root `CLAUDE.md`
states the hard rules and defers to `CONTRIBUTING.md` and `PLUGIN-BUILD-GUIDE.md` rather
than restating them, and eight dev-time skills land under `.claude/skills/` — three copied
from `wdm0006/python-skills` (MIT) at a pinned commit and trimmed where they contradict this
repo, five written here because nothing off the shelf fits a stdlib-only, annotation-free,
3.8-floor tree with a build-less front end. `writing-python`, `writing-javascript` and
`writing-css` fire at write time rather than at review time. None of it ships to plugin
users; `plugins/audit/skills/` still holds exactly the two thin routers.

**Two gates that were lying, and one that could not see.** The segment-CSV checks pulled the
commit sha and completion stamp out of a row with a naive `split(',')`, so any row whose
title carried a comma shifted every later column and the export was accused of a defect that
was in the diagnosis — green on every fixture CI renders, red only against a plan whose
titles read like prose. `docs/demo-large.html` predated the report's view selector, so the
interactive checker died on an unhandled timeout instead of the exit-2 "cannot check" it has
for older reports. And `_deps` gained `ui_navigability_violations()`: the 400-line
section-marker rule now reaches `scripts/ui/`, which the `.py`-only lint had never seen, as a
density (one marker per 400 lines) because those assets run 2–11× longer than the longest
`.py` in the tree.

## [0.38.1] - 2026-08-15

**The round's own leftovers, swept.** `meta.ado` itself now has a shape — a bare string
there used to draw neither finding nor warning while the identityMap check silently stepped
around it; the item-level rule ("an object or null") simply applies at meta level too. And
`/audit:init`'s workspace step stops scanning the filesystem for area skills: it feeds a stub
manifest to the same `audit-status --json --discovery` source every other skills step already
uses — one inventory, fail-open, real names only.

## [0.38.0] - 2026-08-15

**A pattern that names nothing decides nothing — and now something says so.** The capability
policy's dead patterns (a glob matching nothing installed on this machine) surface as
advisories on the two surfaces that can see the inventory: `/audit:doctor` warns with the
honest hedge that a teammate may have the tool, and the panel's Policy tab marks the rule
where it gets edited — one implementation, config-pure, never a refusal. `/audit:init` and
`/audit:task` stop scanning the filesystem for skills themselves: `audit-status --json
--discovery` is the one mechanical source (the bare payload stays byte-identical — pinned),
fail-open when discovery breaks. `meta.ado.identityMap` maps ledger identities to ADO
emails, advisory in every direction — push proposes assignment one batched question per
person and never on updates, pull reverse-maps new imports without ever rewriting existing
rows, status shows coverage, and the validator checks shape only. And the tag history is
whole again: every released version from 0.10.0 on carries its annotated tag on the exact
release commit — except v0.20.0, whose deleted tag remains the honest record of a release
that never happened, exactly as CONTRIBUTING tells it.

## [0.37.0] - 2026-08-14

**Skills learn the difference between "none applies" and "nobody asked", and the journal
learns to retire its months.** `skills: null` is now a conscious opt-out in reviewSkill's
exact idiom — an answer, not a miss — stopping the area fallback, while `[]` stays
"unconsidered" with the area default in force; the panel shows all three states, the
validator warns (never refuses) on tasks that resolve to nothing without having answered,
a near-miss detector catches one-letter skill typos, and untagged phases in an
area-registered project get one aggregated advisory line. `/audit:task add` stops
hand-templating fifteen fields: the new `audit-task.py` allocates the id under the index
lock, initializes everything exactly once, revalidates from disk with byte-for-byte
rollback, and journals beside the NAMED manifest (its one mid-round misroute was caught by
this repo's own bash-write-guard — the gate guarding its author). `/audit:init` suggests
skills per task at approval, real names only. `audit-journal.py archive` retires old
month-files into `journal/archive/` by `git mv` — the chain seeds from the basename and
survives only untouched bytes, which is exactly what a move preserves — with verify and
doctor following them there. And the checker debt from 0.36 is paid: the inline-eval
backstop shares the gate's definition of a test file, whole-document pins (selftest AND
the CI step's three probes) judge markup with scripts stripped, the panel-CSV assertion
parses instead of pattern-matching, and a task in progress under a pending phase heals at
the write site instead of nagging after it.

## [0.36.0] - 2026-08-14

**The gate stops blaming the innocent, and the report learns time.** Five trust repairs from
live reports: a test-suffix glob no longer exempts a data/markup file (`tsconfig.test.json`
is a build config, not a test — fixed once, in the shared matcher, for every guard);
guard-bash-writes baselines a session's pre-existing dirt silently instead of blaming the
first command for it; guard-secrets-read judges multi-clause commands per clause (a redirect
in one clause plus an eval in another is no longer a false DENY) and its verdicts finally
land in the gate events feed; a declared non-string `reviewSkill` normalizes instead of
leaking onto display surfaces.

The report gains a global filter row in its sticky top bar — authors dropdown, area select
and a from/to date range scoping every time-based view, each choice a shareable link that
prints as a named line; the tokens heatmap grows to full width with calendar navigation
(day/week/month/year, arrows bounded by the data, the period always named); Ready now becomes
a definition list with area chips and what cleared each task; long plans split into
active / pending / done-archive segments with per-segment CSV export, chart PNGs redrawn
from data, and print-to-PDF of one segment; area owners ride the tags, advisory. The panel's
Usage tab gets the same calendar-navigated heatmap, driven by its persisted filters, with
zero payload changes. And the CLIs learn `--color auto|always|never` through one shared
helper — plain output stays byte-identical, `NO_COLOR` respected, an explicit `always`
outranking it — while the executor agent's "verified" now requires the exact command and
exit code, or it counts as not done.

## [0.35.1] - 2026-08-14

**A tip that does not exist cannot break anything.** 0.35.0's fixed-position ⓘ bubble still
lived inside the box that carried the icon — one transformed or containing ancestor from
silently demoting to absolute, where showing it grew the scroll frame: hover an ⓘ, get
scrollbars, which is exactly what a live repo got. The tip is now one element on
`document.body` — no ancestor can trap, clip or resize anything, nothing exists until it is
shown, its height is measured rather than estimated, and every coordinate lives in the script.
It also learned how it was opened: a pointer tip closes when the pointer rests elsewhere
(including Chromium's synthetic mouseover after a scroll), a keyboard user's focus tip ignores
the parked pointer and follows its anchor. The browser checks gained the assertion this bug
proved missing — showing a tip must never grow any scroll box. And the combo menus (skills and
models) wrap instead of scrolling sideways: names may break anywhere, descriptions take their
own line when they need one, and the menu clips the X axis outright.

## [0.35.0] - 2026-08-14

**What the plugin claims, the plugin now does.** The panel had told every repo its token file
was gitignored while nothing anywhere wrote the rule — found on a live repo one `git add
.claude` away from publishing a live session token beside a ledger of person identities. Now
every local artifact makes ITSELF ignorable: state, logs and the usage ledger drop a `*`
.gitignore into their own directories as they are created, the panel writes a targeted rule
for its pidfile and claims only what it verified, and a new doctor **hygiene** check names
anything already tracked — loudest for the token, with the rotation step spelled out. The
release requires no manual configuration change anywhere, which is now the standing rule:
an update either automates its migration or names the one thing it will not do for you
(untracking already-committed history stays a human decision, and doctor hands you the command).

Also here: `/audit:usage` renders markdown pipe tables on the chat surface (`--format ascii`
keeps the fixed-width shape for terminals, pipes and CI); the guide agent sheds its stutter —
`audit:audit-guide` is now **`audit:guide`**, with a `/audit:guide` command to match, a
registry that renames itself and a validator warning for any policy pattern still naming the
old id; the composition table says WHY a phase with every task done still reads in progress
("all tasks done — awaiting sign-off"); and the ⓘ tooltip joins the product's fixed-position
family after a live repo found it painted under the model column — clipped and buried by the
same scroll-frame/stacking-context class the combo menu crossed in 0.34. Every new behaviour
proven red first; three sabotage proofs restored byte-identically; 40/40 suites in both
encodings; the full browser check three times over.

## [0.34.0] - 2026-08-13

**A gate that cannot explain itself gets worked around; this release makes the plan gate speak
to the human it protects.** The old refusal stated one cause — "A phase is in_progress" —
whether or not that was true: with `enforce: true` and nothing running, the message named a
phase that did not exist, and the agent relaying it padded the gap with invented explanation,
so the person downstream got the confabulation instead of the verdict. Now every refusal names
its true cause, a `planGate` knob adds an **ask** tier that routes the decision *to* the human
rather than around them, warnings open by telling the agent to relay them verbatim, every
verdict leaves a line in an events feed the panel reads back, and the bypass is something only
a human can arm — single-use, logged, and expired unused after 30 minutes. Around that: the
dogfooding fault backlog paid down (thirteen fixes, plus three faults this release found and
fixed in its own verification tooling — every one proven red first), a panel that searches,
persists and refreshes itself, and monorepo areas that can name an owner — advisory, never an
assignee.

### Added
- **`planGate` pins the gate's tier by hand: `observe` | `warn` | `ask` | `deny`.** Unset, the
  graded ladder stays exactly as it was; set, the tier is fixed and both plan gates (edit tools
  and the shell-write branch) obey it identically. **`ask`** holds each out-of-plan edit for the
  human's approval, one edit at a time — approving the dialog *is* the evidence, recorded as an
  `ask.approved` event. It supersedes the legacy `enforce` key (`true` = `planGate: "deny"`,
  and `planGate` wins when both are set, with a validator warning); a typo'd value fails **open**
  to the ladder — never to deny — and the validator names it. The panel's Settings gains one
  select for it whose preset also reads the legacy flag and whose change writes `planGate` while
  deleting `enforce`; `/audit:doctor` names which key pinned the tier, and warns loudly about the
  one setting that holds the gate *below* its evidence — `planGate: "observe"` while a phase runs.
- **Gate events: the gate's decisions are on file, not in scrollback.** Every verdict — deny,
  warn, observe, an approved ask, a bypass armed / consumed / expired — appends one compact JSON
  line to `<logsDir>/plan-gate-events.jsonl` (fail-open, self-trimming past ~512KB, never
  blocking a verdict on telemetry). The panel's Overview gains a **Plan gate** card: the tier in
  force and its source, whether a bypass is armed right now, and the latest events — landing
  within one poll, because the gate block rides the run-status payload the panel already fetches.
- **Advisory area ownership.** `meta.areas[tag].owner` names who to coordinate with, written the
  way `usage.authorMode` records authors so the ledger can join it; an explicit `null` is an
  answer ("nobody"), and across several tags written order decides, like every other area field.
  When someone else edits a covered file in an owned area, the gate adds a once-per-session
  heads-up — measured tone, "fine to continue, say so in the handoff" — and never blocks.
  `/audit:status` prints the owner in BY AREA, the panel shows `owns: …` in the person header
  and on area options, and doctor hints when an owner never appears in the ledger's author
  column (usually an identity spelled differently from what git reports). Deliberately no
  `task.assignee` and no enforcement — the ledger's author×task join stays the only identity
  claim the data supports.
- **The panel's model fields get a real autocomplete with its sources named.** Task model,
  phase review model: one menu merging the manifest's models ("used by N task(s)"), the rate
  table's ("$in/$out per MTok") and — the load-bearing one — models **the token ledger has
  actually seen** ("N tokens in this ledger"), because a ledger-only name is what a typo'd
  manifest model looks like from the spend side. The validator's new near-miss check warns on
  exactly that shape inside the manifest (a model used once, edit-distance-1 from one used
  elsewhere), and never on an honestly single-model plan.
- **Usage filters persist and travel.** The Usage tab's filter state rides the URL fragment
  (`#/usage!au=…` — the tab router splits on the first `!`), so a filtered view is a share link
  the way the report's is, and it is remembered per repo across reopens (hash wins over the
  remembered state; clearing filters clears both). Combo search now matches **descriptions** as
  well as names everywhere, and a long list says `…N more — keep typing` instead of cutting off
  silently.
- **The panel refreshes itself without eating anyone's edits.** A fingerprint of the manifest,
  its shards, the config and the ledger rides the existing 5s poll; when the files move on disk,
  clean views re-render within a poll, while a form holding unsaved edits is left untouched and
  gets a persistent notice — Save is still checked against the file on disk, Discard reloads
  what is really there, and refreshes hold while any dialog is open. SSE was considered and
  rejected: for a localhost tool already polling, a second streaming path buys nothing.

### Changed
- **Refusals and warnings state their true cause and their real alternatives.** A deny names
  the running phase by id, or the config key that pinned the tier — three different sentences
  for three different causes, now pinned by tests (the old single sentence was pinned by
  nothing, which is how it shipped false). The refusal weighs the two ways forward — add a task
  covering the file (preferred), or the **human** types the bypass keyword in their own prompt —
  and tells an agent reading it to ask, not to recommend the bypass. Warnings open with "Tell
  the human this verbatim before continuing."
- **The `#no-plan` bypass expires unused after 30 minutes.** Arming it says so; consuming an
  expired one instead logs `expired unused`. Hooks only see prompts a human submits, which is
  what makes the keyword the human's — an agent cannot type it for them.
- **A refused save now outlives a glance away.** The panel's save-result card gets a lifecycle:
  success says `✓ saved` and dissolves after 5s; a refusal stays — bold title, the findings,
  its own dismiss — until closed or superseded. Previously both faded on the same clock.
- **The journal's git policy is stated everywhere it was implied.** Never gitignore the journal
  — git history is one of the trail's three anchors and only pins committed history; README,
  the config table, troubleshooting and the conventions doc now say so, and doctor warns when
  journal files sit uncommitted past a week (mirroring the GC horizon). A new **Growth**
  paragraph states the honest arithmetic — one small file per writer per month, no compactor by
  design, because rewriting chained files is indistinguishable from the forgery the chain
  exists to catch.
- **Ledger writer ids sanitize cleanly** (F-F2): a slice can no longer leave a filename ending
  in `-`/`.`, and a pathological id falls back to `writer`. In-flight sessions simply start a
  fresh file mid-month — harmless, chains are per-file and multi-writer is the normal case.

### Fixed
The v0.33 dogfooding backlog paid down, plus three faults this release found in itself — every
fix proven red first, or by sabotage with the original restored (F-F2 sits under Changed):
- **Ledger discovery could walk out of the repo and bill it with the home ledger** (F-E1):
  `find_ledger_dir` now stops at the first ancestor owning a `.git` (dir *or* file — worktrees)
  and never returns a path under `~/.claude`, fixing all four callers at once.
- **A repo that never metered read "ledger empty"** (F-E2): doctor now tells a directory nothing
  created ("no ledger yet — would live at …") apart from one that exists and holds no rows.
- **Free-form proposals were invisible** (F-E3): entries whose status is outside the vocabulary
  now surface as a one-line legacy footer in status and a count in doctor, instead of vanishing
  from every list while still occupying the file.
- **The plugin's own journal append warned about itself** (F-F3): `journal-writes` records what
  it wrote to a single-writer sidecar and `guard-bash-writes` skips exactly those rows — a real
  `sed` into the journal still warns. One racing shared file was the bug's shape; one writer per
  file is the fix's.
- **Journal pre-image slots were never garbage-collected** (F-B1): `journal-preimage-` joined
  the GC prefix set; an 8-day-old slot is now removed like every other stale session file.
- **Trail verification cost one `git show` per journal file** (F-B3): `verify()` batches one
  porcelain call per directory and pays the per-file check only for dirty files — doctor and
  the panel's state build inherit the flat cost.
- Doctor's selftest was **date-dependent** (F-A1): a fixture hardcoded `completedAt:
  2026-08-14`, so the drift check legitimately stopped firing the day the calendar caught up;
  the timestamp is now derived from the clock.
- The hooks' ledger module loads through the same cache as its siblings (F-B2); the report
  checker's `clearAll` pin now reads the function it names rather than the whole file (F-D1)
  and its `m=` filter regex is anchored like the area check's (F-D2); a dead `esc()` left the
  report's source (F-C1); the submodule selftest group no longer shares letters with the shard
  group, and a duplicate-name guard makes the next collision a red build instead of a silent
  overwrite (F-D3).
- **The new model-combo browser check was itself flaky** (F-C-1, found by this release's own
  verification): it injected a probe into in-page state that the panel's new live-refresh
  replaces wholesale, so a refetch landing mid-step erased the fixture — the same F4 shape the
  lock check had. The run-status endpoint is now frozen for the step, in-flight refreshes are
  drained before the probe goes in, and the old race window is driven on purpose every run —
  proven red with a forced mid-step stamp move, then green with the freeze, then stable across
  three consecutive full `--check` runs. Fixing it surfaced two more of the same class: the
  stale-echo check's freeze could itself trigger the one refresh it existed to block (a poll
  against the frozen route seeing a stamp the client had not adopted yet — green only by the
  grace of the poll's phase, deterministic the moment a new step shifted it), which now drains
  the hand-off first; and the build lint that forbids hand-writing polled state required names of three
  letters or more, so the two-letter `FP` was invisible to it — tightened, and proven red on a
  real violation before being believed.

## [0.33.0] - 2026-08-12

**Four questions from one team adopting the plugin mid-project, and one posture answers all of
them: propose rather than presume, and carry the evidence for what you claim.** A team introducing
the plugin into a living repo does not want forty generated phases written into it unasked — so
init now asks, and "no" parks the plan losslessly instead of discarding it. A `status: done` is
only worth what it can prove, so completing a task now leaves a hash-chained record cross-anchored
to git and the token ledger — sold as tamper-*evidence*, never immutability, because absolute
immutability of a local file does not exist and claiming it would be the exact overpromise this
plugin exists to refuse. And the two questions every ledger is eventually asked — *what did this
month cost* and *which part of the system is spending* — get answers computed in exactly one place
each, so no two surfaces can drift apart.

### Added
- **`/audit:init` presents its synthesized phases for approval before writing anything.**
  Materialize all, park all, or choose per phase — materializing a phase pulls its `blockedBy`
  predecessors in with it, announced; an interrupted gate parks everything, conservatively. Parked
  phases live in the schema's previously dead `proposals[]` as full payloads with their phase ids
  reserved, and the new **`/audit:propose`** command `list`s, `materialize`s (a move, not a
  re-synthesis) or `drop`s them. Status prints a PROPOSALS block, doctor counts them, and the
  validator enforces the `PROP-<n>` vocabulary.
- **Completion records: done now carries evidence.** The journal hook caches a pre-image at
  PreToolUse and writes field-level diffs (`P2.3: status in_progress->done, completedAt set`)
  where a row used to say only that a tool wrote a path; a task completing, a commit landing and
  a phase signing off each leave a chained `task.complete` / `task.commit` / `phase.signoff` row;
  `verify()` anchors committed journal bytes to git history, so rewriting the file with freshly
  recomputed hashes is a FINDING that costs an attacker the git history too; and doctor's new
  `check_completions` cross-checks every done task in scope against its record, its commit SHA —
  the first place a `task.commit` is ever tested against `git rev-parse` — and the ledger. A
  watermark rule keeps every manifest that predates the feature green.
- **`/audit:task move <taskId> --to <phaseId>`** — the sanctioned path for renumbering a task
  into another phase: id re-allocation in the target phase, every `blockedBy`/`dependsOn`/
  `fileIndex`/bug reference rewritten across shards, `movedFrom` on the task, and a chained
  `task.move` row. Historical ledger rows keep the old id on purpose — history is not rewritten;
  `movedFrom` is the join.
- **`journal.strictManifestState: "ask"`** — an opt-in confirmation when an edit changes a task's
  or phase's state fields (`status`, `completedAt`, `commit`, `attempts`). Deliberately no
  `deny`: the orchestrator finishes tasks through the same tools the guard watches.
- **The calendar is a first-class dimension.** `--by month` groups spend by calendar month
  (`byMonth` in `--json`), and one function — `monthly_activity` — computes the 12-month view of
  tokens beside plan progress (tasks by `completedAt`, bugs by `reportedAt`, fixes by the month
  their linked task completed, phases by `mergedAt`) that three surfaces render and none may
  reimplement: a MONTHLY table in the CLI, a Month-by-month table in the report, and a clickable
  Monthly card in the panel whose plan half stays project-wide and says so. All three wait for a
  second calendar month, because a one-month table restates the totals. The panel chart's 28-day
  rung became true calendar months, with a forced day/week/month bin control and a last-12-months
  preset.
- **Author views that claim only what the join supports.** Tasks record no author, so the
  report's new author chips scope the Usage section's per-author views and nothing else — the
  page says so, and the tiles and trend above stay project-wide. The panel, where the author
  filter already is the drill-down, adds a person header when one is selected: all-time share of
  spend, models, phases and tasks touched with a status split, active range.
- **Areas reach every surface through one read-time join.** A row's `phaseId` meets its phase's
  tags at read time (`phase_tags` + `aggregate_area`), so re-tagging a phase re-attributes its
  whole ledger history on the next read, with no backfill — area is a property of the plan, not
  of the moment the tokens were spent. `/audit:status` prints the BY AREA block it had always
  computed but only ever shipped in `--json`; `/audit:usage` gains `--area`, a BY AREA table and
  `byArea` in `--json`; the report's dormant `data-area` attribute finally gets its filter (area
  chips, `a=` in the shareable hash); and the panel's Usage tab gains an area select fed by both
  state branches. Two edges stated wherever they apply: a phase tagged with several areas counts
  under each of its tags, so area rows can sum past the total; and `untagged` is a real bucket —
  untagged phases, unknown phases, and rows that never carried a phase.

### Changed
- **Doctor grades a switched-off journal honestly.** `journal.enabled: false` beside existing
  journal rows is now a WARNING — *was running and has been turned off* — instead of OK, and the
  flip itself is recorded as a last-will row evaluated against the pre-image config, closing the
  hole where disabling the journal was the one config edit the journal never saw. Never a
  FINDING: nothing overrides the user's own switch. The one intentionally changed pin in the
  integrity work.
- **The report's small multiples render every author's cell**, everything past the top eight
  `hidden` until an author chip reveals it. The series was always computed for all authors; only
  the render was cutting to top-N, and a filter over cells that do not exist would have been a
  filter that lies.
- **The worked example now carries area tags.** `acme-store`'s phases are tagged from their own
  file paths — auth hardening under `auth`, input validation under `storefront` + `checkout` (a
  real multi-tag phase), the performance pass under `storefront`, the bugfix batch left untagged
  on purpose — with a `meta.areas` registry describing each. The live demo now shows the area
  chips, and CI's interactive check exercises the real area-filter path on every push instead of
  skipping it for want of a tag.

## [0.32.1] - 2026-08-11

**Three faults, and in every one the check that should have caught it was already running.** A
gate that reddened once a month was racing its own fixture. A tooltip took a phone's page 103px
sideways past a sweep that measures exactly that page — and could not see it, because the thing
overflowing has no element to name. And the rule "hooks import nothing from scripts" was written
in three places, one of which was an allow-list holding the single import that broke it. Nothing
here is a new feature; the theme is that a passing check is not the same as a covered one.

### Fixed
- **The ⓘ tooltip had no right answer on a phone, and it was placed by an event that need not
  fire.** Placement lived in a `mouseenter` handler, and a pointer can come to rest on a hint
  without one — scroll the page under a stationary mouse and Chromium updates `:hover` silently,
  and the panel's 5s poll re-renders the form underneath it the same way. Measured on Settings at
  390px: a hint whose placement had simply never run opens left-anchored and takes the **document
  103px sideways**. The deeper half is that fixing the timing alone would not have been enough —
  the old answer chose between two anchors, and on a phone that choice has no correct answer for
  **20 of Settings' 27 controls**: left-anchored the bubble runs past the right edge, flipped it
  starts at **x=-117**, off screen, where nothing scrolls and nothing can be read. The bubble is
  now clamped into the viewport — the hint's own position where that fits, the nearest edge where
  it does not — and placement is driven by the document changing (a `MutationObserver`, resize and
  scroll) rather than by a pointer being seen to arrive. A third defect surfaced while measuring
  the fix: `*{box-sizing:border-box}` does not reach a pseudo-element, so a 17rem bubble painted
  290px for a number that said 272, and the old flip threshold had been wrong by that same 18px in
  the same direction as the bug it existed to prevent.
- **The plan gate now reads a sharded manifest through the launcher, proven rather than assumed.**
  `hooks/_config.py` loaded `scripts/_manifest_io` by inserting `scripts/` at the front of
  `sys.path` — a process-wide change to import resolution, made in a hook that runs on every tool
  call, to load one module. It now loads by path like every other scripts/-owned feature the hooks
  reach for. The behaviour that depends on it had no end-to-end coverage: the CI wiring proof drove
  its tiers on a single-file manifest, the one layout that needs nothing from `scripts/` to read,
  while a sharded index carries phase stubs with **no status** — so a hook that failed to load the
  module would fall back, see no phase running, and go **silent on a project whose gate should be
  denying**. That case is now driven end to end.
- **The panel's own composition check was racing its fixture, not failing under load.** It
  installed a lock fixture by assigning the panel's polled `RUNSTATUS` global, which the 5s poll
  rewrites from `/api/runstatus`; a poll landing in the gap put the real answer back and the check
  read `null`. Nothing in the product was wrong. The fixture is served from the endpoint now, so
  every later poll re-serves it, and a build lint reads the names the poll assigns out of
  `panel.js` and fails if a check writes any of them into the page.

### Changed
- **`hooks/` statically imports nothing from `scripts/`, with no allow-list.** The rule was
  already the stated design and already machine-checked; the checker carried one documented
  exception, which was the only thing standing between the rule and being true. The exception is
  gone with the import, and a new drift lint fails the build on any document that states the rule
  and then carves an allowance out of it — the build guide had been doing exactly that.



**The code gets the treatment the product sells.** This plugin's whole pitch is enforcement over
persuasion — plan gates, drift lints, mutation-proven selftests — while its own two biggest files
were an 8,286-line and a 4,596-line scroll, its module boundaries lived in prose, and its build
guide described nine files out of twenty-nine. This release refactors the plugin by its own
rules: every move proven byte-identical before being believed, every new boundary enforced by a
lint that was shown red before being trusted, and the suite growing from 1,945 to 2,173 cases
across 40 suites on the way.

### Changed
- **`panel-server.py` 8,286 → 1,843 lines; `render-report.py` 4,596 → 1,611.** The settings
  schema, discovery, read-side state and write path live in four flat `_panel_*` modules; the
  report's fragment builders and the whole usage section (with its markdown twin) in two
  `_report_*` modules — each carrying the selftest cases that pin it, moved with their labels
  intact and their counts audited (nothing dropped; the panel family alone grew 428 → 469).
  Entry-point filenames never changed; every downstream reference still works.
- **The embedded UI is real files now.** 5,340 lines of CSS/JS/HTML moved out of Python
  r-strings into `scripts/ui/panel.{html,css,js}` and `scripts/ui/report.{css,js}`, read at
  import with explicit utf-8 and assembled into the exact same constants — proven by comparing
  the assembled page old-vs-new: 244,588 == 244,588 bytes for the panel, 61,698 and 37,708 for
  the report's CSS and script. The served page is still one self-contained document; only the
  source stopped being a blob. One trap found and dodged: slicing a non-raw literal out of
  source text captures pre-escape bytes, so the report extractor reads the evaluated AST
  constant instead.
- **Four duplication classes became single definitions.** `_loader.py` replaces fourteen
  hand-rolled importlib copies that had grown five different caching policies (fresh-reload
  sites now say `cache=False` instead of implying it); `_manifest_io.atomic_write_json` is the
  one writer, with the collision-free mkstemp semantics and byte-stability proven for both
  `ensure_ascii` shapes; `_help.front_matter` is the one front-matter parser, with the edge
  cases the two old parsers disagreed on decided and locked; `_fmt.py` is the one token/cost
  formatter, proven byte-identical to both prior shapes by 36 goldens frozen from the originals
  before anything moved.

### Added
- **A dev-only lint gate — the runtime stays at zero dependencies.** `pyproject.toml` carries a
  ruff config (E9 + pyflakes, py38 target, deliberately no formatter), CI pins `ruff` and
  `vermin -t=3.8-` as the floor gate, and `_output.py` AST-enforces what version gates cannot
  see: the walrus, `__future__`, `typing` and `dataclasses` bans are build failures now, each
  proven red individually before being believed.
- **The module structure is data with a lint (`_deps.py`).** An eight-layer table over the real
  import graph (83 static edges): a cycle, an upward import, a file without a layer, or a new
  hooks→scripts dependency fails the build by name. Its first run earned its keep — the layer
  sketch was corrected twice by the real graph, and the one genuine pre-existing
  hooks→scripts import (`_config` → `_manifest_io`) is carried as a named exception the
  selftest holds to exactly one.
- **The build guide is complete and stays complete.** A generated module map under a
  byte-for-byte drift lint; every one of the 40 shipped Python files present in the directory
  tree and the file-by-file sections, under an enumeration lint that names a missing file; a
  navigability lint that fails any bare file over 400 lines. The enumeration lint found three
  gaps the migration plan itself had missed, which is the argument for it in one sentence.
- **`.gitattributes`, because the newline a checkout chooses is part of the build.** The ui/
  assets are byte-read inputs; a Windows checkout rewrote them to CRLF and failed two selftest
  pins two files away from the cause. The eol is pinned to LF now, and a guard beside each
  reader names a CRLF asset directly.
- **CONTRIBUTING: an add-a-script checklist and three recorded decisions** — folders under
  `scripts/` declined (revisit at 40+ files), the `usage_ledger.py` split deferred with its
  trigger, and the typing ban standing — each with its reasons written down.

### Fixed
- **The Settings tab no longer scrolls a phone sideways (F8), and the check that missed it now
  looks everywhere.** A checkbox row could never shrink (`flex:0 0 auto`), so one long setting
  name held a 447px floor on a 390px screen and took the whole document with it; the row may
  shrink now and its label wraps. The 390px overflow gate drives every panel tab instead of the
  one the photographer stopped on, names the widest offender, and measures 320px too.
- **`journal_dir` answers in one spelling on every platform.** It joined config-side forward
  slashes onto OS-side separators, and the hooks' delegation check rightly refused to call the
  two spellings equal on Windows. Normalized at the API, proven red-first on POSIX via the
  root-manifest `./` case the same bug produced there.
- **Two checks that were green for the wrong reason now bite.** The report's stacked-segment
  order case matched the stylesheet's variable declarations rather than the markup (re-aimed at
  the real segments, proven red under reversed order), and the sub-cent cost rule was proven
  only in `_fmt`'s own suite — a broken delegation left all 49 consumer cases green. A
  four-tenths-of-a-cent fixture now renders through the real tile, red by name when the
  delegation breaks.
- **The cost bands have one definition.** The panel's JS mirror of `cost_bands()` was kept
  honest by a selftest asserting a *comment* was still present; the band parameters are now a
  single constant injected into the page like every other substituted value, pinned by logic
  from both sides.
- **The capture viewport fits Linux fonts** (the policy view rendered 30px taller on ubuntu
  than on the macOS the viewport was sized against), and the panel's capture gate again proved
  it reads real pages: the one non-reproducible failure it ever produced is now a named race in
  the fault ledger with its reproduction condition recorded.



**"What is this field?" cost a model.** Every explanation the plugin could give you lived in a
document you had to go and find, or in an answer you paid a model to compose — including for
questions the schemas already answer in writing. This release serves the written answers for
free, and makes the paid one a deliberate choice rather than the only one.

### Added
- **`GET /api/help` in the panel — every field, in the schema's own words.** The endpoint returns
  each dotted config and manifest path with its description **extracted from
  `schema/audit-config.schema.json` and `schema/audit-plan.schema.json` at request time**, so what
  the panel says and what your editor validates against cannot drift apart. A description retyped
  into the UI would be a second thing to keep true, which is the bug this repository has already
  shipped once (`exemptGlobs` and `tddReminder.testGlobs`, two lists disagreeing about what a test
  file is). Each field carries its type, enum, and — for config — the default the hooks actually
  fall back to, flattened out of `_config.DEFAULTS` rather than listed again.

- **Four concept pages alongside the fields, each deriving its rule from the code that runs it.**
  The plan gate's tier table is `_config.plan_gate_mode`'s own answers to the hook's own three
  questions; the areas page states `_areas.REVIEW_RULE` — the pinned sentence four documents are
  already linted against — and resolves a worked example through `resolve_review_skill`; the
  policy page is a worked example run through `_policy.resolve`, so each verdict and the basis
  beside it are the guard's words; the journal page's row shape is whatever
  `audit-journal._normalise` produces. Where the product already states something authoritatively
  in prose — the four limits of the capability policy, "tamper-evident, not tamper-proof" — a page
  **names it and cites where it is stated** instead of restating it.

- **`agents/audit-guide.md` — the conversational half, invoked on purpose.** A subagent
  (`Read`/`Grep`/`Glob`, `model: haiku`, `effort: low`) that answers questions about the plugin
  from the plugin's own README, `reference/`, schemas, `commands/*.md` and SECURITY.md, with a
  file-and-line citation per claim and "the documents do not say" when they do not. It is
  **mechanically read-only** — a fact about its tool list, not a promise in its prompt — so it
  hands you the command to run and never reports having run it. `scripts/_help.py` reads its
  frontmatter, so the panel's card cannot advertise a tool the agent does not hold, and the build
  fails if it ever gains one that writes. Being an agent also makes it **required** by the
  capability policy, which is read off the agents directory: a deny-all policy cannot switch off
  the one thing that explains the policy.

- **Deliberately NOT an auto-triggering skill.** A skill fires on what someone types, which would
  quietly bill a model for questions `/api/help` answers for nothing. The zero-token half is the
  default and the paid half is a choice you make.

- **The panel's help drawer — the surface all of that was built for.** Every ⓘ in Settings and on
  the composition levers, plus a **Help** button in the topbar, opens a side sheet carrying the
  field's dotted path, the schema's own sentence *with the file it came from cited under it*, the
  type and allowed values, the default the hooks really fall back to, and the concept page behind
  it. A side sheet rather than a centred dialog because it is read **against** the form: the
  control you asked about stays on screen beside its own explanation. Three decisions are worth
  naming. **Not one word of a concept page is in the UI** — a selftest fails the build if a topic's
  title, summary or any paragraph ever appears in `panel-server.py`, because a sentence copied
  there would render identically and be a second thing to keep true. **No path is resolved in the
  browser**: `usage.pricing.claude-opus-4-1.in` is a path into your document and the help table is
  keyed by shapes, so `GET /api/help?path=…` answers through `_help.entry_for` and echoes back
  which shape resolved it — the same bargain the Policy tab strikes with verdicts, and the reason
  a second matcher cannot drift into disagreeing with the first. And the schema's words and the
  panel's own microcopy are shown **as two labelled voices, never merged**: one describes the key
  your editor validates, the other says what this form does about it (it refuses a regex that will
  not compile; your list replaces the defaults).

- **The ⓘ is now a real button.** It was a `<span tabindex=0>` — not interactive content, so
  inside a `<label>` a click on it also toggled the checkbox it was explaining, and a screen reader
  announced it as text.

- **A shut `<dialog>` is laid out unless you are careful, and this one was not.** The UA sheet
  hides a closed dialog with `dialog:not([open]){display:none}`; an author rule of equal
  specificity beats it, so `dialog.drawer{display:flex}` un-hid the drawer the moment it closed —
  and a shut dialog sits `position:absolute` at its static position, the end of `<body>`. Every
  view carried a dead 100dvh block below the fold once help had been opened once. The only place
  it was ever visible was the full-page Overview screenshot, which grew 900px with the drawer
  printed across the bottom of it; `display` now lives on `[open]`, a check requires a closed
  drawer to measure `0x0`, and the capture tool refuses to take any shot while an undeclared
  dialog is open — the toast rule, for something that does not clear itself after 2.6 seconds.

### Changed
- **`task.skills` gained the schema description it never had**, which is what lets the panel's
  Composition levers be explained from the schema like every Settings control already is. The
  coverage check is mechanical in both directions: a control the panel binds with no schema words
  fails the build, and so does a composition lever whose schema key is renamed.
- **A doc that enumerates the shipped agents is linted against the directory.** Adding this fourth
  agent left "three pinned-tool agents" true nowhere and written in two places; `agent_doc_drift`
  now fails the build on a doc that misses an agent or states a count the directory contradicts.

### Fixed
- **A quoted frontmatter value is unquoted by the one function that knows how.** Both readers of
  the plugin's `---` blocks stripped the quotes and stopped there, so the guide agent's own
  description rendered as *"the plugin''s own README"* — YAML escapes a quote inside a quoted
  scalar by doubling it — on the one surface built to explain the plugin. The same stripper ate
  the apostrophe off an unquoted `'sup`. `_help.unquote_scalar` is now both of them.

### Verification
- **1943 selftest cases across 29 suites** (from 1859 across 28): a new `_help` suite of 59, and
  `panel-server` 401→426. Plus **13 new live checks** in `capture-screenshots.mjs` and a new
  `panel-help` screenshot, every oracle computed from the `/api/help` payload rather than from the
  drawer's own output — a check that compared the drawer with the drawer would be green for a page
  that invented every word — and `check-report-interactive.mjs` on all three shipped reports.
- **60 mutations proven red, each naming its own defect** — a config key documented in the form
  but not the schema, a composition lever with no schema words, the gate table typed out instead
  of asked of `plan_gate_mode`, the areas page restating the rule in its own words, area
  precedence quietly reversed, allow evaluated before deny, audit's own components no longer
  forced allow, a journal row losing a field, a renamed heading breaking a citation, a doc left
  saying "three", a guide handed an edit tool or an expensive model, the guide agent deleted
  outright, the `/api/help` route dropped or made writable, a topic missing from the payload, and
  a payload naming a path on this machine. For the drawer: a concept page retyped into the UI, a
  panel note become the schema's own sentence word for word, the browser growing its own path
  normaliser or truncating a path instead of asking, the ⓘ back to a `<span>`, the default typed
  out instead of read, a description shown with no source under it, a concept table drawn short,
  Back going to the index instead of the field, a card advertising a tool the agent does not
  hold, a card gaining a control that would spend a model, and the frontmatter escape published.
- **Six of those mutations changed a check rather than confirming it.** Deleting the guide agent
  reddened four checks by name and then killed the run with a `TypeError`, because three later
  checks subscripted a card that is legitimately `None` on an install without it — and the same
  trap caught `/api/help?path=`'s own checks, which read `["found"]` off a response whose missing
  key was the thing under test. A traceback exits 1 exactly like an assertion does, so the harness
  requires the expected FAIL line and not merely a non-zero exit (F3, one level down). The other
  three were checks that could not fail: the guide card's tools were asserted against the card's
  whole text, and the agent's own description names its three tools in prose, so a badge reading
  "Read · Edit" still passed; `width:100%` in the drawer's mobile breakpoint was redundant beside
  `min(31rem,100%)`, so deleting it changed nothing and it is gone rather than left looking load-
  bearing; and turning the dialog into a `<div>` reddened the focus check by timing out before it
  ran, and leaving the drawer open to prove the shot guard died on the NEXT tab click instead, because a modal intercepts it — both are mutations going red for the wrong reason, and both had to be re-aimed before the check could be trusted.

---

## [0.30.0] - 2026-08-10

**"Which of these may run here?" had no answer.** A repo could say what its agents must do and
what they must not edit; it could not say which skills, subagents and MCP servers exist for them
at all. Every capability installed on the machine was available in every project — including the
production database server that has no business being reachable from a refactor. The policy block
is the answer, and it is careful to claim only what a tool hook can actually hold.

### Added
- **`policy` in `.claude/audit.config.json` — which skills, subagents and MCP tools may be used
  in this repository**, enforced by a new PreToolUse hook `hooks/guard-capabilities.py`
  (matcher `Skill|Task|Agent|mcp__.*`).

  ```json
  "policy": {
    "onViolation": "deny",
    "agents": {"default": "deny", "allow": ["audit:*", "code-reviewer"]},
    "mcp":    {"deny": ["mcp__prod-db__*"]},
    "skills": {"areas": {"api": {"deny": ["deploy-*"]}}}
  }
  ```

  **Shipped inert**: every kind defaults to `allow` with no rules, which cannot refuse anything,
  and `_policy.is_active` says so — the hook returns on it before it even reads a manifest. A repo
  that writes nothing behaves exactly as it did before this release.

  Resolution, once, in `scripts/_policy.py`: **required** (audit's own commands, skills and
  agents) → **deny** (project-wide, or any area with work in progress) → **allow** (project-wide,
  or any active area) → **default**. Every verdict carries the rule that produced it, because a
  refusal nobody can explain is a refusal they will switch off.

  `areas` rules are scoped to a `meta.areas` tag and in force **only while a phase carrying it has
  work `in_progress`** — a hook sees a tool name, not a directory, so "in this area" can only mean
  "while this area is being worked on". Several active areas **union** their allow lists (the more
  permissive answer, documented) while any one's deny wins.

- **`onViolation`: `deny` | `ask` | `warn`.** `warn` is a `systemMessage`, deliberately **not** a
  `permissionDecision: "allow"` — that value does not mean "carry on", it means "skip the
  permission system", so an advisory written that way would silently grant more than it found.

- **`GET/PUT /api/policy` in the panel.** GET serves the block **and what it resolves to** for
  every discovered skill, agent and MCP server — computed by the same `_policy.resolve` the guard
  calls, because a preview that ran its own matching would eventually disagree with the guard, and
  a denial is the last place a panel should be creative. PUT goes through the one config writer,
  so it locks, validates, echoes its change rows and journals them.

- **The panel's fifth tab, `Policy` — the switchboard that makes the block readable.** Four words
  (`{"default":"deny","allow":["code-*"]}`) decide the fate of every skill on the machine, and
  nobody can hold that cross-product in their head. The tab *is* the cross-product: one row per
  capability the project can actually reach, carrying **the verdict and the basis** the guard
  would give it. The browser never matches a pattern itself — an edited row is marked *unsaved*
  rather than re-judged, and the verdicts are re-read from the server after every save, because
  two matchers eventually disagree and a denial is the one thing a preview must not invent.

  Three consequences worth naming. A per-row switch can only write an **exact name**, so the
  block's globs get a table of their own — in resolution order (deny before allow, project before
  area), each saying what it matches *today* — which is both where a `code-*` is added and the
  reason a wholesale PUT cannot quietly destroy a rule this form never showed. Area columns say
  which areas are **live** and which are **dormant**, since an area rule decides nothing until
  that area has work in progress and decides everything the moment it does. And the state line
  distinguishes *inert*, *turned off*, *enforcing* and **active but never seen to run here** —
  read from the marker `guard-capabilities` leaves, because a page full of denials that cannot
  say whether anything is enforcing them is claiming enforcement nobody has. Audit's own
  components are shown locked with the reason; the four limits from SECURITY.md sit one click
  above the table.

- **`/audit:doctor` reports the policy**: inert or enforcing, any capability the *plan itself*
  references that the policy would refuse (a denied review skill otherwise surfaces at phase
  sign-off, which is the worst possible moment), and whether the guard has **ever actually run
  here** — the honest local evidence for the subagent-inheritance gap below.

### Changed
- **The plugin's own components are not deniable through its own policy.** A rule matching one of
  audit's commands, skills or agents does not take effect, and is now a validator **FINDING**
  rather than a line that quietly does nothing — so the panel and `/audit` preflight both refuse a
  file that claims an enforcement nobody is getting. The claim this makes is *not removable
  quietly*, never "unremovable": removing them means disabling the plugin, which is visible in
  `/plugin` and to the doctor. The required set is **read off the plugin's own directory**
  (`commands/*.md`, `skills/*/`, `agents/*.md`) rather than typed out, so it cannot drift from
  what ships.
- **SECURITY.md states four limits in full**: subagents do not inherit parent hooks on every
  Claude Code version (anthropics/claude-code#43772), so a policy may be advisory inside one; it
  governs the tool, not the knowledge; the user's own switch outranks it; and hooks cannot gate
  hooks. Its fail-mode table also gained the two rows it had been missing — `guard-capabilities`
  and `journal-writes`, which shipped in 0.29.0 without one — and the three counts it prints
  (nine scripts, ten registrations, seven that guard) now agree with the directory.

### Verification
- **1859 selftest cases across 28 suites** (from 1692 across 26): `_policy` 60 new,
  `guard-capabilities` 26 new, `panel-server` 350→401, `audit-doctor` 66→77, `_config` 71→81,
  `validate-config` 54→63. Plus `capture-screenshots.mjs --check` and
  `check-report-interactive.mjs` on all three shipped reports.
- **The switchboard adds 14 live checks**, each measured against an oracle computed from the
  `POLICY` JSON the page was served rather than from the renderer, and **29 more mutations proven
  red** — a row that always reads *Allowed*, a basis that stops being printed, a required
  capability that can be denied, an area column that claims to be live, area rules that vanish
  from the block, an edit that is not registered as unsaved work, verdicts that are not re-read
  after a save, enforcement assumed rather than evidenced, and a policy table that pushes the
  document sideways on a phone. Two of them changed a check rather than confirming it: the
  malformed-block case died with a traceback instead of a named failure, and the pin on "the draft
  is the block as written" asked only whether the string appeared *somewhere* — it appears three
  times, so pointing one of them at the merged block left it green.
- **The `panel-policy` shot is captured against its own project and its own `HOME`.** This tab
  lists every skill, subagent and MCP server the project can reach: taken against a real machine
  the committed PNG would publish whoever captured it's plugin inventory, and the checks would be
  asserting against a set that differs per machine and is empty on CI. That discovery reached no
  further than the fixture is asserted **before** the shutter, for the same reason the demo
  identity is.
- **The wiring is checked end to end through the launcher**, in CI, beside the plan gate's: the
  selftests call `decide()` directly and so prove nothing about the matcher's payload, the stdin
  contract or the emitted JSON. Five payloads — inert, denied, allowed by rule, audit's own, and
  `warn` — go through `py-launch.sh` and are asserted on what comes back.
- **29 mutations proven red, each naming its own defect** — a lost required exemption, allow
  consulted before deny, area rules that ignore which areas are live, an intersection where the
  union is documented, a marker written on the inert path, an unthrottled marker, a refusal that
  stops naming its rule, a doctor that stops noticing the guard never fired, a preview resolved
  without the active areas, and a policy PUT that bypasses the one config writer.
- **Three of those mutations changed a check rather than confirming it.** The case-sensitivity
  case could not fail on this machine at all: `fnmatch.fnmatch` normalises case through
  `os.path.normcase`, which is the identity everywhere except Windows — so the wrong function
  passed on macOS and would have reddened only the Windows leg, i.e. somebody else's build. It is
  now pinned at the call site as well, with the needle assembled at runtime so the check does not
  contain the string it forbids. The `onViolation` fallback existed in two places (the sanitiser
  and the hook), so no single mutation could flip it — the hook's copy is gone, and the case now
  proves it reads the sanitised value. And the doctor's own OK line crashed with a `TypeError`
  under mutation instead of failing an assertion (the F3 trap): a diagnostic that dies computing
  its own output reports the wrong thing twice.
- **The panel's policy fixture creates the capabilities it resolves verdicts for**, project-local,
  instead of trusting `discover()` to find something on the machine. The first version named
  `code-reviewer` because this laptop has one installed — green here, absent on CI, and silently
  vacuous either way.

## [0.29.0] - 2026-08-10

**Who changed the plan?** Nothing could answer that. The panel wrote the manifest, `/audit` wrote
it, a hand edit wrote it, and the only evidence afterwards was `git log` — which says nothing at
all about a manifest nobody committed, and nothing ever about the config, which most repos
gitignore. Two questions had no answer: *who moved this task to done*, and *has anything been
changed behind the pipeline's back*. The audit trail is the answer to both, and it is careful
about which one it can actually settle.

### Added
- **`scripts/audit-journal.py` — an append-only, hash-chained record of every write to the plan
  and the config.** `append(project, entry) -> bool` for the writers, `append | verify | show` on
  the CLI.

  ```
  docs/audit/journal/2026-08.<writerId>.jsonl        # one file per writer per month
  {"v":1,"ts":"2026-08-10T09:12:44Z","actor":{"author":"dev@example.com","via":"panel",…},
   "action":"composition.write","target":"docs/audit/audit-plan.json",
   "summary":"1 change(s): P1.2 model: sonnet -> opus","stateHash":"sha256:…",
   "prev":"<the row before this one>","hash":"<this row>"}
  ```

  `verify` names an **edited** row (it no longer hashes to its own contents), a **deleted** or
  **reordered** one (the chain breaks there), a file **renamed** into another writer's slot (the
  first row's anchor is derived from the file's own base name — without that, a whole file could be
  copied over another writer's and verify perfectly), a **torn tail** from an interrupted write,
  and **out-of-band drift**: a document that moved with no row to explain it. The first three are
  FINDINGS and exit 1; the last two are warnings, because a crash and a `git checkout` are not
  tampering.

  **Tamper-evident, not tamper-proof**, said in every place the feature is described — the module,
  the README, SECURITY.md, the panel's own Settings card — because the limit is real: with no
  secret key, and nowhere on a user's machine to keep one from that same user, a forger who
  rewrites the whole file forward produces a chain that verifies. It is a smoke detector, not a
  vault. A feature that overstated this would be worse than none.

- **`hooks/journal-writes.py` (PostToolUse) records manifest and config writes mechanically.** A
  hook rather than an instruction in the orchestrator prose, and that is the whole design: a model
  that forgets to log a change leaves a gap indistinguishable from one somebody hid, so the record
  cannot be as reliable as compliance. It has **no stdout at all** — a recorder that talks turns
  every manifest edit into a line of transcript nobody asked for — and every failure is silent,
  because a journal that cannot be written must never break the write it was recording.
- **The panel's journal call site, which shipped in v0.28 against a stub, is now real.** A save
  says `Saved · 1 change · logged`, and `GET /api/journal` serves the recent rows **with the
  verdict beside them**: a list with no verdict invites trust, and a verdict with no list is a
  claim about something you cannot see.
- **`/audit:doctor` checks the chain**, delegating to `verify` rather than re-deriving it. A broken
  chain is its only journal FINDING — it is the only one that cannot happen by accident.
- **Config `journal.{enabled, dir}`**, with a control for each in a new **Audit trail** card in the
  panel's Settings tab (the coverage selftest derives its expectations from `validate-config`'s own
  key sets, so a documented key with no control is a build failure). `dir` unset means *beside the
  manifest*, which is what lets one commit carry both the change and the record of it — the
  orchestrator now stages the journal with each task commit and at sign-off.

### Changed
- **The journal is a third protected path.** `guard-edits.py` refuses an edit tool anywhere inside
  it — nothing legitimate writes those files by hand, and an edit there is either the accident this
  catches or the tamper `verify` is built to name. A shell write cannot be refused after the fact,
  so `guard-bash-writes.py` reports it instead, and the check runs **before** the exempt globs:
  the journal lives under `docs/audit/**`, which is exempt from the plan gate on purpose, so a
  check placed after them would have seen nothing at all. That hook now also reports **every**
  class that fired rather than the first — a command that wrote into a locked shard and into the
  journal did two separate things.
- **A boolean in a change row is spelled `true`, not `True`.** `_fmt_change` renders the confirm
  dialog's rows and now the journal's summaries; every value except a plain string goes through
  JSON. Found the moment the journal made it visible: the dialog said `enforce · not set → true`
  and the row beside it said `(unset) -> True`, which is not something the reader — who is holding
  a JSON file — can type. Same reason the areas validator spells its values in JSON.

### Verification
- **1692 selftest cases across 26 suites** (from 1552 across 24): `audit-journal` 51 new,
  `journal-writes` 30 new, `panel-server` 330→350, `_config` 59→71, `guard-edits` 18→25,
  `validate-config` 46→54, `audit-doctor` 59→66, `guard-bash-writes` 16→21. Plus
  `capture-screenshots.mjs --check` and `check-report-interactive.mjs` on all three shipped
  reports.
- **The panel's half is proven end to end in a browser**, not by a string pinned in the HTML: the
  `--check` run saves the config through the real confirm flow, then reads `/api/journal` and
  requires the chain to verify, the newest row to name the setting this check itself just changed,
  the actor to match the identity the topbar is showing, and the toast to have said `· logged`. The
  oracle is what the check DID, never the panel's own rendering of it.
- **35 mutations proven red, each naming its own defect** — 30 in the suites and 5 through the
  browser. Four of them changed a check rather than confirming it. `append()`'s "never raises"
  cases died with a *traceback* instead of a named failure, which exits 1 the same way an assertion
  does and proves nothing (the F3 trap, one level down); they now catch and report. The panel's
  `/api/journal` case passed against a **hardcoded** `ok: true`, so it now requires the verdict to
  count the rows the reader can see. `in_journal` was only ever asked about the default location,
  so a guard reading the wrong directory stayed green in `_config`'s own suite. And the Settings
  coverage check derived its expectations from a container map that could name a key the validator
  has never heard of — with `journal` dropped from `KNOWN_ROOT` it went on agreeing with itself
  about a key the hooks ignore.
- The screenshot harness stopped counting Settings cards with a number written in the check file.
  It was `4`, the audit trail makes it five, and a stale count there does not read as "a group was
  added" — it reads as "the script is not running at all". The expected cards now come from the
  group table Python injects.

## [0.28.0] - 2026-08-10

**A tag becomes a thing.** A phase has carried an `area` tag since v0.16 — free text, one string or
a list, purely a label for grouping. That is enough to *see* a monorepo and not enough to *work* in
one: the tag could not say where its code lives, who reviews it, or which conventions its subagents
should load. `meta.areas` is the other half.

### Added
- **`meta.areas` — the registry a phase's `area` tag can name.**

  ```json
  "areas": {
    "api":    {"root": "services/api", "description": "Django service",
               "reviewSkill": "backend-review", "skills": ["python-conventions"]},
    "mobile": {"root": "apps/mobile",  "description": "Expo app"}
  }
  ```

  Two things resolve against it, and both are stated in exactly one sentence wherever they appear:

  | | Resolution |
  |---|---|
  | Review skill | `phase.reviewSkill ?? meta.areas[tag].reviewSkill ?? meta.reviewSkill` |
  | Executor skills | area `skills` (per tag) then `task.skills`, deduped, **area first** |

  The first level that is **present** answers, and an explicit `null` **is** an answer — setting
  `phase.reviewSkill: null` on one phase of a reviewed project is how you say *not this one*, and
  falling through to the area would ignore it. When a phase carries several tags, **written order
  decides**; that rule is arbitrary, so the validator warns whenever it actually breaks a tie
  between two areas that disagree, naming the winner rather than letting a silent tie-break choose
  a reviewer nobody can explain. (An area saying `null` — *tests sign this off* — disagrees with an
  area naming a reviewer, so it counts; the warning prints its values JSON-spelled, since whoever
  acts on it is editing a JSON file, where `None` is not something they can type.)

  **Registration is optional in both directions and deprecates nothing.** A tag with no entry stays
  legal — v0.16 free-text tagging is the behaviour you get by writing nothing — and an entry no
  phase uses is legal too. A single-app repo writes none of this and behaves identically: the
  validator's unregistered-tag warning fires *only* in a manifest that registers areas at all,
  which is where an unregistered tag is nearly always a typo of a registered one. A typo'd tag
  resolves to no area, so the reviewer and the skills the author expected simply never happen —
  which is the failure this warning exists to make loud.

- **`scripts/_areas.py`** — the registry and the resolution, in one module with its own `--selftest`,
  imported by the validator, the status renderer, the doctor and the panel. It also owns tag
  normalisation, which the panel and `audit-status` had each written for themselves.
- **`/audit:status` shows the effective reviewer, with its basis** — `review: backend-review
  (area api)` under the phase row, beside `area: api, security`. Both facts were computable and
  neither was shown: the terminal, which is the surface a run is actually watched on, could not
  tell you which part of a monorepo a phase belonged to, and a reader had to check three places to
  learn who signs it off. The basis is printed with the answer because a reviewer chosen three
  levels away is otherwise unexplainable — and `backend-review` alone gives no hint which of the
  three files to edit to change it. Nothing is printed when there is nothing to say, so a repo with
  no tags and no reviewer pays nothing for a monorepo feature it does not use.
- **`/audit:doctor` checks the registry against the tree** — an area whose `root` is not a
  directory, and a phase tag with no entry. Both WARNINGS, never findings: areas are informational
  and must not be able to stop a pipeline. Silent when nothing is registered.
- **Panel `GET/PUT /api/areas`** — the registry plus every tag the phases actually use, each marked
  registered or not, with its phases and whether its root exists. `PUT` replaces the registry
  wholesale (a registry is a set; dropping an area has to be as expressible as adding one) and goes
  through the one composition writer, so it takes the lock, validates, echoes its change row and is
  journaled like every other write. `meta` lives on the index, so a registry save touches the index
  and no shard — asserted by byte-comparing an untouched shard, because rewriting one would
  manufacture a merge conflict on a branch nobody is on. **There is no form for it yet**; the panel
  command file says so rather than sending someone looking for a tab that is not there.
- **`/audit:init` detects a workspace** (pnpm/yarn workspaces, turbo, nx, lerna, `go.work`, a Cargo
  workspace, a `.sln`), proposes the areas it found as a multi-select, and tags the phases it
  generates. Capped at 8 with the remainder stated, since a silent cap reads as "that is all of
  them". When nothing matches, the step is skipped entirely and never mentioned — a single-app repo
  must come out exactly as it did before.

### Changed
- **`/audit:status` stopped printing machine spellings.** The phase row, the task table, the bug
  list and the RESUMABLE line all said `in_progress`. The report and the panel have read as English
  since v0.24/v0.25 via `_ui_theme.LABELS`; the terminal now uses the same map. The `[x] [~] [!] [ ]`
  markers are unchanged — they key off the machine value and are the legend `/audit:status`
  documents.

### Fixed
- **A repeated area tag counted its phase twice.** `areas_of` did not de-duplicate, so
  `"area": ["api", "api"]` — or `["api", " api"]`, which no reader can see — made a phase that was
  1-of-1 done read **2/2** in the per-area rollup, a completion figure above 100% on the one number
  a monorepo reader looks at first. Tags are now trimmed and de-duplicated in the single
  implementation both surfaces call.

- **A script could be killed by a character it could not spell.** A pipe on Windows is not UTF-8;
  it is the machine's legacy code page, and Python does not drop an unencodable character, it
  raises. One selftest case name contained a `✓`, so the Windows CI leg died inside `print` with
  the run's real result never computed — and the same fault reaches a user, because manifest text
  is user-supplied: a phase titled with a tick or an emoji would have taken `/audit:status` down
  with a traceback the moment anyone piped or tee'd it. **`scripts/_output.py`** installs the fix
  at every entry point under `scripts/`: UTF-8 first, `errors="replace"` second, so a capable
  consumer gets the real character and an incapable one gets `?` instead of a crash. Adoption is
  linted, not remembered — `entries_missing_guard()` parses the directory with `ast` and names any
  `__main__` block that does not install the guard *before it prints*, so a new script that forgets
  fails in a suite CI already runs. It reasons about what executes rather than where text sits: a
  `print` inside a `def` is a plan to print, and a textual check would have flagged all fifteen
  real scripts for code that cannot run first. `hooks/` stays importless on purpose — its product
  output is `ensure_ascii` JSON — and is covered instead by a second CI pass that runs every suite
  under `PYTHONIOENCODING=cp1252`, which reproduces the Windows-only failure on every OS.

### Verification
- **1552 selftest cases across 24 suites** (from 1429 across 22): `_areas` 55 new, `_output` 14 new,
  `validate-manifest` 47→56, `audit-status` 106→120, `audit-doctor` 52→59, `panel-server` 306→330.
  Plus `capture-screenshots.mjs --check`, `check-report-interactive.mjs` on all three shipped
  reports, the schema exercised with `ajv` over a registry it must accept and one it must reject,
  and the doctor over this repo and the example.
- **The encoding guard is proven by reproduction, not by reasoning.** `_output`'s selftest runs the
  same one-line program twice under `PYTHONIOENCODING=cp1252`, differing only in whether the guard
  is installed: unguarded it must exit non-zero *with a `UnicodeEncodeError`* and print nothing at
  all — the whole line lost, not just the glyph — and guarded it must exit 0 and still say
  everything. A third run under UTF-8 asserts the real character survives, so `replace` stays the
  floor rather than the behaviour. The adoption lint was watched failing for all fifteen scripts
  before any of them were changed.
- **24 mutations proven red**, each naming its own defect — including the two that made the
  difference between a test and a decoration. The written-order case had **two** tags but only one
  declaring area, so reversing the resolution order left it green: precedence was never tested until
  a second declaring area was added. And `ar1` asserted "no finding **and** no unknown-key warning"
  in its label while checking only the findings, so dropping `areas` from `KNOWN_META` — which makes
  every registry in the world warn as a typo — passed. A third mutation went red with a `KeyError`
  rather than a named failure, which exits 1 the same way an assertion does; the check now reads its
  fixture with `.get` so a broken endpoint is reported by the check that noticed it.
- **The prose is linted, not remembered.** The resolution is executed by `_areas.py` and *obeyed* by
  a model reading `orchestrator.md`, `manifest-conventions.md`, `review.md` and the README. Two
  statements of one rule is the drift this repository has already shipped once (`exemptGlobs` and
  `tddReminder.testGlobs` disagreeing about what a test file is), and prose drift is worse than code
  drift because nothing runs it. `_areas.rule_drift()` reads those four files and fails the build if
  any states the rule differently — including the pre-v0.28 two-level wording surviving in one of
  them, which is precisely how this would rot.

## [0.27.0] - 2026-08-08

**The lock stops being advice.** v0.26.0 made it *correct* — it can tell a live holder from an
abandoned one instead of guessing from a clock. This makes it *binding*: a session that ignores
a refusal no longer gets to write anyway.

### Added
- **The plan gate refuses a manifest write held by another live session.** `require-plan.py`
  now checks the concurrency lock before allowing a write to `manifestPath` or a phase shard.
  This is the plugin's **first denial keyed on session identity**, so the scope is narrow and
  every uncertainty resolves to *allow*:

  | Situation | Verdict |
  |---|---|
  | No lock file for that path | allow — taking a lock is honoured, not required |
  | Lock has no `sessionId` | allow — an unattributable lock must never be able to deny |
  | The lock is this session's | allow |
  | Another session, pid **alive** on this host | **deny** |
  | Another session, pid **gone** | allow, with a PostToolUse notice |
  | No git, unreadable lock, module missing | allow |

  The hazard it closes is specific: two live sessions writing one shard **in one working tree**
  produce no git conflict, because git never sees two versions. The loser's bookkeeping silently
  overwrites the winner's, and neither ever learns. An *abandoned* lock deliberately does not
  deny — nobody is writing against you, so blocking would add friction after a crash and protect
  nothing.

  The refusal names the holder, what they are doing, the basis for calling them alive, and the
  one command that resolves it. Ordinary source files are untouched by this and remain entirely
  the plan gate's business.

  **"This session" turned out to have more than one name.** The lock is taken from Bash, which
  reads `$CLAUDE_CODE_SESSION_ID`; the decision is made in a hook, which is handed `session_id`
  in its payload. Measured in a live session those are *different values*
  (`ad510b54…` vs `f6cea720…`), so the first cut of this would have locked under one identity
  and then refused the write under another — the gate denying the orchestrator its own
  bookkeeping, which is the exact bug class the previous release fixed twice. Selftests could
  not have caught it: they pass explicit ids to both sides. A hook subprocess inherits the
  parent environment, so it now compares against the payload id, `$CLAUDE_CODE_SESSION_ID` and
  `$CLAUDE_PID`, and any match is its own lock.

### Changed
- **`guard-bash-writes` reports a shell write onto a locked manifest.** A `sed -i` on a shard
  cannot be caught before it lands, so the deny above does not apply — and it was invisible
  twice over, since `manifestPath` was skipped outright and `.json` is not a source extension.
  It is now surfaced after the fact, worded as what already happened, which is all a PostToolUse
  hook can honestly say. Keeps this inside the already-documented bypass class 1 rather than
  opening a new one.

### Fixed
- **Token attribution had the same identity split, silently.** `phase.claim.sessionId` is
  written by the orchestrator from Bash (`$CLAUDE_CODE_SESSION_ID`); `meter-usage` matched it
  against the id in its own hook payload. Those are different values, so the comparison could
  only ever fail — and it fails quietly, as orchestrator spend that stays `unattributed`
  instead of landing on the phase that claimed the session. Found while fixing the same
  assumption in the lock, not by hitting it: no `phase.claim` has ever been written in this
  repo, and all 148 ledger rows here are `unattributed` for the unrelated reason that these
  sessions were not phase runs. The reader now accepts either name; every ledger row still
  carries the payload id, so the ledger's shape is unchanged. The orchestrator's instruction
  now says *which* id to write, instead of leaving it to be inferred.
- **A selftest that only passed on a day someone edited the file.** `audit-lock.py`'s j6 used
  `__file__` as a stand-in for "a file with a recent mtime", so it asserted the source file had
  been touched in the last hour. It went red the first time the full suite ran against an
  unmodified checkout. Replaced with a temp file whose mtime is set explicitly, plus the case
  that actually matters and is clock-independent: a lock whose file is *gone* reads live, never
  seizable.

### Documentation
- **`SECURITY.md`** gains a section for the one denial that is not about the plan, with the
  full situation/verdict table — anyone reasoning about this plugin's guarantees now has the
  condition rather than the headline.
- **`docs/design/audit-concurrency-report.md`** closes the enforcement gap it recorded in
  v0.26.0, with the measured cost (0.14 ms on an ordinary edit, since the check does not fire;
  19 ms on a manifest write, 11 ms of it `git rev-parse`) and the reason it was not optimised.
  What remains open is stated: that you take a lock at all is still not enforced.

## [0.26.0] - 2026-08-07

**Three rules that were right for the repo that wrote them.** A test-file exemption that knew
only the JavaScript spelling. A manifest exemption that matched one exact path while the
sharded layout writes several. And a lock that judged its holder by a clock because nothing
could ask the holder directly. Each was correct on this repository and wrong on a consumer's,
which is the failure mode dogfooding cannot see — you have to run the thing somewhere else.

### Fixed
- **The plan gate denied the orchestrator its own phase shards.** `require-plan.py` exempted
  the manifest by exact equality with `manifestPath`, but the sharded layout writes
  `<manifest dir>/phases/<phaseId>.json` on every bookkeeping step — task status, attempts,
  the commit SHA, the outcome. At the default path it worked by accident: `docs/audit/**` is
  an exempt glob and swallows the shards. At a custom path there is no such glob, and the
  ordering makes it worse than a nuisance — phase entry writes the shard while the gate is
  still at *warn*, then sets `status: in_progress`, which is exactly what flips the gate to
  *deny*. The run died one step into itself, on the layout `/audit:migrate` produces, and the
  refusal named the orchestrator's own manifest as an unplanned edit. Scoped to
  `<dir>/phases/*.json`, deliberately not to the manifest's directory: a manifest at the repo
  root would make that directory `.` and hand every file in the repo a permanent bypass.
- **The test-file exemption knew only the JavaScript spelling.** `exemptGlobs` listed
  `**/*.spec.*` and `**/*.test.*` and nothing else, so `test_cart.py` — what unittest and
  pytest discover by default — and `cart_test.go`, which the Go toolchain requires, were
  denied by the plan gate. On those stacks the exemption did the opposite of its purpose:
  red-first TDD begins by writing a failing test, and a gate that blocks that blocks the
  discipline. The same `_config.py` already listed those patterns under
  `tddReminder.testGlobs` — two lists in one file disagreeing about what a test file is. Now
  covers `**/*_test.*`, `**/*_spec.*` and `**/test_*.*` as well. This is a **wider** bypass
  by design; pin `exemptGlobs` in `.claude/audit.config.json` for the narrow set.
- **The concurrency lock decides by whether the holder is alive, not by how old the lock is.**
  See below.

### Added
- **`scripts/audit-lock.py`** — the concurrency lock as code. It was previously taken, judged
  and released entirely by the orchestrator's prose; no script acquired it, and all three code
  references only read it. A convention nobody can execute is not a lock. Now `acquire` /
  `release` / `status`, with exit codes as the protocol: **0** acquired, **3** held by a live
  run (stop), **4** the holder is gone (confirm, then `--takeover`).

  The 60-minute staleness rule was a proxy for "is the holder still alive", and it was wrong in
  both directions. A healthy 90-minute phase run read as crashed — and the protocol *itself*
  says human-confirmation pauses keep the lock, of which a phase run has at least three. A run
  that crashed after ten minutes held its lock for the remaining fifty. Measured what a
  takeover actually does: the winner overwrites the loser's claim with no error and no
  conflict, the loser's next write is accepted, and the loser then **deletes the winner's
  lock** on its way out. Neither ever learns.

  The verdict is now the holder's pid on this host, at any age; the age rule remains only where
  liveness is unknowable (no pid recorded, or a lock from another machine). Same-host is the
  right jurisdiction rather than a compromise — this lock lives in the shared git dir, so it
  only ever coordinated worktrees and clones of one machine, and `phase.claim` plus the shard
  merge conflict cover the rest. Every uncertainty resolves to *live*: a false "dead" is two
  writers and a corrupted shard; a false "alive" is a refusal cleared by deleting one file.

  Also: acquire is `O_CREAT|O_EXCL`, closing the window in the prose's check-then-write; and
  **release refuses when the lock is no longer yours**, which is how a taken-over session finds
  out. Liveness is probed through kernel32 on Windows — CPython implements `os.kill` there as
  OpenProcess + TerminateProcess, so `os.kill(pid, 0)` would silently kill the process it was
  asked about, and CI runs `windows-latest`.

### Changed
- **`/audit:doctor` stops calling healthy runs stale.** It had its own copy of the 60-minute
  rule, so it told the human a working 90-minute phase run had crashed — the diagnostic
  manufacturing the very takeover that loses work. It now reports the lock script's verdict,
  and prints the basis for it.
- **The panel distinguishes a live run from an abandoned lock.** `● running · <host>` was
  shown for any lock file, which is a claim about a process the panel had never checked. An
  abandoned lock now reads `○ lock, no live run` in the warning colour, with the basis in the
  tooltip.
- **The usage backfill lock records its pid.** A backfill that crashed used to keep the next
  one out for the rest of the hour, and the lock file named nobody — so "delete it if that is
  stale" was advice the human had no way to act on.

### Documentation
- **`docs/design/audit-concurrency-report.md`** closes C1 and re-rates it. The report had the
  false-stale direction at likelihood *Low* and did not have the false-fresh direction at all;
  both are now recorded with the measurement behind them. The report's own B2 retraction from
  v0.25.0 stands. What remains open is stated plainly: the write path still does not verify
  that the writer holds the lock, so a session that ignores an exit 3 is stopped by nothing —
  a separate decision, since it would be the plugin's first denial based on session identity.

## [0.25.0] - 2026-08-07

**Three things that were half-true.** A feature the TODO said was missing and was in fact
built but not live. A filter that was fast at the scale we test and slow at the scale we
claim. And a product whose whole thesis is a refusal, with no artifact anywhere showing a
refusal happening.

None of them were visible from inside. Each needed something measured, recorded or run
rather than reasoned about.

### Added
- **The panel's run badges are live.** `● running · <host>` and `◷ claimed · <session>`
  already existed and were already correct — what was missing was the word the TODO used:
  *live*. State was fetched once at page load, so a colleague taking a phase lock in
  another worktree appeared only if you happened to reload, which is exactly the situation
  the badges exist for. `/api/runstatus` polls every 5s.
  - **It is deliberately not `/api/state` on a timer.** That is correctness, not economy:
    full state re-renders the guards form and would discard whatever the human had
    half-typed into it. The narrow endpoint returns the lock dir and the phases' claims,
    and the client repaints Overview alone — the one view with no inputs.
  - Identical payloads do not repaint; polling stops while the tab is hidden and catches up
    on return; a failed poll is swallowed, because a panel that dies over one request is
    worse than a badge thirty seconds old.
- **A recording of the gate refusing an edit** — `docs/screenshots/demo-gate.gif`, and
  `tools/capture-demo-gif.py` that produces it. Every artifact this repo ships shows the
  product at rest; a refusal is an event, and a still frame of a denied edit is
  indistinguishable from a still frame of an allowed one.
  - **Nothing in it is typed by hand.** `audit-status.py` renders the plan and
    `require-plan.py` is fed the same `PreToolUse` payload Claude Code sends it — its
    stdout is the refusal on screen, down to `change magnitude 96 (> 80)` and the exempt
    globs. Both outcomes are real: the edit a task covers produces no output at all,
    because that is what an allow looks like from outside.
  - **CI asserts the behaviour, not the bytes.** Nothing can tell that a committed GIF has
    gone stale — it is pixels. `--check` runs the whole capture and fails if the in-plan
    edit is denied, the out-of-plan edit is allowed, or the refusal stops naming the file
    or the way out. It writes no file and needs no font, so it runs anywhere.

### Changed
- **The phases table stopped re-querying the DOM once per phase.** Measured first, at
  10/50/100/200 phases. Python was never the problem (0.38s and 2.4MB for 4000 tasks, linear
  at ~0.62 KB/task) and neither was load (249ms). The cost was in the one thing you do
  continuously: `refresh()` looped over phases and called `querySelectorAll` inside that
  loop — at 200 phases, 200 selector queries over 4200 rows, roughly 840,000 node visits,
  again on the next keystroke. Row text was re-lowercased every pass, work with a constant
  answer. The index is built once, the text cached, and typing debounced at 90ms; Enter and
  Escape bypass the debounce because they are decisions rather than typing.

      5-key typing burst, main thread blocked   333ms  ->    0ms
      one filter pass                           117ms  ->    9ms
      sort, collapsed                           708ms  ->   51ms
      expand all (JS)                          42-47ms ->    2ms

  **Expand-all's total time did not move**, and that is the honest result: repeated four
  times per build it is 196–272ms before and 203–242ms after, because what remains is the
  browser laying out 4000 rows that just became visible. An early isolated reading looked
  like a 2.5× regression and was one cheap first paint, not a difference between builds.
  `content-visibility:auto` was measured and rejected — 433ms and 228ms for the same
  operation, no clear win, and it perturbs column widths, find-in-page and printing in a
  report whose two most-used controls are Ctrl+F and Save as PDF.
- **`remind-tdd`'s throttle is described as per-session**, which is what it has always been:
  state is loaded per `session_id`, so concurrent sessions throttle independently. Two lines
  called it "global" and contradicted the header docstring.

### Decisions recorded
- **The plugin keeps the name `audit`**, decided before submission because the catalog pins
  an approved plugin to a commit SHA and the name becomes a public install id. Measured:
  2287 plugins, `audit` not taken, `displayName` used by 2 of 2287 and never differing from
  `name` — so there is no separate display lever. Kept because the prefix is typed daily
  while the name is read once, because `quality-gates` (the thesis) and `audit` (the job)
  are already the right two levels, and because the names that would cut through 2287
  entries buy memorability with precision. Its revisit trigger is observable — someone
  reporting they could not find it, or an actual collision — rather than aesthetic.
- **Submitted to the community marketplace** on 2026-08-07, awaiting screening and review.
  Recorded as submitted rather than done: the action is finished, the outcome is not.

### Validation
- **1022 cases across 20 suites** (from 1011). The scale cases pin the shape rather than the
  timings, which are machine-dependent: no DOM query inside the refresh loop, the index
  built once, text cached, sorting copying the index before ordering it, the debounce, and
  Enter/Escape bypassing it. The hot path was re-verified functionally at 200 phases after
  the rewrite — filtering narrows, Escape clears without waiting, sorting reorders in both
  directions with every task preserved and none leaking into a neighbour.

### Compatibility
No schema change, no command renamed, no flag or exit code altered. The panel gains one
read-only endpoint. The report's markup and rendering are unchanged — only the script that
filters it is faster.

## [0.24.0] - 2026-08-07

**The report stops being a table and starts being an answer.** For a product whose whole
thesis is *gates*, nothing in the report expressed one. It opened with a title, a metadata
line and a progress bar; the readiness graph that decides what you can work on next was in
the manifest and drawn nowhere; and the most actionable string on the page — the one task
you can start right now — sat at the bottom in small monospace with no affordance.

Nothing here changes what the plugin does. It changes what it says first.

### Added
- **The verdict leads.** The hero is the same verdict `audit-status.py --gate` produces,
  with the conditions that decided it printed underneath — `Checks manifest validity,
  high-severity bugs, blocked tasks. Spend is deliberately not one of them.` A hero that
  scored the plan by a private rule would be a second opinion nobody asked for; this one is
  reproducible with one command.
- **The gate rail.** A continuous spine down the phase list with one gate per phase: a
  crossbar with a gap where work can pass, solid where something holds it shut, and the rail
  **dimmed below a closed gate**. `blockedBy` has been in the manifest since v0.1.0 and had
  never been drawn — a reader could see that a phase was pending but not that another phase
  was the reason. A held phase names what holds it and links there. A signed-off one carries
  a stamp with the last commit recorded inside it, labelled as that rather than as a
  signature the manifest does not record.
- **`Next → /audit:run P2.4`, copyable**, in the hero. Reading an id off a screen and
  retyping it is a transcription error waiting to happen. The clipboard API is unavailable
  on `file://` in some browsers — exactly where this report is most often opened — so the
  fallback selects the text rather than leaving a button that does nothing.
- **An app shell: navigation at the side, actions on top.** A 70rem centred column wasted
  half a laptop and gave a long document no map. The split follows what a control acts on:
  Save-as-PDF, the markdown twin and the theme act on the document and stay in the top bar;
  search, the status chips and expand-all act on the phases table and now sit on it, where
  they were previously following the reader through the usage charts doing nothing.
  - The side nav is **not a menu of five links** — a top bar carries that fine. It is a
    position indicator for a document you scroll for a long time, so it has scroll-spy.
  - It is rendered **server-side**, from the same list the anchors are written from. Built
    by scanning headings in JS it would have been shorter and would have left every PDF, and
    every reader with scripting off, with no contents list.
  - One information architecture, two presentations: under 72rem the same items become a
    horizontal strip. Above 78rem the verdict and summary pair, verdict taking the larger
    share. On paper the shell disappears entirely.
- **The panel gets the same shell**, with the difference that matters: its four sections are
  exclusive views, not anchors, so it has real navigation — `aria-current` and a scroll
  reset — and no scroll-spy. Deliberately not collapsible to an icon rail: that pattern
  stops a long nav competing for width, and with four items it would add a control, a
  persisted preference and four hand-drawn icons to save 230px on screens that have it.

### Changed
- **The phases table renders the columns the plan actually fills.** §7 asked to collapse to
  four always-visible columns, on the reading that six of nine were blank. Measured across
  three real manifests first, and that describes the phase rows, which span the table by
  design. For task rows `model` and `risk` are 100% filled everywhere, `outcome` 35–100%,
  and `commit`/`done` track completion — an unfinished task has no commit, which is the
  column working. Only `ADO` is consistently empty (0%, 0%, 10%), because it exists for
  repos that run the Azure DevOps sync. A fixed cut would have discarded columns that are
  full for everyone to lose one that is empty for most, so: a fresh plan renders **3**
  columns, this repo and the scale demo **8**, the shipped example **9**.
- **Panel settings are named by what they do**, with the JSON key beside them.
  `h2{text-transform:uppercase}` was not merely shouting `GUARDEDITS.TOKENVARS` — config
  keys are case-sensitive, so the uppercased string could not be pasted back into the file.
  "Secrets never written to logs" cannot be typed into JSON; `guardEdits.tokenVars` tells
  you nothing about what it does. Both audiences are real and they want different strings.
- **The project path in the panel header is middle-elided on one line**, full path in the
  tooltip. `word-break:break-all` wrapped it across two rows and broke at an arbitrary
  character, so neither the root nor the project name stayed readable.
- **Typography has a point of view.** The display voice is mono, uppercase and tight — the
  stamp on an inspection record, not a marketing headline — and mono stopped being spent on
  metadata chrome.

### Fixed
- **Phase prose no longer lives at the table's scroll width.** A `desiredOutcome` was being
  laid out 683px wide inside a 34rem-min table under `overflow-x` on a 390px screen, so
  reading one line meant scrolling sideways and back, per line. It wraps inside the viewport
  now: text wraps to the reader, data tables scroll.
- **The panel scrolled sideways by 34px before anyone touched it.** The 17rem hint bubble is
  anchored left and overflows for any hint in the right half — and an absolutely-positioned
  box counts toward scrollable overflow *while hidden*, so `visibility:hidden` was not
  enough. `display:none` is, at the cost of a fade, and it flips to the right edge when
  shown, measured from that hint's own position.
- **The composition table overflowed by 96px**, because `.comptblwrap` only scrolled under
  48rem — the page had been a 64rem column the table happened to fit. Both guards were tied
  to the viewport rather than to the thing overflowing.
- All twelve README screenshots recaptured. Every one showed the pre-shell layout, which is
  the one drift a redesign cannot leave behind: they are what people see before installing.

### Validation
- **1011 cases across 20 suites** (from 968). Verified by measurement at 1920/1440/1150/
  1100/1000/390 and on all four panel views: no sideways scroll anywhere, prose capped at a
  measure, tables scrolling in their own boxes. A case pins that the header, both colspans
  and the task cells agree on the column count — a table that disagrees with itself skews
  every row — and that every nav link points at a section that exists.

### Compatibility
No schema change, no command renamed, no flag or exit code altered, and no manifest renders
differently except in layout. The `--json` rollup is untouched. A report generated by 0.23.0
and one generated by 0.24.0 describe the same plan; only the second one answers the question
first.

## [0.23.0] - 2026-08-07

**A principle you apply where you remember to is one you are persuading yourself of.**
Every release note here has said some version of the same thing: a claim carries the basis
that makes it true, or it does not get made. The routing advisory stays silent without
evidence. The projection is a range, suppressed below a sample gate. The cache section
refuses to state a dollar saving it would have to invent.

Meanwhile every dollar figure this plugin printed said nothing about the rate table it was
priced from — on five surfaces, for five releases. The HTML report named it only once the
rates were more than ninety days stale, while the Markdown twin named it every time. One
report, two answers to *on what basis*, and the more public half gave the worse one.

Nobody noticed because the case guarding it read `"2026-08-06" in html`, and the report
stamps `generated <today>`. On the day it was written its own timestamp satisfied the
assertion. It asserted nothing for four releases and failed for the first time when the
clock rolled over — which is the only reason any of this was found.

### Fixed
- **A setting that existed for one purpose and did not work.** `audit-usage.py` resolved
  `docs/audit/audit-plan.json` and nothing else, so a project keeping its manifest anywhere
  else loaded **no manifest** and then read every project value off `{}` —
  **`meta.usage.showCost` included**. A repo that had set `showCost: false`, asking for
  dollars to stay off the screen, got them printed anyway. Resolution is now
  `<argument> > config manifestPath > docs/audit/audit-plan.json`, taking the first that
  exists, falling back rather than raising on a malformed config. `/audit:panel` was taught
  to read that key long ago; `/audit:usage` never was — and the shipped example is exactly
  such a project, its own config comment warning what happens without it.
- **All five surfaces that render a cost now name the rate table behind it**: the HTML
  report, its Markdown twin, `/audit:usage`, `/audit:status` and the panel's Usage tab.
  They print `rates as of <date>`, or `rates undated (set usage.pricingAsOf)`.
  - **`/audit:status` matters most.** Its budget lines are what the preflight check reads
    before spawning the next executor, and a number that can halt a phase should say what
    priced it.
  - **There is deliberately no fallback to the default table's date.** The default carries
    one, so a fallback would nearly always render something plausible that the project never
    chose. Plausible is the argument against it. The ledger stores `costUSD` priced at write
    time and no rate vintage, so a manifest that declares nothing genuinely leaves the
    report not knowing.
  - **The panel needed a different fix for the same reason.** `usage_cfg()` merges
    `DEFAULTS`, so its `pricingAsOf` is set even for a project that never chose one. The
    server now reports `pricingAsOfDeclared` from the **raw** config as a separate fact, so
    the client cannot mistake a default for a declaration.
  - All five stay silent under `showCost: false` and when there is no spend to price.
- **The demo fixture, not the renderer.** `gen-demo-manifest.py` now declares a usage block
  like the example does. Without it the scale demo was an honest report of a badly-formed
  manifest, published on the page whose whole job is to show a well-formed one.

### Changed
- **`meter-usage.py`'s session-end line is deliberately exempt**, and that is now a rule
  rather than an oversight: **consulted surfaces carry the basis, pushed ones carry the
  minimum**. You open a report and run a command; a hook line arrives uninvited and already
  hedged to `~$2.40`. Growing it is how it becomes the message people learn to skip — the
  same reasoning that keeps that hook de-duplicated and advisory.
- **`CONTRIBUTING.md` carries the rule as a hard rule**, with the three parts that are not
  obvious until you have got them wrong: never fall back to a default to fill a missing
  basis; a basis with no claim is noise (the first version of this fix shipped exactly that
  bug, and an existing case caught it); and the consulted/pushed distinction above.
- **The roadmap's T2.12 premise was wrong and is corrected.** `claude-plugins-official` is
  curated at Anthropic's discretion — there is no application process and the submission
  form does not add plugins to it. The form feeds `claude-plugins-community`, which is the
  achievable target. The auto-propagation claim survives in a sharper form: approved plugins
  are pinned to a commit SHA and CI bumps the pin as commits land, with the catalog syncing
  nightly. Recorded in the status table beside the wrong claim, not edited over it.

### Validation
- **968 cases across 20 suites** (from 941). Both rate-basis branches on every surface, that
  the default date never leaks in, silence under `showCost: false` and under an empty
  ledger, and each rung of the manifest resolution order including the malformed-config and
  nothing-anywhere paths. The panel's Usage tab was checked in a browser, not only by
  assertion.

### Compatibility
No schema change, no command renamed, no flag or exit code altered. Two behaviour changes,
both toward saying less rather than more: the Markdown twin no longer prints `rates as of`
when `showCost` is false, and `/audit:usage` on a project with a configured `manifestPath`
now honours that manifest's `usage` block — which is the fix, and which will hide costs on
any repo that had asked for them hidden and been ignored.

## [0.22.0] - 2026-08-07

**Everything here is about the boundary.** Every release before this one made the tool
better for someone already inside it — someone who had installed the plugin, learned the
command names, and was reading the changelog. That person is not the problem. The repo has
938 test cases and four unique visitors in a fortnight.

So three changes, and they are the same change three times. The report can now be opened by
someone who never installed anything. The plugin can now be reached by someone who does not
know it is called `/audit:usage`. And the argument behind it can be read by someone who was
never going to read a changelog to find it.

None of this alters a single existing behaviour. That is the point: the tool was not the
thing that needed fixing.

### Added
- **`/audit:report --share` publishes the report to a link.** A self-contained file is
  shareable only by sending the file, and `file://` does not travel. `--share` publishes it
  as a Claude Code Artifact — a URL a reviewer opens having installed nothing.
  - **It asks first, every time, and names what is in the page**: phase and task titles,
    `desiredOutcome` prose, the file paths under audit, commit hashes, open bugs, and spend
    when `usage.showCost` is on. A `--share` in the arguments is a request, not consent.
    This is the only outward-facing thing any `/audit:*` command does.
  - The page is private until you share it from its own menu. Re-rendering an audit and
    publishing to the **same** URL is the intended loop — a stale audit link that still
    resolves is worse than no link.
- **`render-report.py --format artifact`** writes `<basename>.artifact.html`: the same
  report with no document wrapper. An Artifact supplies its own `<!doctype>`, `<head>` and
  `<body>`, so publishing the standalone file would nest a second document inside the first.
  It writes a separate file and **never overwrites the `.html`** — that one is what people
  open from disk and what CI diffs the live demo against.
- **Two thin skills, `audit-codebase` and `audit-spend`.** Skills auto-trigger on what
  someone types; commands do not. "Audit this codebase" and "what did that cost" now reach
  the plugin without knowing a command name. They carry a triggering description and a
  routing table and restate no procedure — they name the command file to read, because two
  copies of a procedure is one copy and one lie.
  - `audit-codebase` carries an explicit **do not use this for**, sending one-shot diff
    review back to `/review`. A skill that fired on "review this code" would be worse than
    silence; a skill without a negative condition is a claim without one.
  - `audit-spend` leads with `--backfill`, which needs no manifest and no agents and answers
    from transcripts already on disk. Someone asking what things cost should not first be
    sold a pipeline.
- **The essay, [`docs/essays/enforcement-over-persuasion.md`](docs/essays/enforcement-over-persuasion.md).**
  One claim with one test — *what happens when the model does not comply?* Two of its five
  sections are failures this repo shipped: the hand-maintained selftest list that drifted
  three ways, and the plan gate that denied on no evidence. It states what enforcement
  cannot do rather than leaving that to `SECURITY.md`, because an enforcement claim
  published without its limits is persuasion wearing a lab coat.

### Changed
- **The report withholds its own theme toggle when embedded**, and only reinstates a
  persisted theme where that toggle exists. The host stamps `data-theme` on the same root
  element the button writes, so a viewer who had chosen dark would have been flipped back to
  a light report saved on some earlier visit. A page that does not offer the control has no
  business reinstating its state. Standalone reports are unchanged.
- **The `commands/` vs `skills/` decision record is amended, not replaced.** It asked "is
  `commands/` going away yet" three times and answered NO-GO three times; each answer was
  defensible and the question was wrong. The cost was never deprecation — it was that skills
  auto-trigger and commands do not, true since v0.4.0, and a revisit trigger set to
  "deprecation only" could never fire on it. The answer is neither NO-GO nor migrate: both
  layouts ship. Its next trigger is now something observable in a transcript.

### Fixed
- **The HTML report showed costs without saying what priced them.** `pricingAsOf` reached
  the HTML only through the >90-day stale notice, so the ordinary report rendered dollar
  figures with no visible rate date, while the Markdown twin printed "rates as of" every
  time. Same report, two different answers to *on what basis*. It is now in the usage
  context line in both renderers — and **withheld in both when `usage.showCost` is off**,
  since with no dollars on screen it dates a table nothing visible came from.
- **The test that should have caught it asserted nothing.** `u4` read
  `"2026-08-06" in html` — and `render_html` stamps `generated <today>`, so on the day it
  was written the report's own timestamp satisfied it. It passed for four releases and
  failed for the first time when the clock rolled over, which is the only reason the gap
  above was found. It now asserts the phrase `rates as of <date>`, which no timestamp can
  produce, plus a case pinning that the date is not today's generation stamp — the trap
  the original sat in.

### Validation
- **941 cases across 20 suites** (from 921). The fragment is verified in a browser rather
  than by assertion alone: one `<html>` element and not two, no theme button, background and
  text responding to `data-theme` in both directions, and at 380px the phases table
  scrolling inside its own box while the document does not scroll sideways at all.

### Compatibility
Nothing breaks and nothing changes for an existing user who does not type `--share`. The
new format writes a new file and touches no existing one; the skills add a discovery path
beside the commands and remove none of them; `/audit:report` without arguments behaves
exactly as it did in 0.21.0.

## [0.21.0] - 2026-08-07

**The instrument stops improvising.** Two surfaces here had a number and did nothing
with it. `/audit:status` had a rollup and asked the model to lay it out — differently
every run, at a token cost, in the one command whose sibling `commands/usage.md`
already refuses that in bold. `budgetUSD` had a ceiling and enforced it nowhere: a
figure that appears in a report after the money is spent is a receipt, not a budget.

Both are the same omission. A value that only ever describes is not an instrument, and
this release is the plugin's own rule — every claim carries the basis that makes it
true — turned on the two places where it was making claims it could not act on.

> **On 0.20.0.** It was cut but never tagged: CI came back from an outage long enough
> to run on that commit and found two real failures, and this repo does not push a tag
> the build has not verified. The 0.20.0 section below describes work that first ships
> here. There is no v0.20.0 tag and never was one.

### Added
- **A phase budget now gates the work.** Three surfaces act on `budgetUSD`, and all
  three read the block `ul.phase_budgets()` already computes rather than deriving a
  percentage of their own — so they cannot disagree about what counts as over, and the
  rule that 0, negative, boolean and non-numeric all mean "no budget" stays in one
  place instead of becoming a fourth copy.
  - **Headless**, no Claude session involved: `audit-status.py --fail-on over-budget`
    (or `budget-80`) exits 1 and names the phase with both numbers — `P2 at 130%
    ($32.53 of $25.00)` — because "2 phases over budget" sends the reader hunting.
  - **In `/audit:status`**, a line per budgeted phase, WARN at 80% and OVER at 100%,
    with the overrun uncapped so 130% reads as 130%.
  - **During a run**, as preflight step 6 after the lock so an ask keeps it: silent
    under 80%, one line per phase per session at 80–99%, and at 100% an
    `AskUserQuestion` before spawning the next executor — continue, stop and resume, or
    raise `budgetUSD` to a number the human gives. It never raises the budget itself.
- **`budgetUSD` is in the manifest schema**, with `exclusiveMinimum: 0`. It had been
  validating only through `additionalProperties: true` — tolerable while it was
  decoration, not while it gates. Verified against ajv: 0, negative and `"40"` rejected;
  40 and 0.5 accepted, which is what `validate-manifest.py` already enforced. The two
  agreeing is the point.
- **`waiting on`, per task.** `unmet_refs()` reports which `blockedBy`/`dependsOn`
  targets are not done yet, and a task inherits its phase's gate as `P2 (phase)`. "Not
  ready" now says why.
- **`audit-status.py --phase <id>`** — a deterministic entry view for `/audit:phase`
  and `/audit:next`. Scoping changes only which phases are listed; totals stay
  whole-plan and the output says so, because a phase view that quietly rescoped them
  would misreport the project.
- **`workflow_dispatch` on the CI workflow.** A push was the only thing that created a
  run, so a commit whose run was never created had no way to get one — during the
  2026-08-06 Actions outage six commits landed on `main` with zero runs between them,
  and the only ways to verify the tip were an empty commit (which changes the sha you
  would tag) or a throwaway PR (whose run is on a merge ref, not on `main`). Neither
  verifies the thing being released. `gh workflow run ci.yml --ref main` now does.

### Changed
- **`/audit:status` renders in Python, not in prose.** `render_status()` produces the
  whole report; `--json` is byte-identical to before, verified by diffing both
  revisions against a 1000-task manifest, so nothing consuming the rollup breaks. It
  reuses `audit-usage.py`'s `bar`/`table`/`fmt_tokens`/`fmt_cost` rather than
  reimplementing them, because those carry rules this output must not contradict —
  chiefly that real spend never renders as `$0.00`.
  - **One table, not one per phase.** Column widths are computed across every task and
    the header printed once. Per-phase tables re-derived their own widths, so a
    fifty-phase manifest would have produced fifty header rows and fifty alignments —
    the columns would have stopped being columns.
  - **The ready list folds at 12** and states the true count and the remainder. A
    wide-open plan had 464 ready tasks; a silent cap reads as "that is all of them",
    which is the worst failure a to-do list can have.
  - The rollup itself is **untouched**. Adding per-task `model`/blockers/commit would
    have grown the payload the panel fetches on every state read from 22KB to roughly
    ten times that, for consumers that never asked for it. What mattered was that the
    *model* stop reading the manifest, and the renderer runs in the process that
    already loaded it.
- **The doctor reports a missing runner as WARNING, not FINDING.** It exited 1 on
  `runner not on PATH: plugin-validate (claude)` in a job that deliberately does not
  install the Claude CLI. The observation was correct; the severity was not. Every
  other FINDING is a defect in the **repo** — an invalid manifest, a malformed config,
  broken shards. A runner that is not installed is a gap in **this machine**, and
  failing a build over an accurate statement is how a doctor teaches people to ignore
  it.
- Neither budget condition is in the default gate, deliberately. Spend is a signal, not
  a defect, and failing someone's merge over a phase at 105% they never agreed to gate
  on is how a gate becomes something people switch off. The interactive check gates
  *starting* work, never finishing it — a task mid-edit is not interrupted for spend,
  since stopping there strands a half-finished change.
- Every budget surface stays silent when `usage.showCost` is false. A budget is a claim
  about money; naming dollars there would leak exactly what that setting exists to hide.

### Fixed
- **The Windows selftest leg, which had never run this code.** `audit-usage.py`'s slug
  case asserted `"-Users-x-repo" in project_slug_candidates("/Users/x/repo")`. `abspath`
  on Windows prepends the drive, so the strict slug is `D:-Users-x-repo` — and `x in
  [list]` is exact membership, not containment, so that assertion could only ever pass
  on POSIX. The function was right; the test was the thing tied to one operating
  system. `audit-usage.py` was added in 0.17.0 and the last CI run before 2026-08-06
  was on v0.16.0, so the Windows leg had never once executed the file.
- **The selftest step that hid the failure.** It captured stdout into a variable and
  echoed only the last line, so under `set -e` a failing suite aborted before printing
  anything — the Windows log showed a filename, then `exit code 1`, and nothing else. It
  prints the full output on failure now. A step that withholds its diagnostics in
  exactly the case you need them is worse than one that prints everything.
- **Three doctor cases depended on git being installed.** The suite ran `git init`
  without checking it worked, then asserted a git root resolves. Proven by running
  against a `PATH` holding python and nothing else, which surfaced a fourth: the finding
  names `meta.gitRoot` when the directory is not a repo, but names the missing binary
  when git is absent. 44/44 with git absent, 47/47 with it present.
- **Ledger discovery returned a mixed-separator path on Windows.** `ledgerDir` is
  authored in JSON and ships as the literal `".claude/usage"`, so `os.path.join` built
  `C:\proj\.claude/usage`. That opens directories fine, which is why it survived — it is
  wrong only where the path is compared or printed, and `audit-status.py` puts it in the
  `ledgerDir` field of the JSON the panel reads. `find_ledger_dir` normalises every path
  it returns now, which is the rule `panel-server.py` already applied to the manifest
  path. Three selftests had been asserting exactly this and could only fail on Windows;
  the fix is in the function, not in them.
- **`encoding="utf-8"` pinned on the last three unguarded fixture writes**
  (`migrate-manifest.py`). Harmless today — `json.dump` defaults to `ensure_ascii` — but
  the Windows default is cp1252, so the first fixture to gain an em dash would fail on
  one platform only. Found while auditing for the rest of the class the Windows leg
  exposed; that audit came back otherwise clean.
- Truncation marks elision with `...` and backs up to a word boundary. A bare slice
  produced `Fix BUG-3: cart total off-by-one with st`, which reads as corruption.

### Validation
- **921 cases across 20 suites** (from 864). Including: a repo with no budgets and a
  repo with no metering both trip nothing — a budget gate that fires where no budget
  exists would be the worst possible version of this; a satisfied gate reports nothing
  rather than an empty warning; and cost is withheld when `showCost` is false.

### Compatibility
The manifest schema gains `budgetUSD` as a described, constrained property — it was
already accepted and already rendered, so no existing manifest becomes invalid unless
it declared a `budgetUSD` of 0 or below, which never meant anything. `--json` output is
byte-identical. No command changes its name, flags or exit codes except the two new
`--fail-on` values and `--phase`, both additive.

## [0.20.0] - 2026-08-06

**The gate learns what it knows.** Every release before this one could say "nothing
breaks." This one cannot, and saying so plainly is the point: the plan-first gate
denied on its weakest evidence, and fixing that changes a default.

In a repo with no manifest there is no plan to check an edit against, so the gate fell
back to a heuristic — one small file per session, then deny. That is not enforcement
of a discipline; it is a default-deny on an empty policy, and it was the one surface
here exempt from the rule every other one follows. The routing advisory stays silent
until it has three comparable tasks. The cost report prints the thresholds behind
every number. The gate issued its strongest claim where it knew the least.

So it is graded on the evidence it actually has: **observe** with no manifest,
**warn** with a manifest but no phase running, **deny** once a phase is `in_progress`.
`enforce: true` restores always-on deny. Not a softening — the thesis applied to the
surface that was skipping it.

### Changed — behavior, read this before upgrading
- **The plan gate no longer denies in a repo without an audit manifest.** It records
  what it would have held and says so once per session. A repo that relied on
  always-on deny needs `"enforce": true` in `.claude/audit.config.json`.
- **The shell-write plan gate in `guard-secrets-read` is graded identically**, so
  `Edit src/x.ts` and `sed -i src/x.ts` now agree on the same file. Leaving one
  graded and the other not would have made the verdict depend on which tool the agent
  happened to reach for.
- **No secret guard is graded.** Secret reads, the token-logging ban and the shell
  secret checks deny at every tier, with or without a manifest — reading `.env` is
  wrong whether or not a plan exists. If you rely on this plugin for secret
  containment, nothing changed.
- The deny message is rewritten. It says "outside the running plan" and names a cheap
  exit, rather than asking someone who has never run `/audit:init` to hand-author a
  schema-validated manifest. A guard whose cheapest exit is a bypass keyword teaches
  people to reach for the bypass keyword.

### Added
- **`/audit:doctor`** — answers "is this working?" before you find out the hard way:
  the interpreter the *hooks* will resolve (not the one running the script), whether
  `gitRoot` is a repo, config and manifest validity, shard integrity, which plan-gate
  tier is active, submodule conflicts that would fail at commit time, whether the
  `buildCommands` runners exist, whether a hook has ever fired in this project, and
  the usage ledger. Read-only: no writes, no lock, and it never executes a
  `buildCommands` entry. Exits 1 on findings, so CI can run it too.
- **`enforce`** config key — force the plan gate to deny regardless of evidence.
- **`gen-demo-manifest.py`** — a deterministic large-manifest fixture. The panel
  screenshots and the scale demo both needed one and neither had it, which is why
  neither could be refreshed.
- **`tools/capture-screenshots.mjs`** — screenshot capture that asserts its own
  preconditions (the panel must expose a Usage tab; expanding the composition table
  must change the visible row count; progress bars must paint a real width) and waits
  for animations to settle before every shot.
- CI now drives all four gate tiers through `py-launch.sh`, runs the doctor against
  this repo and the example, and gates the live demo and the scale demo.

### Fixed
- **The report's progress bars had never painted, for anyone.** The fill is a
  `<span>` whose rule declared no `display`, and an inline box ignores width — so
  every bar was 0px at every percentage since the 0.12.0 redesign, including phases
  at 100%. This is why every committed screenshot showed an empty bar.
- **A missing semicolon after `--ease` annexed the comment block and the `--sp-0`
  declaration that followed it**, making every `animation`/`transition` shorthand
  that referenced it invalid at computed-value time. All report animations and
  transitions were dead and `--sp-0` resolved to nothing. `_undeclared_css_vars`
  could not see it: the annexed text still reads as a declaration.
- `fillIn` and `fadeUp` declared only a `from` keyframe while asking for
  `fill-mode: both`. Latent while the easing token was broken; repairing it made them
  run and pinned the summary card at opacity 0.
- **The per-phase task-status filter could never be seen.** The row, its label and
  its chips were emitted into every report and populated from JS, while the
  stylesheet said `display:none` and the script cleared the inline style instead of
  setting one.
- The report declared no language — there was no `<html>` element to carry `lang`.
- Sortable column headers were mouse-only, with no role, tab stop or `aria-sort`;
  the sort order was conveyed by a CSS arrow alone. Filter chips conveyed their
  state by colour alone.
- Three tables showed a pointer cursor on headers that do nothing; the cursor is now
  scoped to the attribute `wireSort()` itself sets.
- A port collision printed a Python traceback — the bind had no error handling while
  the existing guard wrapped only the serve loop.
- **The panel printed its session token to stdout**, putting a live credential in
  terminal scrollback and in the Claude transcript — the same value whose pidfile is
  gitignored with the note "Never history". It is printed only when the caller must
  open the URL by hand.
- `/audit:panel` on an already-running panel refused with a link instead of opening
  the panel that was asked for.
- An unbalanced brace had been shipping in the panel stylesheet. Harmless at top
  level; the same slip one level deeper drops every rule after it.
- **`tddReminder.inProgressPolicy: "warn-always"` was rejected by both validators**
  while being documented in four places, implemented, and covered by a passing
  selftest — so following the documentation produced an invalid config.
- **The shipped config template produced nine warnings from this plugin's own
  validator**: `"//"` and `"//<key>"` are the annotated-comment convention the
  template itself ships, because JSON has no comments.
- `docs/index.html` — the live demo and the README's "See it" target — had been a
  month stale with no Usage section at all. `docs/demo-large.html` had been serving a
  report rendered from an *invalid* manifest, banner included.

### Validation
- Selftests are **globbed, not enumerated**. The hand-maintained list had drifted
  three ways, and `gen-demo-usage.py`'s cases were never run by CI at all. Every
  `.py` under `hooks/` and `scripts/` must now carry a `--selftest`; a file without
  one fails the step rather than being silently skipped.
- 864 cases across 20 suites (from 675 across 17).
- Per-file case counts are gone from `PLUGIN-BUILD-GUIDE.md`. All ten were stale.

### Compatibility
The manifest schema is unchanged and every existing manifest keeps working. The only
behavioral change is the plan gate's default, above.

## [0.19.0] - 2026-08-06

**Spend becomes a signal.** 0.18.0 made token spend readable. This makes it
*actionable*: tasks are banded by what they cost, phases can carry a budget, the
metering hook speaks up while there is still time to act, and the ledger's own
evidence — never a price list — is what backs a routing recommendation.

### Added
- **Cost bands** — every task is `typical` / `high` / `outlier`, calibrated from
  **this project's own** completed tasks (median / p90), so it means something on
  day one with no configuration. Pin absolute thresholds with
  `usage.bands.highUSD` / `outlierUSD` when you have a real budget; a malformed or
  inverted pair falls back to the relative basis rather than banding wrongly.
  Suppressed below 5 completed tasks. Every surface prints the thresholds it used.
  Deliberately **not** called risk — tasks already carry `risk`, meaning risk of
  the *change*.
- **One advisory, once.** When the task in flight passes `outlier`, `meter-usage`
  emits a `systemMessage` naming the task, its cost and the threshold. Fires once
  per task per session and blocks nothing — a `Stop` hook could not block anyway
  (`decision: "block"` there means "do not stop"), and stopping mid-edit on spend
  would strand a half-finished change.
- **Session cost summary** on `SessionEnd` — one line, where the work happened.
  Silent when the session recorded nothing.
- **Per-phase budgets** — optional `budgetUSD` on a phase, with a burn-down in the
  report and panel. The bar caps at the track but the number does not, so an
  overrun reads as 130%. Phases without a budget are counted in a footnote, never
  drawn at 0% — an unbudgeted phase is not a phase at zero.
- **Model-routing recommendation**, gated hard enough to be worth trusting: within
  one risk band only; the cheaper model must already have run ≥3 tasks in that
  band **in this repo** at no worse an attempt rate; both models need real rates,
  never a `_default` guess; and the saving must clear a percentage *and* an
  absolute floor. On a well-routed project the output is silence. The figure is a
  re-priced counterfactual — the same tokens at the other model's rates, both
  sides at today's prices — and says so.
- **Model mix** in the browse tables for phase, task and author rows: a stack in
  slot order with the dominant model named, exact split on hover.
- **Export report** from the panel — renders the standalone HTML and its Markdown
  twin and opens it through the panel's own origin (a browser will not follow a
  `file://` link from an `http://` page). No PDF library: the report's print
  stylesheet already does Save-as-PDF.

### Fixed
- `usage_state`'s no-ledger stub was missing keys the populated branch returns,
  handing a fresh install `undefined` for part of the Usage tab.
- A second `findingsBox()` would have hoisted over the save-result one and broken
  every config save.
- `/audit:panel` pidfile (live pid, port and session token) is now gitignored.

## [0.18.0] - 2026-08-06

**The usage dashboard.** 0.17.0 answered "what did that cost?" with numbers.
This makes those numbers *readable*: a seeded demo ledger so the example
actually shows the feature, an analytics layer that refuses to overstate what it
knows, and a report and panel rebuilt around one interaction model.

### Added
- **Analytics with honesty guards** in `usage_ledger.py` — `series` (top-N with a
  stated remainder), `compare` (vs the previous window; `null` on a first run
  rather than an invented trend), `cache_profile` (a rate comparison, never a
  fabricated dollar saving), `unit_economics` (a p25–p75 range, suppressed below
  5 completed tasks), `retry_cost` (retried and blocked reported *apart*, never
  summed into "waste"), `routing` (compared **within** a risk band, because the
  pipeline routes hard work to the strong model on purpose) and `coverage`.
- **`scripts/gen-demo-usage.py`** — a seeded, deterministic ledger generator, and
  a committed 166-row ledger for `examples/acme-store` (93.1M tokens, 4 models,
  3 authors). CI asserts the committed ledger reproduces byte-identically.
- **Drill-down panel** — one filter state with a *derived* chart dimension, so
  clicking a line and using the dropdowns can no longer disagree. Clickable rows,
  columns and lines; active-filter chips with `Esc` to pop the last one; a
  browse dialog with search and sortable columns for lists past the fold.
- **Compact tooltips** on both surfaces. In the report the hover text lives in the
  mark's own `title`, so the file still explains itself from `file://` with
  JavaScript off.
- A **context line** (phases · people · models · sessions · span · resolution) —
  orientation without spending a metric tile on a count nobody acts on.

### Fixed
- **Colliding hues past 8 entities.** Slots were assigned by alphabetical index
  capped at 8, so 40 authors shared one red between 33 of them. Slots now go to
  the entities actually drawn, ordered by global spend, so a filter never
  repaints a survivor and two series never share a colour.
- **Charts stretched their own type.** `preserveAspectRatio="none"` scales the
  coordinate system non-uniformly — measured at +49% glyph width in the report
  and +38% in the panel. The panel now renders 1:1 against a measured viewBox;
  the report moves its axis labels out of the stretched space into HTML.
- **250 daily points of spaghetti.** Long spans roll up into natural bins (week /
  4 weeks / quarter) and every surface *names* the bin it used.
- **Small multiples did not share an x axis** — each author spanned only their own
  active days at the same pixel width, so the same x meant a different date per
  panel.
- **Sub-0.05% bars painted nothing**, reading as "no data" rather than "a little".
- **1009 validation findings joined into one unbounded paragraph.** They were four
  mistakes repeated; the panel now groups by shape with counts and keeps the raw
  list one click away.
- One number format everywhere: token magnitudes are compact (`3.2M`, two
  decimals on hover), countables keep their separators. A selftest guard fails if
  any token value regresses to `3,230,000`.
- `meta.usage` is a known manifest key — the shipped example no longer warns
  against the plugin's own validator.

## [0.17.0] - 2026-08-06

**Token usage, attributed.** The most common tester question — "what did that
cost?" — now has an answer at every surface: a CLI, the report and the panel.
Spend is broken down by phase, task, model, **author** and time window, and work
that happens outside the pipeline entirely (ad-hoc edits, `#no-plan`) is still
counted rather than quietly dropped.

### Added
- **`/audit:usage`** — token spend with cache economics, cost-per-task, a daily
  trend and peak/quiet hours. Filters: `--by phase|task|model|author|agent|day|
  hour|session|branch|attr`, `--phase/--task/--model/--author/--attr`,
  `--since 7d|2w|3m|<date>`, `--until`, `--top`, `--no-cost`, `--json`.
  `--backfill` rebuilds the ledger from transcripts already on disk (idempotent).
  The script renders its own ASCII output and the command prints it **verbatim** —
  a usage tool that spends a pile of tokens formatting its own tables would defeat
  its purpose.
- **`meter-usage.py`** on `Stop` / `SubagentStop` / `SessionEnd` — tails the
  session transcript (and each subagent's) from a saved byte offset and appends to
  `.claude/usage/<YYYY-MM>.jsonl`. Advisory and fail-silent, like every other
  non-guard hook.
- **`scripts/usage_ledger.py`** — the shared metering core (scan, dedup, attribute,
  price, aggregate), used by both the hook and `--backfill` so there is one
  implementation and no drift.
- **Usage section in `/audit:report`** — stat tiles, per-phase stacked bars
  segmented by model, a daily column chart and a day × hour heatmap. Hand-rolled
  inline CSS/SVG: the report stays one self-contained file with zero network
  fetches. The categorical palette is validated for colour-vision deficiency and
  contrast against the report's own light and dark surfaces, and segments are
  drawn in slot order so the rendered adjacency matches the validated adjacency.
- **Usage tab in `/audit:panel`** — the same data with live filtering by model,
  author, phase and date range. The server ships facts; the browser re-aggregates,
  so a filter change never round-trips. Read-only; takes no lock.
- **`usage` config block** (`.claude/audit.config.json`) — `enabled`, `ledgerDir`,
  `authorMode` (`email`/`name`/`hash`/`none`), `showCost`, `backfillOnFirstRun`,
  `maxScanBytes`, `currency`, `pricingAsOf` and a `pricing` table in USD per
  million tokens. Rates live in config so a price change is a one-line edit in your
  repo, not a plugin release; cost is priced and stored at write time, so editing
  the table never rewrites history.
- **`meta.usage`** in the manifest (`ledgerDir`, `showCost`, `pricingAsOf`) — the
  commands' half of the plugin's standing split (commands read project values from
  manifest `meta`, hooks from `audit.config.json`). Both default to
  `.claude/usage`.
- **Optional `usage` key on the `audit-status.py` rollup**, and a one-line spend
  summary in `/audit:status` — read from the rollup already fetched, not a second
  command.

### Changed
- `reference/orchestrator.md` now asks the orchestrator to prefix the executor
  Agent's `description` with the task id. That one word is what makes per-task
  attribution exact when a phase runs tasks in parallel; without it spend simply
  falls back to phase level, so it never blocks a run.
- `.gitignore` covers `.claude/usage/`, with a note on the `*.jsonl merge=union`
  route for teams that want a shared ledger.

### Fixed
- Cache-write spend could be over-counted. Real transcripts contain entries whose
  `cache_creation_input_tokens` total is `0` while the TTL breakdown still reports
  a non-zero 1-hour figure; the breakdown is now clamped to the authoritative
  total. Found by reconciling against this repo's own transcripts, where it
  inflated one session by 2,494 tokens.

### Compatibility
- Nothing breaks. The `usage` rollup key is present **only** when a ledger exists,
  so every existing consumer of `audit-status.py --json` is untouched; the report's
  Usage section renders as nothing at all without one. Schema changes are purely
  additive (`meta.usage`, `usage`), and both existing manifest layouts validate
  unchanged. `render_html`/`render_md` gained an optional trailing argument and
  keep their old call shape. Metering is on by default and disabled with
  `usage.enabled: false`; the ledger records counts, model ids, timestamps, branch
  and author — never prompt content (see SECURITY.md). Selftest suites 14 → 16;
  `claude plugin validate` covers the new command (14 → 15).

## [0.16.0] - 2026-07-30

Richer **per-phase configuration** and **monorepo/multi-team ergonomics** — all
additive and backward compatible (single-file and sharded manifests unchanged).

### Added
- **Per-phase `reviewSkill`** — a phase overrides `meta.reviewSkill` at its own sign-off
  (resolved `phase.reviewSkill ?? meta.reviewSkill`), so a monorepo reviews backend vs
  mobile vs web phases with different reviewers.
- **Phase `area` tag(s)** — a single string partition (`"backend"`) OR a list of tags for
  cross-cutting concerns (`["backend","security"]`; any vocabulary —
  devops/security/embedded/data/ml/…). The rollup groups a phase under **each** tag (a
  `security` area collects security phases across every app); the report and the panel
  Overview/Composition render a badge per tag and make it searchable.
- **`/audit:worktree <phaseId>`** — creates (or `--remove`s) a git worktree for a phase and
  prints the `cd … && claude` line, removing the manual setup for the sharded
  parallel-phases workflow. Never edits the manifest.

### Compatibility
- Nothing breaks — a plain-string `area` still validates (schema stays permissive); all 14
  selftest suites pass on both layouts; `claude plugin validate` covers the new command
  (13 → 14). Ships as PRs #11–#14 (this being #14).

## [0.15.0] - 2026-07-30

Safe **parallel phases** across worktrees/sessions, and **fewer tokens per phase** —
via an opt-in **sharded manifest layout** (an index + one file per phase). Fully
backward compatible: single-file manifests keep working, and reading is transparent.

### Added
- **Sharded manifest layout (`meta.version: 3`).** `manifestPath` becomes an *index*
  (meta · bugs · fileIndex) whose phases are `{id, title, shard}` stubs pointing at
  `phases/<phaseId>.json`, where each phase's full body lives. A phase command loads
  only its own phase (**fewer tokens** at scale), and two phase branches edit different
  files so they **merge without a manifest conflict**. Whole-tree work (status, report,
  validate, readiness) is assembled off-context by the dependency-free scripts.
- **`scripts/_manifest_io.py`** — the dual-format loader/writer: `load_manifest`
  reads both layouts into the same assembled dict; `save_sharded`/`split_manifest`
  write the sharded form atomically. Wired into all five scripts and the guard hooks'
  in-progress read path.
- **`/audit:migrate`** (+ `scripts/migrate-manifest.py`) — opt-in, reversible
  conversion to the sharded layout: validates the source, refuses a mid-run migration
  (unless `--force`), backs up to `<manifest>.bak-<UTC>`, writes index + shards, and
  restores the backup on any post-migration failure. `--renumber` repairs duplicate
  `BUG-` ids from a cross-machine collision; `--dry-run` previews.
- **Optimistic phase `claim`** — a run records `{sessionId, host, branch, at}` in the
  phase shard, so a same-phase double-claim across machines surfaces as a shard merge
  conflict. `validate-manifest` gained claim shape + stale-claim checks.

### Changed
- **Locks moved to the shared git dir** (`$(git rev-parse --git-common-dir)/audit-locks`)
  and are now **two-tier**: a brief **index lock** (structural writes + id allocation)
  and a per-phase **shard lock** (a phase run). They coordinate across worktrees on one
  machine and no longer live in the working tree (so `git status`/hooks never see them).
  Falls back to the legacy `<manifestPath>.lock` when there is no git repo.
- **Id allocation is now collision-proof** — done under the index lock (read max, +1,
  write, release); a rare cross-machine duplicate is caught by the validator and
  repaired with `/audit:migrate --renumber`.
- **A phase run writes only its shard.** Bug status is **derived** from the linked task
  (a bug materialized into a `done` task reads as `fixed`, `fixedIn` = that commit), so
  a run never writes the shared `bugs[]` — keeping parallel phases merge-clean. The
  per-task commit stages the shard, not the index.
- **Schema v3** documents the sharded layout: a phase requires only `id`/`title` (an
  index stub omits `status`/`tasks`; the referential validator enforces them on the
  assembled manifest), with `shard`/`claim` and a `claim` `$def` added. v2 manifests
  validate unchanged.

### Compatibility
- **Nothing breaks.** Legacy single-file manifests keep working indefinitely (dual-read);
  migration is opt-in. A mutating command notes once that `/audit:migrate` is available.
  All script/hook selftests pass on both layouts; CI, `--gate`, report filenames, and
  ADO sync are unaffected (they go through the scripts).

## [0.14.0] - 2026-07-22

The control panel's Composition tab scales — a compact, collapsible, filterable
table replaces the per-task cards, staying fast and readable at hundreds of tasks.

### Changed
- **Control-panel Composition tab is now a compact, collapsible, filterable table.**
  Replaced the big per-task cards (which didn't scale) with the report's proven
  shape: phases are collapsible group-rows (collapsed by default) over a dense table
  (`id · title · status · model · skills`), plus a filter toolbar — text search
  (auto-expands matches), phase-status chips, a **"needs skills"** bulk-assign
  filter, expand/collapse-all, and a live count. Verified against a 50-phase ×
  20-task (1000-task) manifest; the panel stays fast and readable. The edit/save
  contract (`PUT /api/composition`) is unchanged; the state view now also carries
  each phase/task `status`.

## [0.13.2] - 2026-07-22

`/audit:panel` becomes a clean open / stop / status lifecycle — a running panel is
always discoverable and stoppable (a per-project pidfile), never a stray process.

### Added
- **`/audit:panel` is now an open / stop / status trio.** The panel server writes a
  per-project pidfile (`.claude/audit-panel.json`) on launch, so a running panel is
  always discoverable and stoppable — no stray background process:
  - `/audit:panel` opens it (and reports the live URL); a second open just points at
    the already-running one instead of spawning a duplicate.
  - `/audit:panel stop` stops it (`panel-server.py --stop`); `/audit:panel status`
    reports whether it's running and where.
  - New `panel-server.py` flags `--stop` / `--status`; clean shutdown on SIGTERM and
    Ctrl-C removes the pidfile.
  - For a foreground/visible run, a terminal one-liner still works, and Node repos can
    use `npm run panel` / `npm run panel:stop`.

## [0.13.1] - 2026-07-22

A UX pass on the `/audit:panel` control panel (all in the served UI; no API change).

### Changed
- **Info-hint labels** — every field and section label carries an ⓘ hint with a
  plain-language tooltip, so the raw config keys are self-explanatory.
- **Custom autocomplete** — replaced the native `<datalist>` with a combobox: the
  menu opens directly under the input, with a limited height + scroll and clear
  items (name + source badge + description) and full keyboard + click select. Used
  by `meta.reviewSkill` and per-task `skills`.
- **Tabbed registry** — "Available building blocks" is now one table with
  Skills / Agents / MCP sub-tabs (name · source · description, sticky header),
  replacing the stacked lists.
- Fixed `model`/`skills` top-alignment in task rows.

## [0.13.0] - 2026-07-22

A visual, on-demand way to manage the plugin: `/audit:panel` launches a local
control panel to edit the per-repo config (now schema-backed) and wire the manifest's
composition levers — with discovery of the skills & agents actually available. The
shareable report is unchanged (still self-contained / zero network fetch).

### Added
- **`/audit:panel` — a local control panel for config + composition.** An ephemeral,
  on-demand Python-stdlib server (Ctrl-C to stop; not a running service) serves a
  themeable browser UI (the report's Slate & Teal system, light/dark, responsive)
  to visually manage the plugin:
  - **Guards & paths** — a form over `.claude/audit.config.json`, now backed by a
    JSON schema (`schema/audit-config.schema.json`) + a `validate-config.py`
    validator; edits are validated before an atomic write.
  - **Composition** — set `meta.reviewSkill`, per-task `skills`/`model`, per-phase
    `review.model`, and `meta.buildCommands`, with pickers **populated by discovery**
    of the skills & agents actually available (project `.claude/`, `~/.claude/`, and
    installed plugins) plus the MCP servers in scope. Writes back only these
    composition fields — never structural CRUD — validated via `validate-manifest.py`.
  - **Overview** — the live rollup + validation status.
  Safety: binds `127.0.0.1` only + a per-launch token on every API call, refuses
  writes that escape the project dir, and refuses manifest writes while
  `<manifestPath>.lock` is held. New: `commands/panel.md`, `scripts/panel-server.py`,
  `scripts/validate-config.py`, `schema/audit-config.schema.json`. The shareable
  report is unchanged (still self-contained / zero network fetch).

## [0.12.0] - 2026-07-16

A visual/UX overhaul of the HTML report: a modern, themeable, responsive design
built on CSS tokens — light + dark, a pipeline-rail signature, refined components,
and tasteful motion — with every interaction and invariant of the previous report
preserved (one self-contained file, zero network fetches, escaped, print-safe).

### Changed
- **Report redesign — a modern, themeable visual system.** The HTML report moves
  onto CSS design tokens (a "Slate & Teal" palette) with **light + dark themes**:
  it follows the OS by default and adds a toolbar toggle that persists. The phases
  table gains a **pipeline rail** — a continuous status-colored spine with a node
  per phase and per-task rail segments — as its signature, plus soft cards for the
  overall/summary bands, pill buttons + a primary Save-as-PDF action, refined
  status/risk chips, a monospace tabular data-face for ids/SHAs/dates, an animated
  progress fill, and toolbar elevation on scroll. Tasteful motion throughout,
  gated by `prefers-reduced-motion`; still one self-contained file, **zero network
  fetches** (system fonts only), fully escaped, keyboard-navigable, **responsive**
  (on phones/tablets the wide tables scroll inside their own frame instead of the
  page), and print/PDF renders on a light A4 sheet regardless of theme. Verified in a browser (light +
  dark, all interactions, reduced-motion). Status/risk colors moved from inline
  styles into theme tokens keyed off `data-status`/`data-risk`.

## [0.11.0] - 2026-07-16

Turned the report into a shareable, scalable artifact and gave the plugin a real
front door. The HTML report is now one collapsible, filterable table that scales
to 40+ phases, prints to PDF, and can carry an AI summary; a curated
`examples/acme-store/` audit + a GitHub Pages demo + README quickstart/screenshots
let people see what the plugin does without installing it.

### Changed
- **Interactive report scales to large audits.** The HTML report is now one
  collapsible table: each phase is a group-row (status chip, progress bar,
  desired outcome) that expands to its task rows on click; phases are **collapsed
  by default**, so a 40-phase / 200-task audit opens as ~40 scannable rows
  instead of one endless scroll. Filtering is split by level: the toolbar holds a
  **phase** text search and **phase-status** chips, both *visually removing*
  non-matching phases; a **task-status** filter is **contextual** — it appears
  inside each phase when expanded and filters only that phase's tasks (filtering
  one phase never touches another). Text search auto-expands matching phases;
  sort is per-phase (tasks stay grouped); **expand-all / collapse-all persists**
  across filtering and page reload (localStorage); the page gains a `<title>`
  (browser-tab name). Still one self-contained file, zero network fetches, every
  value escaped, and fully readable with JS off (rows render expanded; JS
  collapses them). Verified in a browser against a synthetic 40×5 report.
- **Report readability: completion dates + status coloring.** The task table gains
  a sortable **done** column (completion date; the full started/completed
  timestamps show on hover; in-progress tasks show their start date). Risk is now
  a tinted chip (low/med/high = green/amber/red, distinct from the solid status
  chips), and every task and phase row carries a **status-colored left edge**
  (green/amber/red/grey) so state reads at a glance. The Markdown twin gains the
  matching `done` column.

### Added
- **Report: PDF, an AI summary, and a Markdown download.** A **Save as PDF**
  button prints the report on **A4 with every phase expanded** (via the browser
  print dialog + a print stylesheet — no bundled PDF library, so the file stays
  small and self-contained). A **Summary** box shows an AI-authored narrative
  when present — `/audit:report` composes 2–4 sentences and passes them via a new
  `render-report.py --summary-file PATH` (or a manifest `meta.reportSummary`);
  the file is injected in-memory, so the command stays read-only. A **Download
  .md** button saves the Markdown twin (embedded as base64) even from a
  standalone HTML. The quantitative "Overall" line remains the always-present
  fallback. Verified end-to-end in a browser.
- **Onboarding: a worked example, a live demo, and quickstart docs.** New
  `examples/acme-store/` — a small, schema-valid manifest that covers every
  phase/task status, a blocked task, cross-task deps, a hard phase gate, the full
  bug lifecycle (open→triaged→in_progress→fixed→wontfix), a reciprocal bug↔task
  link, and an ADO link — plus its generated report. CI validates it on every
  push. A GitHub Pages demo (`docs/index.html` = the example report;
  `docs/demo-large.html` = a 40×5 report) gives a click-through live link, and the
  READMEs gain a Quickstart, screenshots, and a per-field **`meta` reference**
  table + a **Reports** section.
- **`meta.reportBasename` / `render-report.py --basename`** — custom report
  filenames (e.g. `q3-audit` → `q3-audit.html/.md`; default `audit-report`),
  sanitized to `[A-Za-z0-9-_]`. The **Download .md** button uses the same name.
  Both `reportBasename` and `reportSummary` are now first-class `meta` keys
  (schema + validator).

### Fixed
- **Validator now flags a `done` phase that still has non-done tasks.** A phase
  is `done` only after sign-off (every task done); `validate-manifest` never
  checked that invariant, so a stale-status slip passed silently. Added the
  check + a regression selftest, and corrected the dogfood roadmap manifest's
  **P3** — its four tasks carried commits + outcomes (the work shipped in
  v0.5.0) but were still marked `pending` from a hand-regeneration. Surfaced by
  the interactive report showing P3 as `done` with a `0/4` progress bar.

## [0.10.0] - 2026-07-16

A self gap-audit of the whole plugin (trust core, guards, command surface,
packaging) drove a round of hardening plus one feature. Deliberately-accepted
trade-offs documented in `SECURITY.md` (fail-open on internal error, `cp`/`mv`
Bash-write coverage, name-based secret matching) were left as-is by design.
Every fix carries a regression selftest (suites now: `_config` 6, `guard-edits`
16, `guard-secrets-read` 58, `require-plan` 25, `remind-tdd` 13,
`guard-bash-writes` 14, `detect-plan-skip` 4, `validate-manifest` 41,
`audit-status` 33, `render-report` 20).

### Added
- **Interactive HTML report** — the report tables now support a text filter,
  click-to-sort columns (natural order, so `P2` before `P10`), and per-status
  quick-filter chips. Inline, self-contained JavaScript: no server, zero network
  fetches, still one shareable file / CI artifact. Progressive enhancement (fully
  readable with JS off); the untrusted manifest still cannot inject (every value
  HTML-escaped; script touches only `textContent`/attributes). Verified
  end-to-end in a browser.

### Fixed
- **CI gate false-negative on the worst bugs.** `open-high-bugs` counted only the
  literal severity `"high"`, so an open `critical`/`blocker`/`sev1`/`p0` bug
  passed the merge gate. It now matches a normalised high-or-worse vocabulary.
- **Crash on a malformed manifest.** A non-object JSON root (`null`/`[]`/scalar)
  raised an uncaught `AttributeError` in `audit-status`/`render-report`; both now
  exit 2 cleanly, and `validate-manifest` upholds its "never raises on arbitrary
  JSON" contract (non-list/unhashable `blockedBy`/`dependsOn`/`fileIndex`/`tasks`
  become findings; boolean `version` rejected).
- **Manifest concurrency lock now covers `init`/`task`/`bug`/`sync`** (previously
  only the execution verbs locked). `/audit:init` regenerate can no longer clobber
  an in-flight run; the quick-mutation commands hold the lock around writes.
- **Re-opening a `done` bugfix task** now also reopens its linked bug instead of
  leaving `bugs[]` marked `fixed` at a stale SHA.
- `/audit:sync` `allowed-tools` now grants the `mcp__azure-devops__wit_*` tools
  its body tells the model to use; `/audit:status` reads the ready-now list from
  `audit-status.py` (one implementation of the readiness rule, no drift);
  `review`/`resume` emit progress output like their siblings.
- `render-report` HTML now carries `<!doctype>`/charset (standalone render, not
  quirks mode); the `.md` twin documents that it relies on the renderer to
  sanitise HTML.

### Security
- **`guard-secrets-read`** now blocks SSH private keys
  (`id_rsa`/`id_dsa`/`id_ecdsa`/`id_ed25519`), bare `~/.aws/credentials` read via
  Bash, and `.pfx`; the shell-write backstop also catches `1>`/`>|` redirects.
- **`guard-edits`** token-logging ban now catches a token as the sole/first
  argument (`console.log(accessToken)`) and via property access
  (`this.accessToken`) — previously only later args / interpolations were caught.

### Docs
- Marketplace/plugin descriptions no longer advertise a removed bare `/audit`
  command and now list `/audit:sync`; "five hooks" → "six" in SECURITY/README;
  residual space-form commands fixed; Python floor notes CI verifies 3.12;
  build-guide selftest tallies and guard coverage refreshed.

## [0.9.0] - 2026-07-15

Made the audit's compute choices deliberate and reproducible instead of
inherited from the calling session: reasoning effort is now pinned per agent,
and the task model floor is raised to `sonnet`.

### Changed
- **Reasoning effort is pinned per agent, no longer inherited from the calling
  session.** Each audit agent sets `effort` in its own definition:
  `audit-reviewer` → `high` (sign-off analysis, once per phase), `audit-executor`
  and `audit-explorer` → `medium`. Previously effort silently rode on whatever
  the invoking session ran at — a `max`-effort session made every executor run at
  `max` (observed: ~360k tokens on a single review-fix task) — so an audit's
  cost/latency was not reproducible. The `Agent` tool has no per-spawn effort
  override, so the definition frontmatter is the only lever; `orchestrator.md` now
  states the spawn passes **only** `model`, never effort (and that the
  general-purpose fallback reverts to session effort — an accepted degradation).
- **Task model floor raised to `sonnet`; `haiku` is no longer assigned to fix
  work.** `/audit:init` synthesis and `/audit:task` now default to `sonnet` for
  all low/med-risk work (mechanical included) and escalate to `opus` for
  `risk: "high"`. A botched `haiku` attempt burns retries plus a reviewer round,
  costing more than one clean `sonnet` pass. The `risk:"high"` → never-`haiku`
  guard in `orchestrator.md`/schema stays as defense for hand-written manifests.
  This is a creation-time rule — existing manifests with `haiku` tasks are not
  auto-upgraded.

## [0.8.0] - 2026-07-09

Live-validated the orchestrator for the first time, then made a long run legible
and previewable.

### Fixed
- **Gate commands broke on git-in-a-subdir manifests** (found by the first real
  end-to-end run). 0.7.0 told the orchestrator to run gates "from the git root";
  0.2.0-generated manifests carry `cd <gitRoot> && …` in `buildCommands` and
  expect the project dir. Now: **git** runs via `git -C <gitRoot>`, **gate
  commands run from the project dir verbatim** (the manifest carries any needed
  `cd`), and `/audit:init` prefixes `cd <gitRoot> && ` when the workspace is a
  subdir. `orchestrator.md`, `init.md`, README updated.
- A subagent that returns no usable result (died / no parseable outcome / no
  file change) is now explicitly a failure → retry to `maxAttempts` → `blocked`
  (previously implicit).

### Added
- **Progress output** — the execution verbs emit a short line as each step
  happens (phase entry, per-task start/result/commit, each sign-off gate, merge)
  so a long `/audit:phase` is legible instead of silent until the end.
- **`--dry-run`** on `/audit:next`, `/audit:run`, `/audit:phase` — read-only
  preview of the plan (branch, ready tasks, parallel groups, gates, merge target)
  with nothing created, spawned, or committed.
- **Richer `/audit:report`** — an overall progress header (tasks/phases/bugs/
  ready), per-phase branch + merged-at, and a per-task outcome column; still
  self-contained and fully escaped. 16 selftest cases.
- **Readability** — README TL;DR quickstart at top, an "At a glance" summary in
  `orchestrator.md`, and scannable `[x]/[~]/[!]/[ ]` status markers + an overall
  line in `/audit:status`.

### Validation
First real end-to-end `/audit:phase` run against a live repo (throwaway Nx
monorepo, git in `test/`, nothing pushed): preflight → phase branch → parallel
subagents → real lint gate → per-task commits (gitRoot prefix stripped, clean
hygiene) → sign-off → ff-merge, then full restore. Confirmed the 0.6.1 gitRoot
fix and the lock/preflight work in a live run; surfaced the gate-cd bug fixed
above.

## [0.7.0] - 2026-07-08

Command surface: split the orchestrator into `/audit:<verb>` commands
(no more `/audit:audit`).

### Changed
- **The single orchestrator command is gone.** Because Claude Code namespaces
  plugin commands as `/<plugin>:<command>`, the old `audit.md` was only
  reachable as the awkward `/audit:audit` (and bare `/audit` — which every doc
  and the plugin's own recap text wrongly suggested — is not a command at all,
  producing "Unknown command: /audit"). Each action is now its own verb command:
  - `/audit:status` · `/audit:next` · `/audit:run <id>` · `/audit:phase <id>` ·
    `/audit:review <id>` · `/audit:resume` · `/audit:report`
  - consistent with the existing `/audit:init` · `/audit:task` · `/audit:bug` ·
    `/audit:sync`.
- Shared execution logic (config resolution, preflight incl. git-root/submodule/
  lock, guardrails, readiness, branch-per-phase, Execute-the-task, Phase sign-off,
  resume, reporting) moved to **`reference/orchestrator.md`**, which every verb
  command reads; each verb file is thin (its slice + a pointer to the reference).
- **All handoff/recap text and docs now emit `/audit:<verb>`** — previously the
  commands' own output told users to run `/audit run …`, `/audit phase …`, etc.,
  which don't exist, so copy-pasting them failed. Fixed in the command bodies,
  README, PLUGIN-BUILD-GUIDE, schema descriptions, and hook comments.

### Migration
No manifest changes. If you used `/audit:audit <sub>` (or tried bare `/audit`),
switch to the matching verb: `/audit:audit status` → `/audit:status`,
`/audit:audit run X` → `/audit:run X`, `/audit:audit phase P0` → `/audit:phase P0`.
After updating, `/reload-plugins` (or restart) so the session picks up the new
command set.

## [0.6.2] - 2026-07-07

Submodule preflight guard.

### Added
- **Git-submodule detection.** The orchestrator commits from one repo (the git
  root); files inside a submodule belong to a separate nested repo the parent
  cannot stage (`git add` → "Pathspec is in submodule") — so a task touching
  them would fail at commit time. `/audit` now **preflights** this: when
  `<gitRoot>/.gitmodules` exists it checks every `task.files` entry and STOPS
  with guidance (point `meta.gitRoot` at the submodule, or drop those files)
  instead of failing mid-run.
  - `scripts/audit-status.py` gains `parse_gitmodules()` + `submodule_conflicts()`
    (pure, path-boundary safe: `vendor/child` matches `vendor/child/x` but not
    `vendor/child-other/x`) and a `--submodules <.gitmodules> [--git-root
    <prefix>]` CLI mode (exit 1 on conflict). 22 selftest cases.
  - `/audit:init` no longer routes tasks at files inside a submodule (defers
    them instead); README Troubleshooting documents the boundary.

### Note
Plan-first and secret guards still apply to submodule paths by path (they don't
touch git). Only the per-task commit and the PostToolUse shell-write check are
submodule-boundary limited — both now surfaced rather than silent.

## [0.6.1] - 2026-07-07

Fix: git repo in a subdirectory (found by end-to-end testing against a real Nx
monorepo where the git root was `test/`, not the project dir).

### Fixed
- **The orchestrator assumed the project dir IS the git root.** When the git
  repo lived in a subdirectory, every git operation failed (`not a git
  repository`), the manifest (outside the git tree) could not be committed, and
  `guard-bash-writes` went silent — all four failures were silent. Now:
  - `meta.gitRoot` (+ `gitRoot` in `.claude/audit.config.json`) — path of the
    git root relative to the project dir (default `.`). `/audit` runs
    `git -C <gitRoot>`, runs gates there, and strips the prefix when staging;
    `guard-bash-writes` runs its git check there too.
  - **`/audit` preflight** verifies the git root is a git repo and STOPS with
    guidance if not — turning a silent 4-way break into one clear message. It
    also warns when the manifest lives outside the git root.
  - `/audit:init` detects the git root and sets `meta.gitRoot`; `/audit` reads
    the 0.2.0-era `meta.workspaceRoot` as a fallback, so existing manifests work.
- Validator no longer warns on `phase.description` (now a real schema field) or
  on the 0.2.0-era `meta.notes`/`meta.workspaceRoot`/`meta.baseCommit`/`task.details`
  keys — a 0.2.0-generated manifest dropped from 21 warnings to 0.

### Added
- README: "Git repo in a subdirectory" and "Troubleshooting" sections
  (git-root preflight, stale version-pinned permission after `/plugin update`,
  interpreter/Git-Bash, state files). 185 selftest cases.

## [0.6.0] - 2026-07-07

Agents & full-coverage enforcement: prompt discipline becomes mechanical.

### Added
- **Plugin agents** (`agents/`): the commands now spawn pinned-tool subagents
  instead of free-form ones — `audit-explorer` (Glob/Grep/Read only:
  **mechanically read-only**, used by `/audit:init` fan-out), `audit-executor`
  (no web tools, no nested agents; task execution and review fixes),
  `audit-reviewer` (no edit tools; sign-off review runs the project review
  skill inside the agent, keeping the diff out of the orchestrator's context).
  Tool lists are a hard boundary independent of subagent hook inheritance
  (#43772); commands fall back to general subagents on older Claude Code.
- **`guard-bash-writes.py`** (PostToolUse `Bash` + edit tools): git-status
  diff check that catches ANY shell write into a source file no tool edit and
  no `in_progress` task accounts for — the statically-undecidable residual of
  the PreToolUse text checks (#29709) — and tells the model in-band
  (non-blocking; needs a git repo; `bashWriteCheck.enabled`, default true).
- **State GC**: session state files (incl. forgotten armed bypasses) older
  than 7 days are garbage-collected on prompt submission;
  `detect-plan-skip.py` gains a selftest.
- CI: ten selftest suites (183 cases); GitHub Actions bumped off the
  deprecated Node 20 action majors; repo `.gitignore` covers the dogfood
  manifest's runtime artifacts (`*.lock`, `audit-report.*`).

### Changed
- `_config.py`: shared `source_exts()` (one definition of "source file" for
  the shell-write guards and the TDD nudge) and `bashWriteCheck` defaults.
- CONTRIBUTING: commands-vs-skills decision re-evaluated with agents shipped
  (still NO-GO — invocation surface unchanged); plugin evals documented as
  deferred while `claude plugin eval` is early access (schema not public).
- `remind-tdd.py` docstring: the throttle is per-session, not global
  (concurrent sessions throttle independently).

## [0.5.0] - 2026-07-07

Features for team use (Azure DevOps focus).

### Added
- **`/audit:sync`** (`push [bugs|tasks|all]` · `pull` · `status`): mirrors manifest
  bugs/tasks into Azure DevOps work items and back. Contract = the `az boards`
  CLI (headless-capable; azure-devops MCP tools as an optional fast-path);
  configured by the new `meta.ado` block; idempotent — the write-back
  `item.ado = {id, url, lastSyncedAt}` lands immediately after each create so
  interrupted runs converge; plan + confirmation before the first outward
  write; credentials never stored or printed (`az login` /
  `AZURE_DEVOPS_EXT_PAT`).
- **`scripts/audit-status.py`** — headless rollup + **CI gate**: `--json`
  (phases/tasks/bugs/ready summary), `--gate` exits 1 on tripped conditions
  (default `invalid,open-high-bugs,blocked-tasks`; also `open-bugs`,
  `in-progress` via `--fail-on`). Wired into this repo's CI against the
  dogfood manifest; `docs/examples/azure-pipelines.yml` shows the
  validate → gate → report pipeline for consuming repos.
- **`/audit report`** + **`scripts/render-report.py`** — self-contained
  HTML + Markdown status report (inline CSS, zero network fetches; every
  manifest string escaped, only http(s) URLs rendered as links), publishable
  as a CI artifact.
- **Concurrency lock**: mutating subcommands hold `<manifestPath>.lock` —
  a second session is refused with holder info; a stale lock (>60 min)
  offers a confirmed takeover; `status`/`report` never lock.
- Schema (additive): `meta.ado`, `task.ado`, `bug.ado` (`$defs/adoLink`);
  validator checks their shape and accepts the new keys.

### Fixed
- `require-plan` no longer gates the manifest itself or its lockfile when a
  custom `manifestPath` falls outside the exempt globs (previously the
  orchestrator's own manifest writes could be blocked).

## [0.4.0] - 2026-07-07

Release-quality envelope: docs, CI, policies, canonical hook protocol.

### Added
- **CI** (`.github/workflows/ci.yml`): ubuntu + windows matrix running all six
  `--selftest` suites, the launcher fail-loud check, the structural validator and
  ajv (draft 2020-12) over the starter **and** the dogfood manifest, and
  `claude plugin validate` for the marketplace + plugin.
- **Dogfood manifest** `docs/audit/audit-plan.json`: this repo's own roadmap as an
  audit manifest — P1 = shipped v0.3.0 (real commit SHAs), P2 = v0.4.0, P3 = the
  v0.5.0 plan, including a reciprocal `BUG-1 ↔ task` link. CI validates it with the
  plugin's own validator, so the roadmap doubles as a permanent integration fixture
  and a real-world manifest example.
- **Root `README.md`** (repo landing page), **`SECURITY.md`** (threat model,
  fail-mode table, known bypass classes, reporting), **`CONTRIBUTING.md`**
  (dev setup, test matrix, release rule, commands-vs-skills decision record),
  and this **`CHANGELOG.md`**.
- Plugin metadata: `repository` in `plugin.json`; `category`, `tags` and
  `strict: true` on the marketplace entry.

### Changed
- **Blocking hooks speak the canonical PreToolUse protocol**: `require-plan`,
  `guard-edits` and `guard-secrets-read` now emit
  `hookSpecificOutput.permissionDecision: "deny"` JSON with the reason and exit 0,
  instead of the deprecated exit-2 + stderr channel (which is indistinguishable
  from a hook crash). Decision cores are unchanged; selftests assert the JSON shape.
- **Plugin README overhauled**: Requirements section (Python via
  `python3`/`python`/`py`; Windows = Git Bash), runnable copy-paste snippets
  (the unresolvable `<plugin>` placeholder is gone), a prominent
  **"installing arms global hooks"** section with per-project scoping /
  disable / uninstall instructions, guidance for repos without tests, and a
  one-session-per-clone concurrency note.

### Fixed
- `PLUGIN-BUILD-GUIDE.md`: said "four guard hooks" while wiring five; stale note
  claiming the marketplace was renamed to `claude-plugins` (it is `quality-gates`);
  stale hook/validator descriptions predating 0.3.0.

### Release integrity note
Tags are never moved. The `v0.2.0` tag predates the marketplace rename commit
`433dd35` (tagged tree says marketplace `claude-plugins`; `main` after that commit
says `quality-gates`) and there is no `v0.1.0` tag. Fixed forward: from 0.3.0 on,
every release is one commit that bumps `plugin.json` + updates this changelog and
carries the annotated tag; tags are pushed only after CI is green.

## [0.3.0] - 2026-07-07

Hardening: every confirmed correctness defect from the v0.2.0 deep review fixed.

### Added
- `/audit resume` subcommand; `status` flags resumable phases.
- `hooks/py-launch.sh`: interpreter resolution `python3` → `python` → `py`;
  without any interpreter the blocking guards emit `permissionDecision: "ask"`
  JSON (fail-LOUD) instead of the previous silent fail-open on exit 127.
- `_config.py --selftest`; `_configError` marker for present-but-malformed config,
  surfaced once per session by `detect-plan-skip` (which now also announces when a
  `#no-plan` bypass is armed).
- Guard coverage: `NotebookEdit` everywhere; indirect secret reads
  (`git show`/`cat-file`, `source`/dot-source, `cp`/`mv`/`rsync`/`install`);
  shell writes into source files (`sed -i`, `tee`, `>`/`>>` redirects incl.
  heredoc redirects) unless covered by an `in_progress` task; self-edit
  protection for the installed plugin's files; `plan-bypass-*` forgery block.
- Validator: dependency-cycle detection, reciprocal `bug ↔ task` link checks,
  bidirectional `fileIndex ↔ task.files` reconciliation, tests-not-an-object
  finding, unknown-key warnings with did-you-mean, exit codes 0/1/2.
- `phase.desiredOutcome` wired: shown by `status`, given to task subagents,
  addressed by the sign-off summary; `/audit:init` generates it per phase.

### Changed
- **Transactional plan-bypass**: PreToolUse only observes state; PostToolUse
  (fires only after a successful edit) consumes the single-use bypass and records
  the free-file slot — a denied edit no longer burns them.
- Trivial-edit threshold uses **change magnitude** = max(added lines, chars/200,
  removed lines), closing the single-line-blob and mass-deletion loopholes.
- `run <taskId>` gained status guards (done → confirmed re-open; blocked →
  confirmed reset; in_progress → points to resume); phase entry (dev-branch
  verification, `baseRef`, branch creation, `phase.status = "in_progress"`) is
  unified across the `phase`/`next`/`run` paths.
- Test failure vs **infrastructure failure**: a gate that could not run does not
  consume attempts — it stops with a human action item.
- ff-merge fallback: when the development branch advanced, offer `--no-ff`
  (keeps recorded SHAs valid) or stop; rebase is never offered.
- High-risk confirmation is unconditional (the undefined "auto mode" gate is gone).
- Every hook entry has an explicit 10 s timeout (default was 600 s).
- Schema: canonical `$id`, `^BUG-\d+$` pattern on `bug.id`; never-read meta fields
  removed (`signOffChecklist`, `autoMode`, `modelPolicy`, `testPolicy`,
  `reviewPolicy`, `skillsPolicy`, `statusLegend`, `phase.signOff`) — legacy
  manifests still validate.

### Fixed
- **Resume worked on paper only**: it searched for `phase.status == "in_progress"`,
  which nothing ever wrote. The status is now written at phase entry (with a
  pre-0.3 fallback in resume).
- **YAML frontmatter in `commands/*.md` was silently dropped at runtime**
  (`audit.md`'s description contained `: `, so ALL its metadata — including
  `allowed-tools` — never applied; `init.md`'s argument-hint parsed as a YAML
  array). All frontmatter values are now quoted; `claude plugin validate` passes.
- Malformed `.claude/audit.config.json` no longer silently reverts custom secret
  patterns/rules/thresholds to defaults without a signal.
- `/audit` preflight: malformed config stops with the parse error; a missing
  manifest points to `/audit:init`; an unknown subcommand prints usage.
- `AskUserQuestion` added to `/audit`'s `allowed-tools` (it has ~6 human gates).

## [0.2.0] - 2026-07-06 _(tag `v0.2.0`)_

### Added
- `/audit:init` — multi-agent manifest generation (interview → recon → parallel
  read-only explorers → synthesized schema-valid phases/tasks).
- `/audit:task add` — interactive task creation (id allocation, full template,
  fileIndex maintenance, revalidation).
- `/audit:bug` — bug tracking in the manifest's top-level `bugs[]`;
  `fix` materializes a bug into a red-first TDD task (`expectRedFirst`);
  the orchestrator flips the bug to `fixed` + `fixedIn` on the task commit.
- `remind-tdd.py` — non-blocking PostToolUse TDD nudge (throttled,
  manifest-aware, configurable).
- Schema: top-level `bugs[]`, `task.bugId`; shared `reference/manifest-conventions.md`.

### Known issue (documented 0.4.0)
The `v0.2.0` tag was cut before the marketplace rename to `quality-gates`
(`433dd35`) with no version bump — the tagged tree and `main` disagree on the
marketplace name while both claim 0.2.0.

## [0.1.0] - 2026-07-06 _(untagged)_

### Added
- Initial public extraction of the internal audit tooling, IP-scrubbed and
  de-coupled: `/audit` orchestrator (manifest-driven phases/tasks, branch-per-phase,
  per-task model + skills subagents, TDD/regression/gate-only discipline, phase
  sign-off), guard hooks (`require-plan`, `detect-plan-skip`,
  `guard-secrets-read`, `guard-edits`), `_config.py` per-repo config layer,
  JSON Schema + dependency-free structural validator, starter templates,
  MIT license, marketplace `quality-gates`.
