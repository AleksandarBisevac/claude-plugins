# Compatibility

What a version number promises here, which two files that promise is about, and
where it stops.

## When this takes effect, and why it is written early

A leading zero promises nothing, and that is the honest reading of every release so
far: `0.x` says the shape may still move. This document states the contract that
takes effect at the first `1.0`, and it deliberately does **not** say that `1.0` has
shipped — `plugins/audit/.claude-plugin/plugin.json` is the only thing that says
which version has, and the release cadence is visible in `git tag` against
`git log --reverse --format=%ad | head -1`.

It is written before that release rather than with it, because a promise drafted the
day it is needed is a promise shaped by what was convenient that day. Nothing below
is aspirational: each rule is either already how releases have behaved, with the
evidence named, or it is marked as taking effect at `1.0`.

**The cost is stated rather than discovered later.** A promise buys adoption with
release velocity: a change that would break either contract below stops being
something the next minor can carry and becomes something that waits for a major.
That is the trade, made on purpose.

## What the version number means from 1.0

| Part | May it break a contract below? | What it carries |
|---|---|---|
| MAJOR | yes — and it is the only one that may | a removed config key, a dropped `meta.version`, a changed precedence |
| MINOR | no | new commands, new config keys, a new `meta.version`, new behaviour |
| PATCH | no | fixes |

The promise covers these surfaces: the **manifest** you keep in your
repository, the **config** you keep in `.claude/audit.config.json`, and the **verdict
trailers** a task commit carries in your repository's history (section 3). Each is a
record *you* own and the plugin reads. That is the whole basis for the choice — an
upgrade must never invalidate a record you hold. The third is history rather than a
file, which is why it joins the promise: a commit cannot be rewritten to suit a newer
reader.

Beside them one narrower thing is held: the **journal rows** you have committed stay
(section 4), and their shape is not promised. Nothing else is covered.

## 1. The manifest schema version — `meta.version`

`meta.version` is a required integer in the manifest's `meta` block. It counts
**layouts**, not releases: `2` is the single-file manifest, `3` is the sharded one
where `manifestPath` is an index and each phase body lives in a `phases/`
directory beside it. Both are
current. Neither is legacy, and a mutating command does not nudge you off either.

### Promised

- **A `meta.version` a released plugin accepts is never dropped.** Every later
  release in the same major line reads it. Your manifest keeps loading.
- **A new integer means a new on-disk layout and nothing else.** It is never
  incremented to mark a feature, so branching on it stays meaningful. Adding one is a
  minor release; ceasing to read one is a major.
- **Unknown keys are tolerated, at the root and inside `meta`.** A manifest carrying
  keys a given release does not know about validates. Keys from named earlier
  releases produce neither a finding nor a warning — that is pinned by case, not
  by intent.
