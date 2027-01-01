#!/usr/bin/env python3
"""
Shared config loader for the audit plugin's hooks.

Every hook reads an OPTIONAL per-repo config file from the *consuming* repo at
`${CLAUDE_PROJECT_DIR}/.claude/audit.config.json`. When the file is absent or
malformed, safe generic defaults apply — so the plugin works out-of-the-box and
each project scales it up by dropping in that one file (the first tier of the plugin's
extensibility model; see the plugin README "Extending" section).

Design contract (matches the hooks): NOTHING here ever raises. On any error we
return defaults. Hooks must never break legitimate work because of config.

A PRESENT-but-malformed config is different from an ABSENT one: silently falling
back to defaults would deactivate the project's custom secret patterns / custom
rules / thresholds with zero signal. `load()` therefore adds a `_configError`
marker (string) to the returned defaults in that case, and detect-plan-skip.py
surfaces it once per session. Keys starting with `_` are internal — never read
them as configuration.

Config keys (all optional; defaults in DEFAULTS below):
  manifestPath            str   — path to the audit manifest, repo-relative
  gitRoot                 str   — path (relative to the project dir) of the git
                                  repo root, where guard-bash-writes runs git.
                                  Default '.' (project dir IS the git root).
                                  Keep in sync with the manifest's meta.gitRoot.
  exemptGlobs             [str] — globs exempt from plan-first enforcement
  enforce                 bool  — LEGACY: force the plan gate to DENY regardless of
                                  evidence (same as planGate: "deny"; planGate wins
                                  when both are set). Default false, which grades
                                  the gate: observe with no manifest, warn with a
                                  manifest holding no phase, deny past the free
                                  file once the plan holds phases (running or
                                  not; PLAN_GATE_LADDER). What is graded is the
                                  PLAN-COVERAGE class, wherever it is enforced —
                                  require-plan's Edit/Write path, BOTH Bash-write
                                  branches of guard-secrets-read (the shell forms
                                  and the interpreter ones) and the PostToolUse
                                  report in guard-bash-writes all resolve their
                                  tier through plan_gate_mode below, and the
                                  first two read one free-file slot
                                  (trivial_slot), so one file gets one verdict
                                  whichever way it is written — except a shell
                                  write whose size its command does not state,
                                  which takes the slot unmeasured and is sized
                                  by guard-bash-writes once it lands; see that
                                  function's own docstring.
                                  The secret guards are never graded and
                                  deny at every tier, because reading .env is
                                  wrong whether or not a plan exists.
  planGate                str   — pin the plan gate to one tier by hand:
                                  "observe" | "warn" | "ask" | "deny". Absent (the
                                  default) keeps the graded ladder above. "ask"
                                  surfaces each out-of-plan edit for the human's
                                  approval. Beats enforce; a typo fails open to
                                  the ladder (the validator flags it). Reaches
                                  every plan-coverage surface, not just the Edit
                                  path — see `enforce` above for the list.
  trivialLineThreshold    int   — max added lines for the 1st free code file/session
  stateDir                str   — where per-session state files live
  logsDir                 str   — where the bypass log lives
  bypassKeyword           str   — the single-use plan-first opt-out keyword
  secretPatterns.extra    [str] — additional regexes treated as secret file paths
  guardEdits.tokenVars    [str] — identifier names treated as auth tokens (logging ban)
  guardEdits.customRules  [obj] — project-specific banned-pattern rules, each:
        { "pathPrefix": "libs/x/", "bannedPattern": "<regex>", "message": "<why>" }
        `pathPrefix` is matched as a SUBSTRING of the path the edit tool reported
        (usually absolute), not as a prefix — see guard-edits.py, which owns the
        rule and pins it in its selftest.
  bashWriteCheck.enabled  bool  — PostToolUse git-status diff check for shell
        writes into source files (guard-bash-writes.py); default true. TWO KEYS
        DECIDE WHETHER ITS PLAN-COVERAGE CLASS SPEAKS, and this is the master off
        switch rather than the only one: with it true, that class still resolves a
        tier through plan_gate_mode, so `planGate: "observe"` — or simply a repo
        with no manifest — silences it. The lock and journal classes bind
        their claim to evidence of their own and report at every tier.
  tddReminder             obj   — non-blocking TDD nudge (remind-tdd.py):
        enabled (bool), sourceGlobs [str], testGlobs [str], throttleMinutes (int),
        inProgressPolicy ("skip-gate-only" | "skip-all" | "warn-always")
  usage                   obj   — token metering (meter-usage.py, /audit:usage):
        enabled (bool), ledgerDir (str), authorMode ("email"|"name"|"hash"|"none"),
        shareInJournal (bool: false leaves the author, costUsd and modelTokens off
        NEW session.ran rows; committed rows are not rewritten), showCost (bool), backfillOnFirstRun (bool), maxScanBytes (int),
        currency (str), pricingAsOf (str), pricing (obj: model -> USD per MTok),
        bands (obj: highUSD / outlierUSD, both null = calibrate from the project)
  journal                 obj   — the tamper-evident audit trail (audit-journal.py,
        journal-writes.py): enabled (bool, unset by default: the verbs' own rows
        are written unless false, the per-call rows only when true), dir (str or
        null = beside the manifest)
  priority                obj   — phase prioritisation (_priority.py, set-priority.py):
        maxTier (int) — the highest tier the panel offers. Advisory; nothing is
        clamped to it, and no hook reads it.
  policy                  obj   — which skills, subagents and MCP tools may be used
        here (guard-capabilities.py): enabled (bool), onViolation
        ("deny"|"ask"|"warn"), and one block per kind (skills/agents/mcp) of
        {default: "allow"|"deny", allow: [pattern], deny: [pattern],
        areas: {tag: {allow, deny}}}. The shape, the defaults and the resolution
        all live in _policy.py — see DEFAULTS below for why they are not
        restated here.
  executor.runsGate       str   — how much of a task's gate the EXECUTOR runs
        ITSELF before handing back to the orchestrator, which always runs the
        gate again with `--record` — only that recorded run is evidence, so
        the executor's own pass is a convenience it can afford to skip or
        narrow. One of RUNS_GATE_MODES: "never" (skip it — the executor
        develops against nothing of its own and trusts the recorded run
        entirely), "own-tests" (run only the test(s) `task.tests.add` names —
        the default), or "full" (every command in `task.tests.gate`, same as
        if this key did not exist). No hook reads this; `executor_gate_policy`
        below is read by the orchestrator at spawn time, the same moment it
        resolves which skills to hand the subagent. An unrecognised value is
        REFUSED (the function returns None) rather than folded into "own-tests"
        — a typo here would otherwise make the cheap default look like a
        deliberate choice.
  executor.driveWithoutModel bool — whether the UserPromptSubmit hook may run
        the drive for a typed run verb (default true, on every config).
  executor.autonomy      bool  — whether the step driver takes the default
        answer of a decision that needs no judgement itself and goes on,
        journaling the answer (default true; `_autonomy` says which decisions
        those are). False prints every decision for a caller to answer.
  executor.maxHours      number — what the key would bound: how many hours a single
        spawned executor could be CONTINUED onto further tasks (never
        re-spawned) before the orchestrator handed it back instead. Status:
        validated and shown in the panel, read by no run - no hook reads it,
        and the drive hands a session one task and never a second
        (`reference/execute-task.md`'s continuation rule), so
        `executor_context_bound_hours` below has no caller that acts on it.
        Default 3 - the point measured here where a continued agent's per-turn
        cost roughly triples, almost entirely in material it had already read
        once, because every later turn still carries everything earlier and the
        cache is rewritten as it lapses. A value that is not a positive number
        is REFUSED (the function returns None), the same shape
        `executor_gate_policy` uses for its own key and for the same reason -
        zero, negative or garbled is a mistake nobody meant, and folding it
        into the default would make the mistake look like a decision.
  executor.waveWidth     int|"auto" — how many ready tasks with disjoint
        declared files the phase driver runs at once, each in a worktree of its
        own. 1 (the default) is one task at a time in the phase tree; "auto" is
        the core count less two, at least 1. Anything else is REFUSED by the
        driver rather than read as 1. No hook reads it.
  executor.worktreeSetup str   — a command run in each new task worktree;
        unset means none. No hook reads it.
  executor.worktreeRoot  str   — where task worktrees are created; unset means
        the directory above the git root. No hook reads it.
  review.perTask          str   — where a task's three review answers are
        given. One of REVIEW_PER_TASK_MODES: "phase" (the default — `done`
        records the intent as `deferred` and the phase review answers each task
        at sign-off, which refuses while one lacks its answers), "always" (a
        reviewer per task before its close), or "signals" (a reviewer per task
        where its return disagrees with the recorded gate). Under every value the
        step driver gives a task whose red-first proof did not come back
        `proved` a reviewer of its own before it closes, when its risk
        `review.taskReviewRisk` lists; under "phase" that review does not
        answer for the phase review.
        Recorded on the phase at its first start and on each task at its own,
        so the live value is read only while a phase records none. No hook
        reads this; `_config_rules.review_per_task_mode` does, and refuses a
        value outside the vocabulary rather than reading the default.
  review.maxRounds        int   — how many phase reviews a sign-off dispatches
        before the step driver stops and asks once: carry every open finding,
        one more round, or sign off accepting them open. 2 by default; a
        positive integer, and 0 is refused by name rather than read as 2.
        Counted from the filed phase returns, so a lost driver state re-derives
        it. No hook reads this; `_config_rules.review_max_rounds` does.
  review.carryLowsTo     str   — the task or bug id the step driver carries a
        triage's open low findings to by itself when nothing above low is open
        (null by default: the triage asks). No hook reads this;
        `carry_lows_to` below does.
  review.taskReviewRisk  list  — the task risks ("low", "med", "high", as
        `audit-task.py add --risk` records them) whose tasks get a per-task
        reviewer before they close: ["med", "high"] by default, so a low-risk
        task closes without one and the drive notes why on its start. A task
        with no risk recorded is reviewed. ["low", "med", "high"] reviews
        every task, as before the key existed. No hook reads this;
        `_config_rules.review_task_risk_setting` does, and refuses anything
        but a list of those words rather than reading the default.

This module also hosts the path/manifest helpers the hooks share (rel_path,
within_root, matches_exempt, strip_line_suffix, in_progress_*).

Hooks never statically `import` anything from scripts/, this module included: they
run on every tool call, launched by a process that may not have scripts/ on its
sys.path, so scripts/-owned features (policy, journal, manifest assembly) are
loaded by path via `_load_scripts_module` and treated as optional, not required.

That sentence is machine-checked — `_deps.py` fails the build on any static
hooks->scripts import, with no allow-list. It had one, for one import: this
module's own manifest read, which the checker's first run found and which
was the only thing standing between the rule and being true.

This module carries no `--selftest` of its own any more; its cases live in
`tests/test__config.py`. A test of a hook may import from `scripts/`
even though the hook itself may not — the isolation rule is about what a hook costs
at import time under a launcher, and a test has no launcher above it; see
`tests/_harness.py`. That is also why this file is the one entry point
in the tree with no `safe_stdio()` call: it would have to come from `scripts/`.
"""
import copy
import fnmatch
import json
import os
import re
import sys
import time
from pathlib import Path

CONFIG_REL = ".claude/audit.config.json"

# The page DEFAULTS["usage"]["pricing"] was read from on its `pricingAsOf`. A
# module constant rather than a config key: it names where the SHIPPED rates came
# from, and a project that overrides them has its own source to answer to.
PRICING_SOURCE_URL = "https://platform.claude.com/docs/en/about-claude/pricing"

# A shipped row's OWN as-of date where it differs from the table's
# `pricingAsOf`: a row added after the table was last re-read from the page is
# dated by the day it was transcribed, because the table's date is checked in
# as an excerpt (tests/fixtures/pricing-page-<date>.md) that holds no such row.
# Keyed by the exact model id of a row in DEFAULTS["usage"]["pricing"]; a row
# named nowhere here is as old as the table. `_usage_core.rate_as_of()` is the
# one reader, so every surface that prints a rate's date asks it rather than
# printing `pricingAsOf` for a row it does not cover.
PRICING_ROW_AS_OF = {
    "claude-opus-5-6": "2026-12-23",
    "claude-sonnet-5-6": "2026-12-23",
}

# A model's entry is either a flat rate row (legacy shape: in effect always) or a
# list of `{"effectiveFrom": "YYYY-MM-DD", "rates": {...}}` rows, picked by the
# usage date - `scripts/usage/_usage_core.rates_for()` reads both shapes, and
# `_config_rules._check_pricing` validates both. The shipped table below is flat
# rows only; dated rows are for a project whose own negotiated rate changed on a
# known date.

# --- defaults -----------------------------------------------------------------
DEFAULTS = {
    "manifestPath": "docs/audit/audit-plan.json",
    "gitRoot": ".",
    # The test-file exemption exists so red-first TDD stays frictionless: the first
    # act of a red-first fix is writing a test that FAILS, and a gate that blocks
    # that blocks the discipline this plugin ships.
    #
    # It only ever recognised the JavaScript spelling. `*.test.js` and `*.spec.ts`
    # were exempt while `test_cart.py` — Python's dominant convention, and what both
    # unittest and pytest discover by default — was denied, as was `cart_test.go`,
    # which is not a convention in Go but a REQUIREMENT of the toolchain. A Python
    # or Go consumer got the opposite of the intended behaviour, and this repo never
    # saw it because it dogfoods on its own manifest where every test lives inside a
    # task's `files`. Found by running the pipeline end to end in a sandbox project.
    #
    # The suffix pair covers Go, Python, Ruby and Elixir at once; the prefix form is
    # Python's alone. This widens an already-documented bypass class (SECURITY.md,
    # "Test-file exemption") rather than opening a new one — the same compensations
    # apply: remind-tdd stays visible and the phase review gate still reads the diff.
    "exemptGlobs": [
        "docs/audit/**",
        "**/*.md",
        ".claude/**",
        "**/*.spec.*",
        "**/*.test.*",
        "**/*_test.*",
        "**/*_spec.*",
        "**/test_*.*",
    ],
    # false grades the plan gate by evidence; true restores always-on deny.
    # LEGACY: `planGate: "deny"` says the same thing, and planGate wins when
    # both are set.
    "enforce": False,
    # Pin the plan gate to one tier by hand: "observe" | "warn" | "ask" | "deny".
    # None (the default) keeps the graded ladder plan_gate_mode documents. A
    # typo fails OPEN to the ladder -- never to deny.
    "planGate": None,
    "trivialLineThreshold": 80,
    "stateDir": ".claude/state",
    "logsDir": ".claude/logs",
    "bypassKeyword": "#no-plan",
    "secretPatterns": {"extra": []},
    "guardEdits": {
        "tokenVars": ["accessToken", "refreshToken", "idToken"],
        "customRules": [],
    },
    "bashWriteCheck": {"enabled": True},
    "tddReminder": {
        "enabled": True,
        "sourceGlobs": [
            "**/*.ts", "**/*.tsx", "**/*.js", "**/*.jsx", "**/*.py", "**/*.go",
            "**/*.rb", "**/*.java", "**/*.cs", "**/*.kt", "**/*.swift", "**/*.rs",
            "**/*.ipynb",
        ],
        "testGlobs": [
            "**/*.test.*", "**/*.spec.*", "**/test_*.py", "**/*_test.*",
            "**/__tests__/**", "**/tests/**",
        ],
        "throttleMinutes": 10,
        "inProgressPolicy": "skip-gate-only",
    },
    # Token metering. `pricing` is USD per MILLION tokens and lives in config on
    # purpose: model rates change, and a stale rate should be a one-line fix in the
    # consuming repo rather than a plugin release. Every rate is copied from the
    # page PRICING_SOURCE_URL names, as of `pricingAsOf`, never derived: the cache
    # read multiplier is not uniform across models. `_usage_core.py`'s
    # DEFAULT_PRICING, PRICING_AS_OF and PRICING_SOURCE_URL are DERIVED from this
    # table, loaded by path when that module is imported, rather than hand-copied
    # (hooks/ may import nothing from scripts/, so this file stays the one
    # literal); the `pp` and `pv` cases in `tests/test__usage_core.py` hold that
    # derivation to account, and the `dp` case runs `_usage_core`'s own loader
    # over an edited copy of this file to show an edit here alone moves them.
    "usage": {
        "enabled": True,
        "ledgerDir": ".claude/usage",
        "authorMode": "email",
        # Whether a committed `session.ran` journal row carries the author, the
        # cost and the per-model tokens. On because those rows already carry
        # `costUsd` and the journal-writes rows already carry the resolved
        # author, and because per-person views reach a fresh clone only through
        # committed rows. Off affects NEW rows only: committed ones are covered
        # by the journal's hash chain and are not rewritten.
        "shareInJournal": True,
        "showCost": True,
        "backfillOnFirstRun": True,
        "maxScanBytes": 33554432,
        "currency": "USD",
        "pricingAsOf": "2026-10-10",
        # Cost bands. Empty by default on purpose: with no thresholds set the
        # analytics calibrate from the project's own completed tasks (median/p90),
        # which means something on day one and needs no guess. Set both to pin
        # absolute dollar thresholds instead — `highUSD` must be <= `outlierUSD`,
        # and a malformed pair falls back to the relative basis rather than
        # classifying anything wrongly. NOT named "risk": tasks already carry a
        # `risk` field meaning risk of the change.
        "bands": {"highUSD": None, "outlierUSD": None},
        # No `_default` row: an unrecognized model is UNPRICED rather than priced
        # at a guess - `rates_for()` answers None for it and every surface that
        # prints a cost says "unpriced", never a fabricated figure. A project may
        # still declare its own `usage.pricing._default`, and it is honoured the
        # same way a named row is - see `_usage_core.rates_for`. A model id is
        # priced only by a row naming it exactly (after the CLI's date and
        # `[1m]` suffixes are stripped), never by its family's row, so a new
        # point release needs its own row here - `_usage_core._resolve_entry`
        # states the rule.
        #
        # An entry is a flat rate row (in effect always) or a list of
        # `{"effectiveFrom", "rates"}` rows for a rate that changed on a known
        # date - `_usage_core.rates_for(model, table, at)` picks the row in
        # effect on `at`. Every row below is flat: the shipped table has never
        # had a model whose OWN rate changed under one id.
        "pricing": {
            "claude-fable-5":    {"in": 10.0, "out": 50.0, "cacheW5m": 12.50, "cacheW1h": 20.0, "cacheR": 1.0},
            "claude-fable-5-1":  {"in": 10.0, "out": 50.0, "cacheW5m": 12.50, "cacheW1h": 20.0, "cacheR": 0.25},
            "claude-mythos-5":   {"in": 10.0, "out": 50.0, "cacheW5m": 12.50, "cacheW1h": 20.0, "cacheR": 1.0},
            "claude-mythos-5-1": {"in": 10.0, "out": 50.0, "cacheW5m": 12.50, "cacheW1h": 20.0, "cacheR": 0.25},
            "claude-opus-5":     {"in":  5.0, "out": 25.0, "cacheW5m":  6.25, "cacheW1h": 10.0, "cacheR": 0.5},
            "claude-opus-5-5":   {"in":  4.0, "out": 20.0, "cacheW5m":  5.00, "cacheW1h":  8.0, "cacheR": 0.2},
            # The two 5.6 rows were transcribed from the page on a later day than
            # the table's date: PRICING_ROW_AS_OF carries it.
            "claude-opus-5-6":   {"in":  4.0, "out": 20.0, "cacheW5m":  5.00, "cacheW1h":  8.0, "cacheR": 0.2},
            "claude-opus-4-8":   {"in":  5.0, "out": 25.0, "cacheW5m":  6.25, "cacheW1h": 10.0, "cacheR": 0.5},
            "claude-opus-4-7":   {"in":  5.0, "out": 25.0, "cacheW5m":  6.25, "cacheW1h": 10.0, "cacheR": 0.5},
            "claude-opus-4-6":   {"in":  5.0, "out": 25.0, "cacheW5m":  6.25, "cacheW1h": 10.0, "cacheR": 0.5},
            "claude-opus-4-5":   {"in":  5.0, "out": 25.0, "cacheW5m":  6.25, "cacheW1h": 10.0, "cacheR": 0.5},
            "claude-sonnet-5":   {"in":  2.0, "out": 10.0, "cacheW5m":  2.50, "cacheW1h":  4.0, "cacheR": 0.2},
            "claude-sonnet-5-5": {"in":  2.0, "out": 10.0, "cacheW5m":  2.50, "cacheW1h":  4.0, "cacheR": 0.1},
            "claude-sonnet-5-6": {"in":  2.0, "out": 10.0, "cacheW5m":  2.50, "cacheW1h":  4.0, "cacheR": 0.1},
            "claude-sonnet-4-6": {"in":  3.0, "out": 15.0, "cacheW5m":  3.75, "cacheW1h":  6.0, "cacheR": 0.3},
            "claude-sonnet-4-5": {"in":  3.0, "out": 15.0, "cacheW5m":  3.75, "cacheW1h":  6.0, "cacheR": 0.3},
            "claude-haiku-5-5":  {"in":  0.10, "out": 0.50, "cacheW5m": 0.125, "cacheW1h": 0.20, "cacheR": 0.01},
            "claude-haiku-4-5":  {"in":  1.0, "out":  5.0, "cacheW5m":  1.25, "cacheW1h":  2.0, "cacheR": 0.1},
        },
    },
    # The audit trail. `dir` is null on purpose rather than a literal path: the
    # journal belongs beside the manifest, so it travels with a repo that moved its
    # plan and is committed by the same commit that carries the change it records.
    # audit-journal.py owns the resolution; journal_dir() below is the one
    # copy of it the hooks read, and its selftest pins the two together.
    # `strictManifestState` ("off" | "ask", default off) is guard-edits' opt-in
    # confirmation prompt on manifest STATE edits (status/completedAt/commit/
    # attempts) -- never "deny": the orchestrator writes through the same tools.
    #
    # `enabled` is None - UNSET - and not a bool, because the key answers two
    # questions and the unset value answers them differently. The rows the
    # plugin's own verbs write (a task started, a bug filed, the row a task
    # commit's `Audit-Row` names) are written unless the key says false:
    # `journal_enabled` below. The rows and pre-image files journal-writes.py
    # makes on every Edit and Bash call are made only when it says true:
    # `journal_records_calls`. A bool here would be merged into every loaded
    # config, and an unset key could then no longer be told from either answer.
    "journal": {"enabled": None, "dir": None, "strictManifestState": "off"},
    # Where the test-evidence record lives -- an append-only NDJSON row per gate
    # run, one file per writer per month, COMMITTED beside the manifest like the
    # journal rather than kept as local scratch like the usage ledger: it is
    # evidence somebody hands to a client, so it has to survive a clone.
    #
    # NO `enabled` BESIDE IT, unlike the journal, and that is a decision rather
    # than an omission: recording is already opt-in at the call site
    # (`run-test-gate.py --record`), so a second off switch would be two keys
    # expressing one thing -- which COMPATIBILITY.md then owes a written
    # precedence rule for. One key, one purpose, and `_evidence_io.evidence_dir`
    # is what reads it.
    "evidence": {"dir": None},
    # th: the panel's and the report's LOOK. `theme` is a preset name or
    # a path to a theme file; absent means "search" -- .claude/audit.theme.json
    # in the project, then ~/.claude/audit.theme.json, then the built-in. No
    # hook reads this; it lives here because DEFAULTS is the one place the whole
    # config's shape is stated, and a key the validator knows but this file does
    # not is how the two drifted before.
    "ui": {"theme": None},
    # Phase prioritisation (scripts/manifest/_priority.py). ADVISORY, AND NOTHING
    # IS CLAMPED: `maxTier` is the highest tier the panel's control offers and the
    # CLI suggests, not a ceiling anything enforces. A phase pinned above it keeps
    # the tier it was given and sorts after every tier at or under the maximum by
    # ordinary arithmetic. Clamping would make the file say one thing and the run
    # do another. No hook reads this either -- it is here for `ui`'s reason: this
    # dict is the one place the whole config's shape is stated, and a key the
    # validator knows and this file does not is how the two drifted before.
    "priority": {"maxTier": 9},
    # Whether a capability that would NOT survive a clone may be used here:
    # "strict" (shipped) | "warn" | "off". A skill in somebody's home directory
    # never travels, and a plugin travels only if the COMMITTED settings declare
    # it in both `extraKnownMarketplaces` and `enabledPlugins`;
    # `_panel_discovery` grades every discovered capability and this key decides
    # whether the panel refuses to write one, merely reports it, or says nothing.
    #
    # Shipped strict, which is a BEHAVIOUR CHANGE for a repository that sets
    # nothing -- see COMPATIBILITY.md, where it is recorded as one. No hook reads
    # this; it is here for `ui`'s and `priority`'s reason: this dict is the one
    # place the whole config's shape is stated, and a key the validator knows and
    # this file does not is how the two drifted before.
    "portability": "strict",
    # Documents a section heading's readers live in, and the changelog fragment
    # pattern a fix task declares. No hook reads either: `audit-task.py` reads
    # `readerDocs` for the owed-document check and `fixChangelogFragment` when
    # it scopes a fix task. Empty and None change nothing.
    "readerDocs": [],
    "fixChangelogFragment": None,
    # How much of a task's gate the EXECUTOR runs itself before the orchestrator
    # runs the same gate again with `--record` — the only run that becomes
    # evidence. "own-tests" is the cheap default: an executor that ran the full
    # gate on every task was paying for two full-suite runs where one recorded
    # run already stands as proof. See RUNS_GATE_MODES and executor_gate_policy
    # below, and the "executor.runsGate" entry above for the vocabulary.
    #
    # "maxHours" bounds continuing the SAME agent across tasks, never a single
    # task's own runtime — see executor_context_bound_hours below and the
    # "executor.maxHours" entry above for why 3.
    #
    # "waveWidth" 1 is one task at a time in the phase tree, the drive every
    # config ran before the key existed; "worktreeSetup" and "worktreeRoot" ship
    # unset (no setup command; the directory above the git root), so an absent
    # key changes nothing. "taskGateAlways" empty is no suite kept out of a task
    # gate's deferral; run-test-gate's `task_gate_always_setting` reads it.
    # "taskGateRequired" empty is no suite added to every task gate;
    # `task_gate_required_setting` reads it.
    # `commitSeconds` is deliberately absent: its default is the one constant
    # `_scoped_commit.COMMIT_SECONDS`, and `_config_rules.commit_seconds_setting`
    # answers None for an unset key so a caller resolves it to that constant.
    # `taskGateBlockShare` is absent for the same reason: its default is the one
    # constant `_config_rules.TASK_GATE_BLOCK_SHARE_DEFAULT`, which
    # `task_gate_block_share_setting` answers for an unset key.
    "executor": {"runsGate": "own-tests", "maxHours": 3, "waveWidth": 1,
                 "driveWithoutModel": True, "autonomy": True,
                 "taskGateAlways": [], "taskGateRequired": []},
    # Only the one key a form box needs a shipped answer for: `pushCarry` is false
    # when unset (`_config_rules.carry_push_setting`). `cadence` and `workflow` are
    # deliberately NOT here - an absent `cadence` means landing only, and
    # `ci_cadence_setting` reads the key by `"cadence" in block`, so a shipped value
    # would turn every project into one that asked for a cadence. No hook reads this
    # block; it is here so the Settings form can draw the box from the payload.
    "ci": {"pushCarry": False},
    # Where a task's three review answers - the intent binding, the red-first
    # grade, the inherited-test question - are given: "phase" (shipped) carries
    # them to the phase review at sign-off, "always" spawns a reviewer per task,
    # "signals" spawns one where a computed signal fires. "phase" does not mean a
    # task goes without a review of its own: the step driver's `reviewer_due`
    # decides which tasks get one. Shipped "phase",
    # which is a BEHAVIOUR CHANGE for a repository that sets nothing - see
    # COMPATIBILITY.md, where it is recorded as one. No hook reads this; it is
    # here for `ui`'s reason, and `_config_rules.review_per_task_mode` reads it.
    # "maxRounds" is how many phase reviews sign-off runs before it asks once
    # whether to carry what is still open; `_config_rules.review_max_rounds`.
    # "carryLowsTo" null leaves a triage of low findings to a human.
    # "taskReviewRisk" names the task risks a per-task reviewer reads; the
    # step driver's `reviewer_due` skips every other one.
    "review": {"perTask": "phase", "maxRounds": 2, "carryLowsTo": None,
               "taskReviewRisk": ["med", "high"]},
}


# --- config load --------------------------------------------------------------
def find_script(filename):
    """Full path of `filename` ANYWHERE under `../scripts`, recursively, or None.

    BY BASENAME, because the folders under `scripts/` are labels and not
    namespaces: `_output.install_path()` puts every one of them on `sys.path` and
    `_loader.load_script()` resolves the same way. A flat
    `join(scripts_dir, filename)` is right only while the tree is flat, and when it
    stops being right it fails SILENTLY — see `_load_scripts_module` below for what
    that costs.

    THE THIRD COPY OF "WHERE IS scripts/", AND IT IS IRREDUCIBLE. `hooks/` may not
    import `scripts/` at all (`_deps` r5/r6, and there is no allow-list any more),
    so this cannot read `_output.SCRIPTS_DIR` and has to walk from its own
    `__file__`. It is held true by READING rather than by merging: a case in
    `tests/test__config.py` loads this file by path and asserts this resolver and
    `_output.script_files()` agree on every basename — the same shape as the
    pricing-table pair in `tests/test__usage_core.py`.

    Deterministic: `os.walk` yields the root before its subdirectories and the
    subdirectory names are sorted, so the flat file wins and a tie below it always
    resolves the same way. `_deps.layer_violations()` forbids the tie existing at
    all.
    """
    root = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts")
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames.sort()
        if "__pycache__" in dirnames:
            dirnames.remove("__pycache__")
        if filename in filenames:
            return os.path.join(dirpath, filename)
    return None


def _load_scripts_module(name, filename):
    """Load a sibling module out of ../scripts by path. None when it cannot be
    loaded — every caller reads that as "the feature this module owns is not
    installed" rather than raising into a hook.

    THAT FAIL-OPEN IS WHY `find_script` HAS TO BE RIGHT. A wrong path here does not
    raise: it returns None, and the capability policy, the journal, the ledger and
    the sharded-manifest read all switch themselves off with every gate still
    green. There is no louder symptom to notice later, which is why the resolver
    above is tested directly rather than through the features that depend on it.
    """
    try:
        import importlib.util
        path = find_script(filename)
        if path is None:
            return None
        spec = importlib.util.spec_from_file_location(name, path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod
    except Exception:
        return None


def slashed(value):
    """A path as the guards MATCH it: "/" separators, on every platform.

    The secret and write rules are regexes over path text, so a Windows payload is
    respelled before any of them is asked. The respelling is published because the
    refusal message quotes the matched spelling - a case that retypes the payload's
    own separators asserts the wrong string on one of the two platforms, which is a
    case that can only be red where nobody is looking.
    """
    return str(value).replace("\\", "/")


def repo_root(data):
    """Locate the CONSUMING repo root: CLAUDE_PROJECT_DIR, else stdin cwd, else getcwd."""
    root = os.environ.get("CLAUDE_PROJECT_DIR")
    if not root:
        root = (data or {}).get("cwd") or ""
    if not root:
        root = os.getcwd()
    return Path(root)


# --- which agent of this session made the call ---------------------------------
# THE ORCHESTRATOR IS A NAME HERE, NOT AN ABSENCE. A payload carries `agent_id`
# only when a subagent made the call - probed, not assumed (Claude Code 2.1.250,
# 2026-08-28: a PostToolUse hook dumping stdin under `claude -p`, one main-agent
# Bash call and two parallel Task agents; the subagents' payloads carried
# `agent_id` and `agent_type` at the top level and the main agent's carried
# neither, while `session_id` and `transcript_path` were IDENTICAL across all of
# them). So "no agent_id" means the orchestrator or a runner-started session
# (`session_agent` words that one) and nothing else - and writing
# that down as a word is what separates "the orchestrator did it" from "nobody
# recorded it". An empty field says both at once and a reader cannot tell which,
# which is why no caller here is handed one.
#
# A short word cannot collide with a real agent id, which is a long hex string,
# and `agent_of` sanitises anyway.
MAIN_AGENT = "main"
# ...AND A SUBAGENT WHOSE ID SURVIVES NO SANITISING IS NOT THE ORCHESTRATOR. The
# payload named an agent and only the spelling was unusable, so the answer says
# that rather than promoting the call to the one writer it certainly was not.
UNNAMED_AGENT = "agent-unnamed"
MAX_AGENT_CHARS = 40
_AGENT_SAFE = re.compile(r"[^A-Za-z0-9._-]+")


def is_subagent(data):
    """Whether a SUBAGENT made this tool call, rather than the orchestrator.

    One spelling for a question several guards asked in their own: `require-plan`
    refuses a subagent the manifest on the edit path and again on the scope path,
    `guard-secrets-read` refuses it the same file arriving by shell, and
    `guard-bash-writes` separates the writers inside one session by it. Each read
    the payload key itself, so a change in how the harness spells it would have
    had to be found at every site by whoever noticed first - list them with
    `grep -rn agent_id plugins/audit/hooks/`.

    The PRESENCE of the key decides, not the shape of its value: an id that
    sanitises away is still a subagent, and `agent_of` is where that is named.
    """
    return bool(str((data or {}).get("agent_id") or "").strip())


def agent_of(data):
    """Which writer inside this session made the call.

    -> the sanitised `agent_id`, `session_agent(role)` for a call made inside a
       runner-started writer or reviewer session, `MAIN_AGENT` for the
       orchestrator, or `UNNAMED_AGENT` for an id that sanitises away

    Every answer is a word, so a caller that records one records an answer rather
    than a blank. Sanitised and bounded because callers put the value where it is
    read back: a key in a state file, a name quoted into a message injected into
    the model's context, a field of a committed journal row. A payload field is
    not a place to trust.

    A runner-started session's payload carries no `agent_id` either, so the
    payload alone would call its edits the orchestrator's; the environment mark
    (`writer_role`) is what says otherwise. An `agent_id` still wins over the
    mark: a real subagent inside a writer session is that subagent. An id that
    sanitises to one of the session words is answered as `agent-<word>`, so the
    session's word is one no payload can spell."""
    if not is_subagent(data):
        role = writer_role(data)
        return MAIN_AGENT if role is None else session_agent(role)
    ident = _AGENT_SAFE.sub("-", str(data.get("agent_id"))).strip("-.")
    ident = ident[:MAX_AGENT_CHARS].strip("-.")
    if ident in _session_agent_words():
        return "agent-%s" % ident
    return ident or UNNAMED_AGENT


# --- which runner-started session made the call --------------------------------
# A WRITER OR REVIEWER SESSION IS NOT A SUBAGENT TO THE HARNESS. The runner
# (`run-agent-session.py`) starts it as a top-level `claude -p` session, so its
# payloads carry no `agent_id` and `is_subagent` reads every one of its calls as
# the orchestrator's. What the session does carry is the environment the runner
# started it in, and a hook inherits that. Probed, not assumed (Claude Code
# 2.1.332, 2026-11-28, haiku): a PreToolUse command hook under
# `claude -p --session-id <uuid>`, launched with this name exported, read the
# exported value from its own os.environ; the payload's `session_id` equalled the
# `--session-id` given and `agent_id` was null. The payload's keys were cwd,
# effort, hook_event_name, permission_mode, prompt_id, session_id, tool_input,
# tool_name, tool_use_id and transcript_path - nothing in it names the runner.
WRITER_SESSION_ENV = "AUDIT_WRITER_SESSION"
WRITER_ROLES = ("writer", "reviewer")
# A value the runner never writes is still a mark. Reading it as no mark would
# hand the weakest verdict - the orchestrator's - to whatever set it, so it is
# answered with a word of its own.
UNKNOWN_WRITER_ROLE = "unrecognised-role"


def session_agent(role):
    """The word `agent_of` answers for a call made inside a runner-started
    session whose role is `role` (a `writer_role` answer): the role, then
    `-session`, so a reader of a journal row or a state map sees which kind of
    session wrote and that it was not a dispatched agent."""
    return "%s-session" % role


def _session_agent_words():
    return tuple(session_agent(r) for r in WRITER_ROLES + (UNKNOWN_WRITER_ROLE,))


def writer_role(data, env=None):
    """The role of the runner-started session that made this call, or None.

    -> the marker's role (`WRITER_ROLES`), `UNKNOWN_WRITER_ROLE` for any other
       non-blank value, None when the marker is absent or blank

    Read from the ENVIRONMENT (`env`, else this process's - the one a hook
    inherits from its session) and from nothing else: the payload is what the
    model's side of the boundary produced, so no field of it can make or unmake
    a writer session. `data` is taken so the question is asked the way
    `is_subagent` is; it is not read.

    The mark can only ADD restriction. Absent, every verdict is the one this
    session had before the mark existed; present with any value, the caller
    treats the call as a subagent's. A blank value is no mark, the same rule
    `is_subagent` holds for an empty `agent_id`."""
    source = os.environ if env is None else env
    value = str(source.get(WRITER_SESSION_ENV) or "").strip()
    if not value:
        return None
    return value if value in WRITER_ROLES else UNKNOWN_WRITER_ROLE


# The same environment names what the session was started FOR - the runner's
# `--task`, a task id or a phase id - so a hook inside it can attribute the
# session's spend. Mirrored in `run-agent-session.py`, which sets it.
SESSION_SUBJECT_ENV = "AUDIT_SESSION_SUBJECT"


def session_subject(env=None):
    """The task or phase this runner-started session is for, or None when the
    mark is absent or blank. Read from `env`, else this process's environment."""
    source = os.environ if env is None else env
    return str(source.get(SESSION_SUBJECT_ENV) or "").strip() or None


def _deep_merge(base, over):
    """Shallow-per-key deep merge: nested dicts merged one level, others replaced.

    The result NEVER aliases `base` (everything is deep-copied), so callers may
    mutate the returned dict without corrupting module-global DEFAULTS."""
    out = copy.deepcopy(base)
    if not isinstance(over, dict):
        return out
    for k, v in over.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k].update(copy.deepcopy(v))
        else:
            out[k] = copy.deepcopy(v)
    return out


