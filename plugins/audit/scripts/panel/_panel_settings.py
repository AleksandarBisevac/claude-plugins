#!/usr/bin/env python3
"""
The Settings form's schema, and the write-path key allow-lists it shares with
panel-server.py — stdlib only.

This module holds three things split out of panel-server.py because they are all
SETTINGS-SHAPE KNOWLEDGE, not server plumbing:

  * FIELD_HELP / COMPOSITION_HELP / SETTINGS_GROUPS — the Settings form described
    once, in Python, rather than hand-written field by field (see SETTINGS_GROUPS'
    own comment for why: the `usage.*` block and four of five `tddReminder.*` keys
    had drifted out of a form that existed to make the whole config legible).
  * `_META_KEYS` / `_META_API_ONLY` / `_META_FORM_KEYS` / `_PHASE_KEYS` /
    `_TASK_KEYS` — the write path's security allow-list: which composition fields
    a patch is permitted to touch at all.
  * `_settings_paths()` and `_cfg_enums()` — the two lookups the form and its
    selftest both read: every config path the form binds a control to, and the
    enum choices read off validate-config.py rather than copied by hand.

panel-server.py keeps thin module-level aliases (`FIELD_HELP =
_panel_settings.FIELD_HELP`, etc.) so every downstream reference — its
substitution chain (UI_HTML's __SETTINGS__/__FIELD_HELP__/__COMP_HELP__/
__CFG_ENUMS__), its write path (_composition_changes, _reject_unknown), and
_help.py's own selftest — keeps working unchanged.

This module sits at the BOTTOM of the panel's own import graph: it must never
import _help or panel-server, so nothing that imports THIS module (both of them
do) can ever form a cycle through it.

This module carries no `--selftest` of its own any more; its cases live in
`tests/test__panel_settings.py`, byte-identical labels and all -
see `tests/_harness.py`.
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

import _config_rules  # noqa: E402  (the rules that decide what this form may offer)
import _loader  # noqa: E402  (load_hooks_config: the plan gate's ladder)

# --- key allow-lists (composition write path) -------------------------------
# Fields the composition patch is allowed to touch — the security allow-list.
# `areas` is here so the registry can be written through the ONE write path that
# takes the lock, validates, journals and patches only the index (meta lives on the
# index; a registry save must never rewrite a phase shard). /api/areas is a thin
# front door onto it rather than a second writer.
_META_KEYS = ("reviewSkill", "buildCommands", "branch", "developmentBranch",
              "merge", "areas", "ado")
# ...of which these have no control on the Composition form: they are written by
# their own endpoint, so the confirm dialog's client-side change list must NOT
# enumerate them or it would compute a row for a field nobody can edit there. The
# selftest derives the client's list from this pair rather than trusting the two
# to be kept in step by hand. (`ado` — the connector card — computes its own
# dotted rows and saves via PUT /api/ado, mirroring `areas`.)
_META_API_ONLY = ("areas", "ado")
_META_FORM_KEYS = tuple(k for k in _META_KEYS if k not in _META_API_ONLY)
# `priority` joins `reviewModel` because it is COMPOSITION, not structural CRUD:
# the same class as the per-task `model`/`skills` the panel already writes, so the
# panel's boundary does not move. What legality means is NOT decided here - the
# write path asks `_priority.tier_one_holder()`, the same function
# `set-priority.py` asks, so the UI cannot promise a write the CLI refuses.
# `adoParent` joins them for the same reason and with ONE difference that the
# write path spells out: it is the only key here whose `null` is a VALUE rather
# than a clear, so it is stored and never pruned. What a legal declaration is
# comes from `_ado_parent.declaration_findings`, the function the manifest
# validator asks - the panel cannot promise a parent the CLI would refuse.
# `area` joins under the SAME criterion, spelled above - it is composition
# and not structural CRUD. It names no id, moves no dependency and creates
# nothing; it is a tag the status rollup, the per-area totals and the doctor's
# area check read, which is exactly the class `priority` is in. And legality comes
# from `_areas.areas_of`, the resolution every other surface already shares, so
# the panel cannot store a shape the CLI would spell differently.
#
# WHAT MADE IT A GAP RATHER THAN A CHOICE: `meta.areas` has had an editor since
# areas existed, and `audit-task add-phase --area` writes a phase's tag at
# CREATION. Nothing wrote it afterwards. A registry you can curate while nothing
# can be assigned to it is half a feature, and the missing half is the one every
# reader of an area total depends on.
# `parentBranch` joins under the criterion spelled above: it is COMPOSITION, not
# structural CRUD. It names no id, moves no dependency and creates nothing - it says
# where one phase integrates, which `_branch.parent_branch` already resolves for
# every other surface. It was reachable ONLY by hand-editing JSON, which is the same
# gap recorded above for `meta.areas`: a lever every reader of a sign-off report
# depends on, and nothing to set it with.
_PHASE_KEYS = ("reviewModel", "priority", "adoParent", "adoTracked", "area",
               "parentBranch")
_TASK_KEYS = ("model", "skills")


# --- the Settings form, described once, in Python --------------------------------
# WHY IN PYTHON. This used to be a `DESC = {...}` literal inside the UI string, and
# the form itself was hand-written field by field — so the set of settings the panel
# could edit was whatever someone had remembered to type. It had drifted: the whole
# `usage.*` block and four of the five `tddReminder.*` keys had no control at all,
# on the one surface whose entire job is making the config legible.
#
# Described here instead, the coverage question becomes mechanical. validate-config
# already knows every legal key (KNOWN_ROOT / KNOWN_SECRET / KNOWN_GUARD /
# KNOWN_BASHW / KNOWN_TDD / KNOWN_USAGE), so the selftest DERIVES the expected paths
# from the validator and compares — no hand-kept list on either side. A new config
# key without a control here fails the build rather than quietly not existing in the
# UI.
#
# `kind` drives a generic renderer for the ordinary shapes; `custom` hands the path
# to a bespoke renderer in the UI (lists of regexes, the rules table, the band pair,
# the pricing rows). Either way the path appears here, so it counts as covered.
# The words each PLAN_GATE_LADDER step is shown under. The tiers come off the
# hooks' own table, so the ladder's order and tiers cannot be restated wrongly
# here; only the label per step is written down, and a step this table lacks is
# shown under its bare identifier, which is visible rather than dropped.
_LADDER_STEP_WORDS = {"no-manifest": "no manifest", "no-phase": "no phase",
                      "nothing-running": "phases, none running",
                      "phase-running": "a phase running"}
_LADDER_PAST_FREE_FILE = ("nothing-running",)


def plan_gate_ladder_phrase():
    """The graded plan-gate ladder as one sentence fragment, read off
    `_config.PLAN_GATE_LADDER`: each step's tier, then what puts the repository
    on that step. A step that denies only past the session's free file says so."""
    ladder = _loader.load_hooks_config().PLAN_GATE_LADDER
    return " -> ".join(
        "%s%s (%s)" % (tier, " past the free file"
                       if step in _LADDER_PAST_FREE_FILE else "",
                       _LADDER_STEP_WORDS.get(step, step))
        for step, tier in ladder)


