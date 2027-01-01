# Execute the task — orchestrator reference

**No pipeline command reads this file first, and the main loop does not perform these steps
by hand any more.** The step driver, `scripts/governance/drive-phase.py`, performs every step
below that needs no judgement - the start, the computed brief, the recorded gate, the stamp
grade, the commit and the close - as the existing verbs, in this order, and prints the rule a
step needs at that step; every writer and reviewer is a session, and the drive files its last message itself.
`tools/measure-context.py --gate` (in the source repository) holds that no pipeline command reads a reference file first.
This file is the reference for what each step does and why, for the guide agent and for a
reader who asks: where it says "you", read the step the driver runs. What each `/audit:task`
verb writes and refuses, and what the run commands leave behind, is
`reference/verbs-in-full.md`.

## Execute the task

1. a. **Phase entry** (first started task of the phase, or after an interruption) is the verb's in
   step 2: `audit-task start` sets `phase.status`, and on the sharded layout writes
   `phase.claim`, in the same write as the task. **On a claim refusal, relay it the way
   `reference/manifest-conventions.md` → *The operator's words go in unchanged* states** — it
   refuses only while another session's claim may still be live or unaskable.
   b.–c. **The branch and `phase.baseRef` are the verb's in step 2.** `audit-task start` cuts
      the phase branch from its resolved parent on the phase's first task (or records the one
      `/audit:worktree add` checked out), writes `baseRef`, and refuses — naming why — when HEAD
      is anywhere else; see `reference/orchestrator.md`'s **Phase entry**. Do not cut or switch
      the branch by hand first: on a refusal, stop and ask the human.
   **Before that, `next` asks the `phase-tree` decision** (`decide-phase-tree`, signal `ask`) when
   the checkout it runs in is not the one to walk the phase from: another worktree holds the
   phase's branch (`go-there` or `block`), or the branch is still to be cut while
   `executor.waveWidth` or `executor.worktreeRoot` puts the tasks in trees of their own
   (`make-tree` or `here`). `go-there` prints the `cd <tree> && next <phase>` chain, `make-tree`
   commits this checkout's uncommitted plan record first (a record-only state commit, so the
   tree it cuts from the parent's head holds what the drive acted on), then runs
   `manage-worktrees.py add` and chains to the tree it made (under `auto`, the loop goes on in that
   tree rather than ending, and says so on its first line), `here` takes the branch cut in
   this checkout, and `block` (which needs `--reason`) stops the drive. While the decision is open
   it writes nothing - no plan edit, no drive state, no commit - so no answer is recorded and the decision is
   asked again on the next `next`.