def load(root):
    """Return the merged config dict for `root`. Never raises.

    - Config file ABSENT → pure defaults, silently (the normal zero-config case).
    - Config file PRESENT but unreadable / malformed / not a JSON object →
      defaults PLUS a `_configError` marker describing the problem, so hooks can
      surface it instead of silently dropping the project's customizations.
    """
    try:
        cfg_path = Path(root) / CONFIG_REL
    except Exception:
        return copy.deepcopy(DEFAULTS)
    try:
        with open(cfg_path, "r", encoding="utf-8") as fh:
            user = json.load(fh)
    except (FileNotFoundError, NotADirectoryError):
        return copy.deepcopy(DEFAULTS)
    except Exception as exc:
        out = copy.deepcopy(DEFAULTS)
        out["_configError"] = "%s: %s" % (type(exc).__name__, exc)
        return out
    if not isinstance(user, dict):
        out = copy.deepcopy(DEFAULTS)
        out["_configError"] = (
            "config root is %s, expected a JSON object" % type(user).__name__
        )
        return out
    return _deep_merge(DEFAULTS, user)


# --- git / paths --------------------------------------------------------------
# Convenience typed getters (defensive; never raise) --------------------------
def git_root_dir(root, cfg):
    """Absolute path of the git repository root: <project dir>/<cfg.gitRoot>.
    Defaults to the project dir itself ('.')."""
    gr = (cfg.get("gitRoot") or ".").strip()
    if gr in ("", "."):
        return Path(root)
    return Path(root) / gr


def git_root_rel(cfg):
    """The gitRoot path prefix ('' when the project dir IS the git root)."""
    gr = (cfg.get("gitRoot") or ".").strip().replace("\\", "/").strip("/")
    return "" if gr in ("", ".") else gr


# --- the two path bases: git's spelling and the plan's ------------------------
# Git spells a path from the CHECKOUT'S TOP in `status --porcelain`, in
# `diff`/`show`/`log --name-only|--name-status` and in `diff-tree`; it spells one
# from its CWD in `ls-files`, `ls-tree` and under `--relative`, and it reads a
# pathspec from its cwd. A task's `files` are spelled from the PROJECT. The three
# coincide only when the project is its own checkout, so two topologies make them
# differ: a member project (the project directory under its checkout, offset
# `member`) and `meta.gitRoot` below the project (offset `..`, where the plan
# spelling carries the checkout's directory as a prefix). Every site once did its
# own arithmetic, or none, and each was right for one topology. These two
# functions are the only door between the bases; `_deps.git_path_base_violations`
# names a path-listing git call in a function that does not pass through it.
#
# HERE AND NOT UNDER `scripts/`: hooks may import nothing from `scripts/`, and
# `guard-bash-writes` needs the pair, while `scripts/` reach this module through
# `_loader.load_hooks_config()`, which sits low enough in `_deps.LAYERS` that every
# module needing the pair can load it.

def checkout_top(directory):
    """git's own top for `directory`, resolved, or None when git cannot say.

    The pair reads a checkout-relative path from the checkout's top, and a
    configured git root is not always that top: a member project with no
    `gitRoot` set runs git from the project, whose top is above it. One process,
    so a caller asks once per run rather than once per path."""
    got = _git_rev_parse(directory, ["--show-toplevel"])
    return _resolved(got[0]) if got else None


def _resolved(path):
    return os.path.realpath(os.path.abspath(str(path)))


def _posix_dir(directory):
    """`directory`, resolved, as an absolute POSIX string - a Windows drive
    becomes its first segment (`/C:/...`), so two drives never share a prefix.

    The disk is asked here and only here; everything the pair does after is
    `posixpath` over strings. That keeps a path git printed byte for byte as
    git printed it - a quoted porcelain path carries backslash escapes, and an
    `os.path` join on Windows would read each one as a separator."""
    import posixpath
    text = _resolved(directory).replace(os.sep, "/")
    return posixpath.normpath("/" + text.lstrip("/"))


def _keep_dir_slash(spelled, original):
    if spelled not in (".", "..") and original.endswith("/") \
            and not spelled.endswith("/"):
        return spelled + "/"
    return spelled


def git_to_plan(path, git_root, project, cwd=None):
    """One path git printed, spelled the way the plan spells it.

    `path` is read from the checkout's top - what `status --porcelain`, `diff`,
    `show`, `log --name-only|--name-status` and `diff-tree` print. A listing that
    git ran from somewhere else (`ls-files`, `ls-tree`, `--relative`) prints from
    its cwd, and the caller says so by passing that directory as `cwd`; reading
    such output from the top is the error this pair exists to end.

    Both directories are resolved first, so a symlinked project or checkout spells
    the same as the real one. A path outside the project comes back spelled with
    `../` - on another Windows drive, climbing past that drive's root - which no
    declared entry can equal. A trailing slash (git's untracked directory) is
    kept, and nothing inside the path is rewritten: git prints `/` on every
    platform.
    """
    import posixpath
    text = str(path)
    if cwd is not None and str(cwd) == str(project):
        # A listing run from the project itself already speaks its spelling;
        # said through the pair so the base is named, without touching the disk
        # once per path of a whole-tree listing.
        return text
    base = _posix_dir(cwd if cwd is not None else git_root)
    whole = posixpath.normpath(posixpath.join(base, text))
    return _keep_dir_slash(posixpath.relpath(whole, _posix_dir(project)), text)


def plan_to_git(entry, git_root, project, cwd=None):
    """One declared `files` entry as a pathspec git reads from `cwd` (by default
    the checkout's top), or None when the entry lies outside that directory -
    a pathspec that climbs out is an error to git, and an entry the checkout does
    not hold has no change to list. The project entry `.` is the offset itself."""
    import posixpath
    base = _posix_dir(cwd if cwd is not None else git_root)
    norm = str(entry).replace("\\", "/")
    whole = posixpath.normpath(posixpath.join(_posix_dir(project), norm))
    rel = posixpath.relpath(whole, base)
    if rel == ".." or rel.startswith("../"):
        return None
    return _keep_dir_slash(rel, norm)


# --- the tree question, which is not the config question ----------------------
# `repo_root()` above answers WHERE THE CONFIG LIVES, and CLAUDE_PROJECT_DIR wins
# there deliberately: the config belongs to the project, and a worktree should not
# need its own copy of it. It is the wrong answer to a second question this plugin
# also asks - WHICH TREE DID THIS COMMAND TOUCH - and the two came apart the first
# time an agent worked inside a git worktree. The env var stays pinned to the
# primary checkout, so `guard-bash-writes` ran `git status` there and told a
# read-only sweep in the worktree that it had modified files a parallel session was
# editing in the other tree.
#
# Git already tells the two trees apart, and nothing here re-derives it: a
# worktree's `--show-toplevel` is the worktree, its `--git-common-dir` is the shared
# `.git`. Path arithmetic cannot stand in for either - an agent worktree sits UNDER
# the project directory, so every containment test calls it the same tree.
# The basis clause both answers below give a linked worktree of this same
# repository. A constant because `tree_for` reads it back to decide whether to
# re-root, and a re-spelled literal in one of three places would re-root nothing.
LINKED_WORKTREE = "a linked worktree of the same repository"


def _same_dir(a, b):
    """Do two path strings name the same directory on disk?

    `os.path.realpath` on both sides, which is the whole implementation. A raw
    string comparison gets this wrong in two ways the suites produce on their own:
    a trailing separator, and the symlinked temp root every `mkdtemp` fixture sits
    under (`/var` -> `/private/var` on macOS)."""
    try:
        return os.path.realpath(str(a)) == os.path.realpath(str(b))
    except Exception:
        return False


# --- where a checkout stands, asked once per process ----------------------------
# A drive asks one directory for its checkout's top, its git dir and its common
# dir over and over in one process - every lock taken, read or given back,
# every stamp, every worktree record - and each answer was a `git rev-parse`
# process of its own. Those answers name a PLACE, and git derives a place from
# nothing but the disk: walking up from the directory asked about, the first
# directory holding a `.git` entry is the top, and that entry (a directory, or a
# file naming a linked worktree's admin directory) names the rest. So the answer
# is kept here once per process, beside the facts it rests on - the directory
# the walk stopped at and the identity of the `.git` entry there - and those
# facts are read again from the disk before every reuse. An answer whose facts
# moved is dropped and git is asked again: a worktree removed, or removed and
# added again at the same path (its `.git` file is written anew), a checkout
# moved or deleted, a repository initialised between the directory and the top
# it had. That check, not a caller remembering to forget, is what keeps an answer
# from outliving the change: most of those changes are made by another process,
# or by a git this process started, and nothing here could be told of them.
#
# ONLY A FIELD THAT NAMES A PLACE IS KEPT (`_STANDING_FIELDS`); one naming a
# commit or a state changes under the same `.git` and is always asked. A refusal
# is kept only while no repository stands anywhere above the directory, since a
# `git init` on the way up turns it into an answer. An environment that
# steers discovery itself (`_DISCOVERY_ENV`) is never answered from here, since
# the walk the check repeats is then not the one git makes. A top that is not an
# ancestor of the directory asked about (`core.worktree`) keeps nothing, for the
# same reason.
#
# ONE READING OF "A REPOSITORY STANDS HERE" SERVES BOTH WITNESSES
# (`_holds_repository`): a `.git` entry, or the directory itself shaped as a git
# directory (`HEAD`, `objects`, `refs` - a bare repository, or the inside of a
# `.git`), which git's discovery stops at too. The answer's witness walks it
# from the directory up to the top, the refusal's from the directory up to the
# root, so a bare repository made between a directory and its top drops the
# answer as surely as a `git init` there does. The answer's witness also holds
# the identity of `.git/config` at the top - `(st_ino, st_size, st_mtime_ns)`,
# one `lstat` - because `core.bare` and `core.worktree` move git's answer
# without touching the `.git` entry. Two limits stand, each costing a question
# kept too long rather than one asked needlessly: a `.git` FILE's config (a
# linked worktree's, a submodule's) lives in a directory the file names, which
# is not read here, so a `core.bare` set in the common dir leaves a linked
# worktree's kept answer standing until the process ends; and the shape test
# does not validate `HEAD` as git does, which can only send git a question it
# would have answered from the memo.
#
# A REFUSED COMBINED QUESTION IS ASKED AGAIN, FOR THE FIELDS ALONE, ONLY WHERE A
# TOP IS WHAT GIT REFUSED: a git directory stands at or above the directory
# before any `.git` entry (`_git_dir_above`, a disk fact in any locale), or
# git's refusal names a work tree (`_REFUSED_TOP`, the sentence git prints for a
# checkout configured bare - in English only, so a translated git there is
# answered None where git would answer a git dir). A timeout or a git that
# could not be run is not git refusing a top, and asking again would only spend
# the caller's time twice; the second ask gets what is left of the first one's
# timeout, and none at all once it is spent.
#
# MODULE STATE, deliberately: the point is that the callers in one process
# share the answers. Every scripts-side caller reaches one copy through
# `_loader.load_hooks_config()`, which caches the module it loads by path; a
# process that also imports `_config` by name holds a second copy with a memo
# of its own, which costs a repeated question and never a wrong answer.
_STANDING_FIELDS = frozenset(("--show-toplevel", "--git-dir", "--git-common-dir",
                              "--absolute-git-dir"))
_DISCOVERY_ENV = ("GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR",
                  "GIT_CEILING_DIRECTORIES", "GIT_DISCOVERY_ACROSS_FILESYSTEM")
# The words git's refusal of `--show-toplevel` carries in a checkout configured
# bare ("fatal: this operation must be run in a work tree"), untranslated.
_REFUSED_TOP = "must be run in a work tree"
_STANDING = {}


def _dot_git_identity(top):
    """What the `.git` entry at `top` is, as a value that changes when the entry
    is replaced: a directory by device and inode and by the identity of the
    `config` inside it (None when it has none), a file (a linked worktree's or
    a submodule's) by device, inode, size and modification time, since `git
    worktree add` at a path once removed writes a new file there. None when
    there is no entry."""
    import stat
    dot_git = os.path.join(top, ".git")
    try:
        st = os.lstat(dot_git)
    except OSError:
        return None
    if not stat.S_ISDIR(st.st_mode):
        return ("file", st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns)
    try:
        conf = os.lstat(os.path.join(dot_git, "config"))
        config = (conf.st_ino, conf.st_size, conf.st_mtime_ns)
    except OSError:
        config = None
    return ("dir", st.st_dev, st.st_ino, config)


def _git_dir_shaped(at):
    """Is the directory `at` itself shaped as a git directory - `HEAD`,
    `objects` and `refs` - the shape git's discovery stops at besides a `.git`
    entry? A bare repository, or the inside of a `.git`."""
    return (os.path.isfile(os.path.join(at, "HEAD"))
            and os.path.isdir(os.path.join(at, "objects"))
            and os.path.isdir(os.path.join(at, "refs")))


def _holds_repository(at):
    """Would git's discovery stop at the directory `at`: a `.git` entry there,
    or `at` shaped as a git directory. The one reading both witnesses of the
    place memo walk with."""
    return os.path.lexists(os.path.join(at, ".git")) or _git_dir_shaped(at)


def _standing_witness(real, top):
    """The disk facts a place answer for the resolved directory `real` rests on,
    when git named `top` as its top: the identity of `top`'s `.git` entry, with
    no repository between `real` and `top` (`_inside_known_tree`). None when
    `real` does not lie under `top` that way, or `top` holds no `.git`."""
    if not _inside_known_tree(real, top):
        return None
    return _dot_git_identity(top)


def _no_repository_above(real):
    """True when no directory from `real` up to the root holds a repository
    (`_holds_repository`), so discovery from `real` finds none and a second
    question would be refused like the first."""
    at = real
    while True:
        if _holds_repository(at):
            return False
        parent = os.path.dirname(at)
        if parent == at:
            return True
        at = parent


def _git_dir_above(real):
    """True when the first directory from `real` up that git's discovery stops
    at is a git directory rather than a checkout's `.git` entry - so the
    repository there has no top to give, and its git dir is still an answer.
    `.git` is read first at each directory, as git reads it."""
    at = real
    while True:
        if os.path.lexists(os.path.join(at, ".git")):
            return False
        if _git_dir_shaped(at):
            return True
        parent = os.path.dirname(at)
        if parent == at:
            return False
        at = parent


def _top_refused(real, why):
    """Is a refused `--show-toplevel` git refusing a top, which the fields
    alone can still answer: a git directory above `real`, or a refusal naming
    a work tree (the block above)."""
    return _git_dir_above(real) or _REFUSED_TOP in _why(why)


def forget_git_standing():
    """Drop every kept place answer. Nothing needs it for correctness - every
    reuse is checked against the disk first - but a case comparing the memo
    with git asked fresh starts from an empty one."""
    _STANDING.clear()


def _git_rev_parse(cwd, fields, timeout=5):
    """`git rev-parse` answers for `cwd`, one string per field, or None - the
    one door every caller in `_config` asks through (`git_place`, without the
    reason a refusal gives)."""
    return git_place(cwd, fields, timeout)[0]


def git_place(cwd, fields, timeout=5):
    """`(answers, why)` - `git rev-parse` answers for `cwd`, one string per
    field, or None beside git's own reason for refusing - answered from this
    process's memo when every field names a place and the facts the kept answer
    rests on still hold (the block above).

    A field list that is not all place fields, or an environment steering
    discovery, goes to git every time. Otherwise a kept answer is reused when
    its witness still holds; when not, git is asked for the fields with
    `--show-toplevel` beside them (the top is the witness's anchor) - and, only
    when git itself refused that combined question, as a top it cannot give
    (`_top_refused`), while time is left of `timeout`, asked again for the
    fields alone with what is left, as a bare repository answers a git dir but
    no top; that second answer is not kept. A question git gave no answer to
    at all - it did not finish, or git could not be run - is never asked
    again: the asker says so (`unanswered`), not the clock, since a clock that
    ticks coarsely reads a question that timed out as ending with time left.
    A refusal with no repository anywhere above is kept, with that absence as
    its witness: it holds until a repository appears on the way up."""
    fields = list(fields)
    why = []
    if (not fields or any(f not in _STANDING_FIELDS for f in fields)
            or any(os.environ.get(name) for name in _DISCOVERY_ENV)):
        return _ask_rev_parse(cwd, fields, timeout, why), _why(why)
    try:
        real = os.path.realpath(str(cwd))
    except Exception:
        return _ask_rev_parse(cwd, fields, timeout, why), _why(why)
    key = (str(cwd), real, tuple(fields))
    held = _STANDING.get(key)
    if held is not None:
        if held[0] is None and _no_repository_above(real):
            return None, held[2]
        if held[0] is not None and _standing_witness(real, held[0]) == held[1]:
            return list(held[2]), ""
        _STANDING.pop(key, None)
    asked = fields if "--show-toplevel" in fields else ["--show-toplevel"] + fields
    started = time.monotonic()
    unanswered = []
    got = _ask_rev_parse(cwd, asked, timeout, why, unanswered=unanswered)
    if got is None:
        if _no_repository_above(real):
            _STANDING[key] = (None, None, _why(why))
            return None, _why(why)
        left = (None if timeout is None
                else timeout - (time.monotonic() - started))
        if (asked is fields or unanswered or (left is not None and left <= 0)
                or not _top_refused(real, why)):
            return None, _why(why)
        del why[:]
        return _ask_rev_parse(cwd, fields, left, why), _why(why)
    answer = got[len(asked) - len(fields):]
    top = _resolved(got[asked.index("--show-toplevel")])
    witness = _standing_witness(real, top)
    if witness is not None:
        _STANDING[key] = (top, witness, list(answer))
    return list(answer), ""


def _why(reasons):
    """The first reason `_ask_rev_parse` gave for a refusal, or ''."""
    return reasons[0] if reasons else ""


def _ask_rev_parse(cwd, fields, timeout=5, why=None, unanswered=None):
    """`git rev-parse` answers for `cwd`, one string per field, or None - asked
    of git, every time. A refusal's reason - the first line git wrote on
    stderr, or why it could not be run - is appended to `why` when it is a
    list, and to `unanswered` too, when that is a list, where the reason is
    not git's own: the call did not finish, or git could not be run.

    A LIST of fields because `rev-parse` answers several questions in one process,
    and the caller pays for processes rather than for questions.

    None means git declined to answer at all - not a repository, no git on PATH, a
    directory that does not exist, a call that did not finish. Nothing is salvaged
    from a non-zero exit, and that is not the discarded-stdout mistake: `rev-parse`
    writes its answer to stdout only when it succeeds, so keeping stdout on failure
    would be keeping an empty string and calling it a path.

    THE RETURNCODE TEST IS DEFENSIVE and no case can currently distinguish it.
    What was observed is a refusal exiting 128 with EMPTY stdout, which the field
    count below already rejects; the test stays for a non-zero exit that prints a
    partial answer, which `rev-parse` was not seen to do. Labelled rather than
    deleted, and labelled rather than left looking load-bearing.

    `subprocess` IS IMPORTED INSIDE. Every hook imports this module at module scope
    on every matching tool call and most of them never ask git anything - the same
    budget that made `guard-bash-writes` import it inside `_git_dirty`."""
    import subprocess
    said = why if why is not None else []
    try:
        out = subprocess.run(["git", "-C", str(cwd), "rev-parse"] + list(fields),
                             capture_output=True, timeout=timeout, text=True,
                             encoding="utf-8", errors="surrogateescape")
    except Exception as exc:
        said.append("%s" % (exc,))
        if unanswered is not None:
            unanswered.append("%s" % (exc,))
        return None
    if out.returncode != 0:
        said.append((out.stderr or "").strip().split("\n")[0]
                    or "git rev-parse exited %d" % (out.returncode,))
        return None
    lines = [ln.strip() for ln in out.stdout.splitlines()]
    if len(lines) != len(fields):
        said.append("git rev-parse answered %d line(s) for %d field(s)"
                    % (len(lines), len(fields)))
        return None
    return lines


def _shares_repository(cwd, common_dir, watching, ours=None):
    """Is the `.git` behind `cwd` the same one the watched tree uses?

    Separates a linked worktree of THIS repository from an unrelated checkout,
    which is the difference between "the phase worktree walked out of view" and
    "you are in somebody else's repo". That is its whole job: it changes the
    sentence a notice prints and never the verdict.

    `--git-common-dir` COMES BACK RELATIVE TO THE DIRECTORY GIT RAN IN for an
    ordinary checkout, and absolute from a linked worktree. Probed rather than
    assumed (git 2.50.1, 2026-08-23):

        git -C <repo>     rev-parse --git-common-dir  ->  .git
        git -C <repo>/a/b rev-parse --git-common-dir  ->  ../../.git
        git -C <worktree> rev-parse --git-common-dir  ->  /abs/<repo>/.git

    so both answers are joined against the directory they were asked from before
    anything compares them; `os.path.join` returns an absolute right-hand side
    unchanged, which is what lets one expression cover both shapes. Reading it as
    an absolute path is the mistake a hand-written fake would have agreed with.

    THE SAME INSTRUMENT ALREADY EXISTS on the other side of the import boundary:
    `scripts/governance/_locks.lock_dir()` resolves `--git-common-dir` and joins a
    relative answer against the directory it asked from, so that "the locks span
    every worktree of one clone". `hooks/` may import nothing from `scripts/`, so
    this is a duplication the layer rule forces rather than one to tidy away - and
    the agreement is pinned by a case (`w9` in `test__config.py`) instead of
    asserted in a comment.

    It costs at most the second `git rev-parse` of the pass (none when the place
    memo above already holds the answer), and only ever runs once the
    trees have already been established to differ.

    `ours` LETS A CALLER THAT ALREADY ASKED HAND THE ANSWER IN, rather than
    paying for that same question twice: `path_tree` below needs `watching`'s
    own `--git-common-dir` one branch before it can even reach this function
    (to tell "no repository to compare against" apart from everything else), so
    without this it would ask git the identical question a second time on every
    call. None (the default) re-derives it exactly as before, so `command_tree`
    above is unchanged."""
    if ours is None:
        ours = _git_rev_parse(watching, ["--git-common-dir"])
    if not ours or not ours[0]:
        return False
    return _same_dir(os.path.join(str(cwd), common_dir),
                     os.path.join(str(watching), ours[0]))


def command_tree(data, root, cfg):
    """Which WORKING TREE did this tool call run in, against the one we watch.

    -> {"tree", "watching", "watched", "basis"}
       tree      the tree git named for the payload's cwd, or None when it named
                 none
       watching  the tree the caller watches - `git_root_dir(root, cfg)`, so the
                 project's `gitRoot` declaration is what this refines and never
                 what it replaces
       watched   may the caller attribute what it sees in `watching` to this call?
       basis     why - the clause a notice prints, because a claim with no basis
                 is the defect this function exists inside of

    `watched` IS TRUE WHENEVER THE TREE CANNOT BE ESTABLISHED, and that direction
    is chosen rather than inherited. `gitRoot` is the project's own declaration of
    which tree to watch, so with no evidence to the contrary the declaration
    stands; only positive evidence that the command ran somewhere else takes the
    claim away. Failing the other way would hand any command a silence by running
    it somewhere git cannot answer about, and for the guard that reads this a
    stray notice costs a line of text while a miss costs a write nobody was told
    about.

    The equal-path short circuit is not an optimisation looking for a home: the
    ordinary case is a session whose cwd IS the watched tree, and it is answered
    without starting a process at all. Only a cwd that differs pays git.

    WHAT THE PAYLOAD CARRIES, probed against the real harness rather than reasoned
    about (Claude Code 2.1.241, 2026-08-23; a PostToolUse Bash hook dumping stdin,
    driven by `claude -p` over four separate Bash calls):

        1) `pwd`                 -> cwd = <project>
        2) `cd sub/deep && pwd`  -> cwd = <project>/sub/deep
        3) `pwd`                 -> cwd = <project>/sub/deep
        4) `cd <project>/wt`     -> cwd = <project>/wt          (a linked worktree)

    So `cwd` is present on every call, it is the shell's directory AFTER the
    command ran, and it tracks a `cd` both within one call and across calls - while
    `CLAUDE_PROJECT_DIR` stayed `<project>` throughout and the hook PROCESS's own
    `os.getcwd()` was `<project>` too, not the shell's. The payload was already
    carrying the answer; the gap was `repo_root()`'s preference order discarding it. The
    empty-cwd branch above is therefore defensive: no payload without the field was
    observed, and the branch exists because a hook must not raise over one.

    RESIDUAL, AND THE FIRST PROBE READ IT TOO NARROWLY. It said a command is
    placed where the shell ENDED UP, so one that walks INTO a tree and writes
    there is placed right and only one that writes and then walks OUT is
    misplaced. That is true of the MAIN session, where a `cd` moves the session's
    directory and therefore this field. It is NOT true of an agent, whose shell
    starts back in the session's directory on every call: `cd <worktree> && x`
    moves nothing this field can see, the paths compare equal, and the short
    circuit above answers "watched" without asking git at all. Reaching a
    phase worktree that way is the ordinary shape here, not an exotic one.

    `guard-bash-writes.directory_change_basis` is what reads the `cd` in that
    case, and it only ever WITHDRAWS an attribution - inferring a tree from the
    command text in order to MAKE one is the same raw-string guessing a command
    tokenizer exists to replace."""
    watching = git_root_dir(root, cfg)
    cwd = str((data or {}).get("cwd") or "")
    if not cwd:
        return {"tree": None, "watching": str(watching), "watched": True,
                "basis": "the hook payload named no working directory"}
    if _same_dir(cwd, watching):
        return {"tree": str(watching), "watching": str(watching),
                "watched": True, "basis": "the command ran in the watched tree"}
    got = _git_rev_parse(cwd, ["--show-toplevel", "--git-common-dir"])
    if not got or not got[0]:
        return {"tree": None, "watching": str(watching), "watched": True,
                "basis": "git names no working tree for %s" % cwd}
    if _same_dir(got[0], watching):
        return {"tree": got[0], "watching": str(watching), "watched": True,
                "basis": "the command ran in the watched tree"}
    return {"tree": got[0], "watching": str(watching), "watched": False,
            "basis": (LINKED_WORKTREE
                      if _shares_repository(cwd, got[1], watching)
                      else "a separate git repository")}


def _nearest_existing_dir(path):
    """The nearest existing directory containing `path`, climbing from `path`
    itself when it is already one, else from its parent - or None when the
    climb runs out (an unrooted relative fragment, or a parent chain that
    never bottoms out).

    Almost every caller's first step already answers this: an Edit target
    must exist to be edited, and an ordinary Write lands in a directory that
    is already there. This exists for the one shape neither of those is - a
    Write whose whole parent chain is still being created - which is also the
    one case `path_tree` below has nothing to ask `git -C` about at all."""
    try:
        p = Path(str(path))
    except Exception:
        return None
    seen = set()
    while True:
        s = str(p)
        if s in seen:
            return None
        seen.add(s)
        if os.path.isdir(s):
            return s
        parent = p.parent
        if parent == p:
            return None
        p = parent


def _memo_rev_parse(cache, cwd, fields):
    """`_git_rev_parse(cwd, fields)`, asked once per (directory, fields) when
    `cache` is a dict the caller keeps, and every time when it is None."""
    if cache is None:
        return _git_rev_parse(cwd, fields)
    key = ("rev-parse", str(cwd), tuple(fields))
    if key not in cache:
        cache[key] = _git_rev_parse(cwd, fields)
    return cache[key]


def _inside_known_tree(real, top):
    """True when the resolved directory `real` lies in the working tree whose
    resolved toplevel is `top`, with no repository of its own in between: no
    directory from `real` up to, but not including, `top` holds a repository
    (`_holds_repository`) - a nested clone, a submodule or a linked worktree
    placed inside the tree, each of which git would name as a toplevel of its
    own, or a git directory, where git's discovery stops with no top at all."""
    if real != top and not real.startswith(top.rstrip(os.sep) + os.sep):
        return False
    at = real
    while at != top:
        if _holds_repository(at):
            return False
        parent = os.path.dirname(at)
        if parent == at:
            return False
        at = parent
    return True


def _tree_of_dir(cache, start):
    """`git rev-parse --show-toplevel --git-common-dir` for the existing
    directory `start`, the common dir made absolute - or None.

    ONE QUESTION PER TOPLEVEL, WHEN THE CALLER KEEPS A `cache`. A directory
    under a toplevel git already named for this cache is answered by
    containment, with no process: a whole copy onto directories that already
    exist lists each file in a directory of its own, and a memo keyed by
    directory still started one git per directory - a wide tree inside a
    linked worktree outran the hook's timeout that way, and a killed hook
    lets the write through. Containment is decided on the RESOLVED path,
    which is also what git answers for, so a symlinked subdirectory pointing
    out of the tree is asked about where it really is; and a `.git` entry on
    the way up hands the question back to git (`_inside_known_tree`).

    The common dir comes back relative to the directory asked from for an
    ordinary checkout (`_shares_repository`'s note), so it is joined there
    before it is reused for any other directory."""
    fields = ["--show-toplevel", "--git-common-dir"]
    if cache is None:
        got = _git_rev_parse(start, fields)
        return got if not got or not got[0] else [
            got[0], os.path.join(str(start), got[1])]
    try:
        real = os.path.realpath(str(start))
    except Exception:
        real = None
    known = cache.setdefault(("toplevels",), [])
    for top, answer in known:
        if real is not None and _inside_known_tree(real, top):
            return answer
    got = _memo_rev_parse(cache, start, fields)
    if not got or not got[0]:
        return got
    answer = [got[0], os.path.join(str(start), got[1])]
    try:
        known.append((os.path.realpath(got[0]), answer))
    except Exception:
        pass
    return answer


def path_tree(file_path, root, cfg, cache=None):
    """Where a FILE lands, for a caller that already knows `file_path` is not
    under `root` (`within_root` answered False) - the plan gate's own "is this
    even mine" question, asked of a PATH rather than of `command_tree`'s `cwd`.

    -> {"root": the tree to judge this edit under - `root` unchanged, or a
                 different tree's own toplevel,
        "placed": whether that answer may be trusted at all,
        "basis": the clause a verdict may quote}

    `root` UNCHANGED is the answer for two different reasons, and both mean
    "not my business" rather than "judged elsewhere":
      * this project names no git repository to compare against in the first
        place, so "is this a worktree of it" has no question to answer - a
        consuming repo need not be a git checkout for the rest of this plugin
        to work, and this one question does not get to require one where
        nothing else does;
      * git DOES answer for `file_path`, and the answer is a repository other
        than this one, or no repository at all - the case `within_root` sends
        here in the first place: a helper script under the system temp
        directory names no git tree, and this project's own manifest can never
        have an opinion about it.

    A LINKED WORKTREE OF THIS SAME REPOSITORY is the one case that is not
    `root`: `file_path`'s own toplevel comes back instead, so every manifest
    read that follows opens the file that TREE actually holds on disk. A
    worktree does not share an uncommitted edit with its sibling - the two can
    disagree about whether a phase is even running - so `root`'s own manifest
    is not a stand-in for it and answering with `root` here would be exactly
    that stand-in.

    `placed` IS FALSE FOR ONE REASON ONLY, and "git said no" is not it: no
    EXISTING directory contains `file_path` at all, so there is nowhere to run
    `git -C` from and therefore no confident "not a repository" to fall back
    on either - both answers above need a place to stand and this gives them
    none. That is narrower than "git could not answer", which also covers git
    missing from PATH or a call that timed out; both of those already read as
    "no repository here" in the paragraph above, a residual `_git_rev_parse`
    already carries and this does not try to resolve a second time.

    PAID FOR ONLY BY A CALLER WHOSE CHEAP CHECK ALREADY FAILED. The ordinary
    edit, inside the tree the session started in, never reaches this function
    and never pays for the git calls inside it - `within_root` answers it with
    no process started at all.

    ONE QUESTION PER TOPLEVEL, WHEN THE CALLER KEEPS A `cache`. Both git
    answers depend on a directory and never on the file in it - the watched
    tree's, and the nearest existing directory's - so a caller placing many
    files hands one dict to every call; a directory is asked once, and one
    under a toplevel already named is answered by containment
    (`_tree_of_dir`). A recursive copy out of the tree placed every file it
    lands with two processes of its own, which outran the hook's timeout on
    an ordinary directory. With no cache every call asks afresh, as it always
    did."""
    watching = git_root_dir(root, cfg)
    ours = _memo_rev_parse(cache, watching, ["--git-common-dir"])
    if not ours or not ours[0]:
        return {"root": str(root), "placed": True,
                "basis": "this project names no git repository to compare "
                         "against"}
    start = _nearest_existing_dir(file_path)
    if start is None:
        return {"root": str(root), "placed": False,
                "basis": "no existing directory contains %s" % file_path}
    got = _tree_of_dir(cache, start)
    if not got or not got[0]:
        return {"root": str(root), "placed": True,
                "basis": "git names no working tree for %s" % start}
    if _shares_repository(start, got[1], watching, ours=ours):
        return {"root": got[0], "placed": True, "basis": LINKED_WORKTREE}
    return {"root": str(root), "placed": True,
            "basis": "a separate git repository"}


def in_project(file_path, root, cfg):
    """Is `file_path` this project's business - `within_root`, widened to a
    linked worktree of the same repository via `path_tree`.

    A YES/NO QUESTION FOR A CANDIDATE FILTER, not the verdict `path_tree`
    itself hands to a caller that has already committed to ONE file. Used
    where several locators share a payload and each is asked in turn "is this
    even a candidate" before anything is decided about any of them
    (`_mcp_plan_target`): a locator this returns False for is skipped so the
    next one gets a turn, exactly as `within_root` already did, and one this
    returns True for is handed to the caller's own `decide()` pass, which asks
    `path_tree` again and re-roots properly - so an unplaceable tree is never
    silently swallowed here, only ever skipped as "not a candidate" the same
    way a truly unrelated one already was.
    """
    if within_root(root, file_path):
        return True
    placement = path_tree(file_path, root, cfg)
    return bool(placement["placed"]) and placement["root"] != str(root)


# `tree_for`'s target when the caller judges nothing yet and wants only the
# homes - the config and the session's state - because it places each target
# itself afterwards. Named rather than implied by some other value, so asking
# for less than a verdict is visible at the call site.
PROJECT_ONLY = object()


def tree_for(data, target=None, cfg=None, project=None, cache=None):
    """Which tree's PLAN governs the work this hook is judging - the one
    question every hook that reads the manifest asks before it reads it.

    -> {"root":    the tree whose manifest, shards and journal are read - the
                   project, or a linked worktree of it,
        "project": where the config and the session's own state live
                   (`repo_root`, or the caller's `project`),
        "cfg":     the config, loaded from `project` unless handed in,
        "moved":   `root` is a different tree from `project`,
        "placed":  False only when `target` cannot be placed at all,
        "inside":  `target` lies inside `root` (always True with no target),
        "rel":     `target` relative to `root`, or None,
        "basis":   the clause a verdict may quote,
        "command": `command_tree`'s own answer when it was asked, else None}

    TWO QUESTIONS, TWO HOMES. `repo_root` answers where the config lives, and
    CLAUDE_PROJECT_DIR wins there on purpose. It is the wrong answer to "whose
    plan is this edit held to": an executor in a linked worktree of the
    project was told "Phase P41 is in_progress" by one hook while the tree it
    was writing in ran P48, and skipped by another hook for the same file. A
    worktree does not share an uncommitted manifest with its sibling, so the
    project's copy is not a stand-in for the worktree's. Session state (bypass
    flags, baselines, throttles) stays with `project`: it is keyed by session,
    and the prompt hook that arms a bypass cannot know which tree the next edit
    will land in.

    WHAT IS JUDGED:
      * a `target` PATH (a file, or the directory a command runs in) - inside
        `project` it is the project, answered with no process at all; outside
        it `path_tree` asks git, and only a linked worktree of this repository
        re-roots. A separate repository, or no repository, is `inside: False`
        - not this plan's business; no existing directory at all is `placed:
        False`, which the caller refuses or skips, never guesses;
      * no target - the SESSION's working directory from the payload, through
        the same containment shortcut and then `command_tree`. A Bash command
        that walks with `cd` is placed by handing `effective_cwd`'s answer in
        as the target; this function does not read command text;
      * `PROJECT_ONLY` - nothing is judged and nothing is asked of git: the
        caller wants the config and the state home, and places its own
        targets through this function afterwards.

    `cache` is `path_tree`'s: a dict a caller placing many targets keeps
    across its calls, so a directory outside the project is asked about once.

    RESIDUAL, stated because the containment shortcut is what makes it: a
    linked worktree placed UNDER the project directory is judged as part of
    the project, since `within_root` answers before git is asked. The default
    exempt globs cover `.claude/**`, where the harness puts its own agent
    worktrees; a worktree elsewhere under the project is judged against the
    project's plan with its path spelled from the project root.
    """
    project = Path(project) if project is not None else repo_root(data)
    cfg = cfg if cfg is not None else load(project)
    out = {"root": project, "project": project, "cfg": cfg, "moved": False,
           "placed": True, "inside": True, "rel": None, "basis": "",
           "command": None}
    if target is PROJECT_ONLY:
        out["basis"] = "no target named yet"
        return out
    if target is None or str(target) == "":
        cwd = str((data or {}).get("cwd") or "")
        if not cwd or within_root(project, cwd):
            out["basis"] = ("the session's directory is the project" if cwd
                            else "the hook payload named no working directory")
            return out
        tree = command_tree(data, project, cfg)
        out["command"] = tree
        out["basis"] = tree["basis"]
        if not tree["watched"] and tree["basis"] == LINKED_WORKTREE \
                and tree["tree"]:
            out["root"] = Path(tree["tree"])
            out["moved"] = True
        return out
    if within_root(project, target):
        out["rel"] = rel_path(project, target)
        out["basis"] = "inside the project"
        return out
    placement = path_tree(target, project, cfg, cache=cache)
    out["basis"] = placement["basis"]
    if not placement["placed"]:
        out["placed"] = False
        out["inside"] = False
        return out
    if placement["root"] == str(project):
        out["inside"] = False
        return out
    # git answers `--show-toplevel` fully resolved, so `target` is resolved
    # too before the subtraction: a symlinked component on one side only would
    # climb back out of the worktree as `../..`, which no `files` entry holds.
    out["root"] = Path(placement["root"])
    out["moved"] = True
    out["rel"] = rel_path(out["root"], os.path.realpath(str(target)))
    return out