FIELD_HELP = {
    "manifestPath":
        "Path to the audit manifest JSON, relative to this project. "
        "Default docs/audit/audit-plan.json.",
    "gitRoot":
        "Path of the git repo root, where git and the build/gate commands run. "
        "Default '.' — this directory IS the git root.",
    "stateDir":
        "Where the hooks keep their per-session state files. They are local scratch, "
        "garbage-collected after 7 days; the dir ignores itself (a `*` .gitignore "
        "is written inside).",
    "logsDir": "Where the hooks write the bypass log. Local scratch; self-ignoring "
               "like stateDir.",
    "bypassKeyword":
        "Type this in a prompt to arm a ONE-OFF plan-first bypass for the next edit. "
        "It is consumed by that edit and logged.",
    "trivialLineThreshold":
        "The first file you touch in a session is free if the edit adds at most this "
        "many lines. Anything larger needs a plan.",
    "planGate":
        "Pin the plan-first gate to one tier: observe records, warn advises, ask "
        "holds each out-of-plan edit for your approval, deny refuses. Unpinned, "
        "it grades itself on evidence: <ladder>. Saving here rewrites the "
        "legacy enforce flag as planGate. "
        "The secret rules are never graded; they deny at every tier.",
    "exemptGlobs":
        "Globs whose edits skip the plan-first, TDD and shell-write guards — docs, "
        "tests, .claude/** and the manifest. Globs, not regexes: each one is matched "
        "against the whole relative path AND against the bare file name, so "
        "**/*.test.* and *.test.* both work.",
    "secretPatterns.extra":
        "Extra file paths to treat as secrets, so reading one is refused. These are "
        "REGEXES, not globs, and they are matched case-insensitively anywhere in the "
        "path: '.env' means 'any character, then env' and matches secrets.envelope. "
        "Write \\.env$ if you mean the file. A pattern that does not compile is "
        "dropped in silence at runtime — this form refuses to save one instead.",
    "guardEdits.tokenVars":
        "Identifier names that must never be logged: a console.log or print of any "
        "of these is blocked. Your list REPLACES the three defaults rather than "
        "adding to them.",
    "guardEdits.customRules":
        "Your own banned patterns: block a regex in new content when a piece of text "
        "appears in the path being edited. The path test is a SUBSTRING match against "
        "the path the edit tool reported (usually absolute), so 'realtime/' covers "
        "every realtime/ directory in the repo. A rule missing either field, or whose "
        "pattern does not compile, is skipped in silence at runtime — this form "
        "refuses to save one instead.",
    "bashWriteCheck.enabled":
        "After a Bash command, diff git status and warn when it created source files "
        "that were not planned. A warning, never a block.",
    "tddReminder.enabled":
        "Nudge when you edit source without touching a test. Non-blocking: it prints "
        "a reminder and gets out of the way.",
    "tddReminder.sourceGlobs":
        "Globs that count as source, so editing one is a candidate for the nudge. "
        "This list also defines what 'source' means to the shell-write guard — the "
        "two read the same setting so they cannot disagree.",
    "tddReminder.testGlobs":
        "Globs that count as tests. Touching one in the same session silences the "
        "nudge.",
    "tddReminder.throttleMinutes":
        "Least time between two nudges in one session. 0 means nudge every time.",
    "tddReminder.inProgressPolicy":
        "What the nudge does while an audit task is in_progress. skip-gate-only "
        "(default) stays quiet for files the task already covers; skip-all goes quiet "
        "for the whole run; warn-always ignores the manifest entirely.",
    "usage.enabled":
        "Meter token usage on the Stop and SubagentStop hooks. The ledger records "
        "counts, model ids, timestamps, branch and author — never prompt content.",
    "usage.ledgerDir":
        "Where the monthly NDJSON ledger and its scan cursors are written. "
        "Deliberately outside stateDir, which is garbage-collected: a lost cursor "
        "would re-scan a transcript from the start and double-count.",
    "usage.authorMode":
        "How the spender is recorded: their git email, their git name, a short "
        "salt-free sha256 (pseudonymous but still groupable), or nobody at all.",
    "usage.shareInJournal":
        "Let new session-run rows in the committed journal carry the author, the "
        "cost and the per-model tokens. Off leaves the author empty and drops the "
        "cost and tokens from rows written from then on; rows already committed "
        "are not rewritten, because the journal's hash chain covers them.",
    "usage.showCost":
        "Show an equivalent API cost beside the tokens. Labelled 'equiv' because a "
        "subscription plan carries no per-token bill.",
    "usage.backfillOnFirstRun":
        "The first time a transcript is seen, read it from the start instead of "
        "metering only from now on. Bounded by the scan ceiling below.",
    "usage.maxScanBytes":
        "Ceiling in bytes for that first-sight backfill; above it the scan seeks to "
        "the end, so the 10-second hook timeout stays safe. "
        "'/audit:usage --backfill' has no ceiling.",
    "usage.currency": "Currency label printed beside the rates. Default USD.",
    "usage.pricingAsOf":
        "The date THIS project's usage.pricing table above was accurate — it dates "
        "that table and nothing else. Printed beside a cost only when that table is "
        "the one that priced the rows; the shipped table carries its own date and "
        "needs no help from this field. 'Rates undated' is said only of a project "
        "table that carries no date here, never of the shipped table.",
    "usage.bands":
        "Absolute thresholds that sort each task's spend into typical / high / "
        "outlier. Leave both empty and the bands calibrate from this project's own "
        "completed tasks (median and p90), which needs no guess to mean something. "
        "Set both to band by a real budget instead.",
    "journal.enabled":
        "Whether each tool call's write to the plan and to this config gets a row "
        "of its own in the append-only, hash-chained journal. Unset - the "
        "default, shown unticked - records no call and keeps no pre-image file, "
        "while the plugin's own commands and panel saves still write their rows: "
        "a task started, committed or closed, a phase signed off, a setting "
        "saved. Ticked (true) also records every write to the plan whichever tool "
        "made it - a shell command inside a Bash call included, which the hook "
        "catches by comparing the file's digest with the one it last recorded. "
        "false in the file writes no row at all; the box shows it unticked, and "
        "ticking and unticking puts false back rather than unset. Either way a "
        "write no row explains shows up as a document that changed since the "
        "last row that recorded it. Tamper-EVIDENT, not tamper-proof - "
        "`audit-journal.py verify` names an edited, deleted or reordered row, "
        "but nothing here can stop someone rewriting the whole file.",
    "journal.dir":
        "Where the monthly per-writer .jsonl files live. Empty keeps them beside "
        "the manifest, which is what lets one commit carry both the change and the "
        "record of it. One file per writer, so two sessions in two worktrees never "
        "conflict.",
    "evidence.dir":
        "Where the per-writer monthly .jsonl files of test-gate runs live. Empty "
        "keeps them beside the manifest, which is what lets one commit carry both "
        "a run and the record of it. Committed on purpose, unlike the usage "
        "ledger: this is evidence somebody hands to a client, so it has to "
        "survive a clone.",
    "journal.strictManifestState":
        "ask surfaces a confirmation prompt whenever an edit changes a task's or "
        "phase's status, completedAt, commit or attempts in the manifest. off "
        "(the default) leaves detection to the journal and the doctor. There is "
        "deliberately no deny: the pipeline completes tasks through the same "
        "edit tools this guard watches.",
    "priority.maxTier":
        "The highest tier the phase-priority control offers, and the highest one "
        "set-priority.py suggests. ADVISORY - nothing is clamped to it: a phase "
        "pinned above it keeps the tier it was given and simply sorts after every "
        "tier at or under the maximum. Priority re-sorts work that is ALREADY "
        "ready; it never makes an unready task ready and never skips a dependency.",
    "portability":
        "Whether a capability that would NOT survive a clone of this repository may "
        "be used in it. Under .claude/ it travels; in a home directory it never "
        "does; from a plugin it travels only when the COMMITTED .claude/settings.json "
        "declares it in both extraKnownMarketplaces and enabledPlugins - committing "
        "only the second is the trap, because it keeps working for whoever added it. "
        "strict offers only what travels and refuses to write the rest into the "
        "manifest; warn reports and blocks nothing; off says nothing. The verdict is "
        "computed either way - this decides what is done about it.",
    "usage.pricing":
        "Rates in this project's currency per MILLION tokens. Lookup is exact match, "
        "then longest matching prefix — so a dated model id resolves to its family — "
        "then this table's own _default row, when one is declared here (the shipped "
        "table ships none: an unrecognized model with no _default of your own is "
        "unpriced, never priced at a guess). Leave a cell empty to keep the shipped "
        "rate shown in it.",
    "executor.runsGate":
        "How much of a task's own gate the executor subagent runs itself before the "
        "orchestrator runs the same gate again and records it — only that recorded "
        "run is evidence. never trusts the recorded run entirely; own-tests (the "
        "default) runs only the test(s) the task added; full runs every command in "
        "the task's gate, same as leaving this unset.",
    "review.perTask":
        "Where a task's review answers are given. Under every value, a task whose "
        "red-first did not come back proved gets its own reviewer before it closes. "
        "phase (the default) dispatches a reviewer for every task before its "
        "close, a proved red-first included, because red-first proves the "
        "writer's reading of the task and not the task; the phase review "
        "still answers every task at sign-off, the ones already reviewed included, "
        "and sign-off and the merge refuse while one lacks its answers; no phase "
        "re-review is owed for a fix task whose own reviewer is filed for the "
        "round it holds. always "
        "spawns a reviewer for every task before its close. signals is the cheaper "
        "choice: it spawns one only where the red-first is not proved or the "
        "task's return disagrees with the recorded gate.",
    "review.maxRounds":
        "How many phase reviews a sign-off runs before the step driver stops and "
        "asks once, showing the findings still open and the rounds' spend: carry "
        "every open finding to a task or bug, run one more round, or sign off "
        "accepting them open. A re-review is owed only for a fix whose finding "
        "was med or high, or whose gate went red, and none for a fix whose own "
        "reviewer is filed for the round it holds; an open low is recommended "
        "carried. A whole number of at least 1; 0 is refused, not read as the "
        "default.",
    "executor.waveWidth":
        "How many ready tasks whose declared files do not overlap the phase drive "
        "runs at once, each in a worktree of its own, integrated onto the phase "
        "tree one at a time. A whole number, or auto for the core count less two. "
        "Unset or 1 runs one task at a time in the phase tree, as before; 0 or "
        "any other word stops the drive by name.",
    "executor.worktreeSetup":
        "A command run inside each new task worktree before its executor starts, "
        "and in the phase checkout too - when it is made and before every gate the "
        "drive launches there, whatever the wave width - typically the dependency "
        "install. Unset runs none. A setup that fails is "
        "reported as could-not-run, never as a red gate, and spends no attempt. It "
        "must not rewrite files git tracks: a rewrite surfaces as an "
        "undeclared-change decision on a task that changed nothing there.",
    "executor.worktreeRoot":
        "The directory task worktrees are made in, relative to the git root. Unset "
        "uses the directory above the git root. A directory inside the project is "
        "refused, because a tree there would be judged as the project itself.",
    "executor.writerModel":
        "Every task's writer runs as a headless session through "
        "run-agent-session.py, at the effort executor.writerEffort sets, and a "
        "red task gate resumes that session. Set, every writer runs on this model, whatever its task names. "
        "A full model id (claude-<family>-<version>) pins it; an alias (fable, "
        "haiku, opus, sonnet) is passed on for Claude Code to resolve, and the "
        "session record names the id it resolved to. Unset, each writer runs on "
        "its task's own model, read the same way.",
    "review.carryLowsTo":
        "The task or bug id the drive carries a triage's open low findings to "
        "by itself when nothing above low is open. Unset leaves that triage to "
        "a human.",
    "review.budgetUsd":
        "The most one per-task reviewer session may spend, in USD, passed to the "
        "session as its budget. A positive number: zero or text is refused, not "
        "read as unset. Unset, the reviewer runs under the writer's budget "
        "(executor.writerBudgetUsd), and its dispatch says so. The writer's own "
        "budget is not changed by it.",
    "executor.writerEffort":
        "The effort every session the drive runs is started at - each writer, each "
        "reviewer and the validation session - one of low, medium, high, xhigh or "
        "max. Unset runs them at high, and every dispatch says which of the two it "
        "read. A value outside the list is refused and stops the run before a task "
        "starts; it is never read as high.",
    "executor.writerBudgetUsd":
        "The most one writer session may spend, in USD, passed to the session as "
        "its budget and enforced by the CLI. A positive number, required for any "
        "run that writes: without it the drive stops before a task starts.",
    "executor.driveWithoutModel":
        "A typed run verb runs the drive from the prompt hook and ends the turn "
        "with no model request when the drive finishes or stops. Off sends every "
        "such prompt to the model.",
    "executor.autonomy":
        "The drive takes the default answer of a decision that needs no "
        "judgement itself - a red gate's writer round, a recut of a tree behind "
        "the phase head, a widen for a test or a document the writer asked for, "
        "a clean triage's sign-off - journals it, and goes on. A review whose "
        "intent diverges, a gate red at its base, a high risk and an answer "
        "that would file several tasks are always asked. Off asks every "
        "decision.",
    "executor.phaseGateOnly":
        "Gate commands left to the phase gate: a writer session is told not to "
        "run them, and a task's recorded gate does not run them either. That "
        "holds only for a command the phase gate itself runs; one the phase "
        "gate does not hold is still run by the task, since nothing else would "
        "run it. Add one entry at a time: a script name such as verify.sh, "
        "matched against the words of a gate command, or several words that "
        "must appear in a row such as playwright test. Unset or empty means "
        "none: every gate command is run for every task, so a gate of your "
        "own that shares a name with one of this repository's is still run.",
    "ci.cadence.closes":
        "Dispatch CI at every N-th task close since the last dispatch: the step "
        "driver pushes the phase tip to its ci/ branch and runs the workflow "
        "there, never waiting for it. The run is read at the next close and a red "
        "files a bug. A whole number of at least 1; 0 is refused, not read as "
        "landing only. Empty with no hours set means CI is asked about at landing "
        "only.",
    "ci.cadence.hours":
        "Dispatch CI at the first close after this many hours of phase time since "
        "the last dispatch, or since the phase started. Either this or the closes "
        "setting is enough. A number above 0; 0 is refused, not read as landing "
        "only.",
    "ci.workflow":
        "The workflow file dispatched on the phase's ci/ branch. Unset uses ci.yml.",
    "ci.pushCarry":
        "Push a filed wave member's carry ref to origin. Off by default: the carry "
        "stays in this repository and does not travel to another machine, so "
        "nothing unfinished is published. On, the filing pushes it, which puts "
        "that work on origin (in the open, if origin is public) so a drive "
        "resumed on another machine can recover it; closing the task deletes it "
        "there.",
    "executor.maxHours":
        "How many hours a single spawned executor may be continued onto further "
        "tasks — never re-spawned — before the orchestrator prefers handing it "
        "back instead, with a summary, over another task. Below this, continuing "
        "keeps the context it already paid for; at or past it, every later turn "
        "still carries everything earlier while the cache backing it is "
        "rewritten as it lapses, so the same continuation starts costing close "
        "to three times as much per turn for reasons that have nothing to do "
        "with the task in front of it.",
}

