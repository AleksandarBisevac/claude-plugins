---
description: Add a tracked task to the audit manifest — every answer is a flag, and the dialogue only covers what the caller did not pass — promote one to running, close one that landed, move one between phases, or cancel work that will not be done. `add` allocates the id, initializes all orchestrator fields, updates fileIndex, and revalidates; `start` promotes a task to in_progress so the plan gate resolves its files, without spawning anything; `done` closes it against the commit its work landed in, writing status, completedAt, commit, outcome and verifiedBy in one write — or, with `--no-change --reason`, closes a task whose answer was that nothing needed to change; `reopen` puts a done task back to pending with the reason recorded; `move` renumbers a task into another phase, rewrites every reference, and records a chained task.move journal row; `block` sets a task blocked with the reason beside the status; `unblock` takes a blocked task back to pending on a human's recorded reason, resetting the attempts it has spent when they have reached the ceiling; `hold` parks a task as held with a reason, outside the ready set and the gate's blocked count, and `release` puts it back to pending; `set-model` changes the model of a task that is not running; `note` appends a dated note, the one addition a started task takes; `build-command` sets, replaces or drops one `meta.buildCommands` key on a plan that exists; `trail-since` moves where the audit trail claims to be complete, with a journal row; `reindex` re-derives fileIndex from the files the shards declare; `cancel` closes a task — or, as the legacy spelling of `/audit:phase cancel`, a whole phase — as terminal-but-not-done, recording the reason, the moment and a journal row; `amend` cancels a started task into a corrected successor, recording the lineage both ways and moving its unfinished dependants onto the new id. `priority` is the legacy spelling of `/audit:phase priority` and still works.
argument-hint: 'add "<title>" [--phase <id>] [--description TEXT] [--files a,b] [--outputs pat,pat] [--tests-mode MODE] [--tests-add TEXT] [--gate CMD] [--gate-clear] [--failing-from RUNID] [--failing-blocks SUITE=LABEL,...] [--risk RISK] [--model NAME] [--skills a,b] [--blocked-by ids] [--depends-on ids] [--dry-run] [--from-file PATH] [--fixes findingIds] [--bug bugId] [--introduces KIND ...] | start <taskId> [--force --reason "<why>"] [--adopt a,b --reason "<why>"] | done <taskId> [--commit <sha>] [--no-change --reason "<why>"] [--descriptive TEXT] [--technical TEXT] [--verified-by t1,t2] [--intent ANSWER] [--intent-basis TEXT] [--override-verdict TEXT] [--from-return] | reopen <taskId> --reason "<why>" [--hands findingIds] | scope <taskId> [--phase <phaseId>] [--files [+]a,b] [--waive "<path>: <why>"] [--tasks TASKS] [--tests-mode MODE] [--tests-add TEXT] [--gate CMD] [--replace] [--gate-add CMD] [--gate-clear] [--gate-set entry ...] [--gate-drop entry] [--description TEXT] [--rename TITLE] [--risk RISK] [--skills a,b] [--blocked-by ids] [--depends-on ids] [--introduces KIND ...] | move <taskId> --to <phaseId> | block <taskId> --reason "<why>" | unblock <taskId> --reason "<why>" | hold <taskId> --reason "<why>" | release <taskId> --reason "<why>" | set-model <taskId> --model NAME [--reason "<why>"] | note <taskId> --text TEXT | couple --test <path> --sources a,b --basis-run <runId> --basis-head <sha> [--phases id,id], or --test <path> --caught <runId> | uncouple --test <path> | mute --test <path> --reason TEXT --owner NAME --until <YYYY-MM-DD> --bug <bugId> | unmute --test <path> | build-command <key> [--command "<cmd>"] [--replace] [--remove] [--reason "<why>"] | default-skills --skills a,b [--replace] [--remove] [--reason "<why>"] | area <tag> [--root PATH] [--skills a,b] [--review-skill NAME] [--owner NAME] [--replace] [--remove] --reason "<why>" | trail-since --at <ISO UTC> --reason "<why>" | reindex | cancel <id> --reason "<why>" | amend <taskId> --reason "<why>" [--description TEXT] [--rename TITLE] [--risk RISK] [--depends-on ids] [--blocked-by ids]'
allowed-tools: Read, Edit, Bash, Glob, Grep, AskUserQuestion
---