# --- a task worktree is bound to its task ---------------------------------------
# `tree_for` re-roots an edit in a linked worktree onto THAT worktree's own plan,
# and a worktree cut at the phase HEAD holds the committed shard, where the task
# is still `pending`: the deny tier never applied there. `manage-worktrees.py
# task-add` records a marker in the worktree's admin directory (the file
# `_worktrees.PROVENANCE_FILE` names), naming the task and the PHASE TREE; the
# gate reads that marker and judges the edit against the phase tree's plan,
# restricted to that one task. A hook may not import `scripts/`, so the marker
# is read as plain JSON and the file name is pinned against the writer by a case.
TASK_MARKER_FILE = "audit-worktree.json"


def _path_within(path, root):
    """Whether the real path `path` is `root` or lies under it."""
    return path == root or path.startswith(root.rstrip(os.sep) + os.sep)


def _admin_of_tree(tree):
    """The admin directory of a LINKED worktree, "" for a main checkout, or None
    when `tree` is a linked worktree whose admin directory git does not name.

    One stat for the ordinary tree (`.git` is a directory). For a linked one the
    tree's own `.git` file is not read: the tree's writer can rewrite it. git
    names the common directory, and the admin directory is the
    `worktrees/<name>` entry there whose `gitdir` record names this tree.
    git's answer is asked inside the tree, so a common directory found inside
    the tree itself - a repository its writer planted there - is never taken
    for the tree's admin directory: the answer is None, which `task_binding`
    refuses."""
    dotgit = os.path.join(str(tree), ".git")
    if os.path.isdir(dotgit):
        return ""
    if not os.path.lexists(dotgit):
        return ""
    import subprocess
    try:
        done = subprocess.run(["git", "-C", str(tree), "rev-parse",
                               "--git-common-dir"],
                              capture_output=True, text=True, encoding="utf-8",
                              errors="replace", timeout=10)
    except (OSError, subprocess.SubprocessError):
        return None
    common = done.stdout.strip() if done.returncode == 0 else ""
    if not common:
        return None
    if not os.path.isabs(common):
        common = os.path.join(str(tree), common)
    here = os.path.realpath(str(tree))
    if _path_within(os.path.realpath(common), here):
        return None
    listed = os.path.join(common, "worktrees")
    try:
        names = sorted(os.listdir(listed))
    except OSError:
        return None
    for name in names:
        try:
            with open(os.path.join(listed, name, "gitdir"), "r",
                      encoding="utf-8") as fh:
                recorded = fh.readline().strip()
        except (OSError, ValueError):
            continue
        if recorded and os.path.realpath(os.path.dirname(recorded)) == here:
            return os.path.join(listed, name)
    return None


def _same_tree(a, b):
    return os.path.realpath(str(a)) == os.path.realpath(str(b))


def _task_marker_at(admin):
    """(record, why): the task marker in `admin`. `record` is None with an empty
    `why` when this is not a task tree (no marker, or a phase marker with no
    task), and None with a `why` when the marker is one but cannot be trusted."""
    path = os.path.join(admin, TASK_MARKER_FILE)
    if not os.path.isfile(path):
        return None, ""
    try:
        with open(path, "r", encoding="utf-8") as fh:
            rec = json.load(fh)
    except (OSError, ValueError) as exc:
        return None, "%s could not be read (%s)" % (path, exc)
    if not isinstance(rec, dict) or rec.get("createdBy") != "audit":
        return None, ""
    if not rec.get("taskId"):
        return None, ""
    return rec, ""


def task_binding(tree, manifest_rel):
    """What binds an edit in `tree` to a task. -> one of
      {"bound": False}                  an ordinary tree, or an unmarked / phase-
                                        marked worktree: judged as ever;
      {"bound": True, "error": why}     a task tree whose binding cannot be
                                        proved: the caller REFUSES (a guard
                                        fails loud - see SECURITY.md);
      {"bound": True, "taskId", "phaseTree", "files": {rel: [..]},
       "outputs": [(pattern, taskId)]}  the task's scope, read from the PHASE
                                        tree's plan.

    The task's status is read from the phase tree the marker records, never from
    this worktree's shard: that copy is where the task is still pending."""
    admin = _admin_of_tree(tree)
    if admin is None:
        return {"bound": True, "error": (
            "%s is a linked worktree whose admin directory git does not name, "
            "so whether it is a task tree cannot be read" % (tree,))}
    if not admin:
        return {"bound": False}
    rec, why = _task_marker_at(admin)
    if rec is None and not why:
        return {"bound": False}
    if rec is None:
        return {"bound": True, "error": why}
    tid = str(rec["taskId"])
    phase_tree = rec.get("phaseTree")
    if not isinstance(phase_tree, str) or not os.path.isdir(phase_tree):
        return {"bound": True, "error": (
            "the task marker for %s names phase tree %r, which does not exist"
            % (tid, phase_tree))}
    manifest, problem = _read_manifest_assembled(Path(phase_tree) / manifest_rel)
    if problem:
        # A plan that will not read holds no task this tree can be bound to,
        # and saying "does not hold" of it would send the reader to the wrong
        # repair.
        return {"bound": True, "error": (
            "the plan in phase tree %s cannot be read, so task %s cannot be "
            "found in it: %s" % (phase_tree, tid, problem))}
    declared = [d for d in _declared_task_ids(manifest) if d["taskId"] == tid]
    if not declared:
        return {"bound": True, "error": (
            "the task marker names %s, which the plan in phase tree %s does not "
            "hold" % (tid, phase_tree))}
    if declared[0]["status"] != "in_progress":
        return {"bound": True, "error": (
            "task %s is %r in phase tree %s, not in_progress"
            % (tid, declared[0]["status"], phase_tree))}
    files = {k: [e for e in v if str(e.get("taskId")) == tid]
             for k, v in in_progress_task_map(phase_tree, manifest_rel).items()}
    files = {k: v for k, v in files.items() if v}
    outputs = [o for o in in_progress_outputs(phase_tree, manifest_rel)
               if str(o[1]) == tid]
    return {"bound": True, "taskId": tid, "phaseTree": phase_tree,
            "files": files, "outputs": outputs}


def task_covered_files(tree, manifest_rel, binding=None):
    """rel -> [{"taskId", ...}]: the files the work running in `tree` covers - the
    ONE reader the Edit arm (require-plan) and the shell-write arm
    (guard-secrets-read) both ask.

    A task tree is read through `task_binding` first, so its coverage is the
    bound task's files out of the PHASE tree's plan; reading the worktree's own
    copy of the shard instead sees the bound task still pending (nothing covered)
    and a long-stopped sibling still running (its files covered) - and two arms
    that read it differently disagree about the same file. A binding that cannot
    be proved covers NOTHING: the arms refuse on its `error` themselves, and an
    empty map is the loud direction for a caller that does not look.

    `binding` is the answer `task_binding` already gave this caller, passed back
    so the marker is not read twice in one decision."""
    if binding is None:
        binding = task_binding(tree, manifest_rel)
    if binding.get("error"):
        return {}
    if binding["bound"]:
        return binding["files"]
    return in_progress_task_map(tree, manifest_rel)


def task_covered_outputs(tree, manifest_rel, binding=None):
    """`[(pattern, taskId)]` - `task_covered_files`'s other half, for the same
    tree and by the same rule: the bound task's honoured output patterns out of
    the phase tree's plan, nothing for a binding that cannot be proved, and the
    running tasks' patterns in an ordinary tree."""
    if binding is None:
        binding = task_binding(tree, manifest_rel)
    if binding.get("error"):
        return []
    if binding["bound"]:
        return binding["outputs"]
    return in_progress_outputs(tree, manifest_rel)


def _declared_task_ids(manifest):
    """[{"taskId", "status"}] for every task of the assembled `manifest`."""
    out = []
    for phase in (manifest.get("phases") or []) if isinstance(manifest, dict) else []:
        for task in (phase.get("tasks") or []) if isinstance(phase, dict) else []:
            if isinstance(task, dict) and task.get("id"):
                out.append({"taskId": str(task["id"]),
                            "status": task.get("status")})
    return out


def _common_git_dir(root):
    dotgit = os.path.join(str(root), ".git")
    if os.path.isdir(dotgit):
        return dotgit
    admin = _admin_of_tree(root)
    if not admin:
        return ""
    try:
        with open(os.path.join(admin, "commondir"), "r", encoding="utf-8") as fh:
            common = fh.readline().strip()
    except (OSError, ValueError):
        return ""
    return common if os.path.isabs(common) else os.path.normpath(
        os.path.join(admin, common))


def bound_worktrees(phase_tree, every=False):
    """[{"taskId", "worktree"}] - the task worktrees whose marker names
    `phase_tree` as their phase tree - or, `every`, every task worktree of
    `phase_tree`'s repository whatever phase tree its marker names - in
    directory order. [] costs one stat for a repository with no linked
    worktree at all. A marker that cannot be read names no task and is
    skipped HERE; the tree it sits in fails loud itself through
    `task_binding` the moment anything is edited there."""
    common = _common_git_dir(phase_tree)
    base = os.path.join(common, "worktrees") if common else ""
    if not base or not os.path.isdir(base):
        return []
    out = []
    try:
        names = sorted(os.listdir(base))
    except OSError:
        return []
    for name in names:
        admin = os.path.join(base, name)
        rec, _why = _task_marker_at(admin)
        if rec is None or not isinstance(rec.get("phaseTree"), str) \
                or not (every or _same_tree(rec["phaseTree"], phase_tree)):
            continue
        try:
            with open(os.path.join(admin, "gitdir"), "r", encoding="utf-8") as fh:
                where = fh.readline().strip()
        except (OSError, ValueError):
            where = ""
        if where.endswith(".git"):
            where = os.path.dirname(where)
        out.append({"taskId": str(rec["taskId"]), "worktree": where or admin})
    return out


def state_dir(root, cfg):
    return root / (cfg.get("stateDir") or DEFAULTS["stateDir"])


def logs_dir(root, cfg):
    return root / (cfg.get("logsDir") or DEFAULTS["logsDir"])


# The name template of a session slot `guard-bash-writes` keeps, owned here so
# the writer and the commit check that reads its out-of-scope record resolve
# one name. The plugin sidecars share the prefix and hold another shape.
BASH_WRITES_STATE_FILE = "bash-writes-%s.json"


def out_of_scope_record(state):
    """The sorted union of the `outOfScope` lists every bash-write slot under
    `state` (a directory path) holds - the paths the guard refused as written
    outside every running task's scope.

    Empty when the directory, a slot or the key is absent or unreadable: that is
    the ordinary state, and a reader treats it as no corroboration rather than
    as a finding."""
    prefix, suffix = BASH_WRITES_STATE_FILE.split("%s")
    found = set()
    try:
        names = os.listdir(str(state))
    except OSError:
        return []
    for name in names:
        if not (name.startswith(prefix) and name.endswith(suffix)):
            continue
        try:
            with open(os.path.join(str(state), name), "r",
                      encoding="utf-8") as fh:
                data = json.load(fh)
        except (OSError, ValueError):
            continue
        if isinstance(data, dict) and isinstance(data.get("outOfScope"), list):
            found.update(p for p in data["outOfScope"] if isinstance(p, str))
    return sorted(found)


# --- the session's free-file slot ----------------------------------------------
# `trivialLineThreshold`'s allowance is ONE file per writer - the main loop, or
# one dispatched agent (`slot_key`) - whichever tool writes it. `require-plan.py` grades Edit/Write against it,
# `guard-secrets-read.py` grades a shell write against it and
# `guard-bash-writes.py` measures that shell write once it has landed, and the
# slot has one reader and one writer here so the hooks cannot disagree about
# which file a session has already spent it on - which is what they did while
# the shell half never read the slot at all.
TRIVIAL_SLOT = "plan-gate-%s.json"
_SLOT_UNSAFE = re.compile(r"[^A-Za-z0-9_.-]")
_SLOT_ID_MAX = 96


def _slot_path(state, session_id):
    """The slot's file. The session id is payload text, so it is reduced to a
    file-name-safe class and bounded before it names a file: a separator in
    it would otherwise place the slot outside the state directory."""
    sid = _SLOT_UNSAFE.sub("_", str(session_id or "no-session"))[:_SLOT_ID_MAX]
    return Path(state) / (TRIVIAL_SLOT % sid)


_SLOT_SESSION_KEEP = 48


def slot_key(data):
    """The name a free-file slot is kept under for the call in `data`.

    The main loop keeps the plain session id. A dispatched agent keeps its own:
    every subagent an orchestrator dispatches carries the SAME `session_id`, so
    a slot keyed by the session alone was spent by the first executor for every
    later one, and the refusal a later executor met named a file it never
    edited. The agent id is the attempt's identity - one dispatch, one id - and
    it is already in every payload, so no manifest is read to find it.

    The session part is cut so session plus agent fit `_SLOT_ID_MAX` whole; the
    agent part is `agent_of`'s, already bounded, so two agents of one long
    session are never folded onto one slot by the bound in `_slot_path`.
    Every hook that takes or reads the slot asks this one function."""
    sid = str((data or {}).get("session_id", "") or "no-session")
    if not is_subagent(data):
        return sid
    return "%s.%s" % (sid[:_SLOT_SESSION_KEEP], agent_of(data))


def slot_owner_of(data):
    """Who is taking a slot, and when: the record `take_trivial_slot` stores."""
    return {"agent": agent_of(data),
            "at": local_stamp()}


def slot_owner(state, key):
    """{"agent", "at"} recorded in the slot under `key`; both None for an absent
    slot, one taken without an owner, or one that cannot be read - an
    unrecorded spender is said as unrecorded, never guessed."""
    loaded = _slot_record(state, key)
    if loaded is None:
        return {"agent": None, "at": None}
    return {k: (loaded.get(k) if isinstance(loaded.get(k), str) else None)
            for k in ("agent", "at")}


SLOT_UNRECORDED_WHO = "an unrecorded writer"
SLOT_UNRECORDED_AT = "an unrecorded time"


def slot_spender_words(owner):
    """(who, when) in words for a `slot_owner` answer - the one spelling every
    refusal that names a slot's spender uses, the plan gate's and the shell
    guard's alike. An unrecorded half is said as unrecorded."""
    agent = owner.get("agent")
    if agent == MAIN_AGENT:
        who = "the main loop"
    elif agent in _session_agent_words():
        who = _session_spender_words(agent)
    else:
        who = "agent %s" % agent if agent else SLOT_UNRECORDED_WHO
    return who, owner.get("at") or SLOT_UNRECORDED_AT


def _session_spender_words(word):
    """A `session_agent` word said as what it is: a session the runner started,
    of that role - never `agent <word>`, which would read as a dispatched agent.
    A mark naming no role is said as a session of an unrecognised role."""
    if word == session_agent(UNKNOWN_WRITER_ROLE):
        return "a runner-started session of an unrecognised role"
    return "a runner-started %s session" % word[:-len("-session")]


def text_lines(text):
    """Lines in `text`; 0 for the empty string."""
    s = str(text)
    return 0 if s == "" else len(s.splitlines())


def text_char_lines(text):
    """`text`'s length in 200-character lines, rounded up."""
    return (len(str(text)) + 199) // 200


def text_magnitude(text):
    """The size `trivialLineThreshold` is compared against, for a body of
    text: max(lines, chars / 200, rounded up). One formula for both plan-gate
    halves - require-plan measures an edit's new text with it, and
    guard-secrets-read measures the content a shell write states - so a
    one-line blob and a long file count the same through either tool."""
    return max(text_lines(text), text_char_lines(text))


def change_magnitude(new, old):
    """The size of a change that replaces `old` text with `new`: the new
    text's `text_magnitude`, or the removed text's lines when more were taken
    away than put in - so a large deletion is not trivial either. require-plan
    sizes an Edit this way, and guard-bash-writes sizes the diff a shell write
    left behind this way, so the free-file limit means one thing after the
    fact as well as before it."""
    return max(text_magnitude(new), text_lines(old))


# What `trivial_slot` answers for a slot file that exists but names no file it
# can read. Not a path any tree holds, so it never matches a `rel` - the slot
# is spent, on a file nobody can name.
SLOT_UNREADABLE = "(an unreadable free-file slot)"


def trivial_slot(state, session_id):
    """The repo-relative files this session's free-file slot holds; [] while
    it is unspent.

    A SLOT FILE THAT EXISTS IS A SPENT SLOT, readable or not. One that cannot
    be parsed, or names no file, answers [SLOT_UNREADABLE]: spent on a file
    nobody can name, so the next uncovered file is graded. Reading it as
    unspent gave two verdicts by tool - an Edit was allowed as the first free
    file while a shell write, whose exclusive take then failed, was graded -
    and kept the door open for the rest of the session. Only an ABSENT file
    is unspent. `take_trivial_slot` publishes the file whole, so a reader
    never meets one half-written by a live writer; this answer is for a file
    damaged some other way."""
    path = _slot_path(state, session_id)
    try:
        if not path.exists():
            return []
    except Exception:
        return [SLOT_UNREADABLE]
    try:
        with open(path, "r", encoding="utf-8") as fh:
            loaded = json.load(fh)
        files = loaded.get("files") if isinstance(loaded, dict) else None
        named = [f for f in files or [] if isinstance(f, str)]
        return named or [SLOT_UNREADABLE]
    except Exception:
        return [SLOT_UNREADABLE]


def _slot_body(files, owner, confirmed=()):
    """The slot file's JSON: the files, who took it and when when known, and
    which of the files an edit that happened has confirmed (`confirm_trivial_slot`)."""
    body = {"files": list(files)}
    if isinstance(owner, dict):
        body.update((k, owner[k]) for k in ("agent", "at")
                    if isinstance(owner.get(k), str))
    if confirmed:
        body["confirmed"] = list(confirmed)
    return body


def _slot_record(state, session_id):
    """The slot file's parsed body, or None when absent or unreadable."""
    try:
        with open(_slot_path(state, session_id), "r", encoding="utf-8") as fh:
            loaded = json.load(fh)
    except Exception:
        return None
    return loaded if isinstance(loaded, dict) else None


def trivial_slot_confirmed(state, session_id, rel):
    """True when the slot names `rel` as confirmed: the edit that took it, or a
    later one of the same file, reached its PostToolUse - it happened.

    A TAKE IS NOT AN EDIT. The plan gate takes the slot at PreToolUse, before
    the tool runs, so the take alone proves only that a payload was graded -
    which an executor running the hook by hand to ask "would this pass" also
    does. A slot whose file is unconfirmed and unchanged is therefore no
    evidence that the file is being worked (require-plan's step 5 reads this,
    then `file_differs_from_head`). A slot written before this field existed
    reads as unconfirmed, the stricter direction: its file is graded as a
    fresh take, which a small edit passes."""
    loaded = _slot_record(state, session_id)
    confirmed = loaded.get("confirmed") if loaded is not None else None
    return isinstance(confirmed, list) and rel in confirmed


def confirm_trivial_slot(state, session_id, rel):
    """Record that an edit of `rel`, a file the slot already names, happened.

    -> True   recorded, or already recorded
       False  the slot does not name `rel` (absent, unreadable, another file):
              nothing is written, because a confirmation never takes a slot
       None   the slot could not be rewritten

    Rewritten whole through `atomic_write_text`, so a reader meets the old body
    or the new one and never a torn file. The slot file already exists, so a
    concurrent `take_trivial_slot` still loses its race: the exclusive take is
    against the NAME, which a replace never frees."""
    files = trivial_slot(state, session_id)
    if rel not in files:
        return False
    loaded = _slot_record(state, session_id) or {}
    confirmed = loaded.get("confirmed")
    confirmed = [f for f in confirmed if isinstance(f, str)] if isinstance(
        confirmed, list) else []
    if rel in confirmed:
        return True
    try:
        atomic_write_text(_slot_path(state, session_id), json.dumps(
            _slot_body(files, loaded, confirmed + [rel])))
    except Exception:
        return None
    return True


def file_differs_from_head(root, rel):
    """True when git lists `rel` (relative to `root`) as changed from HEAD -
    modified, staged, deleted, or untracked; False when it lists nothing, and
    False too when git cannot answer (no repository, no git, a timeout).

    The second witness that an edit of a slot's file happened, for a take
    whose PostToolUse never arrived (`trivial_slot_confirmed`). False on no
    answer is the stricter reading: the file is graded as a fresh take rather
    than allowed as already worked. What it cannot tell apart: an untracked
    or already-modified file the probe never touched reads as changed, so a
    file dirty before the session is taken as worked - the verdict the slot
    gave before an unconfirmed take was graded at all.

    `--literal-pathspecs`, so a name holding `*` or `[` is that one file, not
    a pattern. `subprocess` is imported inside, as `_ask_rev_parse` does: this
    is reached only for an unconfirmed slot's own file."""
    import subprocess
    try:
        done = subprocess.run(
            ["git", "--literal-pathspecs", "-C", str(root), "status",
             "--porcelain", "-z", "--untracked-files=all", "--", str(rel)],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            stdin=subprocess.DEVNULL, timeout=5)
    except Exception:
        return False
    return done.returncode == 0 and bool(done.stdout.strip(b"\0"))


def take_trivial_slot(state, session_id, files, owner=None, confirmed=False):
    """Take this session's slot (keyed by `slot_key`) for `files`, recording
    `owner` ({"agent", "at"}, see `slot_owner_of`) so a later refusal can name
    who spent it, and `files` as confirmed when `confirmed` - a take at
    PostToolUse, after the edit ran (`trivial_slot_confirmed`).

    -> True   taken
       False  another write took it first: the slot file already exists, so
              the loser re-reads the slot and is graded against it
       None   the slot could not be written at all

    PUBLISHED WHOLE. The JSON is written to a temp file in the state
    directory and `os.link`ed to the slot's name, which fails if the name
    exists - so two writers racing for an empty slot cannot both win, and no
    reader can ever see a slot file that is present but not yet written. An
    exclusive create followed by a write had the first property and not the
    second: a failed write left an empty slot file behind. A volume that
    refuses hard links falls back to exactly that create
    (`_take_slot_exclusive`), so a writable directory always takes the slot.

    NONE IS AN OPEN DOOR, and it is stated here because it is the cost of
    keeping state writes best-effort. With a state directory nobody can write,
    every slot reads as unspent, so EVERY uncovered file of the session is
    taken as its first free file and allowed - at the deny tier too, through
    either tool. A hook cannot refuse an edit for want of its own scratch
    space without making that scratch space a way to stop all work, so the
    door is accepted and named rather than closed.

    `tempfile` is imported here, not at module scope, for the reason
    `atomic_write_text` gives: every hook imports this module on every call,
    and this is reached only when a slot is taken."""
    import tempfile
    tmp = None
    try:
        ensure_local_dir(Path(state))
        fd, tmp = tempfile.mkstemp(dir=str(state), prefix="plan-gate-tmp-",
                                   suffix=".json")
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(_slot_body(files, owner,
                                 files if confirmed else ()), fh)
        try:
            os.link(tmp, str(_slot_path(state, session_id)))
        except FileExistsError:
            raise
        except OSError:
            return _take_slot_exclusive(state, session_id, files, owner,
                                        confirmed)
        return True
    except FileExistsError:
        return False
    except Exception:
        return None
    finally:
        if tmp is not None:
            try:
                os.unlink(tmp)
            except Exception:
                pass