# The ladder is read off the hooks' table when this module loads, so the help
# cannot keep a step the table dropped. The placeholder keeps FIELD_HELP a plain
# literal table.
FIELD_HELP["planGate"] = FIELD_HELP["planGate"].replace(
    "<ladder>", plan_gate_ladder_phrase())

# The recommended amount is appended here, read off `_config_rules`, so the one
# figure lives there and FIELD_HELP stays a plain literal table.
FIELD_HELP["executor.writerBudgetUsd"] += " %s is the recommended amount." % (
    _config_rules.WRITER_BUDGET_RECOMMENDED_USD,)

# The manifest levers the Composition tab edits. A separate dict on purpose: these
# are not config paths, and the coverage selftest above would have to special-case
# them if they lived in the same namespace.
COMPOSITION_HELP = {
    "reviewSkill": "Skill the reviewer agent invokes at phase sign-off. Empty = tests"
                   " are the only signer.",
    "buildCommands": "Named shell commands (typecheck / test / lint …) the pipeline "
                     "runs as gates.",
    # The branch-naming card (meta.branch, saved on the Composition form):
    "branchConvention": "How a phase's branch is named. Empty = the meta.branchPrefix "
                        "shape, `audit/<phase>-<slug>`, which is what every existing "
                        "plan already produces.",
    "branchTemplate": "Placeholders: {type} {initials} {phase} {slug}. One that "
                      "resolves to nothing disappears together with the separator "
                      "behind it, so an absent {initials} gives feature/p2-x, never "
                      "feature//p2-x.",
    "branchDefaultType": "The {type} for a phase that neither sets branchType nor "
                         "derives one. A phase from bugs[] derives 'bugfix' regardless.",
    "branchTypes": "The types a phase may name. This list is ALSO where the "
                   "pre-approved git globs come from, so a type missing here costs a "
                   "confirmation prompt on every branch operation that uses it.",
    "branchInitials": "Overrides the initials taken from your git user.name. Set it "
                      "when that name does not initial usefully; leave it empty to use "
                      "git's.",
    "branchSlugMax": "Cap on the slug taken from the phase title.",
    # Where a phase lands, and what happens once it has:
    "developmentBranch": "The branch phases fork from and merge back into unless "
                         "one names its own. Empty = 'main'. This was reachable "
                         "only by hand-editing the manifest until now.",
    "mergePolicy": "What sign-off does once every task in a phase is done. All "
                   "three are ON when the manifest says nothing, which is what "
                   "every existing plan already does.",
    "mergeAuto": "Merge the phase branch into its parent at sign-off. Turn it OFF "
                 "for human-in-the-loop: the phase is still reviewed, gated and "
                 "committed, and sign-off stops before the merge and prints the "
                 "command. That is a success, not a failure.",
    "mergeRemoveWorktree": "Remove the phase's git worktree after a successful "
                           "merge. Never removes one that is dirty, locked, or "
                           "the one a run is standing in - and note that removal "
                           "also destroys ignored files (.env, node_modules) that "
                           "git status never mentions.",
    "mergeDeleteBranch": "Delete the phase branch after a successful merge (-d, "
                         "never -D). Gated on whether the branch reached ITS "
                         "parent, not on git's own check, which grades against "
                         "HEAD and will delete a branch that never got there.",
    "worktreeTable": "The git worktrees this repository has right now, and whether "
                     "each one's branch has already reached its parent. A worktree "
                     "is only ever swept when its branch has landed AND its tree is "
                     "clean.",
    "phaseParentBranch": "The branch THIS phase forks from and merges back into, "
                         "overriding the development branch. Use it for a phase "
                         "that integrates into a story branch or a release line - "
                         "sign-off then says the work has NOT reached the "
                         "development branch until that parent is itself merged.",
    "phaseReviewModel": "Model used for this phase's sign-off review.",
    "phasePriority": "Which phase the pipeline reaches for first among the tasks "
                     "that are ALREADY ready. It never makes an unready task "
                     "ready and never skips a dependency: a pinned phase still "
                     "waiting on something is skipped, and /audit:status says so. "
                     "Tier 1 is unique; higher tiers are shared. No priority means "
                     "unprioritised - the phase sorts after every pinned one and "
                     "keeps its written position. Display order never changes.",
    "phaseAdoParent": "The board work item THIS phase hangs under, overriding "
                      "meta.ado.parentWorkItem for it. Three answers, and they "
                      "differ: leave it on the fallback, name a parent (the "
                      "menu offers whatever /audit:sync parents last cached, "
                      "and any id can be typed), or say 'none' - which hangs "
                      "the phase under nothing even when the fallback is set, "
                      "and is a declaration rather than an oversight. A parent "
                      "is applied at CREATE only: changing it here does not "
                      "re-parent an item that is already on the board. The "
                      "muted line beneath the control is the other half and is "
                      "not editable: it says what the BOARD says - the work "
                      "item this phase hangs under there and when that was "
                      "seen - and where nobody has asked, it says that instead "
                      "of reading as agreement.",
    "phaseAdoTracked": "Whether this phase belongs on the shared board at all - "
                       "the question one step BEFORE the parent, which is why "
                       "it sits above it in the same cell. Three answers and "
                       "they differ: no declaration (tracked, which is what "
                       "every plan written before this key existed says), "
                       "adoTracked: true (the same answer, written down), and "
                       "adoTracked: false - the phase is DELIBERATELY off the "
                       "board, so push creates nothing for it or its tasks and "
                       "sync status reports it as intentionally untracked "
                       "instead of counting it unlinked for ever. Tasks "
                       "inherit the phase's answer and have no lever of their "
                       "own. The muted line beneath the control is the ANSWER "
                       "IN FORCE with the sentence behind it, and it is not "
                       "editable: an absent declaration says the default out "
                       "loud, and a stored value that is neither true nor "
                       "false is reported as unanswered rather than quietly "
                       "read as the default.",
    "taskModel": "Model the executor uses to implement this task.",
    "taskSkills": "Skills the executor loads (via the Skill tool) before writing code "
                  "for this task.",
    # The ADO connector card (meta.ado, saved via PUT /api/ado):
    "adoConnector": "Azure DevOps connector config for /audit:sync and the "
                    "orchestration echo. Empty = nothing syncs.",
    "adoEnabled": "Master switch. Off stops sync push/pull and the echo; links are "
                  "kept and status still reports them.",
    "adoEcho": "On (the default): the orchestrator updates already-linked work items "
               "on task done/blocked/reopen and phase sign-off. Never creates items.",
    "adoPhaseWorkItems": "On (the default): push creates one PBI per phase and "
                         "parent-links its task/bug items under it.",
    "adoTypes": "Work-item type names: bug, task, and pbi (empty pbi = auto-detect "
                "at the first phase push).",
    "adoTag": "Provenance tag stamped on every pushed/echoed item. Empty = "
              "'audit-plugin'; a per-repo value pairs with pull tags on shared "
              "sprints; 'no tag' writes null. Always merged into the item's "
              "existing tags, never replacing them.",
    "adoStateMap": "Manifest status → ADO state per transition. Empty cell = the "
                   "built-in default; 'never move' = the team moves that card by hand.",
    "adoRemainingWork": "Remaining Work written on a task's done move (default 0). "
                        "'Don't touch' = the field is never written.",
    "adoComments": "Generated work-item comments on blocked / completed transitions. "
                   "Both off by default.",
    "adoSprint": "Resolve the team's CURRENT iteration at push time and stamp items "
                 "into it. Empty = the static iteration path (if any).",
    "adoPull": "Which of a shared sprint's items belong to THIS repo: area path and/or "
               "tags. With neither, sprint pull refuses to import blind.",
    "adoIdentityMap": "Ledger identity (git email/name) → ADO identity (email/UPN). "
                      "Advisory: push proposes assignees, pull labels reporters.",
    # The template editor edits the draft object DIRECTLY, never through
    # setPath/delPath: an ADO reference name carries dots, and a dotted-path
    # writer would shred `Microsoft.VSTS.Common.Activity` into four levels.
    # `meta.ado` is still saved wholesale from a deep copy of the file, so a
    # template written by hand survives every save this card makes.
    # BOTH OF THESE WERE PRECONDITIONS WITH NO PATH. `requireParent` refuses
    # every create that has nowhere to hang, and the manifest-wide answer to
    # "where" is `parentWorkItem` - so a board with the gate on and the fallback
    # unset was a refusal a reader could only clear by hand-editing the manifest.
    "adoParentWorkItem": "The EXISTING work item audit phases hang under when a "
                         "phase names no parent of its own - so the work lands "
                         "inside a team's backlog rather than beside it. A phase's "
                         "own `adoParent` wins over this.",
    "adoRequireParent": "Refuse to create any item with no parent. On a governed "
                        "board this is the board's rule; leave it off and an "
                        "orphan is created without comment.",
    "adoTagVocabulary": "Which tags may appear, as prefix → allowed values. `*` as "
                        "a KEY allows bare tags; `*` as the only VALUE makes that "
                        "prefix an open axis, for `release:2026-08` and anything "
                        "else nobody can enumerate in advance.",
    "adoFields": "Extra fields this project supplies per work item type, merged into "
                 "the create payload before the conformance gate grades it - what "
                 "gets an item past a board that requires an Activity or an estimate. "
                 "Values are literals; a field the connector already maps, or one ADO "
                 "reports as read-only, is refused when the manifest is validated.",
}

