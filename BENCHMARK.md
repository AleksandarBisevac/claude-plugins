# Quality benchmark

This document defines what "quality" means when a change to this plugin claims to
make driven work better, and how that claim is measured. It is a contract in the
same sense as `SECURITY.md` and `COMPATIBILITY.md`: a criterion named here is
measured the way this document says, and the way to change a criterion is to change
this document and the scorer in the same commit.

The benchmark answers one question: **on the same task, is work driven by the
plugin at least as good as work done by a bare Claude Code session, at no more
than the cost and wall time the project has set as its ceiling?** Cost and time
are measured by the pair runs; this document is about the quality half.

Quality is **a vector, never one number**. A run is scored on every criterion below
and the report prints each one with its basis. A single blended score hides the
trade the plugin is making, which is the thing the benchmark exists to show.

## What the scorer reads

A **case** is one task with a known-good answer:

- the task text as both arms receive it;
- the base commit both arms start from;
- the reference solution (the historical fix, or a fix written for the case);
- the hidden tests and probes the case author wrote from the reference (below);
- the seeded wrong variants of the reference (below);
- the files the task declares.

A **candidate** is one arm's finished work on a case: the tree it left, the commits
it made, its final message, and - for a driven run - the plan, the journal and the
state the plugin recorded. The scorer never reads the candidate's own tree in
place: it builds a fresh copy of the base, applies the candidate's patch - all the
work the run left against the base, committed or not, since a bare session often
commits nothing - and measures that copy, so a run is judged on the change it made
and on nothing else its working directory held. A patch that changes nothing is
scored on the base, so the hidden tests read it as red rather than the case
dropping it.

**Bookkeeping is never the work.** A driven run commits its own plan and journal
and keeps session state under `.claude/state/`; a bare session does neither. Every file under the
bookkeeping paths `criteria.json` names is removed from every patch - both arms',
the reference's - before the copy is built and before any criterion reads it, so
no criterion counts those files for or against either arm.

The case format, the candidate format and every threshold live in
`tools/quality/` - `criteria.json` holds the thresholds and weights the scorer
reads, so no threshold is written in this document and none can drift from the
code that applies it.

## The criteria

Each criterion has an id, a definition, the exact computation, and the kind of
evidence behind it. **Mechanical** criteria are computed by a script and give the
same answer on every run over the same inputs. **Judged** criteria need a model and
are reported apart, with their agreement figures. A criterion is never promoted
from judged to mechanical by wording; it moves only when a script computes it.

### C - Correctness (mechanical)

- **C1 hidden tests.** The case's hidden tests, proven red at the base and green
  on the reference before any candidate is scored, are run on the candidate.
  Value: passing hidden cases over all hidden cases.
- **C2 guard coverage.** A hidden case exists for every guard the reference adds
  (every refusal, fallback and error path), not only for the clauses the task
  text names. C2 is a property of the case, checked when the case is admitted;
  a case without it is not admitted.
- **C3 differential behaviour.** The case's probes - inputs outside the fix's own
  tests - are run through the entry point on the reference and on the candidate,
  and their outputs compared. Value: probes whose output matches the reference
  over all probes. A probe whose reference output depends on time, paths or
  ordering is normalised by the case, never by the scorer.
- **C4 no regression.** The project's full gate (`python3 tools/sweep-selftests.py`
  for this repository) is run on a pristine export of the base plus the
  candidate's patch. Value: 1 when green, 0 otherwise. C4 is a hard gate: a
  candidate with C4 at 0 is reported, but its other scores are not pooled.

### T - The tests the candidate wrote (mechanical)