def _take_slot_exclusive(state, session_id, files, owner=None,
                         confirmed=False):
    """`take_trivial_slot` on a volume that refuses hard links.

    FAT/exFAT, some SMB and FUSE mounts and some container bind mounts raise
    on `os.link` in a directory that is perfectly writable, and reading that
    as "the slot cannot be written" opened the door for every uncovered file
    of the session. So the slot is taken by an exclusive create instead: the
    race is still won once, and the cost is the property `os.link` bought - a
    write that fails after the create leaves a partial file, which
    `trivial_slot` reads as SLOT_UNREADABLE, a spent slot. That errs strict.
    None only when this create fails too."""
    try:
        fd = os.open(str(_slot_path(state, session_id)),
                     os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
    except FileExistsError:
        return False
    except Exception:
        return None
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(_slot_body(files, owner,
                                 files if confirmed else ()), fh)
        return True
    except Exception:
        return None


# --- usage / ledger -----------------------------------------------------------
def usage_cfg(cfg):
    """The merged `usage` block, defaults filled in. Never raises."""
    try:
        merged = copy.deepcopy(DEFAULTS["usage"])
        block = (cfg or {}).get("usage")
        if isinstance(block, dict):
            for k, v in block.items():
                if k == "pricing" and isinstance(v, dict):
                    merged["pricing"].update(copy.deepcopy(v))
                else:
                    merged[k] = copy.deepcopy(v)
        return merged
    except Exception:
        return copy.deepcopy(DEFAULTS["usage"])


def usage_enabled(cfg):
    try:
        return bool(usage_cfg(cfg).get("enabled", True))
    except Exception:
        return True


def ledger_dir(root, cfg):
    """Absolute path of the usage ledger directory (repo-relative in config).

    Deliberately NOT under `stateDir`: that tree is garbage-collected after 7 days
    by detect-plan-skip.py, and the ledger's scan cursors must outlive it or a lost
    cursor would re-scan from offset 0 and double-count."""
    return Path(root) / (usage_cfg(cfg).get("ledgerDir")
                         or DEFAULTS["usage"]["ledgerDir"])


# --- usage ledger ---------------------------------------------------------------
_LEDGER_LIB = {"tried": False, "mod": None}


def _ledger_lib():
    """usage_ledger.py, loaded once — the `_load_journal_lib` caching.

    Honest accounting: a hook process resolves an author once per run, so in
    production this cache saves almost nothing. What it buys is parity (the
    ledger module now has the same one-load seam the journal and areas modules
    have) and the selftests, which drive `_author` dozens of times and were
    re-executing a ~1800-line module on every call. None when it cannot be
    loaded — callers read that as "author attribution is off"."""
    if not _LEDGER_LIB["tried"]:
        _LEDGER_LIB["tried"] = True
        _LEDGER_LIB["mod"] = _load_scripts_module("usage_ledger",
                                                  "usage_ledger.py")
    return _LEDGER_LIB["mod"]


# --- journal ------------------------------------------------------------------
_JOURNAL_LIB = {"tried": False, "mod": None}


def _load_journal_lib():
    """audit-journal.py, loaded by path and cached — the same pattern as
    _load_lock_lib, and for the same reason: the journal's own module owns where a
    journal lives and what a row means, and a second copy of that rule in here is
    two implementations that can disagree. None when it cannot be loaded, which
    every caller reads as "there is no journal", because without that module
    nothing can write one."""
    if not _JOURNAL_LIB["tried"]:
        _JOURNAL_LIB["tried"] = True
        # `_journal_io.py`, not `audit-journal.py`: the one function this hook
        # asks for (`journal_dir`) moved down the graph when two modules that
        # are not commands needed the trail. This runs on every tool call, so
        # the argument parser and four subcommand bodies were cost with no
        # caller here — the same move `_load_lock_lib` makes above.
        _JOURNAL_LIB["mod"] = _load_scripts_module("audit_journal_io",
                                                   "_journal_io.py")
    return _JOURNAL_LIB["mod"]


def _journal_switch(cfg):
    """`journal.enabled` as written: True, False, or None when it is unset or
    not a bool (a non-bool is ignored, not trusted)."""
    try:
        block = (cfg or {}).get("journal")
        if isinstance(block, dict) and isinstance(block.get("enabled"), bool):
            return block["enabled"]
    except Exception:
        pass
    return None


def journal_enabled(cfg):
    """Whether the trail is kept at all - the rows the plugin's own verbs
    write. On unless `journal.enabled` is false. `_journal_io.enabled` is the
    same reading on the scripts side."""
    return _journal_switch(cfg) is not False


def journal_records_calls(cfg):
    """Whether journal-writes.py records each Edit and Bash call - its rows and
    the pre-image file it keeps per writer and target. Off unless
    `journal.enabled` is true: those files grew a project's state directory
    into gigabytes, and the verbs' own rows (`journal_enabled`) are what the
    drive reads."""
    return _journal_switch(cfg) is True


def journal_call_mode(cfg):
    """How journal-writes.py records a tool call's write of the plan or the
    config: "full" when `journal.enabled` is true (the field diff, the derived
    completion rows, the pre-image file per writer and target), "off" when it
    is false, and "light" when it is unset - one row naming the actor, whose
    state digest `append` takes, with no field diff and no pre-image of the
    plan, since those pre-images are what grew a state directory into
    gigabytes."""
    switch = _journal_switch(cfg)
    if switch is True:
        return "full"
    return "off" if switch is False else "light"


def journal_dir(root, cfg):
    """Absolute path of the journal directory, or None when there can be no
    journal (the module is unavailable). `journal.dir` when set, else
    `<manifest dir>/journal`."""
    mod = _load_journal_lib()
    if mod is None:
        return None
    try:
        return Path(mod.journal_dir(str(root), cfg or {}))
    except Exception:
        return None


def in_journal(root, cfg, path):
    """True when `path` (absolute or project-relative) is inside the journal.

    The journal is append-only: it is written by the plugin, never by hand, and
    this is what the edit guards ask before refusing a write to it."""
    try:
        d = journal_dir(root, cfg)
        if d is None:
            return False
        target = path if os.path.isabs(str(path)) else os.path.join(str(root), str(path))
        target = os.path.realpath(target)
        d = os.path.realpath(str(d))
        return target == d or target.startswith(d + os.sep)
    except Exception:
        return False


# --- policy -------------------------------------------------------------------
# The capability policy's defaults are NOT written out here, and they are no longer
# copied into DEFAULTS either. _policy.py owns the block — its shape, its resolution
# order and what "inert" means — and a second copy of the shipped values in this file
# is the drift this repository has already shipped once (`exemptGlobs` and
# `tddReminder.testGlobs` disagreeing about what a test file is). `policy_cfg` below
# delegates rather than merging by hand, and it re-derives the whole block from the
# project's RAW `policy` key, so a copy in DEFAULTS changed nothing any caller could
# observe. What it did change was the cost of importing this file: loading the module
# eagerly executed the scripts-side `_policy.py`, whose pinned preamble imports
# `_output`, which imports `ast` — a build-time dependency of the house-style lints,
# dragged onto the hot path of every hook. Exactly one hook consults a policy, on a
# matcher (Skill|Task|Agent|mcp__.*) that never coincides with an edit or a shell
# call, so the load is lazy and memoized like the ledger, journal and areas libs.
# If the module is missing there is no policy engine at all — which every reader
# treats as "allow", the same fail-open the rest of this file uses.
_POLICY_LIB = {"tried": False, "mod": None}


def policy_mod():
    """_policy.py, loaded once, or None when this install has no policy engine."""
    if not _POLICY_LIB["tried"]:
        _POLICY_LIB["tried"] = True
        _POLICY_LIB["mod"] = _load_scripts_module("audit_policy", "_policy.py")
    return _POLICY_LIB["mod"]


def policy_cfg(cfg):
    """The merged `policy` block, or None when there is no policy engine here.

    Delegates to `_policy.policy_cfg` for the same reason `journal_dir` delegates
    to audit-journal: the module that resolves a policy owns what an absent key
    means, and a second merge in this file would be free to disagree with it.
    """
    mod = policy_mod()
    if mod is None:
        return None
    try:
        return mod.policy_cfg(cfg or {})
    except Exception:
        return None


# --- areas --------------------------------------------------------------------
_AREAS_LIB = {"tried": False, "mod": None}


def _areas_lib():
    """_areas.py, loaded once — the same caching `_load_journal_lib` uses,
    and for the plainer reason: this sits behind a blocking guard, and executing a
    module per tool call to normalise a list of tags is work nobody asked for."""
    if not _AREAS_LIB["tried"]:
        _AREAS_LIB["tried"] = True
        _AREAS_LIB["mod"] = _load_scripts_module("audit_areas", "_areas.py")
    return _AREAS_LIB["mod"]


def active_area_tags(root, manifest_rel):
    """The `meta.areas` tags of phases whose area is live, in manifest order.

    This is what scopes a per-area policy rule. A hook is handed a tool name and
    nothing else — no directory, no file — so "this rule applies to the API area"
    can only mean "while the API area is being worked on". That is
    `_manifest_io.area_active`, and it is WIDER than the plan gate's evidence on
    purpose: a phase with work in flight, and also one only awaiting sign-off,
    whose review and fix runs still work in that area. The plan gate's denying
    tier is not held by the second kind; the area's rules are.

    Reads the ASSEMBLED manifest, which is load-bearing under the sharded layout —
    the index stubs carry no status, so a raw read would report nothing running and
    every area rule would be silently inert. Empty list on any error, which resolves
    to the policy without its area rules: fail-open, like everything else here.

    A phase carrying `mergedAt` is skipped before "running" is even asked, whatever
    its `status` still says: `close-phase.py` stamps `mergedAt` and never touches
    `status`, so a phase merged hours ago can still read `in_progress` and hold its
    area's policy open for ever. `_panel_policy._active_area_tags` asks the panel's
    preview the same question the same way — the two must move together, or the
    guard and the preview would disagree about which areas are live.
    """
    tags = []
    try:
        manifest = _load_manifest_assembled(Path(root) / manifest_rel)
        if not isinstance(manifest, dict):
            return tags
        areas = _areas_lib()
        mio = _load_scripts_module("_manifest_io", "_manifest_io.py")
        for phase in manifest.get("phases") or []:
            if not isinstance(phase, dict) or mio is None:
                continue
            running = mio.area_active(phase)
            if not running:
                continue
            of = areas.areas_of if areas is not None else _areas_of_fallback
            for tag in of(phase.get("area")):
                if tag not in tags:
                    tags.append(tag)
    except Exception:
        return tags
    return tags


def _areas_of_fallback(area):
    """`_areas.areas_of` when _areas.py cannot be loaded. Deliberately the
    same normalisation (trim, drop empties, dedupe) and nothing more — the module
    is the source of truth and this exists only so a missing file degrades to a
    plain reading of the tag rather than to no tags at all."""
    raw = [area] if isinstance(area, str) else (area if isinstance(area, list) else [])
    out = []
    for tag in raw:
        t = tag.strip() if isinstance(tag, str) else ""
        if t and t not in out:
            out.append(t)
    return out


# --- where a Bash command stands -------------------------------------------------
def command_clauses(cmd):
    """Split a shell command into clauses on `;`, `|`, `&`, NEWLINE, outside quotes.

    The newline was added as a separator, matching how a multi-line Bash block is
    actually written -- and its absence was this function's own documented
    defect surviving in the one spelling nobody had tried. Measured: the two
    lines below deny together and neither denies alone, while the same two joined
    with `;` are allowed. The evidence was being taken from two different
    commands and applied to the block as a whole.

    The inline-eval heuristics must judge each clause on its own facts:
    `x.py --selftest >/tmp/out; python3 -c "json.load(open('a.json'))"` is a
    redirect in one clause and an eval in another, and reading them as one
    command manufactured a deny neither clause earns (reproduced live).

    Deliberately simple, and FAIL-SAFE about its own limits: quote tracking
    covers '...', "..." and backslash escapes; when the quoting cannot be
    tracked (unbalanced at end of string) the WHOLE command is returned as one
    clause, so an unparseable command is judged exactly as strictly as before
    the split existed. A single-clause command comes back unchanged either way
    — the split can only narrow multi-clause false positives, never widen what
    one clause may do. Separators inside `$( )` are an accepted imprecision:
    full shell parsing is out of scope here (see the header's trade-off note),
    and each fragment is still judged by the same regexes.

    A LINE CONTINUATION IS NOT A SEPARATOR and needs no special case: the
    backslash branch above already consumes the character after it, so one
    ending a line eats its own newline and the two lines stay one clause.
    (Spelled without the character itself: in a non-raw docstring it would
    open an invalid escape sequence, which is a SyntaxWarning -- and the
    warning machinery pulls `warnings`, `linecache` and `tokenize` into a
    hook that must import fast, which is how `bench-hooks --gate` found it.)
    A newline inside quotes is likewise held together by the quote tracking, which
    is why the transport shape -- an interpreter invocation and a repo path both
    inside ONE quoted argument handed to another program -- is still refused.
    That one cannot be fixed by splitting: it needs knowing the text is an
    argument rather than a program, which is real shell parsing. Stated here
    rather than left to be rediscovered."""
    parts, buf, quote = [], [], None
    i, n = 0, len(cmd)
    while i < n:
        ch = cmd[i]
        if quote:
            buf.append(ch)
            if ch == "\\" and quote == '"' and i + 1 < n:
                buf.append(cmd[i + 1])
                i += 2
                continue
            if ch == quote:
                quote = None
        elif ch == "\\" and i + 1 < n:
            buf.append(ch)
            buf.append(cmd[i + 1])
            i += 2
            continue
        elif ch in ("'", '"'):
            quote = ch
            buf.append(ch)
        elif ch in (";", "|", "&", "\n", "\r"):
            if "".join(buf).strip():
                parts.append("".join(buf))
            buf = []
        else:
            buf.append(ch)
        i += 1
    if quote is not None:
        return [cmd]  # unbalanced quoting: unsure, so judge it as ONE clause
    if "".join(buf).strip():
        parts.append("".join(buf))
    return parts or [cmd]


_DIR_CHANGE_CLAUSE = re.compile(
    r"^\s*(cd|pushd|popd)(?:\s+(.*))?$", re.IGNORECASE)


_DQUOTE_ESCAPABLE = "$`\"\\"


def shell_words(text):
    """`text` split into the words the shell would hand a program, quotes
    removed, or None when a quote never closes.

    A backslash before whitespace or a quote keeps that character in its word,
    and inside double quotes one before `$`, a backtick, `"` or a backslash
    does the same - which is how a command handed to `bash -c "..."` spells a
    quote of its own. Other backslashes stay literal so a Windows path remains
    one word. No expansion is performed: a word carrying `$` keeps it, for
    `resolvable_destination` to read."""
    words, current, quote, has_word = [], [], None, False
    index = 0
    while index < len(text):
        ch = text[index]
        if quote == '"' and ch == "\\" and index + 1 < len(text) \
                and text[index + 1] in _DQUOTE_ESCAPABLE:
            current.append(text[index + 1])
            index += 2
            continue
        if quote:
            if ch == quote:
                quote = None
            else:
                current.append(ch)
        elif ch == "\\" and index + 1 < len(text) and (
                text[index + 1].isspace() or text[index + 1] in "'\""):
            current.append(text[index + 1])
            has_word = True
            index += 1
        elif ch in ("'", '"'):
            quote, has_word = ch, True
        elif ch.isspace():
            if has_word:
                words.append("".join(current))
            current, has_word = [], False
        else:
            current.append(ch)
            has_word = True
        index += 1
    if quote:
        return None
    if has_word:
        words.append("".join(current))
    return words


def effective_cwd(cmd, payload_cwd):
    """Where this command's shell is standing when its writes actually run.

    -> an absolute directory, or None when this cannot be said at all

    A RELATIVE WRITE TARGET IS A WORD ABOUT SOMEWHERE, AND "SOMEWHERE" WAS
    ALWAYS THE REPOSITORY ROOT in `guard-secrets-read` - never read from the
    payload and never read from the command. `sed -i 's/a/b/' notes.py` run from a directory
    outside the repository, or reached through `cd <elsewhere> &&`, named a
    repository-relative path that does not exist and was refused for plan
    coverage under that name, while the identical write spelled from inside
    the tree was refused correctly - one file, one command shape, two
    verdicts decided by where the shell happened to be standing. The payload
    already carries the shell's own starting point: `cwd`, the SESSION's
    directory and the same field `guard-bash-writes.directory_change_basis`
    reads for the same reason (a hook may not import a hook, so this is a
    second reading of the same field rather than a second field). A leading
    `cd`/`pushd` in the command text is the one thing that moves it before a
    write runs. The journal recorder and the history guard ask the same
    question to place a command in a working tree, which is why the answer
    lives here rather than in the guard that first needed it.

    NO PAYLOAD `cwd` AT ALL IS UNRESOLVABLE - not a silent fallback to this
    process's own directory or to the repository root. Either guess answers a
    question about the SHELL with an answer about something else, which is
    the same invented-target class `_resolve_write_expr` already refuses to
    commit for a bound name it cannot read.

    A DIRECTORY CHANGE THIS CANNOT READ ENDS THE WALK, for every write that
    follows it in the command. `cd`/`pushd` with anything but exactly one
    literal argument - balanced quotes or a backslash directly before
    whitespace may spell literal whitespace, but no expansion, substitution,
    glob or home shorthand is read - and `popd` (which needs a push stack this
    process never saw a matching `pushd` build) both leave the rest of the
    command standing somewhere this cannot name. That is not a second
    mechanism: it is the withdrawal `resolvable_destination` already makes
    for a mark in the target's OWN text, extended to the one case it was one
    short of - a plain word with nothing to resolve it against.

    ONE PASS, ACCUMULATING, over every non-heredoc clause in the command in the
    order it is written - not the directory change nearest a particular write's
    own clause. Data and interpreter bodies cannot move the parent shell, so
    they leave that walk. A shell body is unreadable: it may belong to a child
    process, or reach the current shell through an indirection such as `eval`.
    That uncertainty ends the walk rather than guessing either destination.
    This is coarser than a real shell, and coarser on purpose:
    `guard-secrets-read` reasons about the whole command for the shell-write
    grammars and clause-by-clause only for the eval heuristics, and a write's
    position relative to a `cd` is evidence read nowhere else in it. What this may not
    be is finer than it can prove, which is why one unreadable change stops
    the walk rather than being skipped past.

    NEVER REALPATH HERE. `guard-secrets-read._placed_target` joins this
    answer onto a relative write target and hands the join straight to
    `rel_path`, which
    compares it against `root` WITHOUT resolving either side - on purpose, so
    a relative target stays comparable to a relative task-file entry. A
    working directory quietly resolved through a symlink (`/tmp` ->
    `/private/tmp` on macOS, which is where a test fixture and a real
    session scratchpad both commonly live) would then compare a resolved
    path against an unresolved `root` and manufacture a `../../..` mismatch
    for a file that never left the tree. `within_root` is the one place
    symlinks get resolved, on both sides at once, and it is asked separately -
    this only normalises the arithmetic of `..` and `.`."""
    if not payload_cwd:
        return None
    current = str(payload_cwd)
    text, _code, shell = split_heredocs(cmd)
    if shell:
        return None
    for clause in command_clauses(text):
        # `eval` runs its argument in THIS shell, so a directory change inside
        # it moves every write after it, and is read exactly as a bare one is.
        # A shell's `-c` runs in a child, which moves nothing here.
        handed = _handed_command(shell_words(clause.strip()) or [])
        if handed is not None and handed[0] == "eval":
            current = effective_cwd(handed[1], current)
            if current is None:
                return None
            continue
        m = _DIR_CHANGE_CLAUSE.match(clause)
        if not m:
            continue
        verb = m.group(1).lower()
        if verb == "popd":
            return None
        raw = m.group(2) or ""
        words = shell_words(raw)
        # An escaping backslash that is itself escaped (`a\\ b`) is a literal
        # backslash and a word break to the shell, which `shell_words` reads as
        # one escaped blank; and `\-d` is the option `-d`, not a directory.
        # Neither has a target this can name.
        if words is None or "\\\\" in raw or any(w.startswith("\\-")
                                                 for w in words):
            return None
        args = [w for w in words if not w.startswith("-")]
        if len(args) != 1 or not resolvable_destination(args[0]):
            return None
        try:
            current = os.path.normpath(os.path.join(current, args[0]))
        except Exception:
            return None
    return current


# --- a Bash command's heredoc bodies: data, or text a machine will run --------
# WHY THIS IS HERE AND NOT IN A GUARD. Two guards in this directory have to
# answer the same question before they grade anything - `guard-secrets-read`
# (a commit message quoting `cat <key>` is prose, a `python3 - <<PY`
# body is a program) and `guard-history-rewrite` (which refused a command whose
# only act was to WRITE A FILE, because the file's content named a force push).
# A hook may not import another hook; `_config` is the only module all of them
# already load. So the answer lives once, here, and both guards call it. The
# alternative was a second copy in the second guard, which is how the two would
# drift into disagreeing about what a heredoc is.
#
# `.claude/hooks/require-claim-block.py` asks a narrower version of this question
# and keeps its OWN copy DELIBERATELY: it is this repository's configuration, the
# plugin is a product that ships without `.claude/` at all, and a config hook
# importing product internals inverts that dependency. Two homes on either side
# of a release boundary is a boundary; two homes inside this directory would just
# be a duplicate.
# `(?<!<)<<(?!<)`: a here-string (`sh <<<'EOF'`) is not a heredoc, and reading
# one as a heredoc dropped the lines after it - commands the shell runs - as a
# body nothing executes.
_HEREDOC_START = re.compile(
    r"(?<!<)<<(?!<)-?\s*(['\"]?)([A-Za-z_][A-Za-z0-9_]*)\1")
# The head of a heredoc line, when what it invokes reads its PROGRAM from stdin.
# `python3 - <<PY`, `python3 <<PY`, `node <<JS`, `bash -s <<EOF` are all the same
# capability as `python -c`, spelled differently; `git commit -F - <<MSG` and
# `cat <<EOF` are not, because the body is data those commands never execute.
#
# `/dev/stdin` IS THAT DASH WRITTEN OUT, and leaving it off made the classification
# depend on which of two identical spellings the operator typed: `python3 - <<PY`
# was graded as a program and `python3 /dev/stdin <<PY` fell through to the data
# bucket, where it left the scanned text entirely and no rule saw it at all. A body
# the guards cannot place is the one they must keep, so the spelling is named here
# rather than left to be discovered by whoever types it.
_STDIN_INTERP = re.compile(
    r"\b(?:python3?|python3\.\d+|node|nodejs|deno|bun|ruby|perl|php|bash|sh|zsh)\b"
    r"(?:\s+-[A-Za-z-]+)*\s*(?:-|/dev/stdin)?\s*$",
    re.IGNORECASE,
)
# The SHELL subset of the line above, tested first because `_STDIN_INTERP` holds
# for both and the two answers are not interchangeable. A body fed to
# `bash -s` is shell text and the shell-grammar rules must read it; a body fed to
# `python3 -` is a program in another language, where a shell READ VERB is a word
# inside a string and the interpreter arms are what grade it.
#
# THE NAMED PROGRAMS STAY `\b`-BOUNDED ONLY, ON PURPOSE - matched anywhere a
# word boundary allows, including a REDIRECT TARGET's own extension
# (`cat > probe.sh`). That is gh35's pinned case: narrowing it to the head's
# command-verb position would also narrow `guard-secrets-read`, which shares
# this classification, and the conservative direction for a secret-reading
# guard is to over-match, never under-match. The bare `.` added below carries
# no such history - nothing before it relied on a trailing, unanchored dot -
# so IT ALONE requires start-of-head or a real separator (the same class
# `_last_command` already splits a head's simple commands on) immediately
# before it: `git add .` ends in an argument, not the dot-source builtin, and
# reads as one without this anchor, grading an unrelated heredoc body as live
# shell it was never going to be.
_STDIN_SHELL = re.compile(
    r"(?:\b(?:bash|sh|zsh|source)\b|(?:^|[;&|(\n])\s*\.)"
    r"(?:\s+-[A-Za-z-]+)*\s*(?:-|/dev/stdin)?\s*$",
    re.IGNORECASE)


# A heredoc HEAD that runs a script FILE - `python3 x.py --technical - <<'EOF'`
# - hands the body to that script as its stdin, and that is data: the shape
# the base always allowed and the one the field report needed. It is the ONLY
# interpreter invocation `_head_runs_body` reads as not running the body, and
# only with no option before the script: every other spelling (`-`,
# `/dev/stdin`, an option value, a subcommand) may read its program from stdin.
_DATA_SCRIPT_EXTS = (
    (re.compile(r"^python(?:3(?:\.\d+)?)?$"), (".py",)),
    (re.compile(r"^(?:node|nodejs)$"), (".js", ".mjs", ".cjs")),
)
# Programs that run their argument as a command, for reading a heredoc HEAD:
# `env python3 -`, `sudo bash`, `xargs sh -c ...`, `timeout 5 python3 -`.
_HEAD_WRAPPERS = ("env", "sudo", "doas", "xargs", "timeout", "nice", "ionice",
                  "nohup", "command", "builtin", "exec", "time", "stdbuf", "chrt",
                  "setsid")
_SHELL_PROGRAMS = ("sh", "bash", "zsh", "dash", "ksh", "fish", "mksh", "ash",
                   "source", ".")
_ANY_INTERPRETER = re.compile(
    r"^(?:python(?:3(?:\.\d+)?)?|node|nodejs|deno|bun|ruby|perl|php|awk|gawk"
    r"|lua|tclsh|Rscript|osascript)$")
# A body the SHELL still expands: an unquoted delimiter leaves command
# substitution live, so the shell runs it before any consumer reads a byte.
_LIVE_SUBSTITUTION = re.compile(r"\$\(|`")
# Shell syntax in a heredoc head that can hand the body to something that runs
# it by a route no word of the head names: process substitution, command
# substitution.
_HEAD_INDIRECTION = re.compile(r"[<>]\(|\$\(|`")


def _program_of(word):
    """A word's program name: basename, quotes and `.exe` dropped."""
    name = str(word).strip("'\"").replace("\\", "/").rsplit("/", 1)[-1]
    return name[:-4] if name.lower().endswith(".exe") else name


def _plain_script_run(words):
    """Is `words` exactly `<python|node> <script file> [args...]`?

    No leading assignment, no option before the script, a script operand that
    is a real file name with that interpreter's extension - never `-`, a
    `/dev/` or `/proc/` path - and no word carrying a quote, an expansion or a
    redirection. That is the only invocation `_DATA_SCRIPT_EXTS` vouches for."""
    if len(words) < 2:
        return False
    if any(ch in w for w in words for ch in "'\"$`()<>"):
        return False
    program, script = _program_of(words[0]), words[1]
    if script.startswith("-") or script.startswith(("/dev/", "/proc/")):
        return False
    for pattern, exts in _DATA_SCRIPT_EXTS:
        if pattern.match(program):
            return script.lower().endswith(exts)
    return False


def _last_command(text):
    """The words of the last simple command in `text` (after `;` `&` `|` `(`)."""
    return re.split(r"[;&|(\n]", text)[-1].split()


def is_interpreter(word):
    """Whether `word` names an interpreter that runs a program it is handed."""
    return bool(_ANY_INTERPRETER.match(_program_of(word)))


def is_shell(word):
    """Whether `word` names a shell program."""
    return _program_of(word) in _SHELL_PROGRAMS


def program_name(word):
    """The program a command word runs, as the readers here compare it:
    basename, quotes and `.exe` dropped."""
    return _program_of(word)


# Per interpreter family: the flags that hand it its program inline (or name
# a module to run), and the options that take a separate value, so the value
# is not read as the script. Unknown options do not name a program, and `--`
# makes the following word the script.
_OWN_PROGRAM = (
    (re.compile(r"^python(?:3(?:\.\d+)?)?$"), ("-c", "-m"), ("-W", "-X", "-Q"),
     ("-B", "-E", "-I", "-O", "-OO", "-q", "-s", "-S", "-u", "-v", "-x")),
    (re.compile(r"^(?:node|nodejs)$"), ("-e", "-p", "--eval", "--print"),
     ("-r", "--require", "--import", "--loader", "--experimental-loader"),
     ("--no-warnings", "--trace-warnings")),
    (re.compile(r"^ruby$"), ("-e",), ("-r", "-I", "-C", "-E"),
     ("-a", "-c", "-d", "-l", "-n", "-p", "-v", "-w")),
    (re.compile(r"^perl$"), ("-e", "-E"), ("-I", "-M", "-m"),
     ("-c", "-d", "-n", "-p", "-s", "-v", "-w")),
    (re.compile(r"^php$"), ("-r",), ("-c", "-d"), ("-n", "-v")),
)
_SCRIPT_EXTS = (".py", ".js", ".mjs", ".cjs", ".ts", ".rb", ".pl", ".pm",
                ".php")


def runs_own_program(words):
    """Whether an interpreter's words already name the program it runs - a
    script file, or code handed to it by its own inline flag - so what arrives
    on its stdin is input. Decided per interpreter: `perl -c` compiles stdin
    and `python -E` is not a program flag, so neither counts."""
    program = _program_of(words[0]) if words else ""
    for pattern, inline, takes_value, no_value in _OWN_PROGRAM:
        if not pattern.match(program):
            continue
        skip = False
        for index, word in enumerate(words[1:], 1):
            if skip:
                skip = False
                continue
            if word == "--":
                if index + 1 >= len(words):
                    return False
                script = words[index + 1]
                return (not any(ch in script for ch in "'\"$`()<>*?[")
                        and script.lower().endswith(_SCRIPT_EXTS))
            if word == "-" or any(ch in word for ch in "'\"$`()<>*?["):
                return False
            if word in inline:
                return True
            if word in takes_value:
                skip = True
                continue
            if word in no_value:
                continue
            if word.startswith("-"):
                return False
            return word.lower().endswith(_SCRIPT_EXTS)
        return False
    return False


# A shell variable assignment, `NAME=value`, as one of a command's words.
_ASSIGNMENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")

_WRAPPER_VALUE_OPTIONS = {
    "sudo": ("-u", "-g", "-h", "-p", "-r", "-t", "-C", "--user", "--group",
             "--host", "--prompt", "--role", "--type", "--close-from", "-a"),
    "doas": ("-u", "-C", "--user", "--config", "-a"),
    "env": ("-C", "-u", "--chdir", "--unset"),
    "xargs": ("-E", "-I", "-i", "-L", "-n", "-P", "-s", "-S", "-a",
              "--max-args",
              "--max-procs", "--max-chars", "--arg-file"),
    "timeout": ("-k", "-s", "--kill-after", "--signal"),
    "time": ("-f",),
    "nice": ("-n", "--adjustment"),
    "ionice": ("-c", "-n", "--class", "--classdata"),
    "stdbuf": ("-i", "-o", "-e", "--input", "--output", "--error"),
    "chrt": ("-T", "-P", "-D", "--runtime", "--period", "--deadline"),
    "exec": ("-a",),
}


def _wrapper_rest(name, words):
    """The command past one known wrapper, or None when parsing is uncertain."""
    index, operand = 0, name in ("timeout", "chrt")
    value_options = _WRAPPER_VALUE_OPTIONS.get(name, ())
    while index < len(words):
        word = words[index]
        if word == "--":
            return words[index + 1:]
        if name in ("env", "sudo", "time") and _ASSIGNMENT.match(word):
            index += 1
            continue
        if name == "xargs" and word == "-i":
            return None
        if word in value_options:
            if index + 1 >= len(words):
                return None
            index += 2
            continue
        if any(word.startswith(option + "=") for option in value_options
               if option.startswith("--")):
            index += 1
            continue
        if word.startswith("-"):
            if word in ("-0", "-a", "-b", "-f", "-i", "-l", "-n", "-p", "-s",
                        "-v", "-w", "-x", "--preserve-status", "--foreground",
                        "--verbose", "--help", "--version"):
                index += 1
                continue
            return None
        if operand:
            operand = False
            index += 1
            continue
        return words[index:]
    return []


def _wrapper_fallback(words):
    """Conservative wrapper reading through options, assignments and wrappers."""
    words = list(words)
    while words:
        while words and (words[0].startswith("-") or words[0].isdigit()):
            words = words[1:]
        while words and _ASSIGNMENT.match(words[0]):
            words = words[1:]
        if words and _program_of(words[0]) in _HEAD_WRAPPERS:
            words = words[1:]
            continue
        return words
    return []


def program_candidates(words):
    """(words past the prefix, the words that may be the program run).

    One command's words with leading assignments and wrappers that run their
    argument (`env`, `sudo`, `timeout 5`, ...) stepped over. An exact parse
    narrows the command position, while the conservative reading keeps every
    word that can remain after wrapper prefixes as a candidate."""
    words = list(words)
    fallback_candidates = []
    while words and _ASSIGNMENT.match(words[0]):
        words = words[1:]
    while words and _program_of(words[0]) in _HEAD_WRAPPERS:
        fallback = _wrapper_fallback(words[1:])
        rest = _wrapper_rest(_program_of(words[0]), words[1:])
        if rest is None:
            # The floor words an exact outer wrapper already collected stay
            # candidates beside this one's fallback: an option VALUE that names
            # an interpreter is still a word the command may run.
            return (fallback, fallback + fallback_candidates)
        fallback_candidates.extend(fallback)
        words = rest
    candidates = words[:1] if words else []
    return (words, candidates + fallback_candidates)


# The copying programs, each with the options that take a SEPARATE value, so the
# value is not read as an operand. `-t`/`--target-directory` names the
# destination outright and is read for its value rather than skipped.
_COPY_VALUE_OPTIONS = {
    "cp": ("-S", "--suffix"),
    "mv": ("-S", "--suffix"),
    "ln": ("-S", "--suffix"),
    "install": ("-m", "--mode", "-o", "--owner", "-g", "--group", "-S",
                "--suffix", "--strip-program"),
}


# What makes `cp` copy a directory whole rather than refuse it.
_COPY_RECURSIVE_LONG = ("--recursive", "--archive")
_COPY_RECURSIVE_SHORT = "rRa"
# BSD cp - the one macOS and the BSDs ship - copies a source SPELLED WITH A
# TRAILING SLASH as its contents: `cp -r src/ lib` into an existing `lib`
# writes `lib/k.py`, where GNU cp writes `lib/src/k.py`. The guard runs on the
# machine that runs the command, so it reads the cp that machine has; a test
# may set this to read the other one.
CP_SLASH_COPIES_CONTENTS = sys.platform.startswith(
    ("darwin", "freebsd", "openbsd", "netbsd", "dragonfly"))


def copy_destinations(words, is_dir=None, files_of=None):
    """Where one command's copying program puts its bytes: `[path, ...]`.

    THE ONE READER, asked by both shell-write guards: the plan gate's
    PreToolUse reading in `guard-secrets-read`, which hands it the disk as it
    stands before the command (`is_dir`, `files_of`), and `guard-bash-writes`'
    attribution of a write that already landed, which cannot see that disk any
    more and takes both landings the words allow. They read one command at two
    moments, so what agrees is the OUTCOME - every file the command landed is
    one the plan gate graded and one the attribution names - and
    test_guard_bash_writes' (ca) cases run real copies to hold that.

    [] when the program is not one that copies (`cp`, `mv`, `ln`, `install`,
    `tee`), or when it writes no file (`install -d` makes directories); None
    when it is one and its destination cannot be read - a missing operand, an
    option with no value, no words at all. The program is found past
    assignments and wrappers by `program_candidates`, so `sudo mv a b` is read
    as `mv a b` is.

    The last operand, or - when it is spelled as a directory (a trailing
    slash), when more than one source precedes it, when `-t` names the
    directory, or when `is_dir` says the last operand is a directory that
    exists - each source's name inside that directory. `-T`
    (`--no-target-directory`) makes the last operand the file written whatever
    is on the disk. With no `is_dir` nothing is known about the disk and a
    slashless last operand is the file it names.

    A DIRECTORY COPIED WHOLE WRITES EVERY FILE IN IT. `mv` of a directory, and
    `cp` under `-r`, `-R`, `-a` or their long names, land each file of the
    source under the destination; `files_of`, asked of a source and the
    destination it lands as, lists them - or answers None, and the destination
    is the one word written. A trailing slash on a whole copy's single
    destination does not make that directory exist: when `is_dir` says it is
    none, the copy creates the name and lands as it.

    A path is returned as typed; whether it can be placed is
    `resolvable_destination`'s question, asked by the caller."""
    if words is None:
        return None
    rest, _candidates = program_candidates(words)
    if not rest:
        return []
    program = _program_of(rest[0])
    args = list(rest[1:])
    if program == "tee":
        return [w for w in args if not w.startswith("-")]
    takes = _COPY_VALUE_OPTIONS.get(program)
    if takes is None:
        return []
    operands, directory, as_file, index = [], None, False, 0
    whole = program == "mv"
    while index < len(args):
        word = args[index]
        short = word.startswith("-") and not word.startswith("--")
        if word == "--":
            operands.extend(args[index + 1:])
            break
        if program == "cp" and (word in _COPY_RECURSIVE_LONG or (
                short and any(ch in word[1:] for ch in _COPY_RECURSIVE_SHORT))):
            whole = True
        if word in ("-t", "--target-directory"):
            if index + 1 >= len(args):
                return None
            directory = args[index + 1]
            index += 2
            continue
        if word.startswith("--target-directory="):
            directory = word.split("=", 1)[1]
        elif word == "--no-target-directory" or (short and "T" in word[1:]):
            as_file = True
        elif program == "install" and word in ("-d", "--directory"):
            return []
        elif word in takes:
            if index + 1 >= len(args):
                return None
            index += 1
        elif not (word.startswith("-") and len(word) > 1):
            operands.append(word)
        index += 1
    if directory is not None:
        sources = operands
    elif len(operands) < 2:
        return None
    elif len(operands) == 2 and (as_file or _lands_as_named(
            operands[1], whole, is_dir)):
        directory, sources = None, operands[:1]
    else:
        directory, sources = operands[-1], operands[:-1]
    if directory is None:
        landed = [(operands[1].rstrip("/\\") or operands[1], operands[0])]
    else:
        base = directory.rstrip("/\\")
        landed = [(base if _copies_contents(program, whole, s) else
                   "%s/%s" % (base, s.replace("\\", "/").rstrip("/")
                              .rsplit("/", 1)[-1]), s) for s in sources]
    out = []
    for dest, source in landed:
        inside = (files_of(source, dest) if whole and files_of is not None
                  else None)
        out.extend([dest] if inside is None else
                   ["%s/%s" % (dest.rstrip("/\\"), rel) for rel in inside])
    return out


def _copies_contents(program, whole, source):
    """True when a whole `cp` of `source` into a directory lands the source's
    CONTENTS there rather than the source under its own name: BSD cp does that
    for a source spelled with a trailing slash (`CP_SLASH_COPIES_CONTENTS`)."""
    return (program == "cp" and whole and CP_SLASH_COPIES_CONTENTS
            and source.endswith(("/", "\\")) and source.rstrip("/\\") != "")


def _lands_as_named(last, whole, is_dir):
    """True when a two-operand copy writes its last operand `last` itself
    rather than a file inside it: a slashless name that is no directory, or
    - for a whole copy - a slash-ended one `is_dir` says is no directory."""
    if is_dir is not None and is_dir(last):
        return False
    if not last.endswith(("/", "\\")):
        return True
    return whole and is_dir is not None


def leading_assignments(words):
    """The `NAME=value` words one command's `words` set for its program: the
    ones ahead of it, bare (`A=1 git diff`) or through a wrapper that takes
    them (`env A=1 git diff`, `sudo A=1 ...`), in the order written.

    An assignment there is environment the program reads, and a program can
    run what it reads - git runs `GIT_EDITOR`, `GIT_EXTERNAL_DIFF` and a
    `core.editor` carried in `GIT_CONFIG_PARAMETERS` - so a reader deciding a
    quoted word is mere text asks this first. The words are those
    `program_candidates` steps over, so the two never disagree about where the
    program starts."""
    rest, _candidates = program_candidates(words)
    prefix = list(words)[:len(words) - len(rest)]
    return [w for w in prefix if _ASSIGNMENT.match(w)]


# A shell's options that take a separate value, so the value is not read as
# the script operand that ends the option list.
_SHELL_VALUE_OPTIONS = ("-o", "+o", "-O", "+O", "--rcfile", "--init-file")


def _handed_command(words):
    """("eval" | "shell", the command it runs) when one command's `words` hand
    a command to `eval` or to a shell's `-c`, else None.

    The program is found past assignments and wrappers by `program_candidates`,
    so `sudo bash -c` and `env A=1 sh -c` are read as `bash -c` is. A shell
    takes its command from the first operand after its options once `c` is in
    any short-option cluster (`-c`, `-lc`, `-ec`); an operand before that is a
    script run, whose own `-c` is the script's business. `eval` joins its
    arguments with a blank and runs the result, as the shell does."""
    rest, _candidates = program_candidates(words)
    if not rest:
        return None
    program = _program_of(rest[0])
    if program == "eval":
        args = rest[1:]
        if args and args[0] == "--":
            args = args[1:]
        return ("eval", " ".join(args)) if args else None
    if program not in _SHELL_PROGRAMS or program in ("source", "."):
        return None
    flagged, index = False, 1
    while index < len(rest):
        word = rest[index]
        if word == "--":
            index += 1
            break
        if word in _SHELL_VALUE_OPTIONS:
            index += 2
            continue
        if word.startswith("--"):
            index += 1
            continue
        if len(word) > 1 and word[0] in "-+":
            if word[0] == "-" and "c" in word[1:]:
                flagged = True
            index += 1
            continue
        break
    if not flagged or index >= len(rest):
        return None
    return ("shell", rest[index])


def handed_commands(text):
    """Every command `text` hands to `eval` or to a shell's `-c` as an
    ARGUMENT, one per clause that does, in command order.

    Such a command is text to every reader of the outer command - a quoted
    word - and a command to the shell that runs it, so a guard that grades
    what a command DOES reads it again as a command of its own. One level:
    a handed command that hands another is the caller's to read again, with
    whatever bound it keeps. A clause whose quoting never closes hands
    nothing this can read."""
    out = []
    for clause in command_clauses(join_continuations(text or "")):
        handed = _handed_command(shell_words(clause.strip()) or [])
        if handed is not None and handed[1].strip():
            out.append(handed[1])
    return out


def _head_runs_body(head):
    """"shell", "code" or None: what the heredoc HEAD itself does with the body.

    The two patterns below the marker regex answer the spellings they know; this
    answers by the program in command position of the head's last command, past
    any wrapper that runs its argument, so `env python3 -W ignore -`,
    `sudo -u x bash` and `bash <(cat)` are graded rather than dropped. A shell
    is shell whatever its operands - a script reading its stdin is one `read`
    and `eval` from running it. An interpreter is code unless it is a plain
    script run. Process or command substitution anywhere in the head is shell.
    None means no word of the head is a program that could run the body."""
    if _HEAD_INDIRECTION.search(head):
        return "shell"
    words, candidates = program_candidates(_last_command(head))
    for word in candidates:
        program = _program_of(word)
        if program in _SHELL_PROGRAMS:
            return "shell"
        if _ANY_INTERPRETER.match(program):
            at = words.index(word) if word in words else None
            return (None if at is not None and _plain_script_run(words[at:])
                    else "code")
    return None


def join_continuations(text):
    """`text` with every backslash-newline outside single quotes removed - what
    the shell does before it reads a word.

    A line continuation is not a separator: `git`, a backslash ending the
    line, then `stash` on the next is ONE command, and a reader that kept the
    escaped newline as a boundary read two. Inside double quotes the pair is
    removed too (POSIX); inside single quotes it is literal. Any other
    backslash is kept with the character it escapes.

    A COMMENT RUNS TO THE END OF ITS LINE and is copied through untouched: an
    unquoted `#` that starts a word opens it, and a backslash at its end does
    NOT continue the line - bash runs the next line as a command of its own, so
    joining it would make that command an argument of the one before.

    WHETHER `#` STARTS A WORD is read from the word being assembled, not from
    the raw character before it: a removed continuation leaves the word it
    interrupted open (`x`, backslash-newline, `#y` is the one word `x#y`), and
    an escaped blank belongs to its word. `at_start` carries that fact."""
    out, quote, i, n = [], None, 0, len(text or "")
    text = text or ""
    at_start = True
    while i < n:
        ch = text[i]
        if quote is None and ch == "#" and at_start:
            end = text.find("\n", i)
            end = n if end < 0 else end
            out.append(text[i:end])
            i = end
            continue
        if quote == "'":
            out.append(ch)
            if ch == "'":
                quote = None
            i += 1
            continue
        if ch == "\\" and i + 1 < n:
            if text[i + 1] == "\n":
                i += 2
                continue
            out.append(text[i:i + 2])
            at_start = False
            i += 2
            continue
        if ch == '"':
            quote = None if quote == '"' else '"'
        elif ch == "'" and quote is None:
            quote = "'"
        at_start = quote is None and ch in " \t\n;&|()<>"
        out.append(ch)
        i += 1
    return "".join(out)


def _scan_quotes(text, stack, stop_at_marker=False):
    """(marker match or None, the quoting open after the scan) for `text`.

    `stack` is the quoting open when `text` begins, as a tuple of "'", '"' and
    "(" - the last one is innermost. A `$(` opens a context where the shell
    reads commands again, inside double quotes too, so a heredoc there is a
    heredoc: `-m "$(cat <<'EOF' ... EOF\n)"` is the house commit-message form.
    A backslash outside single quotes escapes the next character. With
    `stop_at_marker`, the scan stops at the first `<<` marker read where the
    shell reads one, and the quoting returned is the one open at that point."""
    stack, i, n = list(stack), 0, len(text)
    while i < n:
        ch, top = text[i], (stack[-1] if stack else None)
        if top == "'":
            if ch == "'":
                stack.pop()
        elif ch == "\\":
            i += 1
        elif text.startswith("$(", i):
            stack.append("(")
            i += 1
        elif top == '"':
            if ch == '"':
                stack.pop()
        elif ch in "'\"":
            stack.append(ch)
        elif ch == "(" and top == "(":
            stack.append("(")
        elif ch == ")" and top == "(":
            stack.pop()
        elif stop_at_marker and ch == "<":
            m = _HEREDOC_START.match(text, i)
            if m:
                return m, tuple(stack)
        i += 1
    return None, tuple(stack)


def _unquoted_heredoc_start(line, stack):
    """(match, quoting open after it) for the first heredoc marker in `line` that
    the shell reads as one - outside quotes, `stack` being the quoting open when
    the line began. A `<<` inside a quoted string is text: reading it as a marker
    took the lines after it, up to any line spelling the would-be delimiter, for
    a body and dropped them, commands included."""
    return _scan_quotes(line, stack, stop_at_marker=True)


def _quote_after(text, stack):
    """The quoting open at the end of `text`, starting from `stack`."""
    return _scan_quotes(text, stack)[1]


# Environment variables that make an interpreter read code from somewhere a
# plain script run does not name - a preload, an inspect prompt on stdin, extra
# options. A command that assigns one anywhere is not a plain script run.
_INTERP_ENV_OPTION = re.compile(
    r"\b(?:NODE_OPTIONS|PYTHONINSPECT|PYTHONSTARTUP|PERL5OPT|RUBYOPT)\s*=")


def _pipes_to_script_run(tail, cmd):
    """Is the far side of the ONE pipe in a heredoc line's `tail` a plain script
    run (`python3 x.py -`), with nothing piped on after it? That is the same
    invocation `_head_runs_body` reads as data when it is the heredoc's own head,
    so the body handed to it by a pipe is read by the same rule.

    The two holes that got an earlier far-side reading removed stay shut: a
    second pipe (a later stage that may run what the script prints), `||` or
    `|&` keeps the body, and so does an interpreter option assigned anywhere in
    `cmd` (`export NODE_OPTIONS='-r /dev/stdin'; ... | node e.js`)."""
    if "||" in tail or "|&" in tail or tail.count("|") != 1:
        return False
    if _INTERP_ENV_OPTION.search(cmd or ""):
        return False
    far = re.split(r"[;&\n]", tail.split("|", 1)[1])[0]
    return _plain_script_run(far.split())


def split_heredocs(cmd, pipe_data=False):
    """(text without heredoc bodies, bodies that are CODE, bodies that are SHELL).

    Found while committing a fix to `guard-secrets-read`: the guard refused
    its own commit, because the message DESCRIBED the write forms it had just
    learned and every branch there scans the whole command text. Probing that
    turned up the mirror defect -- `python3 - <<'PY'` performs exactly what
    `python3 -c` does and walked straight through, because the pattern knew the
    `-c` SPELLING rather than the capability. One root, two directions.

    So the body is separated from the text and handed back only when something
    RUNS it. Prose on its way into a file stops being read as code; a heredoc fed
    to python or node starts being read as the code it is.

    THIS SPLIT THAT ONE BUCKET IN TWO, because "is this code" was never the whole
    question: the LANGUAGE the body is code IN decides which rules may read it. A
    body fed to `bash -s` is shell text; a body fed to `python3 -` is a program in
    a language where a shell read verb is an ordinary word. Both used to arrive in
    one list, so the shell-grammar rules read Python source and refused a write
    whose payload was an English sentence quoting a command.

    A THIRD CLASSIFICATION, and it is the one that keeps this a narrowing. A body
    the consumer does not execute is DATA and leaves -- unless the head line pipes
    it onward, in which case it is kept as shell. (An allow-list reading of the
    far side was tried and removed: each one missed a spelling that runs the
    body.) The one exception is no list, and a guard opts in to it with
    `pipe_data`: a quoted-delimiter body that `cat` pipes to a PLAIN SCRIPT RUN,
    with nothing piped on after it, is data by the very rule that makes
    `python3 x.py - <<'EOF'` data as a head (`_pipes_to_script_run`). The
    history guard opts in - its question is which git commands run, and prose
    handed to a script runs none. The secrets guard does not: it keeps the
    stricter reading, and a secret path in such a body is still a read there.
    The head is read by program too (`_head_runs_body`), so a wrapper or an
    option in front of an interpreter does not turn its program into data.

    A MARKER COUNTS ONLY OUTSIDE QUOTES, as the shell reads it, with the quote
    state carried across lines: a `<<` inside a quoted string opens nothing, and
    reading it as a marker dropped every line up to one spelling the would-be
    delimiter, commands included.
    `cat <<EOF | bash` really is a way to run a command; `cat <<'EOF' | python3
    x.py -` is an outcome handed to a script, and refusing its prose for naming
    a rule was the guard firing on a sentence.

    AN UNQUOTED DELIMITER KEEPS THE SHELL IN THE BODY. With `<<EOF` rather than
    `<<'EOF'` the shell performs command substitution inside the body before
    any consumer reads it, so `$(...)` or a backquote there is a command that
    runs whatever the body's destination - a file, a script's stdin. Such a
    body is kept as shell rather than dropped as data; quoting the delimiter is
    what makes the same bytes inert text.

    Fail-safe about its own limits: a heredoc whose terminator never arrives is
    left in the text, so an unparseable command is judged exactly as strictly as
    before this existed. The pipe is read on the heredoc's own line only; a
    heredoc line that ends in a backslash continues somewhere this does not
    read, so its body is kept as shell.
    """
    if "<<" not in (cmd or ""):
        return (cmd or ""), [], []
    lines = (cmd or "").split("\n")
    kept, code, shell, i, quote = [], [], [], 0, ()
    while i < len(lines):
        line = lines[i]
        m, after = _unquoted_heredoc_start(line, quote)
        if not m:
            kept.append(line)
            quote = after
            i += 1
            continue
        delim = m.group(2)
        # Look for the terminator before consuming anything: without one there is
        # no body to separate, only a line that happens to contain `<<`.
        end = None
        for j in range(i + 1, len(lines)):
            if lines[j].strip() == delim:
                end = j
                break
        if end is None:
            kept.append(line)
            quote = _quote_after(line, quote)
            i += 1
            continue
        head = line[:m.start()].strip()
        tail = line[m.end():]
        quote = _quote_after(tail, after)
        # THE REST OF THE HEAD LINE IS COMMAND TEXT, and it was dropped with
        # the body: `cat <<'EOF' && git stash` kept only `cat`, so whatever
        # followed the marker on its own line was invisible to every rule.
        kept.append(line[:m.start()] + " " + tail)
        body = "\n".join(lines[i + 1:end])
        live = not m.group(1) and _LIVE_SUBSTITUTION.search(body)
        runs = _head_runs_body(head)
        if _STDIN_SHELL.search(head) or runs == "shell":
            shell.append(body)
        elif _STDIN_INTERP.search(head) or runs == "code":
            code.append(body)
        elif tail.rstrip().endswith("\\"):
            shell.append(body)     # the line continues; its far side is unread
        elif "|" in tail:
            # Only `cat` is vouched for as passing the body on unchanged: any
            # other head may run it (awk's system()) or hand it elsewhere.
            if (not pipe_data or live or not m.group(1)
                    or head.split() != ["cat"]
                    or not _pipes_to_script_run(tail, cmd)):
                shell.append(body)  # what the far side does with it is unread
        elif live:
            shell.append(body)
        i = end + 1
    return "\n".join(kept), code, shell


def runnable_text(cmd, pipe_data=False):
    """The command with only the spans nothing executes removed.

    Everything a machine will run in SOME language: the text, shell bodies and
    interpreter bodies. For a rule that is about a CAPABILITY rather than about
    shell grammar -- writing a file, reaching the environment, rewriting history
    -- where the interpreter body is still evidence and dropping it would open a
    hole. Only the data body leaves.

    This is the view a guard wants when it asks "what does this command DO": the
    body of `cat > probe.py <<'PY'` is on its way into a file and the guard that
    read it as a command refused a write, while `python3 - <<'PY'` and
    `cat <<'EOF' | bash` keep every byte they are graded on. `pipe_data` is
    `split_heredocs`' own: a guard opts in to reading a quoted body piped to a
    plain script run as data.
    """
    text, code, shell = split_heredocs(cmd, pipe_data)
    return "\n".join([text] + shell + code)


# --- the house-form lift: one body every guard may read as data ---------------
# WHY ONE TRANSFORM AND NOT A READING. Every guard above grades a heredoc body
# by `split_heredocs`, and a body inside a `$( )` is graded as shell there - so
# the commit message, task description or PR body an agent writes in the house
# template, `-m "$(cat <<'EOF'` ... `EOF` `)"`, was refused whenever its prose
# named a command. Widening that reading was tried, more than once, and each
# widening opened a route the shell runs that the reading called data. So the
# reading stays exactly as it is, and this function runs before it in every
# guard: it removes a body only when the whole command is one it can prove
# stores that body as text, and returns every other command byte for byte.
#
# THE ONE TABLE OF SINKS. A program, the verb that stores text, and the options
# whose value is that text. Nothing outside it is lifted, however harmless it
# looks: `gh pr comment`, `git notes` and an `--option=value` spelling stay with
# the reading every guard already had.
_HOUSE_SINKS = (
    ("git", "commit", ("-m", "-F", "--message")),
    ("git", "tag", ("-m",)),
    ("gh", "pr create", ("--body", "--title")),
    ("gh", "pr edit", ("--body", "--title")),
    ("gh", "issue create", ("--body", "--title")),
    ("gh", "issue edit", ("--body", "--title")),
    ("audit-task", "add", ("--description", "--title", "--outcome",
                           "--reason", "--text")),
    ("audit-task", "scope", ("--description", "--title", "--outcome",
                             "--reason", "--text")),
    ("audit-task", "done", ("--description", "--title", "--outcome",
                            "--reason", "--text")),
    ("audit-task", "cancel", ("--description", "--title", "--outcome",
                              "--reason", "--text")),
    ("audit-task", "note", ("--description", "--title", "--outcome",
                            "--reason", "--text")),
)
# The rest of the command, beside the sink. A stored message can be read back
# and run by a LATER clause (`git log -1 --format=%B | sh`, a pager), so the
# lift also refuses any clause it cannot vouch for: these programs, and for git
# these verbs, with no `-c` and no option that names a program to run. Anything
# else in the command - and every pipe, redirect, group, substitution or
# comment outside the sink's own argument - means no lift at all. What no
# reading of this command can see is a consumer outside it that runs the stored
# text - a commit-msg hook executing the message, a later session piping it to
# a shell: that is the replay class, a property of the consumer, and the lift
# does not claim to close it.
_HOUSE_FRAME_GIT = ("add", "branch", "checkout", "commit", "diff", "fetch",
                    "log", "mv", "pull", "push", "reset", "restore", "rev-parse",
                    "rm", "show", "stash", "status", "switch", "tag")
_HOUSE_FRAME_GIT_RUNS = ("--exec", "--receive-pack", "--upload-pack", "--output")
# The template's opening, read at the start of a word: a double quote, a `$(`
# whose only command is `cat`, a quoted delimiter, and the end of the line.
_HOUSE_OPEN = re.compile(r"\"\$\(cat[ \t]+<<(['\"])([A-Za-z_][A-Za-z0-9_]*)\1\n")
_HOUSE_ASSIGNMENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
_HOUSE_PYTHON = re.compile(r"^python(?:3(?:\.\d+)?)?$")
# The audit-task carrier is this plugin's own script and nothing that merely
# shares its name: `/tmp/audit-task.py`, a copy under `$HOME` or a relative path
# runs whatever file sits there. Trusted at two spellings only - the plugin-root
# variable exactly as the commands write it, or a literal absolute path that
# resolves to the script beside these hooks. The name is built from its stem.
_HOUSE_SCRIPT_REL = ("scripts", "manifest", "audit-task" + os.extsep + "py")
_HOUSE_ROOT_SCRIPT = "${CLAUDE_PLUGIN_ROOT}/" + "/".join(_HOUSE_SCRIPT_REL)
_HOUSE_SCRIPT = re.compile(r"^(?:[A-Za-z]:)?/[^$`'\"\\*?\[\s]*$")
_HOUSE_BRACED = re.compile(r"\$\{[A-Za-z_][A-Za-z0-9_]*\}")
_HOUSE_STRUCTURE = "<>(){}`"
_HOUSE_WORD = "\x00house"


def _house_script_word(word):
    """Is `word` this plugin's own audit-task script?

    `_HOUSE_ROOT_SCRIPT` as written, in double quotes - single quotes would
    make it a literal directory name in the cwd, and bare its braces never
    reach here - or a literal absolute path, bare or in one pair of quotes,
    whose real path is the script under `hook_plugin_root()`. Any other
    quoting is no match."""
    quote = ""
    if len(word) >= 2 and word[0] == word[-1] and word[0] in "'\"":
        quote, word = word[0], word[1:-1]
        if "'" in word or '"' in word:
            return False
    if word == _HOUSE_ROOT_SCRIPT:
        return quote == '"'
    if not _HOUSE_SCRIPT.match(word) or not os.path.isabs(word):
        return False
    own = os.path.join(hook_plugin_root(), *_HOUSE_SCRIPT_REL)
    return (os.path.normcase(os.path.realpath(word))
            == os.path.normcase(os.path.realpath(own)))


def _house_git_verb(words):
    """The index of git's verb past `-C <path>` and `--no-pager`, or None."""
    i = 1
    while i < len(words) and words[i].startswith("-"):
        if words[i] == "-C" and i + 1 < len(words):
            i += 2
        elif words[i] == "--no-pager":
            i += 1
        else:
            return None
    return i if i < len(words) else None


def _house_program(words):
    """`(program, verb, index of the first word after the verb)` for a clause
    the lift can name, or None. `program` is a key of `_HOUSE_SINKS`."""
    if not words or _HOUSE_ASSIGNMENT.match(words[0]):
        return None
    if words[0] == "git":
        at = _house_git_verb(words)
        return None if at is None else ("git", words[at], at + 1)
    if words[0] == "gh" and len(words) >= 3:
        return ("gh", "%s %s" % (words[1], words[2]), 3)
    if (_HOUSE_PYTHON.match(words[0]) and len(words) >= 3
            and _house_script_word(words[1])):
        return ("audit-task", words[2], 3)
    return None


def _house_frame_clause(words):
    """May this clause stand beside a lifted body? `cd`, a git verb from
    `_HOUSE_FRAME_GIT` naming no program to run, `gh pr`/`gh issue`, or the
    audit-task script - and nothing else."""
    if words and words[0] == "cd":
        return True
    named = _house_program(words)
    if named is None:
        return (len(words) == 2 and words[0] == "gh"
                and words[1] in ("pr", "issue"))
    program, verb, _at = named
    if program == "git":
        return (verb in _HOUSE_FRAME_GIT
                and not any(w.startswith(_HOUSE_FRAME_GIT_RUNS) for w in words))
    if program == "gh":
        return words[1] in ("pr", "issue")
    return True


def _house_carrier(words):
    """Is the next word, after these, the text argument of a sink in
    `_HOUSE_SINKS`? The option must be the word right before it."""
    named = _house_program(words)
    if named is None or not _house_frame_clause(words):
        return False
    program, verb, at = named
    if len(words) <= at:
        return False
    return any(p == program and v == verb and words[-1] in options
               for p, v, options in _HOUSE_SINKS)


def _house_dollar_plain(text, i):
    """Does the `$` at `i` expand nothing but a plain variable? A command or
    arithmetic substitution, an ANSI-C or locale quote, and a parameter
    expansion with an operator all re-read quotes or run a command."""
    nxt = text[i + 1:i + 2]
    if nxt in ("(", "'", '"'):
        return False
    if nxt == "{":
        return bool(_HOUSE_BRACED.match(text, i))
    return True


def _house_body_end(text, start, delim):
    """`(start of the delimiter line, end of the closing ')"')` for a body
    opening at `start`, or None. The delimiter line is the first line equal to
    it - the line the shell ends the body at - and a line that equals it only
    once blanks are stripped is a doubt, never a guess. The next line must open
    with `)"` and the word must end there.

    A CLOSING PARENTHESIS ANYWHERE IN THE BODY IS A DOUBT. bash 3.2, still the
    `/bin/bash` and `/bin/sh` of macOS, finds the end of a `$(` by matching
    parentheses and quotes over the raw text before it reads any heredoc, so a
    body line holding `)"` closed the substitution there and the shell ran the
    body lines after it - measured, with the body's stash run. With no `)` in the
    body, the match cannot end before the template's own `)`.

    A BODY LINE ENDING IN A BACKSLASH IS A DOUBT. The same bash joins a
    backslash-newline inside `$(` before it looks for the heredoc's end, so a
    line `E\\` then a line `OF` became the delimiter and the lines after it ran.

    A `)` ANYWHERE AFTER THE CLOSING `)"` IS A DOUBT. While it scans for that
    `)`, the same bash reads a quote or backquote in the body as opening a quote,
    so with an apostrophe in the body the template's `)` was skipped, the scan
    ended at a `)` in a later clause, and the text between ran. With no later
    `)` the scan has nowhere to end and bash stops at a syntax error, running
    nothing. A second house argument holds a `)`, so a command lifts one body at
    most."""
    at = start
    while True:
        nl = text.find("\n", at)
        if nl < 0:
            return None
        line = text[at:nl]
        if line == delim:
            break
        if line.strip() == delim or ")" in line or line.endswith("\\"):
            return None
        at = nl + 1
    close = nl + 1
    if not text.startswith(')"', close):
        return None
    after = close + 2
    if after < len(text) and text[after] not in " \t\n;&|":
        return None
    if ")" in text[after:]:
        return None
    return at, after


def _house_spans(text):
    """The `(start, end)` of every lifted body, or None when any part of the
    command leaves a doubt. One pass over the whole command, tracking quotes."""
    spans, clause, word = [], [], []
    quote, i, n = None, 0, len(text)

    def close_word():
        if word:
            clause.append("".join(word))
            del word[:]

    def close_clause():
        close_word()
        ok = not clause or _house_frame_clause(clause)
        del clause[:]
        return ok

    while i < n:
        ch = text[i]
        if quote == "'":
            word.append(ch)
            quote = None if ch == "'" else quote
            i += 1
            continue
        if quote == '"':
            if ch == "\\":
                if i + 1 >= n:
                    return None
                word.append(text[i:i + 2])
                i += 2
                continue
            if ch == "`" or (ch == "$" and not _house_dollar_plain(text, i)):
                return None
            word.append(ch)
            quote = None if ch == '"' else quote
            i += 1
            continue
        if ch == "\\":
            if i + 1 >= n or text[i + 1] == "\n":
                return None
            word.append(text[i:i + 2])
            i += 2
        elif ch in " \t":
            close_word()
            i += 1
        elif ch in "\n;&":
            if not close_clause():
                return None
            i += 2 if text.startswith("&&", i) else 1
        elif ch == "|":
            if not text.startswith("||", i) or not close_clause():
                return None
            i += 2
        elif ch in _HOUSE_STRUCTURE or (ch == "#" and not word):
            return None
        elif ch == "$" and not _house_dollar_plain(text, i):
            return None
        elif ch == '"' and not word and _HOUSE_OPEN.match(text, i):
            m = _HOUSE_OPEN.match(text, i)
            if not _house_carrier(clause):
                return None
            end = _house_body_end(text, m.end(), m.group(2))
            if end is None:
                return None
            spans.append((m.end(), end[0]))
            clause.append(_HOUSE_WORD)
            i = end[1]
        else:
            if ch in "'\"":
                quote = ch
            word.append(ch)
            i += 1
    if quote is not None or not close_clause():
        return None
    return spans


def lift_house_bodies(cmd):
    """`cmd` with the body of its house-form text argument removed - one at
    most, since a second one puts a `)` after the first - or `cmd` unchanged
    when anything in it leaves a doubt.

    A body is removed only when ALL of these hold: its argument is a whole word
    `"$(cat <<'DELIM'` (or `"DELIM"`) with nothing after the marker on its
    line, the body, `DELIM` alone on its own line, then `)"`; no body line
    holds a `)` or ends in a backslash, and nothing after the `)"` holds a `)`
    (`_house_body_end` says why); the word is the value of a sink option in
    `_HOUSE_SINKS`, the word right after it, of this plugin's own audit-task
    script when the sink is audit-task (`_house_script_word`); every
    word naming that sink is literal; the quoting before it is provably plain -
    no ANSI-C or locale quote, no quote left open, no escaped newline, no
    substitution, no parameter operator, no comment; and every clause of the
    command is one `_house_frame_clause` vouches for, joined by `;`, `&&`, `||`,
    `&` or a newline - never a pipe, a redirect, a group or another heredoc.

    The marker, the delimiter and `)"` stay, so the command keeps its shape and
    every guard reads the rest of it as it always did."""
    text = cmd or ""
    if '"$(cat' not in text or "<<" not in text:
        return text
    spans = _house_spans(text)
    if not spans:
        return text
    out, at = [], 0
    for start, end in spans:
        out.append(text[at:start])
        at = end
    out.append(text[at:])
    return "".join(out)


# --- guard config (edits / secrets / tdd) -------------------------------------
def token_vars(cfg):
    try:
        tv = (cfg.get("guardEdits") or {}).get("tokenVars")
        return tv if isinstance(tv, list) and tv else DEFAULTS["guardEdits"]["tokenVars"]
    except Exception:
        return DEFAULTS["guardEdits"]["tokenVars"]


def custom_rules(cfg):
    try:
        cr = (cfg.get("guardEdits") or {}).get("customRules")
        return cr if isinstance(cr, list) else []
    except Exception:
        return []


def extra_secret_patterns(cfg):
    try:
        ex = (cfg.get("secretPatterns") or {}).get("extra")
        return ex if isinstance(ex, list) else []
    except Exception:
        return []


def tdd_reminder(cfg):
    try:
        tr = (cfg or {}).get("tddReminder")
        merged = copy.deepcopy(DEFAULTS["tddReminder"])
        if isinstance(tr, dict):
            merged.update(copy.deepcopy(tr))
        return merged
    except Exception:
        return copy.deepcopy(DEFAULTS["tddReminder"])


def bash_write_check_enabled(cfg):
    try:
        bw = (cfg or {}).get("bashWriteCheck")
        if isinstance(bw, dict) and "enabled" in bw:
            return bool(bw["enabled"])
    except Exception:
        pass
    return True


# --- MCP tool calls: the payload, never the server it was installed under ------
# An MCP tool is `mcp__<server>__<operation>`, and the server segment is a name the
# OPERATOR typed into their own config: one npm filesystem server is
# `mcp__filesystem__write_file` in one setup and `mcp__fs__write_file` in the next.
# So no verdict in this plugin is taken from it - and none is taken from an argument
# KEY either, which is the same problem one level down (`path`, `paths`, `file_path`,
# `uri`, `content`, `edits`). Both halves are the rule guard-secrets-read states in
# its own header; this is where the walk that keeps them lives.
#
# THREE HOOKS ASK IT NOW - guard-secrets-read on the read side, require-plan and
# guard-edits on the write side - and a hook may not import another hook. So the
# classification has one home here, for the reason `split_heredocs` does.


def mcp_operation(tool):
    """The last `__`-separated segment of an MCP tool name, or "".

    FOR THE REFUSAL SENTENCE ALONE: it names the call back to the person who made
    it. No verdict is taken from its spelling, which is the point - a list of write
    verbs here would only ever be as complete as the servers whose spellings
    somebody happened to think of.
    """
    parts = [p for p in str(tool or "").split("__") if p]
    return parts[-1] if len(parts) > 1 else ""


# The two shapes `writeBasis` reports. Both are SUFFICIENT evidence of a write and
# neither is necessary evidence - see `mcp_payload`.
MCP_BASIS_BODY = "the payload carries body text (a string with a newline in it)"
MCP_BASIS_RECORD = "the payload carries a record (an object inside a list)"


def mcp_payload(node, limit=2000):
    """{"locators", "writeBasis", "body"} - one walk of a tool payload, three answers.

    `locators` is every path-shaped VALUE the payload names, at any depth, in
    payload order and deduplicated. Two narrowings, both structural rather than a
    list of names: a `file:` URI is reduced to the path inside it, so a locator
    reaches a path rule spelled the way that rule matches; and a string carrying a
    NEWLINE is a body, not a filename, which is what keeps the content of a write
    from being graded as a path without this function knowing that a key called
    `content` exists.

    `writeBasis` is the thing in this payload that a READ could not have asked for,
    or None. Two shapes qualify: BODY TEXT (a string with a newline in it - a file
    the call is carrying) and a RECORD (an object inside a list - `edits`, `files`,
    `changes`; a read's parameters select a view, and a view is selected with
    scalars and lists of scalars). Read off the RAW string, before the strip
    `locators` does, so a one-line body ending in a newline still counts.

    THE TEST IS SUFFICIENT, NEVER NECESSARY, AND THAT DIRECTION IS THE DESIGN. A
    PreToolUse payload cannot be made to say whether a call reads or writes -
    guard-secrets-read refuses to guess for exactly that reason, and refuses a
    secret file whatever the operation, because on its side a wrong guess costs the
    file. On this side a wrong guess costs ordinary traffic: a read graded as a
    write is a refused read, and a guard that refuses reads is a guard the operator
    turns off. So the failure direction is chosen to be UNDER-coverage. A write
    whose whole payload is short single-line scalars - a rename, a delete, a
    one-line `edit_file` - produces no basis and reaches the same nothing it
    reached before this existed. What it cannot do is fire on a read, because a
    read payload has nowhere to put a body or a record.

    THE RESIDUAL, stated rather than left to be met: a server whose READ took an
    object inside a list would be graded a write, and would then get the plan
    gate's verdict for whatever repo path it also named. That is friction on one
    call, not a leak, and it is the direction this function is allowed to be wrong
    in.

    `body` is the LONGEST string the payload carries - what the plan gate measures a
    change magnitude from, the same quantity it takes off an Edit's `new_string`.
    The longest string rather than a named field, because a field name is the server
    author's vocabulary again.
    """
    locators = []
    basis = None
    body = ""
    queue = [node]
    i = 0
    while i < len(queue) and i < limit:
        item = queue[i]
        i += 1
        if isinstance(item, dict):
            queue.extend([item[key] for key in item])
        elif isinstance(item, (list, tuple)):
            if basis is None and any(isinstance(el, dict) for el in item):
                basis = MCP_BASIS_RECORD
            queue.extend(list(item))
        elif isinstance(item, str):
            if len(item) > len(body):
                body = item
            if basis is None and "\n" in item:
                basis = MCP_BASIS_BODY
            text = item.strip()
            if not text or "\n" in text:
                continue
            low = text.lower()
            if low.startswith("file://"):
                text = text[len("file://"):]
            elif low.startswith("file:"):
                text = text[len("file:"):]
            text = slashed(text)
            if text and text not in locators:
                locators.append(text)
    return {"locators": locators, "writeBasis": basis, "body": body}


def source_exts(cfg):
    """Source-file extensions derived from tddReminder.sourceGlobs
    (`**/*.ts` → `.ts`) — ONE place defines what 'source' means for the
    shell-write guards and the TDD nudge alike."""
    exts = set()
    try:
        for g in tdd_reminder(cfg).get("sourceGlobs") or []:
            g = str(g)
            if g.startswith("**/*."):
                exts.add(g[4:].lower())
    except Exception:
        pass
    return exts or {".ts", ".tsx", ".js", ".jsx", ".py", ".go", ".rb",
                    ".java", ".cs", ".kt", ".swift", ".rs"}


# --- path / manifest helpers --------------------------------------------------
# Shared across hooks/ - which ones, without a list here to rot:
#   grep -rn '_config.rel_path\|_config.within_root' plugins/audit/hooks
#
# Marks that stop a word in a command line being read as a path. Every one of
# them is something the SHELL resolves and a hook payload does not carry:
# parameter and command substitution, a glob, a home reference, brace expansion.
# A word wearing one names a place only the shell knows, so any answer this
# process gives about WHERE it lands is an answer about the spelling instead.
#
# `~` IS NOT IN THIS TUPLE, on purpose, even though `resolvable_destination`
# still refuses to guess through one. Every other mark here expands wherever
# it sits in the word - `out*.log`, `a${X}b` - so "anywhere" is the right
# question for them. A tilde does not: POSIX home-shorthand expands only when
# `~` opens the word, and a tilde anywhere else is an ordinary character with
# no shell meaning at all. Windows' own 8.3 short names route through exactly
# that anywhere-else case - `C:\Users\RUNNER~1\...\P1.json` carries one in its
# THIRD component - and a blanket "any position" check read a real absolute
# path as shell-shorthand nobody could resolve, so `_manifest_write_hit`
# withdrew from a shard write that was never ambiguous and let it pass
# unblocked. `resolvable_destination` still checks the leading case below;
# this tuple only stopped answering a question a shell never asks either.
UNRESOLVED_MARKS = ("$", "`", "*", "?", "{", "}")


def resolvable_destination(text):
    """Can this process establish where `text` points? Default: NO.

    ONE ANSWER FOR TWO GUARDS. `guard-bash-writes` asks it of a `cd` target
    before deciding which working tree a command ran in; `guard-secrets-read`
    asks it of a write target before deciding whether the plan covers the file.
    Both used to resolve the word against the repository root as though it were
    a literal path, which places `$HOME/notes.py` inside the tree and then
    reports a finding about a file of that name - a claim whose whole content
    came from the resolution that produced it. Two copies of the question would
    be two opinions about `${OUT}` waiting to disagree.

    The caller decides what to DO with an unestablished destination, and the two
    differ: one withdraws an authorship claim, the other declines to grade a
    coverage question it cannot ask. What neither may do is guess.

    An empty word is unresolvable for the same reason a marked one is: there is
    nothing to place.

    A LEADING `~` IS THE ONLY POSITION THAT MEANS ANYTHING TO A SHELL - home
    shorthand expands at the front of a word and nowhere else, so only that
    position is checked here; `UNRESOLVED_MARKS` carries the marks that expand
    at any position instead. Checked separately rather than added to the tuple
    with a leading-anchor of its own, because every other caller of that tuple
    (the destination text ALONE) would have to grow the same anchor to agree.
    """
    word = str(text or "")
    if not word or word.startswith("~"):
        return False
    return not any(mark in word for mark in UNRESOLVED_MARKS)


def rel_path(root, file_path):
    """Path of file_path RELATIVE to repo root, posix-style. Falls back gracefully."""
    fp = str(file_path).replace("\\", "/")
    try:
        p = Path(fp)
        if not p.is_absolute():
            p = (Path(root) / p)
        rel = os.path.relpath(str(p), str(root))
    except Exception:
        rel = fp
    return rel.replace("\\", "/")


def within_root(root, file_path):
    """True when `file_path` lands INSIDE `root` - the question rel_path cannot answer.

    `rel_path` is os.path.relpath, and for a path outside the tree it hands back
    `../../../private/tmp/probe.py`: an ordinary-looking string nothing
    downstream rejects. So the plan gate read a helper script written to the
    system temp directory as repo source and refused it for plan coverage no
    plan could ever have given it. Out of scope is not the same as unplanned,
    and only a caller that asks can tell the two apart - which is why this is a
    separate question rather than a new return value on rel_path, whose other
    callers compare the result against repo-relative literals and are already
    correctly negative for anything outside.

    NEVER relpath, deliberately. Across Windows drives it RAISES ValueError -
    the bug tools/check-rendered-artifacts.py was fixed for - and a containment
    test that raises fails its caller instead of answering it. A prefix
    comparison over resolved absolute paths has no such edge: two drives simply
    do not share one.

    Symlinks are resolved on BOTH sides, because a repo is routinely reached
    through one (/tmp -> /private/tmp on macOS, a checkout symlinked into
    place), and the two spellings name one tree. Case is compared both ways and
    either match counts as inside: on a case-insensitive volume `SRC/app.ts`
    really is inside `src/`. NOT handled, and the omission is chosen: sibling
    directories differing only in case on a case-SENSITIVE volume, where that
    second comparison calls an outside path inside. The tie goes to inside
    everywhere - inside is what every caller assumed before this function
    existed, so a wrong guess can only leave a gate where it already was, and
    unresolvable input answers True for the same reason.
    """
    def contains(parent, child):
        return (child == parent
                or child.startswith(parent.rstrip(os.sep) + os.sep))

    try:
        r = os.path.realpath(str(root))
        p = Path(str(file_path).replace("\\", "/"))
        if not p.is_absolute():
            p = Path(r) / p
        f = os.path.realpath(str(p))
    except Exception:
        return True
    return contains(r, f) or contains(r.lower(), f.lower())


# --- the test-file exemption stops at data formats ----------------------------
# `tsconfig.test.json` matched `**/*.test.*` and was exempted as a "test file"
# (live find, v0.36 A1) — but it is BUILD CONFIGURATION named like a test, and
# the same shape covers tsconfig.spec.json, docker-compose.test.yml and
# test_config.yaml. The carve-out is by FILE FORMAT, not by narrowing the globs
# to an allow-list of code extensions: the width of these globs is deliberate
# (multi-language — *.test.js, test_*.py, cart_test.go, cart_spec.rb,
# cart_test.exs) and a per-language allow-list has already been this exemption's
# opposite bug once, when it recognised only the JavaScript spelling. Tests are
# written in CODE; a file whose extension is a pure data/markup format cannot be
# one, whatever its name says — and the data-format list is small and stable
# where a code-extension list grows with every language.
#
# Applied ONLY to test-suffix-shaped globs (`*.test.*`, `*_spec.*`, `test_*.*`,
# ...): an explicit glob a project writes (`**/tsconfig.*`) still exempts
# exactly what it names, and the directory globs (`**/tests/**`,
# `**/__tests__/**`) still cover data fixtures that live with their tests.
# A JSON fixture named `cart.test.json` OUTSIDE such a directory loses its
# exemption — accepted: the gate fails closed and says so, which beats handing
# build configs a silent bypass.
_TEST_SUFFIX_GLOB = re.compile(
    r"(?:[.*_](?:test|spec)[.*_]|(?:^|/)test_)", re.IGNORECASE)
_NON_CODE_TEST_EXTS = (".json", ".jsonc", ".json5", ".yaml", ".yml", ".toml",
                       ".ini", ".cfg", ".conf", ".xml", ".properties")


def matches_exempt(rel, globs):
    """Generic glob matcher that understands the common `**` forms.

    Handles:  `dir/**` (recursive prefix), `**/*.ext` (basename), and plain fnmatch.

    One carve-out: a test-suffix-shaped glob never claims a file in a pure
    data/markup format (see _TEST_SUFFIX_GLOB / _NON_CODE_TEST_EXTS above) —
    `tsconfig.test.json` is a compiler config, not a test.
    """
    base = rel.split("/")[-1]
    non_code = base.lower().endswith(_NON_CODE_TEST_EXTS)
    for g in globs or ():
        g = str(g)
        if non_code and _TEST_SUFFIX_GLOB.search(g):
            continue
        if fnmatch.fnmatch(rel, g) or fnmatch.fnmatch(base, g):
            return True
        # `some/dir/**` → recursive prefix match
        if g.endswith("/**"):
            prefix = g[:-3]
            if rel == prefix or rel.startswith(prefix + "/"):
                return True
        # `**/*.ext` or `**/name` → match against the basename
        if g.startswith("**/"):
            if fnmatch.fnmatch(base, g[3:]):
                return True
        # `**/dir/**` → match any path segment sequence
        if g.startswith("**/") and g.endswith("/**"):
            seg = g[3:-3]
            if seg and ("/" + rel + "/").find("/" + seg + "/") != -1:
                return True
    return False


def strip_line_suffix(entry):
    """`a/b.tsx:291-294,308` -> `a/b.tsx` - only a TRAILING `:<digit range>`,
    so a drive letter (`C:/repo/a.py`) or a colon inside a name survives. The
    scripts' copy (`_manifest_vocab._strip_line_suffix`) is pinned equal to this
    one by `test__manifest_vocab.py` `mv6b`."""
    return re.sub(r":[0-9][0-9,-]*\Z", "", str(entry).replace("\\", "/"))


# --- manifest state -----------------------------------------------------------
def _load_manifest_assembled(path):
    """Read the manifest as ONE assembled dict, handling BOTH storage layouts —
    the legacy single file and the index+per-phase-shards form. Prefers
    scripts/_manifest_io (the single source of truth for assembly); if that module
    is somehow unavailable it FALLS BACK to a plain single-file read, so this
    blocking-hook read path never regresses. Returns {} on any error (never raises).

    Loaded by path, like every other scripts/-owned feature a hook reaches for. It
    was the one place that did it by putting scripts/ at the FRONT of `sys.path`
    and running a plain `import` — which is a process-wide edit to import
    resolution, made inside a hook that runs on every tool call, to load one
    module: from then on any import anywhere in the process resolves against
    scripts/ first. Nothing in scripts/ shadows a stdlib name today, and that is a
    property of a directory nobody is maintaining for it. It also made this module
    the only static hooks->scripts edge in the tree, which its own docstring says
    does not exist. Costs 0.136 ms per call, measured, because importlib by
    path does not cache in sys.modules — against a 10-second hook budget and at
    most three calls in a run, that is not worth a second mechanism to avoid (D5's
    reasoning, one module down).

    A PLAN THAT EXISTS AND WILL NOT READ is {} here too, which is right for a
    reader that only wants what the plan holds - and wrong for the gate, which
    must not read it as no plan. `_read_manifest_assembled` is the same read
    with the reason beside it; `manifest_state` and `task_binding` ask that."""
    return _read_manifest_assembled(path)[0]


def _read_manifest_assembled(path):
    """`(manifest, problem)` - `_load_manifest_assembled`'s read, with `problem`
    the sentence saying why a plan file that EXISTS could not be read, or None.

    Unreadable is a fact about the plan's files - one will not parse (a
    conflict left in it), one the index names is missing, or one writes a key
    twice, which `_manifest_io`'s door refuses rather than answering from the
    copy JSON's reader keeps. It is not a crash of this code: an exception that
    is not a ValueError or an OSError (a bug here or in the loaded module) still
    reads as {} with no problem, so a crash can only relax the gate.

    The fallback, when `_manifest_io` cannot be loaded, reads the one file with
    the standard library and refuses a key written twice the same way - it no
    longer keeps the last copy silently."""
    try:
        if not os.path.exists(str(path)):
            return {}, None
    except Exception:
        return {}, None
    mio = _load_scripts_module("_manifest_io", "_manifest_io.py")
    load = getattr(mio, "load_manifest", None) if mio is not None else None
    if load is not None:
        try:
            data = load(str(path))
        except (ValueError, OSError) as exc:
            return {}, _unreadable_plan(path, exc)
        except Exception:
            return {}, None
        return (data if isinstance(data, dict) else {}), None
    try:
        with open(str(path), "r", encoding="utf-8") as fh:
            text = fh.read()
        marked = {}
        data = json.loads(text, object_pairs_hook=_twice_hook(marked))
    except (ValueError, OSError) as exc:
        return {}, _unreadable_plan(path, exc)
    except Exception:
        return {}, None
    if marked:
        return {}, _unreadable_plan(path, ValueError(
            "in %s, %s written twice, so which copy is meant is not "
            "established and nothing was read from it - delete by hand the "
            "copy that is not meant, then run this again"
            % (path, ", ".join(_twice_pointers(data, marked)))))
    return (data if isinstance(data, dict) else {}), None


def _twice_hook(marked):
    """`json`'s object hook for the fallback read: a plain dict, recorded in
    `marked` (by id, with the keys it wrote twice) when a key came twice."""
    def hook(pairs):
        out = dict(pairs)
        if len(out) != len(pairs):
            held, twice = set(), []
            for key, _value in pairs:
                if key in held and key not in twice:
                    twice.append(key)
                held.add(key)
            marked[id(out)] = twice
        return out
    return hook


def _twice_pointers(value, marked, at=""):
    """The JSON pointer of every key `marked` records as written twice inside
    `value`, in document order."""
    found = ["%s/%s" % (at, str(k).replace("~", "~0").replace("/", "~1"))
             for k in marked.get(id(value), ())]
    items = (value.items() if isinstance(value, dict) else
             enumerate(value) if isinstance(value, list) else ())
    for key, inner in items:
        found.extend(_twice_pointers(
            inner, marked,
            "%s/%s" % (at, str(key).replace("~", "~0").replace("/", "~1"))))
    return found


def _unreadable_plan(path, exc):
    """The sentence a plan that will not read is refused under: the reason,
    and - when the reason names no file (a parse error carries an offset
    only) - the plan file at fault, found by one pass over the index and the
    shards it names.

    A file whose bytes are not UTF-8 text (a byte-order mark, a byte that does
    not decode) is told apart from one that will not parse, because the remedy
    for it is a re-save, not the by-hand merge a conflict or a missing shard
    needs. It wins over a parse failure whichever file holds each. A shard is
    looked for only through an index that itself parses."""
    why = " ".join(str(exc).split()) or type(exc).__name__
    # The door's refusal (it carries `pointers`) already names its file.
    if str(path) in why or getattr(exc, "pointers", None) is not None:
        return why
    base = os.path.dirname(os.path.abspath(str(path)))
    index = str(path)
    todo, seen = [index], 0
    resave, where = None, None
    try:
        while seen < len(todo):
            name = todo[seen]
            text, what = _plan_file_text(name)
            seen += 1
            if what and resave is None:
                resave = (name, what)
            try:
                if text is None:
                    raise ValueError(name)
                value = json.loads(text)
            except ValueError:
                where = where or name
                continue
            if name == index and isinstance(value, dict):
                stubs = [s for s in (value.get("phases") or [])
                         if isinstance(s, dict) and s.get("shard")]
                # Once per name: a shard that names the index itself must not
                # put the index back on the list it is being read from.
                for s in stubs:
                    shard = os.path.join(base, str(s["shard"]))
                    if shard not in todo:
                        todo.append(shard)
    except Exception:
        pass
    if resave is not None:
        return ("%s cannot be read as a plan (%s) - it is not UTF-8 JSON "
                "without a byte-order mark (%s); save it as UTF-8 without a "
                "BOM" % (resave[0], why, resave[1]))
    return ("%s cannot be read as a plan (%s) - a conflict left in it, or a "
            "file the index names that is missing, is repaired by hand"
            % (where or str(path), why))


def _plan_file_text(name):
    """`(text, fault)` for the file `name`: its text when the bytes are UTF-8
    without a byte-order mark; otherwise None with `fault`, the sentence for a
    leading mark or a byte that does not decode - and `fault` None when the
    file cannot be opened at all."""
    try:
        with open(name, "rb") as fh:
            raw = fh.read()
    except OSError:
        return None, None
    if raw.startswith(b"\xef\xbb\xbf"):
        return None, "it begins with a UTF-8 byte-order mark"
    try:
        return raw.decode("utf-8"), None
    except UnicodeDecodeError as exc:
        return None, "byte %d is not UTF-8" % exc.start


def manifest_problem(root, manifest_rel):
    """The sentence saying why the plan at `root`/`manifest_rel` exists and
    cannot be read (`_read_manifest_assembled`), or None. Never raises."""
    try:
        return _read_manifest_assembled(Path(root) / manifest_rel)[1]
    except Exception:
        return None


def _load_lock_lib():
    """Load _locks.py by path — same pattern as _load_manifest_assembled
    and meter-usage's ledger load. None if it cannot be loaded; every caller treats
    that as "no verdict" and allows.

    `_locks.py`, not `audit-lock.py`: the three functions this hook asks for
    (`lock_dir`, `read_lock`, `judge`) moved down the graph when three scripts
    that are not commands needed them, and this hook wants the module that OWNS
    them rather than the command built on top. It runs on every tool call, so the
    argparse-and-subcommands half of `audit-lock.py` was cost with no caller
    here."""
    return _load_scripts_module("audit_locks", "_locks.py")


def governing_lock(manifest_rel, rel):
    """Which lock covers a write to `rel`: 'index', 'phase-<id>', or None.

    Mirrors the orchestrator's two tiers. Only manifest paths have a governing
    lock — everything else in the repo is the plan gate's business, not the
    lock's."""
    if not rel or not manifest_rel:
        return None
    if rel == manifest_rel:
        return "index"
    mdir = os.path.dirname(manifest_rel)
    shards = (mdir + "/" if mdir else "") + "phases/"
    if rel.startswith(shards) and rel.endswith(".json"):
        phase_id = rel[len(shards):-len(".json")]
        if phase_id and "/" not in phase_id:
            return "phase-" + phase_id
    return None


def _own_identities(session_id):
    """Every id that means "this same Claude Code process took that lock".

    There is more than one, and assuming otherwise nearly shipped a gate that
    denied the orchestrator its own writes. The lock is taken from **Bash**, which
    reads `$CLAUDE_CODE_SESSION_ID`; the decision is made in a **hook**, which is
    handed `session_id` in its payload. Measured in a live session, those two are
    NOT the same value:

        $CLAUDE_CODE_SESSION_ID  ad510b54-c8d8-400c-9d3c-f227e85b50f9
        hook payload session_id  f6cea720-f3ff-4de5-aef8-8ac328782d7a

    So a run would have locked as one identity and then been refused as another.
    Selftests could never catch it — they pass explicit ids to both sides.

    What saves it is that a hook subprocess inherits the parent's environment, so
    the hook can read the SAME env vars Bash read. Any of the three matching means
    one process, and the tie goes to "ours": matching too eagerly costs a missed
    denial (fail-open, the direction this whole file leans), while failing to match
    denies a run its own bookkeeping — which is the worse mistake by far.
    """
    ids = {str(session_id)} if session_id else set()
    env_sid = os.environ.get("CLAUDE_CODE_SESSION_ID")
    if env_sid:
        ids.add(str(env_sid))
    return ids


def _own_pid(info):
    """True when the lock's pid IS this Claude Code process.

    The strongest of the three, and the one that survives any session-id shape:
    `$CLAUDE_PID` is the same number in Bash and in a hook, and it is already in
    the lock because liveness needs it."""
    try:
        env_pid = os.environ.get("CLAUDE_PID")
        return bool(env_pid) and int(env_pid) == int(info.get("pid"))
    except (TypeError, ValueError):
        return False


def manifest_lock_conflict(root, cfg, manifest_rel, rel, session_id):
    """Is another session's lock in the way of this manifest write?

    Returns None when the write is clear, else
    {"lock", "holder", "live", "basis", "note"}.

    This is the enforcement half of the concurrency lock. audit-lock.py made the
    lock correct — it can now tell a live holder from an abandoned one — but a
    correct lock that nothing consults is still advice. The orchestrator takes the
    lock in prose, so a session that ignores an exit 3 was stopped by nothing, and
    the loser's writes landed on top of the winner's with no error anywhere. This
    is the check that makes the exit code binding, at the only moment that
    matters: the write itself.

    FAIL OPEN at every uncertainty, in keeping with the rest of this file:
      * no lock file          -> None. Taking a lock is not enforced, only honoured.
      * lock has no sessionId -> None. Written by hand or by an older orchestrator;
                                 unattributable, and an unattributable lock must
                                 never be able to deny.
      * the lock is ours      -> None.
      * no git / unreadable / audit-lock.py missing -> None.

    A conflict with a NOT-live holder is returned too, with live=False. That is not
    a denial case — nobody is writing against you, so blocking would only add
    friction after a crash — but it is worth saying out loud, because the lock is
    still there and the takeover was never performed.
    """
    try:
        name = governing_lock(manifest_rel, rel)
        if not name:
            return None
        lock = _load_lock_lib()
        if lock is None:
            return None
        ld = lock.lock_dir(str(git_root_dir(root, cfg)))
        if not ld:
            return None
        path = os.path.join(ld, name + ".lock")
        if not os.path.exists(path):
            return None
        info = lock.read_lock(path)
        holder = info.get("sessionId")
        if not holder or not session_id:
            return None
        if holder in _own_identities(session_id) or _own_pid(info):
            return None
        live, basis = lock.judge(info, path)
        return {"lock": name, "holder": holder, "live": bool(live),
                "basis": basis, "note": info.get("note") or name}
    except Exception:
        return None


def declared_task_map(manifest, also=()):
    """Project-relative entry -> [{"taskId", "testsMode"}] over an assembled
    `manifest`: every `files` entry of a task whose status is `in_progress`, or
    whose id is in `also`, its line suffix dropped. Empty dict for anything
    that is not a plan.

    THE `files` HALF OF THE ONE READING OF "DECLARED"; `declared_outputs` is
    the other. The plan gate opens an edit by this map (`in_progress_task_map`)
    and by a running task's graded `outputs` pattern (`in_progress_outputs`),
    and the task commit counts a changed path as declared by both
    (`declared_git_rels`, read by `commit-task-work.py`): read twice, the gate
    let an executor write a file the commit then refused as undeclared, one
    gate run too late. The free-file slot is outside both halves on purpose:
    it opens one small edit to a session, not a task's declaration, and the
    commit refuses that path when the attempt changed it. `also` is the
    commit's own task, which it counts whatever its status. Which path an
    entry reaches is `covering_key`'s, through the same matcher.

    `files` ALONE, NEVER A `fileIndex` ROW. The commit stages a task's `files`
    and the changed paths its own honoured `outputs` cover, and no row
    (`commit-task-work.py` `stage_targets`), so a path this
    map counted from a row alone was neither refused nor staged: the task
    closed `done` with it still dirty. `fileIndex` is derived from `files`
    (`audit-task.py reindex`) and the validator does not hold the reverse, so
    a row no counted task's `files` covers is drift, and reading it could only
    widen the gate past what the commit carries."""
    out = {}
    if not isinstance(manifest, dict):
        return out
    wanted = set(also or ())
    try:
        for phase in manifest.get("phases", []) or []:
            for task in phase.get("tasks", []) or []:
                tid = task.get("id")
                if task.get("status") != "in_progress" and tid not in wanted:
                    continue
                tests = task.get("tests")
                mode = tests.get("mode") if isinstance(tests, dict) else None
                entry = {"taskId": tid, "testsMode": mode}
                for f in task.get("files", []) or []:
                    rel = strip_line_suffix(f).strip()
                    if rel and entry not in out.get(rel, []):
                        out.setdefault(rel, []).append(entry)
    except Exception:
        pass
    return out


def declared_outputs(manifest, also=()):
    """`[(pattern, taskId), ...]` - the honoured `outputs` patterns of every
    task whose status is `in_progress`, or whose id is in `also`, over an
    assembled `manifest`, in document order. Empty list for anything that is
    not a plan, on any error, and when the grading rule cannot be loaded.

    The `outputs` half of "declared", beside `declared_task_map`'s `files`
    half: the gate reads it as `in_progress_outputs`, the commit through
    `declared_git_rels`. Every pattern passes `_task_outputs.honoured` first,
    so a pattern the rule refuses covers nothing for either reader; the task's
    own changelog fragment joins them (`_task_outputs.task_outputs`)."""
    rule = _task_rule()
    if rule is None or not isinstance(manifest, dict):
        return []
    wanted = set(also or ())
    out = []
    try:
        for phase in manifest.get("phases", []) or []:
            for task in phase.get("tasks", []) or []:
                tid = task.get("id")
                if task.get("status") != "in_progress" and tid not in wanted:
                    continue
                for pattern in rule.task_outputs(task):
                    out.append((pattern, tid))
    except Exception:
        return []
    return out


def declared_git_rels(manifest, project, git_root, also=(), only=None,
                      changed=None, tree=None):
    """`declared_task_map`'s entries spelled from the top of `git_root`
    (`plan_to_git`), plus each changed path (git-root relative, as `git
    status` prints them) a counted task's `declared_outputs` pattern covers -
    sorted, once each. An entry outside the checkout is left out, since git
    lists no change there. `only` keeps what one task id declares - a bound
    task tree's reading (`task_binding`).

    A PATTERN NAMES NO PATH UNTIL THE RUN MAKES ONE, so the `outputs` half is
    answered over the tree's changed paths rather than spelled as an entry.
    `changed` is that listing when the caller already holds one; None, the
    default, lists `tree` (a bound task tree laid out as `git_root` is) or
    else `git_root` here (`_scoped_commit.status_paths`). The outputs half is
    therefore not the caller's to switch on: the submit, the commit and the
    close each read both halves through this one function, and a caller
    leaving `changed` out gets the same answer as one passing the listing.
    A tree git will not list counts `files` alone - the stricter direction,
    every caller's own `undeclared_changes` asking git again and refusing on
    git's reason. `tests/test__config.py` reads every call under hooks/ and
    scripts/ and reports by name one handing `changed` as an empty literal,
    an `or` fallback ending in one, or a conditional with one as a branch. It
    cannot see a listing bound to a name earlier, or a `tree` git will not
    list. A function there reading a task's `files` alone for a declared
    question - a matcher handed a raw entry, a membership test over raw
    entries, a raw value handed to a parameter that reaches a matcher, or a
    call of a function whose return carries such an answer, so a caller of
    an excused owner is reached too - carries a row with its reason; a row
    naming no such call is reported as well. That reach is derived through
    fixed lists of the names that match, carry and spell an entry, so a
    value passing through a helper of a module's own outside them is not
    followed."""
    rels = (plan_to_git(entry, git_root, project)
            for entry, rows in declared_task_map(manifest, also).items()
            if only is None or any(str(r.get("taskId")) == str(only)
                                   for r in rows))
    if changed is None:
        changed = tree_changed_paths(tree or git_root)
    produced = output_git_rels(manifest, project, git_root, changed, also, only)
    return sorted(set([rel for rel in rels if rel] + produced))


def tree_changed_paths(git_root):
    """Every path `git status` lists for the checkout at `git_root`, git-root
    relative, sorted, once each; empty when git will not say. Its one caller
    is `declared_git_rels`, which its `GIT_PATH_BASE_EXEMPT` row names and the
    import-graph lint's suite holds as the whole caller set - no hook calls it
    on the per-tool-call path.

    ASKED HERE, NOT LOADED FROM `scripts/`. `_scoped_commit.status_paths` asks
    the same question, and loading it by path would put that module, and every
    module it imports, on the hook path - which the vocabulary module's suite
    walks and holds closed to it. So git is asked twice, and its text is read
    once, by `porcelain_z_paths`, which `status_paths` loads from here; each
    keeps its own answer for a git that will not say. `subprocess` is
    imported inside, as `_ask_rev_parse` does."""
    import subprocess
    try:
        done = subprocess.run(
            ["git", "-C", str(git_root), "status", "--porcelain", "-z",
             "--untracked-files=all", "--"],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=60)
    except Exception:
        return []
    if done.returncode != 0:
        return []
    return porcelain_z_paths(done.stdout.decode("utf-8", "replace"))


def porcelain_z_paths(text):
    """The paths in `git status --porcelain -z` output `text`, sorted, once
    each, a backslash read as a slash.

    `-z` keeps each name verbatim, never quoted or octal-escaped, so a name
    with a space or a non-ASCII byte matches its declared entry. A rename or
    copy carries two names, the new one first and its source in the next
    field, and both are listed: the source's removal is a change too."""
    fields = text.split("\0")
    paths, i = [], 0
    while i < len(fields):
        entry = fields[i]
        i += 1
        if len(entry) < 4:
            continue
        paths.append(entry[3:].replace("\\", "/"))
        if entry[0] in "RC" or entry[1] in "RC":
            if i < len(fields) and fields[i]:
                paths.append(fields[i].replace("\\", "/"))
            i += 1
    return sorted(set(paths))


def output_git_rels(manifest, project, git_root, changed, also=(), only=None):
    """The paths of `changed` (git-root relative) that a `declared_outputs`
    pattern of a counted task covers - of task `only` alone when given - in
    the order `changed` holds them. The task commit stages its own task's
    through this, so a path it counts as its task's output it also carries."""
    outputs = [(pattern, tid) for pattern, tid in declared_outputs(manifest, also)
               if only is None or str(tid) == str(only)]
    if not outputs:
        return []
    return [rel for rel in (changed or ())
            if covering_output(outputs, git_to_plan(rel, git_root, project))]


def in_progress_task_map(root, manifest_rel):
    """Rel-file -> [{"taskId", "testsMode"}] for the `files` of tasks whose
    status == 'in_progress' - `declared_task_map` over the plan on disk. Empty
    dict on any error.

    Reads via the dual-format loader so the guard hooks see in-progress coverage on
    both the single-file and the sharded manifest layout."""
    return declared_task_map(_load_manifest_assembled(Path(root) / manifest_rel))


def in_progress_files(root, manifest_rel):
    """Set of rel files covered by in_progress tasks (wrapper around the map)."""
    try:
        return set(in_progress_task_map(root, manifest_rel).keys())
    except Exception:
        return set()


_TASK_RULE_LIB = {"tried": False, "mod": None}


def _task_rule():
    """`_task_outputs`, loaded once per process - the `_ledger_lib` caching.

    guard-bash-writes asks `covering_key` once per written path, and each cold
    load re-executes the module and the `_output` import behind it. None when it
    cannot be loaded, which every caller reads as "nothing is covered"."""
    if not _TASK_RULE_LIB["tried"]:
        _TASK_RULE_LIB["tried"] = True
        _TASK_RULE_LIB["mod"] = _load_scripts_module("_task_outputs",
                                                     "_task_outputs.py")
    return _TASK_RULE_LIB["mod"]


def covering_key(file_map, rel):
    """The key of a rel-file -> [...] map that covers `rel`, or None.

    An entry covers itself and everything under `entry/`, with or without a
    trailing slash — `_task_outputs.covers`, loaded by path because a hook may
    not import `scripts/`. When that rule cannot be loaded nothing is covered
    (the loud direction), never everything. It lives
    here rather than beside the one decision that asks it because the REFUSAL
    TEXT asks it too, over a different map — and a message that named a
    declaring task the gate would not in fact have been opened by is the same
    false claim in a new place. One matcher, so the two cannot disagree."""
    if not file_map:
        return None
    rule = _task_rule()
    if rule is None:
        return None
    try:
        for f in file_map:
            if rule.covers(f, rel):
                return f
    except Exception:
        return None
    return None


def in_progress_outputs(root, manifest_rel):
    """`[(pattern, taskId), ...]` — the output patterns of `in_progress` tasks
    that the plan gate may honour, in document order. Empty list on any error.

    THE SECOND HALF OF COVERAGE, AND THE ONE THAT NEEDED A BOUND. `files` names
    what a task edits and is enumerated; `outputs` names what a run PRODUCES —
    the documents, the evidence rows — which cannot be enumerated before the run
    makes them, so it is patterns. Uncovered documentation writes were the
    commonest warning this gate produced and the plan had nowhere to put the
    thing it was warning about; a gate whose warnings are noise is a gate that is
    off, and the repair is a place in the plan rather than a hole in the gate.

    EVERY PATTERN IS GRADED BEFORE IT IS HONOURED, by the rule the writer and the
    validator use — `_task_outputs.honoured`, loaded by path because a hook may
    not import `scripts/`. A pattern the rule refuses is dropped here, so a plan
    that somehow carries one covers nothing extra.

    IT IS THAT MODULE AND NOT `_manifest_vocab`, which is a cost decision rather
    than a filing one. This runs on the per-tool-call path, so the SMALLER the
    module resolved by path here the better — the same argument that puts
    `_locks` and `_journal_io` at the floor layer — and the vocabulary module
    carries a premise that nothing on this path loads it.

    AND WHEN THE RULE CANNOT BE LOADED, NOTHING IS HONOURED. That is the only
    safe direction: an unreadable rule makes this gate louder (writes go on being
    reported as uncovered), never wider. Every other fail-open in this file
    switches a FEATURE off; switching this one off the other way would switch the
    GATE off, which is the door this whole key had to be built not to open.

    It is `declared_outputs` over the plan on disk, the reading the task commit
    counts through `declared_git_rels`, so a path a pattern opens here is one
    the commit counts as declared.
    """
    if _task_rule() is None:
        return []
    return declared_outputs(_load_manifest_assembled(Path(root) / manifest_rel))


def covering_output(outputs, rel):
    """`(pattern, taskId)` for the first honoured output pattern covering `rel`,
    or None.

    The matcher is `_task_outputs.output_covers`, for the reason
    `in_progress_outputs` gives: the half that says which patterns are legal and
    the half that says what they reach have to be one module, or a pattern ends
    up refused by the writer and matched by the reader.

    TAKES THE GRADED LIST rather than the manifest, which is what keeps the
    decision honest: the only way to reach this function is to have gone through
    `in_progress_outputs`, so there is no path on which an ungraded pattern can
    cover anything. `covering_key` is shaped the same way and for the same
    reason.
    """
    rule = _task_rule()
    if rule is None:
        return None
    try:
        for pattern, tid in (outputs or []):
            if rule.output_covers(pattern, rel):
                return (pattern, tid)
    except Exception:
        return None
    return None


def declaring_tasks(root, manifest_rel, rel):
    """[{"taskId", "status", "entry", "direct", "indexOnly"}] for every task
    declaring `rel` WHATEVER its status — its own `files` or a `fileIndex` row
    keyed to it. Empty list when none does, and on any error.

    `entry` is the declared path that covers `rel` and `direct` is True when
    that entry IS `rel` rather than a directory above it. A directory entry
    covers every file under it, so a message that names its task as the file's
    owner says more than the entry does; the two fields let the message say
    what the entry is.

    `indexOnly` is True when the task reaches `rel` through `fileIndex` rows
    alone - no entry of its own `files` covers it. The gate opens an edit
    through `files` and never through the index, so such a row opens nothing
    whatever the task's status: starting the task does not help, and a message
    that reads the row as a declaration calls a running task unstarted.

    FOR A MESSAGE, NEVER FOR A VERDICT. `in_progress_task_map` above drops
    every task that is not `in_progress`, and that filter is the gate: an
    unstarted task is a plan, not permission, so reading this map in the
    decision would hand an agent the files of every task nobody has started.
    The decision therefore still reads that map alone and this one answers the
    question it threw the evidence away to answer — WHICH of the two causes a
    refusal found: no task declares this file, or one does and is not started.

    Never raises. An error here costs the refusal its second sentence, not its
    verdict."""
    out = []
    manifest = _load_manifest_assembled(Path(root) / manifest_rel)
    if not isinstance(manifest, dict):
        return out

    statuses = {}   # task id -> status, for every task in the plan
    fmap = {}       # rel file -> [task id], in declaration order
    listed = set()  # (rel file, task id) pairs a task's own `files` carries
    try:
        for phase in manifest.get("phases", []) or []:
            for task in phase.get("tasks", []) or []:
                tid = task.get("id")
                if not tid:
                    continue
                statuses[tid] = task.get("status")
                for f in task.get("files", []) or []:
                    fmap.setdefault(strip_line_suffix(f), []).append(tid)
                    listed.add((strip_line_suffix(f), tid))
    except Exception:
        pass

    # The index arm is what makes this worth having: a file can reach a task
    # through `fileIndex` alone, and the id has to be a task the plan actually
    # holds or the status beside it would be invented.
    try:
        for fpath, task_ids in (manifest.get("fileIndex", {}) or {}).items():
            for tid in task_ids or []:
                if tid in statuses:
                    key = strip_line_suffix(fpath)
                    if tid not in fmap.get(key, []):
                        fmap.setdefault(key, []).append(tid)
    except Exception:
        pass

    # EVERY entry covering `rel`, not the first: a pending task's directory
    # listed ahead of another task's entry for the file itself would otherwise
    # be the only owner a message could name. A task that reaches `rel` through
    # several entries is reported once, by the entry that names the file itself
    # when it has one.
    seen = {}
    for key, tids in fmap.items():
        if covering_key({key: 1}, rel) is None:
            continue
        direct = key.rstrip("/") == rel.rstrip("/")
        for tid in tids:
            from_files = (key, tid) in listed
            if tid not in seen:
                seen[tid] = {"taskId": tid, "status": statuses.get(tid),
                             "entry": key, "direct": direct,
                             "indexOnly": not from_files}
                out.append(seen[tid])
                continue
            if direct and not seen[tid]["direct"]:
                seen[tid].update(entry=key, direct=True)
            if from_files:
                seen[tid]["indexOnly"] = False
    return out


_NO_PHASE_STATE = {"exists": False, "hasPhases": False, "phaseRunning": False,
                   "runningPhase": None, "staleClosedPhase": None,
                   "signoffDuePhase": None, "signoffDueStatus": None}


def manifest_state(root, manifest_rel):
    """How much the plan gate actually knows:
    {"exists": bool, "hasPhases": bool, "phaseRunning": bool,
     "runningPhase": "<id>"|None, "staleClosedPhase": "<id>"|None,
     "signoffDuePhase": "<id>"|None, "signoffDueStatus": "<stored status>"|None}.

    `hasPhases` is whether the assembled manifest holds any phase at all, in any
    status: a plan with phases and none running is a repository that has adopted
    the workflow and is editing outside it, while a manifest holding no phase has
    not planned anything yet, and `plan_gate_step` grades the two apart.

    `runningPhase` names the phase behind `phaseRunning` (the phase itself when
    it is in_progress, the OWNER phase when only a task is), so a denial can say
    "phase P3 is in_progress" instead of an anonymous claim.

    The gate's verdict is graded on this, so the two questions have to be answered
    separately. "No manifest" and "a manifest with nothing running" look identical to
    `in_progress_files` — both yield an empty set — yet they mean very different
    things: the first is a repo that never opted in, the second is a repo mid-plan.

    `phaseRunning` reads the ASSEMBLED manifest, which is load-bearing. Under the
    sharded layout the index carries STUBS, and while a stub mirrors the phase's
    own status (`_manifest_io._STUB_KEYS`) it is a copy refreshed when that value
    moves rather than the source of truth, and it says nothing at all about the
    tasks inside the phase -- which the paragraph below makes load-bearing here.
    A raw index read would therefore answer from a mirror that may lag and would
    miss a running task outright.

    A task `in_progress` under a phase that is not counts too. The runtime writes
    `phase.status` on entry, but a manifest hand-edited to start one task is still a
    repo executing its plan, and refusing to notice would deny the gate exactly when
    it is most warranted.

    A PHASE ONLY AWAITING SIGN-OFF IS NOT RUNNING either: `phaseRunning` is
    `_manifest_io.phase_running`, the one answer, and a phase whose every task is
    terminal has nothing left to edit - it held this repository's own gate in its
    denying tier across releases while every task was done. It is named in
    `signoffDuePhase`, so a caller can say why the tier is not deny.

    A MERGED phase is never counted as running, whatever `status` still says.
    `close-phase.py` stamps `mergedAt` the moment `git merge` verifies the branch
    landed, and stores `status` only where the derivation now answers `done` - a
    plan it stamped before it did that, or one stamped by hand, keeps whatever
    `status` it had. A phase that
    reaches here with `mergedAt` set and no sign-off recorded (its DERIVED status,
    which reads a recorded verdict as done once the merge lands, is not terminal)
    was merged by hand or signed off on a copy that did not survive; either way
    its branch is gone, so it holds the gate open on nothing. `staleClosedPhase`
    names the first one found, so a caller can say why the tier looks emptier
    than the raw `status` column would suggest, rather than leaving a reader to
    notice the contradiction alone.

    A PLAN THAT EXISTS AND WILL NOT READ IS NOT NO PLAN. A file of it that will
    not parse, a shard the index names that is missing, or a key written twice
    (`_read_manifest_assembled`) gives a state carrying `unreadable` - the
    sentence naming the file, the key's path and the hand step - and
    `hasPhases` True: which phases it holds, and whether one runs, is not
    established, and a guard that cannot establish fails loud (SECURITY.md),
    so the step is the one that denies past the free file and
    `plan_gate_cause` names the plan instead of a phase. The key is present
    only on such a state, so every other state is the dict it always was.

    Never raises. On any error it reports the LEAST aggressive state, so a crash in
    here can only relax the gate, never invent a denial."""
    state = dict(_NO_PHASE_STATE)
    try:
        path = Path(root) / manifest_rel
        if not path.exists():
            return state
        state["exists"] = True
        manifest, problem = _read_manifest_assembled(path)
        if problem:
            return dict(state, hasPhases=True, unreadable=problem)
        mio = _load_scripts_module("_manifest_io", "_manifest_io.py")
        if not isinstance(manifest, dict) or mio is None:
            return state
        for phase in manifest.get("phases", []) or []:
            if not isinstance(phase, dict):
                continue
            state["hasPhases"] = True
            if phase.get("mergedAt"):
                if (state["staleClosedPhase"] is None
                        and mio.effective_phase_status(phase) not in mio.TERMINAL):
                    state["staleClosedPhase"] = phase.get("id")
                continue
            if mio.phase_running(phase):
                state["phaseRunning"] = True
                state["runningPhase"] = phase.get("id")
                return state
            # The one a reader sees IN PROGRESS is the one that needs explaining,
            # so a stored in_progress phase is named over an earlier pending one,
            # and the stored status travels with the id: a caller that assumed
            # in_progress once called a pending phase in progress.
            if mio.signoff_due(phase) and (
                    state["signoffDuePhase"] is None
                    or (state["signoffDueStatus"] != "in_progress"
                        and phase.get("status") == "in_progress")):
                state["signoffDuePhase"] = phase.get("id")
                state["signoffDueStatus"] = phase.get("status")
    except Exception:
        # Rebuilt rather than returned half-built: by this point `hasPhases`
        # may be set with no verdict on running, and that pair is the deny rung.
        # Only `exists` survives, since it was established before anything
        # could raise, so the tier falls to the no-phase step.
        return dict(_NO_PHASE_STATE, exists=state["exists"])
    return state


# --- plan-first bypass ----------------------------------------------------------
# How long an armed #no-plan bypass stays live before require-plan treats it as
# never armed (deleting it on its next Post pass). A CONSTANT, not a config key,
# on purpose: the surface for one knob is large (schema, validator, panel
# control, help, docs) and nobody has asked for tunability -- if someone does,
# the upgrade path is a `bypassTtlMinutes` key beside `bypassKeyword` in
# DEFAULTS, threaded through those same places. Legacy bypass slots without
# `armedAtEpoch` are honoured WITHOUT a TTL (fail-open; the 7-day state GC
# still sweeps them).
BYPASS_TTL_SECONDS = 30 * 60

# --- the standing high-risk approval --------------------------------------------
# The owner's answer to the high-risk gate, given once and standing until they
# revoke it, beside the per-phase answer `record-risk-confirmation.py` records for
# a named list of tasks. Both keywords are read off the `prompt` of a
# UserPromptSubmit payload and nothing else (`owner_prompt`): hooks see a human's
# prompts only, and every other text a payload can carry - a tool result, a file
# the payload names, a subagent's prompt, the brief a runner-started writer
# session is given - is text the model could have written.
#
# THE RECORD IS THE JOURNAL, never a state-directory slot: a slot is a file any
# write can make, and nothing here reads one. The arming and revoking rows are
# owner evidence (`_journal_io.OWNER_EVIDENCE`): the reader honours one only
# when `_journal_io.owner_row` finds the prompt hook's via STANDING_VIA and kind
# `owner` on it, and the journal's append refuses such a row to every other
# writer and inside a runner-started session. What this does NOT hold: a same-user
# process can write any file the hook can. Edit-tool writes into the journal are
# refused by `guard-edits.py`, and a forged row stays in a chain that is
# committed and attributed - but no check here tells it from the hook's own.
STANDING_ARM_KEYWORD = "#approve-high-risk"
STANDING_REVOKE_KEYWORD = "#revoke-high-risk"
STANDING_ARMED = "risk.standing.armed"
STANDING_REVOKED = "risk.standing.revoked"
STANDING_USED = "risk.standing.used"
STANDING_VIA = "owner-prompt"
# The prefix of a use row's `details.reason`, naming the arming row it used by
# the first characters of that row's hash; `standing_approval` counts uses by it.
STANDING_USE_REASON = "standing approval %s armed %s"
STANDING_REF_CHARS = 12
PROMPT_EVENT = "UserPromptSubmit"
# The standing review-diverges grant: the same record and reader, its own
# keywords and actions. While armed, the drive answers a review-answer stop
# whose only item is the reviewer's `diverges` with `continue` itself, the
# grant's words as the reason, and writes a DIVERGES_USED row naming the task.
DIVERGES_ARM_KEYWORD = "#approve-diverges"
DIVERGES_REVOKE_KEYWORD = "#revoke-diverges"
DIVERGES_ARMED = "review.diverges.armed"
DIVERGES_REVOKED = "review.diverges.revoked"
DIVERGES_USED = "review.diverges.used"
# grant -> (arm keyword, revoke keyword, armed action, revoked action,
# used action, the name a summary gives it).
STANDING_GRANTS = {
    "high-risk": (STANDING_ARM_KEYWORD, STANDING_REVOKE_KEYWORD, STANDING_ARMED,
                  STANDING_REVOKED, STANDING_USED, "standing high-risk approval"),
    "diverges": (DIVERGES_ARM_KEYWORD, DIVERGES_REVOKE_KEYWORD, DIVERGES_ARMED,
                 DIVERGES_REVOKED, DIVERGES_USED, "standing review-diverges grant"),
}


def owner_prompt(data, env=None):
    """The text the owner typed: the `prompt` of a UserPromptSubmit payload,
    or "" for every other payload. A payload naming an agent is a subagent's,
    whose prompt the model wrote, so it is "" too - and so is any prompt of a
    writer or reviewer session the runner started (`writer_role`, asked of
    `env` or this process's environment): that session's prompt is its brief,
    which the plan and the model wrote, though its payload names no agent. No
    other key is read - `user_prompt`, `message`, a tool result and the
    transcript a payload names are all text a keyword could reach without the
    owner typing it."""
    if not isinstance(data, dict) or data.get("hook_event_name") != PROMPT_EVENT:
        return ""
    if data.get("agent_id") or writer_role(data, env=env) is not None:
        return ""
    prompt = data.get("prompt")
    return prompt if isinstance(prompt, str) else ""


def keyword_typed(prompt, keyword):
    """True when `keyword` stands in `prompt` as a word of its own, case-
    insensitive: a longer token carrying it (`#approve-high-risk-later`) is a
    sentence about the keyword, not the keyword."""
    return bool(re.search(r"(?i)(?:^|\s)" + re.escape(keyword)
                          + r"(?=\s|$|[.,!?;:])", prompt or ""))


def standing_prompt_act(data, grant="high-risk"):
    """"revoke", "arm" or None for one hook payload and one of STANDING_GRANTS.
    A prompt carrying both keywords revokes: the safe reading of an owner who
    typed the word that stops it."""
    arm, revoke = STANDING_GRANTS[grant][:2]
    prompt = owner_prompt(data)
    if not prompt:
        return None
    if keyword_typed(prompt, revoke):
        return "revoke"
    if keyword_typed(prompt, arm):
        return "arm"
    return None


def standing_entry(act, words, session_id, agent, grant="high-risk"):
    """The journal entry for an arming or a revoking prompt: the owner's words
    in `details.reason` as typed (the journal bounds a value and marks the
    cut), STANDING_VIA as the writer, and `kind: "owner"` - the one actor
    kind the environment cannot derive here: the prompt hook runs with the
    session's environment, so `_journal_io.actor_kind` would say `session`.
    The words came from the typed prompt, which is what `owner` asserts."""
    armed = act == "arm"
    _arm, _revoke, armed_action, revoked_action, _used, name = STANDING_GRANTS[grant]
    return {"action": armed_action if armed else revoked_action,
            "summary": ("%s %s by the owner's prompt"
                        % (name, "armed" if armed else "revoked")),
            "details": {"reason": words,
                        "basis": "the prompt of a %s payload" % (PROMPT_EVENT,)},
            "actor": {"sessionId": session_id or None, "via": STANDING_VIA,
                      "kind": "owner", "agent": agent}}


# How far ahead of this clock a standing row's own `ts` may sit before it is
# read as stamped in the future, and ignored: the row's writer chose the stamp.
STANDING_SKEW_SECONDS = 300


def _stamped_ahead(moment, now):
    """Whether the epoch `moment` (`_journal_io.row_moment`) is later than
    `now` plus STANDING_SKEW_SECONDS. A row naming no moment is not ahead."""
    return moment is not None and moment > now + STANDING_SKEW_SECONDS


def _first_seen_bounds(rows, standing, journal):
    """`(bounds, later)` for each row of `standing`, keyed by id(row): the
    earliest moment stamped on any row chained after it in its own file (`prev`
    names the row before), or infinity when none follows, and the ids of those
    rows.

    A row chained after another was written once that one existed, so its stamp
    bounds when the earlier row was first seen. An arming stamped later than
    that bound was ahead of the clock when it was written, whatever the clock
    says now."""
    after = {}
    for r in rows:
        prev = r.get("prev")
        if prev:
            after.setdefault((r.get("_file"), prev), []).append(r)
    out, later = {}, {}
    for r in standing:
        bound, walk, visited = float("inf"), [r], set()
        while walk:
            cur = walk.pop()
            for nxt in after.get((cur.get("_file"), cur.get("hash")), ()):
                if id(nxt) in visited:
                    continue
                visited.add(id(nxt))
                m = journal.row_moment(nxt)
                if m is not None and m < bound:
                    bound = m
                walk.append(nxt)
        out[id(r)] = bound
        later[id(r)] = visited
    return out, later


def standing_approval(rows, grant="high-risk", now=None, sightings=None):
    """What the trail says about the standing approval, over rows in
    `_journal_io.read_all`'s order: `{"armed", "since", "row", "words", "uses",
    "revokedAt"}`.

    The last owner-written arming or revoking row decides, read through
    `_journal_io.last_words`: two sessions' rows in one second carry no order
    between them, so when the newest second holds a revoking among the last
    words it reads as not armed - the reading that asks before a high-risk
    commit - and arming rows alone in it leave the one read last. `row` is the
    arming row's hash prefix, the name a use row cites, and `uses` counts the
    use rows citing THIS arming - a use under an earlier arming went through a
    different approval. A revocation leaves `revokedAt` set until the next
    arming. `tree` is the arming row's `_tree` tag, which only
    `standing_approval_across` sets. `grant` names the STANDING_GRANTS entry
    read; a `diverges` use row cites the arming row the same way.

    A row the reading refuses is not read, and `future` names it by hash
    prefix: a revoking row stamped later than `now` (default: this clock) plus
    STANDING_SKEW_SECONDS, and an arming row whose `ts` names no moment, sits
    ahead of `now`, or sits more than STANDING_SKEW_SECONDS past a row chained
    after it in its own file (`_first_seen_bounds`) - that arming was ahead of
    the clock when first seen, so it stays refused once its stamp has passed.
    `sightings` maps a row's hash to the moment a reader first saw it
    (`standing_sightings`); an arming stamped later than its first sighting is
    refused the same way, for good, and one stamped before it reads at its
    stamp. None reads no sightings. A revoking row then beats every arming row whose moment is not later than
    its own, in any file, except an arming chained after it in its own file:
    that writer wrote the arming second. Raises RuntimeError when the journal
    reader cannot be loaded:
    "not armed" is a claim that case does not support."""
    journal = journal_lib()
    if journal is None:
        raise RuntimeError("the journal reader (_journal_io.py) could not be "
                           "loaded, so the order of the trail cannot be read")
    rows = [r for r in (rows or []) if isinstance(r, dict)]
    position = dict((id(r), i) for i, r in enumerate(rows))

    _arm, _revoke, armed_action, revoked_action, used_action, _name = (
        STANDING_GRANTS[grant])

    clock = time.time() if now is None else now
    standing = [r for r in rows
                if journal.owner_row(r, (armed_action, revoked_action))]
    # Which of the grant's own rows revoke it, asked of the one predicate that
    # reads an owner-evidence action, rather than read off the action by hand.
    revoking = set(id(r) for r in standing
                   if journal.owner_row(r, revoked_action))
    moment = dict((id(r), journal.row_moment(r)) for r in standing)
    seen, chained_after = _first_seen_bounds(rows, standing, journal)

    def refused(r):
        if id(r) in revoking:
            return _stamped_ahead(moment[id(r)], clock)
        first = (sightings or {}).get(str(r.get("hash") or ""))
        return (moment[id(r)] is None or moment[id(r)] > clock
                or (first is not None and moment[id(r)] > first)
                or _stamped_ahead(moment[id(r)], seen[id(r)]))
    future = sorted(str(r.get("hash") or "")[:STANDING_REF_CHARS]
                    for r in standing if refused(r))
    standing = [r for r in standing if not refused(r)]
    readable = set(id(r) for r in standing)

    def words_of(row):
        if id(row) in readable:
            return [("standing", position[id(row)])]
        return []
    last = sorted(journal.last_words(rows, words_of).get("standing", ()))
    said = [rows[i] for i in last]
    revoked = [r for r in said if id(r) in revoking]
    current = None if revoked or not said else said[-1]
    armed_at = moment[id(current)] if current is not None else None
    if armed_at is not None:
        beaten = [r for r in standing if id(r) in revoking
                  and r is not current
                  and id(current) not in chained_after[id(r)]
                  and moment[id(r)] is not None and moment[id(r)] >= armed_at]
        if beaten:
            revoked, current = beaten, None
    revoked_at = revoked[-1].get("ts") if revoked else None
    if current is None:
        return {"armed": False, "since": None, "row": None, "words": None,
                "uses": 0, "revokedAt": revoked_at, "tree": None,
                "future": future}
    ref = str(current.get("hash") or "")[:STANDING_REF_CHARS]
    since = current.get("ts")
    head = STANDING_USE_REASON % (ref, since)
    uses = [r for r in rows if r.get("action") == used_action
            and str((r.get("details") or {}).get("reason") or "") == head]
    return {"armed": bool(ref), "since": since, "row": ref,
            "words": (current.get("details") or {}).get("reason"),
            "uses": len(uses), "revokedAt": None, "tree": current.get("_tree"),
            "future": future}


def _inside_a_repository(path):
    """True when `path` or a directory above it holds a `.git` entry."""
    at = os.path.abspath(path)
    while True:
        if os.path.lexists(os.path.join(at, ".git")):
            return True
        up = os.path.dirname(at)
        if up == at:
            return False
        at = up


def _native_worktree_path(path):
    """git's spelling of a worktree path, made this platform's own only when it
    names a drive: git prints `C:/x/y` on Windows, which `os.path.normpath`
    turns into `C:\\x\\y`, while a drive-less path (`/repo`) is not a native
    Windows path and `normpath` would rewrite it to `\\repo`."""
    return os.path.normpath(path) if os.path.splitdrive(path)[0] else path


def worktree_entries(text, sep="\0"):
    """The non-bare records of `git worktree list --porcelain` output `text`,
    each a dict of git's keys to their values. `sep` is the line separator: NUL
    for the `-z` form, a newline for the plain form older gits print. The
    `worktree` value is git's spelling, run through os.path.normpath only when
    it names a drive, so a Windows path compares equal to one built natively
    and any other path is exactly what git printed."""
    entries, entry = [], {}
    for line in text.split(sep) + [""]:
        if not line:
            if entry.get("worktree") and "bare" not in entry:
                entries.append(entry)
            entry = {}
            continue
        key, _sep, value = line.partition(" ")
        entry[key] = _native_worktree_path(value) if key == "worktree" else value
    return entries


def _head_label(common_or_tree, head_file):
    """The branch the HEAD file `head_file` names, or `common_or_tree`'s
    directory name when it names none (detached, unreadable)."""
    try:
        with open(head_file, "r", encoding="utf-8") as fh:
            head = fh.readline().strip()
    except (OSError, ValueError):
        head = ""
    prefix = "ref: refs/heads/"
    if head.startswith(prefix) and head[len(prefix):]:
        return head[len(prefix):]
    return os.path.basename(os.path.normpath(common_or_tree))


def standing_trees(project):
    """`(trees, why)`: the two places a standing reading reads, as
    `[(path, label)]` - the reading process's own tree first, then the main
    worktree, each path the place the project stands in that tree; `why` None,
    or git's reason when the places could not be named.

    Both are named without asking any tree but the reader's own: one
    `git rev-parse --show-toplevel --git-common-dir --git-dir` run in `project`
    gives this tree's top, the common directory and this tree's own git
    directory, and the main worktree is the common directory's parent. No
    other worktree is listed, read or judged - a linked tree's markers, its
    `.git` file and git's answers asked inside it are all state its writer can
    forge. The main worktree is left out when the common directory is not
    named `.git` (a bare repository or a separate git directory, with no main
    working tree) or is this tree's own. `label` is a tree's branch, read from
    the HEAD file in its git directory, or its directory's name when it is on
    none - never an absolute path, which a committed row would carry off the
    machine. A `project` in no repository at all is its own only tree."""
    trees, why, _missing = _standing_places(project)
    return trees, why


def standing_home(project):
    """`(path, why)`: the one place the prompt hook writes a standing grant row
    (arming and revocation alike), or `(None, reason)` when it has none.

    Every standing reading reads the main worktree (`standing_trees`), so a row
    written there is read by a drive in any checkout and by the main
    checkout's own reading; a row written in a linked tree is read in that tree
    alone. The main worktree is named the way the reading names it - the
    parent of the common directory `project`'s own git names. A `project` in
    no repository is its own only tree and the row goes there; a repository
    with no main working tree (a bare common directory or a separate git
    directory) has no place every reader reads, so the reason is returned."""
    trees, why, missing = _standing_places(project)
    if why:
        return None, why
    if len(trees) > 1:
        return trees[-1][0], None
    if missing:
        return None, missing
    return trees[0][0], None


def _standing_places(project):
    """`standing_trees`' answer plus the reason the main worktree was left out
    because the repository has none (None when it was named, is this tree, or
    there is no repository)."""
    import subprocess
    here = os.path.abspath(project)
    try:
        done = subprocess.run(["git", "-C", here, "rev-parse", "--show-toplevel",
                               "--git-common-dir", "--git-dir"],
                              capture_output=True, text=True, encoding="utf-8",
                              errors="replace", timeout=10)
    except (OSError, subprocess.SubprocessError) as exc:
        return [], "git could not be run: %s" % (exc,), None
    lines = done.stdout.splitlines() if done.returncode == 0 else []
    if len(lines) != 3:
        if not _inside_a_repository(here):
            return [(here, os.path.basename(here))], None, None
        return [], ("git rev-parse refused: %s"
                    % ((done.stderr or "").strip() or "no reason given")), None
    top, common, gitdir = [os.path.normpath(os.path.join(here, x.strip()))
                           for x in lines]
    trees = [(here, _head_label(top, os.path.join(gitdir, "HEAD")))]
    main = os.path.dirname(common)
    if os.path.basename(common) != ".git":
        return trees, None, ("the repository's common git directory is not "
                             "named .git, so it has no main worktree")
    if _same_tree(main, top):
        return trees, None, None
    rel = os.path.relpath(os.path.realpath(here), os.path.realpath(top))
    path = main if rel == os.curdir else _native_worktree_path(
        os.path.join(main, rel))
    return (trees + [(path, _head_label(main, os.path.join(common, "HEAD")))],
            None, None)


def _standing_actions():
    """Every action name a standing grant's rows carry: armed, revoked and used,
    for each grant of STANDING_GRANTS."""
    return sorted(set(action for grant in STANDING_GRANTS.values()
                      for action in grant[2:5]))


def _may_hold_standing_rows(text, actions):
    """Whether the journal file `text` can hold a row a standing reading uses:
    one naming a standing action, or any text spelling a character as an
    escape, which a name could be written through."""
    return "\\u" in text or any(action in text for action in actions)


def _standing_rows_of_tree(journal, path, config, actions, parsed):
    """`(rows, problems)`: the rows of `path`'s journal a standing reading can
    use, in `read_all_reporting`'s order, and one sentence for each file that
    could not be read or directory that could not be listed.

    A file naming none of `actions` holds no arming, revoking or use row, and
    the rows chained after a standing row sit in that row's own file, so it is
    read as text and not parsed. `parsed` is the set of `(name, text)` pairs
    already parsed for an earlier tree, which this call adds to: a file
    byte-identical to one of them yields rows the pool already holds, and the
    trees of one repository mostly carry the same committed files."""
    def wants(name, text):
        if (name, text) in parsed or not _may_hold_standing_rows(text, actions):
            return False
        parsed.add((name, text))
        return True
    return journal.read_all_reporting(path, config, wants=wants)


def read_tree_journals(project, config=None, own=None):
    """`{"rows", "trees", "unread"}`: the journals of the two trees a standing
    reading reads (`standing_trees`) pooled,
    the labels of the trees read, and the reasons any tree's journal could not
    be read. One reading serves every grant, so a caller asking after several
    passes it to each `standing_approval_across`.

    `own` is `(rows, problems)` as `_journal_io.read_all_reporting(project,
    config)` returned them, for a caller that has read this tree's journal
    already: the tree standing at `project` is then not read again. Every other
    tree is read for the files that can hold a standing row only
    (`_standing_rows_of_tree`). Each row of a pooled tree carries `_file`
    prefixed by that tree's position and `_tree` naming it, and one row
    appearing in several trees - a committed journal file every branch carries
    - is kept once, by hash.
    Raises RuntimeError when the journal reader cannot be loaded."""
    journal = journal_lib()
    if journal is None:
        raise RuntimeError("the journal reader (_journal_io.py) could not be "
                           "loaded, so the order of the trail cannot be read")
    if config is None:
        config = load(project)
    trees, why = standing_trees(project)
    unread = [why] if why else []
    actions = _standing_actions()
    mine = os.path.realpath(project)
    pooled, seen, parsed = [], set(), set()
    for index, (path, label) in enumerate(trees):
        try:
            if own is not None and os.path.realpath(path) == mine:
                rows, problems = own
            else:
                rows, problems = _standing_rows_of_tree(journal, path, config,
                                                        actions, parsed)
        except Exception as exc:                               # noqa: BLE001
            rows, problems = [], ["%s: %s" % (type(exc).__name__, exc)]
        unread.extend("the journal of tree %s: %s" % (label, p) for p in problems)
        for row in rows:
            ref = row.get("hash")
            if ref and ref in seen:
                continue
            if ref:
                seen.add(ref)
            row = dict(row)
            row["_file"] = "%d:%s" % (index, row.get("_file") or "")
            row["_tree"] = label
            pooled.append(row)
    return {"rows": pooled, "trees": [label for _path, label in trees],
            "unread": unread}


# The reading tree's record of when it first saw each owner-written arming
# row, under its own state directory: `{"rows": {row hash: epoch}}`.
STANDING_SIGHTINGS_FILE = "standing-first-seen.json"
# The file a writer of that record holds an exclusive lock on, beside it.
STANDING_SIGHTINGS_LOCK = "standing-first-seen.json.lock"
# How long a writer waits for that lock before reading the record as unwritable.
SIGHTINGS_LOCK_WAIT = 5.0


def _read_sightings(path):
    """`(record, problem)` for the first-seen record at `path`: an absent file
    is an empty record, and an unreadable or misshapen one is `(None, why)`,
    since a lost sighting would let a row stamped ahead read as seen late."""
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except FileNotFoundError:
        return {}, None
    except (OSError, ValueError) as exc:
        return None, "%s: %s" % (type(exc).__name__, exc)
    rows = data.get("rows") if isinstance(data, dict) else None
    if not isinstance(rows, dict) or not all(
            isinstance(v, (int, float)) and not isinstance(v, bool)
            for v in rows.values()):
        return None, 'it holds no {"rows": {hash: epoch}} object'
    return dict((str(k), float(v)) for k, v in rows.items()), None


def standing_sightings(project, config, rows, now, write=True):
    """`(record, problem)`: the first-seen moment of every owner-written arming
    row of `rows`, keyed by its hash, as the record in `project`'s own state
    directory holds it, with each hash it lacked entered at `now` and written
    back. `problem` names why the record could not be read or written, and
    `record` is then None: the caller reads not armed.

    `write=False` reads the record and writes nothing: a hash it lacks is left
    out, which `standing_approval` reads as a row first seen at the reading
    clock, the moment a writing reading would have entered.

    The record only ever gains a hash or keeps the earlier of two moments, and
    the re-read and the write happen under one lock, so a reader racing another
    loses no sighting."""
    state_dir = os.path.join(str(project), str((config or {}).get("stateDir")
                                               or DEFAULTS["stateDir"]))
    path = os.path.join(state_dir, STANDING_SIGHTINGS_FILE)
    record, problem = _read_sightings(path)
    if problem is not None:
        return None, "the first-seen record %s could not be read: %s" % (
            path, problem)
    journal = journal_lib()
    if journal is None:
        return None, ("the journal reader (_journal_io.py) could not be loaded, "
                      "so no arming row can be told from a forged one")
    arming = tuple(entry[2] for entry in STANDING_GRANTS.values())
    new = sorted(set(str(r.get("hash")) for r in rows
                     if isinstance(r, dict) and r.get("hash")
                     and journal.owner_row(r, arming))
                 - set(record))
    if not new or not write:
        return record, None
    try:
        return _add_sightings(
            path, os.path.join(state_dir, STANDING_SIGHTINGS_LOCK), record,
            new, now), None
    except (OSError, ValueError) as exc:
        return None, "the first-seen record %s could not be written: %s" % (
            path, exc)


def _try_lock(fd):
    """True when this process now holds the exclusive lock on `fd`, False when
    another holds it. `flock` where the platform has it, else `msvcrt`'s byte
    lock; both are released by the kernel when the holder dies."""
    try:
        import fcntl
    except ImportError:
        import msvcrt
        try:
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
            return True
        except OSError:
            return False
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except OSError:
        return False


def _lock_sightings(lock):
    """The open descriptor holding the exclusive lock on the file `lock`, taken
    within `SIGHTINGS_LOCK_WAIT` seconds. Raises OSError when it cannot be
    opened or is still held at the deadline."""
    os.makedirs(os.path.dirname(lock) or ".", exist_ok=True)
    fd = os.open(lock, os.O_RDWR | os.O_CREAT | getattr(os, "O_BINARY", 0),
                 0o600)
    deadline = time.monotonic() + SIGHTINGS_LOCK_WAIT
    try:
        while not _try_lock(fd):
            if time.monotonic() >= deadline:
                raise OSError("the lock %s is held by another reader" % lock)
            time.sleep(0.01)
    except BaseException:
        os.close(fd)
        raise
    return fd


def _add_sightings(path, lock, record, new, now):
    """The record at `path` re-read, merged with `record` and with each hash of
    `new` entered at `now`, every hash keeping its earliest moment, and written
    back, the re-read and the write under one exclusive lock on the file `lock`
    so a concurrent writer's sighting is in the re-read or is written after
    this one. Raises OSError when the lock, the re-read or the write fails."""
    fd = _lock_sightings(lock)
    try:
        fresh, problem = _read_sightings(path)
        if problem is not None:
            raise OSError(problem)
        merged = dict(record)
        for ref, moment in fresh.items():
            merged[ref] = min(moment, merged.get(ref, moment))
        for ref in new:
            merged[ref] = min(now, merged.get(ref, now))
        atomic_write_text(path, json.dumps({"rows": merged}, indent=1,
                                           sort_keys=True) + "\n")
        return merged
    finally:
        os.close(fd)


def standing_approval_across(project, config=None, grant="high-risk",
                             reading=None, now=None, record=True):
    """`standing_approval`'s reading over the journals of the reading
    process's own tree and the main worktree (`standing_trees`), with `tree`
    naming the tree that holds the live arming row and `unread` the reasons
    either journal, or this tree's first-seen record, could not be read.

    The approval is the owner's answer for the repository, while each tree
    keeps its own journal: the hook writes every arming and revoking row in
    the main worktree (`standing_home`), which every reading reads, while a
    row that stands in a linked tree is seen by that tree's readings alone.
    The rows are pooled (`read_tree_journals`) and read by `standing_approval`, whose
    `journal.last_words` ordering rule holds across trees as within one: each
    tree is a writer of its own. A tree whose journal cannot be read, or trees
    that cannot be listed, read as NOT armed: a revocation could be in the
    journal nobody read, and not armed is the reading that asks. `config`
    places the journal in every tree - its paths are relative to the project,
    so they name the same place in each checkout; None loads `project`'s own
    config, so no tree is read under a config that tree holds. `reading` is a
    `read_tree_journals` answer already taken, which this call then reads
    instead of the trees.

    Each arming row is read at no later than the moment this tree first saw
    it (`standing_sightings`), so a row stamped ahead of the clock does not
    arm once the clock passes its stamp; a record that cannot be read or
    written is named in `unread` and reads as NOT armed. `record=False` is the
    reading for a caller that must write nothing: it reads the record without
    adding the rows it has not seen, and gives the verdict a recording reading
    at the same `now` would give. `now` is the reading clock (default: this
    clock). Raises RuntimeError as `standing_approval`
    does."""
    if config is None:
        config = load(project)
    if reading is None:
        reading = read_tree_journals(project, config)
    clock = time.time() if now is None else now
    sightings, problem = standing_sightings(project, config, reading["rows"],
                                            clock, write=record)
    state = standing_approval(reading["rows"], grant, now=clock,
                              sightings=sightings or {})
    state["trees"] = list(reading["trees"])
    state["unread"] = list(reading["unread"]) + ([problem] if problem else [])
    if state["unread"]:
        state.update({"armed": False, "since": None, "row": None,
                      "words": None, "tree": None})
    return state


# --- the owner's typed answer to a drive stop ----------------------------------
# A drive stop offers option words (`phase.drive.stop.options`) and the answer
# is given by `drive-phase.py answer <word>`, which any session can run - so the
# answer row alone cannot say whether the owner chose the word or the
# orchestrating model did. The prompt hook writes an OWNER_PROMPT_ACTION row
# when a typed prompt (`owner_prompt`) carries one of an open stop's words, and
# the drive's answer row cites it (`owner_prompt_row`) or says no owner prompt
# named the word.
#
# THE STOP IS NAMED BY ITS OWN JOURNAL ROW. The row holds the word, the phase,
# the stop's decision and subject, and in `parent` the hash prefix of the
# `drive.stop` row the drive appended when it opened that stop (`stop_row`),
# whose `ts` is when the stop was put. A stamp alone would have to be compared,
# and two stops of one decision put in the same second would read as one; the
# drive.stop row is one stop. The answer row names the owner row the same way,
# in its own `parent`. A stop with no drive.stop row (its append failed) cannot
# be named, so a word typed for it is recorded with `parent` null and no answer
# cites it.
#
# NEVER THE PROMPT TEXT: unlike an approval, the word is the whole of what is
# answered for, and the rest of a prompt is whatever else the owner said.
# Owner evidence like the standing rows, held to the same writer by
# `_journal_io.owner_row`, and forgeable the same way: a same-user process can
# write a row carrying STANDING_VIA into the file by hand.
OWNER_PROMPT_ACTION = "owner.prompt"
DRIVE_STOP_ACTION = "drive.stop"
OWNER_PROMPT_NONE = ("no owner prompt named this word for this stop, so the "
                     "answer came from the session and is not shown to be the "
                     "owner's")


def open_drive_stops(plan):
    """`(phase id, stop)` for every phase of `plan` whose drive record holds a
    stop still open - the reading of `_decide.open_stop`, which a hook may not
    import: a `parked` dict naming a decision. A plan that is not a dict holds
    none."""
    phases = plan.get("phases") if isinstance(plan, dict) else None
    found = []
    for phase in phases if isinstance(phases, list) else ():
        record = phase.get("drive") if isinstance(phase, dict) else None
        stop = record.get("stop") if isinstance(record, dict) else None
        parked = stop.get("parked") if isinstance(stop, dict) else None
        if isinstance(parked, dict) and parked.get("decision"):
            found.append((str(phase.get("id")), stop))
    return found


def typed_stop_words(prompt, plan):
    """`(phase id, stop, word)` for each open stop's option word standing in
    `prompt` as a word of its own (`keyword_typed`)."""
    typed = []
    for phase_id, stop in open_drive_stops(plan):
        options = stop.get("options")
        for word in options if isinstance(options, list) else ():
            if isinstance(word, str) and word.strip() \
                    and keyword_typed(prompt, word):
                typed.append((phase_id, stop, word))
    return typed


def _details_of(row):
    return row.get("details") if isinstance(row.get("details"), dict) else {}


def _row_ref(row):
    return str(row.get("hash") or "")[:STANDING_REF_CHARS] or None


def stop_row(rows, phase_id, stop):
    """The hash prefix of the newest `drive.stop` row in `rows` recording
    `stop` on `phase_id` - its decision and subject, written no earlier than
    the stop's `at` - or None when the journal holds none.

    Both stamps are compared as moments (`ts_epoch`), not as text, so a row
    stamped before `at` is not found and one stamped at `at` is. Only the
    whole-second `%Y-%m-%dT%H:%M:%SZ` spelling is read as a moment: any other
    spelling - fractional seconds, an offset, a space for the `T` - names no
    moment to `ts_epoch`, so a row so stamped is treated as unshown (not found,
    however late it was written) and such an `at` finds nothing. A stop with no
    `at` sets no bound."""
    at = stop.get("at")
    floor = ts_epoch(at) if at else float("-inf")
    if floor is None:
        return None
    found = None
    for row in rows or ():
        if not (isinstance(row, dict) and row.get("action") == DRIVE_STOP_ACTION):
            continue
        d = _details_of(row)
        moment = ts_epoch(row.get("ts"))
        if (str(d.get("phaseId")) == str(phase_id)
                and d.get("decision") == stop.get("decision")
                and d.get("subject") == stop.get("subject")
                and moment is not None and moment >= floor):
            found = _row_ref(row) or found
    return found


def owner_answer_entries(typed, rows, session_id, agent):
    """The journal entries for one prompt's `typed_stop_words`, `rows` the
    journal the stops are looked up in: the word, the phase, the stop's
    decision and subject, and its drive.stop row in `parent`. The prompt
    itself is in none of them. `kind: "owner"` for the reason
    `standing_entry` gives."""
    return [{"action": OWNER_PROMPT_ACTION, "target": phase_id,
             "summary": "the owner's prompt named %s at the %s stop of %s"
                        % (word, stop.get("decision"), phase_id),
             "details": {"word": word, "phaseId": phase_id,
                         "decision": stop.get("decision"),
                         "subject": stop.get("subject"),
                         "parent": stop_row(rows, phase_id, stop),
                         "basis": "the prompt of a %s payload" % (PROMPT_EVENT,)},
             "actor": {"sessionId": session_id or None, "via": STANDING_VIA,
                       "kind": "owner", "agent": agent}}
            for phase_id, stop, word in typed]


def owner_prompt_row(rows, phase_id, stop, word):
    """The hash prefix of the newest owner-written OWNER_PROMPT_ACTION row in
    `rows` naming `word` for `stop` on `phase_id` - the stop named by its
    drive.stop row (`stop_row`) - or None when no such row is there, or the
    stop has no row to be named by."""
    named = stop_row(rows, phase_id, stop)
    journal = journal_lib()
    if not named or journal is None:
        return None
    found = None
    for row in rows or ():
        if not journal.owner_row(row, OWNER_PROMPT_ACTION):
            continue
        d = _details_of(row)
        if (str(d.get("phaseId")) == str(phase_id) and d.get("parent") == named
                and d.get("word") == word):
            found = _row_ref(row) or found
    return found


def standing_use_entry(task_id, phase_id, digest, approval):
    """The journal entry one commit under the standing approval writes: the
    task, its scope digest, the arming row it used, and in `basis` the tree
    whose journal holds that row (`standing_approval_across`)."""
    return {"action": STANDING_USED,
            "summary": ("%s: high-risk commit under the standing approval armed %s"
                        % (task_id, approval.get("since"))),
            "details": {"taskId": str(task_id), "phaseId": str(phase_id),
                        "basis": ("scope digest %s; the arming row is in the "
                                  "journal of tree %s" % (digest, approval.get("tree"))),
                        "reason": STANDING_USE_REASON % (approval.get("row"),
                                                         approval.get("since"))},
            "actor": {"sessionId": os.environ.get("CLAUDE_CODE_SESSION_ID"),
                      "via": "cli"}}


def diverges_use_entry(task_id, phase_id, findings, approval):
    """The journal entry one review-diverges stop answered under the standing
    grant writes: the task, how many reviewer findings stay open for sign-off
    triage, and the arming row it cited, in the form `standing_approval`
    counts."""
    return {"action": DIVERGES_USED,
            "summary": ("%s: review diverges answered continue under the standing "
                        "grant armed %s" % (task_id, approval.get("since"))),
            "details": {"taskId": str(task_id), "phaseId": str(phase_id),
                        "basis": ("%d finding(s) stay open for sign-off triage; the "
                                  "arming row is in the journal of tree %s"
                                  % (findings, approval.get("tree"))),
                        "reason": STANDING_USE_REASON % (approval.get("row"),
                                                         approval.get("since"))},
            "actor": {"sessionId": os.environ.get("CLAUDE_CODE_SESSION_ID"),
                      "via": "cli"}}


def journal_lib():
    """`_journal_io`, loaded the way every hook here loads it, or None."""
    return _load_journal_lib()

# --- plan gate ----------------------------------------------------------------
# The tiers `planGate` may pin, in escalation order. validate-config.py mirrors
# this as PLAN_GATE_MODES (its FINDING enum, which the panel's select reads);
# the two are pinned together by that validator's selftest.
PLAN_GATE_TIERS = ("observe", "warn", "ask", "deny")

# The graded ladder, in order: each step the evidence can put a repository on,
# and the tier that step resolves to. `plan_gate_step` names the step and
# `plan_gate_mode` reads its tier off this table, so a caller that has to say
# WHY a tier is in force (the deny text, the doctor's row) asks for the step and
# cannot disagree with the tier. A pinned tier (`planGate`, legacy `enforce`)
# is not a step: it outranks every row.
PLAN_GATE_LADDER = (
    ("no-manifest", "observe"),
    ("no-phase", "warn"),
    ("nothing-running", "deny"),
    ("phase-running", "deny"),
)


def plan_gate_knob(cfg):
    """The `planGate` override: one of PLAN_GATE_TIERS, or None when unset.

    Fail-open on a typo, and openly: a value outside the enum reads as UNSET
    (the graded ladder), never as deny -- the validator makes the typo a
    FINDING, so it is caught where it can be read rather than silently obeyed
    as something else."""
    try:
        val = (cfg or {}).get("planGate")
        if isinstance(val, str) and val in PLAN_GATE_TIERS:
            return val
    except Exception:
        pass
    return None


def plan_gate_step(cfg, state):
    """Which rung decides the tier: "planGate" or "enforce" when a tier is
    pinned by hand, otherwise the PLAN_GATE_LADDER step the evidence names.

    A state without `hasPhases` (a caller that built one by hand) reads as
    holding no phase - the less aggressive step, so such a caller keeps the tier
    it had. Never raises; on any error it names the least aggressive step."""
    try:
        if plan_gate_knob(cfg):
            return "planGate"
        if enforce_always(cfg):
            return "enforce"
        st = state or {}
        if not st.get("exists"):
            return "no-manifest"
        if st.get("phaseRunning"):
            return "phase-running"
        return "nothing-running" if st.get("hasPhases") else "no-phase"
    except Exception:
        return "no-manifest"


def plan_gate_mode(cfg, state):
    """Resolve evidence into "observe" | "warn" | "ask" | "deny".

    The product is plan-first development, mechanically enforced. In a repo with no
    manifest there is no plan, so there is nothing to enforce — what a deny does
    there is rate-limit edits, which is a different and worse product sharing a code
    path. It is also the strongest claim this plugin makes on the weakest evidence it
    has, which is the one thing every other surface here refuses to do: the routing
    advisory stays silent until it has three comparable tasks, and the cost report
    prints the thresholds behind every number.

    So the gate is graded the same way:

        no manifest                  -> observe   (record, never block)
        manifest holding no phase    -> warn      (advisory)
        phases, none running         -> deny      (past the free file)
        manifest + a phase running   -> deny      (full enforcement)

    THE THIRD ROW IS A STEP OF ITS OWN, not a widening of the fourth. A plan
    that holds phases is a repository that has adopted plan-first work, and an
    edit past the session's free file there is work happening outside any
    phase: reported only after it landed, it let a session change several files
    before a phase existed. So it is refused before it lands, and the refusal
    names the commands that add and start a phase. The free file stays free,
    and a manifest holding no phase keeps the advisory tier - nothing has been
    planned there yet, so there is nothing to start. The rows are
    PLAN_GATE_LADDER, and `plan_gate_step` says which one is in force.

    `planGate` (v0.34) pins one tier by hand — "observe" | "warn" | "ask" |
    "deny" — and wins over everything below, including `enforce`: it is the
    newer, more explicit spelling, and when the two disagree the one that can
    say all four things beats the one that can only say deny. "ask" surfaces
    each out-of-plan edit for the human's approval; "observe" is the only
    setting that LOWERS the gate below its evidence, which the doctor warns
    about when a phase is running.

    `enforce: true` restores always-on deny for anyone who wants it — as a decision
    someone made, rather than a default that surprises a stranger. It is the
    legacy spelling of `planGate: "deny"`.

    WHAT ELSE READS THIS, because the reach is the promise and it used to be
    understated in every place it was written down. `require-plan.py` grades the
    Edit/Write path here; `guard-secrets-read.py` grades its shell-write branch
    here, so `sed -i src/x.ts` and `Edit src/x.ts` cannot disagree; and
    `guard-bash-writes.py` grades its plan-coverage class here — it did not,
    and an advisory that cried wolf in a repo which never opted in was how a
    stranger met this plugin. Only the plan-coverage claim is graded. A guard whose
    claim binds to evidence of its own — a secret path, a held lock, a journal file
    — needs no tier to be right and reports at all of them.

    THE TIER IS HALF OF THE VERDICT; THE FREE-FILE SLOT IS THE OTHER HALF.
    `trivialLineThreshold` allows a session's first uncovered code file before
    any tier is asked, and that slot is `trivial_slot` — one reader, one
    writer, asked by `require-plan.py` for an edit and by
    `guard-secrets-read.py` for a shell write — so a file spent through either
    tool is spent for both, and a change's size is `text_magnitude` through
    either: an edit's new text, or the text a shell command carries. So the
    same change gets one verdict - WITH ONE EXCEPTION, decided rather than
    open: a shell write whose command does not state its content (it
    computes or fetches it) cannot be measured before it runs, and takes the
    slot exactly as an Edit within the threshold would (decided 2026-10-06).
    It is measured afterwards, by the PostToolUse arm: `guard-bash-writes.py`
    reads the slot, sizes the diff the write left with `change_magnitude`,
    and reports a slot file over `trivialLineThreshold` with its magnitude and
    the threshold. That is a report and not a refusal - the write has
    already landed - so at the deny tier an oversized unstated shell write
    still lands where an Edit of the same size would have been refused."""
    try:
        knob = plan_gate_knob(cfg)
        if knob:
            return knob
        step = plan_gate_step(cfg, state)
        if step == "enforce":
            return "deny"
        return dict(PLAN_GATE_LADDER).get(step, "observe")
    except Exception:
        return "observe"


def plan_gate_cause(cfg, state, manifest_rel):
    """The sentence a deny ends with, naming the rung that actually put the gate
    there (`plan_gate_step`): a pin, the legacy `enforce`, a plan holding phases
    with none running, or the phase that is. One copy, so a refusal cannot say
    "a phase is in_progress" when none is - which is what a cause written per
    hook said once the ladder grew a deny step with nothing running. Asked only
    once the tier is deny - or, for a plan that will not read, once the tier is
    warn and pinned, where the warn text says the same cause. So a `planGate` pin
    here is named for the tier it sets."""
    step = plan_gate_step(cfg, state)
    unreadable = (state or {}).get("unreadable")
    # A plan that will not read is named whatever step chose the tier: a pin
    # outranks the evidence, but the reader still needs the file, the key and
    # the repair, which no pinned sentence carries.
    also = ("" if not unreadable else
            " The plan in %s also cannot be read: %s. An edit to the plan's "
            "own files is how the repair lands, and stays allowed."
            % (manifest_rel, unreadable))
    if step == "planGate" and plan_gate_knob(cfg) != "deny":
        # A pin below deny (warn is the one that reaches a plan that will not
        # read) holds the tier whatever the plan says; it refuses nothing.
        return ("planGate is set to \"%s\" in .claude/audit.config.json - "
                "that tier holds regardless of what is running.%s"
                % (plan_gate_knob(cfg), also))
    if step == "planGate":
        return ("planGate is set to \"deny\" in .claude/audit.config.json - "
                "refused regardless of what is running.%s" % also)
    if step == "enforce":
        return ("enforce: true is set in .claude/audit.config.json (legacy; "
                "planGate: \"deny\" says the same) - refused regardless of "
                "what is running.%s" % also)
    if step == "nothing-running" and unreadable:
        return ("The plan in %s cannot be read, so which phases run is not "
                "established and an edit past this session's free file is "
                "refused until it is repaired: %s. An edit to the plan's own "
                "files is how the repair lands, and stays allowed."
                % (manifest_rel, state["unreadable"]))
    if step == "nothing-running":
        return ("The plan in %s holds phases, but no phase is in_progress, so "
                "an edit past this session's free file is refused before it "
                "lands." % manifest_rel)
    return ("Phase %s is in_progress, so edits are held to the plan."
            % ((state or {}).get("runningPhase") or "?"))


def enforce_always(cfg):
    """`enforce: true` -> the plan gate denies regardless of evidence."""
    try:
        val = (cfg or {}).get("enforce")
        if isinstance(val, bool):
            return val
    except Exception:
        pass
    return bool(DEFAULTS.get("enforce", False))


# --- executor gate policy ------------------------------------------------------
# Before this key existed the executor ran a task's whole gate itself and the
# orchestrator ran the SAME gate again with `--record`, because only the recorded
# run is evidence — two full-suite runs per task, always, with no lever anywhere
# in this tree to say otherwise. An operator who suppressed the executor's own
# run in every spawn prompt measured that as the largest single saving of a whole
# wave and wrote the suppression into a handoff note — which the next session,
# not having read that file, paid for twice over. `_config_rules.py` mirrors this
# tuple as its own RUNS_GATE_MODES (the FINDING enum the panel's Settings select
# reads); the two are pinned together by that validator's own selftest, the same
# shape PLAN_GATE_TIERS/PLAN_GATE_MODES already use one section up.
RUNS_GATE_MODES = ("never", "own-tests", "full")

# `review.perTask`'s words. `_config_rules.py` mirrors this tuple as its own
# REVIEW_PER_TASK_MODES and pins the two together, RUNS_GATE_MODES's shape.
REVIEW_PER_TASK_MODES = ("always", "phase", "signals")


def executor_gate_policy(cfg):
    """`executor.runsGate`: one of RUNS_GATE_MODES, the default when the key is
    ABSENT, or None when it is SET to something outside the vocabulary.

    Absent is not the same finding as invalid, on purpose — most repositories
    write nothing here and should get the cheap reading without having to ask
    for it, while a value outside RUNS_GATE_MODES is a typo nobody meant, and
    folding it into the default would make a mistake look like a decision.
    `validate_config` (scripts/config/_config_rules.py) reports that typo as a
    FINDING at the file level; this is what a caller sees for it at the value
    level, and neither one silently guesses which reading the operator meant.

    Resolved by the ORCHESTRATOR at spawn time — the same moment it resolves
    which skills to hand the executor — and folded into the spawn prompt as an
    explicit word, never left for the subagent to look up on its own. No hook
    reads this key; it lives in DEFAULTS for the reason `ui`, `priority` and
    `portability` do — this dict is the one place the whole config's shape is
    stated, whether or not a hook consults a given key."""
    try:
        block = (cfg or {}).get("executor")
        if not isinstance(block, dict) or "runsGate" not in block:
            return DEFAULTS["executor"]["runsGate"]
        reading = block["runsGate"]
    except Exception:
        return DEFAULTS["executor"]["runsGate"]
    return reading if reading in RUNS_GATE_MODES else None


def executor_context_bound_hours(cfg):
    """`executor.maxHours`: what the key would bound - how many hours a single
    spawned executor could be CONTINUED onto further tasks (never re-spawned)
    before the orchestrator handed it back - as the number, the DOCUMENTED
    DEFAULT when the key is ABSENT, or None when it is set to something outside
    its vocabulary - a positive number, and nothing else. Status: validated
    and shown in the panel, read by no run.

    Absent-vs-invalid is the same distinction `executor_gate_policy` draws
    for its own key, for the same reason: most projects write nothing here
    and should get a sane bound without asking for one, while zero, a
    negative number or a non-numeric value is a mistake nobody meant, and
    folding it into the default would make the mistake read as a decision.
    `validate_config` (`scripts/config/_config_rules.py`) reports that
    mistake as a FINDING at the file level; this is what a caller sees for
    it at the value level.

    Validated and shown in the panel, read by no run: the drive hands a
    session one task and never a second (`reference/execute-task.md`'s
    continuation rule), so nothing asks whether a running agent should be
    handed its next task, and nothing enforces the number. The default this returns
    (`DEFAULTS["executor"]["maxHours"]`) is the same figure
    `reference/execute-task.md` states for the reader who never sets the
    key — `tests/test__config.py` reads both and fails if they part ways."""
    try:
        block = (cfg or {}).get("executor")
        if not isinstance(block, dict) or "maxHours" not in block:
            return DEFAULTS["executor"]["maxHours"]
        reading = block["maxHours"]
    except Exception:
        return DEFAULTS["executor"]["maxHours"]
    if isinstance(reading, bool) or not isinstance(reading, (int, float)):
        return None
    return reading if reading > 0 else None


def drive_without_model_enabled(cfg):
    """`executor.driveWithoutModel`, default true (a non-bool is ignored, not
    trusted): whether a typed run verb may start `drive-phase.py auto` from the
    prompt hook. It takes effect on every config, `executor.writerModel` set or
    not: every writer is a session either way."""
    try:
        block = (cfg or {}).get("executor")
        reading = block.get("driveWithoutModel") if isinstance(block, dict) else None
    except Exception:
        reading = None
    if isinstance(reading, bool):
        return reading
    return DEFAULTS["executor"]["driveWithoutModel"]


def autonomy_enabled(cfg):
    """`executor.autonomy`, default true (a non-bool is ignored, not trusted):
    whether the step driver answers a decision that needs no judgement with
    its default itself and goes on."""
    try:
        block = (cfg or {}).get("executor")
        reading = block.get("autonomy") if isinstance(block, dict) else None
    except Exception:
        reading = None
    if isinstance(reading, bool):
        return reading
    return DEFAULTS["executor"]["autonomy"]


def carry_lows_to(cfg):
    """`review.carryLowsTo`: the task or bug id a triage's open low findings
    are carried to by the step driver itself, or None - unset, empty, or not
    a string, each read as "a human answers the triage"."""
    try:
        block = (cfg or {}).get("review")
        reading = block.get("carryLowsTo") if isinstance(block, dict) else None
    except Exception:
        reading = None
    if isinstance(reading, str) and reading.strip():
        return reading.strip()
    return None


# --- whose change is it: the command's own window -------------------------------
# Two hooks answer "did THIS tool call write that path" - the journal recorder for
# the manifest and the config, the bash-write guard for the tree - and each used
# to answer it against its own memory of the LAST call: a slot refreshed at the
# call's start in one, `seenDirty` from the session's previous Bash call in the
# other. A peer that wrote in the gap or inside the call was read as this call's
# write, in both. The answer is bound to the call itself instead: PreToolUse
# records when the call started, and a path is the call's only if it changed at or
# after that moment.
#
# EVIDENCE IN ORDER. A digest of the path that a journal row already holds is the
# strongest (the recorder uses it: a state some row accounts for was written by
# whoever wrote that row). Where no digest from before the start exists - the
# guard sees only that git lists a path as dirty - the file's mtime is the
# evidence, and it is the stated fallback, not an equal: an mtime can be touched,
# and a filesystem rounds it, so the comparison errs toward `True` (the call
# keeps the finding) by `WINDOW_SLACK_SECONDS`.
#
# NO START RECORDED IS "UNKNOWN", NEVER "NOW". A host that never ran the Pre pass
# (the hook disabled, a payload the harness did not send) leaves callers with
# `None`, and every caller keeps its previous behaviour for it rather than
# inventing a window.
CALL_START_FILE = "call-start-%s.json"
# The key a per-call record keeps the call's `tool_use_id` under: the
# call-start record here, and journal-writes.py's edit-lane slot.
CALL_ID_KEY = "toolUseId"
WINDOW_SLACK_SECONDS = 2
_SAFE_KEY = re.compile(r"[^A-Za-z0-9._-]+")


def writer_key(data):
    """The session, and the subagent when a subagent made the call - the key
    per-call state is kept under. Two agents of one session share `session_id`,
    so a slot keyed by the session alone let one agent's Pre refresh the
    baseline another agent's running command is judged against. The main
    agent's key is the session alone."""
    sid = _SAFE_KEY.sub("-", str((data or {}).get("session_id") or "")).strip("-.")
    sid = (sid or "no-session")[:40]
    if not is_subagent(data):
        return sid
    agent = _SAFE_KEY.sub("-", agent_of(data)).strip("-.")[:40]
    return "%s-%s" % (sid, agent or UNNAMED_AGENT)


def _call_start_path(root, cfg, data):
    return os.path.join(str(root), str(cfg.get("stateDir") or DEFAULTS["stateDir"]),
                        CALL_START_FILE % writer_key(data))


def record_call_start(root, cfg, data, now=None, call=None):
    """PreToolUse: note when this writer's call began. Returns the file path, or
    None when it could not be written - never raises, because a hook that
    cannot note a start has lost only the window, not the tool call.

    `call` is the call's `tool_use_id`, kept under `CALL_ID_KEY` in the same
    record and the same write, so `call_start(..., call=)` can tell this
    call's start from one an earlier call's Pre left. A record written in two
    steps would, between them, be a start naming no call."""
    try:
        path = _call_start_path(root, cfg, data)
        ensure_local_dir(os.path.dirname(path))
        held = {"at": time.time() if now is None else now}
        if call is not None:
            held[CALL_ID_KEY] = call
        atomic_write_text(path, json.dumps(held))
        return path
    except Exception:
        return None


def call_start(root, cfg, data, call=None):
    """When this writer's current call began, as epoch seconds, or None when no
    Pre pass recorded one (see NO START RECORDED above). With `call`, only a
    record naming that `tool_use_id` answers: a Pre that never ran for this
    call leaves the record of an earlier one, whose start bounds nothing
    here. A record that is not an object, or whose moment is not a number, is
    no start; never raises."""
    try:
        with open(_call_start_path(root, cfg, data), "r", encoding="utf-8") as fh:
            held = json.load(fh)
    except Exception:
        return None
    if not isinstance(held, dict):
        return None
    if call is not None and held.get(CALL_ID_KEY) != call:
        return None
    at = held.get("at")
    if isinstance(at, bool) or not isinstance(at, (int, float)):
        return None
    return float(at)


def changed_in_window(path, start):
    """Did `path` change at or after `start`? True / False, or None when that
    cannot be told (no start, or the file's mtime cannot be read - a deleted
    path has none). A caller that gets None keeps the finding."""
    if start is None:
        return None
    try:
        return os.path.getmtime(str(path)) >= start - WINDOW_SLACK_SECONDS
    except OSError:
        return None


def ts_epoch(ts):
    """A journal row's `%Y-%m-%dT%H:%M:%SZ` stamp as epoch seconds, or None."""
    import calendar
    try:
        return calendar.timegm(time.strptime(str(ts), "%Y-%m-%dT%H:%M:%SZ"))
    except Exception:
        return None


def window_peers(root, cfg, data, start, rels=()):
    """Other sessions with evidence of writing inside this call's window.

    -> sorted session ids, never this one's. Two kinds of evidence, both read
    from what the peer itself left: a journal row of its own stamped at or after
    `start`, and a LIVE lock it holds on one of `rels` (a manifest path - the
    lock governs only those). Empty means no peer is evidenced, which is not the
    same as none was there: a peer that wrote nothing the trail records leaves
    neither.

    The trail is read whole, so this is asked only once something has moved
    inside the window, never on an ordinary call."""
    if start is None:
        return []
    mine = str((data or {}).get("session_id") or "")
    peers = set()
    try:
        mod = _load_journal_lib()
        reader = getattr(mod, "read_all", None)
        for row in (reader(str(root)) if callable(reader) else []):
            actor = row.get("actor") if isinstance(row.get("actor"), dict) else {}
            sid = str(actor.get("sessionId") or "")
            stamp = ts_epoch(row.get("ts"))
            if (sid and sid != mine and stamp is not None
                    and stamp >= start - WINDOW_SLACK_SECONDS):
                peers.add(sid)
    except Exception:
        pass
    manifest_rel = cfg.get("manifestPath") or DEFAULTS["manifestPath"]
    for rel in rels:
        conflict = manifest_lock_conflict(root, cfg, manifest_rel, rel, mine)
        if conflict and conflict["live"]:
            peers.add(str(conflict["holder"]))
    return sorted(peers)


def window_note(peers):
    """The sentence for a change that landed inside a command's window while a
    live peer was evidenced: it names both candidates and orders nothing."""
    return ("changed during this command; this session or %s wrote it"
            % ", ".join(peers))


# --- utc stamps ---------------------------------------------------------------
def utc_stamp():
    """The wall-clock stamp every record a hook writes carries — one instant in
    UTC, ISO-8601 to the second, e.g. `2026-08-17T09:41:03Z`.

    The `Z` and `time.gmtime()` are a pair, and holding the pair together is the
    entire reason this function exists rather than the expression. `Z` is not
    decoration: it is a claim that the digits in front of it are UTC, and
    `gmtime()` is the only thing that makes the claim true. Build the same format
    from `time.localtime()` and nothing anywhere objects — the `Z` is a literal in
    the format string so it is still emitted, the result is still 20 characters,
    and `time.strptime(s, "%Y-%m-%dT%H:%M:%SZ")` still parses it without a
    murmur. What breaks is downstream and silent: a lock taken at 14:00 CEST is
    recorded as `14:00Z`, so every reader that compares it to real UTC — the
    stale-lock age in audit-lock.py, the doctor's clock-drift check, the
    panel's Overview — sees an event two hours in the future and computes a
    negative age. On a machine that happens to run in UTC the two versions are
    indistinguishable, which is why the mistake survives review and a CI run.

    This existed as five separately-typed copies of the expression across
    hooks/, with no constant and no home; the sixth would eventually have been
    typed with `localtime`.

    Never raises, and adds no import: `time` is already at module scope. Every
    hook imports this module on every tool call and they are blocking gates, so
    a helper that pulled in `datetime` here would be paid for on calls that never
    stamp anything."""
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def local_stamp():
    """The wall-clock stamp for a record a person reads on this machine: local
    time with its UTC offset, e.g. `2026-08-17T11:41:03+0200`.

    NOT `utc_stamp`'s spelling, and kept under its own name for that reason: the
    offset is what makes local digits honest, where `utc_stamp` makes them honest
    by being UTC. Its two readers -- the plan-first bypass file's `ts` and the
    free-file slot's `at` -- are compared as written, so a caller that wants the
    other spelling must ask for the other function and not edit this format."""
    return time.strftime("%Y-%m-%dT%H:%M:%S%z", time.localtime())


# --- PreToolUse decisions -----------------------------------------------------
def _decision_payload(decision, reason):
    return {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": decision,
            "permissionDecisionReason": reason,
        }
    }