SETTINGS_GROUPS = (
    {
        "id": "paths",
        "title": "Paths & gate",
        # The concept page this card's decisions belong to, opened from the ⓘ on
        # its heading. Only two of the five have one: a group without a page gets
        # no hint rather than one that goes nowhere.
        "topic": "gate-tiers",
        "blurb": "Where the plugin looks for things, and how hard the plan-first gate "
                 "pushes. Paths are relative to this project directory. Leave a field "
                 "empty to use the default shown inside it — nothing is written for a "
                 "setting you have not changed.",
        "fields": (
            {"path": "manifestPath", "label": "The plan", "kind": "text"},
            {"path": "gitRoot", "label": "Git root", "kind": "text"},
            {"path": "stateDir", "label": "Hook state", "kind": "text"},
            {"path": "logsDir", "label": "Hook logs", "kind": "text"},
            {"path": "bypassKeyword", "label": "Bypass keyword", "kind": "text"},
            {"path": "trivialLineThreshold", "label": "Free first touch, in lines",
             "kind": "int", "min": 1},
            # `custom` (planGateField in panel.js): a select whose preset also
            # reads the LEGACY `enforce` flag, and whose change writes planGate
            # while deleting enforce — one statement of the gate's tier. The
            # enforce key itself keeps no control here; see _settings_exempt.
            {"path": "planGate", "label": "How hard the gate pushes",
             "kind": "custom"},
            {"path": "exemptGlobs", "label": "Paths the guards skip", "kind": "list",
             "placeholder": "glob…"},
        ),
    },
    {
        "id": "guards",
        "title": "Write guards",
        "blurb": "The rules that can REFUSE an edit rather than warn about it. Unlike "
                 "the plan gate these are never graded on evidence: logging an auth "
                 "token is wrong whether or not a plan exists.",
        "fields": (
            {"path": "bashWriteCheck.enabled",
             "label": "Warn on unplanned shell writes", "kind": "bool"},
            {"path": "guardEdits.tokenVars",
             "label": "Secrets never written to logs", "kind": "custom"},
            {"path": "secretPatterns.extra",
             "label": "Extra files treated as secrets", "kind": "custom"},
            {"path": "guardEdits.customRules", "label": "Your own banned patterns",
             "kind": "custom"},
        ),
    },
    {
        "id": "tdd",
        "title": "TDD reminder",
        "blurb": "A nudge, never a block. It prints one line when you change source "
                 "without touching a test, and then leaves you alone for the throttle "
                 "window.",
        "fields": (
            {"path": "tddReminder.enabled", "label": "Nudge when tests are untouched",
             "kind": "bool"},
            {"path": "tddReminder.throttleMinutes", "label": "Minutes between nudges",
             "kind": "number", "min": 0},
            {"path": "tddReminder.inProgressPolicy",
             "label": "While an audit task is running", "kind": "enum",
             "enum": "inProgressPolicy"},
            {"path": "tddReminder.sourceGlobs", "label": "What counts as source",
             "kind": "list", "placeholder": "glob…"},
            {"path": "tddReminder.testGlobs", "label": "What counts as a test",
             "kind": "list", "placeholder": "glob…"},
        ),
    },
    {
        "id": "usage",
        "title": "Usage & pricing",
        "blurb": "Token metering and the rate table every dollar in the Usage tab is "
                 "computed from. The ledger holds counts, model ids, timestamps, "
                 "branch and author — never prompt content.",
        "fields": (
            {"path": "usage.enabled", "label": "Meter token usage", "kind": "bool"},
            {"path": "usage.showCost", "label": "Show equivalent cost", "kind": "bool"},
            {"path": "usage.backfillOnFirstRun",
             "label": "Read transcripts already on disk", "kind": "bool"},
            {"path": "usage.ledgerDir", "label": "Ledger directory", "kind": "text"},
            {"path": "usage.authorMode", "label": "How the spender is recorded",
             "kind": "enum", "enum": "authorMode"},
            {"path": "usage.shareInJournal",
             "label": "Share spend and author in the journal", "kind": "bool"},
            {"path": "usage.currency", "label": "Currency label", "kind": "text"},
            {"path": "usage.pricingAsOf", "label": "Rates accurate as of",
             "kind": "date"},
            {"path": "usage.maxScanBytes", "label": "Backfill ceiling, bytes",
             "kind": "int", "min": 0},
            {"path": "usage.bands", "label": "Cost bands", "kind": "custom"},
            {"path": "usage.pricing", "label": "Rates per million tokens",
             "kind": "custom"},
        ),
    },
    {
        "id": "journal",
        "title": "Audit trail",
        "topic": "journal",
        # No backticks in a blurb: it is rendered as text, not as markdown, and the
        # other four say their command names plainly for the same reason.
        "blurb": "An append-only, hash-chained record of what the plugin's own "
                 "commands and this panel change in the plan and in these "
                 "settings - and, with the first box ticked, of every tool call "
                 "that writes either. Tamper-EVIDENT, not tamper-proof: editing, "
                 "deleting or reordering a row breaks the chain and audit-journal.py "
                 "verify names it - but with no secret key to keep on your own "
                 "machine, nothing here can stop someone rewriting the whole file. "
                 "It is a smoke detector, not a vault.",
        "fields": (
            {"path": "journal.enabled",
             "label": "Also record each tool call's plan and config writes",
             "kind": "bool"},
            {"path": "journal.dir", "label": "Where the record is kept",
             "kind": "text", "placeholder": "beside the manifest"},
            {"path": "evidence.dir", "label": "Where test evidence is kept",
             "kind": "text", "placeholder": "beside the manifest"},
            {"path": "journal.strictManifestState",
             "label": "Confirm manifest state edits",
             "kind": "enum", "enum": "strictManifestState"},
        ),
    },
    {
        "id": "priority",
        "title": "Execution order",
        "blurb": "Which phase the pipeline reaches for first among the work that is "
                 "already ready. A priority never makes an unready task ready and "
                 "never skips a dependency - a pinned phase that is still waiting is "
                 "skipped, and the status output says so rather than going quiet.",
        "fields": (
            {"path": "priority.maxTier", "label": "Highest tier offered",
             "kind": "int", "min": 1},
        ),
    },
    {
        "id": "portability",
        "title": "Travelling with the repo",
        # No backticks in a blurb: it is rendered as text, not as markdown.
        "blurb": "A plan names its skills by string, and a name that resolves only "
                 "on the machine that wrote it loads nothing on anybody else's "
                 "clone - quietly, because the executor asks for it, misses, and "
                 "carries on. Strict offers only what a clone would get and "
                 "refuses to write the rest; warn reports and blocks nothing; off "
                 "says nothing. A capability from a plugin counts as travelling "
                 "only when the committed settings file declares it in both of "
                 "its keys.",
        "fields": (
            {"path": "portability", "label": "Capabilities that must survive a clone",
             "kind": "enum", "enum": "portability"},
        ),
    },
    {
        "id": "executor",
        "title": "Executor's own gate",
        "blurb": "The orchestrator always runs a task's gate once more, recorded, "
                 "once the executor hands back - only that recorded run is "
                 "evidence. This decides whether the executor also runs it (or "
                 "just the test it wrote) on its own way there, which costs time "
                 "rather than correctness.",
        "fields": (
            {"path": "executor.runsGate", "label": "What the executor runs itself",
             "kind": "enum", "enum": "runsGate"},
            {"path": "executor.maxHours", "label": "Hours before an agent hands back",
             "kind": "number", "min": 0},
            {"path": "executor.waveWidth", "label": "Tasks run at once",
             "kind": "intOrAuto", "placeholder": "1, or auto"},
            {"path": "executor.worktreeSetup", "label": "Setup run in each task and phase tree",
             "kind": "text", "placeholder": "none"},
            {"path": "executor.worktreeRoot", "label": "Where task trees are made",
             "kind": "text", "placeholder": "beside the git root"},
            {"path": "executor.writerModel", "label": "Writer session model (full id)",
             "kind": "text", "placeholder": "unset: each task's own model"},
            {"path": "executor.writerEffort", "label": "Session effort",
             "kind": "enum", "enum": "writerEffort"},
            {"path": "executor.writerBudgetUsd", "label": "Writer session budget (USD)",
             "kind": "number", "min": 0},
            {"path": "executor.driveWithoutModel",
             "label": "Run the drive from the prompt hook", "kind": "bool"},
            {"path": "executor.autonomy",
             "label": "The drive answers routine decisions itself", "kind": "bool"},
            {"path": "executor.phaseGateOnly",
             "label": "Gate commands a task leaves to the phase gate",
             "kind": "list", "placeholder": "none"},
        ),
    },
    {
        "id": "review",
        "title": "Review",
        "blurb": "Where each task's three review answers are given: by a reviewer "
                 "per task before its close, or by the phase review at sign-off, "
                 "which then refuses to sign off a task that lacks them. Recorded "
                 "on a phase when its first task starts, so changing this does "
                 "not change a phase already under way. And how many phase "
                 "reviews sign-off runs before it stops and asks once what to do "
                 "with the findings still open.",
        "fields": (
            {"path": "review.perTask", "label": "Where a task's review is answered",
             "kind": "enum", "enum": "perTask"},
            {"path": "review.maxRounds", "label": "Review rounds before sign-off asks",
             "kind": "int", "min": 1},
            {"path": "review.budgetUsd", "label": "Per-task reviewer budget (USD)",
             "kind": "number", "min": 0, "placeholder": "unset: the writer's budget"},
            {"path": "review.carryLowsTo", "label": "Carry open low findings to",
             "kind": "text", "placeholder": "unset: the triage asks"},
        ),
    },
    {
        "id": "ci",
        "title": "CI during a long phase",
        "blurb": "A phase that runs for days used to meet CI only when it landed. "
                 "Set either number and the step driver pushes the phase tip to "
                 "its ci/ branch and dispatches the workflow there at the close "
                 "that makes it due, without waiting; it reads the run at the next "
                 "close, and a red files a bug. Leave both empty for landing only. "
                 "The last switch is the one other thing the driver may push: a "
                 "wave member's carry ref, off unless you turn it on.",
        "fields": (
            {"path": "ci.cadence.closes", "label": "Task closes between CI runs",
             "kind": "int", "min": 1, "placeholder": "landing only"},
            {"path": "ci.cadence.hours", "label": "Hours of phase time between CI runs",
             "kind": "number", "min": 0, "placeholder": "landing only"},
            {"path": "ci.workflow", "label": "Workflow dispatched",
             "kind": "text", "placeholder": "ci.yml"},
            {"path": "ci.pushCarry", "label": "Push wave members' carry refs to origin",
             "kind": "bool"},
        ),
    },
)