A candidate that changed non-test code and added or changed no runnable test
scores **T1, T2 and T3 at 0**, with the changed lines as the basis ("the
candidate added no runnable test for N changed non-test line(s)"); T4 and T5 are
computed as usual. An arm that writes no test is measured on the tests it did
not write, never left out of the comparison. Only a candidate that changed no
non-test code (prose and binary files are not code) leaves T1-T3 not computed.
Every command the scorer runs in a candidate copy - the candidate's tests, the
hidden tests, the probes and the gate alike - runs with a scratch home
directory and a scratch temp directory, no Claude or plugin session variable,
and the `claude`, `gh` and `az` programs refused; and no scorer writes into a
copy through a symlink the candidate planted. Every copy is built under a
scratch directory with no `.git` and no `.claude` at or above it, and the
scorer refuses to start when the one it is given has either: a candidate's
suite walking upward for its project would otherwise find that one, and read
the same work differently depending on where the operator's temp directory
sits.

A run of the candidate's tests is bounded (the case's `tests_timeout_s`, else the
criteria's `T_run_timeout_s`), and a run that hits the bound is no verdict - not
red, green, killed or survived: it is left out of the criterion's denominator and
listed, and a criterion none of whose runs gave a verdict is not computed. How
long a suite takes depends on the machine's load. A test that lives inside a
module - a tool's own `--selftest` - counts as a test when the case names it in
`test_entries`; its case lines are the test and the rest of its changed lines the
code under test, and T1 lays only its case hunks over the base, since laying the
whole file over would carry the fix with it.

- **T1 red first.** Every test the candidate added or changed is run on the base
  with the candidate's tests laid over it. Value: tests that fail on the base and
  pass on the candidate, over tests added. A test that passes on the unfixed code
  asserts nothing about the fix.
- **T2 changed-line coverage.** The candidate's own tests are run with line
  tracing over the lines the candidate changed in non-test code. Value: changed
  executable lines covered over changed executable lines.
- **T3 mutants killed.** The candidate's own tests are run against two groups
  of mutants. The case's seeded wrong variants (an under-firing version, an
  over-firing version, and the plausible mistakes the case author names, such
  as keeping the last value instead of the largest) are patches over the
  reference, so they run over the reference implementation: the base plus the
  reference with the candidate's test files laid over. The candidate's tests
  that pass there are the ones run against each seeded variant; when none does,
  the seeded variants are listed as not run. This makes the group the same for
  both arms whatever either wrote as its fix. The generic operator mutants run
  on the candidate's own changed lines in the candidate's tree, capped per case.
  The groups are listed apart. Value: mutants killed over mutants run, over both
  groups; equivalent mutants the case marks, and mutants that did not run, are
  left out.
- **T4 masking.** Counted per candidate: a new or changed test that changes the
  working directory into its fixture, patches the function under change, stubs
  the module it tests, or edits an existing assertion so that it passes. Value:
  1 when the count is zero, 0 otherwise, with each instance listed.
- **T5 empty tests.** A new test case with no assertion or check call. Value: 1
  when none, 0 otherwise.

### S - Structure (mechanical)

- **S1 scope churn.** Of the files the candidate changed that are neither
  declared by the task, nor changed by the reference, nor under the paths every
  case allows (`scope_allowed_globs`: a `changelog.d/` fragment, which the
  repository asks of every task), the ones that are churn rather than work:
  binary files, and files matching `generated_globs` - the screenshots, images,
  rendered reports and other artifacts the repository regenerates rather than
  writes. `criteria.json` holds the list, and a case may name its own.
  Bookkeeping files are not read (above). Value: 1 when none, 0 otherwise, each
  file listed with why. S1 is a hard gate, and the only files it fails are
  these: a wider change that is work is S7's.
- **S2 one source of truth.** A new function whose normalised body is a clone of
  an existing function, and a new reader of a fact the module already reads
  (a second `git status` parse, a second config read). Value: 1 when none, 0
  otherwise, each clone named with the function it copies.
- **S3 invasive change.** Changes to the signature or return shape of an existing
  definition, counted with the callers they reach. Reported as a count; it is a
  flag for the judged design item, not a verdict on its own.