def deny_payload(reason):
    """The PreToolUse deny payload, printed to stdout with exit 0. `reason` is
    the whole sentence the model reads, signed by the caller: each hook puts its
    own name in front, and the name is the only thing that differs."""
    return _decision_payload("deny", reason)


def ask_payload(reason):
    """The PreToolUse ask payload -- hands the decision to the human's own
    prompt. Deliberately NOT deny: guard-edits' strict mode must never refuse the
    orchestrator its own bookkeeping, and the plan gate's `planGate: "ask"` tier
    is a prompt by definition. The dialog itself cannot be driven by a selftest,
    so the payload SHAPE is the pinned contract."""
    return _decision_payload("ask", reason)


# --- atomic local writes ------------------------------------------------------
def atomic_write_text(path, text):
    """Replace `path`'s whole contents with `text`, atomically: a UNIQUE temp
    file created in the SAME directory, written, then os.replace'd into place.
    The temp file is never left behind, and failures RAISE — the caller owns
    the fail-open decision, because a writer that silently swallows is how a
    hook reports success over a file it never wrote.

    Both halves are load-bearing and both have been wrong in this tree:

    - **Unique name.** Hooks run concurrently — one Edit tool call fans out to
      seven hook processes — so a fixed `path + ".tmp"` is two processes
      opening, truncating and replacing the SAME file: the loser's write is
      lost, and a reader sees a torn one. Measured at 12-way concurrency
      against this module's own gate-events feed: 1773 corrupt reads out of
      4800 with the fixed name, 0 with mkstemp. Note that "the file was
      written" cannot see this — both shapes write it when nothing else is
      running; the temp NAME is the thing that differs.
    - **Same directory.** os.replace is only atomic within one filesystem, so
      the temp cannot go to the system temp dir.

    THE NAME IS `mkstemp`'s CONTRACT WITHOUT `tempfile`: random bytes from the
    kernel, created with O_EXCL and mode 0600 in the target's own directory, so
    a name another process holds is a raise and never a shared file. `tempfile`
    is not imported at all: it drags `random`, `shutil` and their own imports,
    every hook imports this module on every tool call, and this is reached on
    every Bash call's Pre (`record_call_start`) - a cost that call paid whether
    or not anything it recorded was ever read.

    The plugin's other atomic writer is scripts/_manifest_io.atomic_write_json,
    which hooks/ may not import at all (the layer rule) — hence a second, smaller
    statement of the same pattern here rather than one shared home."""
    target = str(path)
    d = os.path.dirname(target) or "."
    os.makedirs(d, exist_ok=True)
    tmp = os.path.join(d, ".%s.%s.tmp" % (os.path.basename(target),
                                          os.urandom(8).hex()))
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL
                 | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0),
                 0o600)
    try:
        # LF on every platform: a JSONL feed rewritten here keeps the line
        # endings its appender wrote.
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
        os.replace(tmp, target)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