# --- settings paths + enums -------------------------------------------------
def _settings_paths():
    """Every config path the Settings form binds a control to."""
    return [f["path"] for g in SETTINGS_GROUPS for f in g["fields"]]


def _validate_config():
    """`_config_rules` — the module that decides what this form may offer.

    A plain import now, and the memo it used to need is gone with it. This was
    `_loader.load_script("validate-config.py")`, which made a low module
    depend on an entry point: the deepest of the seventeen inversions
    `_deps.KNOWN_LAYER_DEBT` recorded. The rules moved down to this module's old
    layer and this module moved up one, so the edge points down and the lint can see that it
    does. Still a function, because `_cfg_enums` reads it as "the module that
    enforces these" and the indirection is where that sentence lives."""
    return _config_rules


def _cfg_enums():
    """The enum choices, read off the validator that enforces them.

    Not a copy. `warn-always` was documented in four places, implemented in
    remind-tdd.py and rejected by validate-config, so following the documentation
    produced a config the panel refused to save; a hand-kept list of options in the
    UI is the same failure with one more place to forget."""
    vc = _validate_config()
    return {"inProgressPolicy": list(vc.IN_PROGRESS_POLICY),
            "authorMode": list(vc.AUTHOR_MODES),
            "strictManifestState": list(vc.STRICT_MANIFEST_STATE),
            "planGate": list(vc.PLAN_GATE_MODES),
            "portability": list(vc.PORTABILITY_MODES),
            "runsGate": list(vc.RUNS_GATE_MODES),
            "writerEffort": list(vc.WRITER_EFFORTS),
            "perTask": list(vc.REVIEW_PER_TASK_MODES)}


# --- cli --------------------------------------------------------------------
if __name__ == "__main__":
    from _output import safe_stdio  # same dir; sys.path[0] when run as a command
    safe_stdio()
    print(__doc__.strip())