# /audit:task — add, promote, close, reopen, move, block, note on or cancel a task

Every verb is one call to the writer, which locks the index, revalidates, rolls back on a
finding and journals the write itself. `T` below is `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/manifest/audit-task.py"`. An unknown or
empty verb: print the hint and stop.

**The flags are the interface; the dialogue is the fallback.** Pass what the caller
decided as flags; ask only for what is missing. A flag another verb reads exits 2 naming that
verb (`scope --outcome` is refused); relay it rather than retrying.

**The operator's words go in VERBATIM**: a `--reason` is theirs, unparaphrased, and reaches the
hash-chained journal, as do `--text` and `--description`; `-` reads the value off stdin. **Print
the writer's output as it came** - a line naming what was written and the file, then any gate
basis, `ready now` command and warning about the id it wrote; `--verbose` prints the rest.

**Exit codes, every verb:** `0` written. `1` the write would leave the plan invalid - rolled back,
the findings printed; fix the inputs. `2` usage - the message names the choices; ask, adjust,
re-run. `3` the index lock is held by a live run - stop, do not take it over. `4` the lock looks
abandoned - ask the human (AskUserQuestion), then re-run with `--takeover`.

## Subcommand: `add "<title>" [--phase <id>]`

1. **Phase.** Without `--phase` the writer takes the one running phase, or
   exits 2 naming the choices: ask which (AskUserQuestion), or offer `/audit:phase add` for a new
   one - on a phase branch, `/audit:phase add ... --park`. A parked proposal already covering the
   work → offer `/audit:propose materialize <PROP-id>` first.
2. **Gather the answers (ask only for what's missing):** `--description` (the brief - on stdin
   with `--description -` and a quoted heredoc whenever it holds backticks or code punctuation,
   since a shell eats a backticked span and the writer refuses the hole it leaves); `--files`;
   `--outputs` for files it produces; `--tests-mode tdd|regression|gate-only`;
   `--tests-add "<path>: <what it asserts>"` - the leading path reaches `files` and `fileIndex`;
   a tdd task (typed, or derived from the title) must name one, else `add` exits 2 and writes
   nothing, printing a proposed `--tests-add` to pass (not `--fixes`); `--gate` only to override the derived gate,
   `--gate-clear` for none (refused on tdd/regression; see verbs-in-full);
   `--failing-from <runId>` for a fix task after a red sign-off; `--risk`; `--model`
   (`sonnet` is the floor for fix work); `--blocked-by` / `--depends-on`.
   **Skills** come from one source:
   ```bash
   python3 "${CLAUDE_PLUGIN_ROOT}/scripts/status/audit-status.py" --json --discovery --section discovery
   ```
   Offer the area defaults, names that output carries (never invented ones), and `null` (none
   applies; stops the area fallback); then `--skills a,b`, `--skills null` or omit it.
3. **Run it**, the brief on stdin:
   ```bash
   T add "<title>" --phase <id> --description - --files a,b --tests-mode regression <<'BRIEF'
   <why & how>
   BRIEF
   ```
   `--dry-run` validates and writes nothing. `--bug <bugId>` makes it the fix task for a
   bug and writes both halves of the link in one write (the task's `bugId`; the bug's
   `taskId` and `in_progress`); a bug another live task is fixing is refused by name (door: `/audit:bug fix`).

## Subcommand: `start <taskId>`

`T start <taskId>` promotes it without spawning. An
unready task or another live session's claim is refused, naming why; `--force --reason "<why>"`
is the human's recorded way past it. A `tdd` or `regression` task that declares no `files` is
refused too: nothing says what its work is. Declare them with `scope <taskId> --files a,b`.
A declared file dirty at start is warned of (its commit is refused): commit it, set it aside, or adopt
it as this task's work with `--adopt a,b --reason "<why>"`.

## Subcommand: `done <taskId> --commit <sha>`

