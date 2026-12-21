#!/usr/bin/env python3
"""
audit-task.py -- the non-interactive task writer for /audit:task add (v0.37 C1).

/audit:task add used to dictate a hand-template into the model's hands: every
newly created task MUST carry status/attempts/maxAttempts/commit/outcome/
startedAt/completedAt/verifiedBy plus explicit blockedBy/dependsOn and a tests
object (manifest-conventions.md -> New task template) -- and hand-templating
fifteen-odd fields per add is a CLASS of error: a missed field, a misspelled
enum, a fileIndex nobody extended. This script IS the template. The command
gathers answers; this writes them, the same way every time, exactly once.

Usage:
  audit-task.py add "<title>" [manifest] [--phase P2]
                [--skills a,b | --skills null] [--model m] [--files f1,f2]
                [--outputs pat,pat]
                [--risk low|med|high] [--blocked-by id,id] [--depends-on id,id]
                [--description TEXT|-] [--tests-mode tdd|regression|gate-only]
                [--tests-add TEXT ...] [--gate CMD ... | --gate-clear]
                [--failing-from RUNID] [--fixes finding,finding]
                [--bug BUGID] [--introduces KIND ...] [--dry-run]
                [--project-dir DIR] [--takeover] [--json]
  audit-task.py add --from-file PATH|- [manifest] [--project-dir DIR]
                [--takeover] [--json]
  audit-task.py add-phase "<title>" [manifest] --outcome "<what success is>|-"
                [--park] [--id P7] [--description TEXT|-] [--area a,b]
                [--gate CMD ... | --gate-clear]
                [--blocked-by id,id] [--review-skill NAME]
                [--parent-branch NAME]
                [--project-dir DIR] [--takeover] [--json]
  audit-task.py next-id bug|prop [manifest] | next-id task --phase <id> [manifest]
                [--project-dir DIR] [--takeover] [--json]
  audit-task.py signoff <phaseId> --verdict passed|skipped --summary TEXT|-
                [--review-outcome TEXT|-] [manifest]
                [--project-dir DIR] [--takeover] [--json]
  audit-task.py signoff <P1,P2,...> --branch NAME
                (--plan | --verdict passed|skipped --summary TEXT|-
                 [--review-outcome TEXT|-]) [manifest]
                [--project-dir DIR] [--takeover] [--json]
  audit-task.py start <taskId> [manifest] [--force --reason TEXT|-]
                [--project-dir DIR] [--takeover] [--json]
  audit-task.py done <taskId> (--commit <sha> | --no-change --reason TEXT|-)
                [manifest] [--descriptive TEXT|-] [--technical TEXT|-]
                [--verified-by t1,t2]
                [--intent matches|diverges|cannot-tell|not-asked]
                [--intent-basis TEXT|-] [--override-verdict TEXT|-]
                [--from-return]
                [--project-dir DIR] [--takeover] [--json]
  audit-task.py file-return <taskId> --role executor|reviewer [manifest]
                [--project-dir DIR] [--takeover] [--json]  < return.json
  audit-task.py finding <taskId> --role reviewer [manifest]
                [--project-dir DIR] [--takeover] [--json]  < return.json
  audit-task.py finding <phaseId> --role reviewer --head <sha> [manifest]
                [--shown ID@SHA,...]
                [--project-dir DIR] [--takeover] [--json]  < return.json
  audit-task.py move <taskId> --to <phaseId> [manifest]
                [--project-dir DIR] [--takeover] [--json]
  audit-task.py block <taskId> --reason "<why>|-" [manifest]
                [--project-dir DIR] [--takeover] [--json]
  audit-task.py unblock <taskId> --reason "<the human's why>|-" [manifest]
                [--project-dir DIR] [--takeover] [--json]
  audit-task.py hold <taskId> --reason "<why it is left alone>|-" [manifest]
                [--project-dir DIR] [--takeover] [--json]
  audit-task.py release <taskId> --reason "<what changed>|-" [manifest]
                [--project-dir DIR] [--takeover] [--json]
  audit-task.py set-model <taskId> --model NAME [--reason TEXT] [manifest]
                [--project-dir DIR] [--takeover] [--json]
  audit-task.py note <taskId> --text "<what>|-" [manifest]
                [--project-dir DIR] [--takeover] [--json]
  audit-task.py cancel <id> --reason "<why>|-" [manifest]
                [--project-dir DIR] [--takeover] [--json]
  audit-task.py scope <taskId> [manifest] [--phase <phaseId> --tasks TASKS]
                [--files [+]f1,f2] [--waive "PATH: WHY" ...]
                [--tests-mode tdd|regression|gate-only] [--tests-add TEXT ...]
                [--gate CMD ... [--replace] | --gate-add CMD ... | --gate-clear
                 | --gate-set entry ... | --gate-drop entry ...]
                [--description TEXT|-]
                [--risk low|med|high] [--blocked-by id,id] [--depends-on id,id]
                [--introduces KIND ...]
                [--project-dir DIR] [--takeover] [--json]
  audit-task.py retarget <phaseId> [manifest]
                [--gate CMD ... | --gate-clear | --gate-set entry ...
                 | --gate-drop entry ...]
                [--area a,b] [--outcome TEXT|-]
                [--rename TITLE|-] [--parent-branch NAME]
                [--description TEXT|-] [--project-dir DIR] [--takeover] [--json]
  audit-task.py seed ["<phase title>"] [manifest]
                [--gate CMD ... | --gate-clear] [--no-task]
                [--project-dir DIR] [--takeover] [--json]
  audit-task.py settle [manifest] [--task ID]
                [--project-dir DIR] [--takeover] [--json]
  audit-task.py reopen <taskId> --reason "<why>|-" [manifest]
                [--project-dir DIR] [--takeover] [--json]
  audit-task.py couple --test <path> --sources p,p --basis-run <runId>
                --basis-head <sha> [--phases id,id] [manifest]
                [--project-dir DIR] [--takeover] [--json]
  audit-task.py couple --test <path> --caught <runId> [manifest]
                [--project-dir DIR] [--takeover] [--json]
  audit-task.py uncouple --test <path> [manifest]
                [--project-dir DIR] [--takeover] [--json]
  audit-task.py bug-add "<title>|-" [manifest] --severity low|med|high
                --description TEXT|- [--files a,b] [--repro TEXT|-]
                [--expected TEXT|-] [--actual TEXT|-]
                [--reported-by NAME | --ci-run RUNID --phase P]
                [--ado JSON] [--ado-parent JSON]
                [--project-dir DIR] [--takeover] [--json]
  audit-task.py bug-close <bugId> [manifest] --status wontfix|not_a_bug|fixed
                --reason TEXT|- [--commit <sha>]
                [--project-dir DIR] [--takeover] [--json]
  audit-task.py build-command <key> (--command "<cmd>" [--replace] | --remove)
                [manifest] [--reason TEXT|-]
                [--project-dir DIR] [--takeover] [--json]
  audit-task.py default-skills (--skills a,b [--replace] | --remove)
                [manifest] [--reason TEXT|-]
                [--project-dir DIR] [--takeover] [--json]
  audit-task.py trail-since --at <YYYY-MM-DDTHH:MM:SSZ> --reason TEXT|-
                [manifest] [--project-dir DIR] [--takeover] [--json]
  audit-task.py reindex [manifest]
                [--project-dir DIR] [--takeover] [--json]
  audit-task.py mute --test <path> --reason TEXT|- --owner NAME
                --until <YYYY-MM-DD> --bug <bugId> [manifest]
                [--project-dir DIR] [--takeover] [--json]
  audit-task.py unmute --test <path> [manifest]
                [--project-dir DIR] [--takeover] [--json]
  audit-task.py record-listing --listing-all CMD --listing-related CMD
                --spelling CMD --verified-on CMD [manifest]
                [--project-dir DIR] [--takeover] [--json]
  audit-task.py finding <phaseId> (--severity low|med|high --file <path>
                --issue TEXT|- --resolution TEXT|- | --findings-file PATH|-)
                [manifest] [--project-dir DIR] [--takeover] [--json]
  audit-task.py resolve-finding <findingId> --fix-task <taskId>
                [--commit <sha>] [manifest]
                [--project-dir DIR] [--takeover] [--json]
  audit-task.py correct <phaseId> [--review-outcome TEXT|-] [--summary TEXT|-]
                [manifest] [--project-dir DIR] [--takeover] [--json]

  <manifest> defaults to the project's configured manifestPath
  (.claude/audit.config.json, default docs/audit/audit-plan.json).
  --phase absent -> the single in_progress phase when that is unambiguous,
  else exit 2 naming the choices. --skills null is the explicit opt-out
  (v0.37 B1): written as JSON null, it STOPS the area fallback; absent/empty
  means "unconsidered" and is written as [] (the area default stays in
  force). A skill literally named "null" cannot be spelled from this flag;
  no such skill exists. --tests-add and --gate repeat (one value each).
  --files, --blocked-by, --depends-on and --verified-by repeat too, and each
  value is still split on commas, so `--files a --files b,c` is three paths.
  `add --dry-run` builds the task and validates the plan with it in memory,
  and writes nothing. `add --from-file <plan.json>` writes a NEW phase and
  its tasks from one JSON file {request, openChoices, phase, tasks} (`-`
  reads that document off stdin, a quoted heredoc, an empty one refused) under one
  lock, in one write, revalidated once; a malformed file, a dependency neither
  the plan nor the file holds, or another `add` flag beside it is refused
  with nothing written (`batch_problems` reads the file's shape); the refusal
  names the key each flag's value belongs under. `--dry-run` is the one flag
  that goes beside it: the batch is built and the plan validated in memory,
  and nothing is written. Under --json every refusal is one object,
  {ok: false, exit, refused, findings}, never prose on stdout.
  A --tests-add value reaches `files` through the PATH it names, written as
  "<path>: <what it asserts>"; the field is free prose, so an entry
  naming no file adds nothing and the report says which entries those were
  rather than guessing a filename out of a sentence.
  --risk, --blocked-by and --depends-on reach `scope` as well as `add`: the
  same three fields `_build_task` sets at creation, correctable
  afterwards while the task has not started -- once it has, only `--files`
  and `--tests-add` are still on offer and only as a WIDENING (`_locked_scope`
  states why append-only is the exact operation that leaves
  a past judgement standing). They need no
  `--clear` twin -- `--blocked-by ""` empties the field, because a comma
  list of IDS has no value that reads as content the way `--gate ""` reads
  as an empty COMMAND, and `retarget --area ""` already draws that line.
  `--description -` reads the brief off STDIN instead of off argv,
  which is where a brief goes whose exact characters must survive: backticks
  a shell would run as command substitution, but also a colon, a paren or a
  comma sitting next to whitespace in code quoted straight into the prose --
  the check tests for that SHAPE and never for a backtick, so text with none
  at all can still be refused off argv. A heredoc with a QUOTED word is the
  shell-proof form either way. A description consisting of the single
  character `-` cannot be spelled from this flag, and is not a description.
  Every flag in PROSE_FLAGS takes that `-` and is checked the same way --
  `PROSE_FLAGS` is the list, and it is a tuple rather than a sentence here so
  a flag added to it cannot be added to a prose enumeration nobody updates.
  STDIN IS ONE STREAM, so at most one flag per call may claim it and a call
  where two do is refused before anything is read, naming the two.
  `start` refuses a task while a tracked file an edit to one of its declared
  files can reach - the file's own suite, a file quoting its text beside its
  path, a document section headed by its path (`_impact.owed`) - is neither in
  its `files` nor waived - bounded by what the task edits: a pin outside a
  `files` entry's `:<range>` (or outside the sections of a declared document
  that a declared path heads) is not asked, and a file added to answer a
  reader while the task is not running - by `scope --files +x`, by a restated
  `--files` list or by `add --files` alike - is not asked for readers of its
  own. The refusal names every reader at once, those that
  declaring the others would reach included, and `add` and `scope` print the
  same set as a warning after their write. `--introduces delete:<path>` /
  `rename:<path>` adds the file's importers to what is asked.
  `scope --files +a,b` adds to the list a task
  holds instead of replacing it; `scope --waive "<path>: <why>"` records, as a
  dated note, why the change cannot reach a reader the task will not edit.
  `scope --phase <phaseId> --files +a,b --tasks all|id,id` takes no task id and
  answers a whole phase in one write: each selected pending task takes only the
  part of the paths in its own owed set, a path no selected task owes refuses the
  call with nothing written, and running or finished tasks are skipped and named.
  `done` closes a task the way `start` opens one, and it is the only verb
  here whose flag is REQUIRED for the record rather than for the field:
  `--commit` is the SHA the work landed in, without which the close is the
  state `/audit:doctor` already reports (`done`, no commit). The one close
  with no commit is `--no-change --reason`, a task whose answer was that
  nothing needed to change: it records the reason and the HEAD it examined
  in `outcome.noChange`, which is what the doctor's no-SHA warning reads to
  leave it out.
  `move`, `block` and `note` are the hand edits `commands/task.md` and the
  field reports kept making: a task renumbered into another phase with every
  reference rewritten, a task set `blocked` with the reason in
  `blockedReason`, and an append-only `{at, text}` entry on `notes[]` - the
  one thing a started task still takes, since `scope --description` refuses
  a task that has started.
  `seed` is the one verb here that WRITES WHERE NOTHING WAS (`add-phase` and
  `add --from-file` also create a missing plan, with no placeholder task): every
  other verb refuses when the manifest is missing, and this one refuses the opposite way,
  when one is already there -- pointing the caller at `add`/`add-phase` or
  /audit:init instead of overwriting it. What it writes is deliberately the
  smallest thing that validates: one phase, one task, and a `testGate` derived
  from `meta.buildCommands` the same way `add-phase` derives one -- which is
  empty, honestly, because nothing here guesses a test or lint command from a
  tree it has never run. `--gate`/`--gate-clear` still work, for a caller who
  already knows the real command and would rather not run `/audit:task
  retarget` a second time.
  `couple` and `uncouple` are the only writers of `meta.coupling`, the record
  a derived phase gate reads to widen itself back onto a test whose own run
  named a source it depends on. `couple` appends a new entry or, for a test
  already coupled, WIDENS the existing one -- unions `--sources` in, keeps
  the first `learnedAt` -- because a coupling is a fact that grows and is
  never silently replaced. `--basis-run` names a row the evidence ledger
  actually holds (looked up, never parsed) and `--basis-head` the HEAD that
  row examined; a coupling with no run to point at teaches nothing.
  `couple --caught <runId>` records that an already-coupled test earned its
  place: the run must be a `full` row whose runner NAMED the test as failing
  on a step no mute excused, whose own `selectionMiss` does not list it, and
  the entry's `lastCaught` becomes that row's
  `ts`. It never creates an entry and never touches `sources` or `basis`;
  a run no newer than the `lastCaught` already recorded (compared as a
  moment, not as text) writes nothing and exits 0 saying so.
  `uncouple` drops one entry by `--test` alone, and refuses, exit 2, a test
  that carries none.
  `bug-add` appends one bug to top-level `bugs[]` in exactly the shape
  `commands/bug.md` spells, creating the list when the plan has none, with
  the id the `next-id bug` allocator names. `mute` and `unmute` are the only
  writers of `meta.muted`: a mute names the bug tracking the failure it
  hides, and a mute naming a bug the plan lacks is refused by the
  validator's own finding on the revalidation, every written file rolled
  back (exit 1). A mute on a test already muted, with a later `--until`,
  extends that entry.
  `finding`, `resolve-finding` and `correct` are the writes sign-off's review
  step makes: a finding appended to `review.findings` in the schema's shape,
  the task and commit that fixed one, and a TEXT correction of the review's
  outcome or the phase summary that never touches the verdict. Each of them,
  and `signoff`, derives the `[findings: ...]` tally at the end of
  `review.outcome` from the list rather than taking it from the text.

Exit codes:
  0  written, manifest valid
  1  refused invalid: the manifest had findings before the write (nothing
     written), or the write itself would leave it invalid (every written file
     rolled back byte-for-byte); the findings are printed either way
  2  usage: unknown/ambiguous/done/reserved phase, missing manifest, bad args,
     a `--description` off argv that a shell has already eaten part of, or a
     flag passed to a verb that does not READ it -- one parser serves every
     verb, so argparse accepts every flag on each of them and a flag a verb
     does not read would otherwise write nothing and report success. The refusal names the verb
     that does read it; `VERB_FLAGS` is the table and the suite derives the
     same answer off this file's call graph.
  3  the index lock is held by a LIVE run (audit-lock's standard message)
  4  the index lock looks abandoned -- rerun with --takeover once a human
     has confirmed (audit-lock's standard message)

Design decisions, each mirroring a precedent rather than inventing one:

  * PROJECT. Which root owns the journal, the lock, the config and
    the file-existence notes is decided by `_panel_write.PROJECT_BASES`, which
    is that order AND the clause each row is chosen for, in one place because
    every verb here now PRINTS the clause. Naming another project's manifest
    from this cwd must not journal or lock into THIS repo -- the class
    audit-usage's resolve_ledger already solved. Every verb also says so out
    loud when the tree the caller is standing in is not the tree being written
    (`_panel_write.standing_elsewhere`, which states why that is a warning and
    neither silence nor a refusal); on a same-tree call it prints nothing.

  * LOCK. The whole read-allocate-write runs under the INDEX lock, taken by
    calling the lock LIBRARY (`_locks.acquire`) through the one door both this
    command and the panel use -- ids are allocated under the lock so two
    sessions can never mint the same one (manifest-conventions.md -> ID
    allocation). A held or stale lock prints the lock module's OWN output: one
    message shape everywhere. Outside a git repo, and only there, the
    `<manifest>.lock` working-tree file is the fallback guard, exactly as in
    _panel_write._acquire_write_lock -- a project with a repository is always
    coordinated through the shared claim, or the two surfaces would be
    guarding different things.

  * ID. `<phaseId>.<n>`, n = highest existing numeric suffix + 1, computed
    over the WHOLE assembled manifest plus every still-parked proposal
    payload -- gaps are history and never re-minted. A --phase naming an id
    RESERVED by a parked proposal is refused toward /audit:propose
    materialize (materialization is a move; hand-minting into a reserved id
    would make it a collision).

  * PHASE. `add-phase` is the verb `/audit:phase add` calls, and it
    exists because nothing else in the tree appends to `phases[]` except the
    ADO pull: `/audit:init` synthesizes a whole plan, `/audit:propose
    materialize` MOVES a parked payload, and `add` places a task inside a phase
    that must already be there. So a maintainer whose plan outlived its first
    round -- the state every long-lived plan ends in -- had three options and
    all of them were wrong: re-run init over a finished plan, pull from a
    board, or hand-edit the index and write a shard. The phase id continues the
    sequence through `_proposals.next_appended_phase_id` -- the highest `P<n>`
    plus one -- over the same live-AND-parked taken set
    `/audit:propose materialize` allocates against, sharing the set and not the
    rule (`_allocate_phase_id` says what cost sharing only the set carried);
    `--outcome` is required for `--reason`'s reason (a phase whose
    success cannot be stated in a line is a phase sign-off cannot address); and
    the sharded case writes the shard the phase does not have yet plus the
    index stub that points at it, which is the half a hand-edit forgets.

  * WRITE. Through _manifest_io -- never raw json for the sharded case. The
    footprint is _panel_write._write_back's: the touched phase's shard, plus
    the index only when fileIndex changed (meta lives there; rewriting
    untouched shards would manufacture merge conflicts the sharded layout
    exists to avoid). After the write the manifest is re-read from disk and
    validated in-process; findings roll every written file back
    byte-for-byte and exit 1 -- this script refuses to leave an invalid
    manifest behind.

  * BRIEF. A flag carrying a human's own
    words reaches this script through a shell, which eats a backtick span before
    argparse sees it -- silently, and usually taking the clause the author
    backticked BECAUSE it mattered. So each such flag also takes `-`, reading the
    text off stdin the way check-ado-item.py's `read_json` and four ADO siblings
    already read a payload; and a value that arrives off ARGV carrying the
    whitespace such a deletion leaves behind is refused, pointing at that route.
    `PROSE_FLAGS` is which flags those are and why the rest are not, and
    `resolve_briefs` holds the halves: the one-stream arbitration, the refusal
    off argv, and the NOTE on a stdin value that already has a hole in it --
    which is not refused, because that route is the door out of a false positive.
    `shell_eaten_gap` tests the WHITESPACE SHAPE a deletion leaves, never the
    presence of a backtick, so code quoted straight into a brief -- a ternary, a
    colon-joined pair -- trips the same refusal with no shell and no backtick
    anywhere in the call; the refusal names the shape it matched rather than
    assuming the cause, and `_marked_excerpt` marks the exact span.

  * HEAL (v0.37 A4). Reuses _panel_write._heal_phase_status on the target
    phase: a write this code makes must not persist a pending phase that
    already holds an in_progress task. The validator warning stays as the
    backstop for hand edits.

    `start` REACHES IT TOO, and that is what gave a phase a verb. The control
    surface's save used to be the only site in the tree that promoted a phase,
    so an orchestrator that never opened the panel left every phase pending
    for its life -- and the promotion carries a `startedAt`, so a plan driven
    from the terminal records when its phases began. Nothing about the plan
    gate moves: a running task under a pending phase already counted as a
    running phase, deliberately.

  * JOURNAL. A `task.add` row through audit-journal's `append`, in-process --
    see _journal_add for why the journal-writes hook cannot see this write.

This module carries no `--selftest` of its own any more; its cases live in
`tests/test_audit_task.py`, byte-identical labels and all - see
`tests/_harness.py`. The note on which id LETTERS the suite has
already taken went with them, because it is advice to whoever adds the next case.

Stdlib only, Python 3.8 compatible.
"""
import argparse
import ast
import json
import os
import pathlib
import re
import shlex
import subprocess
import sys
import time
import types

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

import _utc_stamp  # noqa: E402  (utc_stamp: the one spelling of this moment)
import _claude_home  # noqa: E402  (a usage error names this copy and a newer installed one)
import _manifest_io as _mio   # noqa: E402  (dual-format loader; single-file OR index+shards)
import _manifest_vocab as _vocab  # noqa: E402  (_strip_line_suffix: one reading of a
#                                            `files` entry's `:line-range` suffix -- a
#                                            downward edge, the same reading
#                                            `commit-task-work.py` already takes before
#                                            joining a declared entry onto a filesystem
#                                            path)
import _areas                 # noqa: E402  (areas_of: the one area resolution every surface shares)
import _manifest_rules as _rules  # noqa: E402  (tests_add_path: the ONE answer to
#                                            "does this `tests.add` entry name a file".
#                                            A downward edge, and the parse
#                                            lives there because the rule that REQUIRES
#                                            the shape grades the same field this verb
#                                            writes - two parses would be two opinions
#                                            about what `commit_scope` then judges)
import _manifest_phases as _phases  # noqa: E402  (gate_entry_paths: the same filename
#                                            bound asked of a gate entry instead of a
#                                            `tests.add` one. A downward edge,
#                                            kept separate from the `_rules` edge above
#                                            because `run-test-gate.py`'s `--own` reads
#                                            the identical function and a second copy
#                                            here is exactly what an entry point cannot
#                                            import out of the other)
import _commit_trail          # noqa: E402  (is a SHA still in this clone? A downward
#                                            edge, and the ONE answer the
#                                            doctor and `repair-commits.py` already
#                                            share -- `done` grades the SHA it is
#                                            handed before writing it, and a third
#                                            walk putting that question to git would
#                                            be a third answer to disagree with)
import _branch                # noqa: E402  (parent_branch: which branch is the development one)
import _trail_audit           # noqa: E402  (plan_trail: what a moved boundary excuses)
import _journal_io            # noqa: E402  (read_all: the phase.add rows a side-branch
                              # warning is read back from; MAX_VALUE_CHARS, the
                              # per-value bound a long outcome is fitted into)
import _machine_paths         # noqa: E402  (executed_value_refusal: the gate flags' door)
import _locks                 # noqa: E402  (lock_dir, judge, held_by_us: whether a phase
                              # claim's holder still holds a live run, read the way
                              # `audit-lock.py status` reads it - a downward edge)
import _id_shape              # noqa: E402  (the one answer to which id comes next, and the
                              # branch suffix that keeps two branches from minting it twice)
import _evidence_io           # noqa: E402  (read_rows: the runs a move leaves keyed
                              # to the old id, which `move` reports)
import _loader                # noqa: E402  (load_hooks_config: where the driver's state,
                              # and so a human's settlement of an answer, lives)
import _filed_returns as _fr  # noqa: E402  (a filed return's path, shape and
                              # write-once create, and the writer's claim record,
                              # shared with the brief and the commit; and the
                              # landing property, shared with close-phase.py)
import _task_timing as _timing  # noqa: E402  (first_start: the one stamp of a task's
                                #                first start, which a restart keeps)
import _config_rules          # noqa: E402  (review_per_task_mode: the one reading of
                              # `review.perTask`, refused rather than defaulted)
import _affected_tests as _affected  # noqa: E402  (_python_arm: the import graph a
#                                      fix task reads the suite of a source off)
import _gate_derive           # noqa: E402  (is_shared_key, path_scoped_sibling,
                              # repointed: a TASK's own gate and a PHASE's derived
                              # one ask the same three questions, so both entry
                              # points share one body instead of two that could
                              # drift)
import _scope_companions      # noqa: E402  (derive: the files a change cannot avoid - the
                              # manifest and lockfile, the locale files, the runner
                              # config - read off the repo and never guessed, so
                              # `--introduces` and a fix task's scope add them)
import _impact                # noqa: E402  (owed: the readers of a declared file an edit
#                                            can reach, which `start` refuses over until
#                                            each is declared or waived - the same scan
#                                            the brief's dependant listing reads)
import _id_refs               # noqa: E402  (rename: one id rewritten everywhere the plan
                              # points at it - `move`'s references, from the one list of
                              # fields that hold an id)
import _proposals             # noqa: E402  (the TAKEN SET `/audit:propose materialize`
#                                            allocates against - live AND parked ids - plus
#                                            the two rules over it. A second taken set here
#                                            would be a second answer about which ids are
#                                            taken; the rules differ on purpose)
import _status_facts          # noqa: E402  (unmet_refs: the ONE answer to "what is this
#                                            waiting on". A downward edge, with
#                                            precedent at audit-status.py, _invariants.py
#                                            and _report_page.py -- see `_waiting_on` for
#                                            what the second copy here got wrong)
import _panel_write           # noqa: E402  (one answer to "where is the manifest", the
#                                            byte-shape writer, the A4 heal, the lock and
#                                            journal module handles -- reused by identity,
#                                            not reimplemented)
import _invariants            # noqa: E402  (the journal actions that record a state or
#                                            index commit, which a group's branch may carry)
import _verdict_binding as _vb  # noqa: E402  (the one rule for whether a recorded gate
#                                            verdict binds the work, shared with the task commit)
import _task_outputs as _touts  # noqa: E402  (what an `outputs` pattern may be -- the
#                                            one rule this verb, the validator and the
#                                            plan gate all read)
import _warning_groups as _wg  # noqa: E402  (the shape a repeated warning prints in)
import _scoped_commit         # noqa: E402  (status_paths, the start snapshot and the
#                                            attribution a task commit is held to, so
#                                            `start` records and `done` reads the same)
import _worktrees             # noqa: E402  (which worktree the caller is standing in,
#                                            and its branch -- a downward edge,
#                                            the same list `close-phase.py` and
#                                            `manage-worktrees.py` already read rather than
#                                            a second `git worktree list` walk of this
#                                            command's own)
import _tree_stamp            # noqa: E402  (parse_stamp, take: the per-path digests a
#                                            filed stamp recorded and the same list
#                                            taken now, for a held change's bytes)
import _clause_coverage       # noqa: E402  (reading_line: how a description's Acceptance
#                                            list was read, said at the write that set it;
#                                            pointer_refusal: a description that only
#                                            points at ids, refused at the write)
import _proc_group            # noqa: E402  (shell_invocation: `record-listing` runs
#                                            its version command under the shell a
#                                            plan command runs under)

E_INVALID, E_USAGE, E_LIVE, E_STALE = 1, 2, 3, 4

# The conventions template (manifest-conventions.md -> New task template), as
# data: every field a new task is initialized with, in the order it is written.
_TEMPLATE_KEYS = ("id", "title", "status", "description", "files", "tests",
                  "model", "skills", "risk", "blockedBy", "dependsOn",
                  "attempts", "maxAttempts", "commit", "outcome", "startedAt",
                  "completedAt", "verifiedBy")

# The same thing one level up (manifest-conventions.md -> New phase template):
# every field a new PHASE is initialized with, in the order it is written.
# `area` and `reviewSkill` are deliberately absent -- the conventions default
# both to ABSENT, and writing `area: null` would make an untagged phase claim to
# have considered the question.
_PHASE_TEMPLATE_KEYS = ("id", "title", "status", "description",
                        "desiredOutcome", "testGate", "blockedBy", "baseRef",
                        "branch", "mergedAt", "review", "summary", "tasks")


# --- flag parsing helpers ------------------------------------------------------
def _split_csv(val):
    """`a,b , c` -> ["a", "b", "c"]; None/empty -> [].

    A LIST IS THE SAME ANSWER, one element per repeat of the flag: the list flags
    are `action="append"`, so `--files a --files b,c` arrives as `["a", "b,c"]`
    and reads as `["a", "b", "c"]`. The comma split is kept inside each value,
    because that is the spelling every existing call and document uses.
    """
    if isinstance(val, (list, tuple)):
        return [part for item in val for part in _split_csv(item)]
    if not isinstance(val, str):
        return []
    return [part.strip() for part in val.split(",") if part.strip()]


# --- what a `--files` entry may be -----------------------------------------------
# A repository-relative path, and the refusal below is for the strings that are not
# one at all. It is NOT a check that the file exists: declaring a file before it
# exists is legal and quiet, because the red-first workflow depends on it -- a task
# that will author its own case names that case in `files` before anything is there.
#
# WHAT WAS MEASURED. `--files "+a.py,-b.py"` -- the incremental spelling every
# neighbouring tool offers -- wrote `+a.py` and `-b.py` into the task's `files` as
# part of the filenames, claimed both in `fileIndex`, recorded a journal row saying
# so, and printed only the advisory that exists to reassure an author declaring a
# file they will create. The one shape that is certainly a mistake read exactly like
# the one shape that is certainly fine. The verb is right to take a REPLACEMENT list;
# it is wrong to take an operator as a filename.
#
# EACH PREFIX IS ITS OWN ENTRY because the four say different things to the caller:
# an operator is a spelling this verb does not have, a root-anchored path and a home
# path both resolve outside the repository the index is keyed on, and a parent
# segment resolves to a file the plan cannot name twice the same way.
_FILE_REFUSALS = (
    ("+", "a leading `+` adds to a held list only where it opens a whole "
          "`--files` value on `scope`, and is not part of a filename"),
    ("-", "a leading `-` is a removal spelling no verb here has"),
    ("/", "a leading `/` is an absolute path, and `files` is read relative to "
          "the project root"),
    ("~", "a leading `~` is a home path, and `files` is read relative to the "
          "project root"),
)


def _path_problems(values):
    """`["'<value>': <why>", ...]` for every entry that cannot be a
    repository-relative path - the one reading `--files` and a finding's
    `--file` share.

    THE `..` ARM IS A SEGMENT TEST AND NOT A SUBSTRING ONE, because `..` inside a
    name (`a..b.py`) is an ordinary filename and only a whole segment climbs out
    of the tree.
    """
    bad = []
    for value in (values or []):
        why = None
        for prefix, reason in _FILE_REFUSALS:
            if value.startswith(prefix):
                why = reason
                break
        if why is None and ".." in value.replace("\\", "/").split("/"):
            why = ("a `..` segment resolves outside the path the plan records, "
                   "so the index would key one file under two names")
        if why:
            bad.append("%r: %s" % (value, why))
    return bad


def _unsplit_parts(value, project):
    """The parts of `value` when it is several existing paths joined by
    whitespace, else None.

    READS THE DISK, NOT THE SPELLING: a path that exists as written (a file
    whose name holds a space) is a path whatever it looks like, so the entry
    itself is stat-ed first and only an entry that names nothing is split. Every
    part has to exist too -- one that does not leaves the entry as likely to be
    a name the task is about to create as a mis-joined list, and `scope` already
    says so as a note rather than refusing.
    """
    if not isinstance(value, str):
        return None
    stripped = _vocab._strip_line_suffix(value)
    if os.path.exists(os.path.join(project, stripped)):
        return None
    parts = stripped.split()
    if len(parts) < 2:
        return None
    if all(os.path.exists(os.path.join(project, part)) for part in parts):
        return parts
    return None


def _never_existed(entry, project, git_root):
    """True when `entry` is not on disk and no commit in any ref ever touched it.

    A PATH THAT NEVER EXISTED CANNOT HAVE BEEN GRADED: the narrowing guard
    exists because a recorded commit is judged against the CURRENT `files`, and
    a commit can only stage a path that was once there. Absence from the disk
    alone is not that -- a deleted file was staged by the commit that deleted
    it -- so history is asked too, and when it cannot be asked (not a
    repository, no git) the answer is False, which keeps the refusal.
    """
    if not isinstance(entry, str):
        return False
    stripped = _vocab._strip_line_suffix(entry)
    full = os.path.join(project, stripped)
    if os.path.exists(full):
        return False
    spec = _loader.load_hooks_config(modname="audit__config").plan_to_git(
        stripped, git_root, project)
    if spec is None:
        return False                    # outside the checkout: history not asked
    code, sha = _git_answer(git_root, "log", "--all", "-n1", "--format=%H",
                            "--", ":(literal)" + spec)
    return code == 0 and not sha


def _files_refusal(values, project=None):
    """The refusal for a `--files` entry that cannot be a path, or None.

    ONE MESSAGE FOR EVERY BAD ENTRY IN THE CALL, not one per entry: a caller who
    typed the delta spelling typed it on both sides, and two refusals for one
    mistake is the shape an operator learns to skip.

    A `.py` ENTRY THAT MOVED IS THE SAME REFUSAL, asked through
    `_output.moved_file_target` — the one reading `_refs.manifest_moved_files`
    (`q1`, `test__refs.py`) already gives the whole plan, asked here of one entry
    before it reaches `files` or `fileIndex` at all. `project` is None only
    from the one caller (`_path_problems`'s own doc comment) that has no
    project root yet to check against; every verb that writes `files` passes
    its own. A path that EXISTS NOWHERE and whose BASENAME exists nowhere
    either is not a move — it is a file the task is about to create, and
    `manifest_moved_files` would file it as `gone` rather than `moved` for the
    same reason.
    """
    bad = _path_problems(values)
    if not bad and project:
        for value in values or []:
            target = _output.moved_file_target(value, project)
            if target is not None:
                bad.append("%r: moved to %s -- scope the new path instead"
                           % (value, target))
                continue
            parts = _unsplit_parts(value, project)
            if parts:
                bad.append("%r: no such path, but each of its whitespace-"
                           "separated parts (%s) is one -- the flag splits on "
                           "commas, so join them with commas"
                           % (value, ", ".join(parts)))
    if not bad:
        return None
    return ("[audit-task] --files takes the REPLACEMENT list of "
            "repository-relative paths (or, on `scope`, `+a,b` to add to the "
            "list the task holds), and %s. Pass the whole list the task "
            "should end up with, or the additions after one `+`; a file that "
            "does not exist yet is fine and is "
            "reported as a note, which is the reassurance this refusal used to "
            "be mistaken for." % ("; ".join(bad),))


_WAIVER = re.compile(r"^\s*(\S.*?):\s+(\S.*)$", re.S)


def _waivers_of(raw):
    """`([(path, reason)], refusal)` for `scope --waive` values.

    EACH VALUE IS `<path>: <why the change cannot reach it>`, the `tests.add`
    shape: the path ends at the first colon followed by whitespace, so a
    `:5-9` line suffix stays part of it. A value with no reason is refused
    whole - an unexplained waiver is the unanswered reader `start` refused over,
    with the refusal switched off.
    """
    found, bad = [], []
    for value in (raw or []):
        match = _WAIVER.match(value or "")
        if not match or not match.group(2).strip():
            bad.append("%r: no reason after `<path>: `" % (value,))
            continue
        path = _vocab._strip_line_suffix(match.group(1).strip())
        problems = _path_problems([path])
        if problems:
            bad.extend(problems)
            continue
        found.append((path, match.group(2).strip()))
    if bad:
        return [], ("[audit-task] --waive takes `<path>: <why this task's change "
                    "cannot reach it>`, and %s. Nothing written." % ("; ".join(bad),))
    return found, None


def _note_paths(node, key):
    """The paths a task's dated notes record under `key`, first-recorded order."""
    paths = []
    for note in (node.get("notes") or []):
        path = note.get(key) if isinstance(note, dict) else None
        if isinstance(path, str) and path not in paths:
            paths.append(path)
    return paths


def _waived_paths(node):
    """The readers a task has waived, in the order the waivers were recorded."""
    return _note_paths(node, "waives")


def _reader_paths(node):
    """The files a task declared to ANSWER a reading - `scope --files +` on a
    task not yet started, naming a reader `start` demands - in order."""
    return _note_paths(node, "reader")


def _files_delta(raw):
    """`(mode, paths, refusal)` for `scope --files` as argparse handed it; `mode`
    is `"replace"`, `"add"` or `"remove"`.

    A VALUE OPENING WITH `+` ADDS TO THE HELD LIST, so a caller widening a task
    by one file no longer restates every file it already declares - the
    restated list is where a held entry got dropped by a typo. The `+` belongs
    to the VALUE, so `+a,b` adds both; a `+` on a later part of an additive value
    is the same intent written twice and is taken off too.

    A VALUE OPENING WITH `-` REMOVES, the same way and for the same reason: the
    only other route to dropping one declared path is restating the whole list.
    It has to be written `--files=-a.py`, because argparse reads a separate
    `-a.py` as an option; a `-` inside a plain list (`a.py,-b.py`) is still a
    path that opens with an operator and `_files_refusal` still refuses it.

    Values of two spellings in one call are refused: one asks to replace the
    list, one to keep it and one to shrink it, and no reading of two of them is
    the caller's.
    """
    values = [v for v in (raw or []) if isinstance(v, str)]
    kept = [v for v in values if v.strip()]
    marks = set(v.strip()[0] if v.strip()[0] in "+-" else "" for v in kept)
    # A `-` among plain values is a path opening with an operator, which is the
    # replacement list's own refusal to make (`_files_refusal`), not a removal.
    if "+" not in marks and ("" in marks or not marks):
        return "replace", _split_csv(values), None
    if len(marks) > 1:
        other = ("a `-` value, which removes from it" if "-" in marks
                 else "a plain value, which replaces it")
        return "replace", [], ("[audit-task] --files mixes a `+` value, which "
                               "adds to the list the task holds, with %s - "
                               "pass one spelling: %s"
                               % (other, ", ".join(repr(v) for v in values)))
    mark = marks.pop()
    paths = []
    for value in kept:
        for part in _split_csv(value.strip()[1:]):
            part = part[1:].strip() if part.startswith(mark) else part
            if part:
                paths.append(part)
    return ("add" if mark == "+" else "remove"), paths, None


def _removal_refusal(tid, held, paths):
    """The refusal for `scope --files=-PATH` naming a path the task does not
    hold, or None. Matched on the path with its `:line` suffix stripped, the
    key `fileIndex` and the plan gate read, so a removal names the file."""
    keys = set(_vocab._strip_line_suffix(f) for f in held)
    absent = [p for p in paths if _vocab._strip_line_suffix(p) not in keys]
    if not absent:
        return None
    return ("[audit-task] --files=-PATH removes a path the task holds, and %s "
            "%s not in %s's `files` (%s). Nothing written."
            % (", ".join(repr(p) for p in absent),
               "is" if len(absent) == 1 else "are", tid,
               ", ".join(held) or "empty"))


def _without_paths(held, paths):
    """`held` less every entry whose path (line suffix stripped) is in `paths`,
    order kept."""
    gone = set(_vocab._strip_line_suffix(p) for p in paths)
    return [f for f in held if _vocab._strip_line_suffix(f) not in gone]


def _outputs_refusal(values):
    """The refusal for an `--outputs` entry the plan gate may not honour, or
    None.

    THE RULE IS NOT RESTATED HERE. `_task_outputs.output_pattern_problem` is
    the one expression of what an output pattern may be, and it has three
    readers: this verb before a write, the validator over a manifest already
    written, and the plan gate before it opens a file. A second reading of
    "too wide" in the writer would be the half that is easiest to relax, and
    relaxing it is how a plan comes to cover the whole tree.

    REFUSED BEFORE THE WRITE AS WELL AS AFTER IT, and the two are not redundant.
    The validator's finding would roll the write back, which is correct and
    arrives after the operator has been told the task was created; refusing here
    means the answer names the pattern while they are still looking at the
    command they typed. `_files_refusal` above draws the same line for the same
    flag-shaped mistake.
    """
    bad = ["%s" % (why,) for _entry, why in _touts.output_problems(values)]
    if not bad:
        return None
    return ("[audit-task] --outputs takes patterns for the files this task "
            "PRODUCES, each anchored at a literal directory name, and %s. "
            "`outputs` is what lets the plan gate sanction a write the task's "
            "`files` could not enumerate - a pattern reaching the whole tree "
            "would turn the gate off instead." % ("; ".join(bad),))


def _union_paths(declared, extra):
    """`declared` plus anything in `extra` it does not already carry, order kept.

    ORDER IS KEPT because the list is read by people: the files the author typed
    stay where they typed them, and the ones derived from `tests.add` follow. A
    `sorted(set(...))` would produce the same scope and a different document on
    every edit, which is a diff nobody can review.

    `extra` IS ALREADY PATHS: this joins two lists of paths, and
    `_tests_add_paths` below is the only thing that
    decides what a `tests.add` entry names. A union that also parsed would be
    the place a sentence got in.
    """
    out = list(declared or [])
    seen = set(out)
    for path in (extra or []):
        if isinstance(path, str) and path.strip() and path not in seen:
            out.append(path)
            seen.add(path)
    return out


def _tests_add_paths(entries):
    """`(paths, unnamed)` -- the file each `tests.add` entry names, and every
    entry that names none.

    `tests.add` used to be unioned into `files` on the rule that "a tdd task
    creates the file it names in `tests.add` by definition", copying the WHOLE
    STRING to do it. The premise is false of the field: the schema documents
    `tests.add` as "Assertions/tests to author" -- free prose -- so the scope
    filled up with assertions and `fileIndex` grew keys no path can ever match.

    THE SHARP HALF IS THE PERMISSION AND NOT THE POLLUTION, which is why the
    parse is total here rather than best-effort. The union exists so
    `_invariants.commit_scope` will allow the test file the task declares it will
    create. When the entry is a sentence, the thing added to `files` is not that
    path -- so the permission the union promised was never granted, in the common
    case, and the task's own commit trips a scope the operator had just set.

    AN ENTRY THAT NAMES NO FILE IS RETURNED RATHER THAN DROPPED. Every caller
    prints it: a claim carries the basis that makes it true, and when the basis
    is missing that is the thing to say. Falling back to the whole string is the
    defect; falling back to a guessed leading token is the same defect one word
    narrower; falling back to silence tells the operator their case file is in
    scope when it is not.

    THE PARSE ITSELF IS ASKED OF `_manifest_rules`, one layer down, and not
    spelled here. That module's `_check_tests_add_shape` REQUIRES the shape of a
    `tdd` task that can still be committed against, so the question "does this
    entry name a file" is asked twice about the same manifest -- once by the verb
    building `files` and once by the rule grading it. Two spellings of it would
    be two opinions about the one thing `commit_scope` then judges.
    """
    paths, unnamed = [], []
    for entry in (entries or []):
        found = _rules.tests_add_path(entry)
        if found:
            paths.append(found)
        else:
            unnamed.append(entry)
    return paths, unnamed


_INTERACTION_PSEUDO_RE = re.compile(
    r"([^{}\n,]+?):(focus|hover)(?=[\s,{:]|$)")


def _interaction_state_parity_entries(files, project):
    """One `tests.add` entry per CSS selector a design source among `files`
    gives a `:focus` or `:hover` rule - the parity case task synthesis owes
    it: a snapshot (or computed-style assertion) of that control's OWN BOX in
    its focus state, and its hover state where the source defines one, never
    only its rest state.

    `flux.css`'s `.field input:focus` hid a 2px ring under a 1% pixel-diff
    threshold measured over a WHOLE SECTION (about 0.2% of it, 2px/4px
    against the design's 9px) - caught only by a live `getComputedStyle`
    probe on the control itself, which is why the case this writes asks for
    a CLIPPED snapshot of the control, not a widened threshold on the page.

    Reads only `.css` paths already in `files` - the task's own declared
    scope, never a wider scan of `project`. A file that is not there, or will
    not read, contributes no entry rather than raising: synthesis still owes
    the rest of the task."""
    found = {}
    for rel in files or []:
        if not isinstance(rel, str) or not rel.endswith(".css"):
            continue
        try:
            with open(os.path.join(project or ".", rel), "r",
                      encoding="utf-8") as fh:
                text = fh.read()
        except OSError:
            continue
        for selector, pseudo in _INTERACTION_PSEUDO_RE.findall(text):
            base = selector.strip().splitlines()[-1].strip()
            if base:
                found.setdefault((rel, base), set()).add(pseudo)
    entries = []
    for (rel, base), pseudos in sorted(found.items()):
        states = ("focus and hover" if pseudos == {"focus", "hover"} else
                  "focus" if "focus" in pseudos else "hover")
        entries.append(
            "%s: %s interaction-state parity - a clipped snapshot (or a "
            "computed-style assertion) of its OWN box in its %s state, not "
            "only rest" % (rel, base, states))
    return entries


def _unnamed_add_note(unnamed):
    """The report line for `tests.add` entries that named no file, or None.

    ONE SENTENCE, THREE WRITE SITES. `add` and the two `scope` branches all union
    `tests.add` into `files`, so all three owe the same account of what the union
    could NOT do -- and three spellings of it is how one of them ends up silent,
    which is the state all three call sites were found in before this single
    function existed to write the line once.
    """
    if not unnamed:
        return None
    # The entries are listed rather than counted, and not because a count would
    # rot here: a count tells the reader how much was lost and the STRINGS tell
    # them which line to go and fix.
    return ("  note: `files` gained nothing from these tests.add entries, "
            "which name no file -- the field is free prose and the union can "
            "only carry a path it can read. Write it as "
            "\"<path>: <what it asserts>\" if the task creates that file, or "
            "pass the path to --files: %s"
            % (", ".join(repr(e) for e in unnamed),))


def _parse_skills(val):
    """Three states, spelled the way the schema spells them (v0.37 B1):
    absent/empty -> [] (unconsidered; the area default stays in force);
    the literal `null` -> None (the explicit opt-out, JSON null in the file,
    stopping the area fallback); anything else -> the comma-split list."""
    if not isinstance(val, str) or not val.strip():
        return []
    if val.strip() == "null":
        return None
    return _split_csv(val)


# --- the brief, and the shell that may already have eaten part of it ----------
# A description is the operator's OWN WORDS, and by the time argparse sees
# one it has already been through a shell. Inside double quotes a backtick span is
# COMMAND SUBSTITUTION: the shell RUNS what sits between the backticks and puts its
# output there instead, which for a sentence of prose is nothing at all. Measured
# live: a brief that quoted the one condition the work turned on arrived here with
# `gating on , returning the response untouched otherwise` -- the clause its author
# had backticked precisely BECAUSE it mattered most was the clause the shell
# deleted. This script accepted it, wrote it, and a whole phase ran against a brief
# with a hole in it. Nothing in the plugin had ever looked at the text.
#
# THE REPAIR IS THE INPUT ROUTE, and the check below only makes it findable at the
# moment it is needed. `--description -` reads the brief off stdin, which no
# argument parser and no QUOTED heredoc rewrites. The `-` spelling is the dialect
# that already exists here -- `check-ado-item.read_json` and four siblings take a
# `-` where a value goes and read stdin -- rather than the `--*-file` flag this
# plugin has nowhere and would be the odd command out for having.


# The shapes an eaten span leaves behind: whitespace sitting where a WORD was.
# Each is a different POSITION the hole can open in, and each carries what a reader
# would actually see, because "malformed" tells nobody which character to look at.
#
# WHAT IS DELIBERATELY ABSENT, all of it measured over the description strings this
# repository's own plan carries. An UNBALANCED BACKTICK COUNT is the intuitive test
# and is refuted by the mechanism: the shell removes both delimiters, so the count
# stays even and the reported damage scores clean. A TRAILING PREPOSITION
# ("...talking to.") over-fires on ordinary sentences already in the plan. TWO
# SPACES AFTER A FULL STOP is a typing convention rather than a gap, which is why
# the run below refuses to start after one -- and a run after a NEWLINE is an
# indented continuation line, so it does not start there either.
_GAP_SHAPES = (
    (re.compile(r"(?<=[^\s.!?])[ \t]{2,}"),
     "a run of spaces inside a sentence"),
    # A COLON THAT STARTS AN IDENTIFIER IS NOT A HOLE: `params :id and :key`.
    # Measured over the prose strings this plan, the shipped example and the
    # starter template carry, the arm fired at a colon on three strings - that
    # shape, a line reference `and :2680`, and a pytest `::` - and only the first
    # is released. A colon before a DIGIT stays refused on purpose: the plan's
    # commonest citation is "`path`:line", and inside double quotes the shell
    # substitutes the backticked path and leaves exactly ` :2680`, so a line
    # reference after whitespace goes in on stdin.
    (re.compile(r"[ \t](?:[,;)]|:(?![A-Za-z_]))"),
     "whitespace before a mark that hugs the word in front of it"),
    # The full stop has to be a full stop and not an ARGUMENT. A bare `.` is a
    # path, and this plan's own prose quotes `git fetch . b:p`, which the loose
    # form convicted -- the only false positive the whole corpus produced. So the
    # period is only read as ending a sentence when a sentence ends after it:
    # the string does, or the next word starts one.
    (re.compile(r"[ \t]\.(?=\Z|\s+[A-Z(\[])"),
     "whitespace before a full stop"),
    (re.compile(r"\A[ \t]+"),
     "whitespace before the first word"),
    (re.compile(r"[ \t]+\Z"),
     "whitespace after the last word"),
)


def shell_eaten_gap(text):
    """(what it looks like, the window around it, and the match's start/end
    OFFSETS WITHIN THAT WINDOW), or None if the brief reads whole.

    THE FIRST GAP AND THEN IT STOPS. A brief with two holes needs the same repair
    as a brief with one, and printing a list of them invites the reader to grade a
    severity that does not exist -- every one of them is a deleted clause.

    THE OFFSETS ARE WHAT LET A CALLER POINT AT THE MATCH rather than merely quote
    the window around it: this function tests the whitespace-adjacency SHAPES in
    `_GAP_SHAPES` and no backtick at all, so the window alone answered "something
    in here looks wrong" and left a reader to find which characters that was --
    across a run of spaces or a code snippet quoted into prose, that guess is not
    free. `_marked_excerpt` is what turns the offsets into a caret under the
    exact span.
    """
    if not isinstance(text, str) or not text:
        return None
    for pattern, what in _GAP_SHAPES:
        found = pattern.search(text)
        if found:
            start = max(0, found.start() - 30)
            return what, text[start:found.end() + 30], \
                found.start() - start, found.end() - start
    return None


# THE WINDOW, POINTED AT RATHER THAN MERELY QUOTED. `%r` alone shows the window's
# whitespace (which is the evidence) but not WHICH characters in it matched, and a
# window with more than one run of spaces leaves the reader to guess. Escaping is
# done a character at a time rather than by slicing `repr()`'s output: `repr` picks
# its escaping for the string AS A WHOLE (which quote character it wraps with), so
# an offset computed against the raw text can drift from an offset into that
# string by however many characters an earlier escape added. One loop building
# both the shown text and the caret line from the SAME per-character lengths keeps
# the two in lockstep by construction, which slicing a second computation could not
# promise.
_VISIBLE_ESCAPES = {"\t": "\\t", "\n": "\\n", "\r": "\\r"}

SEEN_PREFIX = "  Seen at: "


def _marked_excerpt(excerpt, rel_start, rel_end):
    """(the `Seen at:` line, the caret line beneath it) for a window
    `shell_eaten_gap` returned, `rel_start`/`rel_end` being the match's own
    offsets into `excerpt`.

    ORDINARY CHARACTERS, SPACES INCLUDED, ARE LEFT ALONE -- they already read as
    themselves in a terminal, and substituting a glyph for one would make the
    excerpt harder to compare against the operator's own text than the thing it
    is meant to clarify. Only the whitespace shapes in `_VISIBLE_ESCAPES` (a
    tab, a newline, a carriage return) are made visible, because a caret alone
    could not disambiguate any of those from a plain space.
    """
    shown, marks = [], []
    for i, ch in enumerate(excerpt):
        disp = _VISIBLE_ESCAPES.get(ch, ch)
        shown.append(disp)
        marks.append(("^" if rel_start <= i < rel_end else " ") * len(disp))
    seen_line = SEEN_PREFIX + "'" + "".join(shown) + "'"
    mark_line = (" " * len(SEEN_PREFIX)) + " " + "".join(marks)
    return seen_line, mark_line


# EVERY FLAG WHOSE VALUE IS THE OPERATOR'S OWN PROSE. The stdin-and-gap check above
# started with `--description` alone and widened to cover the whole class, which is what this table is. `--reason` is the
# sharpest of the rest: it is a VERBATIM field precisely so nobody would
# paraphrase it, so a clause a shell deleted out of one is silent BY DESIGN -- it
# reaches `outcome.descriptive` or a phase `summary`, and a `task.cancel` row in the
# hash-chained journal then attests it. `--outcome` is a phase's `desiredOutcome`,
# which sign-off has to address; `--rename` is a phase title, which
# `_branch.slugify` turns into a branch name.
#
# WHAT IS DELIBERATELY NOT HERE, because the boundary is the half that rots.
# `--gate` carries a COMMAND rather than prose: `make check ; true` trips the gap
# shapes and is exactly right, so checking it would convict correct input.
# `--files`, `--area`, `--skills`, `--blocked-by` and `--depends-on` are comma lists
# of IDENTIFIERS, where an eaten span leaves an empty element `_split_csv` already
# drops. `--model` and `--tests-mode` are enums argparse grades.
#
# MEASURED BEFORE EACH ONE WAS ADDED, over every string of its shape in this
# repository's plan, the shipped example and the starter template -- titles,
# outcomes, summaries, descriptions and cancel reasons alike: the gap shapes fire on
# none of them. A guard that convicts the corpus it ships with is a guard somebody
# routes around inside a day.
#
# `--descriptive` AND `--technical` ARE THE TWO HALVES OF A TASK'S `outcome`,
# spelled with the schema's own field names so neither has to be explained twice.
# They belong here for `--reason`'s reason exactly: `outcome.descriptive` is the
# line every report surface renders (`_report_html.py` reads it first and falls
# back to `technical`), and `outcome.technical` is what a retry brief quotes back
# to the next executor -- a clause a shell ate out of either is a sentence that
# reads whole and is not.
#
# `--intent-basis` and `--text` join for the same reason: the basis of a
# deliberate `not-asked` and a note's text are both the operator's sentence,
# written verbatim into the plan. They are the exception to the measurement
# above - neither field existed before these flags, so there was no corpus of
# either to measure over.
#
# `--issue` and `--resolution` are a review finding's two sentences, which a fix
# executor is handed verbatim, and they break the measurement above rather than
# escaping it: run over the findings this repository's plan already records,
# `shell_eaten_gap` fires on some of them - trailing whitespace a reviewer's
# multi-line return carries, and code quoted up against punctuation. They are in
# the table anyway, because a finding quotes code in backticks more than any other
# field does, and a silently eaten identifier is the worse failure. So the stdin
# route is the ordinary one for a finding's text, not the exception.
#
# `--repro`, `--expected` and `--actual` are a bug report's three sentences,
# which `/audit:bug fix` embeds verbatim in the fix task's description. They
# join for `--issue`'s reason: a report quotes code and output more than it
# quotes anything else, and a clause a shell ate out of one is a repro that
# reads whole and does not reproduce.
#
# `--override-verdict` joins for `--no-evidence-reason`'s reason: it is the
# operator's why for a close over a gate verdict that refuses it, journaled
# verbatim.
PROSE_FLAGS = ("description", "reason", "outcome", "rename", "descriptive",
               "technical", "summary", "review_outcome", "no_evidence_reason",
               "intent_basis", "text", "issue", "resolution", "repro",
               "expected", "actual", "override_verdict")

# THE ONE PLACE `--help` SAYS ANYTHING ABOUT THE STDIN ESCAPE. Before this, none
# of the flags in PROSE_FLAGS carried a `help=` at all -- `--help` printed the
# bare flag name and left the route out of the whole class of refusal
# undiscoverable for a caller who had not yet been refused, or whose text holds
# no backtick to go looking for. Framed on the SHAPE the check reads and not on
# backticks alone, because `_GAP_SHAPES` is whitespace-adjacency and none of
# its entries is a backtick.
_PROSE_HELP = ("free text, written into the manifest verbatim; pass - to read "
              "it off stdin instead of argv, which no shell rewrites -- worth "
              "reaching for whenever the text might trip a whitespace-adjacency "
              "check on argv, backticks or not")

# ...AND THE TITLE, WHICH IS NOT A FLAG AT ALL. The check above closed the
# class for flags and left this, which put the guard on the CORRECTION path and not
# on the path where a title first reaches the manifest: `retarget --rename "$T"`
# refused a run of spaces while `add-phase "$T"` and `add "$T"` wrote the same
# string verbatim. `_branch.slugify` derives the branch name from a phase title,
# which is the argument for checking `--rename` read one door earlier.
#
# PER VERB, because the same positional is not the same field. `args.title` is the
# TITLE for `add` and `add-phase` and the ID for `cancel`, `scope` and `retarget` --
# an id is not prose, and `- ` in an id slot would mean reading an id off stdin,
# which is not a thing. So the door and the check follow the verb, exactly as
# `VERB_FLAGS` does one question over.
#
# IT NEEDS ITS OWN LABEL. `option_dests()` leaves positionals out on purpose --
# there is no way to pass a positional to the wrong verb, so there is
# nothing to refuse -- so a message about this one cannot name a `--flag` that does
# not exist -- `--title` in particular is REFUSED by argparse, and `rn4` pins that.
PROSE_POSITIONAL = {"add": "title", "add-phase": "title", "bug-add": "title"}
_POSITIONAL_LABEL = {"title": "the <title> argument"}


def prose_labels(verb):
    """{dest: what to CALL it} for every prose value `verb` carries.

    The flags name themselves off the parser; the positional cannot, and the
    label is what a refusal has to say instead of inventing a flag.
    """
    labels = option_dests()
    out = dict((dest, labels[dest]) for dest in PROSE_FLAGS if dest in labels)
    positional = PROSE_POSITIONAL.get(verb)
    if positional:
        out[positional] = _POSITIONAL_LABEL[positional]
    return out


def read_brief(value, flag, stream=None):
    """(text, from_stdin, error) -- the value, off stdin when `value` is `-`.

    ONLY THE TRAILING NEWLINES ARE DROPPED, and only those. A heredoc always ends
    in one and nobody means it as part of the brief; a trailing SPACE, by contrast,
    is a character the operator typed, and the operator's words go into
    the manifest unchanged. That restraint is also what makes this route a real
    escape from the check above -- text that comes in this way comes in verbatim,
    so an operator whose brief genuinely holds one of the shapes has somewhere to
    put it.

    `flag` RIDES EVERY MESSAGE. One route now serves every flag in
    `PROSE_FLAGS`, and a refusal naming `--description` to somebody who typed
    `--reason` is a refusal that sends them looking at the wrong argument.
    """
    if value != "-":
        return value, False, None
    src = stream if stream is not None else sys.stdin
    try:
        text = src.read()
    except Exception as exc:                  # a closed or unreadable stdin
        return None, True, ("[audit-task] %s - was given and stdin "
                            "could not be read: %s" % (flag, exc))
    text = text.rstrip("\n")
    if not text.strip():
        return None, True, (
            "[audit-task] %s - was given and stdin held no text, so "
            "there is nothing to write -- and a value silently written "
            "empty is the fault this route exists to fix, one step further on. "
            "Pipe the text in, or use a heredoc:\n"
            "    ... %s - <<'BRIEF'\n"
            "    the text, backticks and all\n"
            "    BRIEF" % (flag, flag))
    return text, True, None


# The three shapes a substituted backtick span leaves on its own, wherever it sat:
# at the start (a leading space), between two words (two spaces in a row), or at
# the end (a trailing space). The other shapes are just as often code quoted into
# prose, which is why only these are named as likely substitution.
_SUBSTITUTION_SHAPES = ("a run of spaces inside a sentence",
                        "whitespace before the first word",
                        "whitespace after the last word")


def brief_gap_refusal(flag, what, excerpt, rel_start, rel_end):
    """The refusal for a prose flag that reached argv with a hole in it.

    THE ROUTE AND THE MARKED SPAN, AND ONE LINE OF CAUSE. It used to carry every
    reason in full and ran to ten lines, so the three lines that are the repair
    sat inside a paragraph a terminal wrapped to most of a screen. What stays is
    what the reader acts on: the heredoc to retype (its word quoted, because an
    unquoted one expands the body the way the double quotes did), the exact span
    that matched, and what that span most likely is.

    IT NAMES WHAT MATCHED, NOT A CAUSE THE CHECK NEVER TESTED FOR. The shapes are
    whitespace adjacency and no backtick, and a nested ternary passed through a
    list-form call with no shell anywhere trips the same one. So substitution is
    named as LIKELY only for the shapes it leaves on its own - a leading, a
    doubled or a trailing space - with a pointer at the shell's own stderr, which says
    `command not found` for every span it ran; for the rest the line says the
    check cannot tell substitution from code quoted into the brief.
    """
    seen_line, mark_line = _marked_excerpt(excerpt, rel_start, rel_end)
    if what in _SUBSTITUTION_SHAPES:
        cause = ("  Likely COMMAND SUBSTITUTION: inside double quotes the shell ran "
                 "a backtick span and left its output (nothing) here - its stderr "
                 "above will say `<word>: command not found`.")
    else:
        cause = ("  The check cannot tell COMMAND SUBSTITUTION of a backtick span "
                 "from code quoted straight into the brief; if the marked span is "
                 "what you meant, stdin writes it verbatim.")
    return (
        "[audit-task] %s carries %s -- refused, nothing written. Pass it on stdin "
        "(quote the word):\n"
        "    ... %s - <<'BRIEF'\n"
        "    the text, backticks and all\n"
        "    BRIEF\n"
        "%s\n"
        "%s\n"
        "%s" % (flag, what, flag, seen_line, mark_line, cause))


def stdin_gap_note(flag, what, excerpt, rel_start, rel_end):
    """The NOTE for prose that arrived on stdin already carrying a gap.

    A NOTE AND NOT A REFUSAL, and that is a decision rather than an omission.
    The stdin route is the door out of a false positive: text arriving this way
    is written exactly as it was typed, whatever shape it holds, because a guard
    with no door is the guard this repository has three fault entries about and
    which was routed around every time.

    BUT SILENCE THERE LEFT ONE MEASURED HOLE. `--description - <<BRIEF` with an
    UNQUOTED heredoc word expands its body exactly as double quotes do, so the
    shell eats the clause BEFORE this reads it -- and the route advertised as
    the repair delivers the damaged text with exit 0. Refusing would close the
    door; saying nothing left the one case where the hole bites indistinguishable
    from a brief somebody meant. So the run continues and the reader is told, at
    the moment the evidence exists, with the two readings side by side.
    """
    seen_line, mark_line = _marked_excerpt(excerpt, rel_start, rel_end)
    return (
        "[audit-task] note: the text on stdin for %s carries %s.\n"
        "%s\n"
        "%s\n"
        "  It is being written VERBATIM, because stdin is the way out of a "
        "false positive and a guard with no door gets routed around -- so if "
        "the marked span is what you meant, nothing here is wrong.\n"
        "  But if you wrote the heredoc word UNQUOTED (`<<BRIEF`), the shell "
        "expanded the body exactly as double quotes would and the clause was "
        "already gone before this read it. Quote it (`<<'BRIEF'`) and run "
        "again." % (flag, what, seen_line, mark_line))


def stdin_contest_refusal(claiming, flags):
    """The refusal for more than one flag claiming `-` in one call.

    STDIN IS ONE STREAM, and more than one flag on this parser can ask for it:
    `add-phase` takes `--description` and `--outcome`, `retarget` takes those two
    and `--rename`. Whichever the code happened to resolve first would get the
    whole stream and the others would get nothing -- one operator's brief written
    into another field, verbatim, with a journal row attesting it.

    NAMING THE COMPETITORS IS THE MESSAGE. The caller has to choose which flag
    the stream belongs to, and they cannot choose between flags nobody listed.
    """
    return (
        "[audit-task] %s each claim stdin with `-`, and stdin is one stream -- "
        "whichever was read first would take the whole of it and the rest would "
        "get nothing. Refused before reading, so nothing was consumed. Pass ONE "
        "of them as `-` and give the others their text on the command line "
        "(quote it), or make two calls."
        % (" and ".join(flags.get(d, d) for d in claiming),))


def _free_text_root(args):
    """The checkout root a prose value is judged against, or None.

    `resolve_basis`, the doors' own answer, asked early: this runs before any
    door has moved a lone positional into `args.manifest`, so for those verbs
    the root is the one `$CLAUDE_PROJECT_DIR` or the cwd names. None leaves the
    home-directory shapes judged and only the checkout-root shape unasked."""
    try:
        return resolve_basis(args)["root"]
    except Exception:
        return None


def resolve_briefs(args, out, stream=None):
    """The exit code the run must stop on, or None to carry on.

    ONE PLACE, AND BEFORE THE LOCK. Every flag in `PROSE_FLAGS` is written
    straight into the manifest by the verb that reads it, so a check living
    inside any one verb is a check the others do not have -- so this validates
    the whole class in one place rather than once per flag. Before the lock
    because a call refused here must not cost a lock, a journal row or a
    rollback.

    ONLY THE FLAGS THIS VERB READS CAN GET HERE. `misplaced_flag_refusal` has
    already run, so a prose flag carrying a value is one the verb will write --
    which is also what makes the stdin contest below exact: the flags competing
    for the stream are the flags that would each have used it.

    WHY THE STDIN ROUTE IS NOT REFUSED. The evidence the check reads is that a
    shell handled the text, and the whole worth of refusing is that the way out
    of a false positive is the route the caller should be using anyway. Refusing
    here too would take that way out away and leave prose that genuinely
    contains one of the shapes no way into the manifest at all. `stdin_gap_note`
    is what stops that being silence.

    A MACHINE PATH IS REFUSED HERE TOO, by `_journal_io.check_free_text`, and on
    both routes: the text lands verbatim in a committed manifest and its journal
    row, so the one door every prose flag passes is where it is asked, before
    the lock, the write or the row. A finding batch read off a file never passes
    this door, so `_finding_problems` asks the same check of its text.

    An EMPTY value stays legal, on the same reasoning read the other way: a task
    with no description shows as having none, in the manifest and on every
    surface that renders it, so it is not the silent loss this is about. What is
    refused is prose that still READS complete and is not.
    """
    flags = prose_labels(args.command)
    args.stdin_notes = []
    carried = [dest for dest in flags
               if isinstance(getattr(args, dest, None), str)
               and getattr(args, dest)]
    claiming = [dest for dest in carried if getattr(args, dest) == "-"]
    if len(claiming) > 1:
        # BEFORE THE READ, not after: a contest resolved by reading would have
        # already drained the stream, so a caller who fixed the call and piped
        # the same heredoc again would be piping into a closed door.
        out(stdin_contest_refusal(claiming, flags))
        return E_USAGE
    root = _free_text_root(args) if carried else None
    for dest in carried:
        flag = flags[dest]
        text, from_stdin, error = read_brief(getattr(args, dest), flag, stream)
        if error:
            out(error)
            return E_USAGE
        setattr(args, dest, text)
        # AFTER THE READ, so the stdin route is judged too: unlike a shell gap,
        # a machine path is no false positive stdin is the way out of - the text
        # arrives verbatim either way, and verbatim is what would be committed.
        machine = _journal_io.check_free_text(root, flag, text)
        if machine:
            out("[audit-task] " + machine)
            return E_USAGE
        gap = shell_eaten_gap(text)
        if not gap:
            continue
        if from_stdin:
            # COLLECTED, NOT PRINTED -- an earlier version printed here directly:
            # this runs BEFORE dispatch and wrote three human lines to the same
            # stream the verb then writes its JSON to, so `--json` came back as
            # prose followed by an object and `json.load` raised on line 1. Every
            # other advisory in these verbs is DATA in JSON mode -
            # `filesNotOnDisk`, `testsAddNamingNoFile` - and this is now too.
            # The human branch prints it below, once, in the same order.
            args.stdin_notes.append(stdin_gap_note(flag, *gap))
            continue
        out(brief_gap_refusal(flag, *gap))
        return E_USAGE
    if not args.as_json:
        for note in args.stdin_notes:
            out(note)
    return None


# A COMMAND OR A TEST NAME IS STORED VERBATIM TOO, so it passes the same
# machine-path door as prose. Not on `PROSE_FLAGS`: none of these reads stdin
# or meets the shell-gap check, and each is a list a repeated flag fills.
_VERBATIM_LIST_FLAGS = (("gate", "--gate"), ("gate_set", "--gate-set"),
                        ("gate_add", "--gate-add"),
                        ("verified_by", "--verified-by"))
# ...and the gate flags write a field something EXECUTES, which the plan's save
# keeps byte for byte (`_manifest_io.executed_positions`) rather than rewrite
# into a command that no longer runs. So their refusal names the field a verb
# writes and offers a spelling that runs - a placeholder would not.
_GATE_DESTS = ("gate", "gate_set", "gate_add")
_GATE_FIELD = {"add": "tests.gate", "scope": "tests.gate",
               "add-phase": "testGate", "retarget": "testGate",
               "seed": "testGate and tests.gate"}


def resolve_verbatim_values(args, out):
    """The exit code the run must stop on, or None to carry on.

    Before the lock, like `resolve_briefs`: a gate command or a test name
    holding a machine path lands in the committed plan and its journal row as
    typed, so it is refused before anything is written - a gate by
    `_machine_paths.executed_value_refusal`, naming the field it would run
    from, and a test name by `_journal_io.check_free_text`.
    `misplaced_flag_refusal` has already run, so every value here is one the
    verb would write."""
    carried = [(dest, flag, value) for dest, flag in _VERBATIM_LIST_FLAGS
               for value in (getattr(args, dest, None) or [])
               if isinstance(value, str) and value]
    if not carried:
        return None
    root = _free_text_root(args)
    for dest, flag, value in carried:
        if dest in _GATE_DESTS:
            machine = _machine_paths.executed_value_refusal(
                root, "%s (%s)" % (_GATE_FIELD.get(args.command, "the gate"),
                                   flag), value)
        else:
            machine = _journal_io.check_free_text(root, flag, value)
        if machine:
            out("[audit-task] " + machine)
            return E_USAGE
    return None


def stdin_notes_key(args):
    """`{"stdinNotes": [...]}` for a verb's `--json` block, or `{}`.

    ONE DEFINITION, EVERY JSON BRANCH, spelled the way `result.update(jres)`
    beside it already is. An advisory a human is told and a machine is not is an
    advisory two consumers disagree about, and the key is absent rather than
    empty when there is nothing to say - which is what lets a reader tell "no
    note" from "this release does not have them".
    """
    notes = list(getattr(args, "stdin_notes", None) or [])
    return {"stdinNotes": notes} if notes else {}


# --- the refusals and report lines more than one verb spends ------------------
# Not a "helpers" pile: each of these exists because TWO call sites would
# otherwise spell one fact, and the file already carries a note about what that
# costs (`_journal_row`: two verbs, two drifted copies, neither visible from the
# row that was written).
def _gate_contradiction(args):
    """The refusal line for `--gate` with `--gate-clear`, or None.

    ONE SENTENCE, THREE VERBS. `add`, `scope` and `seed` all take both flags
    off the same global parser and the rule is one rule about one field: two
    answers to one question, and guessing which the caller meant is how a task
    ends up gated on a command nobody asked for. `scope` and `retarget` each
    carried their own copy of the sentence; `add` needed a third when it
    learned to read the flag, and three copies of a refusal is how one of them
    eventually stops matching the other two.

    RETARGET ASKS THE WIDER VERSION, `_retarget_gate_contradiction`, NOT THIS
    ONE -- `gate_set` and `gate_drop` are declared on the shared parser but
    live in `VERB_FLAGS["retarget"]` alone, and `vf6` (the call-graph closure
    the manifest test suite derives `VERB_FLAGS` against) would read a call to
    a FOUR-flag version here as every verb reaching all four fields, which
    none but `retarget` actually may. Two functions, not one parametrized by a
    caller nobody passes a different value from, is what keeps `add`, `scope`
    and `seed`'s derived flag sets equal to their declared ones.

    Every caller asks it in the SAME POSITION -- under the lock, after the target
    has been resolved and before anything is mutated -- so the order a caller
    meets its refusals in does not depend on which verb it typed.
    """
    if args.gate and args.gate_clear:
        return ("[audit-task] --gate and --gate-clear say opposite things about "
                "the same field -- pass one")
    return None


def _retarget_gate_contradiction(args):
    """The refusal line for two of `--gate` / `--gate-clear` / `--gate-set` /
    `--gate-drop` together, or None -- `retarget`'s own superset of
    `_gate_contradiction`, for the reason that function's docstring gives.
    """
    present = [flag for flag, given in (
        ("--gate", bool(args.gate)),
        ("--gate-clear", bool(args.gate_clear)),
        ("--gate-set", args.gate_set is not None),
        ("--gate-drop", bool(args.gate_drop)),
    ) if given]
    if len(present) > 1:
        return ("[audit-task] %s say opposite things about the same field -- "
                "pass one" % " and ".join(present))
    return None


# The `tests.mode` words that promise a case the task itself writes: every mode
# but the one whose whole grading is the gate it is handed.
_OWES_CASE_MODES = tuple(m for m in _vocab.TESTS_MODE if m != "gate-only")


def _owed_case_gate_refusal(tid, phase, task, remedy, at_close=False):
    """The refusal line for a task whose mode owes a case of its own and whose
    gate - the one that would actually run it - is empty, or None.

    ASKED OF THE RESOLVED GATE, NOT OF THE STORED BASIS. `_manifest_io.gate_entries`
    is the one answer to "which gate measures this task", and it reaches an
    empty answer by two routes: the task's own gate cleared on purpose
    (`gateBasis: cleared`), which is never replaced with the phase's, and a task
    declaring no gate of its own (absent, `[]` or all-blank) whose phase's
    `testGate` is empty - itself a designed, validator-accepted state. Either way
    a tdd or regression task closes with its own case never run: `run-test-gate`
    answers `empty-gate`, `commit-task-work` commits bound to no verdict, and the
    close would rest on its commit alone. A predicate keyed on the basis saw the
    first route only.

    REFUSED, NOT FILLED IN. Writing a gate in its place would answer a request
    for no gate with a gate nobody named, and only the caller knows which field
    is wrong - the gate, or the mode - so the line names both answers, and on
    the phase route the phase's gate as a third.

    ASKED OF THE STATE A WRITE LEAVES, NOT OF THE FLAG: `--gate-clear` on a tdd
    task, `--tests-mode tdd` over a gate already cleared, and `add` doing both
    at once all end in the same `tests` block. `remedy` is the caller's spelling
    of what to do next, since a task not yet started and one already closing are
    mended with different calls.

    THE PHASE ROUTE IS REFUSED AT THE CLOSE ALONE (`at_close`). A write answers
    for the task's own block; the phase's gate is the phase's, set and cleared
    by `/audit:phase retarget` at any time, and a task minted under an empty
    phase gate is the designed state `add` already announces. The close is
    where the gate that runs the task stops being able to change, so `done`
    asks both routes - including the one a later phase-gate clear opens over a
    task the writes let through.
    """
    tests = task.get("tests") if isinstance(task, dict) else None
    mode = tests.get("mode") if isinstance(tests, dict) else None
    if mode not in _OWES_CASE_MODES:
        return None
    entries, source = _mio.gate_entries(phase, task)
    if entries or (source == "phase" and not at_close):
        return None
    if source == "task":
        why = "its gate is cleared (tests.gateBasis `cleared`)"
    else:
        pid = (phase.get("id") if isinstance(phase, dict) else None) or "<phaseId>"
        why = ("it declares no gate of its own and falls back to phase %s's "
               "testGate, which is empty" % (pid,))
        remedy = ("%s Or give the phase a gate that runs it (/audit:phase "
                  "retarget %s --gate <command>)." % (remedy, pid))
    return ("[audit-task] REFUSED: %s is tests.mode %s, which owes a case the "
            "task writes, and %s: nothing would ever run that case, and the "
            "task would close as if an empty gate had been chosen for it. %s "
            "Nothing written." % (tid, mode, why, remedy))


def _proposed_case(project, files, title):
    """`(argument, why)` - the complete `--tests-add` value a red-first task
    could be confirmed with, or `(None, why)` when no single suite can be named.

    THE SUITE IS READ OFF WHAT THE TASK DECLARES, never guessed: the one test
    file among `files` when there is exactly one, else the one suite
    `_suites_for` maps from the declared sources. Several test files, several
    suites, or a source no suite tests give no suite, and `why` says which -
    the unmapped reason `_suites_for` returns, or the suites it found. The case
    sentence is the task's title. A proposal is only printed; nothing is
    written until the caller passes it."""
    paths = [_vocab._strip_line_suffix(f) for f in files or ()]
    tests = [p for p in paths if _fr.is_test_path(p)
             and p.lower().endswith(_fr._SOURCE_EXTENSIONS)
             and not _fr.is_test_support_path(p)]
    sources = [p for p in paths if not _fr.is_test_path(p)]
    suite, why = None, None
    if len(tests) == 1:
        suite = tests[0]
    else:
        suites, unmapped = _suites_for(project, sources) if sources else ({}, [])
        found = sorted(set(s for s, _basis in suites.values()))
        if len(found) == 1:
            suite = found[0]
        elif len(found) > 1:
            why = "its sources map to several suites (%s)" % (
                _output.some_of(found),)
        elif unmapped:
            why = "; ".join("no suite for %s: %s" % pair for pair in unmapped)
        elif len(tests) > 1:
            why = "it declares several test files (%s)" % (
                _output.some_of(sorted(tests)),)
        else:
            why = "it declares no source and no test file"
    if suite is None:
        return None, why
    case = " ".join(str(title or "").split()) or "<case>"
    for char in ("\\", '"', "$", "`"):
        case = case.replace(char, "\\" + char)
    return '"%s: %s"' % (suite, case), None


def _unnamed_case_refusal(tid, task, basis, project=None):
    """The refusal line for a task whose resulting `tests` expect a red first
    and whose `tests.add` names no case, or None.

    ASKED OF THE RESULTING BLOCK, via `_expects_red_first`, so a fix task
    (`--fixes`), which is born tdd with nothing it can place, is never asked
    for a case it cannot have, and `--tests-mode regression|gate-only` is the
    way out the line names. A red-first expectation with no case is an
    instruction to prove a red with nothing to prove it by: the validator
    only warns, and an executor handed the task finds out at its submit.

    `basis` says where the mode came from, because the default is read off the
    title (`_change_kind_discipline`) and a caller who never typed `tdd` is
    owed the word that chose it.

    WITH A `project` THE LINE CARRIES A PROPOSAL (`_proposed_case`): the whole
    `--tests-add` argument, or the reason none can be offered. The caller
    confirms it by passing it; the refusal itself still writes nothing."""
    tests = task.get("tests") if isinstance(task, dict) else None
    if not isinstance(tests, dict) or not tests.get("expectRedFirst") \
            or tests.get("add"):
        return None
    proposal = ""
    if project is not None:
        argument, why = _proposed_case(project, task.get("files"),
                                       task.get("title"))
        proposal = (
            " Proposed, for you to confirm by passing it: --tests-add %s." % (
                argument,) if argument else
            " No suite is proposed: %s." % (why,))
    return ("[audit-task] REFUSED: %s is tests.mode %s (%s), which expects a "
            "red first, and tests.add names no case to prove it by -- a "
            "red-first task with nothing that can go red. Pass --tests-add "
            "\"<file>: <case>\" to name the case, or --tests-mode "
            "regression|gate-only if no new test is owed.%s Nothing written."
            % (tid, tests.get("mode"), basis, proposal))


def _mode_basis(typed, settled, title, description):
    """The clause saying where an `add`'s `tests.mode` came from, for the
    refusal that names it: the caller's own flag, a default read off the title,
    or the one a bug / an inline suite settled before the title was asked.
    `typed` is `--tests-mode` as the caller passed it, `settled` the mode once
    those stronger signals had run (None when the title is still to decide)."""
    if typed is not None:
        return "given with --tests-mode"
    if settled is None:
        return "derived, not typed: " + _change_kind_discipline(
            title, description)[1]
    return ("derived, not typed: settled from the task's --bug or inline "
            "suite, which name no case of their own")


# What a task not yet closing does about it: either field may be the wrong one.
_OWED_CASE_WRITE_REMEDY = ("Pass --gate <a command that runs its case> (with "
                           "--replace when it leaves out an entry the gate "
                           "holds), or --tests-mode gate-only if it owes no "
                           "case of its own.")

# What a STARTED task does about it: only the gate. `tests.mode` is what an
# attempt was graded under, so `scope` refuses to move it once a task has
# started (`_narrowings`), while `tests.gate` is `_FORWARD_ONLY`; a remedy naming
# the mode would be a refusal's own directions into another refusal.
_OWED_CASE_STARTED_REMEDY = ("Pass --gate <a command that runs its case> (with "
                             "--replace when it leaves out an entry the gate "
                             "holds).")


# --- what a gate entry may be, asked where it is written -----------------------
def _reads_as_plan(path):
    """Whether `path` is an existing file the manifest loader reads as a plan:
    a JSON object holding a `phases` list. A JSON file that is not one (a
    config, a package manifest) is an ordinary file and stays a legal word."""
    if not isinstance(path, str) or not path.strip() or not os.path.isfile(path):
        return False
    try:
        loaded = _mio.load_manifest(path)
    except Exception:
        return False
    return isinstance(loaded, dict) and isinstance(loaded.get("phases"), list)


def _names_plan_file(entry, project):
    """Whether the WHOLE gate entry is the path of a plan, as typed from the
    working directory or from the project root the gate runs from. An entry
    that merely passes the manifest to a command (`validate-manifest.py
    docs/audit/audit-plan.json`) is a command and is not this."""
    word = entry.strip() if isinstance(entry, str) else ""
    if not word or len(word.split()) != 1:
        return False
    return _reads_as_plan(word) or (
        not os.path.isabs(word) and _reads_as_plan(os.path.join(project, word)))


def _recorded_spelling(assembled):
    """The spelling the plan records for a gate entry naming several paths, or
    None. Read through `_gate_derive.resolve_shape` -- the one reader the task
    gate derivation uses -- with no phase, so only the recorded spelling can
    answer and a sibling's entry never does."""
    meta = (assembled or {}).get("meta") if isinstance(assembled, dict) else None
    meta = meta if isinstance(meta, dict) else {}
    gate = meta.get("phaseGate")
    shape, source, _lines = _gate_derive.resolve_shape(
        {}, meta.get("buildCommands"),
        gate.get("derived") if isinstance(gate, dict) else None)
    return shape[0] if source == _gate_derive.SPELLING_SOURCE else None


def _gate_write_refusal(entries, assembled, project, where, shape=True):
    """The refusal line for the first gate entry about to be WRITTEN that is
    not an entry a gate can run, or None.

    ASKED OF THE ENTRIES THE VERB IS ABOUT TO WRITE, never of a gate it merely
    keeps: `--gate-drop` leaves old entries standing, and refusing a call for
    what an earlier one wrote would make the cure unreachable. Two questions:
    an entry that is the plan's own path (`--gate-set a b <manifest>` read the
    manifest as a third word before the flag learned to leave it alone), and,
    when `shape` is set, `_manifest_phases.gate_entry_shape_problem`. `retarget`
    asks the first alone -- a phase's `testGate` was never held to the second.

    The remedy names `meta.phaseGate.derived.spelling` only when the plan
    records one: pointing at a field that is not there is a second fault.
    """
    build = ((assembled or {}).get("meta") or {}).get("buildCommands") \
        if isinstance(assembled, dict) else None
    build = build if isinstance(build, dict) else {}
    for entry in entries or ():
        if not isinstance(entry, str) or entry in build:
            continue
        if _names_plan_file(entry, project):
            return ("[audit-task] %s entry %r is the path of a plan, not a "
                    "command -- refused, nothing written. A manifest goes "
                    "BEFORE the flag (`scope <id> <manifest> --gate-set a b`); "
                    "`--gate-set` takes every word after it." % (where, entry))
        problem = _phases.gate_entry_shape_problem(entry, build) if shape \
            else None
        if problem:
            spelling = _recorded_spelling(assembled)
            return ("[audit-task] %s entry %r %s -- refused, nothing written. "
                    "%s" % (where, entry, problem,
                            ("This plan records the spelling that names "
                             "several suites in meta.phaseGate.derived."
                             "spelling (%s): write the entry in it, or leave "
                             "--gate off and list the suites in --tests-add."
                             % (spelling,)) if spelling else
                            "Write one entry that names every suite behind its "
                            "runner, or one entry per suite."))
    return None


def _gate_runs_refusal(entries, assembled, project, where):
    """The refusal line for the first gate entry about to be written that does
    not run what it names, or None - declared or derived alike.

    Two shapes, each red before any work (`_manifest_phases.
    gate_entry_shape_problem` handed the sweep's roots): a sweep entry handed a
    path the sweep does not run (a `.mjs` suite, a stylesheet), which it
    refuses with exit 2; and a suite file of the sweep run as a program
    without `--selftest`, which exits 2 on its usage line. The roots are the
    project's own sweep's (`_gate_derive.sweep_roots`), so a project with no
    sweep is asked neither. Kept apart from `_gate_write_refusal`, which every
    gate writer shares, and called by `add`, the bulk add and `scope` -
    the verbs that write a task's gate."""
    roots = _gate_derive.sweep_roots(project or ".")
    if not roots:
        return None
    build = ((assembled or {}).get("meta") or {}).get("buildCommands") \
        if isinstance(assembled, dict) else None
    build = build if isinstance(build, dict) else {}
    for entry in entries or ():
        problem = _phases.gate_entry_shape_problem(entry, build, roots)
        if problem:
            return ("[audit-task] %s entry %r %s -- refused, nothing written."
                    % (where, entry, problem))
    return None


def _files_gate_refusal(task, phase, assembled):
    """The refusal line for a task whose `files`-derived gate hands its slot a
    declared file the slot does not take, or None.

    A gate pointed at `files` goes to a test runner, and a workflow, document or
    config file given to one - or a source file given to a slot that takes
    suites alone - runs nothing and fails every attempt (a fix task over a
    finding naming `.github/workflows/ci.yml` carried exactly that, and an
    ordinary task naming two documents was red before any work). The
    derivation hands its slot only the paths `_manifest_phases.slot_takes`
    admits (`_ordinary_task_gate`); this asks the same question of what it
    wrote, so a derivation that stops filtering is refused by the path's name
    instead of landing as a gate red on every run.

    WHY NOTHING CAUGHT IT BEFORE: `gate_entry_shape_problem` read only the
    shapes that run a suite twice (handed the sweep's roots it now reads a
    sweep given a path it does not run as well - `_gate_runs_refusal` - but a
    runner other than the sweep it cannot judge), and the `files` arm handed
    every path to the sibling's spelling unread - the gate was well-formed and
    wrong. A gate a
    task declares is its own (`--gate` writes basis `declared`), so only a
    derived one is asked.

    BY POSITION AND BY COMMAND, WHATEVER THE SPELLING
    (`_gate_derive.untaken_slot_paths`): a path an always entry, an option's
    argument or the spelling's own words name is exempt where they name it,
    and the same path written into a slot is named; each command of the gate
    is judged by its own mode, so a slot that relates sources to their tests
    still has a document in it named, and a suite-taking command beside it
    has a source in it named."""
    tests = task.get("tests") if isinstance(task.get("tests"), dict) else {}
    if tests.get("gateBasis") != "files":
        return None
    _wide, meta, build, shape, owner = _task_gate_setup(phase, assembled)
    bad = _gate_derive.untaken_slot_paths(tests.get("gate"), task.get("files"),
                                          shape, owner, build,
                                          _always_entries(meta))
    if not bad:
        return None
    return ("[audit-task] tests.gate was derived from this task's files and "
            "hands its runner %s, which %s no path the command's slot in %s "
            "takes (a suite always; a source only where that command relates "
            "sources to their tests, in its runner's language; a document, "
            "workflow, config or fixture file never) -- "
            "refused, nothing "
            "written. A runner given a file that is not a test runs nothing "
            "of this task's. Name the suite that tests it (`--tests-add "
            "\"<path>: <what it asserts>\"`, or `--files` with the suite among "
            "them), or the gate itself with `--gate`."
            % (", ".join(bad), "is" if len(bad) == 1 else "are",
               _spelled_in(owner)))


def _manifest_beside_gate_set(args):
    """Move a manifest the parser could not see out of `--gate-set`, in place.

    `--gate-set` is `nargs="*"`, so it takes every word after it: in
    `scope <id> --gate-set a b <manifest>` the manifest arrives as a third
    gate entry and the positional slot stays empty. When no manifest positional
    was given and the LAST value names a file the loader reads as a plan, that
    value is the manifest. And `scope <manifest> <id>` reaches `title` and
    `manifest` swapped, which the same test straightens: a task or phase id is
    never a plan file, so a plan in the first slot is the manifest. `scope` and
    `retarget` share the flag and both come here.
    `scope --phase <phase> <manifest>` takes no task id, so a plan in the one
    positional slot is the manifest there too.
    """
    if args.command not in ("scope", "retarget"):
        return
    if args.title and args.manifest and _reads_as_plan(args.title) \
            and not _reads_as_plan(args.manifest):
        args.title, args.manifest = args.manifest, args.title
    if (args.command == "scope" and getattr(args, "phase", None)
            and args.manifest is None and _reads_as_plan(args.title or "")):
        # `scope --phase <phase> <manifest>`: the one positional is the plan, and
        # `scope --phase` takes no task id for it to be. Read here, with the
        # other argument straightening, so the door holds no plan read before
        # its lock.
        args.manifest, args.title = args.title, ""
    values = args.gate_set
    if args.manifest is None and values and _reads_as_plan(values[-1]):
        args.manifest = values[-1]
        args.gate_set = list(values[:-1])


def _model_floor(risk):
    """The model `add` derives for a task at `risk` when the caller names none.

    ONE HOME for the escalation rule (`commands/task.md`: sonnet is the floor for
    all fix work, `risk: high` escalates to opus unless the caller chose). It is
    a function rather than an inline conditional because `scope --risk` has to be
    able to SAY that it did not re-apply it, and two spellings of "high means
    opus" would be two answers about what a rescoped task runs on.
    """
    return "opus" if risk == "high" else "sonnet"


def _unchanged(args, out, ident):
    """The no-op answer of a correcting verb: exit 0, nothing written - one JSON
    object under `--json`, because a caller parsing stdout must never meet prose
    on a path that succeeded."""
    if args.as_json:
        result = {"ok": True, "changed": False, "id": ident, "written": []}
        result.update(project_basis_key(args))
        out(json.dumps(result, indent=2, sort_keys=True))
    else:
        out("[audit-task] %s already reads that way -- nothing written" % (ident,))
    return 0


# The lead of the line `_gate_directory_notes` writes. A constant because the
# short output keeps a line by its lead (`TASK_WARNING_LEADS`).
GATE_DIRECTORY_LEAD = "WARNING: gate entry "


def _gate_directory_notes(project, entries, meta):
    """A WARNING line for each gate entry that is a DIRECTORY rather than a command.

    One token, no `meta.buildCommands` key (`key` or `key:project`), and a
    directory under the project: an entry like that names no command, so the
    gate either fails to run or runs whatever the shell makes of a path. A
    command that merely MENTIONS a directory (`pytest tests/`) is several tokens
    and is left alone. Warned, never refused - the entry is legal JSON and the
    caller may be about to create a script of that name.
    """
    build = (meta or {}).get("buildCommands") if isinstance(meta, dict) else None
    notes = []
    for entry in entries or []:
        token = entry.strip() if isinstance(entry, str) else ""
        if not token or len(token.split()) != 1:
            continue
        if isinstance(build, dict) and (token in build
                                        or token.split(":", 1)[0] in build):
            continue
        if os.path.isdir(os.path.join(project, token)):
            notes.append("%s%r is a directory in the project tree, not a "
                         "command or a meta.buildCommands key - it names "
                         "nothing to run" % (GATE_DIRECTORY_LEAD, token))
    return notes


def _empty_task_gate_note(now):
    """What an empty `tests.gate` MEANS, said once for the two verbs that reach it.

    `reference/orchestrator.md` has the executor run `task.tests.gate` and phase
    sign-off run `phase.testGate`, so an emptied task gate is not an ungraded
    task -- and silence over a designed state reads as breakage, which is why
    both verbs say it. The tense is the ONLY difference between the call sites:
    `scope` reports a change and `add` reports the state a creation arrived in.
    The explanation after it is one fact and is not spelled twice.
    """
    return ("  the gate is %sEMPTY: this task runs no gate command of its own, "
            "and the phase's testGate at sign-off is what still grades it"
            % ("now " if now else "",))


def _not_on_disk_note(project, missing):
    """The `files` entries nothing answered for, and WHERE nothing was found.

    It used to name the path alone, once per path. Read from a linked worktree
    whose plan lives in another checkout, that was the only line in the whole
    report that touched on a tree at all -- and it was the one line that could
    have said which tree had been searched and did not.

    THE DIRECTORY RIDES THE SENTENCE, NOT EACH PATH. An advisory that repeats a
    constant per file is the shape an operator learns to skip, which is a fault
    this plan already carries once; the paths are a list on the one line instead.

    AND IT NAMES BOTH READINGS RATHER THAN GUESSING ONE. The line was `(new
    files?)`, which is a question with an implied answer -- and it stood in for
    three different situations at once: a file the task will author, a scope
    resolved against a root that is not the one these paths are relative to, and
    a string that was never a path at all. The third is a refusal now
    (`_files_refusal`), so two are left; the harmless one is the likelier and
    that is exactly why guessing it was wrong, since the operator who needs this
    line is the one in the other case. Both are stated, the legal one first,
    because a declaration ahead of the file is the workflow this note must not
    make anybody doubt.
    """
    if not missing:
        return None
    return ("  note: nothing on disk answers for %s, searched under %s. Either "
            "this task will author them -- declaring a file before it exists is "
            "how a red-first task names its case, and nothing here refuses it -- "
            "or that directory is not the root these paths are relative to, "
            "which is the reading to check when you meant to name files that "
            "already exist." % (", ".join(missing), project))


def _readiness_lines(waiting, tid):
    """The sentences `add` and `scope` both print about whether a task can run now.

    Shared because the `/audit:run <id>` handoff is a spelling a reader COPIES,
    and a second copy of it is the shape this repo's own cautionary tale is about
    (one formatter, three implementations, two of them disagreeing).
    """
    if waiting:
        return ["  waiting on: %s" % ", ".join(waiting)]
    return ["  ready now -- /audit:run %s" % tid]


# The warnings a verb raises about the gate and the files of the task it wrote.
# Each names a gate entry rather than the task's id, so the short output
# (`_decided_lines`) keeps them by lead: read by the id alone, every one of them
# was dropped without `--verbose`, and an operator never saw one.
TASK_WARNING_LEADS = (GATE_DIRECTORY_LEAD,)


# --- widening a scope that has already governed something ----------------------
# `scope` used to refuse every task that was not pending-and-never-attempted, and
# `reference/orchestrator.md` prescribes `/audit:task scope` for the one case that
# description excludes: the plan gate refuses a file a RUNNING task needs, the
# task is `in_progress` with an attempt on it, and widening `task.files` is the
# documented remedy. So the documented remedy was unreachable in exactly its own
# scenario, and the only escape was the hand edit `commands/task.md` forbids --
# measured live, three times in one phase.
#
# THE OLD REFUSAL WAS NOT WRONG, IT WAS TOO WIDE, and the vocabulary below is what
# narrows it to the changes its reason actually covers.
#
# `waivers` is the set of readers a task has answered with a reason rather than a
# declaration (`--waive`, kept as dated notes): it is append-only like the notes
# that hold it, and a waiver added mid-run releases nothing. `readers` (the files a
# `+` declared to answer a reading) and `removes` (the deletes and renames
# `--introduces` named) are dated notes of the same kind and grow the same way.
_WIDENABLE = ("files", "tests.add", "waivers", "readers", "removes")

# ...AND `tests.gate` IS NOT ONE OF THEM, BECAUSE IT IS NOT A SCOPE CLAIM.
# Every field above is graded BACKWARDS against work already recorded, which is
# why only growth is safe there. `tests.gate` is read FORWARDS and nowhere else:
# `run-test-gate` builds the NEXT run's steps from it, and nothing already
# written is re-read through it -- `_evidence_io.row_for` puts the commands a run
# ACTUALLY executed on its row, and `_evidence_io.pointer_for` caches identity,
# verdict and time. So a gate that moves in either direction, `--gate-clear`
# included, leaves every recorded row and every cached verdict saying exactly
# what it said before. The hand edit this verb exists to replace was measured
# live on this very field: a Python one-liner into a phase shard, three separate
# times, because the verb refused.
#
# NOT NARROWED TO "A STARTED TASK WITH NO RECORDED GREEN RUN", and that narrower
# spelling is refused rather than missed. A task holding a green pointer over a
# gate too wide to be worth re-running is the case that costs the most -- the
# next attempt pays for the wide gate, and the green pointer is the reason nobody
# re-scopes it -- so a permission stopping at the green row would refuse exactly
# the calls it exists for. A recorded green run is evidence about a measurement
# that HAPPENED; it says nothing about the one that comes next.
#
# `tests.gateBasis` RIDES THE SAME PERMISSION because it is the same event seen
# from one side: it records that a caller NAMED these commands, and it is written
# by the one branch that writes the gate. A row saying the gate now has an author
# cannot re-judge a commit for the reason the paragraph above gives about the gate
# itself, and leaving it out of this tuple would make the guard refuse exactly the
# call the permission was written for.
_FORWARD_ONLY = ("tests.gate", "tests.gateBasis")


def _gate_rows(changes):
    """The rows in `changes` that move a forward-only field."""
    return [row for row in changes if row["field"] in _FORWARD_ONLY]


def _grown_rows(changes):
    """The rows in `changes` that are NOT forward-only.

    THE COMPLEMENT, not a second list of names. Read as `_WIDENABLE` membership
    this would silently drop any field a future entry lets through, and the two
    callers -- the report's `WIDENED` line and the journal's widening row -- would
    then announce a set smaller than the one the guard accepted. Every row
    reaching either caller has already passed `_narrowings`, so what is left here
    is by construction a widening.
    """
    return [row for row in changes if row["field"] not in _FORWARD_ONLY]


def _started(task):
    """True when this task's scope has already governed something.

    TWO SIGNALS, EITHER ONE ENOUGH, and they are genuinely independent rather
    than one fact spelled twice. The orchestrator sets `in_progress` and
    increments `attempts` in the same step, but a task that ran, failed and was
    put back to `pending` carries the count with no status left to show for it,
    and a task moved to `blocked` before its first spawn carries
    the status with no count. Reading only the status is how the guard here was
    written the first time, missing the count-only case; it now reads both
    signals to catch it.
    """
    if not isinstance(task, dict):
        return False
    return (task.get("status") != "pending"
            or (_mio.recorded_attempt(task) or 0) > 0)


def _attempt_phrase(task):
    """`during attempt N, while the task is <status>` -- or what is true instead.

    `_mio.recorded_attempt` has THREE answers and this keeps all three, because
    this line's whole job is to DATE a change and a date is the last place to
    invent a figure: a number is named, a recorded zero says the widening landed
    before any attempt was written down, and a task whose `attempts` is missing
    or not an integer gets a sentence about the gap. The alternative -- defaulting
    to 1, which is how that field has been misread here before -- would put a
    claim with no basis on the row a reader consults to find out when the scope
    grew.
    """
    status = (task or {}).get("status")
    attempt = _mio.recorded_attempt(task)
    if attempt is None:
        return ("while the task is %s, which records no attempt count -- so this "
                "cannot be dated to one" % (status,))
    if not attempt:
        return ("while the task is %s, before any attempt was recorded"
                % (status,))
    return "during attempt %s, while the task is %s" % (attempt, status)


def _narrowings(changes, project=None, git_root=None):
    """The rows in `changes` that are NOT a widening, each as a printable clause.

    APPEND-ONLY IS THE EXACT OPERATION THAT CANNOT RE-JUDGE A PAST COMMIT, and
    that is a property of a check rather than a feeling about safety.
    `_invariants.commit_scope` grades a task's RECORDED commit against the task's
    CURRENT `files`: every path the commit staged has to be in that list today.
    Adding a path can only turn a breach into a pass; removing one can turn a
    commit that was clean when it was made into a breach, which is a verdict
    changed after the fact on work nobody can go back and redo. The plan gate
    reads the same list forward (`hooks/_config.in_progress_task_map`), so a
    widening only ever ALLOWS an edit that was being refused.

    `_FORWARD_ONLY` IS NOT BLOCKED IN EITHER DIRECTION, and it is a different
    permission rather than a wider one. Append-only is safe because a backwards
    grading reads the field; `tests.gate` has no backwards reading at all, so
    there is no direction to protect -- see its own note beside the constant.

    Every other field is refused because none of them has a safe direction:
    `risk` and `tests.mode` REPLACE a value the attempt ran under, `description`
    rewrites the question the outcome answered, and a ref list that GROWS blocks
    a task that has already started -- growth is not harmless there, which is why
    "append-only" is a rule about two named fields and not about the word.
    `tests.mode` is the near neighbour to keep apart from `tests.gate`: the mode
    is what an attempt was GRADED under and is quoted back by the review, while
    the gate is only the list of commands the next run shells out to.
    """
    out = []
    for row in changes:
        was, now = row.get("from") or [], row.get("to") or []
        if row["field"] in _FORWARD_ONLY:
            continue
        if row["field"] in _WIDENABLE:
            # A `files` entry replaced by a directory that covers it is a
            # widening: the shared `covers` rule decides, not a second spelling.
            dropped = [item for item in was if item not in now
                       and not (row["field"] == "files"
                                and any(_touts.covers(n, item) for n in now))
                       and not (row["field"] == "files" and project
                                and _never_existed(item, project, git_root))]
            if dropped:
                out.append("`%s` would drop %s"
                           % (row["field"], ", ".join(str(d) for d in dropped)))
        else:
            out.append("`%s` would move from %s to %s"
                       % (row["field"], json.dumps(row.get("from")),
                          json.dumps(row.get("to"))))
    return out


def _rescope_refusal(tid, task, blockers):
    """The refusal for a change `scope` will not make to a task that has moved.

    TWO HEADS, ONE TAIL. The basis differs and this repo's rule is that a claim
    carries the one that makes it true: a task can be `in_progress` with no
    attempt recorded, and a task put back to `pending` can carry several. The
    tail is shared because what is still on offer and what was asked for are one
    fact each, and neither depends on which head printed.

    THE `attempts` SENTENCE IS KEPT VERBATIM, because `commands/task.md`
    quotes it, and it is still true of every change this arm
    refuses -- the outcome describes work judged under the current scope, and
    these changes would make that record describe something else. The LAST
    sentence changed once widening became possible: cancel-and-re-add is no
    longer the only way
    out, so a refusal that still said it was would send an operator to the
    expensive route for a change the verb now takes.

    THAT SENTENCE IS ALSO WHY `tests.gate` NO LONGER ARRIVES HERE. It grades a
    change against a RECORD, and a gate is not in any record: an evidence row
    holds the commands that ran and the pointer holds the run's id, verdict and
    time, so this head would be claiming a harm that cannot happen. The tail is
    written to match -- `_narrowings` drops the field before the blocker list is
    built, so no call reaches this function naming only the gate.
    """
    attempt = _mio.recorded_attempt(task)
    status = (task or {}).get("status")
    if status == "done":
        # A THIRD HEAD FOR THE SETTLED CASE. A done task is not running and may have no attempt
        # recorded, so both heads below say something false about it - one would
        # claim a gate is matching edits nobody is making, the other needs a
        # number this task may not carry. What is true of it is the grading: its
        # commit was measured against the list it holds, and a narrowing would
        # move that judgement after the fact.
        head = ("[audit-task] %s is done -- the commit it recorded was graded "
                "against the files it names, so dropping one now would move a "
                "judgement that has already been made." % (tid,))
    elif attempt:
        head = ("[audit-task] %s has already been attempted (%s) -- its outcome "
                "describes work judged under the current scope, so rescoping it "
                "would make that record describe something else."
                % (tid, attempt))
    else:
        head = ("[audit-task] %s is %s -- it is running against the scope it "
                "has, and the plan gate has been matching its edits to that "
                "list since it started." % (tid, status))
    return ("%s Refused: %s. WIDENING is the one change that cannot re-judge "
            "what already happened, so `files` and `tests.add` may still GAIN "
            "entries here -- pass the list the task holds plus the new ones. "
            "`--gate` and `--gate-clear` are still taken too, whichever way they "
            "move, because a gate is what the NEXT run measures and no record "
            "was graded against it. For anything else, cancel the task and add "
            "the work again."
            % (head, "; ".join(blockers)))


# --- project resolution --------------------------------------------------------
# An ALIAS, not a copy. The body lives in `_output.project_of_manifest`, a
# module every one of those readers can import, so the evidence ledger, the gate's raw log, the report and the
# status read resolve the same root this command writes the journal under: a
# second walk answering "which project owns this manifest" is a second answer,
# and two of them did drift - one sited a `.claude/` beside the manifest and the
# other took it for the project. The name stays here because this file spells
# it unqualified and its suite asks for it by hand.
_project_of_manifest = _output.project_of_manifest


def resolve_basis(args):
    """{"root", "basis", "why"}: which root owns the journal, the lock, the
    config and the file notes -- and the row of `_panel_write.PROJECT_BASES`
    that chose it.

    Keying this off the cwd while the manifest was explicitly named
    wrote the `task.add` journal row into the CWD repo's journal -- the exact
    class audit-usage's resolve_ledger solved ("When a manifest was named,
    search upward from IT"). The order below IS the table's order, top-down,
    and the table carries the clause each row is chosen for, so this function
    holds no sentence of its own to disagree with the one an operator reads.
    """
    if args.project_dir:
        return _panel_write.project_basis(os.path.abspath(args.project_dir),
                                          "--project-dir")
    if args.manifest:
        return _panel_write.project_basis(_project_of_manifest(args.manifest),
                                          "manifest argument")
    env = os.environ.get("CLAUDE_PROJECT_DIR")
    if env:
        return _panel_write.project_basis(os.path.abspath(env),
                                          "$CLAUDE_PROJECT_DIR")
    return _panel_write.project_basis(os.path.abspath(os.getcwd()),
                                      "the working directory")


def _manifest_from_positional(args):
    """For a verb that takes no id: a lone positional IS the manifest.

    CALLED BEFORE `_resolve_project`, never after. The named manifest is one
    of the rows `resolve_basis` chooses a root by, so a door that moved the
    positional into `args.manifest` only after resolving had already fallen
    through to `$CLAUDE_PROJECT_DIR` or the cwd: the manifest was written
    where it was named while the lock, the config, the evidence lookup and
    the journal row went to another tree.
    """
    if args.title and not args.manifest:
        args.manifest = args.title
        args.title = ""


def _resolve_project(args):
    """The root alone, for the seven doors that only need somewhere to write."""
    return resolve_basis(args)["root"]


def project_basis_key(args):
    """`{"projectBasis": {...}}` for a verb's `--json` block, off the answer
    `_under_lock` already computed.

    THE KEY IS `_panel_write`'S, so this command and `set-priority.py` cannot
    ship two shapes of one fact. What is local is only WHERE the answer is kept:
    `_under_lock` leaves it on `args` because it costs a `git rev-parse`, and a
    second ask per verb could contradict the line already printed. `{}` when
    nothing put it there -- a verb reached without the shared door has resolved
    no root, and an invented one is the guess this whole pair exists to stop.
    """
    info = getattr(args, "project_basis", None)
    if not info:
        return {}
    return _panel_write.project_basis_key(info)


# --- the lock ------------------------------------------------------------------
def _acquire_lock(project, config, mpath, takeover, out):
    """Take the index lock for the whole read-allocate-write, with this
    command's prefix on the one line it adds to the lock module's own message.

    The body moved into `_panel_write` when `set-priority.py` needed the same
    acquire: the lock library prints the standard refusal either way, and the
    only thing that differs between two commands is which name goes in front of
    "rerun with --takeover". Two copies of the fallback path would have been two
    answers about what happens outside a git repo."""
    return _panel_write.acquire_index_lock(project, config, mpath, takeover,
                                           out, "[audit-task]", "task add")


# An ALIAS, for `_project_of_manifest`'s reason.
_release_lock = _panel_write.release_index_lock


# --- phase resolution + id allocation ------------------------------------------
def _phase_label(ph):
    """`P2 (in_progress)`, off the DERIVED status, naming sign-off due: a phase whose
    work is finished reads in_progress too, and a list of open phases that did not
    say which of them only await a verdict would send a task into one."""
    status = _mio.effective_phase_status(ph)
    if _mio.signoff_due(ph):
        return "%s (%s, sign-off due)" % (ph.get("id"), status)
    return "%s (%s)" % (ph.get("id"), status)


def _signed_off_refusal(ph, what):
    """The refusal for a phase whose sign-off is on record, or None.

    Awaiting its merge, the phase still reads in_progress, but the verdict on
    record reviewed it as it stands and `what` would change it after the fact."""
    pid = ph.get("id")
    if _mio.signoff_recorded(ph):
        return ("[audit-task] phase %s is signed off (%s) -- %s would change what "
                "that verdict reviewed. It reads done once %s lands; pick an open "
                "phase, or create a new one with /audit:phase add."
                % (pid, ph["review"]["status"], what, ph.get("branch") or "its merge"))
    return None


def _reserving_proposal(assembled, pid):
    """The still-parked proposal whose payload reserves `pid`, or None.

    Phase AND task ids, because `_proposals.parked_ids` reserves both: an id
    that collides with a payload's TASK id is refused with the same sentence
    rather than minted over an id materialization would then have to rename.
    One walk, because two verbs ask this question (`add --phase`, `add-phase
    --id`) and two walks are two answers about which ids are spoken for."""
    for prop in (assembled.get("proposals") or []):
        if not isinstance(prop, dict) or prop.get("status") != "proposed":
            continue
        payload = prop.get("payload")
        pphase = payload.get("phase") if isinstance(payload, dict) else None
        if not isinstance(pphase, dict):
            continue
        if pphase.get("id") == pid:
            return prop.get("id")
        for tsk in (pphase.get("tasks") or []):
            if isinstance(tsk, dict) and tsk.get("id") == pid:
                return prop.get("id")
    return None


def _reserved_refusal(pid, prop_id):
    """The one sentence both verbs print for an id a parked payload owns."""
    return ("[audit-task] phase %s is RESERVED by parked proposal %s "
            "-- run /audit:propose materialize %s first "
            "(materialization is a move; minting into a reserved id "
            "by hand would collide)." % (pid, prop_id, prop_id))


def _resolve_phase(assembled, want, out, branch=None, basis=None,
                   what="a task added now"):
    """The target phase dict, or an int exit code after printing why not.

    `branch` is the one checked out beside the manifest. With several phases
    running - several developers, each on a phase branch of their own - the
    current phase is the one whose recorded `branch` is checked out, which is the
    only reading that cannot land a task in someone else's phase. WHY that phase
    was chosen is appended to `basis` rather than printed here, so a `--json`
    caller keeps one parseable object and a human caller prints it."""
    phases = [p for p in (assembled.get("phases") or []) if isinstance(p, dict)]
    if want:
        for ph in phases:
            if ph.get("id") == want:
                if _mio.effective_phase_status(ph) == "done":
                    out("[audit-task] phase %s is done -- done phases are "
                        "immutable history. Pick an open phase, or create a "
                        "new one with /audit:phase add." % want)
                    return E_USAGE
                refusal = _signed_off_refusal(ph, what)
                if refusal:
                    out(refusal)
                    return E_USAGE
                return ph
        reserving = _reserving_proposal(assembled, want)
        if reserving:
            out(_reserved_refusal(want, reserving))
            return E_USAGE
        out("[audit-task] no phase %s in the manifest; phases: %s"
            % (want, ", ".join(_phase_label(p) for p in phases) or "(none)"))
        return E_USAGE
    # The default is a RUNNING phase, by the plan gate's own rule
    # (`_mio.phase_running`). A merged phase never is, whatever its `status` still
    # says - landing a task on it would reopen a branch this verb cannot run
    # anything on - and neither is one only awaiting sign-off: it reads in_progress
    # on the page with nothing left to do, and a plan with finished phases waiting
    # on a verdict would otherwise demand --phase on every add. `inProgress` in the
    # basis keeps its name for the `--json` reader; it lists the running phases.
    inprog = [p for p in phases if _mio.phase_running(p)]
    if len(inprog) == 1:
        return inprog[0]
    if not inprog:
        openp = [p for p in phases
                 if _mio.effective_phase_status(p) not in _mio.TERMINAL]
        out("[audit-task] no running phase to default to -- pass --phase. "
            "Open phases: %s"
            % (", ".join(_phase_label(p) for p in openp) or "(none)"))
        return E_USAGE
    mine = [p for p in inprog if branch and p.get("branch") == branch]
    if len(mine) == 1:
        if basis is not None:
            basis.append({"phase": mine[0].get("id"), "branch": branch,
                          "inProgress": [p.get("id") for p in inprog],
                          "why": "the running phase whose branch is checked out"})
        return mine[0]
    out("[audit-task] --phase required -- %d phases are running: %s"
        % (len(inprog), ", ".join(p.get("id") or "?" for p in inprog)))
    return E_USAGE


def _allocate_id(assembled, phase_id, suffix=None):
    """`<phaseId>.<n>[-suffix]`, n = highest existing number + 1, over the
    WHOLE assembled manifest (a misfiled task still counts) plus every
    still-parked proposal payload (reserved ids stay reserved). Gaps are
    history: P2.1 + P2.3 allocate P2.4, never P2.2 again.

    `suffix` is the branch's (`_id_shape.suffix_here`): off the development
    branch two branches adding a task to one phase would otherwise both mint
    the next number. A suffixed sibling's number counts like any other, so the
    development branch continues past it after a merge."""
    reserved = []
    # The manifest's own tasks are walked by `_id_shape`; the proposal payloads
    # below cannot be, because a parked payload's phase is NOT in
    # `manifest["phases"]` yet — reserving its ids is the whole point of reading
    # it separately.
    for prop in (assembled.get("proposals") or []):
        if not isinstance(prop, dict) or prop.get("status") != "proposed":
            continue
        payload = prop.get("payload")
        pphase = payload.get("phase") if isinstance(payload, dict) else None
        if isinstance(pphase, dict):
            reserved.extend(t.get("id") for t in (pphase.get("tasks") or [])
                            if isinstance(t, dict))
    return _id_shape.next_task_id(assembled, phase_id, suffix, extra_ids=reserved)


def _mint_suffix(mpath, assembled):
    """The branch suffix an id minted beside `mpath` carries now, or None."""
    return _id_shape.suffix_here(os.path.dirname(os.path.abspath(mpath)), assembled)


# --- write-back + rollback -----------------------------------------------------
# ALIASES, for `_project_of_manifest`'s reason: two commands that both refuse to
# leave an invalid manifest behind must roll back the same way, or one of them
# eventually learns something the other does not.
_snapshot = _panel_write.snapshot
_restore = _panel_write.restore


def _shard_rel_dir(raw_index):
    """The directory the existing shards live in, so a NEW one joins them.

    Read off a stub rather than assumed to be `_mio.save_sharded`'s default: a
    manifest split with a different `shard_rel_dir` would otherwise get its next
    phase written into a second directory, and the index would end up pointing
    at two layouts at once. The default is the fallback for an index that has no
    stub to read (a sharded manifest with no phases yet)."""
    for stub in (raw_index.get("phases") or []):
        if isinstance(stub, dict) and isinstance(stub.get("shard"), str):
            rel = os.path.dirname(stub["shard"])
            if rel:
                return rel
    return "phases"


def _new_stub_and_body(phase, shard_rel_dir):
    """`(index stub, shard body)` for a phase that has neither yet.

    Through `_mio.split_manifest` rather than by composing `{id, title, shard}`
    here: that function is where the stub's key set and the shard's FILENAME are
    decided, and a second spelling of either would be a second layout the next
    `load_manifest` has to agree with. It is handed a one-phase manifest, so
    what comes back is this phase's halves and nothing else."""
    index, shards = _mio.split_manifest({"phases": [phase]}, shard_rel_dir)
    body = shards.get(phase.get("id"))
    return index["phases"][0], dict(body or {})


def _write_paths(project, mpath, raw_index, phase_id, new_phase=None):
    """The files a write MAY touch, for the pre-write snapshot: the manifest
    itself, plus the phase's shard in the sharded layout.

    `new_phase` is the phase this write CREATES, and it is passed for the
    SNAPSHOT's sake rather than the write's: a shard that does not exist yet is
    snapshotted as absent, which is what makes a rollback delete it. Without it
    a refused `add-phase` would leave a shard body behind that the restored
    index no longer points at -- a file the next reader cannot explain."""
    paths = [mpath]
    if not _mio.is_sharded(raw_index):
        return paths
    base = os.path.dirname(os.path.abspath(mpath))
    for stub in (raw_index.get("phases") or []):
        if isinstance(stub, dict) and stub.get("id") == phase_id \
                and "shard" in stub:
            paths.append(os.path.abspath(os.path.join(base, stub["shard"])))
            return paths
    if isinstance(new_phase, dict):
        stub, _body = _new_stub_and_body(new_phase, _shard_rel_dir(raw_index))
        paths.append(os.path.abspath(os.path.join(base, stub["shard"])))
    return paths


def _settle(assembled, only=None):
    """Store what the derivations answer, in `assembled`, and return what moved.

    `_mio.derived_disagreements` is the question; this is the one place a verb applies
    its answer, so sign-off, a close and `settle` store the same value for the
    same reason. `only` is a set of `(kind, id)` pairs naming the records this
    write changed an input of, or None for every record the plan holds - a verb
    settles what it touched and leaves the rest of a stale plan to `settle`,
    whose run is the one a reader asked for.
    """
    rows = [r for r in _mio.derived_disagreements(assembled)
            if only is None or (r["kind"], r["id"]) in only]
    phases = dict((p.get("id"), p) for p in (assembled.get("phases") or [])
                  if isinstance(p, dict))
    bugs = dict((b.get("id"), b) for b in (assembled.get("bugs") or [])
                if isinstance(b, dict))
    for row in rows:
        holder = (phases if row["kind"] == "phase" else bugs).get(row["id"])
        if holder is not None:
            holder[row["field"]] = row["derived"]
    return rows


def _settled_lines(rows):
    """One report line per stored value `_settle` moved, with its basis."""
    return ["  stored %s %s.%s: %s -> %s (%s)"
            % (r["kind"], r["id"], r["field"], r["stored"], r["derived"], r["basis"])
            for r in rows]


def _drop_stub_claims(raw_index, phase_ids):
    """(raw_index, dropped) -- every named phase's legacy INDEX-STUB claim gone.

    A phase that sign-off or cancel finishes loses its claim from the body, and
    `_merge_phase` would hand the stub's back on the next assembly; these
    writers already run under the index lock, so the stub is cleared in the same
    write. `dropped` is True when any stub held one - the index then has to be
    written - and the single-file layout has no stubs to clear."""
    if not _mio.is_sharded(raw_index):
        return raw_index, False
    dropped = False
    for pid in phase_ids:
        raw_index, claim = _mio.index_without_stub_claim(raw_index, pid)
        dropped = dropped or claim is not None
    return raw_index, dropped


def _write_add(project, mpath, raw_index, assembled, phase_id, files_changed,
               index_fields=(), index_changed=False):
    """Persist the patched manifest into whichever layout it is stored in.
    SINGLE FILE: write the assembled dict; it IS the file. SHARDED: the
    touched phase's shard, and the index only when fileIndex changed --
    _panel_write._write_back's footprint, for its reasons. Returns the
    project-relative paths written (shard first, index-precedent order).

    `index_fields` names top-level INDEX keys this write changed beside the
    phase (`bugs`, when a close stores a linked bug's derived status): each is
    copied from `assembled` and the index is written. `phase_id` None writes no
    shard, for a write that touched the index alone. `index_changed` says the
    caller handed over a `raw_index` it changed itself (a stub's legacy claim
    dropped), which is written though no field below moved."""
    if not _mio.is_sharded(raw_index):
        _panel_write._atomic_write_json(mpath, assembled)
        return [_output.posix_rel(mpath, project)]
    base = os.path.dirname(os.path.abspath(mpath))
    by_pid = {p.get("id"): p for p in (assembled.get("phases") or [])
              if isinstance(p, dict)}
    written = []
    index_dirty = bool(files_changed) or bool(index_fields) or bool(index_changed)
    if phase_id is None:
        idx = dict(raw_index)
        for key in index_fields:
            idx[key] = assembled.get(key)
        _panel_write._atomic_write_json(mpath, idx)
        return [_output.posix_rel(mpath, project)]
    stub = None
    for entry in (raw_index.get("phases") or []):
        if isinstance(entry, dict) and entry.get("id") == phase_id:
            stub = entry
            break
    body = dict(by_pid.get(phase_id) or {})
    new_stub = None
    if stub is None:
        # A phase this write CREATED (`add-phase`): neither half of it exists on
        # disk yet. Letting it fall through to the inline branch below would find
        # nothing to replace and set nothing dirty, so the phase would live only
        # in the assembled dict this function was handed and the write would
        # report success having written no phase at all.
        new_stub, body = _new_stub_and_body(body, _shard_rel_dir(raw_index))
        stub = new_stub
        index_dirty = True
    # THE STUB IS A COPY, AND A COPY NOTHING REFRESHES GOES STALE. Until
    # `retarget --rename` existed no verb could change a mirrored key after the
    # split, so nothing here ever had to look. Measured on a sharded fixture the
    # moment one could: the shard carried the new title while the index went on
    # naming the phase by the one it was created with, which is the whole point
    # of a stub answered wrongly.
    #
    # THE PHASE'S STATUS IS ONE OF THOSE KEYS, which is the write
    # `reference/orchestrator.md` calls the status mirror and lists among the
    # index-lock writes. It was documented there, and in
    # `reference/manifest-conventions.md` as the thing `priority`'s index-only
    # rule rests on, while the writer copied identity alone -- so every reader of
    # the index was answered `None` about a phase that was running, and the
    # ordering argument for the layout rested on a key nothing wrote.
    #
    # COMPARED, NOT REWRITTEN, which is what keeps that from costing the layout
    # its point. The list is `_mio._STUB_KEYS` rather than a set spelled here,
    # and the index is dirtied only when a mirrored key actually MOVED -- so a
    # phase's own transition writes the index and the work inside it does not,
    # and two phase branches still touch one stub each.
    if "shard" in stub:
        for key in _mio._STUB_KEYS:
            if key in body and stub.get(key) != body.get(key):
                stub[key] = body[key]
                index_dirty = True
        spath = os.path.abspath(os.path.join(base, stub["shard"]))
        if not _panel_write._within(project, spath):
            raise ValueError("refused: shard path escapes project: %s"
                             % stub["shard"])
        # The stub owns the pointer and every index-only field: the assembled
        # phase carries the stub's `priority`, and a body written with it puts
        # the value where nothing reads it.
        body = _mio.shard_body(body)[0]
        _panel_write._atomic_write_json(spath, body)
        written.append(_output.posix_rel(spath, project))
    else:
        # Inline phase in a sharded index (mixed/defensive): its body lives in
        # the index itself, so the index write below must carry it.
        idx_phases = raw_index.get("phases") or []
        for i, entry in enumerate(idx_phases):
            if isinstance(entry, dict) and entry.get("id") == phase_id:
                idx_phases[i] = by_pid.get(phase_id) or entry
                index_dirty = True
    if index_dirty:
        idx = dict(raw_index)
        if new_stub is not None:
            # Appended, never inserted: the written order IS the plan's order
            # (`/audit:phase priority` is what says "reach for this one first"),
            # so a new phase goes last for the same reason `/audit:init --append`
            # continues the sequence rather than renumbering it.
            idx["phases"] = list(raw_index.get("phases") or []) + [new_stub]
        if files_changed:
            idx["fileIndex"] = assembled.get("fileIndex") or {}
        for key in index_fields:
            idx[key] = assembled.get(key)
        # IDENTICAL BYTES ARE NOT A WRITE. A mirrored key or a field handed over
        # here can come back exactly as it was, and rewriting the index then
        # dirties nothing git can see while `written` - which the DIRTY note is
        # read off - says the index moved. So the bytes are compared first.
        if not _same_bytes(mpath, _mio.json_document(idx, 2)):
            _panel_write._atomic_write_json(mpath, idx)
            written.append(_output.posix_rel(mpath, project))
    return written


def _same_bytes(path, text):
    """Does the file at `path` already hold exactly `text`? False when unreadable.

    Read in text mode like the writer writes, so the line endings a platform's
    text mode translates compare as the same text they were written from."""
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return fh.read() == text
    except (OSError, UnicodeDecodeError):
        return False


# THE TRAP A HAND COMMIT FALLS INTO. `commit-task-work.py` carries the part of
# the index a phase owns beside its shard, so its commits keep the pair valid -- but a
# write here that dirtied BOTH the shard and the index leaves the index sitting
# uncommitted, and a caller who commits the shard by hand without it produces a
# manifest that fails to validate AT that commit, because the index then names
# a task the checked-out shard does not carry -- reproduced in a scratch
# repository rather than assumed. So the state is said at the moment it is made.
def _index_dirty_note(written, mpath, project, phase_id):
    """The note owed when THIS write left the shared index dirty beside the
    phase shard it also touched -- or None when this write is one file, not
    two (a single-file manifest, or a sharded write that never moved a
    mirrored key and never touched `fileIndex`).

    `written` ALREADY KNOWS THE ANSWER, so nothing further is asked of the
    manifest to tell: `_write_add`'s own docstring says shard first,
    index-precedent order, so the index sitting LAST behind a first entry is
    exactly what a dual write with the index looks like from here.

    NAMED HERE, AT THE MOMENT THE STATE IS CREATED, with the one commit verb
    that keeps the pair together, so a hand commit of the shard alone is not
    the next thing anybody types.
    """
    index_rel = _output.posix_rel(mpath, project)
    if len(written) < 2 or written[-1] != index_rel:
        return None
    return (
        "  the manifest index (%s) is now DIRTY alongside the shard this "
        "wrote. Commit them together: the next task commit carries the rows "
        "this shard needs beside it, and the phase's state commit carries the "
        "rest of the index with the shard - a shard committed alone records a "
        "plan that does not validate:\n"
        "    python3 \"${CLAUDE_PLUGIN_ROOT}/scripts/governance/commit-task-work.py\" "
        "%s %s --state" % (index_rel, mpath, phase_id))


def _index_dirty_key(note):
    """`{"indexDirtyNote": note}` for a verb's `--json` block, or `{}` --
    `stdin_notes_key`'s shape, so a machine reader tells "nothing to say" from
    "this release does not carry the key" the same way for both."""
    return {"indexDirtyNote": note} if note else {}


# THE PROMISE `reference/orchestrator.md` STATES FOR **run** AND THESE VERBS
# CROSS. "A phase run therefore touches only its own shard -- which is exactly
# why two phase branches merge without a manifest conflict" is true of a run:
# it stays on the phase it is executing. Every verb here takes a task or phase
# id from wherever the caller happens to be STANDING, and a write that lands in
# phase X's shard while the caller is on phase Y's branch is the exact merge
# conflict that sentence says the layout avoids -- reproduced live: same tree,
# two branches, one shard, a real conflict in the file the layout exists to
# keep conflict-free.
#
# A WARNING, NOT A REFUSAL. Naming it is the whole fix: the writer then knows
# to expect a merge, rather than being surprised by one when the branches
# meet. Nothing here is wrong enough to stop -- `run` and `next` still resolve
# and commit through their own branch machinery regardless of what this prints.
#
# NOT THE SAME SHAPE AS THE `commit-scope` invariant. That check starts from
# COMMITS the plan records (`task.commit`, a phase's merge) and asks what each
# one staged. This starts from a PATH -- the shard this write is about to touch
# -- and asks a containment question about a branch, never a commit the plan
# records anywhere.
def _phase_branch_note(git_root, phase, cwd=None, run=None):
    """The warning owed when this write lands in `phase`'s shard while the
    caller stands on a branch OTHER than the one recorded for it, or None
    when there is nothing to compare.

    SILENT WHEN THE PHASE RECORDS NO BRANCH AT ALL, and that was true of most
    of them the day this was measured against this project's own manifest:
    fewer than a fifth of its phases carried one, and every phase running
    that day carried none. A check keyed only on a populated `branch` is
    therefore silent across the whole of THIS repository's dogfood run --
    which is exactly where a wrong condition would have been noticed, so that
    silence is recorded here as a stated limit rather than discovered later.
    The alternative (deriving the expected branch from `_branch.compose` when
    none is recorded) was rejected: a composed name is a PREDICTION of what
    `run` would create, never a record of what git actually holds, and
    warning off a guess is the false-positive shape this repository's own
    fault register already has entries about.

    SILENT WHEN GIT CANNOT ANSWER, for the same reason one door over
    (`_panel_write.standing_elsewhere`): a missing git, a directory that is
    not a repository, or a worktree list git refuses to print leaves nothing
    to compare the recorded branch against, and a warning built on a guess is
    worse than none.
    """
    branch = (phase or {}).get("branch")
    if not branch:
        return None
    listing = _worktrees.list_worktrees(git_root, run=run)
    if listing["error"]:
        return None
    here = _worktrees.standing_in(listing["trees"], cwd or os.getcwd())
    standing = (here or {}).get("branch")
    if not standing or standing == branch:
        return None
    return (
        "  WARNING: phase %s is recorded on branch %s, and this write just "
        "landed from %s -- a DIFFERENT branch. The promise that a phase run "
        "touches only its own shard belongs to `run`, not to this verb: this "
        "call took an id from wherever you are standing, so phase %s's shard "
        "now holds edits made from two branches. Expect a merge conflict "
        "there when the two meet, rather than being surprised by one."
        % (phase.get("id"), branch, standing, phase.get("id")))


def _phase_branch_key(note):
    """`{"branchNote": note}` for a verb's `--json` block, or `{}` --
    `_index_dirty_key`'s shape, for the same reason."""
    return {"branchNote": note} if note else {}


# --- the journal ---------------------------------------------------------------
def _journal_cfg(config, mpath, project):
    """The journal config a CLI row is written AND read with - one answer, so a
    reader looking for the rows this file wrote looks where they were written.
    A project with a config keeps its own; one without gets `manifestPath` pinned
    to where the named manifest is, so the journal lands beside it."""
    return None if config else {"manifestPath": _output.posix_rel(mpath, project)}


def _journal_row(project, config, mpath, action, summary, details):
    """One journal row, appended in-process via audit-journal's `append`.

    Why this script writes its own rows: the journal-writes HOOK observes
    Edit/Write/MultiEdit/NotebookEdit TOOL calls only (hooks.json's
    PostToolUse matcher) -- a manifest written by this script through
    os.replace never passes through a tool that hook can see.
    _panel_write._journal is the precedent (the panel's saves have exactly
    the same blindness), and /audit:task move's CLI append is the row-shape
    precedent: action + target + summary + allow-listed details
    ({taskId, phaseId}, {fromId, toId, ...}) -- no new shape is invented.
    Fail-soft by the same contract: work that WAS written must never be
    reported as failed because the record of it could not be.

    ONE ROW BUILDER, not one per verb. `add` and `cancel` each carried their
    own and the two had drifted where nothing looks: `cancel` passed the whole
    `_viewer()` DICT as `actor.author`, and `_journal_io` normalises a non-string
    author to None -- so every cancel row recorded no author at all, and
    `via` defaulted to `unknown` where the add row says `cli`. Neither could
    be seen from the row that was written; both are the reason the builder is
    shared rather than the shape being restated a third time for `add-phase`.

    THE APPEND IS `append_from_cli`. `/audit:task` is run from Bash, and
    the journal file its append dirties was reported by `guard-bash-writes` as a
    shell write into the append-only trail on the next Bash command -- there was
    no claim on it, because the only writers that filed one were the hook (under
    the session id, which a script is never handed) and the panel.
    """
    mod = _panel_write._journalmod()
    if mod is None or not hasattr(mod, "append_from_cli_why"):
        return {"journaled": False, "journaledWhy": "unavailable"}
    # THE PLACEMENT RULE: the journal lands in a sane place INSIDE
    # the named manifest's tree -- never doubled, never outside. A project
    # with a config keeps its own answer (config=None -> audit-journal's
    # load_config resolves journal.dir/manifestPath/enabled exactly as
    # before). A project with NO config would get audit-journal's DEFAULT
    # manifestPath rel appended under the resolved root -- doubling the
    # layout, or conjuring docs/audit into a bare tree -- so the handed-over
    # config pins manifestPath to where the named manifest actually IS, and
    # the journal lands beside it (<manifest dir>/journal).
    cfg = _journal_cfg(config, mpath, project)
    try:
        written, why = mod.append_from_cli_why(project, {
            "action": action,
            # Persisted row: "/" separators regardless of platform, like every
            # other journal path (n3 pins it; Windows relpath says backslash).
            "target": _output.posix_rel(mpath, project),
            "summary": summary,
            "details": details,
            "actor": {"author": _panel_write._viewer(project,
                                                    config).get("author"),
                      "sessionId": os.environ.get("CLAUDE_CODE_SESSION_ID"),
                      "via": "cli"}}, config=cfg)
    except Exception as exc:
        written, why = False, exc
    return _panel_write.journal_block(project, written, why)


def _not_journaled_line(jres, what):
    """The report line for a row the trail did not take, WITH the reason the
    append gave - one word for every failure is the silence a reader cannot
    act on."""
    return ("  journal: the audit trail did NOT take %s (%s)"
            % (what, jres.get("journaledReason") or "no reason recorded"))


def _journal_add(project, config, mpath, task_id, phase_id, title, healed,
                 basis=""):
    """The `task.add` row: what was added, where, what the write healed, and the
    basis of every companion file the scope gained beyond what was declared."""
    summary = "%s added to %s: %s" % (task_id, phase_id, title)
    if healed:
        summary += "; " + "; ".join(_panel_write._fmt_change(r) for r in healed)
    if basis:
        summary += "; " + basis
    return _journal_row(project, config, mpath, "task.add", summary,
                        {"taskId": task_id, "phaseId": phase_id})


def _fields_of(rows):
    """The field names a scope row's summary lists, in the order they moved."""
    return ", ".join(row["field"] for row in rows)


def _scope_details(task_id, phase_id, rows, attempt):
    """The `details` block of a `task.scope` row, built where a case can read it.

    `_start_details`' reason, one verb over: `_journal_io` drops a key that is not
    on `DETAILS_KEYS` in SILENCE, so a row read back out of the trail looks the
    same whether the writer handed over an allow-listed block or one carrying an
    invented key beside it. Built here, the handover itself is what a case can
    compare against the allow-list.
    """
    details = {"taskId": task_id, "phaseId": phase_id, "changes": rows}
    if attempt is not None:
        details["attempt"] = attempt
    return details


def _journal_scope(project, config, mpath, task_id, phase_id, changes, task,
                   basis=""):
    """The `task.scope` row: which fields moved, to what, and under which attempt.

    `changes` is the allow-listed shape `_journal_io.DETAILS_KEYS` already
    carries - id/field/from/to per row - so the cascade spelling every other
    writer here uses is the one this reuses rather than inventing a `files` key
    the allow-list would drop in silence. `_journal_phase_add`'s note says what
    that costs: a field written, dropped, and believed.

    `attempt` IS A NEW KEY ON THAT ALLOW-LIST, and it passes the three
    tests the list states beside itself. It names a FIELD OF THE PLAN --
    `task.attempts` is a manifest key, not something the plugin observed about
    the machine; it is bounded like every other value; and it exposes nothing
    new, since the same number is in the manifest this row is about. It earns
    its place because `scope` now accepts a WIDENING mid-run: without it a row
    reads as though the task always had that scope, and the one question a
    reader brings to a widened task -- was this list already there when attempt
    two was judged, or did it grow during it -- has no answer on the trail.

    THE SPELLING IS `_evidence_io`'s, singular `attempt`, deliberately: that
    module's rows already carry the attempt an evidence row is stamped with, and
    a journal row calling the same number `attempts` would make a reader join
    two records on a field name that differs by a letter.

    WRITTEN WHENEVER THE PLAN RECORDS ONE, including a recorded zero, and absent
    only when `recorded_attempt` says the task records nothing. A key present
    solely on the mid-run rows could not be told from a key nobody wrote, which
    is the trap `_evidence_io` names one file over.

    A GATE CHANGE MID-RUN GETS ITS OWN ROW, in this row's shape and not a second
    invention: same action, same `details` keys, same `_attempt_phrase` dating,
    one event word swapped. It is a row of its own because `audit-journal list`
    prints the summary alone, and one summary can carry one event -- a gate
    folded into the widening's field list would be announced by the word
    `WIDENED`, which is exactly the claim a replaced gate does not support. The
    two rows answer two different questions a reader brings to a started task:
    which paths the scope gained, and which commands the next attempt will run.
    """
    attempt = _mio.recorded_attempt(task)
    tail = "; " + basis if basis else ""
    if not _started(task):
        return _journal_row(
            project, config, mpath, "task.scope",
            "%s scoped in %s: %s%s"
            % (task_id, phase_id, _fields_of(changes), tail),
            _scope_details(task_id, phase_id, changes, attempt))
    # A DIFFERENT EVENT DESERVES A DIFFERENT SENTENCE. `audit-journal list`
    # prints the summary and nothing else, so a mid-run widening that read like
    # every other scope row would need `details` opened to be seen at all -- and
    # it is the row a reader is looking for.
    written = []
    for event, rows in (("WIDENED", _grown_rows(changes)),
                        ("GATE CHANGED", _gate_rows(changes))):
        if not rows:
            continue
        written.append(_journal_row(
            project, config, mpath, "task.scope",
            "%s %s in %s %s: %s%s"
            % (task_id, event, phase_id, _attempt_phrase(task),
               _fields_of(rows), tail if event == "WIDENED" else ""),
            _scope_details(task_id, phase_id, rows, attempt)))
    # THE WORST ANSWER WINS. Every row above records part of one write, so a call
    # that got one row onto the trail and lost the other has NOT been journaled,
    # and reporting `journaled: True` would leave the missing half invisible.
    for res in written:
        if not res.get("journaled"):
            return res
    return written[0] if written else {"journaled": False,
                                       "journaledWhy": "nothing to record"}


def _journal_retarget(project, config, mpath, phase_id, changes):
    """The `phase.retarget` row: which of the phase's fields moved, and to what.

    `changes` again, for `_journal_scope`'s reason - the allow-list carries that
    shape and would drop an invented `testGate` key in silence.
    """
    fields = ", ".join(row["field"] for row in changes)
    return _journal_row(project, config, mpath, "phase.retarget",
                        "%s retargeted: %s" % (phase_id, fields),
                        {"phaseId": phase_id, "changes": changes})


def _journal_phase_add(project, config, mpath, phase_id, title, outcome,
                       branch=None, parent_branch=None):
    """The `phase.add` row.

    The DESIRED OUTCOME rides the SUMMARY, not `details`. It belongs in the row
    -- it is the sentence sign-off has to address, and a trail recording that a
    phase appeared without recording what it was for answers the wrong question
    a month later -- but `_journal_io.DETAILS_KEYS` is an allow-list and drops
    an unlisted key in silence, so a `details.desiredOutcome` would have been a
    field written, dropped, and believed. `details` therefore carries only the
    allow-listed `phaseId`, which is the same join `task.add` writes.

    `parent_branch` rides `details.parent` -- already on `DETAILS_KEYS` for
    this join, and the one other branch name a `phase.add` row can carry
    beside the side-branch suffix `branch` names."""
    summary = "%s added: %s" % (phase_id, title)
    if outcome:
        summary += " -- %s" % outcome
    details = {"phaseId": phase_id}
    if branch:
        details["branch"] = branch
    if parent_branch:
        details["parent"] = parent_branch
    return _journal_row(project, config, mpath, "phase.add", summary, details)


# --- readiness: what a task waits on, which `start` refuses on -----------------
def _waiting_on(assembled, node):
    """What `node` is still waiting on -- `_status_facts.unmet_refs`' answer for
    its id, looked up rather than recomputed.

    THIS WAS A THIRD COPY OF THE READINESS RULE, AND IT WAS THE ONE THAT
    HAD GONE WRONG. It read `blockedBy + dependsOn` off the TASK and stopped
    there, while `reference/orchestrator.md`'s rule has FOUR terms and the fourth
    is the owning PHASE's `blockedBy` -- which no task dict carries and which
    this function, handed only a task, could not have reached. So `add` and
    `scope` printed a copyable `ready now -- /audit:run <id>` for a task whose
    phase was blocked, while `/audit:status` (reading `_status_facts`) said the
    opposite about the same manifest. Measured live.

    A SECOND COPY OF THIS RULE IS THE HAZARD, not a tidiness question, and the
    note beside `_manifest_io.TERMINAL` records the first time it bit at exactly
    this call site: the old body tested `!= "done"` while readiness counted
    `("done", "cancelled")`, so a task blocked by a CANCELLED task was ready to
    `/audit:status` and still waiting to `/audit:task add`. Both divergences were
    a term this file never heard about, which is what a copy cannot be fixed
    into: the repair is to stop having one. `unmet_refs` also spells a
    phase-level blocker `"<id> (phase)"`, so the reader is told WHICH of the four
    terms is unmet instead of being handed a bare id that resolves to no task.

    THE ID IS THE KEY, which is what makes the phase term reachable at all -- the
    node is found in `assembled` and its owning phase with it. Every caller has
    just put it there (`add` appends the task, `add-phase` the phase) or found it
    there (`scope`), so there is no call site where this can miss.
    """
    return _status_facts.unmet_refs(assembled).get((node or {}).get("id")) or []


# --- the add -------------------------------------------------------------------
# A THIN ALIAS, NOT A COPY: `_manifest_phases.gate_entry_paths` is the SAME
# question `tests.add` is asked (`_rules.tests_add_path` above), asked of each
# whitespace-separated token in a gate entry instead of the leading one - and
# `run-test-gate.py`'s `--own` narrowing reads the identical function. Two
# entry points needing one answer could only have copied it before this moved;
# now both alias one body.
_gate_entry_paths = _phases.gate_entry_paths


# THIN ALIASES, NOT COPIES: `is_shared_key` and `repointed` moved to
# `_gate_derive.py` so a PHASE-level derivation and this TASK-level one share
# one body apiece rather than two that could drift. See that module for the
# (unchanged) docstrings. THE SHAPE ITSELF IS NOT ALIASED: it comes from
# `_gate_derive.resolve_shape` (see `_task_gate_setup`), which tries the
# recorded spelling before a sibling task's entry; this module holds no handle
# on the sibling source, so it cannot read the shape in a different order.
_is_shared_key = _gate_derive.is_shared_key
_repointed = _gate_derive.repointed


def _failing_from_lookup(project, mpath, phase, run_id):
    """`(row, refusal)` for `--failing-from <run_id>` -- the evidence row a
    failed-first fix task derives its gate from, or the reason it cannot.
    Exactly one of the two is not `None`.

    THE RUNID IS LOOKED UP, NEVER PARSED. `_evidence_io.row_by_run` is the one
    lookup this project keeps for exactly this question, because the schema
    calls a runId opaque -- reading structure into one here would be a second,
    silently different answer to a question `row_by_run` already answers.

    THREE THINGS HAVE TO BE TRUE OF THE ROW, each refused by naming the actual
    value rather than a generic "no such run": it must EXIST (a mistyped runId
    is told there is no such run, never handed the ordinary derivation in
    silence); it must be scoped to THIS PHASE (a task's own run, or another
    phase's, cannot license a gate narrowed to suites this phase never ran);
    and it must carry `status: "failed"` (a fix task opened from a run that
    PASSED is not failed-first, and the sentence names the status the row
    actually holds, never merely "not failed").

    A RUN NOT AMONG THE READABLE ROWS IS NOT CALLED ABSENT when a ledger
    file could not be read in full: `_ledger_run`, the lookup `--caught` and
    `--basis-run` share, names that file instead, since the run may be on
    the line that read lost.
    """
    row, refusal = _ledger_run(
        project, mpath, "--failing-from", run_id,
        "a failed-first fix task names the phase run that failed")
    if refusal:
        return None, refusal
    phase_id = phase.get("id")
    if row.get("scope") != "phase" or str(row.get("phaseId")) != str(phase_id):
        subject = ("task %s" % row.get("taskId") if row.get("scope") == "task"
                  else "phase %s" % row.get("phaseId")
                  if row.get("scope") == "phase" else
                  "scope %r" % (row.get("scope"),))
        return None, (
            "[audit-task] --failing-from %s is %s's run, not phase %s's -- a "
            "fix task's gate can only be narrowed to suites THIS phase's own "
            "run named as failing" % (run_id, subject, phase_id))
    if row.get("status") != "failed":
        return None, (
            "[audit-task] --failing-from %s is not a FAILED run (status: %s) "
            "-- a failed-first fix task needs a red run to point its gate at"
            % (run_id, row.get("status")))
    return row, None


def _spelled_in(owner):
    """The phrase naming where the shape was read: `P1.1's spelling` for a
    sibling task, and the recorded template itself for the spelling source."""
    if owner == _gate_derive.SPELLING_SOURCE:
        return "the spelling %s records" % (owner,)
    return "%s's spelling" % (owner,)


def _point(shape, build, paths, project, runner_aware, owner=None, meta=None,
           by_kind=False):
    """`(entries, suffix)` - the resolved shape pointed at `paths`, and the
    sentence to append to the gate's basis. A recorded spelling is filled by
    `_gate_derive.point_shape` and led by `meta.phaseGate.always`, as the
    phase-level derivation does; a sibling's shape carries an always entry it
    holds through whole. A sibling's shape for a fix task sends each
    path to the runner that takes it (`_gate_derive.repointed_by_runner`);
    every other task keeps the plain re-point, so a plan with one runner reads
    as it always did. `by_kind` hands each command of the shape only the
    paths its own slot takes (`_gate_derive.repointed`); without it every
    slot is handed every path, as a task's `tests.add` paths are once
    `_gate_derive.route_task_paths` has kept only those a command runs."""
    if owner == _gate_derive.SPELLING_SOURCE:
        always = _phases.phase_gate_default(
            meta if isinstance(meta, dict) else {})["always"]
        entries = list(always)
        for entry in _gate_derive.point_shape(shape, owner, build, paths,
                                              by_kind):
            if entry not in entries:
                entries.append(entry)
        return entries, ""
    keep = _always_entries(meta)
    if not runner_aware:
        return _repointed(shape, build, paths, keep, by_kind), ""
    entries, notes = _gate_derive.repointed_by_runner(
        shape, build, paths, project or ".", keep=keep, by_kind=by_kind)
    return entries, ("; " + "; ".join(notes)) if notes else ""


def _always_entries(meta):
    """`meta.phaseGate.always`'s entries - the commands the plan runs whole,
    which a derived gate carries where they stand and never points at a
    task's paths."""
    return [e for e in _phases.phase_gate_default(
        meta if isinstance(meta, dict) else {})["always"] if isinstance(e, str)]


def _task_suite_paths(add_paths, files):
    """`(paths, declared)` - the paths a task's gate is pointed at when its
    `tests.add` names some: those paths, then every suite its `files`
    declare, each once in the order first named (`_gate_derive._once`), and
    `declared` the suites `files` added that `tests.add` did not name.

    A SUITE THE TASK DECLARES IS RUN even when no `tests.add` entry names it:
    pointed at `tests.add` alone, the gate is narrower than the task's own
    files ask for, and a suite the work edits is never run by the gate that
    grades it. A suite is what `_phases.slot_takes` calls one for a slot that
    takes suites alone - the reading gate-only's arm gives its files - so a
    source, document or fixture among the files is never added. `tests.add`
    leads so a task whose files declare no further suite keeps the gate it
    was derived before."""
    paths = _gate_derive._once(add_paths)
    suites = [p for p in (files or []) if _phases.slot_takes(p, False)]
    declared = [p for p in _gate_derive._once(suites) if p not in paths]
    return paths + declared, declared


def _declared_clause(declared):
    """The words a gate's basis adds when `files` contributed suites of its
    own (`_task_suite_paths`), naming each; nothing when it contributed none,
    so a basis read before this clause existed reads the same."""
    if not declared:
        return ""
    return " and the suite(s) its files declare (%s)" % (", ".join(declared),)


def _point_routed(shape, owner, build, paths, project, runner_aware, meta,
                  by_kind=False):
    """`(entries, suffix, any_run)` - `_point` over the paths a command of the
    shape runs (`_gate_derive.route_task_paths`), the entries built for paths
    only another runner runs appended, and the basis words naming what went
    elsewhere or nowhere. `any_run` is False when no command was left with a
    path, which the caller answers with its own fallback - a template filled
    with nothing would run the whole tree."""
    slot, extra, left = _gate_derive.route_task_paths(
        shape, owner, build, paths, project or ".", _always_entries(meta))
    entries, more = _point(shape, build, slot, project, runner_aware, owner,
                           meta, by_kind) if slot \
        else (list(_always_entries(meta)), "")
    entries = entries + [e for e in extra if e not in entries]
    return entries, more + _routed_clause(extra, left), bool(slot or extra)


def _routed_clause(extra, left):
    """The words a gate's basis adds for the `tests.add` paths routed away
    from the spelling (`_gate_derive.route_task_paths`): the entries built
    for paths another runner runs, and each path left out with why. Nothing
    when every path went to the spelling, so such a basis reads as before."""
    words = ""
    if extra:
        words += "; run by meta.buildCommands.%s: %s" % (
            _gate_derive.VITEST_KEY, ", ".join(extra))
    if left:
        words += "; left out, run by no command: %s" % (
            "; ".join(why for _path, why in left),)
    return words


def _ordinary_task_gate(shape, owner, wide, build, add_paths, files, mode,
                        meta, phase, project=None, runner_aware=False):
    """The three ordinary defaults (`tests.add`, `files`, the phase's wide
    gate), gate-only's own suite-filtered arm included -- split out of
    `_task_gate` so a `--failing-from` call that cannot narrow anything falls
    through to EXACTLY this, with the reason it fell through said beside it
    rather than the phase's own gate handed back unexplained.
    """
    if shape is None:
        return wide, ("the phase's testGate, wide -- no sibling task in %s "
                      "declares a path-scoped gate entry and "
                      "meta.phaseGate.derived.spelling records none, so there "
                      "is no spelling of this project's to read"
                      % (phase.get("id"),)), \
            "phase-no-spelling"
    if add_paths:
        # EACH PATH TO THE COMMAND THAT RUNS IT (`_gate_derive.
        # route_task_paths`): handed whole, a sweep spelling was filled with a
        # `.test.mjs` suite and a stylesheet too, and the sweep refused the
        # entry with exit 2 before any test ran.
        paths, declared = _task_suite_paths(add_paths, files)
        entries, more, any_run = _point_routed(shape, owner, build, paths,
                                               project, runner_aware, meta)
        if not any_run:
            return wide, ("the phase's testGate, wide -- no runner of this plan "
                          "runs any of this task's tests.add paths%s"
                          % (more,)), "phase-no-paths"
        return (entries,
                "narrowed to this task's tests.add paths%s, in %s%s"
                % (_declared_clause(declared), _spelled_in(owner), more),
                "tests.add")
    if files:
        if mode == "gate-only":
            # A gate-only task names no case, so even a slot that relates
            # sources to tests is handed suites alone: a source among its
            # files is no evidence the task has anything there to run.
            suite_files = [p for p in files if _phases.slot_takes(p, False)]
            entries, more, any_run = _point_routed(
                shape, owner, build, suite_files, project, runner_aware, meta,
                True) if suite_files else ([], "", False)
            if any_run:
                return (entries,
                        "narrowed to this task's files, in %s%s"
                        % (_spelled_in(owner), more), "files")
            always = _phases.phase_gate_default(
                meta if isinstance(meta, dict) else {})["always"]
            if always:
                return (list(always),
                        "meta.phaseGate.always -- this task's files name no "
                        "suite path to narrow %s's gate at" % (owner,),
                        "gate-only-no-suite")
            if owner == _gate_derive.SPELLING_SOURCE:
                # A TEMPLATE HAS NO PATH-LESS ENTRY TO CARRY THROUGH: its only
                # entry is the `{paths}` command itself, which cannot run
                # unfilled, so the wide gate is the answer, said as such.
                return wide, ("the phase's testGate, wide -- this task's "
                              "files name no suite path to fill %s's "
                              "{paths} with, and the plan declares no "
                              "meta.phaseGate.always" % (owner,)), \
                    "phase-no-paths"
            passthrough = [e for e in shape
                          if _is_shared_key(e, build) or not _gate_entry_paths(e)]
            return (passthrough,
                    "%s's gate entries that name no path, carried through -- "
                    "this task's files name no suite path to narrow %s's gate "
                    "at" % (owner, owner), "gate-only-no-suite")
        # EACH DECLARED PATH IS ASKED OF EACH COMMAND (`_phases.slot_takes`
        # under that command's own mode): a suite always, a source only where
        # that command relates sources to their tests in its runner's language,
        # a document, workflow, config or fixture never - and each command is
        # handed only what its own slot takes (`by_kind`). This arm is reached
        # with `tests.add` empty, so `files` is all it has, and a file handed
        # to a slot that cannot take it is a gate red on every run whatever
        # the work. Nothing left to point at is the wide gate's question.
        keep = _always_entries(meta)
        takes_sources = _gate_derive.slot_takes_sources(shape, owner, build, keep)
        pointed = _gate_derive.taken_paths(shape, owner, build, files, keep)
        if not pointed:
            return wide, ("the phase's testGate, wide -- none of this task's "
                          "files (%s) is a path a slot of %s takes (%s), "
                          "so it has nothing to be pointed at"
                          % (", ".join(files), _spelled_in(owner),
                             "suites, and source files where a command "
                             "relates them to their tests" if takes_sources
                             else "suites alone")), \
                "files-no-suite"
        entries, more, any_run = _point_routed(shape, owner, build, pointed,
                                               project, runner_aware, meta, True)
        if not any_run or not entries:
            # The runner routing of a fix task can hand a path to a runner
            # whose command does not take it; an empty gate would pass on
            # nothing, so the wide gate is the answer, with what was dropped.
            return wide, ("the phase's testGate, wide -- no command of %s "
                          "was left with a path of this task's to run%s"
                          % (_spelled_in(owner), more)), "files-no-suite"
        return (entries,
                "narrowed to this task's files, in %s%s"
                % (_spelled_in(owner), more), "files")
    return wide, ("the phase's testGate, wide -- %s is path-scoped but this "
                  "task names no file to point a gate at" % (owner,)), \
        "phase-no-paths"


def _task_gate_setup(phase, assembled):
    """`(wide, meta, build, shape, owner)` -- the pieces every arm past
    `--gate`/`--gate-clear` needs, shared by `_task_gate` and
    `_failing_from_task_gate` so the two keep exactly one copy of them rather
    than two that could drift.
    """
    wide = [g for g in (phase.get("testGate") or []) if isinstance(g, str)]
    meta = assembled.get("meta") if isinstance(assembled, dict) else None
    build = (meta or {}).get("buildCommands") if isinstance(meta, dict) else None
    phase_gate = meta.get("phaseGate") if isinstance(meta, dict) else None
    derived = phase_gate.get("derived") if isinstance(phase_gate, dict) else None
    # THE ONE RESOLVER: the recorded spelling first, a sibling's entry second,
    # the order `derive-phase-gate` reads. The "skipped" reason it returns for
    # a spelling with no `{paths}` is not echoed by `add`.
    shape, owner, _lines = _gate_derive.resolve_shape(phase, build, derived)
    return wide, meta, build, shape, owner


def _task_gate(args, phase, assembled, add_paths, files, mode="gate-only"):
    """`(gate, basis, source)` -- the new task's `tests.gate`, the sentence
    saying which of the three defaults produced it, and the ONE WORD that says
    the same thing to a rule.

    THE WORD IS WHY THE SENTENCE IS NOT ENOUGH. The basis is printed once and
    thrown away, so a narrow gate and a wide one read the same way in the
    manifest afterwards -- and the validator's line about a task carrying its
    phase's gate verbatim could not tell "this project records no path-scoped
    spelling" from "this task named no file", which are the two arms that both
    end in the wide gate and want opposite answers. It offered prose in the
    task's `description` instead, which nothing reads, so an operator who
    followed the advice saw the same line for ever. `source` is that answer as
    data, written to `tests.gateBasis`, in `_manifest_vocab.GATE_BASIS`'s words.

    THE BASIS IS THE POINT AND NOT DECORATION. A narrow gate and a wide one read
    the same way once written, so an operator who is not told which default was
    taken cannot tell them apart without opening the shard -- which is the hand
    edit `commands/task.md` forbids, reached by a route that begins with this
    command reporting nothing. It is returned rather than printed here for
    `_build_phase`'s reason, read the other way round: the value written and the
    value explained have to come out of one derivation.

    THE THREE DEFAULTS, in order:

      1. the task's own `tests.add` paths, in the sibling's spelling. First
         because `commands/init.md`'s invariant is that a derived gate must run
         every case the task promises to author -- a task whose gate never runs
         the case it just wrote has bought a green with nothing behind it.
      2. the task's `files`, in that same spelling, when it names no case.
      3. the phase's `testGate`, which is the wide one.

    THE WIDE ANSWER IS AN ANSWER. A phase whose tasks all carry the wide entry
    has recorded no path-scoped spelling, and there is nothing to read one off:
    narrowing there would be a guess, and `commands/init.md` weighs that trade
    the only way it goes -- a false red is noticed the same day and a false green
    is never noticed at all. So the third default is reached with a reason naming
    what was missing, never with silence.

    EVERY TASK NARROWS ONLY TO WHAT ITS SPELLING TAKES. Arm 2 above asks each
    of `files` `_manifest_phases.slot_takes` for each command of the spelling
    (`_gate_derive.taken_paths`), and hands each command only what its own
    slot takes: a suite always, a source only where that command relates
    sources to their tests in its runner's language, a document, workflow,
    config or fixture file never - a file handed to a slot that cannot take it
    is a gate red before any work. A tdd or regression task left with nothing
    to point at gets the phase's wide gate (`files-no-suite`). A gate-only task
    names no case at all, so a source file
    among its `files` is not evidence the project's suite-running command has
    anything of this task's to run. When
    `mode` is `"gate-only"` and none of `files` is a suite path
    (`_manifest_phases.slot_takes` with no source mode), narrowing to it would point the gate at
    a command that runs nothing this task touched -- a green bought on work
    nobody wrote. The gate is `meta.phaseGate.always` when the plan declares
    one, else the sibling's own shared keys and path-less entries, carried
    through exactly as `_repointed` already leaves them -- never the phase's
    wide `testGate`, which is the wide gate an operator already gets warned
    about running every attempt.

    `seed`'s the only OTHER caller, and this is the version it gets: no
    `--failing-from` arm, on purpose. `_failing_from_task_gate` is that arm's
    entire home, so `seed`'s own call-graph closure (`vf6`'s equality check)
    never comes to read `args.failing_from` at all -- a phase `seed` mints
    has no sibling task yet to point a failed-first gate through in the first
    place.
    """
    if args.gate:
        return list(args.gate), "from --gate", "declared"
    if args.gate_clear:
        # THIS USED TO BE ACCEPTED AND IGNORED. The flag is defined globally, so
        # argparse ACCEPTED it here and
        # nothing read it: `add --gate-clear` reported success and wrote the
        # phase's `testGate` anyway. A flag accepted and ignored is a defect this
        # repo has already hit on other verbs for other flags of the same shape --
        # the operator is told the call succeeded and
        # the value they asked for is not there. The empty gate is a designed
        # state (`_phase_gate`, and `scope --gate-clear` for a task that already
        # exists); creation is where a gate is derived at all, so it is the one
        # place a task could not be given the state without a rescope. It is
        # asked BEFORE the derivation and not instead of a branch inside it: a
        # caller saying nothing should grade this task is answering the question
        # the three defaults below exist to answer, not choosing among them.
        return [], "from --gate-clear", "cleared"
    wide, meta, build, shape, owner = _task_gate_setup(phase, assembled)
    return _ordinary_task_gate(shape, owner, wide, build, add_paths, files,
                               mode, meta, phase)


# A THIN ALIAS, NOT A COPY. The gate runs from the project root and a runner
# need not: pinning each suite a run named onto one tracked path is
# `_evidence_io.pin_suites`, the resolver the full-run post-pass, full-gate's
# learning and the printed remedy read too, so `--failing-from` cannot place
# a name somewhere they would not. See that module for the rules.
_root_spelled_suites = _evidence_io.pin_suites


def _failed_step_entries(steps):
    """The gate entry of every failed step whose runner NAMED its suites, in
    step order, once each -- the recorded `name`, which is the entry the run
    resolved and ran (`_evidence_io.resolved_commands`), so a gate made of
    them re-runs exactly the commands that failed. Which steps count is asked
    of `_evidence_io.named_failing_suites` one step at a time, never a copy
    of its rule."""
    out = []
    for step in steps or []:
        name = step.get("name") if isinstance(step, dict) else None
        if (isinstance(name, str) and name.strip() and name not in out
                and _evidence_io.named_failing_suites([step])):
            out.append(name)
    return out


def _failing_from_task_gate(args, phase, assembled, add_paths, files, mode,
                            failing_row, project=None, runner_aware=False):
    """`(gate, basis, source)` for `add` ALONE -- `_task_gate` plus the
    failed-first `--failing-from` arm, kept in its own function rather than
    folded into `_task_gate` so `seed` (which shares every other arm) never
    reads `args.failing_from` in its own call-graph closure; `vf6` grades that
    closure against `VERB_FLAGS`, and `seed`'s row does not list the flag.

    ASKED BETWEEN `--gate-clear` AND THE THREE ORDINARY DEFAULTS, never
    instead of them: `--gate`/`--gate-clear` still answer first, exactly as
    they do for every other verb. `failing_row` is a CALLER-VALIDATED evidence
    row -- `_failing_from_lookup` already refused the call if it could not be
    one -- so this function does no refusing, only derivation, the same split
    `_locked_retarget` and `_retarget_gate_now` keep for `--gate-drop`/
    `--gate-set`.

    When the row's failed steps NAMED at least one suite
    (`_evidence_io.named_failing_suites`) and the phase has a path-scoped
    spelling to point them through, the gate is those suites UNIONED with this task's own
    `tests.add` paths and the suites its `files` declare (`_task_suite_paths`),
    in the sibling's spelling -- the union because a fix task may still be
    asked to write a NEW case beside the failure it repairs, or edit a suite
    no failure named, and dropping that path would buy a green the task never
    earned.
    Source word `failing-from-run:<runId>` (`_manifest_vocab.GATE_BASIS`'s own
    spelling for it) -- a reader compares the word before the colon and looks
    the runId up, never parsing further.

    A NAMED SUITE THAT CANNOT BE PINNED to one path from the project root
    (`_root_spelled_suites`) narrows nothing, and the gate is the entry of
    each failed step that named one -- the command that ran the failure --
    so the failure this task fixes is always inside its gate. Falling
    through to the ordinary arms instead would narrow to this task's own
    paths and run none of the named failures.

    THE FALL-THROUGH NEVER REACHES AN EMPTY GATE. A row whose failed steps
    named no suite (a tail excerpt is not a list of failing tests), or a
    phase with no path-scoped sibling to narrow through, falls to
    `_ordinary_task_gate` exactly as a call with no `--failing-from` would,
    with the reason it fell through said FIRST in the returned sentence --
    never silence, and never the empty gate as though `--failing-from` were a
    second spelling of `--gate-clear`.
    """
    if args.gate:
        return list(args.gate), "from --gate", "declared"
    if args.gate_clear:
        return [], "from --gate-clear", "cleared"
    wide, meta, build, shape, owner = _task_gate_setup(phase, assembled)
    if not args.failing_from:
        return _ordinary_task_gate(shape, owner, wide, build, add_paths,
                                   files, mode, meta, phase, project,
                                   runner_aware)
    if shape is not None:
        suites = (_evidence_io.named_failing_suites(failing_row.get("steps"))
                  if failing_row else [])
        pinned, why = ((None, None) if not suites
                       else _root_spelled_suites(suites, project or "."))
        if pinned:
            own, declared = _task_suite_paths(add_paths, files)
            union = _union_paths(pinned, own)
            entries, more = _point(shape, build, union, project, runner_aware,
                                   owner, meta)
            return (entries,
                    "narrowed to the suite(s) run %s named as failing, "
                    "union with this task's tests.add paths%s, in %s%s"
                    % (args.failing_from, _declared_clause(declared),
                       _spelled_in(owner), more),
                    "failing-from-run:%s" % (args.failing_from,))
        if not suites:
            why = ("run %s's failed steps named no suite as failing (a tail "
                   "excerpt is not a list of failing tests)"
                   % (args.failing_from,))
        else:
            # THE FAILURE STAYS IN THE GATE. The ordinary arms below would
            # narrow to this task's own tests.add or files, which run none of
            # the suites the run named -- so an unpinnable suite gates on the
            # failed step's own entry, which ran it and failed.
            why = "--failing-from %s: %s" % (args.failing_from, why)
            entries = _failed_step_entries(failing_row.get("steps"))
            if entries:
                return (entries,
                        "%s, so no suite is narrowed to: the gate is the "
                        "entry of each step run %s failed on (%s), which "
                        "runs the named failure" % (why, args.failing_from,
                                                    ", ".join(entries)),
                        "failing-from-run:%s" % (args.failing_from,))
            if wide:
                return (wide,
                        "%s, and run %s recorded no gate entry for its failed "
                        "step, so the gate is the phase's testGate, wide, "
                        "which the run was measured against"
                        % (why, args.failing_from),
                        "failing-from-run:%s" % (args.failing_from,))
    else:
        why = ("no sibling task in %s declares a path-scoped gate entry and "
               "meta.phaseGate.derived.spelling records none, to narrow "
               "--failing-from %s against"
               % (phase.get("id"), args.failing_from))
    gate, basis, source = _ordinary_task_gate(
        shape, owner, wide, build, add_paths, files, mode, meta, phase, project,
        runner_aware)
    return gate, "%s, so falling through: %s" % (why, basis), source


def _expects_red_first(mode, tests_add, fix_task=False):
    """Whether a task with this `mode` and `tests.add` expects a red first. tdd
    says so; a FIX task also has to name a case.

    The one rule both writers of `expectRedFirst` read (`_build_task`, `scope`).
    A fix task is made from a finding, not planned, and the finding often owes
    no case it can place - so it is born tdd with nothing to prove a red by, and
    its submit owes a test command it cannot have. A planned task keeps `true`
    beside an empty `tests.add`: there `_manifest_phases` warns, and the warning
    is the nudge to name the case."""
    return mode == "tdd" and (bool(tests_add) or not fix_task)


def _build_task(task_id, title, args, phase, assembled, failing_row=None,
                project=None, companions=(), runner_aware=False):
    """`(task, unnamed, gateBasis)` -- the new task, fully template-initialized
    (every field from the conventions' New task template, exactly once, in
    _TEMPLATE_KEYS order), the `tests.add` entries that named no file, and the
    sentence saying which default produced `tests.gate`.

    THE TRAILING HALVES ARE RETURNED RATHER THAN PRINTED HERE, and rather than
    re-derived by the caller. This function is the only place that turns
    `--tests-add` into `files`, so it is the only place that knows which entries
    the union could not carry and which paths the gate could be pointed at;
    `_locked_add` is where a sentence reaches the operator. Deriving either
    twice would be two chances for the scope written and the scope explained to
    stop being the same one -- `_build_phase`'s note about its `gate` argument,
    read the other way round.
    """
    risk = args.risk or "low"
    # sonnet is the floor for all fix work; risk high escalates to opus unless
    # the caller chose explicitly (commands/task.md's long-standing rule).
    model = args.model or _model_floor(risk)
    if args.tests_mode is not None:
        mode, kind_note = args.tests_mode, None
    else:
        mode, kind_note = _change_kind_discipline(title, args.description)
    add_paths, unnamed = _tests_add_paths(args.tests_add)
    # `files` BEFORE the gate, because the gate is derived from it. These two
    # were already adjacent and in the wrong order: the copy of `phase.testGate`
    # sat immediately above the parse of `--tests-add`, so the input a narrow
    # gate needs was produced one line too late and thrown away.
    files = _union_paths(_split_csv(args.files), add_paths)
    gate, gate_basis, gate_source = _failing_from_task_gate(
        args, phase, assembled, add_paths, files, mode, failing_row, project,
        runner_aware)
    # THE COMPANIONS JOIN `files` AFTER THE GATE IS DERIVED: a manifest or a
    # lockfile is in scope because the change cannot avoid it, and it is not a
    # path any runner should be pointed at.
    files = _union_paths(files, [c["path"] for c in companions])
    # A DESIGN SOURCE NAMING `:focus`/`:hover` OWES ITS OWN PARITY CASE,
    # synthesized rather than left to the author to remember - never a case
    # that redefines `tests.add`, only one appended after the author's own.
    tests_add = list(args.tests_add or []) + [
        e for e in _interaction_state_parity_entries(files, project)
        if e not in (args.tests_add or [])]
    task = {
        "id": task_id,
        "title": title,
        "status": "pending",
        "description": args.description or "",
        # `tests.add` IS PART OF `files`, and keeping them apart cost a real run 13
        # hand-fixes. A task that names a file in `tests.add` creates it, so a
        # scope that excludes it trips commit-scope on the task's own commit — and the
        # operator who reported it put it plainly: there is no case where the
        # divergence is wanted. Unioned rather than replaced, and the declared order
        # is kept, so a reader still sees what the author typed first.
        #
        # THE PATH THE ENTRY NAMES, NEVER THE ENTRY. An earlier version of this union
        # said "the file it names in `tests.add` BY DEFINITION", and the field is free prose, so what
        # the union copied was usually a sentence: `files` filled with assertions and
        # the permission this union exists to grant was never granted. An entry that
        # names nothing contributes nothing and is reported instead.
        "files": files,
        "tests": {
            "mode": mode,
            "add": tests_add,
            # true iff tdd AND a case is named -- the machine-readable
            # disambiguation of `add`. A tdd task naming no case is an
            # instruction to prove a red with nothing to prove it by, which the
            # validator warns about and a submit cannot satisfy.
            "expectRedFirst": _expects_red_first(mode, tests_add, runner_aware),
            "gate": gate,
            # WHICH ARM PRODUCED THAT LIST, as data rather than as the sentence
            # the report prints and drops. Two arms end in the phase's gate
            # verbatim and they want opposite answers from the validator -- a
            # project with no path-scoped spelling has nothing to narrow with,
            # and a task that named no file does -- so the derivation is the
            # only thing that ever knew, and this is where it says so.
            "gateBasis": gate_source,
        },
        "model": model,
        "skills": _parse_skills(args.skills),
        "risk": risk,
        "blockedBy": _split_csv(args.blocked_by),
        "dependsOn": _split_csv(args.depends_on),
        "attempts": 0,
        "maxAttempts": 3,
        "commit": None,
        "outcome": {"technical": None, "descriptive": None},
        "startedAt": None,
        "completedAt": None,
        "verifiedBy": [],
    }
    # WRITTEN ONLY WHEN ASKED FOR, which is why `outputs` is not in
    # `_TEMPLATE_KEYS`. `area` and `reviewSkill` are absent from the phase
    # template for the same reason one level up: most tasks produce no declared
    # artefact, and an empty list on every task would be a considered answer
    # nobody gave. Absent and `[]` mean the same thing to every reader, so the
    # quieter of the two is the one to write.
    patterns = _split_csv(args.outputs)
    if patterns:
        task["outputs"] = patterns
    if kind_note:
        # THE ONLY PLACE THAT KNOWS: `mode` was derived right here, from
        # `title`/`description`, because the caller named no `--tests-mode` of
        # its own -- so the note explaining the derivation is written here
        # too, rather than re-derived (and risking a second answer) by a
        # caller that only has the finished task to look at.
        task.setdefault("notes", []).append(
            {"at": _utc_stamp.utc_stamp(), "text": kind_note})
    return task, unnamed, gate_basis


def _bug_fix_discipline(bug):
    """`(mode, note)` for the task that fixes `bug`: `regression` and the reason
    when EVERY file the bug names is a test path, else `tdd` and no note.

    A defect in a test file cannot be shown red first -- the corrected test
    passes at HEAD, and "the suite could not run, now it runs" is what the gate
    already proves -- so a tdd task there is cancelled and re-added. A bug naming
    no file is tdd: `all([])` is True and would read "nothing named" as "only
    tests". The test-path reading is `_filed_returns.is_test_path`; the
    red-first helper splits a task's files with a reading of its own
    (`stamp-verification.py`'s `_is_test_path`), which also counts every path
    `tests.add` names.
    """
    files = [str(f) for f in (bug.get("files") or []) if str(f).strip()]
    return _paths_discipline([_vocab._strip_line_suffix(f) for f in files],
                             bug.get("id"))


def _paths_discipline(paths, named_by):
    """`(mode, note)` for a fix whose defect lies in `paths`, as `named_by` (a
    bug or the findings a fix task names) names them: `regression` and the
    reason when every one is a test path, else `tdd` and no note. The one rule
    a bug's fix task and a finding's fix task are both given."""
    if not paths or not all(_fr.is_test_path(p) for p in paths):
        return "tdd", None
    return "regression", (
        "regression, not tdd: every file %s names is a test file (%s), so the "
        "defect is in the test itself and a red-first run at HEAD would pass "
        "with the fixed test; the gate proves it by the suite running"
        % (named_by, ", ".join(paths)))


def _inline_suite_shape(paths):
    """The clause naming `paths` as an inline suite, or None when one of them
    is a suite of the ordinary shape.

    An inline suite is a test file whose cases live in the file they test:
    one with none of the test shapes (`tools/x.py` carrying its own cases), or
    a test-support module (`_filed_returns.is_test_support_path`, e.g.
    `tests/_harness.py`), which sits in a test directory but is no suite a
    runner collects. A file named as a test (`tests/test_x.py`) beside either
    is a suite a red run can lay over HEAD by itself."""
    if not paths or any(_fr.is_test_path(p) and not _fr.is_test_support_path(p)
                        for p in paths):
        return None
    return ("%s %s the task's only test file%s and %s %s own implementation (an "
            "inline suite), so a red run at HEAD would lay the fix over with the "
            "cases"
            % (", ".join(paths), "is" if len(paths) == 1 else "are",
               "" if len(paths) == 1 else "s", "is" if len(paths) == 1 else "are",
               "its" if len(paths) == 1 else "their"))


def _inline_suite_discipline(paths):
    """`(mode, note)` for a task whose `tests.add` names `paths`: `regression`
    and the reason when they are an inline suite (`_inline_suite_shape`), else
    `(None, None)`.

    A red run lays a task's test files over HEAD; an inline suite's copy
    carries the fix with it, so the red-first helper has to split the file's
    test hunks from its code by the definitions they lie in - or, for a
    test-support module, run again at HEAD's copy, where the file's own new
    cases do not exist. That works when the cases sit in test definitions of
    a file outside a test directory and is refused or comes back not red
    otherwise, so red-first is the caller's to ask for and not the default."""
    shape = _inline_suite_shape(paths)
    if shape is None:
        return None, None
    return "regression", (
        "regression by default: %s; pass --tests-mode tdd to ask for the "
        "red-first split of its test hunks" % (shape,))


def _inline_suite_tdd_note(paths):
    """The note for a caller who asked for `tdd` over an inline suite, or
    None: the mode is the caller's answer and stays, and the caller is told,
    in `_inline_suite_shape`'s words, what the red-first helper will meet."""
    shape = _inline_suite_shape(paths)
    if shape is None:
        return None
    return ("tdd as asked: %s; the red-first helper may answer could-not-prove "
            "or not red for it, and --tests-mode regression files without a "
            "red-first proof" % (shape,))


def _sole_file_red_first_warning(mode, files, add_paths, missing):
    """The warning for a `tdd` task whose every `tests.add` case names the one
    file the task declares, or None.

    A red-first run lays the task's test files over HEAD. When the case file
    is also the only file the task declares, the code the cases cover can only
    live in that file (a test-tooling module holding both the scan and its
    cases), so the copy laid over HEAD carries the fix with it and the cases
    cannot be red there. Said at `add` and `scope`, before any attempt, while
    the mode can still change; a warning and not a refusal, because the file
    may still be new work. A file absent from the checkout (`missing`) is
    left out: at HEAD it does not exist, so its cases are red by absence."""
    if mode != "tdd" or not add_paths:
        return None
    declared = _union_paths(files, add_paths)
    if len(declared) != 1 or declared[0] in (missing or []):
        return None
    return ("WARNING: %s is the only file this tdd task declares and also where "
            "its tests.add cases live, so red-first cannot be proven there: a "
            "run at HEAD lays the fix over with the cases and they pass. If "
            "the file already holds the code they cover, set --tests-mode "
            "regression (`scope <id> --tests-mode regression`) before any "
            "attempt; otherwise declare the source file beside it."
            % (declared[0],))


# A signal word counts only as the title's first word, which is also where a
# conventional-commit type (`docs:`, `refactor(scope):`) sits. Anywhere else
# the same word is ordinary vocabulary of a feature ("Add comments to posts").
_REFACTOR_HEAD = re.compile(
    r"^\W*(refactor(?:ing)?|restructur(?:e|ing)|reorgani[sz](?:e|ing)|"
    r"renam(?:e|ing)|extract(?:ing)?|simplif(?:y|ying)|clean[- ]?up|"
    r"harden(?:ing)?|deduplicat(?:e|ing))\b", re.IGNORECASE)
_CONFIG_HEAD = re.compile(
    r"^\W*(config(?:uration)?|docs?|typo|formatting|lint(?:ing)?|chore|"
    r"bump)\b", re.IGNORECASE)


def _change_kind_discipline(title, description):
    """`(mode, note)` for a task whose caller named no `--tests-mode` of its
    own: `init.md`'s mode rule, read off the task's own TITLE rather than
    left to a planner's guess. `regression` when the title's first word names
    a behaviour-preserving change (refactor/restructure/cleanup/hardening),
    `gate-only` when it names a config/docs/mechanical change, else `tdd`.
    The note names the word that chose the arm, so a wrong arm is visible.
    `description` is accepted and not read: a scan of free text turned any
    feature mentioning a comment or a document into a gate-only task with no
    red-first. A task whose title does not lead with a signal word is assumed
    to add or change behaviour, because "no mode named" is not "no behaviour
    change".

    This is the DEFAULT, not an opt-in: a bug (`_bug_fix_discipline`), a
    `--fixes` target (`_fix_task_args`'s `_paths_discipline`) or an inline
    suite (`_inline_suite_discipline`) each settle `tests_mode` from a
    stronger signal before this is ever reached, and an explicit
    `--tests-mode` the caller typed always wins over all four -- this is
    only asked when none of them had an answer."""
    head = _REFACTOR_HEAD.search(title or "")
    if head:
        return "regression", (
            "regression, not tdd: no mode was named and the title leads "
            "with '%s', a behaviour-preserving change" % head.group(1))
    head = _CONFIG_HEAD.search(title or "")
    if head:
        return "gate-only", (
            "gate-only, not tdd: no mode was named and the title leads "
            "with '%s', a config/docs/mechanical change" % head.group(1))
    return "tdd", (
        "tdd by default (init.md's mode rule): no mode was named and the "
        "title leads with no refactor or config word, so it adds or "
        "changes observable behaviour")


def _bug_for_add(assembled, bug_id):
    """`(bug, refusal)` -- the open bug `add --bug` names, or why it cannot."""
    bug = next((b for b in (assembled.get("bugs") or [])
                if isinstance(b, dict) and b.get("id") == bug_id), None)
    if bug is None:
        return None, ("[audit-task] --bug %s names no bug of this plan. "
                      "Nothing written." % (bug_id,))
    if bug.get("status") in ("fixed", "wontfix", "not_a_bug"):
        return None, ("[audit-task] --bug %s is %s; a closed bug takes no fix "
                      "task. Nothing written." % (bug_id, bug.get("status")))
    # ONE BUG, ONE LIVE TASK. The link is written into both halves by this
    # write, so a bug already naming a live task would be repointed and that
    # task's `bugId` left naming a bug that no longer names it back.
    owner = _mio.tasks_by_id(assembled).get(bug.get("taskId")) \
        if bug.get("taskId") else None
    if isinstance(owner, dict) and owner.get("status") not in _mio.TERMINAL:
        return None, ("[audit-task] --bug %s is already being fixed by %s "
                      "(status %s); one bug has one live task - run it with "
                      "/audit:run %s, or cancel it first. Nothing written."
                      % (bug_id, owner.get("id"), owner.get("status"),
                         owner.get("id")))
    return bug, None


# --- record paths: the index, every shard, the journal, the evidence ---------------
# The set and its membership test are `_invariants.record_rels` and
# `_invariants.is_record_path` - the one definition, which integrate-task.py and
# commit-task-work.py read as well. It lives in that helper because an entry point
# may not import another; nothing here composes a list of its own.
def _record_rels(assembled, phase, mpath, project):
    """Git-root-relative paths that are RECORD, not work, for this plan's git
    root: `_invariants.record_rels` over the working index."""
    return _invariants.record_rels(mpath, phase, project,
                                   _invariants.git_root_for(assembled, project))


# --- what a fix task's scope is built from -----------------------------------------
# A review finding names its file in free text: `a.tsx, b.tsx, c.tsx`, `X.tsx:4 and
# Y.tsx:71`, `lib/a.ts:291-294,308`. The driver used to cut that at the first colon,
# so a fix task covered one file of several and was widened by hand every time.
_FINDING_PATH = re.compile(r"^[\w@.\-/\[\]()]+\.[A-Za-z][A-Za-z0-9]*$")
_ASKS_FOR_TEST = re.compile(
    r"\b(?:add|write|create|introduce|cover|include)\b[^.;\n]{0,60}?"
    r"\b(?:tests?|specs?|test cases?)\b", re.IGNORECASE)
# What ends the lone test ask. A resolution is test-only on POSITIVE evidence: it
# opens by asking for a test and is one clause, with nothing after the test noun
# phrase that joins a second thing to it. This pattern lists the joins - a
# comma or semicolon, a sentence stop, a spaced dash or an opening parenthesis,
# a conjunction or subordinator (`and`, `then`, `while`, `so`, `when`, ...) and a
# modal (`should`, `must`) - and not the verbs of a change, which no list can
# close. So a resolution carrying any join is read as asking for more than a test
# and stays at tdd whatever its verb: a verb nobody listed ("then relocate the
# prop") cannot turn it test-only. What it cannot see is a second ask with no
# join at all ("Add a test for X relocate the prop"); that reads as test-only.
# The price of the join list erring wide is a lone test ask read as tdd, which
# the caller overrides with --tests-mode.
_CLAUSE_JOIN = re.compile(
    r"[,;]|[:.!?](?:\s|$)|\s[-\u2013\u2014]+\s|\s\(|"
    r"\b(?:and|then|also|but|plus|after|before|while|so|because|since|once|"
    r"until|when|whenever|if|which|whereas|instead|too|should|must|needs?|"
    r"will|would|can|could|may|might|has\s+to|have\s+to|ought)\b",
    re.IGNORECASE)
_STYLESHEET_EXTENSIONS = ("css", "scss", "sass", "less", "styl")
# A tests.add clause is one line a reader scans, not the resolution reprinted.
_CLAUSE_LIMIT = 160
# The first sentence of a resolution: up to a sentence stop followed by a space
# or the end, or a semicolon - a stop inside a file name is not one.
_FIRST_SENTENCE = re.compile(r"(.+?)(?:[.!?](?:\s|$)|;)")


def _only_asks_for_test(resolution):
    """True when the resolution opens by asking for a test and is nothing but
    that ask: the behaviour it names already exists, so the test passes at HEAD
    and no red run can be taken of it. It needs positive evidence - the text
    opens with the test ask and holds no clause join (`_CLAUSE_JOIN`) once a
    closing stop is dropped - so a resolution that continues past the test in
    any verb, and one that asks for a test only after saying something else, are
    not test-only. A continuation carrying no join at all is not seen."""
    text = " ".join(str(resolution or "").split()).lstrip(" -*`\"'")
    text = text.rstrip(" .!?`\"'")
    return bool(_ASKS_FOR_TEST.match(text)) and not _CLAUSE_JOIN.search(text)


# A resolution that owes no behaviour change, on its own EXPLICIT word and
# nothing else (`no code change`, `no change needed`). Wording about a comment
# or a docstring is deliberately not read: "Update the loop to match the
# docstring" and "Fix the retry bug noted in the comment" both name one and ask
# for code, so any rule over those nouns takes a real fix for a comment edit and
# drops its red-first. A comment edit inside a source file stays tdd, born with
# no `expectRedFirst` for want of a case (`_expects_red_first`) - the safe side.
# The caller overrides either way with --tests-mode.
_NO_CODE_CHANGE = re.compile(
    r"\bno\s+(?:code|source)\s+changes?\b|"
    r"\bno\s+changes?\s+(?:is\s+|are\s+)?(?:needed|required|necessary)\b",
    re.IGNORECASE)


def _says_no_code_change(resolution):
    """True when the resolution says outright that no code changes
    (`_NO_CODE_CHANGE`). Such a fix has no case to write and no red to show, and
    a tdd task born for it owes a test command it cannot have."""
    return bool(_NO_CODE_CHANGE.search(" ".join(str(resolution or "").split())))


def _finding_paths(text):
    """The paths a finding's `file` text names, in order, once each, with no line
    suffix. A token is a path when it is a path-shaped word with an alphabetic
    extension, so `308` (the tail of a line list), `and` and `e.g.` name nothing.

    A `path:symbol` spelling, or a line written with a letter before its number,
    names the path before the colon: a
    reviewer pointing at a function writes `usage_ledger.py:read_cost_state`, and
    the whole token is not path-shaped, so it used to name nothing at all. Only
    the head is read, and only when it is path-shaped on its own - a drive letter
    (`C:/repo/a.py`) has no extension before its colon and still names nothing."""
    out = []
    for token in re.split(r"[\s,;]+", str(text or "")):
        token = token.strip("`'\"").rstrip(".:")
        path = _vocab._strip_line_suffix(token)
        if not _FINDING_PATH.match(path) and ":" in path:
            path = path.split(":", 1)[0]
        if _FINDING_PATH.match(path) and path not in out:
            out.append(path)
    return out


def _scope_paths(entry):
    """The paths a finding's `file` text names that can be a `files` entry - the
    ones `_fix_scope` scopes a fix task onto, and the only ones that count when
    asking whether a finding named a path at all."""
    return [p for p in _finding_paths(entry.get("file")) if not _path_problems([p])]


def _pathless_refusal(targets, files, project, records=()):
    """The refusal for `--fixes` findings whose `file` text names no path a task
    can be scoped to, or None. A fix task scoped to nothing by accident is refused
    edit by edit by the plan gate, so it is not made: each such finding is named
    with the text it carried, and with what each word it did name resolved to
    (`_resolve_finding_path`). A path the caller named in `files` is a scope of its
    own, so nothing is refused then.

    A FINDING NAMING ONLY A RECORD PATH (`records`) is bare too, and for the same
    reason: `_fix_scope` drops a record path rather than scoping a task onto it,
    so a finding whose `file` named nothing else has nothing left."""
    if files:
        return None
    bare = [e for e in targets if not _fix_scope([e], project, records)["paths"]]
    if not bare:
        return None
    return ("[audit-task] --fixes names finding(s) whose `file` text names no path "
            "to scope a task to: %s. A fix task with no files is refused edit by "
            "edit by the plan gate, so none was made. Name the path with --files "
            "(the flag `scope --files` takes) alongside --fixes, or fix the "
            "finding's `file`. Nothing written."
            % ("; ".join("%s (file: %r)%s" % (
                e.get("id"), e.get("file"),
                "".join(" - " + _unresolved_sentence(p, c) for p, c
                        in _fix_scope([e], project, records)["unresolved"]))
                for e in bare),))


def _runnerless_test_note(targets, project, gate, basis, fixes, records=()):
    """The note for a fix task that owes a test but whose gate names no test
    runner, else None: the findings whose resolution asks for a test (or, failing
    those, all of `fixes` when the scope holds a test path) and why the gate has
    none - `basis`, the sentence the gate derivation gave for its own choice.
    Which runner a test belongs to is `_gate_derive`'s to say, so a gate it reads
    a runner off is never noted."""
    scope = _fix_scope(targets, project, records)
    owed = scope["asksForTest"] or (
        list(fixes) if any(_fr.is_test_path(p) for p in scope["paths"]) else [])
    if not owed or any(_gate_derive.entry_runner(e) for e in gate):
        return None
    return ("no test runner in this task's gate for the test %s asks for: the "
            "gate is %s, derived as %s; name the runner with `retarget "
            "--gate-set`, or the test will have nothing that runs it"
            % (", ".join(owed), gate or "empty", basis))


def _colocated_test(project, path):
    """The test file a source `path` would have beside it - `Why.test.tsx` for
    `components/Why.tsx` - when its directory already holds a `.test.` or `.spec.`
    file, which is the repo showing where its tests live; else None. Never a
    guess at a convention the directory does not show.

    A STYLESHEET HAS NO TEST BESIDE IT: `report.test.css` is test-shaped by name
    and runs nowhere, and a fix task once carried it as its red-first case."""
    head, _, base = path.rpartition("/")
    stem, dot, ext = base.rpartition(".")
    folder = os.path.join(project, *head.split("/")) if head else project
    if not dot or ext.lower() in _STYLESHEET_EXTENSIONS or not os.path.isdir(folder):
        return None
    if not any(".test." in n or ".spec." in n for n in os.listdir(folder)):
        return None
    return "%s%s.test.%s" % (head + "/" if head else "", stem, ext)


_UNTRACKED_DIRS = ("node_modules", "__pycache__")


def _tracked_files(project):
    """The project's files as repo-relative POSIX paths: `git ls-files` when the
    directory is a checkout, else a walk that skips dot-directories and the
    dependency and bytecode folders - a tree with no git still has paths a
    finding can name."""
    try:
        done = subprocess.run(["git", "-C", project, "ls-files", "-z"],
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    except OSError:
        done = None
    if done is not None and done.returncode == 0 and done.stdout:
        # `ls-files` prints from its cwd, the project: said so to the pair.
        hc = _loader.load_hooks_config(modname="audit__config")
        return [hc.git_to_plan(p, project, project, cwd=project)
                for p in done.stdout.decode("utf-8", "replace").split("\0") if p]
    walked, top = [], project.rstrip(os.sep)
    for base, dirs, names in os.walk(project):
        dirs[:] = sorted(d for d in dirs
                         if not d.startswith(".") and d not in _UNTRACKED_DIRS)
        head = base[len(top):].strip(os.sep).replace(os.sep, "/")
        walked.extend("%s/%s" % (head, n) if head else n for n in sorted(names))
    return walked


def _resolve_finding_path(path, project, tracked):
    """The repo-relative paths a path a finding names can mean: `[path]` when it
    exists from the project root as written, else every tracked file it is the
    tail of (`manifest/_manifest_io.py` for `plugins/audit/scripts/manifest/...`).
    `tracked` is a one-item list holding the listing once it has been needed, so
    a finding whose paths all exist never lists the tree."""
    if os.path.exists(os.path.join(project, *path.split("/"))):
        return [path]
    if not tracked:
        tracked.append(_tracked_files(project))
    return [t for t in tracked[0] if t.endswith("/" + path)]


def _unresolved_sentence(path, candidates):
    """Why a path a finding names was not written to `files`: the candidates it
    matched, or that it matched no file."""
    if candidates:
        return ("%s matches %d tracked files (%s) and is not written; name the "
                "one meant with `scope --files`"
                % (path, len(candidates), ", ".join(candidates)))
    return "%s matches no tracked file and is not written" % (path,)


def _fix_scope(targets, project, records=()):
    """`{"paths", "newTests", "asksForTest", "unplaced", "unresolved",
    "droppedRecords", "byFinding", "testOnly"}` for the findings `--fixes` names (`byFinding`
    is each finding's own `{id, paths, resolution, placed}`, the test placed for
    it or None, which its tests.add clause is written from): every path they name
    that can be a `files` entry, each resolved to an existing repo-relative path
    (`_resolve_finding_path`; a word that resolves to several, or to none and is
    not a test file still to be written, is in `unresolved` as `(word,
    candidates)` instead); the new test files - those a finding names that do
    not exist yet, and the one a finding's RESOLUTION asks for, placed beside
    its source when the directory shows where tests live; and the findings that
    ask for a test the repo gives no place for. A test file the resolution
    names that exists is scoped too, so the task carries the test it is asked
    to add. The prose reading is confined to the resolution - the sentence that
    says what to do - and only ever defaults a mode the caller did not pick.

    A WORD THAT RESOLVES TO A RECORD PATH (`records` - the manifest pair, the
    journal, the evidence) IS DROPPED, not scoped: the finding's own file was the
    phase's shard, a journal row or an evidence file once, and a fix task is this
    phase's own WORK, not the record the phase keeps of every task's work -
    declaring it would have every later verb that rewrites the record read as
    this task's own change (`stamp-verification`'s evidence write, the next
    task's journal row). `droppedRecords` names each one, once, so the caller's
    notes can say why it is missing rather than leave it looking forgotten."""
    paths, asking, unresolved, tracked, dropped = [], [], [], [], []
    by_finding = []
    for entry in targets:
        mine = []
        for word in _scope_paths(entry):
            found = _resolve_finding_path(word, project, tracked)
            if len(found) == 1:
                mine.append(found[0])
            elif not found and _fr.is_test_path(word):
                mine.append(word)
            elif (word, found) not in unresolved:
                unresolved.append((word, found))
        for word in _finding_paths(entry.get("resolution")):
            if _path_problems([word]) or not _fr.is_test_path(word):
                continue
            found = _resolve_finding_path(word, project, tracked)
            if len(found) == 1 and found[0] not in mine:
                mine.append(found[0])
        mine, kept = [], mine
        for p in kept:
            if _invariants.is_record_path(p, records):
                if p not in dropped:
                    dropped.append(p)
            else:
                mine.append(p)
        paths.extend(p for p in mine if p not in paths)
        by_finding.append({"id": str(entry.get("id")), "paths": mine,
                           "resolution": entry.get("resolution"), "placed": None})
        if _ASKS_FOR_TEST.search(str(entry.get("resolution") or "")):
            asking.append((str(entry.get("id")), mine))
    exists = lambda p: os.path.exists(os.path.join(project, *p.split("/")))
    new_tests = [p for p in paths if _fr.is_test_path(p) and not exists(p)]
    unplaced, placed_for = [], {}
    for fid, mine in asking:
        if any(_fr.is_test_path(p) for p in mine):
            continue
        placed = next((t for t in (_colocated_test(project, p) for p in mine)
                       if t and not exists(t)), None)
        if placed is None:
            unplaced.append(fid)
            continue
        placed_for[fid] = placed
        if placed not in new_tests:
            new_tests.append(placed)
    by_finding = [dict(f, placed=placed_for.get(f["id"])) for f in by_finding]
    return {"paths": paths + [t for t in new_tests if t not in paths],
            "newTests": new_tests, "unplaced": unplaced,
            "asksForTest": [fid for fid, _m in asking],
            "testOnly": bool(targets) and all(
                _only_asks_for_test(e.get("resolution")) for e in targets),
            "unresolved": unresolved, "droppedRecords": dropped,
            "byFinding": by_finding}


def _unit_runner_paths(phase, assembled, project, declared):
    """`{runner: [suite path, ...]}` - the unit runners of `phase`'s gate shape
    and the declared suite paths each would be pointed at; {} when the gate has
    no shape to read. A fix task asks it so a new test outside a runner's
    include gets that runner's config as a companion."""
    _w, _m, build, shape, _o = _task_gate_setup(phase, assembled)
    if shape is None:
        return {}
    suite_paths = [p for p in declared if _phases.is_suite_path(p)]
    got, _n = _gate_derive.paths_by_runner(shape, build, suite_paths, project)
    return dict((r, ps) for r, ps in got.items()
                if r in _gate_derive.UNIT_RUNNERS and ps)


def _named_for(suite, source):
    """Whether `suite` is named for `source` - `test_x.py` or `x_test.py` for
    `x.py`, a hyphen read as the underscore an importable name needs, and
    `x.test.<ext>` or `x.spec.<ext>` for any `x.<ext>` (a ui part's suite). Only
    ever asked to choose AMONG the suites already reached."""
    stem = source.rsplit("/", 1)[-1].rsplit(".", 1)[0]
    base = suite.rsplit("/", 1)[-1]
    importable = stem.replace("-", "_")
    return (base in ("test_%s.py" % importable, "%s_test.py" % importable)
            or base.startswith((stem + ".test.", stem + ".spec.")))


# A document is read by prose lints and by the checks that name it, not by a
# case written first: its fix task has no red to show. `.txt` is left out: a
# requirements list or a build file is a source there, not prose.
_DOCUMENT_EXTENSIONS = (".md", ".rst", ".adoc", ".yml", ".yaml")
# What may name a document as a check that reads it: code and scripts, not data.
_CHECK_EXTENSIONS = (".py", ".mjs", ".js", ".cjs", ".ts", ".sh")


def _is_document(path):
    return path.lower().endswith(_DOCUMENT_EXTENSIONS)


def _read_text(project, rel):
    """The file's text, or None when it cannot be read - a file that vanished
    between `git ls-files` and the read is no evidence either way."""
    try:
        with open(os.path.join(project, *rel.split("/")), encoding="utf-8",
                  errors="replace") as fh:
            return fh.read()
    except OSError:
        return None


def _loaded_by_constant(text):
    """The `*.py` basenames a suite hands to a loader call through a module-level
    string constant (`DRIVER = "drive-phase.py"` ... `load_script(DRIVER, ...)`),
    which `_affected_tests._refs` does not see: it reads a literal argument only.
    The callee test is that module's own (`_is_loader`), so a constant that only
    reaches a path join names nothing loaded."""
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError):
        return set()
    constants = {}
    for node in tree.body:
        if (isinstance(node, ast.Assign) and isinstance(node.value, ast.Constant)
                and isinstance(node.value.value, str)
                and node.value.value.endswith(".py")):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    constants[target.id] = node.value.value
    loaded = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and _affected._is_loader(node.func):
            for arg in list(node.args) + [k.value for k in node.keywords]:
                if isinstance(arg, ast.Name) and arg.id in constants:
                    loaded.add(constants[arg.id].replace("\\", "/")
                               .rsplit("/", 1)[-1])
    return loaded


def _names_file(text, base):
    """Whether `text` holds `base` as a whole quoted string, or the last segment
    of one (`"ui/panel/x.js"`) - a mention in a comment is not a reference."""
    return re.search(r"""["'/]%s["']""" % re.escape(base), text) is not None


def _checks_naming(project, document):
    """The tracked code and script files that name `document` by its file name
    as a quoted string, sorted - the checks that read it, as far as a name can say
    so; the document itself is never its own check."""
    base = document.rsplit("/", 1)[-1]
    found = []
    for rel in sorted(_tracked_files(project)):
        if rel == document or not rel.lower().endswith(_CHECK_EXTENSIONS):
            continue
        text = _read_text(project, rel)
        if text is not None and _names_file(text, base):
            found.append(rel)
    return found


def _suites_for(project, sources):
    """`(suites, unmapped)` - `{source: (suite, basis)}` for each declared source
    an existing suite tests, and `[(source, why)]` for each it cannot say.

    THE MAPPING IS THE AFFECTED-TEST ARM'S, asked rather than re-written: a `.py`
    source goes through `_affected_tests._python_arm` with only the TEST files as
    graph nodes, so a suite is reached when it imports or loads the source
    itself, never through a helper in between; a suite that hands the file name
    to a loader through a module constant counts as loading it
    (`_loaded_by_constant`). Several reaching it is answered by the one named for
    it, else not answered. Any other source is tested by the test
    `_colocated_test` places beside it when that file already exists, else by the
    one test file that names it as a quoted string (a ui part a suite reads),
    else by the one of several named for it (`x.test.mjs` for `x.js`). A DOCUMENT
    is mapped by the test beside it alone: a README is named by half the suites,
    and a name is a mention there, not a test. What nothing reaches is returned
    unmapped with the reason - a suite is never guessed from a name alone."""
    suites, unmapped = {}, []
    texts = None
    for source in sources:
        if texts is None:
            read = dict((rel, _read_text(project, rel))
                        for rel in _tracked_files(project) if _fr.is_test_path(rel))
            texts = dict((rel, t) for rel, t in read.items() if t is not None)
        if source.endswith(".py"):
            tests = dict((rel, t) for rel, t in texts.items() if rel.endswith(".py"))
            reached = dict(_affected._python_arm([source], tests))
            base = source.rsplit("/", 1)[-1]
            for rel, text in sorted(tests.items()):
                if rel not in reached and base in _loaded_by_constant(text):
                    reached[rel] = ("python: it hands %s to a loader through a "
                                    "module constant" % (base,))
            named = [s for s in sorted(reached) if _named_for(s, source)]
            pick = (sorted(reached) if len(reached) == 1 else named
                    if len(named) == 1 else [])
            if pick:
                suites[source] = (pick[0], reached[pick[0]])
            elif reached:
                unmapped.append((source, "%d suites import it and none is named "
                                 "for it (%s)" % (len(reached),
                                                  _output.some_of(sorted(reached)))))
            else:
                unmapped.append((source, "no test file imports or loads it"))
            continue
        beside = _colocated_test(project, source)
        if beside and os.path.isfile(os.path.join(project, *beside.split("/"))):
            suites[source] = (beside, "the test beside it")
            continue
        if _is_document(source):
            unmapped.append((source, "a document: a name in a test is a mention, "
                             "not a test of it"))
            continue
        base = source.rsplit("/", 1)[-1]
        naming = sorted(rel for rel, t in texts.items() if _names_file(t, base))
        named = [s for s in naming if _named_for(s, source)]
        pick = naming if len(naming) == 1 else named if len(named) == 1 else []
        if pick:
            suites[source] = (pick[0], "the test file that names %s" % (base,))
        elif naming:
            unmapped.append((source, "%d test files name it and none is named for "
                             "it (%s)" % (len(naming), _output.some_of(naming))))
        else:
            unmapped.append((source, "no test sits beside it and no test file "
                             "names it"))
    return suites, unmapped


def _condensed(resolution):
    """The resolution's first sentence, whitespace folded and capped at a word
    boundary - the half of a tests.add clause after the path."""
    text = " ".join(str(resolution or "").split())
    head = _FIRST_SENTENCE.match(text)
    text = (head.group(1) if head else text).rstrip(" .;:")
    if len(text) > _CLAUSE_LIMIT:
        text = text[:_CLAUSE_LIMIT].rsplit(" ", 1)[0] + " ..."
    return text


def _fix_clauses(by_finding, suites):
    """`(clauses, bare)` - one `<test path>: <resolution>` per finding, and the
    ids of the findings no test path was found for. A finding's test is the one
    it names, else the one placed for it, else the suite of its first source
    that has one; never a source and never a stylesheet."""
    clauses, bare = [], []
    for finding in by_finding:
        own = [p for p in finding["paths"] if _fr.is_test_path(p)
               and p.rsplit(".", 1)[-1].lower() not in _STYLESHEET_EXTENSIONS]
        mapped = [suites[p][0] for p in finding["paths"] if p in suites]
        candidates = own + ([finding["placed"]] if finding["placed"] else []) + mapped
        if not candidates:
            bare.append(finding["id"])
            continue
        test = candidates[0]
        said = _condensed(finding["resolution"]) or "the fix for %s" % finding["id"]
        clause = "%s: %s" % (test, said)
        if clause not in clauses:
            clauses.append(clause)
    return clauses, bare


def _leads_with_test(by_finding):
    """Whether every finding's `file` text LEADS with a test file - the first
    path it names, where a reviewer puts the defect.

    WHERE THE FIX LIVES CHOOSES THE MODE. A finding that a case passes
    without the fix is a fix to that case: the red-first helper lays the
    task's test files over HEAD's code, and HEAD's code is the code the fix
    leaves alone, so a strengthened test passes there and the red cannot be
    shown that way. The lead and not every path, because such a finding
    names the source the case drives beside it, and reading every path would
    turn each fix whose source is named first into regression too."""
    return bool(by_finding) and all(
        f.get("paths") and _fr.is_test_path(f["paths"][0]) for f in by_finding)


def _fix_task_args(args, targets, project, fixes, records=()):
    """`(args, notes)` for a task fixing the findings `targets` (`fixes`, their
    ids): `args` copied, widened onto every path the findings name, with the
    discipline they ask for when the caller picked none, and the notes that
    say why. `add --fixes` and a batch task's `fixes` both come through here.

    A FIX TASK IS SCOPED FROM ITS FINDINGS. A finding naming a test file that
    does not exist yet, or whose resolution says to add a test, is a red-first
    task with that file as its case. One whose `file` text leads with a test
    file is a fix to that test (`_leads_with_test`) and is regression, its red
    shown by mutation. Otherwise the mode is the one a bug's fix
    task is given (`_paths_discipline`): regression when every path is a test,
    else tdd - a fix task used to default to gate-only, and a finding asking
    for a new test was handed a gate that could not run it. Gate-only is the
    caller's to ask for, except where the finding owes no case on its own
    evidence: every file a document with no test of its own, or every
    resolution saying outright "no code change" (`_says_no_code_change`).
    Wording about a comment is not read.

    EACH DECLARED SOURCE BRINGS THE SUITE THAT TESTS IT (`_suites_for`), and the
    task carries one tests.add clause per finding (`_fix_clauses`) unless the
    caller wrote its own or asked for gate-only: a red-first task with no case
    gave its executor nothing to write, and a test it could not declare stopped
    it for a scope widening."""
    scope = _fix_scope(targets, project, records)
    args = argparse.Namespace(**vars(args))
    sources = [p for p in scope["paths"] if not _fr.is_test_path(p)]
    suites, unmapped = _suites_for(project, sources)
    added = []
    for source in sources:
        suite = suites.get(source, (None,))[0]
        if suite and suite not in scope["paths"] and suite not in added:
            added.append(suite)
    args.files = list(args.files or []) + scope["paths"] + added
    notes = []
    if scope["paths"]:
        notes.append("scope: %s, every path the finding(s) %s name"
                     % (", ".join(scope["paths"]), ", ".join(fixes)))
    notes.extend("scope: %s, the suite that tests %s (%s)" % (suites[s][0], s,
                                                              suites[s][1])
                 for s in sources if s in suites)
    notes.extend("no suite: %s - %s; name the one that tests it with `scope "
                 "--files`, none was guessed" % (s, why)
                 for s, why in unmapped if not _is_document(s))
    documents = [s for s, _why in unmapped if _is_document(s)]
    for document in documents:
        checks = _checks_naming(project, document)
        notes.append("no suite: %s - a document, so no test of it is inferred; %s"
                     % (document, "the files that name it, the checks that read it, "
                        "are %s" % _output.some_of(checks) if checks else
                        "nothing names it as a file name in any test, tool or script"))
    if scope["droppedRecords"]:
        notes.append("scope: dropped %s, named by the finding(s) %s but a "
                     "record this commit already carries beside the task's own "
                     "files, not a task's own work"
                     % (", ".join(scope["droppedRecords"]), ", ".join(fixes)))
    notes.extend("scope: " + _unresolved_sentence(w, c)
                 for w, c in scope["unresolved"])
    if scope["unplaced"]:
        notes.append(
            "the resolution of %s asks for a test, but names no test file and "
            "its directory shows no test convention to place one by; name the "
            "case with `scope --tests-mode %s --tests-add \"<path>: <what it "
            "asserts>\"`" % (", ".join(scope["unplaced"]),
                             "regression" if scope["testOnly"] and
                             args.tests_mode is None else "tdd"))
    if args.tests_mode is None and scope["testOnly"]:
        args.tests_mode = "regression"
        notes.append(
            "regression, not tdd: %s only ask%s for a test over behaviour the "
            "code already has, so the new test passes at HEAD and cannot be "
            "shown red first; prove it by mutation - break the line it covers, "
            "watch it fail, restore"
            % (", ".join(fixes), "s" if len(fixes) == 1 else ""))
    elif args.tests_mode is None and scope["newTests"]:
        args.tests_mode = "tdd"
        notes.append("tdd, not gate-only: %s is a test the finding(s) ask for "
                     "that does not exist yet" % ", ".join(scope["newTests"]))
    elif args.tests_mode is None and _leads_with_test(scope["byFinding"]):
        args.tests_mode = "regression"
        notes.append(
            "regression, not tdd: %s lead%s with the test file %s, so the fix "
            "lives in the test - a red run lays the strengthened test over "
            "HEAD's code, which the fix does not change, so it has nothing to "
            "go red against; show the red by mutation - break the line the "
            "case covers, watch it fail, restore"
            % (", ".join(fixes), "s" if len(fixes) == 1 else "",
               ", ".join(sorted(set(f["paths"][0]
                                    for f in scope["byFinding"])))))
    elif args.tests_mode is None and sources and len(documents) == len(sources):
        args.tests_mode = "gate-only"
        notes.append(
            "gate-only, not tdd: every file %s names is a document (%s) with no "
            "test of its own, so there is no case to write first and no red to "
            "show; the gate the task carries is its check"
            % (", ".join(fixes), ", ".join(documents)))
    elif args.tests_mode is None and targets and all(
            _says_no_code_change(e.get("resolution")) for e in targets):
        args.tests_mode = "gate-only"
        notes.append(
            "gate-only, not tdd: every resolution of %s says outright that no "
            "code changes, so there is no case to write first and no red to "
            "show; the gate the task carries is its check" % ", ".join(fixes))
    elif args.tests_mode is None:
        args.tests_mode, note = _paths_discipline(scope["paths"], ", ".join(fixes))
        if note:
            notes.append(note)
    if args.tests_add or args.tests_mode == "gate-only":
        return args, notes
    clauses, bare = _fix_clauses(scope["byFinding"], suites)
    named = [c.split(": ", 1)[0] for c in clauses]
    clauses.extend("%s: red-first case for %s" % (p, ", ".join(fixes))
                   for p in scope["newTests"] if p not in named)
    args.tests_add = clauses
    if bare:
        notes.append("no tests.add clause for %s: no test file is named, placed "
                     "or mapped for it; name the case with `scope --tests-add "
                     "\"<path>: <what it asserts>\"`" % ", ".join(bare))
    return args, notes


# The two kinds of change that take a path rather than a name: the task deletes
# or renames a file, so every importer of it breaks - the one reach an edit that
# keeps the path does not have. `start` reads them back off the task's notes.
_REMOVAL_KINDS = ("delete", "rename")


def _introduces_intent(values):
    """`(intent, refusal)` for `--introduces`: `dependency:<name>` (repeatable),
    `user-strings`, and `delete:<path>` / `rename:<path>` (repeatable). Anything
    else is refused by name rather than ignored - an unrecognised kind of change
    owes no companion, and silence would say it does."""
    deps, strings, removes, bad = [], False, [], []
    for raw in _split_csv(values):
        kind, _sep, rest = raw.partition(":")
        rest = rest.strip()
        if raw == "user-strings":
            strings = True
        elif kind == "dependency" and rest:
            deps.append(rest)
        elif kind in _REMOVAL_KINDS and rest:
            path = _vocab._strip_line_suffix(rest)
            problems = _path_problems([path])
            if problems:
                bad.extend(problems)
            else:
                removes.append((path, kind))
        else:
            bad.append(repr(raw))
    if bad:
        return None, ("[audit-task] --introduces takes `dependency:<name>` (the flag "
                      "may repeat for several), `user-strings`, or `delete:<path>` "
                      "/ `rename:<path>` for a file the task removes, not %s. "
                      "Nothing written." % (", ".join(bad),))
    return {"dependencies": deps, "userStrings": strings, "removes": removes}, None


def _removal_notes(intent, stamp, held=()):
    """The dated notes recording each delete or rename `--introduces` names
    that `held` (the paths already recorded) does not; `start` reads them as
    `removes` and demands each file's importers."""
    return [{"at": stamp, "removes": path, "how": how,
             "text": "this task %ss %s, so each file importing it is a reader "
                     "start demands" % (how, path)}
            for path, how in (intent or {}).get("removes") or []
            if path not in held]


def _removed_paths(node):
    """The paths a task has recorded that it deletes or renames, in order."""
    return _note_paths(node, "removes")


def _companions_for(project, files, intent, tests_by_runner=None):
    """`(companions, notes)` - `_scope_companions.derive` over `files`, once for the
    kinds `--introduces` named and once per runner for the test paths that runner is
    gated on. Each companion is `{"path", "kind", "basis"}`; a path already in
    `files` is not returned."""
    companions, notes = [], []
    asks = [dict(intent or {})] + [{"tests": paths, "runner": runner}
                                   for runner, paths in sorted((tests_by_runner or {}).items())]
    for ask in asks:
        if not (ask.get("dependencies") or ask.get("userStrings") or ask.get("tests")):
            continue
        ask["files"] = list(files)
        got = _scope_companions.derive(ask, project)
        for item in got["companions"]:
            if item["path"] not in [c["path"] for c in companions]:
                companions.append(item)
        notes.extend(got["notes"])
    return companions, notes


def _companion_basis(companions):
    """One sentence per companion, joined: the basis a journal row and a report
    line carry, because a path added without its reason is a guess."""
    return "; ".join("companion %s (%s): %s" % (c["path"], c["kind"], c["basis"])
                     for c in companions)


def _fixes_targets(assembled, phase, fixes, files, project, records=()):
    """`(findings, None)` - the review findings `--fixes` names, each of the new
    task's own phase and naming no task yet - or `(None, refusal)` naming every
    one that is not. A finding of another phase would key an exception the task's
    landing is never asked about, and one already naming a task belongs to it.
    A finding whose `file` names no path is refused too, unless the caller's own
    `files` give the task a scope (`_pathless_refusal`) - and a finding naming
    only a record path (`records`) is exactly that: nothing to scope a task onto."""
    if not fixes:
        return [], None
    own = dict((str(f.get("id")), f) for f in
               ((phase.get("review") or {}).get("findings") or [])
               if isinstance(f, dict))
    found, bad = [], []
    for fid in fixes:
        entry = own.get(fid)
        if entry is None:
            elsewhere = [str(ph.get("id")) for ph, _i in _finding_hits(assembled, fid)]
            bad.append("%s is %s" % (fid, "a finding of %s, not of %s"
                                     % (", ".join(elsewhere), phase.get("id"))
                                     if elsewhere else "no finding of %s"
                                     % (phase.get("id"),)))
        elif entry.get("fixTask"):
            bad.append("%s already names %s as its fix task" % (fid,
                                                                entry["fixTask"]))
        else:
            found.append(entry)
    if bad:
        return None, ("[audit-task] --fixes names only findings of the task's own "
                      "phase that name no fix task yet: %s. Nothing written."
                      % ("; ".join(bad),))
    refusal = _pathless_refusal(found, list(files), project, records)
    if refusal:
        return None, refusal
    return found, None


def _locked_add(args, project, config, mpath, title, out):
    """Everything between acquire and release: read, allocate, mutate, write,
    validate-from-disk, roll back on findings, journal, report."""
    try:
        raw_index = _mio.read_json(mpath)
        assembled = _mio.load_manifest(mpath)
    except Exception as exc:
        out("[audit-task] cannot read/assemble manifest: %s" % exc)
        return E_USAGE
    if not isinstance(assembled, dict) or not isinstance(raw_index, dict):
        out("[audit-task] manifest root is not an object")
        return E_USAGE

    vm = _validator()
    pre_findings, _pre_w = vm.validate(assembled)
    if pre_findings:
        # Refusing BEFORE the write is what tells "your add broke it" apart
        # from "it was broken when you arrived" -- the rollback below is
        # reserved for the first.
        out("[audit-task] the manifest is already invalid -- nothing "
            "written; fix these first:")
        for line in pre_findings:
            out("FINDING: " + line)
        return E_INVALID

    phase_basis = []
    phase = _resolve_phase(assembled, args.phase, out,
                           _id_shape.current_branch(os.path.dirname(os.path.abspath(mpath))),
                           phase_basis)
    if isinstance(phase, int):
        return phase
    phase_id = phase.get("id")
    typed_mode = args.tests_mode

    # `add` reads `--gate-clear` now, so it owes the same refusal the other
    # two verbs give -- asked HERE, in their position: after the target is
    # resolved and before the first mutation.
    contradiction = _gate_contradiction(args)
    if contradiction:
        out(contradiction)
        return E_USAGE
    # ...and so does the one about what a `--files` entry may be. It was measured
    # on `scope`, but this verb writes the same field into the same index off the
    # same flag, so the refusal belongs to the FLAG rather than to the verb that
    # met the defect.
    refusal = _files_refusal(_split_csv(args.files), project)
    if refusal:
        out(refusal)
        return E_USAGE
    refusal = _outputs_refusal(_split_csv(args.outputs))
    if refusal:
        out(refusal)
        return E_USAGE
    intent, refusal = _introduces_intent(args.introduces)
    if refusal:
        out(refusal)
        return E_USAGE
    failing_row = None
    if args.failing_from:
        failing_row, refusal = _failing_from_lookup(project, mpath, phase,
                                                    args.failing_from)
        if refusal:
            out(refusal)
            return E_USAGE
    fixes = _split_csv(args.fixes)
    records = _record_rels(assembled, phase, mpath, project) if fixes else ()
    targets, refusal = _fixes_targets(assembled, phase, fixes,
                                      _split_csv(args.files), project, records)
    if refusal:
        out(refusal)
        return E_USAGE

    bug_note = None
    if args.bug:
        bug, refusal = _bug_for_add(assembled, args.bug)
        if refusal:
            out(refusal)
            return E_USAGE
        if args.tests_mode is None:
            # The caller's own --tests-mode is an answer; only the default
            # follows from the bug's files.
            args = argparse.Namespace(**vars(args))
            args.tests_mode, bug_note = _bug_fix_discipline(bug)

    fix_notes = []
    if fixes:
        args, fix_notes = _fix_task_args(args, targets, project, fixes, records)
    # A tdd mode the caller typed over an inline suite stays theirs; the note
    # saying what the red-first helper will meet is printed with the add as
    # well as kept on the task.
    tdd_note = None
    if args.tests_mode is None:
        inline_mode, inline_note = _inline_suite_discipline(
            _tests_add_paths(args.tests_add)[0])
        if inline_mode:
            args = argparse.Namespace(**vars(args))
            args.tests_mode = inline_mode
            fix_notes = fix_notes + [inline_note]
    elif args.tests_mode == "tdd":
        tdd_note = _inline_suite_tdd_note(_tests_add_paths(args.tests_add)[0])
        fix_notes = fix_notes + ([tdd_note] if tdd_note else [])
    declared = _union_paths(_split_csv(args.files), _tests_add_paths(args.tests_add)[0])
    by_runner = _unit_runner_paths(phase, assembled, project, declared) if fixes else {}
    companions, companion_notes = _companions_for(project, declared, intent, by_runner)
    task_id = _allocate_id(assembled, phase_id, _mint_suffix(mpath, assembled))
    mode_before_build = args.tests_mode
    task, unnamed_add, gate_basis = _build_task(task_id, title, args, phase,
                                                assembled, failing_row,
                                                project, companions,
                                                runner_aware=bool(fixes))
    # THE GATE AS WRITTEN, whichever arm produced it: a `--gate` typed by hand
    # and an entry re-pointed off a sibling are the same list on disk.
    gate_refusal = (_gate_write_refusal(task["tests"]["gate"], assembled,
                                        project, "tests.gate")
                    or _gate_runs_refusal(task["tests"]["gate"], assembled,
                                          project, "tests.gate"))
    if gate_refusal:
        out(gate_refusal)
        return E_USAGE
    gate_refusal = (_files_gate_refusal(task, phase, assembled)
                    or _owed_case_gate_refusal(task_id, phase, task,
                                               _OWED_CASE_WRITE_REMEDY)
                    or _unnamed_case_refusal(
                        task_id, task,
                        _mode_basis(typed_mode, mode_before_build, title,
                                    args.description), project))
    if gate_refusal:
        out(gate_refusal)
        return E_USAGE
    if fixes:
        bare_runner = _runnerless_test_note(targets, project, task["tests"]["gate"],
                                            gate_basis, fixes, records)
        fix_notes = fix_notes + ([bare_runner] if bare_runner else [])
    for text in fix_notes + ([_companion_basis(companions)] if companions else []):
        task.setdefault("notes", []).append({"at": _utc_stamp.utc_stamp(), "text": text})
    removals = _removal_notes(intent, _utc_stamp.utc_stamp())
    if removals:
        task.setdefault("notes", []).extend(removals)
    task.setdefault("notes", []).extend(
        _declared_reader_notes(project, config, mpath, task))
    if args.bug:
        # RECIPROCAL, in this one write: the validator refuses a task naming a
        # bug whose taskId does not name the task back.
        task["bugId"] = args.bug
        bug["status"] = "in_progress"
        bug["taskId"] = task_id
    if bug_note:
        task.setdefault("notes", []).append({"at": _utc_stamp.utc_stamp(), "text": bug_note})
    if fixes:
        # ONE WRITE, BOTH HALVES: the task's `fixes` and each finding's
        # `fixTask`, which is what lets the task close `not-asked` under
        # `review.perTask: phase` - and a link either half lacked would end it.
        task["fixes"] = list(fixes)
        for entry in targets:
            entry["fixTask"] = task_id
    # THE STAT IS OF THE FILE THE SUFFIX POINTS AT, NOT OF THE ENTRY'S OWN
    # SPELLING. A schema-legal `a/b.py:12-34` is a real, existing `a/b.py`, and
    # `os.path.exists` asked of the raw string can only ever say no -- reporting
    # a file that IS on disk as `_not_on_disk_note`'s "nothing on disk answers
    # for" would make the one advisory an operator is asked to trust wrong about
    # the declaration it was just given. `missing` still carries the entry AS
    # DECLARED, so the note names exactly what the caller typed.
    missing = [f for f in task["files"]
               if not os.path.exists(os.path.join(project,
                                                   _vocab._strip_line_suffix(f)))]

    phase.setdefault("tasks", []).append(task)
    fidx = assembled.setdefault("fileIndex", {})
    for fpath in task["files"]:
        # By the PATH, which is what the validator and the plan gate match on -
        # a `:line-range` suffix is part of the declaration, not of the row.
        entry = fidx.setdefault(_vocab._strip_line_suffix(fpath), [])
        if task_id not in entry:
            entry.append(task_id)
    # v0.37 A4, at THIS write site too: reused from _panel_write, scoped to
    # the target phase -- the one shard this add writes anyway.
    healed = _panel_write._heal_phase_status({"phases": [phase]})
    if args.dry_run:
        return _dry_run_report(args, out, vm, assembled, task, phase_id, gate_basis,
                               missing, unnamed_add, project, mpath)

    snap = _snapshot(_write_paths(project, mpath, raw_index, phase_id))
    try:
        written = _write_add(project, mpath, raw_index, assembled, phase_id,
                             bool(task["files"]),
                             index_fields=("bugs",) if args.bug else ())
    except Exception as exc:
        _restore(snap)
        out("[audit-task] write failed -- manifest restored: %s" % exc)
        return E_INVALID
    written_manifest = {}
    try:
        written_manifest = _mio.load_manifest(mpath)
        findings, warnings = vm.validate(written_manifest)
    except Exception as exc:
        findings, warnings = ["cannot re-read the written manifest: %s"
                              % exc], []
    if findings:
        _restore(snap)
        out("[audit-task] REFUSED: the add would leave the manifest invalid "
            "-- every written file rolled back, nothing kept:")
        for line in findings:
            out("FINDING: " + line)
        return E_INVALID

    jres = _journal_add(project, config, mpath, task_id, phase_id, title,
                        healed, _companion_basis(companions))
    # The inline-suite note above already says this about a file of that shape,
    # so the one line is printed once.
    sole_file_warning = (None if tdd_note else _sole_file_red_first_warning(
        task["tests"]["mode"], task["files"],
        _tests_add_paths(task["tests"].get("add"))[0], missing))
    waiting = _waiting_on(assembled, task)
    index_note = _index_dirty_note(written, mpath, project, phase_id)
    git_root = os.path.abspath(os.path.join(project,
                                            (config or {}).get("gitRoot") or "."))
    branch_note = _phase_branch_note(git_root, phase, cwd=git_root)
    # `start`'S READER QUESTION, ASKED HERE where it can still be answered -
    # the same set, in the same words, so a task is not added in silence and
    # refused hours later when the drive starts it. A warning: the add stands.
    unanswered, unread = _unanswered_readers(project, config, mpath, task)
    if args.as_json:
        result = {"ok": True, "id": task_id, "phase": phase_id,
                  "unansweredReaders": _unanswered_rows(unanswered),
                  "readersUnsearched": unread,
                  "phaseBasis": phase_basis[0] if phase_basis else None,
                  "title": title, "task": task, "written": written,
                  "healed": healed,
                  # GROUPED HERE TOO. One line per rule with its count and every
                  # id named - the human branch below has grouped these since a
                  # plan put nineteen identical advisories under every write, and
                  # this block went on carrying one per item into whatever reads
                  # it. Nothing is elided: the cap is for an eye that can rerun
                  # with `--verbose`, and this reader cannot.
                  "warnings": _wg.collapse_machine(warnings, written_manifest),
                  "filesNotOnDisk": missing,
                  "redFirstWarning": sole_file_warning,
                  # THE SAME ACCOUNT AS DATA: WHICH `tests.add` entries the `files` union
                  # could not carry. A machine surface that reported only the
                  # resulting `files` would show a scope with nothing wrong
                  # with it and no way to tell that a case file is outside it.
                  "testsAddNamingNoFile": list(unnamed_add),
                  # Which of the three defaults the gate came from. `add-phase`
                  # spells the same fact with the same key, because a reader
                  # comparing a phase's basis with a task's is comparing one
                  # kind of answer.
                  "testGateBasis": gate_basis,
                  "companions": companions,
                  "companionNotes": companion_notes,
                  "gateDirectories": _gate_directory_notes(
                      project, task["tests"]["gate"], assembled.get("meta")),
                  "ready": not waiting, "waitingOn": waiting}
        result.update(jres)
        result.update(stdin_notes_key(args))
        result.update(project_basis_key(args))
        result.update(_index_dirty_key(index_note))
        result.update(_phase_branch_key(branch_note))
        result.update(_acceptance_key(task.get("description")))
        out(json.dumps(result, indent=2, sort_keys=True))
        return 0
    out("[audit-task] %s added to %s -- %s" % (task_id, phase_id, title))
    for pb in phase_basis:
        out("  phase: %s -- of the running %s, the one whose branch %s is checked out"
            % (pb["phase"], ", ".join(pb["inProgress"]), pb["branch"]))
    out("  tests.mode %s  model %s  risk %s  skills %s"
        % (task["tests"]["mode"], task["model"], task["risk"],
           json.dumps(task["skills"])))
    if tdd_note:
        out("  NOTE: " + tdd_note)
    # The basis rides every gate line, narrow or wide, exactly as it does under
    # `add-phase`: the entries alone cannot tell a scope this command derived
    # from a scope it inherited, and an operator who cannot tell reads the shard
    # to find out.
    out("  gate: %s (%s)"
        % (", ".join(task["tests"]["gate"]) if task["tests"]["gate"]
           else "none", gate_basis))
    for line in _gate_directory_notes(project, task["tests"]["gate"],
                                      assembled.get("meta")):
        out(line)
    _say_acceptance_reading(task.get("description"), out)
    if not task["tests"]["gate"]:
        # `scope`'s and `retarget`'s rule at the third write site: an empty gate is
        # a designed state and silence over it reads as breakage. It is printed off
        # the STATE here rather than off a change, because a creation has no prior
        # state to have moved from - and it fires whether the empty gate came from
        # `--gate-clear` or was inherited from a phase that has none, since a
        # reader of the report cares which state the task is in and not which
        # route reached it.
        out(_empty_task_gate_note(False))
    if task["files"]:
        out("  files: %d (fileIndex updated)" % len(task["files"]))
    for item in companions:
        out("  companion: %s -- %s" % (item["path"], item["basis"]))
    for note in companion_notes:
        out("  companion note: %s" % (note,))
    unnamed_note = _unnamed_add_note(unnamed_add)
    if unnamed_note:
        out(unnamed_note)
    missing_note = _not_on_disk_note(project, missing)
    if missing_note:
        out(missing_note)
    if sole_file_warning:
        out(sole_file_warning)
    for row in healed:
        out("  healed: %s" % _panel_write._fmt_change(row))
    for line in _unanswered_warning(task_id, unanswered, unread):
        out(line)
    # Grouped, not one line per item: a plan whose phases carry no area tag put
    # nineteen identical advisories under every `add`, and what they buried was
    # the line about THIS task. `--json` keeps every warning - see `result` above,
    # which is a machine surface and does not read.
    for line in _wg.collapse(warnings, written_manifest):
        out("WARNING: " + line)
    if not jres.get("journaled") and jres.get("journaledWhy") == "failed":
        out(_not_journaled_line(jres, "the task.add row"))
    out("  written: %s" % ", ".join(written))
    if index_note:
        out(index_note)
    if branch_note:
        out(branch_note)
    for line in _readiness_lines(waiting, task_id):
        out(line)
    return 0


def _dry_run_report(args, out, vm, assembled, task, phase_id, gate_basis, missing,
                    unnamed_add, project, mpath):
    """`add --dry-run`: the task built, the plan validated IN MEMORY, nothing written.

    THE SAME VALIDATOR THE REAL ADD RE-READS FROM DISK, over the same assembled
    plan it would have written, so a finding here is the finding the write would
    have rolled back on. Nothing is journaled and no file is touched; the id is
    the one the allocator would take now, under the lock this call holds, and a
    later real call allocates afresh.
    """
    findings, warnings = vm.validate(assembled)
    if args.as_json:
        if findings:
            for line in ["[audit-task] DRY RUN: the add would leave the manifest "
                         "invalid -- nothing written"] + ["FINDING: " + f
                                                          for f in findings]:
                out(line)
            return E_INVALID
        result = {"ok": True, "dryRun": True, "id": task["id"], "phase": phase_id,
                  "task": task, "written": [], "testGateBasis": gate_basis,
                  "filesNotOnDisk": missing,
                  "testsAddNamingNoFile": list(unnamed_add),
                  "warnings": _wg.collapse_machine(warnings, assembled)}
        result.update(project_basis_key(args))
        result.update(_acceptance_key(task.get("description")))
        out(json.dumps(result, indent=2, sort_keys=True))
        return 0
    if findings:
        out("[audit-task] DRY RUN: %s would leave the manifest invalid -- nothing "
            "written:" % (task["id"],))
        for line in findings:
            out("FINDING: " + line)
        return E_INVALID
    out("[audit-task] DRY RUN: would add %s to %s -- %s; nothing written, and the "
        "plan validates with it" % (task["id"], phase_id, task["title"]))
    out("  gate: %s (%s)" % (", ".join(task["tests"]["gate"]) or "none", gate_basis))
    _say_acceptance_reading(task.get("description"), out)
    if task["files"]:
        out("  files: %s" % ", ".join(task["files"]))
    for note in (_unnamed_add_note(unnamed_add), _not_on_disk_note(project, missing)):
        if note:
            out(note)
    for line in _wg.collapse(warnings, assembled):
        out("WARNING: " + line)
    return 0


# --- cancel: finished, but not done ---------------------------------------------
# ca (v0.40): a phase or task can end without landing — the feature was
# dropped, the approach abandoned — and until this verb the only way to say so
# was to hand-edit the manifest. Three things then went unrecorded, every time:
# WHY (the reason lived in somebody's memory), WHEN (no stamp), and THAT IT
# HAPPENED AT ALL (no journal row). The verb writes all three through the same
# lock / write / validate-from-disk / roll-back path `add` uses.


def _find_target(assembled, tid):
    """(kind, node, phase) for a task or phase id, or (None, None, None).

    Phases are swept first and in full, because a phase can be cancelled before
    it has a single task and `_mio.iter_tasks` yields nothing for such a phase.
    The task sweep then takes its owning phase from the pair rather than tracking
    it in an enclosing loop -- that phase is the third return value, and the one
    `_locked_cancel` writes the shard for."""
    for ph in (assembled.get("phases") or []):
        if isinstance(ph, dict) and ph.get("id") == tid:
            return "phase", ph, ph
    for ph, t in _mio.iter_tasks(assembled):
        if t.get("id") == tid:
            return "task", t, ph
    return None, None, None


def _cancel_task(task, reason, now):
    """Mark one task cancelled, and return the start marker it carried, which
    a cancel spends as a close does. The reason goes where the report already
    reads from — outcome.descriptive — so it shows up in the detail row
    without a field invented for it, and `completedAt` is the moment it
    stopped being work rather than the moment it landed (it never landed)."""
    spent = _spend_start_marker(task)
    task["status"] = "cancelled"
    if not task.get("completedAt"):
        task["completedAt"] = now
    outcome = task.get("outcome")
    if not isinstance(outcome, dict):
        outcome = {}
    prefix = "Cancelled: %s" % reason
    prev = (outcome.get("descriptive") or "").strip()
    outcome["descriptive"] = ("%s (was: %s)" % (prefix, prev)) if prev else prefix
    task["outcome"] = outcome
    return spent


def _spend_start_marker(task):
    """Take the start marker off `task` and return it, or None. Apart from
    the close's and the cancel's own writes: the marker is one account of one
    start, merged whole on its own (`_manifest_merge`), not a field of the
    status change that spends it."""
    return task.pop(_scoped_commit.START_SNAPSHOT_KEY, None)


def _drop_start_records(git_root, markers):
    """Drop from this clone the start records `markers` name, after the write
    that took them off the plan: dropped first, a failed write would leave a
    marker naming nothing. A record that cannot be removed is said on stderr,
    beside a `--json` answer rather than inside it, and decides nothing - no
    marker names it any more."""
    for marker in markers:
        if marker is None:
            continue
        why = _scoped_commit.drop_start_record(git_root, marker)
        if why:
            sys.stderr.write("[audit-task] %s\n" % (why,))


def _release_findings(assembled, tids):
    """`(phase_ids, changes)` after taking each id in `tids` off every finding
    that names it as its fix task and carries no commit, in every phase -
    mutating those phases' reviews in place.

    A CANCELLED TASK FIXES NOTHING, and a finding still naming it is refused by
    `add --fixes` and by the drive's `--answer fix` alike, so the finding was
    stranded until a hand edit. A finding a commit already settled keeps its fix
    task: the pair is the record of the fix and what the tally counts. Every
    phase is read, as `_unresolve_findings` reads them, because `move` rewrites
    a finding's `fixTask` to the task's new id and leaves the finding in the
    phase that reviewed it."""
    phase_ids, changes = [], []
    for ph in (assembled.get("phases") or []) if tids else ():
        review = ph.get("review") if isinstance(ph, dict) else None
        listed = review.get("findings") if isinstance(review, dict) else None
        if not isinstance(listed, list):
            continue
        findings, freed = list(listed), []
        for i, was in enumerate(listed):
            if not isinstance(was, dict) or was.get("commit") \
                    or not was.get("fixTask") or was.get("fixTask") not in tids:
                continue
            entry = dict(was)
            entry.pop("fixTask")
            findings[i] = entry
            freed.append({"id": was.get("id"), "field": "fixTask",
                          "from": was.get("fixTask"), "to": None})
        if freed:
            ph["review"] = dict(review, findings=findings)
            phase_ids.append(ph.get("id"))
            changes.extend(freed)
    return phase_ids, changes


def _locked_cancel(args, project, config, mpath, tid, reason, out):
    try:
        raw_index = _mio.read_json(mpath)
        assembled = _mio.load_manifest(mpath)
    except Exception as exc:
        out("[audit-task] cannot read/assemble manifest: %s" % exc)
        return E_USAGE
    vm = _validator()
    pre_findings, _w = vm.validate(assembled)
    if pre_findings:
        out("[audit-task] the manifest is already invalid -- nothing written; "
            "fix these first:")
        for line in pre_findings:
            out("FINDING: " + line)
        return E_INVALID

    kind, node, phase = _find_target(assembled, tid)
    if kind is None:
        out("[audit-task] no task or phase with id %r in %s" % (tid, mpath))
        return E_USAGE
    status = (_mio.effective_phase_status(node) if kind == "phase"
              else node.get("status"))
    if status in ("done", "cancelled"):
        # Terminal is terminal. Re-writing a finished item's status here would
        # rewrite history with no record of what it said before - and a phase's
        # done is derived, so its stored status is not the one to ask.
        out("[audit-task] %s is already %s -- terminal work is not re-decided "
            "by this verb (edit the manifest deliberately if it is wrong)"
            % (tid, status))
        return E_USAGE

    now = _utc_stamp.utc_stamp()
    # `{"id": ..., "was": <the status it held>}` per cascaded task, not a bare
    # id. The journal row spells the cascade as `changes`, whose entries are
    # id/field/from/to, and `was` is the `from` -- read BEFORE `_cancel_task`
    # overwrites it, because afterwards every one of them says `cancelled` and
    # the fact is gone from the manifest as well as from the row.
    cascade = []
    stub_claim = False
    spent = []
    if kind == "task":
        spent.append(_cancel_task(node, reason, now))
    else:
        node["status"] = "cancelled"
        prev = (node.get("summary") or "").strip()
        line = "Cancelled: %s" % reason
        node["summary"] = ("%s %s" % (prev, line)).strip() if prev else line
        # A claim on a finished phase is stale (the validator says so).
        node.pop("claim", None)
        raw_index, stub_claim = _drop_stub_claims(raw_index, [tid])
        # ...and the work still open inside it goes with it: a pending task
        # under a dropped phase is a task /audit:next would still offer.
        for t in (node.get("tasks") or []):
            if isinstance(t, dict) and t.get("status") not in ("done", "cancelled"):
                cascade.append({"id": t.get("id"), "was": t.get("status")})
                spent.append(_cancel_task(
                    t, "phase %s cancelled: %s" % (tid, reason), now))

    cascaded = _cascade_ids(cascade)
    freed_in, released = _release_findings(
        assembled, [tid] if kind == "task" else cascaded)
    phase_id = phase.get("id")
    phase_ids = [phase_id] + [p for p in freed_in if p != phase_id]
    snap = _snapshot([path for pid in phase_ids
                      for path in _write_paths(project, mpath, raw_index, pid)])
    try:
        written = []
        for pid in phase_ids:
            for rel in _write_add(project, mpath, raw_index, assembled, pid,
                                  False, index_changed=stub_claim
                                  and pid == phase_id):
                if rel not in written:
                    written.append(rel)
    except Exception as exc:
        _restore(snap)
        out("[audit-task] write failed -- manifest restored: %s" % exc)
        return E_INVALID
    written_manifest = {}
    try:
        written_manifest = _mio.load_manifest(mpath)
        findings, warnings = vm.validate(written_manifest)
    except Exception as exc:
        findings, warnings = ["cannot re-read the written manifest: %s" % exc], []
    if findings:
        _restore(snap)
        out("[audit-task] REFUSED: the cancel would leave the manifest invalid "
            "-- every written file rolled back, nothing kept:")
        for line in findings:
            out("FINDING: " + line)
        return E_INVALID

    jres = _journal_cancel(project, config, mpath, kind, tid, phase_id,
                           reason, cascade, released)
    index_note = _index_dirty_note(written, mpath, project, phase_id)
    git_root = os.path.abspath(os.path.join(project,
                                            (config or {}).get("gitRoot") or "."))
    _drop_start_records(git_root, spent)
    branch_note = _phase_branch_note(git_root, phase, cwd=git_root)
    # The phase's claim was dropped above, so the lock a start took for it goes too.
    lock_note = (_release_start_lock(git_root, phase_id)
                 if kind == "phase" else None)
    if args.as_json:
        result = {"ok": True, "id": tid, "kind": kind, "phase": phase_id,
                  "reason": reason, "at": now, "cascaded": cascaded,
                  "releasedFindings": [c["id"] for c in released],
                  "written": written,
                  "warnings": _wg.collapse_machine(warnings, written_manifest)}
        result.update(jres)
        result.update(stdin_notes_key(args))
        result.update(project_basis_key(args))
        result.update(_index_dirty_key(index_note))
        result.update(_phase_branch_key(branch_note))
        result["phaseLockReleased"] = lock_note
        out(json.dumps(result, indent=2, sort_keys=True))
        return 0
    out("[audit-task] %s %s cancelled -- %s" % (kind, tid, reason))
    if cascaded:
        out("  also cancelled inside it: %s" % ", ".join(cascaded))
    if released:
        out("  free for a new fix task (`add --fixes`): %s"
            % ", ".join("%s" % (c["id"],) for c in released))
    for line in _wg.collapse(warnings, written_manifest):
        out("WARNING: " + line)
    if not jres.get("journaled") and jres.get("journaledWhy") == "failed":
        out(_not_journaled_line(jres, "the %s.cancel row" % kind))
    out("  written: %s" % ", ".join(written))
    if index_note:
        out(index_note)
    if branch_note:
        out(branch_note)
    if lock_note:
        out(lock_note)
    return 0


def _cascade_ids(cascade):
    """The ids out of a cascade, in order, skipping an entry that has none.

    Spelled once because the summary sentence, the human line, the `--json`
    block and the journal row all want the same list and had it filtered
    inline in each place."""
    return [c["id"] for c in cascade if c.get("id")]


def _journal_cancel(project, config, mpath, kind, tid, phase_id, reason,
                    cascade, released=()):
    """The `task.cancel` / `phase.cancel` row: why the work stopped, and what
    stopped with it.

    A FINDING THE CANCEL RELEASED rides `changes` too, as the field that moved
    (`fixTask`, from the cancelled task to none) - `_release_findings` hands the
    entries in that shape already.

    THE REASON RIDES BOTH the summary and the details -- a trail that records the
    state change and not the why answers the wrong question a month later -- and
    that half is a decision recorded in `_journal_io.DETAILS_KEYS` beside the key
    rather than something this writer chose.

    THE CASCADE RIDES `changes`, AN EXISTING KEY RATHER THAN A NEW ONE. A phase
    cancel closes every task still open inside it, and those ids used to be
    handed over as `details.cascaded`, which is not on the allow-list: written,
    dropped in silence, and believed by everything reading the document instead
    of the row. Both repairs were available and only one of them adds vocabulary.
    A cascaded task is a FIELD OF THE PLAN THAT MOVED -- `status`, from what it
    held to `cancelled` -- which is exactly what a `changes` entry says, so the
    allow-list already carries a bounded shape for it: the list capped at
    `MAX_CHANGES` with `truncated` set when the cut happens, and every value
    clipped to `MAX_VALUE_CHARS`. `repair-commits.py` made the same move for the
    same reason ("`changes`, not an invented key"), and a second capped-list
    mechanism beside that one would be a second expression of one rule that
    every reader after it has to learn separately. The row also carries nothing
    new: the summary already names the same ids verbatim in the same committed
    file, and a task id names neither a machine nor a person.

    `cancelledId` IS NOT WRITTEN, which is the same argument from the other end.
    It was handed over for a phase cancel and dropped, and it was redundant the
    whole time -- `_find_target` returns a phase as its own owning phase, so
    `phase_id` IS the cancelled id there and the row already said it. Putting a
    key on the allow-list to carry a string another key already carries is a
    committed row growing for nothing, which is the direction CWE-532 lies in.
    """
    summary = "%s cancelled: %s" % (tid, reason)
    ids = _cascade_ids(cascade)
    if ids:
        summary += " (also %s)" % ", ".join(ids)
    details = {"phaseId": phase_id, "reason": reason}
    if kind == "task":
        details["taskId"] = tid
    if released:
        summary += " (released %s)" % ", ".join(
            "%s" % (c["id"],) for c in released)
    changes = [{"id": c["id"], "field": "status",
                "from": c["was"], "to": "cancelled"}
               for c in cascade if c.get("id")] + list(released)
    if changes:
        details["changes"] = changes
    return _journal_row(project, config, mpath, "%s.cancel" % kind, summary,
                        details)


# --- start: the promotion the plan gate reads ------------------------------------
# `add` writes `status: "pending"`, `startedAt: null`, `attempts: 0`, and
# `hooks/_config.in_progress_task_map` -- the map `hooks/require-plan.py` resolves
# an allowed path through -- skips every task whose status is not `in_progress`.
# So a task added to a phase that is ALREADY RUNNING is born in a
# state where its own declared files are refused on the first Edit, and the only
# way out was the hand edit `commands/task.md` forbids: `/audit:run <taskId>`
# promotes AND spawns, so there was no way to promote without running. Driven and
# confirmed; a field report measured two executors returning zero edits, each
# having spent a subagent's budget, both refused on a path their task's `files`
# declared.
#
# WIDENING THE MAP TO READ `pending` IS THE OTHER REPAIR, AND IT WAS REJECTED. That
# map has three consumers -- `require-plan.py`, `remind-tdd.py` (which reads its
# `testsMode`) and `_config.in_progress_files` -- so one edit there would open, in
# one move, every file declared by every pending task in the running phase. That
# deletes the per-task narrowing the plan gate's decision order exists for, which
# `tests/test_require_plan.py` pins and `require-plan.py` reasons
# from. The narrowing is the guard; the missing half was a verb.
_DEFAULT_MAX_ATTEMPTS = 3           # conventions' New task template


def _attempt_ceiling(task):
    """The `maxAttempts` this task records, or the template's default.

    `bool` is excluded for `_manifest_io.recorded_attempt`'s reason: `True` is an
    `int` in Python, so a manifest carrying `maxAttempts: true` would otherwise
    read as a ceiling of one. A missing, non-integer or non-positive value is not
    a ceiling anybody set, so the template default answers for it -- refusing
    every start on a hand-edited manifest instead would put this verb out of
    reach exactly where the hand edit it replaces has already been used.
    """
    value = (task or {}).get("maxAttempts")
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        return _DEFAULT_MAX_ATTEMPTS
    return value


def _start_task(task, now):
    """Promote one task to running; returns the three values it held before.

    THE FIELDS ARE THE ONES `reference/execute-task.md`'s STEP 2 NAMES -- it
    sets `task.status = "in_progress"`, stamps `startedAt`, and does
    `task.attempts += 1` -- because this verb is the promotion that step
    prescribes in place of a hand edit. A writer that stamped anything the step
    does not name would make two records of one run disagree depending on which
    route promoted the task.

    `startedAt` IS RE-STAMPED ON A RE-START, which is what step 2 says the
    promotion does. It is not self-evidently the right field semantics -- the
    usage `window` attribution reads `startedAt`/`completedAt` as the task's
    whole lifetime, so a re-stamp narrows the window a previous attempt sat in --
    but that is a question about the prescription, and answering it differently
    here in silence is how one field comes to mean two things.

    THE FIRST START IS KEPT BESIDE IT, not in it: `timing.firstStartedAt` is
    set by the first start this verb makes and never moved by a later one
    (`_task_timing.first_start`), so a reader that needs the task's whole
    window reads that field and `startedAt` keeps the meaning step 2 gives it.
    A task promoted by a hand edit, or started before the field existed, has
    no first start recorded until this verb starts it, and a summary of it
    names the field as missing rather than borrowing `startedAt`.

    THE STAMP IS `_filed_returns.next_start_at`'s, not `now` as read: a start's
    `startedAt` is its identity to every place that keys by start, at
    one-second resolution, so a re-start inside the second of the start it
    replaces is moved to the second after it rather than taking that start's
    key - and with it that start's filed return, drive marks and brief.

    THE PRIOR VALUES ARE READ BEFORE THE WRITE, for `_locked_cancel`'s reason one
    verb over: afterwards every one of them says `in_progress`, and the `from`
    half of the journal row is gone from the manifest as well as from the row.
    """
    was = {"status": task.get("status"),
           "attempts": _mio.recorded_attempt(task),
           "startedAt": task.get("startedAt"),
           "blockedReason": task.get("blockedReason")}
    task["status"] = "in_progress"
    task["startedAt"] = _fr.next_start_at(was["startedAt"], now)
    task["timing"] = _timing.first_start(task, task["startedAt"])
    task["attempts"] = (was["attempts"] or 0) + 1
    # A running task is not waiting, so the reason `block` recorded goes with the
    # status it explained; the task.start row keeps it as the `from` half.
    task.pop("blockedReason", None)
    return was


def _stamp_trail_since(assembled, now):
    """Set `meta.trailSince` to `now` on a plan that records none; returns the
    index keys the write then has to carry, `()` when nothing moved.

    SET ONCE BY THIS VERB, never moved by it (`trail-since` moves it, with its
    own row). The key divides the plan's history:
    what came before is to be counted apart rather than read as a fault of the
    trail, so a later start that re-stamped it would move records across that
    line. This function only records the line; it counts nothing.

    THE INDEX KEY IS RETURNED because the sharded layout keeps `meta` in the
    index, which a start otherwise writes only when a stub moved.
    """
    meta = assembled["meta"]
    if "trailSince" in meta:
        return ()
    meta["trailSince"] = now
    return ("meta",)


def _start_changes(tid, was, task):
    """The `changes` rows for a promotion -- id/field/from/to, one per field.

    THE SHAPE IS THE ALLOW-LIST'S, not a per-field key invented here:
    `_journal_io.DETAILS_KEYS` carries `changes` and drops anything unlisted in
    silence, which `_journal_phase_add` records the cost of. All three rows are
    written even when a value did not move -- a re-start that kept `pending` is
    not a thing, and a `startedAt` equal to the old one is not either once
    `_start_task` stamps through `_filed_returns.next_start_at`, but a row list
    built by filtering equality would make a reader work out which fields the
    verb even touches.
    """
    rows = [{"id": tid, "field": "status",
             "from": was["status"], "to": task.get("status")},
            {"id": tid, "field": "startedAt",
             "from": was["startedAt"], "to": task.get("startedAt")},
            {"id": tid, "field": "attempts",
             "from": was["attempts"], "to": task.get("attempts")}]
    # Only when there was one: a row for a field the start never touched would
    # claim a write that did not happen.
    if was.get("blockedReason") is not None:
        rows.append({"id": tid, "field": "blockedReason",
                     "from": was["blockedReason"], "to": None})
    return rows


def _phase_holder(git_root, phase_id):
    """Whether `phase_id` has a live run, asked of its `phase-<id>` lock.

    {"state": "none"|"dead"|"ours"|"live"|"unaskable", "basis": str}.

    THE SAME READING `audit-lock.py status` PRINTS, not a second rule: the lock
    directory `_locks.lock_dir` names, the listing `_locks.collect` walks, and
    `_locks.judge`'s verdict and basis for the one file that matters here, so
    every uncertainty the judge resolves to LIVE stays live. `ours` is a live
    lock `_locks.held_by_us` says this run holds - the phase lock the
    orchestrator takes before it starts a task, which is a live run of the
    phase that is not the claim's holder.

    `dead` is a lock whose run was observed to end (`_locks.holder_gone`). `unaskable`
    is every case where no lock could be read - no git common directory to keep
    locks in (outside a repository, or git not runnable), a phase id no lock can
    be named after, a lock directory that exists and cannot be listed - and a
    lock `judge` called not live by its age alone. A directory that does not
    exist is `none` - it is where no lock has ever been taken, and `status`
    answers "no locks held" there; `_holder_under_claim` says what `none` is
    worth under another session's claim.
    """
    name = _status_facts.PHASE_LOCK_PREFIX + str(phase_id)
    if not _locks.valid_name(name):
        return {"state": "unaskable",
                "basis": "phase id %r makes no lock name, so no phase lock can "
                         "be held under it" % (phase_id,)}
    ld = _locks.lock_dir(git_root)
    if not ld:
        return {"state": "unaskable",
                "basis": "%s has no git common directory, which is where phase "
                         "locks are kept" % (git_root,)}
    try:
        names = os.listdir(ld) if os.path.isdir(ld) else []
    except OSError as exc:
        return {"state": "unaskable",
                "basis": "the lock directory could not be listed: %s" % (exc,)}
    if name + ".lock" not in names:
        return {"state": "none", "basis": "no %s lock is held" % (name,)}
    path = os.path.join(ld, name + ".lock")
    info = _locks.read_lock(path)
    live, basis = _locks.judge(info, path)
    if not live and _locks.holder_gone(info, path):
        return {"state": "dead", "basis": "%s lock: %s" % (name, basis)}
    if not live:
        # AGE ALONE IS NOT DEATH. `judge` falls back to the lock's age when no
        # pid was recorded, the lock is another host's, or the probe answered
        # nothing; past the threshold that says the lock is old, not that its run
        # stopped, and a takeover on it is the double run the claim exists to stop.
        return {"state": "unaskable",
                "basis": "%s lock: %s -- judged by its age alone, which does not "
                         "say whether its run still holds the phase"
                         % (name, basis)}
    ours = _locks.held_by_us(info)
    if ours["ours"]:
        return {"state": "ours",
                "basis": "the live %s lock is this run's own: %s"
                         % (name, ours["why"])}
    return {"state": "live", "basis": "%s lock: %s" % (name, basis)}


# The holder states under which a claim is still someone else's to give up.
_HOLDER_BLOCKS = ("live", "unaskable")

# The `note` the lock a start takes carries. Sign-off and a phase cancel release
# a phase lock only when it carries this note (`_release_start_lock`), so the
# orchestrator's own phase lock - which it holds past sign-off, through the
# merge, and releases itself - is never given back by a verb that did not take it.
_START_LOCK_NOTE = "audit-task start: the phase claim's liveness"


def _holder_under_claim(holder, phase_id, held):
    """`holder` as a claim another session holds must read it.

    `none` - no phase lock in this clone - is not evidence the claim's session
    stopped: the claim may have been pulled from another clone, whose lock
    directory this one cannot read, or written before a start took a lock. Only
    a lock tells, so with none the holder is `unaskable`.
    """
    if holder.get("state") != "none":
        return holder
    return {"state": "unaskable",
            "basis": "no %s%s lock is held in this clone, and a claim carries no "
                     "liveness of its own - session %s may hold it from another "
                     "clone, or have written it before a start took a lock (%s)"
                     % (_status_facts.PHASE_LOCK_PREFIX, phase_id,
                        held.get("sessionId") or "(none)", holder.get("basis"))}


def _takeover_basis(phase_id, holder):
    """The basis a takeover states: what was observed in THIS clone's lock
    directory, never a conclusion about the replaced session's run."""
    if holder.get("state") == "ours":
        return holder.get("basis")
    return ("no live %s%s lock in this clone (%s)"
            % (_status_facts.PHASE_LOCK_PREFIX, phase_id, holder.get("basis")))


def _take_phase_lock(git_root, phase_id, force):
    """Take the `phase-<id>` lock for a start that writes a claim.

    {"state": "took"|"ours"|"held"|"none", "basis": str, "name": str}.

    THROUGH `_locks.acquire`, THE WRITER `audit-lock.py acquire` IS, with
    `handed_off` as that command passes it: the lock outlives this process, so
    its holder is the run that invoked the verb, recorded from $CLAUDE_PID by
    `_locks._holder_pid`. A hand-typed start then leaves the evidence an
    orchestrated one does, in the one format every reader of the directory reads.

    `ours` is a phase lock this run already holds - the orchestrator's, or this
    session's own from an earlier start - and it is reused, never doubled
    (`_locks.E_OURS`). A HELD LOCK NAMES A LIVE PROCESS: where this session's
    lock records a pid that is gone, `_locks.acquire` re-records it under the
    run asking and answers `0`; that is this start's take (`took`) only when the
    lock carries `_START_LOCK_NOTE`, and `ours` otherwise - an orchestrator's
    lock keeps its note and stays its run's to release (`_took_or_rerecorded`).
    Where it records no pid `_locks.refresh` names the run asking; a lock naming
    a live process is left naming it, since that process's release is what
    gives it back. So a resumed session's lock does not read dead to the next
    session while that session still holds the phase.

    The lock is taken `yields`: the orchestrator's own acquire of the same
    session re-takes it under its note, so sign-off - which releases only a lock
    carrying `_START_LOCK_NOTE` - leaves the orchestrator's hold for the merge.

    `held` is another run's lock that
    is live, or judged by age alone; the caller refuses on it unless forced, and a
    forced start does not seize it. `none` is a lock that could not be written or
    a project with no lock directory: the lock is advisory, so that refuses the
    lock and not the start, and the caller says no lock was taken.

    A lock whose holder is GONE (`_locks.holder_gone`) is taken over, and so is
    one a forced start was told to go past while not live.
    """
    name = _status_facts.PHASE_LOCK_PREFIX + str(phase_id)
    lines = []
    code = _locks.acquire(git_root, name, note=_START_LOCK_NOTE, wait=0,
                          handed_off=True, yields=True, out=lines.append)
    if code == 0:
        return _took_or_rerecorded(git_root, name, " ".join(lines))
    if code == _locks.E_OURS:
        said = []
        again = _locks.refresh(git_root, name, out=said.append)
        if again not in (_locks.E_OURS, 0):
            # The reused lock changed hands between the two reads: what the
            # refresh met is somebody else's now, and that is a held lock.
            return {"state": "held", "name": name,
                    "basis": " ".join(ln.strip() for ln in said)
                    or "exit %s" % (again,)}
        return {"state": "ours", "name": name,
                "basis": " ".join(ln.strip() for ln in (lines[:1] + said))
                or "already this run's"}
    if code in (_locks.E_LIVE, _locks.E_STALE):
        holder = _phase_holder(git_root, phase_id)
        if code == _locks.E_STALE and (holder["state"] == "dead" or force):
            again = []
            code = _locks.acquire(git_root, name, note=_START_LOCK_NOTE, wait=0,
                                  handed_off=True, takeover=True, yields=True,
                                  out=again.append)
            if code == 0:
                return _took_or_rerecorded(git_root, name,
                                           "taken over: %s" % (holder["basis"],))
            lines = again
        else:
            return {"state": "held", "name": name, "basis": holder["basis"]}
    return {"state": "none", "name": name,
            "basis": " ".join(ln.strip() for ln in lines) or "exit %s" % (code,)}


def _took_or_rerecorded(git_root, name, basis):
    """What an acquire answered `0` means for this start -> `_take_phase_lock`'s
    shape.

    `0` is the start's own take only when the lock on disk carries
    `_START_LOCK_NOTE`. `_locks.acquire` also answers `0` when it re-records this
    session's hand-off lock from a pid that is gone onto the run asking, and that
    keeps the hold's own note: an orchestrator's lock stays the orchestrator's,
    which sign-off and a phase cancel never release (`_release_start_lock`) and a
    failed start must not give back (`undo_lock`). So that lock is `ours`, with
    a basis read off the lock file, never acquire's line - which tells an
    orchestrator, not this verb, that the hold is its own to release.
    """
    ld = _locks.lock_dir(git_root)
    info = _locks.read_lock(os.path.join(ld, name + ".lock")) if ld else {}
    note = info.get("note")
    if note == _START_LOCK_NOTE:
        return {"state": "took", "name": name, "basis": basis}
    if info.get("refreshedFrom") is not None:
        how = ("re-recorded under pid %s, the run asking, from pid %s, which is "
               "gone" % (info.get("pid"), info.get("refreshedFrom")))
    else:
        how = "read back holding pid %s" % (info.get("pid"),)
    return {"state": "ours", "name": name,
            "basis": "%s; the lock keeps its own hold's note (%s), not the "
                     "start's, so the run that took it releases it - sign-off "
                     "and a phase cancel leave it"
                     % (how, note or "none recorded")}


def _lock_refusal(phase_id, lock):
    """The refusal for a start whose phase lock another run holds, and no
    claim told this start about it."""
    return ("[audit-task] phase %s's %s lock is held by another run -- %s. "
            "Nothing was started or written. Whether that run is finished with "
            "the phase is the operator's decision, not this verb's; once it is "
            "made, start again with --force --reason \"<why>\" (the lock stays "
            "that run's), or release it: `audit-lock.py release %s --force`."
            % (phase_id, lock["name"], lock["basis"], lock["name"]))


def _phase_lock_line(lock):
    """The line `start` prints about the phase lock, or None when it took none."""
    if lock is None:
        return None
    state = lock["state"]
    if state == "took":
        return ("  phase lock: %s taken for this session (%s) -- sign-off or a "
                "phase cancel gives it back" % (lock["name"], lock["basis"]))
    if state == "ours":
        return "  phase lock: %s reused -- %s" % (lock["name"], lock["basis"])
    if state == "held":
        return ("  phase lock: %s NOT taken, it stays another run's -- %s"
                % (lock["name"], lock["basis"]))
    return ("  phase lock: none taken -- %s; the claim carries no liveness "
            "another session can read" % (lock["basis"],))


def _release_start_lock(git_root, phase_id):
    """Give back the phase lock a start took -> a line to print, or None.

    THIS IS WHERE THE HAND-OFF LOCK `_take_phase_lock` TAKES IS RELEASED: sign-off
    (`_locked_signoff`) and a phase cancel (`_locked_cancel`) call it once their
    write has validated, the moments a phase's claim is dropped. Only a lock
    carrying `_START_LOCK_NOTE` is touched; the orchestrator's own phase lock is
    held through the merge and released by the orchestrator. `_locks.release`
    decides whether this run may give it back, and its refusal is reported.

    A REFUSAL IS TWO DIFFERENT FACTS, and the lock's own record is what tells
    them apart. A lock that records taking over from this session
    (`_locks.taken_from`) gets `release_refusal`'s takeover sentence; any other
    refused lock is one this session never held, taken over by nobody, and is
    told whose it is, `_locks.judge`'s basis, and that it stays. Whether that
    holder reads live is not the question: an old lock, or one from another
    host, is just as much somebody else's.
    """
    name = _status_facts.PHASE_LOCK_PREFIX + str(phase_id)
    if not _locks.valid_name(name):
        return None
    ld = _locks.lock_dir(git_root)
    if not ld:
        return None
    path = os.path.join(ld, name + ".lock")
    if not os.path.isfile(path):
        return None
    info = _locks.read_lock(path)
    if info.get("note") != _START_LOCK_NOTE:
        return None
    lines = []
    code = _locks.release(git_root, name, out=lines.append)
    if code == 0:
        return "  phase lock: released %s, the lock the start took" % (name,)
    if code == _locks.E_LIVE and not _locks.taken_from(info):
        _live, basis = _locks.judge(info, path)
        holder = (info.get("sessionId")
                  or ("pid %s" % (info.get("pid"),) if info.get("pid") else None)
                  or info.get("hostname") or "a holder it does not name")
        return ("  phase lock: %s left in place -- it is held by %s, whose lock "
                "this session never held (%s); only the session holding a "
                "start's lock gives it back" % (name, holder, basis))
    return ("  phase lock: %s NOT released -- %s"
            % (name, _locks.release_refusal(code, name)))


def _claim_plan(sharded, held, session, branch, now, holder_of, phase_id=None):
    """What this start does to `phase.claim`, decided before any write.

    {"action", "held", "claim", "holder"}; `action` is one of
    "none"|"keep"|"take"|"takeover"|"contested"|"no-session". `claim` is the
    value to write for `take` and `takeover`, and for `contested` the one a
    forced start writes in its place - None when there is no session to write.
    `holder` is `_phase_holder`'s answer, asked through `holder_of()` only when
    another session's claim is held, so a start that needs no liveness never
    runs git for it.

    ONLY THE SHARDED LAYOUT CLAIMS. The claim's job is to make two machines
    entering one phase collide as a merge conflict in that phase's shard; a
    single-file plan has no shard, and every write to it conflicts already.

    A CLAIM HAS NO LIVENESS OF ITS OWN, so another session's claim refuses only
    while that session may still be running the phase: a live `phase-<id>` lock
    that is not this run's, a lock nobody could ask about, or no lock at all in
    this clone (`_holder_under_claim`). A claim whose lock's run was observed to
    end, or one this run's own phase lock covers, is a sequential session's
    leftover - the next `/audit:next`, any resume - and this start takes it over
    (`takeover`), recorded with the basis `_takeover_basis` states.

    NO SESSION, NO CLAIM. A claim whose `sessionId` is empty names nobody, so no
    later start could tell its own claim from somebody else's; the caller says
    no claim was taken rather than writing one that answers nothing, and a held
    claim stays as it stands - `contested` while its holder blocks (a forced
    start keeps it), `no-session` with the claim kept when it does not.

    A CLAIM THIS SESSION HOLDS IS KEPT AS IT IS, `at` included: `at` records
    when the phase was taken, and a retry re-stamping it would erase that.

    NO `host`, though the schema allows one. The shard is a committed file, and
    a machine name written into it publishes the operator's - the journal drops
    `actor.host` for the same reason, and `tools/check-committed-pii.py` reports
    a `host` under a claim. Session, branch and moment are what a second
    machine needs to recognise the phase as taken.
    """
    plan = {"action": "none", "held": None, "claim": None, "holder": None}
    if not sharded:
        return plan
    held = held if isinstance(held, dict) else None
    if held is not None and session and held.get("sessionId") == session:
        return dict(plan, action="keep", held=held)
    fresh = ({"sessionId": session, "branch": branch, "at": now}
             if session else None)
    if held is None:
        return dict(plan, action="take" if session else "no-session",
                    claim=fresh)
    holder = _holder_under_claim(holder_of(), phase_id, held)
    if holder.get("state") in _HOLDER_BLOCKS:
        return dict(plan, action="contested", held=held, claim=fresh,
                    holder=holder)
    return dict(plan, action="takeover" if session else "no-session",
                held=held, claim=fresh, holder=holder)


def _claim_kept(plan):
    """The other session's claim this start leaves in place, or None."""
    if plan.get("held") and not plan.get("claim") \
            and plan.get("action") in ("contested", "no-session"):
        return plan["held"]
    return None


def _claim_replaced(plan):
    """The other session's claim this start writes over, or None."""
    if plan.get("held") and plan.get("claim") \
            and plan.get("action") in ("contested", "takeover"):
        return plan["held"]
    return None


def _claim_changes(phase_id, held, claim, holder=None):
    """The phase-keyed `changes` rows a claim write adds to the `task.start` row:
    one per field the claim carries, each with the value it replaced - and, for
    a claim taken over with no live lock of its holder's, a `claim.takeover` row
    from the replaced session to the liveness basis the takeover stood on."""
    held = held or {}
    rows = [{"id": phase_id, "field": "claim." + key,
             "from": held.get(key), "to": claim.get(key)}
            for key in ("sessionId", "branch", "at")]
    if held and holder and holder.get("state") not in _HOLDER_BLOCKS:
        rows.append({"id": phase_id, "field": "claim.takeover",
                     "from": held.get("sessionId"),
                     "to": _takeover_basis(phase_id, holder)})
    return rows


def _claim_refusal(phase_id, held, session, holder):
    """The refusal for a start on a phase another session has claimed while
    that session may still be live. The decision is named as the operator's
    before the flag is, because the flag is only how the operator records it."""
    if holder.get("state") == "unaskable":
        why = "whether it still runs the phase could not be asked: %s" % (
            holder.get("basis"),)
    else:
        why = "a live run of the phase is held: %s" % (holder.get("basis"),)
    if session:
        then = ("start again with --force --reason \"<why>\", which replaces "
                "the claim and journals the one it replaced")
    else:
        then = ("start again with --force --reason \"<why>\"; with $%s unset "
                "there is no claim to replace it with, so the claim is kept "
                "and the row records that" % (_journal_io.ENV_SESSION_VAR,))
    return ("[audit-task] phase %s is claimed by session %s "
            "(branch %s, since %s), and this session is %s -- %s. Nothing was "
            "started or written. Whether that session is finished with the "
            "phase is the operator's decision, not this verb's; once it is "
            "made, %s."
            % (phase_id, held.get("sessionId") or "(none)",
               held.get("branch") or "(none)",
               held.get("at") or "(unrecorded)",
               session or "unknown ($%s is unset)" % _journal_io.ENV_SESSION_VAR,
               why, then))


def _claim_line(plan, phase_id):
    """The line `start` prints about the claim, or None when it had none."""
    action = plan.get("action")
    claim = plan.get("claim") or {}
    held = plan.get("held") or {}
    basis = (plan.get("holder") or {}).get("basis")
    if action == "takeover":
        return ("  claim: phase %s taken over from session %s for session %s, "
                "branch %s -- %s"
                % (phase_id, held.get("sessionId"), claim.get("sessionId"),
                   claim.get("branch") or "(none)",
                   _takeover_basis(phase_id, plan.get("holder") or {})))
    if action == "take" or (action == "contested" and claim):
        return ("  claim: phase %s claimed for session %s, branch %s"
                % (phase_id, claim.get("sessionId"),
                   claim.get("branch") or "(none)"))
    if held and action in ("contested", "no-session"):
        return ("  claim: phase %s stays claimed by session %s, KEPT -- no "
                "session id ($%s is unset), so there was no claim to replace "
                "it with (%s)"
                % (phase_id, held.get("sessionId"),
                   _journal_io.ENV_SESSION_VAR, basis))
    if action == "no-session":
        return ("  claim: none taken for phase %s -- $%s is unset, and a claim "
                "naming no session is one no later start can recognise"
                % (phase_id, _journal_io.ENV_SESSION_VAR))
    return None


def _start_details(task_id, phase_id, was, task, forced=None, claim_rows=None,
                   head=None):
    """The `details` block for a `task.start` row, built where a case can read it.

    SEPARATE FROM THE APPEND ON PURPOSE. `_journal_io` drops a key that is not on
    `DETAILS_KEYS` in SILENCE, so a row read back out of the trail is identical
    whether the writer handed over an allow-listed block or one carrying an
    invented key beside it -- which means no assertion about the written row can
    see the mistake `_journal_phase_add` records paying for. Built here, the
    handover itself is the thing a case can compare against the allow-list.

    `forced` is {"reason", "waitingOn", "replaced"} for a start taken past
    unmet references, another session's claim, or both, and it lands on three
    keys already on that list: `mode` says it was forced, `reason` is the
    caller's own words and `basis` names what the exception was taken past. An
    ordinary start carries none of them, so a forced row is told apart by key.

    `claim_rows` are `_claim_changes`' rows for a claim this start wrote. They
    ride `changes` because that is the allow-listed key for "a field moved from
    this to that"; each row's `id` is the PHASE's, so they are told apart from
    the task's own rows by the key the row shape already carries.
    """
    details = {"taskId": task_id, "phaseId": phase_id,
               "changes": _start_changes(task_id, was, task) + list(claim_rows or [])}
    attempt = task.get("attempts")
    if attempt is not None:
        details["attempt"] = attempt
    if forced:
        details["mode"] = "forced"
        details["reason"] = forced["reason"]
        details["basis"] = "; ".join(_forced_past(forced))
    # The HEAD this start was taken at: where a later `done --no-change` starts
    # the span it asks git about (`_start_head`). Absent outside git.
    if head:
        details["commit"] = head
    return details


def _forced_past(forced):
    """What a forced start was taken past, one phrase per exception."""
    parts = []
    if forced.get("waitingOn"):
        parts.append("unmet: %s" % ", ".join(forced["waitingOn"]))
    if forced.get("replaced"):
        parts.append("claim of session %s"
                     % (forced["replaced"].get("sessionId") or "(none)"))
    if forced.get("kept"):
        parts.append("claim of session %s, kept: no session id to replace it "
                     "with" % (forced["kept"].get("sessionId") or "(none)"))
    if forced.get("readersUnread"):
        parts.append("readers not searched: %s"
                     % ", ".join(forced["readersUnread"]))
    return parts


def _journal_start(project, config, mpath, task_id, phase_id, was, task,
                   healed=None, entry=None, forced=None, claim_rows=None,
                   head=None):
    """The `task.start` row: what the promotion moved, and which attempt it is.

    `changes` AND `attempt`, both already on `_journal_io.DETAILS_KEYS` --
    `_journal_scope`'s reasoning for the second of them applies here unchanged,
    and more directly: this row IS the attempt increment, so a trail that
    recorded the promotion without the number would leave a reader counting
    attempts by counting rows, which is the same number only while nothing else
    ever writes the field.

    A RE-START SAYS SO IN ITS SUMMARY, because `audit-journal list` prints the
    summary and nothing else. A retry whose row read like a first start would
    have to be told apart by opening `details`, and the retry is the row a reader
    of a task that failed is looking for.

    AND SO DOES THE PHASE THIS RUN PROMOTED, in the summary for that same reason
    and in `_journal_add`'s spelling: the write moved a phase as well as a task,
    and a row naming only the task would leave the phase's own start recorded in
    the manifest and nowhere in the trail. It rides the summary rather than
    `changes`: `healed` is the panel's change shape, with no `id` to key a row
    by. A claim this start wrote is the exception, and `_start_details` says why
    its rows can sit in `changes` keyed by the phase id.
    """
    attempt = task.get("attempts")
    if was["status"] == "in_progress":
        summary = ("%s RE-STARTED in %s: attempt %s, the previous one left it "
                   "in_progress" % (task_id, phase_id, attempt))
    else:
        summary = ("%s started in %s: attempt %s, was %s"
                   % (task_id, phase_id, attempt, was["status"]))
    if forced:
        # In the summary as well as in `details`, because `audit-journal list`
        # prints the summary alone and a forced start is the row a reader of a
        # readiness question is looking for.
        summary += "; FORCED past %s" % "; ".join(_forced_past(forced))
    if healed:
        summary += "; " + "; ".join(_panel_write._fmt_change(r) for r in healed)
    taken = dict((r["field"], r["to"]) for r in (claim_rows or []))
    if taken:
        summary += "; %s claimed by session %s on branch %s" % (
            phase_id, taken.get("claim.sessionId"),
            taken.get("claim.branch") or "(none)")
    takeover = [r for r in (claim_rows or []) if r["field"] == "claim.takeover"]
    if takeover:
        # In the summary because `audit-journal list` prints nothing else, and
        # a claim moved without --force is the row a reader of "who ran this
        # phase" is looking for.
        summary += "; taken over from session %s (%s)" % (
            takeover[0]["from"], takeover[0]["to"])
    details = _start_details(task_id, phase_id, was, task, forced, claim_rows,
                             head)
    if (entry or {}).get("state") in ("cut", "adopt"):
        summary += "; branch %s %s" % (entry["branch"], "cut from %s" % entry["parent"]
                                       if entry["state"] == "cut" else "recorded")
        details["branch"] = entry["branch"]
    return _journal_row(project, config, mpath, "task.start", summary, details)


# --- phase entry: the branch the first start cuts ---------------------------------
# `reference/orchestrator.md`'s Phase entry - resolve the name and the parent,
# verify HEAD is the parent, `git switch -c`, record the branch - was prose the
# orchestrator ran BEFORE this verb. Every phase driven through the verbs rather
# than `/audit:run` therefore ran on its parent branch with no branch at all, which
# measured most of this project's own phases, and nothing said so. The protocol
# binds this verb now, so a phase cannot start its work outside it in silence.
def _no_change_shaped(task):
    """Whether a task with no declared files may start anyway: it does not
    commit to writing code. A `tdd` or `regression` task commits to a change,
    so with no `files` it has not said where; any other mode (gate-only, or no
    `tests` object at all), or a task naming deliverables in `outputs`, is the
    shape that can close --no-change."""
    tests = task.get("tests") if isinstance(task.get("tests"), dict) else {}
    return bool(task.get("outputs")) or tests.get("mode") not in (
        "tdd", "regression")


def _git_answer(git_root, *argv):
    """(returncode, stdout) of one git call, or (None, "") when git cannot run."""
    try:
        r = subprocess.run(["git", "-C", git_root] + list(argv),
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    except OSError:
        return None, ""
    return r.returncode, r.stdout.decode("utf-8", "replace").strip()


def _parent_branch_refusal(project, config, value):
    """Why `--parent-branch value` cannot be written, or None.

    VALIDATED AS AN EXISTING LOCAL BRANCH, and nothing weaker: a parent
    nothing can fork from would write a phase `start` can only refuse once
    work on it begins (`_phase_entry`'s own "forks from" refusal), by which
    point the only route left to correct it was a hand edit of the manifest
    -- the plan gate rightly denies that as tampering. Checking it here,
    before the write, is what makes `parentBranch` a value the writer can
    stand behind rather than a string copied in from the caller.
    """
    if not value:
        return None
    git_root = os.path.abspath(os.path.join(project,
                                            (config or {}).get("gitRoot") or "."))
    code, _sha = _git_answer(git_root, "rev-parse", "--verify", "-q",
                             "refs/heads/" + value)
    if code != 0:
        return ("[audit-task] --parent-branch %r names no local branch in %s "
                "-- nothing written" % (value, git_root))
    return None


def _phase_entry(git_root, meta, phase):
    """What starting work in `phase` does to its branch, decided before any write.

    {"state": "none"|"on-branch"|"cut"|"adopt", "refusal": str|None,
     "branch", "parent", "baseRef"}. "none" is a directory git does not hold: the
    phase runs with no branch and the caller says so. "adopt" is standing on
    EXACTLY the name the plan composes for this phase, which is what
    `/audit:worktree add` checks out: its fork point is recorded rather than the
    worktree refused for not standing on the parent, where it cannot stand.
    """
    pid = phase.get("id")
    hc = _loader.load_hooks_config(modname="audit__config")
    if hc.git_place(git_root, ["--show-toplevel"])[0] is None:
        return {"state": "none", "refusal": None}
    here = _id_shape.current_branch(git_root)
    recorded = phase.get("branch")
    if recorded:
        if here == recorded:
            return {"state": "on-branch", "refusal": None, "branch": recorded}
        return {"state": "refused", "refusal": (
            "[audit-task] phase %s runs on branch %s, and HEAD here is %s -- a "
            "phase's edits and commits happen on its own branch (reference/"
            "orchestrator.md, Phase entry). `git switch %s` (or start it from the "
            "worktree that has it checked out), then start again."
            % (pid, recorded, here or "detached", recorded))}
    answer = _branch.phase_answer(meta, phase, _worktrees.git_user_name(git_root))
    name, parent = answer["branch"], answer["parent"]
    if answer["violations"]:
        return {"state": "refused", "refusal": (
            "[audit-task] phase %s's branch would be %r, which git refuses as a ref "
            "(%s) -- fix the naming convention (%s) first"
            % (pid, name, "; ".join(answer["violations"]), answer["branchBasis"]))}
    if here is None:
        return {"state": "refused", "refusal": (
            "[audit-task] HEAD is detached, so there is no branch for phase %s to "
            "fork from -- `git switch %s`, then start again" % (pid, parent))}
    head = _scoped_commit.head_sha(git_root)
    if not head:
        return {"state": "refused", "refusal": (
            "[audit-task] %s has no commit yet, so phase %s has no base to fork "
            "from -- commit first, then start again" % (here, pid))}
    if here == name:
        code, fork = _git_answer(git_root, "merge-base", parent, "HEAD")
        if code != 0 or not fork:
            return {"state": "refused", "refusal": (
                "[audit-task] HEAD is on %s, the branch the plan names for phase %s, "
                "but git cannot find where it forked from %s (%s) -- the fork point "
                "is what baseRef records, so it is not guessed"
                % (name, pid, parent, answer["parentBasis"]))}
        return {"state": "adopt", "refusal": None, "branch": name,
                "parent": parent, "baseRef": fork}
    if here != parent:
        return {"state": "refused", "refusal": (
            "[audit-task] phase %s forks from %s (%s), and HEAD is on %s -- a phase "
            "branch is cut from its parent. `git switch %s`, or `audit-task.py "
            "retarget %s --parent-branch <branch>` to set the phase's parentBranch, "
            "then start again" % (pid, parent, answer["parentBasis"], here, parent,
                                  pid))}
    code, _sha = _git_answer(git_root, "rev-parse", "--verify", "-q",
                             "refs/heads/" + name)
    if code == 0:
        return {"state": "refused", "refusal": (
            "[audit-task] branch %s already exists, and phase %s does not record it "
            "-- nothing says that branch is this phase's. Delete or rename it, or "
            "check it out and start from there, then start again" % (name, pid))}
    return {"state": "cut", "refusal": None, "branch": name, "parent": parent,
            "baseRef": head}


def _entry_line(entry, phase_id):
    """The line `start` prints about the branch, or None when nothing moved."""
    state = entry.get("state")
    if state == "cut":
        return ("  branch %s cut from %s at %s -- phase %s's edits and commits "
                "happen there" % (entry["branch"], entry["parent"],
                                  entry["baseRef"][:12], phase_id))
    if state == "adopt":
        return ("  branch %s recorded for phase %s, forked from %s at %s"
                % (entry["branch"], phase_id, entry["parent"], entry["baseRef"][:12]))
    if state == "none":
        return ("  no git repository here, so phase %s runs with no branch"
                % (phase_id,))
    return None


def _entry_warnings(phase):
    """What a phase ENTERED by this start is missing that sign-off will ask for.

    WARNINGS AND NEVER A REFUSAL: an empty gate is a designed state (sign-off
    then rests on review alone), and a phase with no outcome can still be
    worked. They are said at entry because that is the last moment either is
    cheap to set - after it, the work has already been judged against it.
    """
    pid = phase.get("id")
    out = []
    if not phase.get("testGate"):
        out.append("phase entry: %s has an EMPTY testGate - sign-off will rest on "
                   "review alone. A designed state, said here so it is chosen "
                   "rather than inherited" % (pid,))
    if not (phase.get("desiredOutcome") or "").strip():
        out.append("phase entry: %s states no desiredOutcome - sign-off asks "
                   "whether the phase met it (/audit:phase retarget %s --outcome "
                   "\"<what success is>\")" % (pid, pid))
    return out


def _held_dirt(project, git_root, plan, node, mpath=None, config=None):
    """`[(path, task id, status, attempt)]` - each of `node`'s declared files
    holding an uncommitted change that another not-done task which has spent an
    attempt (blocked, or in_progress) also declares, and that `_held_reading`
    could not show to be anything but that task's. Such a change is most likely
    the other task's unfinished work, and nothing at commit time could tell it
    from this task's."""
    return _held_reading(project, git_root, plan, node, mpath, config)[0]


# `_held_reading`'s default for `rows`: read the journal itself. None is a
# journal that could not be read, which releases nothing, so it cannot also
# mean "not given".
_READ_ROWS = ("read the journal",)


def _held_reading(project, git_root, plan, node, mpath=None, config=None,
                  rows=_READ_ROWS):
    """`(held, released)` - `_held_dirt`'s list, and `[(path, task id, basis)]`
    for each pairing it did not charge, with the evidence.

    ATTRIBUTION IS PER PATH AND BY EVIDENCE: a held path is released only when
    `_own_work_paths` shows its bytes are the starting task's own filed work
    and that no other declarer could have written into them. Anything else -
    a declarer's task tree elsewhere included, which says where its work was
    meant to go and not where its bytes are - stays charged, and so does every
    question that cannot be answered: a journal that will not read, a return
    with no filing row, a stamp that does not parse, an exception anywhere in
    the reading."""
    mine = _declared_rels(project, git_root, node)
    dirty = (_porcelain_paths(git_root, mine) or []) if mine else []
    if not dirty:
        return [], []
    holders = [t for t in _mio.tasks_by_id(plan).values()
               if isinstance(t, dict) and t.get("id") != node.get("id")
               and t.get("status") in ("blocked", "in_progress")
               and (_mio.recorded_attempt(t) or 0) > 0]
    held = [(path, str(t.get("id")), t.get("status"), _mio.recorded_attempt(t))
            for path in dirty for t in holders
            if any(_touts.covers(f, path)
                   for f in _declared_rels(project, git_root, t))]
    if not held or not mpath:
        return held, []
    if rows is _READ_ROWS:
        rows = _filing_rows(project, config, mpath)
    try:
        vouched = _own_work_paths(project, git_root, mpath, config, plan, node,
                                  held, rows)
    except Exception:
        vouched = {}
    released = [(h[0], h[1], vouched[h[0]]) for h in held if h[0] in vouched]
    return [h for h in held if h[0] not in vouched], released


# The writer `hooks/journal-writes.py` stamps on every row it appends (its
# `_actor`), and the action of its edit row - the one carrying its diff of a
# plan file after a tool call (`_manifest_rows`); the rows that diff derives
# (`task.blocked`, `task.complete`) are appended straight after it, under a
# copy of its actor, to the same file.
_HOOK_VIA = "hook"
_HOOK_PRIMARY = "manifest.edit"

# The marks journal-writes.py writes in the details of every row it builds
# from a diff (`_call_marks` there). `callBegan` is when the hook's own tool
# call began with the diff's `from` side standing, in the `ts` spelling,
# floored to the second: a start the hook ties to the call by its
# `tool_use_id` - on the sweep lane the call's PreToolUse record, raised to
# the slot's read when that is later; on the edit lane the read of the slot
# that call's PreToolUse wrote - and None when it could tie none. `hookRun` is
# one id an edit row shares with the rows it derives. A row whose details lack
# the `callBegan` key says nothing about its start: written before the hook
# recorded one, written since by an older copy of the hook still running
# somewhere, or appended through a journal whose allow-list dropped the key.
_HOOK_BEGAN = "callBegan"
_HOOK_RUN_ID = "hookRun"

# The window, read two ways and proving an echo in neither. For a row that
# carries no start it is the whole reading, kept so the history keeps its
# answers: those rows were folded inside it before the start was recorded. For
# a row that does, it is a ceiling only: a call that began before the verb's
# row may have run on while the task moved away and back, which its diff
# cannot show, and the window caps that blind stretch at the one rows without
# a start are read with. It counts a Bash call at the most Claude Code's Bash
# tool takes as its `timeout`, 600000 ms, plus the PostToolUse timeout
# hooks.json gives journal-writes.py; a permission wait, an MCP call, a host's
# raised Bash cap and the pause before the hook starts are counted by neither,
# and a row inside it may still come from a later call of the same session.
_BASH_CALL_CAP_SECONDS = 600
_ECHO_HOOK_TIMEOUT_SECONDS = 10
_ECHO_WINDOW_SECONDS = _BASH_CALL_CAP_SECONDS + _ECHO_HOOK_TIMEOUT_SECONDS


def _row_origin(row):
    """`(via, sessions, file, action)` - who wrote `row`, under which session
    names, and the journal file it was read from: what `_status_chain` reads
    to tell one change written twice from two changes the journal holds."""
    actor = row.get("actor") if isinstance(row.get("actor"), dict) else {}
    sessions = tuple(sorted(set(str(actor.get(key))
                                for key in ("sessionId", "envSessionId")
                                if actor.get(key))))
    return (actor.get("via"), sessions, row.get("_file"), row.get("action"))


def _call_marks(row):
    """`(began, run)` - the moment `row`'s `callBegan` names (None when it is
    None or does not read as a moment) and its `hookRun` (None when absent) -
    or None when `row`'s details lack the `callBegan` key: a row from before
    the hook recorded starts, from an older copy of the hook, or through a
    journal that dropped the key (see `_HOOK_BEGAN`)."""
    details = row.get("details") if isinstance(row, dict) else None
    if not isinstance(details, dict) or _HOOK_BEGAN not in details:
        return None
    began = details.get(_HOOK_BEGAN)
    run = details.get(_HOOK_RUN_ID)
    return (_journal_io.row_moment({"ts": began})
            if isinstance(began, str) else None,
            str(run) if isinstance(run, str) and run else None)


def _hook_run(row, index, before):
    """The row index of the hook edit row whose run `row` belongs to, given
    `before`, the run of the row before it in its own journal file: the hook
    appends its edit row and then the rows that edit derives, so a hook row
    other than an edit row continues the run before it, and any other writer's
    row ends it. None when `row` is in no run. Read by adjacency, so it is the
    reading for rows that carry no `hookRun` only: a row of another writer
    stamped in the run's second can be read between the two and end it."""
    via, _sessions, _name, action = _row_origin(row)
    if via != _HOOK_VIA:
        return None
    return index if action == _HOOK_PRIMARY else before


def _status_events(rows, tid):
    """`[(moment, row index, from, to, origin)]` - every status change the
    journal records for `tid`, in the journal's order: a `status` entry in a
    row's `changes`, and the drive's `task.blocked` row; `origin` is
    `_row_origin`'s with the row's hook run (`_hook_run`) and its marks
    (`_call_marks`) after it. None when
    a row carrying one names no readable moment - an order that cannot be read
    is no evidence."""
    out, runs = [], {}
    for index, row in enumerate(rows):
        if isinstance(row, dict):
            runs[row.get("_file")] = _hook_run(row, index,
                                               runs.get(row.get("_file")))
        details = row.get("details") if isinstance(row, dict) else None
        if not isinstance(details, dict):
            continue
        found = [(c.get("from"), c.get("to"))
                 for c in details.get("changes") or []
                 if isinstance(c, dict) and c.get("field") == "status"
                 and str(c.get("id")) == tid]
        if (row.get("action") == "task.blocked"
                and str(details.get("taskId")) == tid):
            found.append((details.get("from"), "blocked"))
        if not found:
            continue
        moment = _journal_io.row_moment(row)
        if moment is None:
            return None
        origin = _row_origin(row) + (runs.get(row.get("_file")),
                                     _call_marks(row))
        out += [(moment, index, was, now, origin) for was, now in found]
    return out


def _start_keys(rows, tid):
    """The return keys of every start the journal records for `tid` - each
    `startedAt` a row set, spelled as `_fr.return_start_key` names a return."""
    keys = set()
    for row in rows:
        details = row.get("details") if isinstance(row, dict) else None
        for c in (details or {}).get("changes") or [] if isinstance(
                details, dict) else []:
            if (isinstance(c, dict) and c.get("field") == "startedAt"
                    and str(c.get("id")) == tid and c.get("to")):
                keys.add(_fr.return_start_key(c.get("to")))
    return keys


def _origin(event):
    """An event's `_row_origin`, hook run and marks; an event built without
    one names no writer, and nothing about it can be proved an echo."""
    return event[4] if len(event) > 4 else (None, (), None, None, None, None)


def _one_tree(name, was_name):
    """Whether two journal files are one writer's in one tree: the name with
    its month taken off (`_journal_io.writer_of`) - the session, and a linked
    worktree's key after it - so a run across a month's end stays one."""
    return (name is not None and was_name is not None
            and _journal_io.writer_of(str(name))
            == _journal_io.writer_of(str(was_name)))


def _echoes(event, last):
    """Whether `event` is provably the journal-writes hook's record of the
    change the row before it (`last`) recorded: the same `from` and `to`,
    written by the hook, in the same tree's journal file as `last`, and
    either

      - after the row of the writer whose write the hook diffed, a named
        writer other than the hook, when both of these hold:
          * the row records (`callBegan`) that its call began, with its
            `from` standing, in a second EARLIER than `last`'s. This proves
            the `from` is the state before `last`'s write, so the change the
            row records holds the verb's rather than a restart begun after
            it. Both stamps are floored to the second, so a start inside
            `last`'s own second may have followed the write and is not
            read as before it. That is an accepted cost, not a hole: an echo
            whose call began in the verb row's own second answers
            can't-tell, which releases nothing;
          * the row is at most `_ECHO_WINDOW_SECONDS` after `last`. This
            proves nothing about the echo. A call that began before the verb
            row and ran on could have seen the task move away and back while
            it ran, and a diff of its two ends cannot show that; the bound
            caps that blind stretch at the window rows without a start are
            read with, so a marked row is never read more loosely than one
            without a start.
        Its edit row, or a row that edit row derived when the edit row's list
        of changes was clipped before reaching this task; or
      - a derived row naming the `hookRun` of the hook edit row before it:
        one run of the hook wrote both, whatever row was read between them.

    The hook's row names as its `from` the plan as of its own call's start,
    so a row whose call began after the verb's row says the task was in that
    state again - a change the journal does not hold. A row whose
    `callBegan` is None - the hook could tie no start to its call - folds
    into no named writer's row; the `hookRun` binding of a derived row does
    not read the start. A second edit row of the hook is never an echo - each
    records a write of its own. A row whose details lack the `callBegan` key
    is read by `_echoes_unstarted`."""
    via, _sessions, name, action, _run, marks = _origin(event)
    was_via, _was_sessions, was_name, was_action, _was_run, was_marks = \
        _origin(last)
    if via != _HOOK_VIA or event[2] is None or event[2:4] != last[2:4] \
            or not _one_tree(name, was_name):
        return False
    if marks is None:
        return _echoes_unstarted(event, last)
    began, run = marks
    if was_via not in (None, "unknown", _HOOK_VIA):
        return (began is not None and began < last[0]
                and 0 <= event[0] - last[0] <= _ECHO_WINDOW_SECONDS)
    return (action != _HOOK_PRIMARY and was_via == _HOOK_VIA
            and was_action == _HOOK_PRIMARY and run is not None
            and was_marks is not None and run == was_marks[1])


def _echoes_unstarted(event, last):
    """`_echoes`' reading for a hook row whose details lack the `callBegan`
    key - written before the hook recorded starts, by an older copy of the
    hook, or through a journal that dropped the key. It is the reading those
    rows had, kept so the history keeps its answers, with one change:
    `_echoes` asks `_one_tree` before it reaches here, so a hook row in
    another tree's journal file, which this reading once folded after a named
    writer's row, now never folds. The reading: after a named writer's row
    under a session name the hook's row also carries, at most
    `_ECHO_WINDOW_SECONDS` later; or a derived row in
    the run of the edit row before it (`_hook_run`), in the same file under
    the same session names, at most `_ECHO_HOOK_TIMEOUT_SECONDS` later. A gap
    cannot show which call the row came from, so a later call of the same
    session inside the window folds too; only the recorded start tells them
    apart."""
    via, sessions, name, action, run, _marks = _origin(event)
    was_via, was_sessions, was_name, was_action, _was_run, _was_marks = \
        _origin(last)
    gap = event[0] - last[0]
    if was_via not in (None, "unknown", _HOOK_VIA):
        return (bool(set(sessions) & set(was_sessions))
                and 0 <= gap <= _ECHO_WINDOW_SECONDS)
    return (action != _HOOK_PRIMARY and was_via == _HOOK_VIA
            and was_action == _HOOK_PRIMARY
            and name is not None and name == was_name
            and sessions == was_sessions
            and run is not None and run == last[1]
            and 0 <= gap <= _ECHO_HOOK_TIMEOUT_SECONDS)


def _ordered_seconds(events):
    """`events` with every second whose rows came from more than one journal
    file put in the one order those rows can be read in, or None when they
    have none.

    `_journal_io.read_all` breaks a tie of moments by file NAME, and a name
    says nothing about which writer wrote first (`_filed_while_running` meets
    the same limit). Rows of one file keep that file's order, the order they
    were appended in. Rows of several files in one second are readable only
    when they all record the same change: any order is then the same chain,
    and the other writers' rows go before the hook's, so an echo follows the
    row it echoes. Two different changes in such a second answer nothing."""
    out, start = [], 0
    while start < len(events):
        end = start
        while end < len(events) and events[end][0] == events[start][0]:
            end += 1
        group = events[start:end]
        if len(set(_origin(e)[2] for e in group)) > 1:
            if len(set(e[2:4] for e in group)) > 1:
                return None
            group = sorted(group, key=lambda e: _origin(e)[0] == _HOOK_VIA)
        out += group
        start = end
    return out


def _status_chain(events):
    """`(chain, unaccounted)` - `events` with every row that records no change
    of its own folded away, and `[(start, end)]` for each span of moments the
    journal cannot account for; None when a link is missing, or when a second
    holds rows with no order to read (`_ordered_seconds`).

    A row folds without a trace when it is provably no new change: a closing
    row naming the state reached and no other (no `from`, or that state as its
    `from`), or the journal-writes hook's echo of the row before it
    (`_echoes`). A closing row between a verb's row and the hook's echo of it
    is not a change, and does not stand between them.

    Any other repeat of the change the chain stands on - the same `from` and
    `to`, with no echo to prove it - is two readings at once: the change
    written again, or a round trip back to `from` the journal never recorded.
    The span from the row it repeats to itself is returned as unaccounted: the
    chain holds outside it under both readings, inside it under neither. A row
    that moves on must start where the chain stands; a `from` of None is
    accepted only for the closing row, since nothing says where a change into
    a different state began."""
    events = _ordered_seconds(events)
    if events is None:
        return None
    chain, unaccounted, last = [], [], None
    for event in events:
        if not chain:
            chain.append(event)
        elif event[3] == chain[-1][3] and event[2] in (None, chain[-1][3]):
            continue
        elif event[2:4] == chain[-1][2:4]:
            if not _echoes(event, last):
                unaccounted.append((chain[-1][0], event[0]))
        elif event[2] != chain[-1][3]:
            return None
        else:
            chain.append(event)
        last = event
    return chain, unaccounted


def _ran_within(events, current, since, until):
    """Whether a task with these `_status_events` was in_progress at any moment
    from `since` to `until` - True, False, or None when the journal cannot say:
    no events at all, a chain with a link missing or a second it cannot order
    (`_status_chain`), a last change that does not end at the task's status
    now - each a change the journal never saw - or a window that touches a
    span `_status_chain` could not account for, where a restart the journal
    missed may lie, unless a recorded change inside the window already says
    running. A second's resolution is all a row carries, so a change in the
    boundary second counts as inside, and so does a span's boundary second."""
    if not events or events[-1][3] != current:
        return None
    folded = _status_chain(events)
    if folded is None:
        return None
    events, unaccounted = folded
    before = [e for e in events if e[0] < since]
    status = before[-1][3] if before else events[0][2]
    if status is None:
        return None
    if any("in_progress" in (e[2], e[3])
           for e in events if since <= e[0] <= until):
        return True
    if any(start <= until and end >= since for start, end in unaccounted):
        return None
    return status == "in_progress"


def _filed_while_running(rows, tid, filing):
    """Whether `tid` was in_progress when the filing row at index `filing` was
    written. A change in the same journal file is ordered by that file's own
    order; one in another file only by its moment, and one in the very second
    of the filing cannot be placed before or after it - so it answers False,
    the reading that releases nothing."""
    events = _status_events(rows, tid)
    if not events:
        return False
    row = rows[filing]
    moment, where = _journal_io.row_moment(row), row.get("_file")
    before = []
    for event in events:
        same_file = rows[event[1]].get("_file") == where
        if same_file and event[1] < filing:
            before.append(event)
        elif not same_file and event[0] < moment:
            before.append(event)
        elif not same_file and event[0] == moment:
            return False
    return bool(before) and before[-1][3] == "in_progress"


def _vouching_return(project, mpath, node, rows, since):
    """`(where, row index, stamp)` for the starting task's newest executor
    return that can vouch for anything, or None - `where` as a reason prints
    it. One that can is: recorded under one of the task's own journaled
    starts; read against its row - the writer's record against the
    `_fr.WRITER_CLAIM_ACTION` row naming it, a return file filed before the
    record existed through the checked read - with that row present and the
    record or bytes the ones it recorded; recorded at or after `since`, the
    start its snapshot was taken at; recorded while the task was in_progress;
    carrying a stamp that parses with a per-path list. The record is the
    newest a task can hold, so it is asked first."""
    tid = str(node.get("id"))
    keys = _start_keys(rows, tid)
    found = _vouching_record(node, rows, since, keys)
    if found is not None:
        return found
    current = return_path(project, mpath, node, "executor")
    folder = os.path.dirname(current) if current else None
    if not folder or not os.path.isdir(folder):
        return None
    suffix = ".executor.json"
    for name in sorted((n for n in os.listdir(folder) if n.endswith(suffix)),
                       reverse=True):
        if name[:-len(suffix)] not in keys:
            continue
        path = os.path.join(folder, name)
        _text, body, problem, unchecked = _fr.read_filed_return_checked(
            path, rows, project)
        row = _fr.already_filed_row(rows, path, project)
        if problem or unchecked or row is None or not isinstance(body, dict):
            continue
        index = next(i for i, r in enumerate(rows) if r is row)
        moment = _journal_io.row_moment(row)
        if moment is None or moment < since:
            continue
        if not _filed_while_running(rows, tid, index):
            continue
        stamp, problem = _tree_stamp.parse_stamp(body.get("stamp"))
        if problem or not isinstance(stamp.get("dirtyPaths"), dict):
            continue
        return "the return %s" % (_output.posix_rel(path, project),), index, stamp
    return None


def _vouching_record(node, rows, since, keys):
    """`_vouching_return`'s answer from the writer's record `node` carries, or
    None when it cannot vouch: its start is not one of `keys`, no row of its
    filing names it or the record hashes otherwise than that row recorded, the
    row is from before `since` or from a moment the task was not in_progress,
    or its stamp does not parse with a per-path list."""
    tid = str(node.get("id"))
    record = node.get(_fr.WRITER_CLAIM_FIELD)
    if not isinstance(record, dict) or not record.get("start") \
            or _fr.return_start_key(record.get("start")) not in keys:
        return None
    index, recorded = _fr.record_row(rows, node, record)
    if index is None or recorded != _fr.record_digest(record):
        return None
    moment = _journal_io.row_moment(rows[index])
    if moment is None or moment < since:
        return None
    if not _filed_while_running(rows, tid, index):
        return None
    body = record.get("return") if isinstance(record.get("return"), dict) else {}
    stamp, problem = _tree_stamp.parse_stamp(body.get("stamp"))
    if problem or not isinstance(stamp.get("dirtyPaths"), dict):
        return None
    return ("the writer's record %s" % (_fr.record_where(node, record),),
            index, stamp)


def _own_work_paths(project, git_root, mpath, config, plan, node, held, rows):
    """`{path: basis}` for each held path (git-root-relative) that is the
    starting task's own filed work, by evidence; `{}` when any of it is
    missing. A path is released only when ALL of these hold:

      * the task's newest vouching return (`_vouching_return`) recorded the
        path's bytes, and they are its bytes now - one per-path digest list
        from `_tree_stamp.take` on each side, the filed one and one taken
        now, so the two are the same arithmetic;
      * the path was clean in the task's start snapshot, the one `start` kept
        from its first attempt, read from the record this clone keeps
        (`_scoped_commit.start_paths`) - so nothing written before the task
        began is inside those bytes; a clone not holding that record releases
        nothing;
      * every other declarer holding the path works in a task tree of its own
        (`_tree_resident`) AND was not in_progress at any moment from that
        start to the filing, by the journal's status rows - so nothing written
        while the task worked is anyone else's.

    THE PREMISE OF THE LAST CONDITION, said because it is one: a declarer
    writes only in the tree its work lives in, and only while it runs. Status
    alone does not hold that in a shared checkout - a declarer the drive
    blocked on a timeout can still have its agent running here, writing - so
    a declarer with no task tree of its own, or whose marker is on the very
    tree the start runs in, is never released, whatever the window says. A
    declarer with a tree elsewhere writes there; the window rules out the
    rest, its attempts that ran beside this one.

    `rows` None is a journal that could not be read: nothing is released."""
    if rows is None:
        return {}
    tid = str(node.get("id"))
    record, _why = _scoped_commit.start_snapshot(node)
    since = (_journal_io.row_moment({"ts": record.get("startedAt")})
             if record is not None else None)
    dirty_then = (_scoped_commit.start_paths(git_root, record)[0]
                  if since is not None else None)
    if dirty_then is None:
        return {}
    found = _vouching_return(project, mpath, node, rows, since)
    if found is None:
        return {}
    where, index, stamp = found
    until = _journal_io.row_moment(rows[index])
    owner, cfg = _evidence_io.project_config_for(mpath, project)
    excluded = sorted(set(_invariants.record_rels(
        os.path.realpath(mpath), None, os.path.realpath(owner),
        os.path.realpath(git_root), config=cfg)))
    now = (_tree_stamp.take(git_root, [], excluded=excluded)[0]
           .get("dirtyPaths"))
    if not isinstance(now, dict):
        return {}
    then = stamp["dirtyPaths"]
    by_id = _mio.tasks_by_id(plan)
    trees = _tree_resident(git_root, sorted(set(h[1] for h in held)))
    out = {}
    for rel in sorted(set(h[0] for h in held)):
        others = sorted(set(h[1] for h in held if h[0] == rel))
        if rel in dirty_then or then.get(rel) is None \
                or then.get(rel) != now.get(rel):
            continue
        if any(o not in trees for o in others):
            continue
        if any(_ran_within(_status_events(rows, o),
                           (by_id.get(o) or {}).get("status"), since, until)
               is not False for o in others):
            continue
        out[rel] = ("its bytes are %s's own filed work - %s, "
                    "filed while it ran, recorded them; the path was clean "
                    "at its start (%s); and %s works in its own task tree "
                    "(%s) and the journal shows it not in_progress from that "
                    "start to the filing"
                    % (tid, where,
                       record.get("startedAt"), ", ".join(others),
                       "; ".join(trees[o] for o in others)))
    return out


def _tree_resident(git_root, task_ids):
    """`{task id: tree}` for each of `task_ids` whose work lives in a task tree
    of its own: a linked worktree of this repository, OTHER than the one
    `git_root` stands in, carrying the marker that names the task - the reading
    `drive-phase.py` adopts a kept tree by (`_worktrees.read_provenance` with
    `expect_task`). The tree the change was read in is left out: a declarer
    whose marker is there works HERE. `{}` when git will not list the
    worktrees or name this one - no declarer then counts as elsewhere."""
    listing = _worktrees.list_worktrees(git_root)
    here = _worktrees.tree_root(git_root).get("root")
    if listing.get("error") or not here:
        return {}
    found = {}
    for tree in listing.get("trees") or []:
        path = tree.get("path")
        if (not path or tree.get("bare") or not os.path.isdir(path)
                or _worktrees.same_tree(path, here)):
            continue
        for tid in task_ids:
            if tid not in found and _worktrees.read_provenance(
                    path, expect_task=tid).get("ours") is True:
                found[tid] = path
    return found


def _held_dirt_refusal(tid, held, git_root):
    """The sentence `_held_dirt` earns: each path, the task holding it, and
    the two ways past - finish that task, or commit the change as that task's.

    Each command it spells is one no Bash guard this plugin registers refuses
    (held so by the start suite's remedy cases): a stash would be the shortest
    "set it aside", and the history guard refuses it in a planned tree. The
    commit runs `git -C` the git root, because the paths are the root's and the
    shell may stand anywhere in the project; its message names the task whose
    work it carries, so it lands attributed and with nothing left to fill in."""
    paths = sorted(set(h[0] for h in held))
    owners = sorted(set(h[1] for h in held))
    blocked = sorted(set(h[1] for h in held if h[2] == "blocked"))
    root = shlex.quote(git_root)
    spelled = " ".join(shlex.quote(p) for p in paths)
    message = shlex.quote("%s: uncommitted work in %s, committed on its own "
                          "before %s starts" % (", ".join(owners),
                                                ", ".join(paths), tid))
    unblock = " ".join(
        "`/audit:task unblock %s --reason %s`"
        % (o, shlex.quote("finish the change it left in %s" % (
            ", ".join(h[0] for h in held if h[1] == o),)))
        for o in blocked)
    return ("[audit-task] REFUSED: %s cannot start - %s. A change there is most "
            "likely that task's unfinished work, and %s's commit would sweep it "
            "in as its own. Finish that task%s - or, when the change is work "
            "to keep as it stands, commit it as that task's (`git -C %s add -- "
            "%s && git -C %s commit -m %s -- %s`), then start %s. Nothing "
            "written."
            % (tid, "; ".join("%s holds an uncommitted change and %s (%s, "
                              "attempt %s) declares it too"
                              % (path, other, status, attempt)
                              for path, other, status, attempt in held),
               tid, (" - unblocking it first (%s)" % (unblock,)) if unblock
               else "", root, spelled, root, message, spelled, tid))


# --- the readers a dispatch cannot leave unanswered ------------------------------
# The brief lists every tracked file that names a declared file and asks the
# executor to answer each; nothing graded those answers, and an edit to a reader
# the task never declared kept arriving mid-run as a widening. `start` is the
# dispatch - the drive starts a task through it - so it refuses while a reader an
# EDIT can reach (`_impact.owed`: the file's own suite, a file quoting its text
# beside its path, a document section headed by its path) is neither declared nor
# waived. Which readers that is, and why the rest of the listing is not demanded,
# is `_impact`'s comment above `owed`.
#
# Met only at the start, the question stopped a drive hours after the task was
# added, and met in batches it stopped it again after every answer. So `add`
# and `scope` print the set `start` would refuse over (`_unanswered_warning`),
# and that set is whole in one pass - `_unanswered_readers` says why one scan
# of the task as it stands is not.
#
# What the task EDITS bounds the question, and the task's own record says it:
# a `files` entry's `:<range>` suffix is the region of that file it edits; a file
# declared to answer a reading (`_reader_paths`), in whichever spelling, is not
# asked for its own readers; a delete or rename `--introduces` recorded (`_removed_paths`) owes the
# file's importers. A file the task NAMES as an edit - a `tests.add` path, or a
# path or basename its title or description says - is an edit whole, whatever
# else its record says.
def _entry_spans(entry):
    """The 1-based `(first, last)` line spans a `files` entry's `:<range>`
    suffix names, or None for an entry without one - the whole file."""
    match = _vocab._LINE_SUFFIX.search(entry)
    if not match:
        return None
    spans = []
    for part in match.group(0)[1:].split(","):
        first, _sep, last = part.partition("-")
        if first.isdigit():
            spans.append((int(first), int(last) if last.isdigit() else int(first)))
    return spans or None


def _named_edits(node, paths):
    """The `paths` the task names as an edit: a `tests.add` path, or a path or
    basename its title or description says as a whole word."""
    named = set(_tests_add_paths((node.get("tests") or {}).get("add") or [])[0])
    text = "%s\n%s" % (node.get("title") or "", node.get("description") or "")
    for path in paths:
        for word in set([path, path.rsplit("/", 1)[-1]]):
            if re.search(r"(?<![\w./-])%s(?![\w-])" % re.escape(word), text):
                named.add(path)
    return named


def _project_rel(path, project):
    """`path` relative to `project`, "/"-spelled, with the directories on both
    sides resolved first.

    The two sides reach here spelled by different hands: a manifest named
    relative to the working directory comes back through the kernel's spelling,
    every link followed, while `--project-dir` keeps a link as typed. Subtracted
    as strings, the plan's own directory climbed out of the project, nothing was
    set aside, and every file under it was demanded as a reader. The last
    component is left as it is, so a tracked link is named, not its target."""
    head, tail = os.path.split(os.path.abspath(path))
    return _output.posix_rel(os.path.join(os.path.realpath(head), tail),
                             os.path.realpath(project))


def _owed_now(project, config, mpath, node):
    """`(found, declared, waived, git_root)` - `_impact.owed` over the task as it
    stands, bounded by what the task edits; `found` is None outside a git work
    tree, where nothing is tracked and so nothing reads anything."""
    git_root = os.path.abspath(os.path.join(project,
                                            (config or {}).get("gitRoot") or "."))
    code, inside = _git_answer(git_root, "rev-parse", "--is-inside-work-tree")
    if code != 0 or inside != "true":
        return None, [], [], git_root
    hc = _loader.load_hooks_config(modname="audit__config")

    def spec_of(entry):
        return hc.plan_to_git(_vocab._strip_line_suffix(entry), git_root, project)

    entries = [f for f in (node.get("files") or []) if isinstance(f, str)]
    declared, ranged, bare = [], {}, set()
    for entry in entries:
        spec = spec_of(entry)
        if not spec:
            continue
        if spec not in declared:
            declared.append(spec)
        spans = _entry_spans(entry)
        if spans is None:
            bare.add(spec)
        else:
            ranged.setdefault(spec, []).extend(spans)
    named = set(s for s in (spec_of(p) for p in _named_edits(
        node, [_vocab._strip_line_suffix(e) for e in entries])) if s)
    # A range is the task's word for where it edits. A bare entry leaves the
    # bound to `owed` (a document's sections), unless the task names the file,
    # which makes it an edit anywhere.
    regions = dict((spec, spans) for spec, spans in ranged.items()
                   if spec not in bare)
    regions.update((spec, None) for spec in named if spec in bare)
    readers = [s for s in (spec_of(p) for p in _reader_paths(node))
               if s and s not in named]
    removed = [s for s in (spec_of(p) for p in _removed_paths(node)) if s]
    waived = [s for s in (spec_of(p) for p in _waived_paths(node)) if s]
    plan_dir = _project_rel(os.path.dirname(os.path.abspath(mpath)), project)
    exclude = [s for s in [spec_of(plan_dir)] if s and s not in (".", "./")]
    found = _impact.owed(git_root, declared, exclude=exclude, regions=regions,
                         readers=readers, removed=removed)
    return found, declared, waived, git_root


def _start_asks_readers(node):
    """True when `start` will ask `node` the reader question: any status but a
    running or terminal one. A reader declared on such a task is that question's answer,
    attempts spent or not - read off the status alone, because a task put back
    to `pending` with a spent attempt is asked again, and recording its `+` as
    an edit made the declared reader's own readers the next refusal."""
    return node.get("status") not in ("in_progress",) + tuple(_mio.TERMINAL)


def _with_answers(node, entries):
    """`node` as `scope --files +<entries>` would leave a task `start` asks:
    each entry declared AND recorded as a reader it answers. A copy. The
    entries are readers no declared entry covers, so none is held already."""
    hypothetical = dict(node)
    hypothetical["files"] = list(node.get("files") or []) + list(entries)
    hypothetical["notes"] = list(node.get("notes") or []) + [
        {"reader": e} for e in entries]
    return hypothetical


def _unanswered_readers(project, config, mpath, node):
    """`(unanswered, unread)` for a task about to start: the owed readers its
    `files` do not cover and its waivers do not name, and the declared files
    whose readers could not be searched. A project that is not a git work tree
    tracks nothing, so nothing there reads anything and both come back empty.

    COMPLETE IN ONE PASS. Declaring a reader the way the remedy says can reach
    readers the task as it stands does not: it is one more declared path, and a
    Markdown file the task declares whole is edited in the sections headed by
    its declared paths (`_impact`'s comment above `ANCHOR_WINDOW`), so the
    answer widens that region and a pin on the widened part is owed. Asked once,
    that pin was the next start's refusal, after a human had answered this one.
    So the scan is repeated with every reader found so far declared as an
    answer, until a pass finds nothing new; a row found that way carries
    `after`, the readers whose declaration reaches it. A waiver does not widen
    anything, so waiving those readers instead leaves the row unasked - the
    set a later start asks is never larger than this one."""
    found, declared, waived, git_root = _owed_now(project, config, mpath, node)
    if found is None:
        return [], []
    unread = found["errors"]
    unanswered, answers = [], []
    while True:
        fresh = [row for row in found["owed"]
                 if not any(_touts.covers(entry, row["file"])
                            for entry in declared + waived)
                 and row["file"] not in [r["file"] for r in unanswered]]
        if not fresh:
            return unanswered, unread
        # Readers are found relative to the checkout's top and `--files` is read
        # relative to the project, so the remedy spells each the way `scope`
        # reads it.
        for row in fresh:
            row["entry"] = _reader_entry(row["file"], git_root, project)
            row["after"] = list(answers)
        unanswered += fresh
        answers = [row["entry"] for row in unanswered]
        found, declared, waived, git_root = _owed_now(
            project, config, mpath, _with_answers(node, answers))


def _reader_entry(file, git_root, project):
    """`file` (relative to the checkout's top, as `_impact.owed` names it)
    spelled the way `--files` reads it: relative to the project."""
    rel = _project_rel(os.path.join(git_root, *file.split("/")), project)
    return file if rel.startswith("..") else rel


def _answered_readers(project, config, mpath, node, held):
    """The owed readers of `node`'s files that the entries this call ADDED
    answer: `[{"entry", "reads", "basis"}]`, the entry spelled the way `--files`
    reads it. `node` is the task as it will stand and `held` the `files` it
    held before the call - empty at `add`. Every spelling of a declaration goes
    through here, so a reader named by `scope --files +x`, by a restated list
    or by `add --files` is one answer and is recorded as one.

    Which new entry IS a reader is read off the scan of the whole declaration
    (an entry some declared file is read by), and the answers are then taken
    against the task WITHOUT those entries: that is the set `start` would have
    refused over, the chain a declaration reaches included. A new entry the
    scan does not call a reader stays an edit, and so do both of two files that
    read each other, so a loop is never taken for an answer.

    A task holding nothing yet (`held` empty - an `add`) has said nothing about
    which of its entries it edits, and a document it declares is edited by
    default (`_impact`'s comment above `ANCHOR_WINDOW`), so a document whose
    only claim to be a reader is a section headed by another entry's path is
    left an edit there: guessing it a reader would silence the readers of
    its own sections, and a wrong guess in that direction asks fewer questions
    where it should ask more."""
    files = [f for f in node.get("files") or [] if isinstance(f, str)]
    added = [f for f in files if f not in held]
    if not added:
        return []
    found, _declared, _waived, git_root = _owed_now(project, config, mpath, node)
    if found is None:
        return []
    owed = [_reader_entry(row["file"], git_root, project)
            for row in found["owed"] if held or row["kind"] != "section"]
    readers = [a for a in added
               if any(_touts.covers(_vocab._strip_line_suffix(a), entry)
                      for entry in owed)]
    if not readers:
        return []
    bare = dict(node)
    bare["files"] = [f for f in files if f not in readers]
    unanswered, _unread = _unanswered_readers(project, config, mpath, bare)
    return [row for row in unanswered
            if any(_touts.covers(_vocab._strip_line_suffix(a), row["entry"])
                   for a in readers)]


def _declared_reader_notes(project, config, mpath, task):
    """The reader notes a task owes at creation: its `files` were all declared
    by one call, and each that is a reader of another is recorded as the answer
    `scope --files +` would have recorded it as, so the way a reader was
    declared does not change what `start` asks next. Empty when the project is
    not a git work tree or `task` has no readers among its files."""
    if not _start_asks_readers(task):
        return []
    return _reader_notes(_answered_readers(project, config, mpath, task, []),
                         _utc_stamp.utc_stamp(), _reader_paths(task))


def _reader_notes(answered, stamp, held=()):
    """One dated note per reader a `+` answered that `held` does not hold yet;
    `start` reads them back through `_reader_paths`."""
    notes, seen = [], set(held)
    for row in answered:
        if row["entry"] in seen:
            continue
        seen.add(row["entry"])
        notes.append({"at": stamp, "reader": row["entry"], "reads": row["reads"],
                      "text": "declared to answer a reading: %s reads %s - %s"
                              % (row["entry"], row["reads"], row["basis"])})
    return notes


def _reader_row_line(row):
    """One reader, what it reads and why an edit reaches it - and, for a reader
    another one's declaration exposes, which readers those are."""
    line = "  - %s reads %s - %s" % (row["file"], row["reads"], row["basis"])
    if row.get("after"):
        line += (" (reached once %s is declared; waiving that instead leaves "
                 "this one unasked)" % (", ".join(row["after"]),))
    return line


def _unanswered_refusal(tid, unanswered, unread, siblings=(), phase_id=None):
    """The refusal naming each reader `start` will not dispatch over, and how
    each is answered. `siblings` is `[(taskId, unanswered, unread)]` for the
    phase's other pending tasks that `start` would refuse over the same
    question, each with its own remedy lines, so one round of answers covers
    the phase rather than one task."""
    lines = ["[audit-task] REFUSED: %s is not started - a file it declares is "
             "read by a tracked file it neither declares nor waives, and an "
             "edit to the declared file - or the delete or rename the task "
             "records - can reach that reader:" % (tid,)]
    lines += _reader_remedy_lines(tid, unanswered, unread)
    if siblings:
        lines.append("Other pending tasks of this phase that `start` will "
                     "refuse the same way - answer them in the same round:")
        for sid, s_unanswered, s_unread in siblings:
            lines.append("%s:" % (sid,))
            lines += _reader_remedy_lines(sid, s_unanswered, s_unread)
        entries = []
        for _sid, s_unanswered, _s_unread in [(tid, unanswered, unread)] + list(
                siblings):
            entries += [row["entry"] for row in s_unanswered
                        if row["entry"] not in entries]
        if phase_id and entries:
            lines.append("Or answer them all in one call, each task taking "
                         "only what it is owed: %s"
                         % (_phase_scope_command(phase_id, entries),))
    return "\n".join(lines + ["Nothing written."])


def _sibling_unanswered(project, config, mpath, tid, phase):
    """`[(taskId, unanswered, unread)]` for every OTHER pending task of `phase`
    that `start` will ask the reader question of and that has a reader unanswered
    or a scan git could not complete. Only the refusal path calls it, so a start
    with nothing unanswered scans no sibling."""
    found = []
    for task in (phase or {}).get("tasks") or []:
        if not isinstance(task, dict) or task.get("id") == tid \
                or task.get("status") != "pending" \
                or not _start_asks_readers(task):
            continue
        unanswered, unread = _unanswered_readers(project, config, mpath, task)
        if unanswered or unread:
            found.append((task.get("id"), unanswered, unread))
    return found


def _unanswered_warning(tid, unanswered, unread):
    """`start`'s refusal, said where it can still be answered: at `add` and at
    `scope` of a task `start` will ask. A warning, so the verb's own write
    stands; empty when `start` would have nothing to refuse over. A reader whose
    pin lies outside the region the task edits is not in it, for the reason it
    is not in the refusal - `start` asks the same question over the same
    record, so a later answer that widens the region is asked there."""
    if not unanswered and not unread:
        return []
    return (["WARNING: %s will not start until each reader below is answered - "
             "a file it declares is read by a tracked file it neither declares "
             "nor waives, and an edit to the declared file can reach it:"
             % (tid,)] + _reader_remedy_lines(tid, unanswered, unread))


def _unanswered_rows(unanswered):
    """The readers as data, for a `--json` surface."""
    return [{"file": row["file"], "entry": row["entry"], "reads": row["reads"],
             "kind": row["kind"], "basis": row["basis"],
             "after": list(row.get("after") or [])} for row in unanswered]


def _reader_remedy_lines(tid, unanswered, unread):
    """Every reader, every unsearched file, and how each is answered - the body
    the refusal and the warning share."""
    lines = [_reader_row_line(row) for row in unanswered]
    lines += ["  - %s: its readers could not be searched: %s"
              % (row["path"], row["error"]) for row in unread]
    if unanswered:
        lines.append(
            "Declare them - /audit:task scope %s --files +%s - or waive each "
            "with the reason this task's change cannot reach it - /audit:task "
            "scope %s --waive \"<path>: <why>\" - then start again. A file "
            "declared that way answers its reading, and is not asked for "
            "readers of its own."
            % (tid, ",".join(row["entry"] for row in unanswered), tid))
        # A declared file may be what made them owed, and a task that need not
        # edit it is answered by not declaring it.
        reads = []
        for row in unanswered:
            if row.get("reads") and row["reads"] not in reads:
                reads.append(row["reads"])
        lines.append(
            "Or, when %s is not part of this task's work, drop that "
            "declaration - /audit:task scope %s --files=-<path> (the `=` is "
            "needed: argparse reads a separate `-<path>` as an option) - and "
            "the readers it made owed go with it."
            % (", ".join(reads), tid))
    if unread:
        lines.append("A scan that could not be read is passed only by "
                     "--force --reason \"<why>\", which the task.start row "
                     "records.")
    return lines


def _dirty_declared(node, project, git_root, snapshot):
    """The declared `files` of `node`, in the plan's spelling, that are dirty
    in the start `snapshot` just taken - what a task commit will later refuse as
    changed before the attempt began, because the snapshot is what tells a
    task's own change from older dirt. Empty when this clone does not hold the
    record."""
    paths, _why = _scoped_commit.start_paths(git_root, snapshot)
    if not paths:
        return []
    return [name for name, rel in
            _scoped_commit.declared_work(node, project, git_root)
            if rel in paths]


def _dirty_declared_warning(tid, names):
    """The line `start` prints for declared files already dirty when its
    snapshot was taken."""
    return ("  WARNING: %s declares %s, already changed in the working tree "
            "when this start's snapshot was taken - a task commit will refuse "
            "%s as changed before the attempt began. Commit %s or set %s aside "
            "before the work begins."
            % (tid, ", ".join(names), "it" if len(names) == 1 else "them",
               "it" if len(names) == 1 else "them",
               "it" if len(names) == 1 else "them"))


def _moved_declared(node, project):
    """`[(entry, target)]` - each of `node`'s `files` that names a path which
    moved, with the move target `_output.moved_file_target` gives for it: the
    one reader `_files_refusal` asks of a `--files` entry, so the list `start`
    refuses is the list `scope` would have refused to write. A line range on an
    entry is read as its file."""
    index = None
    found = []
    for entry in node.get("files") or []:
        if not isinstance(entry, str):
            continue
        path = _vocab._strip_line_suffix(entry)
        if not _output.is_plugin_py_path(path) \
                or os.path.isfile(os.path.join(project, path)):
            continue
        index = index if index is not None else _output.moved_index(project)
        target = _output.moved_file_target(path, project, index)
        if target is not None:
            found.append((entry, target))
    return found


def _locked_start(args, project, config, mpath, tid, out):
    """Promote one task to `in_progress`, under the lock, with a row and a
    revalidation -- the path every mutating verb in this file takes.

    THE TERMINAL REFUSAL IS `_locked_cancel`'s, one verb over and for the same
    reason: re-opening a `done` or `cancelled` task by flipping its status would
    rewrite history with no record of what it said before, and a `done` task
    carries a commit that was graded against the scope it holds.

    A RE-START IS NOT REFUSED AND NOT IDEMPOTENT, WHICH IS THE DECISION.
    `attempts` counts SPAWNS, not states. `reference/execute-task.md`'s step 4
    leaves a task `in_progress` when its gates run red and sends it back through
    step 2, so a second call on an already-running task IS that retry rather than
    a repeat of the first call. Refusing it would leave the retry path with no
    verb at all -- back to the hand edit -- and returning 0 having written
    nothing would freeze the count `blocked` is derived from, so a run could
    retry for ever while the plan went on saying it had been attempted once.
    That is the failure mode an idempotent spelling buys, and it is worse than a
    double call costing an attempt, which this reports by number every time.

    THE CEILING IS THE OTHER HALF OF THE PRESCRIBED STEP, so it is checked here:
    step 2 pairs the increment with *if `task.attempts > (task.maxAttempts or
    3)`, do NOT spawn -- set `status = "blocked"`*. A verb that wrote the
    increment and dropped that half would hand back exit 0 on a task the caller
    must not spawn. It REFUSES rather than writing `blocked` itself: that
    transition owes an ADO echo and a human, both of which belong to the
    orchestrator, and a verb that half-performs a transition it cannot finish is
    a worse answer than one that names the number and stops.
    """
    try:
        raw_index = _mio.read_json(mpath)
        assembled = _mio.load_manifest(mpath)
    except Exception as exc:
        out("[audit-task] cannot read/assemble manifest: %s" % exc)
        return E_USAGE
    vm = _validator()
    pre_findings, _w = vm.validate(assembled)
    if pre_findings:
        out("[audit-task] the manifest is already invalid -- nothing written; "
            "fix these first:")
        for line in pre_findings:
            out("FINDING: " + line)
        return E_INVALID

    kind, node, phase = _find_target(assembled, tid)
    if kind is None:
        out("[audit-task] no task with id %r in %s" % (tid, mpath))
        return E_USAGE
    if kind != "task":
        # The ids look alike enough that guessing between them guesses wrong.
        # A phase is not this verb's SUBJECT even though this verb now promotes
        # one: the promotion rides a task starting inside it, so a phase id
        # names no work to start.
        out("[audit-task] %s is a PHASE -- `start` takes one TASK id. The "
            "phase around that task is promoted and stamped by the same "
            "write, and a phase with no task to start is entered by the run "
            "that enters it (/audit:phase %s)" % (tid, tid))
        return E_USAGE
    status = node.get("status")
    if status in _mio.TERMINAL:
        out("[audit-task] %s is already %s -- terminal work is not re-started "
            "by this verb; the follow-up is a new task (/audit:task add)"
            % (tid, status))
        return E_USAGE
    if status == "held":
        # BEFORE READINESS AND BEFORE `--force`: a hold is a person's decision to
        # leave the task alone, and `--force` is the way past a dependency, not
        # past a decision. A start that took the task would run it with the hold
        # still on record.
        out("[audit-task] %s is held: %s -- not started, nothing written. Lift "
            "the hold first: /audit:task release %s --reason \"<what changed>\""
            % (tid, node.get("blockedReason") or "(no reason recorded)", tid))
        return E_USAGE
    ceiling = _attempt_ceiling(node)
    attempts = _mio.recorded_attempt(node) or 0
    if attempts + 1 > ceiling:
        out("[audit-task] %s records %s attempt(s) against a maxAttempts of "
            "%s, so this start would spend one past the ceiling -- refused. "
            "The orchestrator's move here is `blocked` plus a human "
            "(reference/orchestrator.md, Execute the task, step 2) - "
            "`audit-task.py block %s --reason \"<attempts exhausted: the last red "
            "gate's reason>\"` - which this verb will not do on its own because "
            "that transition also owes an ADO echo. Once the human says try "
            "again, `audit-task.py unblock %s --reason \"<their words>\"` resets "
            "the count." % (tid, attempts, ceiling, tid, tid))
        return E_USAGE
    # READINESS IS REFUSED HERE, and read from `_status_facts.unmet_refs` through
    # `_waiting_on` rather than restated: a second copy of the rule is what let
    # this file and `/audit:status` disagree before. A task already in_progress
    # is exempt, because a second start on it is the retry step 4 prescribes and
    # refusing that would leave the retry with no verb. `--force --reason` is the
    # one way past, and the `task.start` row records it.
    waiting = _waiting_on(assembled, node)
    unmet = list(waiting) if status != "in_progress" else []
    if unmet and not args.force:
        out("[audit-task] %s is not ready -- it waits on %s, so it is not "
            "started and nothing was written. Finish those first "
            "(/audit:status lists what is ready now), or start it anyway "
            "with --force --reason \"<why>\", which the task.start row "
            "records." % (tid, ", ".join(waiting)))
        return E_USAGE

    if status != "in_progress" and not node.get("files") \
            and not _no_change_shaped(node):
        out("[audit-task] %s declares no files, so nothing says what its work "
            "is and `done` could not tell its changes from anyone else's - "
            "nothing written. Declare them: /audit:task scope %s --files "
            "<paths>. A task expected to close --no-change is not "
            "`tdd` or `regression`, or names its deliverables in `outputs`." % (tid, tid))
        return E_USAGE

    # A DECLARED PATH THAT MOVED, refused before any work is done: a writer
    # handed it edits a file the plan gate reads as undeclared, and the mend -
    # `scope` onto the target - is the one `scope` itself names, asked through
    # the same reader (`_moved_declared`). A retry of a running task is exempt
    # for readiness's reason; its list is mended by `scope`, which the drive's
    # claim re-filing reads as a repoint.
    moved = [] if status == "in_progress" else _moved_declared(node, project)
    if moved:
        out("[audit-task] %s declares %s -- not started, nothing written. Scope "
            "the new path first: /audit:task scope %s --files <the list with "
            "each moved path replaced by its target>"
            % (tid, "; ".join("%r, which moved to %s" % (old, new)
                              for old, new in moved), tid))
        return E_USAGE

    # THE READERS AN EDIT CAN REACH, asked before anything is claimed or locked.
    # A retry of a running task is exempt for readiness's reason: its first start
    # already answered the question. `--force --reason` passes only a scan that
    # could not be read, never a reader it found - that one is answered by a
    # declaration or a waiver, which is the record the reviewer checks.
    unanswered, unread = (([], []) if status == "in_progress"
                          else _unanswered_readers(project, config, mpath, node))
    if unanswered or (unread and not args.force):
        out(_unanswered_refusal(
            tid, unanswered, unread,
            _sibling_unanswered(project, config, mpath, tid, phase),
            (phase or {}).get("id")))
        return E_USAGE

    # The PHASE's key, never the task's: a task moved in with its own keeps it,
    # and the phase it joined still records what the config read at its start.
    start_key, _source, refusal = _review_key_for(config, None, phase)
    if refusal:
        out(refusal)
        return E_USAGE

    git_root = os.path.abspath(os.path.join(project,
                                            (config or {}).get("gitRoot") or "."))
    # ANOTHER STARTED TASK'S UNFINISHED EDIT is refused here, before it can be
    # read as this task's: a retry of an in_progress one continues its own
    # work, so only a start from another status is asked. On a RESTART this is
    # the only check there is: `take_start_snapshot` keeps the first attempt's
    # snapshot, so a change written since reads as this attempt's at commit
    # time. A pairing it did not charge is said with its evidence.
    held, released = (([], []) if status == "in_progress"
                      else _held_reading(project, git_root, assembled, node,
                                         mpath, config))
    if held:
        out(_held_dirt_refusal(tid, held, git_root))
        return E_USAGE
    for path, other, basis in released:
        out("[audit-task] %s holds an uncommitted change %s also declares, not "
            "charged to %s: %s" % (path, other, other, basis))
    entry = _phase_entry(git_root, assembled.get("meta") or {}, phase)
    if entry.get("refusal"):
        out(entry["refusal"])
        return E_USAGE

    # THE PHASE CLAIM IS THIS WRITE'S TOO, on the sharded layout: it is what lets
    # a second machine entering the same phase meet a merge conflict in the shard
    # instead of a silent double run, and while it was a hand edit after the
    # promotion, a run that skipped it left a running phase nobody could see was
    # taken. Another session's claim is refused like an unmet reference, and
    # `--force --reason` is the same one way past, recorded on the same row.
    # The session id is the BOUNDED one: it lands in a committed shard and on a
    # journal row, and the comparison with a held claim has to read the value a
    # start writes, or a session's own sanitised claim would read as another's.
    now = _utc_stamp.utc_stamp()
    session = _journal_io.env_session_id()
    claim = _claim_plan(_mio.is_sharded(raw_index), phase.get("claim"), session,
                        entry.get("branch") or _id_shape.current_branch(git_root),
                        now, lambda: _phase_holder(git_root, phase.get("id")),
                        phase.get("id"))
    contested = claim["action"] == "contested"
    if contested and not args.force:
        out(_claim_refusal(phase.get("id"), claim["held"], session,
                           claim["holder"]))
        return E_USAGE
    # A CLAIM THIS START WRITES CARRIES READABLE LIVENESS: the phase lock, taken
    # BEFORE the write so a refusal leaves nothing behind, and given back on every
    # path below that rolls the write back. Without it the next session read "no
    # lock" as "no live run" and took the phase from a session still working it.
    # A KEEP START ASKS IT TOO: the claim is this session's, but the lock is what
    # says whether another run holds the phase now, and a session resumed under a
    # new process is what moves its own lock onto that process.
    lock = (_take_phase_lock(git_root, phase.get("id"), args.force)
            if claim["claim"] or claim["action"] == "keep" else None)
    if lock and lock["state"] == "held" and not args.force:
        out(_lock_refusal(phase.get("id"), lock))
        return E_USAGE
    undone = []
    snap = None

    def undo_lock():
        # Once only, and only a lock this start took: a reused lock - an
        # orchestrator's re-recorded from a dead pid included - belongs to the
        # hold that owns it, and a second release would ask about a lock this
        # start no longer has.
        if lock and lock["state"] == "took" and not undone:
            undone.append(True)
            _locks.release(git_root, lock["name"], out=lambda _line: None)
    # EVERY EXIT FROM HERE TO THE SETTLED WRITE - validated, and the phase's
    # branch cut where it is cut - GIVES THE LOCK BACK, an exception included,
    # and a raise once the snapshot is taken restores it first: a raise between
    # the take and the write would leave a lock naming this run on a phase no
    # write claimed, and one after the write landed a claim no lock stood behind.
    try:
        forced = None
        if args.force and (unmet or contested or unread):
            forced = {"reason": args.reason.strip(), "waitingOn": unmet,
                      "replaced": _claim_replaced(claim) if contested else None,
                      "kept": _claim_kept(claim) if contested else None,
                      "readersUnread": ["%s (%s)" % (row["path"], row["error"])
                                        for row in unread]}

        was = _start_task(node, now)
        # `review.perTask`, ONCE PER PHASE AND KEPT BY THE TASK: the phase's first
        # start records the live value, each task copies its phase's at its own
        # first start, and a later start keeps what is there - so a key switched
        # mid-phase, or a task moved to a phase that reads otherwise, keeps the
        # reading its work began under.
        _record_key(node, phase, start_key)
        # WHAT THE TREE HELD WHEN THIS ATTEMPT BEGAN, which is the one thing
        # that tells a commit its own change from older dirt afterwards -
        # written on the task by this same write. Advisory to it: without one
        # the commit and the close fall back to mtimes and say so.
        first_snapshot = _scoped_commit.start_snapshot(node)[0] is None
        snapshot, snap_said, snap_why = _scoped_commit.take_start_snapshot(
            git_root, node)
        if snapshot is not None:
            node[_scoped_commit.START_SNAPSHOT_KEY] = snapshot
        # ONLY A SNAPSHOT TAKEN NOW: a re-start keeps the first attempt's, and
        # a declared file dirty then is, as often as not, that attempt's own work.
        dirty_declared = (_dirty_declared(node, project, git_root, snapshot)
                          if snapshot is not None and first_snapshot else [])
        if entry["state"] in ("cut", "adopt"):
            phase["branch"] = entry["branch"]
            if not phase.get("baseRef"):
                phase["baseRef"] = entry["baseRef"]
        claim_rows = []
        if claim["claim"]:
            phase["claim"] = claim["claim"]
            claim_rows = _claim_changes(phase.get("id"), claim["held"], claim["claim"],
                                        claim["holder"])
        # THE PHASE IS PROMOTED BY THE SAME WRITE, from the same instant. Until this
        # line the control surface's save was the only site in the tree that moved a
        # phase out of `pending`, so an orchestrator driving a plan from the command
        # line left every phase pending for its whole life and nothing recorded when
        # the work in it began. Reused from `_panel_write` rather than re-derived, on
        # `_locked_add`'s reasoning: two writers of one transition is two answers
        # about what promoting a phase means.
        #
        # THE PLAN GATE IS NOT WHAT THIS BUYS and must not be read as it. A running
        # task under a pending phase already counts as a running phase, deliberately
        # -- a hand-started task is still a repository executing its plan -- so
        # nothing here widens or narrows what the gate resolves. What the write adds
        # is the record: the moment the phase started, which had no field to sit in.
        healed = _panel_write._heal_phase_status({"phases": [phase]}, now)
        phase_id = phase.get("id")
        trail_fields = _stamp_trail_since(assembled, now)
        snap = _snapshot(_write_paths(project, mpath, raw_index, phase_id))
        try:
            written = _write_add(project, mpath, raw_index, assembled, phase_id, False,
                                 index_fields=trail_fields)
        except Exception as exc:
            _restore(snap)
            undo_lock()
            out("[audit-task] write failed -- manifest restored: %s" % exc)
            return E_INVALID
        written_manifest = {}
        try:
            written_manifest = _mio.load_manifest(mpath)
            findings, warnings = vm.validate(written_manifest)
        except Exception as exc:
            findings, warnings = ["cannot re-read the written manifest: %s" % exc], []
        if findings:
            _restore(snap)
            undo_lock()
            out("[audit-task] REFUSED: the start would leave the manifest invalid "
                "-- every written file rolled back, nothing kept:")
            for line in findings:
                out("FINDING: " + line)
            return E_INVALID
        if entry["state"] == "cut":
            # AFTER the write validated, so a refused write never leaves a branch behind;
            # and the write is rolled back when git refuses, so no phase records a branch
            # git does not hold. The working tree rides along to the new branch.
            try:
                cut = subprocess.run(["git", "-C", git_root, "switch", "-c",
                                      entry["branch"]],
                                     stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                cut_err = cut.stderr.decode("utf-8", "replace").strip()
                cut_ok = cut.returncode == 0
            except OSError as exc:
                cut_ok, cut_err = False, str(exc)
            if not cut_ok:
                _restore(snap)
                undo_lock()
                out("[audit-task] REFUSED: git would not cut %s for phase %s -- the "
                    "start is rolled back, nothing kept: %s"
                    % (entry["branch"], phase_id, cut_err))
                return E_INVALID
    except Exception:
        if snap is not None:
            _restore(snap)
        undo_lock()
        raise

    jres = _journal_start(project, config, mpath, tid, phase_id, was, node,
                          healed, entry, forced, claim_rows,
                          _examined_head(git_root))
    entry_warnings = (_entry_warnings(phase)
                      if healed or entry["state"] in ("cut", "adopt") else [])
    index_note = _index_dirty_note(written, mpath, project, phase_id)
    entry_line = _entry_line(entry, phase_id)
    # `waiting` is still reported after the write: a forced start and a retry of
    # a running task both reach here with references unmet. `_readiness_lines`
    # is deliberately not reused: its other branch hands back `/audit:run <id>`,
    # which on a task this call has just put in_progress is advice to trip
    # `run.md`'s interrupted-run warning.
    if args.as_json:
        result = {"ok": True, "id": tid, "phase": phase_id,
                  "status": node.get("status"), "startedAt": node.get("startedAt"),
                  "attempt": node.get("attempts"), "maxAttempts": ceiling,
                  "restarted": was["status"] == "in_progress",
                  "was": was["status"],
                  "changes": _start_changes(tid, was, node),
                  # APART FROM `changes`, which is this task's fields, for the
                  # reason the add branch keeps the two apart: the phase moved
                  # too, and folding its rows into a task's change list would
                  # make a consumer join them on an id that is not the task's.
                  "healed": healed,
                  "written": written,
                  "warnings": _wg.collapse_machine(warnings, written_manifest),
                  "ready": not waiting, "waitingOn": waiting,
                  "forced": forced is not None,
                  "forcedReason": (forced or {}).get("reason"),
                  # The claim the phase holds after this start, and what this
                  # start did to it (`_claim_plan`'s action words).
                  "claim": phase.get("claim"),
                  "claimAction": claim["action"],
                  "claimReplaced": _claim_replaced(claim),
                  "claimKept": _claim_kept(claim),
                  "claimHolder": claim["holder"],
                  "claimTakeoverBasis": (
                      _takeover_basis(phase_id, claim["holder"] or {})
                      if claim["action"] == "takeover" else None),
                  "phaseLock": lock,
                  "startSnapshot": {"said": snap_said or None,
                                    "why": snap_why or None},
                  "dirtyDeclared": dirty_declared}
        result.update(jres)
        result.update(stdin_notes_key(args))
        result.update(project_basis_key(args))
        result.update(_index_dirty_key(index_note))
        result["phaseEntry"] = {k: entry.get(k) for k in ("state", "branch", "parent",
                                                          "baseRef")}
        result["entryWarnings"] = entry_warnings
        out(json.dumps(result, indent=2, sort_keys=True))
        return 0
    if was["status"] == "in_progress":
        out("[audit-task] %s RE-STARTED in %s -- it was already in_progress, so "
            "this is the retry step 2 of reference/execute-task.md prescribes, "
            "and it spends an attempt" % (tid, phase_id))
    else:
        out("[audit-task] %s started in %s -- was %s" % (tid, phase_id,
                                                         was["status"]))
    out("  attempt %s, against a recorded ceiling of %s"
        % (node.get("attempts"), ceiling))
    out("  startedAt %s" % (node.get("startedAt"),))
    out("  %s" % (snap_said or "start snapshot NOT recorded: %s - the commit "
                  "and the close date this attempt's changes by mtime instead"
                  % (snap_why,),))
    if dirty_declared:
        out(_dirty_declared_warning(tid, dirty_declared))
    for row in healed:
        # THE PHASE'S OWN LINE, and it names the field rather than announcing a
        # promotion, because two fields move and only one of them is a status.
        out("  phase %s" % _panel_write._fmt_change(row))
    out("  the plan gate now resolves this task's `files` -- that is what the "
        "promotion buys, and it is per task: no other pending task in %s moved"
        % (phase_id,))
    claim_line = _claim_line(claim, phase_id)
    if claim_line:
        out(claim_line)
    lock_line = _phase_lock_line(lock)
    if lock_line:
        out(lock_line)
    if forced:
        out("  FORCED past %s -- reason recorded on the task.start row: %s"
            % ("; ".join(_forced_past(forced)), forced["reason"]))
    elif waiting:
        out("  NOTE: still waiting on %s -- a re-start of a running task is the "
            "retry, which readiness does not refuse" % ", ".join(waiting))
    for line in entry_warnings:
        out("WARNING: " + line)
    for line in _wg.collapse(warnings, written_manifest):
        out("WARNING: " + line)
    if not jres.get("journaled") and jres.get("journaledWhy") == "failed":
        out(_not_journaled_line(jres, "the task.start row"))
    out("  written: %s" % ", ".join(written))
    if entry_line:
        out(entry_line)
    if index_note:
        out(index_note)
    return 0


# --- file-return: the one write a returning agent makes ---------------------------
# AN AGENT'S RETURN USED TO BE PROSE THE MAIN LOOP READ AND RETYPED, so nothing
# checked its shape and the close carried whatever the retyping kept. A return is
# now FILED: the agent hands its JSON to this verb on stdin, the verb checks the
# shape its role declares, and records it in the plan - the executor's as the
# task's `writerClaim`, replaced every round; the reviewer's, through `finding
# --role reviewer` or this verb's same door, as the task's `reviewerRecord` or
# one of the phase's `reviewerRecords`, once per writer round of a start or once
# per head. `done`, the
# triage and the reviewer's computed brief read the record, never a
# transcription.
#
# NO PATH ARGUMENT, AND THAT IS THE GUARANTEE. The reviewer may make exactly this
# one write, so the verb decides where it lands: the phase shard, which travels
# in the close commit so a clone receives the claim beside the gate row it can
# be compared with. The record's shape, the shape each role owes and the
# once-only rule are `_filed_returns`'s, shared with `audit-lookup.py brief`
# and `commit-task-work.py`, which read the record. A return FILE an older
# plugin wrote under the evidence directory is still read; none is written.
# WHAT NOTHING CHECKS: the task id and the role are the caller's word. A filing
# under the wrong role, or for a task nobody has filed for yet, is not refused.
#
# A PHASE RETURN MAY ARRIVE WITHOUT ITS MECHANICAL ANSWERS. A red-first word the
# helper's block already gives and the `not-asked` of a gate running the whole
# project are filled here from those sources (`_fr.complete_phase_return`), the
# fill recorded under `computedAnswers`. A typed word only a human settles is
# kept over a computed one, the override recorded under `computedOverridden`;
# any other typed word that disagrees is refused.

# What reads as a path rather than an id: a separator, a parent step, a leading
# dot, or a drive colon.
_PATHLIKE = re.compile(r"[/\\:]|\.\.|^\.")


def return_path(project, mpath, task, role):
    """Absolute path of `task`'s `role` return for its current start, under THIS
    manifest's evidence directory (`_evidence_io.project_config_for`, the
    resolution every ledger reader makes), or None with no start recorded."""
    proj, cfg = _evidence_io.project_config_for(mpath, project)
    return _fr.return_path(_evidence_io.evidence_dir(proj, cfg), task, role)


def _file_return_refusal(tid, role, verb="file-return"):
    """The door's refusal for an argument that names a path, or None."""
    for label, value in (("task id", tid), ("role", role)):
        if _PATHLIKE.search(value or "") or os.path.isabs(value or ""):
            return ("[audit-task] %s takes no path: the %s %r reads as one. "
                    "The verb derives where the return is recorded from the "
                    "task id, the role and the task's current start - pass "
                    "the id and --role %s."
                    % (verb, label, value, "|".join(_fr.RETURN_ROLES)))
    if role not in _fr.RETURN_ROLES:
        return ("[audit-task] %s needs --role %s, got %r"
                % (verb, "|".join(_fr.RETURN_ROLES), role))
    return None


def cmd_file_return(args, out):
    project = _resolve_project(args)
    if not os.path.isdir(project):
        out("[audit-task] not a directory: %s" % project)
        return E_USAGE
    tid = (args.title or "").strip()
    if not tid:
        out("[audit-task] file-return needs a task id")
        return E_USAGE
    taken = _return_intake(args, tid, out)
    if isinstance(taken, int):
        return taken
    role, head, shown, body = taken
    if role == "executor":
        return _writer_claim_door(args, project, tid, head, body, out)
    return _reviewer_record_door(args, project, tid, head, shown, body, out)


def _return_intake(args, tid, out, verb="file-return"):
    """`(role, head, shown, body)` of a return handed in on stdin - the role,
    the head and the shown set graded as arguments that name no path, and the
    body as JSON in the shape its role declares (a PHASE return's is judged
    under the lock, against the phase it names) - or the exit code of the
    refusal, said through `out`."""
    role = (args.role or "").strip()
    head = (args.head or "").strip() or None
    refusal = _file_return_refusal(tid, role, verb)
    if refusal is None and head is not None:
        refusal = (_file_return_refusal(head, role, verb)
                   or ("[audit-task] REFUSED: %s. Nothing written."
                       % (_fr.head_problem(head),) if _fr.head_problem(head)
                       else None))
    shown = None
    if refusal is None and args.shown is not None:
        shown, problem = _fr.parse_shown(args.shown)
        if head is None:
            problem = ("`--shown` records what a PHASE brief showed, and goes "
                       "with --head")
        if problem:
            refusal = "[audit-task] REFUSED: %s. Nothing written." % (problem,)
    if refusal:
        out(refusal)
        return E_USAGE
    text = sys.stdin.read() if not sys.stdin.isatty() else ""
    try:
        body = json.loads(text)
    except ValueError as exc:
        out("[audit-task] %s reads the return as JSON on stdin, and what "
            "arrived does not parse (%s) -- nothing written" % (verb, exc))
        return E_USAGE
    # A PHASE return's shape is judged under the lock, against the phase it
    # names: whether an entry is owed depends on the plan as it stands.
    problems = [] if head is not None else _fr.return_problems(role, body)
    if problems:
        out("[audit-task] REFUSED: the %s return for %s does not have the shape "
            "its role declares -- nothing written:" % (role, tid))
        for line in problems:
            out("  " + line)
        return E_USAGE
    return role, head, shown, body


def _writer_claim_door(args, project, tid, head, body, out):
    """The executor's door of `file-return`, apart from the reviewer's
    (`_reviewer_record_door`). Both are PLAN writes through the plan's own
    locked save, but each record keeps the rule that governs it: the writer's
    is replaced every round, the reviewer's is recorded once per writer round
    of a start, or once per head."""
    return _under_lock(args, project, out,
                       lambda config, mpath: _locked_writer_claim(
                           args, project, mpath, tid, head, body, out,
                           config=config))


def _phase_return_refusal(project, config, mpath, phase, role, head, body,
                          manifest):
    """`(body, None)` for a phase return that may be recorded - the body with
    each entry's mechanical answers filled (`_fr.complete_phase_return`) - or
    `(None, refusal)`: the reviewer's role, a head, no sign-off verdict
    recorded on the phase, a readable record of the reviews already recorded,
    none already at this head, and every entry `_fr.phase_return_problems`
    asks for, judged on the completed body."""
    held, refusal = _phase_return_gate(project, config, mpath, phase, role,
                                       head)
    if refusal:
        return None, refusal
    evdir, live, filed = held
    pid = str(phase.get("id"))
    build = (manifest.get("meta") or {}).get("buildCommands") or {}
    computed = _fr.phase_answers(
        evdir, phase, build,
        lambda entries: _evidence_io.resolved_commands(manifest, entries))
    body, _filled, problems = _fr.complete_phase_return(
        body, dict((tid, got[0]) for tid, got in computed.items()))
    problems += _fr.phase_return_problems(body, phase, live,
                                          _fr.answered_entries(filed))
    if problems:
        return None, ("[audit-task] REFUSED: the phase return for %s does not "
                      "answer what it owes -- nothing written:\n%s"
                      % (pid, "\n".join("  " + p for p in problems)))
    # ONCE PER HEAD, a file an older plugin filed at the head included: the
    # record's own refusal (`_fr.phase_reviewer_record`) sees the shard alone.
    if _fr.phase_return_rel(pid, head) in set(rel for rel, _b, _p in filed):
        return None, ("[audit-task] REFUSED: a phase review of %s is already "
                      "recorded at head %s - it stays as recorded; a review "
                      "after fix tasks records under the new head. Nothing "
                      "written." % (pid, head))
    return body, None


def _phase_return_gate(project, config, mpath, phase, role, head):
    """`((evidence dir, live key, filed returns), None)` when nothing about the
    phase refuses a phase return before its body is read, else `(None,
    refusal)`."""
    pid = str(phase.get("id"))
    if role != "reviewer":
        return None, _phase_role_refusal(pid)
    if head is None:
        return None, ("[audit-task] a phase return for %s needs --head <sha>, the "
                      "head its brief was computed at (audit-lookup.py brief %s "
                      "--role phase names it). Nothing written." % (pid, pid))
    # A RECORDED VERDICT SETTLES WHAT ITS SIGN-OFF READ: close-phase lands an
    # answer only a human settles once a verdict is recorded where that
    # sign-off could have read it, because the verb refuses while one is
    # unsettled. A return filed after the verdict in that checkout is one that
    # refusal never saw. Only this checkout's copy is asked here; a copy at the
    # fork - the parent's - lets the filing through, and close-phase refuses
    # what lands there (`unseen_returns`).
    signed = _signed_off_refusal(phase, "a phase return filed now")
    if signed:
        return None, "%s Nothing written." % (signed,)
    proj, cfg = _evidence_io.project_config_for(mpath, project)
    evdir = _evidence_io.evidence_dir(proj, cfg)
    filed = _fr.phase_returns(evdir, pid, phase)
    unread = [why for _rel, _body, why in filed if why]
    if unread:
        return None, ("[audit-task] REFUSED: a phase review already recorded for "
                      "%s cannot be read, so which commits it answers is "
                      "unknown: %s. Nothing written." % (pid, "; ".join(unread)))
    live, problem = _config_rules.review_per_task_mode(config)
    if problem and any(_fr.review_key(t, phase, None)[1] == "config"
                       for t in phase.get("tasks") or [] if isinstance(t, dict)):
        return None, "[audit-task] REFUSED: %s. Nothing written." % (problem,)
    return (evdir, live, filed), None


def _phase_role_refusal(pid):
    """The refusal of a phase return filed under a role other than the
    phase reviewer's."""
    return ("[audit-task] %s is a PHASE, and a phase return is the phase "
            "reviewer's: --role reviewer. Nothing written." % (pid,))


def _task_return_refusal(kind, node, tid, mpath, role, head):
    """Why a return for `tid` - not a phase - may not be filed now, or None:
    no such task, a `--head` (which keys a phase return), a closed task, an
    executor return with no attempt running, or no recorded start to key
    it on."""
    if kind != "task":
        return "[audit-task] no task with id %r in %s" % (tid, mpath)
    if head is not None:
        return ("[audit-task] --head keys a PHASE return, and %s is a task: its "
                "return is keyed on its current start. Nothing written." % (tid,))
    if node.get("status") in _mio.TERMINAL:
        return ("[audit-task] %s is already %s -- a return filed after the close "
                "is one the close never read" % (tid, node.get("status")))
    if role == "executor" and node.get("status") != "in_progress":
        # An executor return is the record of a running attempt, and `start`
        # reads one as the task's own work when it decides whose a held
        # change is - so one filed while nothing runs would vouch for bytes
        # no attempt wrote.
        return ("[audit-task] REFUSED: %s is %s, not in_progress -- an executor "
                "return records a running attempt, and none is running. "
                "/audit:task start %s first. Nothing written."
                % (tid, node.get("status"), tid))
    if not node.get("startedAt"):
        return ("[audit-task] %s records no start (`startedAt`), so there is no "
                "current start to file a return under -- /audit:task start %s "
                "first" % (tid, tid))
    return None


def _shown_brief_refusal(project, mpath, phase_id, head, shown):
    """Why a phase return for `head` carrying `shown` does not match the set
    the brief composed at that head recorded (`_fr.read_shown_brief`), or None
    - None too when no brief was recorded for the head, which files as before.
    The state directory is resolved as the brief resolves it."""
    proj, cfg = _evidence_io.project_config_for(mpath, project)
    state = _run_state_dir(proj, cfg)
    recorded, problem = _fr.read_shown_brief(state, phase_id, head)
    if problem:
        return ("what the phase brief for head %s showed cannot be read, so "
                "whether this return carries its `--shown` is unknown: %s"
                % (head, problem))
    if recorded is None:
        return None
    return _fr.shown_brief_refusal(
        recorded, shown, _fr.shown_brief_path(state, phase_id, head), head)


def _reviewer_record_door(args, project, tid, head, shown, body, out):
    """The reviewer's door - `finding --role reviewer`, and `file-return
    --role reviewer`, which reaches the same write - apart from the
    executor's (`_writer_claim_door`): the reviewer's answer recorded in the
    phase shard (`_locked_reviewer_record`), under the plan's lock."""
    return _under_lock(args, project, out,
                       lambda config, mpath: _locked_reviewer_record(
                           args, project, mpath, tid, head, shown, body, out,
                           config=config))


def _locked_reviewer_record(args, project, mpath, tid, head, shown, body, out,
                            config=None):
    """Record `body`, a reviewer's return, in the phase shard ONCE, through the
    plan's own write - read here with the lock held, scrubbed of machine paths
    and revalidated (`_write_plan`) - then append the
    `_fr.REVIEWER_RECORD_ACTION` row naming the record as written
    (`_fr.reviewer_record_tag`), which a reader checks the record against.

    A TASK's answer is its `_fr.REVIEWER_RECORD_FIELD`, keyed on the task's
    current start and stamped with the writer's record it reviewed
    (`_fr.reviewed_record`), so a close can tell a review of these claims from
    one of a round the writer has since replaced. A PHASE's is one entry of
    `_fr.PHASE_REVIEW_RECORDS_FIELD`, keyed on the head its brief was computed
    at; given `shown` (`_fr.parse_shown`'s pairs) it records them as what that
    round reviewed. A second filing for the same head, or for the writer round
    the task's record already reviewed (`_fr.task_reviewer_record`), is
    refused, the first left as it was - and so is one where a return FILE an
    older plugin filed already answers it. A task record of an older writer
    round is replaced, and the journal row names it as the record replaced."""
    plan = _read_plan(mpath, out)
    if isinstance(plan, int):
        return plan
    raw_index, assembled, vm = plan
    kind, node, phase = _find_target(assembled, tid)
    if kind == "phase":
        record, refusal = _phase_review_record(project, config, mpath, node,
                                               head, shown, body, assembled)
        owner_phase, field, key = node, _fr.PHASE_REVIEW_RECORDS_FIELD, "head"
    else:
        record, refusal = _task_review_record(project, mpath, kind, node, tid,
                                              head, body)
        owner_phase, field, key = phase, _fr.REVIEWER_RECORD_FIELD, "start"
    replaced = (_fr.reviewer_record(node) if kind != "phase" else None)
    if refusal:
        out(refusal)
        return E_USAGE
    if kind == "phase":
        node[field] = _fr.phase_records(node) + [record]
    else:
        node[field] = record
    phase_id = owner_phase.get("id")
    wrote = _write_plan(project, mpath, raw_index, assembled, vm, [phase_id],
                        "the reviewer's answer", out)
    if isinstance(wrote, int):
        return wrote
    written, written_manifest, warnings = wrote
    # THE RECORD AS WRITTEN - the save scrubs machine paths out of it - is
    # what the row names and what a reader compares.
    stored = _stored_reviewer_record(written_manifest, kind, tid, record)
    tag = _fr.reviewer_record_tag(stored)
    details = {"phaseId": phase_id, "changes": [
        {"id": tid, "field": field, "from": _fr.reviewer_record_tag(replaced)
         if replaced is not None else None, "to": tag}]}
    if kind != "phase":
        details["taskId"] = tid
    jres = _journal_row(
        project, config, mpath, _fr.REVIEWER_RECORD_ACTION,
        "%s reviewer's answer recorded in %s: %s %s"
        % (tid, phase_id, key, str(stored.get(key))[:12 if key == "head"
                                                    else None]),
        details)
    index_note = _index_dirty_note(written, mpath, project, phase_id)
    if args.as_json:
        result = {"ok": True, "id": tid, "role": "reviewer", "field": field,
                  "record": {key: stored.get(key), "at": stored.get("at")},
                  "written": written}
        out(_json_tail(result, args, jres, warnings, written_manifest,
                       index_note))
        return 0
    out("[audit-task] %s reviewer return recorded on the %s as `%s`, %s %s"
        % (tid, "phase" if kind == "phase" else "task", field, key,
           stored.get(key)))
    _report_tail(out, jres, _fr.REVIEWER_RECORD_ACTION, warnings,
                 written_manifest, written, index_note)
    return 0


def _stored_reviewer_record(manifest, kind, tid, record):
    """The reviewer record as the written plan holds it, else `record`."""
    if kind == "phase":
        held = [p for p in manifest.get("phases") or []
                if isinstance(p, dict) and str(p.get("id")) == str(tid)]
        found = _fr.phase_record_at(held[0], record.get("head")) if held else None
    else:
        task = _mio.tasks_by_id(manifest).get(tid)
        found = task.get(_fr.REVIEWER_RECORD_FIELD) if isinstance(task, dict) \
            else None
    return found if isinstance(found, dict) else record


def _phase_review_record(project, config, mpath, phase, head, shown, body,
                         manifest):
    """`(record, None)` - the phase review record a filing at `head` makes,
    `shown` beside its tasks - or `(None, refusal)`."""
    tid = str(phase.get("id"))
    done, refusal = _phase_return_refusal(project, config, mpath, phase,
                                          "reviewer", head, body, manifest)
    if refusal:
        return None, refusal
    outside = sorted(set(t for t, _c in shown or [])
                     - set(str(t.get("id")) for t in phase.get("tasks") or []
                           if isinstance(t, dict)))
    if outside:
        return None, ("[audit-task] REFUSED: `--shown` names %s, not a task of "
                      "phase %s. Nothing written." % (", ".join(outside), tid))
    briefed = _shown_brief_refusal(project, mpath, tid, head, shown)
    if briefed:
        return None, "[audit-task] REFUSED: %s. Nothing written." % (briefed,)
    if shown:
        done = dict(done)
        done[_fr.SHOWN_FIELD] = _fr.shown_record(shown)
    record, why = _fr.phase_reviewer_record(phase, head, done,
                                            _utc_stamp.utc_stamp())
    if why:
        return None, "[audit-task] REFUSED: %s. Nothing written." % (why,)
    return record, None


def _task_review_record(project, mpath, kind, node, tid, head, body):
    """`(record, None)` - the reviewer record a filing on task `tid` makes,
    stamped with the writer's record the task holds now - or `(None,
    refusal)`."""
    refusal = _task_return_refusal(kind, node, tid, mpath, "reviewer", head)
    if refusal:
        return None, refusal
    path = return_path(project, mpath, node, "reviewer")
    if path and os.path.exists(path):
        return None, ("[audit-task] REFUSED: the reviewer return for %s is "
                      "already filed for this start, as a file an earlier "
                      "plugin wrote (%s) -- it stays as filed. A re-spawn "
                      "records after /audit:task start re-stamps the start."
                      % (tid, _output.posix_rel(path, project)))
    # THE RECORD THIS REVIEW IS OF: the writer's record the task holds as the
    # review is filed, named on the return so a close can tell a review of
    # these claims from one of a round the writer has since replaced.
    reviewed = _fr.reviewed_record(_fr.writer_record(node))
    if reviewed is not None and isinstance(body, dict):
        body = dict(body, **{_fr.REVIEWED_RECORD_FIELD: reviewed})
    record, why = _fr.task_reviewer_record(node, body, _utc_stamp.utc_stamp())
    if why:
        return None, "[audit-task] REFUSED: %s. Nothing written." % (why,)
    return record, None


def _locked_writer_claim(args, project, mpath, tid, head, body, out,
                         config=None):
    """Record `body`, the executor's return, on task `tid` as its writer's claim
    (`_fr.claim_record`), REPLACING the record it held, through the plan's own
    write - read here with the lock held, scrubbed of machine paths and
    revalidated (`_write_plan`) - then append the `_fr.WRITER_CLAIM_ACTION`
    row naming the record as written (`_fr.record_tag`), which a reader checks
    the record against. A return carrying no declared-work digest has one
    taken here (`_own_claim_digest`), so a return filed straight through the
    verb is bound as the drive's is."""
    plan = _read_plan(mpath, out)
    if isinstance(plan, int):
        return plan
    raw_index, assembled, vm = plan
    kind, node, phase = _find_target(assembled, tid)
    refusal = (_phase_role_refusal(tid) if kind == "phase"
               else _task_return_refusal(kind, node, tid, mpath, "executor",
                                         head))
    if refusal:
        out(refusal)
        return E_USAGE
    held = node.get(_fr.WRITER_CLAIM_FIELD)
    held = held if isinstance(held, dict) else None
    body, source = _own_claim_digest(project, mpath, config, node, body)
    record, why = _fr.claim_record(held, node, body, _utc_stamp.utc_stamp())
    if why:
        out("[audit-task] REFUSED: %s -- /audit:task start %s first. Nothing "
            "written." % (why, tid))
        return E_USAGE
    node[_fr.WRITER_CLAIM_FIELD] = record
    phase_id = phase.get("id")
    wrote = _write_plan(project, mpath, raw_index, assembled, vm, [phase_id],
                        "the writer's claim record", out)
    if isinstance(wrote, int):
        return wrote
    written, written_manifest, warnings = wrote
    # THE RECORD AS WRITTEN - the save scrubs machine paths out of it - is
    # what the row names and what a reader compares.
    stored = _fr.writer_record(_mio.tasks_by_id(written_manifest).get(tid)) or record
    tag = _fr.record_tag(stored)
    jres = _journal_row(
        project, config, mpath, _fr.WRITER_CLAIM_ACTION,
        "%s writer's claim recorded in %s: round %s of start %s"
        % (tid, phase_id, stored.get("round"), stored.get("start")),
        {"taskId": tid, "phaseId": phase_id, "changes": [
            {"id": tid, "field": _fr.WRITER_CLAIM_FIELD,
             "from": _fr.record_tag(held) if held else None, "to": tag}]})
    index_note = _index_dirty_note(written, mpath, project, phase_id)
    digest = stored.get("scopeDigest")
    if args.as_json:
        out(_json_tail({"ok": True, "id": tid, "role": "executor",
                        "field": _fr.WRITER_CLAIM_FIELD,
                        "record": {"start": stored.get("start"),
                                   "round": stored.get("round"),
                                   "scopeDigest": digest},
                        "written": written},
                       args, jres, warnings, written_manifest, index_note))
        return 0
    out("[audit-task] %s executor return recorded on the task as `%s`, round %s "
        "of start %s%s" % (tid, _fr.WRITER_CLAIM_FIELD, stored.get("round"),
                           stored.get("start"),
                           " - it replaces round %s" % (held.get("round"),)
                           if held and held.get("start") == stored.get("start")
                           else ""))
    out("  declared-work digest: %s" % (
        "%s (%s)" % (digest, source) if digest else
        "NONE - %s, so a close cannot bind the record to the tree its gate "
        "graded and refuses it" % (source,)))
    _report_tail(out, jres, _fr.WRITER_CLAIM_ACTION, warnings, written_manifest,
                 written, index_note)
    return 0


def _own_claim_digest(project, mpath, config, node, body):
    """`(body, source)` - the return a writer's record is made from, and the
    words naming where its declared-work digest came from. A return carrying
    `_fr.TREE_DIGEST_FIELD` is left as it is, null included: that is the
    drive's reading of the tree it stamped, and a null says the drive could
    not take one. One carrying none - filed straight through this verb - has
    the digest of the task's declared files under `project` taken here, in
    the gate's own arithmetic (`_vb.declared_digest_of`), and the files it was
    taken over put beside it."""
    if _fr.TREE_DIGEST_FIELD in body:
        return body, ("the drive's reading of the tree it stamped"
                      if body.get(_fr.TREE_DIGEST_FIELD) else
                      "the return carried a null `%s`" % (_fr.TREE_DIGEST_FIELD,))
    files = [str(f) for f in node.get("files") or []]
    digest, basis = _vb.declared_digest_of(project, mpath, config)(files)
    taken = dict(body, **{_fr.TREE_DIGEST_FIELD: digest,
                          _fr.TREE_SCOPE_FIELD: files})
    return taken, ("taken by this verb over the task's declared files - the "
                   "return carried none" if digest else
                   "the return carried none and this verb could not take one "
                   "(%s)" % (basis,))


# --- done: the close the record is made of ---------------------------------------
# `start` gave the promotion a verb and the close still had none, so
# `reference/execute-task.md`'s step 4 stayed two hand Edits: 4b's status and
# completion stamp, 4c's SHA. Measured here: one run wrote a task's completion into
# the phase shard AND the manifest index, a later `git reset --hard` reverted the
# index, the shard turned out never to have carried the marks at all, and the record
# of three finished tasks survived only in their commit subjects -- rebuilt
# afterwards out of `git log`. Two places for one fact is one place and one lie, and
# the one a reader would have opened was the empty one.
#
# THE SHA IS REQUIRED, which is the decision this verb turns on. It is what fixes
# the close to something git can be asked about afterwards -- `_commit_trail` and
# `_invariants.commit_scope` both grade a task through it -- and `/audit:doctor`
# already warns about done tasks that carry none. A verb that made that state cheap
# to reach would be a verb that manufactures the finding it exists to prevent.
#
# WHICH PUTS THE CALL AT THE END OF `reference/execute-task.md` STEP 4c, taking the
# SHA `commit-task-work.py` printed for the commit it made: the SHA does not exist
# until the commit does. The manifest write then rides along with the next task's
# commit or with sign-off, which is exactly what 4c prescribes for `task.commit` --
# so the ordering is the document's rather than a new one, and what changes is that
# ONE write carries both halves instead of two writes carrying one each.
#
# THE COMPLETION ROWS ARE NOT THIS VERB'S TO WRITE. `hooks/journal-writes.py`
# derives `task.complete` and `task.commit` from the write itself, and step 4c says
# never to append those by hand: two writers means duplicate rows and a doctor whose
# completion count is no longer a count. So the row here is `task.done`, named after
# the verb the way `task.start` and `task.cancel` are, and it is what records the
# close where no hook is watching -- that hook sees a tool call, and this script is
# also run straight from a terminal.
_SHA_SHAPE = re.compile(r"^[0-9a-fA-F]{7,40}$")

# The words `intentCheck.answer` may hold, in the schema enum's order. The first
# three are the reviewer's; `not-asked` is the orchestrator's own - the question
# deliberately not put - and it is the one the door refuses without a basis.
INTENT_ANSWERS = ("matches", "diverges", "cannot-tell", "not-asked")


def _commit_shape_refusal(sha):
    """The refusal for a `--commit` value that is not a SHA at all, or None.

    SYNTAX BEFORE GIT, and it is the half that still fires where git cannot be
    asked. `HEAD`, a branch name and a tag all RESOLVE -- `git rev-parse` hands
    each of them back a commit -- so a check that only asked git would accept a
    NAME into a field the schema calls a SHA, where it goes on meaning whatever
    that ref points at next month. A trail whose rows move afterwards is not one.
    """
    if _SHA_SHAPE.match((sha or "").strip()):
        return None
    return ("[audit-task] --commit %r is not a commit SHA (7-40 hex characters). "
            "`task.commit` is an OBJECT id, so a name -- HEAD, a branch, a tag -- "
            "would go on resolving to whatever it points at later, and the trail's "
            "worth is that a written row cannot move. Pass the output of "
            "`git rev-parse HEAD`." % (sha,))


def _commit_git_note(git_root, sha):
    """`(refusal, note)` for a SHA git was asked about -- at most one of them set.

    `_commit_trail.resolve` IS THE ANSWER, asked rather than re-derived: that
    module holds this question for `/audit:doctor` and for `repair-commits.py`,
    and a third walk putting it to git would be a third answer waiting to disagree
    with the other two.

    A NEGATIVE IS A REFUSAL ONLY IN A CLONE THAT CAN ANSWER FOR IT, which is
    `_commit_trail.is_shallow`'s rule read forward. With no git on PATH, in a
    shallow clone, or where git will not answer, a failed `rev-parse` says the
    question was never put rather than that the object does not exist -- and the
    doctor's remedy for a false `missing` is `repair-commits.py --apply`, which
    NULLS the SHA. Graded the other way this verb would refuse honest closes on
    CI's default checkout and then invite an operator to destroy an intact trail.
    So the unasked question is written and SAID; only the answered negative
    refuses.
    """
    verdict = _commit_trail.resolve(git_root, sha)
    if verdict == "present":
        return None, None
    if verdict == "absent":
        return ("[audit-task] git cannot resolve %s in %s -- refused. A "
                "`task.commit` that resolves nowhere is what /audit:doctor "
                "reports as a fabricated SHA or one gc has collected, and "
                "writing one here would put that finding into the manifest "
                "deliberately. Commit first, then pass `git rev-parse HEAD`."
                % (sha[:12], git_root), None)
    return None, ("  commit %s: NOT VERIFIED -- no git on PATH, git would not "
                  "answer, or this clone is SHALLOW and the object is past where "
                  "it was cut. An unasked question is not a clean trail; the SHA "
                  "was written as given (`git fetch --unshallow` makes it "
                  "askable)" % (sha[:12],))


def _examined_head(git_root):
    """The SHA HEAD names in `git_root`, or None when git cannot say.

    What a no-change close was measured against. None is written and SAID rather
    than refused: a project outside git runs this plugin (a phase there runs with
    no branch), and refusing would leave it no way to record the answer at all.
    """
    head = _scoped_commit.head_sha(git_root)
    return head if _SHA_SHAPE.match(head or "") else None


def _start_head(project, config, task):
    """The HEAD the task's current start recorded on its `task.start` row, or
    None when no row of this attempt names one - a journal off, a start older
    than the record, or a project outside git."""
    if not _journal_io.enabled(config):
        return None
    try:
        rows = _journal_io.read_all(project, config=config)
    except Exception:
        return None
    return _scoped_commit.start_head_of(rows, task)


def _no_change_moves(project, git_root, phase, task, plan=None, start_head=None):
    """`([sentence, ...], [note, ...])` - each way `task`'s declared files
    changed since it started, and each declared entry git cannot be asked
    about. A move is a commit in the span touching one, or an uncommitted
    change to one. Both empty when git cannot be asked at all - a project
    outside git closes no-change with `examinedAt` null, which the close says.

    EACH ENTRY IS READ RELATIVE TO THE GIT ROOT, the way the task commit
    stages it: `files` are project-relative, and a repository in a
    subdirectory of the project would otherwise be handed paths that match
    nothing. An entry outside the git root is named in the notes, never
    dropped in silence.

    THE SPAN IS `_scoped_commit.attempt_span`'s, the one reader of it: from
    the HEAD the start recorded (`start_head`), so a commit already in the
    branch when the task started is never this task's, whatever date it
    carries; without one, from the phase's `baseRef` cut by the start's
    committer date - which counts a commit made before the start and dated
    after it. A commit another task of the plan records as its own is left out
    either way.

    CANNOT TELL IS `(None, notes)`, never `([], notes)`: a start head off HEAD's
    history (a rebase or a reset since the start) or a log git would not answer
    leaves the span unread, and the note says which. An empty list there is
    the close's own "nothing moved", so the caller refuses on None instead."""
    notes, names, files = [], [], []
    hc = _loader.load_hooks_config(modname="audit__config")
    for entry in sorted(set(_vocab._strip_line_suffix(f).strip()
                            for f in (task.get("files") or [])
                            if isinstance(f, str) and f.strip())):
        rel = hc.plan_to_git(entry, git_root, project)
        if rel is None:
            notes.append("  %s lies outside the git root %s, so whether it "
                         "changed is NOT ASKED" % (entry, git_root))
        else:
            names.append(entry)
            files.append(rel)
    if not files:
        return [], notes
    code, _top = _git_answer(git_root, "rev-parse", "--show-toplevel")
    if code != 0:
        return [], notes
    touched, why = _scoped_commit.attempt_span(
        git_root, project, plan, task, names, start_head, phase=phase)
    if touched is None:
        return None, notes + ["  whether a commit of the attempt changed %s "
                              "CANNOT BE TOLD: %s" % (", ".join(names), why)]
    moved = ["%s changed in commit %s" % (path, commit[:7])
             for path, commit in touched]
    moved += ["%s has an uncommitted change" % (path,)
              for path in _porcelain_paths(git_root, files) or []]
    return moved, notes


def _porcelain_paths(git_root, pathspec=()):
    """The paths `git status` lists, untracked files included, or None when git
    could not be asked - which reads apart from `[]`, a tree that is clean.

    `_scoped_commit.status_paths`, the NUL-separated reading: a name with a
    space or a non-ASCII byte comes back unquoted and matches its declared
    entry, and a rename lists both of its names."""
    paths, _why = _scoped_commit.status_paths(git_root, pathspec)
    return paths


def _bookkeeping_rels(project, config, mpath, raw_index, git_root):
    """Git-root-relative entries a close's own bookkeeping owns: the plan's
    records as `_invariants.record_rels` defines them for every reader - the
    manifest's index and shards (those `raw_index` names as well as those on
    disk), the journal and the filed returns' folder. A change there is the
    plan's record, not a task's work, and `done` writes most of it itself; the
    rest of the evidence directory is not record, since no writer puts
    anything there any more."""
    return _invariants.record_rels(mpath, None, project, git_root,
                                   head_index=raw_index, config=config)


def _declared_rels(project, git_root, task):
    """The task's `files`, line suffix dropped, relative to the git root; the
    entries outside it are not returned (`_no_change_moves` names those)."""
    hc = _loader.load_hooks_config(modname="audit__config")
    rels = [hc.plan_to_git(entry, git_root, project)
            for entry in sorted(set(_vocab._strip_line_suffix(f).strip()
                                    for f in (task.get("files") or [])
                                    if isinstance(f, str) and f.strip()))]
    return [rel for rel in rels if rel is not None]


def _run_state_dir(project, config):
    """The plugin's state directory for `project` - where the briefs record
    what a phase brief showed."""
    hc = _loader.load_hooks_config(modname="audit__config")
    return str(hc.state_dir(pathlib.Path(project), config or {}))


def _uncommitted_leftovers(project, config, mpath, raw_index, git_root, plan,
                           task):
    """`(left, during, basis, named)` - the changes `task`'s close would not
    carry, and `[(path, why)]` for the plugin-owned state left out of both.

    `left` is what the task owns and left in the tree. A task that declares
    files owns the changes those files cover, and the changed paths its own
    honoured `outputs` cover; a task that declares neither owns whatever no
    OTHER in_progress task covers - the commit step stages the task's files and
    those outputs and nothing else, so its work is exactly what it left.

    WHAT "COVERS" MEANS IS THE COMMIT'S OWN READING, both halves of it:
    `_config.declared_git_rels` over the tree's changed paths, every
    in_progress task's `files` and the changed paths its honoured `outputs`
    cover. Counted from `files` alone, a sibling's output the commit had
    counted as declared and left out landed here as `during`, and the close
    refused it after the commit had already been written.

    `during` is the rest of the attempt: a path no in_progress task covers that
    changed SINCE THE ATTEMPT BEGAN, by the snapshot `start` recorded or, with
    none, by its mtime against `startedAt` - `basis` says which. A change from
    before the attempt is in neither list: it is not this close's to answer
    for. The plan's own bookkeeping is the one list this reader supplies; the
    plugin's runtime state and every plugin-owned path are
    `_scoped_commit.undeclared_changes`'s to take out - the commit step leaves
    them out and names them, so the close that follows never refuses them.
    All empty when git cannot be asked: a project outside git has no tree to
    leave work in."""
    hc = _loader.load_hooks_config(modname="audit__config")
    changed, _why = _scoped_commit.status_paths(git_root)
    mine = hc.declared_git_rels(plan, project, git_root, also=[task.get("id")],
                                only=task.get("id"), changed=changed)
    declared = hc.declared_git_rels(plan, project, git_root,
                                    also=[task.get("id")], changed=changed)
    record, _why = _scoped_commit.start_snapshot(task)
    changes, _why = _scoped_commit.undeclared_changes(
        git_root, project, config, record, task.get("startedAt"), declared,
        _bookkeeping_rels(project, config, mpath, raw_index, git_root))
    if changes is None:
        return [], [], None, []
    if not mine:
        # A task declaring no files owns what no other running task covers.
        return changes["strays"], [], None, changes["pluginOwned"]
    left = [p for p in changes["covered"]
            if any(_touts.covers(f, p) for f in mine)]
    return left, changes["during"], changes["basis"], changes["pluginOwned"]


def _commit_touches(project, git_root, plan, task, sha):
    """Whether commit `sha` changes anything `task` declares - None when git
    will not list what it changed.

    BOTH HALVES OF WHAT THE TASK DECLARES, through the commit's own reading
    (`_config.declared_git_rels`, `only` this task, over the paths the commit
    changed): its `files`, and each changed path its honoured `outputs`
    patterns cover. Read off `files` alone, a task whose work is its own
    outputs - `files: []` and a pattern - was refused here as carrying no
    change over the very commit the task commit had staged as its work."""
    code, listed = _git_answer(git_root, "diff-tree", "--no-commit-id",
                               "--name-only", "-r", "-z", "--root", sha)
    if code != 0:
        return None
    changed = [path for path in (listed or "").split("\0") if path.strip()]
    hc = _loader.load_hooks_config(modname="audit__config")
    mine = hc.declared_git_rels(plan, project, git_root, also=[task.get("id")],
                                only=task.get("id"), changed=changed)
    return any(_touts.covers(rel, path) for path in changed for rel in mine)


def _filing_rows(project, config, mpath):
    """The journal's full read, which `_fr.read_filed_return_checked` compares a
    return against, or None when it cannot be read - the read then goes on
    unchecked and says so, rather than refusing every close over a journal
    fault."""
    try:
        return _journal_io.read_all(project, _journal_cfg(config, mpath, project))
    except Exception:
        return None


def _close_evidence_refusal(project, mpath, git_root, task, sha, verified,
                            rows, attempt=None):
    """`_scoped_commit.close_evidence_refusal` over a close on `sha`: the
    executor's return for the current start - the writer's record, else a
    return file filed before the record existed - and whether the work
    carries a change to a declared file - asked only of a SHA git verified. A
    record or a file edited after its row recorded it refuses here, in every
    form of the close; a filed file that will not parse leaves the first
    question unasked here, and `--from-return` is where that refuses.

    `attempt` - `{"phase", "plan", "startHead", "records"}` - asks the
    question of the whole attempt: a task declaring any file outside the
    plan's records is refused, whatever red-first its return records or with
    none filed, when neither `sha` nor any commit since its start up to `sha`
    touches one. Its change may sit in an earlier commit of the attempt, which
    is why the span and not `sha` alone is read. The narrower question - `sha`
    touching nothing declared, beside `not-attempted` - is still asked
    whenever the span holds a change, and is the only one for a task whose
    every declared entry is a record."""
    if _fr.record_held(task):
        # A record that hashes otherwise than the row its filing appended, or
        # holds no return object, refuses every form of the close.
        _where, executor, problem, _unchecked = _executor_return(
            project, mpath, task, rows)
        if problem:
            return problem
    else:
        path = return_path(project, mpath, task, "executor")
        mismatch = _fr.filed_mismatch(path, rows, project)
        if mismatch:
            return mismatch
        _text, executor, _problem, _unchecked = _fr.read_filed_return_checked(
            path, rows, project)
    plan = (attempt or {}).get("plan")
    if plan is None and verified:
        plan = _mio.load_manifest(mpath)
    changed = (_commit_touches(project, git_root, plan, task, sha)
               if verified else None)
    work = (_scoped_commit.declared_work(task, project, git_root,
                                         attempt["records"])
            if attempt and verified else [])
    if work and not changed:
        since, failure = _scoped_commit.attempt_span(
            git_root, project, attempt["plan"], task,
            [name for name, _rel in work], attempt["startHead"], end=sha,
            phase=attempt["phase"])
        # A SPAN NOBODY READ REFUSES, loudly - a log git would not answer, or
        # a start head off HEAD's history (named in `failure`): it is neither
        # an empty span nor a span holding a change, and falling to the
        # narrower question below would close a task over a question never
        # asked.
        if since is None:
            return ("whether this attempt changed %s could not be read - %s"
                    % (", ".join(name for name, _rel in work), failure))
        # An empty span refuses on its own; a span holding a change falls to
        # the narrower question below, which still refuses a `not-attempted`
        # return over a `sha` that itself touches nothing declared.
        if since == []:
            return _scoped_commit.close_evidence_refusal(
                task, project, executor, False,
                declared=[name for name, _rel in work], any_red_first=True,
                earlier_why=failure)
    return _scoped_commit.close_evidence_refusal(task, project, executor, changed)


def _done_task(task, now, commit, descriptive, technical, verified, intent,
               intent_basis=None, no_change=None, red_first=None,
               intent_return=None):
    """Close one task; returns the values it held before.

    THE FIELDS ARE THE ONES `reference/execute-task.md`'s STEP 4 NAMES -- 4b's
    `task.status = "done"`, `completedAt`, `outcome` and `verifiedBy`, and 4c's
    SHA the commit script printed, written into `task.commit` -- because this
    verb is the one close those two letters prescribe in place of a hand edit.
    `_start_task` states the rule one verb over: a writer that stamped anything
    the step does not name would make two records of one run disagree depending
    on which route closed the task.

    `completedAt` AND `commit` ARE WRITTEN UNCONDITIONALLY, which the terminal
    refusal in `_locked_done` is what makes safe: the only task reaching here is an
    unfinished one, so there is no earlier close to overwrite.

    THE OUTCOME HALVES ARE TOUCHED ONLY WHEN THE CALLER PASSED THEM, and `None`
    (the flag absent) is told apart from `""` (the flag passed empty). That is not
    tidiness: step 4's test-failure arm writes the last red gate's reason into
    `outcome.technical` and the retry brief quotes it back from there, so a close
    that nulled the half nobody mentioned would delete the record of how the work
    got here on its way to saying it arrived.

    `intent` FOLLOWS THE SAME RULE, and for the reason this task exists: `None`
    (the reviewer's call was never made, or its answer never reached this close)
    leaves `task.intentCheck` untouched -- absent on a task that has never closed
    before, which is what makes absence read as NO ANSWER rather than agreement.
    A caller that passed one of the three words gets a whole new block, `commit`
    included: the answer NAMES the diff it was given, because the reviewer read
    the working tree the moment before this same commit and nothing else on the
    record ties the two together.

    `not-asked` IS THE ONE ANSWER NO REVIEWER GAVE, so its `basis` is required
    by the door and written beside it: a skip with no reason on the record reads
    exactly like a reviewer call that never came back.

    `red_first` IS THE EXECUTOR'S FILED BLOCK, copied onto `task.redFirst` when
    the close reads the filed returns; None leaves the field as it was. And
    `intent_return` names the filed reviewer return an answer was read from, so
    the record says the word came off a file and not off a flag.

    `no_change` IS THE CLOSE WITH NO COMMIT, `{reason, examinedAt}` into
    `outcome.noChange`: `commit` stays None because nothing was committed, and
    the HEAD that was examined is what the claim "nothing needed to change" was
    measured against.

    THE PRIOR VALUES ARE READ BEFORE THE WRITE, for `_locked_cancel`'s reason two
    verbs over: afterwards every one of them says `done`, and the `from` half of
    the journal row is gone from the manifest as well as from the row.
    """
    prior = task.get("outcome") if isinstance(task.get("outcome"), dict) else {}
    was = {"status": task.get("status"),
           "completedAt": task.get("completedAt"),
           "commit": task.get("commit"),
           "descriptive": prior.get("descriptive"),
           "technical": prior.get("technical"),
           "noChange": prior.get("noChange"),
           "verifiedBy": task.get("verifiedBy"),
           "redFirst": task.get("redFirst"),
           "intentCheck": task.get("intentCheck")
           if isinstance(task.get("intentCheck"), dict) else None}
    task["status"] = "done"
    task["completedAt"] = now
    task["commit"] = commit
    if descriptive is not None or technical is not None or no_change is not None:
        outcome = task.get("outcome")
        if not isinstance(outcome, dict):
            outcome = {}
        if descriptive is not None:
            outcome["descriptive"] = descriptive
        if technical is not None:
            outcome["technical"] = technical
        if no_change is not None:
            outcome["noChange"] = no_change
        task["outcome"] = outcome
    if verified is not None:
        task["verifiedBy"] = verified
    if intent is not None:
        task["intentCheck"] = {"answer": intent, "commit": commit, "at": now}
        if intent_basis is not None:
            task["intentCheck"]["basis"] = intent_basis
        if intent_return is not None:
            task["intentCheck"]["return"] = intent_return
    if red_first is not None:
        task["redFirst"] = dict(red_first)
    return was


def _done_changes(tid, was, task):
    """The `changes` rows for a close -- id/field/from/to, one per field WRITTEN.

    THE SHAPE IS THE ALLOW-LIST'S (`_journal_io.DETAILS_KEYS` carries `changes` and
    drops anything unlisted in silence), which is `_start_changes`' reasoning
    unchanged.

    WHERE THIS DIFFERS FROM `_start_changes` IS THE OPTIONAL HALF, and the
    difference is what each row asserts. `start` writes three fields every time, so
    filtering by equality there would hide which fields the verb even touches. Here
    `status`, `completedAt` and `commit` are written every time and the outcome
    halves, `outcome.noChange`, `verifiedBy` and `intentCheck` only when the
    caller passed them -- so a
    row for an untouched one would claim a write that did not happen, which is the
    opposite mistake and the worse one on a trail.
    """
    rows = [{"id": tid, "field": "status",
             "from": was["status"], "to": task.get("status")},
            {"id": tid, "field": "completedAt",
             "from": was["completedAt"], "to": task.get("completedAt")},
            {"id": tid, "field": "commit",
             "from": was["commit"], "to": task.get("commit")}]
    outcome = task.get("outcome") if isinstance(task.get("outcome"), dict) else {}
    for half in ("descriptive", "technical", "noChange"):
        if outcome.get(half) != was.get(half):
            rows.append({"id": tid, "field": "outcome.%s" % half,
                         "from": was.get(half), "to": outcome.get(half)})
    if task.get("verifiedBy") != was["verifiedBy"]:
        rows.append({"id": tid, "field": "verifiedBy",
                     "from": was["verifiedBy"], "to": task.get("verifiedBy")})
    if task.get("intentCheck") != was["intentCheck"]:
        rows.append({"id": tid, "field": "intentCheck",
                     "from": was["intentCheck"], "to": task.get("intentCheck")})
    if task.get("redFirst") != was.get("redFirst"):
        rows.append({"id": tid, "field": "redFirst",
                     "from": was.get("redFirst"), "to": task.get("redFirst")})
    return rows


def _done_details(task_id, phase_id, was, task, extra_changes=()):
    """The `details` block for a `task.done` row, built where a case can read it.

    SEPARATE FROM THE APPEND FOR `_start_details`' REASON, word for word:
    `_journal_io` drops a key that is not on `DETAILS_KEYS` in SILENCE, so a row
    read back out of the trail looks identical whether the writer handed over an
    allow-listed block or one carrying an invented key beside it -- and no
    assertion about the WRITTEN row can see the difference. Built here, the
    handover is the thing a case compares against the allow-list.

    `commit` AND `completedAt` ARE BOTH ALREADY ON THAT LIST, put there by the
    hook's own derived rows, so this row invents no vocabulary of its own.
    """
    details = {"taskId": task_id, "phaseId": phase_id,
               "changes": _done_changes(task_id, was, task) + list(extra_changes),
               "completedAt": task.get("completedAt")}
    if task.get("commit"):
        details["commit"] = task.get("commit")
    return details


def _journal_done(project, config, mpath, task_id, phase_id, was, task,
                  extra_changes=()):
    """The `task.done` row: what closed, against which commit, and out of what.

    NOT `task.complete`. That action and `task.commit` are DERIVED by
    `hooks/journal-writes.py` from the write itself, and `reference/
    execute-task.md` step 4c forbids appending them by hand -- two writers means
    duplicate rows and a doctor whose completion count is no longer a count. This
    row is the verb's own, the way `task.start` and `task.cancel` are, and it is
    the only record of the close on a machine where that hook never runs.

    THE SHA RIDES THE SUMMARY TOO, for the reason `_journal_cancel` gives about its
    reason: `audit-journal list` prints the summary and nothing else, and the
    commit is the one thing a reader of a finished task is looking for. It exposes
    nothing new -- the same SHA is in the manifest this row is about.
    """
    no_change = _commit_trail.no_change_close(task)
    if no_change is not None:
        # The reason rides the summary and `details.reason`, `_journal_cancel`'s
        # rule for a why: a close with no commit has nothing else to name.
        summary = ("%s done in %s with no change, was %s: %s"
                   % (task_id, phase_id, was["status"], no_change.get("reason")))
        details = _done_details(task_id, phase_id, was, task, extra_changes)
        details["reason"] = no_change.get("reason")
        return _journal_row(project, config, mpath, "task.done", summary, details)
    summary = ("%s done in %s: commit %s, was %s"
               % (task_id, phase_id, str(task.get("commit") or "")[:12],
                  was["status"]))
    return _journal_row(project, config, mpath, "task.done", summary,
                        _done_details(task_id, phase_id, was, task, extra_changes))


def _close_gate(project, mpath, manifest, phase, task):
    """`_verdict_binding.task_binding` in a close's words.

    A NO-CHANGE CLOSE ASKS IT TOO. Its claim is that the code as it stands
    needed nothing, and a recorded verdict that no longer holds - a red above
    all - is a measurement of that code saying otherwise; one left by an attempt
    since abandoned is answered by a green run, or by the override with its
    reason.

    ACCEPTED: A COMMIT OVERRIDDEN IS ASKED AGAIN HERE. A task committed with
    `commit-task-work.py --override-verdict` over a verdict that does not hold
    is refused again at this close and needs its own `--override-verdict`, so
    one decision leaves two rows. They are two acts - committing work, and
    recording it finished - and the trail says each was done over the verdict;
    a close that trusted the commit's override would let one reason given for
    one act stand for the other."""
    tid, pid = str(task.get("id")), str(phase.get("id"))
    record = ("run `%s` on the work, then close it"
              % (_plugin_cmd("governance/run-test-gate.py",
                             _output.posix_rel(mpath, project), pid, "--task",
                             tid, "--record"),))
    return _vb.task_binding(
        project, mpath, manifest, phase, task, record,
        "%s declares no gate, nor does its phase, so its close rests on its "
        "commit alone" % (tid,))


def _record_binding_refusal(node, gate, project=None, mpath=None, config=None):
    """`(refusal, line, bound)` - `_fr.record_verdict_binding` over the close's own
    verdict: whether the writer's record `node` holds for its current start
    is bound to the tree that verdict graded, a record's own files asked under
    `project` (`_vb.declared_digest_of`, the gate's arithmetic) when the task's
    scope grew since it was recorded. With no `project` that question has no
    way to be asked, and the binding refuses a moved digest.

    THE SAME RULE THE COMMIT ASKS (`commit-task-work.py`), asked again here for
    the reason the verdict is: a record replaced after the commit, or a commit
    made around it, would otherwise close over claims about another tree."""
    return _fr.record_verdict_binding(
        node, gate, None if project is None or mpath is None
        else _vb.declared_digest_of(project, mpath, config),
        _tree_stamp.declared_scope)


def _gate_lines(gate, refusal, override):
    """The lines a close owes about the verdict it stood on, the override and an
    override given with nothing to go over included."""
    if refusal:
        return ["  gate: CLOSED OVER ITS VERDICT'S REFUSAL - %s" % (refusal,),
                "  %s: %s (journaled as %s)"
                % (_vb.OVERRIDE_FLAG, override, _vb.ACTION_CLOSE_OVERRIDDEN)]
    lines = ["  gate: %s" % (_vb.close_line(gate),)]
    if override is not None:
        lines.append("  %s was given and not needed: the verdict refuses nothing "
                     "here, so no exception was journaled" % (_vb.OVERRIDE_FLAG,))
    return lines


def _gate_key(gate, refusal, override):
    """The `--json` shape of `_gate_lines`."""
    return {"state": gate.get("state"), "arm": gate.get("arm"),
            "sentence": gate.get("sentence"),
            "runId": (gate.get("row") or {}).get("runId"),
            "overridden": bool(refusal),
            "overrideReason": override if refusal else None}


def _close_returns(project, mpath, node, from_return, rows):
    """`(filed, refusal, unchecked)` - the returns a close reads, for the task's
    CURRENT start only, keyed by role as `(rel, body)`; a return from an earlier
    start is at another path and is never read. `unchecked` is one line per
    return read with no filing row to compare it against, for the close to print.

    The executor's is read only under `--from-return`, which is the one form that
    takes anything from it; a filed file that will not parse, or one edited after
    its filing row recorded it, refuses the close rather than reading as absent
    or as it now stands."""
    filed, unchecked = {}, []
    roles = ("executor", "reviewer") if from_return else ("reviewer",)
    for role in roles:
        if role == "executor":
            where, body, problem, note = _executor_return(project, mpath, node,
                                                          rows)
        else:
            where, body, problem, note = _reviewer_return(project, mpath, node,
                                                          rows)
        if problem:
            return None, ("[audit-task] REFUSED: the %s return %s -- "
                          "nothing written" % (role, problem)), []
        if body is not None:
            filed[role] = (_where_label(where, project), body)
        if note:
            unchecked.append("%s return: %s" % (role, note))
    return filed, None, unchecked


def _executor_return(project, mpath, node, rows):
    """`_fr.executor_return` under THIS manifest's evidence directory: the
    writer's record for the task's current start, else a return file filed
    under it before the record existed."""
    proj, cfg = _evidence_io.project_config_for(mpath, project)
    return _fr.executor_return(_evidence_io.evidence_dir(proj, cfg), node, rows,
                               project)


def _reviewer_return(project, mpath, node, rows):
    """`_fr.reviewer_return` under THIS manifest's evidence directory: the
    reviewer's record for the task's current start, else a return file an
    older plugin filed under it."""
    proj, cfg = _evidence_io.project_config_for(mpath, project)
    return _fr.reviewer_return(_evidence_io.evidence_dir(proj, cfg), node, rows,
                               project)


def _where_label(where, project):
    """A return's place as a close prints it: a file project-relative, a
    record's own words as they are."""
    return (_output.posix_rel(where, project) if where and os.path.isabs(where)
            else where)


# Where a task's `review.perTask` value was read, in the words a refusal says it.
_KEY_SOURCES = {"task": "recorded on the task", "phase": "recorded on its phase",
                "config": "the config's value, which no start recorded yet"}


def _review_key_for(config, task, phase):
    """`(key, source, refusal)` - `_fr.review_key` with the live config read only
    where neither the task nor its phase records a key, and a config value
    outside the vocabulary refused rather than read as the default."""
    key, source = _fr.review_key(task, phase, None)
    if source != "config":
        return key, source, None
    live, problem = _config_rules.review_per_task_mode(config)
    if problem:
        return None, source, ("[audit-task] REFUSED: %s. Nothing written."
                              % (problem,))
    return live, source, None


def _record_key(task, phase, key):
    """Write `key` onto `task` and onto `phase` where either records none; the
    `changes` rows for what moved."""
    rows = []
    for node, kind in ((phase, "phase"), (task, "task")):
        if not node.get(_fr.REVIEW_KEY_FIELD):
            node[_fr.REVIEW_KEY_FIELD] = key
            rows.append({"id": node.get("id"), "field": _fr.REVIEW_KEY_FIELD,
                         "from": None, "to": key})
    return rows


def _close_intent(args, tid, filed, no_change, held, fix_task):
    """`(intent, basis, intent_return, refusal)` - the intent answer a close
    records, and the rule every close that passes `--commit` is held to.

    THE RULE SITS HERE, ON EVERY FORM, AND NOT ON `--from-return` ALONE: a plain
    `done --commit --intent matches` closed with no review behind it, and a plain
    `done --commit` closed recording no answer at all, so a rule on one form
    would leave the other two as the way past it.

      * a reviewer return filed for the current start IS the answer, and a typed
        `--intent` word that differs from it is refused, `not-asked` included -
        a typed word cannot replace an answer a reviewer filed;
      * with none filed - or only one of a writer round the task no longer
        holds, which `_fr.reviewer_return` sets aside - only `--intent
        not-asked` with its basis closes;
      * a `--no-change` close has no diff to bind and keeps the rule it had.

    UNDER `review.perTask: phase` THE CLOSE WRITES ITS OWN WORD, `deferred`, and
    refuses every `--intent` word, `not-asked` included: the three answers are
    the phase review's, and a word typed here would be one sign-off counts as
    answered. The one exception is a fix task the plan records as one
    (`_fr.is_fix_task`), which closes `not-asked` with its basis and in no other
    form: the phase review owes it no answer (`_fr.owed_answer`), so a
    `deferred` it recorded would hold sign-off with nothing that could answer
    it. A filed per-task reviewer return is not read under this key either: a
    task may have had its own review before this close (the step driver's
    `reviewer_due` decides that), and that review does not answer what the phase
    review owes.
    `held` is `(key, where it was read)`.
    """
    if no_change:
        return args.intent, args.intent_basis, None, None
    key, source = held
    if key == _fr.KEY_PHASE:
        if args.intent == "not-asked" and fix_task:
            return args.intent, args.intent_basis, None, None
        if args.intent is None and fix_task:
            return None, None, None, (
                "[audit-task] REFUSED: %s is a fix task `add --fixes` recorded, "
                "and review.perTask reads `phase` (%s): the phase review owes a "
                "fix task no answer, so a `deferred` close could never be "
                "answered and sign-off would refuse it for good. Close it "
                "--intent not-asked --intent-basis \"<why>\" - the next review "
                "round reads its findings. Nothing written."
                % (tid, _KEY_SOURCES[source]))
        if args.intent is None:
            return _fr.INTENT_DEFERRED, None, None, None
        return None, None, None, (
            "[audit-task] REFUSED: %s's review.perTask reads `phase` (%s), so "
            "its three review answers are the phase review's and --intent %s is "
            "not this close's to give. Close it with no --intent, which records "
            "`deferred`; sign-off writes the phase review's answers. Only a fix "
            "task `add --fixes` recorded may close --intent not-asked with its "
            "basis. Nothing written." % (tid, _KEY_SOURCES[source], args.intent))
    reviewer = filed.get("reviewer")
    if reviewer is not None:
        rel, body = reviewer
        answer = (body.get("intent") or {}).get("answer")
        if args.intent is not None and args.intent != answer:
            return None, None, None, (
                "[audit-task] REFUSED: %s's reviewer return (%s) answers %r, and "
                "--intent %s differs from it -- a typed word does not replace "
                "an answer a reviewer filed. Nothing written; drop --intent to "
                "record the filed answer." % (tid, rel, answer, args.intent))
        return answer, None, rel, None
    if args.intent == "not-asked":
        return args.intent, args.intent_basis, None, None
    return None, None, None, (
        "[audit-task] REFUSED: %s closes against a commit with no reviewer "
        "answer recorded for the writer round its current start holds (a "
        "review of an older round, where one is recorded, is set aside), so "
        "nothing on the record answers whether the diff does what the task "
        "asked. Record the "
        "reviewer's return on the task in its shard (audit-task.py finding %s "
        "--role reviewer), or say the question was "
        "deliberately not put: --intent not-asked --intent-basis \"<why>\". "
        "Nothing written." % (tid, tid))


def _from_return_values(filed, tid):
    """`(values, refusal)` - what `--from-return` takes off the executor's filed
    return: the outcome halves, `verifiedBy` from `testsAdded`, and `redFirst`."""
    executor = filed.get("executor")
    if executor is None:
        return None, ("[audit-task] REFUSED: --from-return closes from the "
                      "executor's filed return, and none is filed for %s's "
                      "current start (audit-task.py file-return %s --role "
                      "executor). Nothing written." % (tid, tid))
    body = executor[1]
    outcome = body.get("outcome") or {}
    return {"descriptive": outcome.get("descriptive"),
            "technical": outcome.get("technical"),
            "verified": list(body.get("testsAdded") or []),
            "redFirst": body.get("redFirst")}, None


def _still_open(phase):
    """The ids in `phase` that are not finished -- `_mio.TERMINAL` is the word.

    Read AFTER the close, so the task this call just finished is already out of it.
    Cancelled counts as finished for the validator's reason one module over: a
    phase that signed off around dropped work is not a slip.
    """
    return [str(t.get("id")) for t in (phase.get("tasks") or [])
            if isinstance(t, dict) and t.get("status") not in _mio.TERMINAL]


def _locked_done(args, project, config, mpath, tid, out):
    """Close one task, under the lock, with a row and a revalidation -- the path
    every mutating verb in this file takes.

    THE TERMINAL REFUSAL IS `_locked_start`'s AND `_locked_cancel`'s, and it is
    named the same way by both: re-closing a `done` or `cancelled` task would
    rewrite history with no record of what it said before, and a `done` task
    already carries a commit that was graded against the scope it holds.

    A TASK THAT WAS NEVER STARTED IS REFUSED, NOT WARNED, and that is the decision.
    `pending` with no attempt recorded means no spawn was ever written down, so the
    close would lay a terminal state over a hole -- and terminal is exactly the
    state this file will not re-decide, so the hole could afterwards be filled by
    no verb here. It is also the shape `/audit:doctor` reads as POSITIVE evidence
    that the manifest was edited outside the pipeline (a done task inside the
    completion-record era with no receipt), so warning and writing would
    manufacture that finding rather than report it. The remedy costs one command
    and nothing irreversible, so the refusal names it. `_started` is the predicate
    rather than a second reading of `status`: that function already holds the two
    independent signals -- a task put back to `pending` carrying its count, and a
    task moved to `blocked` before its first spawn -- and this verb must not have a
    third opinion about what "has been attempted" means.

    THE PHASE IS REPORTED AND NEVER FLIPPED, which is `start`'s shape for the other
    end of the lifecycle. `reference/orchestrator.md`'s *Phase sign-off* is a
    strict-order procedure -- review resolution, the reviewer agent, the test gate,
    the invariant check, the optional runtime boot, the merge -- and only its last
    step writes `phase.status = "done"`, beside `phase.review.status`,
    `review.outcome` and `mergedAt`. A verb that flipped the phase because the last
    task closed would be asserting every one of those happened: the status IS the
    claim that sign-off passed, and this verb holds no basis for it. So the last
    close says sign-off is due and leaves the field alone, which the `pd` group in
    `tests/test_audit_task.py` pins in both directions.
    """
    try:
        raw_index = _mio.read_json(mpath)
        assembled = _mio.load_manifest(mpath)
    except Exception as exc:
        out("[audit-task] cannot read/assemble manifest: %s" % exc)
        return E_USAGE
    vm = _validator()
    pre_findings, _w = vm.validate(assembled)
    if pre_findings:
        out("[audit-task] the manifest is already invalid -- nothing written; "
            "fix these first:")
        for line in pre_findings:
            out("FINDING: " + line)
        return E_INVALID

    kind, node, phase = _find_target(assembled, tid)
    if kind is None:
        out("[audit-task] no task with id %r in %s" % (tid, mpath))
        return E_USAGE
    if kind != "task":
        # A phase reaches `done` through sign-off, not here, and the ids look
        # alike enough that guessing is wrong -- `_locked_start` draws the same
        # line at the other end.
        out("[audit-task] %s is a PHASE -- `done` closes one task, and a phase "
            "reaches done only through sign-off (/audit:review %s), which writes "
            "the review verdict and the merge stamp beside the status"
            % (tid, tid))
        return E_USAGE
    status = node.get("status")
    if status in _mio.TERMINAL:
        out("[audit-task] %s is already %s -- terminal work is not re-closed by "
            "this verb (edit the manifest deliberately if it is wrong)"
            % (tid, status))
        return E_USAGE
    if not _started(node):
        out("[audit-task] %s is %s and records no attempt, so closing it would "
            "lay a terminal state over a hole: nothing says the work was ever "
            "spawned, and `done` is the one state this verb will not re-decide "
            "afterwards. Record the attempt first (/audit:task start %s), then "
            "close it." % (tid, status, tid))
        return E_USAGE
    # BEFORE EITHER CLOSE ARM, `--no-change` included: the drive reaches `done`
    # by both, and a gate that grades nothing measures a no-change claim no
    # better than a commit. A started task may still move its gate
    # (`_FORWARD_ONLY`), so the remedy is the gate and not the mode.
    owed = _owed_case_gate_refusal(
        tid, phase, node,
        "Give it a gate that runs its case (/audit:task scope %s --gate "
        "<command>) and run that gate before closing." % (tid,), at_close=True)
    if owed:
        out(owed)
        return E_USAGE
    # Where git runs: `_doctor_setup.check_git`'s spelling, byte for byte -- the
    # project plus the config's `gitRoot`, absolute, for a workspace whose
    # repository is a subdirectory. A third answer here would send this verb to a
    # different repository from the one the doctor grades the same SHA in, and the
    # two verdicts would then disagree about one manifest.
    git_root = os.path.abspath(os.path.join(project,
                                            (config or {}).get("gitRoot") or "."))
    no_change, unverified, unasked = None, None, []
    filing_rows = _filing_rows(project, config, mpath)
    if args.no_change:
        # A BUG IS NEVER FIXED WITHOUT A FIX COMMIT. A done fix task derives its
        # bug `fixed` whatever its commit, so a no-change close would store the bug
        # fixed with no `fixedIn` - and the release guard stops counting it as
        # open. "Nothing needed to change" about a bug is a human verdict on the
        # bug, which `/audit:bug close` records.
        bugs = sorted(set(
            [str(node["bugId"])] if node.get("bugId") else []) | set(
            str(b.get("id")) for b in (assembled.get("bugs") or [])
            if isinstance(b, dict) and b.get("taskId") == tid and b.get("id")))
        if bugs:
            # CANCEL FIRST: `/audit:bug close` refuses while the bug's task is
            # in progress, and this task has started, so the other order fails
            # at its first step.
            out("[audit-task] %s is the fix task of %s -- a no-change close would "
                "mark the bug fixed with no fix commit. If nothing needed to "
                "change, cancel this task first (/audit:task cancel %s --reason "
                "...), then record the verdict on the bug: /audit:bug close %s "
                "not_a_bug|wontfix" % (tid, ", ".join(bugs), tid, bugs[0]))
            return E_USAGE
        moved, unasked = _no_change_moves(
            project, git_root, phase, node, plan=assembled,
            start_head=_start_head(project, config, node))
        if moved is None:
            out("[audit-task] REFUSED: %s closes --no-change, and whether its "
                "declared files changed since its start cannot be told:\n%s\n"
                "A no-change close claims that nothing moved, so it is never "
                "made over a span nobody read. Re-start the task "
                "(/audit:task start %s, which spends an attempt and records "
                "the head the branch stands on now), or close it --commit <sha> "
                "naming the work. Nothing written."
                % (tid, "\n".join(unasked), tid))
            return E_USAGE
        if moved:
            out("[audit-task] REFUSED: %s closes --no-change, and its declared "
                "files did change: %s. A close with no commit is never asked "
                "for review answers, so it is held to having none to give - "
                "close it --commit <sha> naming the work, or put the files back. "
                "Nothing written." % (tid, "; ".join(moved)))
            return E_USAGE
        sha = None
        no_change = {"reason": args.reason.strip(),
                     "examinedAt": _examined_head(git_root)}
    else:
        sha = (args.commit or "").strip()
        shape = _commit_shape_refusal(sha)
        if shape:
            out(shape)
            return E_USAGE
        refusal, unverified = _commit_git_note(git_root, sha)
        if refusal:
            out(refusal)
            return E_USAGE
        left, during, basis, named = _uncommitted_leftovers(
            project, config, mpath, raw_index, git_root, assembled, node)
        if named:
            out("[audit-task] plugin-owned state, not the task's edit, left out "
                "of this close and not refused: %s"
                % ("; ".join("%s (%s)" % item for item in named),))
        if left:
            out("[audit-task] REFUSED: %s closes on %s, but the working tree "
                "still holds changes that commit does not carry: %s. %s "
                "Nothing written." % (
                    tid, sha[:7], ", ".join(left),
                    "Commit them into the task's work, or declare them: "
                    "/audit:task scope %s --files <paths>." % (tid,)
                    if node.get("files") else
                    "This task declares no files, so the commit step staged "
                    "none of them: declare what it changes with "
                    "/audit:task scope %s --files <paths>, commit them, then "
                    "close." % (tid,)))
            return E_USAGE
        if during:
            out("[audit-task] REFUSED: %s closes on %s, and %s changed during "
                "this attempt with no in_progress task declaring %s (basis: "
                "%s) - the commit would reference work it does not contain. "
                "Widen the scope (/audit:task scope %s --files <paths>) and "
                "commit it, or remove %s. Nothing written."
                % (tid, sha[:7], ", ".join(during),
                   "it" if len(during) == 1 else "them", basis, tid,
                   "it" if len(during) == 1 else "them"))
            return E_USAGE
        evidence = _close_evidence_refusal(
            project, mpath, git_root, node, sha, unverified is None,
            filing_rows, attempt={
                "phase": phase, "plan": assembled,
                "startHead": _start_head(project, config, node),
                "records": (_bookkeeping_rels(project, config, mpath,
                                              raw_index, git_root)
                            + _scoped_commit.run_state_rels(project, config,
                                                            git_root))})
        if evidence:
            out("[audit-task] REFUSED: %s closes on %s, but %s. Nothing "
                "written." % (tid, sha[:7], evidence))
            return E_USAGE
    key, key_source, refusal = _review_key_for(config, node, phase)
    filed, unchecked = {}, []
    if refusal is None:
        filed, refusal, unchecked = _close_returns(
            project, mpath, node, args.from_return, filing_rows)
    if refusal is None:
        intent, intent_basis, intent_return, refusal = _close_intent(
            args, tid, filed, no_change is not None, (key, key_source),
            _fr.is_fix_task(node, phase))
    from_values = None
    if refusal is None and args.from_return:
        from_values, refusal = _from_return_values(filed, tid)
    # THE REVIEWER'S ANSWER IS ABOUT THE RECORD IT REVIEWED: one of a round
    # the writer has since replaced is set aside by its reader
    # (`_fr.reviewer_return`, its note among `unchecked`), so the review read
    # here is of the claims this close carries, and the line says which.
    review_line = None
    if refusal is None and intent_return is not None:
        review_line = _fr.review_record_binding(node, filed["reviewer"][1])[1]
    if refusal:
        out(refusal)
        return E_USAGE
    gate = _close_gate(project, mpath, assembled, phase, node)
    override = (args.override_verdict or "").strip() or None
    refused = _vb.close_refusal(gate)
    claimed, claim_line, _bound = ((None, None, False) if no_change is not None
                                   else _record_binding_refusal(
                                       node, gate, project, mpath, config))
    if claimed:
        out("[audit-task] REFUSED: %s cannot close on %s - %s. Nothing written."
            % (tid, sha[:7], claimed))
        return E_USAGE
    if refused and override is None:
        out("[audit-task] REFUSED: %s cannot close over its newest gate verdict - "
            "%s. Nothing written." % (tid, refused))
        out("    or pass %s \"<why this closes over it>\", which is journaled as %s"
            % (_vb.OVERRIDE_FLAG, _vb.ACTION_CLOSE_OVERRIDDEN))
        return E_USAGE
    # THE PROJECT'S OWN CONFIG, where `journal.enabled` lives. `_journal_cfg`
    # answers where a row is written and hands back None for a project that has
    # a config, which reads as enabled whatever the config says.
    if refused and not _journal_io.enabled(config or {}):
        out("[audit-task] REFUSED: %s was given and journal.enabled is false, so "
            "the close over its verdict would be recorded nowhere - an exception "
            "nobody can find afterwards is a gate quietly removed. The verdict: "
            "%s. Nothing written." % (_vb.OVERRIDE_FLAG, refused))
        return E_USAGE

    now = _utc_stamp.utc_stamp()
    verified = None if args.verified_by is None else _split_csv(args.verified_by)
    descriptive, technical, red_first = args.descriptive, args.technical, None
    if from_values is not None:
        descriptive, technical = (from_values["descriptive"],
                                  from_values["technical"])
        verified, red_first = from_values["verified"], from_values["redFirst"]
    was = _done_task(node, now, sha, descriptive, technical, verified,
                     intent, intent_basis=intent_basis,
                     no_change=no_change, red_first=red_first,
                     intent_return=intent_return)
    # The run is closed, so its start snapshot is spent: a reopened task starts
    # over and records its own, where a retry of this one kept it. The record
    # the marker names goes once the plan no longer carries it.
    spent = _spend_start_marker(node)
    # The key this close was held to, kept where nothing recorded one: a task
    # blocked from `pending` reaches here with no `start` having written it.
    _record_key(node, phase, key)
    stages, _refusal = _stage_values(args)
    _append_stages(node, stages)
    phase_id = phase.get("id")
    # THE FIX IS RECORDED ON ITS FINDINGS IN THIS WRITE: `add --fixes` named them
    # and no other verb has to be remembered afterwards.
    finding_changes = record_fix_on_findings(phase, tid, sha) if sha else []
    finding_changes = finding_changes + _stage_changes(tid, stages)
    # A bug this task fixes derives `fixed` (and its `fixedIn`) from this close, so
    # both are stored on the bug - in the index, which is where `bugs[]` lives.
    settled = _settle(assembled, set(
        ("bug", b.get("id")) for b in (assembled.get("bugs") or [])
        if isinstance(b, dict) and b.get("taskId") == tid))
    snap = _snapshot(_write_paths(project, mpath, raw_index, phase_id))
    try:
        written = _write_add(project, mpath, raw_index, assembled, phase_id, False,
                             index_fields=("bugs",) if settled else ())
    except Exception as exc:
        _restore(snap)
        out("[audit-task] write failed -- manifest restored: %s" % exc)
        return E_INVALID
    written_manifest = {}
    try:
        written_manifest = _mio.load_manifest(mpath)
        findings, warnings = vm.validate(written_manifest)
    except Exception as exc:
        findings, warnings = ["cannot re-read the written manifest: %s" % exc], []
    if findings:
        _restore(snap)
        out("[audit-task] REFUSED: the close would leave the manifest invalid "
            "-- every written file rolled back, nothing kept:")
        for line in findings:
            out("FINDING: " + line)
        return E_INVALID
    if refused:
        # AFTER THE WRITE STANDS AND BEFORE ANYTHING ELSE IS SAID: a close over
        # its verdict that the trail did not take is rolled back, so no `done`
        # stands over a refusal with nothing saying why.
        ids = {"taskId": tid, "phaseId": phase_id}
        taken = _journal_row(project, config, mpath, _vb.ACTION_CLOSE_OVERRIDDEN,
                             _vb.override_summary(ids, gate, override),
                             _vb.override_details(ids, gate, override))
        if not taken.get("journaled"):
            _restore(snap)
            out("[audit-task] REFUSED: the journal row recording the close over "
                "its verdict could NOT be written, so every written file was "
                "rolled back and nothing kept. The verdict: %s" % (refused,))
            return E_INVALID

    _drop_start_records(git_root, [spent])
    jres = _journal_done(project, config, mpath, tid, phase_id, was, node,
                         finding_changes)
    index_note = _index_dirty_note(written, mpath, project, phase_id)
    branch_note = _phase_branch_note(git_root, phase, cwd=git_root)
    open_left = _still_open(phase)
    outcome = node.get("outcome") if isinstance(node.get("outcome"), dict) else {}
    if args.as_json:
        result = {"ok": True, "id": tid, "phase": phase_id,
                  "status": node.get("status"),
                  "completedAt": node.get("completedAt"),
                  "commit": node.get("commit"),
                  # None for a no-change close: there is no commit to have
                  # verified, and False would read as one git could not find.
                  "commitVerified": (None if no_change is not None
                                     else unverified is None),
                  "noChange": no_change,
                  # Declared entries outside the git root, which no-change
                  # could not ask git about - named, never dropped.
                  "noChangeUnasked": [n.strip() for n in unasked],
                  "was": was["status"],
                  "outcome": {"descriptive": outcome.get("descriptive"),
                              "technical": outcome.get("technical")},
                  "verifiedBy": node.get("verifiedBy"),
                  # ABSENT (None) is its own answer and reads apart from every
                  # word `intentCheck.answer` can hold - a close with no such
                  # answer must not render as one that agrees.
                  "intentCheck": node.get("intentCheck"),
                  "redFirst": node.get("redFirst"),
                  "changes": _done_changes(tid, was, node) + finding_changes,
                  "phaseOpenTasks": open_left,
                  "phaseComplete": not open_left,
                  "phaseStatus": _mio.effective_phase_status(phase),
                  "gate": _gate_key(gate, refused, override),
                  # What the close said of the writer's record: bound, not
                  # compared, or none held - None only for a no-change close.
                  "writerClaim": claim_line,
                  # What the close said of the record the reviewer reviewed -
                  # None when no reviewer answer was read.
                  "reviewedRecord": review_line,
                  # Each return this close read with no filing row to compare
                  # it against - an empty list is every one checked or none read.
                  "returnsUnchecked": unchecked,
                  "stored": settled,
                  "written": written,
                  "warnings": _wg.collapse_machine(warnings, written_manifest)}
        result.update(jres)
        result.update(stdin_notes_key(args))
        result.update(project_basis_key(args))
        result.update(_index_dirty_key(index_note))
        result.update(_phase_branch_key(branch_note))
        out(json.dumps(result, indent=2, sort_keys=True))
        return 0
    out("[audit-task] %s done in %s -- was %s" % (tid, phase_id, was["status"]))
    out("  completedAt %s" % (node.get("completedAt"),))
    for line in _gate_lines(gate, refused, override):
        out(line)
    if claim_line:
        out("  claims: %s" % (claim_line,))
    if review_line:
        out("  review: %s" % (review_line,))
    if no_change is not None:
        out("  commit none -- closed with NO CHANGE: %s" % (no_change["reason"],))
        out("  examinedAt: %s" % (no_change["examinedAt"] or
                                  "NOT RECORDED -- git could not name HEAD here, "
                                  "so the claim names no commit it was measured "
                                  "against",))
        for line in unasked:
            out(line)
    else:
        out("  commit %s" % (node.get("commit"),))
    if unverified:
        out(unverified)
    for line in unchecked:
        out("  " + line)
    # EACH LINE CARRIES ITS BASIS, THE ABSENT ONE INCLUDED. A close that said
    # nothing about the outcome would read as a close that recorded one; these are
    # the fields sign-off and the report render, and the caller is the only one who
    # can still supply them.
    for half, flag in (("descriptive", "--descriptive"),
                       ("technical", "--technical")):
        if outcome.get(half):
            out("  outcome.%s: %s" % (half, outcome[half]))
        else:
            out("  outcome.%s: not recorded -- pass %s" % (half, flag))
    if node.get("verifiedBy"):
        out("  verifiedBy: %s" % ", ".join(str(v) for v in node["verifiedBy"]))
    else:
        out("  verifiedBy: not recorded -- pass --verified-by with the test "
            "names this task added")
    # NO ANSWER READS DIFFERENTLY FROM A NEGATIVE ONE, which is the whole
    # point of this line: a reviewer call that never reached this close and
    # an explicit `diverges` are opposite facts, and a shared "not recorded"
    # sentence would flatten them into one. The word itself is quoted rather
    # than paraphrased, the same rule `--descriptive`/`--technical` follow.
    intent_check = node.get("intentCheck")
    if isinstance(intent_check, dict) and intent_check.get("answer"):
        out("  intentCheck: %s (commit %s)%s"
            % (intent_check["answer"], intent_check.get("commit") or "none",
               " -- basis: %s" % intent_check["basis"]
               if intent_check.get("basis") else
               " -- review.perTask reads phase: the phase review answers it, "
               "and sign-off refuses until it does"
               if intent_check["answer"] == _fr.INTENT_DEFERRED else ""))
    else:
        out("  intentCheck: NO ANSWER RECORDED -- pass --intent %s"
            % ("|".join(INTENT_ANSWERS),))
    if red_first is not None:
        out("  redFirst: %s, from the executor's filed return"
            % ((node.get("redFirst") or {}).get("status"),))
    if open_left:
        out("  %s still has open work: %s" % (phase_id, ", ".join(open_left)))
    else:
        out("  %s has no open task left -- SIGN-OFF is what closes a phase and "
            "this verb does not: it reads %r, sign-off due, until the review "
            "(/audit:review %s) is recorded with /audit:phase signoff %s"
            % (phase_id, _mio.effective_phase_status(phase), phase_id, phase_id))
    for line in _settled_lines(settled):
        out(line)
    for line in _wg.collapse(warnings, written_manifest):
        out("WARNING: " + line)
    if not jres.get("journaled") and jres.get("journaledWhy") == "failed":
        out(_not_journaled_line(jres, "the task.done row"))
    out("  written: %s" % ", ".join(written))
    if index_note:
        out(index_note)
    if branch_note:
        out(branch_note)
    return 0


# --- reopen: a done task back to pending, or a refusal naming the way forward ---
# `commands/run.md`'s re-open was a hand edit of six task fields and the linked
# bug's two, which is why it had no refusal: nothing asked what the phase around the
# task said. A SIGNED-OFF PHASE REFUSES, closed or awaiting its merge. Its verdict
# reviewed the work as it stands and sign-off is not re-decided, so a task re-opened
# under it could never be signed off again - and once the phase's `done` is stored,
# a stored done winning inside the derivation leaves `done` over open work, a
# finding every verb after it refuses on, the one that would close the task
# included. New work under a signed-off phase is a new task in an open phase, or a
# bug.
def cmd_reopen(args, out):
    project = _resolve_project(args)
    if not os.path.isdir(project):
        out("[audit-task] not a directory: %s" % project)
        return E_USAGE
    tid = (args.title or "").strip()          # positional: the id to re-open
    if not tid:
        out("[audit-task] reopen needs a task id")
        return E_USAGE
    reason = (args.reason or "").strip()
    if not reason:
        out("[audit-task] reopen needs --reason \"<why>\" -- undoing a close with "
            "no recorded why is the hand edit this verb replaces")
        return E_USAGE
    return _under_lock(args, project, out,
                       lambda config, mpath: _locked_reopen(
                           args, project, config, mpath, tid, reason, out))


def _reopen_refusal(kind, node, phase, tid):
    """Why `tid` cannot be re-opened, or None."""
    if kind is None:
        return "no task with id %r in this plan" % (tid,)
    if kind != "task":
        return ("%s is a PHASE -- `reopen` takes one task id, and a phase is "
                "closed by sign-off, which is not re-decided" % (tid,))
    if node.get("status") != "done":
        return ("%s is %s, not done -- there is no close to undo"
                % (tid, node.get("status")))
    pid = phase.get("id")
    if _mio.effective_phase_status(phase) in _mio.TERMINAL \
            or _mio.signoff_recorded(phase):
        return ("%s's phase %s is signed off (%s) -- its verdict reviewed the work "
                "as it stands and is not re-decided, so a task re-opened under it "
                "could never be signed off again. Put the new work in an open "
                "phase (/audit:task add \"<title>\" --phase <open phase>), or "
                "report it as a bug (/audit:bug add)"
                % (tid, pid, _mio.effective_phase_status(phase)
                   if _mio.effective_phase_status(phase) in _mio.TERMINAL
                   else "review.status %s" % ((phase.get("review") or {})
                                              .get("status"),)))
    return None


def _unresolve_findings(assembled, tid):
    """`(phase_ids, changes)` after taking `tid`'s commit off every review finding
    that recorded it as its fix - mutating those phases' reviews in place.

    A FINDING'S FIX COMMIT IS A COPY taken when `resolve-finding` ran, and the
    tally counts the copies. A re-opened task has no close any more, so a finding
    still naming its commit would go on reading as fixed by work the plan has just
    undone. `fixTask` stays - the task is still the one meant to fix it - and the
    resolution goes back to what the reviewer asked for.
    """
    phase_ids, changes = [], []
    for ph in (assembled.get("phases") or []):
        review = ph.get("review") if isinstance(ph, dict) else None
        listed = review.get("findings") if isinstance(review, dict) else None
        if not isinstance(listed, list):
            continue
        hits = [i for i, f in enumerate(listed) if isinstance(f, dict)
                and f.get("fixTask") == tid and f.get("commit")]
        if not hits:
            continue
        findings = list(listed)
        for i in hits:
            was = findings[i]
            entry = dict(was)
            entry.pop("commit", None)
            if entry.get("status") == "fixed":
                entry.pop("status")
            asked = _FIXED_PREFIX.sub("", (was.get("resolution") or "").strip())
            entry["resolution"] = asked or was.get("resolution")
            findings[i] = entry
            changes.append({"id": was.get("id"), "field": "commit",
                            "from": was.get("commit"), "to": None})
        was_outcome = review.get("outcome")
        new_review = dict(review, findings=findings,
                          outcome=outcome_with_tally(was_outcome, findings))
        changes.append({"id": ph.get("id"), "field": "review.outcome",
                        "from": _journal_outcome(was_outcome),
                        "to": _journal_outcome(new_review["outcome"])})
        ph["review"] = new_review
        phase_ids.append(ph.get("id"))
    return phase_ids, changes


def _locked_reopen(args, project, config, mpath, tid, reason, out):
    try:
        raw_index = _mio.read_json(mpath)
        assembled = _mio.load_manifest(mpath)
    except Exception as exc:
        out("[audit-task] cannot read/assemble manifest: %s" % exc)
        return E_USAGE
    vm = _validator()
    pre_findings, _w = vm.validate(assembled)
    if pre_findings:
        out("[audit-task] the manifest is already invalid -- nothing written; "
            "fix these first:")
        for line in pre_findings:
            out("FINDING: " + line)
        return E_INVALID
    kind, node, phase = _find_target(assembled, tid)
    refusal = _reopen_refusal(kind, node, phase, tid)
    if refusal:
        out("[audit-task] " + refusal)
        return E_USAGE
    phase_id = phase.get("id")
    changes = []

    def put(holder, rid, field, value):
        if holder.get(field) != value:
            changes.append({"id": rid, "field": field, "from": holder.get(field),
                            "to": value})
        holder[field] = value

    put(node, tid, "status", "pending")
    put(node, tid, "attempts", 0)
    put(node, tid, "commit", None)
    put(node, tid, "completedAt", None)
    put(node, tid, "verifiedBy", [])
    put(node, tid, "outcome", {"technical": None, "descriptive": None})
    if "intentCheck" in node:
        changes.append({"id": tid, "field": "intentCheck",
                        "from": node.pop("intentCheck"), "to": None})
    bugs = [b for b in (assembled.get("bugs") or [])
            if isinstance(b, dict) and b.get("taskId") == tid
            and b.get("status") not in _mio.HUMAN_BUG_VERDICT]
    for bug in bugs:
        put(bug, bug.get("id"), "status", "in_progress")
        put(bug, bug.get("id"), "fixedIn", None)
    unresolved, finding_changes = _unresolve_findings(assembled, tid)
    changes.extend(finding_changes)
    phase_ids = [phase_id] + [p for p in unresolved if p != phase_id]
    snap = _snapshot([path for pid in phase_ids
                      for path in _write_paths(project, mpath, raw_index, pid)])
    try:
        written = []
        for pid in phase_ids:
            for rel in _write_add(project, mpath, raw_index, assembled, pid, False,
                                  index_fields=("bugs",) if bugs else ()):
                if rel not in written:
                    written.append(rel)
    except Exception as exc:
        _restore(snap)
        out("[audit-task] write failed -- manifest restored: %s" % exc)
        return E_INVALID
    try:
        written_manifest = _mio.load_manifest(mpath)
        findings, warnings = vm.validate(written_manifest)
    except Exception as exc:
        written_manifest, findings, warnings = {}, ["cannot re-read the written "
                                                    "manifest: %s" % exc], []
    if findings:
        _restore(snap)
        out("[audit-task] REFUSED: the re-open would leave the manifest invalid "
            "-- every written file rolled back, nothing kept:")
        for line in findings:
            out("FINDING: " + line)
        return E_INVALID
    jres = _journal_row(project, config, mpath, "task.reopen",
                        "%s re-opened in %s: %s" % (tid, phase_id, reason),
                        {"taskId": tid, "phaseId": phase_id, "reason": reason,
                         "changes": changes})
    index_note = _index_dirty_note(written, mpath, project, phase_id)
    if args.as_json:
        result = {"ok": True, "id": tid, "phase": phase_id, "status": "pending",
                  "reason": reason, "changes": changes,
                  "bugs": [b.get("id") for b in bugs], "written": written,
                  "warnings": _wg.collapse_machine(warnings, written_manifest)}
        result.update(jres)
        result.update(stdin_notes_key(args))
        result.update(project_basis_key(args))
        result.update(_index_dirty_key(index_note))
        out(json.dumps(result, indent=2, sort_keys=True))
        return 0
    out("[audit-task] %s re-opened in %s -- pending, its close cleared: %s"
        % (tid, phase_id, reason))
    for bug in bugs:
        out("  bug %s back to in_progress, fixedIn cleared" % (bug.get("id"),))
    for change in finding_changes:
        if change["field"] == "commit":
            out("  finding %s no longer records a fix commit" % (change["id"],))
    for line in _wg.collapse(warnings, written_manifest):
        out("WARNING: " + line)
    if not jres.get("journaled") and jres.get("journaledWhy") == "failed":
        out(_not_journaled_line(jres, "the task.reopen row"))
    out("  written: %s" % ", ".join(written))
    if index_note:
        out(index_note)
    return 0


# --- block, note, move: the hand edits operators kept making ---------------------
# Each of these was a documented or reported hand edit: `blocked` set with the
# reason living nowhere but a chat, a finding appended to a description `scope`
# refuses on a started task, and `commands/task.md`'s six-step move procedure run
# with Edit. They take the path every mutating verb here takes - the index lock,
# validate before and after, byte-for-byte rollback on findings, a journal row.
def _validator():
    """The manifest rules with the plan schema LOADED ONCE and bound in.

    A verb validates before its write and again after it; both calls share
    the one schema read here, so `validate()` itself reads no file. A schema
    that cannot be read is this entry point's finding: it is carried on every
    validation the verb makes, so a verb with a pre-write check refuses there,
    and it is exposed as `unreadable` for the verbs that validate only after
    writing, which refuse on it up front (`_refuse_broken_install`)."""
    rules = _panel_write._cores()[0]
    schema, unreadable = rules.load_validation_schema()

    def validate(manifest):
        findings, warnings = rules.validate(manifest, schema=schema)
        return list(unreadable) + findings, warnings
    return types.SimpleNamespace(validate=validate, unreadable=list(unreadable))


def _refuse_broken_install(vm, out):
    """E_INVALID after saying so, or None: a verb whose only validation runs
    after its write asks this first, so a broken install is refused before
    anything is written rather than rolled back as if the change were at fault."""
    if not vm.unreadable:
        return None
    out("[audit-task] the plugin install is broken -- nothing written:")
    for line in vm.unreadable:
        out("FINDING: " + line)
    return E_INVALID


def _read_plan(mpath, out):
    """`(raw_index, assembled, validator)`, or the exit code after saying why not.

    The read and the refusal of an already-invalid plan that every verb below
    starts with: a write laid on top of findings would be blamed for them.
    """
    try:
        raw_index = _mio.read_json(mpath)
        assembled = _mio.load_manifest(mpath)
    except Exception as exc:
        out("[audit-task] cannot read/assemble manifest: %s" % exc)
        return E_USAGE
    vm = _validator()
    pre_findings, _w = vm.validate(assembled)
    if pre_findings:
        out("[audit-task] the manifest is already invalid -- nothing written; "
            "fix these first:")
        for line in pre_findings:
            out("FINDING: " + line)
        return E_INVALID
    return raw_index, assembled, vm


def _write_plan(project, mpath, raw_index, assembled, vm, phase_ids, what, out,
                files_changed=False, index_fields=()):
    """`(written, written_manifest, warnings)`, or the exit code after a rollback.

    SEVERAL PHASES IN ONE WRITE, which is what `move` needs and `_write_add`
    alone does not do: the task leaves one shard and joins another, and a
    reference to it can sit in a third. Every file any of them may touch is
    snapshotted BEFORE the first write, so a refusal restores all of them.
    """
    paths = [mpath]
    for pid in phase_ids:
        for path in _write_paths(project, mpath, raw_index, pid):
            if path not in paths:
                paths.append(path)
    snap = _snapshot(paths)
    written = []
    try:
        if not _mio.is_sharded(raw_index) or not phase_ids:
            written = _write_add(project, mpath, raw_index, assembled,
                                 phase_ids[0] if phase_ids else None,
                                 files_changed, index_fields=index_fields)
        else:
            for pid in phase_ids:
                for rel in _write_add(project, mpath, raw_index, assembled, pid,
                                      files_changed, index_fields=index_fields):
                    if rel not in written:
                        written.append(rel)
    except Exception as exc:
        _restore(snap)
        out("[audit-task] write failed -- manifest restored: %s" % exc)
        return E_INVALID
    try:
        written_manifest = _mio.load_manifest(mpath)
        findings, warnings = vm.validate(written_manifest)
    except Exception as exc:
        written_manifest, findings, warnings = {}, ["cannot re-read the written "
                                                    "manifest: %s" % exc], []
    if findings:
        _restore(snap)
        out("[audit-task] REFUSED: %s would leave the manifest invalid -- every "
            "written file rolled back, nothing kept:" % (what,))
        for line in findings:
            out("FINDING: " + line)
        return E_INVALID
    return written, written_manifest, warnings


def _task_target(assembled, tid, verb):
    """`(task, phase, None)` for a task id, or `(None, None, refusal)`.

    A phase id is refused by name for `_locked_done`'s reason: the ids look alike
    enough that guessing between them guesses wrong.
    """
    kind, node, phase = _find_target(assembled, tid)
    if kind is None:
        return None, None, "no task with id %r in this plan" % (tid,)
    if kind != "task":
        return None, None, ("%s is a PHASE -- `%s` takes one task id"
                            % (tid, verb))
    return node, phase, None


def _report_tail(out, jres, action, warnings, written_manifest, written,
                 index_note):
    """The lines every verb below ends on, in the order the others print them."""
    for line in _wg.collapse(warnings, written_manifest):
        out("WARNING: " + line)
    if not jres.get("journaled") and jres.get("journaledWhy") == "failed":
        out(_not_journaled_line(jres, "the %s row" % (action,)))
    out("  written: %s" % ", ".join(written))
    if index_note:
        out(index_note)


def _json_tail(result, args, jres, warnings, written_manifest, index_note):
    """The keys every verb's `--json` block carries beside its own."""
    result["warnings"] = _wg.collapse_machine(warnings, written_manifest)
    result.update(jres)
    result.update(stdin_notes_key(args))
    result.update(project_basis_key(args))
    result.update(_index_dirty_key(index_note))
    return json.dumps(result, indent=2, sort_keys=True)


# `block`: the status the orchestrator sets on exhausted attempts and on a
# refused start, and the one an operator sets for a dependency no id can name -
# another team's endpoint, a reply nobody has sent. `blockedBy` refuses such a
# dependency on purpose (nothing could clear it), so the reason lives beside the
# status, and `start` clears it when the task runs again.
def cmd_block(args, out):
    project = _resolve_project(args)
    if not os.path.isdir(project):
        out("[audit-task] not a directory: %s" % project)
        return E_USAGE
    tid = (args.title or "").strip()          # positional: the id to block
    if not tid:
        out("[audit-task] block needs a task id")
        return E_USAGE
    reason = (args.reason or "").strip()
    if not reason:
        out("[audit-task] block needs --reason \"<what it is waiting on>\" -- a "
            "task blocked with no recorded why is the hand edit this verb "
            "replaces, and nobody can tell when it may run again")
        return E_USAGE
    return _under_lock(args, project, out,
                       lambda config, mpath: _locked_block(
                           args, project, config, mpath, tid, reason, out))


def _locked_block(args, project, config, mpath, tid, reason, out):
    plan = _read_plan(mpath, out)
    if isinstance(plan, int):
        return plan
    raw_index, assembled, vm = plan
    node, phase, refusal = _task_target(assembled, tid, "block")
    if refusal:
        out("[audit-task] " + refusal)
        return E_USAGE
    status = node.get("status")
    if status in _mio.TERMINAL:
        out("[audit-task] %s is already %s -- terminal work is not blocked; the "
            "follow-up is a new task (/audit:task add)" % (tid, status))
        return E_USAGE
    if status == "held":
        out("[audit-task] %s is held: %s -- a block would overwrite the hold's "
            "reason; lift the hold first (`release %s --reason ...`)"
            % (tid, node.get("blockedReason") or "(no reason recorded)", tid))
        return E_USAGE
    if status == "blocked":
        out("[audit-task] %s is already blocked: %s -- the reason on record "
            "stands; add what changed with /audit:task note %s --text \"...\""
            % (tid, node.get("blockedReason") or "(no reason recorded)", tid))
        return E_USAGE
    phase_id = phase.get("id")
    changes = [{"id": tid, "field": "status", "from": status, "to": "blocked"},
               {"id": tid, "field": "blockedReason",
                "from": node.get("blockedReason"), "to": reason}]
    node["status"] = "blocked"
    node["blockedReason"] = reason
    wrote = _write_plan(project, mpath, raw_index, assembled, vm, [phase_id],
                        "the block", out)
    if isinstance(wrote, int):
        return wrote
    written, written_manifest, warnings = wrote
    jres = _journal_row(project, config, mpath, "task.block",
                        "%s blocked in %s, was %s: %s"
                        % (tid, phase_id, status, reason),
                        {"taskId": tid, "phaseId": phase_id, "reason": reason,
                         "changes": changes})
    index_note = _index_dirty_note(written, mpath, project, phase_id)
    linked = bool(((assembled.get("meta") or {}).get("ado") or {}))
    if args.as_json:
        out(_json_tail({"ok": True, "id": tid, "phase": phase_id,
                        "status": "blocked", "was": status, "reason": reason,
                        "changes": changes, "adoEchoOwed": linked,
                        "written": written},
                       args, jres, warnings, written_manifest, index_note))
        return 0
    out("[audit-task] %s blocked in %s -- was %s: %s"
        % (tid, phase_id, status, reason))
    if linked:
        out("  ADO: this plan links a board, and a task entering blocked owes the "
            "ADO echo (reference/orchestrator.md -> ADO echo) - this verb does "
            "not send it")
    _report_tail(out, jres, "task.block", warnings, written_manifest, written,
                 index_note)
    return 0


# `unblock`: the way back for a task that is stopped without being run. It has two
# arms, told apart by the attempts spent against the ceiling:
#   - attempts at the ceiling: `start` refuses the task, `--force` included, because
#     the ceiling is what makes a human look at a task that keeps failing; and the
#     reset that followed the human's look was a hand edit of `attempts`. The verb
#     resets the count, and clears the block when there is one.
#   - a BLOCKED task with attempts left (held on purpose, or blocked before the
#     ceiling): `start` would run it, and no other verb clears a block without
#     running the task, so the verb clears the block (status pending, no
#     `blockedReason`) and leaves `attempts` as recorded.
# Either way it takes the human's reason, records it on a row, and touches the
# count and the block, nothing else. A pending or running task with attempts left
# has neither a block nor a spent count, and is refused.
def cmd_unblock(args, out):
    project = _resolve_project(args)
    if not os.path.isdir(project):
        out("[audit-task] not a directory: %s" % project)
        return E_USAGE
    tid = (args.title or "").strip()          # positional: the id to unblock
    if not tid:
        out("[audit-task] unblock needs a task id")
        return E_USAGE
    reason = (args.reason or "").strip()
    if not reason:
        out("[audit-task] unblock needs --reason \"<the human's words>\" -- the "
            "attempt ceiling exists so a human looks at a task that keeps "
            "failing, and a reset with no recorded why is the hand edit this "
            "verb replaces")
        return E_USAGE
    return _under_lock(args, project, out,
                       lambda config, mpath: _locked_unblock(
                           args, project, config, mpath, tid, reason, out))


def _unblock_refusal(node, tid):
    """Why `node` has nothing to unblock, or None: it is terminal, or it is not
    blocked and has attempts left. A BLOCKED task is always this verb's - at the
    ceiling it has a count to reset, below it only the block to clear. A pending
    or running task with attempts left has neither, and `start` is the verb that
    takes it."""
    status = node.get("status")
    if status in _mio.TERMINAL:
        return ("%s is already %s -- terminal work is not unblocked; the "
                "follow-up is a new task (/audit:task add)" % (tid, status))
    if status == "blocked":
        return None
    if status == "held":
        return ("%s is held, not blocked -- `release %s --reason ...` lifts a "
                "hold" % (tid, tid))
    attempts = _mio.recorded_attempt(node) or 0
    if attempts < _attempt_ceiling(node):
        return ("%s is %s with %s of %s attempt(s) spent -- `start %s` still "
                "runs it, so there is no spent count to reset"
                % (tid, status, attempts, _attempt_ceiling(node), tid))
    return None


def _locked_unblock(args, project, config, mpath, tid, reason, out):
    plan = _read_plan(mpath, out)
    if isinstance(plan, int):
        return plan
    raw_index, assembled, vm = plan
    node, phase, refusal = _task_target(assembled, tid, "unblock")
    if refusal is None:
        refusal = _unblock_refusal(node, tid)
    if refusal:
        out("[audit-task] " + refusal)
        return E_USAGE
    status = node.get("status")
    phase_id = phase.get("id")
    spent = _mio.recorded_attempt(node) or 0
    reset = spent >= _attempt_ceiling(node)
    changes = []
    if reset:
        changes.append({"id": tid, "field": "attempts",
                        "from": node.get("attempts"), "to": 0})
        node["attempts"] = 0
    if status == "blocked":
        changes += [{"id": tid, "field": "status", "from": status,
                     "to": "pending"},
                    {"id": tid, "field": "blockedReason",
                     "from": node.get("blockedReason"), "to": None}]
        node["status"] = "pending"
        node.pop("blockedReason", None)
    wrote = _write_plan(project, mpath, raw_index, assembled, vm, [phase_id],
                        "the unblock", out)
    if isinstance(wrote, int):
        return wrote
    written, written_manifest, warnings = wrote
    jres = _journal_row(project, config, mpath, "task.unblock",
                        "%s unblocked in %s, was %s: %s"
                        % (tid, phase_id, status, reason),
                        {"taskId": tid, "phaseId": phase_id, "reason": reason,
                         "changes": changes})
    index_note = _index_dirty_note(written, mpath, project, phase_id)
    linked = bool(((assembled.get("meta") or {}).get("ado") or {}))
    if args.as_json:
        out(_json_tail({"ok": True, "id": tid, "phase": phase_id,
                        "status": node.get("status"), "was": status,
                        "attempts": 0 if reset else spent, "reason": reason,
                        "changes": changes,
                        "adoEchoOwed": linked and status == "blocked",
                        "written": written},
                       args, jres, warnings, written_manifest, index_note))
        return 0
    out("[audit-task] %s unblocked in %s -- %s, %s: %s"
        % (tid, phase_id, node.get("status"),
           "attempts reset to 0" if reset
           else "attempts kept at %s" % (spent,), reason))
    if linked and status == "blocked":
        out("  ADO: this plan links a board, and a task leaving blocked owes the "
            "ADO echo - this verb does not send it")
    _report_tail(out, jres, "task.unblock", warnings, written_manifest, written,
                 index_note)
    return 0


# `hold` and `release`: a task parked on purpose, and the way back. `held` is not
# `blocked`: a block waits on something (an endpoint, a reply, attempts spent) and
# the gate counts it, where a hold is a decision to leave the task alone - the
# ready set skips it and the gate does not count it. The reason is mandatory for
# the same cause `block`'s is, and rides in the same `blockedReason` key, so the
# merge rule that carries a block's status and reason carries a hold's too. A hold
# is refused on terminal work, on a running task (a task in motion is stopped by
# `block`, not parked), on one already held, whose reason stands, and on a blocked
# one: holding it would overwrite the block's reason, and `release` would then
# return it to pending with the block cleared and no `unblock` recorded.
def cmd_hold(args, out):
    project = _resolve_project(args)
    if not os.path.isdir(project):
        out("[audit-task] not a directory: %s" % project)
        return E_USAGE
    tid = (args.title or "").strip()          # positional: the id to hold
    if not tid:
        out("[audit-task] hold needs a task id")
        return E_USAGE
    reason = (args.reason or "").strip()
    if not reason:
        out("[audit-task] hold needs --reason \"<why it is left alone>\" -- a "
            "task held with no recorded why is one nobody can release with "
            "confidence, and the validator refuses it")
        return E_USAGE
    return _under_lock(args, project, out,
                       lambda config, mpath: _locked_hold(
                           args, project, config, mpath, tid, reason, out))


def _hold_refusal(node, tid):
    """Why `node` cannot be held, or None."""
    status = node.get("status")
    if status in _mio.TERMINAL:
        return ("%s is already %s -- terminal work is not held; the follow-up "
                "is a new task (/audit:task add)" % (tid, status))
    if status == "held":
        return ("%s is already held: %s -- the reason on record stands; add what "
                "changed with /audit:task note %s --text \"...\""
                % (tid, node.get("blockedReason") or "(no reason recorded)", tid))
    if status == "blocked":
        return ("%s is blocked: %s -- a block is cleared with `unblock %s "
                "--reason ...`, and held only once it is not blocked; a hold "
                "would overwrite the reason on record"
                % (tid, node.get("blockedReason") or "(no reason recorded)", tid))
    if status == "in_progress":
        return ("%s is running -- a task in motion is stopped with `block %s "
                "--reason ...`, and held only once it is not running" % (tid, tid))
    return None


def _locked_hold(args, project, config, mpath, tid, reason, out):
    plan = _read_plan(mpath, out)
    if isinstance(plan, int):
        return plan
    raw_index, assembled, vm = plan
    node, phase, refusal = _task_target(assembled, tid, "hold")
    if refusal is None:
        refusal = _hold_refusal(node, tid)
    if refusal:
        out("[audit-task] " + refusal)
        return E_USAGE
    status = node.get("status")
    phase_id = phase.get("id")
    changes = [{"id": tid, "field": "status", "from": status, "to": "held"},
               {"id": tid, "field": "blockedReason",
                "from": node.get("blockedReason"), "to": reason}]
    node["status"] = "held"
    node["blockedReason"] = reason
    wrote = _write_plan(project, mpath, raw_index, assembled, vm, [phase_id],
                        "the hold", out)
    if isinstance(wrote, int):
        return wrote
    written, written_manifest, warnings = wrote
    jres = _journal_row(project, config, mpath, "task.hold",
                        "%s held in %s, was %s: %s"
                        % (tid, phase_id, status, reason),
                        {"taskId": tid, "phaseId": phase_id, "reason": reason,
                         "changes": changes})
    index_note = _index_dirty_note(written, mpath, project, phase_id)
    linked = bool(((assembled.get("meta") or {}).get("ado") or {}))
    if args.as_json:
        out(_json_tail({"ok": True, "id": tid, "phase": phase_id,
                        "status": "held", "was": status, "reason": reason,
                        "changes": changes, "adoEchoOwed": linked,
                        "written": written},
                       args, jres, warnings, written_manifest, index_note))
        return 0
    out("[audit-task] %s held in %s -- was %s: %s" % (tid, phase_id, status, reason))
    if linked:
        out("  ADO: this plan links a board, and a task entering held owes the "
            "ADO echo (reference/orchestrator.md -> ADO echo) - this verb does "
            "not send it")
    _report_tail(out, jres, "task.hold", warnings, written_manifest, written,
                 index_note)
    return 0


def cmd_release(args, out):
    project = _resolve_project(args)
    if not os.path.isdir(project):
        out("[audit-task] not a directory: %s" % project)
        return E_USAGE
    tid = (args.title or "").strip()          # positional: the id to release
    if not tid:
        out("[audit-task] release needs a task id")
        return E_USAGE
    reason = (args.reason or "").strip()
    if not reason:
        out("[audit-task] release needs --reason \"<what changed>\" -- the hold "
            "was a recorded decision, and lifting it with no recorded why is the "
            "hand edit this verb replaces")
        return E_USAGE
    return _under_lock(args, project, out,
                       lambda config, mpath: _locked_release(
                           args, project, config, mpath, tid, reason, out))


def _locked_release(args, project, config, mpath, tid, reason, out):
    plan = _read_plan(mpath, out)
    if isinstance(plan, int):
        return plan
    raw_index, assembled, vm = plan
    node, phase, refusal = _task_target(assembled, tid, "release")
    if refusal is None and node.get("status") != "held":
        refusal = ("%s is %s, not held -- `release` lifts a hold and nothing "
                   "else (a blocked task is `unblock`'s)"
                   % (tid, node.get("status")))
    if refusal:
        out("[audit-task] " + refusal)
        return E_USAGE
    phase_id = phase.get("id")
    held_for = node.get("blockedReason")
    changes = [{"id": tid, "field": "status", "from": "held", "to": "pending"},
               {"id": tid, "field": "blockedReason", "from": held_for, "to": None}]
    node["status"] = "pending"
    node.pop("blockedReason", None)
    wrote = _write_plan(project, mpath, raw_index, assembled, vm, [phase_id],
                        "the release", out)
    if isinstance(wrote, int):
        return wrote
    written, written_manifest, warnings = wrote
    jres = _journal_row(project, config, mpath, "task.release",
                        "%s released in %s, held for %s: %s"
                        % (tid, phase_id, held_for or "(no reason recorded)",
                           reason),
                        {"taskId": tid, "phaseId": phase_id, "reason": reason,
                         "changes": changes})
    index_note = _index_dirty_note(written, mpath, project, phase_id)
    if args.as_json:
        out(_json_tail({"ok": True, "id": tid, "phase": phase_id,
                        "status": "pending", "was": "held", "reason": reason,
                        "heldFor": held_for, "changes": changes,
                        "written": written},
                       args, jres, warnings, written_manifest, index_note))
        return 0
    out("[audit-task] %s released in %s -- pending again, held for %s: %s"
        % (tid, phase_id, held_for or "(no reason recorded)", reason))
    _report_tail(out, jres, "task.release", warnings, written_manifest, written,
                 index_note)
    return 0


# `set-model`: changes `model` on a task that is not running. It refuses a
# running task (its session already holds the model it was dispatched on) and
# terminal work (the model is part of what that run was), and it takes pending -
# attempts spent or not - blocked and held, which are the states the next
# dispatch has yet to read. The value is graded by `_config_rules.resolve_model`,
# the reading the dispatch itself applies, so a value it would refuse at dispatch
# is refused here and not written.
def cmd_set_model(args, out):
    project = _resolve_project(args)
    if not os.path.isdir(project):
        out("[audit-task] not a directory: %s" % project)
        return E_USAGE
    tid = (args.title or "").strip()          # positional: the id to retarget
    if not tid:
        out("[audit-task] set-model needs a task id")
        return E_USAGE
    model = (args.model or "").strip()
    if not model:
        out("[audit-task] set-model needs --model NAME -- an alias of the model "
            "table (%s) or a full model id" % ", ".join(sorted(
                _config_rules.MODEL_TABLE)))
        return E_USAGE
    _full, _basis, problem = _config_rules.resolve_model(model, "--model")
    if problem:
        out("[audit-task] set-model refused: %s" % problem)
        return E_USAGE
    reason = (args.reason or "").strip()
    return _under_lock(args, project, out,
                       lambda config, mpath: _locked_set_model(
                           args, project, config, mpath, tid, model, reason,
                           out))


def _set_model_refusal(node, tid):
    """Why `node`'s model cannot be changed, or None: only a task that has not
    started a session (pending, blocked, held) takes one."""
    status = node.get("status")
    if status in _mio.TERMINAL:
        return ("%s is %s -- terminal work keeps the model it ran on; the "
                "follow-up is a new task (/audit:task add --model)"
                % (tid, status))
    if status == "in_progress":
        return ("%s is in_progress -- its session was dispatched on %s; stop it "
                "with `block %s --reason ...` first, and change the model once "
                "it is not running" % (tid, node.get("model"), tid))
    return None


def _locked_set_model(args, project, config, mpath, tid, model, reason, out):
    plan = _read_plan(mpath, out)
    if isinstance(plan, int):
        return plan
    raw_index, assembled, vm = plan
    node, phase, refusal = _task_target(assembled, tid, "set-model")
    if refusal is None:
        refusal = _set_model_refusal(node, tid)
    if refusal:
        out("[audit-task] " + refusal)
        return E_USAGE
    was = node.get("model")
    phase_id = phase.get("id")
    block = (config or {}).get("executor")
    pinned = block.get("writerModel") if isinstance(block, dict) else None
    if was == model:
        out("[audit-task] %s is already on %s -- nothing written" % (tid, model))
        return 0
    attempts = _mio.recorded_attempt(node) or 0
    node["model"] = model
    wrote = _write_plan(project, mpath, raw_index, assembled, vm, [phase_id],
                        "the model change", out)
    if isinstance(wrote, int):
        return wrote
    written, written_manifest, warnings = wrote
    details = {"taskId": tid, "phaseId": phase_id, "from": was, "to": model,
               "attempt": attempts}
    if reason:
        details["reason"] = reason
    jres = _journal_row(project, config, mpath, "task.model",
                        "%s model in %s, %s -> %s%s"
                        % (tid, phase_id, was, model,
                           ": " + reason if reason else ""), details)
    index_note = _index_dirty_note(written, mpath, project, phase_id)
    if args.as_json:
        out(_json_tail({"ok": True, "id": tid, "phase": phase_id, "from": was,
                        "to": model, "attempts": attempts, "reason": reason,
                        "writerModelOverrides": pinned or None,
                        "written": written},
                       args, jres, warnings, written_manifest, index_note))
        return 0
    out("[audit-task] %s model in %s: %s -> %s" % (tid, phase_id, was, model))
    if pinned:
        out("  executor.writerModel is %s, and it overrides the task model for "
            "the writer -- this task's writer runs on %s whatever model the "
            "task names" % (pinned, pinned))
    _report_tail(out, jres, "task.model", warnings, written_manifest, written,
                 index_note)
    return 0


# `note`: append-only, which is what lets it reach a STARTED task. `scope
# --description` refuses one because its brief is what its attempts were judged
# against, and a finding that arrived since belongs beside the brief, dated,
# rather than in place of it.
def _stage_values(args):
    """`(stages, refusal)` - each `--stage` value read as one timing stage and
    graded by `_task_timing.stage_problems`, or the sentence refusing the first
    that will not read. Asked before the lock, so a stage nobody can check
    costs no write; the step driver is the caller, and its stages ride the
    note or the close it already writes rather than a write of their own."""
    stages = []
    for raw in getattr(args, "stage", None) or []:
        try:
            stage = json.loads(raw)
        except ValueError as exc:
            return [], "[audit-task] --stage is not JSON (%s): %s" % (exc, raw[:120])
        problems = _timing.stage_problems(stage)
        if problems:
            return [], ("[audit-task] --stage %s: %s -- nothing written"
                        % (raw[:120], "; ".join(problems)))
        stages.append(stage)
    return stages, None


def _append_stages(node, stages):
    """`stages` appended, in order, to `node`'s timing record in place - the
    node this verb is already writing."""
    for stage in stages:
        node["timing"] = _timing.append_stage(node, stage)


def _stage_changes(tid, stages):
    """The journal change recording the stages a write appended; none for none."""
    return [{"id": tid, "field": "timing.stages", "from": None, "to": list(stages)}] \
        if stages else []


def cmd_note(args, out):
    project = _resolve_project(args)
    if not os.path.isdir(project):
        out("[audit-task] not a directory: %s" % project)
        return E_USAGE
    tid = (args.title or "").strip()          # positional: the id to note on
    if not tid:
        out("[audit-task] note needs a task id")
        return E_USAGE
    text = (args.text or "").strip()
    if not text:
        out("[audit-task] note needs --text \"<what to record>\" -- an empty note "
            "records nothing and would still take a journal row")
        return E_USAGE
    _stages, refusal = _stage_values(args)
    if refusal:
        out(refusal)
        return E_USAGE
    return _under_lock(args, project, out,
                       lambda config, mpath: _locked_note(
                           args, project, config, mpath, tid, text, out))


def _locked_note(args, project, config, mpath, tid, text, out):
    plan = _read_plan(mpath, out)
    if isinstance(plan, int):
        return plan
    raw_index, assembled, vm = plan
    node, phase, refusal = _task_target(assembled, tid, "note")
    if refusal:
        out("[audit-task] " + refusal)
        return E_USAGE
    notes = node.get("notes")
    if notes is not None and not isinstance(notes, list):
        out("[audit-task] %s carries `notes` that is not a list (%s) -- nothing "
            "appended; an append onto a value of another shape would replace it"
            % (tid, type(notes).__name__))
        return E_USAGE
    phase_id = phase.get("id")
    entry = {"at": _utc_stamp.utc_stamp(), "text": text}
    node["notes"] = list(notes or []) + [entry]
    stages, _refusal = _stage_values(args)
    _append_stages(node, stages)
    wrote = _write_plan(project, mpath, raw_index, assembled, vm, [phase_id],
                        "the note", out)
    if isinstance(wrote, int):
        return wrote
    written, written_manifest, warnings = wrote
    changes = [{"id": tid, "field": "notes", "from": None, "to": entry}] \
        + _stage_changes(tid, stages)
    jres = _journal_row(project, config, mpath, "task.note",
                        "%s note in %s: %s" % (tid, phase_id, text),
                        {"taskId": tid, "phaseId": phase_id, "changes": changes})
    index_note = _index_dirty_note(written, mpath, project, phase_id)
    if args.as_json:
        out(_json_tail({"ok": True, "id": tid, "phase": phase_id, "note": entry,
                        "notes": len(node["notes"]), "written": written},
                       args, jres, warnings, written_manifest, index_note))
        return 0
    out("[audit-task] %s note %d appended in %s at %s: %s"
        % (tid, len(node["notes"]), phase_id, entry["at"], text))
    _report_tail(out, jres, "task.note", warnings, written_manifest, written,
                 index_note)
    return 0


# `move`: `commands/task.md`'s procedure, performed rather than described. The
# new id comes from the allocator `next-id task` prints (so a moved task is
# numbered exactly as a hand-written one would have been), the references are
# rewritten by `_id_refs.rename` (the one list of fields that hold an id), and
# `movedFrom` is what lets a reader join ledger rows written under the old id.
def cmd_move(args, out):
    project = _resolve_project(args)
    if not os.path.isdir(project):
        out("[audit-task] not a directory: %s" % project)
        return E_USAGE
    tid = (args.title or "").strip()          # positional: the id to move
    if not tid:
        out("[audit-task] move needs a task id")
        return E_USAGE
    target = (args.to or "").strip()
    if not target:
        out("[audit-task] move needs --to <phaseId> -- the phase the task moves "
            "into")
        return E_USAGE
    return _under_lock(args, project, out,
                       lambda config, mpath: _locked_move(
                           args, project, config, mpath, tid, target, out))


def _move_refusal(node, phase, target_id):
    """Why this task cannot move to `target_id`, or None - `commands/task.md`'s
    refusals, in its order, after the id has resolved."""
    tid = node.get("id")
    if phase.get("id") == target_id:
        return "%s is already in %s -- nothing to move" % (tid, target_id)
    status = node.get("status")
    if status == "done":
        return ("%s is done -- done tasks are history. Re-open it first "
                "(/audit:task reopen %s --reason ...), then move it" % (tid, tid))
    if status == "cancelled":
        return ("%s is cancelled -- terminal work is not moved; the follow-up is "
                "a new task in %s (/audit:task add)" % (tid, target_id))
    if status == "in_progress":
        return ("%s is in_progress -- likely a live or interrupted run. Finish it "
                "or resume it (/audit:resume) before moving it" % (tid,))
    return None


def _runs_under(project, tid, mpath):
    """How many recorded runs - ledger rows and the records of the plan at
    `mpath`, the one being moved in - name `tid` as their task, or None when
    they cannot be read in full: a read that raised, or one that could not
    read a ledger file or a plan file, is said as such, never counted as
    none."""
    try:
        read = _evidence_io.read_rows(project, manifest_path=mpath)
    except Exception:
        return None
    if _evidence_io.lost_in_read(project, read):
        return None
    return len([r for r in read["rows"] if isinstance(r, dict)
                and r.get("scope") == "task"
                and str(r.get("taskId")) == str(tid)])


def _changed_phases(before, after):
    """The ids of the phases whose body differs between two assembled plans."""
    def bodies(doc):
        return dict((p.get("id"), json.dumps(p, sort_keys=True))
                    for p in (doc.get("phases") or []) if isinstance(p, dict))
    old, new = bodies(before), bodies(after)
    return [pid for pid in new if old.get(pid) != new[pid]]


def _locked_move(args, project, config, mpath, tid, target_id, out):
    plan = _read_plan(mpath, out)
    if isinstance(plan, int):
        return plan
    raw_index, assembled, vm = plan
    node, phase, refusal = _task_target(assembled, tid, "move")
    if refusal:
        out("[audit-task] %s; tasks: %s" % (refusal, ", ".join(
            sorted(str(k) for k in _mio.tasks_by_id(assembled))) or "(none)"))
        return E_USAGE
    # `commands/task.md`'s DOCUMENTED ORDER: that the target EXISTS is item 1,
    # the task's own status items 2-4, and the target's STATE item 5 - so the
    # phase is looked up first and judged only after the task has been.
    if _find_target(assembled, target_id)[0] != "phase":
        return _resolve_phase(assembled, target_id, out)
    refusal = _move_refusal(node, phase, target_id)
    if refusal:
        out("[audit-task] " + refusal)
        return E_USAGE
    target = _resolve_phase(assembled, target_id, out, what="a task moved into it now")
    if isinstance(target, int):
        return target
    if _mio.effective_phase_status(target) == "cancelled":
        out("[audit-task] phase %s is cancelled -- a task moved into it would be "
            "open work under a phase that will not run" % (target_id,))
        return E_USAGE
    new_id = _allocate_id(assembled, target_id, _mint_suffix(mpath, assembled))
    clash = _id_refs.collisions(assembled, {tid: new_id})
    if clash:
        out("[audit-task] the allocator named %s, which the plan already holds -- "
            "refused rather than merging two records" % (", ".join(clash),))
        return E_USAGE
    from_phase = phase.get("id")
    renamed, rewritten = _id_refs.rename(assembled, {tid: new_id})
    moved = None
    for ph in (renamed.get("phases") or []):
        if isinstance(ph, dict) and ph.get("id") == from_phase:
            keep = []
            for t in (ph.get("tasks") or []):
                if isinstance(t, dict) and t.get("id") == new_id and moved is None:
                    moved = t
                else:
                    keep.append(t)
            ph["tasks"] = keep
    # THE CHAIN IS KEPT: a second move nests the first one's record as
    # `previous`, so every id this task ever held stays taken for the allocator
    # and joinable for the evidence readers.
    prior = moved.get("movedFrom")
    moved["movedFrom"] = {"id": tid, "phase": from_phase, "at": _utc_stamp.utc_stamp()}
    if isinstance(prior, dict):
        moved["movedFrom"]["previous"] = prior
    for ph in (renamed.get("phases") or []):
        if isinstance(ph, dict) and ph.get("id") == target_id:
            ph["tasks"] = list(ph.get("tasks") or []) + [moved]
    index_fields = tuple(key for key in ("bugs", "proposals")
                         if renamed.get(key) != assembled.get(key))
    files_changed = renamed.get("fileIndex") != assembled.get("fileIndex")
    phase_ids = _changed_phases(assembled, renamed)
    wrote = _write_plan(project, mpath, raw_index, renamed, vm, phase_ids,
                        "the move", out, files_changed=files_changed,
                        index_fields=index_fields)
    if isinstance(wrote, int):
        return wrote
    written, written_manifest, warnings = wrote
    # One reference is the task's own id, which `rename` counts beside the rest.
    refs = rewritten - 1
    jres = _journal_row(project, config, mpath, "task.move",
                        "%s -> %s (%s -> %s), %d reference(s) rewritten"
                        % (tid, new_id, from_phase, target_id, refs),
                        {"fromId": tid, "toId": new_id, "fromPhase": from_phase,
                         "toPhase": target_id, "taskId": new_id,
                         "phaseId": target_id})
    index_note = _index_dirty_note(written, mpath, project, target_id)
    waiting = _waiting_on(renamed, moved)
    left_runs = _runs_under(project, tid, mpath)
    # A BLOCKED task moves with its status, and readiness over its references
    # alone would print a copyable `/audit:run` for work that is not runnable.
    blocked = moved.get("status") == "blocked"
    if args.as_json:
        out(_json_tail({"ok": True, "from": tid, "id": new_id,
                        "fromPhase": from_phase, "phase": target_id,
                        "status": moved.get("status"),
                        "referencesRewritten": refs, "waitingOn": waiting,
                        "evidenceRunsLeft": left_runs,
                        "ready": not waiting and not blocked, "written": written},
                       args, jres, warnings, written_manifest, index_note))
        return 0
    out("[audit-task] %s moved to %s as %s -- %d reference(s) to it rewritten"
        % (tid, target_id, new_id, refs))
    if blocked:
        out("  not ready -- it is still blocked: %s"
            % (moved.get("blockedReason") or "(no reason recorded)",))
    else:
        for line in _readiness_lines(waiting, new_id):
            out(line)
    out("  ledger: historical rows keep %s - history is never rewritten; new spend "
        "attributes to %s, and movedFrom plus the task.move row are what join the "
        "two" % (tid, new_id))
    if left_runs is None:
        out("  evidence: the ledger could not be read, so what it holds under %s "
            "is unknown" % (tid,))
    elif left_runs:
        out("  evidence: %d recorded run(s) stay keyed to %s in the append-only "
            "ledger; /audit:doctor and --reconcile join them to %s through "
            "movedFrom, and the report's run history lists them under %s"
            % (left_runs, tid, new_id, tid))
    out("  other branches: a blockedBy/dependsOn on %s written there is not "
        "rewritten here, and surfaces as a validator finding at the merge"
        % (tid,))
    _report_tail(out, jres, "task.move", warnings, written_manifest, written,
                 index_note)
    return 0


# --- add-phase: one more phase in a plan that already exists ---------------------
# Everything that WROTE a phase before this verb wrote a whole plan or moved
# one that had already been written somewhere else, so "I have a live plan and a
# new body of work" was the one shape with no command behind it -- and it is the
# shape every plan reaches once its first round is finished.


def _allocate_phase_id(assembled):
    """The highest `P<n>` in use plus one, over live ids AND every parked
    reservation.

    ONE TAKEN SET, TWO RULES, and the comment above was right about the first
    half and wrong about the second. `live_ids | parked_ids` is the SAME pair
    `/audit:propose materialize` allocates against, because a second expression
    of "which phase ids are taken" would eventually hand this verb an id
    materialization had already promised to a payload. But the RULE over that
    set is `next_appended_phase_id` and not materialize's
    `next_phase_id`: filling a gap is harmless when re-placing a payload whose
    id collided, and reusing that same rule here is what produced the wrong ids
    below. Measured on a copy of this
    repository's own plan, consecutive calls to this verb returned `P0`, then
    `P30`, then `P32` -- and `P30` at that moment named four live branches and
    two merges into `main`, which `meta.branch` would have derived again from
    the id this handed back.
    """
    taken = _proposals.live_ids(assembled) | _proposals.parked_ids(assembled)
    return _proposals.next_appended_phase_id(taken)


def _phase_id_refusal(assembled, raw_index, pid):
    """Why `pid` cannot be minted, or None when it can. Nothing is written yet.

    The shard-file check is not a character class: two ids that differ only in
    something `_manifest_io` sanitises out of a shard NAME would land on one
    file, and the second write would silently overwrite the first phase's body.
    Comparing the path this phase WOULD take against the paths the index already
    points at asks `_manifest_io` what it names a shard instead of restating the
    rule here, so the two cannot drift apart."""
    if not pid or not pid.strip():
        return "[audit-task] --id cannot be blank"
    for ph in (assembled.get("phases") or []):
        if isinstance(ph, dict) and ph.get("id") == pid:
            # The alternative offered depends on the phase's state, because
            # `add --phase` refuses a done one: naming a path the next command
            # would refuse is worse than naming none.
            status = _mio.effective_phase_status(ph)
            if status in _mio.TERMINAL or _mio.signoff_recorded(ph):
                nxt = "pick another --id (that phase is finished history)"
            else:
                nxt = ("pick another --id, or add a task to it with "
                       "/audit:task add --phase %s" % (pid,))
            return ("[audit-task] phase %s already exists (%s) -- %s"
                    % (pid, status, nxt))
    for _ph, tsk in _mio.iter_tasks(assembled):
        if tsk.get("id") == pid:
            return ("[audit-task] %s is already a TASK id -- a phase sharing it "
                    "would make every reference ambiguous" % (pid,))
    reserving = _reserving_proposal(assembled, pid)
    if reserving:
        return _reserved_refusal(pid, reserving)
    if _mio.is_sharded(raw_index):
        rel = _new_stub_and_body({"id": pid, "title": ""},
                                 _shard_rel_dir(raw_index))[0].get("shard")
        for stub in (raw_index.get("phases") or []):
            if isinstance(stub, dict) and stub.get("shard") == rel:
                return ("[audit-task] %s would be stored as %s, which phase %s "
                        "already occupies -- two ids the shard filename cannot "
                        "tell apart would overwrite one another"
                        % (pid, rel, stub.get("id")))
    return None


def _phase_gate(args, assembled):
    """`(testGate, basis)` -- the gate entries and the sentence that says where
    they came from. The basis is returned rather than printed here because an
    EMPTY gate is the answer that needs one: a phase nothing can prove done is
    a phase sign-off signs on review alone, and the reader has to be told which
    of the two reasons produced it."""
    # `--gate-clear` reaches the EMPTY gate here too, and this was the third
    # verb of the same shape after `scope` and `add`: the flag is
    # defined on the global parser, so argparse accepted it and this resolver
    # never looked -- the new phase inherited `meta.buildCommands` while the caller
    # was told the call succeeded. Measured: `--gate-clear` alone wrote `["lint"]`.
    #
    # Its basis is the FLAG rather than a sentence about the manifest, because that
    # is what makes it a different answer from the two empty cases below: those say
    # nothing here CAN prove the phase done, this says the caller decided nothing
    # should.
    # `--gate-clear` was advertised on this verb, accepted by the shared
    # parser and then never read here, so it silently left the gate at its
    # default -- the third verb of that exact shape after `scope` and
    # `add`. Spelled `args.gate_clear` rather than `getattr(args, ...)`:
    # the flag is `store_true` on the shared parser, so the attribute always
    # exists and the defensive form only hides a real `AttributeError` if the
    # parser ever stops declaring it.
    if args.gate_clear:
        return [], "from --gate-clear"
    if args.gate:
        return list(args.gate), "from --gate"
    return _default_phase_gate(assembled)


def _default_phase_gate(assembled):
    """`(testGate, basis)` for a phase that names no gate of its own: the
    plan's default, and the sentence saying which part of it answered. An entry
    that is a read of the diff and not a command is left out and named."""
    entries, basis = _default_phase_gate_entries(assembled)
    meta = assembled.get("meta")
    default = _phases.phase_gate_default(meta if isinstance(meta, dict) else {})
    skipped = default["reviewOnly"]
    if skipped:
        basis += ("; left out as review-only, not a command: %s -- the sign-off "
                  "reviewer is asked it instead"
                  % (_output.some_of(skipped, render=repr),))
    if default["signoffOnly"]:
        basis += ("; left out as a sign-off step, not a gate step: %s -- the "
                  "sign-off runs it once over what the phase changed"
                  % (_output.some_of(default["signoffOnly"], render=repr),))
    return entries, basis


def _default_phase_gate_entries(assembled):
    meta = assembled.get("meta")
    build = (meta or {}).get("buildCommands") if isinstance(meta, dict) else None
    if not isinstance(build, dict):
        return [], "the manifest declares no meta.buildCommands"
    keys = [k for k in build.keys() if isinstance(k, str) and k.strip()]
    if not keys:
        return [], "meta.buildCommands is empty"
    # `phase_gate_default` IS THE DERIVATION -- `always` is an ORDER and never a
    # narrowing (an entry named in both `always` and `exclude` stays IN), and
    # `exclude` is the only declared way to drop a buildCommands key. Asking it
    # here rather than re-reading `meta.phaseGate` a second time is what keeps
    # this resolver, the validator's shape warnings and the sign-off run from
    # ever disagreeing about what "today's default" means.
    default = _phases.phase_gate_default(meta if isinstance(meta, dict) else {})
    entries, always, excluded = (default["entries"], default["always"],
                                 default["excluded"])
    if not entries and not excluded:
        # Every key was a read or a sign-off step, not a gate command: nothing
        # to run, and `exclude` removed nothing, so the sentence below would
        # name a cause that is not.
        return [], ("every meta.buildCommands key is review-only or a sign-off "
                    "step, not a gate command")
    if not entries:
        # CERTAIN, EVEN WITH NO EVIDENCE: `exclude` removed every buildCommands
        # key and `always` put none back, so there is nothing left to have run
        # whatever a future ledger says. `phase_gate_suite_gap` names the same
        # cause for the validator's own warning, printed among the post-write
        # warnings a moment after this basis is written.
        return [], ("meta.phaseGate.exclude drops every meta.buildCommands key "
                   "(%s)%s -- the new phase's gate is empty"
                   % (_output.some_of(excluded, render=repr),
                      " and meta.phaseGate.always adds none back" if not always
                      else ""))
    if not always and not excluded:
        # BYTE-IDENTICAL TO TODAY: no `meta.phaseGate` at all is `always` and
        # `exclude` both empty, so `entries` is exactly `keys` in buildCommands
        # order -- the sentence a phase without the field has always gotten.
        return entries, "from meta.buildCommands"
    if not excluded:
        return entries, "from meta.buildCommands, meta.phaseGate.always first"
    return entries, (
        "from meta.buildCommands%s; excluded by meta.phaseGate.exclude: %s -- "
        "declared out of this phase's gate, and the sign-off run prints it too"
        % (", meta.phaseGate.always first" if always else "",
           _output.some_of(excluded, render=repr)))


def _phase_fields(args):
    """The flags `add-phase` writes into the phase, as the values
    `_build_phase` takes. Read here and not inside the builder, so a caller
    whose values come from somewhere other than flags builds the same phase
    without reading a flag it does not accept."""
    return {"description": args.description or "",
            "outcome": args.outcome or "",
            "blocked_by": _split_csv(args.blocked_by),
            "area": _split_csv(args.area),
            "review_skill": args.review_skill,
            "parent_branch": args.parent_branch}


def _build_phase(pid, title, fields, gate):
    """The new phase, fully template-initialized -- every field from the
    conventions' New phase template, exactly once, in _PHASE_TEMPLATE_KEYS
    order.

    `gate` arrives as an ARGUMENT rather than being derived here, because the
    caller has to print the BASIS for it and deriving it twice is two chances
    for the value written and the value explained to stop being the same one.

    `fields["parent_branch"]`, validated by the caller as an existing local
    branch before this is reached -- `_branch.parent_branch` is what reads it
    back (`phase.parentBranch ?? meta.developmentBranch ?? "main"`)."""
    phase = {
        "id": pid,
        "title": title,
        "status": "pending",
        "description": fields["description"],
        "desiredOutcome": fields["outcome"].strip(),
        "testGate": gate,
        "blockedBy": list(fields["blocked_by"]),
        "baseRef": None,
        "branch": None,
        "mergedAt": None,
        "review": {"tool": None, "model": "sonnet", "status": "pending",
                   "findings": []},
        "summary": None,
        "tasks": [],
    }
    areas = list(fields["area"])
    if areas:
        # A LIST only when there is more than one. The conventions spell a single
        # tag as a bare string and `_areas` reads both, so writing a one-element
        # list would make this command's phases the odd ones out in every diff
        # and every hand comparison against a phase /audit:init wrote.
        phase["area"] = areas[0] if len(areas) == 1 else areas
    if fields["review_skill"]:
        phase["reviewSkill"] = fields["review_skill"]
    if fields.get("parent_branch"):
        phase["parentBranch"] = fields["parent_branch"]
    return phase


def _locked_phase_add(args, project, config, mpath, title, out, seed=None):
    """Everything between acquire and release for `add-phase`: read, allocate,
    append, write, validate-from-disk, roll back on findings, journal, report.

    `_locked_add`'s shape deliberately, down to which refusal comes before which
    write -- the two verbs differ in WHAT they append and in nothing else, and a
    second discipline for the second writer is how one of them ends up leaving an
    invalid manifest behind.

    `seed` is the plan a project with none starts from (see `_plan_or_seed`)."""
    try:
        raw_index, assembled = _plan_or_seed(mpath, seed)
    except Exception as exc:
        out("[audit-task] cannot read/assemble manifest: %s" % exc)
        return E_USAGE
    if not isinstance(assembled, dict) or not isinstance(raw_index, dict):
        out("[audit-task] manifest root is not an object")
        return E_USAGE

    vm = _validator()
    pre_findings, _pre_w = vm.validate(assembled)
    if pre_findings:
        out("[audit-task] the manifest is already invalid -- nothing "
            "written; fix these first:")
        for line in pre_findings:
            out("FINDING: " + line)
        return E_INVALID

    # The reason this arrived only now: while `--gate-clear` was inert
    # here, refusing the pair would have reported a conflict between a flag that
    # works and a flag that does nothing -- theatre. The clear is live above, so
    # the pair is a real contradiction and gets the same sentence, in the same
    # position, as `add`, `scope` and `retarget`.
    contradiction = _gate_contradiction(args)
    if contradiction:
        out(contradiction)
        return E_USAGE

    refusal = _parent_branch_refusal(project, config, args.parent_branch)
    if refusal:
        out(refusal)
        return E_USAGE

    # ABSENT and BLANK are different answers. `--id ""` falling through to the
    # allocator would write a phase under an id nobody asked for while reporting
    # success, which is the no-op-on-unexpected-input shape rather than a
    # convenience: `None` means the flag was not passed, anything else is what
    # the human typed and is graded as such.
    pid = (_allocate_phase_id(assembled) if args.phase_id is None
           else args.phase_id.strip())
    refusal = _phase_id_refusal(assembled, raw_index, pid)
    if refusal:
        out(refusal)
        return E_USAGE

    gate, gate_basis = _phase_gate(args, assembled)
    phase = _build_phase(pid, title, _phase_fields(args), gate)
    side = _side_branch(mpath, assembled)
    if args.park:
        return _park_phase(args, project, config, mpath, raw_index, assembled,
                           phase, side, vm, out)
    warn_side = side["suffix"] is not None and not _side_branch_warned(
        project, config, mpath, side["branch"])
    assembled.setdefault("phases", []).append(phase)

    snap = _snapshot(_write_paths(project, mpath, raw_index, pid,
                                  new_phase=phase))
    try:
        written = _write_add(project, mpath, raw_index, assembled, pid, False)
    except Exception as exc:
        _restore(snap)
        out("[audit-task] write failed -- manifest restored: %s" % exc)
        return E_INVALID
    written_manifest = {}
    try:
        written_manifest = _mio.load_manifest(mpath)
        findings, warnings = vm.validate(written_manifest)
    except Exception as exc:
        findings, warnings = ["cannot re-read the written manifest: %s"
                              % exc], []
    if findings:
        _restore(snap)
        out("[audit-task] REFUSED: the phase would leave the manifest invalid "
            "-- every written file rolled back, nothing kept:")
        for line in findings:
            out("FINDING: " + line)
        return E_INVALID

    jres = _journal_phase_add(project, config, mpath, pid, title,
                              phase["desiredOutcome"],
                              side["branch"] if side["suffix"] else None,
                              phase.get("parentBranch"))
    index_note = _index_dirty_note(written, mpath, project, pid)
    # ALWAYS None HERE, and not asked for: `_build_phase` seeds `branch: None`
    # (manifest-conventions -> New phase template), so a phase this write just
    # created has nothing yet for `_phase_branch_note` to compare against --
    # kept as a named constant rather than omitted so the JSON/report wiring
    # below is the same shape on every verb.
    branch_note = None
    waiting = _waiting_on(assembled, phase)
    if args.as_json:
        result = {"ok": True, "id": pid, "title": title, "phase": phase,
                  "written": written,
                  "warnings": _wg.collapse_machine(warnings, written_manifest),
                  "testGateBasis": gate_basis,
                  "ready": not waiting, "waitingOn": waiting}
        if side["suffix"] is not None:
            result["sideBranch"] = {"branch": side["branch"],
                                    "developmentBranch": side["development"],
                                    "warned": warn_side}
        result.update(jres)
        result.update(stdin_notes_key(args))
        result.update(project_basis_key(args))
        result.update(_index_dirty_key(index_note))
        result.update(_phase_branch_key(branch_note))
        out(json.dumps(result, indent=2, sort_keys=True))
        return 0
    out("[audit-task] phase %s added -- %s" % (pid, title))
    out("  outcome: %s" % phase["desiredOutcome"])
    # The basis rides every gate line, empty or not: a phase with no gate is
    # signed off on review alone, and "gate: none" without the reason leaves the
    # reader unable to tell a deliberate choice from a manifest that declares no
    # build commands.
    out("  gate: %s (%s)" % (", ".join(gate) if gate else "none", gate_basis))
    if "area" in phase:
        out("  area: %s" % json.dumps(phase["area"]))
    if phase.get("reviewSkill"):
        out("  reviewSkill: %s" % phase["reviewSkill"])
    if phase.get("parentBranch"):
        out("  parentBranch: %s" % phase["parentBranch"])
    for line in _wg.collapse(warnings, written_manifest):
        out("WARNING: " + line)
    if not jres.get("journaled") and jres.get("journaledWhy") == "failed":
        out(_not_journaled_line(jres, "the phase.add row"))
    out("  written: %s" % ", ".join(written))
    if index_note:
        out(index_note)
    if branch_note:
        out(branch_note)
    if waiting:
        out("  waiting on: %s" % ", ".join(waiting))
    if warn_side:
        for line in _side_branch_warning(pid, side):
            out(line)
    out("  next: /audit:task add \"<the first task>\" --phase %s" % pid)
    return 0


# --- add --from-file: a phase and its tasks, one write ----------------------------
# Planning a phase was one `add-phase` and then one `add` per task: each its own
# lock, read, write, revalidation and main-loop request, each typed as a shell
# line. The batch is one JSON document and one call that reads it under one
# lock, writes once and revalidates once. `--from-file -` reads it off stdin, a
# quoted heredoc, so planning writes no file of its own: a scratch file is one
# more tool call that can be refused, and a shared path two sessions can collide
# on. A path still works, through the same checks.
#
# The file also carries the request as the human typed it and the choices that
# request left open, on the phase as `request` and `openChoices`: sign-off's
# reviewer is asked where a task chose what the request left open, and a request
# not saved cannot be asked about.

BATCH_KEYS = ("request", "openChoices", "phase", "tasks")
# Each `phase` key of the batch file, beside the dest of the `add-phase` flag
# that writes the same field - `title` is the positional. `add-phase --help`
# prints this map with each flag spelled off the parser (`phase_flag_map`), so
# `commands/phase.md` points at the command instead of loading a copy on every
# run. `fb11b` in test_audit_task.py holds the map to the parser, to `VERB_FLAGS`
# and to the dests `_phase_fields` reads; the batch writer's own reading of
# these keys, in `_locked_batch_add`, is not compared by any case.
PHASE_KEY_DESTS = (("id", "phase_id"), ("title", "title"),
                   ("desiredOutcome", "outcome"), ("description", "description"),
                   ("testGate", "gate"), ("blockedBy", "blocked_by"),
                   ("area", "area"), ("reviewSkill", "review_skill"),
                   ("parentBranch", "parent_branch"))
# The `add-phase` flags that write no key of their own, and what each writes:
# labels the help prints, not reasons.
PHASE_FLAGS_NO_KEY = (("gate_clear", '"testGate": []'),
                      ("park", "no key: a parked proposal"))
BATCH_PHASE_KEYS = tuple(key for key, _dest in PHASE_KEY_DESTS)
BATCH_TASK_KEYS = ("key", "title", "description", "files", "outputs", "risk",
                   "model", "skills", "tests", "dependsOn", "blockedBy",
                   "fixes")
BATCH_TESTS_KEYS = ("mode", "add", "gate")
# Where the file takes the value of each `add` flag, for the refusal that sends
# a caller from the flag to the file: the path of the key, or None for a flag
# the batch has no key for. Not listed: `from_file` (the batch itself) and
# `dry_run` (a mode of the call, the one flag allowed beside the file). A flag
# `add` gains and this map lacks reads as "no key in the file", which is the
# honest default and not a silent pass: the test that walks `VERB_FLAGS["add"]`
# fails on it by name.
BATCH_FLAG_KEYS = {
    "phase": "phase.id", "skills": "tasks[].skills", "model": "tasks[].model",
    "files": "tasks[].files", "outputs": "tasks[].outputs",
    "risk": "tasks[].risk", "blocked_by": "tasks[].blockedBy",
    "depends_on": "tasks[].dependsOn", "description": "tasks[].description",
    "tests_mode": "tasks[].tests.mode", "tests_add": "tasks[].tests.add",
    "gate": "tasks[].tests.gate", "gate_clear": "tasks[].tests.gate",
    "fixes": "tasks[].fixes", "title": "tasks[].title",
    "bug": None, "introduces": None, "failing_from": None}
_RISKS = ("low", "med", "high")


def batch_list_fields(flag_keys=None, phase_keys=None, readings=None):
    """`[(path, reading)]` - each list key of a batch that a flag taking
    several values writes, beside that flag's `LIST_FLAG_READINGS` or
    `CSV_FLAG_READINGS` row: a task key through `BATCH_FLAG_KEYS`, a `phase`
    key through `PHASE_KEY_DESTS`. Derived from those tables rather than
    listed, so a list flag gaining a batch key is read here with no second row
    to add; the arguments stand in for the tables."""
    flag_keys = BATCH_FLAG_KEYS if flag_keys is None else flag_keys
    phase_keys = PHASE_KEY_DESTS if phase_keys is None else phase_keys
    readings = (dict(LIST_FLAG_READINGS, **CSV_FLAG_READINGS)
                if readings is None else readings)
    rows = dict(("phase.%s" % (key,), readings[dest])
                for key, dest in phase_keys if dest in readings)
    rows.update((path, readings[dest]) for dest, path in flag_keys.items()
                if path and dest in readings)
    return sorted(rows.items())


def _batch_list_items(doc, path):
    """`[(field, item)]` - each string item the batch holds at `path`
    (`phase.testGate`, `tasks[].tests.add`), its field spelled with the
    task's index. A shape the type checks refuse yields nothing here."""
    head, _sep, rest = path.partition(".")
    if head == "phase":
        nodes = [("phase", doc.get("phase"))]
    elif head == "tasks[]" and isinstance(doc.get("tasks"), list):
        nodes = [("tasks[%d]" % (i,), t) for i, t in enumerate(doc["tasks"])]
    else:
        return []
    out = []
    for where, node in nodes:
        for key in rest.split("."):
            node = node.get(key) if isinstance(node, dict) else None
        if isinstance(node, list):
            out.extend(("%s.%s" % (where, rest), item) for item in node
                       if isinstance(item, str))
    return out


def batch_gate_items(doc):
    """Every gate item of the batch, for the one plan read that answers
    whether a comma in one joins `meta.buildCommands` keys."""
    if not isinstance(doc, dict):
        return []
    return [item for path, reading in batch_list_fields() if reading == "gate"
            for _field, item in _batch_list_items(doc, path)]


# The batch keys whose items may name a task of the batch by its `key`.
BATCH_KEY_REFERENCES = ("tasks[].blockedBy", "tasks[].dependsOn")


def _batch_keys(doc):
    """The `key` of each task of the batch `doc` that has one."""
    tasks = doc.get("tasks") if isinstance(doc.get("tasks"), list) else []
    return set(t.get("key") for t in tasks
               if isinstance(t, dict) and _is_text(t.get("key")))


def split_batch_items(doc):
    """A copy of `doc` with each item at a `split` key split on its commas, as
    the flag writing that key splits its value (`_split_csv`): `"files":
    ["a.py,b.py"]` holds the two paths `--files a.py,b.py` writes. A list
    holding anything but non-empty strings is left as it is, for the type
    checks to name; a doc that is not an object is handed back unread.

    A REFERENCE THAT IS A BATCH KEY WHOLE RESOLVES BEFORE IT IS SPLIT. A task
    `key` may hold a comma, and an item at a `BATCH_KEY_REFERENCES` key
    spelling that key names that task, as it did before these items were
    split; any other item there is split like every other."""
    if not isinstance(doc, dict):
        return doc
    out = json.loads(json.dumps(doc))
    batch_keys = _batch_keys(out)
    for path, reading in batch_list_fields():
        if reading != "split":
            continue
        head, _sep, rest = path.partition(".")
        if head == "phase":
            nodes = [out.get("phase")]
        elif head == "tasks[]" and isinstance(out.get("tasks"), list):
            nodes = out["tasks"]
        else:
            continue
        keys = rest.split(".")
        whole = batch_keys if path in BATCH_KEY_REFERENCES else set()
        for node in nodes:
            for key in keys[:-1]:
                node = node.get(key) if isinstance(node, dict) else None
            value = node.get(keys[-1]) if isinstance(node, dict) else None
            if _is_text_list(value):
                node[keys[-1]] = [part for item in value for part in
                                  ([item] if item in whole
                                   else _split_csv(item))]
    return out


def _batch_joined_problems(doc, build_keys):
    """A refusal per batch list item that reads as several entries of its
    field (`joined_parts`, the list flags' own reading). `doc` is the one
    `split_batch_items` handed on, so an item at a `split` key holds no comma
    left to read; at every other key an entry may carry a comma of its own,
    and the item is refused rather than split on a guess or stored whole. A
    reference that is a batch key whole was kept so by `split_batch_items`
    and names one task, so it is no join."""
    out = []
    batch_keys = _batch_keys(doc)
    for path, reading in batch_list_fields():
        for field, item in _batch_list_items(doc, path):
            if path in BATCH_KEY_REFERENCES and item in batch_keys:
                continue
            parts = joined_parts(reading, item, build_keys)
            if parts:
                out.append("%s holds %r, which reads as %d entries joined by "
                           "commas - an item of the list is one entry; write "
                           "each as its own item: %s"
                           % (field, item, len(parts), json.dumps(parts)))
    return out
_TEST_MODES = ("tdd", "regression", "gate-only")


def _is_text(value):
    return isinstance(value, str) and bool(value.strip())


def _is_text_list(value):
    return isinstance(value, list) and all(_is_text(v) for v in value)


def _unknown_keys(obj, allowed, where):
    """A key the batch does not read is a refusal, not a skip: a misspelt
    `dependOn` dropped in silence is a dependency the caller believes was
    written."""
    extra = sorted(k for k in obj if k not in allowed)
    if not extra:
        return []
    return ["%s carries %s, which the batch does not read (it reads %s)"
            % (where, ", ".join(repr(k) for k in extra), ", ".join(allowed))]


def _batch_phase_problems(phase):
    if not isinstance(phase, dict):
        return ["`phase` must be an object"]
    out = _unknown_keys(phase, BATCH_PHASE_KEYS, "`phase`")
    for key in ("title", "desiredOutcome"):
        if not _is_text(phase.get(key)):
            out.append("`phase.%s` must be a non-empty string" % (key,))
    for key in ("id", "reviewSkill", "parentBranch"):
        if key in phase and not _is_text(phase[key]):
            out.append("`phase.%s`, when present, must be a non-empty string"
                       % (key,))
    if "description" in phase and not isinstance(phase["description"], str):
        out.append("`phase.description` must be a string")
    for key in ("testGate", "blockedBy"):
        if key in phase and not _is_text_list(phase[key]):
            out.append("`phase.%s` must be a list of non-empty strings" % (key,))
    out.extend(_batch_gate_problems(phase.get("testGate"), "`phase.testGate`"))
    area = phase.get("area")
    if "area" in phase and not (_is_text(area)
                                or (_is_text_list(area) and area)):
        out.append("`phase.area` must be a tag or a non-empty list of tags")
    return out


def _batch_tests_problems(tests, where):
    if not isinstance(tests, dict):
        return ["%s.tests must be an object" % (where,)]
    out = _unknown_keys(tests, BATCH_TESTS_KEYS, "%s.tests" % (where,))
    if "mode" in tests and tests["mode"] not in _TEST_MODES:
        out.append("%s.tests.mode must be one of %s"
                   % (where, ", ".join(_TEST_MODES)))
    for key in ("add", "gate"):
        if key in tests and not _is_text_list(tests[key]):
            out.append("%s.tests.%s must be a list of non-empty strings"
                       % (where, key))
    out.extend(_batch_gate_problems(tests.get("gate"), "%s.tests.gate" % (where,)))
    return out


def _batch_gate_problems(entries, where):
    """A refusal per gate entry of a batch file that carries a machine path:
    the batch writes the gate as `--gate` would, so it meets the same door.
    No project is at hand, so the home shapes are asked and the
    checkout-root shape is not."""
    if not _is_text_list(entries):
        return []
    return [why for why in (_machine_paths.executed_value_refusal(
        None, where, entry) for entry in entries) if why]


def _batch_task_problems(task, where):
    if not isinstance(task, dict):
        return ["%s must be an object" % (where,)]
    out = _unknown_keys(task, BATCH_TASK_KEYS, where)
    if not _is_text(task.get("title")):
        out.append("%s.title must be a non-empty string" % (where,))
    for key in ("key", "model"):
        if key in task and not _is_text(task[key]):
            out.append("%s.%s, when present, must be a non-empty string"
                       % (where, key))
    if "description" in task and not isinstance(task["description"], str):
        out.append("%s.description must be a string" % (where,))
    else:
        pointing = (_clause_coverage.pointer_refusal(task.get("description"))
                    or _empty_marker_refusal(task.get("description")))
        if pointing:
            out.append("%s.description %s" % (where, pointing))
    for key in ("files", "outputs", "dependsOn", "blockedBy", "fixes"):
        if key in task and not _is_text_list(task[key]):
            out.append("%s.%s must be a list of non-empty strings" % (where, key))
    if "skills" in task and not (task["skills"] is None
                                 or _is_text_list(task["skills"])):
        out.append("%s.skills must be a list of skill names, or null for the "
                   "explicit opt-out" % (where,))
    if "risk" in task and task["risk"] not in _RISKS:
        out.append("%s.risk must be one of %s" % (where, ", ".join(_RISKS)))
    if "tests" in task:
        out.extend(_batch_tests_problems(task["tests"], where))
    # The two path rules `--files` and `--outputs` are graded by, asked of the
    # same helpers, so a path the flag refuses the file refuses too.
    if _is_text_list(task.get("files", [])):
        out.extend("%s.files %s" % (where, bad)
                   for bad in _path_problems(task.get("files")))
    if _is_text_list(task.get("outputs", [])):
        out.extend("%s.outputs %r: %s" % (where, entry, why) for entry, why
                   in _touts.output_problems(task.get("outputs")))
    return out


def batch_problems(doc, build_keys=()):
    """Every reason `doc` is not a planning batch this verb can write, or [].
    `build_keys` are the plan's `meta.buildCommands` keys, the entries a
    joined gate item may name.

    ALL OF THEM AT ONCE, because the file is the caller's to fix and one round
    trip per fault is the cost the batch exists to remove. The doc is graded
    as `split_batch_items` reads it, which is the doc `read_batch` hands on."""
    if not isinstance(doc, dict):
        return ["the file must hold one JSON object"]
    doc = split_batch_items(doc)
    out = _unknown_keys(doc, BATCH_KEYS, "the file")
    if batch_appends(doc):
        # The request and its open choices belong to the phase's planning,
        # written when it was minted; a batch adding to it has neither to say.
        out.extend("`%s` is the planning of a new phase; a batch whose `phase` "
                   "is `{\"id\": ...}` alone adds tasks to that phase and "
                   "carries none" % (key,)
                   for key in ("request", "openChoices") if key in doc)
    else:
        if not _is_text(doc.get("request")):
            out.append("`request` must be the request's text as the human typed "
                       "it, non-empty")
        choices = doc.get("openChoices")
        if not isinstance(choices, list) or not all(_is_text(c) for c in choices):
            out.append("`openChoices` must be a list of the choices the request "
                       "left open, each a non-empty string - [] when it left none")
        out.extend(_batch_phase_problems(doc.get("phase")))
    out.extend(_batch_joined_problems(doc, build_keys))
    tasks = doc.get("tasks")
    if not isinstance(tasks, list) or not tasks:
        out.append("`tasks` must be a non-empty list")
        return out
    for i, task in enumerate(tasks):
        out.extend(_batch_task_problems(task, "tasks[%d]" % (i,)))
    keys = [t.get("key") for t in tasks if isinstance(t, dict) and "key" in t]
    dups = sorted(set(k for k in keys if keys.count(k) > 1 and isinstance(k, str)))
    if dups:
        out.append("task keys must be unique; repeated: %s" % (", ".join(dups),))
    fixed = [f for t in tasks if isinstance(t, dict) and _is_text_list(t.get("fixes"))
             for f in t["fixes"]]
    twice = sorted(set(f for f in fixed if fixed.count(f) > 1))
    if twice:
        out.append("a finding takes one fix task; fixed by more than one task of "
                   "the batch: %s" % (", ".join(twice),))
    return out


def batch_appends(doc):
    """Whether `doc` adds its tasks to a phase the plan holds - its `phase` is
    `{"id": ...}` and nothing else - rather than minting a new phase."""
    phase = doc.get("phase") if isinstance(doc, dict) else None
    return isinstance(phase, dict) and list(phase) == ["id"] \
        and _is_text(phase["id"])


def _batch_from_file(path):
    """`(doc, None)` off the file at `path`, or `(None, why)`."""
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh), None
    except (OSError, ValueError) as exc:
        return None, "cannot read it as JSON: %s" % (exc,)


def _batch_from_stdin(stream):
    """`(doc, None)` off stdin (or `stream`), or `(None, why)`."""
    src = stream if stream is not None else sys.stdin
    try:
        text = src.read()
    except (OSError, ValueError) as exc:
        return None, "cannot read stdin: %s" % (exc,)
    if not text.strip():
        return None, ("stdin was empty - the batch goes on stdin, between the "
                      "quoted heredoc word and its closing line")
    try:
        return json.loads(text), None
    except ValueError as exc:
        return None, "cannot read stdin as JSON: %s" % (exc,)


def read_batch(path, stream=None, keys_for=None):
    """`(doc, problems)` for the file at `path`, or for stdin when `path` is
    `-`; `problems` non-empty means the batch cannot be written, and `doc` is
    then None. An empty stdin is its own refusal: read as `{}` it would be
    graded as a batch missing every field, which names the wrong fault.
    `keys_for(doc)` answers the plan's `meta.buildCommands` keys for the
    joined-gate reading; without it no gate item reads as joined keys. The
    `doc` handed back has its `split` keys' items split (`split_batch_items`)."""
    doc, problem = (_batch_from_stdin(stream) if path == "-"
                    else _batch_from_file(path))
    if problem:
        return None, [problem]
    doc = split_batch_items(doc)
    problems = batch_problems(doc, keys_for(doc) if keys_for else ())
    return (None, problems) if problems else (doc, [])


def _batch_stray_flags(args):
    """`(spelling, dest)` for each `add` flag passed beside `--from-file`, as
    the caller spelled it. The file carries every field, so a flag beside it
    has no task to land on; `--dry-run` is a mode of the call, not a field,
    and is not one of them."""
    parser = build_parser()
    flags = option_dests(parser)
    default = dict((a.dest, a.default)
                   for a in getattr(parser, "_actions", ()))
    return [(flags.get(d, d), d) for d in VERB_FLAGS["add"]
            if d not in ("from_file", "dry_run")
            and getattr(args, d, None) != default.get(d)]


def _batch_stray_refusal(stray):
    """The refusal for flags beside `--from-file`: for each, the key of the file
    its value goes under, or that the batch has no key for it. A remedy naming
    a key the batch does not read would send the caller to the next refusal."""
    parts = ["%s is `%s` in the file" % (spelling, BATCH_FLAG_KEYS[dest])
             for spelling, dest in stray if BATCH_FLAG_KEYS.get(dest)]
    unplaced = [spelling for spelling, dest in stray
                if not BATCH_FLAG_KEYS.get(dest)]
    if unplaced:
        parts.append("%s has no key in the file - add that task with `add` "
                     "alone" % (", ".join(unplaced),))
    return ("[audit-task] add --from-file reads the phase and every task from "
            "the file, so it takes nothing beside it but --dry-run -- %s; "
            "nothing written" % ("; ".join(parts),))


def _cmd_batch_add(args, out):
    _manifest_from_positional(args)
    stray = _batch_stray_flags(args) + (
        [("a title", "title")] if args.title else [])
    if stray:
        out(_batch_stray_refusal(stray))
        return E_USAGE
    project = _resolve_project(args)
    if not os.path.isdir(project):
        out("[audit-task] not a directory: %s" % project)
        return E_USAGE
    doc, problems = read_batch(
        args.from_file, keys_for=lambda doc: _gate_build_keys(
            args, batch_gate_items(doc)))
    if problems:
        out("[audit-task] REFUSED: %s is not a planning batch this verb can "
            "write -- nothing written:"
            % ("the batch on stdin" if args.from_file == "-" else args.from_file,))
        for line in problems:
            out("  - " + line)
        return E_USAGE
    return _under_lock(args, project, out,
                       lambda config, mpath, seed=None: _locked_batch_add(
                           args, project, config, mpath, doc, out, seed),
                       create=True)


def _batch_phase_gate(spec, assembled):
    """`(testGate, basis)` for the batch's phase: the file's own list when it
    names one, the empty gate when it names `[]`, the plan's default otherwise."""
    if "testGate" not in spec:
        return _default_phase_gate(assembled)
    if not spec["testGate"]:
        return [], "the batch file's phase.testGate is empty"
    return list(spec["testGate"]), "from the batch file's phase.testGate"


def _batch_missing_refs(doc, ids, keys, assembled, pid):
    """The `(where, field, ref)` triples naming nothing this plan or this file
    holds, over the universes the validator grades: `dependsOn` names a task,
    `blockedBy` a task, a phase or a decision."""
    task_ids = set(t.get("id") for _p, t in _mio.iter_tasks(assembled))
    known = (task_ids | set(p.get("id") for p in assembled.get("phases") or []
                            if isinstance(p, dict))
             | set(d.get("id") for d in assembled.get("decisions") or []
                   if isinstance(d, dict)))
    missing = [("phase %s" % (pid,), "blockedBy", r)
               for r in doc["phase"].get("blockedBy") or [] if r not in known]
    for task, tid in zip(doc["tasks"], ids):
        for field, universe in (("dependsOn", task_ids), ("blockedBy", known)):
            missing.extend((tid, field, r) for r in task.get(field) or []
                           if keys.get(r, r) not in universe)
    return missing


def _batch_task_args(task, keys):
    """The values `_build_task` reads, off one task of the file, with every
    key the file named resolved to the id it was given. A namespace rather
    than a second task builder: the template, the `tests.add` union and the
    gate derivation stay the ones `add` uses."""
    tests = task.get("tests") or {}
    gate = tests.get("gate")
    skills = task.get("skills", [])
    return argparse.Namespace(
        risk=task.get("risk"), model=task.get("model"),
        tests_mode=tests.get("mode"), tests_add=list(tests.get("add") or []),
        files=list(task.get("files") or []),
        outputs=list(task.get("outputs") or []),
        skills="null" if skills is None else ",".join(skills),
        blocked_by=[keys.get(r, r) for r in task.get("blockedBy") or []],
        depends_on=[keys.get(r, r) for r in task.get("dependsOn") or []],
        description=task.get("description") or "",
        gate=list(gate) if gate else None, gate_clear=gate == [],
        failing_from=None)


def _locked_batch_add(args, project, config, mpath, doc, out, seed=None):
    """Everything between acquire and release for `add --from-file`: read,
    allocate the phase - or find the one a `{"id": ...}` phase names - and
    every task, refuse before the first write, write once, validate once from
    disk, roll back on findings, journal, report. `seed` is the plan a project
    with none starts from (see `_plan_or_seed`)."""
    try:
        raw_index, assembled = _plan_or_seed(mpath, seed)
    except Exception as exc:
        out("[audit-task] cannot read/assemble manifest: %s" % exc)
        return E_USAGE
    if not isinstance(assembled, dict) or not isinstance(raw_index, dict):
        out("[audit-task] manifest root is not an object")
        return E_USAGE
    vm = _validator()
    pre_findings, _pre_w = vm.validate(assembled)
    if pre_findings:
        out("[audit-task] the manifest is already invalid -- nothing "
            "written; fix these first:")
        for line in pre_findings:
            out("FINDING: " + line)
        return E_INVALID

    appends = batch_appends(doc)
    side, warn_side, gate, gate_basis = None, False, None, None
    if appends:
        phase = _resolve_phase(assembled, doc["phase"]["id"].strip(), out)
        if isinstance(phase, int):
            return phase
        pid = phase["id"]
        phase.setdefault("tasks", [])
    else:
        spec = doc["phase"]
        pid = spec["id"].strip() if "id" in spec else _allocate_phase_id(assembled)
        refusal = _phase_id_refusal(assembled, raw_index, pid)
        if refusal:
            out(refusal)
            return E_USAGE
        refusal = _parent_branch_refusal(project, config, spec.get("parentBranch"))
        if refusal:
            out(refusal)
            return E_USAGE
        gate, gate_basis = _batch_phase_gate(spec, assembled)
        phase = _build_phase(pid, spec["title"].strip(), {
            "description": spec.get("description") or "",
            "outcome": spec["desiredOutcome"],
            "blocked_by": spec.get("blockedBy") or [],
            # A bare tag string is split as `--area` splits it, as a list's
            # items already were by `split_batch_items`.
            "area": _split_csv(spec.get("area")),
            "review_skill": spec.get("reviewSkill"),
            "parent_branch": spec.get("parentBranch")}, gate)
        phase["request"] = doc["request"]
        phase["openChoices"] = list(doc["openChoices"])
        side = _side_branch(mpath, assembled)
        warn_side = side["suffix"] is not None and not _side_branch_warned(
            project, config, mpath, side["branch"])
        assembled.setdefault("phases", []).append(phase)
    suffix = _mint_suffix(mpath, assembled)
    ids, first = [], len(phase["tasks"])
    for _task in doc["tasks"]:
        # A placeholder per task, so the next allocation counts the one before.
        ids.append(_allocate_id(assembled, pid, suffix))
        phase["tasks"].append({"id": ids[-1]})
    keys = dict((t["key"], tid) for t, tid in zip(doc["tasks"], ids) if "key" in t)
    # A key spelled like an id - one the plan holds or one just allocated -
    # would make a reference to it mean either.
    held = set(t.get("id") for _p, t in _mio.iter_tasks(assembled)) | set(
        p.get("id") for p in assembled.get("phases") or [] if isinstance(p, dict))
    clash = sorted(k for k in keys if k in held)
    if clash:
        out("[audit-task] REFUSED: task key %s is also an id in this plan, so "
            "a reference to it could mean either -- nothing written"
            % (", ".join(clash),))
        return E_USAGE
    missing = _batch_missing_refs(doc, ids, keys, assembled, pid)
    if missing:
        out("[audit-task] REFUSED: the batch names a dependency neither this "
            "plan nor the file holds -- nothing written:")
        for where, field, ref in missing:
            out("  - %s %s %r" % (where, field, ref))
        return E_USAGE

    bases, refusal = _batch_build_tasks(doc, ids, keys, phase, first, assembled,
                                        project, mpath, config)
    if refusal:
        out(refusal)
        return E_USAGE
    fidx = assembled.setdefault("fileIndex", {})
    for task in phase["tasks"][first:]:
        for fpath in task["files"]:
            entry = fidx.setdefault(_vocab._strip_line_suffix(fpath), [])
            if task["id"] not in entry:
                entry.append(task["id"])

    if args.dry_run:
        return _batch_dry_run_report(args, out, vm, assembled, phase, pid, ids,
                                     appends, gate_basis)

    snap = _snapshot(_write_paths(project, mpath, raw_index, pid,
                                  new_phase=None if appends else phase))
    try:
        written = _write_add(project, mpath, raw_index, assembled, pid, True)
    except Exception as exc:
        _restore(snap)
        out("[audit-task] write failed -- manifest restored: %s" % exc)
        return E_INVALID
    written_manifest = {}
    try:
        written_manifest = _mio.load_manifest(mpath)
        findings, warnings = vm.validate(written_manifest)
    except Exception as exc:
        findings, warnings = ["cannot re-read the written manifest: %s"
                              % exc], []
    if findings:
        _restore(snap)
        out("[audit-task] REFUSED: the batch would leave the manifest invalid "
            "-- every written file rolled back, nothing kept:")
        for line in findings:
            out("FINDING: " + line)
        return E_INVALID

    jrows = [] if appends else [_journal_phase_add(
        project, config, mpath, pid, phase["title"], phase["desiredOutcome"],
        side["branch"] if side["suffix"] else None,
        phase.get("parentBranch"))]
    jrows.extend(_journal_add(project, config, mpath, task["id"], pid,
                              task["title"], [], basis)
                 for task, basis in zip(phase["tasks"][first:], bases))
    unjournaled = [r for r in jrows if not r.get("journaled")
                   and r.get("journaledWhy") == "failed"]
    index_note = _index_dirty_note(written, mpath, project, pid)
    if args.as_json:
        result = {"ok": True, "id": pid, "phase": phase, "tasks": ids,
                  "written": written, "testGateBasis": gate_basis,
                  "appended": appends,
                  "warnings": _wg.collapse_machine(warnings, written_manifest),
                  "journaled": not unjournaled}
        result.update(project_basis_key(args))
        result.update(_index_dirty_key(index_note))
        result.update(_batch_acceptance_key(phase["tasks"][first:]))
        out(json.dumps(result, indent=2, sort_keys=True))
        return 0
    if appends:
        out("[audit-task] %s added to %s" % (", ".join(ids), pid))
        for task in phase["tasks"][first:]:
            out("  %s tests.mode %s%s -- %s" % (
                task["id"], task["tests"]["mode"],
                " fixes %s" % (", ".join(task["fixes"]),) if task.get("fixes")
                else "", task["title"]))
    else:
        out("[audit-task] phase %s added with %s -- %s"
            % (pid, ", ".join(ids), phase["title"]))
        out("  outcome: %s" % phase["desiredOutcome"])
        out("  gate: %s (%s)" % (", ".join(gate) if gate else "none", gate_basis))
        out("  request: saved verbatim as phase.request; open choices: %s"
            % ("; ".join(phase["openChoices"]) or "none, as the file says",))
    for task in phase["tasks"][first:]:
        _say_acceptance_reading(task.get("description"), out, task["id"])
    for line in _wg.collapse(warnings, written_manifest):
        out("WARNING: " + line)
    if unjournaled:
        out(_not_journaled_line(unjournaled[0], "a phase.add or task.add row"))
    out("  written: %s" % ", ".join(written))
    if index_note:
        out(index_note)
    if warn_side:
        for line in _side_branch_warning(pid, side):
            out(line)
    return 0


def _batch_dry_run_report(args, out, vm, assembled, phase, pid, ids, appends,
                          gate_basis):
    """`add --from-file --dry-run`: the batch built, the plan validated IN
    MEMORY with it, nothing written and nothing journaled.

    The validator is the one the real batch re-reads from disk, over the plan
    the write would have produced, so a finding here is the finding the write
    would have rolled back on. The ids are the ones the allocator took under
    the lock this call holds; the same file run for real next allocates the
    same ones unless the plan changed between the two."""
    findings, warnings = vm.validate(assembled)
    if findings:
        out("[audit-task] DRY RUN: the batch would leave the manifest invalid "
            "-- nothing written")
        for line in findings:
            out("FINDING: " + line)
        return E_INVALID
    added = [t for t in phase["tasks"] if t.get("id") in ids]
    if args.as_json:
        result = {"ok": True, "dryRun": True, "id": pid, "phase": phase,
                  "tasks": ids, "written": [], "testGateBasis": gate_basis,
                  "appended": appends,
                  "warnings": _wg.collapse_machine(warnings, assembled)}
        result.update(project_basis_key(args))
        result.update(_batch_acceptance_key(added))
        out(json.dumps(result, indent=2, sort_keys=True))
        return 0
    out("[audit-task] DRY RUN: would %s %s%s -- nothing written, and the plan "
        "validates with it" % (
            "add %s to" % (", ".join(ids),) if appends else "add phase",
            pid, "" if appends else " with %s" % (", ".join(ids),)))
    for task in added:
        _say_acceptance_reading(task.get("description"), out, task["id"])
    for line in _wg.collapse(warnings, assembled):
        out("WARNING: " + line)
    return 0


def _batch_build_tasks(doc, ids, keys, phase, first, assembled, project, mpath,
                       config):
    """Build every task of the batch in place of its placeholder at
    `phase["tasks"][first:]`: `(bases, None)` - the companion basis each task's
    journal row carries - or `(None, refusal)` before anything is written.

    A TASK'S `fixes` IS WRITTEN AS `add --fixes` WRITES IT: the findings must be
    the phase's own and name no fix task yet, the task is scoped and given its
    discipline by `_fix_task_args`, and `task.fixes` and each finding's
    `fixTask` are set in this one write - so a batch of fix tasks lands whole or
    not at all, where one call per finding could stop part-way."""
    bases, bad = [], []
    for i, (spec_task, tid) in enumerate(zip(doc["tasks"], ids)):
        args = _batch_task_args(spec_task, keys)
        fixes = list(spec_task.get("fixes") or [])
        records = _record_rels(assembled, phase, mpath, project) if fixes else ()
        targets, refusal = _fixes_targets(assembled, phase, fixes,
                                          _split_csv(args.files), project, records)
        if refusal:
            bad.append("tasks[%d]: %s" % (i, refusal))
            continue
        notes, companions = [], []
        if fixes:
            args, notes = _fix_task_args(args, targets, project, fixes, records)
            declared = _union_paths(_split_csv(args.files),
                                    _tests_add_paths(args.tests_add)[0])
            companions, _cn = _companions_for(
                project, declared, None,
                _unit_runner_paths(phase, assembled, project, declared))
        task, _unnamed, gate_basis = _build_task(
            tid, spec_task["title"].strip(), args, phase, assembled, None,
            project, companions, runner_aware=bool(fixes))
        gate_refusal = (_gate_write_refusal(task["tests"]["gate"], assembled,
                                            project, "tests.gate")
                        or _gate_runs_refusal(task["tests"]["gate"], assembled,
                                              project, "tests.gate")
                        or _files_gate_refusal(task, phase, assembled)
                        or _owed_case_gate_refusal(tid, phase, task,
                                                   _OWED_CASE_WRITE_REMEDY))
        if gate_refusal:
            bad.append("tasks[%d]: %s" % (i, gate_refusal))
            continue
        basis = _companion_basis(companions) if companions else ""
        if fixes:
            bare_runner = _runnerless_test_note(targets, project,
                                                task["tests"]["gate"], gate_basis,
                                                fixes, records)
            notes = notes + ([bare_runner] if bare_runner else [])
        for text in notes + ([basis] if basis else []):
            task.setdefault("notes", []).append({"at": _utc_stamp.utc_stamp(), "text": text})
        task.setdefault("notes", []).extend(
            _declared_reader_notes(project, config, mpath, task))
        if fixes:
            task["fixes"] = fixes
            for entry in targets:
                entry["fixTask"] = tid
        phase["tasks"][first + i] = task
        bases.append(basis)
    if bad:
        return None, ("[audit-task] REFUSED: the batch names a task the plan "
                      "cannot take -- nothing written:\n  - %s"
                      % ("\n  - ".join(bad),))
    return bases, None


# --- a phase minted on a side branch ---------------------------------------------
# PHASES ARE MINTED ON THE DEVELOPMENT BRANCH. A phase id is a branch name, a lock
# name and a shard name, so it is the one id `_id_shape` does not suffix - and the
# price is that two phase branches each adding a phase would both mint `P<max+1>`.
# The operator's rule answers it at the source: new work found on a phase branch
# is parked as a proposal and materialized on the development branch once that
# branch has merged. It is a WARNING and never a refusal, and it is said once per
# branch: a guard that refused would be routed around the first time the work was
# urgent, and one that repeated itself would stop being read.
def _side_branch(mpath, assembled):
    """{branch, suffix, development}: the branch standing beside `mpath`, the suffix
    it mints (None on a trunk branch), and the development branch it is not."""
    cwd = os.path.dirname(os.path.abspath(mpath))
    meta = assembled.get("meta") or {}
    return {"branch": _id_shape.current_branch(cwd),
            "suffix": _id_shape.suffix_here(cwd, assembled),
            "development": _branch.parent_branch(meta, None)["branch"]}


def _side_branch_warned(project, config, mpath, branch):
    """True when a phase was already minted on `branch` - read from the phase.add
    rows, which carry the branch, so "warned once" is a fact of the trail rather
    than a flag of its own. A journal that cannot be read reads as not warned:
    the warning then repeats, which is the failure that costs the least."""
    try:
        rows = _journal_io.read_all(project, _journal_cfg(config, mpath, project))
    except Exception:
        return False
    return any(r.get("action") == "phase.add"
               and (r.get("details") or {}).get("branch") == branch for r in rows)


def _side_branch_warning(pid, side):
    return ["WARNING: phase %s was minted on %s, not on the development branch %s. "
            "Phases belong on %s: merge this phase branch first, then materialize new "
            "phases there and commit that branch before starting them. Nothing was "
            "blocked; to park the next one instead, pass --park (it becomes a proposal "
            "to materialize after the merge). Said once for this branch."
            % (pid, side["branch"], side["development"], side["development"])]


def _park_phase(args, project, config, mpath, raw_index, assembled, phase, side, vm, out):
    """The same phase `add-phase` built, written as a parked proposal instead.

    The payload is the phase exactly as the live verb would have written it, and
    its id stays RESERVED (every allocator counts parked ids), so materializing it
    is a move rather than a rebuild. The proposal lives where proposals live - the
    single file, or the sharded INDEX - and nothing else is touched."""
    now = _utc_stamp.utc_stamp()
    prop_id = _id_shape.next_prop_id(assembled, side["suffix"])
    # ON A SIDE BRANCH THE RESERVED PHASE ID IS A PLACEHOLDER. Two phase branches
    # parking one each would otherwise both reserve the next plain `P<n>`, and the
    # merged plan would carry a reservation clash neither side had - which the
    # merge driver reports as a conflict, on the one merge this flow exists for.
    # `materialize` on the development branch mints the real id. A caller's own
    # `--id` is theirs and is kept.
    if side["suffix"] and args.phase_id is None:
        taken = _proposals.live_ids(assembled) | _proposals.parked_ids(assembled)
        phase = dict(phase, id=_id_shape.next_phase_id(taken, side["suffix"]))
    proposal = {"id": prop_id, "name": phase.get("title"), "status": "proposed",
                "origin": "audit-task add-phase --park", "createdISO": now,
                "branch": side["branch"], "benefit": phase.get("desiredOutcome"),
                "openQuestions": [], "materializedAs": None, "materializedAt": None,
                "payload": {"phase": phase}}
    assembled.setdefault("proposals", []).append(proposal)
    if _mio.is_sharded(raw_index):
        target = dict(raw_index)
        target["proposals"] = assembled["proposals"]
    else:
        target = assembled
    snap = _snapshot([mpath])
    try:
        _panel_write._atomic_write_json(mpath, target)
        findings, warnings = vm.validate(_mio.load_manifest(mpath))
    except Exception as exc:
        _restore(snap)
        out("[audit-task] write failed -- manifest restored: %s" % exc)
        return E_INVALID
    if findings:
        _restore(snap)
        out("[audit-task] REFUSED: the proposal would leave the manifest invalid "
            "-- rolled back, nothing kept:")
        for line in findings:
            out("FINDING: " + line)
        return E_INVALID
    details = {"phaseId": phase.get("id")}
    if side["branch"]:
        details["branch"] = side["branch"]
    jres = _journal_row(project, config, mpath, "proposal.add",
                        "%s parked (reserves %s): %s" % (prop_id, phase.get("id"),
                                                         phase.get("title")), details)
    written = [_output.posix_rel(mpath, project)]
    target_branch = side["development"]
    if args.as_json:
        result = {"ok": True, "id": prop_id, "reserves": phase.get("id"),
                  "proposal": proposal, "written": written,
                  "materializeOn": target_branch}
        result.update(jres)
        result.update(stdin_notes_key(args))
        result.update(project_basis_key(args))
        out(json.dumps(result, indent=2, sort_keys=True))
        return 0
    out("[audit-task] parked %s (reserves %s) -- %s" % (prop_id, phase.get("id"),
                                                        phase.get("title")))
    out("  outcome: %s" % phase.get("desiredOutcome"))
    for line in _wg.collapse(warnings, _mio.load_manifest(mpath)):
        out("WARNING: " + line)
    if not jres.get("journaled") and jres.get("journaledWhy") == "failed":
        out(_not_journaled_line(jres, "the proposal.add row"))
    out("  written: %s" % ", ".join(written))
    if side["suffix"] is not None:
        out("  next: merge %s into %s, then on %s: /audit:propose materialize %s"
            % (side["branch"], target_branch, target_branch, prop_id))
    else:
        out("  next: /audit:propose materialize %s when it is time to start it on %s"
            % (prop_id, target_branch))
    return 0


# --- the doors ------------------------------------------------------------------
def _plan_location(args, project):
    """`(config, manifest path)` - the project's config and the plan a verb
    reads: `--manifest` when given, else the config's `manifestPath`. One
    reading for the locked body and for a read a verb takes before the lock."""
    config = _panel_write.read_config(project)
    return config, (os.path.abspath(args.manifest) if args.manifest
                    else _panel_write._manifest_path(project, config))


def _under_lock(args, project, out, body, must_exist=True, create=False):
    """Config, manifest path, the index lock, `body`, release.

    ONE copy for every verb. The lock comes BEFORE the read: ids are allocated
    under it, so the read-modify-write is serialized (manifest-conventions ->
    ID allocation). What each verb checks before this point differs and stays in
    its own door; what happens after it does not differ at all, and three copies
    of that would be three answers to "where is the manifest".

    IT IS ALSO WHERE EVERY VERB SAYS WHICH TREE IT IS WRITING, for that same
    reason and one more: every door reaches this function and nothing else
    they all reach comes after the project is known, so a verb cannot be added
    that quietly skips the line. It is emitted BEFORE the manifest check, so a
    refusal a reader is about to argue with already names the root it was
    arguing about. Under `--json` it is not printed at all -- the payload must
    stay one parseable object -- and travels as `projectBasis` instead.

    `must_exist` IS THE ONE THING `seed` NEEDS THE OTHER WAY ROUND. Every other
    verb reads or mutates a plan that must already be there; `seed` writes the
    first one, so ITS refusal fires on the opposite condition -- a manifest
    already at the path is the state it declines to overwrite. One door with a
    flag is what keeps the lock, the config read and the release in one place
    for both directions rather than `seed` growing a near-duplicate of this
    function for the one line that differs.

    `create` IS FOR THE TWO VERBS THAT PLAN A PHASE (`add-phase`, `add
    --from-file`): on a project with no plan they write the plan first, from
    `_seed_meta` and with no phase, and the body then adds the requested phase
    as the first one -- so a first phase is one verb call and no placeholder
    task has to be written and cancelled. The body starts from the seed in
    memory and its first write of the real path already holds the phase (see
    `_create_then`), so no reader sees a plan with no phase and a refusal
    leaves no plan at the real path. The verbs that need an existing phase keep
    `must_exist`.
    """
    args.project_basis = _panel_write.standing_elsewhere(resolve_basis(args))
    if args.project_basis["note"] and not args.as_json:
        out(args.project_basis["note"])
    config, mpath = _plan_location(args, project)
    exists = os.path.isfile(mpath)
    creating = create and must_exist and not exists
    if must_exist and not exists and not creating:
        out("[audit-task] manifest not found: %s -- run /audit:init first"
            % mpath)
        return E_USAGE
    if not must_exist and exists:
        out("[audit-task] a manifest already exists at %s -- seed only writes "
            "the very first one. Use add/add-phase to extend it, or "
            "/audit:init for a full audit." % mpath)
        return E_USAGE
    lock = _acquire_lock(project, config, mpath, args.takeover, out)
    if isinstance(lock, int):
        return lock
    try:
        if creating:
            return _create_then(project, mpath, body, config)
        return body(config, mpath)
    finally:
        # A RELEASE THE LOCK DECLINES IS THE ONLY NOTICE THIS RUN GETS THAT
        # ANOTHER ONE TOOK ITS LOCK, so it is printed rather than dropped -- and
        # under `--json` it goes to stderr for the reason the line above states
        # about the note: the payload stays one parseable object.
        _release_lock(lock, out=(_panel_write.stderr_line if args.as_json
                                 else out))


def _plan_or_seed(mpath, seed):
    """`(raw_index, assembled)` of the plan at `mpath` -- or, when there is none
    and a `seed` was handed down, two independent copies of the seed. The caller
    mutates `assembled`, so the two must not share structure."""
    if seed is not None and not os.path.exists(mpath):
        return json.loads(json.dumps(seed)), json.loads(json.dumps(seed))
    return _mio.read_json(mpath), _mio.load_manifest(mpath)


def _create_then(project, mpath, body, config):
    """Run `body` for a project with no plan, handing it the REAL `mpath` and
    the plan to start from.

    Nothing is staged: the body's own write is the first write of the real
    path and already holds the requested phase, so no reader ever sees a plan
    with no phase, there is one name for the plan in every journal row, note
    and redaction report, and a body that refuses or fails after that write
    removes the file again (its pre-write snapshot records the path as
    absent)."""
    seed = {"meta": _seed_meta(project), "phases": [], "fileIndex": {},
            "bugs": []}
    return body(config, mpath, seed)


def cmd_phase_add(args, out):
    project = _resolve_project(args)
    if not os.path.isdir(project):
        out("[audit-task] not a directory: %s" % project)
        return E_USAGE
    title = (args.title or "").strip()
    if not title:
        out("[audit-task] add-phase needs a non-empty title")
        return E_USAGE
    if not (args.outcome or "").strip():
        # `cancel --reason`'s rule, one noun up. A phase whose success cannot be
        # stated in a line is a phase sign-off cannot address, and the conventions
        # put `desiredOutcome` in the new-phase template for that reason -- so the
        # verb refuses rather than writing a phase nobody can sign off.
        out("[audit-task] add-phase needs --outcome \"<what success looks "
            "like>\" -- /audit:status shows it, task subagents receive it and "
            "sign-off must address it (conventions -> New phase template)")
        return E_USAGE
    return _under_lock(args, project, out,
                       lambda config, mpath, seed=None: _locked_phase_add(
                           args, project, config, mpath, title, out, seed),
                       create=True)


# The `tests.gateBasis` words only the derivation writes. A gate carrying one
# was read off `tests.add` or `files`, so it is stale the moment either
# changes; `declared`, `cleared` and `failing-from-run:<id>` name a choice the
# derivation did not make, and an absent basis says nothing about who chose.
_DERIVED_GATE_BASES = ("tests.add", "files", "files-no-suite",
                       "gate-only-no-suite", "phase-no-paths",
                       "phase-no-spelling")


def _gate_follows_scope(node, prior_tests):
    """Whether a `scope --files` or `--tests-add` re-derives this task's gate:
    its basis is the derivation's own word, and the task has not started - a
    started task's gate is the one its attempt is graded against, and a task
    put back to pending after an attempt is started too (`_started`)."""
    return (not _started(node)
            and prior_tests.get("gateBasis") in _DERIVED_GATE_BASES)


def _rederive_gate(tid, node, tests, phase, assembled, project):
    """The journal-shaped changes after writing onto `tests` the gate `add`
    would derive for the task as it now stands - the same arms, fix tasks
    pointed by runner as `add` points them."""
    add_paths = _tests_add_paths(tests.get("add") or [])[0]
    wide, meta, build, shape, owner = _task_gate_setup(phase, assembled)
    gate, _sentence, basis = _ordinary_task_gate(
        shape, owner, wide, build, add_paths, list(node.get("files") or []),
        tests.get("mode"), meta, phase, project, bool(node.get("fixes")))
    changes = []
    for field, now in (("gate", list(gate)), ("gateBasis", basis)):
        if tests.get(field) != now:
            changes.append({"id": tid, "field": "tests." + field,
                            "from": tests.get(field), "to": now})
        tests[field] = now
    return changes


# The derivation's words for the arms that end in its FALLBACK rather than in a
# gate pointed at the task's own paths: the phase's wide gate, or for a gate-only
# task with no suite `meta.phaseGate.always`. A later input of the derivation - a
# recorded spelling above all - can move such a task onto a narrow arm with no
# scope edit, which is the one thing `_gate_follows_scope` never sees.
_WIDE_GATE_BASES = ("phase-no-spelling", "phase-no-paths", "files-no-suite",
                    "gate-only-no-suite")


def _narrowed_wide_gates(assembled, project):
    """`[(phase, task, tests, changes)]` - each task whose stored gate is one of
    the derivation's fallbacks and whose derivation now gives a narrower one:
    `tests` is a copy carrying the new gate and basis, `changes` the journal
    rows `_rederive_gate` reports. Nothing in `assembled` is written.

    THE SAME RULE A SCOPE EDIT FOLLOWS (`_gate_follows_scope`), and the same
    derivation (`_rederive_gate`): a task not started, whose basis is the
    derivation's own word. A declared or cleared gate carries another word, and
    a started task keeps the gate its attempt is graded against. NARROWER means
    a non-empty gate that is neither the phase's `testGate` nor the stored one,
    so a task the derivation still answers wide - its word moving from one
    fallback to another included - is left as it stands.
    """
    found = []
    for phase, task in _mio.iter_tasks(assembled):
        tests = task.get("tests")
        if not isinstance(tests, dict) or not _gate_follows_scope(task, tests) \
                or tests.get("gateBasis") not in _WIDE_GATE_BASES:
            continue
        now = dict(tests)
        changes = _rederive_gate(task.get("id"), task, now, phase, assembled,
                                 project)
        wide = [g for g in (phase.get("testGate") or []) if isinstance(g, str)]
        if now.get("gate") and now.get("gate") != wide \
                and now.get("gate") != tests.get("gate"):
            found.append((phase, task, now, changes))
    return found


def _settle_wide_gates(assembled, project, only_task=None):
    """`(rows, phase_ids)` - `_narrowed_wide_gates` written onto `assembled`,
    as `_settle`'s rows (`kind` "task") and the phases whose shards they move.
    `only_task` is one task id: the gate of that task alone is written, so the
    phases returned are at most the one it sits in."""
    rows, phase_ids = [], []
    for phase, task, now, changes in _narrowed_wide_gates(assembled, project):
        if only_task is not None and task.get("id") != only_task:
            continue
        basis = ("the derivation now narrows it; stored as the fallback `%s`"
                 % (task["tests"].get("gateBasis"),))
        task["tests"] = now
        if phase.get("id") not in phase_ids:
            phase_ids.append(phase.get("id"))
        rows.extend({"kind": "task", "id": c["id"], "field": c["field"],
                     "stored": c["from"], "derived": c["to"], "basis": basis}
                    for c in changes)
    return rows, phase_ids


def _scope_gate_flags(args):
    """The gate flags a `scope` call passed, in the usage block's order."""
    return [flag for flag, given in (
        ("--gate", bool(args.gate)),
        ("--gate-clear", bool(args.gate_clear)),
        ("--gate-set", args.gate_set is not None),
        ("--gate-drop", bool(args.gate_drop)),
        ("--gate-add", bool(args.gate_add))) if given]


def _held_gate(node):
    """The `tests.gate` list a task holds now, `[]` when it holds none."""
    tests = node.get("tests")
    return list((tests.get("gate") if isinstance(tests, dict) else None) or [])


def _grading_gate(node, phase):
    """`(entries, source)` - the gate a `scope` gate flag keeps or changes:
    the task's own stored list, or, when it declares none, the phase's
    `testGate` entries that grade it (`_mio.gate_entries`, `source`
    `"phase"`).

    THE STORED LIST ALONE LOST THE PHASE'S ENTRIES. A task with no gate of its
    own is measured by its phase's, so `--gate-add Y` read off the empty
    stored list wrote `[Y]` and the gate grading the task shrank to one
    entry, under a flag documented as keeping every entry. Read off this,
    `--gate-add` appends to the phase's entries and `--gate-drop` drops from
    them; `--gate` writes the task's own list whole, which is why its
    refusal (`_scope_gate_refusal`) reads the stored list instead. A gate
    CLEARED on purpose is the task's own empty answer, so nothing is seeded
    over it."""
    entries, source = _mio.gate_entries(phase, node)
    if source == "phase" and entries:
        return list(entries), "phase"
    return _held_gate(node), "task"


def _gate_added(args, held):
    """The `--gate-add` entries a write appends: each one once, in the order
    given, and none the task already holds - so an add of a held entry moves
    nothing and the call reads as the no-op it is."""
    added = []
    for entry in args.gate_add or []:
        if entry not in held and entry not in added:
            added.append(entry)
    return added


def _scope_gate_refusal(args, tid, node):
    """The refusal line for a `scope` gate call that would lose an entry the
    caller did not name, or None.

    A LONE `--gate` USED TO REPLACE THE WHOLE LIST, and the call that lost an
    entry read exactly like the call that meant to: the success line named the
    field and not what it now held. Measured live: swapping one entry of a
    two-entry gate as `--gate-drop X` then `--gate Y` left `[Y]` on a pending
    task, and on a started task - where the drop is refused - `[Y]` again, both
    seen only by reading the plan back. So a `--gate` list that leaves out a
    held entry is refused unless `--replace` says the drop is meant, and
    `--gate-add` is the spelling that keeps them. Asked of the entries, not of
    the flag: a `--gate` list naming every held entry loses nothing and lands
    as spelled.

    `--gate-add` IS ONE ANSWER ABOUT THE FIELD, so it refuses beside any of
    the other four as `_retarget_gate_contradiction` refuses two of those; and
    `--replace` qualifies `--gate` alone, so a call carrying it with no
    `--gate` is refused rather than read as meaning something else.

    THE HELD ENTRIES ARE THE STORED LIST, on purpose and unlike `--gate-add`'s
    start (`_grading_gate`). `--gate` writes the task's own gate whole, and on
    a task declaring none that is the first declaration of one - the call
    `scope` exists for on an imported task - so there is no entry it holds to
    drop; the success line prints the list the task holds afterwards.
    """
    passed = _scope_gate_flags(args)
    if args.gate_add and len(passed) > 1:
        return ("[audit-task] %s say different things about the same field -- "
                "pass one" % " and ".join(passed))
    if args.replace and not args.gate:
        return ("[audit-task] --replace qualifies --gate on scope: it says the "
                "held entries a --gate list leaves out are dropped on purpose, "
                "and this call passes no --gate. Nothing written.")
    held = _held_gate(node)
    dropped = [g for g in held if g not in (args.gate or [])]
    if not args.gate or not dropped or args.replace:
        return None
    pronoun = "it" if len(dropped) == 1 else "them"
    return ("[audit-task] --gate writes %s's whole tests.gate, which holds %s, "
            "and this list leaves out %s. To keep %s, append with --gate-add "
            "CMD instead; to drop %s on purpose, pass the same --gate list "
            "with --replace. Nothing written."
            % (tid, json.dumps(held), json.dumps(dropped), pronoun, pronoun))


def _locked_scope(args, project, config, mpath, tid, out):
    """Give an unscoped task its `files` (and optionally its tests), under lock.

    `pull sprint` imports tasks with `files: []` and a description telling
    the reader to "scope files/tests before running" -- and no verb could. `add`
    creates, `cancel` closes, `move` relocates, `priority` ranks a phase; none of
    them edits a task, and the panel's composition card reaches `skills` and
    `model` but not `files`. So the plugin's own instruction could be obeyed only
    by the hand edit `commands/task.md` forbids for adds, for the reason that
    applies here too.

    THE COST WAS NOT TIDINESS. The plan gate matches an edit against a running
    task's `files` and its graded `outputs` patterns
    (`hooks/_config.in_progress_task_map`, which reads `files` alone and never a
    `fileIndex` row, and `in_progress_outputs`), so a task imported with
    `files: []` covered no edit of its own -- its phase ran with nothing for the
    gate to match. `fileIndex` is derived from those `files`, and a row of it
    alone opens no edit. Measured live before this existed.

    SETTLED WORK ONLY IS REFUSED OUTRIGHT. A `done` or `cancelled` task
    has a scope its commit was graded against and its sign-off accepted, and
    nothing this verb could write to it would describe the run that happened.
    Everything short of that -- `pending`, `in_progress`, `blocked`, with or
    without attempts on it -- is reachable, but a task that has already STARTED
    will take only a WIDENING or a new GATE: `files` and `tests.add` may gain
    entries and never lose them, `tests.gate` may be replaced outright, and no
    other field may move at all.

    THE OLD RULE WAS NOT WRONG, IT WAS TOO WIDE, and its own reason is what
    narrows it. It refused a started task because an `outcome` describes work
    judged under the OLD scope, so rescoping would make that record describe
    something else. A widening cannot: `_invariants.commit_scope` grades a
    recorded commit against the task's CURRENT `files`, so growing that list can
    only turn a breach into a pass and never a pass into a breach, and the plan
    gate reads it forward, so growing it only ALLOWS an edit it was refusing.
    Append-only is therefore the exact operation that leaves every past
    judgement standing -- see `_narrowings` for why no other field has a safe
    direction.

    AND `tests.gate` MOVES FREELY, WHICH IS A SECOND PERMISSION AND NOT A WIDER
    FIRST ONE. Append-only answers a field that is read BACKWARDS; the gate has
    no backwards reading to protect. It is the measurement the NEXT run will
    make: `run-test-gate` builds that run's steps from it, an evidence row
    carries the commands that actually ran, and the pointer caches the run's id,
    verdict and time -- so replacing it, `--gate-clear` included, moves no
    recorded row and no cached verdict. The constant's own note says why this is
    NOT narrowed to a started task with no green run recorded. What the change
    does owe the reader is a date, so it gets a report line and a journal row of
    its own rather than riding the widening's.

    AND THE CASE IT EXISTS FOR IS THE ONE IT USED TO REFUSE.
    `reference/orchestrator.md` prescribes `/audit:task scope` for the moment the
    plan gate refuses a file a running task genuinely needs, and a task in that
    moment is `in_progress` with an attempt on it -- the two states the guard
    excluded. Measured live: hit three times in one phase, and the only escape
    each time was hand-editing the shard and the index under the lock, which is
    the operation this verb exists to replace.

    THE EMPTY GATE NEEDS ITS OWN FLAG HERE TOO, for a reason that is NOT
    `retarget`'s. That verb replaces `testGate` too, so the replacement itself
    still left the empty gate unspellable; this one REPLACES `tests.gate`
    outright. The gap is
    in the values: no `--gate` VALUE says "none" - `--gate ""` writes a gate
    holding an empty command, which is a gate that cannot run rather than the
    absence of one. Measured live: a phase retargeted to `testGate: []` because
    nothing in this repo could grade its remaining work left its pending tasks
    holding the `["lint"]` they had inherited at creation, and the only routes to
    the state the phase had just reached were a rescope mid-run or the hand edit
    `commands/task.md` forbids.

    RISK, BLOCKEDBY AND DEPENDSON REACH IT TOO, and they were the three
    fields of the new-task template that NOTHING could correct: `add` sets them,
    the panel's composition card reaches `model` and `skills` instead, and this
    verb reached the other five. Measured live: a task filed
    `--depends-on P0.3,P0.4` against tasks parked behind a missing environment,
    where shipping the describable half meant removing one id -- and the only
    route was `cancel` plus a fresh `add`, losing the id, the journal continuity
    and the description somebody wrote. `risk` is the sharpest of the three: it
    feeds the executor's model floor and whether a commit needs confirmation, it
    is a judgement made BEFORE the work was looked at, and it is the one field
    here where being wrong has a consequence at run time.

    NO `--depends-on-clear` FAMILY, and the asymmetry with `--gate-clear` is the
    reason rather than an oversight. `--gate` takes COMMANDS, where `""` is a
    legal-if-useless value and so cannot double as "none"; `--blocked-by` and
    `--depends-on` take a comma list of IDS, where no id is the empty string, so
    `--blocked-by ""` says exactly one thing. `retarget --area ""` already draws
    that line for a CSV field and reads it with `is not None`, which is what the
    guard above does. `risk` needs no clear either: the template always carries
    one and the schema's `null` is for historical tasks, not for a live task
    somebody just re-judged.

    IT DOES NOT RE-DERIVE `model`. `_build_task` floors the model off risk at
    creation, so a rescope to `high` leaves a task at sonnet -- which the report
    SAYS, because `model` belongs to `/audit:panel`, `add --model` and `set-model`,
    and a second writer of it here would journal a change the caller did not ask for
    while silently overruling one they had.
    """
    try:
        raw_index = _mio.read_json(mpath)
        assembled = _mio.load_manifest(mpath)
    except Exception as exc:
        out("[audit-task] cannot read/assemble manifest: %s" % exc)
        return E_USAGE
    vm = _validator()
    pre_findings, _w = vm.validate(assembled)
    if pre_findings:
        out("[audit-task] the manifest is already invalid -- nothing written; "
            "fix these first:")
        for line in pre_findings:
            out("FINDING: " + line)
        return E_INVALID

    kind, node, phase = _find_target(assembled, tid)
    if kind != "task":
        out("[audit-task] scope takes a TASK id; %r is %s"
            % (tid, "not in this manifest" if kind is None else "a " + kind))
        return E_USAGE
    # `cancelled` IS SETTLED; `done` IS NOT, AND THE DIFFERENCE WAS
    # MEASURED RATHER THAN REASONED. This refusal used to cover `_mio.TERMINAL`
    # whole, which made the plugin contradict itself out loud: at sign-off
    # `_invariants.manifest_revalidated` prints, as its own repair,
    #
    #   "by sign-off it has to be settled - run `/audit:task scope <id>
    #    --files ...` to re-derive the index"
    #
    # and every id it can name is `done` by then, so the command it hands you
    # exits 2. A remedy the product prescribes and refuses in the same breath is
    # worse than no remedy: a live run spent 172,417 tokens on three fix-run
    # subagents before finding that out.
    #
    # WHAT A WIDENING ON A DONE TASK ACTUALLY MOVES, checked in the code rather
    # than argued: `commit_scope` reads `task.files` LIVE and reports staged
    # paths outside it, so growing the list can only move a path INTO `allowed` -
    # it relaxes, never tightens. And the `fileIndex` re-derivation this write
    # performs is exactly the settlement `manifest_revalidated` is asking for.
    # The honest objection that remains is about the RECORD, not about any
    # verdict: the task's `outcome` describes a run judged under the narrower
    # list. So the row says which attempt it grew during and the report says the
    # widening settles the index rather than describing new work.
    #
    # `cancelled` stays refused. Nothing settles an index for work that will not
    # be done, and a cancelled task growing a scope is a record nobody can read.
    if node.get("status") == "cancelled":
        out("[audit-task] %s is cancelled -- its scope cannot grow: nothing "
            "will be committed against it, so there is no pairing here to "
            "settle and no run for a wider list to describe. Add the work as a "
            "new task." % (tid,))
        return E_USAGE
    # STATUS IS NOT THE WHOLE TEST, and it is not the whole test in the
    # other direction either: a task that ran, failed and was put back to
    # `pending` still carries `attempts` and an `outcome` describing work judged
    # under its OLD scope, while an `in_progress` task with no attempt recorded
    # is equally mid-flight. `_started` reads both signals; what it gates is the
    # SHAPE of the change and no longer the call.
    started = _started(node)

    contradiction = _retarget_gate_contradiction(args)
    if contradiction:
        out(contradiction)
        return E_USAGE
    # `--gate-set` / `--gate-drop` are the pending task's spellings. A started
    # task takes `--gate` (with `--replace` when the list drops a held entry),
    # `--gate-add` and `--gate-clear`, so the refusal says exactly those rather
    # than leaving the caller to guess.
    if started and (args.gate_set is not None or args.gate_drop):
        out("[audit-task] %s has started (status %s) -- --gate-set and "
            "--gate-drop are for a task that has not. On a started task append "
            "with `--gate-add CMD`, replace the gate with `--gate CMD [--gate "
            "CMD ...] --replace`, or empty it with `--gate-clear`."
            % (tid, node.get("status")))
        return E_USAGE
    refusal = _scope_gate_refusal(args, tid, node)
    if refusal:
        out(refusal)
        return E_USAGE
    mode, files, refusal = _files_delta(args.files)
    if refusal:
        out(refusal)
        return E_USAGE
    removing = mode == "remove"
    # Asked BEFORE the no-op check below and before any mutation, in
    # `_gate_contradiction`'s position: a string that cannot be a path must
    # never reach `files`, `fileIndex` or a journal row, and a refusal is worth
    # more than a rollback. On a `+` value only the additions are asked: the
    # held entries were accepted by the call that wrote them. A removal names
    # entries the task already holds, so what it is asked is whether it holds
    # them.
    refusal = (_removal_refusal(tid, node.get("files") or [], files) if removing
               else _files_refusal(files, project))
    if refusal:
        out(refusal)
        return E_USAGE
    waivers, refusal = _waivers_of(args.waive)
    if refusal:
        out(refusal)
        return E_USAGE
    if files and not removing:
        records = _record_rels(assembled, phase, mpath, project)
        hit = [f for f in files if _invariants.is_record_path(f, records)]
        if hit:
            out("[audit-task] --files may not take %s: %s a record - the "
                "manifest index, a phase's manifest file, the journal "
                "directory or the evidence directory - and not a task's own "
                "work. Scoping a task onto it "
                "would have every verb that rewrites the record read as this "
                "task's own change. Nothing written."
                % (", ".join(repr(h) for h in hit),
                   "it is" if len(hit) == 1 else "they are"))
            return E_USAGE
    # `is None` for the two ID-LIST flags and not truthiness, because an EMPTY
    # value of either is an instruction rather than an absence: `--depends-on ""`
    # is how the field is emptied, which is `retarget --area ""`'s spelling and
    # the reason this flag needed no `--depends-on-clear` twin.
    intent, refusal = _introduces_intent(args.introduces)
    if refusal:
        out(refusal)
        return E_USAGE
    if not files and args.tests_mode is None and not args.tests_add \
            and not args.gate and not args.gate_clear and not args.description \
            and args.gate_set is None and not args.gate_drop \
            and not args.gate_add \
            and args.risk is None and args.blocked_by is None \
            and args.depends_on is None and not args.introduces \
            and not waivers:
        out("[audit-task] scope needs --files (and may take --tests-mode / "
            "--tests-add / --gate / --gate-add / --gate-clear / --gate-set / "
            "--gate-drop / --description / --risk / "
            "--blocked-by / --depends-on / --introduces / --waive) -- a "
            "scope call that changes nothing is a lock taken for no reason")
        return E_USAGE

    was_files = list(node.get("files") or [])
    if mode == "add":
        files = _union_paths(was_files, files)
    elif removing:
        files = _without_paths(was_files, files)
    # An entry this call adds to a task `start` will ask is, when it names a
    # reader `start` demands, that reader's ANSWER rather than an edit of its
    # own - so it is recorded as one, and `start` does not ask the reader's own
    # readers. The spelling does not matter: `+x` and a restated list holding
    # `x` add the same entry, and `add` records it the same way. Read off the
    # scope the task holds BEFORE this call; on a running task a widening is the
    # plan gate's remedy for an edit and is recorded as none.
    asks_readers = _start_asks_readers(node)
    # A removal that leaves nothing is still a write of `files`, which the
    # truthiness of the list cannot say.
    writes_files = bool(files) or removing
    answered = (_answered_readers(project, config, mpath,
                                  dict(node, files=files), was_files)
                if files and asks_readers and not removing else [])
    # READ BEFORE ANY WRITE, and that ordering IS the repair rather than a
    # tidier spelling: the `tests.add` and `tests.gate` branches below write the
    # field first and append the journal row second, so reading it inside the
    # branch would read back the value just written and record `from == to`. Both
    # rows used to carry a literal `None`, which made a verifying, genuine row
    # attest a prior state the task never had - `was_files` and `was_desc` were
    # already right, which is how the two got missed.
    prior_tests = node.get("tests")
    prior_tests = prior_tests if isinstance(prior_tests, dict) else {}
    was_gate = list(prior_tests.get("gate") or [])
    was_add = list(prior_tests.get("add") or [])
    # Computed here rather than in each branch below because BOTH of them
    # union `tests.add` into `files` and the note they owe is one note.
    #
    # OVER THE ENTRIES THIS CALL ACTUALLY CONSULTS, which is not the same as "the
    # task's `tests.add`". `--files` REPLACES the list and unions the task's
    # CURRENT entries back in, so those are what it read; `--tests-add` replaces
    # the entries themselves, so the NEW ones are what it read. A call passing
    # both reads both lists, and a call passing only `--tests-add` must not
    # report entries it has just replaced - naming a string no longer in the
    # manifest is a basis pointing at something the reader cannot find.
    #
    # DEDUPED, ORDER KEPT. A re-scope that passes an entry the task already
    # carries consults it twice - once through `was_add`, once through
    # `--tests-add` - and `_unnamed_add_note` lists the STRINGS so the reader
    # knows which line to go and fix. Naming one line twice makes them count
    # instead of read.
    consulted = []
    for entry in (list(was_add) if writes_files else []) + list(args.tests_add or []):
        if entry not in consulted:
            consulted.append(entry)
    unnamed_add = _tests_add_paths(consulted)[1]
    changes = []
    if writes_files:
        # `files` ⊇ the paths `tests.add` NAMES is an invariant, not a courtesy,
        # at creation too. `--files` REPLACES the list, so without
        # this a later re-scope silently released the very case file the task is
        # still declared to create, and the next commit tripped commit-scope for a
        # scope the operator had just fixed. The task's CURRENT `add` is used,
        # because `--tests-add` in the same call is applied below and unions again
        # there -- and only the PATH each entry names is carried, since the field is
        # free prose and copying a sentence in grants no permission at all.
        files = _union_paths(files, _tests_add_paths(was_add)[0])
        # THE SAME READ-BEFORE-WRITE CLASS ONE FIELD OVER, and not named by that
        # entry: the row
        # went in under a bare `if files:`, so re-scoping to the list the task
        # already held printed and journaled `files: [...] -> [...]`. The chain
        # verifies and the row attests a change that never happened, which is what
        # a reader counting "who changed this task's scope, and when" counts. The
        # three sibling fields below already compared; this is that comparison.
        if was_files != files:
            changes.append({"id": tid, "field": "files",
                            "from": was_files, "to": files})
        node["files"] = files
    # THE `tests` OBJECT IS MATERIALIZED ONLY IF SOMETHING WRITES INTO IT.
    # It used to be created unconditionally, so `scope --files` alone left
    # `tests: {}` behind -- and an ABSENT `tests` is legal while one present
    # without a `mode` is not (`_manifest_phases.py`). The rollback held, so no
    # manifest was ever corrupted; what broke was the verb, on exactly the task
    # it was written for. Measured live: a `pull sprint` import whose own
    # description says "scope files/tests before running" carries no `tests`
    # key, and every `scope` against it was refused with
    # `tests.mode None not in [...]` -- a message about the manifest for a
    # defect in the writer, which is the half that makes it hard to read.
    # An add whose every entry is already held writes nothing, the basis
    # included: the gate already reads the way the call asks.
    # `--gate-add` and `--gate-drop` start from the gate grading the task, which
    # is its phase's when it declares none (`_grading_gate`); `was_gate` stays
    # the stored list, which is what the journal row's `from` records.
    grading = _grading_gate(node, phase)[0]
    added = _gate_added(args, grading)
    gate_writes = bool(args.gate or args.gate_clear
                       or args.gate_set is not None or args.gate_drop or added)
    tests_writes = (args.tests_mode is not None or bool(args.tests_add)
                    or gate_writes)
    tests = node.get("tests")
    tests = dict(tests) if isinstance(tests, dict) else None
    # An inline suite named as the task's only test file fills an ABSENT or a
    # gate-only mode with `regression` (`add` makes the same choice); a mode
    # somebody chose to be red-first is theirs and stays.
    mode_note = None
    if args.tests_mode is None and args.tests_add \
            and (tests or {}).get("mode") in (None, "gate-only"):
        inline_mode, mode_note = _inline_suite_discipline(
            _tests_add_paths(args.tests_add)[0])
        if inline_mode:
            args = argparse.Namespace(**vars(args))
            args.tests_mode = inline_mode
    if tests_writes and tests is None and args.tests_mode is None:
        # Refused BEFORE the write and named as the flag it is, because the two
        # alternatives are worse: writing produces the same invalid object one
        # step later, and defaulting the mode the way `_build_task` does would
        # have this verb invent a grading nobody chose -- on a task somebody is
        # scoping precisely because its testing was never decided.
        out("[audit-task] %s has no `tests` object, so --tests-add / --gate / "
            "--gate-clear cannot be applied on their own: the result would be a "
            "`tests` without a `mode`, which the schema refuses. Pass "
            "--tests-mode tdd|regression|gate-only in the same call to say how "
            "this task is graded." % (tid,))
        return E_USAGE
    if tests is None:
        tests = {}
    if args.tests_mode is not None:
        if tests.get("mode") != args.tests_mode:
            changes.append({"id": tid, "field": "tests.mode",
                            "from": tests.get("mode"), "to": args.tests_mode})
        tests["mode"] = args.tests_mode
        # The same derivation `_build_task` makes, so the two writers cannot
        # disagree about what `expectRedFirst` means.
        tests["expectRedFirst"] = _expects_red_first(
            args.tests_mode, args.tests_add or tests.get("add"),
            bool(node.get("fixes")))
    if args.tests_add:
        now_add = list(args.tests_add)
        if was_add != now_add:
            changes.append({"id": tid, "field": "tests.add",
                            "from": was_add, "to": now_add})
        tests["add"] = now_add
        # A case named for a tdd task that had none turns the expectation on:
        # `expectRedFirst` follows the pair (mode, add), not the mode alone.
        if tests.get("mode") == "tdd":
            tests["expectRedFirst"] = True
        # ...and into `files` here too, for `_build_task`'s reason: a case
        # whose PATH `tests.add` names is a file this task creates, and a scope that
        # omits it fails the task's own commit. `scope` is the verb an operator
        # reaches for when reality differed from the plan, so it is the LAST place
        # that should hand back a scope it knows to be short -- which is exactly
        # what unioning the whole entry, rather than just its path, used to do,
        # since a sentence unioned in is not the path
        # `commit_scope` will be looking for.
        # A NAME OF ITS OWN, not `was_files`: that one is the scope the task held
        # BEFORE this call, and the `fileIndex` derivation below reads it - rebound
        # here it would be the scope `--files` just wrote, and a path that call
        # claimed would never reach the index.
        before_union = list(node.get("files") or [])
        now_files = _union_paths(before_union, _tests_add_paths(now_add)[0])
        if before_union != now_files:
            changes.append({"id": tid, "field": "files",
                            "from": before_union, "to": now_files})
            node["files"] = now_files
    if (writes_files or args.tests_add) and not gate_writes \
            and _gate_follows_scope(node, prior_tests):
        changes.extend(_rederive_gate(tid, node, tests, phase, assembled,
                                      project))
        tests_writes = True
        gate_refusal = _gate_runs_refusal(tests.get("gate"), assembled,
                                          project, "tests.gate")
        if gate_refusal:
            out(gate_refusal)
            return E_USAGE
    companions, companion_notes = [], []
    if args.introduces:
        # AFTER `files` and `tests.add` have both landed on the node, so the
        # derivation reads the scope this call ends with. The companions are only
        # ever UNIONED in: a started task takes them as the widening they are.
        companions, companion_notes = _companions_for(
            project, list(node.get("files") or []), intent)
        before_comp = list(node.get("files") or [])
        now_comp = _union_paths(before_comp, [c["path"] for c in companions])
        if before_comp != now_comp:
            changes.append({"id": tid, "field": "files",
                            "from": before_comp, "to": now_comp})
            node["files"] = now_comp
        else:
            companions = []
    if gate_writes:
        if added:
            now_gate, gate_refusal = grading + added, None
        else:
            now_gate, gate_refusal = _retarget_gate_now(
                args, grading, "this task's tests.gate")
        if gate_refusal:
            out(gate_refusal)
            return E_USAGE
        # ONLY WHAT THIS CALL WRITES: the entries a `--gate-drop` or a
        # `--gate-add` leaves standing were accepted by an earlier call, or by
        # none.
        written = list(args.gate or []) + list(args.gate_set or []) + added
        gate_refusal = (_gate_write_refusal(written, assembled, project,
                                            "tests.gate")
                        or _gate_runs_refusal(written, assembled, project,
                                              "tests.gate"))
        if gate_refusal:
            out(gate_refusal)
            return E_USAGE
        if was_gate != now_gate:
            changes.append({"id": tid, "field": "tests.gate",
                            "from": was_gate, "to": now_gate})
        tests["gate"] = now_gate
        # THE BASIS MOVES WITH THE GATE, and it is a change of its own rather
        # than a field that rides the list. A caller passing `--gate` has NAMED
        # these commands, which is a different fact from whichever arm of the
        # derivation produced the list they replace -- and it is the fact the
        # validator reads when it asks whether a task carrying its phase's gate
        # verbatim is holding a default or an answer.
        #
        # WHICH IS WHY A CALL THAT MOVES ONLY THIS IS STILL A WRITE. Declaring
        # the wide gate outright leaves `tests.gate` byte-identical, and that
        # call is exactly the one an operator makes to answer the line: a verb
        # comparing lists alone would report "already reads that way" and write
        # nothing, leaving the only route back to prose nothing reads.
        was_basis = prior_tests.get("gateBasis")
        now_basis = "cleared" if args.gate_clear else "declared"
        if was_basis != now_basis:
            changes.append({"id": tid, "field": "tests.gateBasis",
                            "from": was_basis, "to": now_basis})
        tests["gateBasis"] = now_basis
    # Assigned back exactly once, and only when a branch above ran: `tests` is a
    # COPY, so the branches cannot leave a half-object on the node by accident.
    if tests_writes:
        node["tests"] = tests
    if args.description:
        was_desc = node.get("description") or ""
        if was_desc != args.description:
            changes.append({"id": tid, "field": "description",
                            "from": was_desc, "to": args.description})
        node["description"] = args.description
    if args.risk is not None:
        was_risk = node.get("risk")
        if was_risk != args.risk:
            changes.append({"id": tid, "field": "risk",
                            "from": was_risk, "to": args.risk})
        node["risk"] = args.risk
    # ONE LOOP FOR THE TWO REF LISTS. They are the same field twice over -- a
    # comma list of ids, replaced outright, empty spelled by an empty value -- and
    # two blocks of it is how the pair would come to disagree about whether an
    # empty value means "empty it" or "leave it".
    for raw_refs, field in ((args.blocked_by, "blockedBy"),
                            (args.depends_on, "dependsOn")):
        if raw_refs is None:
            continue
        was_refs = list(node.get(field) or [])
        now_refs = _split_csv(raw_refs)
        if was_refs != now_refs:
            changes.append({"id": tid, "field": field,
                            "from": was_refs, "to": now_refs})
        node[field] = now_refs
    if waivers:
        was_waived = _waived_paths(node)
        fresh = [(path, why) for path, why in waivers if path not in was_waived]
        if fresh:
            stamp = _utc_stamp.utc_stamp()
            node["notes"] = list(node.get("notes") or []) + [
                {"at": stamp, "text": why, "waives": path}
                for path, why in fresh]
            changes.append({"id": tid, "field": "waivers",
                            "from": was_waived,
                            "to": was_waived + [path for path, _w in fresh]})
    # The two other kinds of dated note `start` reads: the readers a `+` answered
    # (computed above, off the scope before this call) and the deletes and
    # renames `--introduces` named. Each is append-only, as the waivers are.
    stamp = _utc_stamp.utc_stamp()
    for field, key, fresh_notes in (
            ("readers", "reader", _reader_notes(answered, stamp,
                                                _reader_paths(node))),
            ("removes", "removes", _removal_notes(intent, stamp,
                                                 _removed_paths(node)))):
        if fresh_notes:
            was_held = _note_paths(node, key)
            node["notes"] = list(node.get("notes") or []) + fresh_notes
            changes.append({"id": tid, "field": field, "from": was_held,
                            "to": was_held + [n[key] for n in fresh_notes]})
    if not changes:
        return _unchanged(args, out, tid)

    # THE WIDENING GUARD, and it is placed HERE for two reasons that both come from
    # what it grades. It asks about the CHANGE and not about the flags, so it
    # needs `changes` -- which is also what makes `--risk med` on a task already
    # at `med` a no-op above rather than a refusal, since a field that does not
    # move is not a field being changed. And it is AFTER the mutations because
    # `changes` is their record; nothing has been written yet (`_snapshot` and
    # `_write_add` are below), so returning here leaves an in-memory `assembled`
    # that is discarded with the frame and a manifest nobody touched.
    if started:
        # PROJECT AND GIT ROOT HAND THE GUARD ITS BASIS for one exception: a
        # dropped `files` entry that is on no disk and in no commit was never
        # graded, so dropping it moves no judgement already made.
        blockers = _narrowings(
            changes, project,
            os.path.abspath(os.path.join(project,
                                         (config or {}).get("gitRoot") or ".")))
        if blockers:
            out(_rescope_refusal(tid, node, blockers))
            return E_USAGE
    # Asked of the block this call leaves, so the mode and the gate are judged
    # together whichever of the two this call moved - and AFTER the widening
    # guard, so a started task's mode change meets the refusal about the mode.
    owed = (_owed_case_gate_refusal(
        tid, phase, node,
        _OWED_CASE_STARTED_REMEDY if started else _OWED_CASE_WRITE_REMEDY)
            if tests_writes else None)
    if owed:
        out(owed)
        return E_USAGE
    # ASKED ONLY WHEN THIS CALL SET THE MODE: a `scope` that moves a gate or a
    # file on a task an older plan already holds tdd with no case is not the
    # call that wrote the missing case, and refusing it would lock that task's
    # other repairs behind this one. Setting the mode is the act that makes
    # the expectation, so that is where it is asked.
    unnamed = (_unnamed_case_refusal(tid, node, "given with --tests-mode",
                                    project)
               if args.tests_mode is not None else None)
    if unnamed:
        out(unnamed)
        return E_USAGE

    # WHAT THE TWO SURFACES BELOW ANNOUNCE, split once here rather than twice
    # apiece. `started` says the task has moved; it does NOT say a widening
    # happened, and it stopped saying so the moment `tests.gate` became a change
    # a started task takes. A `WIDENED` line or a `widened: true` derived from
    # `started` alone would now claim a growth on a call whose only change was a
    # gate replacement -- which is the one claim the permission does not carry.
    grown = _grown_rows(changes)
    gate_changed = started and bool(_gate_rows(changes))
    widened = started and bool(grown)

    # THE WHOLE POINT, and it is a re-derivation rather than an append: the task
    # is losing files as well as gaining them, and an index that only ever grew
    # would keep matching edits to a scope the task no longer claims.
    #
    # ONLY WHAT MOVED IS TOUCHED. The loop used to remove the task from every path
    # it held and append it back, which on a no-op moved it to the END of a row it
    # shares - a reordered shared `fileIndex` row on a call that changed nothing,
    # which is merge-conflict material in the one file two phases both write.
    # `released` and `claimed` ARE the derivation, so the index is rewritten for
    # exactly those paths and a row the task keeps stays as it was.
    #
    # KEYED BY THE PATH, not the entry: a `files` entry may carry a `:line-range`
    # suffix the schema allows, and the validator and the plan gate both match
    # `fileIndex` on the stripped path. Two entries naming one path are one row,
    # released only when neither is left; a row left keyed by a raw entry by an
    # older writer is released as well.
    released = [f for f in was_files if f not in (node.get("files") or [])]
    claimed = [f for f in (node.get("files") or []) if f not in was_files]
    now_keys = set(_vocab._strip_line_suffix(f) for f in (node.get("files") or []))
    was_keys = set(_vocab._strip_line_suffix(f) for f in was_files)
    fidx = assembled.setdefault("fileIndex", {})
    moved_rows = False
    for fpath in released:
        for key in (_vocab._strip_line_suffix(fpath), fpath):
            if key in now_keys:
                continue
            entry = fidx.get(key)
            if isinstance(entry, list) and tid in entry:
                entry.remove(tid)
                moved_rows = True
                if not entry:
                    del fidx[key]
    for fpath in claimed:
        key = _vocab._strip_line_suffix(fpath)
        if key in was_keys and tid in (fidx.get(key) or []):
            continue
        entry = fidx.setdefault(key, [])
        if tid not in entry:
            entry.append(tid)
            moved_rows = True

    # SAME REPAIR AS `add`'s, AND FOR THE SAME REASON: the entry may carry a
    # `:line-range` suffix the schema allows, and stating a declaration is
    # "not on disk" while the file it names sits right there is worse than
    # saying nothing. Strip before the stat, keep the raw entry in `missing`.
    missing = [f for f in (node.get("files") or [])
               if not os.path.exists(os.path.join(project,
                                                   _vocab._strip_line_suffix(f)))]
    phase_id = phase.get("id")
    snap = _snapshot(_write_paths(project, mpath, raw_index, phase_id))
    try:
        written = _write_add(project, mpath, raw_index, assembled, phase_id,
                             moved_rows)
    except Exception as exc:
        _restore(snap)
        out("[audit-task] write failed -- manifest restored: %s" % exc)
        return E_INVALID
    written_manifest = {}
    try:
        written_manifest = _mio.load_manifest(mpath)
        findings, warnings = vm.validate(written_manifest)
    except Exception as exc:
        findings, warnings = ["cannot re-read the written manifest: %s" % exc], []
    if findings:
        _restore(snap)
        out("[audit-task] REFUSED: the scope would leave the manifest invalid "
            "-- every written file rolled back, nothing kept:")
        for line in findings:
            out("FINDING: " + line)
        return E_INVALID

    jres = _journal_scope(project, config, mpath, tid, phase_id, changes, node,
                          _companion_basis(companions))
    index_note = _index_dirty_note(written, mpath, project, phase_id)
    git_root = os.path.abspath(os.path.join(project,
                                            (config or {}).get("gitRoot") or "."))
    branch_note = _phase_branch_note(git_root, phase, cwd=git_root)
    # THE PAYOFF FOR COMPUTING READINESS HERE, and the reason it is computed unconditionally: the live case
    # was a task parked behind a `dependsOn` id, rescoped precisely so it could
    # run. "Can it run now" is the question that call was asking.
    waiting = _waiting_on(assembled, node)
    # THE GATE A CALL LEAVES, said whenever it passed a gate flag: the field
    # rows below show what moved, and a call that lost an entry it did not
    # name read the same as one that meant to until the list itself was shown.
    held_now = _held_gate(node) if _scope_gate_flags(args) else None
    # WHAT `start` WILL STILL ASK, after this write and in the refusal's own
    # terms, so an answer that exposed another reader is met here rather than
    # at the next start. A running task is not asked again.
    unanswered, unread = (_unanswered_readers(project, config, mpath, node)
                          if asks_readers else ([], []))
    node_tests = node.get("tests") if isinstance(node.get("tests"), dict) else {}
    sole_file_warning = _sole_file_red_first_warning(
        node_tests.get("mode"), node.get("files") or [],
        _tests_add_paths(node_tests.get("add"))[0], missing)
    if args.as_json:
        result = {"ok": True, "id": tid, "phase": phase_id,
                  "redFirstWarning": sole_file_warning,
                  "changes": changes, "written": written,
                  "unansweredReaders": _unanswered_rows(unanswered),
                  "readersUnsearched": unread,
                  "filesNotOnDisk": missing,
                  "warnings": _wg.collapse_machine(warnings, written_manifest),
                  # The facts the human report spends a paragraph on, as data:
                  # WHICH call this was, and the attempt it landed under.
                  # `attempt` is null when the plan records none, never 0 -- a
                  # machine surface must not be the one place the three answers
                  # of `recorded_attempt` collapse into two.
                  #
                  # TWO FLAGS BECAUSE THERE ARE TWO EVENTS, and they are not
                  # alternatives: a call may widen, change the gate, or do both.
                  # `changes` alone cannot answer either question -- it says a
                  # field moved and never whether the task had already started,
                  # which is the whole of what makes these two worth naming.
                  "widened": widened,
                  "gateChanged": gate_changed,
                  "attempt": _mio.recorded_attempt(node),
                  # THE SAME BASIS, on this surface too: `changes` shows the
                  # `files` list that resulted, and nothing in it says a case
                  # file the task declares is outside it.
                  "testsAddNamingNoFile": list(unnamed_add),
                  "companions": companions, "companionNotes": companion_notes,
                  "testsModeNote": mode_note,
                  "ready": not waiting, "waitingOn": waiting}
        result.update(jres)
        result.update(stdin_notes_key(args))
        result.update(project_basis_key(args))
        result.update(_index_dirty_key(index_note))
        result.update(_phase_branch_key(branch_note))
        if held_now is not None:
            result["gateNowHolds"] = held_now
        if args.description:
            result.update(_acceptance_key(node.get("description")))
        out(json.dumps(result, indent=2, sort_keys=True))
        return 0
    out("[audit-task] %s scoped in %s%s"
        % (tid, phase_id, "" if held_now is None
           else "; tests.gate now holds %s" % (json.dumps(held_now),)))
    for row in changes:
        out("  %s: %s -> %s" % (row["field"], json.dumps(row["from"]),
                                json.dumps(row["to"])))
    if args.description:
        _say_acceptance_reading(node.get("description"), out)
    if mode_note:
        out("  tests.mode: %s" % (mode_note,))
    for item in companions:
        out("  companion: %s -- %s" % (item["path"], item["basis"]))
    for note in companion_notes:
        out("  companion note: %s" % (note,))
    if widened:
        # THE BASIS FOR AN ACCEPTANCE THAT USED TO BE A REFUSAL. A reader
        # of this transcript has to be able to tell a scope written BEFORE the
        # work from one written DURING it, because the two say different things
        # about every record already carrying this task's id -- and the report
        # is where an operator meets that, not the journal. It names what was
        # gained and when, and then why the verb was willing.
        gained = []
        for row in grown:
            for item in (row["to"] or []):
                if item not in (row["from"] or []):
                    gained.append("%s +%s" % (row["field"], item))
        out("  WIDENED %s: %s" % (_attempt_phrase(node), ", ".join(gained)))
        # WHY IT WAS TAKEN, and the reason differs by status because what the
        # widening BUYS differs. Mid-flight it unblocks the plan gate, which is
        # refusing an edit right now. On a finished task nothing is being edited:
        # what it buys is the `fileIndex` settlement `manifest_revalidated` asks
        # for at sign-off, and saying "the plan gate now matches" there would name
        # a benefit nobody is collecting.
        if node.get("status") == "done":
            out("  append-only, which is why a task that is already done will "
                "take it: nothing was released, so no commit graded against "
                "this task's `files` can turn into a breach, and the `fileIndex` "
                "re-derived below is the settlement sign-off asks for. This does "
                "NOT record new work - the task's outcome still describes the "
                "run that happened. Follow-up work is a new task.")
        else:
            out("  append-only, which is why a task that is not pending will "
                "take it: nothing was released, so no commit already graded "
                "against this task's `files` can turn into a breach, and the "
                "plan gate now matches the paths it was refusing")
    if gate_changed:
        # THE BASIS FOR THE OTHER ACCEPTANCE, and it is a different one rather
        # than the same sentence about a second field. A widening is safe
        # because it cannot move a past judgement; a gate is safe because it was
        # never part of one. The report says so where the operator meets it: the
        # question a mid-run gate change raises is "what happens to the run
        # already recorded against this task", and the answer is nothing.
        out("  GATE CHANGED %s -- a gate is not a claim about work already "
            "graded, it is the measurement the NEXT run will make. The evidence "
            "row of any run already recorded carries the commands that actually "
            "ran, and the pointer on this task caches that run's id, verdict "
            "and time, so neither says anything different after this write. A "
            "green run already recorded is no reason to leave a wrong gate in "
            "place -- it measured the gate that was there, not this one."
            % (_attempt_phrase(node),))
    if (node.get("tests") or {}).get("gate") == [] \
            and any(row["field"] == "tests.gate" for row in changes):
        # `retarget`'s empty-gate line, and the MEANING differs so the sentence
        # does: `reference/orchestrator.md` has the executor run `task.tests.gate`
        # and phase sign-off run `phase.testGate`, so an emptied task gate means
        # this task runs none of its own and the phase's is what still grades it.
        # Silence would leave a designed state to read as breakage.
        out(_empty_task_gate_note(True))
    if any(row["field"] == "tests.gate" for row in changes):
        for line in _gate_directory_notes(project, (node.get("tests") or {})
                                          .get("gate"), assembled.get("meta")):
            out(line)
    unnamed_note = _unnamed_add_note(unnamed_add)
    if unnamed_note:
        # BEFORE the index lines, because it is about what did NOT reach the
        # index: a reader who has just been told the index was re-derived and
        # what it now claims has already formed the belief this line corrects.
        out(unnamed_note)
    if released:
        out("  fileIndex re-derived -- released by this task: %s"
            % ", ".join(released))
    elif claimed:
        out("  fileIndex re-derived -- now claimed by this task: %s"
            % ", ".join(claimed))
    missing_note = _not_on_disk_note(project, missing)
    if missing_note:
        out(missing_note)
    if sole_file_warning:
        out(sole_file_warning)
    risk_rows = [row for row in changes if row["field"] == "risk"]
    if risk_rows and node.get("model") != _model_floor(risk_rows[0]["to"]):
        # THE BASIS FOR A NON-CHANGE. `add` derives the model from risk when the
        # caller names none, so a rescope that moves risk and leaves the model
        # where it is diverges from a documented rule -- and silence there would
        # let an operator who raised risk to high believe the executor had been
        # escalated with it. Printed only when the two actually disagree: a
        # rescope whose risk implies the model already on the task has nothing to
        # explain.
        out("  the model stays %s -- `add` derives it from risk at creation "
            "(risk %s would derive %s) and scope does not, because `model` is "
            "the field /audit:panel, `add --model` and `set-model` own"
            % (node.get("model"), risk_rows[0]["to"],
               _model_floor(risk_rows[0]["to"])))
    if any(row["field"] in ("blockedBy", "dependsOn") for row in changes):
        # Only when a REF field moved. Readiness is what those two fields decide,
        # and printing it after a call that touched neither would be a claim about
        # something this call did not look at.
        for line in _readiness_lines(waiting, tid):
            out(line)
    for line in _unanswered_warning(tid, unanswered, unread):
        out(line)
    for line in _wg.collapse(warnings, written_manifest):
        out("WARNING: " + line)
    if not jres.get("journaled"):
        out("  note: not journaled (%s)" % (jres.get("journaledReason")
                                             or jres.get("journaledWhy"),))
    if index_note:
        out(index_note)
    if branch_note:
        out(branch_note)
    return 0


_EMPTY_GATE_REFUSAL = ("[audit-task] an empty gate is --gate-clear, which says "
                      "so")


def _held_drop_spelling(missing, current):
    """The per-entry spelling for a `--gate-drop` value that is entries the
    gate holds joined by commas, or "" when no missing value is. The drop
    takes the value whole, so a plan's legacy joined entry stays droppable;
    a value naming held entries joined is the one case where splitting it
    is what the caller meant."""
    spelled = [" ".join("--gate-drop %s" % (shlex.quote(p),) for p in parts)
               for parts in (_phases.joined_entry_parts(
                   value, lambda part: part in current) for value in missing)
               if parts]
    if not spelled:
        return ""
    return (" - a comma joins nothing in a drop; to drop the entries it "
            "holds, pass each on its own: %s" % ("; ".join(spelled),))


def _retarget_gate_now(args, current, subject="this phase's testGate"):
    """`(now, refusal)` -- the phase's NEXT `testGate`, or the refusal line,
    for whichever ONE of `--gate` / `--gate-clear` / `--gate-set` /
    `--gate-drop` is present. Exactly one of the two return values is not
    `None`; the caller already asked `_gate_contradiction` that at most one of
    the four is present at all, so this never has to choose between them.

    `--gate` AND `--gate-set` ARE ONE OPERATION, kept in this one function
    rather than each carrying its own emptiness rule: both REPLACE the gate
    outright, `--gate` one value per repeat of the flag, `--gate-set` several
    values under one flag. `--gate-set` is the stricter of the two on purpose
    -- an ALL-BLANK value set is refused the same way an empty one is, where
    plain `--gate ""` still writes the odd literal gate it always has, because
    `--gate-set`'s whole reason to exist is a caller who wants to name several
    entries at once, and a caller who typed nothing but blanks almost always
    meant the empty gate and not a gate of blank commands.

    `--gate-drop` is the other operation, narrowing the CURRENT gate by name --
    the only one of the four that reads `current` at all. Every named entry
    must already be in it (refused by name otherwise, with the gate as it
    stands, so a typo is not silently a no-op), and a drop that would leave
    nothing is the same empty-gate refusal as the other three: the state is
    reached through `--gate-clear` alone, which SAYS it is choosing that,
    rather than through an operation that arrives there as a side effect of
    what it dropped.
    """
    if args.gate_clear:
        return [], None
    if args.gate_set is not None:
        now = [g for g in args.gate_set if isinstance(g, str)]
        if not now or all(not g.strip() for g in now):
            return None, _EMPTY_GATE_REFUSAL
        return now, None
    if args.gate:
        return list(args.gate), None
    if args.gate_drop:
        missing = [g for g in args.gate_drop if g not in current]
        if missing:
            return None, (
                "[audit-task] --gate-drop names %s, which %s not in %s (%s)%s"
                % (_output.some_of(missing, render=repr),
                   "is" if len(missing) == 1 else "are", subject,
                   json.dumps(current), _held_drop_spelling(missing, current)))
        drop = set(args.gate_drop)
        now = [g for g in current if g not in drop]
        if not now:
            return None, _EMPTY_GATE_REFUSAL
        return now, None
    return None, None


def _locked_retarget(args, project, config, mpath, pid, out):
    """Correct a phase's gate, area, outcome or description, under lock.

    THIS VERB EXISTS FOR THE HALF `scope` DOES NOT REACH. `pull sprint` and `init`
    synthesize a phase and choose its `testGate`; from that moment the choice is
    unreachable, and one wrong choice is enough to make the phase unable to pass
    its own sign-off. Measured live: an imported phase got `testGate: ["lint"]`,
    `lint` on that repo is `pre-commit run --all-files`, and the phase's tasks
    touched only JSON and Markdown. Every route out was outside the plugin - a
    forbidden hand edit, a `buildCommands` value that is a shell hack, or
    installing a third-party tool to satisfy a gate the plugin itself picked.

    THE EMPTY GATE IS THE POINT OF `--gate-clear`. `_phase_gate` already returns
    `[]` with a basis and its docstring says why: a phase nothing can prove done
    is a phase sign-off signs on review alone. That is a designed state, it
    validates clean, and `/audit:phase add --gate` can reach it for a NEW phase.
    An imported phase could not, which is what made a guessed gate a trap rather
    than a default: `--gate` replaces, so without an explicit clear there is no
    spelling for "there is nothing here that can prove this".

    NOT PAST SIGN-OFF. A done or cancelled phase - and one whose verdict is
    recorded while its branch has yet to merge - has a sign-off that was given
    against the gate it had; moving the gate afterwards would rewrite what that
    sign-off attested. A phase with no verdict recorded may still be corrected -
    that is the case this verb exists for.
    """
    try:
        raw_index = _mio.read_json(mpath)
        assembled = _mio.load_manifest(mpath)
    except Exception as exc:
        out("[audit-task] cannot read/assemble manifest: %s" % exc)
        return E_USAGE
    vm = _validator()
    pre_findings, _w = vm.validate(assembled)
    if pre_findings:
        out("[audit-task] the manifest is already invalid -- nothing written; "
            "fix these first:")
        for line in pre_findings:
            out("FINDING: " + line)
        return E_INVALID

    kind, node, _phase = _find_target(assembled, pid)
    if kind != "phase":
        out("[audit-task] retarget takes a PHASE id; %r is %s"
            % (pid, "not in this manifest" if kind is None else "a " + kind))
        return E_USAGE
    status = _mio.effective_phase_status(node)
    if status in _mio.TERMINAL or _mio.signoff_recorded(node):
        out("[audit-task] %s is %s -- its sign-off was given against the gate it "
            "had, and moving that afterwards would rewrite what the sign-off "
            "attested" % (pid, status if status in _mio.TERMINAL else "signed off"))
        return E_USAGE

    # A TITLE IS NOT A LABEL HERE, and that is why the rename has a guard
    # rather than being a free field. `_branch.slugify`'s own docstring is
    # "phase.title -> the `{slug}` segment", composed into
    # "<prefix>/{phase}-{slug}" - so before a phase enters, its title decides
    # which branch will be created, and renaming it is exactly right.
    #
    # AFTER IT ENTERS, THE READERS DISAGREE, and that is measured rather than
    # feared: `close-phase.py` and `manage-worktrees.py` both prefer the recorded
    # `phase.branch`, while `resolve-branch.py` composes from the title
    # unconditionally and never looks at it. Rename a phase that is already on a
    # branch and two of the three answer with the branch it is on while the third
    # answers with a name nothing created. Refusing there is the honest reading
    # until those three agree; the title stays correctable for every phase that
    # has not entered, which is when a widened scope is usually noticed.
    if args.rename and node.get("branch"):
        out("[audit-task] %s is already on branch %r -- renaming it now would "
            "leave `resolve-branch.py` composing a name from the new title while "
            "`close-phase.py` and `manage-worktrees.py` keep using the recorded "
            "one, so the phase would have two names and no reader agreeing on "
            "which. Rename before phase entry, or leave the title as the record "
            "of what this branch was cut for." % (pid, node.get("branch")))
        return E_USAGE

    # THE SAME REASON `--rename` IS REFUSED THERE: a phase already on a branch
    # has its fork point recorded in `baseRef`, taken off the parent this field
    # named at `start` time. Moving `parentBranch` afterwards would leave the
    # branch forked from one parent and the record naming another, which is a
    # disagreement rather than a correction -- the record is only correctable
    # before the fork it describes has happened.
    if args.parent_branch and node.get("branch"):
        out("[audit-task] %s is already on branch %r -- its parentBranch is "
            "where that branch forked from, and changing it now would leave "
            "the branch and the record disagreeing about where %s came from. "
            "Retarget before phase entry, or leave parentBranch as the record "
            "of what this branch was cut for." % (pid, node.get("branch"),
                                                  node.get("branch")))
        return E_USAGE
    if args.parent_branch:
        refusal = _parent_branch_refusal(project, config, args.parent_branch)
        if refusal:
            out(refusal)
            return E_USAGE

    contradiction = _retarget_gate_contradiction(args)
    if contradiction:
        out(contradiction)
        return E_USAGE
    if not (args.gate or args.gate_clear or args.gate_set is not None
            or args.gate_drop or args.area is not None
            or args.outcome or args.description or args.rename
            or args.parent_branch):
        out("[audit-task] retarget needs one of --gate / --gate-clear / "
            "--gate-set / --gate-drop / --area / --outcome / --description / "
            "--rename / --parent-branch -- a call that changes nothing is a "
            "lock taken for no reason")
        return E_USAGE

    changes = []

    def _moved(field, was, now):
        if was != now:
            changes.append({"id": pid, "field": field, "from": was, "to": now})

    if args.gate or args.gate_clear or args.gate_set is not None or args.gate_drop:
        was = list(node.get("testGate") or [])
        now, refusal = _retarget_gate_now(args, was)
        if refusal:
            out(refusal)
            return E_USAGE
        # The plan's own path is the one entry shape refused here; a phase's
        # `testGate` was never held to the suite-shape rule a task's gate is.
        refusal = _gate_write_refusal(
            list(args.gate or []) + list(args.gate_set or []), assembled,
            project, "testGate", shape=False)
        if refusal:
            out(refusal)
            return E_USAGE
        _moved("testGate", was, now)
        node["testGate"] = now
    if args.area is not None:
        was = node.get("area")
        # SPLIT FIRST, then resolve. `--area` is a CSV flag and
        # `areas_of` takes a phase FIELD - handed the raw flag it reads
        # "api,api,web" as one tag and stores it as one, which is a tag no
        # registry has. `add-phase` splits with `_split_csv` for the same
        # reason; `areas_of` still runs, because trimming and deduping are
        # its job and a second copy of that here is how two surfaces come
        # to disagree about whether ["api","api"] is one area or two.
        tags = _areas.areas_of(_split_csv(args.area))
        if not tags:
            # Absent, never `null`: the conventions default `area` to absent, and
            # `null` would make an untagged phase claim to have considered it.
            # `_PHASE_TEMPLATE_KEYS`' own note, at the second write site.
            if "area" in node:
                _moved("area", was, None)
                node.pop("area", None)
        else:
            now = tags[0] if len(tags) == 1 else tags
            _moved("area", was, now)
            node["area"] = now
    if args.rename:
        # `--rename` and not `--title`: the positional slot named `title` is the
        # PHASE ID for this verb (`cmd_retarget` reads `args.title` for it), so
        # a `--title` flag would shadow the id in the parser and read as the one
        # thing it is not. `--rename` is also the word an operator looking for
        # this reaches for first.
        _moved("title", node.get("title") or "", args.rename)
        node["title"] = args.rename
    if args.parent_branch:
        _moved("parentBranch", node.get("parentBranch"), args.parent_branch)
        node["parentBranch"] = args.parent_branch
    if args.outcome:
        _moved("desiredOutcome", node.get("desiredOutcome") or "", args.outcome)
        node["desiredOutcome"] = args.outcome
    if args.description:
        _moved("description", node.get("description") or "", args.description)
        node["description"] = args.description
    if not changes:
        return _unchanged(args, out, pid)

    snap = _snapshot(_write_paths(project, mpath, raw_index, pid))
    try:
        written = _write_add(project, mpath, raw_index, assembled, pid, False)
    except Exception as exc:
        _restore(snap)
        out("[audit-task] write failed -- manifest restored: %s" % exc)
        return E_INVALID
    written_manifest = {}
    try:
        written_manifest = _mio.load_manifest(mpath)
        findings, warnings = vm.validate(written_manifest)
    except Exception as exc:
        findings, warnings = ["cannot re-read the written manifest: %s" % exc], []
    if findings:
        _restore(snap)
        out("[audit-task] REFUSED: the retarget would leave the manifest invalid "
            "-- every written file rolled back, nothing kept:")
        for line in findings:
            out("FINDING: " + line)
        return E_INVALID

    jres = _journal_retarget(project, config, mpath, pid, changes)
    index_note = _index_dirty_note(written, mpath, project, pid)
    git_root = os.path.abspath(os.path.join(project,
                                            (config or {}).get("gitRoot") or "."))
    branch_note = _phase_branch_note(git_root, node, cwd=git_root)
    if args.as_json:
        result = {"ok": True, "id": pid, "changes": changes,
                  "written": written,
                  "warnings": _wg.collapse_machine(warnings, written_manifest)}
        result.update(jres)
        result.update(stdin_notes_key(args))
        result.update(project_basis_key(args))
        result.update(_index_dirty_key(index_note))
        result.update(_phase_branch_key(branch_note))
        out(json.dumps(result, indent=2, sort_keys=True))
        return 0
    out("[audit-task] %s retargeted" % (pid,))
    for row in changes:
        out("  %s: %s -> %s" % (row["field"], json.dumps(row["from"]),
                                json.dumps(row["to"])))
    if node.get("testGate") == [] and any(r["field"] == "testGate"
                                          for r in changes):
        # The empty gate is a designed state and the reader is told what it means
        # rather than left to read silence as breakage - `_phase_gate`'s rule.
        out("  the gate is now EMPTY: sign-off for this phase is review alone, "
            "which is the designed answer when nothing here can prove it done")
    for line in _wg.collapse(warnings, written_manifest):
        out("WARNING: " + line)
    if not jres.get("journaled"):
        out("  note: not journaled (%s)" % (jres.get("journaledReason")
                                             or jres.get("journaledWhy"),))
    if index_note:
        out(index_note)
    if branch_note:
        out(branch_note)
    return 0


def cmd_retarget(args, out):
    project = _resolve_project(args)
    if not os.path.isdir(project):
        out("[audit-task] not a directory: %s" % project)
        return E_USAGE
    pid = (args.title or "").strip()          # positional: the phase id
    if not pid:
        out("[audit-task] retarget needs a phase id")
        return E_USAGE
    return _under_lock(args, project, out,
                       lambda config, mpath: _locked_retarget(
                           args, project, config, mpath, pid, out))


def _empty_marker_refusal(description):
    """The refusal sentence for a description whose Acceptance marker reads no
    item, or None. It starts at the verb `has`, so a door can put its own
    subject in front of it.

    ASKED AT THE WRITE AND NOT IN THE READER. `_clause_coverage.task_clauses`
    reads a marker with no item as the author's choice and derives no clause at
    all, which is the meaning a plan written directly (the drive suites' fixtures)
    already carries; so the task that `add` writes owes nothing beyond its
    `tests.add` by typing the marker alone. The reader stays as it is and the
    door that mints a task refuses the text instead."""
    if not isinstance(description, str):
        return None
    reading = _clause_coverage.acceptance_reading(description, wide=False)
    if not reading["markers"] or reading["items"]:
        return None
    return ("has an Acceptance marker with no item after it, which derives no "
            "clause and leaves the task owing nothing - list the items "
            "(`Acceptance: (1) ... (2) ...`) or drop the marker")


def _pointer_refused(verb, description, out):
    """True after printing the refusal when `description` only points at ids
    (`_clause_coverage.pointer_refusal`). Asked of the text being WRITTEN, before
    the lock and before any read of the plan, so a refused write has touched
    nothing; a task already in a plan is never read through this."""
    pointing = (_clause_coverage.pointer_refusal(description)
                or (_empty_marker_refusal(description)
                    if verb == "add" else None))
    if pointing:
        out("[audit-task] `%s` refused: --description %s. Nothing written."
            % (verb, pointing))
    return bool(pointing)


def cmd_scope(args, out):
    project = _resolve_project(args)
    if not os.path.isdir(project):
        out("[audit-task] not a directory: %s" % project)
        return E_USAGE
    if args.phase:
        refusal = _phase_scope_refusal(args)
        if refusal:
            out(refusal)
            return E_USAGE
        return _under_lock(args, project, out,
                           lambda config, mpath: _locked_phase_scope(
                               args, project, config, mpath, out))
    tid = (args.title or "").strip()          # positional: the id to scope
    if not tid:
        out("[audit-task] scope needs a task id")
        return E_USAGE
    if _pointer_refused("scope", args.description, out):
        return E_USAGE
    return _under_lock(args, project, out,
                       lambda config, mpath: _locked_scope(
                           args, project, config, mpath, tid, out))


# --- one declaration for a whole phase -----------------------------------------
# `scope <id>` answers one task, so a phase whose tasks each owe different
# readers took one call per task and a start refused after each. `scope --phase`
# is that call made once: under one lock and in one write, each selected task
# takes the part of the paths that lies in ITS OWN owed set - the readers
# `_unanswered_readers` finds, closed over the chain a declaration reaches - and
# nothing else. A path no selected task owes is refused with the plan untouched,
# so a phase-wide call can never widen a task by a path it was not asked about.
_PHASE_SCOPE_OTHER_FLAGS = ("tests_mode", "tests_add", "gate", "gate_add",
                            "gate_clear", "gate_set", "gate_drop", "description",
                            "risk", "blocked_by", "depends_on", "introduces")


def _phase_scope_command(phase_id, entries):
    """The one command that answers every reader in `entries` across a phase."""
    return ("/audit:task scope --phase %s --files +%s --tasks all"
            % (phase_id, ",".join(entries)))


def _phase_scope_refusal(args):
    """Why `scope --phase` cannot take this call as given, or None: it answers
    readers (`--files +...`, `--waive`) and nothing else, for the tasks `--tasks`
    names."""
    if (args.title or "").strip():
        return ("[audit-task] scope --phase takes no task id (%r) - the tasks are "
                "named by --tasks all|id,id. Nothing written." % (args.title,))
    other = [flag for flag in _PHASE_SCOPE_OTHER_FLAGS
             if getattr(args, flag, None) not in (None, [], "", False)]
    if other:
        return ("[audit-task] scope --phase answers readers only (--files +... "
                "and --waive); %s is a per-task change - scope each task on its "
                "own. Nothing written."
                % (", ".join("--" + flag.replace("_", "-") for flag in other),))
    if not (args.files or args.waive):
        return ("[audit-task] scope --phase needs --files +<paths> and/or "
                "--waive \"<path>: <why>\" - a call that changes nothing is a "
                "lock taken for no reason. Nothing written.")
    if not (args.tasks or "").strip():
        return ("[audit-task] scope --phase needs --tasks all|<id>,<id> - which "
                "of the phase's tasks take the declaration. Nothing written.")
    return None


def _phase_scope_targets(phase, raw):
    """`(apply, skipped, refusal)`: the selected tasks that take a declaration,
    and `[(id, status)]` for the selected ones that do not - running or terminal,
    which `start` never asks the reader question of."""
    tasks = [t for t in (phase.get("tasks") or []) if isinstance(t, dict)]
    wanted = _split_csv(raw)
    if wanted != ["all"]:
        known = [t.get("id") for t in tasks]
        unknown = [w for w in wanted if w not in known]
        if unknown or "all" in wanted:
            return [], [], (
                "[audit-task] --tasks takes `all` or ids of %s's tasks, and %s. "
                "Nothing written." % (phase.get("id"), "%s %s not in it" % (
                    ", ".join(unknown), "is" if len(unknown) == 1 else "are")
                    if unknown else "`all` cannot be listed beside ids"))
        tasks = [t for t in tasks if t.get("id") in wanted]
    apply = [t for t in tasks if _start_asks_readers(t)]
    skipped = [(t.get("id"), t.get("status")) for t in tasks
               if not _start_asks_readers(t)]
    return apply, skipped, None


def _owed_part(items, owed_entries):
    """The `items` (paths) that lie in a task's owed set: each is an owed entry
    or a path under one, by `_touts.covers`'s one reading - never a directory
    ABOVE an owed entry, which would declare more than the task is owed."""
    return [item for item in items
            if any(_touts.covers(entry, _vocab._strip_line_suffix(item))
                   for entry in owed_entries)]


def _locked_phase_scope(args, project, config, mpath, out):
    """`scope --phase`, under the lock the caller holds. See the section comment
    above: every refusal is reached before the first write, and one write,
    validated once and rolled back whole on a finding, carries every task."""
    try:
        raw_index = _mio.read_json(mpath)
        assembled = _mio.load_manifest(mpath)
    except Exception as exc:
        out("[audit-task] cannot read/assemble manifest: %s" % exc)
        return E_USAGE
    vm = _validator()
    pre_findings, _w = vm.validate(assembled)
    if pre_findings:
        out("[audit-task] the manifest is already invalid -- nothing written; "
            "fix these first:")
        for line in pre_findings:
            out("FINDING: " + line)
        return E_INVALID
    phases = [p for p in (assembled.get("phases") or []) if isinstance(p, dict)]
    phase = next((p for p in phases if p.get("id") == args.phase), None)
    if phase is None:
        out("[audit-task] no phase %s in the manifest; phases: %s. Nothing "
            "written." % (args.phase, ", ".join(_phase_label(p) for p in phases)
                          or "(none)"))
        return E_USAGE
    phase_id = phase.get("id")
    targets, skipped, refusal = _phase_scope_targets(phase, args.tasks)
    if refusal:
        out(refusal)
        return E_USAGE
    mode, files, refusal = _files_delta(args.files)
    if not refusal and args.files and mode != "add":
        refusal = ("[audit-task] scope --phase adds readers to the lists the "
                   "tasks hold - pass --files +<paths>, never a list that would "
                   "replace or shrink them. Nothing written.")
    refusal = refusal or _files_refusal(files, project)
    if refusal:
        out(refusal)
        return E_USAGE
    waivers, refusal = _waivers_of(args.waive)
    if refusal:
        out(refusal)
        return E_USAGE
    records = _record_rels(assembled, phase, mpath, project)
    hit = [f for f in files if _invariants.is_record_path(f, records)]
    if hit:
        out("[audit-task] --files may not take %s: a record, not a task's own "
            "work. Nothing written." % (", ".join(repr(h) for h in hit),))
        return E_USAGE

    # THE CLOSED OWED SET OF EACH TASK, off the plan as it stands.
    owed = {}
    unread = []
    for task in targets:
        unanswered, unsearched = _unanswered_readers(project, config, mpath, task)
        owed[task.get("id")] = [row["entry"] for row in unanswered]
        unread += [(task.get("id"), row) for row in unsearched]
    every = [e for entries in owed.values() for e in entries]
    outside = (["--files +%s" % (p,) for p in files
                if not _owed_part([p], every)]
               + ["--waive %s" % (path,) for path, _why in waivers
                  if not _owed_part([path], every)])
    if outside:
        out("[audit-task] REFUSED: %s lie%s in no selected task's owed set - %s. "
            "Nothing written; a path no task is owed is not declared for any of "
            "them. Owed now: %s."
            % (", ".join(outside), "s" if len(outside) == 1 else "",
               "a path already declared or waived is no longer owed, and a "
               "directory above a reader is never taken for it",
               "; ".join("%s: %s" % (t, ", ".join(e))
                         for t, e in sorted(owed.items()) if e) or "nothing"))
        return E_USAGE

    stamp = _utc_stamp.utc_stamp()
    fidx = assembled.setdefault("fileIndex", {})
    results, moved_rows = [], False
    for task in targets:
        tid = task.get("id")
        part = _owed_part(files, owed[tid])
        mine = [(path, why) for path, why in waivers
                if _owed_part([path], owed[tid])]
        was_files = list(task.get("files") or [])
        prior_tests = task.get("tests") if isinstance(task.get("tests"), dict) \
            else {}
        changes = []
        if part:
            now_files = _union_paths(was_files, part)
            answered = _answered_readers(project, config, mpath,
                                         dict(task, files=now_files), was_files)
            if now_files != was_files:
                changes.append({"id": tid, "field": "files",
                                "from": was_files, "to": now_files})
                task["files"] = now_files
                for fpath in now_files:
                    if fpath in was_files:
                        continue
                    entry = fidx.setdefault(_vocab._strip_line_suffix(fpath), [])
                    if tid not in entry:
                        entry.append(tid)
                        moved_rows = True
            if changes and _gate_follows_scope(task, prior_tests):
                tests = dict(prior_tests)
                changes.extend(_rederive_gate(tid, task, tests, phase, assembled,
                                              project))
                task["tests"] = tests
                gate_refusal = _gate_runs_refusal(tests.get("gate"), assembled,
                                                  project, "tests.gate")
                if gate_refusal:
                    out(gate_refusal)
                    return E_USAGE
        else:
            answered = []
        was_waived = _waived_paths(task)
        fresh = [(path, why) for path, why in mine if path not in was_waived]
        if fresh:
            task["notes"] = list(task.get("notes") or []) + [
                {"at": stamp, "text": why, "waives": path} for path, why in fresh]
            changes.append({"id": tid, "field": "waivers", "from": was_waived,
                            "to": was_waived + [path for path, _w in fresh]})
        notes = _reader_notes(answered, stamp, _reader_paths(task))
        if notes:
            was_held = _note_paths(task, "reader")
            task["notes"] = list(task.get("notes") or []) + notes
            changes.append({"id": tid, "field": "readers", "from": was_held,
                            "to": was_held + [n["reader"] for n in notes]})
        results.append((task, changes))
    changed = [(t, c) for t, c in results if c]
    if not changed:
        return _unchanged(args, out, phase_id)

    snap = _snapshot(_write_paths(project, mpath, raw_index, phase_id))
    try:
        written = _write_add(project, mpath, raw_index, assembled, phase_id,
                             moved_rows)
    except Exception as exc:
        _restore(snap)
        out("[audit-task] write failed -- manifest restored: %s" % exc)
        return E_INVALID
    try:
        findings, warnings = vm.validate(_mio.load_manifest(mpath))
    except Exception as exc:
        findings, warnings = ["cannot re-read the written manifest: %s" % exc], []
    if findings:
        _restore(snap)
        out("[audit-task] REFUSED: the scope would leave the manifest invalid "
            "-- every written file rolled back, nothing kept:")
        for line in findings:
            out("FINDING: " + line)
        return E_INVALID
    journaled = []
    for task, changes in changed:
        if _started(task) and _grown_rows(changes):
            res = _journal_scope(project, config, mpath, task.get("id"),
                                 phase_id, changes, task)
        else:
            res = _journal_row(
                project, config, mpath, "task.scope",
                "%s scoped in %s: %s" % (task.get("id"), phase_id,
                                         _fields_of(changes)),
                _scope_details(task.get("id"), phase_id, changes,
                               _mio.recorded_attempt(task)))
        journaled.append(bool(res.get("journaled")))
    unchanged = [t.get("id") for t, c in results if not c]
    if args.as_json:
        result = {"ok": True, "phase": phase_id, "written": written,
                  "tasks": [{"id": t.get("id"), "changes": c}
                            for t, c in changed],
                  "unchanged": unchanged,
                  "skipped": [{"id": i, "status": s} for i, s in skipped],
                  "journaled": all(journaled),
                  "readersUnsearched": [dict(row, id=i) for i, row in unread],
                  "warnings": list(warnings)}
        result.update(project_basis_key(args))
        out(json.dumps(result, indent=2, sort_keys=True))
        return 0
    out("[audit-task] scope --phase %s: %d task%s scoped in one write"
        % (phase_id, len(changed), "" if len(changed) == 1 else "s"))
    for task, changes in changed:
        out("  %s: %s" % (task.get("id"), _fields_of(changes)))
        for row in changes:
            out("    %s: %s -> %s" % (row["field"], json.dumps(row["from"]),
                                      json.dumps(row["to"])))
    if unchanged:
        out("  owed nothing from this call: %s" % (", ".join(unchanged),))
    if skipped:
        out("  skipped (running or finished - not asked the reader question): %s"
            % ", ".join("%s (%s)" % pair for pair in skipped))
    for tid, row in unread:
        out("  %s: %s - its readers could not be searched: %s"
            % (tid, row["path"], row["error"]))
    if not all(journaled):
        out("  note: not every row was journaled")
    for line in warnings:
        out("WARNING: " + line)
    return 0


def cmd_start(args, out):
    project = _resolve_project(args)
    if not os.path.isdir(project):
        out("[audit-task] not a directory: %s" % project)
        return E_USAGE
    tid = (args.title or "").strip()          # positional: the id to start
    if not tid:
        out("[audit-task] start needs a task id")
        return E_USAGE
    refusal = _start_flags_refusal(args)
    if refusal:
        out(refusal)
        return E_USAGE
    return _under_lock(args, project, out,
                       lambda config, mpath: _locked_start(
                           args, project, config, mpath, tid, out))


def _start_flags_refusal(args):
    """Why this combination of `start` flags cannot start anything, or None.

    `--force` and `--reason` are one exception spelled in two flags. A force
    with no reason writes a `task.start` row nobody can judge afterwards, and a
    reason with no force explains an exception that was not taken - the parser
    accepts each alone because `start` reads both, so the door refuses.
    """
    reason = (args.reason or "").strip()
    if args.force and not reason:
        return ("[audit-task] start --force needs --reason \"<why this task "
                "starts past what it waits on, or past another session's "
                "claim>\" -- the task.start row records "
                "the exception, and one with no reason cannot be judged later")
    if reason and not args.force:
        return ("[audit-task] start --reason explains an exception, and only "
                "--force takes one -- pass both, or neither for an ordinary start")
    return None


def _refuse_on_stderr(args, out, text):
    """Say a refusal the way a caller reading the exit code and stderr finds it:
    `REFUSED: <reason>` on stderr.

    UNDER `--json` IT STAYS ON `out`, because `main` buffers that stream and turns
    a refusal printed there into the one `{ok: false, refused}` object a JSON
    caller parses; a line on stderr would reach that caller as an empty `refused`.
    """
    if getattr(args, "as_json", False):
        out(text)
        return
    body = text[len("[audit-task] "):] if text.startswith("[audit-task] ") else text
    if not body.startswith("REFUSED"):
        body = "REFUSED: " + body
    sys.stderr.write(body + "\n")


def _technical_is_manifest(args):
    """Is the `--technical` value a file the verb would read as the manifest?

    `done <id> --technical docs/audit/audit-plan.json` is the shape of a caller
    who meant the path as the positional manifest and let the flag take it:
    argparse hands the path to the flag, the positional stays empty, and the path
    is recorded as the close's account. A value that IS the manifest, or names an
    existing `.json` file, is not an account of anything, so it is refused by name
    whatever characters the path holds - a space in a directory name does not turn
    a path into prose, which is why the two path readings run before anything else
    is asked of the value. Text that merely mentions a file names no existing path
    as a whole, so it stays legal.
    """
    value = (args.technical or "").strip()
    if not value or value == "-":
        return False
    if args.manifest and os.path.abspath(args.manifest) == os.path.abspath(value):
        return True
    if not value.lower().endswith(".json"):
        return False
    roots = [os.getcwd()] + ([args.project_dir] if args.project_dir else [])
    return any(os.path.isfile(os.path.join(root, value)) for root in roots)


def _bare_technical(argv):
    """Does `--technical` end the call, or sit directly before another flag?

    Argparse refuses that with its usage block, which names no flag-level reason
    and carries no REFUSED line, so the door asks first. A lone `-` is a value
    (stdin), and only a `--long` flag counts as the next flag.
    """
    for i, arg in enumerate(argv):
        if arg == "--technical" and (i + 1 == len(argv)
                                     or argv[i + 1].startswith("--")):
            return True
    return False


def cmd_done(args, out):
    project = _resolve_project(args)
    if not os.path.isdir(project):
        _refuse_on_stderr(args, out, "[audit-task] not a directory: %s" % project)
        return E_USAGE
    tid = (args.title or "").strip()          # positional: the id to close
    if not tid:
        _refuse_on_stderr(args, out, "[audit-task] done needs a task id")
        return E_USAGE
    refusal = _done_flags_refusal(args) or _stage_values(args)[1]
    if refusal:
        _refuse_on_stderr(args, out, refusal)
        return E_USAGE
    return _under_lock(args, project, out,
                       lambda config, mpath: _locked_done(
                           args, project, config, mpath, tid, out))


def _done_flags_refusal(args):
    """Why this combination of `done` flags cannot close anything, or None.

    TWO CLOSES, AND EACH FLAG BELONGS TO ONE. `--commit` is the close whose work
    landed; `--no-change --reason` is the close whose answer was that nothing
    needed to change. Both at once is two claims about one task, and a
    `--reason` without `--no-change` is a why with no close it explains - the
    parser accepts it because `done` reads the flag, so the door is what refuses.

    `--intent-basis` IS THE BASIS OF AN ANSWER, so it needs one beside it, and
    `not-asked` needs one: it is the one answer no reviewer gave, and a skip
    with no reason on the record reads exactly like a reviewer call that died.
    """
    commit = (args.commit or "").strip()
    reason = (args.reason or "").strip()
    if args.no_change and commit:
        return ("[audit-task] done takes --commit OR --no-change, not both -- "
                "the first records the commit the work landed in, the second "
                "that nothing needed to change, and one close cannot be both")
    if args.no_change and not reason:
        return ("[audit-task] done --no-change needs --reason \"<why nothing "
                "needed to change>\" -- a close with no commit and no reason is "
                "the state /audit:doctor reports, with nothing to tell it apart")
    if not args.no_change and args.reason is not None:
        return ("[audit-task] done reads --reason only beside --no-change, where "
                "it is why nothing needed to change; a close with a commit "
                "records its account in --descriptive/--technical")
    if not args.no_change and not commit:
        # The whole point of the verb, and `cmd_cancel`'s `--reason` one door
        # down is the shape: a close with no commit is the state /audit:doctor
        # already reports, and it cannot be corrected afterwards because `done`
        # is terminal here.
        return ("[audit-task] done needs --commit <sha> -- the SHA is what fixes "
                "this close to work git can still be asked about, and a done task "
                "carrying none is what /audit:doctor reports. Commit first, then "
                "pass `git rev-parse HEAD`. A task whose answer was that nothing "
                "needed to change closes with --no-change --reason instead.")
    if args.override_verdict is not None and not args.override_verdict.strip():
        return ("[audit-task] --override-verdict needs the reason - it is what "
                "the journal records for a close over a gate verdict that "
                "refuses it")
    if args.intent_basis is not None and args.intent is None:
        return ("[audit-task] --intent-basis is the basis of an --intent answer, "
                "and none was passed -- pass --intent %s beside it"
                % ("|".join(INTENT_ANSWERS),))
    if args.intent == "not-asked" and not (args.intent_basis or "").strip():
        return ("[audit-task] --intent not-asked needs --intent-basis \"<why the "
                "question was not put>\" -- it is the one answer no reviewer "
                "gave, and without its reason it reads exactly like a reviewer "
                "call that never came back")
    typed = [flag for flag, value in (("--descriptive", args.descriptive),
                                      ("--technical", args.technical),
                                      ("--verified-by", args.verified_by))
             if value is not None]
    if args.from_return and typed:
        return ("[audit-task] --from-return takes the outcome and verifiedBy off "
                "the executor's filed return, so %s beside it would be a second "
                "account of one close -- pass one or the other" % (", ".join(typed),))
    return None


def cmd_cancel(args, out):
    project = _resolve_project(args)
    if not os.path.isdir(project):
        out("[audit-task] not a directory: %s" % project)
        return E_USAGE
    tid = (args.title or "").strip()          # positional: the id to cancel
    if not tid:
        out("[audit-task] cancel needs a task or phase id")
        return E_USAGE
    reason = (args.reason or "").strip()
    if not reason:
        # The whole point of the verb. A status flipped with no why is the
        # hand-edit this replaces, one layer up.
        out("[audit-task] cancel needs --reason \"<why>\" -- cancelling without "
            "a recorded reason is the hand-edit this verb exists to replace")
        return E_USAGE
    return _under_lock(args, project, out,
                       lambda config, mpath: _locked_cancel(
                           args, project, config, mpath, tid, reason, out))


def cmd_add(args, out):
    if args.from_file is not None:
        return _cmd_batch_add(args, out)
    project = _resolve_project(args)
    if not os.path.isdir(project):
        out("[audit-task] not a directory: %s" % project)
        return E_USAGE
    title = (args.title or "").strip()
    if not title:
        out("[audit-task] add needs a non-empty title")
        return E_USAGE
    if _pointer_refused("add", args.description, out):
        return E_USAGE
    return _under_lock(args, project, out,
                       lambda config, mpath: _locked_add(
                           args, project, config, mpath, title, out))


# --- signoff: the record a phase's `done` is derived from --------------------------
# A PHASE'S STATUS IS DERIVED (`_manifest_io.effective_phase_status`), so what
# sign-off writes is the record the derivation reads - the review's verdict, its
# outcome, and the summary sign-off owes the reader - and then the status that record
# now derives, stored for the readers that do not derive. It was a hand edit of
# `status: done`, made on the phase branch before `close-phase` merged it - so a
# phase worked on its parent branch had nothing to hand `close-phase` and stayed
# in_progress for ever. With a branch the phase reads done once it merges, and
# `close-phase.py` stores it then; without one, now, and this verb stores it. The
# verb refuses what sign-off must not do: sign an open phase, re-sign a signed one,
# or sign one already closed.
def cmd_signoff(args, out):
    project = _resolve_project(args)
    pid = (args.title or "").strip()
    if not pid:
        out("[audit-task] signoff needs a phase id")
        return E_USAGE
    ids = signoff_ids(pid)
    # EVERY GROUP-ONLY FLAG ROUTES TO THE GROUP DOOR, which refuses it without
    # --branch: on the single path they were read by nothing, so a `--bind` or an
    # `--accept` beside a verdict signed off and recorded nothing of either.
    if len(ids) > 1 or args.branch or args.plan or args.bind or args.accept \
            or (args.reason or "").strip():
        return _group_door(args, project, ids, out)
    if not args.verdict:
        out("[audit-task] signoff needs --verdict %s: which verdict the review reached "
            "is the reviewer's call" % ("|".join(_mio.SIGNOFF_VERDICTS),))
        return E_USAGE
    summary = (args.summary or "").strip()
    if not summary:
        out("[audit-task] signoff needs --summary \"<what the phase did, and how it met "
            "its outcome>\" -- sign-off owes the reader that paragraph")
        return E_USAGE
    return _under_lock(args, project, out,
                       lambda config, mpath: _locked_signoff(
                           args, project, config, mpath, pid, summary, out))


def _signoff_refusal(phase, pid):
    """Why `phase` cannot be signed off now, or None."""
    if phase.get("status") in _mio.TERMINAL:
        return ("phase %s is already %s -- a closed phase is not signed off again"
                % (pid, phase.get("status")))
    if _mio.signoff_recorded(phase):
        return ("phase %s is already signed off (review.status %s) -- the verdict on "
                "record is not re-decided by this verb" % (pid, phase["review"]["status"]))
    tasks = [t for t in (phase.get("tasks") or []) if isinstance(t, dict)]
    if not tasks:
        return "phase %s has no task, so there is no finished work to sign off" % (pid,)
    still = [t.get("id") for t in tasks if t.get("status") not in _mio.TERMINAL]
    if still:
        return ("phase %s still has open work: %s -- sign-off runs once every task is "
                "done or cancelled" % (pid, ", ".join("%s" % (s,) for s in still)))
    return None


# A `passed` VERDICT STANDS ON A GATE RUN OR SAYS WHY THERE IS NONE. The procedure
# runs the gate before the record, and nothing held it: a verdict could be written
# with no run behind it. Whether a recorded run binds the work is
# `_verdict_binding.binding`'s answer - the SAME rule a task commit is bound by, so
# a repeated verdict, the recorder's own writes and a gate changed after the run
# are graded here exactly as they are there. The union of a phase's files is
# that module's too, because `close-phase.py` asks the same phase the same
# question at the merge.
phase_files = _vb.phase_files


def phase_binding(project, mpath, manifest, phase, files, record):
    """`_verdict_binding.phase_binding` in sign-off's words."""
    pid = str(phase.get("id"))
    return _vb.phase_binding(
        project, mpath, manifest, phase, files, record,
        "phase %s declares no gate, so its sign-off rests on review alone" % (pid,))


def deferred_refusal(manifest, members, carrier, reason, row, verdict="passed",
                     summary=""):
    """The sentence a sign-off of `members` is refused with over the suites
    their tasks' runs deferred to the phase gate, or None - the guarantee a
    task gate's deferral rests on, asked where the truth is known
    (`_affected_tests.deferred_signoff_refusal`). `row` is the run of
    `carrier` the sign-off's binding stands on, the one grading every member:
    its steps are what ran, and the steps its record cut are counted. None is
    no run - a `reason` (`--no-evidence-reason`), which must then name each,
    or a gate of no entry. A `skipped` verdict stands on no run, so its
    `summary` and `reason` together must name each."""
    steps = None if not isinstance(row, dict) else [
        (s.get("name"), s.get("command")) for s in row.get("steps") or []
        if isinstance(s, dict)]
    dropped = row.get("stepsDropped") if isinstance(row, dict) else 0
    said_in, text = "--no-evidence-reason", reason
    if verdict == "skipped":
        said_in = "a skipped verdict's --summary or --no-evidence-reason"
        text, steps = " ".join(t for t in (summary, reason) if t), None
    return _affected.deferred_signoff_refusal(
        _affected.deferred_owed(members), manifest.get("meta"), carrier,
        text, steps, dropped=dropped if isinstance(dropped, int) else 0,
        said_in=said_in)


# --- the per-task answers a phase review carries -----------------------------------
# Under `review.perTask: phase` the three answers each task owes are the phase
# review's, whether or not the task had a per-task review of its own, so sign-off is
# where they reach its record: read off every phase return filed for the
# phase, counted only where an entry names the commit its task records NOW, and
# written onto `intentCheck` with that commit. Then the one property is asked of the
# plan about to be written (`_fr.landing_refusals`), under either verdict - so a
# `skipped` cannot sign off a phase over a task owed its answers.
_CARRIED = ("answer", "redFirst", "redFirstBasis", "inheritedTests",
            "inheritedTestsBasis")


def _human_settlement(proj, mpath, phase, filed, group=False, local=None):
    """`(lines, refusal)` - the sign-off's stop on a reviewer answer only a
    human settles (`_fr.needs_human`), read against the settlement the
    driver's triage records on the phase's sign-off record, under every review
    key. `phase` is the phase as the plan at `mpath` holds it. `lines` names
    what a human settled and in which words; `refusal` names what waits, or
    None. `group` is a member asked by a group sign-off, whose remedy differs.
    `local` is the returns of `filed` this checkout's evidence holds; the
    phase's branch is the one whose tip committed the rest
    (`_tip_only_remedy`).

    WHAT WAITS IS ASKED BEFORE ANY RECORD IS JUDGED: a settlement record
    that cannot be read refuses only a sign-off with an answer still waiting,
    and is named in that refusal; with nothing waiting no settlement is
    needed, so a broken record in any checkout asked does not hold it.

    THE VERB HOLDS IT, NOT ONLY THE DRIVER: sign-off run by hand never meets
    the triage, and a phase signed off here is landed by the next `next`.

    THE REMEDY SAYS WHAT THE DRIVER WILL DO. With no review head on the
    phase's sign-off record (`_fr.review_head`), and only where a review skill
    resolves or a task is owed its answers (`drive-phase.py`'s `review_due`),
    the driver reads a phase return already filed at the current head, and
    dispatches the review only where none is, before any triage; with one, it
    triages that head's return. A member's triage answered `sign-off` signs
    off and lands that member alone.

    A SETTLEMENT BINDS TO THE ANSWER IT SETTLED. This verdict records what it
    read by content (`_fr.read_record`), so the settlement it signs over is
    honoured only for the content it was given for (`_fr.needs_human`'s
    `bound`): another answer filed under the same name is not settled by it,
    and a key a record names with no signature - written before signatures
    were kept - settles nothing here; the refusal says so, and the driver's
    triage, which asks it again, records the signature on accept.

    THE SETTLEMENTS ASKED ARE THE ONES THE LANDING HONOURS: the sign-off
    records of this plan and of the plan copy in the same project in every
    worktree git lists that it does not report prunable
    (`_settlement_checkouts`, through `_fr.settlement_checkouts`, the helper
    `close-phase.py` reads the same set through), so a return the tip
    commits, settled where the branch is checked out, is settled for a
    sign-off run from any checkout. A plan outside the project is one file
    every checkout reads, read once."""
    pid = str(phase.get("id"))
    listing = _worktree_listing(proj)
    records = [_fr.phase_settlement(phase, "of phase %s's sign-off in the plan "
                                           "at %s" % (pid, mpath))]
    for _other, there, held, problem in _plan_copies(
            proj, mpath, pid, _settlement_checkouts(proj, listing)[1:]):
        records.append(_fr.phase_settlement(
            held, "of phase %s's sign-off in the plan copy at %s" % (pid, there))
            if not problem else {"keys": set(), "pairs": set(), "reasons": [],
                                 "problem": problem})
    record = _fr.settlements(records)
    reasons = record["reasons"]
    asked = _fr.needs_human(filed)
    waiting = _fr.needs_human(filed, bound=record["pairs"])
    by_name = _fr.settled_by_name_only(waiting, record)
    if waiting:
        redispatch = ("" if _fr.review_head(phase) else
                      " - the phase's sign-off record holds no review head, so "
                      "where a review "
                      "skill resolves or a task is owed its answers it reads "
                      "the phase return already filed at the current head, or "
                      "dispatches the phase review where none is filed there, "
                      "and the triage follows that return -")
        then = ("answer only `accept` there, never `sign-off`, which signs "
                "off and lands this member alone; then run this group "
                "sign-off again" if group else "sign off again")
        named = ("\n    %s settled by name only in a record written before "
                 "a settlement carried the signature of the answer it settled, "
                 "so nothing says which answer a human saw under that name: "
                 "the triage asks each again, and its accept records the "
                 "signature." % (", ".join("%s %s" % (a["who"], a["what"])
                                           for a in by_name),)
                 if by_name else "")
        listed = ("\n    The worktree list could not be read (%s), so only "
                  "this checkout's settlement record was asked."
                  % (listing["error"],) if listing["error"] else "")
        broken = ("\n    A settlement record that cannot be read is not "
                  "honoured, so a settlement it holds counts for nothing here: "
                  "%s." % ("; ".join(record["problems"]),)
                  if record["problems"] else "")
        return [], (
            "REFUSED: phase %s's filed review holds answer(s) only a human "
            "settles, and these are not settled. Nothing written:\n%s%s%s%s%s"
            "\n    Put each to a human, then run `drive-phase.py next %s`%s and "
            "answer its triage with --answer accept --reason \"<their word on "
            "each>\" - the settlement this verb reads - and %s."
            % (pid, "\n".join("  %s: %s%s" % (
                a["who"], a["what"], " (%s)" % (a["note"],) if a["note"] else "")
                for a in waiting), named, listed, broken,
               _tip_only_remedy(proj, listing, waiting, local,
                                phase.get("branch")),
               pid, redispatch, then))
    if not asked:
        return [], None
    return (["  settled by a human: %s" % (", ".join(
        "%s %s" % (a["who"], a["what"]) for a in asked),),
        "    in their words: %s" % ("; ".join(reasons) or "(none recorded)",)],
            None)


def _spend_signoff(phase):
    """THE VERDICT SPENDS WHAT SIGN-OFF HELD. The phase's sign-off record -
    what the drive held between two `next` calls, the answers a human gave
    there - is taken off with the verdict that answered it, so a sign-off run
    by hand leaves none of it for a later cycle to fold into its summary or
    its round cap. What the landing of the phase's branch still reads
    (`_fr.LANDING_FIELDS`) stays until the landing spends it; a phase with no
    branch has no landing, and keeps nothing."""
    spent = _fr.signoff_spent(phase, _fr.LANDING_FIELDS if phase.get("branch")
                              else ())
    if spent is not None:
        phase[_fr.DRIVE_KEY] = spent


def _worktree_listing(proj):
    """`{"top", "trees", "error"}` - the working tree `proj` stands in, the
    worktrees git lists for it, and why that list could not be read. Where
    git names no working tree for `proj` - no repository, or no git to ask -
    there is no list to read: `top` is None and nothing is said."""
    top = _worktrees.tree_root(proj)["root"]
    if not top:
        return {"top": None, "trees": [], "error": ""}
    listing = _worktrees.list_worktrees(top)
    return {"top": top, "trees": [] if listing["error"] else listing["trees"],
            "error": listing["error"] or ""}


def _settlement_checkouts(proj, listing):
    """The checkouts whose settlement records a sign-off in `proj` honours
    (`_fr.settlement_checkouts`) over `_worktree_listing`'s `listing`; `proj`
    alone where there is no list."""
    if not listing["top"] or listing["error"]:
        return [proj]
    return _fr.settlement_checkouts(listing["top"], proj, listing["trees"])


def _tip_only_remedy(proj, listing, waiting, local, branch):
    """The refusal's line naming where the driver's triage lists the answers
    of `waiting` that the tip of `branch` commits and this checkout's
    evidence (`local`, its filed returns) does not hold, or "".

    THE TRIAGE READS ITS OWN CHECKOUT'S EVIDENCE: the driver lists the
    returns filed on disk where it runs, so an answer only the tip commits is
    listed in the checkout holding the branch, never in this one. Where that
    checkout is this one, the return left this evidence and the triage lists
    it once restored from the tip; where no worktree holds the branch, the
    remedy names the command that checks it out into one."""
    if local is None or not branch:
        return ""
    held = set(_fr.return_signature(e) for e in local)
    tipped = [a for a in waiting if a["sha256"] not in held]
    if not tipped:
        return ""
    names = ", ".join("%s %s" % (a["who"], a["what"]) for a in tipped)
    holder = _branch_holder(proj, listing, branch)
    if holder and os.path.realpath(holder) == os.path.realpath(str(proj)):
        where = ("restore that return from the tip into this checkout's "
                 "evidence first, so the triage here lists it")
    elif holder:
        where = ("run the driver in %s, the worktree holding %s, whose "
                 "triage lists it" % (holder, branch))
    elif listing["error"]:
        where = ("which worktree holds %s is unknown, because git's worktree "
                 "list could not be read (%s) - run the driver in the "
                 "worktree holding it, whose triage lists it"
                 % (branch, listing["error"]))
    elif _branch_prunable(listing, branch):
        where = ("a worktree holding %s is gone from disk but still "
                 "registered, and git refuses to add it again - run `git "
                 "worktree prune`, then `git worktree add <dir> %s` and run "
                 "the driver there, whose triage lists it"
                 % (branch, branch))
    else:
        where = ("no worktree holds %s, so check it out into one first - "
                 "`git worktree add <dir> %s` - and run the driver there, "
                 "whose triage lists it" % (branch, branch))
    return ("\n    %s: the tip of %s commits it and this checkout's evidence "
            "does not hold it, and the driver's triage lists only the "
            "returns in its own checkout's evidence - %s."
            % (names, branch, where))


def _branch_holder(proj, listing, branch):
    """The project directory in the worktree git lists, not prunable, with
    `branch` checked out, or None when none does."""
    for tree in listing["trees"]:
        if not isinstance(tree, dict) or tree.get("prunable") \
                or tree.get("branch") != branch:
            continue
        found = _fr.project_in_tree(listing["top"], proj, tree.get("path"))
        if found:
            return found
    return None


def _branch_prunable(listing, branch):
    """Whether a worktree git lists as prunable has `branch` checked out."""
    return any(isinstance(t, dict) and t.get("prunable")
               and t.get("branch") == branch for t in listing["trees"])


def _returns_read(proj, cfg, mpath, phase):
    """`(filed, read)` - the phase reviews this sign-off reads: `filed`, the
    ones this checkout's plan records and its evidence holds as files, whose
    answers are carried; `read`, those plus every review the phase branch's
    tip commits - in its copy of the plan, or as a file - that differs from
    them, each of which the human stop is asked of and the verdict records
    reading (`_fr.READ_RETURNS_FIELD`). A tip git cannot read adds nothing
    here, and the landing then refuses whatever it holds needing a human,
    unread."""
    pid = str(phase.get("id"))
    evidence = _evidence_io.evidence_dir(proj, cfg)
    filed = _fr.phase_returns(evidence, pid, phase,
                              _filing_rows(proj, cfg, mpath))
    have = set(_fr.return_signature(e) for e in filed)
    for entry in _sharing_records(proj, cfg, mpath, pid, evidence):
        if _fr.return_signature(entry) not in have:
            have.add(_fr.return_signature(entry))
            filed.append(entry)
    tip = []
    if phase.get("branch"):
        tip, _why = _fr.tip_phase_returns(proj, evidence, phase["branch"], pid)
        tip = tip + _tip_phase_records(proj, mpath, phase["branch"], pid)
    seen = set(_fr.return_signature(e) for e in filed)
    fresh = []
    for entry in tip:
        sig = _fr.return_signature(entry)
        if sig not in seen:
            seen.add(sig)
            fresh.append(entry)
    return filed, filed + fresh


def _sharing_records(proj, cfg, mpath, pid, evidence):
    """The phase reviews recorded in the plan copy of every OTHER checkout git
    lists whose evidence directory is this one's - an `evidence.dir` outside
    the repository, which several checkouts share. A review filed there was a
    file in that shared directory, which this sign-off read; it is a record in
    that checkout's plan now, and is read from there. A copy that will not
    parse is listed with its problem, never dropped. None for a plan outside
    the project - one file, which this checkout's read already is
    (`_plan_copies`)."""
    sharing = [other for other in _settlement_checkouts(
        proj, _worktree_listing(proj))[1:]
        if os.path.realpath(_evidence_io.evidence_dir(other, cfg))
        == os.path.realpath(evidence)]
    found = []
    for other, _there, held, problem in _plan_copies(proj, mpath, pid, sharing):
        if problem:
            found.append(("%s/%s/%s" % (_fr.RETURNS_DIRNAME, pid,
                                        os.path.basename(other)), None,
                          "%s, so the reviews it records are unknown" % (problem,)))
        elif held:
            found += _fr.phase_record_returns(held)
    return found


def _plan_copies(proj, mpath, pid, checkouts):
    """`[(checkout, path, phase, problem)]` - phase `pid` as the plan copy at
    `mpath`'s place inside each of `checkouts` records it, None where that
    copy holds no such phase; a copy that will not parse is listed with its
    problem, never read as holding nothing, and a checkout holding no copy is
    left out. None at all for a plan outside the project - one file every
    checkout reads, which this checkout's read already is."""
    rel = _output.posix_rel(os.path.realpath(mpath), os.path.realpath(proj))
    if rel == ".." or rel.startswith("../"):
        return []
    found = []
    for other in checkouts:
        there = os.path.join(other, *rel.split("/"))
        if not os.path.isfile(there):
            continue
        try:
            plan = _mio.load_manifest(there)
        except Exception as exc:                               # noqa: BLE001
            found.append((other, there, None, "the plan copy at %s could not "
                          "be read (%s: %s)" % (there, type(exc).__name__, exc)))
            continue
        held = [p for p in (plan or {}).get("phases") or []
                if isinstance(p, dict) and str(p.get("id")) == pid]
        found.append((other, there, held[0] if held else None, ""))
    return found


def _tip_phase_records(checkout, mpath, branch, pid):
    """The phase reviews the copy of the plan branch `branch`'s tip commits
    records for `pid` (`_fr.phase_record_returns`), `[]` when the plan is not
    in the repository holding `checkout` or the tip holds no copy of it."""
    code, out = _fr._git(checkout, ["rev-parse", "--show-toplevel"])
    if code != 0:
        return []
    top = out.decode("utf-8", "replace").strip()
    rel = _output.posix_rel(os.path.realpath(mpath), os.path.realpath(top))
    if rel == ".." or rel.startswith("../"):
        return []
    plan = _mio.load_manifest_at(top, "refs/heads/%s" % (branch,), rel)
    held = [p for p in (plan or {}).get("phases") or []
            if isinstance(p, dict) and str(p.get("id")) == str(pid)]
    return _fr.phase_record_returns(held[0]) if held else []


def _carry_answers(project, mpath, config, phase, now, group=False):
    """`(lines, refusal, read)` - write each filed phase return's answers onto
    the task whose current commit it names, record the key where none is, then
    ask the landing property. `lines` says what was carried; `refusal` is the
    whole refusal, or None; `read` is the read set the verdict records
    (`_fr.read_record`). `group` is `_human_settlement`'s. Mutates the
    assembled `phase` only; nothing is written here."""
    pid = str(phase.get("id"))
    proj, cfg = _evidence_io.project_config_for(mpath, project)
    filed, read = _returns_read(proj, cfg, mpath, phase)
    unread = [why for _rel, _body, why in read if why]
    if unread:
        return [], ("REFUSED: a phase return filed for %s cannot be read, so the "
                    "answers it carries are unknown: %s. Nothing written."
                    % (pid, "; ".join(unread))), None
    settled_lines, refusal = _human_settlement(proj, mpath, phase, read, group,
                                               filed)
    if refusal:
        return [], refusal, None
    tasks = [t for t in phase.get("tasks") or [] if isinstance(t, dict)]
    live, problem = None, None
    if any(_fr.review_key(t, phase, None)[1] == "config" for t in tasks):
        live, problem = _config_rules.review_per_task_mode(config)
    if problem:
        return [], "REFUSED: %s. Nothing written." % (problem,), None
    answered = _fr.answered_entries(filed)
    lines = []
    for task in tasks:
        if not task.get("commit"):
            continue
        key, _source = _fr.review_key(task, phase, live)
        _record_key(task, phase, key)
        hit = answered.get((str(task.get("id")), task.get("commit")))
        if key != _fr.KEY_PHASE or hit is None:
            continue
        rel, entry = hit
        block = {"commit": task["commit"], "at": now, "return": rel}
        block.update((k, entry[k]) for k in _CARRIED if k in entry)
        task["intentCheck"] = block
        lines.append("  %s: %s, red-first %s, inherited tests %s (from %s)"
                     % (task.get("id"), entry.get("answer"),
                        entry.get("redFirst"), entry.get("inheritedTests"), rel))
    lines += settled_lines
    held = _fr.landing_refusals(phase, live)
    if not held:
        return lines, None, _fr.read_record(read)
    return lines, (
        "REFUSED: review.perTask reads `phase` for task(s) of %s still owed their "
        "review answers, so the phase does not sign off - under --verdict passed "
        "or skipped alike. Nothing written:\n%s\n    Brief the phase reviewer "
        "(audit-lookup.py <manifest> brief %s --role phase) and record its "
        "return (audit-task.py finding %s --role reviewer --head <the head its "
        "brief names>), then sign off again."
        % (pid, "\n".join("  %s: %s" % (tid, why) for tid, why in held), pid,
           pid)), None


def _locked_signoff(args, project, config, mpath, pid, summary, out):
    try:
        raw_index = _mio.read_json(mpath)
        assembled = _mio.load_manifest(mpath)
    except Exception as exc:
        out("[audit-task] cannot read/assemble manifest: %s" % exc)
        return E_USAGE
    vm = _validator()
    broken = _refuse_broken_install(vm, out)
    if broken is not None:
        return broken
    kind, phase, _owner = _find_target(assembled, pid)
    if kind != "phase":
        out("[audit-task] no phase %r in %s" % (pid, mpath))
        return E_USAGE
    refusal = _signoff_refusal(phase, pid)
    if refusal:
        out("[audit-task] " + refusal)
        return E_USAGE
    carried, refusal, read = _carry_answers(project, mpath, config, phase,
                                            _utc_stamp.utc_stamp())
    if refusal:
        out("[audit-task] " + refusal)
        return E_USAGE
    reason = (args.no_evidence_reason or "").strip()
    bound = None
    if args.verdict == "passed" and not reason:
        gate = _plugin_cmd("governance/run-test-gate.py",
                           _output.posix_rel(mpath, project), pid, "--record")
        bound = phase_binding(project, mpath, assembled, phase,
                              phase_files([phase]),
                              "run `%s` on the work, then sign off" % (gate,))
        if bound["state"] == "refused":
            out("[audit-task] REFUSED: --verdict passed needs a gate run that binds "
                "the phase's work - %s." % (bound["sentence"],))
            out("    or pass --no-evidence-reason \"<why no gate run backs this "
                "verdict>\", which is recorded on the review")
            return E_USAGE
    deferred = deferred_refusal(
        assembled, [phase], phase, reason,
        bound.get("row") if bound and bound["state"] == "bound" else None,
        args.verdict, summary)
    if deferred:
        out("[audit-task] REFUSED: --verdict %s for %s - %s. Nothing "
            "written." % (args.verdict, pid, deferred))
        return E_USAGE
    settled, refusal = finding_dispositions(args, assembled, [phase])
    if refusal:
        out(refusal)
        return E_USAGE
    apply_dispositions(phase, settled)
    review = phase.get("review") if isinstance(phase.get("review"), dict) else {}
    review = dict(review, status=args.verdict)
    if args.review_outcome:
        review["outcome"] = outcome_with_tally(args.review_outcome.strip(),
                                               review.get("findings"))
    # THE REASON BELONGS TO THE SIGN-OFF THAT GAVE IT. The review is carried
    # forward whole, so a reason an earlier sign-off recorded would otherwise
    # outlive it and excuse, at the landing, a green this sign-off did stand on.
    if reason:
        review["noEvidenceReason"] = reason
    else:
        review.pop("noEvidenceReason", None)
    # WHAT THIS VERDICT READ, never an earlier sign-off's: `close-phase.py`
    # refuses any return needing a human whose signature is not here.
    review[_fr.READ_RETURNS_FIELD] = read
    phase["review"] = review
    phase["summary"] = summary
    phase.pop("claim", None)
    _spend_signoff(phase)
    raw_index, stub_claim = _drop_stub_claims(raw_index, [pid])
    # The verdict is an input of the derived status, so the status it now derives
    # is stored beside it - `done` for a phase with no branch, nothing yet for one
    # awaiting its merge, where `close-phase.py`'s stamp is the write that settles it.
    settled = _settle(assembled, {("phase", pid)})
    snap = _snapshot(_write_paths(project, mpath, raw_index, pid))
    try:
        written = _write_add(project, mpath, raw_index, assembled, pid, False,
                             index_changed=stub_claim)
    except Exception as exc:
        _restore(snap)
        out("[audit-task] write failed -- manifest restored: %s" % exc)
        return E_INVALID
    try:
        written_manifest = _mio.load_manifest(mpath)
        findings, warnings = vm.validate(written_manifest)
    except Exception as exc:
        written_manifest, findings, warnings = {}, ["cannot re-read the written "
                                                    "manifest: %s" % exc], []
    if findings:
        _restore(snap)
        out("[audit-task] REFUSED: the sign-off would leave the manifest invalid -- "
            "every written file rolled back, nothing kept:")
        for line in findings:
            out("FINDING: " + line)
        return E_INVALID
    # `phase.verdict`, not `phase.signoff`: the journal-writes hook DERIVES
    # `phase.signoff` from the write (the phase reaching done), and two writers of
    # one action is two rows for one sign-off - `task.done` beside the hook's
    # `task.complete` is the same split.
    jres = _journal_row(project, config, mpath, "phase.verdict",
                        "%s signed off (%s): %s" % (pid, args.verdict, summary),
                        {"phaseId": pid})
    # The phase's claim was dropped above, so the lock a start took for it goes too.
    lock_note = _release_start_lock(
        os.path.abspath(os.path.join(project, (config or {}).get("gitRoot") or ".")),
        pid)
    effective = _mio.effective_phase_status(phase)
    branch = phase.get("branch")
    awaiting = "merge" if effective not in _mio.TERMINAL and branch else None
    # A stored status moves the index stub's mirror too, so a sharded sign-off can
    # leave the index dirty beside its shard - which a task commit does not carry.
    index_note = _index_dirty_note(written, mpath, project, pid)
    # THE ABSENT INTENT ANSWERS, named at the moment a phase is judged. Reported
    # and never refused: a plan older than `intentCheck` has none on any task, and
    # a sign-off refused for that would be a gate on history nobody can rewrite.
    unanswered = _status_facts.intent_unanswered(phase)
    if args.as_json:
        result = {"ok": True, "id": pid, "verdict": args.verdict, "summary": summary,
                  "effectiveStatus": effective, "awaiting": awaiting, "branch": branch,
                  "intentUnanswered": unanswered,
                  "answersCarried": [line.strip() for line in carried],
                  "stored": settled, "written": written,
                  "warnings": _wg.collapse_machine(warnings, written_manifest)}
        result.update(jres)
        result.update(stdin_notes_key(args))
        result.update(project_basis_key(args))
        result.update(_index_dirty_key(index_note))
        result["phaseLockReleased"] = lock_note
        out(json.dumps(result, indent=2, sort_keys=True))
        return 0
    if awaiting:
        out("[audit-task] phase %s signed off (%s) -- done once %s lands: "
            "close-phase.py merges it and stamps mergedAt" % (pid, args.verdict, branch))
    else:
        out("[audit-task] phase %s signed off (%s) -- now %s" % (pid, args.verdict,
                                                                effective))
    if unanswered:
        out("  no intent answer recorded for %d done task(s): %s -- `intentCheck` "
            "is absent or reads `deferred` (still owed its phase review), which "
            "reads as no answer and never as agreement"
            % (len(unanswered), ", ".join(unanswered)))
    if carried:
        out("  the phase review's answers, written onto each task's intentCheck:")
        for line in carried:
            out(line)
    for line in _settled_lines(settled):
        out(line)
    for line in _wg.collapse(warnings, written_manifest):
        out("WARNING: " + line)
    if not jres.get("journaled") and jres.get("journaledWhy") == "failed":
        out(_not_journaled_line(jres, "the phase.verdict row"))
    out("  written: %s" % ", ".join(written))
    if index_note:
        out(index_note)
    if lock_note:
        out(lock_note)
    return 0


# --- review findings: the record sign-off's first step writes ----------------------
# The reviewer returns findings in the schema's shape and sign-off records them, and
# that record was a hand edit of the phase shard: no lock, no revalidation, no
# journal row, and a severity nothing graded until the validator warned about it
# afterwards. One verb per write the step makes: `finding` appends one,
# `resolve-finding` names the task and commit that fixed one, and `correct`
# rewrites the review's outcome or the phase's summary as TEXT. The verdict is
# `signoff`'s alone, and none of these three reads `--verdict`.
#
# THE TALLY IS DERIVED, NEVER TYPED. Every verb that writes `review.outcome` -
# these three and `signoff` - rewrites its trailing `[findings: ...]` segment from
# `review.findings` as it stands after the write, so the count in the outcome
# cannot disagree with the list it counts. The prose before the segment is the
# operator's and is kept verbatim; a segment of that shape the operator typed is
# replaced, because a count nobody derived is the thing this removes.
_TALLY_TAIL = re.compile(r"\s*\[findings: [^\[\]]*\]\s*$")
# A finding's id is `<phaseId>-R<n>`, the spelling the plan's hand-recorded
# findings already use, numbered past every id of that shape the review holds.
_FINDING_ID = re.compile(r"^(?P<phase>.+)-R(?P<n>[0-9]+)$")
# The resolution text a fix writes in front of what the reviewer asked for,
# matched so a second resolution replaces the first rather than stacking on it.
_FIXED_PREFIX = re.compile(r"^fixed in \S+ \([0-9a-fA-F]+\)(: )?")


def review_tally(findings):
    """The `[findings: ...]` segment `findings` derives, or None when it is empty.

    None RATHER THAN A ZERO TALLY: a review with no finding recorded is one that
    found nothing or one nobody recorded, and a count of zero would claim the
    first. An entry outside the vocabulary - a legacy string, `medium` - is
    counted as that, never dropped, so the total is always the list's length.
    """
    entries = list(findings or [])
    if not entries:
        return None
    vocab = _phases.FINDING_SEVERITY
    counts = dict((sev, 0) for sev in vocab)
    outside = fixed = 0
    for entry in entries:
        sev = entry.get("severity") if isinstance(entry, dict) else None
        if sev in counts:
            counts[sev] += 1
        else:
            outside += 1
        if isinstance(entry, dict) and entry.get("fixTask") and entry.get("commit"):
            fixed += 1
    parts = ["%d %s" % (counts[sev], sev) for sev in reversed(vocab)]
    if outside:
        parts.append("%d outside %s" % (outside, "|".join(vocab)))
    # "RECORDED" IS THE WHOLE CLAUSE: it counts the findings `resolve-finding`
    # wrote a fix task and commit onto, and says nothing about the rest - a fix
    # a plan recorded in the resolution's prose is not one the fields hold.
    return "[findings: %d - %s; %d with a recorded fix commit]" % (
        len(entries), ", ".join(parts), fixed)


def outcome_with_tally(text, findings):
    """`text` with its trailing tally replaced by the one `findings` derives.

    An absent outcome stays absent when there is nothing to count, and a tally
    with no finding under it is stripped rather than kept: it has no basis.
    """
    base = text if isinstance(text, str) else ""
    while _TALLY_TAIL.search(base):
        base = _TALLY_TAIL.sub("", base)
    base = base.strip()
    tally = review_tally(findings)
    if tally is None:
        return base if (base or text is not None) else None
    return "%s %s" % (base, tally) if base else tally


def _fixed_entry(was, fix, sha):
    """`was` as a finding the task `fix` settled in `sha`: the task, the commit
    and `status: fixed` together, so the three never disagree, and the resolution
    prefixed with where the fix is (a second fix replaces the first prefix)."""
    asked = _FIXED_PREFIX.sub("", (was.get("resolution") or "").strip())
    head = "fixed in %s (%s)" % (fix, sha[:12])
    return dict(was, fixTask=fix, commit=sha, status="fixed",
                resolution="%s: %s" % (head, asked) if asked else head)


def record_fix_on_findings(phase, tid, sha):
    """Write `sha` and `status: fixed` onto every finding of `phase` that names
    task `tid` as its fix, and re-derive the outcome's tally - mutating the
    phase's review in place. Returns the journal-shaped changes (empty when no
    finding names the task).

    `done` calls this inside its own write, so a fix closed through the drive
    (`add --fixes`, then `done`) is recorded on the finding with no second verb to
    remember; `resolve-finding` stays the way to settle a finding by a task
    `add --fixes` never linked."""
    review = phase.get("review") if isinstance(phase.get("review"), dict) else None
    listed = review.get("findings") if review else None
    if not isinstance(listed, list):
        return []
    findings, changes = list(listed), []
    for i, was in enumerate(listed):
        if not (isinstance(was, dict) and was.get("fixTask") == tid) \
                or (was.get("commit") == sha and was.get("status") == "fixed"):
            continue
        findings[i] = _fixed_entry(was, tid, sha)
        changes.append({"id": was.get("id"), "field": "commit",
                        "from": was.get("commit"), "to": sha})
    if not changes:
        return []
    was_outcome = review.get("outcome")
    review = dict(review, findings=findings,
                  outcome=outcome_with_tally(was_outcome, findings))
    changes.append({"id": phase.get("id"), "field": "review.outcome",
                    "from": _journal_outcome(was_outcome),
                    "to": _journal_outcome(review["outcome"])})
    phase["review"] = review
    return changes


# Thin aliases: `_manifest_phases` owns what an open finding is, so the driver
# can ask the same question without importing a verb.
SETTLED_STATUS = _phases.SETTLED_STATUS
open_findings = _phases.open_findings


def _disposition_pairs(values, flag):
    """`({id: text}, refusal)` for repeated `ID=TEXT` flag values."""
    pairs = {}
    for raw in (values or []):
        fid, sep, text = str(raw).partition("=")
        if not (sep and fid.strip() and text.strip()):
            return None, ("[audit-task] %s takes <findingId>=<text>, got %r"
                          % (flag, raw))
        pairs[fid.strip()] = text.strip()
    return pairs, None


def finding_dispositions(args, assembled, phases):
    """`(settled, None)` - `{phaseId: [(index, entry)]}` for the open findings of
    `phases` that `--accept-open` / `--carried` name - or `(None, refusal)`.

    A SIGN-OFF OVER AN OPEN FINDING MUST SAY WHAT BECAME OF IT. `accepted-open`
    carries the human's reason; `carried` names the bug or task that now holds
    it, which must exist in this plan. A finding left with no word is the state
    that vanished from the record at sign-off, so it is refused, naming each.
    Every id a flag names must be an open finding of these phases."""
    accepted, bad = _disposition_pairs(getattr(args, "accept_open", None),
                                       "--accept-open")
    if bad:
        return None, bad
    carried, bad = _disposition_pairs(getattr(args, "carried", None), "--carried")
    if bad:
        return None, bad
    both = sorted(set(accepted) & set(carried))
    if both:
        return None, ("[audit-task] %s named by both --accept-open and --carried"
                      % (", ".join(both),))
    known = set(_mio.tasks_by_id(assembled)) | set(
        str(b.get("id")) for b in (assembled.get("bugs") or [])
        if isinstance(b, dict))
    open_ids = {}
    for ph in phases:
        for f in open_findings(ph):
            open_ids[str(f.get("id"))] = (ph, f)
    stray = sorted(fid for fid in set(accepted) | set(carried)
                   if fid not in open_ids)
    if stray:
        return None, ("[audit-task] --accept-open/--carried name %s, which "
                      "is not an open finding of %s"
                      % (", ".join(stray), ", ".join(str(p.get("id"))
                                                     for p in phases)))
    missing = sorted(fid for fid in carried if carried[fid] not in known)
    if missing:
        return None, ("[audit-task] --carried %s names no bug or task of this "
                      "plan: %s" % (", ".join(missing),
                                    ", ".join(carried[m] for m in missing)))
    left = [fid for fid in open_ids if fid not in accepted and fid not in carried]
    if left:
        return None, ("[audit-task] REFUSED: %s is an open finding with no "
                      "recorded disposition, and a signed-off phase may not "
                      "leave one unsaid. Fix it (add --fixes, then done), or "
                      "say what became of it: --accept-open <id>=\"<the "
                      "human's reason>\" or --carried <id>=<bug or task id>. "
                      "Nothing written." % (", ".join(sorted(left)),))
    settled = {}
    for fid, (ph, f) in sorted(open_ids.items()):
        entry = dict(f, status="accepted-open", acceptedReason=accepted[fid]) \
            if fid in accepted else dict(f, status="carried", carriedTo=carried[fid])
        settled.setdefault(str(ph.get("id")), []).append((f, entry))
    return settled, None


def apply_dispositions(phase, settled):
    """Replace each open entry of `phase`'s review by its settled copy, in place,
    keeping the list's order."""
    swaps = settled.get(str(phase.get("id"))) or []
    if not swaps:
        return
    review = dict(phase["review"])
    review["findings"] = [next((new for old, new in swaps if old is f), f)
                          for f in review["findings"]]
    phase["review"] = review


def _next_finding_id(pid, review):
    """`<pid>-R<n>`, one past every id of that shape either finding list holds."""
    taken = [0]
    for key in _phases.REVIEW_FINDING_LISTS:
        for entry in (review.get(key) or []):
            match = _FINDING_ID.match(str(entry.get("id"))) \
                if isinstance(entry, dict) else None
            if match and match.group("phase") == pid:
                taken.append(int(match.group("n")))
    return "%s-R%d" % (pid, max(taken) + 1)


def _finding_problems(entry):
    """Every reason `entry` - `{severity, file, issue, resolution}` - is not a
    finding, in field order; empty when it is one."""
    missing = [field for field in _phases.FINDING_FIELDS
               if field != "id" and not entry.get(field)]
    if missing:
        return ["missing %s -- the shape is {%s}, and a finding missing one is one "
                "no later run, report or panel can act on"
                % (", ".join(missing), ", ".join(_phases.FINDING_FIELDS))]
    problems = []
    if entry["severity"] not in _phases.FINDING_SEVERITY:
        problems.append("severity %r is outside the vocabulary: %s, the words the "
                        "reviewer is asked to return and the validator grades"
                        % (entry["severity"], ", ".join(_phases.FINDING_SEVERITY)))
    bad = _path_problems([entry["file"]])
    if bad:
        problems.append("file is the repository-relative path a fix task's "
                        "`files` is built from, and %s" % ("; ".join(bad),))
    # A batch's text never passes `resolve_briefs`, which judges flags; asked
    # here it is judged on both routes. No project is at hand, so the home
    # shapes are asked and the checkout-root shape is not.
    problems.extend(why for why in (
        _journal_io.check_free_text(None, field, entry[field])
        for field in ("issue", "resolution")) if why)
    return problems


def _field_text(value):
    """A finding field as the record holds it: stripped text, or `""`."""
    return value.strip() if isinstance(value, str) else ""


def _read_findings_file(path, stream=None):
    """`(entries, None)` off a JSON list of findings, or `(None, refusal)`.

    A reviewer's own `id` is dropped rather than kept: the plan allocates its ids,
    and a number the reviewer counted from one would collide across reviews.
    """
    try:
        if path == "-":
            text = (stream if stream is not None else sys.stdin).read()
        else:
            with open(path, "r", encoding="utf-8") as fh:
                text = fh.read()
        data = json.loads(text)
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        return None, ("--findings-file %s could not be read as JSON: %s" % (path, exc))
    if not isinstance(data, list) or not data:
        return None, ("--findings-file %s holds %s, not a non-empty JSON list of "
                      "findings" % (path, "an empty list" if data == [] else
                                    type(data).__name__))
    entries, bad = [], []
    for n, raw in enumerate(data, 1):
        if not isinstance(raw, dict):
            bad.append("entry %d is %s, not a finding object" % (n, type(raw).__name__))
            continue
        entry = dict((field, _field_text(raw.get(field)))
                     for field in _phases.FINDING_FIELDS if field != "id")
        bad.extend("entry %d: %s" % (n, why) for why in _finding_problems(entry))
        entries.append(entry)
    if bad:
        return None, ("--findings-file %s is refused WHOLE, nothing written: %s"
                      % (path, "; ".join(bad)))
    return entries, None


def _finding_refusal(args):
    """`(findings, None)` - one from the four flags, or a batch off
    `--findings-file` - or `(None, refusal)`.

    EVERY PROBLEM IN ONE REFUSAL, `_files_refusal`'s rule. The severity is
    graded here and not by argparse `choices`: argparse answers on stderr before
    `main` buffers anything, so a `--json` caller would read no object at all.
    """
    flagged = [flag for flag, value in (("--severity", args.severity),
                                        ("--file", args.file),
                                        ("--issue", args.issue),
                                        ("--resolution", args.resolution))
               if value is not None]
    if args.findings_file is not None:
        if flagged:
            return None, ("[audit-task] --findings-file is the whole batch, so %s "
                          "beside it would be a second finding nobody listed. "
                          "Nothing written." % (", ".join(flagged),))
        entries, refusal = _read_findings_file(args.findings_file)
        return entries, ("[audit-task] " + refusal) if refusal else None
    finding = {"severity": _field_text(args.severity),
               "file": _field_text(args.file),
               "issue": _field_text(args.issue),
               "resolution": _field_text(args.resolution)}
    missing = ["--%s" % field for field in _phases.FINDING_FIELDS
               if field != "id" and not finding[field]]
    if missing:
        return None, ("[audit-task] finding needs %s (or --findings-file for a "
                      "batch) -- the shape is {%s}, and a finding missing one is "
                      "one no later run, report or panel can act on. Nothing "
                      "written." % (", ".join(missing),
                                    ", ".join(_phases.FINDING_FIELDS)))
    problems = _finding_problems(finding)
    if problems:
        return None, "[audit-task] --%s. Nothing written." % ("; --".join(problems),)
    return [finding], None


def _review_target(assembled, pid, verb):
    """`(phase, review, None)` for a phase whose review a verb may write, or
    `(None, None, refusal)`. `review` is a COPY, so a refusal leaves no trace."""
    kind, phase, _owner = _find_target(assembled, pid)
    if kind is None:
        return None, None, "no phase with id %r in this plan" % (pid,)
    if kind != "phase":
        return None, None, ("%s is a TASK -- `%s` takes the id of the phase whose "
                            "review it writes" % (pid, verb))
    if phase.get("status") == "cancelled":
        return None, None, ("phase %s is cancelled -- a phase that will not be done "
                            "has no review to record" % (pid,))
    review = phase.get("review")
    if review is not None and not isinstance(review, dict):
        return None, None, ("phase %s carries a `review` that is not an object (%s) "
                            "-- a write onto a value of another shape would replace "
                            "it" % (pid, type(review).__name__))
    review = dict(review or {})
    listed = review.get("findings")
    if listed is not None and not isinstance(listed, list):
        return None, None, ("phase %s carries `review.findings` that is not a list "
                            "(%s) -- nothing written" % (pid, type(listed).__name__))
    return phase, review, None


def _journal_outcome(text):
    """`text` as a journal row holds it: shortened from the MIDDLE past the row's
    per-value bound, keeping a trailing tally whole.

    The row's own bound cuts from the end, and the tally sits at the end - so a
    long outcome's before and after read identically in the trail while the one
    part that changed was cut off.
    """
    limit = _journal_io.MAX_VALUE_CHARS
    if not isinstance(text, str) or len(text) <= limit:
        return text
    gap = " ... "
    match = _TALLY_TAIL.search(text)
    keep = text[match.start():].strip() if match else text[-(limit // 2):]
    room = limit - len(keep) - len(gap)
    if room <= 0:
        return keep[-limit:]
    return text[:room].rstrip() + gap + keep


def _landed_refusal(phase, pid):
    """Why `phase` is a closed record no finding may be added to, or None."""
    merged = phase.get("mergedAt")
    if not merged:
        return None
    return ("phase %s landed at %s -- its review is the record the merge closed, "
            "and a finding added now would sit under a verdict that never saw "
            "it. Re-open the review with /audit:review %s, or report it as a bug "
            "(/audit:bug add)" % (pid, merged, pid))


def cmd_finding(args, out):
    """`finding`: one verb, two writes, each through a door of its own - a
    reviewer's whole return under `--role` (`_reviewer_finding`), findings
    typed by hand otherwise (`_hand_finding`). Routing here, outside either
    door, keeps each door's pre-lock body to what that write needs."""
    project = _resolve_project(args)
    if not os.path.isdir(project):
        out("[audit-task] not a directory: %s" % project)
        return E_USAGE
    pid = (args.title or "").strip()          # positional: the phase reviewed
    if args.role is not None:
        return _reviewer_finding(args, project, pid, out)
    return _hand_finding(args, project, pid, out)


def _hand_finding(args, project, pid, out):
    """`finding <phaseId>` with the finding flags or `--findings-file`: the
    findings recorded on the phase review under the plan's lock. `--head` and
    `--shown` name a reviewer's return and are refused here rather than
    ignored - read as nothing, they would let a filing that forgot `--role`
    record findings while its head said nothing."""
    stray = [flag for flag, value in (("--head", args.head),
                                      ("--shown", args.shown))
             if value is not None]
    if stray:
        out("[audit-task] finding: %s belongs to a reviewer's whole return "
            "(`finding <id> --role reviewer`) and is not read beside findings "
            "typed by hand. Nothing written." % (" and ".join(stray),))
        return E_USAGE
    if not pid:
        out("[audit-task] finding needs a phase id")
        return E_USAGE
    findings, refusal = _finding_refusal(args)
    if refusal:
        out(refusal)
        return E_USAGE
    return _under_lock(args, project, out,
                       lambda config, mpath: _locked_finding(
                           args, project, config, mpath, pid, findings, out))


def _reviewer_finding(args, project, tid, out):
    """`finding <id> --role reviewer`: a reviewer's whole return - its findings
    and answers - recorded in the phase shard (`_reviewer_record_door`), the
    return read as JSON on stdin. The four finding flags and `--findings-file`
    record one finding by hand and are refused beside it: the return carries
    its own findings, and a flag beside it would be a second account."""
    flagged = [flag for flag, value in (("--severity", args.severity),
                                        ("--file", args.file),
                                        ("--issue", args.issue),
                                        ("--resolution", args.resolution),
                                        ("--findings-file", args.findings_file))
               if value is not None]
    if flagged:
        out("[audit-task] finding --role reviewer records the reviewer's whole "
            "return, read on stdin, so %s beside it would be a second account "
            "of its findings. Nothing written." % (", ".join(flagged),))
        return E_USAGE
    if (args.role or "").strip() != "reviewer":
        out("[audit-task] finding takes --role reviewer, the reviewer's return "
            "on stdin; got --role %r. An executor's return is "
            "`file-return --role executor`." % (args.role,))
        return E_USAGE
    if not tid:
        out("[audit-task] finding --role reviewer needs the id of the task or "
            "phase reviewed")
        return E_USAGE
    taken = _return_intake(args, tid, out, verb="finding")
    if isinstance(taken, int):
        return taken
    _role, head, shown, body = taken
    return _reviewer_record_door(args, project, tid, head, shown, body, out)


def _locked_finding(args, project, config, mpath, pid, findings, out):
    plan = _read_plan(mpath, out)
    if isinstance(plan, int):
        return plan
    raw_index, assembled, vm = plan
    phase, review, refusal = _review_target(assembled, pid, "finding")
    refusal = refusal or (_landed_refusal(phase, pid) if phase else None)
    if refusal:
        out("[audit-task] " + refusal)
        return E_USAGE
    # A VERDICT ALREADY ON RECORD is said, not refused: a phase signed off and
    # still awaiting its merge can still take a fix, and the finding that asks
    # for one arrived after the verdict - which the row has to say.
    verdict = review.get("status") if _mio.signoff_recorded(phase) else None
    after = " (after its verdict %s)" % (verdict,) if verdict else ""
    records = []
    for finding in findings:
        fid = _next_finding_id(pid, review)
        records.append(dict([("id", fid)] + [(field, finding[field])
                                             for field in _phases.FINDING_FIELDS
                                             if field != "id"]))
        review["findings"] = list(review.get("findings") or []) + [records[-1]]
    was_outcome = review.get("outcome")
    review["outcome"] = outcome_with_tally(was_outcome, review["findings"])
    phase["review"] = review
    wrote = _write_plan(project, mpath, raw_index, assembled, vm, [pid],
                        "the finding", out)
    if isinstance(wrote, int):
        return wrote
    written, written_manifest, warnings = wrote
    outcome_change = {"id": pid, "field": "review.outcome",
                      "from": _journal_outcome(was_outcome),
                      "to": _journal_outcome(review["outcome"])}
    # ONE ROW PER FINDING, each attesting its own; the outcome moved once, so
    # the last row carries that change.
    rows = []
    for n, record in enumerate(records, 1):
        changes = [{"id": record["id"], "field": "review.findings", "from": None,
                    "to": "%s %s" % (record["severity"], record["file"])}]
        if n == len(records):
            changes.append(outcome_change)
        rows.append(_journal_row(project, config, mpath, "review.finding",
                                 "%s finding %s (%s) in %s%s: %s"
                                 % (pid, record["id"], record["severity"],
                                    record["file"], after, record["issue"]),
                                 {"phaseId": pid, "changes": changes}))
    jres = next((r for r in rows if not r.get("journaled")), rows[-1])
    index_note = _index_dirty_note(written, mpath, project, pid)
    if args.as_json:
        out(_json_tail({"ok": True, "id": records[-1]["id"], "phase": pid,
                        "finding": records[-1], "findings": records,
                        "verdictOnRecord": verdict,
                        "outcome": review["outcome"], "written": written},
                       args, jres, warnings, written_manifest, index_note))
        return 0
    for record in records:
        out("[audit-task] %s recorded on %s%s (%s, %s): %s"
            % (record["id"], pid, after, record["severity"], record["file"],
               record["issue"]))
    out("  review.outcome: %s" % (review["outcome"],))
    _report_tail(out, jres, "review.finding", warnings, written_manifest, written,
                 index_note)
    return 0


# `resolve-finding`: the finding named by its own id, which is unique across the
# plan by construction (`<phaseId>-R<n>`) and refused by name when a hand-written
# one is not. The commit is the fix task's own when it has closed, so the SHA is
# the one `done` already fixed rather than a second typing of it; a fix that has
# not landed has no commit to name, and that is the refusal.
def cmd_resolve_finding(args, out):
    project = _resolve_project(args)
    if not os.path.isdir(project):
        out("[audit-task] not a directory: %s" % project)
        return E_USAGE
    fid = (args.title or "").strip()          # positional: the finding's id
    if not fid:
        out("[audit-task] resolve-finding needs a finding id")
        return E_USAGE
    fix = (args.fix_task or "").strip()
    if not fix:
        out("[audit-task] resolve-finding needs --fix-task <taskId> -- the task "
            "whose commit settles the finding")
        return E_USAGE
    commit = (args.commit or "").strip()
    if commit:
        shape = _commit_shape_refusal(commit)
        if shape:
            out(shape)
            return E_USAGE
    return _under_lock(args, project, out,
                       lambda config, mpath: _locked_resolve_finding(
                           args, project, config, mpath, fid, fix, commit, out))


def _finding_hits(assembled, fid):
    """`[(phase, index), ...]` for every review finding whose id is `fid`."""
    hits = []
    for ph in (assembled.get("phases") or []):
        review = ph.get("review") if isinstance(ph, dict) else None
        listed = review.get("findings") if isinstance(review, dict) else None
        for i, entry in enumerate(listed if isinstance(listed, list) else []):
            if isinstance(entry, dict) and str(entry.get("id")) == fid:
                hits.append((ph, i))
    return hits


def _fix_commit(task, commit):
    """`(sha, None)` - the fix's commit - or `(None, refusal)`.

    THE TASK MUST BE DONE, whatever `--commit` says. A SHA typed for a task
    nobody closed is a claim about work the plan does not record as finished;
    `--commit` only supplies the SHA a done task did not record.
    """
    if task.get("status") != "done":
        return None, ("%s is %s, not done -- the fix has not landed, and a commit "
                      "passed for it would record a fix the plan does not hold. "
                      "Close it with `audit-task.py done %s --commit <sha>` first"
                      % (task.get("id"), task.get("status"), task.get("id")))
    recorded = (task.get("commit") or "").strip()
    if commit and recorded and not (recorded.lower().startswith(commit.lower())
                                    or commit.lower().startswith(recorded.lower())):
        return None, ("--commit %s is not the commit %s recorded (%s) -- one fix "
                      "cannot have landed in two" % (commit[:12], task.get("id"),
                                                     recorded[:12]))
    sha = commit or recorded
    if not sha:
        return None, ("%s records no commit and no --commit was passed -- the fix "
                      "has not landed. Close it with `audit-task.py done %s "
                      "--commit <sha>` first, or pass the SHA it landed in"
                      % (task.get("id"), task.get("id")))
    shape = _commit_shape_refusal(sha)
    if shape:
        return None, shape[len("[audit-task] "):]
    return sha, None


def _locked_resolve_finding(args, project, config, mpath, fid, fix, commit, out):
    plan = _read_plan(mpath, out)
    if isinstance(plan, int):
        return plan
    raw_index, assembled, vm = plan
    hits = _finding_hits(assembled, fid)
    if not hits:
        out("[audit-task] no review finding with id %r in this plan -- "
            "`audit-task.py finding <phaseId>` records one" % (fid,))
        return E_USAGE
    if len(hits) > 1:
        out("[audit-task] %r names a finding in more than one place (%s) -- a "
            "resolution cannot choose between them; renumber the hand-written one"
            % (fid, ", ".join(sorted(set(str(ph.get("id")) for ph, _i in hits)))))
        return E_USAGE
    phase, index = hits[0]
    pid = phase.get("id")
    kind, task, _owner = _find_target(assembled, fix)
    if kind != "task":
        out("[audit-task] --fix-task %s is %s -- a finding is settled by the "
            "commit of one TASK" % (fix, "a PHASE" if kind else "no task in this plan"))
        return E_USAGE
    sha, refusal = _fix_commit(task, commit)
    if refusal:
        out("[audit-task] " + refusal)
        return E_USAGE
    git_root = os.path.abspath(os.path.join(project,
                                            (config or {}).get("gitRoot") or "."))
    refusal, unverified = _commit_git_note(git_root, sha)
    if refusal:
        out(refusal)
        return E_USAGE
    review = dict(phase["review"])
    findings = list(review["findings"])
    was = findings[index]
    if was.get("fixTask") == fix and was.get("commit") == sha:
        return _unchanged(args, out, fid)
    entry = _fixed_entry(was, fix, sha)
    findings[index] = entry
    review["findings"] = findings
    was_outcome = review.get("outcome")
    review["outcome"] = outcome_with_tally(was_outcome, findings)
    phase["review"] = review
    wrote = _write_plan(project, mpath, raw_index, assembled, vm, [pid],
                        "the resolution", out)
    if isinstance(wrote, int):
        return wrote
    written, written_manifest, warnings = wrote
    changes = [{"id": fid, "field": "resolution", "from": was.get("resolution"),
                "to": entry["resolution"]},
               {"id": pid, "field": "review.outcome",
                "from": _journal_outcome(was_outcome),
                "to": _journal_outcome(review["outcome"])}]
    jres = _journal_row(project, config, mpath, "review.resolve",
                        "%s resolved by %s in %s" % (fid, fix, sha[:12]),
                        {"phaseId": pid, "taskId": fix, "commit": sha,
                         "changes": changes})
    index_note = _index_dirty_note(written, mpath, project, pid)
    if args.as_json:
        out(_json_tail({"ok": True, "id": fid, "phase": pid,
                                "finding": entry, "outcome": review["outcome"],
                                "commitVerified": unverified is None,
                                "changes": changes, "written": written},
                       args, jres, warnings, written_manifest, index_note))
        return 0
    out("[audit-task] %s resolved by %s in %s" % (fid, fix, sha[:12]))
    if unverified:
        out(unverified)
    out("  review.outcome: %s" % (review["outcome"],))
    _report_tail(out, jres, "review.resolve", warnings, written_manifest, written,
                 index_note)
    return 0


# `correct`: a typo in a signed-off record is fixed without re-signing it. It
# writes TEXT and nothing a derivation reads - not the verdict, not the stored
# status, not the claim - so the `phase.verdict` row the sign-off wrote stays the
# only record of the verdict, and this verb's own row records the correction.
def cmd_correct(args, out):
    project = _resolve_project(args)
    if not os.path.isdir(project):
        out("[audit-task] not a directory: %s" % project)
        return E_USAGE
    pid = (args.title or "").strip()          # positional: the phase corrected
    if not pid:
        out("[audit-task] correct needs a phase id")
        return E_USAGE
    given = [(flag, value) for flag, value in (("--review-outcome", args.review_outcome),
                                               ("--summary", args.summary))
             if value is not None]
    if not given:
        out("[audit-task] correct needs --review-outcome TEXT and/or --summary TEXT "
            "-- the two texts a sign-off wrote; the verdict is not one of them")
        return E_USAGE
    empty = [flag for flag, value in given if not value.strip()]
    if empty:
        out("[audit-task] %s is empty -- a correction replaces text with text, and "
            "an empty one would erase what sign-off owes the reader"
            % (", ".join(empty),))
        return E_USAGE
    return _under_lock(args, project, out,
                       lambda config, mpath: _locked_correct(
                           args, project, config, mpath, pid, out))


def _locked_correct(args, project, config, mpath, pid, out):
    plan = _read_plan(mpath, out)
    if isinstance(plan, int):
        return plan
    raw_index, assembled, vm = plan
    phase, review, refusal = _review_target(assembled, pid, "correct")
    if refusal:
        out("[audit-task] " + refusal)
        return E_USAGE
    if not _mio.signoff_recorded(phase):
        out("[audit-task] phase %s has no verdict recorded, so there is no sign-off "
            "text to correct -- `audit-task.py signoff %s` writes the outcome and "
            "the summary with the verdict" % (pid, pid))
        return E_USAGE
    changes = []
    if args.review_outcome is not None:
        new = outcome_with_tally(args.review_outcome.strip(), review.get("findings"))
        if new != review.get("outcome"):
            changes.append({"id": pid, "field": "review.outcome",
                            "from": _journal_outcome(review.get("outcome")),
                            "to": _journal_outcome(new)})
            review["outcome"] = new
    if args.summary is not None and args.summary.strip() != phase.get("summary"):
        changes.append({"id": pid, "field": "summary", "from": phase.get("summary"),
                        "to": args.summary.strip()})
        phase["summary"] = args.summary.strip()
    if not changes:
        return _unchanged(args, out, pid)
    phase["review"] = review
    wrote = _write_plan(project, mpath, raw_index, assembled, vm, [pid],
                        "the correction", out)
    if isinstance(wrote, int):
        return wrote
    written, written_manifest, warnings = wrote
    jres = _journal_row(project, config, mpath, "review.correct",
                        "%s sign-off text corrected (%s); verdict %s unchanged"
                        % (pid, ", ".join(c["field"] for c in changes),
                           review.get("status")),
                        {"phaseId": pid, "changes": changes})
    index_note = _index_dirty_note(written, mpath, project, pid)
    if args.as_json:
        out(_json_tail({"ok": True, "id": pid, "phase": pid,
                                "verdict": review.get("status"),
                                "changes": changes, "written": written},
                       args, jres, warnings, written_manifest, index_note))
        return 0
    out("[audit-task] %s corrected: %s -- verdict %s unchanged"
        % (pid, ", ".join(c["field"] for c in changes), review.get("status")))
    _report_tail(out, jres, "review.correct", warnings, written_manifest, written,
                 index_note)
    return 0


# --- group sign-off: phases built on one branch --------------------------------
# A FLAG ON THIS VERB, NOT A VERB OF ITS OWN. A group writes the record one phase's
# sign-off writes - the verdict, its outcome, the summary, the status that derives -
# under the same refusals, and a second writer of the record the derivation reads
# is where two answers to "is this phase signed off" would start. What a group
# changes is what the evidence is scoped by: there is no `baseRef` to diff from,
# so the review is scoped by the tasks' commits; the phases share one tree, so one
# gate run and one invariants run measure all of them; and the branch is landed
# once, so every member but the last keeps it for the next. `--plan` prints that;
# the record re-asks the same planner under the lock, so the two cannot disagree.
def signoff_ids(text):
    """The phase ids a `signoff` names: one, or a comma list for a group."""
    ids = []
    for part in (text or "").split(","):
        pid = part.strip()
        if pid and pid not in ids:
            ids.append(pid)
    return ids


def _group_gate(members):
    """(carrier id, union) -- the member whose `testGate` holds every entry any
    member declares, or (None, union) when none does. One run of the phase gate
    measures one phase's gate, so the union is runnable only when one carries it."""
    union = []
    for ph in members:
        for entry in (ph.get("testGate") or []):
            if entry not in union:
                union.append(entry)
    for ph in members:
        if set(union) <= set(ph.get("testGate") or []):
            return ph.get("id"), union
    return None, union


def _accounted_commits(ids, journal_rows):
    """The commits the journal records as a member's audit-state or index commit -
    the other commits a group's branch may carry beside its tasks' own."""
    actions = (_invariants.ACTION_STATE_COMMITTED, _invariants.ACTION_INDEX_COMMITTED)
    out = set()
    for row in (journal_rows or []):
        det = row.get("details") if isinstance(row.get("details"), dict) else {}
        if row.get("action") in actions and str(det.get("phaseId")) in ids \
                and det.get("commit"):
            out.add(str(det["commit"]))
    return out


def _is_accounted(sha, known):
    """Does `sha` match a recorded commit, full or abbreviated either way?"""
    return any(sha.startswith(k) or k.startswith(sha) for k in known if k)


def group_plan(assembled, ids, branch, git_root, run=None, journal_rows=None,
               journal_error=None, accepted=None):
    """{"members", "refusals", "commits", "files", "gate", "union", "fork",
    "accepted"} -- what
    signing `ids` off together on `branch` owes, and every reason it cannot yet.
    `fork` is `git merge-base <parent> <branch>`, the baseRef a member is bound to.

    `commits` is `(phaseId, taskId, sha)` per task that landed work, in plan order;
    a cancelled task is skipped, and any other task without a commit is a refusal,
    because a review scoped by commits cannot see work no commit records. Each sha
    is asked of git (`merge-base --is-ancestor <sha> <branch>`), since the plan's
    word for where a commit is does not make it so - and the other direction is
    asked too: every commit `fork..branch` carries must be one of those, or an
    audit-state or index commit `journal_rows` records for a member. The first
    landing merges the whole branch, so a commit that is neither lands unreviewed.

    Two more are accounted, and neither hides anything. A MERGE commit whose every
    parent is accounted, or lies on the parent side of the fork, AND whose tree is
    the automatic merge of those parents (`_clean_merge`) - a merge carrying content
    of its own is refused by SHA for review. And a commit named in `accepted`
    (`--accept <sha> --reason`, each resolved to one full commit) is taken
    into the group and listed in `accepted`, so it is reviewed with the members'
    commits rather than refused or passed over. `journal_error` is the journal
    read that failed: a commit only the journal could account for is then said as
    that, rather than as a commit no member records.
    """
    refusals, members, commits, files = [], [], [], []
    for pid in ids:
        kind, phase, _owner = _find_target(assembled, pid)
        if kind != "phase":
            refusals.append("no phase %r in this plan" % (pid,))
            continue
        members.append(phase)
        why = _signoff_refusal(phase, pid)
        if why:
            refusals.append(why)
        recorded = phase.get("branch")
        if recorded and recorded != branch:
            refusals.append("phase %s records branch %r, not %r - a group is phases "
                            "built on one branch" % (pid, recorded, branch))
        for task in (phase.get("tasks") or []):
            if not isinstance(task, dict) or task.get("status") == "cancelled":
                continue
            if not task.get("commit"):
                refusals.append("task %s records no commit, and a group's review is "
                                "scoped by its tasks' commits" % (task.get("id"),))
                continue
            commits.append((pid, task.get("id"), str(task["commit"])))
    files = phase_files(members)
    meta = assembled.get("meta") or {}
    parents = []
    for ph in members:
        parent = _branch.parent_branch(meta, ph)["branch"]
        if parent not in parents:
            parents.append(parent)
    if len(parents) > 1:
        refusals.append("the members land in different parents (%s), and one branch "
                        "lands in one" % (", ".join(str(p) for p in parents),))
    if branch in parents:
        # LANDING A BRANCH INTO ITSELF LANDS NOTHING, and close-phase's cleanup
        # would then plan deleting that branch - the parent - as settled work.
        refusals.append("%r is its own parent - a group branch is the one the "
                        "members' work was built on, never the branch it lands in"
                        % (branch,))
        return {"members": members, "refusals": refusals, "commits": commits,
                "files": files, "gate": None, "union": [], "fork": "",
                "accepted": []}
    fork = ""
    found = _worktrees.ref_exists(git_root, branch, run=run)
    fn = _worktrees._runner(run)
    if found["exists"] is not True:
        refusals.append("%r %s" % (branch, "is not a branch in this repository"
                                   if found["exists"] is False
                                   else "could not be resolved (%s)" % (found["basis"],)))
    else:
        code, said, _err = fn(git_root, ["merge-base", parents[0] if parents else "",
                                         branch])
        fork = (said or "").strip() if code == 0 else ""
        if not fork:
            refusals.append("where %r left %r could not be established (`git "
                            "merge-base %s %s`), so no baseRef can be recorded for "
                            "it" % (branch, parents[0] if parents else None,
                                    parents[0] if parents else "<parent>", branch))
        for pid, tid, sha in commits:
            held = _worktrees.merged_into(git_root, sha, branch, run=run)
            if held["answer"] != _worktrees.CONTAINED:
                refusals.append("task %s's commit %s is not established to be on %r "
                                "(%s: %s) - if the branch was rebased, "
                                "`repair-commits.py` re-points the task at the commit "
                                "that now carries its work"
                                % (tid, sha[:12], branch, held["answer"],
                                   held["basis"]))
    taken, review = [], {}
    if fork:
        code, said, err = fn(git_root, ["rev-list", "--reverse", "--topo-order",
                                        "--parents", "%s..%s" % (fork, branch)])
        if code != 0:
            refusals.append("which commits %r carries past %s could not be listed "
                            "(`git rev-list %s..%s`: %s)"
                            % (branch, fork[:12], fork[:12], branch,
                               (err or "").strip().split("\n")[0]))
        else:
            known = set(sha for _p, _t, sha in commits) \
                | _accounted_commits(ids, journal_rows)
            resolved = {}
            for name in (accepted or []):
                if not _HEX_SHA.match(name or ""):
                    refusals.append(
                        "--accept %s is not a commit SHA - it takes a hex SHA, or a "
                        "unique hex prefix of at least 4 digits, resolved to exactly "
                        "one commit; a ref or a revision expression would be "
                        "re-resolved on every call" % (name,))
                    continue
                code, full, _e = fn(git_root, ["rev-parse", "--verify", "--quiet",
                                               "%s^{commit}" % (name,)])
                full = (full or "").strip()
                if code == 0 and full.startswith(name.lower()):
                    resolved[full] = name
                elif code == 0 and full:
                    # A REF WHOSE NAME IS HEX wins over the commit it spells: git
                    # prefers the ref, which re-resolves on every call.
                    refusals.append("--accept %s names a ref, not a commit SHA - git "
                                    "resolves it through the ref of that name to %s, "
                                    "a commit it does not prefix; name the commit by "
                                    "its full SHA" % (name, full[:12]))
                else:
                    refusals.append("--accept %s does not resolve to exactly one "
                                    "commit (`git rev-parse --verify %s^{commit}`) "
                                    "- name the commit by its full SHA, or a prefix "
                                    "only it has" % (name, name))
            verdicts = {}

            def judge(sha, parents):
                verdicts[sha] = _clean_merge(fn, git_root, sha, parents)
                return verdicts[sha]
            stray, taken, used, blocked, waiting = _account(
                said, known, list(resolved), judge)
            unused = [resolved[a] for a in resolved if a not in used]
            if unused:
                refusals.append("--accept %s names no commit %r carries past its "
                                "fork %s" % (", ".join(unused), branch, fork[:12]))
            for sha, over in blocked:
                refusals.append(_merge_refusal(sha, verdicts[sha], over))
            for sha, over in waiting:
                refusals.append(
                    "%s is a merge over %s, refused above - it recomputes clean, so "
                    "it is accounted once %s" % (
                        sha[:12], ", ".join(o[:12] for o in over),
                        "that one is" if len(over) == 1 else "those are"))
            review = dict((sha, _review_command(sha, verdicts.get(sha)))
                          for sha in taken)
            if stray and journal_error:
                refusals.append(
                    "%r carries %s no task records, and the journal could not be "
                    "read, so whether it is a member's audit-state or index commit "
                    "could not be accounted: %s (%s)"
                    % (branch, "a commit" if len(stray) == 1 else "commits",
                       ", ".join(c[:12] for c in stray), journal_error))
            elif stray:
                refusals.append(
                    "%r carries %s that no member records - not reviewed, and the "
                    "first landing would merge it: %s. Each has to be a member task's "
                    "commit, an audit-state or index commit the journal records for a "
                    "member, or a merge of those - or pass --accept <sha> --reason "
                    "\"<why>\" to review it with the group"
                    % (branch, "a commit" if len(stray) == 1 else "commits",
                       ", ".join(c[:12] for c in stray)))
    carrier, union = _group_gate(members)
    if members and carrier is None:
        refusals.append(
            "no member's testGate holds the group's union (%s): %s - one gate run "
            "measures one phase's gate, so give one member every entry with "
            "`/audit:phase retarget <phaseId> --gate <entry>`"
            % (", ".join(union), "; ".join("%s: %s" % (
                ph.get("id"), ", ".join(ph.get("testGate") or []) or "(empty)")
                for ph in members)))
    return {"members": members, "refusals": refusals, "commits": commits,
            "files": files, "gate": carrier, "union": union, "fork": fork,
            "accepted": taken, "acceptedReview": review}


# `--accept` takes a commit SHA - never a ref, which re-resolves on every call and
# can name a different commit at the record than at the plan.
_HEX_SHA = re.compile(r"^[0-9a-fA-F]{4,40}$")

MERGE_CLEAN, MERGE_OWN, MERGE_UNASKED = "clean", "own", "could-not-ask"


def _clean_merge(fn, git_root, sha, parents):
    """`{"state", "tree", "why"}` - does merge `sha` carry content of its own?

    `git merge-tree --write-tree` recomputes the automatic merge of two parents
    without touching a work tree. THREE ANSWERS, because two would lie: `clean`
    (exit 0 and the same tree), `own` (the parents conflict - exit 1, a hand
    resolution - or the trees differ: an edit made inside the merge commit), and
    `could-not-ask` - an octopus merge, which merge-tree cannot recompute, or any
    other exit (a git before 2.38 has no `--write-tree`; a shallow clone may lack
    an object). The last is said as a question not asked, never as an edit.
    `tree` is the recomputed tree when there is one, which is what a reviewer
    diffs the merge against."""
    if len(parents) != 2:
        return {"state": MERGE_UNASKED, "tree": None,
                "why": "an octopus merge of %d parents cannot be recomputed - `git "
                       "merge-tree --write-tree` takes two parents only"
                       % (len(parents),)}
    code, tree, err = fn(git_root, ["merge-tree", "--write-tree", parents[0],
                                    parents[1]])
    first = (tree or "").strip().split("\n")[0].strip()
    if code not in (0, 1) or not first:
        return {"state": MERGE_UNASKED, "tree": None,
                "why": "`git merge-tree --write-tree` answered %s: %s - replaying a "
                       "merge without writing it needs git 2.38+"
                       % (code, (err or "").strip().split("\n")[0]
                          or "no output")}
    if code == 1:
        return {"state": MERGE_OWN, "tree": first,
                "why": "its parents conflict, so its tree is a hand resolution"}
    code2, own, _err2 = fn(git_root, ["rev-parse", "%s^{tree}" % (sha,)])
    if code2 != 0:
        return {"state": MERGE_UNASKED, "tree": first,
                "why": "the merge's own tree could not be read"}
    if first == (own or "").strip():
        return {"state": MERGE_CLEAN, "tree": first, "why": ""}
    return {"state": MERGE_OWN, "tree": first,
            "why": "its tree is not the automatic merge of its parents - an edit "
                   "made inside the merge commit, or a change of a side it dropped"}


def _review_command(sha, verdict):
    """What a reviewer runs to see what a commit carries. For a merge, the
    comparison the check made - the automatic merge's tree against the merge -
    because a combined diff hides a path whose result equals one parent, which
    is exactly how a dropped change looks. A merge with no recomputed tree gets a
    diff against EACH parent (`git show -m`), which shows a drop on any git and
    for any number of parents. `verdict` is set only for a merge."""
    if verdict and verdict.get("tree"):
        return "git diff %s %s" % (verdict["tree"], sha)
    if verdict:
        return "git show -m %s" % (sha,)
    return "git show %s" % (sha,)


def _merge_refusal(sha, verdict, over=None):
    """The refusal a merge the accounting could not take in earns - with, when it
    sits over merges refused above, those named too: it is judged on its own
    account now, never promised accounting once they are."""
    tail = ("; it is also a merge over %s, refused above"
            % (", ".join(o[:12] for o in over),) if over else "")
    if verdict["state"] == MERGE_UNASKED:
        return ("merge %s: whether it adds or drops anything of its own could not "
                "be asked (%s)%s. Review it (`%s`) and pass --accept %s --reason "
                "\"<why>\" to take it into the group"
                % (sha[:12], verdict["why"], tail, _review_command(sha, verdict),
                   sha))
    return ("merge %s carries content of its own - %s%s. Review what it adds or "
            "drops with `%s`, and pass --accept %s --reason \"<why>\" to take it "
            "into the group" % (sha[:12], verdict["why"], tail,
                                _review_command(sha, verdict), sha))


def _account(listing, known, accepted, judge):
    """`(stray, taken, used, blocked, waiting)` over `git rev-list --parents`
    output: the commits nothing accounts for, the ones `accepted` (full SHAs) took
    in, which of those matched, the merges `judge` could not take in, and the
    clean merges held up only by those - both `(sha, [refused merges below it])`.

    A merge is accounted when every parent is accounted - an accepted commit
    included - or lies outside the listed range, which is the parent side of the
    fork, AND `judge` answers `clean`. Accounted parents are not enough: an edit
    made inside a merge commit belongs to no parent, and the first landing would
    carry it unreviewed."""
    lines = [ln.split() for ln in (listing or "").splitlines() if ln.strip()]
    in_range = set(parts[0] for parts in lines)
    ok, stray, taken, used, blocked, waiting = set(), [], [], [], [], []
    held = set()
    for parts in lines:
        sha, parents = parts[0], parts[1:]
        named = [a for a in accepted if a == sha]
        if _is_accounted(sha, known):
            ok.add(sha)
            continue
        if named:
            ok.add(sha)
            taken.append(sha)
            used.extend(named)
            if len(parents) > 1:
                judge(sha, parents)
            continue
        if len(parents) > 1:
            pending = [p for p in parents if p in in_range and p not in ok]
            if not pending:
                if judge(sha, parents)["state"] == MERGE_CLEAN:
                    ok.add(sha)
                else:
                    blocked.append((sha, []))
                    held.add(sha)
                continue
            if all(p in held for p in pending):
                # JUDGED NOW, as if the refused merges below were accounted:
                # merge-tree replays two parents whatever is known of them, so a
                # promise of accounting is made only for a merge that recomputes
                # clean, and any other is refused on its own account.
                if judge(sha, parents)["state"] == MERGE_CLEAN:
                    waiting.append((sha, pending))
                else:
                    blocked.append((sha, pending))
                held.add(sha)
                continue
        stray.append(sha)
    return stray, taken, used, blocked, waiting


def _plugin_cmd(rel, *argv):
    """A plugin script call, spelled the way the command docs spell every one."""
    return 'python3 "${CLAUDE_PLUGIN_ROOT}/scripts/%s" %s' % (rel, " ".join(argv))


def landing_commands(mrel, ids, branch):
    """One `close-phase.py --branch` per member, in order. The first landing merges
    the whole branch and each later one finds it contained and stamps its own
    phase, so every member but the last keeps the branch and its worktree - a
    deletion on the first would leave the rest nothing to land."""
    last = len(ids) - 1
    return [_plugin_cmd("git/close-phase.py", mrel, pid, "--project", ".",
                        "--branch", branch,
                        *(() if i == last else ("--keep-worktree", "--keep-branch")))
            for i, pid in enumerate(ids)]


def gate_command(mrel, plan, ids):
    """The group's one gate run, owning every member's files (`--also`)."""
    others = [pid for pid in ids if pid != plan["gate"]]
    return _plugin_cmd("governance/run-test-gate.py", mrel, plan["gate"],
                       *(("--also", ",".join(others)) if others else ()),
                       "--record")


def commit_commands(mrel, ids, sharded):
    """The sign-off commit, spelled as the plugin's own committer: one state
    commit per member - one commit carrying two members' shards reads as a
    scope breach for each. Sharded, each carries what its shard needs of the
    index, and the last, every member's shard then committed, carries the rest
    of it; in one file there is only the one manifest to commit."""
    return [_plugin_cmd("governance/commit-task-work.py", mrel, pid, "--state",
                        "--project", ".") for pid in (ids if sharded else ids[:1])]


def _group_door(args, project, ids, out):
    if len(ids) > 1 and not args.branch:
        out("[audit-task] signoff of %s is a group sign-off, which needs --branch "
            "<name>: the one branch these phases were built on" % (", ".join(ids),))
        return E_USAGE
    if not args.branch:
        out("[audit-task] --plan, --bind, --accept and --reason belong to a group "
            "sign-off - `signoff <P1,P2,...> --branch <name>` - and one phase's "
            "sign-off reads none of them. Nothing was written.")
        return E_USAGE
    if args.plan and args.bind:
        out("[audit-task] signoff --plan writes nothing and --bind writes the "
            "branch - one at a time")
        return E_USAGE
    if (args.plan or args.bind) and (args.verdict or args.summary
                                     or args.review_outcome
                                     or args.no_evidence_reason):
        out("[audit-task] signoff --%s records no verdict, so --verdict, --summary, "
            "--review-outcome and --no-evidence-reason have no reader there - "
            "record the verdict on its own" % ("plan" if args.plan else "bind",))
        return E_USAGE
    if args.accept and not (args.reason or "").strip():
        out("[audit-task] --accept takes a commit into the group's review, and it "
            "is recorded with why: pass --reason \"<why this commit belongs>\"")
        return E_USAGE
    if (args.reason or "").strip() and not args.accept:
        out("[audit-task] --reason on a group sign-off is the why of --accept "
            "<sha>, and no commit was named")
        return E_USAGE
    summary = (args.summary or "").strip()
    if not (args.plan or args.bind) and (not args.verdict or not summary):
        out("[audit-task] a group sign-off records --verdict %s and --summary "
            "\"<what the phases did>\"; `--plan` prints what it owes first"
            % ("|".join(_mio.SIGNOFF_VERDICTS),))
        return E_USAGE
    return _under_lock(args, project, out,
                       lambda config, mpath: _locked_group(
                           args, project, config, mpath, ids, summary, out))


def _group_write(project, mpath, raw_index, assembled, ids, vm, out,
                 index_changed=False):
    """(written, warnings, manifest, exit) -- every member's file in one write,
    revalidated and rolled back whole on a finding. `exit` is None on success.
    `index_changed` is `_write_add`'s, for a `raw_index` the caller changed."""
    paths = []
    for pid in ids:
        paths.extend(p for p in _write_paths(project, mpath, raw_index, pid)
                     if p not in paths)
    snap = _snapshot(paths)
    written = []
    try:
        for pid in ids:
            written.extend(w for w in _write_add(project, mpath, raw_index,
                                                 assembled, pid, False,
                                                 index_changed=index_changed)
                           if w not in written)
    except Exception as exc:
        _restore(snap)
        out("[audit-task] write failed -- manifest restored: %s" % exc)
        return [], [], {}, E_INVALID
    try:
        written_manifest = _mio.load_manifest(mpath)
        findings, warnings = vm.validate(written_manifest)
    except Exception as exc:
        written_manifest, findings, warnings = {}, ["cannot re-read the written "
                                                    "manifest: %s" % exc], []
    if findings:
        _restore(snap)
        out("[audit-task] REFUSED: the group write would leave the manifest invalid "
            "-- every written file rolled back, nothing kept:")
        for line in findings:
            out("FINDING: " + line)
        return [], [], {}, E_INVALID
    return written, warnings, written_manifest, None


def _group_index_note(written, mpath, project, ids):
    """`_index_dirty_note` for a write that touched several shards and the index."""
    index_rel = _output.posix_rel(mpath, project)
    if index_rel not in written or len(written) < 2:
        return None
    return _index_dirty_note([w for w in written if w != index_rel] + [index_rel],
                             mpath, project, ids[-1])


def _group_record(project, mpath, config, carrier, pointer, row):
    """The record a group's members take with `pointer`, or None with no
    pointer. THE RECORD TRAVELS WITH THE POINTER: the carrier's own when it
    names the same run, else the one that run's row gives - with the run a
    repeat copied looked up among the recorded runs, so a copy never says it
    could not carry a run the ledger or the plan holds."""
    if not pointer:
        return None
    held = carrier.get(_evidence_io.RECORD_KEY)
    if isinstance(held, dict) and held.get("runId") == pointer.get("runId"):
        return held
    return _evidence_io.record_carrying(project, row, manifest_path=mpath,
                                        config=config)


def _group_binding(project, mpath, assembled, carrier, plan, ids, gate):
    """`(refusal, row)` - whether the carrier's newest run binds every member's
    work: the one binding rule over the union of their files, and, for a group,
    a measuring run that owned each other member (its row's `groupWith`)."""
    bound = phase_binding(project, mpath, assembled, carrier, plan["files"],
                          "run `%s` over every member's files, then record" % (gate,))
    if bound["state"] == "refused":
        return bound["sentence"], None
    if bound["state"] == "no-gate":
        # A GATE THAT DECLARES NO ENTRY GRADES NOTHING, so no run is copied: the
        # carrier's newest row may be any older run, under a gate that is gone,
        # that never owned the other members.
        return None, None
    measured = bound.get("measured") or {}
    others = [pid for pid in ids if pid != carrier.get("id")]
    owned = [str(p) for p in (measured.get("groupWith") or [])]
    missing = [pid for pid in others if pid not in owned]
    if bound["state"] == "bound" and missing:
        return ("the run that measured it (%s) owned %s alone, not %s - run `%s`"
                % (measured.get("runId"), carrier.get("id"), ", ".join(missing),
                   gate)), None
    return None, bound.get("row")


def _locked_group(args, project, config, mpath, ids, summary, out):
    try:
        raw_index = _mio.read_json(mpath)
        assembled = _mio.load_manifest(mpath)
    except Exception as exc:
        out("[audit-task] cannot read/assemble manifest: %s" % exc)
        return E_USAGE
    git_root = os.path.abspath(os.path.join(project,
                                            (config or {}).get("gitRoot") or "."))
    journal_error = None
    try:
        journal_rows = _journal_io.read_all(project,
                                            _journal_cfg(config, mpath, project))
    except Exception as exc:
        # Carried, not absorbed: a commit only the journal could account for is
        # then said as unaccountable, not as a commit nobody records.
        journal_rows, journal_error = [], "%s" % (exc,)
    plan = group_plan(assembled, ids, args.branch, git_root,
                      journal_rows=journal_rows, journal_error=journal_error,
                      accepted=list(args.accept or []))
    mrel = _output.posix_rel(mpath, project)
    if plan["refusals"]:
        out("[audit-task] REFUSED: %s cannot be signed off together on %s - nothing "
            "written:" % (", ".join(ids), args.branch))
        for line in plan["refusals"]:
            out("  - " + line)
        return E_USAGE
    landing = landing_commands(mrel, ids, args.branch)
    sharded = _mio.is_sharded(raw_index)
    if args.plan:
        return _print_group_plan(args, plan, ids, mrel, landing, sharded, out)
    vm = _validator()
    broken = _refuse_broken_install(vm, out)
    if broken is not None:
        return broken
    if args.bind:
        return _bind_group(args, project, config, mpath, raw_index, assembled,
                           plan, ids, vm, out)
    unbound = [ph.get("id") for ph in plan["members"]
               if ph.get("branch") != args.branch or not ph.get("baseRef")]
    if unbound:
        out("[audit-task] REFUSED: %s %s not bound to %s yet - run `signoff %s "
            "--branch %s --bind` first, so the sign-off's invariants run sees the "
            "branch and baseRef it grades. Nothing written."
            % (", ".join(unbound), "is" if len(unbound) == 1 else "are",
               args.branch, ",".join(ids), args.branch))
        return E_USAGE
    # EVERY MEMBER IS ASKED, before any is written: a group signs off whole or
    # not at all, so one member owed its answers refuses them all.
    now = _utc_stamp.utc_stamp()
    asked = [(phase, _carry_answers(project, mpath, config, phase, now,
                                    group=True)) for phase in plan["members"]]
    held = [answer[1] for _phase, answer in asked if answer[1]]
    reads = dict((str(phase.get("id")), answer[2]) for phase, answer in asked)
    if held:
        out("[audit-task] %s cannot be signed off together - every member is "
            "asked:" % (", ".join(ids),))
        for refusal in held:
            out(refusal)
        return E_USAGE
    reason = (args.no_evidence_reason or "").strip()
    carrier = [ph for ph in plan["members"] if ph.get("id") == plan["gate"]][0]
    pointer, row = None, None
    if args.verdict == "passed" and not reason:
        why, row = _group_binding(project, mpath, assembled, carrier, plan, ids,
                                  gate_command(mrel, plan, ids))
        if why:
            out("[audit-task] REFUSED: --verdict passed needs the group's one gate "
                "run to bind every member's work - %s." % (why,))
            out("    or pass --no-evidence-reason \"<why no gate run backs this "
                "verdict>\", which is recorded on every member's review")
            return E_USAGE
        pointer = _evidence_io.pointer_for(row) if row else None
    # The carrier's one run answers for every member's deferred suites.
    deferred = deferred_refusal(assembled, plan["members"], carrier, reason,
                                None if reason else row, args.verdict, summary)
    if deferred:
        out("[audit-task] REFUSED: --verdict %s for %s - %s. Nothing "
            "written." % (args.verdict, ", ".join(ids), deferred))
        return E_USAGE
    record = _group_record(project, mpath, config, carrier, pointer, row)
    settled, refusal = finding_dispositions(args, assembled, plan["members"])
    if refusal:
        out(refusal)
        return E_USAGE
    for phase in plan["members"]:
        apply_dispositions(phase, settled)
        review = phase.get("review") if isinstance(phase.get("review"), dict) else {}
        review = dict(review, status=args.verdict)
        if args.review_outcome:
            review["outcome"] = outcome_with_tally(args.review_outcome.strip(),
                                                   review.get("findings"))
        # The reason belongs to this sign-off, as on the single-phase path.
        if reason:
            review["noEvidenceReason"] = reason
        else:
            review.pop("noEvidenceReason", None)
        if plan["accepted"]:
            review["acceptedCommits"] = [{"commit": sha, "reason": args.reason.strip()}
                                         for sha in plan["accepted"]]
        review[_fr.READ_RETURNS_FIELD] = reads[str(phase.get("id"))]
        phase["review"] = review
        phase["summary"] = summary
        phase.pop("claim", None)
        _spend_signoff(phase)
        if pointer and phase is not carrier:
            # THE CARRIER'S RUN, NAMED AS THE CARRIER'S. A member with no pointer
            # reads as done work with no run recorded, and its repair - run its own
            # gate - would re-measure the tree the one run already graded.
            phase["testEvidence"] = dict(pointer, gradedBy=carrier.get("id"))
            phase[_evidence_io.RECORD_KEY] = dict(record, gradedBy=carrier.get("id"))
    settled = _settle(assembled, set(("phase", pid) for pid in ids))
    raw_index, stub_claim = _drop_stub_claims(raw_index, ids)
    written, warnings, written_manifest, stop = _group_write(
        project, mpath, raw_index, assembled, ids, vm, out,
        index_changed=stub_claim)
    if stop is not None:
        return stop
    rows = [_journal_row(project, config, mpath, "phase.verdict",
                         "%s signed off (%s) with %s on %s: %s"
                         % (pid, args.verdict, ", ".join(ids), args.branch, summary),
                         {"phaseId": pid}) for pid in ids]
    # EVERY POINTER MOVE IS A ROW, `write_pointer`'s rule: the copy a member takes
    # is named with the run and the phase whose run it is.
    rows += [_journal_row(project, config, mpath, "phase.testEvidence",
                          "phase %s now points at %s's run %s (%s), gradedBy %s"
                          % (pid, carrier.get("id"), pointer.get("runId"),
                             pointer.get("status"), carrier.get("id")),
                          {"phaseId": pid, "runId": str(pointer.get("runId")),
                           "fromPhase": str(carrier.get("id"))})
             for pid in ids if pointer and pid != carrier.get("id")]
    effective = dict((ph.get("id"), _mio.effective_phase_status(ph))
                     for ph in plan["members"])
    commits = commit_commands(mrel, ids, sharded)
    index_note = _group_index_note(written, mpath, project, ids)
    if args.as_json:
        result = {"ok": True, "ids": ids, "branch": args.branch,
                  "verdict": args.verdict, "summary": summary,
                  "effectiveStatus": effective, "stored": settled,
                  "written": written, "commit": commits, "land": landing,
                  "gatePhase": plan["gate"],
                  "journaled": all(r.get("journaled") for r in rows),
                  "warnings": _wg.collapse_machine(warnings, written_manifest)}
        result.update(stdin_notes_key(args))
        result.update(project_basis_key(args))
        result.update(_index_dirty_key(index_note))
        out(json.dumps(result, indent=2, sort_keys=True))
        return 0
    for pid in ids:
        out("[audit-task] phase %s signed off (%s) with %s -- %s"
            % (pid, args.verdict, ", ".join(q for q in ids if q != pid),
               "now %s" % (effective[pid],) if effective[pid] in _mio.TERMINAL
               else "done once %s lands" % (args.branch,)))
    for line in _settled_lines(settled):
        out(line)
    for line in _wg.collapse(warnings, written_manifest):
        out("WARNING: " + line)
    if not all(r.get("journaled") for r in rows) \
            and any(r.get("journaledWhy") == "failed" for r in rows):
        out(_not_journaled_line(
            next(r for r in rows if r.get("journaledWhy") == "failed"),
            "every phase.verdict row"))
    if reason:
        out("  gate: none - the reason is recorded on every member's review")
    elif not pointer:
        out("  gate: %s's gate declares no entry, so the sign-off rests on review "
            "alone" % (plan["gate"],))
    else:
        others = [q for q in ids if q != plan["gate"]]
        out("  gate: the group's one run is %s's; %s %s it as %s, gradedBy %s"
            % (plan["gate"], ", ".join(others),
               "records" if len(others) == 1 else "record",
               "its own" if len(others) == 1 else "theirs", plan["gate"]))
    out("  written: %s" % ", ".join(written))
    if index_note:
        out(index_note)
    out("  commit it on %s, then land them in this order, from %s:"
        % (args.branch, project))
    for line in commits + landing:
        out("    " + line)
    return 0


def _bind_group(args, project, config, mpath, raw_index, assembled, plan, ids, vm,
                out):
    """Record each member's branch and its fork point as baseRef, and nothing of the
    verdict - the write that lets the sign-off's invariants run grade them."""
    moved, changes = [], {}
    for phase in plan["members"]:
        pid = str(phase.get("id"))
        if phase.get("branch") != args.branch:
            changes.setdefault(pid, []).append(
                {"id": pid, "field": "branch", "from": phase.get("branch"),
                 "to": args.branch})
            phase["branch"] = args.branch
            moved.append("%s.branch" % (pid,))
        if not phase.get("baseRef"):
            changes.setdefault(pid, []).append(
                {"id": pid, "field": "baseRef", "from": phase.get("baseRef"),
                 "to": plan["fork"]})
            phase["baseRef"] = plan["fork"]
            moved.append("%s.baseRef" % (pid,))
    if not moved:
        out("[audit-task] %s already bound to %s - nothing written"
            % (", ".join(ids), args.branch))
        return 0
    written, warnings, written_manifest, stop = _group_write(
        project, mpath, raw_index, assembled, ids, vm, out)
    if stop is not None:
        return stop
    # A row per member, `start`'s rule for the branch it cuts: the trail says when
    # a member was bound, to which branch, from what.
    for pid in ids:
        if pid in changes:
            _journal_row(project, config, mpath,
                         "phase.bind", "%s bound to %s, baseRef %s"
                         % (pid, args.branch, plan["fork"][:12]),
                         {"phaseId": pid, "branch": args.branch,
                          "changes": changes[pid]})
    if args.as_json:
        result = {"ok": True, "ids": ids, "branch": args.branch,
                  "baseRef": plan["fork"], "moved": moved, "written": written}
        result.update(project_basis_key(args))
        out(json.dumps(result, indent=2, sort_keys=True))
        return 0
    out("[audit-task] %s bound to %s, baseRef %s (where it left the parent): %s"
        % (", ".join(ids), args.branch, plan["fork"][:12], ", ".join(moved)))
    for line in _wg.collapse(warnings, written_manifest):
        out("WARNING: " + line)
    out("  written: %s" % ", ".join(written))
    return 0


def _print_group_plan(args, plan, ids, mrel, landing, sharded, out):
    """The group's sign-off, step by step, with the one command each step runs."""
    commits = commit_commands(mrel, ids, sharded)
    record = _plugin_cmd("manifest/audit-task.py", "signoff", ",".join(ids),
                         "--branch", args.branch)
    if args.as_json:
        result = {"ok": True, "ids": ids, "branch": args.branch,
                  "commits": [{"phaseId": p, "taskId": t, "commit": s}
                              for p, t, s in plan["commits"]],
                  "files": plan["files"], "gatePhase": plan["gate"],
                  "gateUnion": plan["union"], "gate": gate_command(mrel, plan, ids),
                  "bind": record + " --bind", "commit": commits, "land": landing}
        result.update(project_basis_key(args))
        out(json.dumps(result, indent=2, sort_keys=True))
        return 0
    out("[audit-task] group sign-off of %s on %s - the plan; nothing was written"
        % (", ".join(ids), args.branch))
    out("  1. bind - each member's branch, and baseRef %s where it left the parent, "
        "so the invariants run below grades them:" % (plan["fork"][:12],))
    out("       " + record + " --bind")
    out("  2. review - scoped by the tasks' commits; every other commit the branch "
        "carries past its fork is a member's journaled state or index commit, a "
        "merge of accounted work, or accepted below:")
    for pid, tid, sha in plan["commits"]:
        out("       %s  git show %s" % (tid, sha))
    for sha in plan["accepted"]:
        out("       accepted  %s  (%s)" % (
            (plan.get("acceptedReview") or {}).get(sha) or "git show %s" % (sha,),
            (args.reason or "").strip()))
    out("     files: %s" % (", ".join(plan["files"]) or "(none declared)",))
    out("  3. gate - one run over the union (%s), carried by %s and owning every "
        "member's files:" % (", ".join(plan["union"]) or "empty", plan["gate"]))
    out("       " + gate_command(mrel, plan, ids))
    out("  4. invariants - one run; `--all` is its one spelling over more than one "
        "phase, so read the rows for %s:" % (", ".join(ids),))
    out("       " + _plugin_cmd("governance/verify-invariants.py", mrel, "--all"))
    out("  5. record the sign-off:")
    out("       " + record + " --verdict passed|skipped --summary \"<...>\"")
    out("  6. commit it on %s:" % (args.branch,))
    for line in commits:
        out("       " + line)
    out("  7. land each phase, in this order:")
    for line in landing:
        out("       " + line)
    return 0


# --- settle: store every derived value a plan carries stale ---------------------
# The verbs store what they change an input of; a plan written before they did, or
# edited by hand since, still carries the old values, and `validate-manifest` warns
# about each one and names this verb. It is the ONE writer of a whole plan's derived
# values, under the index lock with revalidate-or-roll-back and a journal row, the
# path every mutating verb here takes - and it never runs on its own initiative: the
# warning names it, and whoever owns the plan decides when. A task's derived wide
# gate is one of those values (`_settle_wide_gates`): recording a spelling moves no
# gate, so a task stored with the fallback before it keeps the wide gate until here.
def cmd_settle(args, out):
    # `settle` takes no title, so a manifest named in the first free positional is
    # the manifest - the verb's usage line spells it `settle [manifest]`.
    _manifest_from_positional(args)
    project = _resolve_project(args)
    return _under_lock(args, project, out,
                       lambda config, mpath: _locked_settle(
                           args, project, config, mpath, out))


def _locked_settle(args, project, config, mpath, out):
    try:
        raw_index = _mio.read_json(mpath)
        assembled = _mio.load_manifest(mpath)
    except Exception as exc:
        out("[audit-task] cannot read/assemble manifest: %s" % exc)
        return E_USAGE
    vm = _validator()
    pre_findings, _w = vm.validate(assembled)
    if pre_findings:
        out("[audit-task] the manifest is already invalid -- nothing written; "
            "fix these first:")
        for line in pre_findings:
            out("FINDING: " + line)
        return E_INVALID
    only_task = getattr(args, "task", None)
    if only_task is not None and only_task not in _mio.tasks_by_id(assembled):
        out("[audit-task] settle --task: the plan holds no task %s; tasks: %s"
            % (only_task, ", ".join(
                sorted(str(k) for k in _mio.tasks_by_id(assembled))) or "(none)"))
        return E_USAGE
    # A TASK-SCOPED SETTLE TOUCHES ONE TASK'S GATE AND NOTHING ELSE: the phase
    # and bug values and the stale index stubs are the whole-plan call's, and a
    # caller that asked about one task (the drive, before it starts that task)
    # must not find another phase's shard rewritten in its tree.
    rows = _settle(assembled, None) if only_task is None else []
    gate_rows, gate_phases = _settle_wide_gates(assembled, project, only_task)
    rows = rows + gate_rows
    moved_phases = [r["id"] for r in rows if r["kind"] == "phase"] + gate_phases
    stale_stubs = _mio.stale_stubs(mpath) if only_task is None else []
    phase_ids = []
    for pid in (moved_phases + [row[0] for row in stale_stubs]):
        if pid not in phase_ids:
            phase_ids.append(pid)
    bugs_moved = any(r["kind"] == "bug" for r in rows)
    n_phases = len([p for p in (assembled.get("phases") or []) if isinstance(p, dict)])
    n_bugs = len([b for b in (assembled.get("bugs") or []) if isinstance(b, dict)])
    examined = "%d phase(s) and %d bug(s) examined" % (n_phases, n_bugs)
    if not phase_ids and not bugs_moved:
        if args.as_json:
            result = {"ok": True, "stored": [], "stubs": [], "written": [],
                      "phases": n_phases, "bugs": n_bugs}
            result.update(project_basis_key(args))
            out(json.dumps(result, indent=2, sort_keys=True))
            return 0
        if only_task is not None:
            out("[audit-task] nothing to settle -- task %s's derived wide gate "
                "does not narrow" % (only_task,))
            return 0
        out("[audit-task] nothing to settle -- %s, every stored status is the "
            "derived one, and no task's derived wide gate narrows" % (examined,))
        return 0
    paths = [mpath]
    for pid in phase_ids:
        for path in _write_paths(project, mpath, raw_index, pid):
            if path not in paths:
                paths.append(path)
    snap = _snapshot(paths)
    written = []
    try:
        if not _mio.is_sharded(raw_index):
            written = _write_add(project, mpath, raw_index, assembled, None, False)
        else:
            for pid in phase_ids:
                for rel in _write_add(project, mpath, raw_index, assembled, pid,
                                      False,
                                      index_fields=("bugs",) if bugs_moved else ()):
                    if rel not in written:
                        written.append(rel)
            if not phase_ids:
                written = _write_add(project, mpath, raw_index, assembled, None,
                                     False, index_fields=("bugs",))
    except Exception as exc:
        _restore(snap)
        out("[audit-task] write failed -- manifest restored: %s" % exc)
        return E_INVALID
    try:
        written_manifest = _mio.load_manifest(mpath)
        findings, warnings = vm.validate(written_manifest)
    except Exception as exc:
        written_manifest, findings, warnings = {}, ["cannot re-read the written "
                                                    "manifest: %s" % exc], []
    if findings:
        _restore(snap)
        out("[audit-task] REFUSED: settling would leave the manifest invalid -- "
            "every written file rolled back, nothing kept:")
        for line in findings:
            out("FINDING: " + line)
        return E_INVALID
    stubs = [pid for pid in phase_ids if pid not in moved_phases]
    changes = [{"id": r["id"], "field": r["field"], "from": r["stored"],
                "to": r["derived"]} for r in rows]
    jres = _journal_row(project, config, mpath, "plan.settle",
                        "settled %d derived value(s)%s: %s"
                        % (len(rows),
                           (" and %d stale index stub(s)" % (len(stubs),))
                           if stubs else "",
                           ", ".join("%s.%s" % (r["id"], r["field"]) for r in rows)
                           or ", ".join(stubs)),
                        {"changes": changes})
    if args.as_json:
        result = {"ok": True, "stored": rows, "stubs": stubs, "written": written,
                  "phases": n_phases, "bugs": n_bugs,
                  "warnings": _wg.collapse_machine(warnings, written_manifest)}
        result.update(jres)
        result.update(project_basis_key(args))
        out(json.dumps(result, indent=2, sort_keys=True))
        return 0
    out("[audit-task] settled -- %s; %d stored value(s) moved to the derived one"
        % (examined, len(rows)))
    for line in _settled_lines(rows):
        out(line)
    for pid in stubs:
        out("  index stub %s re-mirrored from its shard" % (pid,))
    for line in _wg.collapse(warnings, written_manifest):
        out("WARNING: " + line)
    if not jres.get("journaled") and jres.get("journaledWhy") == "failed":
        out(_not_journaled_line(jres, "the plan.settle row"))
    out("  written: %s" % ", ".join(written))
    return 0


# --- couple / uncouple: meta.coupling, an index-only write ----------------------
# THE ENTRY `_manifest_phases._check_coupling` ALREADY GRADES: `{test, sources,
# basis: {runId, head, phases}, learnedAt}`, one entry per `test` -- a second
# entry for the same test is the validator's own duplicate-test finding, so
# `couple` widens an existing entry's `sources` rather than appending a
# second one, and never invents a shape the checker does not already accept.
#
# THESE TWO READS STAY OUT OF EVERY OTHER VERB'S CLOSURE. `vf6` derives what a
# verb reads by walking the call graph from its door, so a helper this pair
# calls that also read `args.sources` from `add` or `scope` would put
# `sources` in both derived sets at once and the table could not describe
# both truthfully. `_coupling_test_refusal` and `_coupling_sources_refusal`
# take plain values, never `args`, for the same reason `_files_refusal` does;
# `_locked_couple`, `_locked_couple_caught` (reached only through
# `_locked_couple`) and `_locked_uncouple` are the only functions that read
# `args.test` / `args.sources` / `args.basis_run` / `args.basis_head` /
# `args.phases` / `args.caught` at all, the way `retarget`'s own `--gate-set`/`--gate-drop`
# pair stayed inside `_retarget_gate_contradiction` and `_retarget_gate_now`.
def _coupling_test_refusal(test, verbs="couple/uncouple", what="a coupling"):
    """Whether `--test <path>` names something a coupling can be about, or
    None. The same two readings `tests.add` and a suite path already share
    (`_rules.tests_add_path`, `_phases.is_suite_path`) -- a coupling is a
    file a runner ran, never free prose. `mute`/`unmute` ask the same
    question of the same flag, so `verbs` and `what` only change the words."""
    if not test:
        return ("[audit-task] %s needs --test <path>" % (verbs,))
    if _rules.tests_add_path(test) is None or not _phases.is_suite_path(test):
        return ("[audit-task] --test %r does not read as a suite path this "
                "project already recognises a test by (`tests_add_path` and "
                "`is_suite_path` both have to accept it) -- %s names "
                "a file a runner ran, not a sentence about one" % (test, what))
    return None


def _coupling_sources_refusal(sources):
    """Whether every `--sources` value is a path `tests_add_path` accepts, or
    the refusal naming the ones that are not."""
    bad = [s for s in sources if _rules.tests_add_path(s) is None]
    if not bad:
        return None
    return ("[audit-task] --sources names %s that does not read as a path -- "
            "each source is a file the test failed alongside, not free prose"
            % (_output.some_of(bad, render=repr),))


def _coupling_phases_refusal(phases, phase_ids):
    """Whether every `--phases` value names a phase this plan actually
    holds, or the refusal naming the ones that do not. Stored unchecked,
    a typo would sit in `meta.coupling` forever with no rule grading it
    after the fact."""
    bad = [p for p in phases if p not in phase_ids]
    if not bad:
        return None
    return ("[audit-task] --phases names %s that %s not a phase id in this "
            "plan" % (_output.some_of(bad, render=repr),
                     "is" if len(bad) == 1 else "are"))


def cmd_couple(args, out):
    _manifest_from_positional(args)
    project = _resolve_project(args)
    if not os.path.isdir(project):
        out("[audit-task] not a directory: %s" % project)
        return E_USAGE
    return _under_lock(args, project, out,
                       lambda config, mpath: _locked_couple(
                           args, project, config, mpath, out))


def _locked_couple(args, project, config, mpath, out):
    """Learn (or widen) one `meta.coupling` entry, under lock.

    THE THREE REQUIRED FLAGS ARE THE ENTRY'S OWN REQUIRED FIELDS, asked in the
    same order `_check_coupling` grades them in: `--test`, `--sources`, then
    `--basis-run` -- a coupling with no source names nothing this test is
    coupled to, and one with no run id points at nothing, the exact reason
    `_check_coupling`'s own docstring gives for requiring `basis.runId`.

    `--basis-run` IS LOOKED UP, NEVER TRUSTED AS TYPED, `_failing_from_lookup`'s
    own reason: `_evidence_io.row_by_run` is the one answer this project keeps
    to "does a run with this id exist", and reading structure into the string
    here would be a second, silently different answer to a question that
    lookup already settles.

    WIDENED, NEVER SILENTLY REPLACED: a test already coupled gets its
    `sources` UNIONED with the ones just named, `basis` and `learnedAt` left
    exactly as the first call wrote them -- so the entry records what first
    taught the coupling and grows only the list of what it now covers, the
    same shape `_check_coupling`'s docstring reads a widened entry as ("each
    test should carry ONE entry with every source it is coupled to"). A
    re-couple's own `--basis-run`/`--basis-head`/`--phases` are still
    validated (a re-couple with a bad basis is still refused), but never
    written over the first call's basis.

    `--basis-head` IS ASKED OF GIT, not trusted as typed: refused when git
    can be asked and says no, written and reported unverified when it
    cannot be asked at all (no git, a shallow clone) -- `--commit`'s own
    rule, reused rather than re-derived. `--phases` is checked against the
    plan this call is writing into, refused by name when an id is not a
    phase this plan holds.

    `--caught` IS THE OTHER SPELLING, handed to `_locked_couple_caught`
    before any learning flag is read.
    """
    test = (args.test or "").strip()
    refusal = _coupling_test_refusal(test)
    if refusal:
        out(refusal)
        return E_USAGE
    if args.caught is not None:
        return _locked_couple_caught(args, test, project, config, mpath, out)
    sources = _split_csv(args.sources)
    if not sources:
        out("[audit-task] couple needs --sources <path,path> -- a coupling "
            "with no source names nothing this test is coupled to")
        return E_USAGE
    refusal = _coupling_sources_refusal(sources)
    if refusal:
        out(refusal)
        return E_USAGE
    run_id = (args.basis_run or "").strip()
    if not run_id:
        out("[audit-task] couple needs --basis-run <runId> -- a coupling "
            "says what taught it, and a run id is the pointer")
        return E_USAGE
    head = (args.basis_head or "").strip()
    if not head:
        out("[audit-task] couple needs --basis-head <sha> -- the HEAD the "
            "run examined, so a later mismatch has a real answer to compare "
            "against")
        return E_USAGE
    if not _SHA_SHAPE.match(head):
        out("[audit-task] --basis-head %r is not a commit SHA (7-40 hex "
            "characters) -- the same object-id shape `--commit` requires, "
            "so a later mismatch has a real SHA to compare against, not a "
            "name that goes on resolving to whatever it points at later"
            % (head,))
        return E_USAGE
    row, refusal = _ledger_run(
        project, mpath, "--basis-run", run_id,
        "a coupling names the recorded full run that taught it")
    if refusal:
        out(refusal)
        return E_USAGE
    # THE SAME ASK `done --commit` MAKES, reused rather than re-derived
    # (`_commit_git_note`'s own reason): refused when git can be asked and
    # says no, written and reported unverified when it cannot be asked at
    # all (no git, a shallow clone) -- an unasked question is not a clean
    # trail, but it is not a fabricated SHA either.
    git_root = os.path.abspath(os.path.join(project,
                                            (config or {}).get("gitRoot") or "."))
    refusal, unverified = _commit_git_note(git_root, head)
    if refusal:
        out(refusal)
        return E_USAGE
    phases = _split_csv(args.phases)

    plan = _read_plan(mpath, out)
    if isinstance(plan, int):
        return plan
    raw_index, assembled, vm = plan
    phase_ids = set(p.get("id") for p in (assembled.get("phases") or [])
                    if isinstance(p, dict))
    refusal = _coupling_phases_refusal(phases, phase_ids)
    if refusal:
        out(refusal)
        return E_USAGE
    meta = dict(assembled.get("meta") or {})
    coupling = [dict(e) for e in (meta.get("coupling") or [])
               if isinstance(e, dict)]
    idx = next((i for i, e in enumerate(coupling) if e.get("test") == test),
               None)
    if idx is None:
        entry = {"test": test, "sources": sources,
                 "basis": {"runId": run_id, "head": head, "phases": phases},
                 "learnedAt": _utc_stamp.utc_stamp()}
        coupling.append(entry)
        summary = "%s coupled to %s (basis %s)" % (
            test, ", ".join(sources), run_id)
    else:
        was = list(coupling[idx].get("sources") or [])
        merged = list(was)
        for s in sources:
            if s not in merged:
                merged.append(s)
        coupling[idx]["sources"] = merged
        entry = coupling[idx]
        summary = "%s widened: sources %s -> %s (learnedAt kept)" % (
            test, was, merged)
    meta["coupling"] = coupling
    assembled["meta"] = meta

    wrote = _write_plan(project, mpath, raw_index, assembled, vm, [],
                        "the coupling", out, index_fields=("meta",))
    if isinstance(wrote, int):
        return wrote
    written, written_manifest, warnings = wrote
    jres = _journal_row(project, config, mpath, "coupling.learned", summary,
                        {"field": test, "to": entry.get("sources"),
                         "runId": run_id, "commit": head})
    index_note = _index_dirty_note(written, mpath, project, None)
    if args.as_json:
        result = {"ok": True, "test": test, "entry": entry,
                  "written": written, "commitVerified": unverified is None}
        out(_json_tail(result, args, jres, warnings, written_manifest,
                       index_note))
        return 0
    out("[audit-task] %s" % (summary,))
    if unverified:
        out(unverified)
    _report_tail(out, jres, "coupling.learned", warnings, written_manifest,
                written, index_note)
    return 0


def _ledger_run(project, mpath, flag, run_id, why):
    """`(row, refusal)` for the recorded run `run_id` names -- exactly one is
    not None. `why` ends the refusal for a run neither place holds.

    The run is looked for in the ledger AND in the records of the plan at
    `mpath` - the plan this verb was handed, never the one the config names
    - and a refusal names both places it looked
    (`_evidence_io.run_not_found`).

    A LOST LINE IS NAMED, NEVER READ AS ABSENCE. `read_rows` skips a line it
    cannot parse and counts it, and names a plan file that would not read; a
    run not found among what was read may be in exactly that, so the refusal
    says which file could not be read in full rather than asserting the run
    was never recorded."""
    try:
        read = _evidence_io.read_rows(project, manifest_path=mpath)
    except Exception as exc:
        return None, ("[audit-task] %s %s: the recorded runs - the evidence "
                      "ledger and the plan's records - could not be read (%s)"
                      % (flag, run_id, exc))
    row = _evidence_io.row_by_run(read.get("rows") or [], run_id)
    if row is not None:
        return row, None
    said = _evidence_io.run_not_found(project, read, mpath, run_id)
    if _evidence_io.lost_in_read(project, read):
        return None, "[audit-task] %s %s: %s" % (flag, run_id, said)
    return None, "[audit-task] %s %s: %s -- %s" % (flag, run_id, said, why)


def _caught_refusal(row, run_id, test, listing):
    """Why the evidence row `run_id` names cannot be a catch of `test`, or
    None. A catch is a THIRD-PLACE run (scope `full`) whose runner named
    `test` as failing on a step no mute excused. That reading is
    `_evidence_io.named_failing_suites`, the one a fix task's
    `--failing-from` gate and the gate runner take, so a tail excerpt and a
    quarantined step are refused here for the reason they are refused there.
    Its `ts` must read as a moment through `_evidence_io.stamp_moment`, the
    one moment read the ledger orders its rows by, so a date-only stamp is
    placed here where the ledger places it.

    WHETHER `test` IS ONE OF THE NAMED SUITES is `_evidence_io.listed_by`:
    a runner may print a suite relative to its own directory while the
    coupling spells it from the repository root. The catch is still written
    under `test`, the plan's key, never under the runner's spelling.

    A ROW LISTING `test` AS ITS OWN SELECTION MISS IS NO CATCH OF IT
    (`_evidence_io.own_miss`, pinned through `listing`, `full-gate.py`'s
    reading): that row says no derived gate ran the suite, so no coupling
    caught anything in it."""
    if row.get("scope") != _evidence_io.FULL_SCOPE:
        return ("[audit-task] --caught %s is a run of scope %r, not %r -- "
                "only a third-place run is a catch the coupling earned; a "
                "phase or task run is the kind of run that taught it"
                % (run_id, row.get("scope"), _evidence_io.FULL_SCOPE))
    named = _evidence_io.named_failing_suites(row.get("steps"))
    if not _evidence_io.listed_by(test, named):
        return ("[audit-task] --caught %s does not name %s as failing on a "
                "step whose runner named its failing suites and no mute "
                "excused (it named: %s) -- a tail excerpt or a quarantined "
                "failure is not a catch"
                % (run_id, test, ", ".join(named) if named else "none"))
    # THE KEY AND EVERY SPELLING OF IT THE RUNNER PRINTED, as `full-gate.py`
    # asks with the coupled key and the spelling that resolved to it - so a
    # miss the row recorded under the runner's spelling withholds the catch
    # here exactly as it does there, even where git cannot pin that spelling.
    own = _evidence_io.own_miss(
        row, [test] + [s for s in named if _evidence_io.listed_by(test, [s])],
        listing)
    if own is not None:
        return ("[audit-task] --caught %s lists %s as its own selection miss "
                "(selectionMiss names %s) -- no derived gate ran that suite, "
                "so no coupling caught anything in it; full-gate.py credits "
                "no catch from this row either" % (run_id, test,
                                                   own.get("test")))
    if _evidence_io.stamp_moment(row.get("ts")) is None:
        return ("[audit-task] --caught %s carries ts %r, which does not read "
                "as a moment, so there is nothing to record as lastCaught"
                % (run_id, row.get("ts")))
    return None


def _caught_ambiguity(row, run_id, test, keys):
    """Why the run cannot pin its failure on `test` among the plan's coupled
    `keys`, or None. Asked after `_caught_refusal` has found a named suite
    `listed_by` reads as `test`.

    EVERY SPELLING THE RUNNER NAMED FOR `test` IS RESOLVED AGAINST EVERY
    COUPLED KEY (`_evidence_io.resolve_named`), and one that pins to `test`
    alone is the catch. A spelling that also fits another coupled key - a
    bare `test_c.py` beside two `*/test_c.py` couplings - cannot say which
    one failed, and crediting both would reset the age of the coupling that
    caught nothing; so it credits neither, `full-gate.py`'s own reading."""
    named = _evidence_io.named_failing_suites(row.get("steps"))
    reasons = []
    for spelling in named:
        if not _evidence_io.listed_by(test, [spelling]):
            continue
        key, why = _evidence_io.resolve_named(spelling, keys)
        if key == test:
            return None
        reasons.append(why)
    return ("[audit-task] --caught %s: no suite the run named pins to %s "
            "alone among the coupled tests (%s) -- a failure the name cannot "
            "place on one coupling is credited to none"
            % (run_id, test, "; ".join(reasons) or "nothing named it"))


def _locked_couple_caught(args, test, project, config, mpath, out):
    """Set one coupled test's `lastCaught` from a named third-place failure,
    under lock.

    A CATCH NEVER CREATES OR RESHAPES A COUPLING: a test with no entry is
    refused, the learning flags are refused beside `--caught`, and only
    `lastCaught` is written. The run is LOOKED UP through
    `_evidence_io.row_by_run`, `--basis-run`'s own reason.

    NEWEST ONLY, AND IDEMPOTENT. `lastCaught` is the newest catch, so a
    well-formed catch at or before the recorded one -- an older run imported
    late, or the same run replayed by a retry -- writes nothing and adds no
    journal row, and still exits 0 saying so: the fact it offers is already
    covered. Both sides are compared as MOMENTS through
    `_evidence_io.stamp_moment`, the ledger's own moment read, never as
    text, because an offset against `Z` or a fractional second
    sorts differently as a string than in time. A recorded `lastCaught` no
    parser reads is replaced by the catch offered, which does read.
    """
    run_id = (args.caught or "").strip()
    if not run_id:
        out("[audit-task] --caught needs a runId -- the full run that named "
            "this test as failing")
        return E_USAGE
    extra = [flag for flag, value in (
        ("--sources", args.sources), ("--basis-run", args.basis_run),
        ("--basis-head", args.basis_head), ("--phases", args.phases))
        if value is not None]
    if extra:
        out("[audit-task] --caught records a catch and changes nothing else "
            "on the entry, so it takes none of %s" % (", ".join(extra),))
        return E_USAGE
    row, refusal = _ledger_run(
        project, mpath, "--caught", run_id,
        "a catch names the full run that caught it")
    if refusal:
        out(refusal)
        return E_USAGE
    refusal = _caught_refusal(row, run_id, test,
                              _evidence_io.suite_listing(project))
    if refusal:
        out(refusal)
        return E_USAGE
    ts = str(row.get("ts"))

    plan = _read_plan(mpath, out)
    if isinstance(plan, int):
        return plan
    raw_index, assembled, vm = plan
    meta = dict(assembled.get("meta") or {})
    coupling = [dict(e) for e in (meta.get("coupling") or [])
               if isinstance(e, dict)]
    idx = next((i for i, e in enumerate(coupling) if e.get("test") == test),
               None)
    if idx is None:
        out("[audit-task] couple --caught: %r carries no meta.coupling entry "
            "-- a catch is recorded against a coupling, never in place of "
            "one; learn it with --sources/--basis-run/--basis-head first"
            % (test,))
        return E_USAGE
    refusal = _caught_ambiguity(row, run_id, test,
                                [e.get("test") for e in coupling
                                 if e.get("test")])
    if refusal:
        out(refusal)
        return E_USAGE
    was = coupling[idx].get("lastCaught")
    was_at = _evidence_io.stamp_moment(was)
    if was_at is not None and was_at >= _evidence_io.stamp_moment(ts):
        if args.as_json:
            out(json.dumps({"ok": True, "test": test,
                            "entry": coupling[idx], "written": [],
                            "unchanged": True}, sort_keys=True))
            return 0
        out("[audit-task] %s: lastCaught already records a newer or the same "
            "catch (%s; run %s ran at %s) -- nothing written, since "
            "lastCaught is the newest catch and never moves back"
            % (test, was, run_id, ts))
        return 0
    coupling[idx]["lastCaught"] = ts
    entry = coupling[idx]
    meta["coupling"] = coupling
    assembled["meta"] = meta

    wrote = _write_plan(project, mpath, raw_index, assembled, vm, [],
                        "the catch", out, index_fields=("meta",))
    if isinstance(wrote, int):
        return wrote
    written, written_manifest, warnings = wrote
    summary = "%s caught by run %s: lastCaught %s -> %s" % (
        test, run_id, was or "(never)", ts)
    jres = _journal_row(project, config, mpath, "coupling.caught", summary,
                        {"field": test, "from": was, "to": ts,
                         "runId": run_id})
    index_note = _index_dirty_note(written, mpath, project, None)
    if args.as_json:
        result = {"ok": True, "test": test, "entry": entry,
                  "written": written}
        out(_json_tail(result, args, jres, warnings, written_manifest,
                       index_note))
        return 0
    out("[audit-task] %s" % (summary,))
    _report_tail(out, jres, "coupling.caught", warnings, written_manifest,
                written, index_note)
    return 0


def cmd_uncouple(args, out):
    _manifest_from_positional(args)
    project = _resolve_project(args)
    if not os.path.isdir(project):
        out("[audit-task] not a directory: %s" % project)
        return E_USAGE
    return _under_lock(args, project, out,
                       lambda config, mpath: _locked_uncouple(
                           args, project, config, mpath, out))


def _locked_uncouple(args, project, config, mpath, out):
    """Drop one `meta.coupling` entry by `--test <path>`, under lock. Refused,
    exit 2, when the test carries no entry -- an uncouple of a test nothing
    coupled would otherwise be a no-op reporting success."""
    test = (args.test or "").strip()
    refusal = _coupling_test_refusal(test)
    if refusal:
        out(refusal)
        return E_USAGE
    plan = _read_plan(mpath, out)
    if isinstance(plan, int):
        return plan
    raw_index, assembled, vm = plan
    meta = dict(assembled.get("meta") or {})
    coupling = [dict(e) for e in (meta.get("coupling") or [])
               if isinstance(e, dict)]
    idx = next((i for i, e in enumerate(coupling) if e.get("test") == test),
               None)
    if idx is None:
        out("[audit-task] uncouple: %r carries no meta.coupling entry -- "
            "nothing to drop" % (test,))
        return E_USAGE
    entry = coupling.pop(idx)
    meta["coupling"] = coupling
    assembled["meta"] = meta

    wrote = _write_plan(project, mpath, raw_index, assembled, vm, [],
                        "the uncoupling", out, index_fields=("meta",))
    if isinstance(wrote, int):
        return wrote
    written, written_manifest, warnings = wrote
    jres = _journal_row(project, config, mpath, "coupling.dropped",
                        "%s uncoupled from %s" % (
                            test, ", ".join(entry.get("sources") or [])),
                        {"field": test, "from": entry.get("sources")})
    index_note = _index_dirty_note(written, mpath, project, None)
    if args.as_json:
        result = {"ok": True, "test": test, "dropped": entry,
                  "written": written}
        out(_json_tail(result, args, jres, warnings, written_manifest,
                       index_note))
        return 0
    out("[audit-task] %s uncoupled" % (test,))
    _report_tail(out, jres, "coupling.dropped", warnings, written_manifest,
                written, index_note)
    return 0


# --- bug-add: the bug `commands/bug.md` spells, written by a verb ---------------
# `/audit:bug add` used to hand-edit `bugs[]` after asking `next-id bug` for the
# id, so the step-3 shape was a paragraph the model re-typed on every report and
# nothing checked that every key reached the file. The shape is a tuple here,
# written in this order, every key present -- the unset links as null, which is
# how a reader tells "not materialized yet" from "this writer forgot the key".
_BUG_TEMPLATE_KEYS = ("id", "title", "status", "severity", "reportedAt",
                      "reportedBy", "description", "repro", "expected",
                      "actual", "files", "taskId", "fixedIn", "notes")


def cmd_bug_add(args, out):
    project = _resolve_project(args)
    if not os.path.isdir(project):
        out("[audit-task] not a directory: %s" % project)
        return E_USAGE
    return _under_lock(args, project, out,
                       lambda config, mpath: _locked_bug_add(
                           args, project, config, mpath, out))


def _taskless_bug_line(bug_id):
    """What a verb that wrote a bug no task holds says about committing it
    (`_invariants.owned_index` is what makes it true)."""
    return ("  no task holds %s: the next commit that carries the plan from "
            "this checkout carries its row" % (bug_id,))


def _locked_bug_add(args, project, config, mpath, out):
    """Append one bug to `bugs[]`, under lock, in `_BUG_TEMPLATE_KEYS`' shape.

    THE REQUIRED ANSWERS ARE REFUSED BEFORE THE READ: a title, a severity in
    the words a finding takes (`_phases.FINDING_SEVERITY`, which the schema
    says a bug's severity is consistent with) and a description. `--files`,
    `--repro`, `--expected` and `--actual` may be absent -- `commands/bug.md`
    allows an empty `files`, and a report can know what happened before it
    knows how to make it happen again -- and an absent one is written as the
    empty list or null, never left out.

    THE WORDS ARE WRITTEN AS PASSED. `resolve_briefs` has already read `-`
    off stdin and refused a shell-eaten gap; nothing here trims or rewraps
    the operator's text, because a bug's repro is quoted verbatim into the
    fix task `/audit:bug fix` materializes.

    THE CI CADENCE'S REPORTER IS A MARK, NOT A NAME. The CI job's own status
    step sets a bug carrying `_status_facts.CI_BUG_REPORTER` aside, so
    `--reported-by` may not write it; `--ci-run <run> --phase <P>` writes it,
    and only for a run that phase's `ci` records red (`_ci_run_bug_refusal`).

    INDEX-ONLY: `bugs` lives in the index, so no shard is touched.
    """
    title = args.title or ""
    if not title.strip():
        out("[audit-task] bug-add needs a title: bug-add \"<title>\"")
        return E_USAGE
    severity = (args.severity or "").strip()
    if severity not in _phases.FINDING_SEVERITY:
        out("[audit-task] bug-add needs --severity %s, got %r"
            % ("|".join(_phases.FINDING_SEVERITY), args.severity))
        return E_USAGE
    description = args.description or ""
    if not description.strip():
        out("[audit-task] bug-add needs --description TEXT -- a bug with no "
            "description is a title nobody can triage")
        return E_USAGE
    files = _split_csv(args.files)
    bad = _path_problems(files)
    if bad:
        out("[audit-task] --files names the suspected repository-relative "
            "files, and %s" % ("; ".join(bad),))
        return E_USAGE
    now = _utc_stamp.utc_stamp()
    ado, refusal = _imported_link(args.ado, "--ado", "origin", "lastSyncedAt",
                                  now)
    if refusal is None:
        parent, refusal = _imported_link(args.ado_parent, "--ado-parent",
                                         "source", "observedAt", now)
    if refusal:
        out(refusal)
        return E_USAGE
    refusal = _reporter_refusal(args)
    if refusal:
        out(refusal)
        return E_USAGE

    plan = _read_plan(mpath, out)
    if isinstance(plan, int):
        return plan
    raw_index, assembled, vm = plan
    if args.ci_run is not None:
        refusal = _ci_run_bug_refusal(assembled, args.ci_run, args.phase)
        if refusal:
            out(refusal)
            return E_USAGE
    if ado is not None:
        holders = _ado_linked(assembled, ado["id"])
        if holders:
            out("[audit-task] --ado: work item %s is already linked by %s - a "
                "card the plan already holds is not imported twice. Nothing "
                "written." % (ado["id"], ", ".join(holders)))
            return E_USAGE
    bug_id = _id_shape.next_bug_id(assembled, _mint_suffix(mpath, assembled))
    values = {"id": bug_id, "title": title, "status": "open",
              "severity": severity, "reportedAt": now,
              "reportedBy": (_status_facts.CI_BUG_REPORTER
                             if args.ci_run is not None else args.reported_by),
              "description": description,
              "repro": args.repro, "expected": args.expected,
              "actual": args.actual, "files": files, "taskId": None,
              "fixedIn": None, "notes": None}
    bug = dict((key, values[key]) for key in _BUG_TEMPLATE_KEYS)
    # Present only when passed: an ABSENT `adoParent` falls through to the
    # plan's default parent and `null` declares "under nothing", which an
    # import is not entitled to declare on the operator's behalf.
    if ado is not None:
        bug["ado"] = ado
    if parent is not None:
        bug["adoParent"] = parent
    assembled["bugs"] = list(assembled.get("bugs") or []) + [bug]

    wrote = _write_plan(project, mpath, raw_index, assembled, vm, [],
                        "the bug", out, index_fields=("bugs",))
    if isinstance(wrote, int):
        return wrote
    written, written_manifest, warnings = wrote
    summary = "%s reported (%s): %s" % (bug_id, severity, title)
    jres = _journal_row(project, config, mpath, "bug.add", summary,
                        {"field": bug_id, "to": "open"})
    index_note = _index_dirty_note(written, mpath, project, None)
    if args.as_json:
        result = {"ok": True, "bugId": bug_id, "bug": bug,
                  "written": written}
        out(_json_tail(result, args, jres, warnings, written_manifest,
                       index_note))
        return 0
    out("[audit-task] %s" % (summary,))
    out("  next: /audit:bug fix %s when it is ready to be worked" % (bug_id,))
    out(_taskless_bug_line(bug_id))
    _report_tail(out, jres, "bug.add", warnings, written_manifest, written,
                 index_note)
    return 0


def _reporter_refusal(args):
    """The refusal of a reporter `bug-add` may not write as asked, or None:
    the CI cadence's reporter through `--reported-by` (a mark the CI job's
    own status step sets aside, so a hand-filed bug may not carry it), and
    `--ci-run` with no `--phase` or beside `--reported-by`."""
    reporter = _status_facts.CI_BUG_REPORTER
    if args.ci_run is None:
        if (args.reported_by or "").strip() == reporter:
            return ("[audit-task] --reported-by %r is reserved: it marks the "
                    "bug an earlier release's CI cadence filed for a red run, "
                    "which the CI job's own status step sets aside, so a bug "
                    "filed by hand may not carry it. Name who found the "
                    "bug, or leave "
                    "--reported-by out. Nothing written." % (reporter,))
        return None
    if not str(args.ci_run).strip():
        return "[audit-task] --ci-run needs the run id. Nothing written."
    if args.reported_by is not None:
        return ("[audit-task] --ci-run writes the CI cadence's own reporter, "
                "so --reported-by cannot be given beside it. Nothing written.")
    if not (args.phase or "").strip():
        return ("[audit-task] --ci-run %s needs --phase <P>, the phase whose "
                "ci records that run. Nothing written." % (args.ci_run,))
    return None


def _ci_run_bug_refusal(plan, run_id, phase_id):
    """Why `bug-add --ci-run <run_id> --phase <phase_id>` may not write the CI
    cadence's reporter, or None: the phase must be in `plan` and its `ci` must
    record that run with a conclusion in `_status_facts.CI_RED` - the record
    `full-gate.py --ci-run` writes from GitHub's answer before it files the
    bug. So the mark is only ever on a bug about a run CI really failed."""
    phases = [p for p in plan.get("phases") or []
              if isinstance(p, dict) and str(p.get("id")) == str(phase_id)]
    if not phases:
        return ("[audit-task] --ci-run %s: the plan holds no phase %s. Nothing "
                "written." % (run_id, phase_id))
    record = phases[0].get("ci")
    record = record if isinstance(record, dict) else {}
    if (str(record.get("runId") or "") == str(run_id).strip()
            and record.get("conclusion") in _status_facts.CI_RED):
        return None
    held = ("no ci at all" if not record else "run %s, %s" % (
        record.get("runId") or "with no id",
        record.get("conclusion") or "not reported"))
    return ("[audit-task] --ci-run %s: phase %s's ci records no red run %s "
            "(it holds %s), so the CI cadence's reporter is not written. "
            "`full-gate.py --ci-run %s --phase %s` records the run. "
            "Nothing written." % (run_id, phase_id, run_id, held,
                                  run_id, phase_id))


def _imported_link(raw, flag, provenance, moment, now):
    """`(link, refusal)` for an `--ado` / `--ado-parent` JSON object, or
    `(None, None)` when the flag was not passed.

    The card's own facts come from the caller - its integer `id`, and `url`,
    `type`, `title` as the board answered them. The provenance word and the
    moment are the verb's: the link says it was IMPORTED, and `moment` is
    stamped with `now` unless the caller read one off the board. A different
    provenance word is refused rather than overwritten, since this door only
    ever imports.
    """
    if raw is None:
        return None, None
    try:
        link = json.loads(raw)
    except ValueError as exc:
        return None, ("[audit-task] %s takes a JSON object such as "
                      "'{\"id\": 42, \"url\": \"...\"}': %s" % (flag, exc))
    if not isinstance(link, dict):
        return None, "[audit-task] %s takes a JSON object, got %s" % (
            flag, type(link).__name__)
    ident = link.get("id")
    if isinstance(ident, bool) or not isinstance(ident, int) or ident < 1:
        return None, ("[audit-task] %s needs the work item's integer `id`, got "
                      "%r" % (flag, ident))
    if link.get(provenance) not in (None, "imported"):
        return None, ("[audit-task] %s: `%s` is the verb's to write, and it "
                      "writes `imported` - got %r" % (flag, provenance,
                                                      link.get(provenance)))
    link[provenance] = "imported"
    link[moment] = link.get(moment) or now
    return link, None


def _ado_linked(assembled, ident):
    """The ids of every record whose `ado.id` is `ident` - live phases, tasks,
    bugs and the parked proposals' payloads alike, the set `/audit:sync pull`
    dedups against."""
    found = []

    def walk(node):
        if isinstance(node, dict):
            link = node.get("ado")
            if isinstance(link, dict) and link.get("id") == ident:
                found.append(str(node.get("id") or "a record"))
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)
    walk(assembled)
    return found


# --- bug-close: the three closing words, written by a verb ----------------------
# `/audit:bug close` set `status` and `notes` with a hand edit and nothing
# journaled it. The verb writes both, refuses a close the bug cannot take, and
# records `bug.close` with the move and the reason.
_BUG_CLOSE_WORDS = ("wontfix", "not_a_bug", "fixed")
_BUG_CLOSED = ("fixed", "wontfix", "not_a_bug")


def cmd_bug_close(args, out):
    project = _resolve_project(args)
    if not os.path.isdir(project):
        out("[audit-task] not a directory: %s" % project)
        return E_USAGE
    return _under_lock(args, project, out,
                       lambda config, mpath: _locked_bug_close(
                           args, project, config, mpath, out))


def _locked_bug_close(args, project, config, mpath, out):
    """Close one bug, under lock: `status`, the reason as `notes`, and
    `fixedIn` for a `fixed` close given `--commit`.

    REFUSED, EXIT 2, before anything is read off disk: a missing or unknown
    word, a missing reason, and a `--commit` beside a close that changed
    nothing. Then, off the plan: no such bug, a bug already closed, and a bug
    whose fix task is running - that task's commit is what closes it.

    THE REASON IS WRITTEN AS PASSED, appended to `notes` on a line of its own
    when the bug already carries one, so an earlier note is never lost.
    """
    bug_id = (args.title or "").strip()
    word = (args.status or "").strip()
    reason = args.reason or ""
    if not bug_id:
        out("[audit-task] bug-close needs a bug id: bug-close <bugId> "
            "--status %s --reason TEXT" % ("|".join(_BUG_CLOSE_WORDS),))
        return E_USAGE
    if word not in _BUG_CLOSE_WORDS:
        out("[audit-task] bug-close needs --status %s, got %r - the three are "
            "different answers, so none is assumed"
            % ("|".join(_BUG_CLOSE_WORDS), args.status))
        return E_USAGE
    if not reason.strip():
        out("[audit-task] bug-close needs --reason TEXT - the one-line "
            "justification is the record of why it closed")
        return E_USAGE
    if args.commit and word != "fixed":
        out("[audit-task] --commit records `fixedIn`, which only a `fixed` "
            "close has; a %s close changed nothing to point at" % (word,))
        return E_USAGE
    plan = _read_plan(mpath, out)
    if isinstance(plan, int):
        return plan
    raw_index, assembled, vm = plan
    bugs = [dict(b) if isinstance(b, dict) else b
            for b in (assembled.get("bugs") or [])]
    idx = next((i for i, b in enumerate(bugs)
                if isinstance(b, dict) and b.get("id") == bug_id), None)
    if idx is None:
        out("[audit-task] bug-close: %s names no bug of this plan. Nothing "
            "written." % (bug_id,))
        return E_USAGE
    bug = bugs[idx]
    was = _mio.effective_bug_status(bug, _mio.tasks_by_id(assembled))
    if was in _BUG_CLOSED:
        out("[audit-task] bug-close: %s is already %s. Nothing written."
            % (bug_id, was))
        return E_USAGE
    owner = _mio.tasks_by_id(assembled).get(bug.get("taskId")) \
        if bug.get("taskId") else None
    if isinstance(owner, dict) and owner.get("status") == "in_progress":
        out("[audit-task] bug-close: %s is being fixed by %s, which is "
            "running - finish or unblock it through /audit:run first; its "
            "commit is what closes the bug. Nothing written."
            % (bug_id, owner.get("id")))
        return E_USAGE
    stored = bug.get("status")
    bug["status"] = word
    bug["notes"] = ("%s\n%s" % (bug["notes"], reason)) if bug.get("notes") \
        else reason
    if args.commit:
        bug["fixedIn"] = args.commit
    bugs[idx] = bug
    assembled["bugs"] = bugs

    wrote = _write_plan(project, mpath, raw_index, assembled, vm, [],
                        "the close", out, index_fields=("bugs",))
    if isinstance(wrote, int):
        return wrote
    written, written_manifest, warnings = wrote
    summary = "%s closed %s (was %s): %s" % (bug_id, word, stored, reason)
    jres = _journal_row(project, config, mpath, "bug.close", summary,
                        {"field": bug_id, "from": stored, "to": word,
                         "reason": reason})
    index_note = _index_dirty_note(written, mpath, project, None)
    if args.as_json:
        result = {"ok": True, "bugId": bug_id, "bug": bug, "written": written}
        out(_json_tail(result, args, jres, warnings, written_manifest,
                       index_note))
        return 0
    out("[audit-task] %s" % (summary,))
    if owner is None:
        out(_taskless_bug_line(bug_id))
    _report_tail(out, jres, "bug.close", warnings, written_manifest, written,
                 index_note)
    return 0


# --- reindex: fileIndex re-derived from the shards ------------------------------
# `fileIndex` lives in the index and the `files` it mirrors live in the shards,
# so a shard edited by hand parts from the index and nothing said so before
# sign-off. `add` and `scope` keep the pair for the tasks they write; this is
# the verb for everything else - one derivation over every live task, under the
# lock, revalidated, journaled.
def cmd_reindex(args, out):
    # `reindex` takes no id, so a manifest named in the first free positional
    # is the manifest - `settle`'s shape.
    _manifest_from_positional(args)
    project = _resolve_project(args)
    return _under_lock(args, project, out,
                       lambda config, mpath: _locked_reindex(
                           args, project, config, mpath, out))


def derived_file_index(assembled):
    """`fileIndex` as the live tasks' `files` say it is, keyed by the path
    without its line suffix.

    ORDER IS KEPT where it can be: a row whose claimants are unchanged keeps
    the order it had, and a task newly claiming a row is appended in plan
    order. A row is never reordered on a call that changed nothing in it,
    which in a file two phases both write is merge-conflict material."""
    claims = {}
    for _phase, task in _mio.iter_tasks(assembled):
        tid = task.get("id")
        if not isinstance(tid, str):
            continue
        for entry in (task.get("files") or []):
            if not isinstance(entry, str) or not entry.strip():
                continue
            row = claims.setdefault(_vocab._strip_line_suffix(entry), [])
            if tid not in row:
                row.append(tid)
    old = assembled.get("fileIndex") if isinstance(
        assembled.get("fileIndex"), dict) else {}
    derived = {}
    for path in list(old) + [p for p in claims if p not in old]:
        if path not in claims:
            continue
        kept = [t for t in (old.get(path) or []) if t in claims[path]]
        derived[path] = kept + [t for t in claims[path] if t not in kept]
    return derived


def _index_pairs(index):
    """Every (path, task) pair a `fileIndex` holds."""
    return set((path, tid) for path, ids in index.items()
               if isinstance(ids, list) for tid in ids)


def _reindex_moves(old, new):
    """`(claimed, released)` - the (path, task) pairs the derivation adds and
    drops, each sorted."""
    before, after = _index_pairs(old), _index_pairs(new)
    return sorted(after - before), sorted(before - after)


def _locked_reindex(args, project, config, mpath, out):
    """Re-derive `fileIndex` and write the index alone.

    THE ONE PRE-EXISTING FINDING IT TAKES is the one it exists to settle: the
    plan is read, and every finding that is not a `fileIndex` finding refuses
    the call with nothing written, exactly as `_read_plan` refuses for every
    other verb. The written plan must then validate with no finding at all."""
    try:
        raw_index = _mio.read_json(mpath)
        assembled = _mio.load_manifest(mpath)
    except Exception as exc:
        out("[audit-task] cannot read/assemble manifest: %s" % exc)
        return E_USAGE
    vm = _validator()
    pre_findings, _w = vm.validate(assembled)
    others = [f for f in pre_findings if not str(
        _output.finding_code(f) or "").startswith(FILE_INDEX_FINDINGS)]
    if others:
        out("[audit-task] the manifest is invalid beyond its fileIndex -- "
            "nothing written; fix these first:")
        for line in others:
            out("FINDING: " + line)
        return E_INVALID
    old = assembled.get("fileIndex") if isinstance(
        assembled.get("fileIndex"), dict) else {}
    new = derived_file_index(assembled)
    if new == old:
        if args.as_json:
            result = {"ok": True, "claimed": [], "released": [], "written": []}
            result.update(project_basis_key(args))
            out(json.dumps(result, indent=2, sort_keys=True))
            return 0
        out("[audit-task] nothing to reindex -- fileIndex already says what "
            "every live task's files say (%d row(s))" % (len(new),))
        return 0
    claimed, released = _reindex_moves(old, new)
    assembled["fileIndex"] = new
    wrote = _write_plan(project, mpath, raw_index, assembled, vm, [],
                        "the reindex", out, files_changed=True,
                        index_fields=("fileIndex",))
    if isinstance(wrote, int):
        return wrote
    written, written_manifest, warnings = wrote
    summary = "fileIndex re-derived from the shards: %d claimed, %d released" % (
        len(claimed), len(released))
    jres = _journal_row(project, config, mpath, "plan.reindex", summary,
                        {"changes": [{"id": p, "field": "fileIndex", "to": t}
                                     for p, t in claimed]
                         + [{"id": p, "field": "fileIndex", "from": t}
                            for p, t in released]})
    index_note = _index_dirty_note(written, mpath, project, None)
    if args.as_json:
        result = {"ok": True, "claimed": [list(c) for c in claimed],
                  "released": [list(r) for r in released], "written": written}
        out(_json_tail(result, args, jres, warnings, written_manifest,
                       index_note))
        return 0
    out("[audit-task] %s" % (summary,))
    for path, tid in claimed:
        out("  claimed: %s by %s" % (path, tid))
    for path, tid in released:
        out("  released: %s by %s" % (path, tid))
    _report_tail(out, jres, "plan.reindex", warnings, written_manifest,
                 written, index_note)
    return 0


# The code prefix of every finding `_manifest_crossrefs._check_file_index`
# raises - the findings `reindex` settles and so does not refuse on.
FILE_INDEX_FINDINGS = "crossrefs.file_index."


# --- mute / unmute: meta.muted, an index-only write -----------------------------
# THE ENTRY `_manifest_rules._check_muted` ALREADY GRADES, `{test, reason,
# owner, until, bugId}`, one per `test`. These two verbs are its only writers.
#
# THE BUG IS NOT LOOKED UP HERE. A mute naming a bug `bugs[]` lacks is the
# validator's own finding, and `_write_plan` revalidates the written plan and
# rolls every file back on a finding -- so the refusal arrives as the
# validator's sentence, exit 1, with nothing kept. A second lookup in this
# verb would be a second answer to that question, free to drift from the one
# the plan is graded by. What IS refused here, exit 2, is a mute with no
# `--bug` at all: that is a missing answer, not a wrong one, and refusing it
# before the read costs no rollback.
#
# AN EXPIRED MUTE IS A WARNING, NEVER A FINDING, so `_read_plan`'s pre-check
# passes a plan that carries one and both verbs run on it -- which is the whole
# reason `_check_muted` keeps expiry out of the findings.
#
# THE READS STAY INSIDE THIS PAIR, `couple`'s reason: `_locked_mute` and
# `_locked_unmute` are the only functions that read `args.test`/`args.owner`/
# `args.until`/`args.bug` for these verbs, so the call-graph derivation of
# `VERB_FLAGS` sees them on these doors alone.
def _mute_until_refusal(raw, today, current=None):
    """The refusal for an `--until` this mute cannot carry, or None.

    Read through `_vocab.mute_until`/`mute_expired`, the one reading of the
    field the validator and the runner share: an unreadable day, a day already
    past (a mute the runner would not honour, so a write reporting success
    for nothing), and -- on a test already muted -- a day that does not move
    the current `until` later, since extending is the one change this verb
    makes to an existing entry.
    """
    until = _vocab.mute_until(raw)
    if until is None:
        return ("[audit-task] mute needs --until <YYYY-MM-DD>, the last UTC "
                "day the mute holds; got %r" % (raw,))
    if _vocab.mute_expired(until, today):
        return ("[audit-task] --until %s is already past (today is %s in "
                "UTC), so the runner would not honour this mute and nothing "
                "would be quarantined" % (raw, today.isoformat()))
    held = _vocab.mute_until(current) if current is not None else None
    if current is not None and held is not None and not until > held:
        return ("[audit-task] this test is already muted until %s, and a "
                "re-mute only EXTENDS: --until %s does not move that later. "
                "Lift it with `unmute --test` first to shorten it"
                % (current, raw))
    return None


def cmd_mute(args, out):
    _manifest_from_positional(args)
    project = _resolve_project(args)
    if not os.path.isdir(project):
        out("[audit-task] not a directory: %s" % project)
        return E_USAGE
    return _under_lock(args, project, out,
                       lambda config, mpath: _locked_mute(
                           args, project, config, mpath, out))


def _locked_mute(args, project, config, mpath, out):
    """Write (or extend) one `meta.muted` entry, under lock."""
    test = (args.test or "").strip()
    refusal = _coupling_test_refusal(test, "mute/unmute", "a mute")
    if refusal:
        out(refusal)
        return E_USAGE
    bug = (args.bug or "").strip()
    if not bug:
        out("[audit-task] mute needs --bug <bugId> -- a quarantine must name "
            "the bug tracking the failure it hides; file one with "
            "`/audit:bug add` first")
        return E_USAGE
    reason = args.reason or ""
    if not reason.strip():
        out("[audit-task] mute needs --reason TEXT -- why the suite is muted "
            "rather than fixed")
        return E_USAGE
    owner = (args.owner or "").strip()
    if not owner:
        out("[audit-task] mute needs --owner NAME -- who answers for lifting "
            "it")
        return E_USAGE
    raw_until = (args.until or "").strip()
    today = _vocab.mute_today()
    refusal = _mute_until_refusal(raw_until, today)
    if refusal:
        out(refusal)
        return E_USAGE

    plan = _read_plan(mpath, out)
    if isinstance(plan, int):
        return plan
    raw_index, assembled, vm = plan
    meta = dict(assembled.get("meta") or {})
    muted = [dict(e) if isinstance(e, dict) else e
             for e in (meta.get("muted") or [])]
    idx = next((i for i, e in enumerate(muted)
                if isinstance(e, dict) and e.get("test") == test), None)
    entry = {"test": test, "reason": reason, "owner": owner,
             "until": raw_until, "bugId": bug}
    was = None
    if idx is None:
        muted.append(entry)
        summary = "%s muted until %s (%s, owner %s)" % (test, raw_until, bug,
                                                       owner)
    else:
        was = muted[idx].get("until")
        refusal = _mute_until_refusal(raw_until, today, current=was)
        if refusal:
            out(refusal)
            return E_USAGE
        muted[idx] = entry
        summary = "%s mute extended: until %s -> %s (%s, owner %s)" % (
            test, was, raw_until, bug, owner)
    meta["muted"] = muted
    assembled["meta"] = meta

    wrote = _write_plan(project, mpath, raw_index, assembled, vm, [],
                        "the mute", out, index_fields=("meta",))
    if isinstance(wrote, int):
        return wrote
    written, written_manifest, warnings = wrote
    jres = _journal_row(project, config, mpath, "test.muted", summary,
                        {"field": test, "from": was, "to": raw_until,
                         "reason": reason})
    index_note = _index_dirty_note(written, mpath, project, None)
    if args.as_json:
        result = {"ok": True, "test": test, "entry": entry,
                  "extendedFrom": was, "written": written}
        out(_json_tail(result, args, jres, warnings, written_manifest,
                       index_note))
        return 0
    out("[audit-task] %s" % (summary,))
    _report_tail(out, jres, "test.muted", warnings, written_manifest, written,
                 index_note)
    return 0


def cmd_unmute(args, out):
    _manifest_from_positional(args)
    project = _resolve_project(args)
    if not os.path.isdir(project):
        out("[audit-task] not a directory: %s" % project)
        return E_USAGE
    return _under_lock(args, project, out,
                       lambda config, mpath: _locked_unmute(
                           args, project, config, mpath, out))


def _locked_unmute(args, project, config, mpath, out):
    """Drop the one `meta.muted` entry for `--test`, under lock. Refused, exit
    2, when the test carries none -- a lift of nothing reporting success would
    hide that nothing was muted."""
    test = (args.test or "").strip()
    refusal = _coupling_test_refusal(test, "mute/unmute", "a mute")
    if refusal:
        out(refusal)
        return E_USAGE
    plan = _read_plan(mpath, out)
    if isinstance(plan, int):
        return plan
    raw_index, assembled, vm = plan
    meta = dict(assembled.get("meta") or {})
    muted = list(meta.get("muted") or [])
    idx = next((i for i, e in enumerate(muted)
                if isinstance(e, dict) and e.get("test") == test), None)
    if idx is None:
        out("[audit-task] unmute: %r carries no meta.muted entry -- nothing "
            "to lift" % (test,))
        return E_USAGE
    entry = muted.pop(idx)
    meta["muted"] = muted
    assembled["meta"] = meta

    wrote = _write_plan(project, mpath, raw_index, assembled, vm, [],
                        "the unmute", out, index_fields=("meta",))
    if isinstance(wrote, int):
        return wrote
    written, written_manifest, warnings = wrote
    jres = _journal_row(project, config, mpath, "test.unmuted",
                        "%s unmuted (was until %s, %s)" % (
                            test, entry.get("until"), entry.get("bugId")),
                        {"field": test, "from": entry.get("until")})
    index_note = _index_dirty_note(written, mpath, project, None)
    if args.as_json:
        result = {"ok": True, "test": test, "dropped": entry,
                  "written": written}
        out(_json_tail(result, args, jres, warnings, written_manifest,
                       index_note))
        return 0
    out("[audit-task] %s unmuted" % (test,))
    _report_tail(out, jres, "test.unmuted", warnings, written_manifest,
                 written, index_note)
    return 0


# --- record-listing: meta.phaseGate.derived, an index-only write ----------------
# THE LISTING A NARROWED GATE IS BUILT FROM, written by a verb. `_affected_tests`
# reads `listing.related` and `spelling` for a task's gate, `derive-phase-gate.py`
# reads `listing.all` and `listing.related` for a phase's, and a hand edit of the
# plan is refused - so without this the fields could not be set at all.
#
# THE SHAPE IS GRADED BY THE VALIDATOR, NOT HERE. `_check_phase_gate_derived` is
# the one reading of a `{paths}` placeholder owed or forbidden, and it files its
# lines as WARNINGS, which `_write_plan` keeps. This verb is the field's only
# writer, so a warning the validator raises about the field is a refusal here:
# every file is rolled back and the validator's own sentence is printed.
#
# THE VERSION ANSWER IS MEASURED, never typed. Both readers compare it with what
# the machine answers when they run, and an answer copied from somewhere else
# would be a listing trusted on a guess - so `--verified-on` is run here, through
# the same shell a plan command runs under, and its output is what is stored.
#
# THE COMMANDS STAY OUT OF THE JOURNAL ROW: `command` is off `_journal_io`'s
# details allow-list so that no writer puts command text in a committed row, and
# the row names the fields that moved instead.
RECORD_LISTING_TIMEOUT_SECONDS = 60
_DERIVED_WARNING = "phases.phase_gate_derived."


def cmd_record_listing(args, out):
    _manifest_from_positional(args)
    project = _resolve_project(args)
    if not os.path.isdir(project):
        out("[audit-task] not a directory: %s" % project)
        return E_USAGE
    return _under_lock(args, project, out,
                       lambda config, mpath: _locked_record_listing(
                           args, project, config, mpath, out))


def _version_answer(command, project):
    """`(answer, why)` - what `command` printed in `project`, or why it gave no
    answer a reader could compare with its own."""
    argv, env, refusal = _proc_group.shell_invocation(command)
    if argv is None:
        return None, refusal
    try:
        done = subprocess.run(argv, cwd=project, env=env, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT,
                              timeout=RECORD_LISTING_TIMEOUT_SECONDS)
    except subprocess.TimeoutExpired:
        return None, "did not finish within %ds" % (RECORD_LISTING_TIMEOUT_SECONDS,)
    except OSError as exc:
        return None, "could not be started: %s" % (exc,)
    answer = done.stdout.decode("utf-8", "replace").strip()
    if done.returncode != 0:
        return None, "exited %d" % (done.returncode,)
    if not answer:
        return None, ("printed nothing, and an empty answer cannot tell one "
                      "machine from another")
    return answer, None


def _locked_record_listing(args, project, config, mpath, out):
    """Write `meta.phaseGate.derived`'s listing, spelling and `verifiedOn`,
    under lock, keeping every other key of `meta.phaseGate` and of `derived`."""
    values = (("--listing-all", "listing.all", (args.listing_all or "").strip()),
              ("--listing-related", "listing.related",
               (args.listing_related or "").strip()),
              ("--spelling", "spelling", (args.spelling or "").strip()),
              ("--verified-on", "verifiedOn.command",
               (args.verified_on or "").strip()))
    missing = [flag for flag, _field, value in values if not value]
    if missing:
        out("[audit-task] record-listing needs %s -- the listing a narrowed gate "
            "is built from is recorded whole or not at all; nothing written"
            % (", ".join(missing),))
        return E_USAGE
    for flag, field, value in values:
        machine = _machine_paths.executed_value_refusal(
            project, "meta.phaseGate.derived.%s (%s)" % (field, flag), value)
        if machine:
            out("[audit-task] " + machine)
            return E_USAGE
    every, related, spelling, verify = [value for _f, _w, value in values]
    plan = _read_plan(mpath, out)
    if isinstance(plan, int):
        return plan
    raw_index, assembled, vm = plan
    answer, why = _version_answer(verify, project)
    if why:
        out("[audit-task] --verified-on `%s` %s -- nothing written, because a "
            "listing whose version was never answered is one every reader "
            "would trust on a guess" % (verify, why))
        return E_USAGE
    meta = dict(assembled.get("meta") or {})
    gate = dict(meta["phaseGate"]) if isinstance(meta.get("phaseGate"), dict) else {}
    derived = dict(gate["derived"]) if isinstance(gate.get("derived"), dict) else {}
    was = sorted(k for k in ("listing", "spelling", "verifiedOn") if k in derived)
    listing = dict(derived["listing"]) if isinstance(derived.get("listing"),
                                                     dict) else {}
    listing.update({"all": every, "related": related})
    derived.update({"listing": listing, "spelling": spelling,
                    "verifiedOn": {"command": verify, "answer": answer}})
    gate["derived"] = derived
    meta["phaseGate"] = gate
    assembled["meta"] = meta

    snap = _snapshot([mpath])
    wrote = _write_plan(project, mpath, raw_index, assembled, vm, [],
                        "the listing", out, index_fields=("meta",))
    if isinstance(wrote, int):
        return wrote
    written, written_manifest, warnings = wrote
    owned = [w for w in warnings
             if (_output.finding_code(w) or "").startswith(_DERIVED_WARNING)]
    if owned:
        _restore(snap)
        out("[audit-task] REFUSED: the listing would leave meta.phaseGate.derived "
            "in a shape its readers cannot use -- every written file rolled "
            "back, nothing kept:")
        for line in owned:
            out("FINDING: " + line)
        return E_INVALID
    moved = "listing.all, listing.related, spelling, verifiedOn"
    summary = ("meta.phaseGate.derived recorded: %s, verified on %s"
               % (moved, answer))
    jres = _journal_row(project, config, mpath, "listing.recorded", summary,
                        {"field": "meta.phaseGate.derived",
                         "from": ", ".join(was) or None, "to": moved})
    index_note = _index_dirty_note(written, mpath, project, None)
    # Counted by the derivation `settle` writes with, so the number said here
    # is the number of gates the next `settle` moves.
    stale = [task.get("id") for _p, task, _n, _c
             in _narrowed_wide_gates(written_manifest, project)]
    if args.as_json:
        result = {"ok": True, "derived": derived, "written": written,
                  "staleGates": stale}
        out(_json_tail(result, args, jres, warnings, written_manifest,
                       index_note))
        return 0
    out("[audit-task] %s" % (summary,))
    out("  %d task(s) left with a stale derived gate this spelling narrows%s"
        % (len(stale), (" (%s) -- `/audit:phase settle` writes the narrow gate"
                        % (", ".join(stale),)) if stale else ""))
    _report_tail(out, jres, "listing.recorded", warnings, written_manifest,
                 written, index_note)
    return 0


# --- trail-since: the move of meta.trailSince, with its row ---------------------
# THE BOUNDARY DECIDES WHICH MISSING ROWS ARE FINDINGS, so a move of it that
# left nothing behind would be a way to excuse a gap in silence. The row says
# from, to, why, and how many events with no row changed sides. IT IS THE MOVE'S
# CONDITION, not its report: with the journal off the verb refuses, and a row the
# journal does not take puts the plan back.
def _trail_time_refusal(at, now):
    """Why `at` may not be the boundary, or None. The spelling is exact because
    `_trail_audit` compares the boundary with event times as strings."""
    try:
        exact = time.strftime(_utc_stamp.STAMP_FORMAT,
                              time.strptime(at, _utc_stamp.STAMP_FORMAT)) == at
    except ValueError:
        exact = False
    if not exact:
        return ("trail-since: --at %r is not a UTC time spelled "
                "YYYY-MM-DDTHH:MM:SSZ; nothing written" % (at,))
    if at > now:
        return ("trail-since: --at %s is in the future (it is %s now), which "
                "would excuse events that have not happened; nothing written"
                % (at, now))
    return None


def cmd_trail_since(args, out):
    # No id, so a lone positional is the manifest - `reindex`'s shape.
    _manifest_from_positional(args)
    project = _resolve_project(args)
    if not os.path.isdir(project):
        out("[audit-task] not a directory: %s" % project)
        return E_USAGE
    at = args.at or ""
    if not at:
        out("[audit-task] trail-since needs --at <YYYY-MM-DDTHH:MM:SSZ>; "
            "nothing written")
        return E_USAGE
    refusal = _trail_time_refusal(at, _utc_stamp.utc_stamp())
    if refusal:
        out("[audit-task] " + refusal)
        return E_USAGE
    reason = (args.reason or "").strip()
    if not reason:
        out("[audit-task] trail-since needs --reason \"<why>\" -- the row has "
            "to say why the boundary moved; nothing written")
        return E_USAGE
    return _under_lock(args, project, out,
                       lambda config, mpath: _locked_trail_since(
                           args, project, config, mpath, at, reason, out))


def _trail_moved(assembled, rows, at):
    """`(toBefore, toGraded)`: the events with no row that moving the boundary
    to `at` takes out of the graded set, and those it brings into it."""
    meta = dict(assembled.get("meta") or {}, trailSince=at)
    was = _trail_audit.plan_trail(assembled, rows)
    now = _trail_audit.plan_trail(dict(assembled, meta=meta), rows)
    return (sum(1 for event in was["gaps"] if event in now["before"]),
            sum(1 for event in was["before"] if event in now["gaps"]))


def _locked_trail_since(args, project, config, mpath, at, reason, out):
    """Move `meta.trailSince` to `at` and append its one row, under lock."""
    cfg = _journal_cfg(config, mpath, project)
    if not _journal_io.enabled(_journal_io.load_config(project)
                               if cfg is None else cfg):
        out("[audit-task] trail-since: journal.enabled is false, so the move "
            "would leave no row; switch the journal on first; nothing written")
        return E_USAGE
    plan = _read_plan(mpath, out)
    if isinstance(plan, int):
        return plan
    raw_index, assembled, vm = plan
    meta = dict(assembled.get("meta") or {})
    was = meta.get("trailSince")
    if was == at:
        out("[audit-task] trail-since: meta.trailSince is already %s; nothing "
            "written" % (at,))
        return E_USAGE
    to_before, to_graded = _trail_moved(
        assembled, _trail_audit.journal_rows(mpath, project), at)
    meta["trailSince"] = at
    assembled["meta"] = meta
    snap = _snapshot([mpath])
    wrote = _write_plan(project, mpath, raw_index, assembled, vm, [],
                        "the trail boundary", out, index_fields=("meta",))
    if isinstance(wrote, int):
        return wrote
    written, written_manifest, warnings = wrote
    path, why = _journal_io.append_event(
        project, _journal_io.TRAIL_SINCE_ACTION, {},
        {"from": was, "to": at, "reason": reason, "toBefore": to_before,
         "toGraded": to_graded}, config=cfg)
    if not path:
        _restore(snap)
        out("[audit-task] REFUSED: the journal did not take the %s row (%s) -- "
            "the manifest is rolled back, the boundary did not move"
            % (_journal_io.TRAIL_SINCE_ACTION, why))
        return E_INVALID
    index_note = _index_dirty_note(written, mpath, project, None)
    summary = ("meta.trailSince moved from %s to %s: %d event(s) with no row "
               "left the graded set, %d came into it"
               % (was or "(none)", at, to_before, to_graded))
    jres = {"journaled": True}
    if args.as_json:
        result = {"ok": True, "from": was, "to": at, "toBefore": to_before,
                  "toGraded": to_graded, "written": written}
        out(_json_tail(result, args, jres, warnings, written_manifest,
                       index_note))
        return 0
    out("[audit-task] %s" % (summary,))
    _report_tail(out, jres, _journal_io.TRAIL_SINCE_ACTION, warnings,
                 written_manifest, written, index_note)
    return 0


# --- build-command: one meta.buildCommands key, set on a plan that exists -------
# THE FIELD'S ONLY WRITERS WERE `add-phase`'s DRAFT AND THE PANEL'S SAVE, and the
# panel needs a browser session. A fix task that had to add one key stopped there,
# so the key is written here, through the same lock, `_write_plan` and validator
# every other verb on this plan uses.
#
# THE COMMAND IS JUDGED BY THE PANEL'S OWN READING, `executed_value_refusal`, under
# the field name the panel files it under, so both doors give one sentence. It is
# written byte for byte: a gate entry resolves through this value as it stands.
#
# AN EXISTING KEY IS NOT OVERWRITTEN BY ACCIDENT, and a `--replace` of a key that
# is not there is refused as well: it would add a key the caller believed they
# were correcting, which is a typo made silently permanent.
#
# `--remove` IS REFUSED WHILE A GATE ENTRY NAMES THE KEY. A gate entry that names
# no build command is run as a literal shell command (`_evidence_io.
# resolved_commands`), so dropping a key a gate still names does not fail - it
# changes what the gate runs.
#
# THE COMMAND TEXT IS IN THE ROW AS `from`/`to`, the fields `_journal_io` allows
# for a plan value that moved; `command` stays off its allow-list, and the row
# carries the key's dotted path in `field`.
BUILD_COMMAND_FIELD = "meta.buildCommands"


def cmd_build_command(args, out):
    project = _resolve_project(args)
    if not os.path.isdir(project):
        out("[audit-task] not a directory: %s" % project)
        return E_USAGE
    key = args.title or ""
    # THE JOINED SPELLING IS READ BEFORE THE ONE-WORD RULE, because it carries
    # whitespace and would otherwise be told only that a key is one word - the
    # caller would fix the spaces and keep a key no gate can bind a verdict to.
    if (not args.remove and not _evidence_io.is_derived_step(key)
            and _evidence_io.step_parts(key) != (key, [])):
        out("[audit-task] build-command: %r is spelled like a joined step - %r "
            "then %r, a spelling reserved for what a run records when it ran a "
            "gate entry and affected steps as one call - so a gate entry naming "
            "it is read back as that entry plus those steps and no verdict "
            "binds the gate; rename it; nothing written"
            % (key, _evidence_io.JOINED_STEP_SEPARATOR,
               _evidence_io.DERIVED_STEP_PREFIX))
        return E_USAGE
    if not key.strip() or key != key.strip() or len(key.split()) != 1:
        out("[audit-task] build-command needs the key as one word, e.g. "
            "`build-command vitest --command \"npx vitest run\"` -- a "
            "gate entry names a key exactly, and one with whitespace in it "
            "would be run as a command instead")
        return E_USAGE
    machine = _journal_io.check_free_text(project, "the build-command key", key)
    if machine:
        out("[audit-task] " + machine)
        return E_USAGE
    # THE PREFIX IS RESERVED for the steps a run adds beside the gate, and the
    # validator refuses a gate entry spelled with it - so a key spelled with it
    # is one no gate could ever name. Removing one stays possible.
    if _evidence_io.is_derived_step(key) and not args.remove:
        out("[audit-task] build-command: %r starts with %r, which is reserved "
            "for the steps a run adds beside the gate - no gate entry may name "
            "such a key, so it would run nothing; rename it; nothing written"
            % (key, _evidence_io.DERIVED_STEP_PREFIX))
        return E_USAGE
    command = args.build_command
    if args.remove and (command is not None or args.replace):
        out("[audit-task] build-command --remove drops the key and takes no "
            "--command or --replace -- two answers to one question, and "
            "guessing which was meant is how a command gets lost; nothing "
            "written")
        return E_USAGE
    if not args.remove:
        if command is None or not command.strip():
            out("[audit-task] build-command needs --command \"<cmd>\" (or "
                "--remove to drop the key) -- a key with no command runs "
                "nothing; nothing written")
            return E_USAGE
        machine = _machine_paths.executed_value_refusal(
            project, BUILD_COMMAND_FIELD, command)
        if machine:
            out("[audit-task] " + machine)
            return E_USAGE
    return _under_lock(args, project, out,
                       lambda config, mpath: _locked_build_command(
                           args, project, config, mpath, key, out))


def _gate_holders(assembled, key):
    """The gate entries that name `key`, as `P2 (testGate)` / `P2.3
    (tests.gate)`, in plan order: every phase and every task, whatever its
    status, since a finished task's gate is re-read against the plan too -
    then the plan-level lists `_plan_gate_holders` reads."""
    held = []
    for phase in assembled.get("phases") or []:
        if not isinstance(phase, dict):
            continue
        if key in (phase.get("testGate") or []):
            held.append("%s (testGate)" % (phase.get("id"),))
        for task in phase.get("tasks") or []:
            tests = task.get("tests") if isinstance(task, dict) else None
            gate = tests.get("gate") if isinstance(tests, dict) else None
            if isinstance(gate, list) and key in gate:
                held.append("%s (tests.gate)" % (task.get("id"),))
    return held + _plan_gate_holders(assembled.get("meta"), key)


def _plan_gate_holders(meta, key):
    """The plan-level lists that name `key`, as `meta.fullGate` /
    `meta.phaseGate.always` / `meta.phaseGate.exclude`: they name
    `meta.buildCommands` keys beside a phase's and a task's gate, and the
    validator warns on an entry naming a key the plan no longer holds."""
    meta = meta if isinstance(meta, dict) else {}
    phase_gate = meta.get("phaseGate")
    phase_gate = phase_gate if isinstance(phase_gate, dict) else {}
    lists = (("meta.fullGate", meta.get("fullGate")),
             ("meta.phaseGate.always", phase_gate.get("always")),
             ("meta.phaseGate.exclude", phase_gate.get("exclude")))
    return [name for name, entries in lists
            if isinstance(entries, list) and key in entries]


def _build_command_refusal(args, build, key, assembled):
    """Why the verb may not touch `key`, or None. Every arm names the state it
    found, so the caller can correct the call rather than guess."""
    if args.remove:
        if key not in build:
            return ("build-command: %r is not a key of meta.buildCommands (%s) "
                    "-- nothing to remove" % (key, ", ".join(sorted(build))
                                              or "it holds none"))
        held = _gate_holders(assembled, key)
        if held:
            return ("build-command: %r is named by %s -- a gate entry that "
                    "names no key runs as a literal shell command, so dropping "
                    "it would change what that gate runs. Re-point or drop the "
                    "entry first (`scope --gate-drop`, `retarget --gate-drop`; "
                    "a meta.* list is edited in the plan's meta)"
                    % (key, ", ".join(held)))
        return None
    if key in build and not args.replace:
        return ("build-command: %r already runs %r -- pass --replace to "
                "overwrite it; nothing written" % (key, build[key]))
    if key not in build and args.replace:
        return ("build-command: --replace names %r, which meta.buildCommands "
                "does not hold (%s) -- drop --replace to add it, or check the "
                "key's spelling; nothing written"
                % (key, ", ".join(sorted(build)) or "it holds none"))
    return None


def _locked_build_command(args, project, config, mpath, key, out):
    """Add, replace or remove `key` in `meta.buildCommands`, under lock."""
    plan = _read_plan(mpath, out)
    if isinstance(plan, int):
        return plan
    raw_index, assembled, vm = plan
    meta = dict(assembled.get("meta") or {})
    build = dict(meta["buildCommands"]) if isinstance(
        meta.get("buildCommands"), dict) else {}
    refusal = _build_command_refusal(args, build, key, assembled)
    if refusal:
        out("[audit-task] " + refusal)
        return E_USAGE
    was = build.get(key)
    now = None if args.remove else args.build_command
    if args.remove:
        del build[key]
        verb = "removed"
    else:
        build[key] = now
        verb = "replaced" if was is not None else "added"
    meta["buildCommands"] = build
    assembled["meta"] = meta

    wrote = _write_plan(project, mpath, raw_index, assembled, vm, [],
                        "the build command", out, index_fields=("meta",))
    if isinstance(wrote, int):
        return wrote
    written, written_manifest, warnings = wrote
    field = "%s.%s" % (BUILD_COMMAND_FIELD, key)
    reason = (args.reason or "").strip()
    summary = "%s %s%s" % (field, verb, ": " + reason if reason else "")
    details = {"field": field, "from": was, "to": now}
    if reason:
        details["reason"] = reason
    jres = _journal_row(project, config, mpath, "buildcommand.change", summary,
                        details)
    index_note = _index_dirty_note(written, mpath, project, None)
    if args.as_json:
        result = {"ok": True, "key": key, "change": verb, "from": was,
                  "to": now, "written": written}
        out(_json_tail(result, args, jres, warnings, written_manifest,
                       index_note))
        return 0
    out("[audit-task] %s" % (summary,))
    _report_tail(out, jres, "buildcommand.change", warnings, written_manifest,
                 written, index_note)
    return 0


# --- default-skills: the plan-wide skill list, set on a plan that exists --------
# `meta.defaultSkills` IS THE LEVEL ABOVE THE AREAS (`_areas.resolve_skills`): the
# only one a phase carrying no `area` reaches, so a plan that tags nothing names
# its house skills here once. Nobody hand-edits the plan, so this verb is its
# writer, through the same lock, `_write_plan` and validator every other verb on
# this plan uses.
#
# THE LIST IS SET WHOLE, NOT APPENDED TO. A list that already exists is not
# overwritten by accident - `--replace` says it was meant, and names what it
# replaces - and `--replace` on a plan holding none is refused, as
# `build-command` refuses it: the caller believed they were correcting a list
# that is not there.
#
# `--remove` DROPS THE KEY, which is a plan resolving exactly as it did before
# the key existed. A skill NAME is one word (a plugin skill is `plugin:skill`):
# the same list is read back by `resolve_skills` and loaded by name, so one with
# whitespace in it would load nothing and say so nowhere.
DEFAULT_SKILLS_FIELD = "meta.defaultSkills"


def _default_skills_names(args, out):
    """The skill names `--skills` spelled, or None after saying why not.

    `null` is refused rather than read as the task-level opt-out: there is no
    level above a plan-wide list for it to stop, and `--remove` is the verb's
    spelling of "no default"."""
    raw = args.skills
    if raw is None or not raw.strip():
        out("[audit-task] default-skills needs --skills a,b (or --remove to "
            "drop the list) -- a list with no names loads nothing; nothing "
            "written")
        return None
    if raw.strip() == "null":
        out("[audit-task] default-skills: --skills null is the per-task "
            "opt-out, and a plan-wide list has nothing above it to stop -- "
            "use --remove to name no default; nothing written")
        return None
    names = []
    for name in _split_csv(raw):
        if len(name.split()) != 1:
            out("[audit-task] default-skills: %r is not one skill name -- a "
                "name has no whitespace in it, and one with it would load "
                "nothing; nothing written" % (name,))
            return None
        if name not in names:
            names.append(name)
    return names


def cmd_default_skills(args, out):
    _manifest_from_positional(args)
    project = _resolve_project(args)
    if not os.path.isdir(project):
        out("[audit-task] not a directory: %s" % project)
        return E_USAGE
    if args.remove:
        if args.skills is not None or args.replace:
            out("[audit-task] default-skills --remove drops the list and takes "
                "no --skills or --replace -- two answers to one question, and "
                "guessing which was meant is how a list gets lost; nothing "
                "written")
            return E_USAGE
        names = None
    else:
        names = _default_skills_names(args, out)
        if names is None:
            return E_USAGE
        machine = _journal_io.check_free_text(
            project, "the default skills", ",".join(names))
        if machine:
            out("[audit-task] " + machine)
            return E_USAGE
    return _under_lock(args, project, out,
                       lambda config, mpath: _locked_default_skills(
                           args, project, config, mpath, names, out))


def _default_skills_refusal(args, was, names):
    """Why the verb may not write `names` over `was`, or None."""
    if args.remove:
        if was is None:
            return ("default-skills: meta.defaultSkills is not set -- nothing "
                    "to remove; nothing written")
        return None
    if was is not None and not args.replace:
        return ("default-skills: meta.defaultSkills already holds %s -- pass "
                "--replace to overwrite it; nothing written"
                % (", ".join(was) or "an empty list",))
    if was is None and args.replace:
        return ("default-skills: --replace names a list the plan does not "
                "hold -- drop --replace to set it; nothing written")
    return None


def _locked_default_skills(args, project, config, mpath, names, out):
    """Set, replace or drop `meta.defaultSkills`, under lock."""
    plan = _read_plan(mpath, out)
    if isinstance(plan, int):
        return plan
    raw_index, assembled, vm = plan
    meta = dict(assembled.get("meta") or {})
    held = meta.get("defaultSkills")
    was = list(held) if isinstance(held, list) else None
    refusal = _default_skills_refusal(args, was, names)
    if refusal:
        out("[audit-task] " + refusal)
        return E_USAGE
    if args.remove:
        del meta["defaultSkills"]
        verb = "removed"
    else:
        meta["defaultSkills"] = names
        verb = "replaced" if was is not None else "set"
    assembled["meta"] = meta

    wrote = _write_plan(project, mpath, raw_index, assembled, vm, [],
                        "the default skills", out, index_fields=("meta",))
    if isinstance(wrote, int):
        return wrote
    written, written_manifest, warnings = wrote
    reason = (args.reason or "").strip()
    summary = "%s %s%s" % (DEFAULT_SKILLS_FIELD, verb,
                           ": " + reason if reason else "")
    was_text = ",".join(was) if was is not None else None
    now_text = ",".join(names) if names is not None else None
    details = {"field": DEFAULT_SKILLS_FIELD, "from": was_text, "to": now_text}
    if reason:
        details["reason"] = reason
    jres = _journal_row(project, config, mpath, "defaultskills.change", summary,
                        details)
    index_note = _index_dirty_note(written, mpath, project, None)
    if args.as_json:
        result = {"ok": True, "change": verb, "from": was, "to": names,
                  "written": written}
        out(_json_tail(result, args, jres, warnings, written_manifest,
                       index_note))
        return 0
    out("[audit-task] %s" % (summary,))
    _report_tail(out, jres, "defaultskills.change", warnings, written_manifest,
                 written, index_note)
    return 0


# --- next-id: the id a hand-written record takes ---------------------------------
# A bug, a parked proposal and a bug's fix task are the records the model still
# writes by hand (`commands/bug.md`, `init.md`), so they were also the ids the model
# computed by hand - `BUG-<max+1>`, `PROP-<max+1>`, `<phaseId>.<next>` - and two
# branches computing one from the same base wrote the same id. A moved task was one
# of them until `move` became a verb; it takes this same allocator's answer in
# process. This prints the id the allocator would take, suffix and
# reservations included, so the hand-written record carries the same answer every
# scripted one does. NOT `phase`: a phase is minted only by `add-phase`, which
# writes it under the lock, and a phase id printed ahead of its write would be one
# nothing reserves in between - where for a task the phase it belongs to is fixed.
NEXT_ID_KINDS = ("bug", "prop", "task")


def cmd_next_id(args, out):
    project = _resolve_project(args)
    kind = (args.title or "").strip()
    if kind not in NEXT_ID_KINDS:
        out("[audit-task] next-id takes %s, not %r - a phase id is minted only by "
            "add-phase, which writes it" % (" | ".join(NEXT_ID_KINDS), kind))
        return E_USAGE
    if kind == "task" and not args.phase:
        out("[audit-task] next-id task needs --phase <id>: a task id belongs to a phase")
        return E_USAGE
    if kind != "task" and args.phase:
        out("[audit-task] next-id %s does not read --phase" % (kind,))
        return E_USAGE

    def body(config, mpath):
        assembled = _mio.load_manifest(mpath)
        suffix = _mint_suffix(mpath, assembled)
        if kind == "task":
            ident = _allocate_id(assembled, args.phase, suffix)
        elif kind == "prop":
            ident = _id_shape.next_prop_id(assembled, suffix)
        else:
            ident = _id_shape.next_bug_id(assembled, suffix)
        if args.as_json:
            # `suffix` is carried so a reader can tell "this branch mints plain ids"
            # (null) from an id that merely happens to end in three letters.
            result = {"kind": kind, "id": ident, "suffix": suffix}
            result.update(project_basis_key(args))
            out(json.dumps(result, indent=2, sort_keys=True))
            return 0
        out(ident)
        return 0
    return _under_lock(args, project, out, body)


# --- seed: the smallest honest plan, written where none exists yet -------------
# `/audit:init` is multi-agent and interviews a human before it writes
# anything, which is the right shape for a real audit and the wrong one for a
# repository that only wants the guards a manifest turns on. This verb is the
# second, cheap door: no interview, no exploration, no invented findings -- one
# phase, one task, a gate that is either the caller's own `--gate` or honestly
# empty. A plan that LOOKS complete and describes work nobody agreed to is worse
# than three lines, because the first thing it teaches a reader is that the
# manifest is decoration.
DEFAULT_SEED_PHASE_TITLE = "Bootstrap"
DEFAULT_SEED_TASK_TITLE = "Point this plan at real work"
DEFAULT_SEED_OUTCOME = ("A valid plan exists, and the guards that need one are "
                        "live; nothing in it was invented.")
DEFAULT_SEED_DESCRIPTION = (
    "No test, lint or build command could be honestly detected here, so "
    "meta.buildCommands stays empty rather than guessed. Set it once you know "
    "what this repository actually runs -- by hand, or from /audit:panel -- "
    "then use /audit:task add for the first real task. This one exists only "
    "to make the plan true instead of empty.")


def _git_remote_name(project):
    """The repo name off `git remote get-url origin`, or None.

    Best-effort and silent on failure by design: a project with no remote, or
    no git at all, still gets a plan. `meta.repo` is descriptive text nothing
    validates against, so a wrong guess here costs nothing a human cannot fix
    by hand later -- which is not true of a guessed gate command, and is why
    only THIS field is guessed at all.
    """
    try:
        raw = subprocess.check_output(
            ["git", "-C", project, "remote", "get-url", "origin"],
            stderr=subprocess.DEVNULL)
    except (OSError, subprocess.CalledProcessError):
        return None
    url = raw.decode("utf-8", "replace").strip()
    name = url.rsplit("/", 1)[-1]
    if name.endswith(".git"):
        name = name[:-4]
    return name or None


def _seed_meta(project):
    """The smallest honest `meta` for a plan nobody has written yet.

    NOTHING HERE IS DETECTED. `/audit:init`'s recon reads a tree's
    package.json/Makefile/pyproject.toml and drafts `meta.buildCommands` from
    what LOOKS runnable -- a judgement call this file leaves to the human
    being interviewed, because a wrong guess here is a gate that refuses a
    phase for a command that was never real. So a seeded plan's
    `buildCommands` is empty rather than guessed, and `_phase_gate` says so
    in the sentence it returns rather than in a comment nobody reads at
    run time.
    """
    repo = _git_remote_name(project) or os.path.basename(
        os.path.abspath(project).rstrip(os.sep)) or "repo"
    return {
        "version": _mio.LAYOUT_VERSION["single-file"],
        "repo": repo,
        "developmentBranch": "main",
        "branchPrefix": "audit",
        "gitRoot": ".",
        "buildCommands": {},
        "createdISO": _utc_stamp.utc_stamp(),
    }


def _seed_phase(pid, title, gate):
    """The new phase's dict, template fields only (conventions -> New phase
    template).

    NOT `_build_phase`, which was written to read `args.description`,
    `.outcome`, `.blocked_by`, `.area` and `.review_skill` off the caller's
    namespace, none of which `seed` exposes as a flag -- there is nothing yet
    to describe, block on or tag. Calling it that way would have put every one
    of those reads in `seed`'s own derived flag set the way the suite's `vf6`
    computes it. It now takes those values as arguments (`_phase_fields`), so
    the reason is gone and this copy of the template is debt kept as it was. The one piece of real judgement -- deriving an honest gate -- is
    still shared, through `_phase_gate`; this is the fixed shape the
    conventions document, applied to fixed values.
    """
    return {
        "id": pid,
        "title": title,
        "status": "pending",
        "description": "",
        "desiredOutcome": DEFAULT_SEED_OUTCOME,
        "testGate": gate,
        "blockedBy": [],
        "baseRef": None,
        "branch": None,
        "mergedAt": None,
        "review": {"tool": None, "model": "sonnet", "status": "pending",
                   "findings": []},
        "summary": None,
        "tasks": [],
    }


def _seed_task(task_id, title, gate, gate_basis):
    """The new task's dict, template fields only (conventions -> New task
    template). See `_seed_phase` for why this does not call `_build_task`."""
    return {
        "id": task_id,
        "title": title,
        "status": "pending",
        "description": DEFAULT_SEED_DESCRIPTION,
        "files": [],
        "tests": {"mode": "gate-only", "add": [], "expectRedFirst": False,
                  "gate": gate, "gateBasis": gate_basis},
        "model": _model_floor("low"),
        "skills": [],
        "risk": "low",
        "blockedBy": [],
        "dependsOn": [],
        "attempts": 0,
        "maxAttempts": 3,
        "commit": None,
        "outcome": {"technical": None, "descriptive": None},
        "startedAt": None,
        "completedAt": None,
        "verifiedBy": [],
    }


def _locked_seed(args, project, config, mpath, out):
    """Write the smallest valid, honest manifest to a path nothing occupies
    yet: one phase, one task, and a gate the caller declared with `--gate` or
    an honestly empty one -- never a guessed one. Written straight to disk
    (there is no earlier version to read, allocate against or roll back to),
    then re-read and validated exactly like every other write in this file; a
    manifest this would leave invalid is REMOVED rather than kept, because
    keeping an invalid file nobody asked for is worse than writing nothing.

    The path is asked again here, behind the lock: `_under_lock` asked only
    whether a regular file is there, so a plan another writer created in
    between, a directory, or a symbolic link - dangling or not - would
    otherwise be written over or through. The refusal says which it found."""
    if os.path.lexists(mpath):
        if os.path.islink(mpath):
            found = "a symbolic link to %s%s" % (
                os.readlink(mpath),
                "" if os.path.exists(mpath) else ", which does not exist")
        elif os.path.isdir(mpath):
            found = "a directory"
        else:
            found = ("a file - a plan another writer created after seed looked "
                     "and before it took the index lock")
        out("[audit-task] REFUSED: %s is %s, so nothing was written - seed "
            "writes only to a path nothing occupies. Use add/add-phase to "
            "extend a plan that is there, or move it aside." % (mpath, found))
        return E_USAGE
    contradiction = _gate_contradiction(args)
    if contradiction:
        out(contradiction)
        return E_USAGE
    meta = _seed_meta(project)
    assembled = {"meta": meta, "phases": [], "fileIndex": {}, "bugs": []}
    gate, gate_basis = _phase_gate(args, assembled)
    pid = "P1"
    phase_title = (args.title or "").strip() or DEFAULT_SEED_PHASE_TITLE
    phase = _seed_phase(pid, phase_title, gate)
    assembled["phases"].append(phase)

    task_id = None
    task_gate_word = None
    if not args.no_task:
        task_id = pid + ".1"
        task_gate, _task_gate_sentence, task_gate_word = _task_gate(
            args, phase, assembled, [], [])
        phase["tasks"].append(_seed_task(task_id, DEFAULT_SEED_TASK_TITLE,
                                         task_gate, task_gate_word))

    vm = _validator()
    broken = _refuse_broken_install(vm, out)
    if broken is not None:
        return broken
    try:
        written = _mio.save_single_file(mpath, assembled)
    except Exception as exc:
        out("[audit-task] write failed: %s" % exc)
        return E_INVALID
    _mio.report_redactions(mpath, _mio.planned_redactions(mpath, assembled),
                           _journal_io.append_from_cli_why, project=project)

    try:
        written_manifest = _mio.load_manifest(mpath)
        findings, warnings = vm.validate(written_manifest)
    except Exception as exc:
        findings, warnings = ["cannot re-read the written manifest: %s"
                              % exc], []
    if findings:
        try:
            os.remove(mpath)
        except OSError:
            pass
        out("[audit-task] REFUSED: the smallest plan this would write is "
            "not valid, so nothing was kept:")
        for line in findings:
            out("FINDING: " + line)
        return E_INVALID

    jres = _journal_row(project, config, mpath, "plan.seed",
                        "seeded the smallest honest plan: %s%s"
                        % (pid, " (%s)" % task_id if task_id else ""),
                        {"phaseId": pid, "taskId": task_id})
    if args.as_json:
        result = {"ok": True, "phaseId": pid, "taskId": task_id,
                  "phase": phase, "written": written,
                  "warnings": _wg.collapse_machine(warnings, written_manifest),
                  "testGateBasis": gate_basis, "taskGateBasis": task_gate_word}
        result.update(jres)
        result.update(project_basis_key(args))
        out(json.dumps(result, indent=2, sort_keys=True))
        return 0
    out("[audit-task] seeded the smallest honest plan at %s" % mpath)
    out("  phase %s: %s" % (pid, phase_title))
    if task_id:
        out("  task %s: %s" % (task_id, DEFAULT_SEED_TASK_TITLE))
    out("  gate: %s (%s)" % (", ".join(gate) if gate else "none", gate_basis))
    for line in _wg.collapse(warnings, written_manifest):
        out("WARNING: " + line)
    if not jres.get("journaled") and jres.get("journaledWhy") == "failed":
        out(_not_journaled_line(jres, "the plan.seed row"))
    out("  written: %s" % ", ".join(written))
    out("  next: /audit:status, then set meta.buildCommands once you know "
        "what this repository runs, or /audit:task add the first real work")
    return 0


def cmd_seed(args, out):
    project = _resolve_project(args)
    if not os.path.isdir(project):
        out("[audit-task] not a directory: %s" % project)
        return E_USAGE
    return _under_lock(args, project, out,
                       lambda config, mpath: _locked_seed(
                           args, project, config, mpath, out),
                       must_exist=False)


# --- which verb reads which flag -------------------------------------------------
# ONE PARSER SERVES EVERY VERB, so argparse accepts every flag on every one of them
# and each verb's writer reads only the subset it knows. Driven across the whole
# grid, half the (verb, flag) pairs were accepted, wrote nothing and reported
# success with exit 0: `scope --outcome`, `retarget --files`, `add --id`,
# `add-phase --risk`, `add-phase --files` among them. That is the same defect
# fixed before, each time for ONE flag on ONE verb -- and `--rename`
# was born
# ignored by four verbs, which is what makes it a class: a new flag inherits it by
# existing.
#
# NOT SUBPARSERS. That is the obvious repair and the expensive one: it moves every
# flag's help text, changes `--help`, and breaks the `argument-hint` shape
# `tests/test__refs.py` parses out of both command docs. The table is the thing that
# has to exist either way -- subparsers would BE this table, spelled in argparse.
#
# THE FLAGS EVERY VERB READS, spelled once. `_resolve_project` reads
# `project_dir`, `_under_lock` reads `takeover`, and every verb's report branches
# on `as_json`, so these are not per-verb facts: listing them once per verb would
# let one verb quietly stop reading one while the table went on saying it did. The
# suite's `vf8` asserts this is EXACTLY the intersection of the derived sets,
# so a flag that becomes universal cannot stay listed per verb and one that stops
# being universal cannot stay here either.
#
# `command`, `title` and `manifest` are POSITIONALS and are deliberately absent:
# there is no way to pass one to the wrong verb, so there is nothing here to
# refuse. `option_dests()` is what draws that line, off the parser rather than by
# this tuple remembering to leave them out.
UNIVERSAL_FLAGS = ("project_dir", "takeover", "as_json")

# ...and the rest, per verb, as DESTS rather than option strings: a dest is what the
# code reads and what the AST derivation below sees, and the option string is
# recovered from the parser for the message. Graded against the real dispatch by
# `tests/test_audit_task.py`'s `vf` group, which walks this file's own
# call graph from `main`'s `doors` map -- a hand-written table nothing compares to
# the code is the same defect one level up.
VERB_FLAGS = {
    # `outputs` is on `add` and on no other verb, and that is a bound rather
    # than an oversight: `scope`'s whole apparatus -- the widening permission,
    # the narrowing refusal, the fileIndex re-derivation -- is written about
    # `files`, and a second scope-shaped list moving through it would inherit
    # none of those rules while looking as though it had. Declaring the
    # artefacts at `add` is the shape the plan is written in; changing them
    # afterwards is its own verb and its own refusals.
    "add": ("phase", "skills", "model", "files", "outputs", "risk",
            "blocked_by", "depends_on", "description", "tests_mode",
            "tests_add", "gate", "gate_clear", "dry_run", "failing_from",
            "from_file", "fixes", "bug", "introduces"),
    "add-phase": ("phase_id", "outcome", "description", "area", "review_skill",
                  "blocked_by", "gate", "gate_clear", "park", "parent_branch"),
    "cancel": ("reason",),
    # `start` takes an id and writes the three fields `reference/orchestrator.md`
    # prescribes; its two flags are the exception to the readiness refusal, and
    # `cmd_start`'s door requires them together. `vf6` grades the row against
    # the real dispatch.
    "start": ("force", "reason"),
    # `done` closes what `start` opened, and `commit` is the row that makes the
    # verb worth having rather than an optional extra -- `cmd_done` refuses
    # without it, which is a different check from this one: this table says which
    # flags the verb READS, and the door says which of them it requires.
    "done": ("commit", "descriptive", "technical", "verified_by", "intent",
             "intent_basis", "no_change", "reason", "override_verdict",
             "from_return", "stage"),
    # `file-return` takes the role and nothing that could name a path; the
    # return itself arrives on stdin. A phase return adds the head its brief
    # was computed at, which keys the file, and the tasks that brief showed.
    "file-return": ("role", "head", "shown"),
    "scope": ("files", "tests_mode", "tests_add", "gate", "gate_clear",
              "gate_set", "gate_drop", "gate_add", "replace", "description",
              "risk", "blocked_by", "depends_on", "introduces", "waive", "phase",
              "tasks"),
    "retarget": ("gate", "gate_clear", "gate_drop", "gate_set", "area",
                 "outcome", "description", "rename", "parent_branch"),
    # `seed` writes where nothing exists yet, so it has no target to describe,
    # tag or rename -- only the one pair every gate-bearing verb offers, for a
    # caller who already knows the real command.
    "seed": ("gate", "gate_clear", "no_task"),
    # `next-id` prints an id and writes nothing; `--phase` is the phase a task id
    # belongs to, and the only flag it reads.
    "next-id": ("phase",),
    # `signoff` writes the one record a phase's `done` is derived from - the
    # review's verdict - and the paragraph sign-off owes the reader.
    # `--branch` and `--plan` are the group's: the branch several phases were
    # built on, and the read-only preview of what signing them off together owes.
    # `--bind` writes a group's branch and fork point before its invariants run;
    # `--no-evidence-reason` is the recorded why of a `passed` with no gate run.
    # `--accept <sha> --reason` takes a commit no member records into a group's
    # review, recorded with why.
    "signoff": ("verdict", "summary", "review_outcome", "branch", "plan", "bind",
                "no_evidence_reason", "accept", "reason", "accept_open",
                "carried"),
    # `settle` stores what the derivations already answer, over the whole plan -
    # or, with `--task`, the one task's stale wide gate and nothing else.
    "settle": ("task",),
    # `reopen` undoes one close and records why, so its one flag is `cancel`'s.
    "reopen": ("reason",),
    # `move` takes the phase the task goes to; the new id is allocated, never
    # passed, so there is no flag for it.
    "move": ("to",),
    # `block` records why, so its one flag is `cancel`'s too.
    "block": ("reason",),
    # `unblock` resets a spent attempt count on a human's word, and records it.
    "unblock": ("reason",),
    # `hold` and `release` record why, so their one flag is `block`'s too.
    "hold": ("reason",),
    "release": ("reason",),
    # `set-model` names the model and may record why.
    "set-model": ("model", "reason"),
    # `note` appends one entry, and its text is its one flag; the drive's
    # timing stages ride the same write on `--stage`.
    "note": ("text", "stage"),
    # `couple` writes `meta.coupling`: the test, what it is coupled to, and
    # the run that taught it. `--phases` is the only learning flag that may
    # be absent -- a coupling learned off a run with no phase scope narrows
    # nothing by phase, which is a legal answer and not a hole. `--caught` is
    # the other spelling: it records a catch on an entry that already exists
    # and takes none of the learning flags.
    "couple": ("test", "sources", "basis_run", "basis_head", "phases",
               "caught"),
    # `uncouple` drops one entry by the test alone; it shares `--test` with
    # `couple` and reads nothing else `couple` does.
    "uncouple": ("test",),
    # `finding` takes a finding's four flagged fields, one flag per field and
    # spelled as the field; the id is allocated, never passed.
    "finding": ("severity", "file", "issue", "resolution", "findings_file",
                # `--role reviewer`: the reviewer's whole return on stdin,
                # recorded in the shard; a phase review adds the head its
                # brief was computed at and the tasks that brief showed.
                "role", "head", "shown"),
    # `resolve-finding` names the fix task and, when it has not recorded one,
    # the commit - `done`'s `--commit`, the same SHA in the same shape.
    "resolve-finding": ("fix_task", "commit"),
    # `correct` takes the two texts a sign-off wrote and nothing else; it has
    # no `verdict` on purpose, so passing one is refused as a misplaced flag.
    "correct": ("review_outcome", "summary"),
    # `bug-add` writes one bug in the shape `commands/bug.md` spells; the
    # title is the positional and the id is allocated, so neither is a flag.
    # `--severity` is shared with `finding`, whose field takes the same words.
    "bug-add": ("severity", "description", "files", "repro", "expected",
                "actual", "reported_by", "ado", "ado_parent", "ci_run",
                "phase"),
    # `bug-close` takes the bug id as its positional, the closing word, the
    # reason that becomes `notes`, and - for `fixed` alone - the commit.
    "bug-close": ("status", "reason", "commit"),
    # `reindex` derives everything it writes, so it reads no flag of its own.
    "reindex": (),
    # `mute` writes one `meta.muted` entry, one flag per field; `unmute`
    # drops one by the test alone, `uncouple`'s shape.
    "mute": ("test", "reason", "owner", "until", "bug"),
    "unmute": ("test",),
    # `record-listing` writes `meta.phaseGate.derived`'s listing pair, the
    # spelling a narrowed gate runs under, and the command whose answer the
    # pair is trusted on - all four required, one flag per field.
    "record-listing": ("listing_all", "listing_related", "spelling",
                       "verified_on"),
    # `build-command` sets, replaces or drops ONE `meta.buildCommands` key. The
    # command's dest is `build_command` and not `command`, which the parser
    # already holds for the verb word itself.
    "build-command": ("build_command", "replace", "remove", "reason"),
    # `trail-since` moves `meta.trailSince`: the new time, and why.
    "trail-since": ("at", "reason"),
    # `default-skills` sets, replaces or drops `meta.defaultSkills`, the plan-wide
    # list `_areas.resolve_skills` reads before the areas'. It names its list
    # with the `--skills` flag `add` already holds, so the two verbs spell a
    # skill list one way.
    "default-skills": ("skills", "replace", "remove", "reason"),
}


def _list_help(what, example, empties=True):
    """The `--help` text every comma-list flag carries: the separator, that the
    flag repeats, and an example - the separator used to be guessed. `empties`
    is whether `--flag ""` empties the field, which holds for the id lists and
    `--verified-by` and not for `--files` (a scope with no files is refused)."""
    return ("%s, comma-separated; the flag may also repeat, and the values join "
            "in order (e.g. %s, or the same flag once per value)%s"
            % (what, example, ". An empty value empties the field" if empties
               else ""))


def _entry_help(lead):
    """The `--help` text of a list flag taking one entry per flag: its entries
    may carry a comma of their own, so a comma splits nothing, and a value
    whose every comma part reads as an entry is refused (`read_list_flags`)."""
    return ("%s; one entry per flag, repeat it for several - a value whose "
            "every comma-joined part reads as an entry on its own is refused, "
            "never stored as one" % (lead,))


def build_parser():
    """The parser, reachable without starting a process.

    EXTRACTED FOR THREE READERS, and P26.1 did the same to `audit-doctor.py` for
    the first of them. `_help.command_choice_drift` constructs a command's parser
    and asks argparse itself which values a flag takes, and a parser built inside
    `main()` cannot be asked; `supplied_flags` below needs a SECOND instance of
    the same parser, and a second copy of the construction is how the two would
    come to disagree about which flags exist; and a case can read the option
    surface without driving a command.
    """
    p = argparse.ArgumentParser(prog="audit-task.py", add_help=True)
    p.add_argument("command",
                   choices=["add", "add-phase", "cancel", "scope",
                            "retarget", "start", "done", "seed", "next-id",
                            "signoff", "settle", "reopen", "move", "block",
                            "unblock", "hold", "release", "set-model", "note",
                            "couple", "uncouple", "finding", "resolve-finding",
                            "correct", "bug-add", "bug-close", "reindex", "mute", "unmute",
                            "record-listing", "build-command",
                            "default-skills", "file-return", "trail-since"])
    p.add_argument("title", nargs="?", default="")
    p.add_argument("manifest", nargs="?", default=None)
    p.add_argument("--phase", default=None)
    p.add_argument("--no-task", dest="no_task", action="store_true",
                   default=False,
                   help="seed: write the phase alone, without the placeholder "
                        "task")
    p.add_argument("--park", action="store_true", default=False,
                   help="add-phase: write the phase as a parked proposal instead, to "
                        "materialize on the development branch after this branch merges")
    p.add_argument("--skills", default=None,
                   help="add: the task's skills, comma-separated (the literal "
                        "null opts the task out); default-skills: the "
                        "plan-wide default list, comma-separated")
    p.add_argument("--model", default=None)
    p.add_argument("--files", action="append", default=None,
                   help=_list_help("repo-relative paths", "--files src/a.ts,src/b.ts",
                                   empties=False))
    # `add` only. The patterns for what this task PRODUCES, beside the list of
    # what it edits: a comma list like `--files`, and anchored at a literal
    # directory name so a plan cannot declare the whole tree and switch the plan
    # gate off through the door built to keep it on.
    # `add` and `scope`. The kind of change the task makes, which is a JUDGEMENT the
    # caller owns; the files it implies are read off the repo by
    # `_scope_companions`. Repeatable, one value per flag.
    p.add_argument("--introduces", action="append", default=None,
                   metavar="KIND",
                   help="add, scope: a change the task makes whose files its "
                        "description does not name - `dependency:<name>` (the "
                        "package manifest and the lockfile on disk), "
                        "`user-strings` (every locale file), or `delete:<path>` "
                        "/ `rename:<path>` (start then demands each file "
                        "importing it); the flag may repeat")
    p.add_argument("--outputs", default=None)
    # `scope` only. A reader of a declared file that `start` would refuse over,
    # answered with the reason the task's change cannot reach it instead of a
    # declaration; recorded as a dated note. Repeatable, one value per flag.
    p.add_argument("--waive", action="append", default=None,
                   metavar="PATH: WHY",
                   help=_entry_help(
                       "scope: `<path>: <why this task's change cannot reach "
                       "it>` - a reader `start` names that the task will not "
                       "edit"))
    # `scope --phase` only: which of the phase's tasks take the declaration.
    p.add_argument("--tasks", default=None, metavar="all|ID,ID",
                   help="scope --phase: `all`, or the ids of the phase's tasks "
                        "that take the --files +/--waive declaration; each "
                        "pending one takes only the part of it in its own owed "
                        "set, and running or finished ones are skipped")
    p.add_argument("--risk", choices=["low", "med", "high"], default=None)
    p.add_argument("--blocked-by", dest="blocked_by", action="append", default=None,
                   help=_list_help("task, phase or decision ids",
                                   "--blocked-by P2.1,P3"))
    p.add_argument("--depends-on", dest="depends_on", action="append", default=None,
                   help=_list_help("task ids", "--depends-on P2.1,P2.2"))
    p.add_argument("--description", default="", help=_PROSE_HELP)
    # `retarget --rename "<new title>"`. Not `--title`: this verb's
    # POSITIONAL slot is called `title` and carries the phase id, so the flag
    # would shadow it. A phase title is not decoration - `_branch.slugify` turns
    # it into the branch's `{slug}` - which is why it is corrected through a verb
    # that can refuse rather than by hand.
    p.add_argument("--rename", default="", metavar="TITLE", help=_PROSE_HELP)
    # `add-phase` and `retarget`, for `_branch.parent_branch`'s own chain:
    # `phase.parentBranch ?? meta.developmentBranch ?? "main"`. Validated as
    # an existing local branch before it is written - a parent nothing can
    # fork from writes a phase `start` can only refuse once work on it
    # begins, by name (`_phase_entry`'s own "forks from" refusal). `retarget`
    # refuses it once the phase has a branch, `--rename`'s own reason: the
    # fork point it would describe is already recorded.
    p.add_argument("--parent-branch", dest="parent_branch", default=None,
                   metavar="NAME",
                   help="add-phase, retarget: the branch this phase forks "
                        "from, instead of meta.developmentBranch - an "
                        "existing local branch, or refused")
    p.add_argument("--tests-mode", dest="tests_mode",
                   choices=["tdd", "regression", "gate-only"], default=None)
    p.add_argument("--tests-add", dest="tests_add", action="append",
                   default=None,
                   help=_entry_help("add, scope: a `<path>: <what it asserts>` "
                                    "entry"))
    p.add_argument("--gate", action="append", default=None,
                   help=_entry_help("add, add-phase, retarget, scope: a gate "
                                    "entry - a meta.buildCommands key or a "
                                    "command"))
    # `retarget` AND `scope`, for the SAME reason: `--gate` REPLACES on both a
    # phase and a task, and the gap is that no VALUE of it spells "none" -
    # `--gate ""` writes a gate holding an empty command, which is a gate that
    # cannot run rather than the absence of one. `_phase_gate` documents the
    # empty gate as a designed state, and it is what a wrongly-guessed gate
    # needs.
    p.add_argument("--gate-clear", dest="gate_clear",
                   action="store_true")
    # `retarget` only (`VERB_FLAGS["retarget"]`). `--gate-drop` names entries to
    # REMOVE one at a time (`append`, so it can repeat); `--gate-set` REPLACES
    # the whole gate, which is `--gate`'s own operation under a name that takes
    # several values without the repeated-flag spelling `--gate` already uses
    # for the same thing. `nargs="*"` and not `"+"`: a caller who passes NO
    # value is answering "the empty gate", which is THIS verb's own refusal
    # ("an empty gate is --gate-clear, which says so") -- argparse's own usage
    # error for a starved `"+"` would answer instead, in argparse's words and
    # not this project's.
    #
    # `nargs="*"` TAKES EVERY WORD AFTER IT, so `scope <id> --gate-set a b
    # <manifest>` arrives as three gate entries and no manifest. Two readings
    # keep that from writing the plan's path into the gate:
    # `_manifest_beside_gate_set` hands the last value back as the manifest
    # when none was given and the loader reads that file as a plan, and
    # `_gate_write_refusal` refuses a plan's path as a gate entry wherever it
    # stands (a manifest written before the flag, and again after it).
    p.add_argument("--gate-drop", dest="gate_drop", action="append",
                   default=None,
                   help="retarget, scope: drop one gate entry, matched whole; "
                        "one entry per flag, repeat it for several")
    p.add_argument("--gate-set", dest="gate_set", nargs="*", default=None,
                   help="retarget, scope: replace the gate with these entries, "
                        "one per word - a word whose every comma-joined part "
                        "is a meta.buildCommands key is refused, never stored "
                        "as one")
    # `scope` only. The way to grow a task's gate without restating it: a lone
    # `--gate` that leaves out an entry the task holds is refused unless
    # `--replace` says the drop is meant (`_scope_gate_refusal`).
    p.add_argument("--gate-add", dest="gate_add", action="append",
                   default=None,
                   help=_entry_help(
                       "scope: append a gate entry, keeping every entry of the "
                       "gate that grades the task - a task with no gate of its "
                       "own starts from its phase's testGate, and one whose "
                       "gate was cleared from nothing"))
    p.add_argument("--project-dir", dest="project_dir", default=None)
    p.add_argument("--reason", default=None, help=_PROSE_HELP)
    p.add_argument("--verdict", default=None, choices=list(_mio.SIGNOFF_VERDICTS),
                   help="signoff: the sign-off verdict the phase's review reached")
    p.add_argument("--summary", default=None, metavar="TEXT", help=_PROSE_HELP)
    p.add_argument("--review-outcome", dest="review_outcome", default=None,
                   metavar="TEXT", help=_PROSE_HELP)
    p.add_argument("--branch", default=None, metavar="NAME",
                   help="signoff: the one branch a group of phases was built on")
    p.add_argument("--plan", action="store_true", default=False,
                   help="signoff: print what a group sign-off owes, write nothing")
    p.add_argument("--accept", action="append", default=None, metavar="SHA",
                   help="signoff: " + _list_help(
                       "commits on a group's branch no member records, taken "
                       "into its review; needs --reason", "--accept a1b2c3,d4e5f6",
                       empties=False))
    p.add_argument("--bind", action="store_true", default=False,
                   help="signoff: record a group's branch and baseRef, nothing else")
    p.add_argument("--accept-open", dest="accept_open", action="append",
                   default=None, metavar="FINDING=REASON",
                   help=_entry_help("signoff: leave an open finding open, on "
                                    "the human's recorded reason"))
    p.add_argument("--carried", action="append", default=None,
                   metavar="FINDING=ID",
                   help=_entry_help("signoff: an open finding now carried by "
                                    "this bug or task of the plan"))
    p.add_argument("--no-evidence-reason", dest="no_evidence_reason", default=None,
                   metavar="TEXT", help=_PROSE_HELP)
    # add-phase only. `--id` rather than a positional: the title is the
    # positional every verb here already spends, and an OPTIONAL id read off
    # position two would be indistinguishable from the optional `manifest`.
    p.add_argument("--id", dest="phase_id", default=None)
    p.add_argument("--outcome", default=None, help=_PROSE_HELP)
    p.add_argument("--area", default=None)
    p.add_argument("--review-skill", dest="review_skill", default=None)
    # `done` only. The SHA of the commit the task's work landed in, which is what
    # `task.commit` has always been and what `_commit_trail` asks git about. Not
    # `--sha`: the field is `commit` on every surface that renders it, and a flag
    # spelled differently from the field it writes is one more translation for a
    # reader to keep straight.
    p.add_argument("--commit", default=None)
    # ...and the two halves of `task.outcome`, spelled with the schema's own field
    # names. `--outcome` was already taken by a PHASE's `desiredOutcome` on
    # `add-phase` and `retarget`, and reusing one flag for two different fields on
    # two different nouns is how a caller writes the right words into the wrong
    # place.
    p.add_argument("--descriptive", default=None, metavar="TEXT", help=_PROSE_HELP)
    p.add_argument("--technical", default=None, metavar="TEXT", help=_PROSE_HELP)
    # `verifiedBy`: the test names this task added, the field the close in
    # `reference/execute-task.md` step 4c fills beside the outcome. A comma list of names for
    # `--blocked-by`'s reason, and `--verified-by ""` empties it for the same one.
    p.add_argument("--verified-by", dest="verified_by", action="append",
                   default=None,
                   help=_list_help("test names", "--verified-by t_refund,t_retry"))
    # `done` only. The reviewer's own per-task verdict on whether the diff
    # does what `description` asked - `matches` / `diverges` / `cannot-tell`,
    # never a bare flag: an ENUM argparse grades, so this needs no place on
    # `PROSE_FLAGS` beside `--model` and `--tests-mode` for the same reason.
    # ABSENT IS ITS OWN ANSWER and is not this flag's default word: a close
    # that never passes `--intent` records no `intentCheck` at all, which is
    # what tells "no answer" apart from an explicit "matches".
    p.add_argument("--intent", choices=list(INTENT_ANSWERS), default=None)
    # ...and the reason beside `not-asked`, which the door requires for that word
    # alone: it is the one answer no reviewer gave.
    p.add_argument("--intent-basis", dest="intent_basis", default=None,
                   metavar="TEXT", help=_PROSE_HELP)
    # `done` only. The close whose answer was that nothing needed to change: no
    # commit, and `--reason` says why.
    p.add_argument("--no-change", dest="no_change", action="store_true",
                   default=False)
    # `start` only. Starts a task its references say is not ready, and the door
    # requires `--reason` beside it: the exception is recorded on the
    # `task.start` row, and an exception with no reason is one nobody can judge.
    p.add_argument("--force", action="store_true", default=False,
                   help="start: promote a task that is still waiting on "
                        "unmet references, or whose phase another session "
                        "has claimed while that session may still hold a live "
                        "run of it (the claim is replaced); needs --reason, "
                        "which the task.start row records")
    # `done` only. Why this close stands over a newest gate verdict that refuses
    # it - `commit-task-work.py`'s flag for the same act; the close is journaled
    # with it, and refused without it.
    p.add_argument("--override-verdict", dest="override_verdict", default=None,
                   metavar="TEXT", help=_PROSE_HELP)
    # `done` only. Close from the filed returns of the task's current start:
    # the outcome, verifiedBy and redFirst off the executor's, the intent
    # answer off the reviewer's.
    p.add_argument("--from-return", dest="from_return", action="store_true",
                   default=False,
                   help="done: take the outcome, verifiedBy, redFirst and the "
                        "intent answer from the returns filed for this start")
    p.add_argument("--stage", action="append", default=None, metavar="JSON",
                   help="note, done: one timing stage (kind, startedAt, ms, "
                        "basis; round, runId) appended to the task's timing in "
                        "the same write; the flag may repeat")
    # `file-return` only. Whose return arrives on stdin; no value names a path.
    # No `choices`: argparse would refuse on stderr before `main` buffers
    # anything, so the door grades the word and says it takes no path.
    p.add_argument("--role", default=None,
                   help="file-return: %s; finding: reviewer" % (
                       "|".join(_fr.RETURN_ROLES),))
    # `settle` only. One task id: settle that task's stale wide gate alone.
    p.add_argument("--task", default=None, metavar="ID",
                   help="settle: settle only this task's stale wide gate and "
                        "write only its phase's shard")
    # `move` only. The phase the task moves into - `--phase` stays `add`'s, where
    # it names the phase a new task is born in.
    p.add_argument("--to", default=None, metavar="PHASE")
    # `note` only. The note itself, appended to `notes[]` verbatim.
    p.add_argument("--text", default=None, metavar="TEXT", help=_PROSE_HELP)
    # `add` only. Build and validate the task in memory and write nothing.
    p.add_argument("--dry-run", dest="dry_run", action="store_true", default=False,
                   help="add: build the task and validate the plan with it, and "
                        "write nothing - no manifest, no journal row; beside "
                        "--from-file it does the same for the whole batch")
    # `add` only. A FAILED-FIRST fix task: point the new task's gate at the
    # suites a red sign-off run's own steps NAMED as failing, rather than at
    # the ordinary tests.add/files/phase-wide chain. The runId is opaque and
    # looked up through `_evidence_io.row_by_run`, never parsed -- see
    # `_failing_from_lookup`'s docstring for the three things the row must be.
    # `add` only. A phase and its tasks from one JSON file, in one write; the
    # file carries every field, so no other `add` flag is read beside it but
    # `--dry-run`, which is a mode of the call and not a field.
    p.add_argument("--from-file", dest="from_file", default=None,
                   metavar="PATH",
                   help="add: a new phase and its tasks from one JSON file "
                        "{request, openChoices, phase, tasks}, or `-` for that "
                        "document on stdin, written in one call and "
                        "revalidated once")
    p.add_argument("--failing-from", dest="failing_from", default=None,
                   metavar="RUNID",
                   help="add: point the new task's gate at the suites this "
                        "run's own steps named as failing")
    # `couple`/`uncouple` only. `--test` names the entry both verbs act on;
    # `--sources`, `--basis-run`, `--basis-head` and `--phases` belong to
    # `couple` alone (`VERB_FLAGS["couple"]`), one per field of the
    # `meta.coupling` entry `_check_coupling` grades.
    p.add_argument("--test", default=None, metavar="PATH",
                   help="couple/uncouple: the test file the entry is about")
    p.add_argument("--sources", action="append", default=None,
                   help=_list_help("repo-relative source paths",
                                   "--sources src/a.ts,src/b.ts",
                                   empties=False))
    p.add_argument("--basis-run", dest="basis_run", default=None,
                   metavar="RUNID",
                   help="couple: the evidence row that taught this coupling")
    p.add_argument("--basis-head", dest="basis_head", default=None,
                   metavar="SHA",
                   help="couple: the HEAD the run examined")
    p.add_argument("--phases", action="append", default=None,
                   help=_list_help("phase ids", "--phases P2,P3"))
    # `couple` only, and never beside the learning flags above: the full run
    # whose runner named the already-coupled test as failing.
    p.add_argument("--caught", default=None, metavar="RUNID",
                   help="couple: a full run that named this coupled test as "
                        "failing; sets its lastCaught and changes nothing else")
    # `finding` only. A review finding's fields, spelled as the schema spells
    # them. `--severity` carries no `choices`: argparse would refuse on stderr
    # before `main` buffers anything, so `_finding_refusal` grades the word and a
    # `--json` caller still receives one object.
    p.add_argument("--severity", default=None,
                   help="finding: %s" % ("|".join(_phases.FINDING_SEVERITY),))
    p.add_argument("--file", default=None, metavar="PATH",
                   help="finding: the repository-relative path, optionally "
                        "path:lines")
    p.add_argument("--issue", default=None, metavar="TEXT", help=_PROSE_HELP)
    p.add_argument("--resolution", default=None, metavar="TEXT", help=_PROSE_HELP)
    # ...or the whole batch a review returned: a JSON list of those four fields,
    # read off a file or `-` (stdin), written under ONE lock in ONE write.
    p.add_argument("--findings-file", dest="findings_file", default=None,
                   metavar="PATH",
                   help="finding: a JSON list of {severity, file, issue, "
                        "resolution}, or - for stdin; recorded in one write")
    # `resolve-finding` only. The task whose commit settles the finding.
    p.add_argument("--fix-task", dest="fix_task", default=None, metavar="TASK",
                   help="resolve-finding: the task whose commit settles it")
    # `add` only. The findings of the new task's own phase it is added to fix,
    # written as `task.fixes` and each finding's `fixTask` in the same write.
    p.add_argument("--fixes", action="append", default=None, metavar="FINDING",
                   help="add: " + _list_help("review finding ids of the task's "
                                             "own phase", "--fixes P3-R1,P3-R2",
                                             empties=False))
    # `file-return` only, for a PHASE return: the head the reviewer's brief was
    # computed at, which keys the file.
    p.add_argument("--head", default=None, metavar="SHA",
                   help="file-return, finding: a phase return's head, as its "
                        "brief names it")
    # `file-return` only, for a PHASE return: the tasks its brief showed, which
    # the verb records as what that round reviewed.
    p.add_argument("--shown", default=None, metavar="ID@SHA,...",
                   help="file-return, finding: the tasks a phase brief showed, as its "
                        "filing command names them")
    # `bug-add` only. The three sentences of a bug report beside its
    # `--description`, one flag per field and spelled as the field. The title
    # stays the POSITIONAL, for `--rename`'s reason above: a `--title` flag
    # would shadow the slot every verb here already names `title`.
    p.add_argument("--repro", default=None, metavar="TEXT", help=_PROSE_HELP)
    p.add_argument("--expected", default=None, metavar="TEXT", help=_PROSE_HELP)
    p.add_argument("--actual", default=None, metavar="TEXT", help=_PROSE_HELP)
    # `bug-add` only, for the import `/audit:sync pull bugs` makes: who
    # reported it, and the board card and its parent as JSON objects the verb
    # stamps as imported.
    p.add_argument("--reported-by", dest="reported_by", default=None,
                   metavar="NAME",
                   help="bug-add: who reported the bug (the ledger identity)")
    # `bug-add` only: the red CI run this bug is filed for, and `--phase` the
    # phase whose `ci` records it. The one way to write the CI cadence's
    # reporter (`_ci_run_bug_refusal`); `full-gate.py --ci-run` no longer
    # files a bug, so only a person or an older release writes it.
    p.add_argument("--ci-run", dest="ci_run", default=None, metavar="RUNID",
                   help="bug-add: file the CI cadence's bug for this red run, "
                        "which --phase's ci records")
    p.add_argument("--ado", default=None, metavar="JSON",
                   help="bug-add: the board card this bug imports, "
                        "'{\"id\": <int>, \"url\": ...}'")
    p.add_argument("--ado-parent", dest="ado_parent", default=None,
                   metavar="JSON",
                   help="bug-add: the card's board parent, '{\"id\": <int>, "
                        "\"type\": ..., \"title\": ..., \"url\": ...}'; omit "
                        "it for a card with none")
    # `bug-close` only. No `choices`, for `--severity`'s reason: the door
    # grades the word so a `--json` caller still receives one object.
    p.add_argument("--status", default=None,
                   help="bug-close: %s" % ("|".join(_BUG_CLOSE_WORDS),))
    # `mute` only. The `meta.muted` fields `--test` and `--reason` do not
    # already carry: who answers for lifting it, the last UTC day it holds,
    # and the bug tracking the failure it hides.
    p.add_argument("--owner", default=None, metavar="NAME",
                   help="mute: who answers for lifting the mute")
    p.add_argument("--until", default=None, metavar="YYYY-MM-DD",
                   help="mute: the last UTC calendar day the mute holds, "
                        "inclusive")
    p.add_argument("--bug", default=None, metavar="BUGID",
                   help="mute: the bugs[] id tracking the failure it hides; "
                        "add: the open bug this task fixes")
    # `record-listing` only: the four commands `meta.phaseGate.derived` keeps.
    p.add_argument("--listing-all", dest="listing_all", default=None,
                   metavar="CMD",
                   help="record-listing: lists every suite, one path per line, "
                        "with no {paths} placeholder")
    p.add_argument("--listing-related", dest="listing_related", default=None,
                   metavar="CMD",
                   help="record-listing: lists the suites related to {paths}, "
                        "one per line")
    p.add_argument("--spelling", default=None, metavar="CMD",
                   help="record-listing: runs the suites named by {paths}")
    p.add_argument("--verified-on", dest="verified_on", default=None,
                   metavar="CMD",
                   help="record-listing: run now, and its answer stored as the "
                        "version the listing is trusted on")
    # `build-command` only: the key is the positional, and what it does to it is
    # one of these. The command's dest is not `command` - that is the verb word.
    p.add_argument("--command", dest="build_command", default=None,
                   metavar="CMD",
                   help="build-command: the command the key runs, written "
                        "byte for byte")
    p.add_argument("--replace", action="store_true", default=False,
                   help="build-command: overwrite a key that already exists "
                        "(refused without it, naming the current value); "
                        "default-skills: overwrite a list the plan already "
                        "holds; scope: let a --gate list drop the entries it "
                        "leaves out")
    p.add_argument("--remove", action="store_true", default=False,
                   help="build-command: drop the key (refused while a "
                        "phase's testGate or a task's tests.gate names it); "
                        "default-skills: drop meta.defaultSkills")
    p.add_argument("--at", default=None, metavar="YYYY-MM-DDTHH:MM:SSZ",
                   help="trail-since: the UTC time the trail is meant to be "
                        "complete from; not in the future")
    p.add_argument("--takeover", action="store_true")
    p.add_argument("--json", action="store_true", dest="as_json")
    return _claude_home.attach_usage_hint(p)


def option_dests(parser=None):
    """{dest: "--flag"} for every OPTION the parser declares.

    Off `_actions`, which is `_help.parser_choices`' reason too: argparse is the
    thing the command runs on, so it is the only answer that cannot be a second
    opinion. Positionals are absent by construction -- `command`, `title` and
    `manifest` are read by every verb's door and are not flags anybody can
    misplace -- and so is `--help`, which argparse answers itself.
    """
    out = {}
    for action in getattr(parser or build_parser(), "_actions", ()):
        if not action.option_strings or action.dest in ("help", "==SUPPRESS=="):
            continue
        longest = [f for f in action.option_strings if f.startswith("--")]
        out[action.dest] = longest[0] if longest else action.option_strings[0]
    return out


# --- the list flags: one reader for every option taking several values -------
# A list flag's value joined by commas used to mean two things across the flags
# of one verb: `--files a,b` read as two paths, while `--tests-add a.py,b.py`
# stored the one entry `a.py,b.py` and `--gate a,b,c` stored three build keys as
# one shell command. So every option taking several values has a row here
# naming how its values are read, and `_dispatch` hands each of them to
# `read_list_flags` before any verb's door runs:
#
# - `split`: identifiers and paths, which carry no comma of their own, so the
#   comma separates entries - `_split_csv`'s reading, applied once, here.
# - every other reading: one entry per flag, because an entry may carry a comma
#   of its own (a command's argument, a sentence). A value whose every comma
#   part reads as an entry of that flag (`_phases.joined_entry_parts`) is
#   refused, naming the spelling once per entry - never split on a guess, and
#   never stored whole. Each part has to read as a WHOLE entry, not merely
#   contain one: the free-text half of an entry may itself hold a comma
#   followed by a file name, a `word:` or an `x=y`.
# - `held`: a value naming an entry the field already holds, which stores
#   nothing - `--gate-drop`. A plan written before the reader existed may hold
#   a joined entry, and the drop is the way to remove it, so the value is
#   passed as given and the door that holds the gate answers held or not held.
# - `object`: one JSON object per flag - `--stage`. Its commas are the
#   object's own, so it is never read as joined; `_stage_values` grades it.
#
# `add --from-file` reads the same table, and `CSV_FLAG_READINGS` beside it:
# each list key of the batch carries the reading of the flag that writes it
# (`batch_list_fields`). An item at a `split` key is split as its flag splits
# it (`split_batch_items`), so `"files": ["a.py,b.py"]` is two paths as
# `--files a.py,b.py` is; an item at any other key that reads as several
# entries is refused naming its field path, never split and never stored whole.
#
# `list_flag_gaps` holds this table to the parser in both directions, and the
# suite's `lr1` reports either gap by name, so a list option added later
# cannot reach a door without a row. What that walk cannot see is a
# single-value option whose value is a comma list (`--skills`, `--outputs`,
# `--area`): argparse records nothing that tells such a value from prose, so
# each of their readers calls `_split_csv` itself and their rows are
# `CSV_FLAG_READINGS`, written by hand - nothing derives them from the parser.
LIST_FLAG_READINGS = {
    "files": "split", "blocked_by": "split", "depends_on": "split",
    "verified_by": "split", "sources": "split", "phases": "split",
    "fixes": "split", "introduces": "split", "accept": "split",
    "tests_add": "tests-add",
    "gate": "gate", "gate_add": "gate", "gate_drop": "held",
    "gate_set": "gate",
    "waive": "waiver",
    "accept_open": "pair", "carried": "pair",
    "stage": "object",
}
CSV_FLAG_READINGS = {"skills": "split", "outputs": "split", "area": "split"}

# The key half has the shape a plan's finding ids carry, `<phaseId>-<letters>
# <n>`: the letters are wider than the `R` sign-off mints, because findings
# recorded by hand carry others. A reason's own `n=3` has no such key.
_PAIR_PART = re.compile(r"\A[^\s=,]+-[A-Za-z]+[0-9]+=\S")


def _joined_tests_add(value, _keys):
    """`tests.add` entries joined, each part a whole entry."""
    return _phases.joined_tests_add_parts(value)


def _joined_gate(value, keys):
    """`meta.buildCommands` keys joined; a value that is a key is one entry."""
    if value in keys:
        return None
    return _phases.joined_entry_parts(value, lambda part: part in keys)


def _part_is_waiver(part):
    """A `--waive` part of the `<path>: <why>` shape, its path naming a file."""
    match = _WAIVER.match(part)
    return bool(match) and _rules.tests_add_path(match.group(1)) is not None


def _joined_waiver(value, _keys):
    """`<path>: <why>` waivers joined."""
    return _phases.joined_entry_parts(value, _part_is_waiver)


def _joined_pair(value, _keys):
    """`<findingId>=<text>` pairs joined."""
    return _phases.joined_entry_parts(
        value, lambda part: bool(_PAIR_PART.match(part)))


# reading -> (the parts of a joined value or None, what each part is)
_ENTRY_READINGS = {
    "tests-add": (_joined_tests_add, "each part is a whole tests.add entry"),
    "gate": (_joined_gate, "each part is a meta.buildCommands key"),
    "waiver": (_joined_waiver, "each part is a `<path>: <why>` waiver"),
    "pair": (_joined_pair, "each part is a `<findingId>=<text>` pair"),
}


def joined_parts(reading, value, build_keys=()):
    """The entries `value` holds when it is several of `reading`'s entries
    joined by commas, else None - the one answer the list-flag reader and
    the batch reader both ask. A `split` value is several when it splits
    into two or more parts; a `held` value is never read as joined."""
    if reading == "split":
        parts = _split_csv(value) if isinstance(value, str) else []
        return parts if len(parts) > 1 else None
    row = _ENTRY_READINGS.get(reading)
    return row[0](value, build_keys) if row else None


def _takes_several(action):
    """Whether argparse collects several values for this option."""
    if not action.option_strings:
        return False
    if type(action).__name__ in ("_AppendAction", "_ExtendAction"):
        return True
    nargs = action.nargs
    return nargs in ("*", "+") or (isinstance(nargs, int) and nargs > 1)


def list_flag_gaps(parser=None, readings=None):
    """`{"unread": [flag], "stale": [dest]}` - the options taking several
    values that `readings` (`LIST_FLAG_READINGS` by default) has no row for,
    and the rows naming no such option. Both empty is the table and the
    parser agreeing; either list non-empty is a list flag the shared reader
    would not see, or a row reading nothing."""
    readings = LIST_FLAG_READINGS if readings is None else readings
    parser = parser or build_parser()
    spelled = option_dests(parser)
    several = dict((a.dest, spelled.get(a.dest, a.dest))
                   for a in getattr(parser, "_actions", ())
                   if _takes_several(a))
    return {"unread": sorted(flag for dest, flag in several.items()
                             if dest not in readings),
            "stale": sorted(dest for dest in readings if dest not in several)}


def _split_list_values(values):
    """`--files a,b`'s reading of one list option's values: each value split
    on commas, an empty part dropped. A `+` or `-` opening a value opens each of
    its parts that carries no operator of its own, which is `_files_delta`'s
    reading of an additive or a removing value - a part opening with `+` or `-` keeps it,
    so the `--files` refusals still name what was typed - and a value
    yielding no part is kept as given: `--depends-on ""` is how a field is
    emptied, and its readers ask for the value, not for a part of it."""
    out = []
    for value in values:
        text = value.strip() if isinstance(value, str) else None
        lead = text[0] if text and text[0] in "+-" else ""
        parts = _split_csv(text[1:] if lead else text) if text else []
        if not parts:
            out.append(value)
            continue
        out.extend(p if p.startswith(("+", "-")) else lead + p for p in parts)
    return out


def _joined_refusal(dest, reading, value, parts):
    """The refusal for a one-entry-per-flag value that reads as several."""
    parser = build_parser()
    flag = option_dests(parser).get(dest, dest)
    action = next((a for a in parser._actions if a.dest == dest), None)
    if action is not None and action.nargs in ("*", "+"):
        spelled = "%s %s" % (flag, " ".join(shlex.quote(p) for p in parts))
    else:
        spelled = " ".join("%s %s" % (flag, shlex.quote(p)) for p in parts)
    return ("[audit-task] %s takes one entry per flag, and %r reads as %d "
            "entries joined by commas (%s) - a comma joins nothing here, so "
            "the value would be stored as one entry. Pass each entry on its "
            "own: %s. Nothing written."
            % (flag, value, len(parts), _ENTRY_READINGS[reading][1], spelled))


def read_list_flags(args, build_keys=()):
    """`({dest: values}, refusal)` - every list option `args` carries, read
    through its `LIST_FLAG_READINGS` row: a `split` row's values split, any
    other row's values as given. `refusal` is the line for the first value
    that reads as several entries of a one-entry-per-flag option
    (`joined_parts`), and None when there is none. `build_keys` are the
    plan's `meta.buildCommands` keys, the entries a gate part may name.
    `args` is not changed; the caller sets what comes back."""
    values = {}
    for dest, reading in sorted(LIST_FLAG_READINGS.items()):
        raw = getattr(args, dest, None)
        if raw is None:
            continue
        raw = list(raw) if isinstance(raw, (list, tuple)) else [raw]
        if reading == "split":
            values[dest] = _split_list_values(raw)
            continue
        for value in raw:
            parts = joined_parts(reading, value, build_keys)
            if parts:
                return values, _joined_refusal(dest, reading, value, parts)
        values[dest] = raw
    return values, None


def _gate_build_keys(args, gate_values=None):
    """The plan's `meta.buildCommands` keys when a gate value holds a comma,
    else `()` with no read at all. The gate values are the gate flags' of
    `args`, or `gate_values` when given - a batch's gate items.

    READ BEFORE THE LOCK AND FOR ONE QUESTION, whether a gate value is keys
    joined by commas; the verb's door reads the plan again under the lock
    for everything it writes. A plan this cannot read gives `()`, so no gate
    value reads as joined keys - the door that follows refuses a missing or
    broken plan in its own words."""
    if gate_values is None:
        gate_values = [v for dest, reading in LIST_FLAG_READINGS.items()
                       if reading == "gate"
                       for v in (getattr(args, dest, None) or [])]
    if not any("," in str(v) for v in gate_values):
        return ()
    try:
        project = _resolve_project(args)
        config = _panel_write.read_config(project)
        mpath = (os.path.abspath(args.manifest) if args.manifest
                 else _panel_write._manifest_path(project, config))
        meta = _mio.load_manifest(mpath).get("meta") or {}
    except Exception:
        return ()
    keys = meta.get("buildCommands") if isinstance(meta, dict) else None
    return tuple(sorted(keys)) if isinstance(keys, dict) else ()


def phase_flag_map(parser=None):
    """`[(key, spelling), ...]` - each `PHASE_KEY_DESTS` key with its flag as the
    parser spells it, or `<dest>` for the positional, in `BATCH_PHASE_KEYS`
    order."""
    spelled = option_dests(parser)
    return [(key, spelled.get(dest, "<%s>" % (dest,)))
            for key, dest in PHASE_KEY_DESTS]


def phase_flag_help(parser=None):
    """The lines `add-phase --help` prints: the flag-to-key map, then the flags
    that write no key."""
    parser = parser or build_parser()
    spelled = option_dests(parser)
    lines = ["add-phase: the `phase` key of an `add --from-file` body each flag "
             "sets"]
    lines += ['  %-18s "%s"' % (flag, key) for key, flag in phase_flag_map(parser)]
    lines += ["  %-18s %s" % (spelled.get(dest, dest), what)
              for dest, what in PHASE_FLAGS_NO_KEY]
    lines.append("Every flag of every verb: audit-task.py --help")
    return lines


def supplied_flags(argv):
    """The dests actually PRESENT in `argv`, or None if argparse could not say.

    ASKED OF ARGPARSE AND NOT OF THE NAMESPACE, because a namespace cannot tell
    `--description ""` from a `--description` nobody passed: both hold the
    default. A second parser whose every option default is a sentinel can, and
    it costs one parse of an argv argparse has already accepted. Abbreviations
    (`--desc`) and the `--flag=value` spelling come out right for free, which a
    hand scan of `argv` would each get wrong separately.

    None RATHER THAN AN EMPTY SET on a parse the probe rejects: empty would mean
    "no flags were passed", which is the answer that lets every misplaced flag
    through. The caller refuses instead.

    THAT BRANCH IS DEFENSIVE AND `main` CANNOT REACH IT, said here because a
    reader owes no time to working out why there is no case for it there.
    Measured: the probe is the same parser over an argv the real parse has
    already accepted, so the only argv it rejects (`--gate --json`, where a
    flag's value looks like a flag) is one `main`'s own parse
    (`parse_intermixed_args`) rejects first,
    and `main` has returned E_USAGE before this is called. It is still not
    dropped -- a `None` the caller silently read as "no flags" is the whole
    defect this returns None to avoid -- and `vf9` drives it by calling this
    function directly, which is the only door it has.

    THE SENTINEL IS A FRESH LIST PER FLAG, AND ITS IDENTITY IS THE ANSWER. Two
    of argparse's own mechanics decide that. An `append` action APPENDS to its
    default, so a sentinel it cannot append to raises inside argparse; and a
    STRING default is passed through `type` on its way into the namespace, so a
    sentinel spelled as text would be graded against `choices` on the flags
    that declare them. A list is safe on both counts, argparse copies it before
    appending, and it sets an untouched default by reference -- so "the
    namespace still holds THIS object" is exactly "the flag was not passed".
    """
    probe = build_parser()
    marks = {}
    for action in getattr(probe, "_actions", ()):
        if action.option_strings:
            marks[action.dest] = []
            action.default = marks[action.dest]
    try:
        parsed = probe.parse_intermixed_args(argv)   # `main`'s parse, exactly
    except SystemExit:
        return None
    return set(dest for dest in option_dests(probe)
               if getattr(parsed, dest, None) is not marks.get(dest))


def readers_of(dest):
    """The verbs that read `dest`, in the order `VERB_FLAGS` declares them."""
    if dest in UNIVERSAL_FLAGS:
        return sorted(VERB_FLAGS)
    return [verb for verb in sorted(VERB_FLAGS) if dest in VERB_FLAGS[verb]]


def misplaced_flag_refusal(verb, supplied, flags=None):
    """The refusal for flags `verb` does not read, or None when there are none.

    EVERY MISPLACED FLAG, not the first one. `shell_eaten_gap` reports one hole
    and stops because a list there invites the reader to grade a severity that
    does not exist; here each flag names a DIFFERENT verb as the one that reads
    it, so a list is one round trip instead of one per flag.

    A FLAG NO VERB READS IS SAID DIFFERENTLY, and loudly. It is not a mistake in
    the call -- the caller cannot have got it right -- so the sentence points at
    the table rather than at them. What stops that line being reachable is the
    `vf` group in `tests/test_audit_task.py`, which derives each
    verb's reads off this file's own call graph and demands equality with
    `VERB_FLAGS` -- and the line exists anyway, because a check with no output
    for its own broken state is how a table stops meaning anything.

    NAMED AS WHAT IT IS. This paragraph and the message below both used to cite
    a `verb_flag_drift()` that was never written -- a comment naming a function,
    read as a promise that something checks this, with nothing behind it.
    """
    flags = flags if flags is not None else option_dests()
    known = set(VERB_FLAGS.get(verb) or ()) | set(UNIVERSAL_FLAGS)
    stray = sorted(d for d in (supplied or ()) if d not in known)
    if not stray:
        return None
    lines = ["[audit-task] `%s` does not read %s -- one parser serves every "
             "verb, so argparse accepted %s and the verb's writer would never "
             "have looked at %s. Nothing was written."
             % (verb, ", ".join(flags.get(d, d) for d in stray),
                "them" if len(stray) > 1 else "it",
                "them" if len(stray) > 1 else "it")]
    for dest in stray:
        who = [v for v in readers_of(dest) if v != verb]
        if who:
            lines.append("  %s is read by: %s"
                         % (flags.get(dest, dest),
                            ", ".join("`%s`" % v for v in who)))
        else:
            lines.append("  %s is read by NO verb on this parser, which is a "
                         "hole in `VERB_FLAGS` rather than a mistake in your "
                         "call -- please report it" % (flags.get(dest, dest),))
    return "\n".join(lines)


def json_refusal(code, lines):
    """`{ok: false, refused, findings}` for a refusal whose text went to `lines`.

    A `--json` caller parses stdout, and a refusal printed as prose there is a
    `json.loads` error standing in for the answer - so every refusal, from any
    door of any verb, reaches that caller as one object. `refused` is the
    message; `findings` are its `FINDING:` lines, apart, because they are the
    validator's own words and a consumer acting on them should not parse prose.
    """
    text = [ln for ln in lines if not ln.startswith("FINDING: ")]
    return json.dumps({"ok": False, "exit": code,
                       "refused": "\n".join(text).strip(),
                       "findings": [ln[len("FINDING: "):] for ln in lines
                                    if ln.startswith("FINDING: ")]},
                      indent=2, sort_keys=True)


# An id as the plan spells one: a phase, a task under it, a bug or a proposal.
_HEADLINE_ID = re.compile(r"(?<![\w.-])(?:P\d+(?:\.\d+[A-Za-z0-9-]*)?|BUG-\d+|"
                          r"PROP-[A-Za-z0-9-]+)(?![\w-]|\.\w)")
# Where a headline turns from what was written to what holds it: "P1.3 added TO
# P1", "P1.1 done IN P1". The ids after it are the container's, not the write's.
_HEADLINE_CONTAINER = re.compile(r" (?:in|to) ")


def _written_ids(headline):
    """The ids a headline names as the subject of its write."""
    subject = _HEADLINE_CONTAINER.split(headline.split(" -- ")[0], 1)[0]
    return set(_HEADLINE_ID.findall(subject))


def _say_acceptance_reading(description, out, subject=None):
    """Print how a description just written had its Acceptance list read, when
    that was not the plain parenthesised form - a statement, never a refusal,
    so the author sees the clauses the executor will be held to. The plain
    form and a description with no item print nothing (`reading_line`)."""
    line = _clause_coverage.reading_line(description, subject)
    if line:
        out("  " + line)


def _acceptance_key(description):
    """`{"acceptanceReading": {"shape", "items", "line"}}` for a `--json`
    result - the human form's reading line as data, its `line` empty where the
    human form prints none - or `{}` when the description holds no item, so a
    reader of the key never meets a reading of nothing."""
    summary = _clause_coverage.reading_summary(description)
    return {"acceptanceReading": summary} if summary else {}


def _batch_acceptance_key(tasks):
    """The batch form of `_acceptance_key`: one reading per task that holds an
    item, keyed by the id the task takes, or `{}` when none does."""
    readings = dict((t["id"], _clause_coverage.reading_summary(t.get("description")))
                    for t in tasks)
    kept = dict((tid, r) for tid, r in readings.items() if r)
    return {"acceptanceReading": kept} if kept else {}


def _decided_lines(body, ids):
    """The lines a write decided and the short form keeps: its gate basis, how
    the Acceptance list it wrote was read, the command that runs what it wrote,
    every warning about the gate and files of the task it wrote
    (`TASK_WARNING_LEADS`), and every warning naming an id it wrote. Any other
    warning - the validator's, about another item or the plan as a whole,
    re-printed by every write, and a verb's warning about the phase rather
    than the task - is what the short form drops and `--verbose` prints."""
    kept = []
    for line in body:
        text = line.strip()
        if text.startswith(("gate:", "acceptance:", "acceptance (",
                            "ready now -- ")):
            kept.append(text)
        elif text.startswith(TASK_WARNING_LEADS):
            kept.append(text)
        elif text.startswith("WARNING:") and ids & set(_HEADLINE_ID.findall(
                text.split(" - ")[0])):
            kept.append(text)
    return kept


def success_line(lines):
    """A write's short form: the verb's own headline, which names what was done
    to which id, and every file its `written:` lines name - then, a line each,
    what the write itself decided (`_decided_lines`). The warnings that reads
    as not the write's - the validator's about other ids, re-printed after
    each write, among them - are what this drops, and `--verbose` keeps."""
    body = [ln for ln in lines if ln.strip()]
    heads = [ln for ln in body if ln.startswith("[audit-task]")] or body
    written = [ln.strip()[len("written:"):].strip() for ln in body
               if ln.strip().startswith("written:")]
    # The headline carries the caller's own text on some verbs (a note, a
    # title), so it is the part cut when the line will not fit - the file
    # written is the record, and is kept whole.
    line = _output.success_line(
        heads[0], "; written: %s" % (", ".join(written),) if written else "")
    decided = _decided_lines(body, _written_ids(heads[0]))
    if not decided:
        return line
    # A `(text, payload)` answer is printed whole: the decided lines are the
    # write's own account and are never cut.
    return line, "\n" + "\n".join(decided)


def main(argv, out=print):
    p = build_parser()
    # `add-phase --help` answers with the flag-to-key map: argparse's own help is
    # one flat list over every verb and says which key no flag sets.
    verb = next((a for a in argv if not a.startswith("-")), None)
    if verb == "add-phase" and ("--help" in argv or "-h" in argv):
        for line in phase_flag_help(p):
            out(line)
        return 0
    # INTERMIXED, BECAUSE THE DOCUMENTED ORDER PUTS THE MANIFEST LAST. On some
    # interpreters this project still supports (3.9 measured), plain
    # `parse_args` stops filling positionals at the first option, so
    # `bug-add "<title>" --severity low --description d <manifest>` is
    # "unrecognized arguments" there.
    # The parser has no REMAINDER, no subparsers and no positional inside a
    # mutually exclusive group, which is all this call rules out. `supplied_flags`
    # makes the same call, so the flag census reads the same parse.
    if verb == "done" and _bare_technical(argv):
        text = ("REFUSED: --technical needs a value -- the account of what was "
                "done, or `-` to read it from stdin; nothing written")
        if "--json" in argv:
            out(json_refusal(E_USAGE, [text]))
        else:
            sys.stderr.write(text + "\n")
        return E_USAGE
    try:
        args = p.parse_intermixed_args(argv)
    except SystemExit as exc:
        return E_USAGE if exc.code else 0
    if not args.as_json:
        return _dispatch(args, argv, out)
    # UNDER `--json` THE OUTPUT IS BUFFERED, so a refusal can be handed over as
    # data: a verb that answers prints its one object and it is passed through
    # unchanged; one that refuses printed prose, which becomes `json_refusal`.
    lines = []
    code = _dispatch(args, argv, lines.append)
    if code != 0 and not _is_one_object(lines):
        out(json_refusal(code, "\n".join(str(x) for x in lines).splitlines()))
        return code
    for line in lines:
        out(line)
    return code


def _is_one_object(lines):
    """Is the buffered output exactly one JSON object?"""
    try:
        return isinstance(json.loads("\n".join(str(x) for x in lines)), dict)
    except ValueError:
        return False


def _dispatch(args, argv, out):
    """The checks every call gets, then the verb's door."""
    # This check comes FIRST because it is the cheapest true thing that can be
    # said about this call: a flag the verb does not read is a usage error whatever
    # its value, and asking about the VALUE of a flag nothing will read would be
    # grading input that has no reader.
    supplied = supplied_flags(argv)
    if supplied is None:
        # A parse argparse has already accepted must parse again. Saying so beats
        # continuing with an empty census, which reads as "no flags were passed"
        # and lets every misplaced flag through.
        out("[audit-task] the flag census could not re-read this invocation, so "
            "which verb reads which flag cannot be checked -- refusing rather "
            "than writing on an unchecked call")
        return E_USAGE
    misplaced = misplaced_flag_refusal(args.command, supplied)
    if misplaced:
        out(misplaced)
        return E_USAGE
    # THE PROSE-GAP CHECK, WIDENED TO ITS WHOLE CLASS: every flag carrying the
    # operator's own prose, for the verbs that read it. It used to run for every verb on the
    # argument that a caller passing `--description` to `cancel` should not be told
    # a different story about the same flag by a different verb -- and the story
    # they are told now is the true one, from the check above, which is that the
    # verb never reads it.
    if args.command == "add" and args.from_file is not None:
        # The batch form takes no title, so its lone positional is the
        # manifest - moved BEFORE the prose checks, which would otherwise grade
        # a manifest path as a title and refuse it as a machine path.
        _manifest_from_positional(args)
    if args.command == "done" and _technical_is_manifest(args):
        # BEFORE THE PROSE CHECKS: an absolute manifest path would otherwise be
        # refused there as a machine path, which says nothing of the swallowed
        # positional.
        _refuse_on_stderr(args, out, "[audit-task] REFUSED: --technical took %s, "
                          "which is a manifest path and not an account of the "
                          "close -- name the manifest as the positional (after "
                          "the task id) and give --technical its text; nothing "
                          "written" % (args.technical,))
        return E_USAGE
    # BEFORE the machine-path door below: a manifest `--gate-set` swallowed is
    # an absolute path on a good day, and would be refused there as a gate.
    _manifest_beside_gate_set(args)
    # EVERY LIST OPTION, READ ONCE AND HERE, before any door: after the
    # manifest `--gate-set` swallowed is handed back, so a plan path is never
    # read as a gate value, and before the doors, which then see the values
    # as the one reader left them (`LIST_FLAG_READINGS`).
    values, refusal = read_list_flags(args, _gate_build_keys(args))
    if refusal:
        out(refusal)
        return E_USAGE
    for dest, value in values.items():
        setattr(args, dest, value)
    stop = resolve_briefs(args, out)
    if stop is None:
        stop = resolve_verbatim_values(args, out)
    if stop is not None:
        return stop
    # THE DISPATCH `VERB_FLAGS` IS GRADED AGAINST. `vf` in the suite reads this
    # map out of the AST and walks the call graph from each door, so the table and
    # the doors cannot describe different verbs.
    doors = {"add": cmd_add, "add-phase": cmd_phase_add,
             "cancel": cmd_cancel, "scope": cmd_scope,
             "retarget": cmd_retarget, "start": cmd_start,
             "done": cmd_done, "seed": cmd_seed, "next-id": cmd_next_id,
             "signoff": cmd_signoff, "settle": cmd_settle,
             "reopen": cmd_reopen, "move": cmd_move, "block": cmd_block,
             "unblock": cmd_unblock, "hold": cmd_hold, "release": cmd_release,
             "set-model": cmd_set_model,
             "note": cmd_note, "couple": cmd_couple, "uncouple": cmd_uncouple,
             "finding": cmd_finding, "resolve-finding": cmd_resolve_finding,
             "correct": cmd_correct, "bug-add": cmd_bug_add,
             "bug-close": cmd_bug_close, "reindex": cmd_reindex,
             "mute": cmd_mute, "unmute": cmd_unmute,
             "record-listing": cmd_record_listing,
             "build-command": cmd_build_command,
             "default-skills": cmd_default_skills,
             "file-return": cmd_file_return,
             "trail-since": cmd_trail_since}
    try:
        return doors[args.command](args, out)
    except Exception as exc:                    # never leave a caller guessing
        out("[audit-task] internal error: %s" % exc)
        return E_INVALID


if __name__ == "__main__":
    from _output import safe_stdio  # same dir; sys.path[0] when run as a command
    safe_stdio()
    sys.exit(_output.terse_cli(main, sys.argv[1:], success_line))