2. **Promote the task — through the script, not by hand:**
   ```
   python3 "${CLAUDE_PLUGIN_ROOT}/scripts/manifest/audit-task.py" start <taskId>
   ```
   **On a readiness refusal, relay it the same way** (`reference/manifest-conventions.md` →
   *The operator's words go in unchanged*). It sets `task.status = "in_progress"`, stamps
   `startedAt`, and does `task.attempts += 1` — in
   the phase's manifest file (the shard when sharded), under the lock, revalidated and journaled.
   **If the increment would take `attempts` past `maxAttempts` (default 3), it REFUSES rather than
   spawn** — that transition still owes an ADO echo and a human, neither of which the verb can
   supply — so on that refusal do NOT spawn: set the task blocked through the verb,
   `audit-task.py block <taskId> --reason "<attempts exhausted: the last red gate's reason>"`,
   and surface it to the human. The verb writes `status` and `blockedReason` with a `task.block`
   row; nothing refuses a hand edit of the status, but only the verb records why. A task entering
   `blocked` gets the **ADO echo** (`reference/orchestrator.md` → **ADO echo**), which the verb
   does not send.
3. **Start the writer session - the drive does, through `run-agent-session.py --role writer`.**
   The dispatch it prints is one `run:` line. The writer is always a top-level session in the
   task's own tree: never an Agent, and never a definition from `agents/`. It runs on
   `executor.writerModel` when that key is set and on the task's own `model` when it is not
   (an alias passed to `claude --model` unchanged for Claude Code to resolve, the session record
   naming the id it resolved to; a full id pins the model), under the ceiling
   `executor.writerBudgetUsd` names, which a run that writes requires. Effort and model ride the
   run line, so an audit's cost and latency do not depend on the effort the invoking session runs at.
   - **The prompt is computed, and the session is started on it.**
     ```
     python3 "${CLAUDE_PLUGIN_ROOT}/scripts/status/audit-lookup.py" <manifestPath> brief <taskId> --role writer
     ```
     writes the prompt the writer's top-level session is started on (`compose_writer_prompt`'s
     driven composition): the task's own text, with no rules, skills or filing command in it, and
     in place of the gate's commands only the commands for the suites the writer itself runs and
     the suites its declared files can break, then the sentence that the drive measures the gate
     after the session and a red comes back to it. The plain composition - the gate's commands
     listed, in the layout the baseline measured - is the measurement's plain arm, never what a
     writer the drive dispatches is handed. The red-first proof, the stamp, the recorded gate and the filing of the writer's claim
     are the drive's steps, in the order *The drive settles the writer session* below gives. A
     prompt typed by hand is checked by nothing; the computed one is held by
     `audit-lookup.py`'s cases in `tests/test_audit_lookup.py` (in the source repository).
   - **The skills the plan names are resolved, then named to the session.** `_areas.resolve_skills`
     resolves a task's list as `meta.defaultSkills` first, then each tag's
     `meta.areas[tag].skills`, then every area whose root holds a declared file, then
     `task.skills`, deduped, area first — house conventions
     before task specifics, because a session that reads the specifics first has already made the
     decisions the conventions were meant to inform. The drive passes the resolved names to the
     session runner (`session_skills`, then one `--skill` per name in `writer_argv`), and the
     runner discloses each by name, description and checklist, the body loading through the
     Skill tool; the prompt above carries none of them. `/audit:doctor` names every skill the
     plan uses (`plan_skill_refs`). Nothing checks whether the writer applied a skill.
   - **Test discipline by `task.tests.mode`** is what the task owes, and the drive checks it:
     - `tdd` → a test asserting each item in `task.tests.add`, written from the task's own
       text before the implementation it will run against, that **FAILS on current code**
       (proves the bug) and is green once the work is in. (`tests.expectRedFirst` is true here; a
       tdd fix task that names no case has it false, owes no red, and is filed red-first
       `not-attempted` with no command.)
     - `regression` → the fix, and a test locking the corrected behavior (`task.tests.add`).
     - `gate-only` → no new test; only `task.tests.gate` stays green.

     **Ask what happened to the PROOF, not only to the gate.** A gate verdict says the
     suite is green; it cannot say whether the new assertion was ever watched failing, and
     an assertion nobody has seen fail may be asserting nothing. So the outcome carries
     `redFirst` = `{status, basis, at}` beside the gates, in one of three words: `proved` (it
     was watched going red — at least one test collected and an assertion failing — and the
     basis is the command, its exit code and the tally), `could-not-prove` (the proof was
     attempted and something that is not the work refused it, or the run reached no
     assertion: a compile error, an import error or zero tests collected is not a red
     unless the task introduces the symbol the run fails on; a refusal goes in the basis
     **verbatim**), or `not-attempted` (none was owed, and the basis says why).
     `schema/audit-plan.schema.json`'s `redFirst` block declares the words, and the drive,
     not the writer, takes the proof and files it.

     **A red proved after the fix is in runs in a throwaway tree, never in the shared one.**
     The drive runs the resolved helper, beside the stamp command below:

     ```
     python3 "${CLAUDE_PLUGIN_ROOT}/scripts/governance/stamp-verification.py" red \
         --project <gitRoot> --manifest <manifestPath> --task <taskId> -- <test command>
     ```

     It checks HEAD out with `git worktree add --detach` into a temp directory, copies the
     task's declared test files from the working tree over it, runs the command there,
     removes the throwaway in a `finally` and reports whether the removal held, and prints
     the `redFirst` block, naming the failing case it rests on — which must be one of the
     task's own. A red counts only against a GREEN baseline: HEAD's own test files, run FIRST
     with the same command on HEAD's code and every declared test file new at HEAD laid
     over as an empty file (a jest or vitest one is left absent instead), must be green —
     exit 0 with no failure, or an exit 5 whose one runner's tally counts nothing run and
     nothing failed, or, for a file left absent, the runner's own no-test-file sentence
     with no case or failure counted (step 1 of the `stamp-verification.py` section of
     `PLUGIN-BUILD-GUIDE.md` is the full rule) — and the fix run (the task's
     test files on the working tree's code) must turn every failure green. A failure is
     the task's own, a new case or an edited one, only where the runner locates it in a
     declared test file (a pytest node id's path, unittest `-v`'s module matched by its
     trailing components, or a run of exactly one declared file), the class the runner
     names there defines it (its last real binding there, read by ast, and not replaced
     later by an assignment to `<class>.<case>` or a `setattr` naming it literally; any
     other attribute or subscript assignment binds nothing), and no test file anywhere in
     HEAD's tree holds an ast-identical def under the same class chain and name; a house
     run's one script is
     compared whole, and a script identical to one of HEAD's test files is refused. So a
     HEAD case the task's file imports, inherits or loads, a moved file's case and a copied
     case are not credited unless the task edited the definition (under a house run, the
     script), and a runner that locates no
     failure is `could-not-prove`. Every run has a
     fresh home and temp directory of its own. A command
     already red at HEAD is `could-not-prove`: narrow the command to the task's cases.
     `--case` narrows to the ids or labels it names, held to that same test: it must name a
     case that failed an assertion in the task's run. The drive
     derives the introduced symbols from the task's diff and passes them as
     `--derive-introduces`; `--introduces <symbol>` is the override, and is where "the task introduces the symbol" is decided: an
     identifier absent from HEAD's copy of every declared implementation file and present
     in the working tree's, a final import/attribute/name error naming it — or a house
     suite's abort line, or a JS missing-module line resolving to a declared source the
     task changed — and a second run with the working tree's implementation copied in that
     loses that error and reaches its assertions. An inline suite (a test file only because
     `tests.add` names it) is run with HEAD's copy plus only its hunks inside test
     definitions; where no such split exists the red is `could-not-prove` with that reason. The throwaway holds tracked files only and runs with a scrubbed
     environment; `--deps-from <dir>` (`--project` by default) links in its ignored
     dependency directories (`node_modules` at any depth, `.venv`) entry by entry, named
     on the output's `dependencies:` line. Its leaks are named, not closed: a link landing
     in the shared tree outside every dependency directory (a workspace package, an
     editable install) is found by `workspace_links()`, the directory holding it is
     skipped and named on the `dependencies:` line, and the run goes ahead without it;
     a runner's write into a linked entry lands in the
     source checkout unwatched; the user's `~/.npmrc` and an untracked project one never
     reach the fresh home. Any other untracked dependency still comes back
     `could-not-prove`. The runners whose tally the helper reads are `house`, `pytest`,
     `unittest`, `jest`, `vitest` and `maestro`. The output decides rather than the command, so a
     wrapper counts when the runner it wraps prints its own tally, and a run printing
     none of theirs is `could-not-prove` whatever was linked in. `runner_list_drift()`
     in `tools/lints/_refs.py` (in the source repository) reads that list off `TALLY_READERS` and fails
     the build when this sentence drifts from it. The drive runs the helper itself, so a writer
     is never asked to undo its fix in the shared tree for the length of the run, which is a write
     over ground siblings are editing.

     **One vocabulary, checked.** The schema enum is the one source: the writer's claim
     offers exactly its words, and the reviewer's offers those plus its declared
     reviewer-only `not-proved` — `red_first_vocabulary_drift()` in
     `tools/lints/_refs.py` (in the source repository) fails the build otherwise, and `red_first_drift()`
     beside it holds that every document naming a red-first proof offers the third word.
     **A FILED claim carries the block, and the filing verb is what checks it**: the drive files
     the writer session's claim on the task in its shard through `audit-task.py file-return`,
     which refuses a claim whose `redFirst` is missing, has no basis, or holds a word outside the
     schema enum, writing nothing. Words left in the session's message and never filed are
     checked by nothing, so a block that did not come back is recorded as absent rather than
     filled in.
   - **A reported verification carries the tree it was taken on.** Evidence names a command and
     an exit code; it does not say *which tree*, and a claim about a tree that has since moved
     reads exactly like one that is still true. That is one structure behind five separate
     failures in a single parallel run here — case counts quoted after the patch they described
     had landed on a different tree, a patch taken against a branch that had moved and silently
     reverting a sibling's work, a green gate still being cited after an edit landed. So the drive
     takes the stamp of what it verified itself, after the red-first helper and before it files the
     claim, and the claim carries it in `stamp`:

     ```
     python3 "${CLAUDE_PLUGIN_ROOT}/scripts/governance/stamp-verification.py" take \
         --project <gitRoot> --manifest <manifestPath> --task <taskId>
     ```

     The drive resolves `${CLAUDE_PLUGIN_ROOT}` from the copy the session it runs in is on and
     re-resolves it if the plugin updates mid-run, saying so in its output;
     `reference/orchestrator.md`'s non-negotiable guardrails say where a session still running
     from the old copy would show up.
   - **What the writer's claim holds, once the drive has filed it.** The gate it covers follows
     `executor.runsGate`: the whole of `task.tests.gate` on `full` (through `run-test-gate.py`,
     which applies `meta.nodePreamble` itself), only its own added test(s) on `own-tests`, or
     nothing on `never`. `gates` is per gate command that ran (`{}` on `never`), `outcome` = `{ technical, descriptive }`, `testsAdded` (the
     test names that become `task.verifiedBy`), `casesAdded` (**the one binding of a declared
     test to its case: per `tests.add` entry, by index, the case id the suite prints - never a
     title**; no title wording is read, an entry with no id or with an id the suite did not print
     is named as a gap by the drive and printed in the reviewer's brief, and nothing refuses the
     filing over it), `redFirst` (above), `stamp` (the tree its claims are about) and, when a
     skill asked for one, `claims`. The drive hands that object to `audit-task.py file-return`, which checks the shape
     - it exits 2 naming a missing field and writes nothing - and writes a well-formed claim
     once, to a path it derives from the task and its current start. **Words in the session's
     message that were never filed are prose, and nothing parses them**, so a field that did not
     come back is recorded as absent and never filled in.
   - **The drive settles the writer session, whichever model it ran on: it runs the verbs
     once the session's record holds a result**
     (`writer_settle` in `drive-phase.py`); a round that produced no result proves and
     files nothing and meets `no-writer-result`, which names the record and the stream it
     read and takes `retry` or `block`. Every session a start runs is recorded on the task
     in the plan (`sessions`) once a step reads its outcome, and a resume goes to the
     session recorded there. Each dispatch also leaves a hand-out beside its record before
     its command is printed, so the dispatches are rebuilt for both roles from those
     files and the task (`dispatches_on_disk`): a finished outcome no step had read
     is read and the drive goes on, and a dispatch whose record holds no outcome yet is
     waited on by that record - whether its session is running, never started or died
     before writing is not on disk, so the drive waits in all three cases and prints the
     command its hand-out holds again. No dispatch is handed a record that exists. In this order:
     1. **A move of HEAD stops it, and nothing is filed.** Commits on top of the dispatch's
        HEAD that touch the task's files are `writer-committed`, naming the commit: a human
        takes it out of history, keeping its changes, and `recheck` goes on. Any other move
        is `head-moved`, and a HEAD git cannot name is `head-unknown`; `file` reads HEAD
        again and goes on.
     2. **Red-first, through git, held.** Only a task that owes a red-first proof owes it -
        `tdd`, with `tests.expectRedFirst` not false (`_filed_returns.owes_red_first`). Any
        other mode is `not-attempted` with the mode as its basis, and a `tdd` task whose
        `expectRedFirst` is false is `not-attempted` with that field as its basis.
        `stamp-verification.py red` runs with
        the arguments the drive builds (`red_args`) over the command that runs the
        task's `tests.add` suites (`_suite_command.suite_command`, the one reader of
        the command `red_args` puts after `--`): the gate command naming one of them as a path, else
        the command the writer's prompt derives for them from a declared step whose
        runner the plan spells with that kind of suite - in a throwaway at HEAD with
        only the task's test files copied over it, so it proves red on the uncommitted change - plus
        `--fix-by-gate`, which the first proof never passes: the helper makes the baseline and
        the task's run and leaves the fix run to the task gate, its block saying
        `fixLeg: task-gate`. No derivable command
        is `could-not-prove` with that basis. A red the helper will not grade, or a
        re-proof that stops proving, is `red-refused-writer`: `resume` sends the helper's
        words to the session. A proof that runs the helper is made by a background child
        (`dispatch-proof`, beside the gate or alone); a child that ends with no outcome -
        killed, or raising, which it marks on its way out - is launched again, and once
        `CANCELLED_BOUND` of them are lost in a row in one writer round at one HEAD
        (`drive-phase.py`'s `proof_lost_stop`) it stops as `proof-lost`, an `ask` that stays
        open until answered: `rerun` launches it once more, `block` stops the task with the
        reason.
     3. **The recorded gate.** A gate step whose recorded mean outlives the Bash
        tool's foreground bound, or that no run has measured, is dispatched to the
        background (`dispatch-gate`, then `wait-gate`) and decided from its recorded
        row; a measured-fast one runs inline. A run recorded as cancelled (stopped
        mid-run, no verdict) is dispatched again under a new launch token with no
        attempt spent; once `CANCELLED_BOUND` cancelled runs of that gate come in
        a row (`drive-phase.py`), it stops as
        `gate-cancelled` (`phase-gate-cancelled` for the phase's gate), an `ask`
        that stays open until answered: `rerun` launches it once more, `block`
        (`decline` for the phase) stops it with the reason. A run recorded as
        `could-not-run` reached no verdict, so no writer round is sent over
        it, and neither is a `timed-out` one with a step that names a failing
        check: the drive measures the gate again itself, naming the
        timeouts and machine line the record holds, and once `CANCELLED_BOUND`
        such runs stand on one start it asks `gate-unmeasured`, whose answers
        are a human's - `rerun`, `override` with a reason, `block`
        (`settle_unmeasured` in `drive-phase.py`). A red that names no failing
        check - a block that did not report, a suite killed at its timeout, a
        change in the checkout's `.claude/` no suite is named for, a crash out
        of the project's code before the sweep's summary, a step the gate
        stopped at its own timeout - is a red whose cause is open: the work
        makes each of those, and so does the machine. The drive measures it
        once more, once per writer round; green is noted as a flake and the task
        goes on; the same shape again is compared with the base - green there
        sends the writer with those rows as its failure (a timed-out step by
        its name and its seconds), red there too - stopped there too, for a
        timed-out step - (or a
        base nobody can know) asks `gate-unmeasured` with what each run showed
        (`settle_unattributed`, `unattributed_decision`). A launch no readable
        run carries while its subject's own record cannot be read is waited on
        with that record named, only to its gate steps times the gate runner's
        step timeout plus the foreground bound, then asked the same way
        (`unread_launch`). A red with no comparable base run has
        its base measured once per start, chosen the same way over its red steps:
        past the bound, unmeasured, or under `auto` it is `dispatch-base` (a
        `drive-phase.py base-run` in the background, which writes only a record of
        its own that `next` folds into the start's mark), then `wait-base`: a red
        waits for its base, so no decision about it exists until that run ends, and
        the red's verdict is then read back from its recorded row as a background
        gate's is. A later start of the same task at that commit joins the running
        base run rather than starting a second, and waits on it too. The wait says
        how long it has waited and when its bound falls: the red steps times the
        gate runner's step timeout plus the foreground bound, from the run's start
        (`run_bound`). Past it, or once a recorded pid is held by a process that
        started after the launch named it (Linux reads the start in /proc, other
        POSIX systems through `ps`; Windows gives none, so only the bound ends its
        wait), the launch is read as cut short - its tree removed, its claim given
        back, nothing killed - and decided as a base nobody can know. The `run:`
        line run again after its run ran measures nothing and names what is open.
        Where a decision is
        answered, the drive refuses every answer that spends (`retry` an attempt,
        `resume` a session round, as `ANSWER_SPENDS` prices them) while the start's
        own base mark says its base is unmeasured - running, stopped before a
        reading, or decided unknown while it can still be measured - nothing spent;
        the printed decision does not offer them, and the refusal names the answers
        open. One measured fast runs inline. No base run starts
        for a red whose every failing suite, flow or case sits in a file the task's
        `tests.add` created - a regular file git places at no path of the base commit under
        the filesystem's own comparison of names and pairs with no base file by
        rename or copy, the suite list not cut - nor for one whose red steps a
        clean-tree run of that commit already measured (kept on the red task's
        record, `lastRun.baseRed.baseRuns`); the decision says which, and a kept
        run that cannot be read back is never the writer's. Of two `base-run`s
        started for one launch,
        the second refuses, measuring nothing: each claims the launch's record by an
        exclusive create first. A derived step's red is measured too: its failing
        suites are run again at the base, spelled as the gate spelled them, by the
        paths the step's name lists. The base tree is built at the red run's own
        recorded head, and HEAD is asked only whether it still holds that code: a
        HEAD that moved only inside the paths the recorder writes (the plan, the
        journal, the filed returns - `_evidence_io.recorded_paths`), as the drive's own
        record commit of the red does, is measured; one that moved anything else,
        or that git cannot compare with it, is not (`_verdict_binding.code_moved`).
        A red whose base commit fails every case it fails stops as
        `gate-red-base`, with no session sent, offering `block`, `rerun` and `override`. The
        owner goes on over the red by answering `override --reason "<why>"`: nothing is
        committed then, the reason is noted on the start bound to that red run, and the drive
        takes the task's ordinary way - whatever proof it owes, its reviewer, its close - with the close's
        commit carrying the reason as its `Audit-Override` trailer. The drive never takes that
        answer itself, and it is withheld while the red names no recorded run. It is worded the environment's
        only when the cases were compared at base and the declared
        `executor.worktreeSetup` built the base tree of a gate of more than one
        step; steps red at both runs whose runners name no case compare nothing,
        so that red stays `gate-red-base-unknown`, noting that the set-up base
        tree was red on the same steps (`environment_red`). A red no step of which can be run
        again at the base - its runner named no failing suite, or nothing can spell
        its suites - or whose HEAD has since moved the code has no base reading and
        goes to the writer like any such red; that is not the unknown stop, and
        such a base decides no later red of the start, which is measured on its
        own. Only a base never measured counts toward a stop - one whose code
        moved, or whose measurement stopped without a reading; a red whose
        steps cannot be re-run goes to the writer every time, bounded by the
        writer rounds: the second such base of one start stops as
        `gate-red-base-unknown`, under `next` and `auto` alike, saying the base
        was never measured and by how many tries, with `resume` and `retry`
        open; never another gate round, and no base run is launched for a red
        after it. The start's base mark counts them (`unmeasuredBefore`,
        `stoppedBefore`), `measure-base` carries the count (`baseTried`), and a
        new start counts from zero. A base nobody can
        know - the base run left no reading, failed or was killed, or its reading
        was taken for another red run - stops as `gate-red-base-unknown`, with no
        session sent and no round spent: `measure-base` measures the base again,
        `rerun` the gate, and the owner may go on over it with `override --reason`, as at
        `gate-red-base`; `resume` and `retry` are offered
        for a base that can never be measured and never recommended. Its signal is
        `ask` (`SIGNAL_VERBS`), which every pipeline command puts to the human
        (AskUserQuestion) before its `next:`; nothing in the drive checks who
        answered. Any other red
        goes back to the recorded session (`gate-red-writer`) while a resume round
        is left; with no recorded session, or past the last round, it is the plain
        `gate-red`.
        **What a task gate deferred to the phase gate is caught by.**
        A task gate narrowed to the suites its change reaches records the rest as deferred
        (`_evidence_io.DEFERRED_KEY`) - all but the suites one import from the change (a
        changed module's own suite, and its direct importers' while there are few of them),
        which run in the task's own gate and are never deferred. Nothing runs them between
        tasks: the phase gate runs every suite its tasks deferred at sign-off
        (`deferred_signoff_steps`), and a red there is the phase gate's, decided as any red
        phase gate is. A suite a task turned red may meet the next task's gate first, which
        reads it as `gate-red-base`.
        **A changed module's own staged suite runs as the blocks its change relates to.**
        When that suite is staged (a `STAGES` table), the task's gate runs only the blocks
        holding the cases the task added or edited, the blocks naming what it changed, and the
        blocks naming the first caller of a changed name no block names (`_gate_blocks`),
        through the sweep's `--blocks`, each with its relation printed; a module the task
        adds is related by its names and its importers' changes, never run whole for its
        bootstrap lines; a change it cannot relate runs the suite whole, said. The cut suite is owed to the phase gate, which
        runs every suite whole, so a block the task gate left out runs at sign-off. A block
        red there is traced in the background to the task that turned it red, and one fix
        task is filed per culprit, owing exactly its blocks; a red no single task turned is
        a human decision.
        **Under `auto` a reviewer due for the round runs beside this gate, not after it.**
        When `reviewer_due` makes a reviewer due over the held red-first - anything but
        `proved` under every `review.perTask` key, and a `proved` one too under `phase` and
        `always`, or under `signals` when `signals_fired` names a signal; only a quiet
        `signals` task goes without - or a send-back owes the review again, the round is filed first
        (step 4, with no gate ahead of it, since the reviewer's brief carries the filed
        return) and one `dispatch-gate` step launches the gate with the reviewer's session as
        its second `run:` line (`drive-phase.py review-beside`), over the same tree. When the
        proof itself ran beside the gate, its child does the same once the proof is held: it
        files the return, hands the reviewer out and runs it while the gate still runs. That
        filing names the run carrying the gate's launch token, when one is recorded, as the run
        it is filed over, green or red (`filed_over_run`), so a gate that ended first still
        decides. The
        brief of a reviewer beside the gate is written for that (`audit-lookup.py brief
        --beside-gate`): in place of the recorded gate run it says the gate is measuring this
        tree and is deliberately not an input, and prints no earlier run. Any other task reviewer's
        brief lists the recorded run's steps from its ledger row (exit or outcome, checks run, failing
        names with their basis, mutes), and - only when there is one - a `## Suites no gate step
        runs` section: each suite the task adds or its diff changes that no gate step names, with the
        writer prompt's reason line. An id the writer's submit did not run is worded by the gate step
        that did, when a recorded step ran its suite. The child judges the
        review as its filing records it, a `low` naming a contradicted clause raised to `med`
        (`floor_contradicted_clause`). A review
        that sends the task back stops the gate's run, which ends with no verdict: the next
        step spends it as stopped - a `gate.stopped` journal row with the run's id and the reason and no
        verdict, the run never read back as the task's evidence - and sends the
        task back, so the fix round is gated once. A clean review stops nothing; the task
        waits for the gate, and a red gate decides as above whichever finished first. Under
        `next` the gate still comes first and the reviewer after it: the main loop starts the
        runs, and nothing could stop the gate's. So it does for a wave member, whose gate step
        first brings its tree to the phase head, and for a proof whose fix leg is the gate's,
        whose filing binds the green run.
     4. **At the green gate, the stamp and the filing**, `audit-task.py file-return`, with
        a return the drive builds: the diff's paths, the proof's block with its HEAD and
        digest, every re-proof, the stamp, the `casesAdded` list the writer's answer names
        (one case id, or list of ids, per `tests.add` entry; an entry it names nothing for,
        or an id the gate did not print, stays a gap) with `casesAddedBasis` saying how it
        was read, and the last session's final message in `writerClaim`, as
        the session wrote it apart from the machine paths `file-return` scrubs from every
        committed return. That message is the writer's claim; the gate and the reviewer
        grade the work, never the message. A proof whose fix leg is the gate's is
        filed with the green run's id in `redFirst.fixLegRunId` only when that run -
        the `gated` mark's, read back from the ledger as `passed` - still holds for
        the tree being filed, asked at the filing (`held_green_moved`): the gate
        resolves to what it ran under (`stored_green`), and the declared files -
        the implementation among them - match the digest the run recorded of them
        (`testedState.scopeDigest`, compared by `_verdict_binding.digest_binding`,
        the committer's own comparison). A run that does not - an implementation
        edited while the helper ran, say - has its mark spent and the gate is
        measured again before anything binds (`regate_moved_green`); a red re-gate
        files nothing. The run must also have named each test
        file the proof was made over in its recorded coverage
        (`observations.coverage`, the gate's "declared file(s) named by the run"
        line), the path itself and not a source named after it, and holds a step of
        the proof's own command that stands for the fix run (`gate_binding`, each
        step read by `step_standing`). A held run that repeated an earlier run's
        verdict ran nothing itself, so it is followed to the run it repeats
        (`reusedFrom`): that measured run's steps, coverage and HEAD are the ones
        read, both runs must be `passed`, the id bound is the measured run's, and
        a repeat whose measured run the ledger does not hold binds nothing. The
        step ran in the measured run and was not copied from another one, exited 0
        with no outcome beside it, had no suite muted, and reported at least as
        many checks as the proof's task run collected (the helper's `fixLegOwes`).
        The count is the runner's own (`ran`), or for the selftest sweep, which
        reports none, the total its summary line printed (the step's
        `sweepCases`); a house suite run directly reports no count and so never
        stands. Where the task run's sweep graded files red and swept more than
        one, each of those files needs its own count printed on the step's sweep
        line, no lower than the task run's for it - a file the sweep's quiet form
        printed no line for, or one past the row's cut, is unknown and does not
        stand. The step may run the proof's command in one of three shapes
        (`proof_steps`): the command itself; the command joined with the affected
        suites into one call, its step named for the command followed by the
        affected steps; or the plan's bare recorded spelling
        (`meta.phaseGate.derived.spelling` with its `{paths}` word taken out),
        when the proof's command is that spelling over a list of paths. A joined
        or bare step's total spans suites the proof never ran, so it stands only
        on each proof file's own printed count, paths compared under one key
        (backslashes read as `/`, a leading `./` dropped) and only as equal: a
        file the task run graded red needs a count no lower than the task run's
        for it, any other proof file a printed count, and with no file graded red
        a single proof file needs a count no lower than the task run collected -
        several such files do not stand. Any other spelling binds nothing.
        Otherwise the helper is run again without `--fix-by-gate`, making the fix run
        as the first proof does, and that proof is held and filed, the reason noted
        in what the drive did (`fix_leg_proof`). `_filed_returns.fix_leg_problem`
        refuses a `fixLeg: task-gate` block with no run id, so neither path can file
        one unbound.

     **A proof is filed only over the HEAD and the declared files it was made on.** The
     held proof records the HEAD its throwaway ran at and the digests of the task's
     declared test files and declared implementation files, and `tree_since_proof` is
     the one reading of whether those still match. Every settle and the filing itself
     ask it, and a HEAD or a declared file that moved is proved again first, the changed
     test files noted on the task. A proof whose fix leg is the gate's read no
     implementation file, so a declared implementation file that moved is no drift of
     it: that edit is the bound gate run's question instead, and the filing binds a
     run only while the declared files match the digest it recorded, measuring the
     gate again when they do not (`held_green_moved`, above). A file the task does not declare is not in that
     reading: one the diff touches after the proof is caught later, when
     `commit-task-work.py`'s `attempt_refusal` refuses by name a path changed during the
     attempt that no in_progress task declares. **The digest binds the commit**:
     the close refuses with `tests-moved`, naming the files, while a test file differs
     from the locked digest - the filing and its review cover other bytes, so `retry`
     (a new start) is the way on. A file added under a declared test directory after
     the lock is not among the locked paths and is not compared. A test file the
     drive's own act moved - the recut of a member's tree at the phase head, or an
     integration carrying a sibling's bytes into it - is re-proved at the act and
     does not raise `tests-moved`: a red re-proof replaces the lock and records the
     act, its head and the previous digest beside it (`relock_moved_proof`), and a
     re-proof that is not red asks `red-refused` naming the act.
   - **After the subagent returns, YOU run the task's gate through the script and record it:**

     ```
     python3 "${CLAUDE_PLUGIN_ROOT}/scripts/governance/run-test-gate.py" \
         <manifestPath> <phaseId> --task <taskId> --record
     ```

     A run by hand MEASURES: it repeats no earlier verdict unless it names that run with
     `--reuse-only RUNID:DIGEST`, the id and the `record` digest the earlier run printed, so
     a row written into the plan by anything but a run you saw is never taken as green.

     A writer SESSION the drive dispatches is handed no recorder command and no gate command:
     its prompt lists, to run bare in the foreground, one path-scoped command per suite the
     task adds, the suites its declared files can break when that selection answers, and the
     pre-gate, and says the drive measures the task's gate after the session. Whatever the
     session runs, the recorder included, its run is never the task's gate: the drive measures
     the gate itself, and a red goes back to the session with its failing lines
     (`gate-red-writer`). A plan written by an older drive may still carry a `witnessed` start
     mark naming a writer's run it took as the gate; a red-first fix leg never binds to that run
     (`drive-phase.gate_binding`).

     It needs no `--project-dir`: with none it records into the project the manifest is in —
     its git toplevel, or its nearest `.claude/` outside its `docs/audit` directory
     (`_output.project_of_manifest`) — from whatever directory it is run, with or without a
     session behind it.

     Exit codes: `0` passed, `1` failed, `2` usage, **`3` the task's record was not written into
     its shard** (`GATE NOT RECORDED`, on a green or a red) — that is not a pass, and no file holds
     the run, so do what the `evidence: NOT recorded` line says and run again.

     **The run is the task's own gate plus every suite its change can break.** It reads what the
     task changed (a rename counts as both its paths) and adds the suites `_affected_tests` selects,
     each as a step named `affected/<arm>: <suites>` so the row says which arm put it there. A
     listing that cannot answer, or no path-scoped spelling to run the suites under, adds the
     phase gate instead, and the reason is printed. A task whose gate already is the phase's wide
     gate adds nothing. The phase's sign-off gate is unchanged, so the wide gate still runs once
     per phase.

     A run repeats an earlier MEASURED row (`GATE VERDICT REUSED`) only when that row carries
     this tree's identity, is the newest verdict for it, AND is a run the caller named with
     `--reuse-only RUNID:DIGEST`. The identity is the key a repeat is looked up by, never the
     reason to trust it: the row is plain JSON in the plan, so a row nobody named is measured
     over, and the run prints `measured, not repeated: run <id> ...` saying whether it was
     unnamed or its record was rewritten after it was recorded. The drive names only runs it saw
     recorded itself, so a green you recorded by hand is measured again rather than taken. The
     banner names the row it repeats (`repeats:`) and, when a newer row exists for the identity,
     says why that one was not taken (`newer row:`). To measure even a named run, pass
     `--no-reuse`; the drive's `rerun` answer does.

     A subagent executor's own run is what it develops against; **this** run is the one that
     becomes evidence. It has to be yours and not its, for the reason the script exists at all:
     the bracket, the check count, the coverage answer and the tree comparison are only true of a
     run the wrapper made. Every recorded task gate is a run the drive or you made, and the
     writer session the drive dispatches is no exception: it is handed no recorder command, as
     above. `--task` resolves that task's `tests.gate` when it declares one and falls
     back to the phase's otherwise, saying which — the preamble names the task and the phase, and
     a `graded by:` line sits under the `GATE …` banner — so a task with no gate of its own is never
     credited with having passed one. **A gate cleared on purpose is not "no gate":** a task whose
     `tests.gateBasis` is `cleared` (what `--gate-clear` writes) resolves EMPTY at task scope and
     the script says so and exits 0 without running anything - and under `--record` it writes an
     `empty-gate` row and pointer, so the done task carries evidence of that answer rather than
     tripping `--fail-on no-test-evidence`. The phase's `testGate` at sign-off is what still
     grades it, and where that is EMPTY too the line says review alone. Under `--task` the coverage lines also carry one `breadth:` clause
     when the run named suites the task neither declares nor is named after — both counts, never
     a refusal.

     **Grade the returned `stamp` before you quote anything the return says.** A claim whose
     stamp is stale is **re-taken, never argued with** — and re-taking is cheap, because the
     comparison names which field moved rather than saying only "stale":

     ```
     python3 "${CLAUDE_PLUGIN_ROOT}/scripts/governance/stamp-verification.py" compare \
         --project <gitRoot> --stamp "<the line the executor returned>"
     ```

     `current` exits 0, `stale` exits 1, and a tree git could not describe exits 3 — which is
     **not** "unchanged", and must not be read as one: a comparison that could not be made is
     the one answer that lets a wrong claim go on being cited. `head` moved means the branch
     moved under the work; `scopeDigest` moved means the declared files changed; `dirtyDigest`
     moved means some path's dirty status changed somewhere in the tree; `content` moved means
     the bytes git reports changed, which includes the case none of the other three fields can
     see: a rewrite of an already-dirty file the task does not declare, which in a shared tree
     is a sibling's in-flight edit. A moved `content` names the path(s) that moved on a
     `moved:` line when both stamps kept their per-path list. That list is bounded
     (`_tree_stamp.DIRTY_PATHS_LIMIT`), and over the bound the line says the path cannot be
     named rather than naming some. The paths this plugin's own recorder writes
     (`_evidence_io.recorded_paths`, derived again from the manifest the stamp stores) are left
     out of `content`, so your manifest and journal writes and a return filed between take and
     compare do not stale a stamp; the rest of the evidence directory is in `content`. A version-1 stamp carries no `content` field: it is graded on the other three and
     the comparison says that a rewrite of an undeclared dirty file was not compared. Every field
     prints its own limit (`says:`) beside it. **A filed return carries a stamp, because
     `file-return` refuses one without it**; a return handed back without filing is checked
     by nothing. The command makes a stamp checkable once it is there; the drive takes it and
     files it, and a claim that arrives without one is refused.

     **When the return and the row disagree, that is a DISCREPANCY and not a correction.**
     A return calling every gate green, against a row whose `status` is anything but
     `passed`, used to be settled by silently preferring this run: the plan came out right and
     the disagreement was written down nowhere. Record both readings in
     `task.outcome.technical` — what the return claimed, what the row answered, and its
     `runId` — and take whichever arm the gates below ask for; the arm is unchanged, what
     changes is that the record says the claim was wrong once, and the retry bullet below is
     what carries that into the next attempt. **It is not a verdict on the executor**, and
     reading it as one is the way to get it wrong: the tree is shared, so a sibling landing
     between the two runs turns a green into a red honestly, and the row's
     `attributionBasis` — plus `could-not-run`, which is what the gate answers when the red
     is in files this task does not declare — is what separates that case from a false claim.
     Nothing compares the two for you: the return is prose and no script reads it, so a
     comparison you did not make reads afterwards exactly like one that agreed.

     **And the RECORD says which, not just the terminal.** The row carries `gateSource`,
     `task` or `phase`, beside the `steps` that ran. Read that and never `scope`: `scope` is the
     pointer subject — it is what decides whether the plan's `testEvidence` block lands on the
     task or on the phase — so on a fallback run it reads `phase` beside a `taskId`, and a
     reader taking it for provenance is reading a contract about where the pointer went. A row
     recorded before the field existed carries no `gateSource` at all, and that means *unknown*
     rather than either answer.

     **Every entry of a gate runs, in the order it is declared.** There is no short
     circuit: an entry that exits non-zero does not stop the ones after it, so `steps` is both
     what ran and the whole declared list — which is what lets `failed` be read against it and
     `ranTotal` be a total rather than a floor. Two consequences for how you compose a gate.
     Putting a cheap entry first buys a reader the earlier line and buys the wall clock nothing,
     so do not order entries expecting a saving. And a cheap entry never stands in for an
     expensive one: a typecheck asks whether the program still type-checks and a suite asks
     whether behaviour still holds, and a task that changes a validation decorator so every
     schema default begins taking effect can type-check impeccably. The entry that asks the
     behaviour question belongs in every gate that could pass.

     **Read the two lines it prints ABOVE the verdict block.** `evidence: recorded <runId>` is the
     task's record in its shard, the run's only copy - no evidence row is written beside it;
     `pointer:` says the plan now names it. The record can be **refused** — another live writer
     may hold the plan's index lock past the record's wait — and then nothing holds the run, the
     gate exits 3 and says to re-run it once the lock is free: do what that line says.

     **A gate expected to outlast the Bash tool's foreground bound runs under
     `run_in_background`, and its verdict is read from its record, never from a truncated
     terminal.** The command above is unchanged; what changes is that you do not wait on its own
     terminal to scroll to the end. `evidence: recorded <runId>` is written **before** the banner
     prints, so the record is durable the moment the background job has one to show — read it back
     with `scripts/status/audit-lookup.py <manifestPath> run <runId>` (the id off that line) or
     `run latest --task <taskId>` when the id was not kept, exactly as
     `reference/orchestrator.md`'s **Answering one question about the trail** describes.
   - **Which task gets a reviewer of its own is `review.taskReviewRisk`'s and `review.perTask`'s
     answer, read by the driver's `reviewer_due` and nowhere else.** First the task's recorded
     `risk`: one the risk list leaves out (`["med", "high"]` when unset, so `low`) gets no
     reviewer under any key - the drive notes the reason on its start once
     (`reviewSkipped`), a close under `always` or `signals` records `not-asked` with that
     reason as its basis, and under `phase` the close records `deferred` and the phase review
     answers the task as it answers every other. A task with no risk recorded is reviewed.
     Past that, under every key, a task whose red-first did not come back
     `proved` (`could-not-prove`, `not-attempted`, `failed`, or none recorded) is reviewed before
     it closes. A `proved` one is reviewed too under `phase` - the shipped default - and under
     `always`, and under `signals` when `signals_fired` names a signal - and a round proved
     under `phase` or `always` is filed ahead of its gate with its reviewer beside it, as the
     paragraph on a reviewer beside the gate above says. Only a quiet `signals` task, one
     proved with no signal fired, goes unreviewed.
     Under `phase` the close records `intentCheck.answer = "deferred"` itself, whatever review preceded it, refuses
     every `--intent` word (a recorded fix task's `not-asked` excepted), and the phase review
     still answers every task at sign-off, which refuses until it has. A per-task review under
     `phase` is therefore additive. Under every key, a per-task review holding a finding above
     `low`, or a `diverges`, `cannot-tell` or `not-proved`, goes back to the task's writer session
     before anything is committed - once per start, its low findings filed to the phase's review
     at that moment - and the review of the fix round closes the task, its findings filed for
     sign-off's triage, **unless it still holds a `high` finding or one whose `kind` is
     `regression`**. That review is answered by no confirm and no commit: the drive asks
     `review-high` before the high-risk ask and the close, offering `fix` (the review's findings
     filed on the phase with a fix task for each one it holds, the task left unclosed, and the
     next `next` going on to the high-risk ask and the close), `resume` (one more writer round,
     a session round of the cap `MAX_RESUME_ROUNDS` in `drive-phase.py` holds, offered only
     while one is left) and `block` with a reason. A med or low finding keeps the route above.
     Only a second review still holding one of those intents is put to a human
     right after the close (the `review-answer` decision), and so is a `cannot-tell` whose
     `intent.missing` names the task's description, which no writer round supplies and which is
     therefore never sent back. While the owner's `#approve-diverges` grant is armed, a
     `review-answer` whose only item is `intent diverges` is not asked: the drive answers it
     `continue` with the grant's words, writes a `review.diverges.used` row, and names the task,
     the grant row and the findings it carries open to sign-off triage on its did-line.
     `done` does not itself refuse a
     `phase` close that no such review preceded; the driver's dispatch is what holds the rule.
     Under `signals` a reviewer runs only where a computed signal fires - a red-first proof that is not `proved`, or a return
     whose gates disagree with the recorded green - and a task with neither closes `not-asked`
     with the signals as its basis. Under `always`, every task gets the call below.
   - **Where it is due, ask the reviewer the intent question — one call per task, and only when
     the gate you just ran came back green.** A red gate already has its answer and the task goes
     back through step 2; there is nothing to bind a claim to yet. Spawn
     `subagent_type: "audit:audit-reviewer"`, `model = review.taskReviewModel` when the config
     sets it (`writer`: the task's own model), else `phase.review.model`, `description`
     starting with the task id, and **`mode: task`** in the prompt. **Its brief is computed
     too** —
     ```
     python3 "${CLAUDE_PLUGIN_ROOT}/scripts/status/audit-lookup.py" <manifestPath> brief <taskId> --role reviewer
     ```
     — and the reviewer is handed its path (no `--session`: that flag is the drive's reviewer
     session's, whose brief drops the return section this reviewer files through). It carries the executor's return for the task's
     current start - the return its writer's claim record holds as the brief is computed - so
     it is REFUSED (exit 4, no brief written) while there is none for that start: a reviewer
     cannot be briefed before the claim it checks exists. Its filed return names that record
     (`reviewedRecord`), and a reviewer return files once per writer round: a claim filed after the
     review replaces the writer's record, and the review - of claims it never saw - is set aside
     by every reader (`_filed_returns.reviewer_return`): `done` and the commit bind no review of an
     older round. The drive dispatches the reviewer again for the round the task holds before it
     asks the commit, and that review replaces the older one (`_filed_returns.task_reviewer_record`);
     a reviewer session that ended with no result for the new round is the no-reviewer-return
     decision, whose `not-asked` closes with no review bound. A reviewer session whose last
     message holds no return object the drive can read is not that decision: the drive notes the
     unreadable message once on the start and resumes the same session once, for the JSON alone
     (only when it ended normally), and when that is spent or does not apply asks
     reviewer-return-unread - `resume` asks the same session once more, `redispatch` hands the
     review to a fresh session, and `block` takes a reason. `redispatch` is withheld while the
     session stated findings, since a fresh session is handed none of them. Its phase twin is phase-return-unread, asked of
     the phase reviewer's and the validation pass's last message after the same one resume, with the same
     three answers: `redispatch` is withheld while the session stated findings and always for a
     validation pass, and `resume` is refused once the phase is no longer at the head the decision
     was asked at. A reviewer session whose last message the drive's
     filing refuses for its shape is the reviewer-return-refused decision: the refusal is kept on
     the start naming the session, which is never filed again; `re-review` dispatches a fresh
     session handed the refusal after its brief, and `block` blocks the task with the refusal as
     its reason. A session refused again under its own id is named once; sessions that were each
     refused are each named. The `vc` cases of `tests/test_drive_phase.py` hold it.
     The brief holds each of these, naming it, so the reviewer can report which input it did
     NOT get instead of assuming one:
     - the diff you are about to commit (`git diff -- <task.files>`), and `task.description`
       **verbatim** — what the task asked for, not your paraphrase of it;
     - the phase's `desiredOutcome`;
     - the executor's returned `outcome`, `technical` and `descriptive`, unedited. **This is
       the CLAIM, and it is the input sign-off cannot supply**: the phase diff has no way back
       to the task that produced each line, so a claim is bindable to its task only here;
     - its test evidence — the per-gate results it reported, `testsAdded`, and its `redFirst`
       word if it returned one. If it returned none, say that it returned none rather than
       leaving the input unmentioned.
     - the gate run you just recorded (`evidence: recorded <runId>`), so the reviewer reads
       your measurement instead of making a second one. Do **not** pass a review skill and do
       not ask it to invoke one — that is sign-off's call, and leaving it out is what keeps
       this one cheap;
     - the task's `tests.gate` **commands themselves**, resolved through `meta.buildCommands`
       where an entry is a `key:project` name. The run tells the reviewer the gate passed; the
       commands tell it which test files that gate selects, and that selection is the whole
       bound on the inherited-test question in `agents/audit-reviewer.md`. Hand it the phase's
       gate instead when the task declares none, saying which — an unbounded question is one
       the reviewer answers `not-asked`, which is the honest outcome and not a free one.

     The computed brief also asks it to go through the description clause by clause and to
     probe, by reading, the edges the change creates - a cycle, empty and duplicate input, a
     state the change must refuse - each mishandled edge a finding with its severity. Then,
     under *Outside the test's environment*, to run each changed behaviour through its real
     entry point (the verb, CLI or hook) from a context the tests did not set up, in the
     sandbox its session's runner makes and names (a copy with a repository of its own; a
     brief read by path has none and asks for no run), and to read each new test for
     environment masking - a chdir
     into its fixture, a patched global the production path lacks, a stub of the code under
     change - a fix that does not hold outside the test's setup being a `med` finding. The
     writer the drive dispatches is told the same rule in its prompt.

     It returns `intent.answer` — `matches` / `diverges` / `cannot-tell` — beside its ordinary
     `findings`, and the two are **routed apart** because they are different classes of
     problem: a finding names a file:line an executor can fix, a divergence names a
     disagreement between the diff, the description and the claim that only a human can
     settle. Read one as the other and one of them is lost.
     - `findings` → record them in `phase.review.findings` and handle them at sign-off the
       ordinary way (every actionable finding gets a NEW TASK there, created and started
       before any fix run — the file being declared or not is beside the point, since sign-off
       has no task running). Do not open
       a fix loop here; the per-task call is a check, not the review.
     - `matches` → **carried into the close below and nowhere else.** A gate proves the suite
       is green and says nothing about whether the green change is the change somebody wanted
       — so a `matches` answer that reached no field would read afterwards exactly like an
       answer nobody asked for, which is the failure this whole call exists against: an answer
       that is yes by default.
     - `diverges` → write it into `task.outcome.technical` so the commit carries it, and
       surface it as a **human action item**. Do not spawn a fix run from it: the wrong half
       may be the code, the description or the claim, and a fix run would edit code to match
       a description nobody checked.
     - `cannot-tell` → record it WITH the reviewer's `missing` list, and read it as neither of
       the other two. A missing input is a gap in what YOU passed — repair what the drive passed,
       not the code.
     - `redFirst` of `not-proved` on a `tdd` task → a human action item too. A test seen only
       passing may assert nothing, and the task's own gate cannot tell you that.
     - `inheritedTests` of `flagged` → the entries are already in `findings` and route the
       ordinary way, so this word is not a second channel — it is what tells you a `findings`
       entry naming a file no task declares is a vacuous test rather than a bug. Read its
       `resolution` as a task that PROVES the test can fail: the reviewer judged it by reading
       and has no edit tools, so the red belongs to an executor that does. `not-asked` →
       record the word and its `inheritedTestsBasis` in `task.outcome.technical`. It is what a
       gate naming no test files earns, and a gap the record shows is worth more than a clean
       sheet the record invented.

     **`intent.answer` itself reaches the close through the reviewer's FILED return, whichever
     of the three words it was.** The drive reads the reviewer session's last message and files it
     through `audit-task.py file-return --role reviewer` — its one write —
     and the close in
     step 4c reads it: `/audit:task done <taskId> --commit <sha> --from-return` takes the
     outcome, `verifiedBy` and the red-first block from the writer's claim (the task's
     writer's claim record) and the intent answer from the reviewer's filed return, in one
     write. That single write is what makes the
     answer NAME the diff it was given — `task.intentCheck.commit` becomes the same SHA
     `task.commit` carries. **Under `always` and `signals`, `done` enforces this on every form
     that passes `--commit`**, in `_locked_done`: with no reviewer return filed for the task's
     current start it refuses,
     writing nothing, unless the close says the question was deliberately not put —
     `--intent not-asked --intent-basis "<why>"`; and a typed `--intent` word that differs from
     the filed answer is refused, `not-asked` included. **If the reviewer call produced nothing
     usable — it died, timed out, or filed nothing — do not guess and do not type its word:**
     a guessed `matches` filling the gap is exactly the failure this call exists to close, so
     re-spawn the reviewer, or close `not-asked` with the basis that it did not answer. A
     `--no-change` close has no diff to bind and keeps its rule: `--intent` is optional there,
     and `not-asked` still needs its basis. Sign-off lists every done task with NO answer, which
     a deliberate `not-asked` is not.

     None of this blocks the commit and that is deliberate: `run-test-gate.py` is the one
     measurement that decides whether a task is done, and a cheap per-task reviewer that could
     hold up a commit would be a second gate with none of the first one's bracketing. Nothing
     enforces this routing either — no hook reads a subagent's return — so the run's own
     recorded outcome is the verdict either way.
   - **The refusal the writer reports is a widening REQUEST, never a cue to work around the
     gate.** A writer refused a file should name the file and why, and stop — not ship an inferior
     design that avoids touching it. P6.3's plugin executor was refused
     `playwright.config.ts`, so it faked a "Resend mock" by rewriting the browser's own response
     instead; a plain session with no such refusal edited the config and ran a real mock. A test
     double standing in for a file the writer could not touch is the same workaround as editing
     it without permission — grade the request on its merits (does the task genuinely need the
     file) and widen `task.files`, rather than reading the workaround as "it managed
     without".
   - **A widened scope RESUMES the writer's recorded session; it does not start another.** When
     the plan gate refuses a file the task genuinely needs, widen `task.files`
     (`/audit:task scope`) and let the drive resume the session recorded on the task
     (`sessions`): a fresh session throws away everything the first one has read and re-reads
     it, and measured on a live run, five refusals out of twelve tasks were resolved by starting
     afresh at 60–150k tokens each, about a third of that phase's whole cost. The gate was right
     every time; the fresh start was the waste. One task per session is the shape: a session is
     never handed a second task.
   - **The continuation rule: `executor.maxHours` (default 3 when the key is absent —
     `hooks/_config.executor_context_bound_hours(cfg)`, which refuses rather than guesses on
     anything that is not a positive number) bounds continuing ONE agent across tasks, and the
     session drive never does that.** A session is handed one task and never a second, so the
     drive reads the key nowhere, the resume after a widening above included. Nothing measures a
     session's elapsed time against this key and nothing enforces it; it stays a legal key
     (`COMPATIBILITY.md`), read by the config validator and the panel, and not by a run.
   - **A retry is not a fresh start: when `task.attempts > 1`, the prompt carries what the
     last attempt already proved.** Nothing of one attempt reaches the next on its own, so an
     executor re-runs the gate to rediscover a red you have already recorded and then walks
     the same dead end. Read each of these back and put it in the prompt:
     - `task.outcome.technical` — where you wrote what the last attempt did and why you
       stopped it. It is the only place any of that is in prose.
     - `task.testEvidence` — `runId`, `status`, `at`. That is the WHOLE of what the plan
       caches (`_evidence_io.pointer_for`, deliberately nothing countable): it says a run
       happened and what word it got, and nothing else.
     - the gate's own output if this session printed it — `GATE RED: <entries>`, and the
       per-step `exit` and check-count lines above the banner. On a resumed session that
       output is gone, and the task's record (`lastRun`) - or, for a run an earlier release
       recorded, the ledger row under `evidence.dir` keyed by that `runId` - is where it still is.
     - `task.redFirst` when it is set, so a proof that could not be MADE is not walked into
       the same refusal twice.
     - the `raw log:` path the last attempt's own `--own` run printed, when this session still
       has it — the whole of that run's output, which the terminal never carried in the first
       place, so a retry told only the gate entry that failed re-derives the reason for itself
       unless the log's path travels with it.

     **What the gate records is the failing gate ENTRY, never the failing test.** `GATE RED`
     names entries, the row's `failed` list is those same names, and `_evidence_io.row_for()`
     assembles a row from named fields with no runner output crossing into it — so the test's
     name is nowhere on the record. If the last attempt named it, it is in `outcome.technical`
     and only there: quote it from there, and where it is not there say the record does not
     carry it rather than sending the retry to re-derive a red you already have.

     It does **not** carry the last attempt's diff. A red gate commits nothing and reverts
     nothing, so those edits are in the working tree the retry inherits: the tree is the
     attempt, and the brief is the record of what the attempt ANSWERED.

   - The writer session does **not** commit — the orchestrator commits (step 4).
   - **A source file beside one the task declares is widened at the edit, inside the writer's
     session.** When the writer edits a source file in the same directory as a source file its
     task declares, the plan gate runs `audit-task.py scope --in-session` before refusing;
     within `executor.autonomy`, off the never list, no module a hook runs or imports, never
     through a symbolic link, held by no other live task and at most
     `_autonomy.SESSION_WIDEN_BOUND` times per task, the task is widened there - recorded as
     `audit-task.py scope --files +<path>` records it, counted on the task, and journaled as
     the drive's own answer - and the edit goes through, with no request and no resume. Anything else is refused, the
     refusal saying why and telling the writer to ask as below and finish the rest of the task.
   - **A writer session that needs any other file its task does not declare asks for it, and
     saves no patch.** Whether the task's own text names the file or the plan gate refused the
     edit, the writer stops editing it, answers the clauses it could not deliver with
     `{"delivered": false, "reason": ...}`, and adds to the JSON object its last message ends
     with `"scope": {"files": ["<path>", ...], "reason": "<why the work needs them>"}`. The drive
     reads that key (`drive-phase.py`'s `scope_request_step`, before the round's red-first proof)
     and asks `scope-gap`: `widen` declares the files through `audit-task.py scope` and resumes
     the same session, spending no writer round, to finish the edit in its own tree; `block`
     keeps the task. A file the task's text names is widened by the drive itself, its journal
     row naming the clause. So is a request whose every file holds a reuse candidate the writer
     brief of this start listed, the row naming the candidates and the brief - unless a file
     lies under `plugins/audit/hooks/`, `.claude/` or `tests/` (`REUSE_WIDEN_NEVER`): the
     widen exists so a writer can call an existing helper, which never needs a guard or a
     suite opened for editing, so such a request, or one mixing such a file with others,
     parks `scope-gap` for a human, its question naming the files kept out and why. A patch saved outside the tree is work no gate, commit or reviewer
     sees, so the orchestrator answers the decision rather than applying one by hand. The prompt
     `audit-lookup.py brief --role writer` composes states this rule, after its reuse section:
     the request's example is built from `_clause_coverage.SCOPE_REQUEST_KEY`, the key
     `scope_request` parses, and it says an edit outside the declared files without a request
     is judged as an undeclared change. The plain composition does not carry it.
   - **A clause answered `delivered: false` never closes the task.** With no `scope` request
     beside it, it is a clause gap (`_clause_coverage.check`, reason `declined`): the
     `clauses-uncovered-writer` decision sends the clause back to the same session with the
     writer's own reason and the instruction to deliver it, or to name its file under `scope`
     instead of skipping it - under `executor.autonomy` the drive answers that `resume` itself.
     Declines are counted per clause: a clause declined again after a round that sent that
     same clause back marks the decision for a human with the writer's reasons, and autonomy
     never answers it; a clause declined for the first time is still the writer's, whatever
     other clause a round sent back. At that human stop `accept --reason <why>` waives those
     clauses - not owed, or contradicting the task - noted on the start and journaled with
     the answer, and the filing goes on without them; `accept` is offered nowhere else. With
     no writer round left it is the plain `clauses-uncovered`. The writer prompt says the declared files are where the plan expects
     the change, not a cage for the requirement, and that Tests to add is a minimum.
   - **The writer session must NEVER run `git stash`** (a stash in a shared working tree destroys sibling tasks' work).
     To read a baseline it should use `git diff`/`git show HEAD:<file>` to stdout instead, never redirected
     over a file; a red against HEAD is `stamp-verification.py red`'s job. Put this in every subagent prompt.
   - **No usable return** (the subagent died, timed out, or came back with no parseable outcome / no
     file changes) is a **failure**, not a success — handle it exactly like a test failure in step 4
     (leave `in_progress`, do not commit; retry until `attempts >= maxAttempts`, then `blocked`
     through `audit-task.py block`, as step 2 says).
4. On the subagent's return:
   - **success** (all gates green):
     a. **Risk gate first:** if `task.risk == "high"`, **stop and ask the human to confirm**
        (AskUserQuestion) before any commit that carries a change. When the task's declared
        files carry no change since its start, there is no commit to confirm: the drive does not
        ask `high-risk`, says so in its did-line with the unchanged paths as the basis, and marks
        nothing confirmed — so a later round that does change a declared file is asked. A reading
        that cannot tell, or a task with no declared work, is still asked.

        **A `review-high` comes before it and is not a confirm.** When the review of the round
        after the send-back still holds a `high` finding or a regression, the drive does not ask
        `high-risk` at all: it asks `review-high`, whose answers are `fix`, `resume` and `block`,
        and the orchestrator answers it itself — `resume` while it is offered, else `fix`;
        `block` with a reason when neither should run. Never answer it by confirming: no confirm
        is offered over it, and the high-risk ask comes only once its findings are carried.

        **A blocked task's uncommitted work holds the tree.** While a task of the phase is
        `blocked` with changes in files it declares, `next` starts no other task: it stops and
        names the task and the files. Revert them, carry them (save a patch, then cancel the
        task), or unblock it — then `next` again. A blocked task whose declared files are clean
        holds nothing.

        **The answer may have been given before the run rather than during it, and then it is
        already an answer.** `/audit:phase <phaseId> --confirm-high-risk "<their words>"` runs
        `scripts/governance/record-risk-confirmation.py`, which prints **the task ids the answer
        covers** and writes them into a `risk.confirmed` journal row in the operator's own words.
        A task on that printed list is confirmed: commit it, and say in the run report that the
        confirmation was pre-given, naming the row. This is why the rule above still reads
        *always* — the asking happened, earlier.

        **A high-risk task that is not on the list stops and asks, and that includes one whose
        `risk` became `high` after the row was written** — retargeted, or added mid-run. The list
        is the task ids that existed and were high-risk **at the moment the human answered**,
        which is what makes it an answer rather than a rule: a confirmation covering whatever
        appears next has deleted the gate and left a flag where it used to be. The scope is
        bounded by `record-risk-confirmation.py`'s `covered_tasks()` — one phase, `risk: "high"`,
        open work only — so an answer given about one phase cannot discharge the gate in another,
        and the command refuses outright when the phase has no open high-risk task.

        **Nothing mechanically stops you committing a task the list does not name.** The script
        bounds what may be *claimed* and the row is what a reader checks the claim against
        afterwards (`audit-journal.py show --target <phaseId>`); obeying the list is yours, exactly
        as obeying the ask is. And there is no pre-given answer without a trail: with
        `journal.enabled` false, or an append that does not land, the command exits 1 saying the
        confirmation was NOT recorded — go back to asking per task.
     b. **Nothing to `Edit` at this letter — the close is one script call, made at the end of (c).**
        `task.status = "done"`, `completedAt`, `outcome` and `verifiedBy` are not written here by
        hand: writing them ahead of the commit is the sequence this letter used to prescribe, and
        it is exactly the hand edit `/audit:task done` (below, in (c)) exists to replace. Doing it
        here does not merely duplicate that later write — a task already `"done"` is terminal, so
        the call in (c) would refuse to close it again, over a task the gates just passed. (The
        **orchestrator**, not the subagent, supplies `outcome`.)
     c. **Commit the task's work — through the script, not by hand:**
        ```
        python3 "${CLAUDE_PLUGIN_ROOT}/scripts/governance/commit-task-work.py" \
            <manifestPath> <taskId> --project <projectDir> --subject "<short subject>"
        ```
        It stages the task's own `files` and the changed paths its own honoured `outputs` patterns
        cover, the phase's manifest file, the journal and the filed returns — and, when the shard moves
        something the phase owns of the manifest index (its tasks' `fileIndex` rows, a bug link,
        its stub), the parent's index with that part derived from the shard, printing an
        `index: carried` line saying why (*The index rides with the shard it names*, below) —
        commits them with an
        explicit pathspec, and **names any staged path outside that list
        instead of sweeping it in**. Read the exit code: **0** it committed (the SHA is printed) or
        there was nothing to commit and it said which; **1** git refused (a commit hook, or a
        partial commit git will not make during a merge), the index already held paths this commit
        may not carry, each one named — unstage them, or declare them with `/audit:task scope`,
        which widens the scope and so means **recording the gate again** before this commit — a
        declared file git ignores was named (`ignored; -f is yours to decide`: the script never
        forces one in), a record path git ignores was named (un-ignore it), the index could not be
        read to be put back, or the task's verdict refused the commit; **2** the manifest will not
        load, there is no such task, or an override carries no reason.

        **At the act that moved it, never at the commit, the drive files the writer's claim again
        where the drive itself moved what the claim is bound to.** A widening of the task's scope
        (`audit-task.py scope`) or an integration into the phase tree changes the declared-work
        digest the commit checks the claim's tree against, and the writer's bytes did not move.
        Each such act notes the re-binding owed with the act's words, and the drive files the same
        return over the tree as it stands (`rebind_owed` in `drive-phase.py`) at the first step
        whose facts hold - after the integration, against the head it merged on, or for a
        widen after the gate run that graded the widened tree - leaving it owed until
        then (a reviewer handed out for the round the claim holds is waited out, up to the step
        before the commit is asked), and records the re-filing in a `task.writerClaim.refiled` journal row,
        beside the filing verb's own row - only where the files the claim was filed over still hash
        to its digest in the tree the writer wrote. Where they do not, the writer's own bytes moved
        too, no re-filing is about the claims the writer made, and the decision is
        `claim-unbound-writer`: `resume` has the session that wrote it answer again over the tree as
        it stands, its return filed anew and no attempt spent, and `block` keeps the task. No rerun
        is offered, because it would ask the commit over the same record. With no resume round left,
        or no writer session recorded, the decision is `claim-unbound`: `retry` starts the task
        afresh and spends an attempt, since only a writer's new answer binds a claim, and `block`
        keeps the task; the commit is never asked over that record. A digest the drive's acts do not
        explain - the writer's own bytes, a hand edit in the phase tree - is still the commit's to
        refuse. Nothing here is yours to run by hand.

        **The commit carries exactly this attempt, and it refuses the two ways it could carry
        anything else.** `/audit:task start` recorded a snapshot of every dirty path's bytes. A
        declared file whose uncommitted change is still at the bytes it had then **predates the
        attempt**: it is refused by name instead of being staged. Finish the task that made it,
        or set it aside under that task's name. A declared file that was dirty then and changed
        since is refused too, because its diff holds both changes and one commit cannot carry
        half of it. A path that **changed during the attempt** and that no in_progress task
        declares — an image `cp`-ed in, a generated file — is refused by name as well. Widen
        the scope (`/audit:task scope`, then record the gate again) or remove the file. When a
        task has no snapshot, each file's mtime against `startedAt` decides instead, and the
        refusal says that this is its basis. A tracked file that was clean at the start is in no
        snapshot entry, so a change to it reads as made during the attempt. `/audit:task done
        --commit` makes the second check again.

        **And it refuses a commit that would stand for work nobody did.** The records alone are
        often pending — the filed return is one — so the commit refuses, staging nothing, when the
        executor's filed return records red-first `not-attempted` and no declared file carries a
        change, and when a file the task's `tests.add` names is not on disk. It exits 1, and its
        `--json` answer carries `declared`: the reading of whether the declared work changed, a
        `state` (`changed`, `unchanged`, `cannot-tell` or `no-declared-work`) beside the lists
        `uncommitted`, `committed`, `landedByOthers` and `ignored`; every answer reached after
        that reading carries it, and the do-nothing answers decided before it do not. When
        `state` is `unchanged` the refusal names the no-change close first — `/audit:task done
        <id> --no-change --reason <why>` — with its basis (`unchanged since <sha>`, or `already
        landed by <task> in <sha>`), then restarting the task, then cancelling it; when the
        work already sits in a commit of the attempt it names `done <id> --commit <sha>`
        instead, and when the reading is `cannot-tell` it says why. `done --commit` asks the
        same two of the commit it names.

        **The drive (`/audit:phase`) asks that reading before it asks the commit.** When the
        declared work is `unchanged` and the per-task review is clean — no finding above low,
        none held, intent `matches`, red-first not `not-proved` — it closes the task
        `--no-change` itself, the reason carrying the reviewer's intent note, the review's
        session (or that none is recorded) and the reading's basis, and never runs the commit.
        Anything else over an unchanged reading is the `no-change` decision, never
        `commit-refused`: its reason names what the review lacks; over a high-risk task it
        carries the reason to give, so a human closes it with one answer; over a bug's fix
        task it withholds the `no-change` answer, which `done --no-change` refuses there, and
        names the route left open — cancel the task, then `/audit:bug close`.

        **The commit is bound to the gate you recorded above, and the script enforces it.** It
        reads the task's newest recorded run — the runs carrying its task id, so a task measured
        by its phase's gate under `--task` counts and a sign-off run does not — and refuses unless
        that row is `passed`, was measured under the gate the task declares now (the row's steps
        and the count of steps it dropped, against `tests.gate` or the phase's, and the row's
        `gateDigest` — so a `meta.buildCommands` edit that changes what an entry runs is a changed
        gate too), and its `testedState.scopeDigest` still matches the declared files it is about
        to commit. So the order of this step is load-bearing: record the gate, then commit, and
        **any edit to a declared file, any change to the declared scope and any change to the gate
        or to what its entries resolve to after the gate ran means recording it again** — the
        refusal names the run, says whether the declared LIST or the files' CONTENTS moved, and
        gives the command to run. The digest is taken the same way on both sides: a `:line-range`
        entry is hashed as its file, a directory as the files git lists under it (a directory git
        lists nothing under as a defined empty entry), and the paths
        the recorder itself writes (the manifest, its shards, the ledger, the trail) are left
        out. A verdict the recorder repeated rather than re-measured is graded against the run it
        names. A ledger line that will not parse refuses unless it names another task's id, and
        the refusal names the file and line (`audit-journal.py verify` shows it). A task nothing
        can measure — its task gate cleared on purpose (`gateBasis: cleared`), or its own
        `tests.gate` and its phase's `testGate` both empty — commits and the output says it is
        bound to no verdict, and says which of the two it is (a cleared task gate is still graded
        by the phase's `testGate` at sign-off). **A red recorded under the gate after the last
        green refuses that commit**, and neither emptying the gate nor the `empty-gate` row
        `--record` then writes retires it: only a green, or `--override-verdict` with a reason,
        does. With no such red, the `empty-gate` row is the gate's recorded answer and binds it;
        the same row under a gate that declares entries now is refused as a gate changed after the
        measurement, so record the gate again.
        `--override-verdict "<reason>"` commits over a refusal and writes an
        `audit.task.verdict-overridden` journal row naming the commit, the run and the reason; it
        is refused while `journal.enabled` is false. An override is a human's call, like the risk
        gate in (a): do not pass it to get a red task committed. **Nothing stops you passing it** —
        the script cannot tell who typed the reason — so the journal row is the whole of the
        control, and it is what a reader checks afterwards (`audit-journal.py show --target
        <taskId>`).

        **Do not compose these git commands yourself.** This was the one git operation this
        document described in prose and nothing scripted, and prose cannot refuse: four scope
        breaches on one program came from widening two words of the paragraph that used to sit
        here — a file "obviously" part of the change, a sibling the editor had also touched, the
        shared index because the phase file was allowed. Every one of them is a commit nobody
        reviewed, made against the record everything else is graded by.

        What the script does for you, so you know what you are no longer responsible for: the
        `<gitRoot>/` prefix and any `:line-range` suffix are stripped; a declared path outside the
        git root, or one that is neither in the working tree, the index nor HEAD (the red-first
        case a task names before writing it), is **reported and passed over** rather than failing
        the commit; a declared path only HEAD still holds — the source of a staged `git mv`, or a
        staged `git rm` — is committed as the rename or deletion it is, and so is a file taken out
        of the index with `git rm --cached` and then ignored (that one commit is a real
        `git commit` against a temporary index built from the HEAD read before staging, so it
        carries exactly the allowed paths and runs the project's `pre-commit` and `commit-msg`
        hooks like every other commit; a hook that refuses leaves your index as it was, and if
        HEAD moved underneath the script refuses, names both SHAs and resets nothing); a tracked file under
        a gitignored directory is staged as the tracked file it is, and so are the tracked files of
        a declared directory git ignores as a whole; a conflict resolved in the working tree is
        resolved by the staging, as plain `git add` would; a manifest **index** somebody staged is
        refused with a sentence of its own, and what the commit carries of the index instead is
        built by the script — the parent's index with the part this phase owns derived from the
        shard: its tasks' `fileIndex` rows, a bug link it completes (`task.bugId` in the shard,
        `bug.taskId` in the index, as `add --bug` writes them), its stub's mirrored keys. The validator
        refuses either half alone, so the commit carries those and prints an `index: carried`
        line naming them, and `commit-scope` reads the same answer off git and calls it clean;
        the staged list is read back after staging as well as before it; and
        any refusal after staging puts the allowed paths' index entries back as they were found —
        an entry you had staged at its own bytes, a conflict's stages and an intent-to-add path
        included, in a SHA-256 repository as in a SHA-1 one; stat data and a skip-worktree bit are
        not restored.
        `verify-invariants.py`'s `commit-scope` re-derives the same allow-list from git
        afterwards, so these commits are graded by something that did not make them.

        The rest of this step is still yours:
        - **The index rides with the shard it names.** `task.files` lives in the shard; the
          `fileIndex` rows naming those files live in the index, and the validator refuses either
          half alone. So the task commit carries, beside the shard, the parent's index with the
          phase's own rows, bug links and stub derived from that shard - rows as a set, so a file
          dropped or a task moved away takes its row with it - and a scope widened mid-run or a
          task added to the running phase is committed by the next task commit with no other command run -
          and leaves any other index edit in the working tree, because the rest of the shared index
          is what parallel phases would meet on. **One exception: a changed or newly filed row of
          a bug no task holds** (`taskId` empty, or naming no task of any shard) belongs to no phase,
          so it rides the next commit that carries the plan from this checkout, and `verify-invariants.py`'s `commit-scope` allows it
          (`_invariants.owned_index`; `/audit:bug` prints a line saying so). `/audit:task scope` re-derives `fileIndex` for you
          (`audit-task.py reindex` does it for the whole plan after a shard edited by hand); a row
          the working index lacks as well is refused by the task commit, naming `reindex`. The rest
          of the index lands with the phase's state commit,
          ```
          python3 "${CLAUDE_PLUGIN_ROOT}/scripts/governance/commit-task-work.py" \
              <manifestPath> <phaseId> --state
          ```
          which commits the phase's manifest file, the index, the journal and the filed returns
          under the index lock, and never a task's files; it carries the whole index only when every
          reference in it is held by a shard as the commit leaves them, and otherwise names what it
          left and which shard to commit first. A hand commit that sweeps up the index without the
          shard it names leaves the manifest invalid **at that commit**, because the index then
          names a task the checked-out shard does not carry. `/audit:task add`, `add-phase`,
          `scope`, `retarget`, `cancel`, `start` and `done` each print this same pointer
          themselves, the moment a write of theirs leaves the index dirty.
        - **The journal and the filed returns travel in this commit, and the script stages
          both** — `journal.dir` (default `<manifest dir>/journal`) and the `returns/` folder of
          `evidence.dir` (default `<manifest dir>/evidence`), each only if it exists inside
          `<gitRoot>`; a missing journal that is off is reported as skipped. The reason is worth
          knowing even though you no longer type it: the audit trail records the manifest writes
          this commit is carrying, and a record committed a week later cannot be checked against
          the change it describes. **No evidence row is written or staged**: the run this
          commit's `testEvidence` pointer names is the task's record in the shard, which this
          commit carries. The rest of the evidence directory holds only rows an earlier release
          wrote, and `verify-invariants.py`'s `commit-scope` reports a task commit carrying
          anything there other than rows appended the way that release appended them;
          `evidence-committed` still checks a pointer at such a row. The journal and those ledgers
          are one file per writer per month, so parallel phases never conflict on either — one
          writer on two BRANCHES still can, and
          `audit-journal.py merge --file <journal or evidence file>` is what resolves that without
          recomputing anything a row says: one implementation for both records, the same
          refusals, and a same-second tie ordered by content only when its rows touch different
          targets (a journal row's `target`; for a run, every key a ledger reader files it under,
          the plan's moved task ids included), with the order written down -
          in the journal file's `journal.merge` row, or for a ledger file in an `evidence.merge`
          journal row naming it, because every row in the ledger is read as a recorded run.
        - **The explicit pathspec is the script's, and it is what makes the gate's
          `TREE CHANGED OUTSIDE THIS WORK` line affordable.** **The index does not arrive empty**:
          a previous task's `git mv` leaves paths staged, and a bare `git commit` sweeps every one
          of them into this task's commit — which is where two `commit-scope` breaches on one
          commit came from, and by the time `verify-invariants.py` reports them the only remedy
          is a rebase this document forbids. The script commits with `-- <the paths it staged>`
          and refuses outright when the index already holds something else, so neither half of
          that is yours to remember any more.
        - **Completion rows are hook-emitted.** With `journal.enabled` true, the `journal-writes` hook
          derives `task.complete`, `task.commit` and `phase.signoff` rows from your manifest writes —
          whichever tool made them, a shell command inside a `Bash` call included (unset, the
          default, it derives none; the verbs' own rows are written either way) — NEVER append
          those actions by hand (two
          writers means duplicate rows and a doctor that cannot trust the count).
        - **Declare BOTH halves of anything `git mv` moved.** `git mv` stages the file at its
          **pre-edit** content, so a task that moves a file and then edits it would commit the OLD
          bytes if the new path were not added again. The script re-stages every declared index
          entry at its working-tree bytes, and it commits the source through its pathspec — but
          only for paths the task declares: an undeclared source is refused as a staged path this
          commit may not carry. **No gate can catch a hand commit getting this wrong**:
          `run-test-gate.py` measures the WORKING TREE, and this defect lives in the INDEX — the
          tests pass on the files you have while the commit carries files nobody ran. A live run
          came within one commit of shipping a shared module importing a feature while the
          manifest recorded the opposite.
        - The message is `<meta.commit.type>(<taskId>): audit - <your --subject>`, and, when
          `meta.commit.coauthor` is set, a `Co-Authored-By` paragraph naming the model the usage
          ledger recorded as this start's executor — none when nothing is recorded; the line's
          own text is never written. The script composes both. What is yours is the **subject**:
          say what the task did, in a few words.
        - **Write the subject to fit a commit linter's header cap, and hard-wrap the body** —
          this applies to every commit this run writes, the sign-off commit `reference/phase-signoff.md` describes included. The
          prefix plus `audit - ` already spends part of that budget before your words start, so
          the task's **title pasted in whole** is what pushes a subject over; write a short
          subject instead of restating the title, and wrap body lines rather than leaving one
          long line. Measured on a live run: the first task commit of a session was refused on
          header length, and an unwrapped body line was refused later in the same session. **The
          limits are the PROJECT's, not this plugin's** — the plugin adds no linter, reads no
          config for one, and cannot know whether the repository runs `commitlint` or anything
          else; what it ships is the template, which is why the guidance sits here. If the
          project's own rules are stricter than a short subject and a wrapped body, they win.
        - Take the SHA the script printed and write it into `task.commit` (`/audit:task done
          <taskId> --commit <sha> --from-return`, which writes it with the rest of the close,
          read off the filed returns, in one write). The
          script deliberately does not: the SHA is only knowable after the commit it makes and the
          shard is inside that commit, so writing it there would need a second commit or the amend
          this document forbids. It leaves an `audit.task.committed` journal row in the meantime,
          so the gap between the commit and this write is not a commit nothing points at. That
          row is INSIDE the commit it names: it is written first, keyed by a nonce the commit
          message carries as its `Audit-Row` trailer, and `git log --grep "Audit-Row: <nonce>"`
          finds the commit from it. A commit refused after the row was written leaves an
          `audit.commit.withdrawn` row naming the nonce.
          **Do NOT write `bugs[]` by hand.** A bug materialized into this task (`bug.taskId` ↔
          `task.bugId`) reads as **fixed** once the task is `done` — the rollup derives it (with
          `fixedIn` = this `task.commit`) — and `/audit:task done` stores both values on the bug in
          the same write, under the index lock. That is the one write a task close makes to the
          index, and the verb says so with the `commit-task-work.py --state` line that lands it
          with the shard; a close of a task no bug links to leaves the index untouched. (`/audit:bug close` records a human `wontfix` / `not_a_bug` / `fixed`
          through `audit-task.py bug-close`, under the index lock — a structural decision, not part of a run.)
        - The `task.commit` write rides along with the next task's commit (or the sign-off commit) — do NOT amend.
     d. **ADO echo** — now that the SHA is captured, echo the done transition
        (`reference/orchestrator.md` → **ADO echo**; an `onComplete` comment carries this
        `task.commit`).
   - **a proof that could not be made** (the returned `redFirst.status` is
     `could-not-prove`) → **record it and carry on.** `done --from-return` copies the filed
     block onto `task.redFirst` in the close's own write — the refusal in `basis` verbatim, the
     classifier's own words rather than your summary of them — so it lands with the work
     instead of in a session note. Then take whichever arm the gates ask for; this arm changes none of them.

     **It neither blocks nor retries, and both halves are decisions rather than
     omissions.** A retry spends an attempt on a re-spawn that meets the same classifier
     and is refused the same way, which is the same reason `could-not-run` costs no retry
     below; `attempts` is untouched here for the same reason. Blocking would stop a task
     whose deliverable is present — the fix is in, the assertion is in, and the gate
     ANSWERED — when what is missing is the weaker claim that the assertion can fail. And
     there is no human action item to raise, which is where this parts company with the
     infrastructure arm: a missing interpreter is fixed before the next run, while a host
     that refuses the edit refuses it again. So the record is the whole remedy, and
     **nothing grades it** — no gate reads `task.redFirst` today — which is exactly why the
     word and its verbatim basis have to be on the record rather than in your report.
   - **test failure** (gates RAN and are red) → leave `status = "in_progress"` (or, if attempts are
     exhausted, set it blocked through `audit-task.py block <taskId> --reason "<the red gate's
     reason>"`), put the reason in `task.outcome.technical`, and report it. Do not mark done, do not
     commit.
     A transition to `blocked` gets the **ADO echo** (`reference/orchestrator.md` → **ADO echo**).
   - **infrastructure failure** (gates could NOT run: missing command, runner crash before tests,
     zero tests collected where `tests.add` expects some, a filter that selected no test file, a
     worker the OS killed — `GATE COULD NOT RUN` and a `could-not-run` row) → this is NOT the task's failure:
     **revert the `attempts` increment from step 2** (Edit it back down), record the cause in
     `task.outcome.technical`, leave `status = "in_progress"`, and **STOP with a human action item**
     (fix `meta.buildCommands` / `tests.gate` first). Never burn retries on missing infrastructure.
   - **classifier gave no verdict** (a tool call refused with text containing
     `auto mode cannot determine the safety` or `gave no verdict` — the wording
     seen in 2.1.2xx transcripts) → the auto-mode permission classifier produced
     **no verdict** on that step, which this pipeline used to read as a failed
     attempt. It sits beside the infrastructure arm rather than inside it:
     **revert the `attempts` increment from step 2** (Edit it back down), record
     the refusal **verbatim** in `task.outcome.technical`, leave
     `status = "in_progress"`, and report the classifier as **unavailable** —
     raise **no human action item**, because there is no infrastructure to
     repair here: the same classifier meets the same step again regardless. This
     is `could-not-run`, never rendered as a failure.
5. Manual gate items (e.g. `"manual: <checklist>"`) cannot be auto-run — surface them as **human action items**.