`T done <taskId> --commit <sha> --from-return`, or `--no-change --reason "<why>"`, is a hand
close. A refusal names the run or answer it needs - relay it, never
type an `--intent` a reviewer did not file. A `--commit` close is refused while the tree changes
files that commit lacks: the task's `files`, or, declaring none, any change no other
`in_progress` task covers (journal, filed returns and manifest never count). Commit them or
`scope <taskId> --files a,b`. A sha the phase branch (else HEAD) lacks is refused:
`integrate-task.py`, commit there. If git cannot say, the sha is written and the close
says NOT VERIFIED.

## Subcommand: `reopen <taskId> --reason "<why>"`

`T reopen <taskId> --reason "<why>"` puts a done task back to pending.

## Subcommand: `block <taskId> --reason "<why>"`

`T block <taskId> --reason "<what it waits on>"`.

## Subcommand: `unblock <taskId> --reason "<why>"`

`T unblock <taskId> --reason "<the human's words>"` - only after a human says try again or
releases a hold. Which attempts it resets, and what it refuses, is in verbs-in-full.

## Subcommand: `note <taskId> --text TEXT`

`T note <taskId> --text "<what was learned>"` - the one addition a started task takes.

## Subcommand: `couple --test <path> --sources a,b --basis-run <runId> --basis-head <sha> [--phases id,id]` / `uncouple --test <path>`

`T couple ...` / `T uncouple --test <path>`, with the hint's flags.

## Subcommand: `mute --test <path> --reason TEXT --owner NAME --until <YYYY-MM-DD> --bug <bugId>` / `unmute --test <path>`

`T mute ...` / `T unmute --test <path>`. A mute names the bug tracking what it hides: file it
with `/audit:bug add` first.

## Subcommand: `cancel <id> --reason "<why>"` / `amend <taskId>`

`T cancel` closes a task, or a phase and its open tasks, as `cancelled`, the reason
in `outcome.descriptive`, with a journal row; `amend` adds a corrected
successor carrying the operator's notes, and moves its dependants.

## Subcommand: `scope <taskId> [--files a,b]`

`T scope <taskId>` with the hint's flags. `--files=-a.py` drops a held path (argparse reads a separate
`-a.py` as an option). `--rename TITLE`: a task never started, else `amend`. Once started, `--risk`, `--description`,
`--tests-mode`, `--blocked-by` and `--depends-on` all keep the old refusal; `--files` and
`--tests-add` only grow, and `tests.gate` may be replaced outright
(a `--gate` list leaving out a held entry needs `--replace`).
`--gate*`, `--tests-add` and `--waive` take one entry per flag: a value whose every comma part
reads as an entry is refused, naming the repeated spelling. A not-started task's derived gate
follows `--files` and `--tests-add`; `/audit:phase settle` narrows a stale wide one.

`T scope --phase <phaseId> --files +a,b [--waive "<path>: <why>"] --tasks all|ids` answers a phase's readers in one write (verbs-in-full).

`--skills a,b|null` takes `set-model`'s eligibility; with `--phase --tasks` skips are named.

## Subcommand: `move <taskId> --to <phaseId>`

`T move <taskId> --to <phaseId>` renumbers a pending or blocked task and rewrites every reference.

## Subcommand: `build-command <key> --command "<cmd>"`

`T build-command <key> --command "<cmd>" [--replace]` adds a `meta.buildCommands` key; a key
the plan holds is refused unless `--replace`. `T build-command <key> --remove` drops one no
gate entry or `meta.fullGate` / `meta.phaseGate.always|exclude` list names. `--reason` is journaled.

## Subcommand: `trail-since --at <ISO UTC> --reason "<why>"`

`T trail-since` moves `meta.trailSince`, only on the user's say-so; its `plan.trailSince` row
holds from, to, reason and events excused or regraded.

## Subcommand: `reindex`

`T reindex` re-derives `fileIndex` from every live task's `files`, writes the index and
journals it (`plan.reindex`): the repair when the validator says the two disagree.

## Subcommand: `priority <phaseId> <tier|--clear>` — the legacy spelling

Still works: follow `/audit:phase priority` with the same arguments.