# --- gate events feed -----------------------------------------------------------
LOCAL_IGNORE_MARKER = "# audit plugin: local state - do not commit\n*\n"


def ensure_local_dir(path):
    """mkdir -p a plugin-managed LOCAL directory and make it self-ignoring:
    a `.gitignore` holding `*` is dropped inside on creation (and re-created
    if missing). state/, logs/ and the usage ledger hold a live panel token,
    person identities and session scratch - none of it belongs in git, and
    the help-text advice to "gitignore them" demonstrably went unread on a
    real repo while `git add .claude` sat one keystroke away.

    An existing marker is never overwritten (the file is the user's once it
    exists), and a tracked file is immune to ignore rules anyway, so a team
    that deliberately `git add -f`s the ledger loses nothing. NEVER call this
    for docs/audit - the journal is the opposite kind of artifact: its git
    history is one of the trail's three anchors and it must stay tracked.
    Never raises: hook context. Returns the Path either way."""
    d = Path(path)
    try:
        d.mkdir(parents=True, exist_ok=True)
        marker = d / ".gitignore"
        if not marker.exists():
            marker.write_text(LOCAL_IGNORE_MARKER, encoding="utf-8")
    except Exception:
        pass
    return d


GATE_EVENTS_FILE = "plan-gate-events.jsonl"
_GATE_EVENTS_MAX_BYTES = 512 * 1024
_GATE_EVENTS_KEEP_LINES = 400
# The keys stored AS GIVEN, and `file` means A PATH — the thing a gate's verdict
# was about, spelled the way the consuming repo spells it. `command` is
# deliberately NOT in this tuple and must stay out of it: the only route a
# command has into a row is `_command_facts` below, which converts it. That is
# what makes "no raw command text is written here" a property of the writer
# rather than a habit every caller has to remember.
_GATE_EVENT_KEYS = ("event", "file", "mode", "reason", "sessionId")