- **Validation stays additive.** A manifest that validates against a release keeps
  validating against every later one in the major line. The repository rule behind
  this is in `CONTRIBUTING.md` under *Hard rules*, and it predates this document.

  **The `tests.add` path requirement was the first thing announced under this promise
  rather than excused from it, and the promise held through the whole 2.x line.** A task in
  `tests.mode: "tdd"` that is **not** `done` or `cancelled` must write each
  `tests.add` entry as `"<path>: <what it asserts>"`. **2.3.0** made an entry naming
  no file a **warning**, and its text named both the shape to write and the release
  the refusal would arrive in; **3.0.0** is that release — the entry is now a
  **finding**, and validation refuses it. Nothing that validated before 2.3.0 stopped
  validating inside 2.x — that was the promise, and the warning is what bought the
  time to act on it.

  **Why the interim was a warning and not a permanent softness.** The rule exists
  because of what the field is *for* at that mode: `/audit:task add` and `scope` put
  the path an entry names into the task's `files` precisely so `commit_scope` will
  allow the case file the task says it will create — and when the entry is prose
  there is no path to carry, so the permission was never granted and the task's own
  commit trips a scope the operator had just set. That was worth refusing, and 3.0.0
  refuses it. What a major release buys is the ORDER: announce, then enforce. A rule
  that only ever warns would be the softer answer this is not.

  **What the rule's shape bounds, and what it does not.** The schema stays
  permissive, so nothing about the field's *type* changed; `regression` and
  `gate-only` entries stay free prose, which is the shape most of them have; and a
  `done` or `cancelled` task is exempt, because its `tests.add` is a record of work
  already judged and a closed task's scope stays append-only — a line there would be
  permanent with no remedy. The repair for a live one is to name the file:
  `/audit:task scope <id> --tests-add "<path>: …"`.

  **And a plan written before the rule has a migration, which is what makes the
  announcement fair.** `plugins/audit/scripts/manifest/repair-tests-add.py <manifest>`
  reports every entry the rule reaches and, with `--apply`, rewrites the ones that
  already spell their path inside the sentence — putting that path in front and keeping
  the sentence whole. It will not guess one for an entry that names no file, or names
  several; those are listed with the task that holds them, because a wrong path in
  `files` is worse than a sentence. Announcing a refusal with no way through would
  strand every plan generated before it, which is the half of *announce, then enforce*
  that is easy to leave out. It runs on a manifest carrying only this finding, too:
  the finding this rule produces is excluded from the tool's own pre- and post-write
  checks, because refusing to touch precisely the plans it exists for would leave
  the announcement with no way through after all.

  **It reached this plugin's own workflow, and that was found by review rather than
  by the corpus.** Three prescriptions produced entries the rule warns about:
  `commands/bug.md`'s materialized fix task, `commands/init.md`'s finding-to-task
  step, and the `suggestedTests` the explorer agent returns as prose. All three now
  prescribe the `"<path>: <what it asserts>"` shape, so the workflow complies with
  the rule the plugin ships — and the honest reading of the earlier claim that "the
  only entries the rule reaches are already-settled tasks it exempts" is that it
  described the committed manifests **after** the shipped example had been edited to
  satisfy the new rule in the same change, and said nothing at all about the entries
  the commands generate. A rule measured only against a corpus is measured against
  half of its input.

  **A bug value the published schema refuses is the second announcement, and it
  arrives the same way.** `validate-manifest.py` checked a bug's required fields, id
  pattern, status and links but never a value's *type*, while
  `schema/audit-plan.schema.json` types every bug property — so the plugin's own
  validator, which every verb and gate runs, accepted bugs the published schema
  refuses (`files: "src/a.ts"`, `severity: 3`, `description: null`). Such a plan
  validated under 3.0.1, and this promise is what it validated under. So in the 3.x line
  each such value is a **warning** naming the field, the type it has, the types the
  schema admits, and **4.0.0** as the release that refuses it; 4.0.0 makes it a finding.
  The types are read from the schema file at validate time, and its patterns are read
  the way `ajv` reads them (ASCII digits; `$` is the end of the string), so what the
  warning names is what the published schema says for every keyword the bug item
  uses. That covers the id too: an id ending in a newline or spelled with a non-ASCII
  digit passed the id check in 3.0.1, and that check keeps its reading; the
  schema's stricter one reaches it as this same warning. The warning buys the time:
  the repair is to write a value the schema admits, and nothing that validated before
  stops validating inside 3.x. Not under this announcement: a value a check that
  already existed refuses (a malformed id, a status outside the vocabulary, a
  non-integer `ado.id`) stays the finding it was, and the schema adds no second line
  about that path, though a different path beside it (an integer `ado.url`) is still
  its own warning; a schema the plugin cannot read at all is a finding from the
  command that loads it, because that is a broken install rather than a plan; and a
  schema keyword the validator does not interpret is at most a warning, because that
  fault is the plugin's — the build refuses to ship a schema whose bug item uses one.

  **The rest of the plan is the third announcement, made the same way.** The published
  schema is now applied to the whole plan, by the reader that types the bug values
  (`scripts/manifest/_json_schema.py`), so a value only the schema refuses anywhere in
  the plan — a `null` title, a status off its enum, a `priority` of `0`, a key where
  `additionalProperties` is `false` — is a **warning** in 3.x naming **4.0.0**, and 4.0.0
  makes it a finding. `validate-manifest.py --strict` gives that 4.0.0 reading today: it
  exits 1 exactly where `ajv` rejects the plan. Two refusals are not part of this
  announcement, because no plan that carried them ever validated: a list or object
  `id` on a phase, task or bug used to raise out of the validator, and is a finding
  naming the field; and an `ado.id` written as an integral float (`7.0`) stays the
  finding it was, though draft 2020-12 admits it, because the readers that index a link
  by its id skip a non-int one — the finding says so.

  **A broken install refuses a write; it does not only warn.** A schema the plugin
  cannot read — missing, unparsable, not an object, holding a `$ref` that names nothing,
  or with a bug item that resolves to no properties — is a finding from the command
  that loads it. The `audit-task.py` verbs, `set-priority.py`, `derive-phase-gate.py`,
  the panel's settings save and the proposal verbs bind the loaded schema
  (`_manifest_rules.bound_validator`, or `audit-task.py`'s own `_validator`), so that
  finding refuses their write. **The split, stated rather than hidden:** a consumer that
  hands the rules no schema meets the softer reading — the rules read the plugin's copy
  themselves, and a failed read is a warning — and that still includes some writers:
  the merge driver (`merge-manifest.py`), `repair-commits.py`, `repair-tests-add.py`,
  `migrate-json-encoding.py` and `migrate-manifest.py`. On a broken install those can
  still write a plan no schema was checked against, and say so as that warning.

  **A plan file that writes a key twice breaks this promise in 4.0.0, a major, and
  with no warning release before it.** JSON leaves a name written twice in one object
  to the reader: RFC 8259 says the names within an object SHOULD be unique, and that
  when they are not, implementations differ in which value they report. Through 3.9.0
  every reader here took the last copy, validated it, and every save wrote that one copy
  back — so an unrelated verb rewrote the file with the other copy gone, and from then
  every reader answered from whichever came last, a green repeated over a newer red
  included. Now every plan file is parsed through one door in `_manifest_io`: a read
  that answers from the plan refuses the file, naming it, the JSON pointer of each key
  and the hand step; every save refuses to write over it; `validate-manifest.py` names
  every key written twice in the index and in each shard as a finding (exit 1) rather
  than validating the last copy. **The way through is one hand edit**: delete the copy
  that is not meant, and the file reads and saves as before. **Why no warning first**,
  which is the order the two announcements above kept: a warning leaves the silent save
  in place for the whole minor line, and that save is the loss — a copy dropped unsaid,
  which no later release can restore. **Who it reaches**, read off the writers rather
  than assumed: every writer of a plan file in a released plugin serialises a Python
  dict (`_manifest_io.json_document`), which cannot hold a key twice, so no verb wrote
  this shape. A merge did: a person resolving a conflict by keeping both sides' lines,
  git's own line merge on a clone with no merge driver, and the driver's fallback to
  that line merge when the record merge could not run — a clean line merge of two sides
  that each added one key in a different hunk holds it twice. The driver now refuses a
  side holding the shape and writes such a line merge as one conflict block. **A merge
  whose BASE writes a key twice can stop where 3.9.0 finished it clean**: the base's
  value there is unknown rather than guessed, so a side that changed it, or deleted the
  record holding it, is a conflict even when the other side kept it — keep by hand the
  side meant, and the merge completes. A plan
  that writes each key once reads and saves byte for byte as before;
  `tests/test__manifest_io.py` (`kt7`) holds that over this repository's plan, the
  shipped example and the starter.
- **A manifest key a released version READS keeps being read** — the promise the
  config section below makes about a config key, made here for the same reason: the
  manifest is a file you wrote. `phases[].adoTracked` is the newest one. A phase
  carrying `adoTracked: false` stays off the Azure DevOps board `/audit:sync` pushes
  to, and its tasks with it; **absent keeps meaning tracked**, which is what makes
  adding the key free — a plan that never writes it behaves exactly as it did before,
  so it is a minor. Ceasing to read it, or reversing what absence means, is a major.
- **`meta.commit.coauthor` is under the same promise, and absence still means no trailer.**
  It is read as the plan asking for a `Co-Authored-By` trailer on a task commit; unset or
  blank asks for none, exactly as before, so a model the usage ledger records never starts
  putting one on a plan that did not ask. **What changed is whose name the trailer carries:**
  set, the trailer names the model that start's writer session ran on, read from its record
  on the task (the usage ledger's reading of that start's executor when no session record
  names one, and the run says so on a `degraded:` line only when it fell back to the ledger), and with nothing recorded there is none — the line's own text is no longer written, because it named
  whichever model somebody typed, which was a false authorship claim whenever another one did
  the work. That correction is the fix of a wrong claim, not a dropped key. A `--state`
  commit, which carried the line when it was set, now carries no trailer: it holds the plan's
  record, which no model wrote. The trailer's spelling is not promised.
- **`meta.merge` is under the same promise, and absence is the load-bearing half.**
  Three booleans — `auto`, `removeWorktree`, `deleteBranch` — decide what phase
  sign-off does once every task is done. **Absent reads as ON, per key rather than
  per block**, and that is what makes adding them free: a plan that never writes the
  block behaves exactly as it did before, and a plan carrying `{"auto": false}`
  still removes the worktree and deletes the branch, because the three answer
  different questions. Ceasing to read a key, or reversing what its absence means,
  is a major. `meta.developmentBranch` was already read and stays read; what is new
  is that `phases[].parentBranch` overriding it is now settable from the panel, which
  changes no meaning.
- **`testEvidence` is under the same promise, and is deliberately three keys.**
  A task or a phase may carry `{runId, status, at}` pointing at the run that last
  exercised it. **Absent means no run has been recorded** — never "failed" — which is
  again what makes adding it free. It is a **pointer**, not the truth, and **in 4.0.0 it
  stops meaning a cache of the evidence file**: it names the subject's own record
  (`lastRun`, below), or for a done task the run its commit's trailers name (section 3);
  a pointer an earlier release wrote names a row in the evidence file, which is still
  read. Deleting the block is still always safe, and
  `runId` is **opaque** — its format is not a schema and must not be parsed. What is
  promised is that the key keeps being read and that absence keeps meaning what it
  means. `status` **may gain members** — that is the standing "an enum gains no
  members" exclusion below, and code switching on it needs a default arm.
  The **contents of the evidence file itself are not promised**, for the reason the
  usage ledger's NDJSON fields are not: it is a record this plugin writes and
  re-derives, and the manifest block is the interface.
- **`lastRun` is an additive key on a task and on a phase**: the newest recorded run of
  that subject, whole, written by `run-test-gate.py --record` in the same locked write as
  `testEvidence` - which stays the pointer and is derived from it. A plan without it
  validates and reads exactly as before, and absent means what `testEvidence`'s absence
  means. **It does not move which source a verdict is read from**: a done task's verdict
  is still read from its commit's trailers (section 3) where the commit carries them, and
  otherwise from `testEvidence`; `lastRun` is the run the pointer names, not a third
  opinion beside them. What is promised is the key's name, that `runId`, `status` and `at`
  in it are the values `testEvidence` caches, and that it is replaced rather than appended
  to. Its other fields are not promised yet - they follow the evidence row's, which this
  document leaves out - and a reader of them needs a default arm; `repeatedRunUnread`, which
  says a repeat's source run could not be carried, is one of them and is additive.
  **Which lock the write takes changed, and a user can see it.** The record, the pointer,
  `--reconcile` and the evidence boundary now take the plan-file lock every verb takes
  (`index`) instead of the phase lock: a phase another session holds no longer refuses a
  gate's record (it used to wait, then exit 3), a lock held by hand on `index` by another
  session now does, after the same wait, and a verb that reaches the plan while a record is
  being written waits for that one write inside its own lock wait. `--reconcile` now also
  rewrites `lastRun` from a ledger row newer than it, so after it the pointer and the record
  name one run - which is what the promise above says.
- **`phase.ci` is an additive key**: the phase's newest CI run, written only by
  `full-gate.py --ci-run` (and, for a run not listed or listed and not readable,
  `--ci-unreported`), which the drive runs at a cadence close and just before the
  sign-off commit. A record `--ci-unreported` wrote may carry `runId` with a `basis` and no
  `conclusion`: the list named the run and reading it failed. A plan without it validates and
  reads exactly as before; absent means no run was recorded - CI is not configured, or the phase
  was never pushed. What is promised is the key's name, that `sha` is the head the run graded
  and `at` when it was read, that a concluded run carries `runId` and `conclusion`, that a run CI
  had not concluded carries `basis` and **no** `conclusion` (never a default one), and that the
  record is replaced rather than appended to. `conclusion` holds GitHub's own word and **may
  gain members**, so a reader switching on it needs a default arm. No reader of a phase -
  `/audit:status`, the report, the release guard - reads the key yet, so nothing a user sees
  moves with it.
- **`phase.drive` is an additive key, so adding it was a minor release**: the drive's newest
  stop at a decision and its newest answer, written only by `drive-phase.py` through the
  plan's locked write. `stop` carries `at`, `decision`, `subject`, `basis` and `options`, and
  holds the decision under `parked` while it waits, written without machine paths as every
  committed plan value is; `answer` carries `word`, `reason` and `at`. A plan without it validates and reads exactly as before; absent means the drive
  never stopped at a decision on that phase since the key existed. Each record is replaced,
  never appended to, and two branches that each wrote one merge to the later of the two by
  its `at` (`_manifest_merge.MERGE_UNITS`). What is promised is the key's name and those
  fields; `decision` and `word` are the drive's own vocabulary and **may gain members**, and
  `parked` is the drive's own account of the decision, which no other reader may rely on.
- **A stored terminal phase status keeps winning, and `done` is also DERIVED.** A phase
  carrying `status: done` or `status: cancelled` reads exactly that. Otherwise it reads
  `done` once every task is terminal, `review.status` holds a sign-off verdict (`passed` or
  `skipped`) and, for a phase with a `branch`, `mergedAt` is set - which is what
  `/audit:phase signoff` and `close-phase.py` write between them. Each then also STORES the
  status it derives, and `/audit:task done` stores a linked bug's derived `fixed` and `fixedIn`:
  that is additive - a value the derivation already answered is now also written down, for the
  readers that do not derive - and it changes nothing about which value wins, because a stored
  terminal status and a person's `wontfix`/`not_a_bug` still win inside the derivation, so no
  write moves a value away from what the derivation answered before it. A stored value then no
  longer follows a later change to its inputs, so the paths that make one move it too:
  `audit-task.py reopen` refuses a task whose phase is signed off, and `repair-commits.py --apply`
  clears a `fixedIn` holding the commit it clears. A plan carrying the
  older, stale values keeps reading correctly through the derivation; `validate-manifest` warns
  about them (a warning, never a finding) and `audit-task.py settle` stores them. Reversing that
  precedence, or ceasing to read a verdict as sign-off, is a major. What is not promised is the
  wording surfaces use for the state in between ("sign-off due"), under the standing exclusion
  for a command's wording below.
- **A cancelled task keeps its `bugId`, and the bug it was for reads `triaged`.** The reciprocity
  rule between a task's `bugId` and a bug's `taskId` no longer applies to a task whose status is
  `cancelled`: such a task may name a bug that names another task, so a plan valid before stays
  valid and only more is accepted. A bug stored as `in_progress` whose `taskId` names a cancelled
  task DERIVES `triaged`, and `audit-task.py settle` stores it under the index lock; a reader
  never rewrites the stored value, a stored `open` or `triaged` is unchanged, and a person's
  `wontfix`/`not_a_bug` and a done fix task (`fixed`) read exactly as before. `/audit:task
  cancel` and `amend` leave the cancelled task's `bugId` in place. `cancel` also STORES what the
  derivation reads - the bug's `taskId` cleared, a stored `in_progress` stored as `triaged` - which
  is additive in the sense the status bullet above uses: no bug reads differently for it. Reversing
  that, so that a cancelled link is held reciprocal again, is a major.
- **`meta.phaseGate` and `meta.gateBudgetMs` are under the same promise, and absence keeps
  meaning today's behaviour byte-for-byte.** With no `meta.phaseGate` at all, a new phase's
  default gate is every `meta.buildCommands` key, in `buildCommands` order — exactly what
  `/audit:phase add` wrote before either key existed. `phaseGate.always` alone only REORDERS that
  default, putting the named keys first; it drops nothing on its own. With no `phaseGate.exclude`,
  nothing is dropped from the default either. With no `meta.gateBudgetMs`, nothing is graded on
  cost — `/audit:doctor`'s gate-economy row says so as an OK, never as silence. **A task's derived
  gate reading `meta.phaseGate.always` when its own files name no suite to narrow to
  (`tests.gateBasis: gate-only-no-suite`) moves no promise on this list either**: a NEW task's
  derived gate has never been a promised value — only a manifest key a release *reads* is, and
  the derivation this adds is one more shape that reading takes.
- **`meta.phaseGate.mode`, `meta.coupling`, `phase.testGateDerived` and `phase.testGateBasis` are
  under the same promise, and each absence is its own documented reading, never a gap.**
  **`mode` absent means no PHASE-level derivation is ever computed** — `always`/`exclude` alone
  still shape the wide gate exactly as they did before either key existed, and no narrower gate
  is ever asked for. **`meta.coupling` absent means no learned arm contributes** — a derivation
  still runs on `tests.add`, the import-graph listing, changed files and the last recorded
  failure alone, which is exactly today's behaviour for a plan that has never coupled a test to
  a source by hand. **`phase.testGateDerived` absent means `run-test-gate.py` prints no NARROWED
  line and grades no derived-mismatch `could-not-run`** — a run against a phase that has never
  derived a gate reads exactly as it did before either key existed. **`phase.testGateBasis`
  absent means the undeclared default** — the same reading `tests.gateBasis` carries at task
  scope: nothing has narrowed the gate and there is no reason string to read.
  `derive-phase-gate.py` writes `testGateBasis` together with `testGateDerived`, so the two
  are absent or present as a pair. Ceasing to read any of the
  four, or reversing what its absence means, is a major.
- **`meta.fullGate`, `phase.mergedHead` and `phase.mergedHeadAt` are under the same promise,
  and each absence is its own documented reading, never a gap.** **`meta.fullGate` absent means
  this plan names no third place at all** — no phase is ever provisional for lack of one,
  `run-test-gate.py --full` refuses rather than measuring nothing, and the
  `provisional`/`stale-full-run` status conditions are inert on every surface that grades them.
  **`phase.mergedHead` absent means ancestry cannot be asked at all**, so a merged phase reads
  `unknown` rather than `provisional` — a specific gap this plan has no way to measure is never
  claimed in its place. **`phase.mergedHeadAt` absent means `mergedHead` is the recovered
  commit** described next, and `stale-full-run` measures from `mergedAt`; present, it means
  `mergedHead` was recorded after the fact, and `stale-full-run` measures from it instead.
  `phase.mergedHead` is written into a plan only by `close-phase.py` (the demo generator stamps
  its own fixture); a plan that never adopts the third
  place behaves exactly as it did before any of the three existed. Ceasing to read any of them,
  or reversing what its absence means, is a major.
- **`phase.fullGateRuns` is under the same promise, and adding it was free.** It is written only
  by a recorded full run, on a plan that declares `meta.fullGate`, so a plan with no third place
  never carries it and is byte for byte what it was. **Absent means the plan holds no full run
  for that phase**, which reads exactly as no recorded run did before: its answer comes from
  whatever ledger rows exist, and with none it is `provisional` (or `unknown` with no
  `mergedHead`). What it holds is a run's id, moment, head and the count and digest of the
  commands it ran, never a verdict: whether the phase is whole is asked of git again on every
  read, against the `meta.fullGate` declared then. A held value this build does not recognise
  certifies nothing and is named in the basis. Ceasing to read the key, or reading a verdict
  from it, is a major.
- **`phase.mergedHead` keeps two readings, and `phase.mergedHeadAt` keeps telling them apart.**
  Without `mergedHeadAt`, `mergedHead` reads as the commit recovered from the parent's
  first-parent chain as the one that brought the phase branch's tip in. With `mergedHeadAt`, it
  reads as the parent's head at that moment, recorded with the branch gone and held to every task
  commit the phase records — and nothing more is proved: a wrong parent that holds every recorded
  task commit passes that check, and it says nothing about work no task recorded. What is
  promised is the pair of readings and which key selects one — never which commit a given close
  will find.
  **The caveat is historical, and it is narrow.** No released version wrote `mergedHead` at all
  (the key first appears under *Unreleased* in `CHANGELOG.md`), but a plan written by an
  unreleased build from before `mergedHeadAt` existed may carry an unmarked `mergedHead` that is
  the parent's head at close time rather than the recovered commit, and `close-phase.py` never
  replaces a head already recorded.
- **`meta.muted` and `meta.coupling[].lastCaught` are under the same promise, and each absence
  is its own documented reading.** **`meta.muted` absent means nothing is quarantined** — every
  failing step fails the run exactly as it did before the key existed. **`lastCaught` absent
  means the coupling has not been caught since it was learned**, so `/audit:doctor` ages it from
  its `learnedAt`; `lastCaught` is written only by `audit-task.py couple --caught`, never moved
  back to an earlier moment. Ceasing to read either, or reversing what its absence means, is a
  major.
- **`meta.defaultSkills` is under the same promise, and adding it was free.** It is a new
  optional key: a plan that never wrote it resolves every task's skills exactly as it did
  before, byte for byte. **`meta.defaultSkills` absent or `[]` means the plan names no
  plan-wide default**, and when it is present its names load first — before the area's skills
  and the task's own, deduped at the first mention — so the one thing that changes for a plan
  that writes it is which skills a phase with no `area` resolves. An explicit
  `task.skills: null` still opts a task out of the plan default as well as the area's.
  Ceasing to read the key, or reading it after the area's skills instead of before them, is a
  major.
- **An area's `root` now adds its `skills` to every task declaring a file under it, and that
  is additive resolution, not a reinterpretation.** After the phase's tagged areas and before
  `task.skills`, a task now also loads the `skills` of every registered area whose `root` holds
  one of its declared files, in registry order and deduped at the first mention. A plan whose
  untagged phases declare files under a registered root therefore loads MORE skills after an
  upgrade; no skill it loaded before is dropped, and the skills it loaded before keep their
  relative order. A task opts out with `task.skills: null`, which still stops every level and
  resolves to none; there is no opt-out for this level alone. An area without `root`
  contributes nothing at this level. Ceasing to read `root` here, or letting a file-root area
  outrank a tagged one, is a major.
- **An expired mute is a warning, never a finding.** Every mutating verb refuses a plan that
  already carries a finding, and the default status gate fails on one, so a finding triggered by
  a date would freeze every verb — including `unmute`, the verb that lifts it — and fail every
  default CI gate on the morning the mute expires. The enforcement is the runner, which stops
  honouring an expired mute so that failure blocks again on its own. A mute naming no bug in
  `bugs[]` is a finding from the moment it is written. Turning expiry into a finding is a major.
- **The `provisional` and `stale-full-run` status conditions are opt-in, and `DEFAULT_GATE` is
  unchanged by their addition.** `--fail-on` is what turns either on; a plan that has never
  declared `meta.fullGate` or recorded a full run fails no build over a condition it never
  asked for.
- **`unknown-full-run` is an additive `--fail-on` condition, outside the `--gate` default.** It
  trips on a merged phase whose full-run answer is `unknown` — no `mergedHead` recorded, git
  unable to answer ancestry, or a ledger that could not be read — and no existing gate changes
  verdict by its addition: `DEFAULT_GATE` does not hold it, `provisional` still never counts an
  `unknown` phase, and a plan with no `meta.fullGate` never trips it. **The ledger arm, restated
  for 4.0.0**: the ledger it reads is the evidence directory's rows — the frozen rows earlier
  releases wrote, since no recorded run appends one (a full run is the plan's full-run record,
  `meta.lastFullRun`) — and the arm trips, as before, when a file there could not be read in
  full, because a full run may sit on the line that read lost. A ledger deleted whole is not unreadable: the
  phase then answers from the full runs it holds in the plan (`phases[].fullGateRuns`).
- **The evidence row's `outcomeBasis` and `derivedGap` step keys are additive.** A row written
  before either existed carries neither key, which is the true reading for it, and a passed
  step's row is unchanged.
- **The evidence row's `part-reused` `verdictSource` word and its step key `reusedFrom` are
  additive.** A row whose gate repeated some steps and measured others says `part-reused`
  beside the existing `reused` (and absent, which still means measured); each copied step
  carries `reusedFrom` naming the run it repeats and no `durationMs`. A reader switching on
  `verdictSource` needs a default arm that shows an unknown word as itself. A row written
  before either existed carries neither, which is the true reading for it.
- **The evidence row's `selectionMs` key is additive.** It is how long a recorded gate run
  spent choosing what to run before its first step. A row written before it existed carries
  none, which `_evidence_io.selection_ms` reads as not recorded, never as zero. `durationMs`
  keeps its meaning, the steps alone, so every reader deciding on it answers as before.
- **A task's `timing` key is additive.** A plan that never writes it validates and behaves
  exactly as before: the validator asks nothing of a task without it, and absent means
  "nothing measured", never zero. `/audit:task start` writes `timing.firstStartedAt` once
  and no later start moves it; `move`, `reopen` and `cancel` carry the record unchanged. A
  stage's `kind` **may gain members** under the standing enum exclusion below, so a reader
  switching on it needs a default arm. The `timing` block of `/audit:status --json` **may gain
  keys** and keeps the ones it has. `--gate` reads no timing figure, only the validator's
  verdict on the record: a malformed record is a finding, so the default `invalid` condition
  can trip on it, as on any other malformed key. The record's `traceId` and a stage's
  `endedAt` and `reason` keys are additive too: a record without them validates as before,
  and `traceId` is written only with the first start, so a task started before the key
  existed gets none later and its readers derive the same id from its id and first start.
- **A phase's `stageTiming` key is additive.** A plan that never writes it validates and
  behaves exactly as before. The key name is promised; each entry is `kind`, `startedAt`,
  `endedAt`, `seconds`, `basis` and, when the step ran at a known commit, `head`. `seconds` is
  measured from the two stamps and never defaulted: a step that did not run, or whose length
  was not measured, has no entry rather than one of 0. `kind` **may gain members** under the
  standing enum exclusion below, so a reader switching on it needs a default arm.
  A `decisionOpen` entry is derived from the journal's stop and answer rows and written when
  the answer is, with the rows' own stamps; with the journal switched off there is none.
- **`held` is an additive task status, with the `hold` and `release` verbs.** A held task
  carries its reason in `blockedReason`, is skipped by the ready set, is not counted by the
  gate's `blocked-tasks` condition and is not read as finished work by readiness, so a task
  waiting on it keeps waiting. A plan that never holds a task validates and behaves exactly as
  before: no existing status changed its meaning, and the new word is appended to the enum under
  the standing exclusion below, so a reader switching on a status needs a default arm. The one
  new validator rule asks a held task for its reason; no other task is asked anything new.
- **A ledger written before the evidence rows were hash-chained keeps verifying.**
  Rows now carry `prev` and `hash`; rows written by an earlier release carry neither,
  and `audit-journal.py verify` reports those as a **counted warning naming what is
  unprotected — never as tampering**, so upgrading does not turn a project's record
  red. That grading is the promise, not the row shape: what is *not* promised is that
  the two keys keep their spelling, and what stays a finding either way is an
  unchained row appearing *after* a chained one in the same file, since without that
  the chain would be opt-out. The verdict a record reaches is the thing to depend on;
  the bytes it reaches it from are not.

- **`meta.trailSince` is an additive key.** It is the time from which the plan claims a complete
  audit trail. `audit-task.py start` stamps it when the plan has none and leaves it alone
  afterwards (on a sharded plan that first start writes the index too). `audit-task.py
  trail-since` moves it and appends a `plan.trailSince` journal row. Merging two branches takes
  the one side's value when only one changed it, and the earlier one when both did. A plan
  without it validates, and a missing journal row is then a warning, never a finding. The
  `trail-gap` gate condition is opt-in through `--fail-on`.

### Not promised

- **That a recorded gate verdict is repeated rather than measured.** A task or phase run of
  `run-test-gate.py` repeats a verdict only from a run its caller names with
  `--reuse-only RUNID:DIGEST` - the run id and the `record` digest the recorder printed when
  it wrote that run. A row whose identity matches but which nobody named is measured, and
  the run says so; a plan written before this rule repeats nothing it used to repeat by
  identity alone. Reuse saves time; it was never part of what a verdict means.
- **That newer releases add no keys.** They will. Your reader must tolerate keys it
  does not recognise, exactly as the plugin tolerates yours.
- **Forward compatibility.** A manifest written by a newer release loads on an older
  one because unknown keys are tolerated — it is not *promised* to, and the older
  release will not act on what it cannot see. The promise runs one way: forward in
  time, never backward.
- **The text of findings and warnings.** They are prose for a reader — on the terminal
  and inside a `--json` block alike, and the block's grouping of them is prose too.
  Parse the exit code — the validator's own `--help` states which code means what —
  never the wording.
- **The WORDING a command uses to report on a key it reads.** `/audit:sync status`
  sorts the manifest's items into classes and `/audit:sync push` prints what a run
  will skip; a later release may relabel a class, add another, or lay the table out
  differently, the same way findings above may be rephrased. What is promised is that
  the key keeps being read and that absence keeps meaning what it means. Anything
  automated reads the manifest, never the table.
- **The file names inside a sharded manifest's phase directory.** They are an
  implementation of the layout, reached through `_manifest_io`, not an interface.
- **That an older plugin reads an id a newer one mints.** From the release that
  introduced branch-suffixed ids (`BUG-12-k7m`), those ids validate, and every id an
  earlier release minted still does - the widening is additive. An EARLIER plugin's
  validator refuses a suffixed id, so a team upgrades together rather than one clone
  at a time.
- **That an older plugin accepts a plan carrying a `held` task.** From the release that
  introduced the word the plan validates; an EARLIER plugin's validator refuses a status
  outside its enum, so a team that holds a task upgrades together rather than one clone at a
  time. Nothing here asks an older plan to change.
- **Nothing about undoing a layout change beyond what `/audit:layout` does.** It moves
  in either direction (`/audit:migrate` is its old name). A layout is a *choice*, not
  an upgrade: a single-file manifest never goes out of date.
- **That an enum gains no members.** A new task status, a new gate name or a new
  branch type is additive, and code that switches exhaustively over one of them
  should have a default arm.
- **That the tests word `/audit:status` prints stays inside the `testEvidence.status`
  enum.** `unreadable` is the run-record read's word for a task or phase whose own
  `lastRun` cannot be read: the table, the phase head line and `--json`'s
  `testEvidence` (`byStatus`, and a `failing` row that also carries `file`, `field` and
  `why`) give it instead of the pointer's word. It is additive under the rule above, and
  nothing promised a reader of that payload a closed set. It is never written into the
  plan, so a pointer spelling it is still an unrecognised word. `failing-tests` and
  `no-test-evidence` trip on such a subject; neither is in `DEFAULT_GATE`, and the
  validator and `/audit:doctor` still report the record as a warning, so the default
  gate's verdict over a plan holding one is what it was.
- **That a cancelled subject's evidence pointer still trips a test-evidence
  condition.** A task or phase whose own status is `cancelled` will never be signed
  off, so its `testEvidence` pointer is history: it trips neither `failing-tests` nor
  `no-test-evidence`, and `--json`'s `testEvidence` lists it under `leftOutCancelled`
  instead of `failing`, `noVerdict`, `unrecognised` or a gap class. This turns a gate
  that refused such a plan into one that passes it, so it is stated here rather than
  left to the gate's output: the gate's text names each subject it left out and why,
  and the pointer itself stays on the record. The subject's workflow status decides
  it, never the pointer's own word, so a `cancelled` run recorded on a task still in
  progress trips `failing-tests` as before, and a pending, in-progress or blocked
  subject's red is never left out.
- **The CONTENTS of a cache block the plugin writes for itself.**
  `meta.ado.hierarchy`, `meta.ado.parentCandidates` and `meta.ado.connection` are
  cached *evidence*, re-derived by the `/audit:sync` subcommand that owns each one —
  so the block may gain fields, and a value inside it (which auth path answered, how
  a `basis` sentence is phrased) may be spelled differently in a later release. The
  promise that holds is the one every cache here already states about itself: each
  carries a `fetchedAt` and a `basis`, and deleting the block is always safe, because
  absent means "never fetched" and every reader is written to that. Do not build a
  tool on a cache's interior; re-run the command that writes it.
- **A task's `sessions` record, key and contents alike.** It is the step driver's own
  account of the sessions a task's current start ran - each one's role, session id,
  model, dispatch sequence, round, cost, record and stream - written only by
  `drive-phase.py`, replaced whole by every new start, and read back by the same driver
  to resume a session. It is listed here rather than promised because the driver is its
  only reader and its shape follows the driver's needs: an entry may gain or lose fields,
  and a path in it is a scrubbed pointer the driver never opens. Adding it was additive -
  a plan without it validates and reads as before, and absent means no session of the
  current start was recorded - but nothing outside the driver should read it; the
  task's notes name each session in prose, and `timing` carries their lengths.
- **A task's `writerClaim` record, key and contents alike.** It holds the writer's
  (executor's) return for the task's current start - its claims, red-first proof and
  changed paths - with the round, the moment it was recorded and the declared-work digest
  and files it was stamped on. Only `audit-task.py file-return --role executor` writes it
  (the drive's own filing reaches it with the session's last message; `drive-phase.py submit` was removed in 4.0.0), each filing
  replacing it, and the commit, `done`, the reviewer's brief and the drive read it back.
  It is listed here rather than promised because those readers are the plugin's own and
  its shape follows what they ask; the schema marks it `readOnly`. Adding it was additive -
  a plan without it validates and reads as before. What IS kept: an executor return FILE a
  start filed under `returns/` before the record existed is still read, through the
  journal row that filed it, by every one of those readers; and `file-return --role
  executor` keeps taking the return on stdin as before - what changed is where it lands,
  and that a return carrying no declared-work digest has one taken by the verb, so a
  return typed straight into it is recorded bound as the drive's is. A reviewer's return
  return gains a `reviewedRecord` field naming the record it reviewed, added by the verb; a
  reviewer return filed without it is still read, said as not compared.
- **A task's `reviewerRecord` and a phase's `reviewerRecords`, keys and contents alike.**
  They hold the reviewer's return - the task reviewer's for the task's current start, the
  phase reviewer's once per head - with the moment it was recorded. Only `audit-task.py
  finding --role reviewer` writes them (`file-return --role reviewer` reaches the same
  write), and triage, `done --commit`,
  sign-off, `close-phase.py` and the drive read them back. They are listed here rather than
  promised for the reason `writerClaim` is; the schema marks both `readOnly`. Adding them
  was additive - a plan without them validates and reads as before. What IS kept: a
  reviewer return FILE filed under `returns/` before the records existed is still read, by
  every one of those readers, and a phase record is read under the name that file would
  have had, so a read set or a settlement written over the file names the record too.

## 2. The config keys — `.claude/audit.config.json`

Every key is optional, unknown keys are accepted, and an absent file means the
documented defaults. `plugins/audit/schema/audit-config.schema.json` is where the
keys are published and the
[plugin README](plugins/audit/README.md#configuration-claudeauditconfigjson) is the
per-key table; `plugins/audit/scripts/config/_config_rules.py` is what actually runs,
and it is the authority when the three disagree. On **which top-level keys exist** they
can no longer disagree quietly: `_config_rules.config_vocab_drift()` compares that
module's key set against the schema's root properties, against the README's table and
against the hooks' own defaults, in both directions, and a gap fails the build naming
the surface and the key. Below the top level nothing compares them, so the promise
below stays phrased over **a key the plugin reads**, not over a list — the wording that
is still true of a nested key.

### Promised

- **A key a released version reads keeps being read.** Nothing you have written into
  this file stops working inside the major line. The precedent is already in the
  tree: `enforce` was superseded by `planGate` and is still honoured.
- **Absence keeps meaning the documented default.** Adding a key never changes
  behaviour for a config that does not set it, so an upgrade cannot alter what your
  repository does by introducing a lever you have not touched.

  **`portability` broke this promise once, on purpose, and that is why 2.0.0 is a
  major.** It ships as `"strict"`, which means a repository that has never written the
  key gets a control panel that offers only the skills a clone would load and refuses
  to write any other name into the plan — an edit that worked the day before the
  upgrade. Nothing about the manifest changes and nothing already written stops being
  read; what changes is what the panel will accept next. It was shipped strict rather
  than advisory because the defect it prevents is silent on exactly the machine that
  causes it: on the author's laptop every name resolves, so every warning tier reads
  as green there and the cost is paid by whoever clones. Set `"warn"` to keep the
  diagnosis and lose the refusal, or `"off"` to restore the previous behaviour
  exactly.

  **`audit-task.py add` without `--skills` breaks it for a flag rather than a key, and
  is recorded here as the same kind of exception.** An unchanged `add` call that names
  no skills used to write `skills: []`; it now writes the skills the proposer finds for
  the task's files and subject that a clone would load, and prints the rest with an
  offer to vendor them. `add --from-file` does the same for a batch task with no
  `skills` key, a fix task also inherits its source task's skills, and materializing a
  parked phase gives a task carrying no skills the same proposals. Pass
  `--no-skill-proposal` to keep the old result exactly; `--skills ''` also writes `[]`.

  **`review.perTask` breaks this promise a second time, and ships in a minor release
  by the maintainer's decision** — a recorded exception to the rule that a changed
  default is a major. It ships as `"phase"`, which means a repository that has never
  written the key no longer has a reviewer run on every task: `audit-task.py done --commit`
  records the task's intent as `deferred` and refuses every `--intent` word (a fix task
  `add --fixes` recorded closes only `not-asked` with its basis); the phase review
  answers each task at sign-off, in a `tasks` array it records with `finding <phaseId>
  --role reviewer --head <sha>` (`file-return` with the same arguments records the same; a
  brief now adds `--shown`, the tasks it showed, which the
  verb records beside `tasks` as a `shown` list so the next round leaves them out; the flag
  is optional, and a return filed without the list — by an older plugin — reads as its
  `tasks` entries alone, as before); and `/audit:phase signoff` — under `--verdict skipped`
  as under `passed` — and `close-phase.py` at its own merge refuse while a task that
  records a commit lacks its three answers bound to that commit. `close-phase.py` asks
  the plan it is handed, the copy on disk in the worktree holding the branch and the copy
  the branch tip carries in; it refuses a tip whose copy records no sign-off verdict, and
  one whose copy it cannot read when the plan is versioned (inside the git root, not
  ignored, committed at the parent or at `baseRef`) - a plan git never commits is asked
  through its copy on disk. Sign-off, by the driver or by hand, also refuses while a
  filed phase return holds a `diverges`, `cannot-tell`, `not-proved` or `flagged` answer
  the driver's `--answer accept --reason` has not settled, and that stop on a phase intent
  holds under every `review.perTask` value. So does `close-phase.py`'s: under every
  `review.perTask` value it refuses to land a phase whose filed phase return - in the
  evidence of any worktree git lists, at the branch tip or on the target branch - holds such an answer, or
  will not parse, while the tip's copy of the plan records no sign-off verdict (the copy
  on disk, for a plan git never commits). A verdict covers what its sign-off read, wherever
  that sits: the sign-off verb records on the phase review the content signature of every
  filed phase return it read - its checkout's evidence and the branch tip's committed
  returns - in `review.readReturns`, and `close-phase.py` gathers every filed phase return
  it can reach (the evidence of every worktree git lists, the branch tip, the target
  branch's committed tree) and refuses one holding such an answer whose signature is not in
  that set, unless a known checkout's driver settlement settles that answer - a settlement
  binds the answer's content, not the return's name: the driver records the signature of the
  return it settled beside the answer's key, a return under the same name with another
  signature is not settled by it, one under a name the verdict read is refused whatever any
  record says, and a settlement an earlier plugin recorded by key alone settles nothing on
  this path, the triage asking the answer again so its accept records the signature. The
  sign-off verb reads the same settlement records the landing does, those of every worktree
  git lists and does not report prunable. A return filed after the
  verdict - in a sibling worktree, in the parent's checkout, in the signing checkout after it
  switched branches, or brought to the tip by a merge - is refused; a copy of a return the
  verdict read lands wherever it sits. **That guarantee needs a sign-off taken by a plugin that
  writes `review.readReturns`.** A verdict recorded without it - by an earlier plugin - is
  read the earlier way, by where each return sits: a tip's verdict settles the returns the
  tip commits and the ones in the checkout holding the branch, a verdict on a copy on disk
  that checkout's own, and a return in a checkout that reading does not name, or filed in
  the signing checkout after a switch away and back, is not seen. The field is optional:
  a plan without it validates and lands as before. `finding <phaseId> --role reviewer`
  refuses a phase return only where the copy of the plan it reads records a sign-off
  verdict. A task that no longer records its commit, a merge made by hand
  or through a pull request, and who filed the phase return are outside that refusal;
  the plugin README's followed table names each, with the evidence left afterwards. A phase already under way when the plugin is
  upgraded reads the new default too, unless it recorded a `reviewPerTask` value, which
  no older copy wrote — so its tasks closed by a per-task reviewer are owed the phase
  review's answers before it lands. It was shipped as the default because a reviewer per
  task is a cost paid on every task that a plain session does not pay
  (`docs/research/pipeline-cost-design.md`, C14), and every answer the per-task review
  gave is still given, bound to the same commit; what moves is when, before the merge
  instead of before the commit. Set
  `"always"`, before upgrading if a phase is in flight, to restore a reviewer per task. It
  does not restore the previous behaviour exactly: a close under `always` is still held to
  the filed-return rule in *closing against a commit with no review behind it* below, and
  `start`, `done` and `signoff` refuse a `review.perTask` value outside the vocabulary
  wherever neither the task nor its phase records a key.

  **The shipped default now spends a reviewer session on a task whose red-first did not
  prove.** Under every `review.perTask` value, `"phase"` included, the step driver gives a
  task whose red-first did not come back `proved` (`could-not-prove`, `not-attempted`,
  `failed`, or none recorded) its own reviewer before it closes. Under `"phase"` that review
  is additional: the close still records `deferred`, and the phase review still answers
  every task at sign-off. Nothing accepted stops being accepted: no config value, no
  `meta.version` and no verb argument is refused that was taken before.

  **The shipped default now also reviews a task whose red-first proved.** Under
  `review.perTask: "phase"` the step driver dispatches the task's reviewer before its close
  whatever the red-first came back as, because a proved red-first shows the writer's own
  reading of the task and not the task. `"signals"` keeps the narrower dispatch and is the
  cheaper choice. Nothing accepted stops being accepted: no config value, no `meta.version`
  and no verb argument is refused that was taken before.

  **`executor.waveWidth`, `executor.worktreeSetup` and `executor.worktreeRoot` keep it.**
  An absent `waveWidth` means 1 — one task at a time in the phase tree, the drive every
  config ran before the key existed, with no worktree made and no new journal row
  written — and an absent `worktreeSetup` or `worktreeRoot` is read only once a wave
  runs. A *declared* `worktreeSetup` is no longer wave-only: it also runs on the phase
  checkout, when `manage-worktrees.py add` makes it and before every gate the drive
  launches there, at `waveWidth` 1 as well, and in the tree the drive builds at a red's
  base commit before it measures the base there - a widening of where the declared key
  acts, not a change of what it means. `/audit:init` writes `"waveWidth": "auto"` into a config it *creates*, and never
  into one that already exists, so waves are new behaviour only for a project set up
  from this release on.

  **`executor.phaseGateOnly` keeps it for absence and changes what a set value does,
  which is a major-section change.** Absent or empty, nothing differs: every row and every
  printed line is what it was. A project that set it was told only that the writer's prompt
  leaves the named commands to the phase gate; from this release a task's recorded gate
  (`run-test-gate.py --task`) leaves them out too, when the phase's own `testGate` runs the
  same command, whichever arm proposed the step - a declared entry or one the affected
  selection added. The row lists each under `leftToPhaseGate` with the key as its basis,
  its reuse identity is taken over the steps that ran, and its `gateDigest` stays the
  declared gate's; the verdict binding reads the list as part of the declaration, so such
  a row binds and a row short a step for any other reason does not. A task gate of nothing
  but such commands records `no-checks`, which is red, where it used to run them. A named
  command the phase gate does not hold is still run, with a line saying why, and the
  phase gate runs every entry whatever the key says. No value restores the writer-only
  reading: remove the key to run every command in every task again. Nothing enforces
  this paragraph against the code; `tests/test_run_test_gate.py` (`pgo`) and
  `tests/test__verdict_binding.py` (`vb38`, `vb39`) are what hold the behaviour it
  describes.

  **`executor.commitSeconds` is an added key and keeps it.** Absent, one `git commit`
  the plugin makes is bounded by the built-in 600 seconds, as before. Set, it is a
  positive number of seconds that bounds that commit, hooks included;
  `commit-task-work.py --commit-timeout` still wins over it. A value that is not a
  positive number is refused by the validator.

  **`executor.taskGateBlockShare` is an added key and keeps it.** Absent, a task's
  gate's cut of a staged suite is said to be most of the suite past half its blocks.
  Set, it is a number above 0 and at most 1 that moves that line; the cut runs either
  way, and a value that is not such a number stops the task's gate.
  `tests/test_validate_config.py` (`bs`) and `tests/test_run_test_gate.py` (`stc`)
  hold the behaviour.

  **`executor.taskGateAlways` is an added key and keeps it.** Absent or empty, a task's
  gate defers exactly what it deferred before. Set, it is a list of suite paths: a suite
  it names that the affected selection picked and would leave to the phase gate runs in
  the task's own gate instead, with a line naming the key, and stays on the record's
  `deferred` list, since the phase gate still owes it a run over the final tree. A value
  that is not a list of non-empty strings stops the task's gate rather than reading as
  absent. A widened selection is the selection picking every suite, so when a task's
  gate defers a widening every suite the key names runs in the task's gate - a
  clarification of "picked", not a change of precedence.
  `tests/test_run_test_gate.py` (`tga`) holds the behaviour.

  **`executor.taskGateRequired` is an added key and keeps it.** Absent or empty, a
  task's gate runs exactly what it ran before. Set, it is a list of suite paths, each run
  in every task's gate whether or not the affected selection picked it, with a line
  naming the key; a task whose gate runs the phase's gate in place of the selection runs
  that gate instead. A value that is not a list of non-empty strings stops the task's
  gate rather than reading as absent. `tests/test_run_test_gate.py` (`tgr`) holds the
  behaviour.

  **`executor.gateResources` is an added key and keeps it.** Absent or empty, every
  gate step runs exactly as it ran before, concurrently with any other. Set, it maps a
  resource name to the gate entry names holding it, and a step holding a resource waits
  while any other gate run of the same repository holds it; a value of any other shape
  stops the gate rather than reading as absent. `tests/test_run_test_gate.py` (`grl`)
  holds the behaviour.

  **`journal.enabled` breaks this promise in 4.0.0, a major.** The key is still read,
  and `true` and `false` mean what they always meant. What changes is absence: a config
  that does not set the key used to record every Edit, Write and Bash call that touched
  the plan or this config as a journal row, keeping a pre-image file per session and
  target under `stateDir`; it now records an Edit, Write, MultiEdit or NotebookEdit of
  the plan or the config as a LIGHT row - `manifest.edit` or `config.edit`, the actor
  (`kind`, `role`, session) and the state the write left as `stateHash`, with no field
  diff and no pre-image of the plan - and keeps one small pre-image, the config's, so
  that unsetting the trail with `false` is still told on the config's own row. A Bash
  or MCP call that rewrites the plan is not recorded under the default: telling it
  happened needs a baseline per file, which is the pre-image the default stopped
  keeping. A `bash.unsandboxed` row is written under the default, as a digest of the
  command. The rows the plugin's own verbs write — a task started or closed, a bug filed, the row
  a task commit's `Audit-Row` trailer names — are written exactly as before, so the drive
  still finds a task's commit. What you see the first time: no new journal rows from
  edits and shell commands, and a plan file changed by one of them rather than by a verb
  is reported by `audit-journal.py verify` as changed since the last row that recorded it
  — a warning, which `/audit:doctor` reports as out-of-band drift — until a verb's next
  row, or an edit tool's light row, on that file records its state again. The derived
  `task.complete`, `task.commit` and `phase.signoff` rows are no longer written by this
  hook, since deriving them needs the field diff.
  And the next session start clears the state directory: every pre-image but the
  running session's and a still-running session's copy of the config, and every state
  file of a session whose end the plugin recorded.
  `"journal": {"enabled": true}` restores the previous behaviour exactly; `false` still
  stops the verbs' rows as well. It changed because those pre-images grew a busy
  checkout's state directory into gigabytes. `tests/test_journal_writes.py` (`do1`-`do6`),
  `tests/test__config.py` (`jrc1`, `jrc2`, `jcm1`), `tests/test__journal_io.py` (`vr1`, `vr2`)
  and `tests/test_meter_usage.py` (`sw1`-`sw4`) hold the behaviour this paragraph
  describes; nothing checks the paragraph itself against them.

  **`executor.writerModel` keeps being read, and what its absence means changes in 4.0.0,
  a major.** Absent used to mean the executor Agent; it now means each task's own model - a
  task model that is neither an alias nor a full id stops the drive before the task starts,
  naming it, and a phase's `review.model` is read the same way. Set, it still names the one
  model every writer runs on.

  **A model alias (`fable`, `haiku`, `opus`, `sonnet`) keeps being accepted** in
  `executor.writerModel`, `task.model` and `review.model`, and is passed to `claude --model`
  unchanged. **Which model an alias resolves to is Claude Code's choice and is not
  promised**: it can name a newer model on a later day with no plugin release, and the session
  record names the id it resolved to, read off the result event's `modelUsage`. A full id
  (`claude-<family>-<version>`) pins the model and keeps working as it does.

  **`review.model` is refused where it used to fall back, in 4.0.0, a major.** A
  `review.model` that is neither a full model id nor an alias the table holds (`opus-4`,
  say) used to leave the reviewer on the writer's model; it now stops the run before any
  writer starts, naming the value. So does a phase with no `review.model` on a config with
  no `executor.writerModel`, since its phase reviewer then has no model to run on. An id of the older
  version-first naming, such as `claude-3-5-sonnet-20241022`, is refused too: name the
  model family first (`claude-<family>-<version>`) or by an alias (`fable`, `haiku`, `opus`, `sonnet`).

  **`executor.writerBudgetUsd` becomes required for any run that writes, in 4.0.0, a
  major.** A config that set neither key used to run its writers as subagents with no
  per-session ceiling; it now stops before a task starts, naming the key, with the
  recommended amount and the measured sessions it rests on. There is no default, and
  `/audit:init` asks for it.

  **`readerDocs` and `fixChangelogFragment` are additive config keys.** `readerDocs` was
  read before it was published, so a config that already set it means what it meant;
  `fixChangelogFragment` makes a fix task declare the named changelog fragment. A config
  setting neither scopes its fix tasks and its owed documents exactly as before.

  **`executor.writerEffort` is an additive config key.** It names the effort every session
  the drive runs is started at - each writer, each reviewer, the validation session - one of
  `low`, `medium`, `high`, `xhigh`, `max` (a pinned mirror of `run-agent-session.py`'s
  `EFFORTS`). A config that never writes it runs every session at `high`, exactly as before,
  and every dispatch line now says the key was unset. A value outside the list is refused by
  `validate-config` and by the preflight; that refusal binds only a config that writes the
  new key, so no config accepted before is refused. `tests/test__config_rules.py` (`we1`-`we6`)
  and `tests/test_drive_phase.py` (`we7`-`we9`) hold the behaviour; nothing checks the
  paragraph against them.

  **`executor.driveWithoutModel` takes effect on every config from 4.0.0.** It used to
  apply only beside `writerModel`; `false` still sends every typed run verb to the model.
  `tests/test__config_rules.py` (`mt1`-`mt8`), `tests/test_drive_phase.py` (`om1`-`om4`)
  and `tests/test_drive_without_model.py` (`dm23`, `dm24`, `dm78`, `dm79`) hold the
  behaviour these three paragraphs describe; nothing checks the paragraphs against them.
  **`executor.autonomy` and `review.carryLowsTo` are additive config keys, and the first
  changes what an unset config does.** With `executor.autonomy` absent the drive now answers
  the decisions `_autonomy.DRIVE_ANSWERS` names itself rather than printing them; a config
  that writes `false` gets every decision printed, as before. No config accepted before is
  refused, and no key read before stops being read. `review.carryLowsTo` absent carries
  nothing. A task's own changelog fragment is now declared implicitly, which widens what the
  plan gate and the task commit accept and refuses nothing they accepted.
  **`review.taskReviewRisk` is an additive config key, and it changes what an unset config
  does.** With it absent the step driver now dispatches a per-task reviewer only for a task
  whose recorded risk is `med` or `high`; a `low` task closes without one - under `always`
  and `signals` its intent is `not-asked` with the key's reason as the basis, under `phase`
  the phase review answers it as before. A config that writes `["low", "med", "high"]` gets a
  reviewer for every task, as before. No config accepted before is refused, and no key read
  before stops being read.
  **`review.taskReviewModel` is an additive config key.** Absent, a per-task reviewer runs on
  the phase's `review.model`, else the writer's, exactly as before; set, it names that
  reviewer's model and wins over the phase's `review.model`, which then names only the phase
  reviewer's. The precedence is promised: the config key beats the phase field for the per-task
  reviewer, and the phase reviewer never reads the key. It takes a full model id, an alias, or
  `writer` (the task's own writer model); any other value is refused - the refusal binds only a
  config that writes the new key, so no config accepted before is refused.
  `tests/test__config_rules.py` (`trm1`-`trm6`) holds the behaviour; nothing checks the
  paragraph against it.
- **When two keys can express the same thing, which one wins is written down.**
  `planGate` beats `enforce`, and that precedence does not change without a major
  release. A superseded key is kept and documented, never silently reinterpreted.
  **The price table** is the second such pair, and the manifest is party to it: the plan's
  `meta.usage.pricing`, when it declares a non-empty table, beats the config's
  `usage.pricing`, and either beats the shipped table. A declared table is laid over the
  shipped one model by model, so a model it does not name keeps its shipped row. Every
  surface that prints a cost takes that one answer (`usage_ledger.resolve_pricing`); the
  meter and the panel read only the config before this order was written here.
  **A `usage.pricing[model]` entry's SHAPE is a config key kept the same way.** A flat rate
  row (`{in, out, cacheW5m, cacheW1h, cacheR}`) keeps meaning what it always meant: in
  effect for every date. A list of `{"effectiveFrom", "rates"}` rows is additive — the shape
  `rates_for(model, table, at)` reads when a model's own rate changed on a known date, with
  the row in effect on `at` picked by the latest `effectiveFrom` on or before it. The shipped
  table carries no `_default` row (an unrecognized model with no row of its own is unpriced,
  not priced at a guess); a project's own `_default`, in either shape, is still honoured
  exactly as any other named row is.
- **When two keys COMPOSE rather than compete, that is written down too**, because
  a reader who finds only one of them draws the wrong conclusion. There is one such
  pair: `bashWriteCheck.enabled` and the plan gate both have to be permissive before
  the shell-write watcher's plan-coverage class says anything. `enabled: false`
  silences the hook outright; with it left on, that class still resolves a tier
  through `planGate` (and through the graded ladder when `planGate` is absent), so
  a repository with no manifest hears nothing from it. The watcher's other two
  classes — a write into a held manifest lock, a write into the audit journal — bind
  their claim to evidence of their own and report at every tier. Changing which of
  the two keys decides, in either direction, is a major release.
- **A malformed file does not take the guards down.** The hooks fall back to the
  documented defaults and warn once; the `/audit:*` commands refuse to run until it
  parses. Those halves differ on purpose — a guard that switches itself off because a
  config has a stray comma is worse than a guard on defaults, and a pipeline that runs
  against custom patterns which are silently not applying is worse than one that stops.

### Not promised

- **That a default value is frozen.** A default is a shipped opinion and may change
  in a minor release when the shipped value is wrong — the pricing table is the
  obvious one, and it is the reason every surface that renders a cost prints the date
  its rates came from. What is promised is that the *key* survives and that setting
  it explicitly wins. Pin what you care about.
- **That the capability policy resolves identically on two machines.** `policy` is a
  rule set, and a verdict is the rule applied to what is actually installed where the
  hook runs. Two developers can hold the same config and see different verdicts; that
  is the design, and `/audit:doctor` is what reports it.
- **That warning text is stable**, for the same reason as above.

## Outside this document entirely

Named rather than left ambiguous, because a promise without a boundary is not one.
None of the following is under the version contract, and depending on one is
depending on an implementation:

- the panel's HTTP endpoints and its page,
- **the merge driver's name, its shim and how the record merge resolves a case** —
  what `/audit:layout merge-driver install` writes into `.gitattributes`, git config
  and the git dir. The driver is a convenience over files the promise already covers,
  and it is built to fail towards git's own behaviour: a clone whose configuration no
  longer names what `.gitattributes` names gets git's line merge with markers, never
  a silent result. Re-run `install` after an upgrade that renames anything,
- the rendered report's HTML, its DOM and its Markdown twin,
- the audit trail's row shape, the usage ledger's NDJSON fields, and the evidence
  record's — all three are files this plugin writes and re-derives (that a committed journal
  row stays is section 4's promise, whatever its shape); the manifest's
  `testEvidence` block is the interface, and an evidence row is not. The block's
  `gradedBy` (a group member's copy of its carrier's pointer) and a phase review's
  `noEvidenceReason` and `acceptedCommits` are additive keys; a manifest without them
  validates and reads exactly as before,
- **the audit trail's file names.** A journal or evidence file is named by its month
  and its writer, and the writer has already been refined once: a linked worktree
  (git's answer, asked where `gitRoot` points) writes `<month>.<session>.wt-<key>.jsonl`
  beside the session-keyed name a main checkout keeps, the key held in that worktree's
  own git dir. The limit that remains: when git cannot be asked, or the key cannot be
  stored in the worktree's git dir, the session-keyed name is used and two worktrees
  of one session can share it again. Every name an earlier release wrote is still read
  — every reader walks the directory — but a tool that builds a name itself instead of
  listing the directory is depending on an implementation,
- every file the hooks keep under `stateDir` — the session slots and the
  running-copy stamp. They are scratch a session writes and the next one replaces,
  garbage-collected after a week, and `/audit:doctor` reads the SHAPE of one of them
  on purpose: a slot missing a key this release writes is how it tells that the hooks
  in force came from an older copy. A promise that the shape held still would take
  that diagnosis away,
- what the step driver writes under `stateDir` — a signal's explanation, a redo's held
  patch, a base run's progress record, its hand-outs and briefs. The start snapshot that
  tells a task's change from older dirt is not under `stateDir`: its marker is on the task
  (`startSnapshot`) and its record in git's own directory for the working tree. An earlier
  release also kept a state file per phase (`drive/<phase>.json`) and a start record per
  task (`attempts/<taskId>.json`) there; neither is written now, and one left on disk is
  not read,
- **how `hooks/hooks.json` registers each hook** — its matcher, its `timeout` and its
  `onFailure`. Those decide what a slow or failing hook does to the call it was asked
  about, and they move with what the host supports and what a guard is measured to need:
  the guards gained `"onFailure": "block"` so that a timeout refuses rather than lets the
  call through. `SECURITY.md`'s fail-mode table is the current statement, held to the
  file by `tools/gate-parity.py`,
- the hooks' payload handling, and every exit code except the validators' — the CI
  verdict `/audit:status --gate` returns is a fair thing to want promised and is not
  promised here, so pin the plugin version if you wire it into a pipeline,
- **what a guard refuses, and the words it refuses with.** A guard narrows and widens as the
  failures it exists for are measured, and 2.1.1 did both: `require-plan` stopped exempting the
  manifest for subagents (narrower — a subagent that edited the plan now cannot), and Rule #1
  stopped reading a secret filename in prose as a read (wider — a body that merely names one now
  passes). Neither is a config key or a schema version, and a plan that depended on either
  behaviour was depending on an implementation. It narrowed again after 3.7.0: `require-plan`
  no longer opens an edit through a `fileIndex` row alone, only through a running task's `files`
  and `outputs` patterns. `fileIndex` is still a manifest key that is written and read; what
  stopped is a guard taking a row of it as a declaration. `SECURITY.md` is where the current
  posture is described and it is the document to read after an upgrade,
- **which FLAGS a verb accepts, when the verb never read them — and it changed.** One
  `argparse` parser serves all five verbs of `scripts/manifest/audit-task.py`
  (`/audit:task add|scope|cancel`, `/audit:phase add|retarget`), so every flag parsed on
  every verb while each verb's writer read only its own subset. Half the (verb, flag) pairs
  were therefore **accepted, wrote nothing for the flag, and exited 0** — `scope --outcome`,
  `retarget --files`, `add --id`, `add-phase --risk` among them. Those pairs now **exit 2**,
  naming the verb that does read the flag. **Nothing that ever took effect stops taking
  effect**: every refused pair is one whose value was already being discarded, so a caller
  whose exit code changed was already not getting what it asked for. It is recorded here
  rather than passed over because an exit code moved from 0 to 2 on a shipped command, and a
  pipeline that read a discarded flag as success is a pipeline that now stops,
- **what `scope --gate` does to entries the list leaves out — and it changed.**
  `audit-task.py scope <id> --gate CMD` (`/audit:task scope`) used to replace the task's whole
  `tests.gate` and exit 0, so a call that dropped an entry it never named read exactly like one
  that meant to. A `--gate` list that leaves out an entry the task holds now **exits 2**, writing
  nothing and naming the entries it would have lost. Unlike the flags entry above, something that
  used to take effect now does not: a pipeline that replaced a gate by restating only part of it
  is a pipeline that now stops. The repair is `--replace` beside the same `--gate` list, when the
  drop is meant, or `--gate-add CMD`, when the held entries should stay. `--gate` is still read,
  and a list naming every held entry lands exactly as before; `--gate-add`, the success line's
  `tests.gate now holds [...]` clause and the `--json` result's `gateNowHolds` key are additive,
- **`drive-phase.py submit`, the verb an agent filed its return with — and it changed.**
  **`drive-phase.py submit` is removed in 4.0.0, a major.** No agent files a return: every
  writer, per-task reviewer, phase reviewer and wave member is a `run-agent-session.py` session,
  and the drive reads a session's last message itself and files it. A call to the removed verb
  exits 2 as an unknown verb, and a command after `--` is refused on every verb, since `submit`
  was the one that took one.
- **`audit-lookup.py brief --role executor` — removed in 4.0.0, a major.** A task's writer is a
  headless session handed the writer prompt the drive builds, so the executor brief the verb
  printed has no reader. Passed `--role executor`, it exits 2 naming the writer prompt; the
  reviewer's brief is unchanged. `audit-task.py file-return` and `done --from-return` are NOT
  removed: the drive files every writer's claim and closes every task through them, and they
  keep the contract stated above.
- **the `audit:audit-executor` agent — removed in 4.0.0, a major.** A task's writer is a headless
  session (`run-agent-session.py --role writer`) with no agent definition, and no command
  dispatches an Agent for it, so `agents/audit-executor.md` is deleted and the name resolves
  to nothing. **The published consequence:** a `policy` rule whose `agents` list names
  `audit:audit-executor` matches no call from 4.0.0 on, because no tool call carries that
  `subagent_type` any more; the rule stays in the config, allows and denies nothing, and the
  writer is now a top-level session, which a rule over Agent calls does not reach.
  `audit-reviewer` keeps its definition and is started as a session from it rather than
  dispatched as an Agent.
- **a `--record` gate run that stored nothing — and it changed.** `run-test-gate.py --record`
  used to print `evidence: NOT recorded - …`, then `GATE GREEN`, and exit 0 when the evidence
  row could not be written (a ledger file the reader cannot decode, an unwritable directory),
  so a pre-push or CI step that read the exit code passed with no evidence behind it. A green
  run whose row was not stored now prints `GATE NOT RECORDED` in place of `GATE GREEN` and
  **exits 3** — a code of its own, apart from 1 (the work failed) and 2 (usage); `--help`
  names it. A red run whose row or whose record in the plan was not stored exits 3 as well,
  not 1, and a run without `--record` is unchanged. It is recorded
  here rather than passed over because an exit code moved from 0 to 3 on a shipped command,
  and a pipeline that read the unrecorded green as success is a pipeline that now stops,
  **In 4.0.0 exit 3 means the shard record was not written.** A task or phase run writes no
  evidence row, so for it there is one thing to store and one thing that can be missing: its
  record in the plan (`lastRun`). The line beside the exit says no file holds the run; the
  repair is to re-run the gate with `--record` once the plan file can be written. A `--full`
  run writes the plan's full-run record (`meta.lastFullRun`) and offers the run to the phases
  it can certify, so for it exit 3 means either was not stored, and the line says which,
- **the evidence file is no longer written by a task, phase or base run — 4.0.0, a major.** A
  recorded run appends no row to `evidence.dir`, writes no `test.evidence.recorded` row into
  the journal for one and chains nothing; its record in the plan, and for a done task its
  commit's trailers, are what it leaves. `evidence.dir` is still read: it is where the rows
  earlier releases wrote are, and those are never rewritten, migrated or deleted, and keep
  verifying exactly as before (`audit-journal.py verify`). A `--full` run appends no row either
  (the entry below says where it is kept). `record-outside-run.py` is removed with no
  replacement: an outside suite has no subject to hold a record, and the outside rows an
  earlier release wrote are still read by the `machine:` and `claimed:` lines,
- **tallies over history count one run per subject from 4.0.0 on.** A subject's record holds
  its newest run and is replaced by the next, so a count over recorded runs - the doctor's
  gate-pattern tally, `propose-gates.py`'s history - sees every row an earlier release wrote
  and, from this release on, one run per task, per phase and for the full gate. A rate read
  off those counts after the upgrade is over fewer runs, not fewer failures,
- **what binds a verdict is the newest recorded run, a record or an older row — 4.0.0.**
  `audit-task.py signoff` and `done` and `close-phase.py` bind to the subject's newest recorded
  run: its record in the plan, or a frozen row an earlier release wrote when that row is newer
  than any record. `run-test-gate.py --failing-from <runId>` and `audit-task.py couple
  --basis-run <runId>` resolve a record or an older row by its id, and no superseded run: a
  subject keeps one record, so the id of a run a newer one replaced resolves to nothing,
- **the evidence directory is no longer left out of what a run is matched on, or of what a
  task commit carries — 4.0.0, a major.** The set of paths this plugin's recorders write - the
  part of a tree the gate's reuse key, a stamp's `content` field and the drive's code-moved
  check leave out, and the record paths every scoped commit carries - is the plan, its shards,
  the journal and the filed returns' folder (`returns/` in `evidence.dir`); the rest of the
  evidence directory is out of it, because no run writes there. So a change to a frozen ledger
  is a change to the tree: it measures every step of the next run and stales a stamp. A
  task commit and `--state` stage the returns' folder and not the directory, a ledger file
  left in the working tree stays there, and `verify-invariants.py`'s `commit-scope` and
  `audit-state-scope` report a commit carrying a path under the evidence directory outside
  the returns' folder as a breach - **except** a commit of an earlier release that only
  appended rows carrying a `runId` to a ledger file, which is read as before. A commit that
  rewrites a row a ledger file already held is a breach, whatever it appends after it: no
  release's writer rewrote a row. So the rule is not "no task commit carries a path under
  the evidence directory": a filed return is a recorder's output, committed with the task it
  answers for, and the returns' folder is record beside the journal. `close-phase.py`
  refuses a landing for an ignored returns' folder and leaves its stamp uncommitted beside a
  pending change in it, and does neither any more for an ignored or changed file elsewhere
  under the evidence directory,
- **a full run is the plan's full-run record, and its row is gone — 4.0.0, a major.**
  `run-test-gate.py --full --record` appends no row to `evidence.dir` and anchors nothing in
  the journal: it writes the newest full run of any verdict - red, dirty and uncounted ones
  too - as the index's `meta.lastFullRun`, a run record in `lastRun`'s shape and byte bound
  carrying its steps, observations and `selectionMiss`, and, when that run was measured, the
  index's `meta.lastMeasuredFullRun` in a held run's shape, in one save that also stamps
  `meta.evidenceSince` when the plan states none. Both keys are additive to the schema and
  `validate-manifest` checks them. `phases[].fullGateRuns` is unchanged and stays what a
  phase's full-gate status is read from. Replaced, never appended: **`full-gate.py
  --learn-from <runId>` and `audit-task.py couple --basis-run <runId>` resolve the plan's
  full-run record or an older full run's frozen evidence row**, and a full run a newer one
  replaced is no longer resolvable by its id. **That includes the path a worktree merge
  takes:** `merge-manifest.py` keeps only the newer of two branches' full runs in
  `meta.lastFullRun` and `meta.lastMeasuredFullRun`, so after the merge `--learn-from` the
  older branch's `<runId>` stops resolving. That is deliberately not promised,
- **`--writer` and `import-evidence.py` are removed — 4.0.0, a major.** `--writer` named the
  ledger file a CI build's full-run row was appended to, and no run appends a row any more:
  passed to `run-test-gate.py` or `full-gate.py` it is now an unknown flag, exit 2.
  `import-evidence.py`, which brought such a file into a clone and printed the `--learn-from`
  command for each red full row in it, is removed with no replacement; a full run is learned
  from in the checkout that keeps its plan (`full-gate.py <manifest>`). **What is lost: a full
  run recorded in CI no longer reaches the plan.** The build still fails on a red run and its
  own status gate reads the run it recorded, but the record stays in the build's throwaway
  checkout, so the release guard and a sign-off, which read the committed plan, never see it;
  a release now depends on a full run recorded into the plan and committed (`full-gate.py
  <manifest>`, the pre-push hook, or `/audit:review <phase> --full`),
- **what a task's gate runs, for a task whose gate runs its own `tests.add` suite, and what
  the phase gate then runs — 4.0.0, a major.** In a phase declaring a gate entry,
  `run-test-gate.py --task`, while the plan records `meta.phaseGate.derived.spelling`, no
  longer adds to such a task's run a suite the affected selection picks, nor widens it to the
  phase gate; it says on its output, once per arm, what it left, and the run's record lists it
  (`deferred`, `deferredDropped`, `deferredWiden`). The phase gate's own run
  (`run-test-gate.py <manifest> <phase>`, `--also` for a group) now reads every suite its tasks'
  records deferred and runs each no entry of it runs - the recorded spelling called bare, or over
  a path list holding the suite, counts; a `-k` selection, a node id or a linter naming it does
  not - as a step of its own (`affected/deferred: ...`, or the bare spelling under
  `affected/phase-gate: ...` for a widening), and exits 2 before running anything when it cannot
  spell them. `audit-task.py signoff --verdict passed` now exits 2 when the run it stands on did
  not run each, and when no run backs it (`--no-evidence-reason`, or a phase gate of no entry)
  unless the reason names each deferred suite and the task of each deferred widening;
  `--verdict skipped` exits 2 unless its `--summary` or reason names each. A phase
  gate of no entry is not deferred to, and a task whose gate runs no `tests.add` suite is gated
  as before,
- **the deferred list on a task run's record is whole — unreleased.** A record written now
  lists every suite its run deferred under `deferred` and no longer writes `deferredDropped`,
  so the phase gate runs each by name instead of the whole tree for a list past `MAX_PATHS`.
  `deferredDropped` is still read: a record an older build wrote with it is owed as a
  widening, as before,
- **a `passed` sign-off with no gate run behind it — and it changed.** `audit-task.py
  signoff --verdict passed` (`/audit:phase signoff`) used to write the verdict whatever the
  ledger held; it now **exits 2** unless the phase's newest recorded gate run binds its work,
  or `--no-evidence-reason "<why>"` is passed and recorded. Unlike the flags entry above,
  something that used to take effect now does not: a pipeline that signed off without
  recording a gate run is a pipeline that now stops, and the repair is the gate run or the
  reason. `close-phase.py`'s refusal for a phase that records no branch and whose composed
  name is not one moved from **exit 4 to exit 1**: git answered, and the command is what has
  to change (`--branch`),
- **a landing whose record directory git ignores — and it changed.** `close-phase.py`
  with the journal directory or the evidence directory (from 4.0.0, its filed returns'
  folder - the entry above on what a task commit carries) excluded (a `.gitignore` rule, or
  `.git/info/exclude`) while the plan file itself is versioned used to merge the branch and then exit 1 because the stamp commit
  refused the ignored record. It now exits 1 **before** the merge, naming the ignored path and the
  rule to remove, with the branch not merged; the exit code is unchanged and the point it is
  reached at moved earlier. A cause that cannot be known in advance still exits 1 after the merge,
  and the output then says the merge landed and that committing the stamp is what is left,
- **closing over a verdict that no longer holds — and it changed.** `audit-task.py done` and
  `close-phase.py` used to exit 0 closing a task or landing a phase whatever its newest recorded
  gate verdict said; each now refuses instead — `done` exits 2, `close-phase` exits 1 — naming
  the verdict that no longer holds, **except** where there is no verdict to vouch for: no run is
  recorded under the gate, the newest row answers `empty-gate`, the phase's branch has already
  landed, or the newest green is stale behind a sign-off's `--no-evidence-reason` — none of those
  refuse, and closing proceeds as before. The refusal takes `--override-verdict "<why>"`, which
  journals `audit.verdict.close-overridden` and closes anyway — unless the override itself cannot
  be recorded: with `journal.enabled` false, `done` still exits 2 and `close-phase` still exits 1
  rather than closing with the exception nowhere written down; if the journal row fails to write,
  `done` rolls back and exits 1 instead of 2, and `close-phase` exits 1 having merged or written
  nothing. A sign-off given no `--no-evidence-reason` now drops an earlier phase review's
  `noEvidenceReason` (the same additive key named above) rather than letting it outlive the
  sign-off that recorded it. A pipeline that closed over a red gate is a pipeline that now stops,
  and the repair is a green run or the override,
- **closing against a commit with no review behind it — and it changed.** `audit-task.py done
  --commit <sha>` used to close whether or not a reviewer had answered: with `--intent matches`
  typed by the caller, or with no `--intent` at all, recording no answer. Every close that
  passes `--commit` — with or without `--from-return` — now **exits 2**, writing nothing,
  unless the reviewer's answer is recorded on the task in its shard (`audit-task.py
  finding <taskId> --role reviewer`, which `file-return <taskId> --role reviewer` still
  reaches) for the task's current start, whose answer is then the one recorded; a typed
  `--intent` that differs from that recorded answer is refused too, `not-asked` included. A
  close typed by hand with no review behind it now has to say so: `--intent not-asked
  --intent-basis "<why>"`. A `--no-change` close is unchanged. A reviewer return FILE an
  older plugin filed under the evidence directory is still read as that start's answer.
  The record, the old file and their shape are outside the contract;
  `--from-return`, `file-return` and `finding --role` are additive. A pipeline that closed with a typed or a
  missing intent is a pipeline that now stops, and the repair is the filed review or the
  stated `not-asked`,
- **signing off a phase as `skipped`, under `review.perTask: phase` — and it changed.**
  `audit-task.py signoff --verdict skipped` used to sign off with neither a gate run nor a
  reason. Under `review.perTask: phase` (the shipped default, above) it now **exits 2**,
  writing nothing and naming each task, while a task of the phase with a commit lacks the
  phase review's three answers bound to that commit, exactly as `--verdict passed` does; the
  group form asks every member before writing any. `close-phase.py` asks the same of the
  plan's record and **exits 1** before it merges or hands over the merge command. A phase
  with no task whose key reads `phase` signs off and lands as before. The `tasks` array a
  phase return carries, `intentCheck`'s `deferred`, `redFirst` and `inheritedTests` fields,
  and the `reviewPerTask` and `fixes` fields are additive,
- **the id `/audit:phase add` allocates when you do not pass `--id`.** It was the lowest free
  `P<n>` and is the **highest in use plus one**. The taken set is unchanged — live phases and
  every id a parked proposal reserves — and `--id` still overrides it. The old rule re-minted
  a number a finished phase had already used, and `meta.branch` derives a branch name from the
  phase id, so the id handed back could collide with branches and merges that already existed.
  A caller that predicted the next id from the plan will now predict a different one,
- **what a mutating command derives for you inside the manifest.** `--tests-add` carries a
  task's `tests.add` entries into its `files` (so the task's own commit passes
  `commit_scope`), and it now carries **the path an entry names** rather than the whole
  string — the field is documented as free prose, so what used to land in `files` was usually
  a sentence, and the permission the union exists to grant was never granted. An entry naming
  no file adds nothing and the command says which entries those were. Nothing already written
  is rewritten or stops being read; what changes is what the next `add` or `scope` derives.
  The part of this change that **is** under the contract is the validator rule beside it, and it is
  recorded as a deprecation under *Validation stays additive* above rather than here — it
  warns from 2.3.0 and refuses at 3.0.0,
- **a forced removal of a task tree with a move's copy beside it — and it changed.**
  `manage-worktrees.py task-remove <taskId> --force` and `remove --path <dir> --force`
  (`/audit:worktree`) used to take such a tree down and exit 0. They now **exit 1**, forced or
  not, while the copy of the work a killed move left in the tree's git directory, or its
  tombstone, stands beside it - and when git cannot name that directory - because the removal
  deletes the copy, which may be the only record of the work. Unlike the flags entry above,
  something that used to take effect now does not: a pipeline that forced the removal is a
  pipeline that now stops. The repair is `drive-phase.py restore <taskId>`, which puts the work
  back and drops the copy, after which the removal runs as before; the verb is additive,
- **a value joined by commas where a flag takes one entry — and it changed.** The
  `audit-task.py` flags whose entries may carry a comma of their own (`--tests-add`,
  `--gate`, `--gate-add`, `--gate-set`, `--waive`, `--accept-open`, `--carried`) used to store
  a value such as `--tests-add a.py,b.py` as the one entry `a.py,b.py` and exit 0. A value
  whose every comma part reads as a whole entry now **exits 2**, writing nothing and naming
  the spelling with one flag per entry, while a comma inside one entry of those flags is
  kept; `add --from-file` (`/audit:phase add`) refuses the
  same item at the keys those flags write (`tasks[].tests.add`, `tasks[].tests.gate`,
  `phase.testGate`), naming its field path. A `--tests-add` or `--gate` value stored that way
  named nothing - a path no file has, a gate command no shell can find - but a pipeline that
  wrote one is a pipeline that now stops, and the repair is one flag, or one batch item, per
  entry. The id and path lists did not move: they split on every comma, so `--files a,b`
  and a batch's `"files": ["a,b"]` are two paths - and a batch `dependsOn` or `blockedBy`
  item that is one of the batch's task keys whole, comma included, still names that task,
- `plugins/audit/reference/orchestrator.md` and the prose the model reads,
- every path under `plugins/audit/scripts/` — the plugin's own modules move, and
  `CHANGELOG.md` is where a move is recorded,
- **coordinating more than one repository.** A manifest governs the repository
  that carries it. There is no cross-repo view, no shared lock and no combined
  report across two projects, and none of that is planned — pointing a second
  project's config at the same plugin gets a second, independent set of guards,
  never a shared one.

If you need one of these to be stable, say so in an issue; the answer is a promise
added here, not an assumption held quietly.

## 3. The verdict trailers on a task commit

From the release that introduced them, the commit `commit-task-work.py` makes for a task
carries the verdict it was bound to in its trailer block, and the plugin reads that verdict
back from git alone - no evidence directory, no journal
(`plugins/audit/scripts/manifest/_commit_trail.py`, `verdict_trailers` writes and
`verdicts_at` reads). `/audit:status` and the report read a done task's verdict at its
recorded commit from them, and say that is where they read it.

### Promised

- **These trailer names are read keys from this release on**, and a later release in the
  same major line keeps reading every one of them:
  - `Audit-Task: <task id>` - the task the commit carries. A commit with no `Audit-Task`
    is not a trailer commit, and its verdict is read the way it was before trailers
    existed - so every commit made before this release, and every commit made by hand,
    reads exactly as it did;
  - `Audit-Gate: <status> <gate digest>` - the word of the run the commit was bound to, and
    that run's `gateDigest`; the status alone when the run recorded no digest;
  - `Audit-Run: <runId>` - that run;
  - `Audit-Override: <reason>` - present only on a commit made over its verdict with
    `--override-verdict`, carrying the reason verbatim. A reason holding a line break is
    refused before anything is committed, because git reads a trailer as one line.
- **Absence keeps its meaning.** `Audit-Task` with no `Audit-Gate` reads as *no verdict
  recorded* - the shape a task no gate measures is committed with - and never as passed.
  Reversing that is a major.
- **A status word is read as itself.** A word the reading release does not know is reported
  as that word, never folded into passed or failed - the rule the `testEvidence.status`
  enum already carries in section 1.
- **`Audit-Row` and the `Co-Authored-By` trailer are unchanged.** `Audit-Row: <nonce>` still
  joins a task commit to the journal row it carries and is still the message's last line
  whenever a row was written;
  the co-author trailer still follows `meta.commit.coauthor` as section 1 states. Neither
  is added to this promise by this section, and neither is moved by it.

### Not promised

- **The order of the trailers within the block**, or where in the block a name sits. Read
  them by name through git's own trailer parser (`git interpret-trailers --parse`, or
  `git log --format='%(trailers:key=Audit-Gate,valueonly)'`), never by position.
- **The digest's length or algorithm.** It is the run's `gateDigest` as the recorder wrote
  it, today `sha256:<hex>`; compare it for equality with another digest, never parse it.
- **That `Audit-Run` resolves.** A run id names a run in the evidence ledger, and a clone
  without that ledger still reads the trailer; that the run is still recorded somewhere is
  not part of the promise.
- **That every task commit carries them.** A `--state` commit carries none - it commits
  the plan's record, which no gate graded - and a commit made by hand carries what its
  author wrote.
- **Which commit wins when two name one task.** The status and the report read the commit
  the plan records for a done task; a reader that walks history instead (`task_verdicts`)
  takes the first `git log --topo-order` shows and names the rest, and that rule may be
  refined.

## 4. The committed journal rows

The journal (the audit trail, in `journal.dir`, `<manifest dir>/journal` unless set) is
the record of who did what and when.
Its rows' fields are not under this contract; that a row you committed stays is.

### Promised

- **The plugin never removes a committed journal row, and never rewrites one**, apart from
  the one verb named below. Driving a phase, signing it off, merging it and removing its
  worktrees leave every committed row where a reader finds it. Moving a task tree to a newer
  head does put the tree's record paths back first (`git rm --cached` for one the old base
  did not hold): that touches the tree's refreshed copy and index, and the head it then
  checks out holds its committed rows as they were.
- **Archiving moves, it does not delete.** `audit-journal.py archive` moves a past month's
  committed file into `<journal dir>/archive/` with `git mv`, refuses to overwrite a file
  already there, and the journal's readers (`verify`, `show`, the doctor) read the archive
  beside the live files.
- **The one rewrite is a conflict resolution you ask for.** `audit-journal.py merge`
  resolves a journal file two branches both appended to. It keeps the rows of both sides,
  and re-chains the diverged ones: their `prev` and `hash` change, and a row recording the
  merge is added. The rows as each side committed them stay in the commits the two sides
  came from, so keep those reachable.

### Added in 4.0.0

All of this is additive: rows written before it keep their content and are not rewritten.
It is listed so a reader of the files knows what is new; names and fields stay outside the
promise, as *Not promised* below says.

- **Actions:** `session.ran`, `full.run`, `phase.ci`, `drive.stop`, `drive.answer`,
  `owner.prompt`, `task.writerClaim`, `review.return`, `task.hold`, `task.release`,
  `base.run`, `plan.trailSince`.
- **Actor fields:** `actor.kind` and `actor.role`.
- **`details` keys:** `session`, `role`, `purpose`, `model`, `effort`, `budgetUsd`, `costUsd`,
  `exitReason`, `exit`, `durationMs`, `numTurns`, `record`, `resumed`, `lastMessage`, `status`,
  `failed`, `failTail`, `gateDigest`, `scope`, `head`, `conclusion`, `decision`, `word`,
  `subject`, `options`, `toBefore`, `toGraded`. Which row carries which is in the plugin README's *Audit trail*.
- **`meta.trailSince`** in the plan, promised as in section 1.

### Not promised

- **What a row looks like** - its fields, their order, the file it is in (see *Outside this
  document entirely*).
- **Rows that were never committed.** A row still only in a working tree goes where that
  working tree goes.
- **History you rewrite yourself.** A squash, a rebase, a reset or a deleted unmerged branch
  made by hand, or a merge resolved by keeping one side of a journal file, can drop a
  committed row, and this promise does not reach it.

## 5. The refusal kind in a commit answer

`commit-task-work.py --json` answers every outcome as one object, for a task commit and
for `--state` alike. A refusal names what it was over in `refusalKind`, so a caller that
chooses a repair reads the kind and not the sentence. The kinds are the keys of
`REFUSAL_KINDS` in `plugins/audit/scripts/governance/_scoped_commit.py`; print them with
`python3 -c "import sys;sys.path.insert(0,'plugins/audit/scripts/governance');import _scoped_commit as S;print(sorted(S.REFUSAL_KINDS))"`.

### Promised

- **`refusalKind` is present beside a non-empty `refused`, and only then.** An answer
  that committed, or declined because there was nothing to commit, carries no
  `refusalKind`. A commit that was made and then refused (HEAD moved underneath it) is
  a refusal and carries `committed-refused`.
- **A kind name that is published keeps its meaning.** A later release in the same major
  line may add a kind and never renames or repurposes one, so a reader that switches on
  the kinds it knows keeps working.
- **`closeEvidence` accompanies `close-evidence`** and lists which evidence is missing,
  from `records-only` (the declared files carry no change) and `tests-add-missing` (a
  `tests.add` file is not on disk); both are listed when both hold, in that order.

### Not promised

- **The wording of `refused`.** It is for a person; a reader that must act on a refusal
  reads `refusalKind`.
- **A default for a kind this release does not know.** A reader needs its own arm for
  one, because adding a kind is free.
- **Which kind answers when two refusals apply.** The checks run in an order this does
  not promise; the answer names the first one reached.

## How the promise is checked

A promise nothing checks is a sentence. These run on every push:

- `plugins/audit/scripts/manifest/validate-manifest.py` accepts both layouts, and CI
  validates two real manifests with it — the starter template, which is single-file,
  and this repository's own dogfooded plan, which is sharded. One release cannot
  quietly stop reading one shape.
- `tests/test__manifest_io.py` pins the round-trip: a single-file
  manifest split into an index plus shards and reassembled is the manifest it started
  as.
- `tests/test__manifest_rules.py` pins that `meta` keys from named
  earlier releases stay silent, and that an unrecognised key warns rather than fails.
- `tests/test__commit_trail.py` pins the trailer reading against `git interpret-trailers
  --parse` on real commits - folded, repeated, empty and unknown-word trailers included -
  and `tests/test_commit_task_work.py` pins that the verb's own commit carries those
  names and reads back from a clone with no evidence directory.
- `tools/check-git-pipeline.py` (the `g25` check) runs the verbs a drive uses - state
  commit, task tree add, record refresh, move, integration and removal, `close-phase.py` -
  on a real repository, collects every journal row committed after each stage, and fails
  when one is missing from the development branch's tip or when the moved task tree lacks
  a row of the head it moved to. It does not run
  `drive-phase.py` itself, a task's own commit, `archive` or `merge` (whose own cases are
  in `tests/test_audit_journal.py`), so for those the promise is not held by this check.
- The config key sets are owned in one place, and the control panel's Settings
  coverage is **derived** from them rather than hand-listed — so a key the plugin
  reads has a control, or a declared exemption whose reason is itself pinned. That
  direction is held; the reverse one, a key that runs before it is published, is not,
  which is why the promise above is phrased over what is read.

## Reporting a break

If an upgrade stops reading a manifest or a config that a previous release read, that
is a bug in this plugin and not a migration you owe. Open an issue with the release
you came from, the release you went to, and the smallest file that reproduces it.