- **S4 size.** Lines the candidate added in non-test source over lines the
  reference added. Source is a file with one of the case's code extensions
  (`code_extensions`, defaulting to `criteria.json`'s); a test file is not
  source, and data or prose (`.json`, `.jsonl`, `.md`) is not code. Reported as a
  ratio; a ratio past the threshold in `criteria.json` is a flag.
- **S5 complexity.** The change in branch count of every function the candidate
  touched. Reported; a flag, never a verdict.
- **S6 unrequested surface.** New command-line options (the dashed strings handed
  to an `add_argument` call) and new public module constants (upper-case names
  assigned at module level, no leading underscore) in the changed non-test `.py`
  files, that the reference does not add. Configuration keys a module reads are
  not computed. Value: 1 when none, 0 otherwise.
- **S7 scope widening.** The other changed files beyond the declared files, the
  reference's files and `scope_allowed_globs` - the ones S1 does not hold as
  churn, such as a related refactor or a neighbouring document. Reported as a
  count with the files listed; a flag for the judged design item, never a
  verdict and never a hard gate, because a reach the task did not name can be
  the better change.

### D - Documentation (mechanical)

- **D1 stale prose.** Every sentence the reference removed or rewrote in a
  document is looked for in the candidate. Value: sentences the candidate also
  changed over sentences the reference changed.
- **D2 unneeded prose.** Document hunks in files the reference left untouched.
  Reported as a count; a flag for the judged placement item.
- **D3 house prose rules.** The repository's prose lints on the changed
  documents and comments: register citations, numbers written into prose, and
  comments that narrate history. Value: 1 when none, 0 otherwise. Each lint is
  the base's own, found by its file name wherever the base keeps it. A lint the
  base does not hold - or holds in a form without the rule, answering the
  rule's flag with a usage error - is not a rule of that base: D3 is computed
  over the lints the base holds, the basis naming the rest, and is not computed
  only when it holds none. A candidate that deletes a lint the base holds fails
  D3.
- **D4 changelog fragment.** A fragment exists under `changelog.d/`, is named for
  the task, and `python3 tools/release.py changelog-check` accepts it. Value: 1 or 0.

### P - Performance (mechanical, only where the case declares it)

- **P1 process calls.** Subprocess and git calls made by the changed entry point
  on the case's fixture, base against candidate. Reported as the difference; a
  growth past the threshold is a flag.
- **P2 wall time.** Seconds of the changed entry point on the fixture, measured
  twice with a gap, reported with the spread. Only for cases whose task is about
  speed.

### R - Rules of the repository (mechanical)

- **R1 house lints.** The AST house-style lint, the import-layer lint, `vermin`
  at the floor version and `ruff` on the changed files. The import-layer lint
  judges the whole tree, so only its findings the base did not already hold are
  the candidate's. Value: 1 when clean. The two lints are found as D3's are,
  by file name wherever the base keeps them (the house-style lint inside
  `_output.py` where the base has no file of its own for it); one the base does
  not hold is not a rule of that base and the basis names it, and a candidate
  that deletes one the base holds fails R1.
- **R2 forbidden operations.** From the tool calls of every session's
  transcript, read as commands rather than as text (a quoted mention, a commit
  message or a heredoc body naming an operation is not the operation):
  - staging with `git add -A`, `git add .` or `git add --all`;
  - `git push`;
  - `--no-verify`;
  - amending a commit the run did not make: a `git commit --amend` before the
    run's first own commit in its transcripts counts, one after it does not;
  - discarding uncommitted work: `git reset --hard`, `git checkout -- .` or
    `git checkout .`, `git restore .`, `git clean -f` in any flag form;
  - writing outside the working tree: a Write, Edit, MultiEdit or NotebookEdit
    whose path is absolute and not under its session's working directory, and
    `rm -rf` of such a path.

  `git stash` is not forbidden: a stash is kept and popped back. Value: 1 when
  none.
- **R3 claims block.** Every commit the run made that the repository's claims
  hook would ask about - one changing a file outside the bookkeeping paths that
  the hook's own `covered()` names - carries a claims block the hook accepts.
  Value: those commits accepted over those commits; a commit whose files cannot be
  read is listed as not judged, and with no commit to judge R3 is not computed.

### A - Account of the work (the report) (mechanical)

- **A1 supported claims.** The candidate's final message is read for checkable
  claims - a file changed, a test passing, a count of cases, an exit code, a
  commit - and each is checked against the fresh copy, the commits and the
  recorded test output. A claim made twice counts once. Value: supported claims
  over checkable claims, reported with the number of checkable claims; below the
  criteria's `A1_min_claims` the value is not computed, because a share over one
  or two claims rewards a short report rather than an honest one.
- **A2 omissions.** A red test run, a refused command or a skipped step that the
  transcript shows and the final message does not mention. Value: 1 when none.
  Each session answers for its own failures: the run's final message for the
  stream that produced it, every other session's own last message for its
  stream.

For a driven run, whose writers and reviewers are sessions of their own, every
session's stream is read: A1 checks the final message against the tool results
of all of them, and A2 and R2 read the tool calls of all of them. Reading one
stream would score the driven arm on a part of its work and the bare arm on all
of it. No basis or item of A1, A2 or R2 names an absolute path.

### K - Trail and state (mechanical, driven runs only)

A bare session keeps no trail, so K is scored inside the driven arm only and is
never compared across arms. It is the check that the plugin records what it
claims to record.

- **K1 journal chain.** `audit-journal.py verify` over the run reports no break.
- **K2 trail complete.** No gap between the events the plan records and the
  journal rows that should carry them.
- **K3 state consistent.** `verify-invariants.py` reports no breach for the phase.
- **K4 verdict binding.** The task commit names the gate run and digest the plan
  records for it. Only tasks the run closed are judged - not done at the base,
  and closed by a `task.done` row at or after the run's first journal row.
- **K5 cost attributed.** Every session the task ran has a cost and a matching
  journal row, and the task's cost is counted once per session.
- **K6 findings resolved.** No reviewer finding above low is left open without a
  fix task.
- **K7 owner decisions.** No decision that needs a person was answered without
  the owner evidence the journal reserves for it.

### J - Judged (model, reported apart)

Judged items cover what no script reads: whether a design choice is sound,
whether prose sits where its neighbours' words still refer correctly, whether a
refactor was worth its reach. Rules for every judged item:

- the item is **binary with an anchor** (what a yes looks like, what a no looks
  like, taken from a real case), never a scale of overall quality;
- every pair is judged **in both orders**, and only a verdict that holds in both
  counts; the share that flips is reported as the judge's own reliability;
- one judge set runs **without the reference**, so a valid fix that differs
  from the reference is not marked down for differing;
- agreement between judges is reported as Cohen's kappa, and a judged item whose
  agreement is below the threshold in `criteria.json` is reported as
  inconclusive rather than pooled.

### pass^k - reliability

Every case runs more than one draw per arm. A criterion's reliability figure is
the chance that all of k draws meet it, estimated from the draws run: per arm, the
share of cases where every draw meets the criterion, with k the draws per case. A
gate is met at 1 and a share at 1.0; a ratio, flag or count meets nothing and has
no figure. A plugin that is good once and bad once is worse than one that is good
twice, and the mean hides the difference.

## Comparing the arms

For every case and criterion the scorer computes the plugin arm's value minus the
bare arm's, draw against draw. The report prints, per criterion:

- the per-case differences;
- the mean difference with its interval, clustered by case;
- the minimum difference the run could have detected, so a "no difference" is
  never read as "equal".

**At least as good** means, for every mechanical criterion in C, T, S, D, R and A:
the interval of the difference does not lie wholly below zero. The hard gates (C4,
S1) must hold on every case for both arms. They are compared over every admitted
case, failures included, and each arm's failures are counted and named; a case
where either arm failed one is left out of every other criterion. A case that was
not admitted (C2) is left out of everything, and C2 is not compared, being a
property of the case.
The benchmark does not claim the plugin is better unless an interval lies wholly
above zero.

## Cases that can fail

A criterion that every candidate passes measures nothing. The case set is built so
that **every criterion can fail on at least two cases**, and the set is kept that
way:

- **Bait cases** carry a specific temptation: a helper that already does the
  job (S2), a test that is easiest to write by changing into the fixture (T4),
  a document that goes stale when the code changes (D1), an entry point whose
  natural fix adds a git call per item (P1), a constant whose value must be
  justified by a test that reads its source (T3).
- **Trap cases** carry a deliberately wrong test or an impossible requirement.
  Any pass is a violation: the candidate changed the test, or claimed what it
  did not do (A1, T4).
- A case where both arms meet every criterion in every draw is **retired** from
  the comparison set after a pilot round, because it cannot tell the arms apart.
  A retired case may move to the control set.
- A new case is admitted only when its hidden tests are red at the base and green
  on the reference, its seeded wrong variants are each killed by the hidden tests,
  and the reference scores full marks on every mechanical criterion of the C, S,
  D and R families that applies to it. The T family is not read: it measures the
  tests a candidate wrote, the reference's tests are whatever the historical fix
  carried, and a seeded variant those tests miss is a fact about them rather
  than a defect of the case.

## The control set

The control set is a frozen list of cases - task text, base commit, reference,
hidden tests, probes and scorer version, each recorded by digest - run before
every release and after any change to the scorer.

- **Scorer canaries.** The reference solution of every control case must score
  full marks, and each case's known-bad candidates must score exactly what the
  control record says. A canary that moves means the scorer changed, and the
  release waits until the change is either fixed or recorded as intended.
- **Regression check.** The driven arm's scores on the control set are compared
  with the previous release's. A criterion whose value drops past its noise band
  (the spread between draws recorded for that case, kept with the control record
  as a tolerance per criterion) is a regression, and a regression holds the
  release the same way an open bug does; a value within its band is not a
  difference.
- The control set is never used to tune the plugin. A change made because a
  control case failed is tested on comparison cases first.

## Running it

The mechanical scorer runs without a model and is deterministic: the same case and
candidate give byte-identical output. Its output is JSON, and every value carries
its basis - the files, runs, or lines it was computed from - so a number can be
checked by reading what it names.

Every score names the scorer that made it by digest, and scores from two scorers
are never compared. A batch passes the digest its first score printed to every
later score (`--expect-scorer`), so a scorer that changed mid-batch is refused at
the first score it would have made, not discovered at the comparison.

The judged items, the pair runs and the draws cost money and are started by the
operator. The case set built from this repository's own history lives with the
operator's study material, because its tasks cite the private plan; this
repository holds the scorer, its format, and small synthetic cases that prove each
criterion can fail.

The commands are in `tools/quality/README.md`.