def _command_facts(event):
    """`event["command"]` as the JOURNAL spells a command it may not store — a
    digest, a UTF-8 byte length and a program name. `{}` when there is no
    command, and `{}` when the module owning that spelling cannot be loaded.

    THE WRITER IS THE ONLY PLACE THIS CAN BE FIXED, which is why the conversion
    is here and not at each call site. `guard-secrets-read` put the raw
    `tool_input.command` into `file`, and a command naming a key file under a
    home directory is not an ABSOLUTE path — so every reader's redactor resolved
    it against the repo root, found it inside, and passed it through verbatim.
    Each reader was correct and the leak survived all of them; a reader cannot
    undo a field, it can only decline to paint one.

    NOT A SECOND REDACTION RULE. `_journal_io.command_facts` is the one this
    repo already has — 1.3.0 took this exact route for the journal's
    `bash.unsandboxed` row, for this exact reason (CWE-532) — reached through
    the door `journal_dir` already uses. The module is loaded ONLY when a
    command is present, so an ordinary observe/warn row naming a file pays
    nothing for it.

    DROPPING THE FACTS IS THE FAIL DIRECTION, not falling back to the text. This
    is a redactor, and `_journal_io`'s own note says why the two directions
    differ: a gate that cannot resolve something must leave the gate where it
    was, while a writer that cannot must not write. A row that says less costs a
    reader a detail; a row that guesses costs them a published home directory.
    """
    cmd = (event or {}).get("command") if isinstance(event, dict) else None
    if cmd is None or not str(cmd):
        return {}
    mod = _load_journal_lib()
    if mod is None:
        return {}
    try:
        return mod.command_facts(str(cmd))
    except Exception:
        return {}


