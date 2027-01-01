#!/usr/bin/env python3
"""
The module structure written down once, then checked against the truth every run.

`LAYERS` is this module's own data: every `scripts/*.py` basename, grouped into strictly
ordered layers. The rule a layer table is for is simple to say and easy to let rot: a file
may import a sibling in a LOWER layer, never a peer or a higher one, and hooks/ may not
import scripts/ at all (hooks run on every tool call from a launcher that may not even have
scripts/ on its path — the isolation is load-bearing, not stylistic). Saying the rule once
in prose does not enforce it; the table drifts the moment someone adds an import and nobody
re-reads the sentence. This module makes the rule self-checking: `import_graph()` reads the
REAL edges via `ast`, `layer_violations()` compares them against `LAYERS`, and the selftest
this file's own CI runs fails the moment truth and table disagree.

WHICH FILES, AND WHAT A NODE IS CALLED. Every `.py` under scripts/ and hooks/ is scanned
WHEREVER IT SITS - the walk is `_output.py_files`, recursive, the same one both of
`_output`'s own lints and CI's two `find` sweeps use. It used to be a flat `os.listdir`
in all three places, which is the whole reason `CONTRIBUTING.md` had to forbid a `.py` in
a subdirectory: the file did not fail anything, it silently stopped being checked. The
hazard was the SILENCE, not the subdirectory, so the walk was widened rather than the
shape forbidden. A node is named by its BASENAME (`scripts/usage/core.py` is `core`), and
`_module_files` carries the argument for that and the collision check that pays for it.

WHY `ast`, NOT A REGEX. An import can be nested inside a function, a `try`, a selftest -
`_help.py` reaches for `_panel_settings` from inside its own selftest, five lines of comment
explaining why that one is safe. A textual grep sees line noise; `ast.walk` sees a real edge
whether it is module-level or fifty lines deep in a function body, which is the only way a
lint like this is worth trusting.

WHY THE WALK READS `_loader` CALLS TOO, AND WHAT IT COST NOT TO. An `import` statement is a
MINORITY of the real edges here. Every entry point is hyphenated, so `import audit-status` is
not legal Python and nothing can spell that edge - scripts/ reaches those siblings through
`_loader` at runtime instead, and a `_loader.load_script("audit-status.py")` is an `ast.Call`
that an import walk cannot see at all. For as long as this module looked only at `ast.Import`
/ `ast.ImportFrom` it reported ZERO violations on a tree carrying twenty-one peer-to-peer or
upward runtime edges, and printed a clean module map beside them. That is worse than having no
lint: a rule that is configured, green and structurally blind is believed. `_loader` is the
ONE loading mechanism scripts/ has (that is the whole point of its own docstring), so its call
shapes are read here as edges of the same graph - see `_runtime_loaded_sibling_names` for the
shapes covered and the one that is deliberately not.

AND A WRAPPER AND ITS CALL SITES DO NOT HAVE TO SHARE A FILE. `_doctor_report._load` is
imported by six modules; the `_loader` import is in the module that DEFINES it and the `.py`
literal is in the module that CALLS it, so a scan reading one tree at a time sees neither half
as an edge and twelve real dependencies report as none. `_wrapper_map` therefore runs over the
WHOLE tree before any edge is judged, and `_borrowed_wrapper_names` reads the two spellings a
borrower can use. Nothing in the tree borrowed one when this was written, which is exactly why
it had to be written before the first module did rather than after.

WHY LAYERS, NOT A STRICT TOPOLOGICAL SORT. The tightest possible layering (every node one
above the highest of its own dependencies) is not what a human wants to read in a guide: it
would put `audit-journal.py` (which imports only `_output`) two layers below `panel-server.py`
(which imports almost everything), even though both are equally "an entry point nobody else
imports." A layer is a GROUP with a meaning a reader can hold in their head - "the entry
points," "the panel's read-side helpers" - and the only hard constraint on membership is that
every real edge still points strictly downward. `validate-config.py` imports only `_policy`,
a module far below, yet sits in the entry-point layer with its siblings; that is not slack in the checker, it
is the checker correctly treating "nothing imports an entry point" as permission to place it
wherever its group belongs, same idea named in the exercise's own validate-config example.

`tests/` IS NOT IN `LAYERS`, AND THE OMISSION IS THE DESIGN. A layer table answers "may
this module import that one", and it answers it for the shipped product: `scripts/` and
`hooks/` are what a user installs and what a hook loads on every tool call. A test file
imports downward into whatever it tests and is imported by nothing, so it has no position
in that order to be wrong about — giving it one would mean inventing a layer above every
existing layer whose only rule is "nothing may point here". That rule is worth having, and
`tests_import_violations()` states it directly instead: nothing under `scripts/` or
`hooks/` may import from `tests/`. A test is allowed to reach into the product; the
product is never allowed to reach into its tests, because the day it does, the tests stop
being removable and start being a dependency a consumer has to install.

THIS MODULE AND `_refs` ARE NOT IN `LAYERS` EITHER, FOR THE SAME REASON ONE STEP FURTHER ON.
They sit under `tools/lints/`, which the installed plugin does not carry, so they read
the whole repository to judge it and nothing the product runs may import them -
`tests_import_violations()` holds that direction for them as it does for `tests/`. An
import the other way (these files reaching into `scripts/`) is ordinary development
code using the product, and needs no row.

THE ONE EXCEPTION THIS FILE USED TO CARRY IS GONE. Its first run found exactly one violation of
"hooks import nothing from scripts": `hooks/_config.py`'s guarded, static `import _manifest_io`,
reached by inserting scripts/ at the FRONT of `sys.path`. It was named in an allow-list here
(`_KNOWN_HOOKS_EXCEPTIONS`) because that task could only touch this file; it was fixed by
routing the load through the `_load_scripts_module` its own sibling two lines
below already used, and the allow-list went with it. The rule is stated without exceptions now,
which is the only form of it a reader can trust — an allow-list that survives its cause is a
second place the rule lives, and the next violation would be argued against the list rather than
against the rule.

This module carries no `--selftest` of its own any more; its cases live in
`tests/test__deps.py`, byte-identical labels and all — see
`tests/_harness.py`. The move retired NO edge, and that was measured per
call site rather than assumed: this file makes no `_loader` call at all, and its only
static sibling import (`_output`, twice) is production both times. `KNOWN_LAYER_DEBT`
therefore did not change across that move, and `--render`'s output is byte-identical —
which is what a fence pinned in `PLUGIN-BUILD-GUIDE.md` requires.
"""

import ast
import builtins
import fnmatch
import io
import json
import os
import re
import sys
import tokenize

# The path bootstrap for a development module that lives OUTSIDE the plugin: it
# walks UP to the directory that holds `plugins/audit/scripts/_output.py` instead
# of counting `dirname()` calls, so it does not encode how deep this file sits.
# The shipped scripts carry `_output.PATH_PREAMBLE`, which walks up to `_output.py`
# itself and would run off the filesystem root from here, because this directory
# is not under `scripts/`. `install_path()` then adds `scripts/` and every
# subdirectory of it holding a `.py`, so every sibling below is reached by a bare
# basename - and `tools/lints/` itself is NOT put on the path by it, by design.
_anchor_root = os.path.dirname(os.path.abspath(__file__))
while not os.path.isfile(os.path.join(_anchor_root, "plugins", "audit", "scripts",
                                      "_output.py")):
    _anchor_up = os.path.dirname(_anchor_root)
    if _anchor_up == _anchor_root:
        raise ImportError("audit lints: walked to the filesystem root from %s "
                          "without finding plugins/audit/scripts/_output.py - the "
                          "repository root is gone and no sibling can be imported"
                          % (__file__,))
    _anchor_root = _anchor_up
_anchor_dir = os.path.join(_anchor_root, "plugins", "audit", "scripts")
if _anchor_dir not in sys.path:
    sys.path.insert(0, _anchor_dir)

import _output  # noqa: E402  (the anchor: install_path, py_files, safe_stdio)
import _output_lints  # noqa: E402  (the lint half, development code)

_output.install_path()

import _output  # noqa: E402  (py_files: the ONE recursive `.py` walk, shared not copied)

# The module structure, position-indexed: a module's layer is its index here, and the
# first entry is the anchor every module may import. Built from the
# REAL import graph (see the module docstring), not aspiration - `import_graph()` and the
# selftest's real-tree cases are what keep this honest as the tree grows.
# --- layer table --------------------------------------------------------------
LAYERS = (
    ("_output",),
    # `_loader` is the one way a script loads a sibling or `hooks/_config.py` by
    # path. It reaches nothing but `_output`, and it gets a layer of its own,
    # directly above the anchor, because `_usage_core` - at the floor of the
    # usage modules, below the journal - loads the hooks' config to derive the
    # shipped price table. Beside its layer-mates it could not be imported by
    # them, and one layer up it forced `_usage_core` to carry a raw `importlib`
    # copy of the very thing this module exists to be the only home of.
    ("_loader",),
    # `_machine_paths` is what counts as machine identity in a string and how to
    # take it out. It reaches nothing but `_output` and gets a layer of its own
    # because BOTH committed writers need it - `_manifest_io` for the plan and
    # `_journal_io` for the trail - and those two are layer-mates that may not
    # import each other. That insertion moved every module above it up by one,
    # and every comment that had written a layer number went stale at once -
    # which is why no comment writes one any more: the table, `--render` and the
    # guide's fence are the only numbering, and nothing checks that - the lint
    # that refused a numeral anywhere else was retired, so it is author-enforced.
    # `_excerpt` shares the layer: how a failing tool's output is quoted in a
    # sentence (both ends, the failure lines of the middle, a count of what went).
    # It reaches nothing but `_output`, and it is down here because `_journal_io`,
    # which sits in the layer above, sizes a field from it, while the git wrappers
    # and the ADO calls quote through it.
    # `_usage_core` joins them: it reaches only `_output` and `_loader`, and the
    # journal reads a row's moment through its `parse_ts`, so it sits below
    # `_journal_io`.
    # `_utc_stamp` is the one spelling of "this moment" every writer of a stamped
    # time shares. It reaches nothing but `_output` and is down here because
    # writers on several layers above (the evidence layer, the proposals library,
    # the doors) all stamp, and none may import a sibling's helper to do it.
    ("_machine_paths", "_excerpt", "_usage_core", "_utc_stamp",
     # `_clause_coverage` numbers a task's clauses and reads a writer's answer
     # against them. It reaches `_output` and nothing else, and it is down here
     # because its two consumers are entry points that may not load each other:
     # `audit-lookup` builds the writer's closing line from the numbering and
     # `drive-phase` reads the answer against it, so the one numbering lives
     # below both.
     "_clause_coverage",
     # `_staged_cases` reads which block of a staged suite holds each case. It
     # reaches nothing but `_output`, and it is down here because the harness
     # every suite imports reads it: what it imports, every suite reaches.
     "_staged_cases",
     # `_impact` lists the tracked files that read a declared file, through
     # `git grep`. It reaches `_output` and nothing else, and it sits at the
     # floor because readers on several layers import it: `audit-lookup` puts
     # its list in the briefs and the writer's prompt, `manifest/audit-task.py`
     # reads `owed`, and `_reuse` builds its git and name reading on it.
     "_impact",
     # `_task_outputs` is what a task's `outputs` pattern may be and what an
     # honoured one reaches, and it holds the one rule for a declared path
     # (`covers`, `strip_line_suffix`). `hooks/_config.py` resolves it by path
     # on the per-tool-call plan-gate path, so the smaller the module it loads
     # there the better. Nothing on the hook path may reach `_manifest_vocab`
     # (a case holds that premise), so the path rule lives here, in a module the
     # hook loads. It reaches nothing but `_output` and
     # `fnmatch`, and it sits at the floor because `_areas` and
     # `_manifest_vocab`, one layer up, both read that path rule from it, and a
     # same-layer edge is not a downward edge.
     "_task_outputs",
     # `_decide` is the drive's decision table and the pure function that
     # answers it: every decision with its answers, each step's verb, and the
     # exit code of each outcome of `next`. It reaches `_output` and nothing
     # else - what it decides on arrives as facts, the plan's status words
     # among them - so it sits at the floor, which is the layer its readers
     # import it from: `drive-phase` (the decisions and `next`'s exit code),
     # `audit-status` (`open_stop`) and `_filed_returns` (`DRIVE_KEY`).
     "_decide",
     # `_still_owed` answers whether a claim recorded earlier is still owed
     # before a paid dispatch acts on it. It reaches `_output` and nothing
     # else - the caller gathers every fact - so it sits at the floor, below
     # every dispatcher that asks it.
     "_still_owed"),
    # `_deps` (this module) and `_refs` are NOT here: they live under `tools/lints/`,
    # outside the plugin, and import only `_output`. A layer table orders what a user
    # installs, so development code has no row in it - `tests_import_violations()`
    # states the one rule that applies to it, that nothing shipped may import it.
    ("_ui_theme", "_fmt", "_cli_fmt", "_manifest_io", "_areas", "_policy",
     # `_gate_blocks` names the blocks of a changed module's own staged suite a
     # task gate runs. It reaches `_output` and `_staged_cases`, one layer down,
     # and nothing else: what it reads arrives as texts, so `run-test-gate`
     # asks it and its cases drive it with no repository around them.
     "_gate_blocks",
     # `_branch` answers where a phase's branch forks from and what it is called.
     # It reaches nothing but `_output` - it is arithmetic over the manifest dict
     # plus a git-ref regex - and it sits in this layer because the validator, the
     # doctor and the naming guard all need the SAME answer. A second
     # expansion of the template would be a second set of branch names.
     "_branch",
     # `_priority` answers which READY task the orchestrator reaches for first.
     # Same shape and same reason as `_branch`: it is arithmetic over the manifest
     # dict, it reaches nothing but `_output`, and it sits in this layer because four
     # surfaces need the SAME answer - `_status_facts` for the ready list,
     # `_manifest_crossrefs` for the findings, `_panel_composition` for
     # the control and `set-priority` for the write. A second expression of the
     # order would BE a second order. `TERMINAL` and the unmet-refs map are
     # `_manifest_io`'s and arrive as ARGUMENTS for exactly this reason: that
     # module is a layer-mate, and readiness must never have a second opinion.
     "_priority",
     # `_commit_trail` answers "is this recorded task.commit still reachable?".
     # In this layer because BOTH the doctor and `repair-commits` (an entry point) ask
     # it, and a second walk over the same tasks putting the same question to git
     # is a second answer waiting to disagree with the first. It reaches nothing
     # but `_output` and git.
     "_commit_trail",
     # `_claude_home` reads Claude Code's own install records - which commit a
     # copy was installed from, and where the marketplace clone that holds it
     # lives. In this layer because `audit-version` (an entry point) and
     # `_doctor_setup` both need the SAME reading of two undocumented files, and a second reader
     # would be a second answer about what is installed. It reaches nothing but
     # `_output`.
     "_claude_home",
     # `_skill_places` answers "where does a named skill live": personal, then
     # project, then the running plugin, with `plugin:skill` read from that plugin
     # alone. In this layer for `_claude_home`'s reason: the launcher
     # `run-agent-session` (an entry point) and `_doctor_policy` (a layer above)
     # ask the SAME question, and a second walk would be a second answer. It
     # reaches nothing but `_output`; the home, tree and plugin root are arguments.
     "_skill_places",
     # `_runner_output` reads what a test runner printed - its summary line and
     # the lines naming a failing check. Here for `_proc_group`'s reason: two entry
     # points, `run-test-gate` and `stamp-verification`, ask the same output the
     # same questions, and an entry point may not import another. It reaches
     # nothing but `_output`.
     "_runner_output",
     # `_runner_collects` answers "does the test runner collect this path" from
     # the runner's own listing or its config text. Here because the task-start
     # preflight and the scope companions ask the same question and an entry
     # point may not import another. It reaches nothing but `_output`.
     "_runner_collects",
     # `_worktrees` answers "which worktrees exist, whose phase is each, and what
     # may be reaped". Here for `_commit_trail`'s reason word for word: more
     # than one layer needs the SAME answer - `_doctor_hygiene` and `_doctor_policy`
     # (layer-mates that cannot import each other), plus the entry points
     # `close-phase` and `manage-worktrees` - and a second enumeration of git's worktree list
     # would BE a second answer. It reaches nothing but `_output` and git: the
     # branch names, the parent names and the cwd all arrive as ARGUMENTS, which is
     # what keeps it here rather than one layer up beside `_branch`'s readers.
     "_worktrees",
     # `_merge_bytes` is the three-way merge of one path's bytes: `integrate-task`
     # makes it when two tasks of a wave changed a path, and `drive-phase` makes
     # it again to tell whether the phase tree holds what that integration wrote.
     # Two entry points may not import each other and a second copy of a merge is
     # a second answer, so it sits below both. It reaches nothing but `_output`
     # and `git merge-file`; the three sides arrive as ARGUMENTS.
     "_merge_bytes",
     # `_locks` is `audit-lock.py`'s read side: where a lock lives, what it may be
     # called, and whether its holder is alive. It reaches nothing but `_output`,
     # and it had to land here rather than beside its command because
     # `hooks/_config.py` loads it too - a hook may not import scripts/, so the
     # SMALLER the module it resolves by path on every tool call, the better.
     "_locks",
     # `_git_paths` reads git's NUL-separated path listings and names the argv
     # words that make a call one. It runs no git and reaches nothing but
     # `_output`; `_scoped_commit` and `commit-task-work` read through it, and the
     # listing lint in `_output_lints` reads its word set.
     "_git_paths",
     # `_journal_io` is `audit-journal.py`'s trail: the row shape, the chain, where
     # a journal lives, and what `verify` checks. Same reasoning as `_locks`, and
     # the same hook argument - `hooks/_config.py` asks it for `journal_dir` on
     # every tool call. It reaches nothing but `_output`, and it had to be this low
     # because `_help` needs it too.
     "_journal_io",
     # `_manifest_vocab` is the manifest's words - the status/risk/tests enums, the
     # known-key sets per level, and the four shape checks every level shares. It
     # holds no rule and reaches nothing but `_output`, which is exactly why it can
     # sit at the floor: FOUR modules in the layer above read it, and a vocabulary
     # copied into four files is four vocabularies that disagree the first time one
     # learns a word. `TERMINAL` is deliberately NOT here - it is `_manifest_io`'s,
     # and holding it would push this module and its consumers up a layer each.
     "_manifest_vocab",
     # `_json_schema` reads the plan's published JSON Schema the way `ajv` does,
     # with the stdlib alone. It reaches nothing but `_output`, and both the bug
     # checks and the whole-plan check one layer up ask it, so it sits here.
     "_json_schema",
     # `_task_timing` builds, grades and sums a task's `timing` record. The
     # validator one layer up grades every record through it, and the verbs
     # and status surfaces above that write and print one, so a stage is
     # checked and summed one way. It reaches `_output` and `_usage_core`'s
     # timestamp reading below it, nothing else.
     "_task_timing",
     # `_filed_returns` is where an agent's filed return lives, the shape each
     # role owes and the write-once create. Its three readers - `audit-task`,
     # `audit-lookup` and `commit-task-work` - are entry points that may
     # not import each other, so the path they must agree on lives below all
     # three. The evidence directory is handed in rather than resolved, which
     # keeps it low: it reaches `_output`, `_machine_paths`, `_decide` and
     # `_task_outputs`, and all four sit in layers beneath it.
     "_filed_returns",
     # `_ado_conventions` is what a work item must look like to BELONG on a
     # board - required fields, description skeleton, tag vocabulary, parent. It
     # reaches nothing but `_output`, and it is at the floor for the same reason
     # `_manifest_vocab` is: `_manifest_ado` grades the config through it,
     # and the writing side will grade the ITEM through it, so a copy in either
     # place would be a second answer to "does this belong here".
     "_ado_conventions",
     # `_ado_fields` is the OTHER half of that: what this project supplies to
     # those fields, per work item type. Same floor and the same argument -
     # `_manifest_ado` grades the block and `check-ado-item` (an entry
     # point) merges the template into the payload it then grades, so the two
     # sides must share one opinion about which field names are legal. It sits
     # beside `_ado_conventions` rather than inside it because the two answer
     # different questions: one is a property of the BOARD, the other of this
     # project, and a file holding both would be where they start borrowing
     # each other's tables.
     "_ado_fields",
     # `_ado_parent` is WHERE one audit item hangs on the board and whether that
     # place can be true. At the floor for `_priority`'s reason exactly, and it
     # is a layer fact rather than a preference: `_manifest_crossrefs` and
     # `_manifest_ado` are layer-mates, so neither can import the other while both
     # need the SAME answer - as do the entry point `resolve-ado-parent` and the panel
     # after it. A second expression of "which parent" would BE a second parent.
     # `meta.ado`, the phase list and ADO's backlog payload all arrive as
     # ARGUMENTS, which is also why it owns its own unknown-key loop:
     # `_manifest_vocab` is a layer-MATE, so borrowing that one is the sideways
     # edge this lint refuses, and a case pins the two answers equal.
     "_ado_parent",
     # `_ado_tracked` is the question one step before that one: does this item
     # belong on the board AT ALL. It is at the floor for `_ado_parent`'s reason
     # and not by analogy with it - the push plan, `/audit:sync status`' drift
     # lens, the validator's neighbours and the entry point `resolve-ado-tracked` all
     # need the SAME answer, and two of those are layer-mates that cannot import
     # each other. A second expression of "does this belong here" would BE a
     # second policy, which is the false positive this key exists to end.
     # THE MANIFEST ARRIVES ASSEMBLED, AS AN ARGUMENT, and that is what keeps it
     # here: reading the file would mean importing `_manifest_io`, a layer-MATE,
     # which is the sideways edge this lint refuses - and would push the module
     # up a layer where half its consumers could not reach it. It detects an
     # un-assembled sharded stub instead of trusting its caller, because
     # `adoTracked` lives in the shard body and a raw read reports a whole plan
     # tracked by default.
     "_ado_tracked",
     # `_ado_connect` is every decision `/audit:sync connect` makes on the way
     # to a first working connector: which transport, which auth path, what a
     # read-only probe proved, and which process the board runs. At the floor
     # for the reason the three modules above it are - it reaches nothing but
     # `_output`, because the machine, the manifest and the probe all arrive as
     # ARGUMENTS. That is not tidiness: it is the only shape in which the
     # STOPPING rungs are reachable from a test, since every one of them
     # describes a machine that has no `az`, no credential or no board.
     "_ado_connect",
     # `_manifest_merge` is the record-level three-way merge behind the git merge
     # driver. It reaches `_output` and `_usage_core` - the latter for `parse_ts`,
     # the one reader of whether a stamp names a moment - and nothing else: the
     # three documents arrive PARSED and the serialiser arrives as an ARGUMENT, so the one JSON spelling
     # stays `_manifest_io`'s (a layer-mate it may not import) without a second
     # copy of it here.
     "_manifest_merge",
     # `_merge_install` is what an install of that driver consists of, read back:
     # the `.gitattributes` lines, the config value, the shim and the root it
     # records. At the floor for `_commit_trail`'s reason - `merge-manifest`
     # prints it as `status` and `_doctor_setup` reports it, and a module below
     # the entry points may not reach one. It reaches nothing but `_output` and git.
     "_merge_install",
     # `_id_refs` is an id renamed everywhere the plan points at it - the fields
     # that hold another record's id, listed once. It takes a manifest and returns
     # one, reaching nothing but `_output`, so `_proposals` (materialize) and the
     # merge driver's resolve verb both reach the same list from above.
     "_id_refs"),
    ("_panel_ui", "_report_html", "_report_ui",
     # `_proc_group` runs one child tree so it can be stopped WHOLE, and turns a
     # stop signal into an exception so a caller's `finally` runs. Here because
     # the entry points `run-test-gate`, `stamp-verification` and
     # `derive-phase-gate`, and `_affected_tests`' listing runner, need the same
     # teardown, and a second copy is a second
     # answer to "is it stopped". It reaches `_locks` for the one rule on whether
     # a process still runs, which is why it sits above that module.
     "_proc_group",
     # `_scope_companions` derives the files a change cannot avoid (manifest and
     # lockfile, locale files, the runner config). It reads `_runner_collects`, at
     # the floor, for whether the runner collects a path, so this is the first
     # layer that holds its edges strictly downward; the task writer above it calls it.
     "_scope_companions",
     # `_reuse` lists the existing code that already answers the question a
     # task's code is about. It builds on `_impact`'s git and name reading and
     # `_manifest_vocab`'s `path:line` rule, both on the layer below, and owns
     # `text_names`, which `audit-lookup` imports from it rather than keeping
     # the reading in an entry point nothing else may load.
     "_reuse",
     # The four passes `_usage_analytics` was cut into. Each answers ONE of the
     # questions that file held, each reads `_usage_core` below, and none reads
     # another - which is what lets all four share a layer, and what they had to
     # be cut to do: `usage_ledger`, one layer up, imports all four for its
     # re-export, so this is the only layer available to them and a peer edge
     # between two of them would have had nowhere to go. The three readers they
     # all start from (`task_index`, `_tokens`, `_cost`) went DOWN into
     # `_usage_core` for exactly that reason rather than into a shared base here.
     #   `_usage_spend`      spend through time: series, window compare, cache
     #   `_usage_economics`  what the work cost: unit economics, bands, budgets,
     #                       retried vs blocked spend
     #   `_usage_routing`    cost per task per model WITHIN a risk band, + advice
     #   `_usage_coverage`   the ledger seen whole: attribution coverage, months
     "_usage_spend", "_usage_economics", "_usage_routing", "_usage_coverage",
     # `_config_rules` is `validate-config.py` without its `main()`. It imports
     # `_policy`, so this is the lowest layer it can occupy - and its deepest
     # consumer, `_panel_settings`, therefore had to move UP one, from here.
     # Moving ONE module was the whole cost of making that edge downward; inserting
     # a layer would have renumbered every entry in KNOWN_LAYER_DEBT below without
     # a single edge changing.
     "_config_rules",
     # The four pieces `_manifest_rules` was cut into. Each answers ONE of the
     # subjects that file held, each reads `_manifest_vocab` below, and none reads
     # another - which is what lets all four share a layer. `_manifest_phases` also
     # reads `_manifest_io` (TERMINAL) and `_areas`, both at the floor.
     #   `_manifest_phases`     the one walk over phases and tasks, and what a
     #                          phase carries (claim, area tag, budget, sign-off)
     #   `_manifest_ado`        `meta.ado`, the connector config - ONE front door,
     #                          shared with the panel's PUT /api/ado
     #   `_manifest_typos`      the did-you-mean detectors (model ids, skill names)
     #   `_manifest_crossrefs`  ids, references, cycles, fileIndex, bugs, proposals
     "_manifest_phases", "_manifest_ado", "_manifest_typos", "_manifest_crossrefs",
     # `_warning_groups` is the other half of the same story: not a rule, but the
     # SHAPE the rules' warnings are printed in - nineteen lines that differ only
     # in the task they name, rendered as one. It sits beside the pieces rather
     # than above them because it never reads a rule; it reads the LINES, plus
     # `_manifest_io.iter_tasks` for the only sound task -> phase map and
     # `_fmt.plural` so a noun agrees with its count in one place. The layer
     # above both is therefore its floor, and free: every consumer sits higher (the
     # doctor's setup check, the panel's write, and the four commands that print a
     # revalidation), and nothing in this layer reaches it.
     "_warning_groups",
     # `_ado_drift` answers who wrote a linked work item last, and whether pushing
     # would overwrite them. It is here rather than at the floor for one concrete reason: it
     # reuses `_usage_core.parse_ts` instead of writing the tree's FOURTH ISO
     # parser, and a same-layer edge is not a downward edge. Its consumers are the
     # `explain-ado-drift` door and `_doctor_ado`, both above it.
     "_ado_drift",
     # `_tree_stamp` answers "which tree was this, and is it still that one" -
     # HEAD, a digest of the declared work, a digest of which paths were dirty,
     # and the three-word comparison over them. It is here rather than at the floor for
     # `_ado_drift`'s reason word for word: it reuses `_journal_io.canonical` and
     # `_journal_io.file_hash` instead of becoming the tree's second hashing
     # subsystem, and a same-layer edge is not a downward edge. It sits here
     # rather than inside `run-test-gate` - which is where it was written and
     # which still records it - because `stamp-verification` needs the SAME
     # fingerprint for a claim the orchestrator carries in prose, and an entry
     # point reaching another entry point is the KNOWN_LAYER_DEBT shape this
     # table exists to keep rare. Both consumers are entry points.
     "_tree_stamp",
     # `_wave` answers "which ready tasks may run together, and what is an
     # overlap between two" - pure functions over task dicts. It sits
     # above `_task_outputs` only because it reads `_task_outputs.covers`, the one rule
     # for a declared path, instead of spelling a second one; a same-layer edge
     # is not a downward edge. Its consumers are the driver and the integration
     # step, both entry points.
     "_wave",
     # `_autonomy` answers "may the drive take this decision's default itself,
     # and what is that default" - pure functions over a pending decision and
     # the facts the driver reads for it. It sits above `_filed_returns`
     # because it reads `_filed_returns.is_test_path`, the one rule for what a
     # test file is, instead of spelling a second one. Its one consumer is the
     # driver, an entry point.
     "_autonomy",
     # `_step_clock` times the drive's own steps inside a `next` call and reads
     # its step log back into a task's timing stages. It reaches `_task_timing`
     # below it for the stage shape, the intervals and the decision pairs, and
     # nothing else; its one consumer is the driver, an entry point.
     "_step_clock",
     # `_status_facts` is `audit-status.py`'s machine-readable half: the rollup,
     # readiness, the submodule preflight and the gate. Same reasoning and the same
     # floor - `_manifest_io`/`_areas` below it, `_panel_state` above it.
     # `_id_shape` is what an id looks like and which one to mint next - the branch
     # suffix, the numeric part, the max+1. Here because it reads `_branch` for
     # which branch is the trunk and `_manifest_vocab` for the suffix's one
     # spelling; every consumer is an allocator higher up.
     "_id_shape",
     # `_plan_verdict` keeps and finds a clean validation of the plan's exact
     # bytes, so a writing verb's check before its write is not made twice, and
     # each phase's schema answer by that phase's bytes. It reads `_manifest_io`
     # for the shards and `_manifest_vocab` for the day, both one layer down,
     # and `_loader` for git's answer; its consumers are `audit-task` and
     # `drive-phase`, entry points.
     "_plan_verdict",
     "_status_facts",
     # `_help` sat one layer higher for its whole life and its edges never asked
     # for it: it reaches `_areas`, `_policy`, `_loader` and `_journal_io`, all at
     # the floor, and `load_hooks_config` is not a sibling load. It came down here
     # at U3.1 because a module parked ABOVE its own edges is not free - it lifts
     # `_panel_discovery` with it, and that was what put `discover` out of reach
     # of `_panel_policy`, which needs it. `_panel_settings` deliberately does
     # NOT import it, so nothing in this layer reaches it and the move cost nothing.
     "_help",
     # `_doctor_report` is the piece all six of `audit-doctor`'s check modules sit
     # on: the `Report` collector, the `_load` wrapper and the two constants. It
     # holds no check, which is exactly why it can sit here while its consumers
     # reach several layers higher - it imports `_loader` and nothing else. The
     # wrapper being SHARED is what `_borrowed_wrapper_names` was written for:
     # without it the twelve runtime loads spelled in those six files would be a
     # dozen edges nothing could see.
     "_doctor_report",
     # `_gate_feed` is the plan-gate events feed's prune rule: which rows no
     # longer belong, and the one file that may be rewritten. It reaches
     # `_loader` (for `hooks/_config`, which a script may not import) and
     # `_usage_core` (for `parse_ts`), both below it, and nothing else. It sits
     # this low for the reason `_priority` and `_branch` do: BOTH doors need the
     # same answer - the entry point `audit-logs.py` and `_panel_write` - and a
     # second expression of "which rows no longer belong" would be a second
     # opinion about what the panel's Plan gate card is showing.
     "_gate_feed",
     # `_evidence_io` is where a test-execution record lives and what it may say.
     # It reaches `_journal_io` for config loading, the writer id and the
     # month, and its other imports sit at the floor or below too; `_deps.py --render`
     # prints the edges. That is the reason it sits one layer up rather than
     # beside them: a layer-mate may not be imported, and re-deriving "where
     # does this manifest keep its committed record" would put the trail and the
     # evidence in different directories the first time a repo set an unusual
     # `manifestPath`. Its consumers are `_invariants`, which has to know
     # which staged paths a task commit is allowed to carry, and `run-test-gate`,
     # which writes the rows.
     "_evidence_io",
     # `_skill_proposals` answers "which skills should this task name": pure over
     # the manifest, the task and an inventory its caller fetched, importing only
     # `_areas` and `_skill_places` from the layer below. Here so every add path,
     # the materializer and the doctor above ask the one rule.
     "_skill_proposals"),
    # The usage metering stack is a three-link chain, `_usage_core` -> the four
    # analytics passes -> `usage_ledger`, so it needs three layers under its lowest
    # consumer. That consumer
    # is `_report_usage`, which sat here beside `_help` and now sits one layer up: moving
    # ONE module was the whole cost of making room, where inserting a layer would have
    # renumbered every entry in KNOWN_LAYER_DEBT below without a single edge changing.
    # `_report_usage` reaches nothing in its own layer or above, and only the entry
    # point render-report reaches it, so the move is free.
    # `_panel_settings` sits here rather than one layer down, and the move was forced
    # by `_config_rules`: it reads the four enum tuples off the module that ENFORCES
    # them, and a consumer at the same layer is still not strictly downward. It
    # reaches nothing in this layer and nothing here reaches it, so the move was
    # free - `_panel_page`, `_panel_write` and `panel-server` are all
    # still strictly above it.
    # `_manifest_rules` sat one layer down and moved up one, which is the whole
    # structural cost of cutting it into five: the four pieces it now orchestrates
    # each sit in that lower layer above `_manifest_vocab`, and a consumer beside
    # them is still not strictly downward. It reaches nothing in this layer and
    # nothing here reaches it, so the move is free - `_panel_state` and the four
    # entry-point commands that import it are all still strictly above it, and the alternative (inserting a layer) would have
    # renumbered every entry in KNOWN_LAYER_DEBT below without one edge changing.
    # `_usage_viz` - how the Usage section formats a number and draws a bar -
    # lands here because it reaches `_report_html`, one layer down, and nothing deeper, and
    # it has to be BELOW the three renderers that all read it. Its sibling
    # `_usage_load` did NOT land beside it: it runtime-loads `usage_ledger`,
    # which is at this layer, and a load at the same layer is not strictly
    # downward. The lint said so the first time this table was written, and the
    # answer was to put the reader above what it reads rather than to widen the
    # rule.
    # The two doctor checks that reach no further than the layer below land here, at the first
    # layer that holds their edges strictly downward, rather than beside the other
    # four: `_doctor_ado` runtime-loads `_manifest_io` for the task walk, and
    # `_doctor_hygiene` imports `_locks` and loads nothing at all. Putting the
    # seven doctor modules in one layer would have been a nicer picture and a false
    # one - four of them genuinely sit higher, so the layer would have had to be
    # theirs and three modules would carry a position nothing about them requires.
    # `_evidence_view` is the report's only read of the test-execution ledger,
    # and it lands here the way `_usage_load` lands one layer up: at the FIRST
    # layer that holds every one of its edges strictly downward. It imports
    # `_evidence_io` (where a run's record lives) and `_report_html` (the badge
    # vocabulary and the view derivation), both one layer down, plus `_journal_io`
    # at the floor for the project config - so that lower layer is not available to
    # it and this one is. It reaches nothing in this layer and nothing here reaches
    # it; its only consumer is the entry point `render-report`, which reads the disk and hands the answer down.
    ("usage_ledger", "_panel_settings", "_manifest_rules", "_evidence_view",
     # `_verdict_binding` is the one rule for whether a recorded gate verdict
     # binds the declared work now. It reads `_evidence_io` (the ledger) and
     # `_tree_stamp` (the digest), peers one layer down, so this is the first layer
     # that holds both; the entry points `commit-task-work`, `audit-task` (sign-off
     # and `done`) and `close-phase` call it.
     "_verdict_binding",
     # `_gate_derive` is the gate helpers' one home (`is_shared_key`,
     # `path_scoped_sibling`, `repointed` -- moved out of `audit-task.py`) plus
     # the phase-level `derive()`. It reaches `_manifest_phases` and
     # `_evidence_io`, both one layer down, so this is the first layer strictly
     # above both; `_manifest_rules` is NOT one of its edges -- its
     # `tests_add_path` only re-exports `_manifest_phases`' own, and this
     # module calls that directly rather than moving up a layer for a
     # re-export. Its consumers are `audit-task.py`, which keeps thin
     # aliases, and `derive-phase-gate`, which reaches its arm helpers
     # directly to REPORT the breakdown `derive()` itself does not expose.
     "_gate_derive",
     # `_suite_command` derives which command runs the suites a task adds. It
     # reaches `_manifest_io`, `_manifest_phases`, `_runner_collects`,
     # `_evidence_io`, `_filed_returns` and `_config_rules`, all below this
     # layer, and
     # `audit-lookup.py` composes the writer's prompt from it.
     "_suite_command",
     "_usage_viz", "_doctor_ado", "_doctor_hygiene",
     # `_ado_fetch` reads the linked side of a board in ONE query per chunk, with a
     # bound on each. It lands here for one edge: it reuses `_ado_drift`'s
     # `link_inventory`, one layer down, to decide WHICH ids to ask for, rather than
     # writing a second walk that would be a second opinion about what "linked"
     # means. Its only consumer is the `fetch-ado-items` door.
     "_ado_fetch",
     # `_panel_discovery` came down a layer with `_help`, for the same reason and
     # by the same measurement: `_help` and `_manifest_io` are its only edges, so
     # one layer above `_help` is where the graph always put it. The move is what
     # makes `discover` reachable from `_panel_policy` - in that module's layer it
     # was a layer-mate, and a layer-mate is not strictly downward.
     "_panel_discovery",
     # `_panel_paths` is the floor the panel's read side stands on: the config and
     # manifest paths, and the three modules the panel reads through. It lands here
     # and not one layer up because of what it deliberately does NOT hold - see the
     # note on `_panel_state`'s own layer below, which is where `_manifest_rules` had
     # to stay for the split to fit under `_panel_state` at all.
     "_panel_paths",
     # `_trail_audit` reads the plan against the journal for the events with no
     # row. Its deepest edge is `_evidence_io` (the actions a gate run's row
     # carries), one layer down, so this is the first layer that holds it
     # strictly downward; `_filed_returns` and `_journal_io` sit lower still. It
     # reaches nothing in this layer.
     "_trail_audit",
     # `_block_culprit` names the task of a phase that turned a staged block
     # red, by running that block at the phase's task landings through the
     # project's sweep. It reads `_staged_cases` for which block holds a
     # failing case, `_runner_output` for a failing line's case id and the
     # sweep's verdict, `_runner_collects` for where the sweep lives, and
     # `_proc_group` to run each probe as one stoppable tree - which is why it
     # sits above that layer; `run-test-gate` and `drive-phase` ask it.
     "_block_culprit",
     # `_session_widen` holds the facts `audit-task.py scope --in-session` reads
     # under its lock: the writer check, the real-path judgement, the guard set
     # derived from the plugin's own source, the owners and the trail rows. Its
     # deepest edge is `_autonomy` (the policy), one layer down, so this is the
     # first layer that holds it strictly downward; `_worktrees`, `_journal_io`,
     # `_manifest_io`, `_decide` and `_loader` sit lower still.
     "_session_widen"),
    # `_panel_page` (the panel's assembled page: the substitution chain and the
    # ~1,450 lines of cases that read the result) lands here rather than beside
    # `_panel_state`, and that placement is the whole cost of the split. Its
    # deepest reach is `usage_ledger`, one layer down - `_panel_ui`, `_panel_settings`,
    # `_ui_theme`, `_loader` and `_help` all sit at or below it - so this is the first
    # layer that holds every one of its edges strictly downward. Sitting beside
    # `_panel_discovery` and the Usage renderers costs nothing: it reaches none of
    # them, and none of them reaches it. The alternative was a new layer, which
    # renumbers every entry in KNOWN_LAYER_DEBT below without a single edge
    # changing.
    # The three renderers the Usage section was cut into land here for one reason:
    # each reads `_usage_viz`, one layer down, so this is the first layer strictly
    # above it. None of the three reaches another, which is what lets
    # `_report_usage`, one layer up, fold all three into one order.
    #   `_usage_overview`  what shows on FIRST PAINT (strip, trend, ranked lists)
    #   `_usage_detail`    everything folded behind the `Detail` disclosure
    #   `_usage_markdown`  the Markdown twin - and `_report_md` reads it
    #                      DIRECTLY rather than through `_report_usage`, which is
    #                      now its own layer-mate and so not strictly below it
    # `_usage_load` (the section's only I/O) is here for a different reason: it
    # runtime-loads `usage_ledger`, one layer down, so this is the first layer that holds
    # that edge strictly downward. It reaches none of the three renderers.
    # Three of `audit-doctor`'s check modules land here, each at the first layer
    # above what it actually reaches: `_doctor_setup` imports `_manifest_rules`,
    # and `_doctor_trail` / `_doctor_completions` each runtime-load
    # `usage_ledger` - the same reason `_usage_load` is here and not beside
    # the ledger it reads. None of the three reaches another, which is what lets
    # `audit-doctor` fold all of them into one order.
    # The five pieces `_panel_state` was cut into at U3.1. Each reads
    # `_panel_paths`, one layer down, and none reads another, which is what lets
    # all five share a layer and lets `_panel_state`, one layer up, fold them into
    # one order - exactly the shape the `_manifest_rules` split took.
    #   `_panel_viewer`       who is driving the panel, and its identity cache
    #   `_panel_composition`  the plan as shown: phases, tasks, bugs, ADO, areas
    #   `_panel_policy`       the capability policy and what it decides today
    #                         (the one that also reaches `_panel_discovery`)
    #   `_panel_runstate`     locks, the on-disk change stamp, the Plan gate card
    #   `_panel_usage`        the Usage tab's facts (runtime-loads usage_ledger)
    # `_invariants` is the post-hoc reader of `reference/orchestrator.md`'s rules:
    # what a task commit staged, what the phase branch's reflog records, whether
    # each committed manifest state still validates, which model answered a
    # high-risk task, and where the phase forked from. It lands here because of
    # what it reads rather than what reads it - `_manifest_rules` and
    # `usage_ledger` are both one layer down, so this is the first layer that holds every one of
    # its edges strictly downward. That is also why it is not beside
    # `verify-invariants.py`: `audit-status.py` needs the answer for `--gate`, and
    # an entry point asking another entry point is the KNOWN_LAYER_DEBT shape this
    # table exists to keep rare.
    ("_panel_page", "_usage_load", "_invariants",
     "_usage_overview", "_usage_detail", "_usage_markdown",
     "_doctor_setup", "_doctor_trail", "_doctor_completions", "_doctor_policy",
     "_panel_viewer", "_proposals", "_panel_composition", "_panel_policy", "_panel_runstate",
     "_panel_usage",
     # `_affected_tests` (which suites a task's change can break) asks
     # `_gate_derive` for the coupling arm, the e2e reading of a path and the
     # path-scoped shape, so it sits one layer above it. It also holds the one
     # gathering of the facts that selection reads, which runs each listing
     # through `_proc_group` (lower still), so `run-test-gate`'s affected steps
     # and its gate-reach reading measure through one runner. Its importers are
     # entry points (`audit-task` reads its import graph alone) and add no edge
     # that moves it.
     "_affected_tests"),
    # `_report_md` (render_html's Markdown twin) and `_report_page` (the whole
    # document) are the report's answer to the same question `_panel_page`
    # answered above, and they land the same way: at the FIRST layer that holds
    # every one of their edges strictly downward, beside whatever already lives
    # there. `_report_md` reaches `_usage_markdown` and `_report_html`, so it
    # sits one layer above the first; `_report_page` reaches `_report_md`, so one
    # above that. Neither touches
    # `_panel_state`/`_panel_write` and neither is touched by them, so sharing
    # their layers costs nothing - where a new layer for the pair would renumber
    # every entry in KNOWN_LAYER_DEBT below without a single edge changing.
    #
    # `_report_usage` moved up one layer and joins them, and that is the whole
    # structural cost of cutting the Usage section into five: the three renderers
    # it folds into one order sit one layer down, so their only consumer has to
    # sit above them. It reaches nothing in this layer and nothing here reaches it
    # - `_report_md` goes to `_usage_markdown` directly for exactly that reason -
    # so the move is free, and `_report_page` is still strictly above.
    #
    # NOT above `_report_page`'s layer, and the reason is its own edges rather than
    # the gate. The gate verdict at the top of the report arrives as an INJECTED
    # callable that render-report.py supplies, and that injection is no longer
    # anything this table forces: the gate's conditions are `_status_facts`, which
    # `_report_page` already imports, so a direct call would be downward. What
    # keeps the injection is that the verdict is the COMMAND's word and a second
    # computation of it here could disagree with the one a reader was given.
    #
    # `_doctor_policy` runtime-loads `_panel_discovery` for this machine's
    # skills/agents/MCP inventory - the same walk the panel's rules view marks
    # `dead` with, so the two surfaces cannot disagree about which pattern is
    # inert. It is the edge `_borrowed_wrapper_names` had to be able to see: it is
    # spelled `_load("_panel_discovery", "_panel_discovery.py")` through a wrapper
    # defined two modules away.
    #
    # It sat HERE while that reasoning ended "and this is the whole reason
    # the doctor's checks occupy four layers instead of one". At U3.1
    # `_panel_discovery` came down a layer, and the sentence stopped being true -
    # the edge is now strictly downward from the layer below, so `_doctor_policy`
    # joins the other three check modules there and the doctor's checks occupy three layers. The
    # comment is rewritten rather than left standing over a table that no longer
    # matches it: a stale ARGUMENT is worse than no argument, because the next
    # reader spends their time working out why it is wrong.
    ("_panel_state", "_report_md", "_report_usage",
     # `_surface_digest` is what UI a committed screenshot is a picture OF: one
     # digest per surface over the page it receives. It reaches `_report_ui` and
     # `_panel_page` for the assembled text, so it sits above both - which is why
     # it is not in `_output`, where the walk of the parts it asks for stays.
     # `_refs` holds the rule that compares it and sits far below, so it asks
     # this file as a command instead of importing it.
     "_surface_digest",
     # `_scoped_commit` is everything the two commit-a-narrow-allow-list commits
     # `commit-task-work` makes share: the stderr-keeping git runner, the
     # working-tree read that decides before staging, the index read that
     # refuses after it, the blob route, and the one answer shape and renderer
     # both print. Here because it reads `_invariants` for `_under` - the one
     # answer to "is this path inside that entry", which both the writer and the
     # after-the-fact checker have to agree on - and for `owned_index`, which
     # index a commit carrying a shard carries. It is a module rather than part
     # of that command because other entry points read pieces of it, and
     # nothing may import a hyphenated entry point.
     "_scoped_commit",
     # `_carry` names the ref a filed task's work is carried in and reads, moves
     # and drops it, here and (only under `ci.pushCarry`, read through
     # `_config_rules`) on the remote. Here because the step driver and the task
     # verbs that re-key or keep a carry are entry points that may not import
     # each other, so the one naming and the one set of ref moves live below
     # both. It reaches `_output` and `_config_rules`, and runs git.
     "_carry"),
    ("_panel_write", "_report_page",
     # `_live_copy` is the one reader of a phase in flight elsewhere - which copy
     # holds it live, read from a linked worktree's file or a branch tip. Here
     # because it asks git through `_scoped_commit`, whose stderr is the
     # reason in every sentence it writes. That is the highest layer that the three
     # surfaces showing such a phase can all import from: `audit-status`,
     # `render-report` and `panel-server`, all entry points. `_panel_state` is below
     # it, so `build_state` takes the reader as an argument the server hands
     # it rather than importing it.
     "_live_copy",
     # `_held_reading` is which uncommitted change in a task's declared files
     # another started task holds: `start --adopt` refuses by it and the task
     # commit's paste-ready `--adopt` hint is spelled from it, so the hint
     # offers only what the start accepts. Both readers are entry points, which
     # may not load each other, and it reads git through `_scoped_commit`, so
     # this is the one layer both can import it from.
     "_held_reading"),
    ("panel-server", "render-report", "audit-status", "audit-doctor", "audit-usage",
     "validate-manifest", "validate-config", "audit-journal", "audit-lock",
     # `audit-logs` is `/audit:logs`: argument parsing, the render and the exit
     # code over `_gate_feed`. It is an entry point rather than a flag on
     # `audit-doctor` beside it because the doctor is read-only by construction
     # and a prune is a write - see this file's own docstring for the shape.
     "audit-logs",
     # `audit-lookup` answers one question about a task, a bug or a file with
     # a pointer, instead of the whole-manifest render `audit-status` and the
     # whole-journal render `audit-journal show` both are. An entry point for
     # the reason `check-ado-item` is one - it is meant to be reached from
     # orchestrator PROSE through Bash - and it reaches `_manifest_io`
     # and `_journal_io` for the two records, plus `_evidence_io`
     # for the project/config resolution `boundary_for` already shares with
     # every other reader of a manifest handed to it by path rather than by
     # this project's own config.
     "audit-lookup",
     # `audit-version` answers "which build is running, and is a newer one
     # published" for `/audit:version`. It reads only `_output` (PLUGIN_ROOT);
     # Claude Code's install records and the release feed are files and a URL,
     # not modules, so it sits with the other status commands.
     "audit-version",
     # `check-ado-item` is the gate `/audit:sync push` runs an item through
     # before creating it. A command rather than a helper because the caller is
     # ORCHESTRATOR PROSE, which reaches Python only through Bash - and a
     # `python3 -c` one-liner naming a source path is the shape
     # `guard-secrets-read` refuses, so the check would be blocked
     # exactly where it matters. It reads `_ado_conventions` and nothing else.
     "check-ado-item",
     "ado-connect",
     # `explain-ado-drift` is the same shape one question over: it carries
     # `_ado_drift` to `/audit:sync`'s status table and push plan. NOT a gate
     # though - it exits 0 whatever the answer, because "somebody else moved this
     # card" is the normal state of a board with several teams, and a non-zero exit
     # would label it an error and be switched off within a day.
     "explain-ado-drift",
     # `fetch-ado-items` is the door onto `_ado_fetch`: every linked item read
     # in one query per chunk instead of one call each. A GATE, unlike
     # `explain-ado-drift` - "the board did not answer" is not a difference of
     # opinion between two teams, it is a failure, and a payload missing the chunk
     # that timed out reads downstream as a clean board for exactly those items.
     "fetch-ado-items",
     # `read-ado-links` is the MANIFEST side of the same question `fetch-ado-items`
     # asks the board: which items carry a link, and what ADO state each one's
     # status means. It reads `_ado_drift.link_inventory` for the first half -
     # the same walk the fetch asks, so "linked" cannot come to mean two things -
     # and `_manifest_io` for the loader and `effective_bug_status`. A command
     # rather than a paragraph for `check-ado-item`'s reason twice over: the caller
     # is orchestrator PROSE, and prose had been performing both halves by hand -
     # reading the sharded INDEX (which holds neither the phases' links nor the
     # tasks') and skipping the stateMap translation entirely, which leaves the
     # drift door's overwrite count structurally zero. A GATE only in the one
     # direction that has no basis at all: a non-empty payload of which not one
     # entry could be given a state.
     "read-ado-links",
     # `resolve-ado-parent` is the door onto `_ado_parent`: where each item
     # would hang, and whether that place can be true. A command for the reason
     # `check-ado-item` is one - the caller is orchestrator PROSE reaching
     # Python through Bash, and a `python3 -c` naming a source path is the shape
     # `guard-secrets-read` refuses. A GATE (exit 1 refuses a link) unlike
     # `explain-ado-drift`, because a loop is not a difference of opinion
     # between two teams - it is a link nothing can build.
     "resolve-ado-parent",
     # `resolve-ado-tracked` is the door onto `_ado_tracked`: which items belong
     # on the board at all, and the sentence saying why each one does not. A
     # command for `check-ado-item`'s reason - the caller is orchestrator PROSE
     # reaching Python through Bash, and a `python3 -c` naming a source path is
     # the shape `guard-secrets-read` refuses. NOT a gate, unlike its neighbour
     # above: a loop is a link nothing can build and earns exit 1, while "this
     # phase is deliberately not on the board" is a state somebody authored, so
     # exit 1 is not in this command's vocabulary at all. It reads `_ado_tracked`
     # for the rules and `_manifest_io` for the loader, which is the
     # half the rules cannot do from the floor.
     "resolve-ado-tracked",
     # `resolve-branch` is the door onto `_branch`: which branch a phase forks
     # from, and what it is called. A command rather than a prose instruction
     # because a TEMPLATE has cases prose cannot carry, and rather than a
     # `python3 -c` one-liner for check-ado-item's reason - a one-liner naming a
     # source path is the shape `guard-secrets-read` refuses.
     "resolve-branch",
     # `repair-commits` is the third case around a rewritten history: the guard
     # refuses it, the doctor reports it, and this puts the manifest back to the
     # truth afterwards - by nulling what is unreachable and journaling what was
     # lost, never by guessing a substitute.
     "repair-commits",
     # `repair-tests-add` is the migration behind the `tests.add` shape rule: the
     # validator warns that an entry naming no file becomes a refusal at the next
     # major, and an announcement with no way through strands every plan written
     # before it. An entry point rather than a rule because it WRITES, and it
     # reaches `_manifest_rules` for both halves it needs - the shape rule it
     # is repairing to, and the validation that has to pass before it saves.
     "repair-tests-add",
     # `verify-invariants` is the door onto `_invariants`: one phase, or
     # every phase that has started. A command for the reason `check-ado-item` is
     # one - the caller is orchestrator PROSE, which reaches Python only through
     # Bash, and a `python3 -c` naming a source path is the shape
     # `guard-secrets-read` refuses.
     "verify-invariants",
     # `commit-task-work` is the WRITE that `verify-invariants` then grades, in
     # two scoped commits: a task commit over the task's own declared files,
     # its phase's shard and the index rows that shard needs, and a `--state`
     # commit of the phase's record and the index that never carries a task's
     # files, so a run whose task never commits still leaves its failed gate in
     # git. It is the one git operation this plugin described in prose and did
     # not script, and prose cannot refuse -- four scope breaches on one
     # program came from an agent generalising two words of step 4c at the end
     # of a task. Each commit derives its OWN allow-list (a shared builder
     # taking a flag would be one function holding both safety properties); it
     # reaches `_scoped_commit` for the staging discipline, `_invariants` for
     # the phase lookup, the git root and the action names, and `_panel_write`
     # for the index lock a state commit takes.
     "commit-task-work",
     # `close-phase` is the same shape one step LATER, and for the sharpest version
     # of the same reason: sign-off steps 5c-5e were git commands in prose, and
     # prose cannot be trusted with a sequence whose steps git enforces the order
     # of. It moves HEAD in one case only: a clean single checkout standing on the
     # merged branch is switched to the parent after the fast-forward (`git switch
     # <parent>` is unavailable from inside the worktree the phase ran in, so any
     # other checkout stays where it was), and it gates branch deletion on
     # `merge-base --is-ancestor <branch> <parent>` rather than on `git branch -d`,
     # which grades against HEAD and deletes branches that never reached their
     # declared parent. It reaches `_branch` for the names, `_worktrees`
     # for the plan, `_manifest_io` for the stamp and `_journal_io` for
     # the row.
     "close-phase",
     # `manage-worktrees` is the other half of the same domain: the account of what
     # `/audit:worktree` created, which until now was a path composed in prose and
     # recorded nowhere. An entry point for the layer's usual reason, and it reaches
     # the same pair at the floor - `_branch` for the plan's own branch names, `_worktrees`
     # for git's list and the sweep plan.
     "manage-worktrees",
     # `integrate-task` is the next step of the same domain: a wave's task tree is
     # removed once its work is carried into the phase tree, so the carrying is a
     # door that refuses by name (dirty tree, textual conflict, lockfile, undeclared
     # path) rather than a copy. It reaches `_wave` for the lockfile class,
     # `_worktrees` for the task marker and `_task_outputs` for what a declared
     # entry covers - nothing sideways.
     "integrate-task",
     # `run-test-gate` is the same shape one step earlier: a door the
     # orchestrator PROSE reaches through Bash, doing the thing prose cannot be
     # trusted to remember. It brackets a phase's gate with a working-tree
     # snapshot and reads how many checks actually ran, because a gate that
     # rewrote five files and a gate that skipped every hook were both exit 0 and
     # neither was distinguishable from a verdict.
     "run-test-gate",
     # `full-gate` is the one command of the third place: a pre-push hook's
     # whole obligation, spelled once rather than left for every hook to
     # re-derive `run-test-gate.py <m> --full --record` and its own refusal
     # for a plan with no `meta.fullGate`. An entry point for this layer's
     # usual reason - it never imports `run-test-gate` or `audit-task` (an
     # entry point may not import another entry point), it resolves both by
     # basename through `_loader.script_path` and runs them as
     # subprocesses, which is why no edge to either appears here at all. It
     # reaches `_manifest_io` for the presence check that decides
     # whether to invoke anything, `_evidence_io` for the row a red run
     # recorded - found by `stamp_moment` and `newest_row` when no evidence
     # line names it - with `named_failing_suites`, the one reading of which
     # failures a runner named, and `resolve_named`, which pins each named
     # suite to one coupled key or to none, and `_status_facts` for
     # `CLOSED_BUG`, so a miss an open bug already tracks is not filed twice.
     "full-gate",
     # `drive-phase` is the step driver: one `next` runs every step of a phase's
     # run that needs no judgement and prints the one instruction left for the
     # main loop. It sits beside `full-gate` for the same reason - every verb it
     # performs (`audit-task`, `audit-lookup`, `run-test-gate`,
     # `stamp-verification`, `commit-task-work`, `audit-lock`) is an entry point
     # it may not import, so each is resolved through `_loader.script_path`
     # and run as a subprocess, and no edge to any of them appears here. It
     # reads `_manifest_io` for the plan, `_filed_returns` for where a
     # return is filed, `_evidence_io` for the project and the evidence
     # directory, and `_status_facts` for the one readiness rule.
     "drive-phase",
     # `propose-gates` folds the evidence ledger into a plan proposal instead
     # of leaving `/audit:init`'s recon read the tree alone: a candidate gate
     # command that has run before is classified by what it actually caught,
     # and one that has not is labelled a guess from the tree rather than
     # left indistinguishable from a learned one. An entry point for the
     # usual reason - the caller is orchestrator PROSE reaching Python
     # through Bash - and it reaches `_evidence_io` for the tally and
     # nothing else, so it is read-only and takes no lock.
     "propose-gates",
     # `stamp-verification` is the same door one question later, and for the
     # failure the gate could not reach: a gate row carries the tree it ran on,
     # and a claim made in PROSE - an agent's reported counts, a "gates are
     # green" in a reply, a task marked done - carried nothing, so a claim whose
     # tree had moved was indistinguishable from one still true. It takes the
     # stamp and grades it, in three words rather than two, through `_tree_stamp`
     # so the fingerprint is the gate's own and not a second one. It reads
     # `_manifest_io` to take a task's declared files off the plan instead
     # of off a hand-typed list, which is the held model of state it is about.
     "stamp-verification",
     # `run-agent-session` runs one role - the writer or the reviewer - as a
     # headless top-level `claude -p` session and prints its cost from the
     # session's own result event, so a task's spend is a figure the session
     # reported rather than a share of the main loop's. An entry point for this
     # layer's usual reason, the caller being the drive or orchestrator prose
     # reaching Python through Bash. It reaches `_proc_group` for the session's
     # own process group and the interrupt pair, `_claude_home` for the usage
     # hint every entry point attaches, `_skill_places` for where a named skill
     # lives (the answer doctor asks too), and `_help` for `front_matter`,
     # the one frontmatter parser, to build the reviewer's `--agents` file.
     "run-agent-session",
     # `derive-phase-gate` computes a PHASE's sign-off gate from
     # `_gate_derive.derive` rather than deriving it itself: it gathers the
     # observations that pure function needs -- the version answer, the two
     # importer listings, changed paths since `baseRef`, the newest red
     # phase-scope row (`_evidence_io`) and the plan gate's own exempt
     # verdict (`_loader.load_hooks_config()`, the one door scripts/ has
     # into `hooks/_config.py`) -- and writes the result under the index lock
     # through `_panel_write`, the same lock/snapshot/rollback pair every
     # other manifest writer uses. `_proc_group` runs each listing so a
     # runaway child cannot outlive the timeout the way a bare
     # `subprocess.run` would.
     "derive-phase-gate",
     # `set-priority` is the writer behind `/audit:phase priority`: one integer on
     # the index stub, under the index lock, revalidated. A command rather than a
     # prose instruction because the rule it enforces (tier 1 is unique, and a
     # refusal must NAME the current holder) is the same rule the panel's write
     # path asks `_priority.tier_one_holder()` for - two places deciding what is
     # legal are two rules that will disagree.
     "set-priority",
     # `record-risk-confirmation` is the writer behind `/audit:phase
     # --confirm-high-risk`: the human's answer to step 4a's gate, given before the
     # run and bounded HERE to the task ids it can honestly cover. An entry point for
     # this layer's usual reason - the caller is orchestrator PROSE reaching Python
     # through Bash - and here the bounding is the load-bearing half: an answer phrased
     # as a condition rather than as a list of ids would go on answering for work that
     # did not exist when it was given, which is the rule deleted rather than answered.
     # It reaches `_manifest_io` for the loader, the phase resolver and `TERMINAL`,
     # and `_journal_io` for the row.
     "record-risk-confirmation",
     # `migrate-json-encoding` rewrites the files of ONE manifest in the escaping
     # `_manifest_io.json_document` chose, in a single all-or-nothing pass. An
     # entry point for this layer's usual reason - the caller is an operator, or
     # orchestrator prose reaching Python through Bash - and it sits beside
     # `migrate-manifest` rather than inside it because the two answer different
     # questions: that one changes a manifest's LAYOUT and this one changes
     # nothing but its bytes, so folding this into its `--to` would put two axes
     # behind one flag. It reaches `_manifest_io` for the loader and the one
     # document spelling, `_manifest_rules` for the two validations, and
     # `_panel_write` for the index lock, the project walk and the
     # snapshot/rollback pair every other manifest writer already uses.
     "migrate-json-encoding",
     # `merge-manifest` is the git merge driver and the verb that installs it. It
     # reaches `_manifest_merge` for the record merge, `_manifest_io` for
     # the one JSON spelling and the layout reading, and `_manifest_rules` to
     # revalidate what it merged - the same three edges every manifest writer has.
     "merge-manifest",
     "migrate-manifest", "audit-task", "materialize-proposal"),
)

# No allow-list. There was one, for exactly one import, and it is gone with the import;
# see the module docstring for why it is not kept "in case".


def _all_names(layers=None):
    """Every module name LAYERS assigns, flattened, in table order."""
    names = []
    for members in (layers if layers is not None else LAYERS):
        names.extend(members)
    return names


def _layer_of(name, layers=None):
    """The layer index `name` is assigned to, or None if LAYERS has no entry for it."""
    for i, members in enumerate(layers if layers is not None else LAYERS):
        if name in members:
            return i
    return None


# --- file discovery -----------------------------------------------------------
# ONE module name per file, and it is the BASENAME: `scripts/usage/core.py` is `core`,
# never `usage/core`. That is not a shortening for readability, it is the only name
# anything in this tree can reach the file by. `import core` resolves on `sys.path`,
# which carries scripts/ and not scripts/usage/; a runtime load is read through
# `_py_literal_basenames`, which drops the directory on purpose so that
# `../hooks/x.py` is not mistaken for a scripts/ sibling. A node called `usage/core`
# would therefore match no edge either walk can produce, and `LAYERS` would become a
# table of names nothing in the tree spells.
#
# The price of that choice is that a `.py` BASENAME must be unique across the whole
# recursive tree, and the price is charged here rather than assumed in a comment: two
# files claiming one name do not merely confuse the map, they COLLAPSE INTO ONE NODE -
# every edge of one is attributed to the other, and the layer rule is then judged
# against a graph that does not exist. `layer_violations()` reports a collision as a
# violation in its own words, so the day `usage/core.py` and `panel/core.py` both exist
# the build says so instead of quietly keeping whichever the walk saw last. This is the
# same shape as `r8`, which asserts the hooks/-vs-scripts/ half of the same precondition.
#
# AND `_loader.script_path()` REFUSES THE SAME TREE AT RUN TIME. That is one rule with
# two enforcement points, not two rules: this one fails the BUILD, in a checkout, where
# a CI job runs it; that one fails a RUN, in a consumer's installed plugin, where this
# lint has never executed and never will. The failure it prevents is the only silent one
# either of them can produce - the wrong module loaded under the right name - so the
# duplication is deliberate and the two messages name each other rather than drifting
# into two accounts of what the rule is.
def _module_files(directory):
    """`(modules, collisions)` for every `.py` under `directory`, RECURSIVELY.

    `modules` maps module name -> a LIST of `(relname, path)`, and the list is a list
    rather than a single entry for exactly one reason: a second file claiming the same
    name has to be visible instead of overwriting the first. `collisions` is the sorted
    list of names carrying more than one file - empty on any tree that obeys the rule
    above, and never confused with "no files found", which shows up as an empty
    `modules` instead.

    `relname` is `_output.py_files`' forward-slashed path relative to `directory`, kept
    so a violation can NAME `usage/core.py` rather than a bare `core.py` the reader then
    has to go hunting for. On today's flat tree it is exactly the basename.
    """
    modules = {}
    for rel, path in _output.lint_py_files(directory):
        modules.setdefault(os.path.basename(rel)[:-3], []).append((rel, path))
    return modules, sorted(name for name in modules if len(modules[name]) > 1)


def _named_by(modules):
    """module name -> the relname a violation message should call it by.

    The first entry wins; a name with a second entry is already reported as a collision
    by `layer_violations()`, so this does not ALSO have to invent an answer to "which of
    the two did you mean".
    """
    return dict((name, entries[0][0]) for name, entries in modules.items())


# --- runtime loads ------------------------------------------------------------
# hooks/ is deliberately NOT scanned this way. Hooks keep their own copies of the
# loader and DO reach scripts/ modules by path on purpose, degrading gracefully when
# the file is not installed; the rule this module enforces for them - no STATIC
# import of a scripts/ module - is about import-TIME coupling, and reading their
# runtime loads as violations would fail a design decision rather than a defect.
_LOADER_MODULE = "_loader"

# `_loader`'s public API is `load`, `load_script`, `load_hooks_config`,
# `script_index` and `script_path`. THREE ARE LEFT OUT ON PURPOSE rather than
# forgotten, and each for the same test: does the call, by itself, make this module
# depend on that one?
#
#   * `load_hooks_config` takes no path at all and resolves `../hooks/_config.py` by
#     construction, so it can never name a scripts/ sibling.
#   * `script_index` takes no name at all - it returns the whole map.
#   * `script_path` RESOLVES, it does not LOAD. It returns a string; nothing is
#     imported, nothing is executed, and a caller that only wants the path has no
#     dependency on the module at that path. `render-report._bench_fixture` is the
#     worked example: it spells `script_path("gen-demo-manifest.py")` and then runs
#     that file as a SUBPROCESS, precisely so the fixture build stays out of this
#     process - listing `script_path` here would invent a `render-report ->
#     gen-demo-manifest` edge out of a `sys.executable` argument. The edges that ARE
#     real remain visible either way: a `script_path(...)` sitting inside a
#     `_load(...)` wrapper call is still a `.py` literal inside that call, which is
#     what `_py_literal_basenames` reads.
_LOADER_FUNCS = ("load", "load_script")


def _loader_names(tree):
    """`(module_names, function_names)` - every local name `_loader` is reachable by.

    Both spellings the tree actually uses are covered: plain `import _loader`, and
    `import _loader as _ldr` (validate-config.py's selftest). `from _loader import
    load_script` is read as well even though nothing writes it today - an unhandled
    call shape is not a smaller graph, it is a blind spot that opens silently the
    first time somebody writes it, which is the exact failure this whole section is
    repairing.
    """
    module_names = set()
    function_names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name == _LOADER_MODULE:
                    module_names.add(alias.asname or alias.name)
        elif isinstance(node, ast.ImportFrom):
            if node.level or node.module != _LOADER_MODULE:
                continue
            for alias in node.names:
                if alias.name in _LOADER_FUNCS:
                    function_names.add(alias.asname or alias.name)
    return module_names, function_names


def _is_loader_call(call, module_names, function_names):
    """True if `call` calls one of `_loader`'s loading functions directly."""
    func = call.func
    if isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name):
        return func.value.id in module_names and func.attr in _LOADER_FUNCS
    if isinstance(func, ast.Name):
        return func.id in function_names
    return False


def _loader_wrapper_names(tree, module_names, function_names):
    """Local function names that forward a CALLER-CHOSEN target to `_loader`.

    Three files wrap the loader (`_doctor_report._load`, `audit-usage._load`,
    `_panel_state._load`) and in those the filename is spelled at the CALL SITE, not
    in the wrapper body, so the call site is where the edge is readable.

    The test is that the wrapper passes one of its OWN parameters into the loader
    call - that is what makes the caller the one choosing the target. A function that
    merely hard-codes a load (`_panel_state._cores`, `render-report._load_status_lib`
    and ~20 more accessors of that shape) is NOT a wrapper: its own body already
    carries the literal, so following its zero-argument call sites would add nothing
    and would invent a false edge the day one of them is handed an unrelated `.py`
    string. Both rules were run over the real tree and agree on it exactly; the
    narrower one is kept because only it stays true of a tree nobody has read yet.
    """
    wrappers = set()
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        params = set(a.arg for a in ast.walk(node.args) if isinstance(a, ast.arg))
        if not params:
            continue
        for sub in ast.walk(node):
            if not isinstance(sub, ast.Call):
                continue
            if not _is_loader_call(sub, module_names, function_names):
                continue
            used = set(n.id for n in ast.walk(sub) if isinstance(n, ast.Name))
            if used & params:
                wrappers.add(node.name)
                break
    return wrappers


def _sibling_module_aliases(tree, sibling_names):
    """Local name -> sibling module name, for every `import X` / `import X as Y`.

    Only what a CALL can be spelled through: `from X import thing` binds the thing,
    not the module, and is read by `_borrowed_wrapper_names` instead.
    """
    aliases = {}
    for node in ast.walk(tree):
        if not isinstance(node, ast.Import):
            continue
        for alias in node.names:
            base = alias.name.split(".")[0]
            if base in sibling_names:
                aliases[alias.asname or base] = base
    return aliases


def _borrowed_wrapper_names(tree, sibling_names, wrapper_map):
    """Local names that ARE a sibling's loader wrapper, however they were bound.

    A WRAPPER AND ITS CALL SITES DO NOT HAVE TO SHARE A FILE, and until this
    existed the moment they stopped sharing one the edges vanished. `_loader`
    is imported in the module that DEFINES the wrapper; the `.py` literal is
    spelled in the module that CALLS it; and `_loader_wrapper_names` reads one
    tree, so neither file alone carries anything the scan could see. Six
    modules sharing `_doctor_report._load` would have contributed twelve real
    runtime edges and reported none - the exact "configured, green and
    structurally blind" state this module's docstring is about.

    Two spellings, both of which the tree uses: `from X import _load`, and the
    house alias `_load = X._load` sitting with the imports. `wrapper_map` is
    module name -> that module's wrapper names, so a name only counts when the
    thing it points at really is a wrapper.
    """
    aliases = _sibling_module_aliases(tree, sibling_names)
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and not node.level:
            base = (node.module or "").split(".")[0]
            for alias in node.names:
                if alias.name in wrapper_map.get(base, ()):
                    names.add(alias.asname or alias.name)
        elif isinstance(node, ast.Assign) and len(node.targets) == 1:
            target, value = node.targets[0], node.value
            if not isinstance(target, ast.Name) or not isinstance(value, ast.Attribute):
                continue
            if not isinstance(value.value, ast.Name):
                continue
            owner = aliases.get(value.value.id)
            if owner and value.attr in wrapper_map.get(owner, ()):
                names.add(target.id)
    return names


def _loader_facts(tree, sibling_names):
    """Everything about one file's loader use that the wrapper map does not change.

    `{"module_names", "function_names", "wrappers", "aliases", "borrows"}` -
    `_loader_names`, `_loader_wrapper_names` and `_sibling_module_aliases`, plus
    `borrows`: every `(owner module, attribute, local name)` that WOULD be a
    borrowed wrapper if the owner's map held the attribute, which is the part of
    `_borrowed_wrapper_names` that reads the tree. Those answers depend on the
    file alone, while the wrapper map grows to a fixpoint and the runtime scan
    asks again for every file - so each was re-derived once a round and once more
    per file. Computed once here, and read by `_wrapper_map`,
    `_borrowed_from_facts` and `_runtime_loaded_sibling_names`.

    ONE TREE'S FACTS, NOT ONE MODULE NAME'S. Two files can share a basename (a
    collision `layer_violations()` reports), and each copy is scanned for its
    own runtime edges; a copy read through its namesake's facts would look for
    the other file's loader aliases in its own calls and lose its edges.
    """
    module_names, function_names = _loader_names(tree)
    aliases = _sibling_module_aliases(tree, sibling_names)
    borrows = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and not node.level:
            base = (node.module or "").split(".")[0]
            for alias in node.names:
                borrows.append((base, alias.name, alias.asname or alias.name))
        elif isinstance(node, ast.Assign) and len(node.targets) == 1:
            target, value = node.targets[0], node.value
            if not isinstance(target, ast.Name) or not isinstance(value, ast.Attribute):
                continue
            if not isinstance(value.value, ast.Name):
                continue
            owner = aliases.get(value.value.id)
            if owner:
                borrows.append((owner, value.attr, target.id))
    return {"module_names": module_names, "function_names": function_names,
            "wrappers": _loader_wrapper_names(tree, module_names, function_names),
            "aliases": aliases, "borrows": borrows}


def _borrowed_from_facts(facts, wrapper_map):
    """`_borrowed_wrapper_names` answered from one file's `_loader_facts`."""
    return set(local for owner, attr, local in facts["borrows"]
               if attr in wrapper_map.get(owner, ()))


def _wrapper_map(trees, facts=None):
    """module name -> the loader-wrapper names it can be called through.

    Grown to a FIXPOINT rather than in a fixed number of passes: a module that
    borrows a wrapper is itself somewhere the next module can borrow it from
    (`_load = _base._load` is a wrapper under this rule exactly as the original
    `def` is), so a two-pass version would see one hop of a chain and stop.

    `facts` is module name -> `_loader_facts` of THAT module's tree in `trees`,
    built here when not given.
    """
    sibling_names = set(trees)
    if facts is None:
        facts = dict((mod, _loader_facts(tree, sibling_names))
                     for mod, tree in trees.items())
    wrapper_map = {}
    for mod in trees:
        wrapper_map[mod] = set(facts[mod]["wrappers"])
    while True:
        grew = False
        for mod in trees:
            borrowed = _borrowed_from_facts(facts[mod], wrapper_map)
            if borrowed - wrapper_map[mod]:
                wrapper_map[mod] = wrapper_map[mod] | borrowed
                grew = True
        if not grew:
            return wrapper_map


def _py_literal_basenames(node):
    """Module basenames of every `"....py"` string literal anywhere inside `node`.

    The directory is dropped, so `os.path.join(_output.HOOKS_DIR,
    "guard-capabilities.py")` yields `guard-capabilities` - not a scripts/ sibling,
    therefore not an edge, which is how audit-doctor's two hooks/ loads stay out of
    this graph. That is also this rule's one false-positive shape: a `../hooks/x.py`
    load WOULD be recorded against scripts/x.py if both files existed. No such
    basename collision exists, and the selftest asserts that rather than assuming it.
    """
    found = []
    for sub in ast.walk(node):
        if not isinstance(sub, ast.Constant) or not isinstance(sub.value, str):
            continue
        if sub.value.endswith(".py"):
            found.append(os.path.basename(sub.value)[:-3])
    return found


def _runtime_loaded_sibling_names(tree, sibling_names, self_name, wrapper_map=None,
                                  facts=None):
    """Base module names `tree` loads at RUNTIME through `_loader`.

    An edge is counted when a `_loader` loading call - direct, under an alias,
    through one of the local wrappers `_loader_wrapper_names` recognises, or
    through a wrapper this module BORROWED from a sibling (`wrapper_map`; see
    `_borrowed_wrapper_names`) - contains a string literal ending in `.py` whose
    basename is one of `sibling_names`. A `modname="usage_ledger"` argument is not
    one (no `.py`), and a hooks/ filename is not one (no such sibling), so neither
    invents an edge.

    `wrapper_map` is None for the `tests/` boundary scan, which asks a narrower
    question (does the PRODUCT reach into tests/) and has no wrapper to follow.

    LIMITATION, deliberate and load-bearing: only a filename SPELLED AS A LITERAL
    INSIDE THE CALL counts. `_loader.load_script("render-report.py")` is read,
    because the literal is right there in the call expression;
    `path = _loader.script_path("audit-journal.py")` on one line followed by
    `_loader.load(path)` on the next is NOT, and neither is any genuinely computed
    name. A target this function cannot READ is not a target it may GUESS - widening
    the scan to "any `.py` literal in the file" would manufacture edges out of error
    messages and doc strings, and the selftest carries the fixture that goes red the
    day someone tries it. One real call site is invisible for this reason today
    (`_panel_state`'s journal loader), and that is a known gap, not a clean scan.

    `facts` is `_loader_facts(tree, sibling_names)` - of THIS tree - when the
    caller already holds it; without it the same answers are derived here.
    """
    if facts is None:
        module_names, function_names = _loader_names(tree)
        wrappers = _loader_wrapper_names(tree, module_names, function_names)
    else:
        module_names = facts["module_names"]
        function_names = facts["function_names"]
        wrappers = set(facts["wrappers"])
    aliases = {}
    if wrapper_map and facts is None:
        wrappers = wrappers | _borrowed_wrapper_names(tree, sibling_names,
                                                      wrapper_map)
        aliases = _sibling_module_aliases(tree, sibling_names)
    elif wrapper_map:
        wrappers = wrappers | _borrowed_from_facts(facts, wrapper_map)
        aliases = facts["aliases"]
    if not module_names and not function_names and not wrappers and not aliases:
        return []

    found = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        wrapped = isinstance(node.func, ast.Name) and node.func.id in wrappers
        if not wrapped and isinstance(node.func, ast.Attribute) \
                and isinstance(node.func.value, ast.Name):
            # `_base._load("x.py")` - the wrapper reached through the module it
            # lives in, rather than through a local alias of it.
            owner = aliases.get(node.func.value.id)
            wrapped = bool(owner) and node.func.attr in (wrapper_map or
                                                         {}).get(owner, ())
        if not (wrapped or _is_loader_call(node, module_names, function_names)):
            continue
        for base in _py_literal_basenames(node):
            if base in sibling_names and base != self_name:
                found.append(base)
    return found


# --- import graph -------------------------------------------------------------
def _imported_sibling_names(tree, sibling_names, self_name):
    """Base module names `tree` statically imports that are also in `sibling_names`.

    Walks the WHOLE tree (nested defs, try/except, selftest bodies included) - the same
    reach `_output.house_style_violations` uses, and for the same reason: an import fifty
    lines inside a function is still an edge the moment that function ever runs. Only
    `import X` / `from X import ...` with `level == 0` count; a dotted `import os.path`
    or a relative `from . import x` is reduced to its first component, and ignored unless
    that component is itself one of the sibling names.
    """
    found = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                base = alias.name.split(".")[0]
                if base in sibling_names and base != self_name:
                    found.append(base)
        elif isinstance(node, ast.ImportFrom):
            if node.level:  # relative import; no sibling in this tree spells one
                continue
            base = (node.module or "").split(".")[0]
            if base in sibling_names and base != self_name:
                found.append(base)
    return found


_EDGES = {}

_EDGES_KEY = "default tree"


def _scan_edges(script_dir=None):
    """`_scan_edges_once`, memoised for the DEFAULT tree only.

    WHY THERE IS A MEMO HERE AT ALL. A scan parses every `.py` under `scripts/` and
    grows the wrapper map to a fixpoint, and the lints above call it independently:
    `import_graph`, `layer_violations`, `tests_import_violations` and `render` each
    ask for the whole graph because each judges the whole graph. Profiled, one run of
    `tests/test__deps.py --selftest` entered this function 25 times and spent 47.5s
    of its 54s inside - the same answer, computed 25 times, over a tree that cannot
    change while the process runs.

    ONLY THE DEFAULT TREE IS CACHED, which is the `_loader._INDEX` precedent and the
    whole safety of it: a caller that hands over its own `script_dir` - every
    selftest with a fixture tree does - is neither served from the cache nor written
    into it, so nothing a caller passes can poison what the real tree sees.

    AND EACH CALLER GETS ITS OWN COPY. The cached value is the ANSWER, not the
    objects: `static` and `runtime` are sets and `broken` is a list, and handing the
    same three mutable objects to every caller is exactly the module state the house
    style bans - one caller's `.add()` would silently become another's input. Copying
    three small containers costs nothing next to a parse of the tree, and it keeps
    this function's contract byte-identical to the uncached one.
    """
    if script_dir is not None and script_dir != _output.SCRIPTS_DIR:
        return _scan_edges_once(script_dir)
    if _EDGES_KEY not in _EDGES:
        _EDGES[_EDGES_KEY] = _scan_edges_once(_output.SCRIPTS_DIR)
    static, runtime, broken = _EDGES[_EDGES_KEY]
    return set(static), set(runtime), list(broken)


def _scan_edges_once(script_dir=None):
    """`(static, runtime, broken)` - the two kinds of edge kept apart, in one pass.

    `static` and `runtime` are SETS of `(importer, imported)` pairs (module names, no
    `.py`); an edge that is both - a file that imports a sibling and also loads it by
    path - is in each. `broken` is a sorted list of RELNAMES (with `.py`) that would not
    parse; a relname rather than a module name because that violation is the one whose
    reader most needs to be handed the file. Recursive `.py` walk via `_module_files`,
    nothing skipped silently: a file that will not parse is reported in `broken` rather
    than dropped from the scan, the same rule `_output.entries_missing_guard` and
    `_output.house_style_violations` both follow.

    Kept apart for one reason worth the tuple: a violation that says "runtime-loads"
    instead of "imports" tells the reader which kind of line to go and find, and there
    is no `import` line to find for most of them.
    """
    script_dir = script_dir or _output.SCRIPTS_DIR
    modules, _collisions = _module_files(script_dir)
    sibling_names = set(modules)

    # PARSED ONCE, READ TWICE. The wrapper map is a whole-tree fact - which
    # module a borrowed `_load` came from is not answerable from the borrowing
    # file alone - so every file has to be parsed before any edge is judged.
    # The loader facts are taken once per PARSED FILE and handed to both readers;
    # the wrapper map reads the first file of each name, as `trees` does.
    parsed = []
    trees = {}
    facts = {}
    broken = []
    for mod in sorted(modules):
        for rel, path in modules[mod]:
            try:
                with open(path, "r", encoding="utf-8") as fh:
                    tree = ast.parse(fh.read(), filename=rel)
            except (OSError, SyntaxError):
                broken.append(rel)
                continue
            own = _loader_facts(tree, sibling_names)
            parsed.append((mod, tree, own))
            trees.setdefault(mod, tree)
            facts.setdefault(mod, own)
    wrapper_map = _wrapper_map(trees, facts)

    static = set()
    runtime = set()
    for mod, tree, own in parsed:
        for imported in _imported_sibling_names(tree, sibling_names, mod):
            static.add((mod, imported))
        for loaded in _runtime_loaded_sibling_names(tree, sibling_names, mod,
                                                     wrapper_map, own):
            runtime.add((mod, loaded))
    return static, runtime, sorted(broken)


def import_graph(script_dir=None):
    """The real dependency graph of scripts/*.py: static imports AND runtime loads.

    Returns `(edges, broken)` - `edges` a sorted list of unique `(importer, imported)`
    pairs of MODULE NAMES, `broken` a sorted list of relnames that would not parse. A
    node is a basename (`scripts/usage/core.py` is `core`; see `_module_files` for why
    it can be nothing else), which is also why two files may not share one: they would
    be a single node here, wearing each other's edges. That collision is not silently
    tolerated - `layer_violations()` names it - but this function does not itself
    return it, so a caller reading the graph alone reads it through that gate.
    The two kinds are
    unioned here on purpose: a dependency is a dependency, and `layer_violations()` /
    `_find_cycle()` must judge the whole graph, not the quarter of it spelled with an
    `import` keyword. `_scan_edges()` is the same scan with the kinds still separated,
    for callers that need to say WHICH kind an edge is.

    A hyphenated name (every entry point) is reachable both ways now: as an IMPORTER,
    because it runs as a command and can `import _loader` like anything else, and as an
    IMPORTED target, because `_loader.load_script("audit-status.py")` names one where
    `import audit-status` cannot. It is exactly those targets the old import-only walk
    could not see.
    """
    static, runtime, broken = _scan_edges(script_dir)
    return sorted(static | runtime), broken


def _find_cycle(edges):
    """One cycle, as a list of names where `path[0] == path[-1]`, or None.

    Not every cycle - one is enough to name and fix, and a table with a real cycle is
    already broken regardless of how many loops it contains. Deterministic: adjacency is
    walked in sorted order, so the same graph always names the same cycle.
    """
    adjacency = {}
    for importer, imported in edges:
        adjacency.setdefault(importer, []).append(imported)

    visited = set()
    on_stack = set()
    stack = []

    def visit(node):
        visited.add(node)
        on_stack.add(node)
        stack.append(node)
        for nxt in sorted(adjacency.get(node, ())):
            if nxt in on_stack:
                idx = stack.index(nxt)
                return stack[idx:] + [nxt]
            if nxt not in visited:
                found = visit(nxt)
                if found:
                    return found
        stack.pop()
        on_stack.discard(node)
        return None

    for node in sorted(adjacency):
        if node not in visited:
            found = visit(node)
            if found:
                return found
    return None


def _hooks_scripts_imports(hooks_dir, script_names):
    """(hookfile, importedmodule) pairs: every static hooks/**.py import of a scripts name.

    A hook's own sibling (`_config`, etc.) is not in `script_names` and is never flagged -
    only a name that is genuinely one of scripts/'s own modules counts. A hooks file
    that will not parse is reported (as a violation, by the caller) rather than skipped.

    Recursive: `hookfile` is the path relative to `hooks_dir`, so a hook one directory
    down is both SEEN and named by a path the reader can open. A hook that reaches into
    scripts/ is exactly the rule this module refuses to let rot, and a flat listing
    quietly exempted any hook somebody moved into a folder.
    """
    hits = []
    for rel, path in _output.lint_py_files(hooks_dir):
        try:
            with open(path, "r", encoding="utf-8") as fh:
                tree = ast.parse(fh.read(), filename=rel)
        except (OSError, SyntaxError):
            hits.append((rel, None))  # None: caller renders this as "does not parse"
            continue
        for imported in _imported_sibling_names(tree, script_names, None):
            hits.append((rel, imported))
    return hits


def _edge_verb(edge, static, runtime):
    """How a violation should describe `edge`: the reader has to find the line.

    "imports" sends them looking for an `import` statement, which for most of the
    edges in this tree does not exist - the dependency is a `_loader` call somewhere
    in a function body. Naming the kind is the difference between a message that
    locates the problem and one that sends the reader hunting for the wrong syntax.
    """
    if edge in static and edge in runtime:
        return "imports and runtime-loads"
    return "imports" if edge in static else "runtime-loads"


def layer_violations(script_dir=None, hooks_dir=None, layers=None):
    """(file, what) tuples: everything wrong with the real tree against LAYERS.

    Five kinds, each its own wording so a failure names what actually broke:
      - two files claiming one module name. The walk is recursive, so `usage/core.py`
        and `panel/core.py` can both exist; they would be ONE node in the graph, each
        wearing the other's edges, and every judgement below would be made about a tree
        that is not there. Reported first because everything below it assumes otherwise;
      - a file on disk with no LAYERS entry, or a LAYERS entry with no file (stale table
        entry is drift too - a name that used to exist and was deleted without updating
        the table is exactly as wrong as a new file nobody added to it);
      - an import cycle;
      - an edge where the importer's layer is not STRICTLY above the imported's (same
        layer included - a same-layer import is still not downward). Both kinds of
        edge are judged: the message opens with `imports`, `runtime-loads` or
        `imports and runtime-loads` so the wording names what is actually on the line;
      - a hooks/*.py static import of a scripts/ module name, with no exceptions - there was
        one, for one import, and both are gone; see the module docstring.
    A file that will not parse is its own violation in every one of the four passes it
    would otherwise take part in, rather than being dropped from the scan.
    """
    script_dir = script_dir or _output.SCRIPTS_DIR
    hooks_dir = hooks_dir if hooks_dir is not None else _output.HOOKS_DIR
    layers = layers if layers is not None else LAYERS
    violations = []

    modules, collisions = _module_files(script_dir)
    named = _named_by(modules)
    on_disk = set(modules)
    assigned = set(_all_names(layers))

    for name in collisions:
        violations.append((named[name],
                            "module name %r is claimed by %d files (%s) - a `.py` "
                            "basename must be unique across the whole of scripts/, "
                            "because `import` and `_loader` both resolve by basename "
                            "and two files sharing one are a single node in this graph"
                            % (name, len(modules[name]),
                               ", ".join(rel for rel, _path in modules[name]))))

    for mod in sorted(on_disk - assigned):
        violations.append((named[mod], "on disk but not assigned a layer in LAYERS"))
    for mod in sorted(assigned - on_disk):
        violations.append((mod + ".py",
                            "assigned a layer in LAYERS but no such file exists "
                            "(stale table entry)"))

    static, runtime, broken = _scan_edges(script_dir)
    edges = sorted(static | runtime)
    for rel in broken:
        violations.append((rel,
                            "file does not parse; cannot be scanned for import edges"))

    for edge in edges:
        importer, imported = edge
        li = _layer_of(importer, layers)
        lj = _layer_of(imported, layers)
        if li is None or lj is None:
            continue  # already named above as unassigned
        if not (li > lj):
            violations.append((named[importer],
                                "%s %s (layer %d) from layer %d - not strictly "
                                "downward" % (_edge_verb(edge, static, runtime),
                                              imported, lj, li)))

    cycle = _find_cycle(edges)
    if cycle:
        violations.append((named[cycle[0]], "import cycle: " + " -> ".join(cycle)))

    if os.path.isdir(hooks_dir):
        for hookfile, imported in _hooks_scripts_imports(hooks_dir, on_disk):
            if imported is None:
                violations.append((hookfile,
                                    "file does not parse; cannot be scanned for "
                                    "scripts imports"))
                continue
            violations.append((hookfile,
                                "imports scripts module %s - hooks must not depend "
                                "on scripts" % imported))

    return violations


# --- the tests/ boundary ------------------------------------------------------
def tests_import_violations(script_dir=None, hooks_dir=None, tests_dir=None,
                            lints_dir=None):
    """(file, what) for every scripts/ or hooks/ file that reaches into `tests/`
    or `tools/lints/`.

    `tools/lints/` is the same boundary for the same reason: `_deps` and `_refs`
    left `scripts/` because the installed plugin must run without them, so a shipped
    file that imports one - or loads it through `_loader` - works in this checkout and
    is an `ImportError` in every install. `lints_dir` defaults to the real directory
    only when `script_dir` is the real one, because a caller handing in a fixture
    `scripts/` is asking about the fixture.

    The rule `LAYERS` cannot express (see the module docstring): the product may not
    depend on its tests. It is not a style preference — `tests/` is where the suites
    that used to live inside each module went, and the whole value of moving them is
    that they can be deleted, skipped or shipped separately. One `from _harness import
    run` in a script takes that back, quietly, and the first person to notice is a
    consumer whose install is missing a directory.

    Both edge kinds are read, the same two `layer_violations()` reads: a static
    `import`, and a `_loader` call carrying a `tests/` filename as a literal. The
    second inherits `_runtime_loaded_sibling_names`' limitation exactly — only a
    literal spelled INSIDE the call counts — and it is why a docstring or an error
    message naming `tests/test_x.py` is not an edge. EVERY migrated file in `scripts/`
    and `hooks/` names its test file in prose — twice, in its docstring and in the
    pointer `--selftest` prints — so a looser scan would now report the whole tree
    rather than the three pilots it would have reported when this was written.

    A file that will not parse is reported here as well as by the lints that already
    say so; a scan that silently skips it is a scan claiming a clean answer about a
    file it never read.
    """
    script_dir = script_dir or _output.SCRIPTS_DIR
    hooks_dir = hooks_dir if hooks_dir is not None else _output.HOOKS_DIR
    tests_dir = tests_dir if tests_dir is not None else _output.TESTS_DIR
    if lints_dir is None and script_dir == _output.SCRIPTS_DIR:
        lints_dir = _output.LINTS_DIR

    names_by_tree = []
    for label, directory in (("tests/", tests_dir), ("tools/lints/", lints_dir)):
        if directory is None or not os.path.isdir(directory):
            continue
        found = set(os.path.basename(rel)[:-3]
                    for rel, _path in _output.lint_py_files(directory))
        if found:
            names_by_tree.append((label, found))
    if not names_by_tree:
        return []

    violations = []
    for kind, directory in (("scripts", script_dir), ("hooks", hooks_dir)):
        if not os.path.isdir(directory):
            continue
        for rel, path in _output.lint_py_files(directory):
            named = "%s/%s" % (kind, rel)
            try:
                with open(path, "r", encoding="utf-8") as fh:
                    tree = ast.parse(fh.read(), filename=rel)
            except (OSError, SyntaxError):
                violations.append((named, "file does not parse; cannot be scanned "
                                          "for tests/ imports"))
                continue
            for label, found in names_by_tree:
                for name in sorted(set(_imported_sibling_names(tree, found, None))):
                    violations.append((named, "imports %s from %s - the product may "
                                              "not depend on its own development "
                                              "code" % (name, label)))
                for name in sorted(set(_runtime_loaded_sibling_names(tree, found,
                                                                     None))):
                    violations.append((named, "runtime-loads %s from %s - the "
                                              "product may not depend on its own "
                                              "development code" % (name, label)))
    return violations


# --- which tree a hook reads the plan from --------------------------------------
# `_config` functions that read the PLAN'S TREE - the manifest, its derived
# state, its lock, its journal. A hook passing one of them the root
# `repo_root` returns reads the main checkout's plan for work done in a linked
# worktree, which is the defect `_config.tree_for` exists to end.
HOOK_TREE_READERS = ("manifest_state", "in_progress_files",
                     "in_progress_task_map", "in_progress_outputs",
                     "declaring_tasks", "active_area_tags",
                     "manifest_lock_conflict", "_load_manifest_assembled",
                     "journal_dir", "in_journal")


# Hook scopes that read the plan's tree from the PROJECT on purpose, each with
# the reason. A row here is checked both ways: it must name a scope the rule
# below actually reports (a stale row is a finding), and it must carry a reason.
HOOK_TREE_EXEMPT = (
    ("guard-bash-writes.py", "decide",
     "watches ONE tree - the project's gitRoot - because every rel in its state "
     "file and in a sibling session's is a path in that tree; a command from "
     "another tree is declined with a notice (`command_tree`), not judged"),
)


def _config_call_name(node, aliases=()):
    """`name` for a call spelled `_config.<name>(...)` - or through a name the
    file bound to `_config.<name>` - else None."""
    fn = node.func if isinstance(node, ast.Call) else None
    if isinstance(fn, ast.Attribute) and isinstance(fn.value, ast.Name) \
            and fn.value.id == "_config":
        return fn.attr
    if isinstance(fn, ast.Name):
        for alias, target in aliases:
            if fn.id == alias:
                return target
    return None


def _config_aliases(tree):
    """(name, attr) for every `name = _config.<attr>` binding and every
    `from _config import <attr> [as name]` in the file - an alias calls the same
    function, and a lint reading only the spelling at the call would pass
    `rr = _config.repo_root; rr(data)`."""
    out = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module == "_config":
            out.extend((a.asname or a.name, a.name) for a in node.names)
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Attribute) \
                and isinstance(node.value.value, ast.Name) \
                and node.value.value.id == "_config":
            out.extend((t.id, node.value.attr) for t in node.targets
                       if isinstance(t, ast.Name))
    return tuple(out)


def _tree_for_target(call):
    """"project-only" when a `tree_for` call passes `PROJECT_ONLY` as its
    target, "placed" for any other target (a path, the session, an
    expression), None when `call` is not `tree_for` at all."""
    target = call.args[1] if len(call.args) > 1 else None
    for kw in call.keywords:
        if kw.arg == "target":
            target = kw.value
    if isinstance(target, ast.Attribute) and target.attr == "PROJECT_ONLY":
        return "project-only"
    return "placed"


def _own_calls(body):
    """Every Call in `body`, not descending into a nested def or lambda - a
    nested function is judged as its own scope."""
    out, stack = [], list(body)
    while stack:
        node = stack.pop()
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda,
                             ast.ClassDef)):
            continue
        if isinstance(node, ast.Call):
            out.append(node)
        stack.extend(ast.iter_child_nodes(node))
    return out


def _hook_scopes(tree):
    """{scope name: [calls]} - every function at any depth, plus `<module>`."""
    scopes = {"<module>": _own_calls(tree.body)}
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            scopes.setdefault(node.name, [])
            scopes[node.name].extend(_own_calls(node.body))
    return scopes


def hook_tree_violations(hooks_dir=None):
    """(file, what) for every hook scope that resolves `_config.repo_root` and
    reads the plan's tree - directly, or through a function of its own file.

    WHY A LINT AND NOT A SENTENCE. `repo_root` answers where the CONFIG lives
    (CLAUDE_PROJECT_DIR wins there on purpose), and every hook but one also
    used it as the answer to "whose plan governs this work". An executor in a
    linked worktree was then judged against the main checkout's running phase
    by one hook, skipped by another, and credited to nobody by a third - each
    hook one call away from the right answer, each written before
    `_config.tree_for` existed. One helper is a convention; this is what keeps
    the next hook from reaching for `repo_root` beside a manifest read.

    WHAT IS READ: this file's SOURCE, never the hook - hooks may not be imported
    from here, and a lint that ran them would need a payload. A scope is every
    function at any depth plus the module body; it reads the plan's tree when
    it calls one of `HOOK_TREE_READERS` on `_config`, or calls a function of its
    own file that does (a fixpoint, so `decide` -> `classify` -> `in_journal`
    is seen). `_config.py` is exempt: it defines both halves.

    THE SAME DEFECT BY ANOTHER SPELLING is the second rule. `tree_for(data,
    PROJECT_ONLY)` hands back the project, so a scope that asks only that and
    reads the plan - with no `tree_for` call placing a real target anywhere it
    or its callees reach - is reading the project's plan exactly as a bare
    `repo_root` did. It is reported unless `HOOK_TREE_EXEMPT` names the scope
    with a reason, and a row there that no longer matches a finding is itself
    a finding. A name bound to `_config.<fn>` counts as the call.

    WHAT IT CANNOT SEE. A root that travels between FILES - a hook cannot
    import a hook, so there is no such path today. A scope that places a tree
    somewhere and still hands the PROJECT_ONLY answer to a reader elsewhere in
    the same scope passes: telling the two dict values apart would need
    dataflow through assignments, which this lint does not do.
    """
    hooks_dir = hooks_dir if hooks_dir is not None else _output.HOOKS_DIR
    violations = []
    if not os.path.isdir(hooks_dir):
        return violations
    exempt = dict(((f, sc), why) for f, sc, why in HOOK_TREE_EXEMPT)
    visited = set()
    for rel, path in _output.lint_py_files(hooks_dir):
        if os.path.basename(rel) == "_config.py":
            continue
        visited.add(os.path.basename(rel))
        try:
            with open(path, "r", encoding="utf-8") as fh:
                tree = ast.parse(fh.read(), filename=rel)
        except (OSError, SyntaxError):
            violations.append((rel, "file does not parse; cannot be scanned for "
                                    "the tree its plan reads come from"))
            continue
        scopes = _hook_scopes(tree)
        aliases = _config_aliases(tree)
        reads, places = {}, set()
        for name, calls in scopes.items():
            direct = [_config_call_name(c, aliases) for c in calls
                      if _config_call_name(c, aliases) in HOOK_TREE_READERS]
            if direct:
                reads[name] = "_config." + direct[0]
            if any(_config_call_name(c, aliases) == "tree_for"
                   and _tree_for_target(c) == "placed" for c in calls):
                places.add(name)
        changed = True
        while changed:
            changed = False
            for name, calls in scopes.items():
                for call in calls:
                    callee = (call.func.id if isinstance(call.func, ast.Name)
                              else None)
                    if callee not in scopes or callee == name:
                        continue
                    if callee in reads and name not in reads:
                        reads[name] = "%s -> %s" % (callee, reads[callee])
                        changed = True
                    if callee in places and name not in places:
                        places.add(name)
                        changed = True
        for name in sorted(scopes):
            calls = scopes[name]
            uses_root = any(_config_call_name(c, aliases) == "repo_root"
                            for c in calls)
            project_only = any(_config_call_name(c, aliases) == "tree_for"
                               and _tree_for_target(c) == "project-only"
                               for c in calls)
            if uses_root and name in reads:
                violations.append((rel, "%s resolves `_config.repo_root` and reads "
                                        "the plan's tree through %s - ask "
                                        "`_config.tree_for` which tree the work "
                                        "is in" % (name, reads[name])))
            elif project_only and name in reads and name not in places:
                key = (os.path.basename(rel), name)
                if exempt.pop(key, "").strip():
                    continue
                violations.append((rel, "%s asks `tree_for` only for "
                                        "PROJECT_ONLY and reads the plan's tree "
                                        "through %s, with no tree placed anywhere "
                                        "it reaches - the project's plan by "
                                        "another spelling; place the target, or "
                                        "declare the scope in HOOK_TREE_EXEMPT "
                                        "with its reason" % (name, reads[name])))
    for (fname, scope), _why in sorted(exempt.items()):
        if fname in visited:
            violations.append((fname, "HOOK_TREE_EXEMPT names %s, which the rule "
                                      "no longer reports - a stale exemption "
                                      "excuses whatever lands there next"
                                      % (scope,)))
        else:
            violations.append((fname, "HOOK_TREE_EXEMPT names %s in %s, a hook "
                                      "file that does not exist - a row for a "
                                      "renamed file excuses its successor by "
                                      "accident" % (scope, fname)))
    return violations


# --- one door between git's path base and the plan's ---------------------------
# The two functions `_config` defines for turning git's spelling of a path into
# the plan's and back. A function that calls either - or calls a function of its
# own file that does - has passed its paths through the door.
GIT_PATH_PAIR = frozenset(("git_to_plan", "plan_to_git"))
# Words that make a git argv print paths. Sets, never a list or tuple literal:
# this module is inside the walk it describes, and a tuple holding a listing verb
# would be a finding in the lint's own table.
_GIT_PATH_VERBS = frozenset(("diff", "show", "log"))
_GIT_NAME_FLAGS = frozenset(("--name-only", "--name-status"))

# Functions whose git paths never meet a plan entry, each with the reason. Keyed
# (basename, function); a row is checked both ways - its reason must not be
# blank, and it must name a function that still makes a listing call.
_RECORD_PATHS = ("record paths - the manifest, its shards, the journal and the "
                 "evidence - made relative to the git root and compared with "
                 "git's listing in that one spelling")
_SCOPED_COMMIT = ("the commit machinery stages, snapshots and restores by "
                  "checkout-relative paths; the callers holding plan entries "
                  "build those paths through plan_to_git before handing them in")
_SAME_CHECKOUT = ("paths a tree lists are read back as bytes from that same "
                  "checkout's top or compared with integration records written "
                  "in its spelling; the one comparison with a plan entry, "
                  "undeclared_paths, asks _config.declared_git_rels, which "
                  "spells both halves of declared - the files entries and the "
                  "changed paths an outputs pattern covers - from the "
                  "checkout's top")
_DOCTOR = ("a doctor check names repository files in its finding; nothing it "
           "lists is compared with a plan entry")
GIT_PATH_BASE_EXEMPT = (
    ("_git_paths.py", "<module>",
     "`LISTING_WORDS` is the word set the listing lint reads, not a git call; "
     "the module runs no git and its readers return git's own spelling"),
    ("audit-lookup.py", "_numstat",
     "the generated-file split's own listings: git spells the paths from the "
     "checkout's top and so did the pathspecs `_git_specs` built them from; "
     "they are compared only with each other, and `_generated_in` is what "
     "spells each one for the plan"),
    ("audit-lookup.py", "_attribute_marked",
     "asks git which of the split's own checkout-spelled paths carry a "
     "generated or -diff attribute; the answer is a subset of the question"),
    ("audit-lookup.py", "_diff_sizes",
     "measures the plain diff of the split's own checkout-spelled paths, read "
     "back by the same spelling from the diff's file headers"),
    ("_reuse.py", "candidates",
     "lists the tracked .py files from the root its caller passes, with no "
     "--full-name, so git prints them relative to that cwd - the same base as "
     "the git grep output _impact reads there and as the declared entries the "
     "caller hands in; they are compared only with those entries and with "
     "each other, and no path is ever turned into a plan entry"),
    ("run-agent-session.py", "work_listing",
     "lists the working state of the reviewed tree from its checkout's top, "
     "where `ls-files` runs, so each path is spelled from the top it is "
     "joined to for the copy into the reviewer's sandbox; no path is compared "
     "with a plan entry or turned into one"),
    ("_output_lints.py", "tracked_files",
     "this repository's own lint over its own tree: a repository-relative "
     "listing compared with repository-relative paths, no plan entry"),
    ("_worktrees.py", "dirtiness",
     "whether a worktree holds dirt before it is removed: the lines are counted "
     "and quoted back, never compared with a plan entry"),
    ("_worktrees.py", "_tree_paths",
     "the tree mover's listings: a task tree's changed paths, the paths that "
     "moved between two commits and the paths differing from one are compared "
     "only with each other, read back as bytes and checked out from that same "
     "tree's top; the record test the mover is handed takes git-root paths "
     "(drive-phase passes _invariants.record_rels), never a plan entry"),
    ("close-phase.py", "_link_texts",
     "the symbolic-link entries of one scratch work tree, asked by the paths "
     "that same tree was checked out with"),
    ("merge-manifest.py", "_put_back",
     "one plan file resolve is about to write, made relative to the git "
     "toplevel through its realpath and asked of git run at that toplevel; the "
     "listing's stage and blob decide which command a refusal names for that "
     "same path, and no path git prints is compared with a plan entry"),
    ("close-phase.py", "_tip_paths",
     "lists a checkout-relative pathspec its callers built - _write_tip through "
     "plan_to_git, tip_texts from an absolute record directory - and hands "
     "git's spelling back to them"),
    ("drive-phase.py", "head_test_texts",
     "asked only by proof_cut, with the checkout's top as root and names "
     "already in the checkout's spelling (the task's entries prefixed by "
     "project_offset through checkout_task, then expanded by red_split); the "
     "listing is --full-name, git's own base, and is compared only with those "
     "same names and read back through HEAD:<name> at that top - no plan "
     "entry is ever compared with a path git prints"),
    ("close-phase.py", "pending_beyond_stamp", _RECORD_PATHS),
    ("close-phase.py", "earlier_stamps", _RECORD_PATHS),
    ("close-phase.py", "verdict_commit", _RECORD_PATHS),
    ("integrate-task.py", "_untracked", _SAME_CHECKOUT),
    ("integrate-task.py", "changed_since", _SAME_CHECKOUT),
    ("integrate-task.py", "dirty_paths", _SAME_CHECKOUT),
    ("integrate-task.py", "refresh_records", _RECORD_PATHS),
    ("integrate-task.py", "reproduced", _SAME_CHECKOUT),
    ("integrate-task.py", "task_changes", _SAME_CHECKOUT),
    ("manage-worktrees.py", "_included_files",
     "a worktree's own file list, used inside that worktree"),
    ("_invariants.py", "_committed_run_ids", _RECORD_PATHS),
    ("_invariants.py", "audit_state_scope", _RECORD_PATHS),
    ("_invariants.py", "index_scope", _RECORD_PATHS),
    ("_journal_io.py", "_git_anchor_finding", _RECORD_PATHS),
    ("_journal_io.py", "_git_status_sets", _RECORD_PATHS),
    ("_journal_io.py", "tracked_but_gone", _RECORD_PATHS),
    ("_scoped_commit.py", "classify", _SCOPED_COMMIT),
    ("_scoped_commit.py", "commit_from_index", _SCOPED_COMMIT),
    ("_scoped_commit.py", "foreign_staged", _SCOPED_COMMIT),
    ("_scoped_commit.py", "in_head", _SCOPED_COMMIT),
    ("_scoped_commit.py", "restore", _SCOPED_COMMIT),
    ("_scoped_commit.py", "snapshot", _SCOPED_COMMIT),
    ("_scoped_commit.py", "stage", _SCOPED_COMMIT),
    ("_scoped_commit.py", "stage_and_commit", _SCOPED_COMMIT),
    ("_scoped_commit.py", "stage_blobs", _SCOPED_COMMIT),
    ("_scoped_commit.py", "status_paths", _SCOPED_COMMIT),
    ("_config.py", "file_differs_from_head",
     "asks git about one pathspec the plan gate hands it, relative to the "
     "tree git runs in, and reads only whether git listed anything - no path "
     "git prints is read, so none is compared with a plan entry"),
    ("_config.py", "tree_changed_paths",
     "the hook-side reading of status_paths' listing, kept in _config so the "
     "hook path loads nothing from scripts/; its only reader, "
     "declared_git_rels, hands it to output_git_rels, which passes every path "
     "through git_to_plan before an outputs pattern reads it - and gb7 in "
     "tests/test__deps.py holds that caller set, so a second reader is "
     "reported rather than excused here"),
    ("audit-journal.py", "cmd_archive",
     "journal files named inside their own directory, which git runs in"),
    ("commit-task-work.py", "_changed_shards", _RECORD_PATHS),
    ("drive-phase.py", "carry_commit", _SAME_CHECKOUT),
    ("drive-phase.py", "head_move",
     "the paths git log names from the checkout's top are compared with "
     "_config.declared_git_rels, which spells the task's files entries from "
     "that same top through plan_to_git and returns the listed paths its "
     "outputs patterns cover in that listing's own spelling; no plan entry "
     "is compared in another spelling"),
    ("audit-lookup.py", "documented_rows",
     "git ls-files runs at the checkout's top and its paths are compared only "
     "with the declared entries _dependant_scope already spelled from that "
     "same top through plan_to_git - to tell a directory from a file and a "
     "basename one tracked file holds from one several share"),
    ("audit-task.py", "_commit_touches",
     "the closing commit's paths, which git diff-tree names from the "
     "checkout's top, are handed whole to _config.declared_git_rels as its "
     "changed listing, the spelling that function reads; it spells the "
     "task's files entries from that same top through plan_to_git, so no "
     "plan entry is compared in another spelling"),
    ("drive-phase.py", "_seed_from_index",
     "copies one tree's index entries into a scratch index of that same tree; "
     "the paths pass from git to git unread"),
    ("drive-phase.py", "tree_changed",
     "the paths git status lists in one tree, compared in Python with that "
     "tree's own index flags, with record_rels' git-root paths and, through "
     "_literal_matches, with that tree's own whole-tree listings against its "
     "scratch index; never handed back to git as an argument; no plan entry "
     "is read"),
    ("drive-phase.py", "_unheld",
     "lists one tree's whole changes against a scratch index of that tree and "
     "narrows them in Python, by _literal_matches, to the paths that tree's own "
     "status listed or its own index flagged, then quotes them back in "
     "carry_commit's refusal; no plan entry is read"),
    ("drive-phase.py", "_index_flags",
     "the flagged entries of one tree's own index, handed back to git in that "
     "tree's scratch index and joined to that tree's top to ask whether the "
     "file stands; no plan entry is read"),
    ("drive-phase.py", "tree_undescribed",
     "one tree's index entries, its HEAD's and its work commit's, each listed "
     "from that tree's top and compared only with each other and with "
     "record_rels' git-root paths, then quoted back in the redo's refusal; no "
     "plan entry is read"),
    ("drive-phase.py", "redo_held",
     "the unmerged paths of one tree's index, compared with that repository's "
     "own listing of a pinned work commit; no plan entry is read"),
    ("drive-phase.py", "_changed_between",
     "the redo's listings of what changed between two commits of one "
     "repository, each of the whole diff: compared with each other and with "
     "record_rels' git-root paths, and narrowed to a caller's paths in Python "
     "by _literal_matches rather than handed back to git as pathspecs; no plan "
     "entry is read"),
    ("drive-phase.py", "recut_conflicts",
     "the unmerged paths a scratch-index three-way apply leaves, listed from "
     "the git root it ran at and quoted back in the redo's refusal; no plan "
     "entry is read"),
    ("drive-phase.py", "restore_carry", _SAME_CHECKOUT),
    ("drive-phase.py", "tree_holds_only_integrated", _SAME_CHECKOUT),
    ("stamp-verification.py", "_at_head",
     "reads HEAD's tree by checkout-relative paths into a throwaway checkout "
     "of the same layout"),
    ("stamp-verification.py", "_npmrc_state",
     "reads HEAD's tree by checkout-relative paths into a throwaway checkout "
     "of the same layout"),
    ("stamp-verification.py", "dependency_plan",
     "reads HEAD's tree by checkout-relative paths into a throwaway checkout "
     "of the same layout"),
    ("stamp-verification.py", "head_tree",
     "reads HEAD's tree by checkout-relative paths into a throwaway checkout "
     "of the same layout"),
    ("_filed_returns.py", "ref_phase_returns", _RECORD_PATHS),
    ("_merge_install.py", "replay_merges",
     "a merge's files replayed by checkout-relative path into the same "
     "repository"),
    ("_doctor_completions.py", "check_completions", _DOCTOR),
    ("_doctor_hygiene.py", "check_local_artifacts", _DOCTOR),
    ("_doctor_setup.py", "check_worktree_env", _DOCTOR),
    ("_doctor_setup.py", "plugin_integrity", _DOCTOR),
    ("_doctor_trail.py", "tracked_among", _DOCTOR),
    ("_live_copy.py", "_readiness_moved", _RECORD_PATHS),
    ("guard-bash-writes.py", "slot_write_magnitude",
     "measures one file by the pathspec its caller built through plan_to_git, "
     "run from the same checkout top"),
)


def _argv_words(node):
    """The words of one argv-shaped expression, in order: a call's positional
    arguments or a list/tuple's elements, read through `+` concatenation and `*`
    unpacking. A string literal is its text; anything else - a name, a starred
    name, a call, an f-string - is `None`, a word the lint cannot read, kept in
    its place so a reader can tell `log rev --` from `log -- path`."""
    if isinstance(node, ast.Call):
        parts = list(node.args)
    elif isinstance(node, (ast.List, ast.Tuple)):
        parts = list(node.elts)
    else:
        return []
    out = []
    while parts:
        part = parts.pop(0)
        if isinstance(part, ast.Starred):
            parts.insert(0, part.value)
        elif isinstance(part, ast.BinOp) and isinstance(part.op, ast.Add):
            parts[0:0] = [part.left, part.right]
        elif isinstance(part, (ast.List, ast.Tuple)):
            parts[0:0] = list(part.elts)
        elif isinstance(part, ast.Constant) and isinstance(part.value, str):
            out.append(part.value)
        else:
            out.append(None)
    return out


def _git_listing_form(words):
    """The path-listing form an argv's words spell, or None.

    A `--` lists paths only when a word follows it: with nothing after it, it
    closes the revision list so a revision is never read as a pathspec, and git
    is handed no path to spell from anywhere. Any word after it counts - one the
    lint cannot read (`None`) included - since a name or a starred list may hold
    a path, and an unreadable word must not be what excuses a listing."""
    if "status" in words and any(w.startswith("--porcelain") for w in words
                                 if w is not None):
        return "status --porcelain"
    if "diff-tree" in words:
        return "diff-tree"
    if "ls-files" in words:
        return "ls-files"
    if "ls-tree" in words and "--name-only" in words:
        return "ls-tree --name-only"
    verbs = [i for i, w in enumerate(words) if w in _GIT_PATH_VERBS]
    if not verbs:
        return None
    named = [w for w in words if w in _GIT_NAME_FLAGS]
    if named:
        return "%s %s" % (words[verbs[0]], named[0])
    tail = words[verbs[0] + 1:]
    if "--" in tail and tail.index("--") < len(tail) - 1:
        return "%s -- <pathspec>" % (words[verbs[0]],)
    return None


def _call_name(call):
    fn = call.func
    if isinstance(fn, ast.Name):
        return fn.id
    if isinstance(fn, ast.Attribute):
        return fn.attr
    return None


def _function_scopes(tree):
    """{name: node} for every function at any depth, plus `<module>` - the
    innermost def owns a node, as `_own_calls` reads it."""
    scopes = {"<module>": tree}
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            scopes.setdefault(node.name, node)
    return scopes


def _own_nodes(scope):
    """Every node under `scope`, not descending into a nested def or lambda."""
    out, stack = [], list(ast.iter_child_nodes(scope))
    while stack:
        node = stack.pop()
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda,
                             ast.ClassDef)):
            continue
        out.append(node)
        stack.extend(ast.iter_child_nodes(node))
    return out


def _git_path_scan(tree):
    """({function: listing form}, {functions that reach the pair}) for one file.
    A function reaches the pair by calling it or by calling a function of this
    file that does (a fixpoint); a nested def or lambda is its own scope, and a
    function credits the pair called anywhere inside it, nested defs included,
    since a closure rebasing the outer listing's output is the outer's door."""
    scopes = _function_scopes(tree)
    listing, reach, calls = {}, set(), {}
    for name, scope in scopes.items():
        own = _own_nodes(scope)
        for node in own:
            if isinstance(node, (ast.Call, ast.List, ast.Tuple)):
                form = _git_listing_form(_argv_words(node))
                if form and name not in listing:
                    listing[name] = form
        inner = own if name == "<module>" else list(ast.walk(scope))
        names = set(_call_name(n) for n in inner if isinstance(n, ast.Call))
        calls[name] = names
        if names & GIT_PATH_PAIR:
            reach.add(name)
    changed = True
    while changed:
        changed = False
        for name, names in calls.items():
            if name not in reach and any(c in reach for c in names
                                         if c in scopes and c != name):
                reach.add(name)
                changed = True
    return listing, reach


def git_path_base_violations(script_dir=None, hooks_dir=None, exempt=None):
    """(file, what) for every git path-listing call whose function does not pass
    its paths through `_config.git_to_plan` / `_config.plan_to_git`.

    WHY A LINT AND NOT A SENTENCE. Git spells a path from the checkout's top in
    `status --porcelain`, `diff`/`show`/`log --name-only|--name-status` and
    `diff-tree`, from its cwd in `ls-files` and `ls-tree`, and reads a pathspec
    from its cwd; a task's `files` are spelled from the project. Sites comparing
    the two did their own arithmetic, right for one topology each, and were
    patched one at a time, round after round, while the next site waited.
    One door is a convention; this is what names the function that skips it.

    WHAT IS READ. Every `.py` under `scripts/` and `hooks/`, by the shared walk.
    A listing call is any call or list/tuple literal whose string words spell one
    of the forms `_git_listing_form` knows: `status --porcelain*`, a `diff`,
    `show` or `log` with `--name-only`/`--name-status` or a `--` after the verb
    with any word after it - a bare trailing `--` names no path - `diff-tree`, `ls-files`, or `ls-tree --name-only`. Its function is
    named `<basename>:<function>` unless the function reaches the pair (directly,
    or through a function of its own file) or `GIT_PATH_BASE_EXEMPT` - `exempt`
    in a fixture - holds a row for it with a reason. `_config.py` defines the
    pair and is read like any other file.

    THE TABLE IS CHECKED BOTH WAYS. A blank reason excuses nothing and is a
    finding; a row naming a file the walk did not read, a function that no
    longer exists, or one that no longer makes a listing call is stale, because
    a stale row excuses whatever lands under that name next.

    WHAT IT CANNOT SEE. An argv assembled from variables holding the verb and the
    flag as separate statements (`argv.append("--name-only")`) carries no literal
    sequence and passes; so does a listing whose output is rebased by a function
    in ANOTHER file - a door across modules is not read, and a cross-file
    fixpoint would need the import graph's names resolved to functions. A
    function that calls the pair on one listing and not on a second passes: the
    unit is the function, not the value.
    """
    script_dir = script_dir if script_dir is not None else _output.SCRIPTS_DIR
    hooks_dir = hooks_dir if hooks_dir is not None else _output.HOOKS_DIR
    rows = GIT_PATH_BASE_EXEMPT if exempt is None else exempt
    table = dict(((f, fn), why) for f, fn, why in rows)
    violations, seen = [], {}
    for label, directory in _source_roots(script_dir, hooks_dir):
        if not os.path.isdir(directory):
            continue
        for rel, path in _output.lint_py_files(directory):
            shown = "%s/%s" % (label, rel.replace(os.sep, "/"))
            base = os.path.basename(rel)
            try:
                with open(path, "r", encoding="utf-8") as fh:
                    tree = ast.parse(fh.read(), filename=rel)
            except (OSError, SyntaxError):
                violations.append((shown, "%s:<module> does not parse; its git "
                                          "listing calls cannot be read" % base))
                continue
            listing, reach = _git_path_scan(tree)
            seen[base] = (shown, listing)
            for name in sorted(listing):
                if name in reach:
                    continue
                why = table.get((base, name))
                if why is not None and why.strip():
                    continue
                violations.append((shown, "%s:%s runs `git %s` and never passes "
                                          "its paths through _config.git_to_plan "
                                          "or plan_to_git - route them through "
                                          "the pair, or give the function a row "
                                          "in GIT_PATH_BASE_EXEMPT with its "
                                          "reason" % (base, name, listing[name])))
    for (base, name), why in sorted(table.items()):
        shown, listing = seen.get(base, (base, {}))
        site = "%s:%s" % (base, name)
        if not why.strip():
            violations.append((shown, "%s GIT_PATH_BASE_EXEMPT row carries no "
                                      "reason, so it excuses nothing" % site))
        elif base not in seen:
            violations.append((shown, "%s GIT_PATH_BASE_EXEMPT row is stale: the "
                                      "walk read no file of that name" % site))
        elif name not in listing:
            violations.append((shown, "%s GIT_PATH_BASE_EXEMPT row is stale: no "
                                      "such function makes a listing call any "
                                      "more" % site))
    return violations


# --- one JSON encoding ----------------------------------------------------------
# The writer, by every name it is reached through. `_manifest_io` defines
# `atomic_write_json`; `_manifest_io`, `_panel_write` and `panel-server` each bind a
# private alias to it, and every command reaches one of those. Matching the CALLED
# NAME rather than the module it hangs off is what makes `_mio.atomic_write_json`,
# `_panel_write._atomic_write_json` and a bare `atomic_write_json` one subject.
JSON_WRITER_NAMES = ("atomic_write_json", "_atomic_write_json")
# The function that spells the escaping, and the only one allowed to.
JSON_CHOOSING_NAME = "json_document"
_JSON_ENCODING_KW = "ensure_ascii"
_JSON_DUMP_NAMES = ("dump", "dumps")


def _called_name(node):
    """The bare name a Call names, whatever it is reached through."""
    func = node.func
    if isinstance(func, ast.Attribute):
        return func.attr
    if isinstance(func, ast.Name):
        return func.id
    return None


def _takes_parameter(fn, name):
    """Does this FunctionDef accept `name` — positionally, by keyword, or by
    swallowing it into `**kwargs`? The last arm is the one a signature check
    alone would miss: `def atomic_write_json(path, obj, **kw)` reads clean and
    goes on serving the old spelling."""
    args = fn.args
    declared = list(getattr(args, "posonlyargs", [])) + list(args.args) \
        + list(args.kwonlyargs)
    if any(a.arg == name for a in declared):
        return True
    return args.kwarg is not None


def _encoding_keyword(call):
    """The `ensure_ascii` keyword node on a Call, or None."""
    for kw in call.keywords:
        if kw.arg == _JSON_ENCODING_KW:
            return kw
    return None


def json_encoding_violations(script_dir=None, hooks_dir=None):
    """(file, what) for every place the plugin's JSON-on-disk escaping is decided
    somewhere other than at the one site that owns it.

    WHY A LINT AND NOT A SENTENCE. The plugin wrote manifests two ways for
    releases — the writer took the escaping as an argument, so `save_sharded` and
    the panel's wrapper produced different bytes for the same document. A title
    carrying a dash was re-spelled whenever the two families alternated, which
    turns a two-line shard merge into a whole-file conflict on exactly the
    parallel phases sharding exists to make possible. A choice made once and
    written down stays made only while nobody copies the old spelling out of a
    neighbour, and copying out of a neighbour is how the second family arrived.

    FOUR THINGS, each naming its own violation:

      * THE CHOICE IS SPELLED, AND IN ONE PLACE. `json_document` — the function
        that returns the exact text a JSON document written by this plugin has —
        must carry an explicit `ensure_ascii` keyword on its `json.dumps`. Delete
        it and nothing fails: `json` silently supplies the escaped-ASCII default,
        which is the family this moved off, and no reader of the diff would see a
        decision being taken.
      * THE WRITER GOES THROUGH IT. `atomic_write_json` must not call
        `json.dump`/`json.dumps` itself; a second call there is a second spelling
        in the same module as the first.
      * THE CHOICE IS NOT A PARAMETER. `atomic_write_json` must not accept
        `ensure_ascii` — including through `**kwargs`, which a signature read by
        eye would pass.
      * NO CALLER RE-OPENS IT. No call of the writer, by any of its names, may
        pass `ensure_ascii`.

    WHAT IT CANNOT SEE, and the measurement behind the refusal to widen. A
    manifest written by a `json.dump` that never reaches this writer is outside
    the rule. The obvious widening — read every `json.dump`/`json.dumps` carrying
    an escaping — was measured over this tree and convicts the journal's canonical
    row and the hook that appends to it, which are sha256 INPUTS chaining one row
    to the next rather than documents anybody diffs. Neither writes a manifest, so
    a lint that reported them would be reporting honest code, and a lint that
    reports honest code is one people route around. It would also still miss the
    panel's page builder, which chooses its escaping through a dict spread rather
    than a keyword — wider AND blinder in one step. The narrower rule is held
    instead by routing every manifest write through the one writer; `je5` is the
    case that goes red if somebody widens this.

    SCOPED TO `scripts/` + `hooks/` — the product. A test may hand the writer a
    bad argument on purpose (one does, to prove the refusal is real), and that is
    a case rather than a defect.

    A tree in which nothing defines the choosing function is reported as BLIND,
    not clean: a rule about one function has nothing to say when that function is
    gone, and an empty list would say the opposite.
    """
    script_dir = script_dir or _output.SCRIPTS_DIR
    hooks_dir = hooks_dir if hooks_dir is not None else _output.HOOKS_DIR

    violations = []
    defined = 0
    for kind, directory in _source_roots(script_dir, hooks_dir):
        if not os.path.isdir(directory):
            continue
        for rel, path in _output.lint_py_files(directory):
            named = "%s/%s" % (kind, rel)
            try:
                with open(path, "r", encoding="utf-8") as fh:
                    tree = ast.parse(fh.read(), filename=rel)
            except (OSError, SyntaxError):
                violations.append((named, "file does not parse; cannot be scanned "
                                          "for JSON encoding decisions"))
                continue
            for node in ast.walk(tree):
                if isinstance(node, ast.FunctionDef) \
                        and node.name == JSON_CHOOSING_NAME:
                    defined += 1
                    spelled = [c for c in ast.walk(node)
                               if isinstance(c, ast.Call)
                               and _called_name(c) in _JSON_DUMP_NAMES
                               and _encoding_keyword(c) is not None]
                    if not spelled:
                        violations.append(
                            (named, "line %d: %s does not spell %s - json's own "
                                    "default would decide it, which is the "
                                    "escaped-ASCII family this plugin moved off, "
                                    "and nothing would say so"
                             % (node.lineno, JSON_CHOOSING_NAME,
                                _JSON_ENCODING_KW)))
                if isinstance(node, ast.FunctionDef) \
                        and node.name == "atomic_write_json":
                    if _takes_parameter(node, _JSON_ENCODING_KW):
                        violations.append(
                            (named, "line %d: atomic_write_json takes %s - the "
                                    "escaping is %s's, not the caller's, and a "
                                    "parameter is how two byte shapes for one "
                                    "document come back"
                             % (node.lineno, _JSON_ENCODING_KW,
                                JSON_CHOOSING_NAME)))
                    own = [c for c in ast.walk(node)
                           if isinstance(c, ast.Call)
                           and _called_name(c) in _JSON_DUMP_NAMES]
                    if own:
                        violations.append(
                            (named, "line %d: atomic_write_json serialises on its "
                                    "own instead of through %s - that is a second "
                                    "spelling of the escaping, in the same module "
                                    "as the first"
                             % (node.lineno, JSON_CHOOSING_NAME)))
                if not isinstance(node, ast.Call):
                    continue
                if _called_name(node) not in JSON_WRITER_NAMES:
                    continue
                if _encoding_keyword(node) is not None:
                    violations.append(
                        (named, "line %d: passes %s to the plugin's one JSON "
                                "writer - the encoding is chosen in "
                                "_manifest_io.atomic_write_json and nowhere else"
                         % (node.lineno, _JSON_ENCODING_KW)))
    if not defined:
        violations.append(("<tree>", "nothing under the scanned directories "
                                     "defines %s - this rule is blind, not clean"
                           % (JSON_CHOOSING_NAME,)))
    return violations


# --- one way to replace a state file --------------------------------------------
# The calls that move a finished file onto a name another process reads.
_STATE_WRITE_CALLS = ("replace", "rename")

# Every site under scripts/ + hooks/ allowed to call one of them, as
# (file, function, reason). The file is spelled the way a violation names it and
# the function is the innermost `def` holding the call. A row is a statement about
# code that EXISTS: one naming a function that no longer replaces anything is
# reported, so the table cannot carry permission for a site nobody wrote.
STATE_WRITERS = (
    ("scripts/manifest/_manifest_io.py", "atomic_write_text",
     "the sanctioned text writer itself: a temp name of its own from mkstemp, in "
     "the target's directory, replaced into place and removed on any failure. "
     "atomic_write_json writes through it, so JSON has no second implementation."),
    ("hooks/_config.py", "atomic_write_text",
     "the same writer on the hooks/ side of the layer rule. hooks/ may import "
     "nothing from scripts/, so the pattern is stated a second time here rather "
     "than shared; both take a temp name of their own."),
    ("scripts/git/_worktrees.py", "_write_aside",
     "a task tree's marker and its git index put back after an undone move are "
     "written as BYTES (the index is binary), and _manifest_io's writer is a "
     "layer-mate this module cannot import. Its temp name is mkstemp's own, in "
     "the target's directory, removed on any failure."),
    ("scripts/git/_worktrees.py", "_drop_copy",
     "a rename takes a task tree's copy directory out of its own name before it "
     "is removed, so a process killed mid-removal leaves no half copy for the "
     "next move to read. That is an atomic take of a name, not a file written, "
     "and no writer could express it."),
    ("scripts/panel/_panel_write.py", "restore",
     "the panel's rollback puts snapshotted BYTES back, including files that are "
     "not text; a text writer would re-encode them. Its temp name is mkstemp's "
     "own, so it shares nothing with a concurrent writer."),
    ("scripts/governance/_locks.py", "_write_lock",
     "the lock primitive: it writes the record every other writer serialises "
     "on, so it cannot depend on a writer above it in the layers. Its temp name "
     "is mkstemp's own."),
    ("scripts/governance/_journal_io.py", "_clear_stale_breaker",
     "the journal-lock primitive: a rename CLAIMS a stale breaker so exactly one "
     "waiter judges it. That is an atomic take of a name, not a file written, "
     "and no writer could express it."),
    ("scripts/governance/_journal_io.py", "write_merged",
     "the journal merge replaces the file an append writes THROUGH (the resolved "
     "link target) inside the journal lock, through a temp name of its own from "
     "mkstemp; _manifest_io's writer is a layer-mate it cannot import, and the "
     "merge carries the destination's mode over, which that writer does not."),
    ("scripts/manifest/merge-manifest.py", "_write",
     "the merge driver writes the file git hands it and reads back on exit, and "
     "takes a newline argument so .gitattributes and the shim are written byte "
     "for byte - which the platform-text writer does not offer. Its temp name is "
     "mkstemp's own."),
    ("scripts/manifest/migrate-manifest.py", "_retire_shard_dir",
     "moves a whole shard DIRECTORY aside in one rename so a migration can never "
     "leave half a shard set; no file is written, and a file writer cannot move "
     "a directory."),
    ("scripts/governance/audit-journal.py", "cmd_archive",
     "archive moves an untracked month file into archive/ unchanged, because the "
     "hash chain survives only untouched bytes; a move is the operation, and "
     "rewriting the file through a writer would be the defect."),
    ("scripts/governance/_invariants.py", "clone_id",
     "publishes the clone token whole: a link for the first writer and a "
     "replace only for an empty or truncated file; the link half is "
     "what lets two first writers race without either losing."),
    ("scripts/panel/panel-server.py", "_write_pidfile",
     "the pidfile carries a live session token, so its temp is created O_EXCL at "
     "owner-only mode before a byte is written - a permission no general writer "
     "takes. Its temp name is random and its own."),
)

# A minimum long enough that a label cannot pass as a reason. Same instrument as
# `_MIN_ROUTE_REASON`, for the same failure: a table of one-word excuses reads as
# coverage.
_MIN_STATE_WRITER_REASON = 80


def _os_bindings(tree):
    """(names bound to the os module, {local name: os function}) in one module.

    `import os`, `import os as x`, `import os.<sub>` with no alias (which binds
    `os` itself), `from os import replace as r` and `from os import *` are the
    spellings that reach the call, and a rule reading only the first is a rule a
    file passes by choosing another. `import os.path as p` binds `p` to the
    submodule, not to os, so it binds nothing here."""
    modules, functions = set(), {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name == "os":
                    modules.add(alias.asname or "os")
                elif alias.name.startswith("os.") and not alias.asname:
                    modules.add("os")
        elif isinstance(node, ast.ImportFrom) and node.module == "os" \
                and not node.level:
            for alias in node.names:
                if alias.name == "*":
                    functions.update((name, name) for name in _STATE_WRITE_CALLS)
                elif alias.name in _STATE_WRITE_CALLS:
                    functions[alias.asname or alias.name] = alias.name
    return modules, functions


def _state_write_call(call, modules, functions):
    """The os function a Call reaches (`replace`/`rename`), or None. A
    `.replace` on anything that is not the os module - a string, a path - is a
    different method that happens to share the name."""
    func = call.func
    if isinstance(func, ast.Attribute) and func.attr in _STATE_WRITE_CALLS \
            and isinstance(func.value, ast.Name) and func.value.id in modules:
        return func.attr
    if isinstance(func, ast.Name) and func.id in functions:
        return functions[func.id]
    return None


def _calls_by_function(tree):
    """(function name, Call) for every Call, named by its innermost enclosing
    `def`; a call at module level is under `<module>`."""
    found = []
    stack = [("<module>", tree)]
    while stack:
        owner, node = stack.pop()
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                stack.append((child.name, child))
                continue
            if isinstance(child, ast.Call):
                found.append((owner, child))
            stack.append((owner, child))
    return found


def _state_write_scan(script_dir, hooks_dir):
    """([(file, function, line, call)], [unreadable file]) over scripts/ + hooks/,
    in file and line order; None for either directory means the real one.

    Both arguments are required so the two public functions below are the only
    entry points - this is their shared walk, not a third verdict."""
    script_dir = script_dir or _output.SCRIPTS_DIR
    hooks_dir = hooks_dir if hooks_dir is not None else _output.HOOKS_DIR
    sites, unreadable = [], []
    for kind, directory in _source_roots(script_dir, hooks_dir):
        if not os.path.isdir(directory):
            continue
        for rel, path in _output.lint_py_files(directory):
            named = "%s/%s" % (kind, rel)
            try:
                with open(path, "r", encoding="utf-8") as fh:
                    tree = ast.parse(fh.read(), filename=rel)
            except (OSError, SyntaxError, ValueError):
                unreadable.append(named)
                continue
            modules, functions = _os_bindings(tree)
            hits = [(owner, call.lineno, _state_write_call(call, modules,
                                                           functions))
                    for owner, call in _calls_by_function(tree)]
            sites.extend(sorted(((named, owner, line, name)
                                 for owner, line, name in hits if name),
                                key=lambda site: site[2]))
    return sites, unreadable


def state_write_sites(script_dir=None, hooks_dir=None):
    """Every `os.replace`/`os.rename` under scripts/ + hooks/ as
    (file, function, line, call) - the corpus `state_write_violations()` judges,
    printed so a reader can see what the rule found rather than only its verdict."""
    return _state_write_scan(script_dir, hooks_dir)[0]


def state_write_violations(script_dir=None, hooks_dir=None, table=None):
    """(file, what) for every state file replaced outside a sanctioned writer, and
    for every row of the sanctioned table that is no longer true.

    WHY A LINT AND NOT A SENTENCE. Each lost write between two plugin writers
    running at once was the same thing in a new place: a file replaced by code
    that was not built to share it - a fixed temp name two writers both open, or
    a replace taken outside the lock the other writer holds. A writer built for
    it gives every call a temp name of its own, and the rule that keeps new code
    on one is only as good as the place it is checked.

    THREE THINGS, each naming its own violation:

      * A REPLACE OUTSIDE THE TABLE. An `os.replace` or `os.rename` - through
        `os.`, a module alias, or a name imported from os - in a function
        `STATE_WRITERS` does not name is reported by file, function and line.
        The repair is `_manifest_io.atomic_write_text` (in hooks/,
        `_config.atomic_write_text`), or a row saying why that cannot fit.
      * A ROW WITH NO REASON. Shorter than `_MIN_STATE_WRITER_REASON` is a label.
      * A ROW NAMING NO SITE. A file or function that no longer replaces
        anything. This is also what keeps the scan from going quiet: a scanner
        that found nothing would report every row of the real table here, so an
        empty answer is never a scan that read nothing.

    WHAT IT CANNOT SEE. `shutil.move`, `os.renames`, `os.link`, a
    `getattr(os, ...)`, os reached without an import statement naming it
    (`__import__`, `importlib`, `sys.modules`, or a second name assigned from
    the module), and a `Path.replace`/`Path.rename` - the last because a
    method call on a path cannot be told from one on a string without types,
    and a rule convicting every `str.replace` would be routed around in a day.
    A write that truncates a file in place (`open(path, "w")`) is not a replace
    and is outside the rule too.

    SCOPED TO `scripts/` + `hooks/` - the product. A file that will not parse is
    named rather than dropped, and a row naming it is not also reported stale.
    """
    table = STATE_WRITERS if table is None else table
    sites, unreadable = _state_write_scan(script_dir, hooks_dir)
    sanctioned = set((row[0], row[1]) for row in table)
    violations = [(named, "file does not parse; cannot be scanned for state "
                          "file writes") for named in unreadable]
    for named, owner, line, name in sites:
        if (named, owner) in sanctioned:
            continue
        violations.append(
            (named, "line %d: os.%s in %s() replaces a file outside the "
                    "sanctioned writers - route it through "
                    "_manifest_io.atomic_write_text (hooks: "
                    "_config.atomic_write_text), or add a STATE_WRITERS row "
                    "saying why that cannot fit" % (line, name, owner)))
    live = set((named, owner) for named, owner, _line, _name in sites)
    for named, owner, reason in table:
        if len((reason or "").strip()) < _MIN_STATE_WRITER_REASON:
            violations.append(
                (named, "STATE_WRITERS row for %s() has no reason - fewer than "
                        "%d characters is a label, and a label reads as "
                        "coverage" % (owner, _MIN_STATE_WRITER_REASON)))
        if (named, owner) not in live and named not in unreadable:
            violations.append(
                (named, "STATE_WRITERS row for %s() names a site that no longer "
                        "exists - nothing there calls os.replace or os.rename, "
                        "so the row is permission for code nobody wrote"
                 % (owner,)))
    return violations


# --- every writer of a path, classified ----------------------------------------
# The calls that put bytes at a path, each with the argument naming the path:
# `open` (and `io.open`/`codecs.open`) with a mode that writes, `os.open` with a
# flag that writes, the destination of an os move or link or a shutil copy, and a
# path object's `open` with a writing mode, `write_text` or `write_bytes`. A
# primitive imported by bare name (`from os import replace`, aliased or through a
# star import) is the same primitive.
_PW_OPEN_MODULES = ("io", "codecs")
_PW_MOVE_CALLS = ("replace", "rename", "renames", "link", "symlink")
_PW_COPY_CALLS = ("copy", "copy2", "copyfile", "move", "copytree")
_PW_WRITING_MODE = re.compile(r"[wxa+]")
_PW_PRIMITIVES = {"os": _PW_MOVE_CALLS + ("open",), "shutil": _PW_COPY_CALLS,
                  "io": ("open",), "codecs": ("open",)}
_PW_MODE_LITERAL = re.compile(r"^[rwxabt+U]+$")
_PW_WRITING_FLAGS = frozenset(("O_WRONLY", "O_RDWR", "O_CREAT", "O_APPEND",
                               "O_TRUNC"))
# How a call's path argument that cannot be located is said: the reason is part
# of the site's `via`, so a row covers an unlocated site only by naming it.
_PW_UNLOCATED = "%s (path not located: %s)"
# The words that make a written path LOOK like a plan file. A hint printed
# beside an unclassified writer and never the verdict: the verdict is that the
# writer is in no table.
_PW_PLAN_WORDS = frozenset(("manifest", "mpath", "spath", "shard", "shards",
                            "sharded"))
# The narrower set that TIES a written path to the plan: a name the plan's own
# path goes by, or a literal naming the plan file. `shard` is left out: scratch
# copies of the plan's shards are named so too, and a tie is a verdict.
_PW_PLAN_TIES = frozenset(("manifest", "mpath", "spath"))
_PW_PLAN_LITERAL = "audit-plan"
_MIN_WRITER_REASON = 60

# The reasons several rows share, because the mechanism that makes each true
# is one mechanism.
_PW_HELPER = (
    "writes the plan only through `_evidence_io.write_plan_file`, which takes "
    "the index lock and reads the file it changes after the lock is held - the "
    "one save in that module (lk1) and its order (lk2); the row's case runs "
    "this caller with another writer's change landed as it asks for the lock")
_PW_VERB = (
    "a verb's door: its `_locked_*` body runs inside `_under_lock`, which takes "
    "the index lock before the body runs (pa0 holds that call position for "
    "every body; pa0b that no door reads the plan before the lock, so no body "
    "is handed such a read; pa1, pa2, pa10 and pm1-pm4 run the write "
    "mechanisms the bodies share with a change in the window)")
_PW_CLOSE = (
    "close-phase writes the plan inside `under_index_lock`, whose `write` "
    "re-reads the file it changes with the lock held - the stamp, the head and "
    "the stub mirror alike")
_PW_HOOK_FILE = (
    "a hook's own bookkeeping file - session state, a marker or a log under the "
    "project's `.claude/` state or logs - which no plan reader opens and no "
    "plan path names")
_PW_DRIVE_FILE = (
    "a file of the drive's own state directory - a slice, an explanation, a "
    "kept patch or a prompt handed to a spawned agent - never a plan file, "
    "which the drive changes only through the verbs")
_PW_SCRATCH = (
    "a file in a scratch tree this run made for itself and removes, laid over "
    "or copied from the checkout, so no other writer can be writing it")

# Every function that DECIDES a path a write lands on and writes a plan file,
# as (file, function, the callee each of its writes goes through - a pattern,
# or a tuple of them; `<write>` is a primitive in its own body - the case
# proving it reads the plan behind the index lock, reason). The case is
# `<suite> <case id>`, and it must be ABOUT the row's function: its label names
# the function (the script's name where the function is `main`), or it is the
# door case, which derives every door itself and is cited only by a door. A
# row whose case is gone, or names another function, is reported.
_PW_EV = "scripts/governance/_evidence_io.py"
_PW_AT = "scripts/manifest/audit-task.py"
_PW_HELPER_VIA = "_evidence_io.write_plan_file"
_PW_VERB_VIA = "audit-task._locked_*"
_PW_CASE = "tests/test__evidence_io.py %s"
_PW_DOOR_CASE = _PW_CASE % ("pa0b",)
PLAN_WRITERS = (
    (_PW_EV, "_reconcile_subject", _PW_HELPER_VIA, _PW_CASE % ("pf4",),
     _PW_HELPER),
    (_PW_EV, "hold_full_run", _PW_HELPER_VIA, _PW_CASE % ("pf6",), _PW_HELPER),
    (_PW_EV, "keep_base", _PW_HELPER_VIA, _PW_CASE % ("pf3",), _PW_HELPER),
    (_PW_EV, "write_pointer", _PW_HELPER_VIA, _PW_CASE % ("pf2",), _PW_HELPER),
    (_PW_EV, "write_record", _PW_HELPER_VIA, _PW_CASE % ("pf1",), _PW_HELPER),
    ("scripts/governance/full-gate.py", "write_ci", _PW_HELPER_VIA,
     _PW_CASE % ("pf5",), _PW_HELPER),
    ("scripts/governance/drive-phase.py", "write_drive_record",
     "drive-phase.write_waiting_index_lock",
     "tests/test_drive_phase.py dsr6", _PW_HELPER),
    ("scripts/governance/run-test-gate.py", "_record_run",
     ("_evidence_io.write_evidence_since", "_evidence_io.write_record"),
     _PW_CASE % ("pf7",), _PW_HELPER),
    ("scripts/governance/run-test-gate.py", "_record_full_run",
     "_evidence_io.write_full_record", _PW_CASE % ("pf8",), _PW_HELPER),
    (_PW_AT, "_cmd_batch_add", _PW_VERB_VIA, _PW_CASE % ("pm3",), _PW_VERB),
    (_PW_AT, "_group_door", _PW_VERB_VIA, _PW_DOOR_CASE, _PW_VERB),
    (_PW_AT, "_writer_claim_door", _PW_VERB_VIA, _PW_DOOR_CASE, _PW_VERB),
    (_PW_AT, "_reviewer_record_door", _PW_VERB_VIA, _PW_DOOR_CASE, _PW_VERB),
    (_PW_AT, "cmd_add", _PW_VERB_VIA, "tests/test__evidence_io.py pa10",
     _PW_VERB),
    (_PW_AT, "cmd_amend", _PW_VERB_VIA, _PW_DOOR_CASE, _PW_VERB),
    (_PW_AT, "cmd_area", _PW_VERB_VIA, _PW_DOOR_CASE, _PW_VERB),
    (_PW_AT, "cmd_block", _PW_VERB_VIA, _PW_DOOR_CASE, _PW_VERB),
    (_PW_AT, "cmd_bug_add", _PW_VERB_VIA, _PW_DOOR_CASE, _PW_VERB),
    (_PW_AT, "cmd_bug_close", _PW_VERB_VIA, _PW_DOOR_CASE, _PW_VERB),
    (_PW_AT, "cmd_bug_link", _PW_VERB_VIA, _PW_DOOR_CASE, _PW_VERB),
    (_PW_AT, "cmd_build_command", _PW_VERB_VIA,
     "tests/test__evidence_io.py pa2", _PW_VERB),
    (_PW_AT, "cmd_cancel", _PW_VERB_VIA, _PW_DOOR_CASE, _PW_VERB),
    (_PW_AT, "cmd_correct", _PW_VERB_VIA, _PW_DOOR_CASE, _PW_VERB),
    (_PW_AT, "cmd_couple", _PW_VERB_VIA, _PW_DOOR_CASE, _PW_VERB),
    (_PW_AT, "cmd_default_skills", _PW_VERB_VIA, _PW_DOOR_CASE, _PW_VERB),
    (_PW_AT, "cmd_done", _PW_VERB_VIA, _PW_DOOR_CASE, _PW_VERB),
    (_PW_AT, "_hand_finding", _PW_VERB_VIA, _PW_DOOR_CASE, _PW_VERB),
    (_PW_AT, "cmd_hold", _PW_VERB_VIA, _PW_DOOR_CASE, _PW_VERB),
    (_PW_AT, "cmd_move", _PW_VERB_VIA, _PW_CASE % ("pm1",), _PW_VERB),
    (_PW_AT, "cmd_mute", _PW_VERB_VIA, _PW_DOOR_CASE, _PW_VERB),
    (_PW_AT, "cmd_note", _PW_VERB_VIA, "tests/test__evidence_io.py pa1",
     _PW_VERB),
    (_PW_AT, "cmd_phase_add", _PW_VERB_VIA, _PW_CASE % ("pm2",), _PW_VERB),
    (_PW_AT, "cmd_record_listing", _PW_VERB_VIA, _PW_DOOR_CASE, _PW_VERB),
    (_PW_AT, "cmd_reindex", _PW_VERB_VIA, _PW_DOOR_CASE, _PW_VERB),
    (_PW_AT, "cmd_release", _PW_VERB_VIA, _PW_DOOR_CASE, _PW_VERB),
    (_PW_AT, "cmd_set_model", _PW_VERB_VIA, _PW_DOOR_CASE, _PW_VERB),
    (_PW_AT, "cmd_reopen", _PW_VERB_VIA, _PW_DOOR_CASE, _PW_VERB),
    (_PW_AT, "cmd_resolve_finding", _PW_VERB_VIA, _PW_DOOR_CASE, _PW_VERB),
    (_PW_AT, "cmd_retarget", _PW_VERB_VIA, _PW_DOOR_CASE, _PW_VERB),
    (_PW_AT, "cmd_scope", _PW_VERB_VIA, _PW_DOOR_CASE, _PW_VERB),
    (_PW_AT, "cmd_seed", _PW_VERB_VIA, _PW_CASE % ("pm4",),
     "a verb's door whose body writes the first plan: `_under_lock` found the "
     "path free before the lock, and `_locked_seed` asks again behind it, "
     "refusing a plan another writer created in between with nothing written"),
    (_PW_AT, "cmd_settle", _PW_VERB_VIA, _PW_DOOR_CASE, _PW_VERB),
    (_PW_AT, "cmd_signoff", _PW_VERB_VIA, _PW_DOOR_CASE, _PW_VERB),
    (_PW_AT, "cmd_start", _PW_VERB_VIA, _PW_DOOR_CASE, _PW_VERB),
    (_PW_AT, "cmd_trail_since", _PW_VERB_VIA, _PW_DOOR_CASE, _PW_VERB),
    (_PW_AT, "cmd_unblock", _PW_VERB_VIA, _PW_DOOR_CASE, _PW_VERB),
    (_PW_AT, "cmd_uncouple", _PW_VERB_VIA, _PW_DOOR_CASE, _PW_VERB),
    (_PW_AT, "cmd_unmute", _PW_VERB_VIA, _PW_DOOR_CASE, _PW_VERB),
    ("scripts/manifest/audit-task.py", "_write_add",
        "_panel_write._atomic_write_json", "tests/test__evidence_io.py pa10",
        "`add`'s shard write, called from `_locked_add` and `_locked_batch_add` "
        "with the plan they read under `_under_lock`; it writes the one shard "
        "the new task lands in"),
       ("scripts/git/close-phase.py", "_stamp_locked", "close-phase._revalidated_write",
        "tests/test__evidence_io.py pa4", _PW_CLOSE),
       ("scripts/git/close-phase.py", "_head_locked", "close-phase._revalidated_write",
        "tests/test__evidence_io.py pa5", _PW_CLOSE),
       ("scripts/git/close-phase.py", "main._stamp", "close-phase.mirror_stub",
        "tests/test__evidence_io.py pa6", _PW_CLOSE),
       ("scripts/governance/derive-phase-gate.py", "cmd_derive",
        "derive-phase-gate._locked_run", "tests/test__evidence_io.py pa7",
        "takes the index lock and hands `_locked_run` the path; the plan the "
        "derived fields are computed from is read there, with the lock held"),
       ("scripts/governance/derive-phase-gate.py", "_write_phase_fields",
        "_panel_write._write_plan_json", "tests/test__evidence_io.py pa7",
        "writes the derived fields into the one shard (or the one file) it "
        "re-reads itself, inside `_locked_run`, so the body saved is the one "
        "on disk under the lock"),
       ("scripts/manifest/set-priority.py", "cmd_set", "set-priority._locked_set",
        "tests/test__evidence_io.py pa3",
        "takes the index lock and hands `_locked_set` the path; the index the "
        "tier is written into is read there, with the lock held"),
       ("scripts/manifest/materialize-proposal.py", "main", "_proposals.run",
        "tests/test__evidence_io.py pa8",
        "materializes through `_proposals.run`, which takes the index lock "
        "before it reads the plan - the same function the panel's door calls"),
       ("scripts/panel/_panel_write.py", "proposal_action", "_proposals.run",
        "tests/test__evidence_io.py pa8",
        "the panel's proposal door, through `_proposals.run`, which takes the "
        "index lock before it reads the plan"),
       ("scripts/panel/_panel_write.py", "apply_composition",
        "_panel_write._write_back", _PW_CASE % ("pa11",),
        "the panel's save: a lock-free first pass decides which locks the save "
        "needs, the second reads the plan again with them held, and only that "
        "read is written back (`tests/test__panel_write.py` lu8: a plan moved "
        "between the passes is refused)"),
       ("scripts/panel/_panel_write.py", "_write_back",
        "_panel_write._write_plan_json", _PW_CASE % ("pa11",),
        "writes the shards and the index `apply_composition`'s second pass read "
        "with the index lock held, and only those it changed"),
       ("scripts/manifest/migrate-json-encoding.py", "_locked_migrate",
        "_manifest_io.raw_atomic_write_json", "tests/test__evidence_io.py pa9",
        "runs with the index lock held and reads every file it owns inside "
        "that section before it rewrites any of them"),
       ("scripts/manifest/repair-commits.py", "main", "repair-commits.apply_repair",
        "tests/test_repair_commits.py rc12",
        "hands `apply_repair` the path; the plan the cleared commits are written "
        "into is read again there, under the index lock, and the earlier read "
        "decides nothing written"),
       ("scripts/manifest/repair-tests-add.py", "main",
        "repair-tests-add.apply_repair", "tests/test_repair_tests_add.py rt16",
        "hands `apply_repair` the path; the plan the rewritten entries go into "
        "is read again there, under the index lock, and the rows found earlier "
        "are matched to it by text as well as index"),
       ("scripts/manifest/migrate-manifest.py", "migrate",
        ("_manifest_io.save_sharded", "_manifest_io.save_single_file"),
        "tests/test_migrate_manifest.py ml1",
        "the layout converter: /audit:layout's own document takes the index "
        "lock by hand around the script, and a write of the same session landed "
        "after its read is refused by name just before the save "
        "(`_changed_since`); the restore point is `_keep_restore_point`'s"),
       ("scripts/manifest/migrate-manifest.py", "main", "migrate-manifest.migrate",
        "tests/test_migrate_manifest.py ml1",
        "the converter's command line, which hands `migrate` the path and "
        "writes nothing else"),
       ("scripts/manifest/merge-manifest.py", "resolve", "merge-manifest._write",
        "tests/test_merge_manifest.py rw1",
        "builds every plan file from git's commits rather than the work tree, so "
        "under the index lock and before its first write it compares each target "
        "with what git's merge left there as git answers it (`git merge-tree`, "
        "or the merge rebuilt from its commits where git cannot) - never the "
        "index, which `git add` moves - and with what it is about to write "
        "(`_stray_targets`); one target holding anything else, an edit inside "
        "conflict markers included, refuses the whole write"),
       ("scripts/manifest/_manifest_io.py", "save_sharded",
        "_manifest_io._atomic_write_json", "tests/test_migrate_manifest.py ml1",
        "the layout saver decides only the shard names under the index its "
        "caller names and reads nothing: the read and the lock are the caller's, "
        "and every caller is a row here"),
)

# Every other function that decides a path some write lands on, as (file,
# function, the callee each of its writes goes through - a pattern or a tuple
# of them, as a plan row names it - WHAT it writes). A row here is a claim that
# the file is not the plan the index lock guards - a document, a ledger, a
# scratch copy, a lock or state file, or a member tree's files put back by that
# tree's own move - and the reason is where a reader checks that claim. The
# callee is held to the code as a plan row's is, so a write the function gains
# through any other callee is red by name rather than covered by the reason.
_PW_RECORDER_OVERLAY = (
    "a recorder path in the `--tree` checkout of the base commit that "
    "`--base-of` measures in (the drive builds it outside the repository and "
    "removes it after the run), made what it is in the tree the red ran in so "
    "the base differs from that tree by the task's work alone; no plan reader "
    "opens that checkout")
_PW_LOCK_FILE = (
    "a lock's own claim, breaker or mutex file under the lock directory, which "
    "no plan reader opens and no plan path names")
_PW_RESOURCE_FILE = (
    "a gate resource's kernel-lock file, its holder's name or a waiter's "
    "record under the lock directory, which no plan reader opens and no plan "
    "path names")
OTHER_WRITERS = (
    ("hooks/_config.py", "_take_slot_exclusive", "<write>", _PW_HOOK_FILE),
    ("hooks/_config.py", "append_gate_event",
     ("<write>", "_config.atomic_write_text"), _PW_HOOK_FILE),
    ("hooks/_config.py", "record_call_start", "_config.atomic_write_text",
     _PW_HOOK_FILE),
    ("hooks/_config.py", "standing_sightings", "_config._add_sightings",
     _PW_HOOK_FILE),
    ("hooks/guard-capabilities.py", "_mark_seen", "_config.atomic_write_text",
     _PW_HOOK_FILE),
    ("hooks/_config.py", "ensure_local_dir", "<write>", _PW_HOOK_FILE),
    ("hooks/_config.py", "mark_session_ended", "<write>", _PW_HOOK_FILE),
    ("hooks/_config.py", "stamp_running_plugin", "<write>", _PW_HOOK_FILE),
    ("hooks/_config.py", "take_trivial_slot", "<write>", _PW_HOOK_FILE),
    ("hooks/_config.py", "confirm_trivial_slot", "_config.atomic_write_text",
     _PW_HOOK_FILE),
    ("hooks/detect-plan-skip.py", "_arm_bypass", ("<write>", "<write>"),
     _PW_HOOK_FILE),
    ("hooks/detect-plan-skip.py", "_observed_message", "<write>", _PW_HOOK_FILE),
    ("hooks/detect-plan-skip.py", "main", "<write>", _PW_HOOK_FILE),
    ("hooks/guard-bash-writes.py", "_save_state", "<write>", _PW_HOOK_FILE),
    ("hooks/journal-writes.py", "_write_slot", "<write>", _PW_HOOK_FILE),
    ("hooks/journal-writes.py", "record_plugin_write", "<write>", _PW_HOOK_FILE),
    ("hooks/remind-tdd.py", "_save_state", "<write>", _PW_HOOK_FILE),
    ("hooks/require-plan.py", "_append_log", "<write>", _PW_HOOK_FILE),
    ("hooks/require-plan.py", "_owner_note", "<write>", _PW_HOOK_FILE),
    ("hooks/require-plan.py", "_record_observed", "<write>", _PW_HOOK_FILE),
    ("hooks/require-plan.py", "_record_warned", "<write>", _PW_HOOK_FILE),
    ("scripts/git/_worktrees.py", "_advance",
     ("_worktrees._undo (path not located: starred)",) * 3,
     "a task tree's files put back by the undo of a move step that failed - "
     "`_undo` handed the step's own (path, kept bytes) pairs starred - inside "
     "that tree, a member tree's plan files among them, with no index lock "
     "(the guide's rule section names it)"),
    ("scripts/git/_worktrees.py", "_keep_copy",
     ("_worktrees._write_aside", "_worktrees._write_synced",
      "_worktrees._write_synced"),
     "a task tree's kept copy - its files, its marker and its git index - in "
     "a copy directory of the tree's own"),
    ("scripts/git/_worktrees.py", "_put",
     ("<write>", "<write>"),
     "one file of a task tree put back from its kept copy, inside that tree - "
     "which can be that member tree's own plan file, written by the tree's "
     "move with no index lock (the guide's rule section names it)"),
    ("scripts/git/_worktrees.py", "_resume",
     "_worktrees._undo",
     "a task tree's files and git index put back by an interrupted move's "
     "undo, inside that tree - a member tree's plan files among them, with no "
     "index lock (the guide's rule section names it)"),
    ("scripts/git/_worktrees.py", "restore_copy",
     "_worktrees._undo",
     "a task tree's files and git index put back from its kept copy, inside "
     "that tree - a member tree's plan files among them, with no index lock "
     "(the guide's rule section names it)"),
    ("scripts/git/_worktrees.py", "write_record",
     "_worktrees._write_aside",
     "a task tree's marker record, in the tree's own git directory"),
    ("scripts/git/close-phase.py", "_write_tip",
     "<write>",
     "the declared files at a branch's tip, checked out into a scratch work "
     "tree the digest is taken over - never the checkout"),
    ("scripts/git/integrate-task.py", "_integrate",
     ("integrate-task._save_state",) * 4 + ("integrate-task._place",),
     "the wave's integration state file, in the phase tree's git directory "
     "(never the working tree, never tracked), and a task tree's own changed "
     "files placed in the phase tree's working tree through `_place`; record "
     "paths - the plan, the journal, the evidence - are left out by "
     "`is_record_path` before anything is placed"),
    ("scripts/git/integrate-task.py", "reproduced",
     ("integrate-task._place", "integrate-task._place"),
     "a scratch copy of the task tree under `mkdtemp`, with each record put "
     "back to its base bytes so its recipe can be run again there; removed "
     "when the recipes have run, and never the tree the plan is read from"),
    ("scripts/git/integrate-task.py", "_withdraw",
     ("integrate-task._put_head", "integrate-task._save_state"),
     "the phase tree's working-tree copies of the paths one task's integration "
     "state entry lists, each put back to that tree's HEAD bytes through "
     "`_place` (or removed where HEAD has none), and that entry in the "
     "integration state file in its git directory; never the index, and never "
     "a path another entry lists"),
    ("scripts/git/integrate-task.py", "main",
     ("integrate-task.integrate", "integrate-task.withdraw"),
     "the phase tree `git_root_for` names, handed to `integrate` - its git "
     "directory's integration state and its working tree's copies of a task's "
     "changed files, record paths left out by `is_record_path` - or to "
     "`withdraw`, which puts one task's integrated paths back to HEAD"),
    ("scripts/git/_merge_bytes.py", "merge_bytes",
     "<write>",
     "the scratch files `git merge-file` merges a path's three sides in, "
     "removed after the merge; the one copy both `integrate-task.py` and "
     "`drive-phase.py` take"),
    ("scripts/git/manage-worktrees.py", "copy_worktree_include",
     "<write>",
     "the untracked files `.worktreeinclude` names, copied into a new task "
     "tree"),
    ("scripts/git/manage-worktrees.py", "ensure_tree_setup",
     "manage-worktrees.write_setup_record",
     "the setup record of a checkout's `executor.worktreeSetup` run (command, "
     "status, exit code, seconds), at `setup_record_path`'s place in that "
     "checkout's git directory - never a plan file"),
    ("scripts/governance/audit-journal.py", "cmd_merge",
     "_journal_io.write_merged",
     "the conflicted journal or evidence file named on the command line, "
     "refused unless `in_journal` or `in_evidence` places it in the trail, "
     "replaced by `write_merged` under the journal lock - never a plan file"),
    ("scripts/governance/_affected_tests.py", "write_selection",
     "_manifest_io.atomic_write_text",
     "a kept affected selection, one file under `audit-selection` in the "
     "repository's common git directory - never the working tree, never "
     "tracked, and no plan reader opens it"),
    ("scripts/governance/_affected_tests.py", "write_facts",
     "_manifest_io.atomic_write_text",
     "what the affected selection read of each Python file, kept by "
     "content: one `.facts` file under `audit-selection` in the "
     "repository's common git directory - never the working tree, never "
     "tracked, and no plan reader opens it"),
    ("scripts/manifest/_plan_verdict.py", "_keep",
     "_manifest_io.atomic_write_text",
     "a kept clean validation verdict, one file under `audit-plan-verdicts` "
     "in the repository's common git directory - never the working tree, "
     "never tracked, and no plan reader opens it"),
    ("scripts/manifest/_plan_verdict.py", "keep_schema_answers",
     "_manifest_io.atomic_write_text",
     "each phase's kept schema answer, one `.answers` file under "
     "`audit-plan-verdicts` in the repository's common git directory - never "
     "the working tree, never tracked, and no plan reader opens it"),
    ("scripts/governance/_scoped_commit.py", "take_start_snapshot",
     "_manifest_io.atomic_write_text",
     "a task's start record, one file under `audit-start-records` in the "
     "working tree's own git directory - never tracked, no plan reader opens "
     "it, and it is gone once the task ends"),
    ("scripts/governance/_scoped_commit.py", "adopt_start_paths",
     "_manifest_io.atomic_write_text",
     "a task's start record rewritten without the adopted paths, under a "
     "new record id in the same `audit-start-records` directory of the "
     "working tree's own git directory - never tracked, no plan reader "
     "opens it, and the plan's marker is pointed at it by the caller"),
    ("scripts/governance/_evidence_io.py", "append_row",
     "<write>",
     "one ledger row appended to the evidence shard of this run - a ledger "
     "file under the evidence directory, not a plan file"),
    ("scripts/governance/_invariants.py", "_materialize",
     ("<write>", "<write>"),
     "the plan AS OF A COMMIT, index and shards, written into a scratch "
     "directory to be validated there; the checkout's plan is not touched"),
    ("scripts/governance/_journal_io.py", "_acquire", "<write>", _PW_LOCK_FILE),
    ("scripts/governance/_journal_io.py", "_append",
     "<write>",
     "one journal row appended to a month file of the journal, under the "
     "journal's own lock"),
    ("scripts/governance/_journal_io.py", "_break_stale",
     ("<write>", "_journal_io._clear_stale_breaker"), _PW_LOCK_FILE),
    ("scripts/governance/_journal_io.py", "_worktree_key_uncached",
     "<write>",
     "the worktree key file in the checkout's git directory, which names "
     "this tree to the journal"),
    ("scripts/governance/_journal_io.py", "record_plugin_write",
     "<write>",
     "the slot naming the plugin's last write, in the session's state"),
    ("scripts/governance/_journal_io.py", "writer_token",
     "<write>",
     "the journal writer's token file in the session's state, read back by "
     "the journal's own appends"),
    ("scripts/governance/_locks.py", "_dir_mutex", "_locks._open_mutex",
     _PW_LOCK_FILE),
    ("scripts/governance/_locks.py", "acquire",
     ("_locks._claim_shared", "_locks._replace_own", "_locks._rerecord",
      "_locks._take_over"), _PW_LOCK_FILE),
    ("scripts/governance/_locks.py", "refresh", "_locks._rerecord",
     _PW_LOCK_FILE),
    ("scripts/governance/_locks.py", "_take_resource",
     ("_locks._write_text", "_locks._drop", "_locks._write_text"),
     _PW_RESOURCE_FILE),
    ("scripts/governance/_locks.py", "resource_lock",
     ("<write>", "_locks._drop"), _PW_RESOURCE_FILE),
    ("scripts/governance/drive-phase.py", "aside_patch", "<write>", _PW_SCRATCH),
    ("scripts/governance/drive-phase.py", "attribute_red",
     ("drive-phase.write_json_atomic", "drive-phase.write_json_atomic",
      "drive-phase.write_json_atomic"), _PW_DRIVE_FILE),
    ("scripts/governance/drive-phase.py", "attribute_red.keep",
     "drive-phase.write_json_atomic", _PW_DRIVE_FILE),
    ("scripts/governance/drive-phase.py", "auto_leave_owed",
     "drive-phase.write_json_atomic", _PW_DRIVE_FILE),
    ("scripts/governance/drive-phase.py", "auto_run", "<write>", _PW_DRIVE_FILE),
    ("scripts/governance/drive-phase.py", "auto_start", "<write>", _PW_DRIVE_FILE),
    ("scripts/governance/drive-phase.py", "created_since", "<write>", _PW_SCRATCH),
    ("scripts/governance/drive-phase.py", "findings_dispatch",
     "<write>", _PW_DRIVE_FILE),
    ("scripts/governance/drive-phase.py", "fresh_keeper.keep",
     "drive-phase.write_json_atomic", _PW_DRIVE_FILE),
    ("scripts/governance/drive-phase.py", "keep_base_stage",
     "drive-phase.write_json_atomic", _PW_DRIVE_FILE),
    ("scripts/governance/drive-phase.py", "keep_words",
     "_manifest_io.atomic_write_text",
     "a refusal's words for one task start, one file under "
     "`audit-start-records` in the working tree's own git directory - never "
     "tracked, no plan reader opens it, and the task's close removes it"),
    ("scripts/governance/drive-phase.py", "keep_writer",
     "drive-phase.write_json_atomic", _PW_DRIVE_FILE),
    ("scripts/governance/drive-phase.py", "note_gate_run",
     "drive-phase.write_json_atomic",
     "the run sidecar beside a background gate's launch hand-out, under the "
     "drive's `<state-dir>/sessions/drive/` - never a plan file"),
    ("scripts/governance/drive-phase.py", "open_dispatch",
     "_manifest_io.atomic_write_text",
     "a dispatch's hand-out, beside its session record under the drive's "
     "`<state-dir>/sessions/drive/` - never a plan file"),
    ("scripts/governance/drive-phase.py", "phase_review_session_dispatch",
     "<write>", _PW_DRIVE_FILE),
    ("scripts/governance/drive-phase.py", "put_base",
     "drive-phase.write_json_atomic", _PW_DRIVE_FILE),
    ("scripts/governance/drive-phase.py", "red_block_fixes",
     ("drive-phase.attribution_step", "drive-phase.write_json_atomic"),
     _PW_DRIVE_FILE),
    ("scripts/governance/drive-phase.py", "recut_tree",
     "drive-phase.keep_redo_work", _PW_DRIVE_FILE),
    ("scripts/governance/drive-phase.py", "claim_run_launch",
     "drive-phase.write_json_atomic",
     "a launcher's claim on one background run, beside the run's receipt "
     "under the drive's `<state-dir>/gate-receipts/` - never a plan file"),
    ("scripts/governance/drive-phase.py", "reopen_integration",
     "_manifest_io.atomic_write_text",
     "the wave's integration state file, in the phase tree's git directory"),
    ("scripts/governance/drive-phase.py", "keep_answer",
     "drive-phase.write_json_atomic",
     "the phase's kept answer, under the drive's `<state-dir>/sessions/drive/`, "
     "written before any plan lock is asked for - never a plan file"),
    ("scripts/governance/drive-phase.py", "mark_answer_begun",
     "drive-phase.write_json_atomic",
     "the phase's kept answer again, noting its application began - never a "
     "plan file"),
    ("scripts/governance/drive-phase.py", "resume_for_json", "<write>",
     "the JSON-only resume's prompt, beside the session record of the "
     "dispatch it resumes under the drive's `<state-dir>/sessions/drive/` - "
     "never a plan file"),
    ("scripts/governance/drive-phase.py", "resume_writer",
     "<write>", _PW_DRIVE_FILE),
    ("scripts/governance/drive-phase.py", "reviewer_dispatch",
     "<write>", _PW_DRIVE_FILE),
    ("scripts/governance/drive-phase.py", "run_launch",
     ("drive-phase.launch_refusal", "drive-phase.undo_launch",
      "drive-phase.undo_launch"),
     "the launched stamp on a hand-out, written by `launch_refusal` and "
     "removed again by `undo_launch` when the command never started (the "
     "platform-without-exec call passes `stamp=False` and only releases the "
     "claim), under the drive's `<state-dir>/sessions/drive/` - never a plan "
     "file"),
    ("scripts/governance/drive-phase.py", "set_aside", "<write>", _PW_DRIVE_FILE),
    ("scripts/governance/drive-phase.py", "sweep_base_trees",
     ("drive-phase.write_json_atomic", "drive-phase.write_json_atomic"),
     _PW_DRIVE_FILE),
    ("scripts/governance/drive-phase.py", "take_slice",
     "drive-phase.write_json_atomic", _PW_DRIVE_FILE),
    ("scripts/governance/drive-phase.py", "validation_dispatch",
     "<write>", _PW_DRIVE_FILE),
    ("scripts/governance/drive-phase.py", "write_explain",
     "drive-phase.write_json_atomic", _PW_DRIVE_FILE),
    ("scripts/governance/drive-phase.py", "write_launch",
     "drive-phase.write_json_atomic",
     "a background gate's launch hand-out, beside the session hand-outs under "
     "the drive's `<state-dir>/sessions/drive/` - never a plan file"),
    ("scripts/governance/_step_clock.py", "end_call", "<write>",
     "the phase's step log, `<phase>.steps.jsonl` in the log directory its "
     "caller names (`log_dir`, under the state dir), appended once per next "
     "call - local timing state, never a plan file"),
    ("scripts/governance/run-agent-session.py", "_run",
     "run-agent-session._in_session",
     "the spawned session's stream and its stderr file, both under "
     "`<state-dir>/sessions/` - `_in_session` hands both to `run_session`"),
    ("scripts/governance/run-agent-session.py", "write_refusing_dir",
     "run-agent-session._write_text",
     "the refusing claude, gh and az scripts a contained session's PATH opens "
     "on, under `refused-cli/` in the session's own TMPDIR - never a plan "
     "file"),
    ("scripts/governance/run-agent-session.py", "build_sandbox",
     "run-agent-session._copy_entry",
     "one file, link or submodule checkout of the reviewed tree's working "
     "state, copied into the reviewer's sandbox under the session's own "
     "TMPDIR - outside every checkout, removed when the run ends; a plan file "
     "among them lands as a copy no reader of the plan opens"),
    ("scripts/governance/run-agent-session.py", "_prepare",
     "run-agent-session.build_sandbox",
     "the reviewer's sandbox - a copy of the reviewed tree's working state and "
     "the repository `git init` makes around it - under `sandbox/` in the "
     "session's own TMPDIR, which lies outside every checkout and is removed "
     "when the run ends; the tree's plan files travel as copies no reader of "
     "the plan opens"),
    ("scripts/governance/run-agent-session.py", "main",
     "run-agent-session.write_record",
     "the JSON line `--record` names, one per run - the caller's file"),
    ("scripts/governance/run-test-gate.py", "_write_own_log",
     "<write>",
     "the raw log an `--own` run writes, which no plan reader opens"),
    ("scripts/governance/run-test-gate.py", "write_receipt",
     "_manifest_io.atomic_write_text",
     "the file `--receipt` names, holding `RUNID:DIGEST` of the run it "
     "recorded for the caller that asked - the caller's file, never a plan "
     "file"),
    ("scripts/governance/run-test-gate.py", "write_started",
     "_manifest_io.atomic_write_text",
     "the start beside the file `--receipt` names, holding the run's pid as "
     "it begins, which the drive reads as the launch's evidence - the "
     "caller's file, never a plan file"),
    ("scripts/governance/run-test-gate.py", "lay_recorder_writes",
     "run-test-gate._lay_file", _PW_RECORDER_OVERLAY),
    ("scripts/governance/run-test-gate.py", "_mirror_dir",
     "run-test-gate._lay_file", _PW_RECORDER_OVERLAY),
    ("scripts/governance/stamp-verification.py", "_isolated_run",
     ("<write>", "<write>"), _PW_SCRATCH),
    ("scripts/governance/stamp-verification.py", "_lay_over",
     "<write>", _PW_SCRATCH),
    ("scripts/governance/stamp-verification.py", "_write_entry",
     "_manifest_io.atomic_write_text",
     "a kept red-first leg, one `.json` file under `audit-red-legs` in the "
     "repository's common git directory - never the working tree, never "
     "tracked, and no plan reader opens it"),
    ("scripts/governance/stamp-verification.py", "run_red", "<write>", _PW_SCRATCH),
    ("scripts/governance/verify-invariants.py", "_baseline_answer",
     "_invariants.write_baseline",
     "the invariant baseline file `--baseline` writes, beside the plan but "
     "not a plan file any reader assembles"),
    ("scripts/manifest/_manifest_io.py", "ensure_claude_ignored",
     "<write>",
     "one ignore line appended to the checkout's `.claude/.gitignore`"),
    ("scripts/manifest/fetch-ado-items.py", "main",
     "_manifest_io.atomic_write_json",
     "the JSON of fetched work items at the `--out` path the caller names"),
    ("scripts/manifest/merge-manifest.py", "_content_merge",
     ("merge-manifest._write", "merge-manifest._write", "merge-manifest.run_driver"),
     "the three sides of one plan file and the driver's answer, in a scratch "
     "directory removed when the rebuild of git's merge of that file ends - "
     "never the work tree"),
    ("scripts/manifest/merge-manifest.py", "driver_main",
     ("merge-manifest._write", "merge-manifest.run_driver"),
     "the file git hands a merge driver as `%A`, which git itself moves into "
     "the work tree; git takes no plugin lock, and the guide's rule section "
     "names this write as outside the rule"),
    ("scripts/manifest/merge-manifest.py", "install",
     ("merge-manifest._write", "merge-manifest._write"),
     "the repository's `.gitattributes` line and the driver's shim, at install"),
    ("scripts/manifest/merge-manifest.py", "uninstall",
     "merge-manifest._write",
     "the repository's `.gitattributes` with the driver's line taken out"),
    ("scripts/manifest/migrate-manifest.py", "_keep_restore_point",
     "<write>",
     "the converter's restore point - a copy of the index taken before "
     "/audit:layout rewrites the plan - in the backups directory beside it, "
     "which no plan reader assembles"),
    ("scripts/manifest/read-ado-links.py", "main",
     "_manifest_io.atomic_write_json",
     "the JSON of read work-item links at the `--out` path the caller names"),
    ("scripts/panel/_panel_runstate.py", "record_opened",
     "<write>",
     "the panel's opened-at record, in the session's state, which says when "
     "the panel was last opened"),
    ("scripts/panel/_panel_write.py", "_legacy_claim", "<write>", _PW_LOCK_FILE),
    ("scripts/panel/_panel_write.py", "write_config",
     "_manifest_io.raw_atomic_write_json",
     "the project's `audit.config.json`, which is configuration and not a "
     "plan file"),
    ("scripts/panel/_panel_write.py", "write_theme",
     "_manifest_io.raw_atomic_write_json",
     "the panel's theme file, beside the configuration - colours a page "
     "reads, not a plan file"),
    ("scripts/panel/panel-server.py", "_clear_launch_stderr",
     "<write>",
     "the panel server's launch stderr file, emptied at start so a launch "
     "reports only its own errors"),
    ("scripts/report/render-report.py", "main",
     ("<write>",) * 3,
     "the rendered report pages - HTML, Markdown and the share copy - at the "
     "paths the caller names"),
    ("scripts/status/audit-lookup.py", "write_brief",
     "<write>",
     "a brief written for a spawned agent, under the session's state"),
    ("scripts/status/audit-version.py", "refresh_pricing",
     "_manifest_io.atomic_write_text",
     "the fetched published price table, cached as "
     "audit/published-pricing.json under the per-user Claude home - never a "
     "plan file"),
    ("scripts/usage/usage_ledger.py", "append_rows",
     "usage_ledger._append_locked",
     "rows appended to a usage ledger month file, under the ledger's own "
     "lock"),
    ("scripts/usage/usage_ledger.py", "ensure_ledger_dir",
     "<write>",
     "the usage ledger directory's marker file, which tells git and a "
     "reader what the directory holds"),
    ("scripts/usage/usage_ledger.py", "lock_month", "<write>", _PW_LOCK_FILE),
    ("scripts/usage/usage_ledger.py", "mark_start_notice",
     "_manifest_io.atomic_write_text",
     "the usage ledger's start-notice marker, so a notice is printed once "
     "per model set"),
    ("scripts/usage/usage_ledger.py", "rewrite_month",
     ("<write>", "usage_ledger._append_locked", "usage_ledger._replace_rows"),
     "a usage ledger month file, rewritten whole under its own lock"),
    ("scripts/usage/usage_ledger.py", "save_cursor",
     "_manifest_io.atomic_write_text",
     "the usage reader's cursor file, which says how far the transcripts "
     "were read"),
)


def _pw_words(name):
    """The lower-case words of an identifier, split at `_` and at case joints."""
    out = set()
    for part in re.split(r"[^A-Za-z0-9]+", name or ""):
        out.update(w.lower() for w in
                   re.findall(r"[A-Z]?[a-z0-9]+|[A-Z]+(?![a-z])", part))
    return out


def _pw_arg(call, index, keyword):
    """`(expression, None)` for what `call` passes at position `index` (None for a
    keyword-only parameter) or as `keyword`, else `(None, why)`: `starred` when a
    `*` argument stands at or before the position, `keywords` when a `**` mapping
    could carry it, `omitted` when the call passes it nowhere."""
    for kw in call.keywords:
        if keyword and kw.arg == keyword:
            return kw.value, None
    if index is not None:
        for at, arg in enumerate(call.args):
            if isinstance(arg, ast.Starred):
                return None, "starred"
            if at == index:
                return arg, None
    if any(kw.arg is None for kw in call.keywords):
        return None, "keywords"
    return None, "omitted"


def _pw_bare(func, bindings):
    """`(module, name)` a bare-name call is bound to by a `from` import of a
    primitive's module (aliased, or through a star import), else None."""
    if not isinstance(func, ast.Name):
        return None                     # `module.name`: `_pw_primitive` reads it
    bound = bindings[0].get(func.id)
    if bound and bound[0] == "fn" and bound[1] in _PW_PRIMITIVES:
        return bound[1], bound[2]
    if bound:
        return None                     # a sibling's function: `_pw_callee`'s
    # A star import binds a name only if that module has it: `from shutil
    # import *` leaves the builtin `open` alone, `from os import *` does not.
    star = [m for m in bindings[3] if func.id in _PW_PRIMITIVES.get(m, ())]
    return (star[-1], func.id) if star else None


def _pw_mode_writes(call, index, keyword):
    """True / False whether an `open` call's mode writes, or the reason it cannot
    be told. A mode left out is `r`, which writes nothing."""
    mode, why = _pw_arg(call, index, keyword)
    if why == "omitted":
        return False
    if why:
        return "mode not located: %s" % (why,)
    if isinstance(mode, ast.Constant) and isinstance(mode.value, str):
        return bool(_PW_WRITING_MODE.search(mode.value))
    return "mode is not a literal"


def _pw_flags_write(flags, os_names):
    """True / False whether an `os.open` flags expression writes, or the reason it
    cannot be told: it is read only when made of `os.O_*` names (bare, or
    through `getattr(os, "O_*", 0)`), numbers and `|`. A number other than 0
    reads as writing: the read-only flag is 0 on every platform, and which bits
    mean write, create or append is each platform's own."""
    names, unknown, numbered = set(), False, False
    for node in ast.walk(flags):
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) \
                and node.value.id in os_names and node.attr.startswith("O_"):
            names.add(node.attr)
        elif isinstance(node, ast.Call) and getattr(node.func, "id", None) == "getattr" \
                and len(node.args) >= 2 and isinstance(node.args[1], ast.Constant):
            names.add("%s" % (node.args[1].value,))
        elif isinstance(node, ast.Name) and node.id not in os_names \
                and node.id != "getattr" and not node.id.startswith("O_"):
            unknown = True
        elif isinstance(node, ast.Name) and node.id.startswith("O_"):
            names.add(node.id)
        elif isinstance(node, ast.Constant) and isinstance(node.value, int) \
                and not isinstance(node.value, bool) and node.value:
            numbered = True
    if names & _PW_WRITING_FLAGS or numbered:
        return True
    return "flags are not literal `os.O_*` names" if unknown else False


def _pw_literal_mode(call):
    """The literal mode string a method `open` call passes first or as `mode=`,
    else None."""
    given = [kw.value for kw in call.keywords if kw.arg == "mode"] or call.args[:1]
    mode = given[0] if given else None
    if isinstance(mode, ast.Constant) and isinstance(mode.value, str) \
            and _PW_MODE_LITERAL.match(mode.value):
        return mode.value
    return None


def _pw_primitive(call, bindings):
    """None when `call` is no write primitive; else `(path expression, None)` or
    `(None, why)` when it writes and its path - or whether it writes at all -
    cannot be located. Never None for a primitive whose answer is unknown: an
    unknown is reported, and only a call known to write nothing is dropped."""
    func = call.func
    os_names, shutil_names = bindings[1], bindings[2]
    owner = func.value.id if isinstance(func, ast.Attribute) \
        and isinstance(func.value, ast.Name) else None
    bare = _pw_bare(func, bindings)
    module, name = bare if bare else (
        "os" if owner in os_names else "shutil" if owner in shutil_names
        else owner if owner in _PW_OPEN_MODULES else None,
        func.attr if isinstance(func, ast.Attribute) else None)
    builtin_open = isinstance(func, ast.Name) and func.id == "open" \
        and not bare and "open" not in bindings[0]
    if builtin_open or (
            module in _PW_OPEN_MODULES and name == "open"):
        writes = _pw_mode_writes(call, 1, "mode")
    elif module == "os" and name == "open":
        flags, why = _pw_arg(call, 1, "flags")
        if why:
            return None, "flags not located: %s" % (why,)
        writes = _pw_flags_write(flags, os_names)
        if writes is True:
            return _pw_arg(call, 0, "path")
        if writes is False:
            return None                 # every flag named, none of them writes
        return None, writes
    elif module == "os" and name in _PW_MOVE_CALLS:
        return _pw_arg(call, 1, "dst")
    elif module == "shutil" and name in _PW_COPY_CALLS:
        return _pw_arg(call, 1, "dst")
    elif isinstance(func, ast.Attribute) and func.attr in ("write_text",
                                                           "write_bytes"):
        return func.value, None
    elif isinstance(func, ast.Attribute) and func.attr == "open" \
            and owner not in os_names and owner not in _PW_OPEN_MODULES \
            and owner not in bindings[0] and _pw_literal_mode(call) is not None:
        # A path object's `open(mode)`, the mode first or as `mode=`: only a
        # literal mode is read, since an `open` method of anything else takes
        # no mode first - the docstring of `plan_writer_violations` lists the
        # non-literal one.
        return ((func.value, None) if _PW_WRITING_MODE.search(_pw_literal_mode(call))
                else None)
    elif isinstance(func, ast.Attribute) and func.attr == "touch" \
            and owner not in bindings[0]:
        return func.value, None         # a path object's `touch`: its own path
    elif isinstance(func, ast.Attribute) and func.attr == "rename" \
            and owner not in bindings[0] and owner not in os_names:
        return _pw_arg(call, 0, "target")   # a path object's `rename(target)`
    else:
        return None                     # no primitive: a callee, or nothing
    if writes is True:
        return _pw_arg(call, 0, "file")
    if writes is False:
        return None                     # a mode read as one that writes nothing
    return None, writes


def _pw_functions(tree):
    """[(qualified name, def, enclosing names)] for every def in a module; a
    nested def is `outer.inner`, and a method is `Class.method`."""
    found, stack = [], [(tree, ())]
    while stack:
        node, chain = stack.pop()
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                found.append((".".join(chain + (child.name,)), child, chain))
                stack.append((child, chain + (child.name,)))
            elif isinstance(child, ast.ClassDef):
                stack.append((child, chain + (child.name,)))
            else:
                stack.append((child, chain))
    return found


def _pw_scope_parts(node):
    """The parts of a nested def or class that run in the ENCLOSING scope when it
    is defined: a def's decorators and default values; a class's decorators,
    bases and body statements (its methods are units of their own)."""
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        return (list(node.decorator_list) + list(node.args.defaults)
                + [d for d in node.args.kw_defaults if d is not None])
    return (list(node.decorator_list) + list(node.bases)
            + [kw.value for kw in node.keywords] + list(node.body))


def _pw_own_calls(body):
    """Every Call the statements `body` make in their own scope: a nested def's
    body is a unit of its own, while its decorators and defaults, a class's
    body statements and a lambda's body run here."""
    calls, stack = [], list(body)
    while stack:
        node = stack.pop()
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            stack.extend(_pw_scope_parts(node))
            continue
        if isinstance(node, ast.Call):
            calls.append(node)
        stack.extend(ast.iter_child_nodes(node))
    return calls


def _pw_bindings(tree):
    """({local name: ("mod", basename) | ("fn", basename, name)}, the names
    bound to os, the names bound to shutil, the modules star-imported) for one
    module. A relative import binds nothing here: no module of this tree uses
    one, since every sibling is reached by bare basename."""
    names, os_names, shutil_names, star = {}, set(), set(), []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                base = alias.name.split(".")[0]
                local = alias.asname or base
                names[local] = ("mod", alias.name if alias.asname else base)
                if alias.name == "os" or (base == "os" and not alias.asname):
                    os_names.add(local)
                if alias.name == "shutil":
                    shutil_names.add(local)
        elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
            for alias in node.names:
                if alias.name == "*":
                    star.append(node.module.split(".")[-1])
                else:
                    names[alias.asname or alias.name] = (
                        "fn", node.module.split(".")[-1], alias.name)
    # A module-level `name = module.function` binds the name as that function
    # would be bound by `from module import function`.
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 \
                and isinstance(node.targets[0], ast.Name) \
                and isinstance(node.value, ast.Attribute) \
                and isinstance(node.value.value, ast.Name) \
                and names.get(node.value.value.id, ("",))[0] == "mod":
            names[node.targets[0].id] = ("fn", names[node.value.value.id][1],
                                         node.value.attr)
    return names, os_names, shutil_names, star


# The module's own statements, as a unit of their own: a write at import time,
# or a call into a forwarder made there, decides a path as a function does.
_PW_MODULE_UNIT = "<module>"


def _pw_params(args):
    """([parameter names], {name: (position or None, default expression or
    None)}) of a def - a keyword-only parameter has no position."""
    positional = list(getattr(args, "posonlyargs", [])) + list(args.args)
    defaults = [None] * (len(positional) - len(args.defaults)) + list(args.defaults)
    shape = dict((a.arg, (at, d)) for at, (a, d) in enumerate(zip(positional, defaults)))
    shape.update((a.arg, (None, d)) for a, d in zip(args.kwonlyargs, args.kw_defaults))
    return [a.arg for a in positional + list(args.kwonlyargs)], shape


def _pw_units(script_dir, hooks_dir):
    """([unit], files read, [unreadable file]) - one unit per def and one for
    each module's own statements, as (file, module, qualified name, chain,
    bindings, parameters, own calls, {parameter: (position, default)})."""
    script_dir = script_dir or _output.SCRIPTS_DIR
    hooks_dir = hooks_dir if hooks_dir is not None else _output.HOOKS_DIR
    units, unreadable, read = [], [], 0
    for kind, directory in _source_roots(script_dir, hooks_dir):
        # A root that is not there reads fewer files, and is not silent: every
        # row naming a function of it is then reported as naming no function.
        if not os.path.isdir(directory):
            continue
        for rel, path in _output.lint_py_files(directory):
            named = "%s/%s" % (kind, rel)
            try:
                with open(path, "r", encoding="utf-8") as fh:
                    tree = ast.parse(fh.read(), filename=rel)
            except (OSError, SyntaxError, ValueError):
                unreadable.append(named)    # reported by name as unscannable
                continue
            read += 1
            module = os.path.splitext(os.path.basename(rel))[0]
            bindings = _pw_bindings(tree)
            units.append((named, module, _PW_MODULE_UNIT, (), bindings, {},
                          _pw_own_calls(tree.body), {}))
            for qual, fn, chain in _pw_functions(tree):
                params, shape = _pw_params(fn.args)
                units.append((named, module, qual, chain, bindings,
                              _pw_carriers(fn, params, bindings),
                              _pw_own_calls(fn.body), shape))
    return units, read, unreadable


# The calls that hand back the SAME path they are given, spelled differently:
# a written path made by one of these from a parameter is still that parameter,
# so the function forwards it and its callers decide. Anything else made from a
# parameter - a join with a name the function chose, `dirname`, a suffix added,
# a method of the value - is a path the function decides, and its callers are
# not sites (the docstring of `plan_writer_violations` says so).
_PW_SAME_PATH_OS = ("fspath", "path.abspath", "path.realpath", "path.normpath",
                    "path.expanduser")
_PW_SAME_PATH_PATHLIB = ("Path", "PurePath", "PosixPath", "WindowsPath")


def _pw_same_path_call(call, bindings):
    """True when `call` is one of the path-preserving calls, read through this
    module's own bindings: `str`, `os.fspath`, `os.path.abspath/realpath/
    normpath/expanduser`, a `pathlib` path class, one positional argument and
    no keyword."""
    if len(call.args) != 1 or call.keywords \
            or isinstance(call.args[0], ast.Starred):
        return False
    dotted = _pw_dotted(call.func)
    head, _sep, rest = dotted.partition(".")
    if dotted == "str":
        return "str" not in bindings[0]
    if head in bindings[1] and rest in _PW_SAME_PATH_OS:
        return True
    bound = bindings[0].get(head)
    if bound and bound[0] == "fn" and not rest:
        return (bound[1] == "os" and bound[2] == "fspath") or (
            bound[1] == "pathlib" and bound[2] in _PW_SAME_PATH_PATHLIB) or (
            bound[1] == "path" and "path." + bound[2] in _PW_SAME_PATH_OS)
    return bool(bound and bound[0] == "mod" and bound[1] == "pathlib"
                and rest in _PW_SAME_PATH_PATHLIB)


def _pw_carried(node, carriers, bindings):
    """The parameters a path expression is made of when it is one of them -
    a name carrying a parameter, through any number of path-preserving calls,
    or `os.path.join` of such expressions alone - else None."""
    if isinstance(node, ast.Name):
        return carriers.get(node.id)
    if not isinstance(node, ast.Call):
        return None
    if _pw_same_path_call(node, bindings):
        return _pw_carried(node.args[0], carriers, bindings)
    dotted = _pw_dotted(node.func)
    head, _sep, rest = dotted.partition(".")
    if head in bindings[1] and rest == "path.join" and node.args \
            and not node.keywords:
        parts = [_pw_carried(arg, carriers, bindings) for arg in node.args]
        if all(part is not None for part in parts):
            return frozenset().union(*parts)
    return None


def _pw_carriers(fn, params, bindings):
    """{name: the parameters it carries} for a def: each parameter, and each
    local name - a parameter re-bound included - whose EVERY binding in the body
    is a plain assignment of a path made of carried names (`_pw_carried`).
    Found as the greatest set that holds: a name bound once to anything else, by
    a loop, a `with ... as`, an unpacking or an augmented assignment, carries
    nothing, and a parameter bound so holds no path the caller handed in."""
    stores, plain, bound = {}, set(), []
    for stmt in fn.body:
        for node in ast.walk(stmt):
            if isinstance(node, (ast.For, ast.AsyncFor)) \
                    and isinstance(node.target, ast.Name) \
                    and isinstance(node.iter, (ast.Tuple, ast.List)):
                # A loop over a DISPLAY binds each element in turn, so it
                # carries what every element carries - and nothing when one
                # element is anything else (an empty display binds nothing).
                stores.setdefault(node.target.id, []).extend(
                    node.iter.elts or [None])
                plain.add(id(node.target))
            elif isinstance(node, ast.Assign):
                for target in node.targets:
                    if isinstance(target, ast.Name):
                        stores.setdefault(target.id, []).append(node.value)
                        plain.add(id(target))
            elif isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
                bound.append(node)
    for node in bound:
        if id(node) not in plain:
            stores.setdefault(node.id, []).append(None)
    carriers = dict((p, frozenset((p,))) for p in params)
    carriers.update((name, frozenset()) for name in stores if name not in carriers)
    changed = True
    while changed:
        changed = False
        for name in list(carriers):
            held = set(carriers[name]) | (set((name,)) if name in params else set())
            for value in stores.get(name, ()):
                part = None if value is None else _pw_carried(value, carriers,
                                                              bindings)
                if part is None:
                    held = None
                    break
                held |= part
            if held is None:
                del carriers[name]
                changed = True
            elif held != carriers[name]:
                carriers[name] = frozenset(held)
                changed = True
    # A local whose bindings only ever name each other carries no parameter.
    return dict((name, held) for name, held in carriers.items() if held)


def _pw_callee(unit, call, defined):
    """(module, qualified name) of the function `call` reaches, or None: a
    bare name is a def of the enclosing chain, then of the module, then a
    `from` import; `alias.name` is a function of an imported module. None is
    a callee this lint cannot name - a method, a value from a dict or a
    variable, a `getattr`, a `_loader` sibling - which the docstring of
    `plan_writer_violations` lists, because reporting each would report every
    method call of the tree."""
    module, chain, bindings = unit[1], unit[3], unit[4]
    func = call.func
    if isinstance(func, ast.Name):
        for depth in range(len(chain), -1, -1):
            qual = ".".join(chain[:depth] + (func.id,))
            if (module, qual) in defined:
                return (module, qual)
        bound = bindings[0].get(func.id)
        if bound:
            return (bound[1], bound[2]) if bound[0] == "fn" else None
        # A star import binds the name when that module defines it.
        star = [m for m in bindings[3] if (m, func.id) in defined]
        return (star[-1], func.id) if star else None
    if isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name):
        bound = bindings[0].get(func.value.id)
        if bound and bound[0] == "mod":
            return (bound[1], func.attr)
    if isinstance(func, ast.Attribute) and isinstance(func.value, ast.Call) \
            and _pw_dotted(func.value.func) in ("importlib.import_module",
                                                "import_module") \
            and func.value.args and isinstance(func.value.args[0], ast.Constant) \
            and isinstance(func.value.args[0].value, str):
        # `importlib.import_module("name").fn(...)`: the module named literally.
        return (func.value.args[0].value.split(".")[-1], func.attr)
    return None


def _pw_dotted(node):
    """`a.b` for a Name or an Attribute chain of Names, else ''."""
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        head = _pw_dotted(node.value)
        return "%s.%s" % (head, node.attr) if head else ""
    return ""


def _pw_sites(unit, forwards, defined):
    """[(call, path expression or None, via, the path is the unit's own
    parameter)] for every write `unit` makes: a primitive (`via` is `<write>`),
    or a call of a function that forwards one of its parameters to a write
    (`via` is `module.function`). A path that cannot be located is None, with
    the reason in `via` (`_PW_UNLOCATED`); a path the call leaves to the
    forwarder's default is that default expression, which the forwarder's
    own module decides, never a parameter of this unit."""
    out = []
    for call in unit[6]:
        prim = _pw_primitive(call, unit[4])
        if prim is not None:
            located = [("<write>", prim, None)]
        else:
            key = _pw_callee(unit, call, defined)
            if key not in forwards:
                # Not a writer this lint resolves: a callee that forwards
                # nothing to a write, or one `_pw_callee` cannot name.
                continue
            # EVERY parameter the callee forwards is judged at this call: one
            # of them being this unit's own does not make another its caller's.
            located = [("%s.%s" % key, _pw_arg(call, position, name), default)
                       for name, (position, default)
                       in sorted(forwards[key].items(), key=_pw_param_order)]
        for via, (target, why), default in located:
            if why == "omitted" and isinstance(default, ast.Constant) \
                    and default.value is None:
                # Left to a None default, the parameter hands the forwarder no
                # path: it carries one only when a caller names it, and a write
                # through None opens nothing.
                continue
            if why == "omitted" and default is not None:
                out.append((call, default, via, False))
            elif why:
                out.append((call, None, _PW_UNLOCATED % (via, why), False))
            else:
                out.append((call, target, via,
                            _pw_carried(target, unit[5], unit[4]) or False))
    return out


def _pw_param_order(item):
    """A forwarded parameter's place: by position, keyword-only ones last."""
    name, (position, _default) = item
    return (position is None, position or 0, name)


def _pw_tie(target):
    """The words that tie a written path to the plan (`_PW_PLAN_TIES`, or a
    literal naming the plan file), sorted; [] when nothing does."""
    found = set()
    for node in ast.walk(target) if target is not None else ():
        if isinstance(node, ast.Name):
            found |= _pw_words(node.id) & _PW_PLAN_TIES
        elif isinstance(node, ast.Attribute):
            found |= _pw_words(node.attr) & _PW_PLAN_TIES
        elif isinstance(node, ast.Constant) and isinstance(node.value, str) \
                and _PW_PLAN_LITERAL in node.value:
            found.add(_PW_PLAN_LITERAL)
    return sorted(found)


def _pw_is_door(unit):
    """True for a verb's DOOR: a unit that calls `_under_lock` itself, which
    takes the index lock and runs the body handed to it."""
    return any(_pw_dotted(call.func).split(".")[-1] == "_under_lock"
               for call in unit[6])


def _plan_write_scan(script_dir, hooks_dir):
    """([(file, function, [(line, via)], hint)], files read, [unreadable]).

    Each entry is a function that DECIDES a path a write lands on: one of its
    writes names a path that is not simply one of its own parameters. A
    function whose every write goes to a path its caller handed in decides
    nothing - it FORWARDS, and the caller that named the path is the entry.
    Forwarding is found to a fixpoint, so a helper wrapping a helper wrapping
    `open` forwards too. `hint` is the plan words the decided paths carry."""
    units, read, unreadable = _pw_units(script_dir, hooks_dir)
    defined = set((u[1], u[2]) for u in units)
    # {(module, function): {parameter: (position, default)}} - EVERY parameter a
    # function forwards to a write, grown to a fixpoint: a parameter found to
    # forward through one callee does not stop another being found through
    # the next.
    forwards, grew = {}, True
    while grew:
        grew = False
        for unit in units:
            key = (unit[1], unit[2])
            own = dict((param, unit[7][param]) for _c, _t, _v, mine
                       in _pw_sites(unit, forwards, defined) if mine
                       for param in mine)
            if own and own != forwards.get(key):
                forwards[key] = own
                grew = True
    found, ties, doors = [], {}, set()
    for unit in units:
        if _pw_is_door(unit):
            doors.add((unit[0], unit[2]))
        decided = [(call, target, via) for call, target, via, own
                   in _pw_sites(unit, forwards, defined)
                   if not own]
        if not decided:
            # Every write goes to a path its caller hands in: a forwarder, whose
            # callers are judged in its place.
            continue
        hint = set()
        for _call, target, _via in decided:
            for node in ast.walk(target) if target is not None else ():
                if isinstance(node, ast.Name):
                    hint |= _pw_words(node.id)
                elif isinstance(node, ast.Attribute):
                    hint |= _pw_words(node.attr)
                elif isinstance(node, ast.Constant) \
                        and isinstance(node.value, str) \
                        and _PW_PLAN_LITERAL in node.value:
                    hint.add("manifest")
        tied = sorted(set((call.lineno, via, " ".join(_pw_tie(target)))
                          for call, target, via in decided if _pw_tie(target)))
        if tied:
            ties[(unit[0], unit[2])] = tied
        found.append((unit[0], unit[2],
                      sorted(set((call.lineno, via) for call, _t, via in decided)),
                      sorted(hint & _PW_PLAN_WORDS)))
    return sorted(found), read, unreadable, {"ties": ties, "doors": doors}


def plan_writer_sites(script_dir=None, hooks_dir=None):
    """Every function that decides a written path, as (file, function,
    [(line, via)], plan words) - the corpus `plan_writer_violations()` judges,
    printed so a reader can see what the rule found rather than only its
    verdict."""
    return _plan_write_scan(script_dir, hooks_dir)[0]


def _pw_labels(path):
    """{case id: label} of every `check(...)` / `skip(...)` call in a suite whose
    label is a string (or a `%` format of one) - the label as the source spells
    it, before formatting."""
    with open(path, "r", encoding="utf-8") as fh:
        tree = ast.parse(fh.read())
    labels = {}
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Call)
                and _pw_dotted(node.func).split(".")[-1] in ("check", "skip")):
            continue
        for arg in node.args[:2]:
            while isinstance(arg, ast.BinOp):
                arg = arg.left
            if isinstance(arg, ast.Constant) and isinstance(arg.value, str) \
                    and " " in arg.value:
                labels.setdefault(arg.value.split(" ", 1)[0], arg.value)
                break
    return labels


def _pw_subject(row):
    """The word a row's case label must carry to be about the row's function:
    its own name, or the script's name where the function is `main`, which
    names nothing."""
    name = row[1].split(".")[-1]
    if name == "main":
        return os.path.splitext(os.path.basename(row[0]))[0]
    return name


def _pw_case_problem(repo, row, door, labels_of):
    """'' when the row's `<suite> <case id>` names a case that is ABOUT the row's
    function, else why. A case is about it when its label names it
    (`_pw_subject`), or - the door case - when the function is a door
    (`_pw_is_door`), since that case derives every door itself."""
    rel, _sep, cid = (row[3] or "").strip().rpartition(" ")
    if not rel or not cid:
        return "names no `<suite> <case id>`"
    path = os.path.join(repo, rel.replace("/", os.sep))
    if path not in labels_of:
        try:
            labels_of[path] = _pw_labels(path)
        except (OSError, UnicodeDecodeError, SyntaxError, ValueError):
            labels_of[path] = None
    labels = labels_of[path]
    if labels is None:
        return "names case %s in %s, which cannot be read" % (cid, rel)
    if cid not in labels:
        return "names case %s in %s and no case by that id is there" % (cid, rel)
    if row[3] == _PW_DOOR_CASE:
        return "" if door else (
            "names %s, the case that derives every verb's door, and %s() calls "
            "no `_under_lock` - it is not a door" % (cid, row[1]))
    subject = _pw_subject(row)
    if re.search(r"(?<![\w-])%s(?![\w-])" % (re.escape(subject),), labels[cid]):
        return ""
    return ("names case %s in %s, whose label does not name `%s` - a case is "
            "tied to the function it proves by naming it" % (cid, rel, subject))


def _pw_other_problems(owner, row, sites, tied):
    """What is untrue of an OTHER_WRITERS row: a site whose path is tied to the
    plan (`_pw_tie`), which no row of this table covers; and the row's callees
    read as a MULTISET of sites - each entry covers one site, so a write added
    through a callee the row already names is red until the row names it once
    more, and an entry left over names a write that is gone."""
    out = []
    for line, via, words in tied:
        out.append("OTHER_WRITERS row for %s() covers line %d via %s, whose path "
                   "is the plan's (%s) - a plan write is a PLAN_WRITERS row with "
                   "the case proving it reads behind the lock" % (owner, line, via,
                                                                  words))
    left = list(row[2] if isinstance(row[2], tuple) else (row[2],))
    uncovered = []
    for site in sites:
        # An exact entry first, so a glob does not take a site an exact entry
        # names and leave that entry over.
        hit = [p for p in left if p == site[1]] or [
            p for p in left if fnmatch.fnmatchcase(site[1], p)]
        if hit:
            left.remove(hit[0])
        else:
            uncovered.append(site)
    if uncovered:
        out.append("OTHER_WRITERS row for %s() names %s, and %s is not among them "
                   "- each entry covers one write; a write that is not the plan "
                   "is named once more in the row, a plan write is a PLAN_WRITERS "
                   "row" % (owner, " + ".join(row[2] if isinstance(row[2], tuple)
                                              else (row[2],)),
                            ", ".join("line %d via %s" % s for s in uncovered[:3])))
    if left:
        out.append("OTHER_WRITERS row for %s() names %s more than its writes use "
                   "- the row describes a write that is not there"
                   % (owner, " + ".join(left)))
    return out


def plan_writer_violations(script_dir=None, hooks_dir=None, plan_table=None,
                           other_table=None, state_table=None, repo=None):
    """(file, what) for every function deciding a written path that no table
    classifies, and for every row that is no longer true.

    WHY A LINT AND NOT A SENTENCE. Two writers in one phase were found saving a
    plan they had read before taking the index lock - the two repairs - and the
    record, pointer or verb's change made in that window was written back out
    of existence with every command answering ok. A review found each by
    reading; this finds the next one by the shape of the code, because a new
    writer has to be placed before the build is green.

    THE CLASSIFICATION IS TOTAL. Every function that decides a path some write
    lands on (`_plan_write_scan`: a primitive in its own body, or a call of a
    function that forwards a parameter to one, with a path that is not just its
    own parameter) is in EXACTLY ONE class:

      * a plan writer - a `PLAN_WRITERS` row, naming the callee each of its
        writes goes through and the case proving it reads behind the lock;
      * a writer the state lint holds - DERIVED from `STATE_WRITERS`, whose
        reason says what that site replaces;
      * a writer of something else - an `OTHER_WRITERS` row saying WHAT it
        writes.

    So a new function that writes anything is red by name until it is placed,
    and the vocabulary of plan files is only a HINT on that report ("its path
    is named manifest/shard..."), never the verdict: a fresh `json.dump` to a
    shard path through a parameter named `p` in a new helper makes the helper
    a forwarder and its caller a decider no table names. A function forwarding
    SEVERAL parameters forwards each: every one is judged at each call, so a
    caller handing its own path in one slot and a path it decides in another
    is a decider. And each row is held to the code: a row naming no decider, a
    plan row whose callee patterns a write of that function does not match (a
    write added through another callee, a bare primitive included, is red by
    name), a plan row whose case is gone from its suite or is not ABOUT the
    row's function (`_pw_case_problem`: its label names the function, or the
    row cites the door case and the function is a door), an other-writers row
    covering a write whose path is tied to the plan (`_pw_tie`: a name the
    plan's path goes by, or a literal naming the plan file), an other-writers
    row whose entries, read as a multiset with one entry per write, leave a
    write uncovered or an entry over, a reason shorter than
    `_MIN_WRITER_REASON`, and a function in two classes are all reported. So a
    new write in a function an other-writers row names costs its author one
    more entry in that row - or, if its path is the plan's, a plan row and its
    case. A scan that read no file or found no writer is refused rather than
    reported clean.

    WHAT IT CANNOT RESOLVE IS REPORTED, NEVER DROPPED. A resolved writer handed
    its path starred or inside a `**` mapping, a primitive whose mode or flags
    cannot be located or are not literals, and a parameter left out with no
    default are sites of the CALLING function, their `via` saying why
    (`_PW_UNLOCATED`); a parameter left out is read as its default expression.
    A module's own statements are a unit (`<module>`), so a write at import
    time and a forwarder whose one caller is module level are both reported;
    a primitive imported by bare name, aliased or through a star import, is
    the same primitive, and a sibling's function reached through a star import
    or through `importlib.import_module("name").fn` is that function; a path
    object's `open` with a literal mode first or as `mode=`, its `touch` and
    its `rename(target)` are writes, as are `os.renames` and an `os.open` whose
    flags hold a number other than 0; a module-level `name = module.function`
    binds `name` to that function.

    A PARAMETER STAYS A PARAMETER THROUGH A CALL THAT KEEPS THE PATH. A written
    path made from a parameter by `str`, `os.fspath`, `os.path.abspath`,
    `realpath`, `normpath` or `expanduser`, a `pathlib` path class, or an
    `os.path.join` of such parts alone - directly, or through local names each
    of whose bindings is such an expression, the parameter re-bound so included
    (`_pw_carriers`) - is still that parameter: the function forwards it, and
    every caller is judged at the call. Outside that list the function DECIDES
    the path, and its callers are not sites: a join with a name the function
    chose, a `dirname`, a suffix added, a slice, a method of the value, a
    helper's answer, a loop variable, a `with ... as`. So a caller handing a
    plan path to such a function is seen only through that function's own row,
    whose reason says what the function itself writes. Each `continue` and
    `None` left in the scan is a call known to write nothing, a callee named
    below, or a unit already decided, and says so.

    WHAT IT CANNOT SEE - the callee through a dict, `getattr` or a method, the
    delete and the truncation are cases of `tests/test__deps.py` (pw13). A
    write through a CALLABLE handed in (`_under_lock`'s `body`), so a verb's row
    sits at its `cmd_*` door, pa0 holds the door's call position and pa0b that
    the door hands its body no plan read taken before the lock; a callee reached by
    anything but a bare name or `module.name` - a method of an object, a
    function stored in a variable or a dict, a `getattr`, a sibling loaded
    through `_loader` - since reporting each would report every method call of
    the tree; a write through a descriptor (`os.write`, `os.fdopen`), whose
    path is read where `os.open` with a writing flag opens it, or is a
    `mkstemp` temp whose replace is read; a path object's `open` whose mode is
    not a literal, since an `open` method of anything else takes no mode and
    reading each would report them all; a path object's `replace(target)`,
    since `replace` is also every string's method and reading it would report
    each one. A second write added to a PLAN writer through a callee its row
    already names is covered by that row (pw13b): a plan row is a pattern of
    locked mechanisms, not a count of sites - an other-writers row is a count,
    and a count is all it is: a write RETARGETED in place (its path expression
    changed, its callee the same) and a write SWAPPED (one added while another
    through the same callee is removed in the same edit) leave the count as it
    was and are not reported, since pinning each entry to its path expression
    would make every rename of a local a table edit. A tie to the plan read off
    a path's names misses a plan path held under another name (`dest`,
    `target`, `plan_path`) or built by a helper whose name carries no plan word;
    that write is still a site, judged by its row's count. A case label naming
    the function is a tie, not a proof the case runs it. A path passed through a
    container or an attribute INTO a forwarder makes the caller the decider,
    which is conservative; the hole is the other direction - a function that
    makes its own path from a parameter outside the path-preserving calls above
    decides it, and hides its callers. A delete or a truncation is
    not read (`os.remove`, `os.unlink`, `shutil.rmtree`, `os.rmdir`,
    `os.truncate`): what the index lock guards against is a stale read saved
    over a newer write, and a delete saves nothing - but a delete of a plan
    file loses that file, so the deletes in this tree that can reach one are
    named: `audit-task._locked_seed` removes the manifest it has just written
    when that seed does not validate, inside its locked section;
    `_panel_write.restore` removes a file a failed save created, as the verbs'
    undo, inside their locked section; `integrate-task.refresh_records` and
    `_worktrees._put` remove a member tree's record or plan file inside that
    tree, by the tree's own move and with no index lock, which the guide's rule
    section names; `drive-phase.set_aside` removes a task's untracked declared
    files when its work is set aside, a plan file only where a task declares
    one. And every write a subprocess makes - git's own, the merge
    into the parent checkout and a member tree's records refresh among them,
    which the guide's rule section names as outside the rule. Whether a plan
    row's reason is TRUE it does not judge beyond its callee and its case: the
    case is the proof, and `tests/test__evidence_io.py`'s pa block runs each
    mechanism through the real command with a change in the window.
    """
    plan_table = PLAN_WRITERS if plan_table is None else plan_table
    other_table = OTHER_WRITERS if other_table is None else other_table
    state_table = STATE_WRITERS if state_table is None else state_table
    repo = repo or _output.REPO_ROOT
    found, read, unreadable, seen = _plan_write_scan(script_dir, hooks_dir)
    labels_of = {}
    violations = [(named, "file does not parse; cannot be scanned for writers")
                  for named in unreadable]
    if not read or not found:
        return violations + [(
            "scripts/", "the writer scan read %d file(s) and found %d writer(s) "
            "- a scan that looked at nothing would report every table row "
            "stale and every tree clean" % (read, len(found)))]
    plan = dict(((row[0], row[1]), row) for row in plan_table)
    other = dict(((row[0], row[1]), row) for row in other_table)
    state = set((row[0], row[1]) for row in state_table)
    for named, owner, sites, hint in found:
        key = (named, owner)
        classes = [label for label, table in (("PLAN_WRITERS", plan),
                                              ("OTHER_WRITERS", other),
                                              ("STATE_WRITERS", state))
                   if key in table]
        lines = ", ".join("line %d via %s" % site for site in sites[:4])
        if not classes:
            violations.append((named, (
                "%s() decides a path it writes (%s) and no table classifies it "
                "- add a PLAN_WRITERS row with the case proving it reads the "
                "plan behind the index lock, or an OTHER_WRITERS row saying "
                "what it writes%s" % (
                    owner, lines,
                    "; it LOOKS like a plan writer: its written path is named "
                    "%s" % ("/".join(hint),) if hint else ""))))
            continue
        if len(classes) > 1:
            violations.append((named, "%s() is in %s at once - a writer is in "
                                      "exactly one class" % (
                                          owner, " and ".join(classes))))
        row = plan.get(key)
        if row is not None:
            # A plan row covers the callees it names and no other: a write
            # added through another callee - a bare primitive included - is
            # red here. A second write through a named callee is covered: each
            # callee a plan row names is a locked mechanism.
            patterns = row[2] if isinstance(row[2], tuple) else (row[2],)
            stray = [site for site in sites if not any(
                fnmatch.fnmatchcase(site[1], p) for p in patterns)]
            if stray:
                violations.append((named, (
                    "PLAN_WRITERS row for %s() says it writes through %s, and %s "
                    "does not - the row describes code that is not there"
                    % (owner, " or ".join(patterns),
                       ", ".join("line %d via %s" % s for s in stray[:3])))))
            problem = _pw_case_problem(repo, row, key in seen["doors"], labels_of)
            if problem:
                violations.append((named, "PLAN_WRITERS row for %s() %s, so "
                                          "nothing proves it" % (owner, problem)))
        row = other.get(key)
        if row is not None:
            violations.extend((named, w) for w in _pw_other_problems(
                owner, row, sites, seen["ties"].get(key, ())))
    live = set((named, owner) for named, owner, _s, _h in found)
    for label, rows, reason_at in (("PLAN_WRITERS", plan_table, 4),
                                   ("OTHER_WRITERS", other_table, 3)):
        for row in rows:
            if len((row[reason_at] or "").strip()) < _MIN_WRITER_REASON:
                violations.append((row[0], (
                    "%s row for %s() has no reason - fewer than %d characters "
                    "is a label" % (label, row[1], _MIN_WRITER_REASON))))
            if (row[0], row[1]) not in live and row[0] not in unreadable:
                violations.append((row[0], (
                    "%s row for %s() names no function that decides a written "
                    "path, so the row is a claim about code nobody wrote"
                    % (label, row[1]))))
    return violations


# --- owner evidence: every reader held to one table ----------------------------
# The module that owns the table, the table's name, and the predicate a reader
# asks. Spelled here once; `_journal_io.py` is where each is defined.
OWNER_TABLE_MODULE = "_journal_io"
OWNER_TABLE_NAME = "OWNER_EVIDENCE"
OWNER_PREDICATE = "owner_row"
_OWNER_KIND_WORD = "owner"


def _row_field_read(node, field):
    """Whether `node` reads `field` off a row: `x.get("<field>")`,
    `x["<field>"]`, or either inside `str(... or ...)`."""
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) \
            and node.func.id == "str" and node.args:
        inner = node.args[0]
        if isinstance(inner, ast.BoolOp) and inner.values:
            inner = inner.values[0]
        return _row_field_read(inner, field)
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) \
            and node.func.attr == "get" and node.args \
            and isinstance(node.args[0], ast.Constant) \
            and node.args[0].value == field:
        return True
    if isinstance(node, ast.Subscript):
        key = node.slice
        if isinstance(key, ast.Index):                 # Python 3.8's spelling
            key = key.value
        return isinstance(key, ast.Constant) and key.value == field
    return False


def _module_strings(tree):
    """{NAME: frozenset of strings} for every module-level assignment of a
    string, or of a tuple, list or set of strings and such names, in order."""
    out = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 \
                and isinstance(node.targets[0], ast.Name):
            got = _strings_of(node.value, out, {}, {})
            if got is not None:
                out[node.targets[0].id] = got
    return out


def _import_aliases(tree):
    """{bound name: module basename} for every `import X` / `import X as Y`."""
    out = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                out[alias.asname or alias.name] = alias.name
    return out


def _strings_of(node, consts, aliases, modules):
    """The frozenset of strings `node` names, or None when it cannot be read:
    a literal, a tuple/list/set of them, a module-level name of this file, or
    `<imported module>.<NAME>` of a scanned module."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return frozenset([node.value])
    if isinstance(node, (ast.Tuple, ast.List, ast.Set)):
        parts = [_strings_of(e, consts, aliases, modules) for e in node.elts]
        if any(p is None for p in parts):
            return None
        return frozenset().union(*parts) if parts else frozenset()
    if isinstance(node, ast.Name):
        return consts.get(node.id)
    if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
        held = modules.get(aliases.get(node.value.id, ""))
        return held["consts"].get(node.attr) if held else None
    return None


def _owner_table(tree):
    """`({action: (via, (reader, ...))}, None)` read off the module-level
    OWNER_TABLE_NAME dict literal of `tree`, or `(None, why)`."""
    for node in tree.body:
        if not (isinstance(node, ast.Assign) and len(node.targets) == 1
                and isinstance(node.targets[0], ast.Name)
                and node.targets[0].id == OWNER_TABLE_NAME):
            continue
        if not isinstance(node.value, ast.Dict):
            return None, "%s is not a dict literal" % (OWNER_TABLE_NAME,)
        table = {}
        for key, value in zip(node.value.keys, node.value.values):
            ok = (isinstance(key, ast.Constant) and isinstance(key.value, str)
                  and isinstance(value, ast.Tuple) and len(value.elts) == 2
                  and isinstance(value.elts[0], ast.Constant)
                  and isinstance(value.elts[1], ast.Tuple)
                  and all(isinstance(r, ast.Constant) and isinstance(r.value, str)
                          for r in value.elts[1].elts))
            if not ok:
                return None, ("a row of %s is not `\"action\": (\"via\", "
                              "(\"module.function\", ...))`" % (OWNER_TABLE_NAME,))
            table[key.value] = (value.elts[0].value,
                                tuple(r.value for r in value.elts[1].elts))
        return table, None
    return None, "%s defines no %s" % (OWNER_TABLE_MODULE, OWNER_TABLE_NAME)


def _owner_units(tree):
    """[(function name, own nodes)] for every def at any depth: a nested def is
    a unit of its own, a lambda is read with the def around it."""
    units = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            own, stack = [], list(ast.iter_child_nodes(node))
            while stack:
                cur = stack.pop()
                if isinstance(cur, (ast.FunctionDef, ast.AsyncFunctionDef,
                                    ast.ClassDef)):
                    continue
                own.append(cur)
                stack.extend(ast.iter_child_nodes(cur))
            units.append((node.name, own))
    return units


def _module_literals(tree):
    """{NAME: value node} for every module-level single-name assignment."""
    return dict((node.targets[0].id, node.value) for node in tree.body
                if isinstance(node, ast.Assign) and len(node.targets) == 1
                and isinstance(node.targets[0], ast.Name))


def _flat(shape):
    """Every string a shape (`_literal_shape`) holds, as one frozenset."""
    if shape is None:
        return frozenset()
    if shape[0] == "set":
        return shape[1]
    if shape[0] == "dict":
        return shape[1] | _flat(shape[2])
    return frozenset().union(*[_flat(part) for part in shape[1]]) \
        if shape[1] else frozenset()


def _merged_shape(shapes):
    """One shape for a value that may be any of `shapes`: position by position
    when every one is a tuple of one length, else every string they hold."""
    shapes = [sh for sh in shapes if sh is not None]
    if not shapes:
        return None
    if all(sh[0] == "tuple" for sh in shapes) \
            and len(set(len(sh[1]) for sh in shapes)) == 1:
        return ("tuple", [_merged_shape([sh[1][i] for sh in shapes])
                          for i in range(len(shapes[0][1]))])
    return ("set", frozenset().union(*[_flat(sh) for sh in shapes]))


def _literal_shape(node, mod, modules, depth=0):
    """The shape of a literal: `("set", strings)` for a string or a name of
    strings, `("tuple", [shape, ...])` for a tuple or list, `("dict", keys,
    value shape)` for a dict; None when it cannot be read. A module-level name
    is read through to its literal, in this module or an imported one."""
    if depth > 6 or node is None:
        return None
    if isinstance(node, ast.Dict):
        keys = _strings_of(ast.Tuple(elts=[k for k in node.keys if k is not None],
                                     ctx=ast.Load()),
                           mod["consts"], mod["aliases"], modules)
        return ("dict", keys or frozenset(), _merged_shape(
            [_literal_shape(v, mod, modules, depth + 1) for v in node.values]))
    if isinstance(node, (ast.Tuple, ast.List)):
        return ("tuple", [_literal_shape(e, mod, modules, depth + 1)
                          for e in node.elts])
    if isinstance(node, ast.Name) and node.id in mod["literals"] \
            and node.id not in mod["consts"]:
        return _literal_shape(mod["literals"][node.id], mod, modules, depth + 1)
    if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
        held = modules.get(mod["aliases"].get(node.value.id, ""))
        if held and node.attr in held["literals"] \
                and node.attr not in held["consts"]:
            return _literal_shape(held["literals"][node.attr], held, modules,
                                  depth + 1)
    got = _strings_of(node, mod["consts"], mod["aliases"], modules)
    return ("set", got) if got is not None else None


def _value_shape(node, mod, modules, local):
    """The shape of the value `node` evaluates to inside a function: a
    subscript or `.get` of a table yields one of its values, a name bound
    earlier in the function yields its shape."""
    if isinstance(node, ast.Name) and node.id in local:
        return local[node.id]
    if isinstance(node, ast.Subscript):
        table = _value_shape(node.value, mod, modules, local)
        return table[2] if table and table[0] == "dict" else None
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) \
            and node.func.attr == "get":
        table = _value_shape(node.func.value, mod, modules, local)
        return table[2] if table and table[0] == "dict" else None
    return _literal_shape(node, mod, modules)


def _iterated_shape(node, mod, modules, local):
    """The shape of each item iterating `node` yields: a dict's keys, its
    `.values()`, its `.items()` as `(key, value)`, a tuple's elements."""
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) \
            and node.func.attr in ("items", "values", "keys") and not node.args:
        table = _value_shape(node.func.value, mod, modules, local)
        if not table or table[0] != "dict":
            return None
        return {"keys": ("set", table[1]), "values": table[2],
                "items": ("tuple", [("set", table[1]), table[2]])}[node.func.attr]
    table = _value_shape(node, mod, modules, local)
    if table and table[0] == "dict":
        return ("set", table[1])
    if table and table[0] == "tuple":
        return _merged_shape(table[1])
    return table


def _bind_shape(target, shape, local):
    """Bind the names of an assignment or loop `target` to their shapes."""
    if shape is None:
        return
    if isinstance(target, ast.Name):
        local[target.id] = shape
    elif isinstance(target, (ast.Tuple, ast.List)) and shape[0] == "tuple" \
            and len(shape[1]) == len(target.elts):
        for elt, part in zip(target.elts, shape[1]):
            _bind_shape(elt, part, local)


def _table_bound_names(fn, mod, modules, actions):
    """{name} bound inside `fn` - nested defs included, since a closure reads
    them - to a value that can be an owner-evidence action of `actions`: a
    table's key, a value unpacked from a table's row, a constant."""
    local = {}
    for node in ast.walk(fn):
        if isinstance(node, ast.Assign) and len(node.targets) == 1:
            _bind_shape(node.targets[0],
                        _value_shape(node.value, mod, modules, local), local)
        elif isinstance(node, (ast.For, ast.comprehension)):
            _bind_shape(node.target,
                        _iterated_shape(node.iter, mod, modules, local), local)
    return set(name for name, shape in local.items()
               if shape[0] != "dict" and _flat(shape) & actions)


def _parents(tree):
    """{id(node): parent} over the whole of `tree`."""
    return dict((id(child), parent) for parent in ast.walk(tree)
                for child in ast.iter_child_nodes(parent))


def _in_test(node, parents):
    """Whether the value of `node` decides: it is - through any `and`, `or`
    and `not` around it - an if, while or assert test, a conditional
    expression's test, a comprehension's condition, the body of a lambda (a
    filter's predicate), a returned value, or the element of a generator
    `any`/`all` is asked of."""
    cur, par = node, parents.get(id(node))
    while isinstance(par, ast.BoolOp) or (isinstance(par, ast.UnaryOp)
                                          and isinstance(par.op, ast.Not)):
        cur, par = par, parents.get(id(par))
    if isinstance(par, (ast.If, ast.While, ast.IfExp, ast.Assert)):
        return par.test is cur
    if isinstance(par, ast.comprehension):
        return any(cond is cur for cond in par.ifs)
    if isinstance(par, ast.Lambda):
        return par.body is cur
    if isinstance(par, ast.Return):
        return True
    if isinstance(par, ast.GeneratorExp) and par.elt is cur:
        call = parents.get(id(par))
        return isinstance(call, ast.Call) and _call_name(call) in ("any", "all") \
            and _in_test(call, parents)
    return False


def _ask_fault(call, own, parents):
    """Why an `owner_row` call decides nothing, or None when it decides: its
    row is a literal, its result is discarded, or it is neither in a test
    position nor assigned to a name one is read in (`_in_test`)."""
    if call.args and isinstance(call.args[0], ast.Dict):
        return "asks %s of a literal row, which is no row of the trail" % (
            OWNER_PREDICATE,)
    if _in_test(call, parents):
        return None
    par = parents.get(id(call))
    if isinstance(par, ast.Expr):
        return "asks %s and discards the answer" % (OWNER_PREDICATE,)
    if isinstance(par, ast.Assign) and len(par.targets) == 1 \
            and isinstance(par.targets[0], ast.Name):
        name = par.targets[0].id
        if any(isinstance(n, ast.Name) and n.id == name
               and isinstance(n.ctx, ast.Load) and _in_test(n, parents)
               for n in own):
            return None
    return "asks %s where its answer decides nothing" % (OWNER_PREDICATE,)


def _outer_defs(tree):
    """Every def no other def encloses - a method counts as one."""
    out, stack = [], list(ast.iter_child_nodes(tree))
    while stack:
        node = stack.pop()
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            out.append(node)
        else:
            stack.extend(ast.iter_child_nodes(node))
    return out


def _action_compares(fn):
    """[(Compare, {name})] for every comparison inside `fn` that reads a row's
    action against one or more bare names - alone or in a literal tuple, list
    or set."""
    out = []
    for node in ast.walk(fn):
        if not isinstance(node, ast.Compare):
            continue
        sides = [node.left] + list(node.comparators)
        if not any(_row_field_read(side, "action") for side in sides):
            continue
        names = set()
        for side in sides:
            parts = [side] if isinstance(side, ast.Name) else list(
                side.elts) if isinstance(side, (ast.Tuple, ast.List, ast.Set)) \
                else []
            names.update(p.id for p in parts if isinstance(p, ast.Name))
        if names:
            out.append((node, names))
    return out


def owner_evidence_drift(script_dir=None, hooks_dir=None):
    """(file, what) for every reader of owner evidence the table does not hold,
    and every table row no reader honours.

    WHAT IT HOLDS. A journal row some readers honour as the owner's own decision
    - a high-risk confirmation, a standing grant, the word the owner typed at a
    drive stop - is a row a model session must not be able to write, and one
    table says which rows those are: `_journal_io.OWNER_EVIDENCE`, each action
    with its one writer's via and the functions that read it
    (`module.function`). The append refuses each to every other writer; what
    this lint holds is the reading side, read off the code:

      * a function that asks `owner_row` is named as a reader by some row, and
        every action it names there that can be read is a row of the table - a
        new reader of a new kind of owner evidence needs its row;
      * a function that compares a row's action against a table action asks
        `owner_row` too, so no reader counts a row by its action alone, which
        is what let any writer's row through;
      * no function outside `_journal_io` compares an actor's kind against the
        owner word by hand - `owner_row` is where that is read;
      * every row names a reader, every reader it names is defined once in the
        scanned tree, and each asks `owner_row`;
      * the ask decides: `owner_row` sits in a test (`_in_test`) or is assigned
        to a name read in one, so a call whose answer is discarded, or one
        asked of a literal row, is a finding - and only such a call counts as
        asking for the rule above about comparing a table action;
      * a row's action compared by hand with a name bound inside the function
        from owner-evidence actions - a table's key, or the position of a table
        row unpacked at run time that holds one (`_table_bound_names`) - is a
        finding anywhere but `owner_row` itself: the one place an
        owner-evidence action is told apart is the predicate that reads its
        writer too.

    WHAT IT CANNOT SEE. Which rows are the owner's decision is a judgement, and
    this lint holds that judgement once it is made - a table row, or a call to
    `owner_row` - to every reader; it cannot make it. A new function that
    trusts a row of an action the table does not name, by that action alone and
    without asking `owner_row`, looks to this lint like any bookkeeping reader
    of the trail (the drive's re-open rows, the commit rows a sign-off counts),
    and reading every such comparison as owner evidence would report those
    honest readers. The append is the other half: it refuses the owner kind on
    any action outside the table, so a row no table entry names can never say
    the owner wrote it. A comparison against a name the scan cannot resolve - a
    parameter, a value unpacked from anything but a literal table of the
    scanned tree, a table reached through a dynamic load - is not read either.

    A tree whose table cannot be read is reported as blind, not clean.
    """
    script_dir = script_dir or _output.SCRIPTS_DIR
    hooks_dir = hooks_dir if hooks_dir is not None else _output.HOOKS_DIR
    modules, out = {}, []
    for rel, kind, path in _real_source_files(script_dir, hooks_dir):
        named = "%s/%s" % (kind, rel)
        try:
            _src, tree = _output_lints.parsed_source(path, rel)
        except (OSError, UnicodeDecodeError, SyntaxError) as exc:
            out.append((named, "cannot be read for owner-evidence readers "
                               "(%s)" % (type(exc).__name__,)))
            continue
        base = os.path.splitext(os.path.basename(rel))[0]
        if base in modules:
            out.append((named, "shares the basename %s with %s, so a reader "
                               "named by it is ambiguous"
                        % (base, modules[base]["named"])))
            continue
        modules[base] = {"named": named, "tree": tree,
                         "consts": _module_strings(tree),
                         "aliases": _import_aliases(tree),
                         "literals": _module_literals(tree)}
    home = modules.get(OWNER_TABLE_MODULE)
    table, why = (_owner_table(home["tree"]) if home
                  else (None, "no %s.py is in the scanned tree"
                        % (OWNER_TABLE_MODULE,)))
    if table is None:
        return out + [("<tree>", "%s - this rule is blind, not clean" % (why,))]
    readers = {}
    for action, (_via, names) in table.items():
        if not names:
            out.append((home["named"], "%s row %r names no reader, so nothing "
                                       "honours it" % (OWNER_TABLE_NAME, action)))
        for name in names:
            readers.setdefault(name, []).append(action)
    asking = set()
    for base in sorted(modules):
        mod = modules[base]
        parents = None
        for fn, own in _owner_units(mod["tree"]):
            where = "%s.%s" % (base, fn)
            asks, compared, kinds, deciding = [], [], [], []
            for node in own:
                if isinstance(node, ast.Call) and _call_name(node) == OWNER_PREDICATE:
                    asks.append((node.lineno, _strings_of(
                        node.args[1], mod["consts"], mod["aliases"], modules)
                        if len(node.args) > 1 else None))
                    parents = parents or _parents(mod["tree"])
                    fault = _ask_fault(node, own, parents)
                    if fault is None:
                        deciding.append(node.lineno)
                    else:
                        out.append((mod["named"], "line %d: %s %s, so no row "
                                    "is held to its writer by it"
                                    % (node.lineno, where, fault)))
                if not isinstance(node, ast.Compare):
                    continue
                sides = [node.left] + list(node.comparators)
                for field, sink in (("action", compared), ("kind", kinds)):
                    if any(_row_field_read(s, field) for s in sides):
                        for s in sides:
                            got = _strings_of(s, mod["consts"], mod["aliases"],
                                              modules)
                            if got:
                                sink.append((node.lineno, got))
            if asks:
                asking.add(where)
                if where not in readers:
                    out.append((mod["named"], "line %d: %s asks %s and no %s row "
                                "names it as a reader - a reader of owner evidence "
                                "the table does not hold"
                                % (asks[0][0], where, OWNER_PREDICATE,
                                   OWNER_TABLE_NAME)))
                for line, names in asks:
                    for action in sorted((names or frozenset()) - set(table)):
                        out.append((mod["named"], "line %d: %s asks %s for %r, "
                                    "which %s does not hold"
                                    % (line, where, OWNER_PREDICATE, action,
                                       OWNER_TABLE_NAME)))
            for line, names in compared:
                held = sorted(names & set(table))
                if held and not deciding:
                    out.append((mod["named"], "line %d: %s reads owner-evidence "
                                "action %s by name without asking %s, so a row any "
                                "writer appended would count"
                                % (line, where, ", ".join(held), OWNER_PREDICATE)))
            for line, names in kinds:
                if _OWNER_KIND_WORD in names and base != OWNER_TABLE_MODULE:
                    out.append((mod["named"], "line %d: %s compares an actor kind "
                                "with %r by hand - %s is where the owner's writer "
                                "is read" % (line, where, _OWNER_KIND_WORD,
                                             OWNER_PREDICATE)))
    for base in sorted(modules):
        mod = modules[base]
        for fn in _outer_defs(mod["tree"]):
            if base == OWNER_TABLE_MODULE and fn.name == OWNER_PREDICATE:
                continue
            compares = _action_compares(fn)
            bound = _table_bound_names(fn, mod, modules, set(table)) \
                if compares else set()
            for node, names in compares:
                names = sorted(names & bound)
                if names:
                    out.append((mod["named"], "line %d: %s.%s compares a row's "
                                "action with %s, bound from owner-evidence "
                                "actions, outside %s - ask %s of the row "
                                "instead, so its writer is read"
                                % (node.lineno, base, fn.name, ", ".join(names),
                                   OWNER_PREDICATE, OWNER_PREDICATE)))
    for name in sorted(readers):
        if name not in asking:
            base, _dot, fn = name.partition(".")
            defined = base in modules and any(
                unit == fn for unit, _own in _owner_units(modules[base]["tree"]))
            out.append((home["named"], "%s row %s names reader %s, %s"
                        % (OWNER_TABLE_NAME, ", ".join(sorted(readers[name])),
                           name, "which does not ask %s" % (OWNER_PREDICATE,)
                           if defined else "which the scanned tree does not "
                           "define")))
    return out


# --- rendering ----------------------------------------------------------------
def render(script_dir=None, layers=None):
    """A deterministic module map: every layer, its members, each member's STATIC
    out-edges. Printed by `_deps.py --render` and committed nowhere - the guide
    points at the command, so an import change obliges no edit to it.

    Two calls on an unchanged tree must be byte-identical: `LAYERS`' own tuple
    order for layers, a sorted() member list within a layer, sorted() edges per
    member.

    STATIC ONLY, AND THAT IS A KNOWN GAP, NOT A JUDGEMENT. `layer_violations()` reads
    the whole graph (see `import_graph`); this map still draws only the `import`
    edges. Adding the runtime edges is a change to this function alone now that no
    committed copy has to agree with it; `render_index()` already names a
    runtime-loaded module's importers.
    """
    layers = layers if layers is not None else LAYERS
    static, _runtime, broken = _scan_edges(script_dir)
    out_edges = {}
    for importer, imported in sorted(static):
        out_edges.setdefault(importer, []).append(imported)

    lines = ["module map (%d layers, generated by _deps.py --render)" % len(layers)]
    for i, members in enumerate(layers):
        lines.append("")
        lines.append("L%d:" % i)
        for name in sorted(members):
            outs = sorted(out_edges.get(name, ()))
            if outs:
                lines.append("  %s -> %s" % (name, ", ".join(outs)))
            else:
                lines.append("  %s" % name)
    if broken:
        lines.append("")
        lines.append("UNPARSEABLE:")
        for name in sorted(broken):
            lines.append("  %s" % name)
    return "\n".join(lines) + "\n"


# --- guide drift --------------------------------------------------------------
# The guide lives at the repo root. Counted off `_output.REPO_ROOT` rather than by
# three `..` segments from this file's own directory: the count WAS this module's
# depth written down, and it was wrong the moment the file moved.
_GUIDE_REL_PATH = "PLUGIN-BUILD-GUIDE.md"


def _guide_path(guide_path=None):
    if guide_path is not None:
        return guide_path
    return os.path.join(_output.REPO_ROOT, _GUIDE_REL_PATH)


def _fenced_block_after(text, heading):
    """The content of the first fenced code block after `heading`, or None.

    `None` distinguishes "no such heading" from "heading present, no fence" -
    a caller names each one differently. Callers get either a string (the
    block content, without the fence lines) or `None`; `(block_text, "missing
    fence")` is NOT the shape.
    """
    idx = text.find(heading)
    if idx == -1:
        return None
    rest = text[idx + len(heading):]
    fence_start = rest.find("```")
    if fence_start == -1:
        return None
    after_open = rest[fence_start + 3:]
    nl = after_open.find("\n")
    if nl == -1:
        return None
    after_open = after_open[nl + 1:]
    fence_end = after_open.find("```")
    if fence_end == -1:
        return None
    return after_open[:fence_end]


# --- the module index: printed, never committed ----------------------------------
# WHY THIS IS A COMMAND AND NOT A SECOND FENCE IN THE GUIDE. The facts about a module
# that its source states by itself - its layer, whether it is an entry point, whether
# its suite exists, who imports it - change whenever ANY module's imports change. A
# committed block holding them is stale after every such task, so each of those tasks
# must edit, and declare, the guide - which is what the module map's committed fence
# did until it became a command too (`render()`). Printed on demand it cannot drift,
# and so needs no drift lint, follower or rewrite. NOT DERIVED HERE, AND WHY: public names (one
# line per module cannot hold them) and an entry's usage line (a string the script
# builds at run time rather than a fact of the source).
def _suite_name(module):
    """The suite file a module owes: `a-b` -> `test_a_b.py`, `_x` -> `test__x.py`."""
    return "test_%s.py" % module.replace("-", "_")


def render_index(script_dir=None, layers=None, tests_dir=None):
    """A deterministic one-line-per-module index: layer, entry point or
    importable helper, whether `tests/<suite>` exists, and every module that
    imports or runtime-loads it (the graph `layer_violations` judges, so a
    `_loader` load counts as an importer). Sorted by name, importers sorted;
    two calls on an unchanged tree are byte-identical.

    A module `layers` does not place is printed as `unplaced` - that is the
    fact, and `layer_violations` is the verdict on it."""
    layers = layers if layers is not None else LAYERS
    tests_dir = tests_dir if tests_dir is not None else _output.TESTS_DIR
    modules, _collisions = _module_files(script_dir or _output.SCRIPTS_DIR)
    edges, broken = import_graph(script_dir)
    importers = {}
    for importer, imported in edges:
        importers.setdefault(imported, []).append(importer)
    lines = ["module index (%d modules, generated by _deps.py --render-index)"
             % len(modules), ""]
    for name in sorted(modules):
        layer = _layer_of(name, layers)
        lines.append("%s  %s  %s  %s  imported by: %s" % (
            name,
            "unplaced" if layer is None else "L%d" % layer,
            "entry" if "-" in name else "module",
            "suite" if os.path.isfile(os.path.join(tests_dir, _suite_name(name)))
            else "no-suite",
            ", ".join(sorted(importers.get(name, ()))) or "none"))
    if broken:
        lines.extend(["", "UNPARSEABLE:"] + ["  %s" % rel for rel in sorted(broken)])
    return "\n".join(lines) + "\n"


# The hooks rule, as the guide has to state it. Two halves, and the second is the
# one that went stale: the required sentence ALONE sat happily beside a paragraph
# that then carved an allowance out of it ("One known pre-existing exception
# (`hooks/_config.py`'s guarded `import _manifest_io`) is named rather than papered
# over"), so the guide went on describing an exception for as long as it took
# somebody to notice. A rule and its exception in prose are two statements, and
# only one of them was ever checked.
# Scoped to one SENTENCE (`[^.]*` spans no full stop), so the paragraph may still
# recount what the exception was and why it went - which the guide does. A rewrite
# that puts "exception" back in the same sentence as the file goes red, and that is
# the right answer: it is the shape the stale claim had.
_GUIDE_HOOKS_RULE = "hooks/ may import nothing from scripts/ at all"
_GUIDE_HOOKS_EXCUSE = re.compile(
    r"exception[^.]*hooks/_config\.py|hooks/_config\.py[^.]*exception", re.I)


def hooks_rule_drift(guide_path=None):
    """[(guide-relative-path, problem), ...] - the guide against the rule this
    module actually enforces for hooks/.

    The "a doc must match the code's own statement" pattern, aimed at a claim
    that stays hand-written: there is no allow-list here any more, so no
    document may describe one."""
    path = _guide_path(guide_path)
    rel = "PLUGIN-BUILD-GUIDE.md" if guide_path is None else path
    try:
        with open(path, "r", encoding="utf-8") as fh:
            text = fh.read()
    except (OSError, UnicodeDecodeError) as exc:
        return [(rel, "unreadable: %s" % exc)]
    out = []
    if _GUIDE_HOOKS_RULE not in text:
        out.append((rel, "does not state the hooks rule as %r"
                    % _GUIDE_HOOKS_RULE))
    hit = _GUIDE_HOOKS_EXCUSE.search(text)
    if hit:
        out.append((rel, "still describes an exception to it, and there is none: "
                    "%r" % hit.group(0)[:90]))
    return out


# --- explorer_contract_drift: agent contract vs its fallback restatement -------
# `/audit:init` spawns `audit:audit-explorer` and parses a JSON array back, and the
# SHAPE of one element is written by hand in two places: the agent's own contract
# (`agents/audit-explorer.md`) and a restatement in `commands/init.md`, carried
# because that file's fallback path tells the orchestrator to inline the rules when
# the agent type is unavailable on an older Claude Code. A repo-wide search for the
# field names across every `.py` this repo keeps returns the two prose files and no
# code at all - nothing reads either one, so a field added to one copy and not the
# other ships silently, and the fallback half of a fan-out gets a different contract
# from the half that took the real agent.
#
# ANCHORED ON THE PROSE, NOT ON A LINE NUMBER. The two files state the identical
# field list in two different shapes - a raw multi-line JSON-ish object in the
# agent's own voice, one backtick-wrapped line in the command's - so the parse
# finds the "Return format" wording common to both and then the first BALANCED
# `{...}` block that follows it, brace-depth tracked rather than "first `}`",
# because the block nests one object inside `coupledPaths` and a naive scan would
# stop there.
#
# A FIELD NAME AND A VALUE ARE TOLD APART STRUCTURALLY, not by a hand-kept list of
# which quoted string is which. Every field name in this contract is a bare
# identifier (`title`, `coupledPaths`, `shared`); every value carries a character
# no identifier can (`"low|med|high"`, `"<dimension>"`, `"path[:lines]"`, a whole
# sentence with spaces and commas) - so "an identifier-shaped quoted string that is
# not the value half of a `key: value` pair" is the whole rule, and it survives a
# reflow that a line-based diff would not.
_EXPLORER_CONTRACT_ANCHOR = "Return format"
# The value half first, so `finditer` consumes `: "value"` whole and the bare-field
# alternative below never gets an independent shot at the same characters - which
# matters only when a value happens to be identifier-shaped; today none of them are,
# and the guard is here so that stays true rather than assumed.
_EXPLORER_FIELD_TOKEN_RE = re.compile(
    r':\s*"[A-Za-z_][A-Za-z0-9_]*"|"([A-Za-z_][A-Za-z0-9_]*)"')


def _balanced_brace_block(text, anchor):
    """The first brace-balanced `{...}` block after `anchor`, or (None, problem).

    Balance-tracked rather than "up to the first `}`": the explorer contract nests
    one object inside `coupledPaths`, so the first `}` in the text closes THAT
    object, one level short of the outer one this needs.
    """
    idx = text.find(anchor)
    if idx == -1:
        return None, ("does not contain the anchor phrase %r, so its return "
                      "contract cannot be located" % (anchor,))
    start = text.find("{", idx)
    if start == -1:
        return None, ("the anchor phrase %r is present but no `{` follows it, so "
                      "no JSON-ish block could be located" % (anchor,))
    depth = 0
    for i in range(start, len(text)):
        ch = text[i]
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return text[start:i + 1], None
    return None, ("the block starting at the `{` after %r never closes, so its "
                  "fields cannot be extracted" % (anchor,))


def _contract_field_names(block):
    """The set of field names in one brace-balanced contract block.

    Flat, not nested by parent: both files nest `coupledPaths` the same way, so a
    flat set already tells the two apart the moment either side adds, drops or
    misspells a field anywhere in the object.
    """
    return set(m.group(1) for m in _EXPLORER_FIELD_TOKEN_RE.finditer(block)
              if m.group(1))


def explorer_contract_drift(agent_path=None, init_path=None):
    """[(file, problem), ...] - the explorer's return-contract field list, the
    agent's own doc against `commands/init.md`'s fallback restatement of it.

    FAILS LOUDLY RATHER THAN COMPARING TWO EMPTY SETS. A file whose contract block
    could not be located, or whose block parsed to no field names at all, is
    reported by name and the comparison stops there - two empty sets agreeing is
    exactly the silent pass this lint exists to prevent, not a clean answer about a
    tree with no drift in it.
    """
    agent = agent_path if agent_path is not None else os.path.join(
        _output.PLUGIN_ROOT, "agents", "audit-explorer.md")
    agent_rel = ("plugins/audit/agents/audit-explorer.md" if agent_path is None
                else agent_path)
    init = init_path if init_path is not None else os.path.join(
        _output.PLUGIN_ROOT, "commands", "init.md")
    init_rel = "plugins/audit/commands/init.md" if init_path is None else init_path

    sides = []
    for label, path in ((agent_rel, agent), (init_rel, init)):
        try:
            with open(path, "r", encoding="utf-8") as fh:
                text = fh.read()
        except (OSError, UnicodeDecodeError) as exc:
            return [(label, "unreadable: %s" % exc)]
        block, problem = _balanced_brace_block(text, _EXPLORER_CONTRACT_ANCHOR)
        if problem is not None:
            return [(label, problem)]
        fields = _contract_field_names(block)
        if not fields:
            return [(label, "its return-contract block parsed to no field names "
                     "at all, so nothing here can be compared against the other "
                     "copy")]
        sides.append((label, fields))

    (agent_label, agent_fields), (init_label, init_fields) = sides
    out = []
    only_agent = sorted(agent_fields - init_fields)
    only_init = sorted(init_fields - agent_fields)
    if only_agent:
        out.append((init_label, "missing field(s) %s that %s's return contract "
                    "carries" % (", ".join(only_agent), agent_label)))
    if only_init:
        out.append((agent_label, "missing field(s) %s that %s's return contract "
                    "carries" % (", ".join(only_init), init_label)))
    return out


# --- submit_ending_drift: an agent that files through submit ends on it ------------
# A sub-agent's return reaches the drive only through `drive-phase.py submit`; a
# return printed as the final message is read by nobody. Reviewers did exactly
# that while their definition closed on a sentence ABOUT the submit with no
# command in it, so the rule is about where the definition ends: its last fenced
# block carries the submit, no heading or further block follows it, and after it
# the definition says - in the brief writer's own words, read from
# `audit-lookup.py`'s `PRINTED_FILES_NOTHING` so the two surfaces share one
# home - that a printed return files nothing. Which agents file through submit
# is derived from the text: every definition naming the command.
_SUBMIT_COMMAND = "drive-phase.py submit"
_BRIEF_WRITER = ("status", "audit-lookup.py")
_PRINTED_CONSTANT = "PRINTED_FILES_NOTHING"


def printed_files_nothing(writer_path=None):
    """The brief writer's `PRINTED_FILES_NOTHING` string literal, or None when
    the file cannot be read or assigns no such string at module level."""
    path = writer_path if writer_path is not None else os.path.join(
        _output.SCRIPTS_DIR, *_BRIEF_WRITER)
    try:
        with open(path, "r", encoding="utf-8") as fh:
            tree = ast.parse(fh.read())
    except (OSError, UnicodeDecodeError, SyntaxError):
        return None
    for node in tree.body:
        if (isinstance(node, ast.Assign) and len(node.targets) == 1
                and isinstance(node.targets[0], ast.Name)
                and node.targets[0].id == _PRINTED_CONSTANT
                and isinstance(node.value, ast.Constant)
                and isinstance(node.value.value, str)):
            return node.value.value
    return None


def _agents_dir(path=None):
    return path if path is not None else os.path.join(_output.PLUGIN_ROOT,
                                                      "agents")


def _agent_texts(agents_dir):
    """`([(basename, text)], problem)` - every `.md` definition, sorted; the
    problem when the directory or a file cannot be read."""
    try:
        names = sorted(n for n in os.listdir(agents_dir) if n.endswith(".md"))
    except OSError as exc:
        return [], "unreadable: %s" % (exc,)
    out = []
    for name in names:
        try:
            with open(os.path.join(agents_dir, name), "r",
                      encoding="utf-8") as fh:
                out.append((name, fh.read()))
        except (OSError, UnicodeDecodeError) as exc:
            return out, "%s unreadable: %s" % (name, exc)
    return out, None


def submit_filing_agents(agents_dir=None):
    """The basenames of the agent definitions naming `drive-phase.py submit` -
    the ones whose return the submit files - sorted."""
    texts, _problem = _agent_texts(_agents_dir(agents_dir))
    return [name for name, text in texts if _SUBMIT_COMMAND in text]


def _fences(lines):
    """`[(open, close)]` line indices of each fenced block, in order; an
    unclosed fence runs to the end."""
    spans, start = [], None
    for i, line in enumerate(lines):
        if not line.startswith("```"):
            continue
        if start is None:
            start = i
        else:
            spans.append((start, i))
            start = None
    if start is not None:
        spans.append((start, len(lines) - 1))
    return spans


def _ending_problems(text, warning):
    """The problems with how one filing definition ends, in words."""
    lines = text.splitlines()
    spans = _fences(lines)
    if not spans or not any(_SUBMIT_COMMAND in ln
                            for ln in lines[spans[-1][0]:spans[-1][1] + 1]):
        return ["names `%s` but its last fenced block does not carry it - no "
                "fenced block hands the sub-agent the command to run"
                % (_SUBMIT_COMMAND,)]
    rest = lines[spans[-1][1] + 1:]
    found = []
    heads = [ln for ln in rest if ln.startswith("#")]
    if heads:
        found.append("a section comes after the filing block (%r), so the "
                     "definition does not end on it" % (heads[0],))
    if warning not in "\n".join(rest):
        found.append("no sentence after the filing block says a printed "
                     "return files nothing (%r)" % (warning,))
    return found


def submit_ending_drift(agents_dir=None, writer_path=None):
    """[(file, problem), ...] - each agent definition that files its return
    through `drive-phase.py submit` and does not end on that command.

    FAILS LOUDLY on a directory that cannot be read, a brief writer whose
    warning cannot be read, and a directory where no definition names the
    submit: each is one finding, never an empty, agreeing answer."""
    texts, problem = _agent_texts(_agents_dir(agents_dir))
    if problem is not None:
        return [(_agents_dir(agents_dir), problem)]
    warning = printed_files_nothing(writer_path)
    if warning is None:
        return [(writer_path or "/".join(_BRIEF_WRITER),
                 "assigns no `%s` string, so the warning a filing agent "
                 "must carry cannot be read" % (_PRINTED_CONSTANT,))]
    filing = [(name, text) for name, text in texts if _SUBMIT_COMMAND in text]
    if not filing:
        return [(_agents_dir(agents_dir), "no agent definition names `%s`, so "
                 "the rule read nothing" % (_SUBMIT_COMMAND,))]
    return [(name, p) for name, text in filing
            for p in _ending_problems(text, warning)]


# --- commit_spelling_drift: every governance writer's guide paragraph vs its code --
# The fixed, uncollidable commit literal of the state commit moved once from the
# TYPE into the SCOPE - `chore(audit-state):` rather than `audit-state(P1):` -
# because commitlint's default type-enum has to accept the type or a repository
# with husky rejects the commit AFTER the file is already staged. The guide's
# paragraph kept saying "the type is the fixed literal `audit-state`": both
# properties it names survived the reversal (a distinct spelling, one a task
# commit's own scope can never collide with), so the REASONING held while the
# NOUN did not, and that is the durable kind of stale claim - everything around
# the wrong word still reads correctly, so nobody re-checks it.
#
# THE CLASS IS WHAT THIS CHECKS, NOT THE INSTANCE. A check aimed at the one file
# whose paragraph went stale would prove nothing about another writer, and one
# added later would ship undocumented with nothing here to notice. So the set of
# writers is DERIVED from `scripts/governance/` itself - every `.py` there
# defining BOTH `COMMIT_TYPE` and `COMMIT_SCOPE` (today `commit-task-work.py`,
# whose state commit fixes them) - rather than named by hand.
#
# ANCHORED ON THE SECTION HEADING AND THE DOC'S OWN BACKTICK LITERAL, never a line
# number, so a reflow of a paragraph is not itself drift. Each writer's section is
# bounded by heading LEVEL rather than by a hard-coded "## " the way `_section_text`
# is, because these headings are level-3 "### `path`" ones nested under one level-2
# section holding every governance script - bounding on "## " alone would swallow
# every sibling's own paragraph and read a claim about a DIFFERENT script as if it
# were about this one (which is exactly what the ALLOW-direction mutation proof
# below demonstrates).
_GOVERNANCE_HEADING_TMPL = "### `plugins/audit/scripts/governance/%s`"
_COMMIT_PREFIX_RE = re.compile(r"`([A-Za-z][\w-]*)\(([A-Za-z][\w-]*)\):`")


def _md_subsection(text, heading):
    """The text between `heading` and the next Markdown heading at the same or a
    shallower level, or end of file. None when `heading` is not found.

    LEVEL-AWARE ON PURPOSE: a level-3 "### " subsection sits inside a level-2
    section holding many siblings, and bounding on "## " alone (the way
    `_section_text` does for the guide's two top-level sections) would read past
    the very next sibling instead of stopping at it.
    """
    idx = text.find(heading)
    if idx == -1:
        return None
    level = len(heading) - len(heading.lstrip("#"))
    rest = text[idx + len(heading):]
    pattern = re.compile(r"\n#{1,%d} " % (level,))
    hit = pattern.search(rest)
    return rest if hit is None else rest[:hit.start()]


def _commit_constants_in(tree):
    """{NAME: value} for every module-level `COMMIT_TYPE`/`COMMIT_SCOPE` string
    literal `tree` assigns - zero, one or both keys, never guessed at."""
    found = {}
    for node in tree.body:
        if not isinstance(node, ast.Assign) or len(node.targets) != 1:
            continue
        target = node.targets[0]
        if (isinstance(target, ast.Name)
                and target.id in ("COMMIT_TYPE", "COMMIT_SCOPE")):
            try:
                found[target.id] = ast.literal_eval(node.value)
            except (ValueError, SyntaxError, TypeError):
                continue
    return found


def _governance_dir(path=None):
    return path if path is not None else os.path.join(
        _output.SCRIPTS_DIR, "governance")


def _governance_commit_writers(governance_dir=None):
    """(writers, findings) - every `scripts/governance/*.py` defining BOTH
    `COMMIT_TYPE` and `COMMIT_SCOPE`, read by AST rather than import (importing a
    script to read two constants would also run its top-level code -
    `_output.install_path()` among it - as a side effect of being linted, the
    same reason `gate-parity.py`'s `_module_constants` reads a module this way
    one layer over).

    `writers` is `[(basename, COMMIT_TYPE, COMMIT_SCOPE), ...]`. A script
    defining zero or one of the two constants is simply not a writer and is left
    out IN SILENCE - `run-test-gate.py` sits beside the one that is, and "does
    not emit a conventional-commit prefix" is a real, common answer for a
    governance script. A script this could not even OPEN or PARSE is a
    DIFFERENT claim, though, and is never folded into that silence: it lands in
    `findings` instead, labelled by its own relative path, because "not a
    writer" and "could not tell" must never read the same way.
    """
    directory = _governance_dir(governance_dir)
    dir_rel = ("plugins/audit/scripts/governance" if governance_dir is None
              else governance_dir)
    try:
        names = sorted(f for f in os.listdir(directory) if f.endswith(".py"))
    except OSError as exc:
        return [], [(dir_rel, "could not be listed: %s" % exc)]
    writers, findings = [], []
    for name in names:
        path = os.path.join(directory, name)
        try:
            with open(path, "r", encoding="utf-8") as fh:
                tree = ast.parse(fh.read(), filename=path)
        except (OSError, UnicodeDecodeError, SyntaxError) as exc:
            findings.append(("%s/%s" % (dir_rel, name),
                            "could not be read or parsed: %s" % exc))
            continue
        found = _commit_constants_in(tree)
        if "COMMIT_TYPE" in found and "COMMIT_SCOPE" in found:
            writers.append((name, found["COMMIT_TYPE"], found["COMMIT_SCOPE"]))
    return writers, findings


def commit_spelling_drift(guide_path=None, governance_dir=None):
    """[(file, problem), ...] - EVERY governance writer's commit-spelling claim
    in the guide against the `COMMIT_TYPE`/`COMMIT_SCOPE` it actually emits,
    over the whole class rather than the one instance that happened to
    be stale.

    TWO FAILURE MODES ARE NAMED SEPARATELY FROM AN ORDINARY MISMATCH, because
    folding either into "no drift found" is exactly the silent pass this rule
    exists to end:
      - a writer with no `### <script>.py` subsection in the guide at all is a
        finding BY NAME, not a silently skipped iteration - that is the shape
        that would let a NEW writer ship with its commit spelling undocumented;
      - deriving ZERO writers - a rename, a moved directory - is reported
        rather than treated as an empty set that trivially agrees, the same
        rule `explorer_contract_drift` already applies to its own two sides.
    """
    guide = _guide_path(guide_path)
    guide_rel = "PLUGIN-BUILD-GUIDE.md" if guide_path is None else guide
    dir_rel = ("plugins/audit/scripts/governance" if governance_dir is None
              else governance_dir)

    writers, out = _governance_commit_writers(governance_dir)
    if not writers:
        # ONLY when nothing else already explains the empty set: a directory
        # that could not be LISTED, or a writer that could not be PARSED,
        # already says why there is nothing to check - appending this too
        # would be a second, redundant claim about the same absence rather
        # than the one this rule exists to make (an empty class that would
        # otherwise pass as "no drift").
        if not out:
            out.append((dir_rel, "no script here defines both COMMIT_TYPE and "
                        "COMMIT_SCOPE, so there is no writer for the guide to "
                        "be checked against - a rename or a moved directory "
                        "would look exactly like an empty, agreeing class"))
        return out

    try:
        with open(guide, "r", encoding="utf-8") as fh:
            text = fh.read()
    except (OSError, UnicodeDecodeError) as exc:
        return out + [(guide_rel, "unreadable: %s" % exc)]

    for basename, actual_type, actual_scope in writers:
        script_rel = "%s/%s" % (dir_rel, basename)
        heading = _GOVERNANCE_HEADING_TMPL % (basename,)
        section = _md_subsection(text, heading)
        if section is None:
            out.append((guide_rel, "carries no %r subsection, so %s's commit "
                        "spelling is undocumented" % (heading, script_rel)))
            continue
        hits = []
        seen = set()
        for pair in _COMMIT_PREFIX_RE.findall(section):
            if pair not in seen:
                seen.add(pair)
                hits.append(pair)
        if not hits:
            out.append((guide_rel, "names no backtick-quoted `TYPE(SCOPE):` "
                        "commit prefix under %r, so there is nothing here to "
                        "compare against %s's COMMIT_TYPE/COMMIT_SCOPE"
                        % (heading, script_rel)))
            continue
        for claimed_type, claimed_scope in hits:
            if claimed_type != actual_type or claimed_scope != actual_scope:
                out.append((guide_rel,
                            "claims %s's commit reads `%s(%s):` but its "
                            "COMMIT_TYPE/COMMIT_SCOPE actually produce `%s(%s):`"
                            % (script_rel, claimed_type, claimed_scope,
                               actual_type, actual_scope)))
    return out


_TREE_HEADING = "## 1. Directory tree"
_SECTION2_HEADING = "## 2. File-by-file logic"


def _section_text(text, heading):
    """The text between `heading` and the next top-or-second-level `##` heading
    (or end of file), NOT including `heading` itself.

    Returns None if `heading` is not found - the same "distinguish missing from
    empty" shape `_fenced_block_after` uses, for the same reason: a caller needs
    to tell "no such section" from "section present but empty" apart.
    """
    idx = text.find(heading)
    if idx == -1:
        return None
    rest = text[idx + len(heading):]
    nxt = rest.find("\n## ")
    return rest if nxt == -1 else rest[:nxt]


def _source_roots(script_dir, hooks_dir):
    """`(kind, directory)` for every tree the source lints read: scripts, hooks, and
    the two lint modules under `tools/lints/` - the last ONLY when `script_dir` is
    the real `scripts/`.

    The lint modules were `scripts/` files, so every hygiene rule below covered
    them; leaving them out of the walk after the move would have made each of those
    rules check fewer files with nothing said. They are named here once, and not
    added to `LAYERS` or the guide's enumeration, which are about what is shipped.
    A fixture `scripts/` handed in is asking about the fixture, so the real lints
    directory is not added to its answer.
    """
    roots = [("scripts", script_dir), ("hooks", hooks_dir)]
    if script_dir == _output.SCRIPTS_DIR:
        roots.append(("lints", _output.LINTS_DIR))
    return roots


def _real_source_files(script_dir=None, hooks_dir=None, lints=False):
    """Sorted `(relname, kind, path)` for every hooks/**.py and scripts/**.py file.

    `lints=True` adds the modules under `tools/lints/` as kind `"lints"` (see
    `_source_roots`); the guide's enumeration leaves them out because it describes
    what ships.

    `relname` is relative to its OWN directory and forward-slashed
    (`usage/core.py`), which is what a violation should print; `kind` is
    `"scripts"` or `"hooks"`, which callers need only for readable messages, not
    for the matching rule itself (a filename is a filename regardless of which
    directory it lives in); `path` is carried because the walk already knows it
    and a caller rebuilding it from a relname is a second place to get it wrong.

    Recursive, via `_output.py_files`. A missing hooks/ directory is skipped
    explicitly rather than left to `os.walk`, which yields nothing for a path
    that does not exist and would make "no hooks at all" indistinguishable from
    "hooks, all clean".
    """
    script_dir = script_dir or _output.SCRIPTS_DIR
    hooks_dir = hooks_dir if hooks_dir is not None else _output.HOOKS_DIR
    out = [(rel, "scripts", path) for rel, path in _output.lint_py_files(script_dir)]
    if os.path.isdir(hooks_dir):
        out.extend((rel, "hooks", path) for rel, path in _output.lint_py_files(hooks_dir))
    if lints and script_dir == _output.SCRIPTS_DIR and os.path.isdir(_output.LINTS_DIR):
        out.extend((rel, "lints", path)
                   for rel, path in _output.lint_py_files(_output.LINTS_DIR))
    return out


# WHICH DOCUMENTS ARE SCANNED IS DERIVED, and this constant is the record of what
# it replaced: three named files, of which this one was the last added. The list
# was wrong the way every hand list here has been wrong - not in what it held but
# in what it left out. `plugins/audit/README.md`, `commands/*.md`, `reference/*.md`
# and the skills are the PRODUCT, `scripts/ui/*/README.md` carries a part count per
# assembled surface, and none of them was read by anything.
#
# Kept as the SEED of a case rather than as the scan's input: these three claim to
# be definitions of how this repo works, so a derivation that stopped reaching one
# of them has gone blind rather than clean, and that is a different failure from
# finding nothing.
_PROSE_DOCS = (_GUIDE_REL_PATH, "CLAUDE.md", "CONTRIBUTING.md")

# Every document here is hard-wrapped markdown, which is why the scan hands
# `_prose_number_claim` BOTH neighbouring lines: "print it with" ends a line and the
# command that is the claim's basis begins the next one, and a sentence's past tense
# wraps the same way, so judging a claim by its own line alone would report a line
# that has already satisfied the house rule and a recollection that never claimed
# anything.


def doc_prose_numbers(doc_paths=None, repo_root=None):
    """[(docname, lineno, text), ...] -- present-tense numbers in the prose docs.

    The same rule `_output.prose_number_claims()` enforces over the tree's `.py`,
    applied to its `.md`. Both halves read one DERIVED set - every file of their
    extension git lists (tracked, plus untracked and not ignored), minus a row in
    `_output.PROSE_SCAN_EXEMPT` - so a document added to this repo is scanned
    without anybody remembering to add it, and before the commit that adds it.
    Where git
    cannot answer (an export with no `.git`) the set is the `.gitignore`
    derivation instead; `_output.prose_scan_set()["basis"]` says which one a
    verdict was read from, and a message that quotes this result should quote it.

    `repo_root` is the tree the set is derived from, defaulting to this repo; it
    exists so a fixture repository can be scanned without being this one.

    It REUSES `_output._prose_number_claim` rather than restating the shapes: a
    second copy of the pattern would be precisely the defect both functions exist
    to catch, and a case asserts there is no second `def` in this file.

    `doc_paths` stays for the callers that hand it ONE fixture document by
    absolute path. Those are labelled by basename, because a temp directory is not
    a thing to print; the derived set is labelled by repo-relative path, because
    half a dozen of its documents are called `README.md`.

    Measured when the case-count family was written: of the five
    `--selftest (N cases)` claims in the guide, TWO were already wrong --
    `_policy.py` at 60 against a real 71 and `_refs.py` at 32 against a real 80.
    Measured when the persistence and completeness families were added: THREE
    more, all in the guide, all wrong -- `KNOWN_LAYER_DEBT` written as 17 twice
    where the table held one entry (the same defect recurring in a different
    document, copied to a place nothing compared it against), and a migration
    total written as 48 where the tree held eighty-three files. The qualitative
    half of every one of those notes is worth keeping and is untouched; only the
    number goes, because only the number rots.

    An unreadable document is NAMED, never skipped. A skip would
    return the same empty list a clean document returns, and "nothing to report"
    would then mean either "clean" or "could not look", which is the quiet
    direction.
    """
    root = repo_root if repo_root is not None else _output.REPO_ROOT
    if doc_paths is None:
        scan = _output_lints.prose_scan_set((".md",), root)
        if scan["problem"] is not None:
            return [(".gitignore", 0, scan["problem"])]
        names = tuple(scan["paths"])
    else:
        names = tuple(doc_paths)
    out = []
    for name in names:
        path = name if os.path.isabs(name) else os.path.join(root, name)
        label = os.path.basename(path) if os.path.isabs(name) else name
        try:
            with io.open(path, "r", encoding="utf-8") as fh:
                text = fh.read()
        except (OSError, UnicodeDecodeError):
            out.append((label, 0, "<unreadable: %s>" % label))
            continue
        lines = text.split("\n")
        for lineno, line in enumerate(lines, 1):
            nxt = lines[lineno] if lineno < len(lines) else ""
            prv = lines[lineno - 2] if lineno >= 2 else ""
            claim = _output_lints._prose_number_claim(line, nxt, prv)
            if claim is not None:
                out.append((label, lineno, claim))
    return out


# --- register citations: a comment must speak for itself, not for a private ---
# --- record -----------------------------------------------------------------
# The house rule already existed with nothing measuring it: a comment states the
# constraint of the block it sits on, not the id of the private note that first
# raised it. A fault or phase citation reads as though it carries the reason, but
# the register that would make it checkable lives outside this repo, so the
# reader is handed a pointer with nothing on the other end.
#
# TWO SHAPES, NOT ONE, because the two registers are spelled differently.
#
#   fault    `F` + a base number, OR the same register cited in its OTHER
#            spelling: `F-` + an optional single component letter + an
#            optional `-` + the base number (`F<n>`, `F-<letter>-<n>`,
#            `F-<letter><n>` and `F-<n>` are all one vocabulary). EITHER
#            spelling may also carry a trailing lower-case letter the
#            register fuses onto the base number to spell a follow-up entry
#            (`F<n><f>`, `F-<letter>-<n><f>`, and so on for every combination
#            above) -- stated ONCE, after the whole alternation, because the
#            trailing letter is a fact about the base number in general, not
#            a property either spelling owns on its own. A scanner that read
#            only the first spelling reported a count that LOOKED complete
#            while every citation in the second spelling sat outside it, and
#            a scanner that read both spellings but not the trailing letter
#            later reported a count that again LOOKED complete while a
#            follow-up entry's own spelling sat outside it: the same defect
#            the rule exists to remove, each time in a shape it had not yet
#            been made to match. Anywhere in a comment, a docstring, a
#            `check()` message or any other string literal a reader can see
#            it through - there is no legitimate in-tree use of any of these
#            shapes, so any instance is a finding, with ONE exclusion: a
#            ruff/flake8 diagnostic code happens to share the plain shape,
#            and a code named in a `noqa:` suppression's own comma-separated
#            list is excluded STRUCTURALLY, by reading that list, never by
#            naming today's codes - a citation sitting in the SAME comment
#            AFTER the list is not part of it and is still a finding.
#   phase    `P` + digits (+ `.` + digits), but ONLY where it opens a comment or
#            a docstring paragraph and is immediately followed by a full stop -
#            the "P42. EXPLANATION" shape this tree's own retrospectives use.
#            A bare `P<n>` is NOT flagged, and neither is one inside a
#            parenthetical mid-sentence: it is this plugin's OWN vocabulary for
#            a manifest phase id, `P1`-`P3` overwhelmingly so, and a scan that
#            could not tell "phase P1 of a user's plan" from "phase P42 of this
#            repo's own backlog" would be routed around inside a day. That gap
#            is real and is left to the author, the same way
#            `_output.prose_number_claims()` leaves its own widenings unenforced.
_FAULT_TOKEN_RE = re.compile(r"\bF(?:\d{1,4}|-[A-Z]?-?\d{1,4})[a-z]?\b")
_PHASE_OPEN_RE = re.compile(r"^P\d+(\.\d+)?\.\s")

# The one in-repo, openable collision with the fault shape: `reference/
# tracker-sync.md` names its own live-network probes "live-gate F<n>", which
# resolves to a check IN THIS DOCUMENT, not to the external register. A
# citation naming its own paragraph is not the defect this scan exists for.
_LIVE_GATE_MARKER = "live-gate"

# A `noqa:` directive introduces a comma-separated code list and NOTHING ELSE
# is part of it: the list ends at the first thing that is not another code.
# Reading it this way is what makes the exclusion structural rather than a
# table of today's codes - a diagnostic code shaped like a fault id is ruff's
# vocabulary wherever it sits in the list, however many codes ship or get
# renamed, while a citation in the SAME comment AFTER the list
# (`# noqa: E402  (F<n>: the shape ...)`) is outside it and still a finding;
# "the line contains noqa" would have swallowed that one too.
_NOQA_RE = re.compile(r"\bnoqa\s*:\s*", re.IGNORECASE)
_NOQA_CODE_RE = re.compile(r"[A-Z]+[0-9]+")
_NOQA_SEP_RE = re.compile(r"[ \t]*,[ \t]*")


def _noqa_code_spans(text):
    """[(start, end)] -- the exact span of every diagnostic code a `noqa:`
    directive in `text` suppresses, read as the comma-separated list the
    directive defines rather than as "everything after the word noqa"."""
    out = []
    for m in _NOQA_RE.finditer(text):
        pos = m.end()
        first = True
        while True:
            if not first:
                sep = _NOQA_SEP_RE.match(text, pos)
                if sep is None:
                    break
                pos = sep.end()
            code = _NOQA_CODE_RE.match(text, pos)
            if code is None:
                break
            out.append(code.span())
            pos = code.end()
            first = False
    return out


def _fault_hits(text):
    """[(offset, token)] -- every fault-shaped token in `text`, `live-gate`
    names and a `noqa:` suppression's own code list excluded."""
    noqa_spans = _noqa_code_spans(text)
    out = []
    for m in _FAULT_TOKEN_RE.finditer(text):
        before = text[:m.start()].rstrip().lower()
        if before.endswith(_LIVE_GATE_MARKER):
            continue
        if any(start <= m.start() < end for start, end in noqa_spans):
            continue
        out.append((m.start(), m.group(0)))
    return out


def _phase_paragraph_hit(line):
    """The phase token opening `line`'s paragraph, or None.

    Read stripped of a leading `#` and its own indentation, because the shape
    is the same whether it opens a `#` comment or a line inside a docstring --
    and a line that opens neither carries no paragraph for a token to open.
    """
    stripped = line.lstrip()
    if stripped.startswith("#"):
        stripped = stripped[1:].lstrip()
    m = _PHASE_OPEN_RE.match(stripped)
    return m.group(0).split(".", 1)[0] if m else None


def _py_comment_citations(text):
    """[(lineno, token)] -- a register citation inside a `#` comment.

    None if `text` will not tokenize -- the caller's cue to report the file
    rather than read it as clean, `_section_header_names`'s reasoning above.
    """
    try:
        tokens = list(tokenize.generate_tokens(io.StringIO(text).readline))
    except (tokenize.TokenError, IndentationError, SyntaxError):
        return None
    out = []
    for tok in tokens:
        if tok.type != tokenize.COMMENT:
            continue
        for _off, token in _fault_hits(tok.string):
            out.append((tok.start[0], token))
        phase = _phase_paragraph_hit(tok.string)
        if phase is not None:
            out.append((tok.start[0], phase))
    return out


# --- comment syntaxes of the non-Python source kinds -------------------------
# ONE table, keyed by extension: adding a source kind to the citation scan is
# a row here, not a function. `line` is the marker opening a to-end-of-line
# comment or None, `block` the (open, close) pair or None, `quotes` the
# characters opening a string literal whose body is NOT a comment, and `regex`
# whether a `/` can open a regex literal (whose body may hold a quote or `//`).
# `line_after` is None or the characters that must precede `line` for it to
# open a comment: a shell or YAML `#` opens one only at the start of a word,
# so `$#`, `${#x}` and a URL's `/#` are not comments. `quote_after` is the same
# rule for a quote, for the kinds whose plain values hold apostrophes - a quote
# opening mid-word there would swallow the comment after it. `raw_quote` names
# the quote whose strings take no backslash escape.
# `why` is the row's reason, read by a case: what the row reads and, where the
# kind holds more than this scanner sees, what it leaves unread.
# `.py` is deliberately absent: it is read by `tokenize` plus the AST, which
# know what a comment is without this scanner's approximation. `.md` is read
# whole below. A kind with no comment syntax (`.json`, `.jsonl`) or no text
# (`.png`, `.gif`) has nothing for a row to read.
_HASH_COMMENT = {"line": "#", "block": None, "quotes": "'\"", "regex": False,
                 "line_after": " \t\n", "quote_after": " \t\n[{,=",
                 "raw_quote": "'"}
COMMENT_SYNTAXES = {
    ".mjs": {"line": "//", "block": ("/*", "*/"), "quotes": "'\"`",
             "regex": True, "line_after": None, "quote_after": None,
             "raw_quote": "",
             "why": "browser and Node modules: line and block comments"},
    ".js": {"line": "//", "block": ("/*", "*/"), "quotes": "'\"`",
            "regex": True, "line_after": None, "quote_after": None,
            "raw_quote": "",
            "why": "the UI parts and the JS unit tests: line and block "
                   "comments"},
    ".sh": {"line": "#", "block": None, "quotes": "'\"", "regex": False,
            "line_after": " \t\n;|&(", "quote_after": None, "raw_quote": "'",
            "why": "POSIX shell: a `#` at the start of a word"},
    ".css": {"line": None, "block": ("/*", "*/"), "quotes": "'\"",
             "regex": False, "line_after": None, "quote_after": None,
             "raw_quote": "",
             "why": "the stylesheet parts: CSS has block comments only, and "
                    "a `content` string is not one"},
    ".yml": dict(_HASH_COMMENT, why="workflows and pipeline examples: a `#` "
                 "after whitespace, including the shell inside a `run:` "
                 "block, which a reader sees as a comment too"),
    ".yaml": dict(_HASH_COMMENT, why="the same YAML under its other "
                  "extension"),
    ".toml": dict(_HASH_COMMENT, why="tool configuration: TOML's `#` "
                  "comment, outside a string"),
    ".html": {"line": None, "block": ("<!--", "-->"), "quotes": "",
              "regex": False, "line_after": None, "quote_after": None,
              "raw_quote": "",
              "why": "markup comments only. Page text is read as data, so "
                     "no quote opens a string - its apostrophes are prose. "
                     "An inline <style> or <script> keeps its own comments "
                     "unread here: in a rendered page they are copies of "
                     "the parts the .css and .js rows already read, and in a "
                     "hand-written page they are a gap this row does not "
                     "close"},
}
_REGEX_PRECEDERS = "(,=:[!&|?{};+-*%<>~^"


def _skip_string(text, pos, quote, escapes=True):
    """Index just past the string literal opening at `text[pos]`; a backslash
    skips the next character unless `escapes` is off (a shell single quote)."""
    i = pos + 1
    while i < len(text):
        if text[i] == "\\" and escapes:
            i += 2
            continue
        if text[i] == quote:
            return i + 1
        i += 1
    return len(text)


def _skip_regex(text, pos):
    """Index just past the regex literal opening at `text[pos]`, or None when
    the line ends first (it was a division, not a regex)."""
    i = pos + 1
    in_class = False
    while i < len(text) and text[i] != "\n":
        ch = text[i]
        if ch == "\\":
            i += 2
            continue
        if ch == "[":
            in_class = True
        elif ch == "]":
            in_class = False
        elif ch == "/" and not in_class:
            return i + 1
        i += 1
    return None


def _opens_here(text, pos, after):
    """Whether a marker at `text[pos]` opens: anywhere when `after` is None,
    else only at the start of the text or after one of `after`'s characters."""
    return after is None or pos == 0 or text[pos - 1] in after


def _source_comment_lines(text, syntax):
    """[(lineno, body)] -- every line of every comment in `text` under
    `syntax`, the marker and a block line's leading `*` stripped. A string
    literal holding a marker is not a comment and yields nothing."""
    out = []
    line_marker = syntax["line"]
    block = syntax["block"]
    i = 0
    lineno = 1
    last_sig = ""
    n = len(text)
    while i < n:
        ch = text[i]
        if ch == "\n":
            lineno += 1
            i += 1
            continue
        if block is not None and text.startswith(block[0], i):
            end = text.find(block[1], i + len(block[0]))
            end = n if end == -1 else end
            body = text[i + len(block[0]):end]
            for k, raw in enumerate(body.split("\n")):
                out.append((lineno + k, raw.lstrip().lstrip("*").strip()))
            lineno += body.count("\n")
            i = min(n, end + len(block[1]))
            continue
        if line_marker is not None and text.startswith(line_marker, i):
            if _opens_here(text, i, syntax["line_after"]):
                end = text.find("\n", i)
                end = n if end == -1 else end
                out.append((lineno, text[i + len(line_marker):end].strip()))
                i = end
                continue
        if ch in syntax["quotes"] and _opens_here(text, i,
                                                  syntax["quote_after"]):
            end = _skip_string(text, i, ch, ch not in syntax["raw_quote"])
            lineno += text.count("\n", i, end)
            i = end
            last_sig = ch
            continue
        if syntax["regex"] and ch == "/" and (
                last_sig == "" or last_sig in _REGEX_PRECEDERS):
            end = _skip_regex(text, i)
            if end is not None:
                i = end
                last_sig = ")"
                continue
        if not ch.isspace():
            last_sig = ch
        i += 1
    return out


def _source_comment_citations(text, ext):
    """[(lineno, token)] -- a register citation inside a comment of a source
    kind `COMMENT_SYNTAXES` knows, read one comment line at a time exactly as
    `_py_comment_citations` reads a `#` comment."""
    out = []
    for lineno, body in _source_comment_lines(text, COMMENT_SYNTAXES[ext]):
        for _off, token in _fault_hits(body):
            out.append((lineno, token))
        phase = _phase_paragraph_hit(body)
        if phase is not None:
            out.append((lineno, phase))
    return out


def _docstring_constant_ids(tree):
    """{id(node): lineno} for every module/class/function docstring's own
    string-literal AST node in `tree` -- the ONE spot `_py_docstring_citations`
    reads, shared rather than re-derived so `_py_other_literal_citations` can
    ask "did the docstring scan already claim this literal" without a second
    copy of the same walk."""
    return _docstring_ids_of(
        [tree] + [n for n in ast.walk(tree)
                  if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef,
                                    ast.ClassDef))])


def _literal_index(tree):
    """`{"doc", "label", "strings"}` for one parsed file, in ONE walk.

    `doc` is `_docstring_constant_ids(tree)`, `label` is
    `_check_label_constant_ids(tree)` and `strings` is every string-literal node
    in `ast.walk` order - what the three literal readers below each used to
    derive for themselves, each with a parse and walks of its own, from the
    same file. `register_citation_violations` parses a file once, builds this
    once and hands it to all three; a reader handed only text builds its own.

    The readers' answers are lists in walk order, and `strings` keeps that order,
    so a reader iterating it reports what a reader walking the tree reported.
    """
    scopes = []
    calls = []
    strings = []
    for node in ast.walk(tree):
        if node is tree or isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef,
                                             ast.ClassDef)):
            scopes.append(node)
        elif isinstance(node, ast.Call):
            calls.append(node)
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            strings.append(node)
    return {"doc": _docstring_ids_of(scopes), "label": _check_label_ids_of(calls),
            "strings": strings}


def _docstring_ids_of(nodes):
    """`_docstring_constant_ids` over nodes already collected."""
    out = {}
    for node in nodes:
        doc = ast.get_docstring(node, clean=False)
        if not doc:
            continue
        body = getattr(node, "body", None) or []
        if not (body and isinstance(body[0], ast.Expr)):
            continue
        literal = body[0].value
        if isinstance(literal, ast.Constant) and isinstance(literal.value, str):
            out[id(literal)] = body[0].lineno
    return out


def _literal_index_of(text, index):
    """`index` when the caller holds one, else `_literal_index` of `text` parsed
    here; None if `text` will not parse."""
    if index is not None:
        return index
    try:
        return _literal_index(ast.parse(text))
    except SyntaxError:
        return None


def _py_docstring_citations(text, index=None):
    """[(lineno, token)] -- a register citation inside a module/class/function
    docstring. None if `text` will not parse. `index` is `_literal_index` of
    `text`'s tree when the caller has already parsed it."""
    index = _literal_index_of(text, index)
    if index is None:
        return None
    doc_ids = index["doc"]
    out = []
    for node in index["strings"]:
        lineno = doc_ids.get(id(node))
        if lineno is None:
            continue
        for _off, token in _fault_hits(node.value):
            out.append((lineno, token))
        for docline in node.value.split("\n"):
            phase = _phase_paragraph_hit(docline)
            if phase is not None:
                out.append((lineno, phase))
    return out


def _call_string_literal(node):
    """(text, lineno) for a `check()` argument that IS a message string, else
    None.

    Two spellings, because this tree writes both: a plain literal, and the
    `"label text %r" % (...)` shape `%`-formatting a `repr()` onto the end.
    The SECOND is read off the left operand only -- the formatted values are
    data the case captured, never a citation this scan is written to hold, and
    reading them as prose would be the same over-reach `_prose_number_claim`
    is written to refuse for a number.
    """
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value, node.lineno
    if (isinstance(node, ast.BinOp) and isinstance(node.op, ast.Mod)
            and isinstance(node.left, ast.Constant)
            and isinstance(node.left.value, str)):
        return node.left.value, node.left.lineno
    return None


def _check_label_constant_ids(tree):
    """{id(node): lineno} for the string-literal AST node that carries a
    literal `check(...)` call's own message in `tree` -- the ONE spot
    `_check_label_citations` reads, shared rather than re-derived so
    `_py_other_literal_citations` can ask "did the check-label scan already
    claim this literal, offset 0 exempt" without a second copy of the walk
    that finds it. A call whose func is not literally named `check`, or
    whose first argument is not a string literal `_call_string_literal`
    recognises, carries none."""
    return _check_label_ids_of(n for n in ast.walk(tree) if isinstance(n, ast.Call))


def _check_label_ids_of(calls):
    """`_check_label_constant_ids` over call nodes already collected."""
    out = {}
    for node in calls:
        if not (isinstance(node.func, ast.Name)
                and node.func.id == "check" and node.args):
            continue
        literal = _call_string_literal(node.args[0])
        if literal is None:
            continue
        _label, lineno = literal
        target = (node.args[0].left if isinstance(node.args[0], ast.BinOp)
                  else node.args[0])
        out[id(target)] = lineno
    return out


def _check_label_citations(text, index=None):
    """[(lineno, token)] -- a register citation inside a `check(...)` call's
    message, with ONE EXCEPTION: a token that IS the call's own leading label is
    not a citation, it is the identifier `tools/prove-gates.py` attributes a
    mutation by (`_harness.case_id()` reads the same leading token). Only that
    position is exempt -- a citation appearing anywhere else in the same
    message is still one. None if `text` will not parse; `index` as for
    `_py_docstring_citations`.
    """
    index = _literal_index_of(text, index)
    if index is None:
        return None
    label_ids = index["label"]
    out = []
    for node in index["strings"]:
        lineno = label_ids.get(id(node))
        if lineno is None:
            continue
        for off, token in _fault_hits(node.value):
            if off == 0:
                continue          # the case's own leading label - the exception
            out.append((lineno, token))
    return out


def _py_other_literal_citations(text, index=None):
    """[(lineno, token)] -- a register citation inside a python string
    literal that is neither a docstring (`_py_docstring_citations`) nor a
    literal `check(...)` call's own message (`_check_label_citations`) -- a
    label handed to a DIFFERENTLY NAMED assertion helper (a wrapper that
    forwards it to `check()` through a local variable, invisible to a scan
    that only recognises the call named `check`), help text, a raised or
    returned message, a value inside a reference table, or any other string a
    reader can see. The register's vocabulary reaches a reader through a
    string literal, full stop -- WHICH construct happens to carry it is not
    part of the question, so this reads every literal the other two scans do
    not already claim, once each, rather than naming a fourth or fifth
    construct by hand the same way the first three were.

    None if `text` will not parse; `index` as for `_py_docstring_citations`.
    """
    index = _literal_index_of(text, index)
    if index is None:
        return None
    claimed = set(index["doc"]) | set(index["label"])
    out = []
    for node in index["strings"]:
        if id(node) in claimed:
            continue
        for _off, token in _fault_hits(node.value):
            out.append((node.lineno, token))
    return out


# --- the citation scan's OWN exempt rows ------------------------------------
# A ROW HERE HOLDS FOR THIS SCAN, stated in ITS OWN words, never borrowed from
# `_output.PROSE_SCAN_EXEMPT` even where the path is the same one. The two
# scans read the same walk over the same tree but a different vocabulary, and
# a reason that excuses a number claim does not thereby excuse a fault or
# phase citation -- the two rows this table shares a PATH with the other
# table (`CHANGELOG.md`) say so in their own sentence rather than pointing at
# the other one's.
#
# `tests/test__output.py` earns no row here: it holds the
# prose-number scanner's OWN fixtures, and a fixture built for one scan's
# vocabulary is not thereby a fixture for the other's. That absence is the
# whole repair -- it is what lets this scan see the file at all. A row
# pointing back at the other table instead of stating its own reason is
# what `test__deps.py`'s `rc17` case exists to catch: it plants a citation
# under `test__output.py`'s own path in a throwaway tree and requires this
# scan to still find it, which only holds while this table is read.
CITATION_SCAN_EXEMPT = (
    ("CHANGELOG.md",
     "released history: a citation naming what a past release fixed IS the "
     "record of that fix, sitting beside its own description in the very "
     "entry that shipped it -- not a pointer to a private note with nothing "
     "on the other end, which is the defect this scan exists to catch"),
    ("docs/audit/audit-report.md",
     "rendered from the manifest, and the manifest's own task text is where a "
     "register id legitimately appears -- the plan IS the record, so a report "
     "quoting it is quoting the thing the id points at rather than pointing "
     "away from the reader. It is also gitignored as a FILE, which this walk "
     "does not read, so without this row the answer moves with whether "
     "anybody happened to render a report in this checkout -- which is the "
     "same reason the number scan's table carries it, stated for this scan"),
    ("tests/test__deps.py",
     "holds THIS scanner's own fixtures: `_fault_hits`, `_phase_paragraph_hit` "
     "and the helpers built on them are proven by handing them the exact "
     "shapes they must recognise, spelled as arguments on purpose -- the same "
     "house rule the prose-number scan's test-file rows state, applied to "
     "this scan's own vocabulary rather than borrowed from theirs. THE ROW "
     "CANNOT BE NARROWED TO THAT FIXTURE BLOCK: this table exempts by PATH, "
     "the same way `_output.PROSE_SCAN_EXEMPT` does, and neither reads a line "
     "range, so narrowing would need the walk itself to grow that "
     "granularity -- a bigger change than one row can carry. What the cost "
     "used to hide was real: comments about OTHER test families, unrelated "
     "to this scanner, cited the private register in plain prose outside "
     "the fixture block and were swept out by hand rather than caught by "
     "anything. What is accepted from here on is narrower and is a "
     "commitment, not a measurement: a citation added anywhere in this file "
     "outside the fixtures those cases build goes unguarded again until a "
     "reader notices"),
)


def _citation_scans(root, rows):
    """`(py, src, md)` - the three file sets `register_citation_violations`
    reads, each a `prose_scan_set` answer under this scan's own `rows`. One
    home for the three extension groups, so the command naming a path asks the
    very sets the scan reads rather than a second spelling of them."""
    return (_output_lints.prose_scan_set((".py",), root, rows),
            _output_lints.prose_scan_set(tuple(sorted(COMMENT_SYNTAXES)), root,
                                         rows),
            _output_lints.prose_scan_set((".md",), root, rows))


def register_citation_violations(repo_root=None, table=None):
    """[(rel, lineno, token)] -- a comment, docstring or document citing a
    fault/phase id from the private register instead of stating its own
    constraint.

    THE FILE SET IS `CITATION_SCAN_EXEMPT`'S -- this scan's own rows, each
    carrying the reason THIS scan has for it, never the prose-number scan's
    `_output.PROSE_SCAN_EXEMPT`. The two tables share the same walk and, for
    `CHANGELOG.md`, the same path, because a released-history entry really is
    exempt from both scans -- but each table says so in its own sentence, so
    a row can hold for one scan and not the other without either table lying
    about its own reason. `table` stays overridable for a case proving that:
    the default is this module's own rows.

    `.py` FILES ARE READ FOUR WAYS, because the register's vocabulary reaches
    this tree through more than a docstring and a `check()` message: a `#`
    comment (`_py_comment_citations`), a docstring (`_py_docstring_citations`),
    a `check()` call's own message, this tree's test suite's equivalent of a
    docstring and the one construct carrying a written exception
    (`_check_label_citations`), and every OTHER string literal
    (`_py_other_literal_citations`) -- a label handed to a differently named
    helper, help text, a raised or returned message, a value inside a
    reference table. `.md` FILES are read whole, the same as
    `doc_prose_numbers()` reads them: a document is prose from end to end, so
    there is no comment/docstring distinction to make.

    A file that will not tokenize or will not parse is NAMED, never skipped --
    the same rule `prose_claims_in()` and `doc_prose_numbers()` already hold:
    a scan that answers "nothing to report" for a file it could not read
    reads exactly like a scan that read a clean one. Parse failure is named
    ONCE, by the docstring pass -- the label and other-literal passes share
    the same `ast.parse` and would fail identically, so they are silently
    skipped rather than repeating the same finding under two more names.
    """
    root = repo_root if repo_root is not None else _output.REPO_ROOT
    rows = CITATION_SCAN_EXEMPT if table is None else table
    return _register_citations(root, rows, None)


def _register_citations(root, rows, only):
    """`register_citation_violations`'s read, over `root` under `rows`.

    `only` narrows the read to the named repo-relative paths (a set or list of
    `/`-separated names) among the files the scan would read anyway: a path the
    scan does not read - exempt, untracked, a kind it does not know - is not
    read because it was named, so a caller that needs to know a name was
    skipped asks `_citation_scans` itself.
    """
    out = []
    py_scan, src_scan, md_scan = _citation_scans(root, rows)
    if py_scan["problem"] is not None:
        return [(".gitignore", 0, py_scan["problem"])]
    wanted = None if only is None else set(only)

    def _named(paths):
        return [rel for rel in paths if wanted is None or rel in wanted]

    for rel in _named(py_scan["paths"]):
        path = os.path.join(root, rel.replace("/", os.sep))
        try:
            with io.open(path, "r", encoding="utf-8") as fh:
                text = fh.read()
        except (OSError, UnicodeDecodeError) as exc:
            out.append((rel, 0, "<unreadable: %s>" % exc))
            continue
        comments = _py_comment_citations(text)
        if comments is None:
            out.append((rel, 0, "will not tokenize"))
        else:
            out.extend((rel, ln, tok) for ln, tok in comments)
        index = _literal_index_of(text, None)
        if index is None:
            out.append((rel, 0, "will not parse"))
            continue
        for reader in (_py_docstring_citations, _check_label_citations,
                       _py_other_literal_citations):
            out.extend((rel, ln, tok) for ln, tok in reader(text, index))
    if src_scan["problem"] is not None:
        out.append((".gitignore", 0, src_scan["problem"]))
    else:
        for rel in _named(src_scan["paths"]):
            path = os.path.join(root, rel.replace("/", os.sep))
            try:
                with io.open(path, "r", encoding="utf-8") as fh:
                    text = fh.read()
            except (OSError, UnicodeDecodeError) as exc:
                out.append((rel, 0, "<unreadable: %s>" % exc))
                continue
            ext = os.path.splitext(rel)[1]
            out.extend((rel, ln, tok)
                       for ln, tok in _source_comment_citations(text, ext))
    if md_scan["problem"] is not None:
        out.append((".gitignore", 0, md_scan["problem"]))
    else:
        for rel in _named(md_scan["paths"]):
            path = os.path.join(root, rel.replace("/", os.sep))
            try:
                with io.open(path, "r", encoding="utf-8") as fh:
                    text = fh.read()
            except (OSError, UnicodeDecodeError) as exc:
                out.append((rel, 0, "<unreadable: %s>" % exc))
                continue
            for lineno, line in enumerate(text.split("\n"), 1):
                for _off, tok in _fault_hits(line):
                    out.append((rel, lineno, tok))
    return out


def _command_scope(args, repo_root, flag):
    """`(root, named, error)` - the argument shape both path-scoped lint
    commands share: `[--root DIR] [PATH ...]`. `named` is the repo-relative,
    `/`-separated spelling of each PATH (a relative one read against the working
    directory), empty when none was given; `error` is the usage line to print
    under exit 2, or None when the arguments are usable. One home for it, so
    the two commands cannot come to disagree about what a path argument is."""
    args = list(args)
    root = repo_root if repo_root is not None else _output.REPO_ROOT
    usage = "usage: _deps.py %s [--root DIR] [PATH ...]" % (flag,)
    if "--root" in args:
        at = args.index("--root")
        if at + 1 >= len(args):
            return root, [], usage
        root = args[at + 1]
        del args[at:at + 2]
    if any(a.startswith("-") for a in args):
        return root, [], usage
    named = [_output.posix_rel(os.path.realpath(a), os.path.realpath(root))
             for a in args]
    return root, named, None


def register_citation_command(args, repo_root=None):
    """`(exit_code, lines)` - `--register-citations [--root DIR] [PATH ...]`,
    the scan above as a command a plan's pre-gate can name.

    Exit 1 when anything is found, 0 when the files read are clean, 2 when the
    arguments are unusable or when paths were named and the scan read none of
    them: a name the scan does not read (exempt, untracked, outside the root)
    is said aloud, and a command asked about files and reading none must not
    answer the way a clean read answers. With no path the whole tree is read."""
    root, named, bad = _command_scope(args, repo_root, "--register-citations")
    if bad is not None:
        return 2, [bad]
    if not named:
        hits = register_citation_violations(root)
        return (1 if hits else 0), _citation_lines(hits)
    scans = _citation_scans(root, CITATION_SCAN_EXEMPT)
    problems = [scan["problem"] for scan in scans if scan["problem"] is not None]
    if problems:
        return 2, ["not scanned: %s" % (p,) for p in problems]
    read = set(rel for scan in scans for rel in scan["paths"])
    unread = [rel for rel in named if rel not in read]
    lines = ["not scanned (exempt, untracked, outside the root or not a kind "
             "this scan reads): %s" % (rel,) for rel in unread]
    if len(unread) == len(named):
        return 2, lines + ["nothing was read, so nothing is cleared"]
    hits = _register_citations(root, CITATION_SCAN_EXEMPT, named)
    return (1 if hits else 0), lines + _citation_lines(hits)


def _citation_lines(hits):
    """The report lines for `hits`, one per finding, closing on a tally line
    that is the command's own count of what it printed."""
    rows = ["%s:%d: %s" % (rel, lineno, token) for rel, lineno, token in hits]
    return rows + ["%d register citation(s) found" % (len(hits),)]


# --- prose numbers: the two number scans as one path-scoped command ---------
# `prose_number_claims()` reads the tree's `.py` and `doc_prose_numbers()` its
# `.md`; each answers for the whole tree, so a plan's pre-gate could not name
# them and a writer heard of a count in a file it never opened only from CI.
# This is the same pair behind the command shape `--register-citations` has,
# and it holds no second reader: the sets are `prose_scan_set` answers, the
# `.py` read is `prose_claims_in`, the `.md` read is `doc_prose_numbers`.


def _prose_number_scans(root):
    """`(py, md)` - the two `prose_scan_set` answers the number scans read, under
    the number scan's own exemptions. The command naming a path asks the very
    sets the whole-tree scans read."""
    return (_output_lints.prose_scan_set((".py",), root),
            _output_lints.prose_scan_set((".md",), root))


def prose_number_command(args, repo_root=None):
    """`(exit_code, lines)` - `--prose-numbers [--root DIR] [PATH ...]`, the
    present-tense-count scans over `.py` and `.md` as a command a plan's
    pre-gate can name.

    With PATHs only the findings in them are reported; with none, the whole
    tree. The exit contract is `register_citation_command`'s: 1 on a finding,
    0 when the files read are clean, 2 on unusable arguments or when paths were
    named and none was read - a name the scan does not read (exempt, untracked,
    outside the root, a kind it does not know) is said aloud, and a command
    asked about files that read none must not answer the way a clean read does.
    Findings in a file nobody named are not this run's business."""
    root, named, bad = _command_scope(args, repo_root, "--prose-numbers")
    if bad is not None:
        return 2, [bad]
    if not named:
        hits = (_output_lints.prose_number_claims(root)
                + doc_prose_numbers(repo_root=root))
        return (1 if hits else 0), _prose_number_lines(hits)
    py_scan, md_scan = _prose_number_scans(root)
    problems = [scan["problem"] for scan in (py_scan, md_scan)
                if scan["problem"] is not None]
    if problems:
        return 2, ["not scanned: %s" % (p,) for p in problems]
    py_read = set(py_scan["paths"])
    md_read = set(md_scan["paths"])
    unread = [rel for rel in named if rel not in py_read and rel not in md_read]
    lines = ["not scanned (exempt, untracked, outside the root or not a kind "
             "this scan reads): %s" % (rel,) for rel in unread]
    if len(unread) == len(named):
        return 2, lines + ["nothing was read, so nothing is cleared"]
    hits = sorted(
        _output_lints.prose_claims_in(root, [r for r in named if r in py_read])
        + doc_prose_numbers([r for r in named if r in md_read], repo_root=root))
    return (1 if hits else 0), lines + _prose_number_lines(hits)


def _prose_number_lines(hits):
    """The report lines for `hits`, one per finding, closing on a tally line
    that is the command's own count of what it printed."""
    rows = ["%s:%d: %s" % (rel, lineno, text) for rel, lineno, text in hits]
    return rows + ["%d prose number claim(s) found" % (len(hits),)]


# --- step pointers: a numbered step a pointer names is one its document holds ---
# A procedure document numbers its steps, and code, suites and other documents
# point into it by number. When a document's steps moved into a document of
# their own, every pointer kept naming the old one - in module docstrings, in
# comments, in a suite's quoted prose and in a string a verb prints - and
# nothing compared a pointer with the document it names, so each one still read
# as an instruction while sending its reader to a step that was not there.
#
# WHAT IT CANNOT SEE. It asks whether the named document HOLDS a step of that
# number, not whether the step is the one the sentence means. A document keeping
# more than one numbered list holds each number once per list - the orchestrator
# reference keeps a preflight list and a resume list - so a pointer whose number
# lands in the wrong list of a document holding it is no finding here. Which list
# a sentence means is the author's to read; this reads only that the number is
# somewhere to land. The step word is read in any case; the words joining a
# pointer - `of`, and the `and`/`or` of a list - only in lowercase, so a
# capitalised `OF` makes no pointer and a capitalised `AND` ends a list at the
# step before it.
#
# A STEP IS WHAT THE DOCUMENT NUMBERS, read off its own markup: a numbered
# heading (`## 5.`, `### 3.5`, and both numbers of a heading naming two), a
# top-level list item (`2.`, and `2a.` as its own step without the plain
# number), a lettered item nested under one (`a.`, and a lettered range `b.-c.`
# as every letter in it), and `<heading>.<item>` for a list under an integer
# heading. A fenced block is code and numbers nothing.
_STEP_TOKEN = r"\d+(?:\.\d+)?[a-z]?(?![A-Za-z0-9])"
_STEP_ITEM = r"%s(?:\s*[–-]\s*%s)?" % (_STEP_TOKEN, _STEP_TOKEN)
_STEP_LIST = (r"%s(?:(?:\s*,\s*(?:(?:and|or)\s+)?|\s+(?:and|or)\s+)%s)*"
              % (_STEP_ITEM, _STEP_ITEM))
# Between the document and the word, and between the word and the number, prose
# may wrap: a newline, the comment leader the next line opens with, the quote
# that joins two halves of a string literal.
_STEP_SEP = r"(?:\s|#|//|\*|\")+"
_STEP_DOC = r"(?<![\w./-])((?:[\w.-]+/)*[\w-]+\.md)"
# The word in any case, and only the word: docstrings here capitalise it for
# emphasis as often as not, so a lowercase-only reader left those pointers
# unread. The step token keeps its lowercase letter, the only letter
# `_md_steps` reads a document as numbering.
_STEP_WORD = r"(?i:steps?)"
_STEP_FORWARD_RE = re.compile(
    r"%s`?(?:'s)?,?%s(%s)%s(%s)" % (_STEP_DOC, _STEP_SEP, _STEP_WORD,
                                     _STEP_SEP, _STEP_LIST))
_STEP_BACKWARD_RE = re.compile(
    r"\b(%s)%s(%s)%sof%s`?%s" % (_STEP_WORD, _STEP_SEP, _STEP_LIST,
                                 _STEP_SEP, _STEP_SEP, _STEP_DOC))
_STEP_ITEM_RE = re.compile(_STEP_ITEM)
_STEP_PARTS_RE = re.compile(r"(\d+(?:\.\d+)?)([a-z]?)")
_STEP_HEADING_RE = re.compile(r"^#{1,6}\s+(\d.*)$")
_STEP_HEADING_NUM_RE = re.compile(r"(?:^|,?\s+and\s+)(\d+(?:\.\d+)?)\.?(?=\s|$)")
_STEP_TOP_RE = re.compile(r"^(\d+)([a-z]?)\.\s")
_STEP_LETTER_RE = re.compile(r"\s*([a-z])\.(?:\s*[–-]\s*([a-z])\.)?\s")
_STEP_FENCE_RE = re.compile(r"^\s*(```|~~~)")

# Read as whole text in each: a pointer is a pointer wherever it sits, comment,
# string or prose. `.html` and `.json` are not read - what this tree keeps of
# them is rendered from a plan or recorded by a run, and a plan's task text
# quotes pointers as the defect it records.
_STEP_SCAN_EXTS = (".md", ".py", ".sh", ".js", ".mjs", ".yml", ".yaml", ".toml")

# A ROW HERE HOLDS FOR THIS SCAN, in its own words, for the same reason the
# citation scan keeps its own table rather than borrowing another scan's.
STEP_POINTER_SCAN_EXEMPT = (
    ("CHANGELOG.md",
     "released history: an entry naming the step a release changed was true of "
     "the document that release shipped, and renumbering that document later "
     "does not make the entry wrong about its own release - rewriting a shipped "
     "entry to keep this scan quiet is worse than the scan"),
    ("docs/research/",
     "dated investigations: each names the components it measured as they stood "
     "the day it measured them, so a step it points at is a reading of that "
     "day's document and not an instruction to today's reader"),
    ("docs/design/",
     "dated design records: they describe the tree as it was at the decision, "
     "so a pointer in one is history in the same way a past tense is"),
    ("docs/audit/audit-report.md",
     "rendered from the plan on every report, and the plan's task text is where "
     "a stale pointer is legitimately quoted - as the defect a task records. It "
     "is gitignored as a FILE, so without this row the verdict would move with "
     "whether anybody had rendered a report in this checkout"),
)


def _step_range(first, last):
    """Every step a written range spans: each letter of `5c-5e`, each number of
    `3-5`, and the two endpoints alone when they share no prefix to count on."""
    a = _STEP_PARTS_RE.match(first)
    b = _STEP_PARTS_RE.match(last)
    if a.group(1) == b.group(1) and a.group(2) and b.group(2) \
            and a.group(2) <= b.group(2):
        return ["%s%s" % (a.group(1), chr(c))
                for c in range(ord(a.group(2)), ord(b.group(2)) + 1)]
    if first.isdigit() and last.isdigit() and int(first) <= int(last):
        return [str(n) for n in range(int(first), int(last) + 1)]
    return [first, last]


def _steps_written(listed):
    """The steps one written list names, in order: `3, 3b and 5` is three."""
    out = []
    for item in _STEP_ITEM_RE.finditer(listed):
        ends = re.split(r"\s*[–-]\s*", item.group(0))
        out.extend(_step_range(ends[0], ends[-1]) if len(ends) == 2 else ends)
    return out


def _step_pointers(text):
    """[(lineno, document as written, step)] -- every numbered-step pointer in
    `text`, in the order written. The line is the one the document is named on
    for `<doc> step N`, and the one the word opens on for `step N of <doc>`."""
    found = []
    for m in _STEP_FORWARD_RE.finditer(text):
        line = text.count("\n", 0, m.start(1)) + 1
        found.extend((m.start(1), line, m.group(1), s)
                     for s in _steps_written(m.group(3)))
    for m in _STEP_BACKWARD_RE.finditer(text):
        line = text.count("\n", 0, m.start(1)) + 1
        found.extend((m.start(1), line, m.group(3), s)
                     for s in _steps_written(m.group(2)))
    return [(line, doc, step) for _pos, line, doc, step
            in sorted(found, key=lambda f: f[0])]


def _letters(match):
    """The letters one lettered item names - one, or every letter of a range."""
    first = match.group(1)
    last = match.group(2) or first
    return [chr(c) for c in range(ord(first), ord(last) + 1)]


def _md_steps(text):
    """frozenset of every step token a markdown document numbers.

    The comment above `_STEP_TOKEN` says what counts. A lettered item belongs to
    the plain top-level item it sits under; a column-0 line that is neither ends
    that list, so a later indented `a.` is not credited to it.
    """
    held = set()
    in_fence = False
    heading = None
    current = None
    for line in text.split("\n"):
        if _STEP_FENCE_RE.match(line):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        if line.startswith("#"):
            current = None
            heading = None
            hit = _STEP_HEADING_RE.match(line)
            if hit is not None:
                nums = [n.group(1) for n in
                        _STEP_HEADING_NUM_RE.finditer(hit.group(1))]
                held.update(nums)
                if nums and nums[0].isdigit():
                    heading = nums[0]
            continue
        top = _STEP_TOP_RE.match(line)
        if top is not None:
            num, letter = top.group(1), top.group(2)
            if letter:
                held.add(num + letter)
                current = None
                continue
            held.add(num)
            if heading is not None:
                held.add("%s.%s" % (heading, num))
            current = num
            inline = _STEP_LETTER_RE.match(line, top.end() - 1)
            if inline is not None:
                held.update(num + c for c in _letters(inline))
            continue
        if line[:1] and not line[:1].isspace():
            current = None
            continue
        nested = _STEP_LETTER_RE.match(line)
        if current is not None and nested is not None and line[:1].isspace():
            held.update(current + c for c in _letters(nested))
    return frozenset(held)


def _step_document(name, documents):
    """The one kept document a pointer's name resolves to, or None with why.

    A name matches a path it equals or ends (after a `/`), so a pointer may say
    `execute-task.md` or `reference/execute-task.md`. None and several are both
    reported: a pointer the reader cannot follow is the defect, whichever way.
    """
    hits = [rel for rel in documents
            if rel == name or rel.endswith("/" + name)]
    if len(hits) == 1:
        return hits[0], None
    if not hits:
        return None, "names no document this tree keeps"
    return None, "is ambiguous - it names each of %s" % (", ".join(sorted(hits)),)


def step_pointer_violations(repo_root=None, table=None):
    """[(rel, lineno, pointer, why)] -- a pointer to a numbered step its
    document does not hold, or to a document this tree does not keep.

    The file set is this scan's own `STEP_POINTER_SCAN_EXEMPT` over the shared
    derived walk; the documents a pointer may name are every `.md` that walk
    lists, exempted or not, since a released entry is still a document a live
    pointer can name. `table` is overridable for the case proving the rows are
    what keeps history quiet.

    A file or document that cannot be read is NAMED, never skipped: "nothing to
    report" must not also mean "could not look".
    """
    root = repo_root if repo_root is not None else _output.REPO_ROOT
    rows = STEP_POINTER_SCAN_EXEMPT if table is None else table
    scan = _output_lints.prose_scan_set(_STEP_SCAN_EXTS, root, rows)
    if scan["problem"] is not None:
        return [(".gitignore", 0, "", scan["problem"])]
    documents = [rel for rel in list(scan["paths"]) + list(scan["exempted"])
                 if rel.endswith(".md")]
    texts = {}

    def read(rel):
        if rel not in texts:
            path = os.path.join(root, rel.replace("/", os.sep))
            try:
                with io.open(path, "r", encoding="utf-8") as fh:
                    texts[rel] = fh.read()
            except (OSError, UnicodeDecodeError) as exc:
                texts[rel] = exc
        return texts[rel]

    steps = {}
    out = []
    for rel in scan["paths"]:
        text = read(rel)
        if not isinstance(text, str):
            out.append((rel, 0, "", "<unreadable: %s>" % (text,)))
            continue
        for lineno, name, step in _step_pointers(text):
            pointer = "%s step %s" % (name, step)
            target, why = _step_document(name, documents)
            if target is None:
                out.append((rel, lineno, pointer, why))
                continue
            if target not in steps:
                body = read(target)
                steps[target] = (_md_steps(body) if isinstance(body, str)
                                 else body)
            held = steps[target]
            if not isinstance(held, frozenset):
                out.append((rel, lineno, pointer,
                            "%s cannot be read: %s" % (target, held)))
            elif step not in held:
                out.append((rel, lineno, pointer,
                            "%s holds no step %s" % (target, step)))
    return out


def _guide_file_blocks(section2):
    """{heading line: block text} for every `### ` block of the guide's
    file-by-file section. `{}` when there is no such section."""
    if section2 is None:
        return {}
    out = {}
    for block in re.split(r"(?m)^(?=### )", section2):
        if block.startswith("### "):
            out[block.split("\n", 1)[0]] = block
    return out


def _accepted_verbs(path):
    """Every verb a command accepts as a POSITIONAL choice, as a sorted list.

    READ OFF THE PARSER'S OWN SOURCE, so a verb added to a command is inside
    this question by existing rather than by being remembered. Two spellings are
    read: a positional whose `choices` is a literal sequence of strings, and a
    subparser named by a literal (`add_parser("<verb>")`) - a command moving from
    the first to the second would otherwise leave this check with every verb at
    once and nothing going red. One built by a call is a question the AST cannot
    answer - reported by nothing rather than guessed at, because a guess would
    fail an honest document.

    An unreadable or unparseable file yields nothing. It is not this check's
    business to report one: `layer_violations` and the house-style lints already
    read every file here and fail on a file that will not parse.
    """
    try:
        with io.open(path, "r", encoding="utf-8") as fh:
            tree = ast.parse(fh.read())
    except (OSError, UnicodeDecodeError, SyntaxError):
        return []
    verbs = set()
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr in ("add_argument", "add_parser")
                and node.args):
            continue
        first = node.args[0]
        if node.func.attr == "add_parser":
            if isinstance(first, ast.Constant) and isinstance(first.value, str):
                verbs.add(first.value)
            continue
        if not (isinstance(first, ast.Constant)
                and isinstance(first.value, str)
                and not first.value.startswith("-")):
            continue
        for kw in node.keywords:
            if kw.arg != "choices" or not isinstance(kw.value, (ast.List, ast.Tuple)):
                continue
            for element in kw.value.elts:
                if isinstance(element, ast.Constant) and isinstance(element.value, str):
                    verbs.add(element.value)
    return sorted(verbs)


def _verb_documented(block, verb):
    """True when `verb` appears inside a code span of `block`.

    INSIDE BACKTICKS AND NOT ANYWHERE, because the words these verbs are spelled
    with -- `add`, `start`, `done`, `show` -- are also ordinary English, and a
    rule satisfied by prose would be satisfied by a sentence that happens to use
    the word while saying nothing about the verb. A code span is how this guide
    names a thing a reader can type, so it is also the evidence that the verb was
    described rather than mentioned. The span may carry the verb's arguments
    (`start <taskId>`), which is why the verb is matched as a word inside it
    rather than as the whole of it.

    A DOT AHEAD OF IT DISQUALIFIES THE SPAN, and that is the difference between
    a verb and a field named after one. `task.done` is the journal row a close
    writes; a section naming only that has described the ROW and not the verb,
    and the first draft of this rule accepted it -- so the mutation that deletes
    the verb's own paragraph left the check green, which is the kind of pass
    that makes a lint worth nothing.
    """
    if not block:
        return False
    pattern = r"`[^`\n]*(?<![\w.\-])%s(?![\w-])[^`\n]*`" % (re.escape(verb),)
    return re.search(pattern, block) is not None


def guide_enumeration(guide_path=None, script_dir=None, hooks_dir=None):
    """[(filename, problem), ...] - every scripts/hooks .py file the guide's
    enumeration sections have gone out of step with.

    Three things are checked, and each names its own violation:

      * TREE COVERAGE. Every real `hooks/*.py` and `scripts/*.py` basename must
        appear as a literal substring somewhere in the fenced code block under
        "## 1. Directory tree" - the tree is meant to be a full inventory (one
        line per file, at the neighbors' granularity), so a file absent from it
        is a file the tree no longer lists at all.

      * SECTION-2 COVERAGE. Every real file must have its basename appear in at
        least one `### ` heading line under "## 2. File-by-file logic" (up to
        the next `## ` heading). The match rule is deliberately pragmatic, not
        "one heading per file": several files legitimately share a single
        heading today (`_manifest_io.py` + `migrate-manifest.py` +
        `commands/migrate.md` share one heading, `render-report.py` +
        `_report_ui.py`'s split is folded into render-report's own heading) -
        "the filename appears in SOME ### heading" is the rule this function
        enforces, stated here because that is the only place it needs to be.

      * VERB COVERAGE. Every verb a command accepts as a positional choice must
        appear in a code span of the section that describes it. A FILE is the
        granularity the two checks above work at, and a file is not what grows:
        a whole verb lands INSIDE an entry point that has had its heading and its
        tree line for releases, so the enumeration went on passing over a
        document describing a command that had learnt to do something else. Read
        off the parser's own `choices` (`_accepted_verbs`), so the guide is
        graded against what the command takes rather than against a list
        somebody maintained beside it.

    A missing heading, a missing tree entry OR an undocumented verb is reported
    once, in `_real_source_files()` order (scripts before hooks, each
    alphabetical).

    SCOPED TO `scripts/` + `hooks/`, AND `tests/` IS DELIBERATELY OUT. Section 2 is
    "File-by-file logic" because each of those files answers a question a reader of the
    PRODUCT has - what does `_areas.py` decide, what does `require-plan.py` refuse. A
    test file answers no such question: it is the cases of the file beside it, and its
    entry would say so 47 times. What the guide owes instead is ONE section describing
    `tests/` - the harness, the naming rule, the transformation - which is a thing a
    reader genuinely needs and which no per-file enumeration would ever produce.
    Widening this function would make that one section 48, and would put the guide's
    length in the way of finishing the migration.

    MATCHED BY BASENAME, REPORTED BY RELNAME. A directory tree draws a nested
    file as an indented `core.py` under a `usage/` line, not as the string
    `usage/core.py`, so demanding the relname would fail a correctly drawn tree;
    and a basename is unambiguous here because `layer_violations()` fails a tree
    in which two files share one (see `_module_files`). The violation still names
    the relname, because that is the thing the reader has to go and open.
    """
    path = _guide_path(guide_path)
    rel = "PLUGIN-BUILD-GUIDE.md" if guide_path is None else path
    try:
        with open(path, "r", encoding="utf-8") as fh:
            text = fh.read()
    except (OSError, UnicodeDecodeError) as exc:
        return [(rel, "unreadable: %s" % exc)]

    tree_block = _fenced_block_after(text, _TREE_HEADING)
    section2 = _section_text(text, _SECTION2_HEADING)
    headings = re.findall(r"^### .*$", section2, re.M) if section2 is not None else []

    blocks = _guide_file_blocks(section2)

    violations = []
    for rel, _kind, path in _real_source_files(script_dir, hooks_dir):
        base = os.path.basename(rel)
        if tree_block is None or base not in tree_block:
            violations.append((rel, "missing from the '%s' tree" % _TREE_HEADING))
        mine = [h for h in headings if base in h]
        if not mine:
            violations.append((rel, "no '### ' heading in '%s' mentions it"
                                % _SECTION2_HEADING))
            continue
        # ASKED OF EVERY SECTION THAT NAMES THE FILE, which is the same "some
        # heading" rule as above: several files legitimately share one section
        # and one file may be described across more than one, so a verb named
        # under any of them is named.
        mine_blocks = [blocks.get(h) for h in mine]
        for verb in _accepted_verbs(path):
            if not any(_verb_documented(b, verb) for b in mine_blocks):
                violations.append(
                    (rel, "accepts the `%s` verb and no code span under %s "
                          "names it"
                     % (verb, " / ".join("'%s'" % h.strip() for h in mine))))
    return violations


# --- navigability -------------------------------------------------------------
# 400 lines is where a flat scroll stops being a map a reader can hold in their
# head - past this a file needs real `# --- name ---` section headers to stay
# navigable, the same house style `usage_ledger.py` / `audit-status.py` /
# `hooks/_config.py` already carry.
_NAV_MIN_LINES = 400

_NAV_HEADER_RE = re.compile(r"^# --- (.+?) -+\s*$")


def _section_header_names(text):
    """The names of every top-level section header in `text`, or None if it
    will not tokenize.

    READ AS TOKENS, NOT AS LINES, AND NOT AS AN AST. A section header IS a
    comment, and `ast.parse` throws comments away entirely - the parser this
    module reaches for everywhere else cannot see one at all, which is why the
    tool here is the tokenizer rather than the AST. What the line regex could
    not see is the difference between a header and a DOCSTRING QUOTING ONE:
    identical characters at the identical column, and only the tokenizer knows
    the second is inside a STRING. A 509-line file whose docstring explained the
    house style by showing two markers passed this lint carrying zero real ones,
    which is the quiet direction of that failure - a prose mention that makes a
    check pass.

    Column 0 only, the same rule the line form had: a header indented inside a
    function is not a landmark a reader scanning the LEFT MARGIN can find.

    None rather than an empty list for a file that will not tokenize: an empty
    list is a real answer ("this file has no headers") and would make a file
    nothing could read indistinguishable from one that was read and found
    wanting. The caller reports the two differently.
    """
    try:
        tokens = list(tokenize.generate_tokens(io.StringIO(text).readline))
    except (tokenize.TokenError, IndentationError, SyntaxError):
        return None
    names = []
    for token in tokens:
        if token.type != tokenize.COMMENT or token.start[1] != 0:
            continue
        match = _NAV_HEADER_RE.match(token.line)
        if match:
            names.append(match.group(1).strip())
    return names


def navigability_violations(script_dir=None, hooks_dir=None):
    """(filename, problem) for every long .py file that is not carrying enough
    real section headers to be navigable.

    "Long" is `_NAV_MIN_LINES` or more; "enough" is at least 2 top-level (column
    0, unindented) `# --- name ---` headers OTHER than `# --- selftest ---` -
    the same house-style marker `usage_ledger.py` and this module's own new
    headers use. A header buried inside a function (the indented sub-comments a
    selftest sometimes carries to label its own case groups) does not count:
    it is not a landmark a reader scanning the LEFT MARGIN can find. Only
    `# --- selftest ---` itself is exempt from the count - a file's own test
    block does not make its PRODUCTION code any easier to navigate.

    A file that will not tokenize is a violation rather than a skip - the same
    rule `tests_import_violations()` follows for a file that will not parse, and
    for the same reason: a scan that silently passes over a file it could not
    read is claiming a clean answer about it.

    A file that will not OPEN is now named on the same argument. It was
    a bare `continue` for as long as the tokenize branch has been a violation,
    which made this function inconsistent with its own docstring: the rule was
    applied to the parser's failure and not to the filesystem's, and an
    unreadable file came back indistinguishable from a well-marked one. That is
    the quiet direction, so it is the one that had to move.
    """
    script_dir = script_dir or _output.SCRIPTS_DIR
    hooks_dir = hooks_dir if hooks_dir is not None else _output.HOOKS_DIR
    violations = []
    for rel, _kind, path in _real_source_files(script_dir, hooks_dir, lints=True):
        try:
            with open(path, "r", encoding="utf-8") as fh:
                lines = fh.readlines()
        except (OSError, UnicodeDecodeError) as exc:
            violations.append((rel, "unreadable: %s; its section headers cannot "
                                    "be counted" % (exc,)))
            continue
        if len(lines) < _NAV_MIN_LINES:
            continue
        names = _section_header_names("".join(lines))
        if names is None:
            violations.append((rel,
                                "%d lines and does not tokenize; its section headers "
                                "cannot be counted" % (len(lines),)))
            continue
        headers = len([name for name in names if name != "selftest"])
        if headers < 2:
            violations.append((rel,
                                "%d lines but only %d non-selftest section header(s) "
                                "(# --- name ---); needs >= 2 to be navigable"
                                % (len(lines), headers)))
    return violations


# --- one config key, one interpretation -------------------------------------------
# TWO THINGS THAT HAD TO AGREE, WITH NOTHING COMPARING THEM. That is one shape, and
# a single release closed three defects wearing it: two helpers deriving the same
# configured value in two files, a new door built beside a walk another module
# already performed, and a lint whose documents were not updated when its behaviour
# changed. Only the first is mechanisable from source alone, and it is the one that
# SHIPPED. `meta.ado.types.bug` was derived once inline in `_ado_parent.inventory`
# and once as `_ado_conventions`' own default; the two spellings disagreed about a
# PADDED name, so a bug row carried one type while the exemption written to
# recognise those rows looked for another, and `requireParent` refused the create
# that exemption exists to allow. Neither file collided with the other, no needle
# could be written for a derivation that exists once, and every check in this module
# passed over it. `_ado_parent.bug_type` is the one door that ended it; this is the
# rule that would have named it the day it arrived.
#
# WHAT COUNTS AS A CONFIGURATION KEY IS DERIVED, NEVER TYPED HERE. The two schemas
# under `plugins/audit/schema/` are what this plugin publishes as the definition of
# a config file and of a manifest, so a key added there is watched by default and no
# hand list can go stale behind them - the same argument the two prose scans make
# for reading a set derived off `.gitignore`. A path is ANCHORED at a top-level
# property of the config schema or of the plan schema's `meta`, and the anchor is
# what does the real work rather than the vocabulary: `detected["types"]["bug"]` in
# `ado-connect.py` is a BOARD's answer to a probe and not a configured value, and an
# unanchored scan reads it as `meta.ado.types.bug` and convicts a file that reads no
# configuration at all. That was not hypothetical; it was the first thing this scan
# reported before the anchor existed.
#
# ONE KEY PATH SPANS BOTH SCHEMAS ON PURPOSE. `usage.ledgerDir`, `usage.showCost`
# and `usage.pricingAsOf` are declared in the config file AND under `meta.usage`,
# and the plan schema says of the first: "Must match usage.ledgerDir in
# .claude/audit.config.json when either is customized." They are one fact with two
# homes, so reading them under one key path is the rule working, not a collision.
#
# ONLY WHITESPACE AND CASE ARE COMPARED, AND THE NARROWING WAS MEASURED RATHER THAN
# PREFERRED. The wider rule this obviously wants - compare the DEFAULT each reader
# supplies as well - was run over this tree first and convicted most of the keys two
# modules share, every hit the same pair: `_config_rules` grades a key and supplies
# no fallback, because a validator has nothing to fall back TO, while the module
# that CONSUMES the key reads it with `or DEFAULT`. That difference is the two
# modules doing different jobs, and a coverage rule that convicts the architecture
# arrives red and gets an exemption written for it on day one - which is how an
# exemption table stops meaning anything. Whitespace is not a job difference:
# whatever a reader is FOR, `" Bug "` and `"Bug"` are either the same configured
# value or they are not, and two modules must not answer that differently.
#
# WHAT THIS FOLLOWS, said rather than implied, because a rule whose blind spot is
# undocumented reads as coverage. It follows a literal lookup chain - `.get("k")` and
# `["k"]` - down to an anchor; a local bound from one; a parameter NAMED after an
# anchor; and a call to a MERGED-BLOCK ACCESSOR, a helper named `<root>_cfg` for the
# top-level block it hands back with defaults filled in.
#
# THAT LAST SHAPE WAS ADDED FOR EXACTLY THIS GAP, FOUND ONLY AFTER IT SHIPPED. The
# panel's Usage payload takes its `usage` block from `usage_cfg(config)` and reads
# `usage.bands` and `usage.showCost` off it, so no key on those lines is an anchor
# and, without this shape, the module is absent from those keys' reader lists
# ENTIRELY. The read that exposed it was a `usage.pricingAsOf` the payload served
# as typed while deciding, in the same dict literal, on the trimmed one - a read
# the payload no longer makes. A rule added to catch one key read two ways could
# not see the copy that shipped. It was widened
# rather than merely recorded because widening it convicted exactly that key and
# nothing else on this tree: a rule that arrives red on unrelated code buys an
# exemption on day one, and this one arrives red on the defect and green behind its
# repair.
#
# WHERE IT STILL STOPS. At a block accessor whose NAME does not spell its block
# (`render-report._panel_cfg`), because the attribution IS the name and no callee is
# opened; at a key read off a block that arrived any other way - through a second
# call, or assembled rather than looked up; at a value normalised inside a helper,
# on the far side of a call this scan does not follow; and at any disagreement that
# is not about text. It is a floor under one shape and not a proof that two readers
# agree.
_CONFIG_SCHEMA = os.path.join(_output.PLUGIN_ROOT, "schema",
                              "audit-config.schema.json")
_PLAN_SCHEMA = os.path.join(_output.PLUGIN_ROOT, "schema",
                            "audit-plan.schema.json")

# The string methods that change what a configured value MEANS without changing
# what it looks like in the file. `replace` is deliberately absent: it takes
# arguments, so two readers calling it are not doing the same thing by virtue of the
# name alone, and a rule convicting them would be reporting a coincidence.
_TEXT_NORMALISERS = frozenset(("strip", "lstrip", "rstrip", "lower", "upper",
                               "casefold", "title"))

# The suffix that makes a helper's NAME the block it returns. `usage_cfg(cfg)` and
# `policy_cfg(cfg)` hand back one top-level block with its defaults filled in, and
# the caller then reads keys off the result with the block's name appearing nowhere
# on the line - which is a chain with no anchor and, before this, a read the walk
# below could not see at all.
#
# WHICH PREFIXES COUNT IS DERIVED, like the vocabulary itself: the text in front of
# this suffix has to be a top-level property of one of the two schemas. So an
# accessor added for a block the schemas already declare is followed the day it
# lands, no hand list can go stale behind it, and `render-report._panel_cfg` - named
# for the surface it serves rather than for a block - stays outside the rule instead
# of turning every `*_cfg` call in the tree into an anchor.
_BLOCK_ACCESSOR_SUFFIX = "_cfg"

# A reason shorter than this is a label. The same instrument as `_MIN_ROUTE_REASON`
# above and `prove-gates.py`'s `_MIN_ALLOW_REASON`, kept as its own constant because
# the two tables here are free to disagree about how much argument a row owes.
_MIN_MIRROR_REASON = 80


def _schema_property_names(node):
    """Every name declared under a `properties` object anywhere in `node`.

    Recursive over the whole document rather than one level, because the
    vocabulary that matters is nested: `bug` lives at
    `meta.ado.types.properties.bug` and a one-level read would see `ado` alone.
    """
    names = set()
    if isinstance(node, dict):
        declared = node.get("properties")
        if isinstance(declared, dict):
            names.update(declared)
        for value in node.values():
            names |= _schema_property_names(value)
    elif isinstance(node, list):
        for value in node:
            names |= _schema_property_names(value)
    return names


def config_vocabulary(config_schema=None, plan_schema=None):
    """`(roots, names)` - the configuration key names the two schemas declare.

    `names` is every property name anywhere in the config schema or under the
    plan schema's `meta`; `roots` is the TOP-LEVEL properties of each, which is
    where a configuration path is allowed to start.

    ONLY `meta` OF THE PLAN SCHEMA, and the omission is the design. The rest of
    that document describes phases, tasks and findings - `id`, `title`, `type`,
    `basis`, `message` - which are the field names of ordinary records this tree
    reads by the hundred. Admitting them would make every `task["id"]` a
    configuration read, and the scan reported them by the dozen before this was
    narrowed. `meta` is the half a user CONFIGURES, which is this rule's subject.

    Raises rather than returning an empty vocabulary on an unreadable schema:
    this is a guard, and a guard with nothing in its vocabulary reports exactly
    what a clean tree reports. `config_read_violations` catches and says so.
    """
    with open(config_schema or _CONFIG_SCHEMA, "r", encoding="utf-8") as fh:
        config = json.load(fh)
    with open(plan_schema or _PLAN_SCHEMA, "r", encoding="utf-8") as fh:
        plan = json.load(fh)
    meta = (plan.get("$defs") or {}).get("meta") or {}
    names = _schema_property_names(config) | _schema_property_names(meta)
    roots = set(config.get("properties") or {}) | set(meta.get("properties") or {})
    return frozenset(roots), frozenset(names)


def _keyed_read(node):
    """`(receiver, key)` when `node` is a string-keyed dict lookup, else `None`.

    Both spellings, because this tree uses both for the same job: `.get("k")`
    where absence is ordinary and `["k"]` where the caller has already
    established the key is there.
    """
    if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
            and node.func.attr == "get" and node.args):
        first = node.args[0]
        if isinstance(first, ast.Constant) and isinstance(first.value, str):
            return node.func.value, first.value
        return None
    if isinstance(node, ast.Subscript):
        index = node.slice
        # Python 3.8 wraps a literal subscript in an `ast.Index`; 3.9 dropped the
        # wrapper and later versions no longer build one. Unwrapped BY SHAPE
        # rather than by naming the deprecated class, so this reads the same tree
        # on the 3.8 floor and on the interpreter CI actually runs.
        if not isinstance(index, ast.Constant) and hasattr(index, "value"):
            index = index.value
        if isinstance(index, ast.Constant) and isinstance(index.value, str):
            return node.value, index.value
    return None


def _peel_normalisers(node):
    """`(inner, normalisers)` - `node` with its wrappers taken off.

    A FALLBACK is peeled and NOT recorded. `or DEFAULT` and `X if ... else
    DEFAULT` say what a reader does when the key is absent, and the section note
    above records why that is deliberately not compared.
    """
    found = set()
    while True:
        if isinstance(node, ast.BoolOp) and isinstance(node.op, ast.Or):
            node = node.values[0]
            continue
        if isinstance(node, ast.IfExp):
            node = node.body
            continue
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                and node.func.attr in _TEXT_NORMALISERS):
            found.add(node.func.attr)
            node = node.func.value
            continue
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                and node.func.id == "str" and node.args):
            node = node.args[0]
            continue
        return node, frozenset(found)


def _block_accessor(node, roots):
    """The configuration block a `<root>_cfg(...)` call returns, or `None`.

    Both spellings of the call, because a caller reaches these through a module
    alias (`cfg_mod.usage_cfg(config)`) as often as by the bare name.

    ATTRIBUTED BY NAME, AND THAT IS WHERE IT ENDS. Nothing here opens the callee,
    so this believes a word: a function called `usage_cfg` is taken to return the
    `usage` block, and a helper named for a block it does not hand back would be
    read wrongly here. Parsing the body would be the honest version and is not
    what this buys - the name is also the only thing the READER of a call site
    has, so a rule that trusts it is wrong in exactly the places a person is.
    """
    if not isinstance(node, ast.Call):
        return None
    func = node.func
    if isinstance(func, ast.Name):
        name = func.id
    elif isinstance(func, ast.Attribute):
        name = func.attr
    else:
        return None
    if not name.endswith(_BLOCK_ACCESSOR_SUFFIX):
        return None
    block = name[:-len(_BLOCK_ACCESSOR_SUFFIX)]
    return block if block in roots else None


def _resolve_config_path(node, env, roots):
    """`(path, normalisers)` for a configuration read, or `(None, ...)`.

    `path` is a tuple of key names from an anchor down, `env` maps a local name
    to the `(path, normalisers)` it was bound from. The recursion stops at a
    receiver nothing identifies, and returns a path only when the last key it
    could not resolve a receiver for is itself an ANCHOR - a top-level property
    of one of the two schemas.

    A MERGED-BLOCK ACCESSOR IS AN ANCHOR TOO. A block that arrives through
    `usage_cfg(config)` leaves no key on the line, so every read off it used to
    resolve to nothing and the module holding those reads was missing from the
    key's reader list entirely - the panel's Usage payload, which reads
    `usage.bands` and `usage.showCost` off that block, among them. What that
    still does not reach is the section note above: the accessor is recognised by
    NAME, and no other call is followed.
    """
    node, normalisers = _peel_normalisers(node)
    if isinstance(node, ast.Name):
        known = env.get(node.id)
        if known is None:
            return None, normalisers
        return known[0], normalisers | known[1]
    block = _block_accessor(node, roots)
    if block is not None:
        return (block,), normalisers
    read = _keyed_read(node)
    if read is None:
        return None, normalisers
    receiver, key = read
    base, inner = _resolve_config_path(receiver, env, roots)
    normalisers = normalisers | inner
    if base is None:
        return ((key,) if key in roots else None), normalisers
    return base + (key,), normalisers


def _name_normalisers(scope, name):
    """Text normalisers applied to the local `name` anywhere in `scope`.

    THE READ AND THE TRIM DO NOT HAVE TO SHARE A LINE, which is the whole reason
    this exists. `_ado_parent.bug_type` - the one door the divergence this rule
    is named for was repaired into - reads `types.get("bug")` on one line and
    decides about its whitespace on the next two. A rule reading only the
    expression would see the repaired module as normalising NOTHING, and would
    then stay quiet about the very copy it exists to catch.

    Scoped to one function and matched by name, so a local rebound to something
    else inside the same body is attributed the normalisers of both. That
    imprecision is recorded rather than removed: names here are short-lived, and
    the alternative is a live-range analysis for a rule whose whole value is that
    it is cheap enough to run on every commit.
    """
    return _scope_normalisers(scope).get(name, frozenset())


def _scope_normalisers(scope):
    """`{local name: text normalisers applied to it}` for `scope`, in ONE walk.

    The index `_name_normalisers` answers from. A scope binds dozens of locals to
    configuration reads and every one of them used to cost a full walk of the
    scope; this walks once and every later question is a lookup.

    BUILT FOR THE SCOPE IT IS ASKED ABOUT AND READ FOR THAT SCOPE ONLY. A read
    is visited from the module and from the function holding it (see
    `_read_bindings`), and the two visits must each see their own scope's
    normalisers: an index built for the module and read for a function credits a
    local with a trim another function applies to a namesake, and the two
    readers of one key stop disagreeing on paper while they still disagree in
    the code. A name with no normaliser is absent, never an empty entry.
    """
    found = {}
    for node in ast.walk(scope):
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                and node.func.attr in _TEXT_NORMALISERS
                and isinstance(node.func.value, ast.Name)):
            found.setdefault(node.func.value.id, set()).add(node.func.attr)
    return dict((name, frozenset(attrs)) for name, attrs in found.items())


def _enclosing_normalisers(parents, node):
    """Text normalisers wrapped AROUND `node`, read upward from it.

    `_peel_normalisers` looks down from an expression and `_name_normalisers`
    looks along a local; neither can see `(types.get("bug") or "Bug").strip()`,
    where the trim sits above the read and the read is what the walk hands over.
    That hole was found by the case asserting two AGREEING readers stay quiet -
    the one that looks vacuous - because it was the only case whose two spellings
    differed in exactly this way.

    An `or`/`if-else` between the read and the method is climbed through: the
    fallback says what happens when the key is absent, and the trim above it is
    still an answer about the key's text.
    """
    found = set()
    while True:
        parent = parents.get(node)
        if parent is None:
            return frozenset(found)
        if isinstance(parent, ast.BoolOp) and isinstance(parent.op, ast.Or):
            node = parent
            continue
        if isinstance(parent, ast.IfExp) and parent.body is node:
            node = parent
            continue
        if (isinstance(parent, ast.Attribute)
                and parent.attr in _TEXT_NORMALISERS and parent.value is node):
            grandparent = parents.get(parent)
            if isinstance(grandparent, ast.Call) and grandparent.func is parent:
                found.add(parent.attr)
                node = grandparent
                continue
        return frozenset(found)


def _parent_map(tree):
    """`{child node: parent node}` for one module, built once and read by scope."""
    parents = {}
    for parent in ast.walk(tree):
        for child in ast.iter_child_nodes(parent):
            parents[child] = parent
    return parents


def _read_bindings(tree):
    """`{(lineno, col): local name}` for every read assigned to a bare name.

    Keyed by POSITION rather than by node, so the two scopes a read is visited
    from - the module and the function holding it - agree about which local it
    was bound to without either having to be the authority.
    """
    bound = {}
    for node in ast.walk(tree):
        if not isinstance(node, ast.Assign) or len(node.targets) != 1:
            continue
        if not isinstance(node.targets[0], ast.Name):
            continue
        value, _normalisers = _peel_normalisers(node.value)
        if _keyed_read(value) is not None:
            bound[(value.lineno, value.col_offset)] = node.targets[0].id
    return bound


def _scope_config_reads(scope, env, roots, names, bound, parents, index=None):
    """`{(lineno, col): (path, normalisers)}` for the reads inside one scope.

    Two passes, and the order is load-bearing: the bindings first, so a read
    written after `ado = meta.get("ado")` resolves through it. This codebase
    almost never spells a whole path in one expression - it destructures the
    block and reads a key off the local - so a scan without this pass sees a
    handful of chains and none of the reads that matter.

    `index` is `_scope_normalisers(scope)` and is built here when not given; a
    caller handing one over owes it for THIS scope, never its module's.
    """
    env = dict(env)
    index = _scope_normalisers(scope) if index is None else index
    for node in ast.walk(scope):
        if not isinstance(node, ast.Assign) or len(node.targets) != 1:
            continue
        if not isinstance(node.targets[0], ast.Name):
            continue
        path, normalisers = _resolve_config_path(node.value, env, roots)
        if path is None:
            continue
        local = node.targets[0].id
        env[local] = (path, normalisers | index.get(local, frozenset()))
    found = {}
    for node in ast.walk(scope):
        if _keyed_read(node) is None:
            continue
        path, normalisers = _resolve_config_path(node, env, roots)
        if path is None or len(path) < 2:
            continue
        if not all(key in names for key in path):
            continue
        normalisers = normalisers | _enclosing_normalisers(parents, node)
        local = bound.get((node.lineno, node.col_offset))
        if local is not None:
            normalisers = normalisers | index.get(local, frozenset())
        found[(node.lineno, node.col_offset)] = (path, normalisers)
    return found


def _module_config_reads(tree, roots, names):
    """`[(key path, lineno, normalisers)]` for one parsed module.

    Every function is scanned with its own environment, seeded with the
    parameters NAMED after an anchor - `def bug_type(ado)` is handed the ADO
    block and this tree says so in the parameter name throughout. Without that
    seed a helper taking the block as an argument reads no configuration at all,
    which is exactly where the derivation this rule is named for lived.

    The module scope is walked too, and it descends into those same functions
    with no parameters bound - so a read is visited twice and the LONGER path
    wins, with the normalisers of both. A shorter answer is the scan failing to
    resolve a receiver, never a second opinion about where the key lives.
    """
    bound = _read_bindings(tree)
    parents = _parent_map(tree)
    scopes = [(tree, {})]
    for node in ast.walk(tree):
        if not isinstance(node, ast.FunctionDef):
            continue
        env = {}
        for arg in list(node.args.args) + list(node.args.kwonlyargs):
            if arg.arg in roots:
                env[arg.arg] = ((arg.arg,), frozenset())
        scopes.append((node, env))
    found = {}
    for scope, env in scopes:
        for site, (path, normalisers) in _scope_config_reads(
                scope, env, roots, names, bound, parents).items():
            seen = found.get(site)
            if seen is None:
                found[site] = (path, normalisers)
            elif len(path) > len(seen[0]):
                found[site] = (path, normalisers | seen[1])
            else:
                found[site] = (seen[0], seen[1] | normalisers)
    return sorted((".".join(path), lineno, tuple(sorted(normalisers)))
                  for (lineno, _col), (path, normalisers) in found.items())


_CONFIG_READS = {}
_CONFIG_READS_KEY = "default tree"


def config_key_reads(script_dir=None, hooks_dir=None, vocabulary=None):
    """`({key path: [(relname, lineno, normalisers)]}, unreadable)`.

    Every configuration key read anywhere under `scripts/` or `hooks/`, through
    the SAME walk every other rule in this module uses (`_real_source_files`) -
    hooks included, because a hook mirroring a constant is one of the two readers
    this compares and scanning only `scripts/` would make the mirror invisible on
    exactly the side that cannot import the other.

    `unreadable` is `[(relname, why)]` for a file that would not parse, returned
    beside the answer rather than dropped from it: a module the scan could not
    open is not a module with no configuration reads in it.

    MEMOISED FOR THE DEFAULT TREE ONLY - the `_scan_edges` precedent, for the same
    reason and under the same three rules. Profiled with `cProfile`, one run of
    `tests/test__deps.py --selftest` entered this function dozens of times: a few
    from the suite's own cases and the rest from `config_divergences` and
    `config_read_violations`, which each ask for the whole picture - and every
    call parsed the same tree to the same answer. So: ONLY the default tree is
    cached (a caller handing over its own `script_dir` or `hooks_dir` is neither
    served from the cache nor written into it, which is what keeps a fixture from
    poisoning what the real tree sees); the cache is the ANSWER and every caller
    gets a COPY (`reads` is a dict of lists and one caller's `.append()` must not
    become another's input); and the cache lives for one process, which is one
    run of a suite or one gate - the tree cannot change under it, and
    `prove-gates.py` never mutates the checkout at all: each of its rows runs a
    fresh process in a worker tree of its own.

    THE VOCABULARY IS PART OF THE KEY, NOT A REASON TO BYPASS. `config_read_violations`
    always hands one over explicitly, so a memo that treated "vocabulary given" as
    "not the default question" served almost nothing - measured: two hits in
    fifty-two calls. The answer is a pure function of (tree, vocabulary); the tree
    is the default one, so a different vocabulary over it is a different, equally
    cacheable question. `config_vocabulary()` returns two frozensets, which is what
    makes the pair a key without a conversion step.
    """
    if (script_dir not in (None, _output.SCRIPTS_DIR)
            or hooks_dir not in (None, _output.HOOKS_DIR)):
        return _config_key_reads_once(script_dir, hooks_dir, vocabulary)
    key = config_vocabulary() if vocabulary is None else tuple(vocabulary)
    if key not in _CONFIG_READS:
        _CONFIG_READS[key] = _config_key_reads_once(None, None, key)
    reads, unreadable = _CONFIG_READS[key]
    return dict((k, list(v)) for k, v in reads.items()), list(unreadable)


def _config_key_reads_once(script_dir, hooks_dir, vocabulary):
    """`config_key_reads` with no memo - one real walk and parse of the tree."""
    roots, names = config_vocabulary() if vocabulary is None else vocabulary
    reads = {}
    unreadable = []
    for rel, _kind, path in _real_source_files(script_dir, hooks_dir, lints=True):
        try:
            with open(path, "r", encoding="utf-8") as fh:
                tree = ast.parse(fh.read(), filename=rel)
        except (OSError, SyntaxError, UnicodeDecodeError) as exc:
            unreadable.append((rel, "%s" % (exc,)))
            continue
        for key, lineno, normalisers in _module_config_reads(tree, roots, names):
            reads.setdefault(key, []).append((rel, lineno, normalisers))
    return reads, unreadable


def config_divergences(script_dir=None, hooks_dir=None, vocabulary=None):
    """`{key path: {relname: normalisers}}` for keys two modules read differently.

    The judgement, with no table applied - `config_read_violations` is what
    decides which of these are declared. Separate so a case can ask what the tree
    ACTUALLY does without the allow-list standing in front of the answer, the
    same reason `shared_concern_slack` is not folded into its violation rule.
    """
    reads, _unreadable = config_key_reads(script_dir, hooks_dir, vocabulary)
    divergent = {}
    for key, sites in reads.items():
        by_module = {}
        for rel, _lineno, normalisers in sites:
            by_module[rel] = by_module.get(rel, frozenset()) | frozenset(normalisers)
        if len(by_module) < 2 or len(set(by_module.values())) < 2:
            continue
        divergent[key] = by_module
    return divergent


def _spell_normalisers(normalisers):
    """`as typed` / `through strip` - how a module interprets a value, in words."""
    if not normalisers:
        return "as typed"
    return "through %s" % (", ".join(sorted(normalisers)),)


# WHERE TWO MODULES READ ONE KEY DIFFERENTLY AND THAT IS THE RIGHT ANSWER. Every
# row is a decision with its reason attached, the way `KNOWN_LAYER_DEBT` already
# is here, and the reason is CHECKED rather than read: the row names the modules that disagree, they must still be exactly the
# modules that disagree, and each must be named in the reason itself. A row about
# one file while the recorded divergence belongs to another is an allow-list entry
# for a different thing, which is `ld3`'s finding one table over.
#
# THE TABLE MAY ONLY SHRINK. A new divergence fails the build by name; so does a
# row whose readers have come to agree, because a row nobody checks reads exactly
# like a check.
KNOWN_CONFIG_MIRRORS = (
    ("ado.sprint.team",
     ("manifest/_manifest_ado.py", "status/_doctor_ado.py"),
     "NEITHER OF THESE DERIVES THE VALUE, which is the whole reason they are "
     "allowed to differ. `_manifest_ado` VALIDATES the key and trims only to "
     "refuse a team that is blank once trimmed - the trim is the test, not an "
     "interpretation it hands on. `_doctor_ado` ECHOES the configured value with "
     "%r into a diagnostic line, deliberately verbatim, because a doctor exists "
     "to show what is in the file and not what the plugin would make of it; the "
     "quotes are there so a reader SEES the padding this row is about. Nothing "
     "in Python resolves the team for use - the sync command does that against "
     "the board - so there is no second derivation here for the first to "
     "disagree with. THE DAY A MODULE RESOLVES THE TEAM FOR USE it has to trim, "
     "and this row has to go rather than be widened to cover it."),
    ("ci.runId",
     ("governance/_trail_audit.py", "manifest/audit-task.py",
      "status/_status_facts.py"),
     "ONLY ONE OF THESE PRINTS THE VALUE; THE OTHERS COMPARE IT. `_status_facts` "
     "writes the run id into the head line of `/audit:status`, and there a run id "
     "of spaces would print as `run` followed by blanks, so it trims the id "
     "before testing it and prints it without padding: a blank id reads `no run "
     "id recorded`. `_trail_audit` and `audit-task` use the id as a key - to find "
     "the journal row that recorded the run, or the run a coupling names - and "
     "must match it exactly as written, so they do not trim. The two answers "
     "differ only for an id that is blank or padded, which the plan's own "
     "writers do not produce. THE DAY A SURFACE DECIDES ANYTHING FROM THE "
     "TRIMMED ID rather than printing it, or the schema starts to refuse a blank "
     "id, this row has to go: refusing it at write time makes every reader's "
     "answer the same and leaves nothing to declare."),
    # `usage.pricingAsOf` was the second row here and is GONE rather than kept as
    # history. Its recorded residual was real - the plan schema asks only
    # `minLength: 1`, so a whitespace-only value validated, reached three surfaces
    # as `rates as of` followed by nothing, and was called undeclared by the
    # fourth - and its own revisit trigger named the repair: trim the manifest key
    # where it is rendered. `audit-status` and `audit-usage` now do, and the
    # report's dated basis comes from `_usage_core._declared_as_of`, reached
    # through `project_pricing`, which trims it the same way - so every reader
    # answers the same way about whitespace and there is nothing
    # left to declare. The row could not stay: a row whose readers have come to
    # agree fails this module's own check, which is what keeps this table from
    # recording its own history.
)


def config_read_violations(script_dir=None, hooks_dir=None, mirrors=None,
                           vocabulary=None):
    """`(key path, problem)` for a configuration key two modules interpret apart.

    The pair nothing compared, and the reason this module grew a fourth kind of
    check: a key read in two files, with two answers about whitespace, and both
    files green under every other rule here.

    Four shapes are reported, and the last three are what stop this becoming a
    no-op the way a needle that no longer matches does:

      * a key two modules normalise differently, named in no row;
      * a `KNOWN_CONFIG_MIRRORS` row whose readers have come to agree, or whose
        recorded readers are no longer the ones that disagree, or whose reason is
        too short to be one or does not name the modules it is about;
      * a file the scan could not parse, which is not a file with no
        configuration reads in it;
      * an empty vocabulary or an empty scan - a schema that moved, or a walk
        that stopped finding anything, would otherwise print what a clean tree
        prints.

    `mirrors` and `vocabulary` default to this module's own and are arguments for
    the reason `layer_violations` takes `layers`: a caller handing over a fixture
    tree has to be able to hand over the declarations that go with it, or every
    fixture case fails on rows about keys its tree never had.
    """
    try:
        roots, names = config_vocabulary() if vocabulary is None else vocabulary
    except (OSError, ValueError, UnicodeDecodeError) as exc:
        return [("<schema>", "the configuration schemas could not be read (%s), "
                             "so no configuration key was checked at all"
                 % (exc,))]
    if not roots or not names:
        return [("<schema>", "the configuration schemas declare no properties - "
                             "this rule has an empty vocabulary and is now "
                             "checking nothing")]
    reads, unreadable = config_key_reads(script_dir, hooks_dir, (roots, names))
    violations = [(rel, "will not parse (%s), so its configuration reads were "
                        "not checked" % (why,)) for rel, why in unreadable]
    if not reads:
        return violations + [
            ("<tree>", "no configuration key is read anywhere under scripts/ or "
                       "hooks/ - a tree this rule finds nothing in has gone "
                       "blind, not clean")]
    divergent = config_divergences(script_dir, hooks_dir, (roots, names))
    rows = KNOWN_CONFIG_MIRRORS if mirrors is None else mirrors
    declared = dict((key, (tuple(readers), why)) for key, readers, why in rows)
    for key, readers, why in rows:
        if key not in divergent:
            violations.append((key, "declared as a divergence its readers are "
                                    "allowed to keep, but they agree now (or no "
                                    "longer read it) - delete the row"))
            continue
        if len(why) < _MIN_MIRROR_REASON:
            violations.append((key, "its row carries %d characters of reason; a "
                                    "row shorter than %d is a label"
                               % (len(why), _MIN_MIRROR_REASON)))
        seen = tuple(sorted(divergent[key]))
        if seen != tuple(sorted(readers)):
            violations.append((key, "its row records %s, but %s read it apart "
                                    "now - a reason written about other modules"
                               % (", ".join(sorted(readers)), ", ".join(seen))))
            continue
        unnamed = sorted(rel for rel in readers
                         if os.path.basename(rel)[:-3] not in why)
        if unnamed:
            violations.append((key, "its reason never names %s, so the row and "
                                    "the divergence it excuses are about "
                                    "different modules"
                               % (", ".join(unnamed),)))
    for key in sorted(divergent):
        if key in declared:
            continue
        violations.append((key, "read apart by %s - one configuration key, one "
                                "derivation: put the answer in one place and let "
                                "the other module call it"
                           % ("; ".join("%s %s" % (rel, _spell_normalisers(ns))
                                        for rel, ns
                                        in sorted(divergent[key].items())),)))
    return violations


# --- one dict, one set of keys --------------------------------------------------
# ONE FUNCTION HANDS BACK A DICT AND ANOTHER READS KEYS OFF IT, and nothing compared
# the two halves. `_evidence_io.row_for` read `result.get("countsBasis")` while
# nothing in this tree wrote that key, so every evidence row ever recorded carried
# `None` in the one field built to explain a three-valued count, and the panel fell
# back to a hardcoded string - a claim with no basis, in the field designed to hold
# the basis. Python says nothing about this: `.get` answers `None`, `[...]` raises
# only on the path that runs, and the consequence surfaces in a rendered page much
# later, if ever. It was found by hand.
#
# WHAT COUNTS AS A STRUCTURE THIS CODEBASE PRODUCES, because the obvious scan is
# useless. Asking "which keys are read and never written" of these two directories
# reports scores of them, and hardly any is this tree's business: environment
# variable names, Azure DevOps work-item fields, HTTP headers, JSON Schema keywords,
# argparse destinations. That is the shape of the noise rather than an accident of
# one run - most dicts a program reads were defined by somebody else, and an
# instrument that reports those is one nobody runs. So the anchor is a PRODUCER: a
# function whose every `return` hands back a dict literal all of whose keys are
# string literals. Such a function IS this repository declaring a record shape, and
# its keys are the whole of that shape.
#
# THE MIRROR IS DELIBERATELY NOT REPORTED, and that was measured rather than
# preferred. A key a producer writes that no consumer reads is dead weight worth
# knowing about, but asking it of this tree convicts most of the panel and the
# report at once: `_panel_state.build_state`'s keys are read by the browser, and
# `usage_ledger`'s by whatever consumes the JSON, so the finding is almost always
# "the consumer is in another language". A rule that arrives red on the
# architecture buys an exemption on day one, which is how an exemption table stops
# meaning anything. Re-derive it before re-opening this:
#
#   grep -rn "def .*(" plugins/audit/scripts | ...   # or read the producers below
#
# NEITHER ARE THE DECLARED KEY ALLOW-LISTS, for the same reason and by the same
# measurement. `_journal_io.DETAILS_KEYS` drops an unlisted key in silence, so a
# member nothing writes is genuinely dead and the constant looks like a free second
# anchor. It is not. Reached by NAME (`*_KEYS`, `*_FIELDS`) the scan convicts
# constants holding CSS property names and ADO's own field vocabulary - other
# people's structures again. Reached by USE (a membership test against the
# constant) it convicts nearly every value enumeration in the tree, because
# `x in NAMES` is far more often a test of a VALUE - a git subcommand, a status
# word, a numeral - than of a key. Telling those two apart needs exactly the
# dict-key provenance the producer anchor already computes, so the precise form of
# that anchor is a special case of this rule rather than a second rule beside it.
#
# HOW A VALUE IS FOLLOWED. A key set flows from a producer's return, through a
# local bound to that call, through the parameter of every function that call feeds,
# and on. A subscript assignment with a literal key WIDENS the set rather than
# ending the follow (`res["gateSource"] = source` is the tree's ordinary way of
# adding a field, and refusing to follow it lost the whole recording chain). Every
# OTHER way of binding a name - a tuple unpack, a loop target, `with ... as`, an
# `except ... as`, a comprehension target, an augmented assignment - makes the name
# UNKNOWN rather than invisible: reading a name's other bindings as the whole truth
# is how this scan invented its one false positive, on `_help._entry`, whose
# `target` arrives from `_deref` through a two-name unpack.
#
# A DICT LITERAL IS A SOURCE ONLY INSIDE THE SCOPE THAT WROTE IT. Across a call it
# is not: a caller passing `{}` or a small ad-hoc payload does not define the
# callee's contract, and admitting those convicted `_panel_write` and
# `_status_facts` by the handful the first time this was run over the tree. Within
# one scope the literal IS the structure and the reader can see all of it.
#
# WHAT A CALL MAY HAVE DONE TO A DICT IT WAS HANDED. A callee this scan can open is
# read: it makes the argument UNKNOWN only if it writes into that parameter. A
# builtin never mutates a dict handed to it, and neither does the standard library
# reached through a module attribute (`json.dumps(row)`), so those are trusted; a
# bare name that is neither - a nested `def`, something `_loader` produced - is not.
# That middle position is the one that was measured: trusting everything is
# unsound, and trusting nothing costs the recording chain and a fifth of the reads,
# because `isinstance(result, dict)` is how this tree opens a defensive function.
#
# WHERE IT STOPS, said rather than implied, because a rule whose blind spot is
# undocumented reads as coverage. At a producer reached through `_loader` (an entry
# point is hyphenated, so no call site can name it the way this scan resolves a
# call); at a value that arrives by tuple unpacking, which is how the demo
# generator's fixture rows reach `row_for`; at a dict assembled rather than
# returned as one literal, which is named in `opaque` instead of being passed over;
# and at a key that is not a string literal at the read. A parameter with no
# resolvable call site is not judged and is named. A parameter with SOME resolvable
# call site is judged against those, and the finding says how many sites the scan
# was blind to - a producer it cannot see could write the key, and the reader is
# told to check that rather than left to discover it.
_DICT_MUTATORS = frozenset(("update", "setdefault", "pop", "popitem", "clear"))

# The fixpoint is monotone (a key set only ever grows, and UNKNOWN is absorbing),
# so it settles; the bounds are here so a pathological tree cannot hang a lint.
# `dict_key_contracts()` reports a bound it actually hit rather than pretending the
# answer settled.
_KEY_SET_ROUNDS = 8
_CONTRACT_ROUNDS = 12

_UNSET = object()


def _literal_dict_keys(node):
    """The string keys of a dict literal, or `None` when they cannot be listed.

    `None` for `{**other}` and for a computed key: the keys are somewhere this
    cannot see, and a partial set read as complete is a finding invented.
    """
    keys = set()
    for key in node.keys:
        if key is None:
            return None
        if isinstance(key, ast.Constant) and isinstance(key.value, str):
            keys.add(key.value)
            continue
        return None
    return frozenset(keys)


def _scope_nodes(body):
    """Every node under `body` that belongs to THIS scope.

    A nested `def` or `lambda` is a scope of its own with its own parameters, so
    descending into one would credit its bindings to the enclosing function.
    """
    pending = list(body)
    found = []
    while pending:
        node = pending.pop()
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
            continue
        found.append(node)
        pending.extend(ast.iter_child_nodes(node))
    return found


def _nodes_of(scan, scope):
    """`_scope_nodes` memoised on `scan`, keyed by the scope node.

    `_contract_scan` seeds it with every function's nodes - the one walk the
    producer and mutation tables read too - and a module body is walked on its
    first ask. The cache rides on `scan` rather than living in module state:
    this tree keeps none, and a cache outliving one call would answer a fixture
    tree with another tree's nodes.
    """
    found = scan["nodes"].get(id(scope))
    if found is None:
        found = _scope_nodes(scope.body)
        scan["nodes"][id(scope)] = found
    return found


def _module_producers(tree, nodes=None):
    """`(producers, opaque)` for one parsed module, both keyed by function name.

    A producer's key set is the UNION over its returns: a function returning one
    shape on one path and a wider one on another writes every key on some path,
    and a reader asking for a key only one path supplies is reading a `None` the
    author put there. The union is what makes "nobody writes this" true.

    `nodes` is `{id(function): its _scope_nodes}` when the caller already
    walked them; a function missing from it is walked here.
    """
    producers = {}
    opaque = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.FunctionDef):
            continue
        own = (nodes or {}).get(id(node))
        own = _scope_nodes(node.body) if own is None else own
        returns = [n for n in own if isinstance(n, ast.Return)]
        literals = [r.value for r in returns if isinstance(r.value, ast.Dict)]
        if not literals:
            continue
        keysets = [_literal_dict_keys(one) for one in literals]
        if [one for one in keysets if one is None]:
            opaque.append((node.name, "returns a dict literal whose keys cannot "
                                      "be listed, so nothing it hands back is "
                                      "checked against its readers"))
            continue
        if [r for r in returns if not isinstance(r.value, ast.Dict)]:
            opaque.append((node.name, "returns a dict literal on some paths and "
                                      "something else on others, so its readers "
                                      "are unchecked"))
            continue
        keys = frozenset()
        for one in keysets:
            keys = keys | one
        producers[node.name] = keys
    return producers, opaque


def _imported_function_names(tree, sibling_names):
    """Local name -> `(module, function)` for every `from X import f`.

    The companion to `_sibling_module_aliases`, which reads the spelling that
    binds the MODULE. Both exist in this tree, and a call spelled through either
    is the same edge.
    """
    found = {}
    for node in ast.walk(tree):
        if not isinstance(node, ast.ImportFrom) or node.level:
            continue
        base = (node.module or "").split(".")[0]
        if base not in sibling_names:
            continue
        for alias in node.names:
            found[alias.asname or alias.name] = (base, alias.name)
    return found


def _call_destination(scan, rel, call):
    """The `(module, function)` a call names, or `None` when it cannot be read."""
    func = call.func
    module = scan["module_of"][rel]
    if isinstance(func, ast.Name):
        if (module, func.id) in scan["functions"]:
            return (module, func.id)
        borrowed = scan["imported"].get(rel, {}).get(func.id)
        if borrowed in scan["functions"]:
            return borrowed
        return None
    if isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name):
        owner = scan["aliases"].get(rel, {}).get(func.value.id)
        if owner and (owner, func.attr) in scan["functions"]:
            return (owner, func.attr)
    return None


def _mutated_parameters(node, nodes=None):
    """The parameter names a function writes INTO, rather than merely reads.

    `nodes` is the function's `_scope_nodes` when the caller already holds them.
    """
    names = set(arg.arg for arg in
                list(node.args.args) + list(node.args.kwonlyargs))
    written = set()
    for sub in (_scope_nodes(node.body) if nodes is None else nodes):
        if isinstance(sub, ast.Assign):
            for target in sub.targets:
                if (isinstance(target, ast.Subscript)
                        and isinstance(target.value, ast.Name)
                        and target.value.id in names):
                    written.add(target.value.id)
        if isinstance(sub, ast.Delete):
            for target in sub.targets:
                if (isinstance(target, ast.Subscript)
                        and isinstance(target.value, ast.Name)
                        and target.value.id in names):
                    written.add(target.value.id)
        if (isinstance(sub, ast.Call) and isinstance(sub.func, ast.Attribute)
                and sub.func.attr in _DICT_MUTATORS
                and isinstance(sub.func.value, ast.Name)
                and sub.func.value.id in names):
            written.add(sub.func.value.id)
    return frozenset(written)


def _names_a_call_may_write(scan, rel, call):
    """The argument names this call may have written into.

    See the section note: a callee that can be opened is READ; a builtin and a
    module attribute are trusted; a bare name that is neither could be anything.
    """
    destination = _call_destination(scan, rel, call)
    handed = list(call.args) + [kw.value for kw in call.keywords]
    if destination is None:
        if isinstance(call.func, ast.Name) and not hasattr(builtins, call.func.id):
            return set(arg.id for arg in handed if isinstance(arg, ast.Name))
        return set()
    written = scan["mutates"].get(destination, frozenset())
    positional = [arg.arg for arg in scan["functions"][destination].args.args]
    names = set()
    for index, arg in enumerate(call.args):
        if (isinstance(arg, ast.Name) and index < len(positional)
                and positional[index] in written):
            names.add(arg.id)
    for keyword in call.keywords:
        if (isinstance(keyword.value, ast.Name) and keyword.arg
                and keyword.arg in written):
            names.add(keyword.value.id)
    return names


def _is_self_normalisation(name, value):
    """True for `x = x or {}` and `x = x if isinstance(x, dict) else {}`.

    The house guard at the top of a defensive function. It cannot ADD a key, so
    it contributes nothing to the union and must not be read as a rebinding that
    loses what the name already carried - which is what made the scan blind to
    the very read this rule was written for.
    """
    pending = [value]
    while pending:
        node = pending.pop()
        if isinstance(node, ast.BoolOp) and isinstance(node.op, ast.Or):
            pending.extend(node.values)
            continue
        if isinstance(node, ast.IfExp):
            pending.extend([node.body, node.orelse])
            continue
        if isinstance(node, ast.Dict) and not node.keys:
            continue
        if isinstance(node, ast.Name) and node.id == name:
            continue
        return False
    return True


def _value_key_set(scan, rel, known, value, literals):
    """The key set an expression is known to carry, or `None` for UNKNOWN."""
    if isinstance(value, ast.Dict):
        return _literal_dict_keys(value) if literals else None
    if isinstance(value, ast.Call):
        destination = _call_destination(scan, rel, value)
        if destination is None:
            return None
        return scan["producers"].get(destination)
    if isinstance(value, ast.Name):
        return known.get(value.id)
    return None


def _scope_index(scan, rel, scope):
    """`_build_scope_index` memoised on `scan`, keyed by the scope node itself.

    The parameter fixpoint asks every scope for its key sets once a round, and
    `_call_sites` and the reporting pass ask again; what they ask about the
    scope's own nodes does not move between rounds, only the parameter key sets
    do. So the walk-derived half is built once per scope here and the rounds
    read it. Keyed by SCOPE, never by module: a module's functions and the
    module body are separate scopes with separate bindings, and an entry read
    for the wrong one hands a local the bindings of its namesake.
    """
    found = scan["index"].get(id(scope))
    if found is None:
        found = _build_scope_index(scan, rel, scope)
        scan["index"][id(scope)] = found
    return found


def _build_scope_index(scan, rel, scope):
    """What one scope's own nodes say, independent of the parameter fixpoint.

    `{"nodes", "assigned", "added", "unknown", "calls", "reads"}`: the scope's
    nodes; `{name: [assigned values]}`; `{name: keys written by subscript}`; the
    names whose key set nothing here can model; `[(call, destination,
    readable)]` for every call this scan can attribute; and `[(node, receiver,
    key)]` for every keyed read. Everything here reads `scan`'s fixed tables
    (functions, mutations, imports) and never `scan["params"]`, which is what
    makes it safe to build once and read every round.
    """
    nodes = _nodes_of(scan, scope)
    assigned = {}
    modelled = set()
    for node in nodes:
        if (isinstance(node, ast.Assign) and len(node.targets) == 1
                and isinstance(node.targets[0], ast.Name)):
            assigned.setdefault(node.targets[0].id, []).append(node.value)
            modelled.add(id(node.targets[0]))
    added = {}
    unknown = set()
    calls = []
    reads = []
    for node in nodes:
        read = _keyed_read(node)
        if read is not None:
            reads.append((node, read[0], read[1]))
        # EVERY OTHER BINDING FORM MAKES THE NAME UNKNOWN. A `Store` this loop did
        # not model is a value this scan cannot read, and treating it as absent
        # would read the name's other bindings as the whole truth.
        if (isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store)
                and id(node) not in modelled):
            unknown.add(node.id)
        if isinstance(node, ast.ExceptHandler) and node.name:
            unknown.add(node.name)
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if not (isinstance(target, ast.Subscript)
                        and isinstance(target.value, ast.Name)):
                    continue
                read = _keyed_read(target)
                if read is None:
                    unknown.add(target.value.id)
                else:
                    added.setdefault(target.value.id, set()).add(read[1])
        if isinstance(node, ast.Delete):
            for target in node.targets:
                if (isinstance(target, ast.Subscript)
                        and isinstance(target.value, ast.Name)):
                    unknown.add(target.value.id)
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                and node.func.attr in _DICT_MUTATORS
                and isinstance(node.func.value, ast.Name)):
            unknown.add(node.func.value.id)
        if not isinstance(node, ast.Call):
            continue
        unknown |= _names_a_call_may_write(scan, rel, node)
        destination = _call_destination(scan, rel, node)
        if destination is not None:
            readable = not ([a for a in node.args if isinstance(a, ast.Starred)]
                            or [k for k in node.keywords if k.arg is None])
            calls.append((node, destination, readable))
    return {"nodes": nodes, "assigned": assigned, "added": added,
            "unknown": frozenset(unknown), "calls": calls, "reads": reads}


def _scope_key_sets(scan, rel, scope, owner, literals):
    """`{local name: key set or None}` for one scope; `None` means UNKNOWN.

    `owner` is the enclosing function's name, or `None` at module level.
    `literals` says whether a dict literal counts as a source here - it does for
    the pass that reports, and does not for the pass whose answers cross a call.
    """
    module = scan["module_of"][rel]
    index = _scope_index(scan, rel, scope)
    assigned = index["assigned"]
    added = index["added"]
    unknown = index["unknown"]
    params = {}
    if owner is not None:
        for arg in list(scope.args.args) + list(scope.args.kwonlyargs):
            params[arg.arg] = scan["params"].get((module, owner, arg.arg))
    known = dict(params)
    subjects = sorted(set(list(assigned.keys()) + list(params.keys())))
    for _round in range(_KEY_SET_ROUNDS):
        moved = False
        for name in subjects:
            parts = []
            for value in assigned.get(name, ()):
                if _is_self_normalisation(name, value):
                    parts.append(frozenset())
                    continue
                parts.append(_value_key_set(scan, rel, known, value, literals))
            if name in params:
                parts.append(params[name])
            if not parts:
                continue
            merged = frozenset()
            for one in parts:
                if one is None:
                    merged = None
                    break
                merged = merged | one
            if merged is not None:
                merged = None if name in unknown else merged | frozenset(
                    added.get(name, ()))
            if known.get(name, _UNSET) != merged:
                known[name] = merged
                moved = True
        if not moved:
            break
    return known


def _scopes_of(scan, rel):
    """`[(owner, node)]` - the module body, then every function in it.

    Memoised on `scan` for `_nodes_of`'s reason: the fixpoint asks once a round.
    """
    found = scan["scopes"].get(rel)
    if found is None:
        found = [(None, scan["trees"][rel])]
        for node in ast.walk(scan["trees"][rel]):
            if isinstance(node, ast.FunctionDef):
                found.append((node.name, node))
        scan["scopes"][rel] = found
    return found


def _call_sites(scan, rel, scope, owner):
    """`[(destination, positional key sets, keyword key sets, readable)]`.

    `readable` is False for a call spread from `*args` / `**kwargs`, where no
    argument can be matched to a parameter by position or by name.
    """
    known = _scope_key_sets(scan, rel, scope, owner, False)
    sites = []
    for node, destination, readable in _scope_index(scan, rel, scope)["calls"]:
        positional = [_value_key_set(scan, rel, known, a, False) for a in node.args]
        by_name = dict((k.arg, _value_key_set(scan, rel, known, k.value, False))
                       for k in node.keywords if k.arg)
        sites.append((destination, positional, by_name, readable))
    return sites


def _parameter_pass(scan):
    """`(params, blind)` - one round of the parameter fixpoint.

    `blind` counts, per slot, the call sites whose argument this scan could not
    resolve. A slot fed by SOME resolvable producer is judged against those and
    carries its blind count into the finding, because a producer the scan cannot
    see is exactly the thing that would make the finding wrong.
    """
    sites = {}
    for rel in sorted(scan["trees"]):
        for owner, scope in _scopes_of(scan, rel):
            for destination, positional, by_name, readable in _call_sites(
                    scan, rel, scope, owner):
                sites.setdefault(destination, []).append(
                    (positional, by_name, readable))
    params = {}
    blind = {}
    for destination in sorted(scan["functions"]):
        node = scan["functions"][destination]
        positional_names = [arg.arg for arg in node.args.args]
        names = positional_names + [arg.arg for arg in node.args.kwonlyargs]
        called = sites.get(destination)
        if not called:
            continue
        for index, name in enumerate(names):
            slot = (destination[0], destination[1], name)
            merged = frozenset()
            resolved = 0
            unresolved = 0
            for supplied, by_name, readable in called:
                if not readable:
                    unresolved += 1
                    continue
                if name in by_name:
                    value = by_name[name]
                elif index < len(positional_names) and index < len(supplied):
                    value = supplied[index]
                else:
                    continue          # the call took this parameter's default
                if value is None:
                    unresolved += 1
                    continue
                merged = merged | value
                resolved += 1
            params[slot] = merged if resolved else None
            blind[slot] = (resolved, unresolved)
    return params, blind


def dict_key_contracts(script_dir=None, hooks_dir=None):
    """The producer/consumer key picture for `scripts/` and `hooks/`.

    `{"producers", "opaque", "unreadable", "reads", "unjudged", "findings",
      "settled"}`. `findings` is `[(subject, problem)]`; the rest is what the
    scan looked at, returned beside the verdict so a caller can see the SIZE of
    what was judged. A rule whose reach silently narrowed while its claim stayed
    the same is this repository's most feared failure, so `reads` is the number
    it must be read against and `unjudged` names what it declined to answer.

    `settled` is False when the parameter fixpoint hit its round bound, which
    would mean the key sets below are a lower bound rather than the answer.
    """
    built = _contract_scan(script_dir, hooks_dir)
    scan = built["scan"]
    module_of = scan["module_of"]
    producers = scan["producers"]
    settled = False
    blind = {}
    for _round in range(_CONTRACT_ROUNDS):
        params, blind = _parameter_pass(scan)
        if params == scan["params"]:
            settled = True
            break
        scan["params"] = params
    findings = []
    unjudged = list(built["shared"])
    unchecked = {}
    reads = 0
    for rel in sorted(scan["trees"]):
        module = module_of[rel]
        for owner, scope in _scopes_of(scan, rel):
            known = _scope_key_sets(scan, rel, scope, owner, True)
            argnames = frozenset() if owner is None else frozenset(
                arg.arg for arg in list(scope.args.args) + list(scope.args.kwonlyargs))
            for node, receiver, key in _scope_index(scan, rel, scope)["reads"]:
                if isinstance(receiver, ast.Call):
                    destination = _call_destination(scan, rel, receiver)
                    carried = producers.get(destination) if destination else None
                    where = "what %s.%s() returns" % destination if destination else ""
                elif isinstance(receiver, ast.Name):
                    carried = known.get(receiver.id)
                    where = "`%s`" % (receiver.id,)
                else:
                    continue
                if carried is None:
                    # ONE ENTRY PER PARAMETER, NOT PER READ. This is the honest
                    # edge of the rule and a reader has to be able to hold it:
                    # per read it is longer than the tree has functions, and the
                    # thing to act on is the SLOT - a contract that exists and is
                    # unchecked - not each line that touches it.
                    if isinstance(receiver, ast.Name) and receiver.id in argnames:
                        slot = (rel, owner, receiver.id)
                        if not blind.get((module, owner, receiver.id), (0, 0))[0]:
                            unchecked.setdefault(slot, set()).add(key)
                    continue
                reads += 1
                if key in carried:
                    continue
                missed = 0
                if isinstance(receiver, ast.Name) and receiver.id in argnames:
                    missed = blind.get((module, owner, receiver.id), (0, 0))[1]
                findings.append((
                    "%s:%d" % (rel, node.lineno),
                    "reads %r off %s, and nothing that reaches it writes that "
                    "key - what it does carry is %s%s"
                    % (key, where, ", ".join(sorted(carried)) or "no key at all",
                       ("; %d of its call sites supplied a value this scan could "
                        "not resolve, so a producer it cannot see may write the "
                        "key" % (missed,)) if missed else "")))
    for rel, owner, name in sorted(unchecked):
        missed = blind.get((module_of[rel], owner, name), (0, 0))[1]
        unjudged.append((
            "%s.%s(%s)" % (rel, owner, name),
            "is read for %s, and no call site supplied a value this scan could "
            "resolve (%d could not be read), so the keys it must carry are "
            "declared nowhere it can see"
            % (_output.some_of(sorted(unchecked[(rel, owner, name)]),
                               render=repr), missed)))
    return {"producers": producers, "opaque": sorted(built["opaque"]),
            "unreadable": built["unreadable"], "reads": reads,
            "unjudged": sorted(unjudged), "findings": sorted(findings),
            "settled": settled}


def _contract_scan(script_dir, hooks_dir):
    """`{"scan", "unreadable", "shared", "opaque"}` - the parsed tree
    `dict_key_contracts` judges, before any parameter round has run.

    Every function's own nodes are walked ONCE here, and the producer table, the
    mutation table and the per-scope index all read that one walk.
    """
    trees = {}
    unreadable = []
    for rel, _kind, path in _real_source_files(script_dir, hooks_dir, lints=True):
        try:
            with open(path, "r", encoding="utf-8") as fh:
                trees[rel] = ast.parse(fh.read(), filename=rel)
        except (OSError, SyntaxError, UnicodeDecodeError) as exc:
            unreadable.append((rel, "%s" % (exc,)))
    homes = {}
    for rel in trees:
        homes.setdefault(os.path.basename(rel)[:-3], []).append(rel)
    module_of = {}
    shared = []
    for name in sorted(homes):
        if len(homes[name]) > 1:
            shared.append((name, "is the basename of more than one file (%s), so "
                                 "no call spelled through it can be attributed"
                           % (", ".join(sorted(homes[name])),)))
            continue
        module_of[homes[name][0]] = name
    sibling_names = frozenset(module_of.values())
    producers = {}
    opaque = []
    functions = {}
    mutates = {}
    aliases = {}
    imported = {}
    nodes = {}
    for rel in sorted(module_of):
        module = module_of[rel]
        tree = trees[rel]
        defs = [node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef)]
        for node in defs:
            nodes[id(node)] = _scope_nodes(node.body)
        found, unlisted = _module_producers(tree, nodes)
        for name in sorted(found):
            producers[(module, name)] = found[name]
        opaque.extend(("%s.%s" % (module, name), why) for name, why in unlisted)
        for node in defs:
            functions[(module, node.name)] = node
            mutates[(module, node.name)] = _mutated_parameters(node, nodes[id(node)])
        aliases[rel] = _sibling_module_aliases(tree, sibling_names)
        imported[rel] = _imported_function_names(tree, sibling_names)
    scan = {"trees": dict((rel, trees[rel]) for rel in module_of),
            "module_of": module_of, "producers": producers,
            "functions": functions, "mutates": mutates,
            "aliases": aliases, "imported": imported, "params": {},
            "nodes": nodes, "scopes": {}, "index": {}}
    return {"scan": scan, "unreadable": unreadable, "shared": shared,
            "opaque": opaque}


def dict_key_violations(script_dir=None, hooks_dir=None):
    """`(subject, problem)` for a dict key read that no producer of it writes.

    Four shapes are reported, and the last three are what stop this becoming the
    silent no-op a scan that has narrowed always becomes:

      * a key read off a value this codebase produced, that no producer able to
        reach that read writes;
      * a file the scan could not parse, which is not a file with no dict reads
        in it;
      * a tree in which nothing was judged at all - a walk that has gone blind
        prints exactly what a clean tree prints, and this is the difference;
      * a parameter fixpoint that did not settle, which would make every key set
        above a lower bound and every finding a guess.

    `opaque` and `unjudged` are NOT violations and are deliberately not raised to
    one. They are the honest edge of the rule - a dict assembled rather than
    returned whole, a parameter no call site could be resolved for - and a gate
    that failed on them would be demanding a rewrite of every builder in the
    tree. `dict_key_contracts()` is where a reader looks at them, and
    `_deps.py --contracts` prints them.
    """
    picture = dict_key_contracts(script_dir, hooks_dir)
    violations = [(rel, "will not parse (%s), so the dicts it produces and reads "
                        "were not checked" % (why,))
                  for rel, why in picture["unreadable"]]
    if not picture["settled"]:
        violations.append(("<scan>", "the parameter key sets did not settle within "
                                     "the round bound, so every key set is a lower "
                                     "bound and no finding below is trustworthy"))
    if not picture["reads"]:
        violations.append(("<tree>", "no dict key read anywhere under scripts/ or "
                                     "hooks/ could be traced to a producer - a "
                                     "tree this rule finds nothing in has gone "
                                     "blind, not clean"))
    return violations + list(picture["findings"])


# --- known layer debt ---------------------------------------------------------
# HOW MANY ARE LEFT IS DELIBERATELY NOT WRITTEN HERE. The tuple below IS the count,
# and a figure in this comment would be a second copy of it with nothing comparing
# the two. That is not hypothetical: the module docstring said this table "stayed
# at 17" for as long as it held ONE, and this comment opened with "ONE entry" -
# both true the day they were typed, and one of them a lie by the next commit -
# the same disease every present-tense count written into prose has. Print it
# rather than reading it:
#
#   python3 -c "import sys; sys.path.insert(0, 'tools/lints'); \
# sys.path.insert(0, 'plugins/audit/scripts'); \
# import _deps; print(len(_deps.KNOWN_LAYER_DEBT))"
#
# The numbers that DO survive below are HISTORY - what was retired, by which
# extraction, in a change that has already happened - and history does not rot.
# That difference is also why no lint sits behind this rule: "seventeen" is correct
# in a sentence about the past and wrong in a sentence about now, and nothing
# reading the source text can tell those two sentences apart. What a reader gets
# instead is the command, one line up.
#
# Down from the seventeen that became visible the moment this module learned to
# read `_loader` calls. None of those seventeen was ever new: each had been in the
# tree for months, certified clean by a lint that walked only `ast.Import` while
# most of this codebase reaches its siblings at runtime.
#
# HOW THE OTHER SIXTEEN WENT, because the shape generalises. Every one of them was
# a module being used as a LIBRARY that happened to be shaped as a COMMAND, and in
# every case the answer was the same: move the logic, never the call. Five files
# came out from under five entry points -
#
#   `_manifest_rules`  <- validate-manifest.py   retired 4
#   `_status_facts`    <- audit-status.py        retired 3
#   `_config_rules`    <- validate-config.py     retired 3
#   `_locks`           <- audit-lock.py          retired 3
#   `_journal_io`      <- audit-journal.py       retired 2
#   `_demo_cast`       <- gen-demo-usage.py      retired 1
#
# - and each entry point kept its `main()`, which is the half that was genuinely a
# command. `_panel_settings` moved up a layer in the same change, because
# `_config_rules` imports `_policy` and so cannot sit at its layer or below, and a
# consumer at that layer is still not strictly downward. Moving one module was the
# whole cost.
#
# A SEVENTEENTH EDGE WENT THAT WAS NEVER IN THIS TABLE, AND THAT MATTERS MORE THAN
# THE COUNT. `_panel_state -> audit-journal` was real and deliberately invisible:
# it spelled `script_path()` on one line and `load()` on the next, because
# `_runtime_loaded_sibling_names` reads only a literal inside the call, and the
# comment there said so out loud. `rt4` still pins that blindness as a decision -
# the scan is narrow on purpose - but the edge itself is gone, not hidden: the
# journal is `_journal_io`, at the floor, now and `_panel_state` imports it like anything
# else. A count that a blind spot flatters is not a smaller debt, so the fix had
# to be the dependency becoming legal rather than the spelling staying unreadable.
#
# THE LIST MAY ONLY SHRINK. `r2` asserts EXACT equality, so a new violation fails
# the build, and retiring one also fails it until the entry is deleted on purpose.
# An allowlist that silently absorbs both directions is how debt becomes
# permanent; this one cannot, because fixing something breaks it too.
KNOWN_LAYER_DEBT = (
    # THE ONE THAT DID NOT GO, AND WHY IT IS NOT A SPELLING PROBLEM.
    # `_panel_state.render_report()` is the panel's Export button, and it calls
    # `render-report.py`'s own `main()` in-process - deliberately, so the panel
    # takes the same code path the CLI takes, with no interpreter discovery and
    # the same behaviour on Windows.
    #
    # THIS ENTRY USED TO SAY "there is no logic here to extract downward", AND
    # THAT WAS FALSE FOR HALF OF IT. The edge had TWO call sites, and they were
    # not the same kind of thing. `_panel_state.report_paths()` reached the same
    # entry point for `_report_basename` - a pure naming rule that `_report_html`
    # owns low in the graph and `render-report.py` merely aliases. That is the exact shape
    # every retired entry above had, a module used as a LIBRARY through a
    # COMMAND, and the downward home for it was already built; the panel simply
    # was not asking there. It asks `_report_html` directly now. The entry did
    # not move, because an edge is a pair and the other call site keeps it - but
    # a reason that is true of only one call site is a reason that stops the next
    # reader looking, which is how debt becomes permanent without anyone deciding
    # it should be.
    #
    # WHAT IS LEFT REALLY HAS NO DOWNWARD HOME, and the arithmetic is checkable
    # rather than asserted (`ld1` in tests/test__deps.py recomputes it from
    # LAYERS and fails if it stops holding). What `render_report` wants is not a
    # rule it could share but the WHOLE report pipeline ending in two files on
    # disk. That pipeline is a genuine chain - `_report_html` -> `_usage_viz` ->
    # `_usage_markdown` -> `_report_md` -> `_report_page` - and it bottoms out at
    # `_report_page`, ABOVE this module. A helper holding it could therefore not
    # sit anywhere `_panel_state` may import from.
    #
    # THE TWO REAL FIXES, AND WHAT EACH COSTS. Both are larger decisions than
    # this entry.
    #
    #   * MOVE `_panel_state` ABOVE THE REPORT STACK. It cannot land on the entry
    #     point layer - a peer load is not strictly downward either - so it needs
    #     a layer above that, and `_panel_write` and `panel-server` both import it
    #     and must follow. The table gains layers and `panel-server` ends up alone
    #     at the top while every other entry point stays put, which dissolves the
    #     one property this table is FOR: a layer being a group a reader can hold
    #     in their head. No edge changes behaviour; the map is renumbered
    #     throughout. That is the same trade every "inserting a layer would have
    #     renumbered every entry below" note above declines, and it declines
    #     bigger here.
    #
    #   * SPLIT A WRITER OUT OF `render-report.main()`. Real, and it does not
    #     reach this module: the extracted writer still has to call
    #     `_report_page`, so it lands in that module's layer, and `_panel_state`
    #     is still below it. It shrinks the edge from "an entry point" to "a writer" and
    #     leaves it pointing the same way, so it has to be paired with the move
    #     above to retire anything.
    #
    # AND INVERTING THE CALL IS NOT A THIRD FIX, WHICH IS WORTH SAYING BECAUSE
    # THIS FILE ALREADY HOLDS THE PRECEDENT THAT MAKES IT LOOK LIKE ONE.
    # `render-report` takes the gate verdict as an INJECTED callable instead of
    # reaching up to `audit-status`. That worked because the injected thing's
    # implementation moved DOWN - into `_status_facts` - so the supplier's own
    # edge became downward. Here the implementation cannot go below `_report_page`,
    # so injection only asks who supplies the callable, and every candidate is
    # `_panel_write` or `panel-server`, at or above the entry point layer.
    # The edge would be recorded against a different file, unchanged.
    #
    # WHAT WAS DELIBERATELY NOT DONE: swapping the in-process call for a
    # `script_path()` + subprocess. `_deps` does not count that as an edge, by
    # design and for a good reason (nothing is imported, nothing is executed
    # here) - which is exactly why reaching for it would be laundering. It would
    # also change behaviour: a second interpreter, a different failure surface,
    # and an exit code where there is now an exception. A fix that makes an edge
    # invisible rather than absent is a regression wearing a green suite.
    #
    # NOR IS "TEACH THE LINT THAT A RUNTIME LOAD IS NOT A STATIC EDGE" A FIX,
    # which has to be said because it is the one that looks free. `load_script`
    # creates the module and runs it IN THIS PROCESS; the only reason it is not
    # an `import` statement is that every entry point in this tree is hyphenated
    # and no `import` can spell one. Narrowing the scan to `ast.Import` is the
    # exact state the module docstring records - a clean report over a tree
    # carrying twenty-one upward runtime edges - and `rt6`/`bw4` keep that
    # version red on purpose. The edge is real; the spelling is what is unusual.
    ("panel/_panel_state.py",
     "runtime-loads render-report (layer 9) from layer 7 - not strictly downward"),
)


# --- cli ----------------------------------------------------------------------
if __name__ == "__main__":
    from _output import safe_stdio  # same dir; sys.path[0] when run as a command
    safe_stdio()
    if "--render" in sys.argv[1:]:
        sys.stdout.write(render())
        raise SystemExit(0)
    if "--render-index" in sys.argv[1:]:
        sys.stdout.write(render_index())
        raise SystemExit(0)
    if "--contracts" in sys.argv[1:]:
        # THE EDGE OF THE DICT-KEY RULE, PRINTED. `dict_key_violations()` is the
        # verdict and says nothing about what it declined to answer; this is the
        # other half, and it exists because a scan that quietly narrowed while
        # keeping its claim is what this repository fears most. Exit 0 either
        # way: it is a report, not a gate.
        _picture = dict_key_contracts()
        _lines = ["dict key contracts under scripts/ + hooks/",
                  "  producers        %d" % (len(_picture["producers"]),),
                  "  key reads judged %d" % (_picture["reads"],),
                  "  fixpoint settled %s" % (_picture["settled"],),
                  "  findings         %d" % (len(_picture["findings"]),),
                  "  opaque producers %d" % (len(_picture["opaque"]),),
                  "  unchecked slots  %d" % (len(_picture["unjudged"]),),
                  "  unreadable files %d" % (len(_picture["unreadable"]),), ""]
        for _group in ("findings", "unreadable", "opaque", "unjudged"):
            _lines.append("--- %s ---" % (_group,))
            _lines.extend("  %s: %s" % row for row in _picture[_group])
            _lines.append("")
        _output.write_lf_lines(_lines)
        raise SystemExit(0)
    if "--register-citations" in sys.argv[1:]:
        _code, _lines = register_citation_command(
            [a for a in sys.argv[1:] if a != "--register-citations"])
        _output.write_lf_lines(_lines)
        raise SystemExit(_code)
    if "--prose-numbers" in sys.argv[1:]:
        _code, _lines = prose_number_command(
            [a for a in sys.argv[1:] if a != "--prose-numbers"])
        _output.write_lf_lines(_lines)
        raise SystemExit(_code)
    sys.stderr.write("usage: _deps.py --render | --render-index | --contracts | "
                     "--register-citations [--root DIR] [PATH ...] | "
                     "--prose-numbers [--root DIR] [PATH ...]\n")
    raise SystemExit(2)