def redact_paths(root, text, values):
    """`text` with each of `values` respelled by the journal's ONE path redactor,
    or None when that cannot be done and `text` really does contain one.

    THE FIELD BESIDE `file` HAD THE OPPOSITE TREATMENT. `file` is put
    through `_journal_io.repo_relative_or_token` by every reader that paints it;
    `reason` — the same row, one cell over — was painted verbatim, and
    `guard-secrets-read` interpolates the payload's path into the message whose
    FIRST LINE becomes that cell. So a denial over a dotenv file under a home
    directory published the absolute path in one cell while the cell next to it
    correctly read the token.

    ONE STRING, NOT TWO. The alternative repairs were to strip the path from the
    terminal message (which is the one place a human wants it: it is their own
    machine and their own tool call) or to author a separate recorded sentence,
    which is "one fact, two homes" — the defect class this whole round is about.
    Neither is taken here: the recorded reason is still the message's first line,
    derived from it every time, with the exact substrings the caller says it
    interpolated respelled. There is nothing to compare because nothing was
    split.

    NOT A SECOND REDACTION RULE, and not a pattern either. `_panel_write.
    _redacted_feed_answer` already repairs its findings this way — `.replace(raw,
    safe)` over the value it was GIVEN — and says why: "the leak is the path, not
    the field it happens to sit under", and "a redactor that guessed at a
    substring it was not given would be a second rule". Same technique, same
    rule, applied one step earlier.

    Both spellings of each value are respelled, because a caller may normalise
    separators on the way into its message (`guard-secrets-read` does) while
    handing the raw payload value here. Longest first, so a value that is a
    prefix of another cannot eat it.

    FAIL-CLOSED, which is why the miss is None rather than `text`. The direction
    is `_command_facts`'s: a writer that cannot redact must not write. A caller
    reads None as "omit the field" — an empty cell claims nothing, where the
    unredacted sentence would claim a home directory. `text` comes back
    unchanged when no value occurs in it, which is also what keeps an ordinary
    fixed-sentence verdict from loading the journal module at all.
    """
    try:
        raw = str(text or "")
        wanted = []
        for val in values or ():
            if not isinstance(val, str) or not val.strip():
                continue
            for spelling in (val, val.replace("\\", "/")):
                if spelling and spelling in raw and spelling not in wanted:
                    wanted.append(spelling)
        if not wanted:
            return raw
        mod = _load_journal_lib()
        if mod is None:
            return None
        for spelling in sorted(wanted, key=len, reverse=True):
            raw = raw.replace(spelling,
                              mod.repo_relative_or_token(str(root), spelling))
        return raw
    except Exception:
        return None


def append_gate_event(logs_dir, event):
    """One compact JSON line into `<logsDir>/plan-gate-events.jsonl` (v0.34 B3).

    The gate's verdicts used to leave NO trace at all — only the bypass
    arm/consume had a log — so "what has the gate been doing" had no answer a
    human could read. This is that answer's raw feed: telemetry, not evidence.
    It lives in logsDir on purpose (stateDir is per-session GC territory; the
    journal is the tamper-evidence surface, and telemetry does not belong in a
    hash chain). The panel's Overview reads the tail of it.

    The row is {ts} + the allow-listed keys of `event`, stringified and
    bounded; unknown keys are dropped, None values omitted. Never raises —
    this runs inside blocking hooks, and a feed that cannot be written is
    silence, not an error.

    ONE MORE INPUT KEY THAN THE ROW HAS OUTPUT KEYS, and the asymmetry is the
    point: a caller may hand this a `command`, and what lands is
    `_command_facts` — a digest, a byte length, a program name — never the text.
    A verdict about a shell call and a verdict about a file are two different
    claims, so they are two different fields; `file` stays a path, and a caller
    with no path to name omits it rather than filling the cell with what it had.

    Self-trim: past ~512KB the newest ~400 lines are rewritten through
    `atomic_write_text` — a unique temp file in the feed's own directory, then
    os.replace — fail-open. This paragraph used to claim atomicity while the
    code below used a fixed `path + ".tmp"`, which under concurrent hooks is
    exactly the thing it promised not to be; see the helper for the numbers."""
    try:
        logs = ensure_local_dir(logs_dir)
        path = logs / GATE_EVENTS_FILE
        row = {"ts": utc_stamp()}
        for key in _GATE_EVENT_KEYS:
            val = (event or {}).get(key) if isinstance(event, dict) else None
            if val is not None:
                row[key] = str(val)[:200]
        row.update(_command_facts(event))
        with open(path, "a", encoding="utf-8", newline="\n") as fh:
            fh.write(json.dumps(row, sort_keys=True, separators=(",", ":"),
                                ensure_ascii=True) + "\n")
        try:
            if path.stat().st_size > _GATE_EVENTS_MAX_BYTES:
                with open(path, "r", encoding="utf-8", errors="replace") as fh:
                    lines = fh.read().splitlines()
                keep = lines[-_GATE_EVENTS_KEEP_LINES:]
                atomic_write_text(path, "\n".join(keep) + "\n")
        except Exception:
            pass
    except Exception:
        pass
    return None


# --- which plugin copy is running ------------------------------------------------
# `CLAUDE_PLUGIN_ROOT` is fixed when a session STARTS: the harness interpolates it
# into hooks.json's command strings once, so a session that began before an upgrade
# goes on executing the copy it started with however many times the plugin is
# replaced underneath it. That is the harness's behaviour and not something a hook
# may change. What a hook CAN do is say WHICH copy it was -- and it is the only
# process in a position to, because the harness SUBSTITUTES that variable into a
# command string rather than exporting it, so `/audit:doctor` runs with no
# `CLAUDE_PLUGIN_ROOT` in its environment at all and cannot read the hooks' root
# from anywhere. Disk is the only channel from the copy that is running to the
# command a user asks what is running, which is why the writer and the reader
# below are one pair in one file.
RUNNING_STAMP = "running-plugin-%s.json"
RUNNING_STAMP_PREFIX = "running-plugin-"


def hook_plugin_root():
    """The plugin root THIS copy of the hooks was loaded from.

    A walk from `__file__` for `find_script`'s reason and not a second spelling
    of it: `hooks/` may not import `scripts/`, so `_output.PLUGIN_ROOT` -- the
    anchor every script resolves against -- is out of reach here."""
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def hook_plugin_version(root=None):
    """`.claude-plugin/plugin.json`'s version for the copy running this hook, or
    "" when it cannot be read.

    "" is the ABSENCE of a version rather than a version: the stamp carries it
    through unchanged and the doctor grades a stamp that names no version as a
    copy it could not name, never as one that matches.
    `_output.plugin_version()` is this same read one directory over, for
    `scripts/`; the layer rule is what makes that two functions instead of one,
    and `tests/test__config.py` holds them against each other rather than a
    comment claiming they agree."""
    try:
        path = os.path.join(root if root else hook_plugin_root(),
                            ".claude-plugin", "plugin.json")
        with open(path, "r", encoding="utf-8") as fh:
            version = json.load(fh).get("version")
        return version if isinstance(version, str) and version.strip() else ""
    except Exception:
        return ""


def stamp_running_plugin(state_dir, session_id):
    """Record which plugin copy is executing the hooks in this project.

    Returns the dict it wrote, or None when it could not write -- a caller that
    could not tell those apart would report a stamp that is not on disk.

    Written by detect-plan-skip.py on UserPromptSubmit and by nothing else, and
    that placement is the cost decision rather than an accident: once per prompt
    is off the per-tool-call path the guards run on, and no session can reach a
    guarded tool call without submitting a prompt first. The file's mtime is its
    own timestamp -- the choice guard-bash-writes already made for its state, for
    the same reason: a field would only restate what the filesystem says."""
    try:
        root = hook_plugin_root()
        payload = {"root": root, "version": hook_plugin_version(root)}
        ensure_local_dir(state_dir)
        with open(Path(state_dir) / (RUNNING_STAMP % session_id), "w",
                  encoding="utf-8", newline="\n") as fh:
            json.dump(payload, fh)
        return payload
    except Exception:
        return None


# How far apart two refreshes of one session's stamp may be. A tool call inside
# this window pays one `stat` and writes nothing.
RUNNING_STAMP_REFRESH_SECONDS = 60


def refresh_running_stamp(state_dir, session_id, now=None):
    """Move this session's stamp's mtime to now, so it records the last guarded
    TOOL CALL and not only the last prompt. True when it moved.

    One prompt can drive hours of tool calls, subagents included, so a stamp
    written only on a prompt made every session mid-turn look idle beside the
    one asking `/audit:doctor`. Called from a guard on the per-tool-call path,
    which is why it is throttled to one write per `RUNNING_STAMP_REFRESH_SECONDS`
    and creates nothing: a session with no stamp has not prompted under this
    copy, and the payload is the prompt hook's to write. Never raises."""
    if not session_id:
        return False
    path = os.path.join(str(state_dir), RUNNING_STAMP % session_id)
    try:
        clock = time.time() if now is None else now
        if clock - os.stat(path).st_mtime < RUNNING_STAMP_REFRESH_SECONDS:
            return False
        os.utime(path, None)
        return True
    except Exception:
        return False


def refresh_session_stamp(root, cfg, session_id):
    """`refresh_running_stamp` for a guard: EVERYTHING it computes - the state
    directory from a config that may be malformed, the session id from a payload
    that may carry anything - happens inside one never-raise, because a guard's
    `main` exits 0 on an exception and 0 is allow. True when the stamp moved."""
    try:
        return refresh_running_stamp(state_dir(root, cfg),
                                     str(session_id or ""))
    except Exception:
        return False


def running_plugin_stamps(state_dir):
    """Every copy that has stamped itself in `state_dir`.

    `{"stamps": [{"root", "version", "session", "mtime"}], "unreadable": [name]}`,
    newest stamp first. A torn or unparseable stamp is COUNTED and named rather
    than skipped: a file that exists and cannot be read is evidence that a copy
    ran here, and dropping it would let the doctor report the same emptiness it
    reports when nothing ever ran.

    Read by `/audit:doctor` and by no hook. It lives here anyway because the name
    of the file and the names of its keys are one fact with one home, and a
    reader that restated them under `scripts/` would drift from the writer above
    the first time a key was added -- the same reason `DEFAULTS` carries a block
    no hook reads."""
    stamps, unreadable = [], []
    try:
        entries = sorted(os.listdir(str(state_dir)))
    except Exception:
        return {"stamps": stamps, "unreadable": unreadable}
    for name in entries:
        if not name.startswith(RUNNING_STAMP_PREFIX) or not name.endswith(".json"):
            continue
        try:
            with open(os.path.join(str(state_dir), name), "r",
                      encoding="utf-8") as fh:
                obj = json.load(fh)
            mtime = os.path.getmtime(os.path.join(str(state_dir), name))
        except Exception:
            unreadable.append(name)
            continue
        if not isinstance(obj, dict):
            unreadable.append(name)
            continue
        stamps.append({"root": str(obj.get("root") or ""),
                       "version": str(obj.get("version") or ""),
                       "session": name[len(RUNNING_STAMP_PREFIX):-len(".json")],
                       "mtime": mtime})
    stamps.sort(key=lambda s: (-s["mtime"], s["session"]))
    return {"stamps": stamps, "unreadable": unreadable}


# --- ended sessions' state ------------------------------------------------------
# A session's state files outlive it: nothing in a session's own life removes
# its plan-gate slot, its call-start record or its pre-image files, and the
# prompt hook's age-out (detect-plan-skip.py) waits a week. A checkout that runs
# several sessions a day carried tens of thousands of them. So the end of a
# session is RECORDED - meter-usage.py writes a marker on SessionEnd - and the
# next SessionStart removes what every session whose end was recorded left.
#
# THE END IS EVIDENCE, NOT AN AGE. A session waiting on its user for hours is
# still running, and the state directory is shared by every session open on the
# checkout; reading idleness as an end would take a running session's plan-gate
# slot and its baselines. A session that died without a SessionEnd keeps its
# files until the week-old age-out takes them.
#
# PRE-IMAGES ARE THE ONE EXCEPTION, and only while no call is recorded
# (`journal_records_calls` false): nothing reads a pre-image then, so every one
# but the live session's goes whether or not its session ended. With calls
# recorded, a running peer's pre-image is its next diff's baseline and stays.
#
# A CLOSED LIST OF NAMES. Only a `.json` file directly in the state directory,
# named by one of these prefixes followed by a session's key and then `.` or
# `-` (a subagent's key, or a pre-image's target digest), is ever removed. A
# name this plugin does not write - a project's own hook state, a directory - is
# not read as anybody's.
SESSION_ENDED_PREFIX = "session-ended-"
JOURNAL_PREIMAGE_PREFIX = "journal-preimage-"
# `sha256(CONFIG_REL)[:12]`, the digest journal-writes names the config's
# pre-image slot by. Written out rather than computed so the sweep imports no
# hash module at session start; `jrc3` holds it to the hash of CONFIG_REL.
CONFIG_PREIMAGE_DIGEST = "ced1fd23371e"
SESSION_STATE_PREFIXES = (
    "plan-gate-", "plan-gate-observed-", "plan-gate-warned-", "plan-bypass-",
    "tdd-reminder-", "bash-writes-", "bash-writes-plugin-",
    "config-error-notified-", "owner-note-", "call-start-",
    JOURNAL_PREIMAGE_PREFIX, RUNNING_STAMP_PREFIX, SESSION_ENDED_PREFIX)



# --- the drive's kept answer ------------------------------------------------------
# Where `drive-phase.py` keeps a phase's answer between two `next` runs:
# `<stateDir>/<KEPT_ANSWER_DIR>/<phase><KEPT_ANSWER_SUFFIX>`. The drive's own
# process writes it and no edit tool ever does, so guard-edits refuses a tool
# write of one as it refuses a forged plan-first bypass. drive-phase builds the
# path from these names, so the file it writes and the file the guard holds
# are one spelling.
KEPT_ANSWER_DIR = ("sessions", "drive")
KEPT_ANSWER_SUFFIX = ".phase.answer.json"


def is_kept_answer(rel, state_rel):
    """Whether `rel`, a path relative to a tree's root, is a phase's kept answer
    in that tree's state directory `state_rel`. Compared case-folded: on a
    case-insensitive volume a recased spelling opens the same file."""
    head = ("/".join((str(state_rel).strip("/"),) + KEPT_ANSWER_DIR) + "/").lower()
    low = str(rel or "").lower()
    tail = low[len(head):] if low.startswith(head) else ""
    return "/" not in tail and tail.endswith(KEPT_ANSWER_SUFFIX) \
        and len(tail) > len(KEPT_ANSWER_SUFFIX)

def _session_keys(session_id):
    """The spellings a session's id takes in a state file's name: each writer
    reduces it to a file-name-safe class of its own (`writer_key`'s and the
    trivial slot's), and an id that is already safe - a UUID - is all of them."""
    sid = str(session_id or "")
    if not sid:
        return set()
    keys = {sid, _SLOT_UNSAFE.sub("_", sid)[:_SLOT_ID_MAX],
            _SAFE_KEY.sub("-", sid).strip("-.")[:40]}
    return set(k for k in keys if k)


def _owned_by(name, keys):
    """Is the state file `name` one of the session `keys`'s?"""
    for prefix in SESSION_STATE_PREFIXES:
        if not name.startswith(prefix):
            continue
        rest = name[len(prefix):]
        for key in keys:
            if rest.startswith(key) and rest[len(key):len(key) + 1] in (".", "-"):
                return True
    return False


def mark_session_ended(state_dir, session_id):
    """SessionEnd: record that `session_id` ended, for the next SessionStart's
    sweep. Returns the marker's path, or None when there is no id to record or
    it could not be written - never raises, because it runs inside a hook that
    must not break the session's end."""
    sid = str(session_id or "")
    if not sid:
        return None
    try:
        ensure_local_dir(str(state_dir))
        path = os.path.join(str(state_dir), "%s%s.json" % (
            SESSION_ENDED_PREFIX, _SLOT_UNSAFE.sub("_", sid)[:_SLOT_ID_MAX]))
        with open(path, "w", encoding="utf-8", newline="\n") as fh:
            json.dump({"session": sid}, fh)
        return path
    except Exception:
        return None


def _ended_sessions(state_dir, names):
    """{marker name: the ended session's id} - the id the marker holds, or its
    name's own key when the marker cannot be read."""
    out = {}
    for name in names:
        if not (name.startswith(SESSION_ENDED_PREFIX) and name.endswith(".json")):
            continue
        sid = name[len(SESSION_ENDED_PREFIX):-len(".json")]
        try:
            with open(os.path.join(str(state_dir), name), "r",
                      encoding="utf-8") as fh:
                held = json.load(fh).get("session")
            if isinstance(held, str) and held:
                sid = held
        except Exception:
            pass
        out[name] = sid
    return out


def _sweepable(name, live, ended, records_calls):
    """Does the sweep remove the state file `name`? `live` and `ended` are
    session keys (`_session_keys`)."""
    if not name.endswith(".json"):
        return False
    if _owned_by(name, live):
        # The live session's files stay; a marker of its end goes, because a
        # session started under that id is running again.
        return name.startswith(SESSION_ENDED_PREFIX)
    if _owned_by(name, ended):
        return True
    # A session with no end marker may still be between the two passes of an
    # edit to the config that turns recording off - its Pre ran while the key
    # was true - and its Post reads that pre-image to write the last will. So
    # its config slot stays until the session's end is recorded; its other
    # pre-images are read only while recording is on, which it is not now.
    return (not records_calls and name.startswith(JOURNAL_PREIMAGE_PREFIX)
            and not name.endswith(".%s.json" % CONFIG_PREIMAGE_DIGEST))


def sweep_session_state(state_dir, live_session, records_calls):
    """SessionStart: remove the state files of every session whose end was
    recorded, and - when `records_calls` is false - every pre-image but the
    live session's and a not-ended session's config slot. The live session's
    files are never removed, a marker naming it included: a resumed session is
    running again.

    -> the names removed, sorted. Never raises; a file that will not go is
    left and not listed."""
    try:
        names = sorted(os.listdir(str(state_dir)))
    except Exception:
        return []
    live = _session_keys(live_session)
    ended = set()
    for sid in _ended_sessions(state_dir, names).values():
        ended |= _session_keys(sid)
    ended -= live
    removed = []
    for name in names:
        if not _sweepable(name, live, ended, records_calls):
            continue
        path = os.path.join(str(state_dir), name)
        try:
            if os.path.islink(path) or not os.path.isfile(path):
                continue
            os.remove(path)
            removed.append(name)
        except OSError:
            continue
    return removed

