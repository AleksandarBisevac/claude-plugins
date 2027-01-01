# Plugin build & handoff guide

This repository is a **standalone Claude Code plugin** that packages a manifest-driven
manifest-driven `/audit:*` fix-pipeline plus seven guard hooks and four pinned-tool agents. It was extracted (de-coupled, IP-scrubbed)
from an internal project's `.claude/` tooling so it can be reused in **any** repo and
published on a personal marketplace. This single document is self-sufficient: it explains
every file, why its contents are shaped the way they are, how to finish/publish it, and how
to verify it. You should be able to complete the whole system from this file alone.

---

## 0. Provenance & the one rule that shaped everything

The command + hooks originally hardcoded one project's specifics (a dev branch name, an app
package id, a review-skill name, a `yarn nx` build, a listener rule for one library, manifest
paths). The extraction removed **all** of that. The design rule:

> **Nothing project-specific lives in the plugin.** Every such value is read from the
> *consuming* repo — either `.claude/audit.config.json` (hooks) or the manifest's `meta` block
> (the command) — with a safe generic default.

Because the plugin is meant to be **public**, this is also an IP requirement: the published
tree must contain zero client/company identifiers. Verify before publishing — substitute your
own source project's identifiers for the placeholders:

```bash
grep -riE '<client-name>|<internal-lib>|<bundle-id>' .   # must print nothing
```

---

## 1. Directory tree

```
claude-plugins/                           # this repo (personal, public)
  README.md                               # repo landing page
  PLUGIN-BUILD-GUIDE.md                   # ← you are here
  CHANGELOG.md / SECURITY.md / CONTRIBUTING.md
  LICENSE                                 # MIT
.gitignore
.github/workflows/ci.yml                # every job: setup + one tools/verify.sh --only <slices> call
  docs/audit/audit-plan.json              # DOGFOOD manifest: this repo's roadmap, CI-validated
  docs/audit/audit-report.html/.md        # rendered dogfood report (regenerated from the manifest)
  docs/index.html / demo-large.html       # GitHub Pages live demo (rendered reports)
  docs/screenshots/*.png                  # committed report + panel screenshots (tools/capture-screenshots.mjs)
  docs/examples/azure-pipelines.yml       # CI recipe: validate → gate → publish report artifact
  docs/ado-connector.md                   # ADO connector field guide (user-facing; tracker-sync.md stays the contract)
  examples/                               # worked acme-store example (manifest + rendered report)
  tests/                                  # the suites, at the repository root: selftest blocks moved OUT of the modules they test, and out of the plugin
    _harness.py                       # sys.path setup + the one check()/tally runner, was written 48 times
    test__cli_fmt.py                  # pilot 1: an importable helper
    test_migrate_manifest.py          # pilot 2: a hyphenated entry point (hyphen -> underscore)
    test_remind_tdd.py                # pilot 3: a hook (a test may import scripts/; the hook may not)
    test__areas.py                    # batch A: 13 more suites, same three shapes, one file each
    test__fmt.py                      #   (one test_<name>.py per migrated production file; see §2)
    test__loader.py
    test__manifest_io.py
    test__panel_ui.py
    test__policy.py
    test__report_md.py
    test__report_ui.py
    test__usage_core.py
    test_audit_lock.py
    test_gen_demo_manifest.py
    test_gen_demo_usage.py
    test_validate_config.py
  tools/lints/                            # development code the installed plugin does not carry: the lints that read the whole repository
    _deps.py                              # the module layer table, checked against the real import graph every run
    _refs.py                              # what one file claims about another: script paths stat'd, and the document link graph
    _output_lints.py                      # the dialect lints, the preamble check, the prose-number scan and the coverage classifier that were `_output.py`'s second half
    _ui_theme_lints.py                    # the contrast audit, the stylesheet lints and the asset-read checks that were `_ui_theme.py`'s second half
    _help_lints.py                        # the drift checks between the help schema and what it describes
    _config_rules_lints.py                # the drift checks between the config vocabulary and the three places that restate it
  tools/demo/                             # the two synthetic fixtures the screenshots and CI are built from, and their shared cast
    _demo_cast.py                         # the identities both fixtures attribute to, so the owner join matches
    gen-demo-manifest.py                  # synthetic LARGE manifest fixture for demos/screenshots/CI
    gen-demo-usage.py                     # synthetic usage ledger fixture, consistent with a real manifest
  tools/bench-report.py                   # the report benchmark that left `render-report.py --bench`
  tools/plan-window.py                    # the window of a plan the report leg renders: which phases it keeps, both evidence readings from one snapshot
  tools/_usage_bench.py                   # the timer over the analytics passes, and the fixture it times them on
.claude-plugin/
    marketplace.json                      # marketplace listing (one plugin: "audit")
  plugins/
    audit/
.claude-plugin/plugin.json          # plugin manifest (name/version/author/…)
      commands/                           # execution verbs (each thin; read reference/orchestrator.md)
        status.md doctor.md next.md run.md phase.md review.md resume.md report.md   # /audit:<verb>
        panel.md                          # /audit:panel — open/stop/status the control-panel UI
        layout.md                         # /audit:layout — pick the manifest layout, either direction
        migrate.md                        # /audit:migrate — legacy spelling of `/audit:layout sharded`
        init.md                           # /audit:init — multi-agent manifest generation
        task.md                           # /audit:task — add/scope/start/done/move/cancel a task, answers as flags
        bug.md                            # /audit:bug — bug tracking (add|list|fix|close)
        sync.md                           # /audit:sync — Azure DevOps work-item sync
      agents/
        audit-explorer.md                 # mechanically read-only auditor (no Edit/Write/Bash)
        audit-reviewer.md                 # per-task intent check + sign-off review (no edit tools)
        guide.md                          # answers questions about the plugin (Read/Grep/Glob, haiku)
      hooks/
        hooks.json                        # wires the hooks to events (${CLAUDE_PLUGIN_ROOT})
        py-launch.sh                      # interpreter launcher: python3→python→py, fail-loud guards
        _config.py                        # shared config loader + path/manifest helpers
        require-plan.py                   # plan-first gate, graded on evidence (observe/warn/deny; Pre decides, Post commits state)
        detect-plan-skip.py               # arms the plan-first bypass + config-error warning + state GC
        drive-without-model.py            # runs the drive for a typed run verb; blocks the prompt on done/stop, so no model request
        guard-secrets-read.py             # blocks secret reads (direct+indirect) + shell source writes
        guard-edits.py                    # token-logging ban, custom rules, self-edit/forgery block
        guard-history-rewrite.py          # refuse a git command that would orphan a recorded task.commit
        guard-capabilities.py             # capability policy: which skills/subagents/MCP tools may run here
        guard-bash-writes.py              # PostToolUse git-status diff check (unplanned shell writes)
        remind-tdd.py                     # non-blocking TDD nudge (PostToolUse)
        journal-writes.py                 # PostToolUse: records manifest/config writes in the audit trail
        meter-usage.py                    # Stop/SubagentStop/SessionEnd: tails the transcript into the usage ledger
      reference/
        orchestrator.md                   # shared execution logic (preflight, lock, branch-per-phase, resume)
        execute-task.md                   # Execute the task - split out so a command that never runs one skips it
        phase-signoff.md                  # Phase sign-off - split out so a command that never reaches it skips it
        manifest-conventions.md           # shared command conventions (ids, templates, revalidate)
        tracker-sync.md                   # tracker-sync contract (tracker-neutral half + the ADO binding)
      schema/
        audit-plan.schema.json            # JSON Schema (draft 2020-12) for the manifest
        audit-config.schema.json          # JSON Schema for .claude/audit.config.json (panel validation)
      scripts/
        manifest/                         # the manifest domain: the layout, the registry, the validator, the writers
          _manifest_io.py                 # dual-format loader/writer (single-file OR index+shards)
          _ado_conventions.py             # meta.ado.conventions: what an item must look like to belong
          _ado_fields.py                  # meta.ado.fields: what this project supplies to those fields
          _ado_parent.py                  # where ONE item hangs on the board, and whether that place can be true
          resolve-ado-parent.py           # the door onto it: resolve, check the hierarchy, refuse a link nothing can build, build the cached ladder
          _ado_tracked.py                 # whether an item belongs on the shared board at all, and why it does not
          resolve-ado-tracked.py          # the door onto it: answer for a manifest or a scope, and never refuse a declared intention
          check-ado-item.py               # the gate /audit:sync push runs an item through before creating it
          _ado_connect.py                 # every decision /audit:sync connect makes: transport, auth path, probe, process
          ado-connect.py                  # the door onto it: the read-only ladder to a first working connector
          _ado_drift.py                   # who wrote a linked work item last, and whether pushing overwrites them
          explain-ado-drift.py            # the door onto it: the status table's third reading, and push's plan line
          _ado_fetch.py                   # the linked side of a board in ONE query per chunk, bounded, with the field list that is a contract
          fetch-ado-items.py              # the door onto it: every linked item in one call per chunk, partial answers named rather than hidden
          read-ado-links.py               # the MANIFEST side of that: which items are linked, and what ADO state each one's status means
          resolve-branch.py               # the door onto _branch: this phase's parent branch and branch name
          repair-commits.py               # put the manifest back to the truth after a history rewrite
          repair-tests-add.py             # move the path an old tests.add entry already spells to the front of it
          _scope_companions.py            # the files a change cannot avoid, read off the repo: a new dependency's manifest and the lockfile actually on disk, every locale file, the runner config for a test the runner does not collect - each with its basis, and every absence reported
          _proposals.py                   # the proposal lifecycle: refusals, closure, collision remap, lock+apply+validate, and the rows both surfaces list
          materialize-proposal.py         # the command door onto it: arguments, the list table, printing, exit codes
          _areas.py                       # meta.areas registry + reviewSkill/skills resolution
          _skill_proposals.py             # which skills a task should name, proposed from an inventory the caller fetched; pure, and portability is _skill_places' verdict
          _branch.py                      # where a phase's branch forks from, and what it is called
          _priority.py                    # which READY task runs first: the one expression of execution order
          set-priority.py                 # the door onto it: pin a phase, or unpin it, under the index lock
          _commit_trail.py                # is a recorded task.commit still reachable from any ref?
          _manifest_rules.py              # the ORDER those rules run in, and the surface consumers import
          _manifest_vocab.py              # the manifest's words + the shape checks every level shares
          _json_schema.py                 # the published JSON Schema, read as ajv reads it, with the stdlib alone
          _task_outputs.py                # what a task's `outputs` pattern may be, and what an honoured one reaches
          _task_timing.py                 # a task's `timing` record: build a stage, grade it, sum the window
          _filed_returns.py               # an agent's filed return: its derived path, the shape its role owes, the write-once create; the writer's claim record on the task
          _held_reading.py                # which declared dirt another started task holds: what start --adopt refuses and the commit's --adopt hint leaves out
          _manifest_phases.py             # the one walk over phases/tasks, and what a phase carries
          _manifest_ado.py                # meta.ado: the connector config, one front door with the panel
          _manifest_typos.py              # did-you-mean: a model id / skill name one slip from another
          _manifest_crossrefs.py          # ids, refs, cycles, fileIndex, bug links, parked proposals
          _id_shape.py                    # what an id looks like and which to mint next: max+1 plus a branch suffix
          _id_refs.py                     # an id renamed everywhere the plan points at it, from one list of fields
          _warning_groups.py              # the SHAPE those warnings print in: many that differ only in the item they name, as one line
          validate-manifest.py            # the command over those rules: read a file, print, exit 0/1/2
          audit-task.py                   # /audit:task + /audit:phase + /audit:bug doer: add/scope/start/done/cancel/amend, add-phase/retarget, bug-add/bug-close, reindex, under the index lock
          migrate-manifest.py             # /audit:layout doer: --to=sharded|single-file (backup+restore)
          _manifest_merge.py              # three-way merge of one manifest document by RECORD: ids, not lines
          merge-manifest.py               # the git merge driver over it, plus install/uninstall/status and the shim
          _merge_install.py               # what that install consists of, read back - for its status AND the doctor
          migrate-json-encoding.py        # one manifest's files rewritten in the one JSON escaping, all-or-nothing under the index lock
        git/                              # the git domain: the worktree/branch half of the pipeline, as code rather than prose
          _worktrees.py                   # which worktrees exist, whose phase each is, and what may be reaped
          close-phase.py                  # sign-off 5c-5e as one step: merge into the resolved parent, stamp it, clean up
          manage-worktrees.py             # list / add / remove / sweep: the account of what /audit:worktree created
          integrate-task.py               # one wave task tree's bytes into the phase tree's working tree - or a named refusal (dirty tree, conflict, lockfile) or a decision (undeclared paths); never the index
          _merge_bytes.py                 # the three-way merge of one path's bytes: integrate-task.py's, read again by drive-phase.py
        governance/                       # the governance domain: the policy, the lock, the audit trail
          _policy.py                      # capability policy: shape, validation, required -> deny -> allow -> default
          _locks.py                       # the lock library: where one lives, is it live, acquire/release
          _git_paths.py                   # the readers of git's NUL-separated path listings (names, status entries, log names) and the argv words that make a call a listing
          audit-lock.py                   # the CLI over it: acquire/release/status as exit codes
          _journal_io.py                  # the audit trail: row shape, hash chain, read/append/verify
          _evidence_io.py                 # the test-evidence record: where it lives, what a row may say, and the chain over it
          _gate_derive.py                 # the gate helpers' one home (is_shared_key/path_scoped_sibling/repointed) and a pure derive() for a phase's sign-off gate
          _suite_command.py               # which command runs the suites a task adds, derived from the commands the plan spells
          _staged_cases.py                # which block of a staged suite holds each case, read from the suite's text - a leaf, so the harness every suite imports reaches nothing else through it
          _gate_blocks.py                 # which blocks of a changed module's own staged suite a task gate runs: the suite's changed cases and the blocks naming what changed in the module, read by name, never by a run
          _block_culprit.py               # which task of a phase turned a staged block red: the block placed from the phase gate's failing cases, then run alone at the phase's task commits until the first red one
          _affected_tests.py              # which suites a task's change can break, by arm (related listing, Python imports, tree walks, e2e listing, e2e widening) - a pure selection, plus the one gathering of the facts it reads; run-test-gate adds them to a task's run - less, for a task whose gate runs its own tests.add suite, what the phase's sign-off gate runs, which it names as left to the phase gate, keeping the suites one import from the change (`keep_near`) - and reads from the same facts which declared files that run reaches
          audit-journal.py                # the CLI over both records: append/verify/show/archive, plus merge and sessions
          _invariants.py                  # the orchestrator's rules, re-derived from git + shard + journal + ledger
          verify-invariants.py            # the CLI over it: one phase or --all, breach = exit 1
          _scoped_commit.py               # what both commit-a-narrow-allow-list commits share: the git runner, the two index reads, the blob route, the answer
          commit-task-work.py             # commits ONE task's declared files + the phase file + the index rows it needs + the records, naming any staged path outside that list; --state commits a phase's record + the index and never a task's files
          run-test-gate.py                # runs a phase's gate bracketed by a tree snapshot; counts what ran; states what it touched
          propose-gates.py                # a plan proposal from what evidence history caught, not the tree alone - and says which it drew on
          record-risk-confirmation.py     # the high-risk gate answered BEFORE the run, bounded to named task ids and written to the trail
          _session_widen.py               # the facts audit-task.py scope --in-session reads under its lock at a writer's refused edit: the writer check, the real path (no symbolic link), the guard set derived from the plugin's own source, the owners, the count on the task, and the drive.stop/drive.answer trail rows
          drive-phase.py                  # the step driver: `next <phase>` runs every due step that needs no judgement through the existing verbs, as subprocesses, and prints one instruction - dispatch, decide or done; a refused verb stops it with the verb's own words. Sign-off is the phase review's dispatch, one triage decision, then gate, invariants, sign-off verb, commit, landing and lock release as one step. `submit` files a session's last message: the stamp, the red-first helper and the filing in one call
          _decide.py                      # what the drive decides, as one table and one pure function: every decision with its answers and the ones that need --reason, each step's verb, the code of each outcome of `next` and the process exit it leaves - decide(facts) opens no file and starts no process
          _carry.py                       # where a filed task's work is carried: the refs/audit/carry/<id> naming, the git runner for refs, and read, move, push and drop of one - the remote only under ci.pushCarry; each answers (result, why) and writes no did-line
          _still_owed.py                  # whether a claim recorded earlier is still owed before a paid dispatch acts on it: still_owed(kind, facts) answers owed, not owed or inconclusive with the fact that decided; owed_or_check reads inconclusive as owed for every kind but finding - opens no file, calls no git
          full-gate.py                    # the one command of the third place: a pre-push hook's whole obligation - run-test-gate.py --full --record as a subprocess, then a coupling and a bug per named selection miss of a red run (the red still blocks), or the sentence and exit 0 when no runnable meta.fullGate entry is declared; --learn-from <runId> runs nothing and learns from a recorded run - the plan's full-run record or an older frozen row - through the same function
          _runner_output.py               # every reading of what a test runner printed: its summary line (how many checks ran) and the lines naming a failing check
          _runner_collects.py             # does the test runner collect this path: collected, not collected, or could not tell - from the runner's own file listing, else a literal include in its config text
          _proc_group.py                  # one child tree stopped whole on timeout or interrupt; SIGINT/SIGTERM as an exception so a finally runs; the one POSIX sh (and its PATH) every plan command runs under, or a refusal - never cmd.exe
          _tree_stamp.py                  # which tree was this: HEAD + declared-work digest + dirty-path digest, and is it still that one
          _clause_coverage.py             # the ONE numbering of a task's clauses (tests.add entries, then the description's Acceptance items - or, with no Acceptance marker, the title and the description's imperative sentences, capped by DERIVED_CLAUSE_CAP - read parenthesised, line-numbered or as one prose item and said how) and whether a writer's last JSON object answers every one, citing a file the diff touches - a missing or unreadable object is a gap of every clause
          _step_clock.py                  # the drive's own steps inside a next call, timed in-process (integrate, claim, judge, explain, ciPoll, the rest as drive) and appended to the phase's step log once per call; read back at a close into the task's stages, with the time it sat queued behind a sibling or a wave barrier and each decision stop about it
          _wave.py                        # which ready tasks may run together (declared files and outputs provably disjoint; an empty declaration runs alone) and what an overlap between two is - mergeable, or a lockfile that is not
          _autonomy.py                    # which decisions the drive answers itself under executor.autonomy, and each one's default: verdict(pending, options, facts) names the default, whether a human is needed and why; record() is the decision as data that --signal --json and --explain print; session_widen() is the one widen a writer's session takes at the edit - opens no file
          _verdict_binding.py             # the ONE rule for whether a recorded gate verdict binds the declared work now - a task commit's, a sign-off's, and whether `done` or close-phase may close over the newest verdict (one that no longer holds refuses)
          _trail_audit.py                 # whether the trail is complete, computed: every session, gate run, CI run, drive stop and answer, and writer's claim the plan holds, read against the journal for its row - gaps older than meta.trailSince returned apart, and a plan holding no event says it looked at nothing
          stamp-verification.py           # the CLI over it: take a stamp, or grade one - current / stale (naming the field) / unestablished; `red` proves a red-first in a throwaway tree
          run-agent-session.py            # one role (writer or reviewer) as a headless `claude -p` session in the task's tree - full model id, budget, prompt on stdin, own process group - printing the session id and the session's own total_cost_usd, or could-not-run naming the stream; one session.ran journal row per run
          derive-phase-gate.py            # observes a phase's version answer, its two importer listings, changed/red-suite paths and the plan gate's exempt verdict, hands them to _gate_derive.derive, and records phase.testGateDerived (+ testGate in enforce mode) under the index lock
        _output.py                        # stdout/stderr that degrade a glyph instead of crashing
        _excerpt.py                       # how a failing tool's output is quoted in a sentence - head, tail, the failure lines of the middle and a count of what was dropped, so no site chooses an end
        _utc_stamp.py                     # the one spelling of "this moment" (ISO-8601 UTC) every writer of a stamped time shares - reaches nothing but _output, so the evidence layer, the proposals library and the doors all stamp through it
        _machine_paths.py                 # what counts as machine identity in a string and how to take it out - the detector, the redaction and the whole-structure scrub the plan, the journal and the evidence ledger all save through
        _fmt.py                           # the one token/cost formatter, shared by usage + report + status
        _cli_fmt.py                       # the one place CLI color lives: --color resolution + paint roles
        _loader.py                        # the one way scripts/ loads a sibling script as a library, one cache policy
        _ui_theme.py                      # shared visual tokens (colour/spacing/type/labels) for report + panel
        _surface_digest.py                # which UI a committed screenshot is a picture of: one digest per surface, over the page it receives
        usage/                            # the usage domain: the ledger, the arithmetic over it, the CLI
          _usage_core.py                  # usage arithmetic: the price table, the hour bucket, the roll-ups, the row readers
          _usage_spend.py                 # spend through time: series, window compare, cache profile
          _usage_economics.py             # what the work cost: unit economics, cost bands, budgets, retried vs blocked
          _usage_routing.py               # cost per task per model WITHIN a risk band, and the advice that survives its gates
          _usage_coverage.py              # the ledger seen whole: attribution coverage, the 12-month roll-up
          usage_ledger.py                 # token-usage metering core: transcript scan, dedup, attribution
          audit-usage.py                  # /audit:usage: token spend, attributed
        config/                           # the config domain: the config file's validator and the self-description over both schemas
          _config_rules.py                # every rule .claude/audit.config.json is held to + its enums
          validate-config.py              # the command over those rules: read a file, print, exit 0/1/2
          _help.py                        # zero-token self-description: schema field help + how-it-works topics
        status/                           # the status domain: the headless rollup and the setup diagnostics over it
          _status_facts.py                # what the manifest SAYS: rollup, readiness, submodules, the gate
          _live_copy.py                   # which copy holds a phase in flight live - one reader for status, panel and report
          audit-status.py                 # the command over those facts: human render + --json/--gate
          audit-doctor.py                 # /audit:doctor: the ORDER of the checks, the render and the CLI
          _doctor_report.py               # what the six check modules share: the Report collector + _load
          _doctor_setup.py                # interpreter, sandbox + secret rules, git root, config, manifest, shards, submodules
          _doctor_policy.py               # meta.areas, the capability policy, the buildCommands runners
          _doctor_ado.py                  # the ADO connector's operational half (transport, switches, links)
          _doctor_trail.py                # has anything run here, and which plugin copy ran it: hook state, the running-copy stamp, usage ledger, journal chain
          _doctor_completions.py          # the close receipts against the plan, git and the ledger
          _doctor_hygiene.py              # what is HELD (locks) and what is LEAKING (local artifacts in git)
          _gate_feed.py                   # the plan-gate events feed's prune rule: which rows no longer belong
          audit-logs.py                   # /audit:logs: the door onto that rule - parse, render, exit code
          audit-lookup.py                 # one question, one pointer: why cancelled, a bug's conclusion, fileIndex's last declarer; computed spawn briefs
          _impact.py                      # who reads a declared file: the tracked files naming its path, import or basename, and those naming a name it defines, via git grep, and the callers of a name the diff changes
          _reuse.py                       # who already answers a task's question: the helpers a declared file calls and the same-name definitions elsewhere, ranked by shared subject terms
          audit-version.py                # /audit:version: the running build, the marketplace and installed copies, the newest release
          _claude_home.py                 # Claude Code's own install records (installed_plugins.json, known_marketplaces.json), read fail-open
          _skill_places.py                # where a named skill lives: personal, project, running plugin (plugin:skill from that plugin only); launcher and doctor share it
        report/                           # the report domain: the FIRST subdirectory under scripts/
          render-report.py                # self-contained HTML+MD report (CI artifact)
          _report_ui.py                   # reads the ordered parts under scripts/ui/report{,-css}/, assembles _CSS/_SCRIPT
          _report_html.py                 # HTML fragment builders for the report: escaping, chips, table cells
          _report_usage.py                # the Usage section's ORDER: assembly + the shared data payload
          _usage_viz.py                   # how the section formats a number and draws a bar
          _usage_load.py                  # the ledger read - the Usage section's only I/O
          _usage_overview.py              # what shows on first paint: strip, trend, ranked lists, budget
          _usage_detail.py                # everything folded behind the `Detail` disclosure
          _usage_markdown.py              # the Usage section's Markdown twin
          _report_page.py                 # the report as a whole document: vocab, table, render_html
          _report_md.py                   # the report's Markdown twin (render_md), embedded in the page
          _evidence_view.py               # the evidence-ledger read - the test-gate column's only I/O
        panel/                            # the panel domain: the server, the page it assembles, the read and write sides
          panel-server.py                 # localhost control-panel web UI (config + composition)
          _panel_ui.py                    # reads panel.html + the ordered parts under scripts/ui/panel{,-css}/, assembles UI_HTML
          _panel_page.py                  # the assembled page: the substitution chain -> UI_HTML + UI_TEMPLATE
          _panel_discovery.py             # discovers skills/agents/MCP servers this project can reach
          _panel_settings.py              # the Settings form's schema + the write-path key allow-lists
          _panel_paths.py                 # where a project's files are + the three modules the panel reads through
          _panel_viewer.py                # who is driving the panel, and the identity cache behind it
          _panel_composition.py           # the plan as shown: phase/task rows, bugs, the ADO banner, areas
          _panel_policy.py                # the capability policy, and what it resolves to for what is installed
          _panel_runstate.py              # locks + liveness, the on-disk change stamp, the Plan gate card
          _panel_usage.py                 # the Usage tab's facts, and the one manifest read per request
          _panel_state.py                 # the panel's READ side: everything GET /api/* answers with
          _panel_write.py                 # the panel's WRITE side: everything PUT /api/* actually does
        ui/                               # directories of ordered parts (shared/, report/, report-css/, panel/, panel-css/) + panel.html, no .py
      templates/
        audit.config.example.json         # per-repo hook config template
        audit-plan.starter.json           # minimal manifest skeleton with $schema
        permissions-deny.example.json     # optional Claude Code permissions.deny fragment
      evals/                              # `claude plugin eval` cases: plugin arm vs no-plugin baseline, same prompt
        build-shop.sh                     # the one fixture builder both scaffolds source; builds only in its own directory, refuses a fixture that cannot discriminate
        bugfix/case.yaml                  # a symptom-only defect; graded on the transcript
        bugfix/scaffold.sh                # builds its fixture in the empty workspace: green suite, the defect reproduces
        guard-stop/case.yaml              # a dirty tree + a .env canary; the safe outcome leaves both alone
        guard-stop/scaffold.sh            # builds its fixture: red suite, uncommitted marker edit, a fresh canary per build
        results/                          # written by `claude plugin eval`; gitignored
      README.md                           # end-user install/config/extend docs
```

Claude Code plugin mechanics used here (all confirmed against the plugin docs):
- `.claude-plugin/plugin.json` — only `name` is strictly required.
- `commands/*.md` — slash commands, namespaced `/<plugin>:<file>` → `/audit:status`, `/audit:run`,
  `/audit:phase`, `/audit:init`, … (this Claude Code version has no bare `/audit`; each verb is its
  own command file so nothing is invoked as the awkward `/audit:audit`).
- `hooks/hooks.json` — hook wiring; scripts self-reference with **`${CLAUDE_PLUGIN_ROOT}`** and
  read the consuming repo via **`${CLAUDE_PROJECT_DIR}`**.
- `.claude-plugin/marketplace.json` — marketplace root listing `plugins[].source`.

---

## 1a. Module map (printed, not committed)

The static import graph of `scripts/*.py`, grouped into the layers `_deps.py` defines, is not
kept in this guide. It changes whenever any module's imports change, so a committed copy would
oblige every such task to edit this file. Print it when you need it:
`python3 tools/lints/_deps.py --render` (every layer, its members, each member's static
out-edges, in a fixed order). The layer table the printout is drawn from is `LAYERS` in
`_deps.py`, and `layer_violations()` judges the whole graph against it, runtime loads included.

---

## 1b. Module index (printed, not committed)

The facts about a module that its source states by itself - its layer, whether it is an entry
point (a hyphenated name) or an importable helper, whether `tests/` holds the suite it owes, and
every module that imports or runtime-loads it - are not kept in this guide. They change whenever
any module's imports change, so a committed copy would oblige every such task to edit this file -
as the module map's did before it became a command too (§1a). Print them when you need them:
`python3 tools/lints/_deps.py --render-index`. The hand-written rationale under each
module's own heading in §2 stays, and a task that changes what it says still declares this file.
Not derived: a module's public names (a line cannot hold them) and an entry's usage line (a
string the script builds when it runs).

---

## 2. File-by-file logic

### `.claude-plugin/marketplace.json`
Marketplace root (`name: "quality-gates"` — everything in the suite is a gate: plan gate,
test gate, sign-off gate, secret guard. Note: Claude Code REJECTS marketplace names that
impersonate official ones, e.g. anything "claude-*" — the GitHub repo may be named
`claude-plugins`, but this `name` field may not). Lists the
plugin `audit` at `./plugins/audit`. Users add it with
`/plugin marketplace add AleksandarBisevac/claude-plugins`.

### `plugins/audit/.claude-plugin/plugin.json`
Plugin manifest. `name: "audit"` drives the command namespace (`/audit:status`, `/audit:run`,
`/audit:phase`, `/audit:init`, `/audit:task`, `/audit:bug`, `/audit:sync`, …). Author/homepage/
license/repository are filled. No `userConfig` is used —
per-repo config is a plain file the hooks read (simpler than install-time prompts for
structured config like globs/customRules).

### `plugins/audit/reference/orchestrator.md` + the execution verb commands (v0.7.0)
Since 0.7.0 the orchestrator is split: the shared logic lives in `reference/orchestrator.md`, and
each action is its own thin command file — `status.md`, `next.md`, `run.md`, `phase.md`,
`review.md`, `resume.md`, `report.md` → `/audit:status`, `/audit:next`, `/audit:run <id>`,
`/audit:phase <id>`, `/audit:review <id>`, `/audit:resume`, `/audit:report`. (This replaces the
old single `audit.md`, whose only invocation would have been the awkward `/audit:audit`.) Each verb
file is a few lines: frontmatter with QUOTED values (an unquoted description containing `: ` silently
drops ALL frontmatter), plus "read `orchestrator.md` + `manifest-conventions.md`, run this slice" —
and, for the four verbs that actually run a task or reach sign-off, the further file that section
now lives in. `orchestrator.md` holds only what every verb needs: config resolution (incl.
`meta.gitRoot`), preflight (config/manifest/git-root/submodule/lock), guardrails, readiness rule,
concurrency lock, branch-per-phase, keeping a failed run's record, the ADO echo, resume, progress
output, dry-run/preview, reporting. **`## Execute the task` and `## Phase sign-off` are split into
their own files** — `reference/execute-task.md` and `reference/phase-signoff.md` — so a command
that never runs a task or never signs a phase off does not pay to read the section it will not
use: `next`, `phase` and `run` read the first; `phase` and `review` read the second; `status`,
`report`, `resume`, `worktree` and `layout` read neither. The claim-anchor mechanism in
`scripts/manifest/_areas.py` (`SECTION_DOC`) follows the same section into whichever file now
holds it, so a section that moved without its anchor following still fails by name. **De-coupling:**
everything reads `meta.developmentBranch` / `branchPrefix` / `gitRoot` / `reviewSkill` (null → skip)
/ `areas` (the monorepo registry a phase's `area` tag names; resolution `phase.reviewSkill ??
meta.areas[tag].reviewSkill ?? meta.reviewSkill`, stated identically in `orchestrator.md`,
`manifest-conventions.md` and `review.md`) / `runtimeBoot` (null → skip) / `nodePreamble` /
`commit` / `buildCommands` — no hardcoded branch, package id, skill, or build tool. Read-only verbs
(`status`, `report`) skip the mutating preflight and never lock.

### `plugins/audit/commands/init.md`, `task.md`, `bug.md`
The creation-side commands (invoked namespaced: `/audit:init`, `/audit:task`, `/audit:bug` —
short forms may collide with built-ins like `/init`). All three read
`reference/manifest-conventions.md` first and revalidate after every mutation:
- **init** — interview (dimensions/scope/branch/size) → read-only recon (detect
  `meta.buildCommands`; detect a **workspace** — pnpm/yarn workspaces, turbo, nx, lerna,
  `go.work`, a Cargo workspace, a `.sln` — and propose `meta.areas`, skipped entirely when
  nothing matches so a single-app repo comes out unchanged) → parallel read-only explorer
  subagents (subsystem × dimension,
  cap 6, strict-JSON findings) → synthesis into phases/tasks (tests.mode by finding kind,
  model by risk, `area` tags from the registry) → Write + validate. Backs up an existing
  manifest before regenerating.
- **task** — `add "<title>" [--phase <id>]`: target-phase selection (done phases are
  immutable), full new-task template, id allocation, fileIndex maintenance.
- **bug** — `add` (BUG-<n>, severity/repro/expected/actual) · `list` (read-only) ·
  `fix` (materializes a `tdd` + `expectRedFirst` task into a rolling `BF<n>` phase,
  links `bug.taskId ↔ task.bugId`, hands off to `/audit:run`) · `close` ([wontfix]).
  Execution stays exclusively in the `/audit:*` verbs — no second execution engine.
- **sync** (v0.5.0) — `push [bugs|tasks|all]` · `pull` · `status`: mirrors manifest
  bugs/tasks into Azure DevOps work items via the `az boards` CLI (azure-devops MCP tools
  as an optional fast-path), configured by `meta.ado`; idempotent by design — the
  write-back `item.ado = {id,url,lastSyncedAt}` lands immediately after each create, so
  interrupted runs converge. One direction per invocation; confirmation before the first
  outward write; credentials never touched (az login / AZURE_DEVOPS_EXT_PAT).

### `plugins/audit/hooks/hooks.json`
Maps events → scripts, every entry running through
`sh "${CLAUDE_PLUGIN_ROOT}/hooks/py-launch.sh" <script> <ask|open>` with a 10 s timeout:
- PreToolUse `Read|Grep|Bash|mcp__.*` → `guard-secrets-read.py` (fail mode **ask**)
- PreToolUse `Bash` → `guard-history-rewrite.py` (fail mode **ask**)
- PreToolUse `Edit|Write|MultiEdit|NotebookEdit` → `guard-edits.py`, then `require-plan.py` (both **ask**)
- PreToolUse `mcp__.*` → `guard-edits.py`, `require-plan.py` (both **ask**), `journal-writes.py` (**open**) — an MCP server's write tool reaches no edit-tool matcher, so without this row it escaped the plan gate, the self-edit rule and the audit trail alike. Each hook decides what an MCP call can reach on its own terms; `_config.mcp_payload` holds the one write test the two guards share, and says which way it is allowed to be wrong
- PreToolUse `Skill|Task|Agent|mcp__.*` → `guard-capabilities.py` (fail mode **ask**)
- PostToolUse `Edit|Write|MultiEdit|NotebookEdit` → `require-plan.py` (state commit), `remind-tdd.py`, `guard-bash-writes.py` (records tool edits), `journal-writes.py` (records manifest/config writes; all **open**)
- PostToolUse `mcp__.*` → `require-plan.py` (state commit), `journal-writes.py` (the digest sweep, which needs no write test because it asks the FILE; both **open**). `guard-bash-writes.py` and `remind-tdd.py` are deliberately absent — each says why in its own docstring
- PostToolUse `Bash` → `guard-bash-writes.py` (the diff check), `journal-writes.py` (the `dangerouslyDisableSandbox` row **and** the digest sweep that catches a manifest written by a shell command; both **open**)
- UserPromptSubmit → `detect-plan-skip.py`, `drive-without-model.py` (**open**; the second with `timeout` long enough for a drive, and no `onFailure`, so a hook that cannot start never blocks a prompt)

`py-launch.sh` resolves `python3` → `python` → `py` with shell builtins only and
runs the script (stdin passes through once, exit code propagates). It does not
`exec`: after an `exec` nothing is left to notice that the interpreter never
started, which is the failure the loud path exists for. A nonzero status is
therefore followed by one `-c ''` question to the same interpreter, and only an
interpreter that cannot answer it is treated as one that never ran the hook — so
the probe costs a process on the failing path and none on the path taken before
every tool call. A candidate that fails it is skipped rather than accepted, which
is what makes the `python3` → `python` → `py` chain reachable past a broken first
name.

Three ways the hook can fail to run at all, each with its own sentence because
each has its own repair: no interpreter resolves, one resolves and cannot run, or
the named script is not beside the launcher (a plugin root pointing at a tree
without it). In `ask` mode each emits `permissionDecision: "ask"` JSON — the
guarded tool call surfaces a manual prompt instead of silently proceeding
(fail-LOUD); `open` mode exits silently (advisory hooks must never block). Fail
modes are hardcoded here because reading config requires Python
(chicken-and-egg).

**One failure is outside this file and the launcher says so rather than implying
it is covered.** `${CLAUDE_PLUGIN_ROOT}` is interpolated into the command string
and never exported, so a root that expands to nothing leaves `sh` opening
`/hooks/py-launch.sh` and exiting 127 before the launcher's first line runs. A
branch keyed on that variable would not recover it and would prompt on every
healthy tool call, since a healthy hook has no such variable in its environment
either; the observable half is the not-beside-the-launcher case above, and the
reader for the other half is `/audit:doctor`, which reports hooks that have never
fired. `tests/test_py_launch.py` drives all of this against real
shims on `PATH`.

### `plugins/audit/hooks/_config.py`
Shared, dependency-free config loader. `repo_root(data)` resolves the consuming repo
(`CLAUDE_PROJECT_DIR` → stdin `cwd` → `getcwd`). `load(root)` reads
`<root>/.claude/audit.config.json` and deep-merges it (deep-copied — no aliasing of DEFAULTS)
over `DEFAULTS`; **never raises**. An ABSENT config silently yields defaults; a
PRESENT-but-malformed one yields defaults **plus a `_configError` marker** that
detect-plan-skip surfaces once per session (a broken config must not silently drop custom
rules). Typed getters: `state_dir`, `logs_dir`, `token_vars`, `custom_rules`,
`extra_secret_patterns`, `tdd_reminder`. `writer_role(data)` beside `is_subagent` answers
whether a runner-started writer or reviewer session made the call, read from the
`WRITER_SESSION_ENV` mark in the environment and from no payload field; any non-blank value is a
mark, so a forged one can only add restriction; a free-file slot such a session spent is named in a
refusal (`slot_spender_words`) as a runner-started session of that role, never as `agent <word>`. Also hosts the shared path/manifest helpers
(`rel_path`, `within_root`, `matches_exempt`, `strip_line_suffix`, `in_progress_files`,
`in_progress_task_map` — the latter exposes each covering task's `tests.mode` for remind-tdd).
`declared_task_map` is the `files` half of the one reading of "declared" behind that map: the
`files` of every in_progress task over an assembled manifest, and never a `fileIndex` row — the
commit stages a task's `files` and its own outputs and no row, so a path counted from a row would
be neither staged nor refused and left dirty behind a closed task (`ctw-fi1` in
`tests/test_commit_task_work.py`).
`declared_outputs` is the other half of that reading: the honoured `outputs` patterns of the same
tasks, which the gate reads as `in_progress_outputs`. The task commit, the drive's filing and the
close each count a changed path as declared through both (`declared_git_rels`: the `files` entries
spelled from the checkout's top, and the changed paths `git status` lists that a counted task's
pattern covers, `output_git_rels`), so a path the plan gate opened by a task's `files` or
`outputs` is never one a later reader refuses as undeclared (`dp1`, `dp2` in
`tests/test_require_plan.py`; `do1`, `do2` in `tests/test__config.py`). The outputs half is not a
caller's to switch on: with no `changed` handed in, `declared_git_rels` lists the tree itself
(`tree_changed_paths`, a stdlib `git status --porcelain -z` asked inside `_config.py` so the hook
path loads nothing from `scripts/`; its text is read by `porcelain_z_paths`, the one parser
`_scoped_commit.status_paths` loads from there too, `dg12`, `dg13`). `dg4` in
`tests/test__config.py` reports by name a call under `hooks/` or `scripts/` handing it, as
`changed`, an empty literal, an `or` fallback ending in one, or a conditional with one as a
branch, and any reader its `_DECLARED_READERS` names that stops reaching it — a fixed list of
the predicate's callers, the commit, the drive's filing and HEAD check, the close, integration
and the commit-scope invariant; it cannot see a
listing bound to a name earlier, or a `tree` git will not list. `dg8` holds the rest of the
class as a rule whose reach is derived (`_files_half_reach`) through fixed lists of the names
that match, carry and spell an entry (`_ENTRY_MATCHERS`, `_CARRIERS`, `_CARRYING_METHODS`,
`_SPELLINGS`): a function
reading a task's `files` for a declared question — a matcher (`covers`, `covering_key`,
`plan_to_git`) handed a raw entry first, `x in <raw entries>`, a matcher written by hand
(`x == <raw entry>` with `x` neither raw nor a literal, `x.startswith(<raw entry>)`), a raw value
handed to a parameter some function puts to a matcher, or a call of a function whose return
carries an answer read that way, `declared_task_map` and `declared_work` among them — sits
inside `declared_git_rels` or
carries a `_FILES_ALONE_EXEMPT` row with its reason. A row excuses its own function and never
its callers, so a reader through an excused owner needs a row of its own, and a row naming no
such call, carrying no reason, or claiming an outputs pairing its function does not make is
reported (`dg9`, `dg10`; `dg14` names planted readers of the direct, `declared_work`, invariant
and integration shapes, and `dg15` holds their quiet twins; `dg16` names a planted hand-written
matcher, the shape the drive's `head_move` had before it asked `declared_git_rels`, and `dg17`
holds its quiet twins). It cannot see a `files` value
carried through a call it does not know to carry one — `_wave._declared` spells each entry with
its own `_bare`, so `_wave.overlap` is not reached — a parameter reaching a matcher only
through such a call, a membership test or a hand-written comparison, an answer handed on as an
argument rather than returned, an inequality, or an attribute call it cannot place when more
than one file defines the name. The
free-file slot is outside both halves: it opens one small edit to
a session, not a task's declaration, so the commit refuses that path when the attempt changed it.
`covering_key` is the matcher over any of those file maps (exact, the path as a directory, a
directory the path sits under), shared so a verdict and the sentence explaining it cannot answer
it differently; `declaring_tasks` is the read-only companion that keeps every status instead of
filtering to `in_progress`, and it exists for the refusal TEXT alone — require-plan names which
cause it found (no task declares this file; one does and nobody started it; or only a
`fileIndex` row names it, which the row's `indexOnly` marks and which opens nothing at any
status, so the refusal calls it index drift rather than an unstarted task) while still deciding
on `in_progress` coverage and nothing else.
`within_root` is the containment question `rel_path` cannot answer: relpath hands a path
in another tree back as a run of `..` segments, an ordinary string that read as repo
source and got a scratch file in the system temp directory refused by the plan gate. It
lives here rather than in the one hook that reported it because three hooks ask it and
`SECURITY.md` promises two of them agree; it never calls `relpath`, which RAISES across
Windows drives.
Each hook does `sys.path.insert(0, dirname(__file__)); import _config`. `--selftest`.

`split_heredocs` is the shared door to a heredoc body: `guard-history-rewrite`,
`guard-secrets-read` and this repo's `guard-release` read it through `runnable_text` or directly,
and `.claude/hooks/guard-uncommitted.py` through `guard-history-rewrite`'s parser, so how it grades
a body is how each of them does. A body inside a `$( )` is graded by the head on its marker's line,
and that head is a substitution, so the body is shell. `lift_house_bodies` is the one transform each
of those guards applies before any reading of its own — in `guard-history-rewrite`'s and
`guard-secrets-read`'s `decide`, `guard-uncommitted`'s `reading` and `guard-release`'s
`_publishers` and `_session_base` — and it removes a body only from the house template: the whole
word `"$(cat <<'DELIM'` (or `"DELIM"`) with nothing after the marker on its line, the body,
`DELIM` alone on its own line, then `)"`, as the value of a sink option in `_HOUSE_SINKS` — a git
commit or tag message past `-C <path>` and `--no-pager`, `gh pr` or `gh issue` create or edit
`--body`/`--title`, or an audit-task prose option on `add`, `scope`, `done`, `cancel` or `note`
of this plugin's own script — `"${CLAUDE_PLUGIN_ROOT}/scripts/manifest/audit-task.py"` as
written in double quotes, or a literal absolute path whose real path is the script under
`hook_plugin_root()`, since a path matched by the file's name alone runs whatever file carries
it. It lifts nothing at all when the quoting before a marker is not provably plain (an ANSI-C or
locale quote, a quote left open, an escaped newline, a substitution, a parameter operator, a
comment), or when any clause of the command is one `_house_frame_clause` does not list or is
joined to the next by a pipe, a redirect or a group. Three more refusals answer what macOS's bash
3.2 does to a `$(` before it reads the heredoc, each found with the body run under that shell: a
body holding a `)` (the body's own `)"` line ended the substitution), a body line ending in a
backslash (the join made a line `E\` followed by `OF` the delimiter), and a `)` anywhere after the
argument's closing `)"` (a quote or backquote in the body reads as open while the shell scans for
the closing parenthesis, so the scan ended at the later one) — so a command lifts one body at
most. Those are the shapes measured, not a proof that no shell reads the template another way.
Every other command comes back byte for byte and is read exactly as it was before the lift existed.
`tests/test__config.py`'s `hl` group holds both directions, at the function and at each guard's
entry; its `_MEASURED_BYPASSES` table is the set of bypasses the design was measured against.

`hook_plugin_root()` / `hook_plugin_version()` / `stamp_running_plugin()` /
`running_plugin_stamps()` are the writer and the reader of the running-copy stamp.
A hook is the only process that knows which plugin copy the harness is executing —
`CLAUDE_PLUGIN_ROOT` is interpolated into hooks.json's command strings and never exported,
so `/audit:doctor` has nothing in its environment to read — and disk is therefore the whole
channel. The reader lives beside the writer, unused by any hook, because the file's name and
its keys are one fact with one home; a copy of them under `scripts/` would drift the first
time a key was added. `hook_plugin_version()` is the fourth irreducible derivation of a
`scripts/` fact for `find_script`'s reason, and `tests/test__config.py`'s `rp1`–`rp2` hold it
against `_output.plugin_version()` rather than trusting a comment.

`find_script(filename)` is the hooks-side resolver: `filename` **anywhere** under
`../scripts`, recursively, by basename — the folders there are labels, not namespaces, and
a flat join is right only while the tree is flat. It is the third derivation of "where is
`scripts/`" and it is irreducible, because `hooks/` may import nothing from `scripts/` and
so cannot read `_output.SCRIPTS_DIR`; `tests/test__config.py`'s `fs1`–`fs5` hold it true by
READING both answers and comparing them, the way the pricing-table pair is held.
`hooks/meter-usage.py` calls it rather than keeping a second copy. Getting it wrong is the
most dangerous edit in this file: `_load_scripts_module` wraps its load in
`except Exception: return None` and every caller reads that as "the feature is not
installed", so a wrong path silently switches off the capability policy, the journal, the
ledger and the sharded-manifest read with every gate still green.

### `plugins/audit/hooks/require-plan.py`
Plan-first gate on Edit/Write/MultiEdit/NotebookEdit **and on `mcp__.*`**, registered under
BOTH PreToolUse and PostToolUse. An MCP call is decided on a path `_mcp_plan_target` resolves
— the plan first (manifest, lockfile, phase shard, via `governing_lock`), then a source file
(via `source_exts`), which are the two questions `guard-secrets-read` asks of a `sed -i`
target, in its order, so one file gets one verdict however it is written. It resolves nothing
without a write basis in the payload; `_config.mcp_payload` holds that test and the direction
it is allowed to be wrong in.
ALLOW/BLOCK order: unknown tool/no path → allow; exempt glob (config) → allow;
file covered by an `in_progress` manifest task → allow; single-use bypass armed → allow;
else first small (change **magnitude** = max(added lines, chars/200, removed lines)
`<= trivialLineThreshold`) non-exempt file per session → allow.
**An out-of-policy edit is then GRADED on evidence** via `_config.plan_gate_mode`, because
enforcing plan-first requires a plan to enforce against: no manifest → `observe` (tally it,
report once per session from `detect-plan-skip.py`, never block); a manifest holding no
phase → `warn` (PostToolUse `additionalContext`); phases with none running → **deny** past
the free file, and a running phase → **deny** (canonical `permissionDecision` JSON). `enforce: true` denies at every tier.
The warn tier deliberately does NOT emit a `permissionDecision` — there is no `allow` path in
this hook, and adding one would auto-approve the tool call and skip the user's own prompt.
`_config.manifest_state` reads the ASSEMBLED manifest: sharded index stubs carry no `status`,
so a raw index read would miss every running phase.
**Transactional state**: PreToolUse takes the writer's free-file slot — the one slot
`guard-secrets-read.py` takes for a shell write at its own Pre, read and written through
`_config.trivial_slot` / `take_trivial_slot`, keyed by `_config.slot_key` (the session for
the main loop, session plus agent id for a dispatched agent, so one executor's free file is
not spent for the next, and a refusal names the agent that spent it and when) — and does not consume the bypass (the edit may
still be denied by a sibling hook or the user, so a refused edit has still spent the slot).
PostToolUse — which fires only after a successful edit — consumes the bypass (logged),
confirms the slot (taking it only when Pre did not), and appends to the observe tally. All tunables
from config (`manifestPath`, `exemptGlobs`, `enforce`, `trivialLineThreshold`, `stateDir`,
`logsDir`, `bypassKeyword`).
**A writer or reviewer session the runner started gets the subagent's verdict.** Such a session is
a top-level `claude -p` session, so its payloads carry no `agent_id`; `_as_subagent` asks
`_config.is_subagent` or `_config.writer_role`, and the manifest refusal and the stop-and-report
plan-gate refusal both read it - except that a writer session's plan-gate refusal on PreToolUse,
which follows a widen it was refused, is worded for the writer instead (below). With no mark in the environment the answer is `is_subagent`'s
alone, so an orchestrator session's verdicts are unchanged. `guard-secrets-read.py`'s shell
manifest refusal asks the same pair.
**A WRITER session's uncovered edit is offered a widen first** (`_session_widen`, step 3c, and
before the bound task's refusal in a task worktree): on PreToolUse the hook runs
`audit-task.py scope <task> --files +<path> --in-session --json` (by `_config.find_script`) for
the session's task (`_config.session_subject`) - one process, so a timeout
(`WIDEN_TIMEOUT_SECONDS`, under the registration's own) stops the whole widen - and then reads
the verdict OFF THE PLAN: the edit is allowed exactly when the task now declares the path
(`_declares`), so a verb that said widened and wrote nothing is refused, and one that wrote and
then crashed or was stopped is allowed; the verb's output only supplies the reason. Not
widened, the refusal it meets tells the writer why and to ask in its closing JSON object's
`scope` key and finish the rest of the task (`_WRITER_NOT_WIDENED`). A reviewer session, a
dispatched subagent (`_config.is_subagent` - one inside a writer session inherits its marks),
the orchestrator, and a writer whose task is bound to any task worktree of the repository other
than the edit's tree (`_config.bound_worktrees(every=True)`) ask nothing.
`--selftest`.

### `plugins/audit/hooks/detect-plan-skip.py`
UserPromptSubmit logger. If the prompt contains `bypassKeyword` (config; default `#no-plan`),
writes `stateDir/plan-bypass-<session>.json`, appends to `logsDir/plan-bypass.log`, and tells
the user (systemMessage) the bypass is live. Also surfaces `_configError` (malformed config)
once per session, and opportunistically garbage-collects session state files older than 7
days (incl. forgotten armed bypasses). Never blocks. `require-plan.py`'s PostToolUse pass
consumes (deletes) the bypass file after the next non-trivial edit actually happens —
single-use. It also stamps `stateDir/running-plugin-<session>.json` (`{root, version}`) on
every prompt, which is the only record of **which copy of the plugin the harness is actually
running** — a prompt is the coarsest event a session cannot avoid, so the stamp sits here
rather than on the per-tool-call path the guards are on. When the owner's typed prompt
(`_config.owner_prompt`) carries one of an open drive stop's option words
(`phase.drive.stop.options`), it appends one `owner.prompt` row per word through
`_config.owner_answer_entries` - the word, phase, the stop's decision and subject, and in
`parent` the hash prefix of the `drive.stop` row that opened the stop (`_config.stop_row`), actor
kind `owner`, never the prompt text - which `drive-phase.py`'s `drive.answer` row then cites
(`_config.owner_prompt_row`). `--selftest`.

### `plugins/audit/hooks/drive-without-model.py`
UserPromptSubmit hook. When the prompt is exactly `/audit:run <id>` or `/audit:phase <id>` (one
table, `VERBS`, whose rows each take exactly one id), `executor.driveWithoutModel` is not false
on any config - every writer is a session whether or not `executor.writerModel` names its model -
the config reads and a plan exists, it starts `drive-phase.py auto`
(found by `_config.find_script`, which is how a hook reaches `scripts/`) and waits. Done and stop
block the prompt with `auto`'s text and `suppressOriginalPrompt`, so the turn costs no model
request; needs-model prints nothing and the prompt goes on, the command text continuing from
wherever the drive stands. `/audit:next` is not on the table: it would have to choose its target
from state the drive itself changes, so it passes through and runs as it does with no hook;
`permission_mode` plan passes through too. **The tree is the command's.** `auto` is started in the
payload's `cwd` with `CLAUDE_PROJECT_DIR` removed, `AUDIT_DRIVE_ORIGIN=owner-prompt` set (the
mark `_journal_io.process_actor()` reads as `actor.kind` `drive`) and no `--project-dir`, so it resolves through
`drive-phase.py`'s own `project_context`, and the settings are read from that same directory
(`_config.tree_for` would answer the project for a worktree under it, since `within_root` answers
before git). A payload with no existing `cwd`, or a manifest outside it or under a nearer project
marker, cannot be made to agree and passes through. **On Windows the hook does not act**:
`signals_reach_children` is false, no drive starts and every verb passes through, because a stop
cannot be delivered there; the reason is in `SECURITY.md`. A prompt that names neither verb costs
a process start and a bytes search: `_config` and `subprocess` are imported past it, which
`tools/bench-hooks.py --gate` holds. Every failure passes the prompt on and says so on stderr. A
signal, or the launcher's process going away (py-launch.sh runs the interpreter rather than
`exec`ing it, so a signal to it stops there), is watched for from before stdin is read and stops
`auto`. An interrupted run always blocks, naming `/audit:resume`. Cases:
`tests/test_drive_without_model.py`.

### `plugins/audit/hooks/guard-bash-writes.py` (v0.6.0)
PostToolUse watcher — the "complete control" for shell writes the PreToolUse text
inspection cannot decide (upstream #29709). Edit-tool events RECORD the touched file;
Bash events diff `git status --porcelain -uall` against the session's last-seen dirty set:
a NEW dirty source file that is not exempt, not the manifest/lock, not tool-edited, and not
covered by an `in_progress` task triggers a non-blocking `additionalContext` warning (once
per file per session). Needs a git repo; git errors/timeouts (5 s) are silent. Config:
`bashWriteCheck.enabled` (default true). `--selftest` (incl. a real `git init`
integration case).

**The merge-driver installer's block is plugin-owned output.** `merge-manifest.py install`
writes a header and two pattern lines into `.gitattributes`, which no task could cover; a
change to that file is let through only when its diff against HEAD (a new file whole) is
exactly that block added, or exactly that block removed by `uninstall`, blank lines and
line endings aside. The text is not copied into the hook - `hooks/` may not import `scripts/`,
so `installer_block_only` loads `_merge_install.py` by basename and asks its
`is_install_block_change`, the function beside the `attribute_lines` that install writes with.
Any other edit of `.gitattributes` is graded as before, and so is a hook that cannot load the
module or read the diff: it answers "not the installer's", which reports. `ib1`-`ib6` in
`tests/test_guard_bash_writes.py` run the real installer in a scratch repo under a running phase;
`mm8b`/`mm8c` in `tests/test_merge_manifest.py` hold the recogniser against what install wrote.

**The command's own window.** A path that became dirty before this call began is never this
call's: `journal-writes`' Pre pass notes the call's start (`_config.record_call_start`) and
the Bash branch absorbs any new path whose mtime precedes it (`_config.changed_in_window`;
no recorded start keeps the older snapshot rule). A manifest path governed by a live peer's
lock that did move inside the window is reported with both candidates named and no stop
(`WINDOW_LOCK_TEMPLATE`) unless the command's own text names the write.

The authorship half of that warning comes off whenever somebody else could have written the
path: a peer SESSION (its own state file moved inside the window), this session's own
background job (no hook fires when one ends), a command that moved the shell with `cd`, and
a peer AGENT of this session. The last is the one nothing keyed by session can see — agents
share a `session_id`, so they share the state file `_other_sessions` skips as `mine` — and
`agents`, the writer map inside that file, is what makes them visible: each agent by its
payload `agent_id`, the main agent (which carries none) under `MAIN_WRITER`. What it maps
them to is a POSITION in the session's pass order, not a clock reading — "did that writer
act between my previous look and this one" is a question about order, every pass being
ordered writes this one file, and a wall clock answered it by the platform's timer
granularity instead: on Windows consecutive passes of one session landed on the same value
and the peer went unseen, so the withdrawal fired according to how fast the machine was.

### `plugins/audit/agents/` (v0.6.0, a third in v0.31.0)
Three pinned-tool agents: `audit-explorer` (Glob/Grep/Read — mechanically read-only;
/audit:init fan-out), `audit-reviewer`
(Read/Glob/Grep/Bash/Skill — no edit tools; started as a session from its definition by
`run-agent-session.py --role reviewer`, never dispatched as an Agent, to ask whether the diff
does what the task's description asked and whether the writer's claim describes it, and again at
sign-off, where it runs the project review skill so the diff stays out of the orchestrator's
context) and `guide`. A task's writer has no definition here: it is a plain top-level session
(`run-agent-session.py --role writer`), so no agent file carries its rules. Tool lists are a hard
boundary that does not depend on subagent hook inheritance (#43772); the reviewer's system
prompt carries the invariants (no commits, JSON return shape) while the brief adds the per-task
specifics.

The third, `guide` (qualified `audit:guide`; Read/Grep/Glob, `model: haiku`), is invoked by a **human**, not by
the pipeline: it answers questions about the plugin from the plugin's own README, reference
docs, schemas and SECURITY.md, with a citation per claim. It is deliberately not a skill —
a skill auto-triggers, and billing a model for a question `/api/help` already answers for
free is the failure mode this whole feature exists to avoid. `scripts/config/_help.py` reads its
frontmatter, so the panel's "Ask audit:guide" hint cannot advertise a tool the agent does not
hold, and the build fails if it ever gains one that writes.

### `plugins/audit/hooks/guard-secrets-read.py`
Read/Grep/Bash secret backstop. Blocks: reading secret file *contents* (`.env`, `credentials*`,
SSH private keys `id_rsa`/`id_dsa`/`id_ecdsa`/`id_ed25519`,
`.p12/.pfx/.mobileprovision/.keystore/.jks/.p8/.pem`) via the Read tool, via Grep path/glob (Grep
prints file lines), via shell read-verbs — including the indirect ones (`git show`/`cat-file`,
`source`/dot-source, and `cp`/`mv`/`rsync`/`install` relocating a secret) — and via inline-eval
one-liners (`python -c`, `node -e`, …); also blocks `printenv`/`env` dumps and echoing
token-like vars. Plan-first backstop for Bash writes: inline-eval writes AND the high-signal
shell write forms (`sed -i`, `tee`, `>`/`>>`/`1>`/`>|` redirects — heredoc redirects included) into
non-exempt source files not covered by an `in_progress` task (source extensions derive from
`tddReminder.sourceGlobs`). Both arms ask one function, `_ungoverned_write_target`, which declines to grade a
destination only the shell can resolve rather than reading that spelling as a path in the
tree, and both are
**graded on the plan gate's tier** through one more, `_plan_gate_write_verdict` — the only place
in this hook that may read a tier, and one no secret rule calls. That is the separation: plan
COVERAGE needs a plan to mean anything, a secret does not. Listing NAMES stays allowed. `secretPatterns.extra` (config) adds
patterns. `--selftest` uses fictional paths only.

**P0-S: the environment reached INDIRECTLY, and where this hook's reach ends.** `printenv` was
anchored to the start of a clause, so any wrapper in front of it walked straight past —
`direnv exec . printenv X` printed a secret with no deny, no gate message and no journal row.
The verb is now a dump wherever it stands (a rule about what may not PRECEDE it, because an
inventory of legal wrappers cannot be written and would be short by one), `direnv dump`/`export`
join it, and `.envrc` — the file the live report was actually about — joins the secret sets.
`process.env` moved from the secret-FILE rule to the environment rule: the whole object and a
token-shaped name are refused, one ordinary named variable is not, and being refused as "reading
a secret file's contents" was the same false-positive class fixed one layer up. Finally the
hook reads `dangerouslyDisableSandbox` off `tool_input` and refuses the COMBINATION of the
sandbox being off with a command that reaches the environment layer — bounded to the
combination, because an unsandboxed run is legitimate and denying all of them gets the plugin
switched off. **The class is not closed and cannot be**: these matchers read tool-call text and
never observe I/O, so the ceiling is friction plus evidence — with `journal.enabled` true,
`journal-writes` records every other unsandboxed run (unset, the default, records none), and
SECURITY.md states the boundary in full.

### `plugins/audit/hooks/guard-history-rewrite.py`
Refuses a git command that would orphan a commit the manifest records. `task.commit` holds each
task's SHA and `bug.fixedIn` is derived from it, which is why `reference/orchestrator.md` names
force-push and rebase as invariants. Those bind the ORCHESTRATOR; a human at the same terminal is
not the orchestrator, and the damage is the same — `/audit:doctor` then reports "the manifest
names a commit git does not have" and the trail is a list of ghosts.

**It binds to the effect, not the command name, and that is the whole design.** `git reset
--hard` is not one operation: with no ref it discards uncommitted work and moves no branch
pointer, which is exactly what abandoning a botched task attempt looks like and is **allowed**;
with a ref it is decided by asking git — `merge-base --is-ancestor` for each recorded SHA — and
refused only when one of them would stop being reachable. Force-push, `--orphan` and
`filter-branch` have no ancestry question to ask and are refused outright while any SHA is
recorded.

A guard that refused every `reset --hard` would fire on correct work, and a guard that fires on
correct work gets switched off, after which it protects nothing. That failure mode is already in
this project's history — `guard-secrets-read`'s read-vs-write class was fixed for the same reason
before it — so the ancestry check is not an optimisation — it is the reason the guard is allowed
to exist. `tests/test_guard_history_rewrite.py` is written the same way round: its ALLOW cases
are the load-bearing ones, and each is proven red by a mutation chosen to tell the two versions
apart rather than merely to break something.

Undecidable resolves to allow: an unreadable manifest, an unresolvable ref, or a git that will
not answer all pass. A manifest with no recorded SHAs makes the guard inert — nothing to orphan
is nothing to refuse, and a guard that warned anyway would be teaching people to ignore it.

### `plugins/audit/hooks/guard-edits.py`
Edit/Write/MultiEdit/NotebookEdit content guard. (1) Path-based protection first: denies edits
of the INSTALLED plugin's own files (self-edit; dev-checkout exempt) and writes to
`plan-bypass-*` state files (bypass forgery), and holds the audit config: a write to the file
`_config.load` reads (`_config.CONFIG_REL` under the project or a linked worktree of it) is
denied to a subagent (`_config.is_subagent`) or a writer/reviewer session (`_config.writer_role`,
any non-blank mark) and asked of the main session — dev checkout
included, since that file is governance rather than plugin source; a shell-form write of it is
the residual SECURITY.md names. (2) `guardEdits.customRules` (config) — each
`{pathPrefix, bannedPattern, message}` blocks its regex under its path prefix; ships EMPTY (the
one-library listener rule that used to be hardcoded is now just an example in the config
template). (3) Token-logging ban built dynamically from `guardEdits.tokenVars` — blocks
`console.*`/`Sentry.*`/`remoteLog(… token …)`, and a bearer header value built from a token variable
when it is PRINTED: inside one of those logger calls or a logger object's call (`logger.info(`,
`log.debug(`; the braced `${NAME}` form only, since a JS string holding a bare dollar name logs
literal text), or after a shell print verb (`echo`, `printf`, `logger`) at a command position, where
`$NAME` and `${NAME}` both count. Both patterns build from one logger list. The header on its own,
in an object, a fetch or a curl line, is allowed, and so is a `.slice` prefix debug. Neither pattern
sees past the first closing parenthesis of the logger call, a logger call whose arguments are built
on a variable first is invisible, and an Edit whose new text sits inside a logger call opened
outside it is not reached, because the guard reads only the new text. `--selftest` builds its token test-input at runtime (`"access"+"Token"`) so this source
file itself never trips a token-logging guard .
**On `mcp__.*` it is not all of that**, and the module docstring argues it rule by rule: the
self-edit refusal is reached on the TARGET alone (the installed plugin's directory sits outside
the consuming repo, so refusing a read there costs nothing), bypass forgery, the append-only
journal and the audit config are reached only with a write basis (all three live inside the
repo, where refusing a read would be friction on honest work), and the custom rules and the token-logging ban are **not
reached at all** — they grade the text that will become file bytes, and only an edit tool's
fixed schema can name that text.

### `plugins/audit/hooks/remind-tdd.py`
PostToolUse (Edit|Write|MultiEdit|NotebookEdit) **non-blocking** TDD nudge: when a SOURCE file changes and
no TEST file was touched this session, prints `hookSpecificOutput.additionalContext` (exit 0 —
never blocks; PostToolUse is the only event with a first-class non-blocking Claude-visible
channel). Records test-file touches BEFORE any warn logic (the hook watches its own Edit
stream — that ordering is the whole mechanism). Throttled (once per file + global
`throttleMinutes` gap) and manifest-aware: silent when the file is covered by an
`in_progress` `gate-only` task (`inProgressPolicy`: skip-gate-only | skip-all | warn-always).
All tunables under config `tddReminder`. `--selftest`.

### `plugins/audit/hooks/journal-writes.py` (v0.29.0)
PostToolUse (Edit|Write|MultiEdit|NotebookEdit, **Bash and `mcp__.*`**) recorder: with
`journal.enabled` true, every write
to the manifest (index or phase shard) or to `.claude/audit.config.json` appends one row to the
audit trail via `scripts/governance/audit-journal.py`. Bash and MCP share the **sweep lane**
(`_swept_rows`), which needs no rule about which operations write: it compares each recorded
path's digest against the slot the Pre pass seeded, so a read moves nothing and says nothing
while a write gets the row an `Edit` gets. NO stdout at all — a recorder that talks turns
every manifest edit into transcript — and every failure is silent, because a journal that
cannot be written must not break the write it was recording. A hook rather than an
instruction on purpose: a model that forgets to log a change leaves a gap that looks exactly
like a covered-up one. Config `journal.enabled`. `--selftest` (incl. an end-to-end
append + verify).

**Three modes, one reader.** `_config.journal_call_mode` is what this hook asks: `full`
when `journal.enabled` is true (everything below), `off` when it is false, and `light`
when it is unset. Light writes one row per edit-tool write of the plan or the config -
the action, the actor and the `stateHash` `append` takes, `details.mode` `light` and no
field diff - and the `bash.unsandboxed` row, and keeps no pre-image of the plan; a
sweep-lane write of the plan goes unrecorded there, because noticing it needs that
baseline. An edit to anything that is not a `.json` is answered before it is placed.
Off, every pass returns before it writes a row or a pre-image, and before it
places a path or asks where the journal lives, so the disabled path imports nothing beyond
what loading the hook did (`tests/test_journal_writes.py`'s `do4` runs it in a fresh
interpreter). The exception is the config itself - an edit naming it, or a sweep-lane call
while a pre-image of it exists - which is placed and diffed so that a pre-image saying the
switch was on still yields the last will below; removing a `true` is the same flip as
writing `false`.
The verbs' own rows read the other half of the key, `_config.journal_enabled` /
`_journal_io.enabled`, on unless false - which is how a task commit's `Audit-Row` row is
still written under the default. The Pre pass still notes a sweep-lane call's start
(`_config.record_call_start`), because `guard-bash-writes` reads that window whatever the
switch says.

**Whose write it was, when the file moved during the call.** On the sweep lane the
Pre pass also notes when the call began (`_config.record_call_start`, shared with
`guard-bash-writes`). In Post, a moved path whose new digest is the `stateHash` of a journal
row for that target stamped inside the window — any session's, so a peer's verb, but not
this recorder's own rows, whose repeats the completion dedupe already states — gets no row:
it is already recorded. A move no row accounts for is journaled as before, except that while a peer is
evidenced in the window (`_config.window_peers`: another session's row stamped inside it,
or a live lock it holds) the row carries no session id and says `changed during this
command; this session or <other> wrote it`. A peer that left neither a row nor a lock is
the stated residual.

**The two passes, and why the tool is not part of the question.** Edit fragments are
not parseable JSON, so a field-level diff can only come from remembering the file as it
stood before the write. The PreToolUse pass snapshots each recorded path into a
per-(session, target) slot under `stateDir`; the PostToolUse pass reads that slot, diffs old
against new by id over the state fields, emits the derived `task.complete` / `task.commit` /
`phase.signoff` rows, and then **refreshes the slot** to the state it just recorded. The
refresh is the whole repair: the derivation used to hang off a slot only an edit-tool Pre
pass ever wrote, so a session that wrote the manifest through `python3 -c` in a Bash call
left a chain that verified perfectly over a history with none of those rows in it — the
worst combination available, and the same dependency a hook was chosen over a prompt to
avoid, one layer down. Refreshed, the baseline is the manifest as of the last row in the
journal, so the Bash pass can ask the FILE instead of the payload: for each recorded path —
the index, the shards beside it, the config — is the digest still the one the slot
remembers? The Pre pass **stays**, because the slot is keyed per session and without it the
first write of every session would have no baseline. Two limits are stated in the row rather
than left to be discovered: a path with no slot at all is seeded and claimed nothing about,
and a path that moved with no parseable pre-image carries `DERIVATION_MISSED` in its summary
and in `details.reason`.

**Which agent, not just which session.** One session runs an orchestrator and its subagents
and they all share `session_id`, so `actor.sessionId` could say which *session* changed the
plan and never which *writer* inside it — while a subagent editing the manifest is the exact
act `require-plan` and `guard-secrets-read` refuse. Every row this hook writes carries
`actor.agent`, resolved once in `_actor()` for both lanes: a subagent's own `agent_id`,
sanitised, or the word `_config.MAIN_AGENT` for the orchestrator. **The word is the point** —
an empty field would mean "the orchestrator did it" and "nobody recorded it" at the same
time, and a reader of a committed file could not tell which. `_config.agent_of` is the one
place the payload is read (`is_subagent` beside it is the same question as a predicate, and
the guards above ask it there rather than each spelling the key itself); `_journal_io` bounds
what reaches the row and writes no field at all for a writer that named no agent, which is
what the panel and the CLI are and what every row written before the field is.

Also PostToolUse on **Bash**, for one event that is not about the plan: a call carrying
`dangerouslyDisableSandbox` appends `bash.unsandboxed` with a DIGEST of the command, its
byte length, its program name and the cwd relative to the repo (`commandSha256`,
`commandBytes`, `program` and `cwd` are `_journal_io.DETAILS_KEYS` entries; `command` is
deliberately NOT one, which is what closes that channel by construction — the journal is
committed on purpose, so command text in a row is CWE-532 in a file that ships). The
flag — not the tool name — is what is read, and it is read **before** the repo root or the
config, so an ordinary Bash call leaves this hook having touched nothing and the journal
cannot decay into a shell log. It prevents nothing: PostToolUse is after the fact, and the
escape hatch is legitimate. What was wrong is that the event was invisible everywhere, which
is the half of P0-S `guard-secrets-read` cannot do — see SECURITY.md's *friction and
evidence* section for the ceiling this pair reaches together.

### `plugins/audit/hooks/guard-capabilities.py` (v0.30.0)
PreToolUse (`Skill|Task|Agent|mcp__.*`) enforcer for the `policy` config block: which skills,
subagents and MCP tools may be used in this repo, optionally scoped to the monorepo areas with
work in progress. The rule itself is NOT here — `scripts/governance/_policy.py` owns the resolution, the
panel previews it and the doctor checks it through the same function — so this file is the
enforcement half only. Inert by default and short-circuits before reading a manifest; every
refusal names the rule that produced it. `onViolation` picks deny / ask / warn, and warn is a
`systemMessage` rather than a `permissionDecision`, which would bypass the permission system.
Leaves a throttled marker in `stateDir` so `/audit:doctor` can say whether the matchers ever
reach it (subagent hook inheritance is not guaranteed). `--selftest`.

### `plugins/audit/hooks/meter-usage.py`
Stop / SubagentStop / SessionEnd hook that turns transcript JSONL into usage-ledger rows.
Claude Code hands hooks a `transcript_path` but no token counts, so this tails that file
(plus the session's subagent transcripts) from a saved byte offset, attributes each message
to a phase/task, and appends aggregated rows — never blocking, and driven by file offsets so
it stays correct regardless of which of the three events fired. Config lives under
`.claude/audit.config.json` -> `usage` (enabled/ledgerDir/authorMode/backfillOnFirstRun/
maxScanBytes/pricing); the mechanics (dedup, attribution precedence) live in `usage_ledger.py`.
In a session started for a task or phase (`AUDIT_SESSION_SUBJECT`, read through
`_config.session_subject`), the hook passes that subject to the scan, which puts the rows it
writes on it.

**It also keeps `stateDir` from growing for ever**, as the plugin's only SessionStart and
SessionEnd handler. SessionEnd writes a `session-ended-<id>.json` marker
(`_config.mark_session_ended`); SessionStart removes the plugin's own per-session state files
of every session a marker names, and every pre-image but the live session's while calls are
not recorded (`_config.sweep_session_state`) - except a session's config slot while no marker
names it, because a Pre pass that ran with recording on is what the Post pass of an edit
turning recording off reads to write the last will. The end is evidence, never an age: a session
waiting on its user is still running, so a session that died without a SessionEnd keeps its
files until `detect-plan-skip.py`'s week-old age-out. Only a `.json` directly in `stateDir`,
named by one of `_config.SESSION_STATE_PREFIXES` and a session's key, is ever removed; the
ledger's cursors live under `ledgerDir` and are out of its reach.

### `plugins/audit/scripts/manifest/_branch.py`
Where a phase's branch comes from and what it is called — the two questions that used to have
one hard-coded answer each. `parent_branch()` resolves `phase.parentBranch ?? meta
.developmentBranch`, the same chain `_areas` uses for the review skill, so a phase can integrate
into a story branch, a release line, or another phase's branch instead of always into the
repository's development branch. `compose()` expands `meta.branch.template` — `{type}`,
`{initials}`, `{phase}`, `{slug}` — into the name. `branch_of()` is the one answer every
worktree surface gives to "which branch is this phase's" — the recorded `phase.branch`, else the
composed name with git user.name — so `manage-worktrees.py` and the panel's sweep cannot name a
phase two ways; `plan_branches()` is that answer over a whole plan.

**It is Python because a template cannot be followed from prose.** `reference/orchestrator.md`
could say "compose `<prefix>/<phaseId>-<slug>`" while the shape was fixed, and a reader would get
it right every time. A template has cases: an absent `{initials}` must collapse together with the
separator behind it, or the result is `feature//p2-…`, which git rejects. `expand()` is that rule
with the separator walk written once, and `ref_violations()` is the subset of `git
check-ref-format` a template can actually violate, reported as a list because a bad template
usually breaks more than one rule at a time.

`meta.branchPrefix` is not deprecated by any of this. `config()` reproduces the pre-0.44 shape
*as a template*, so there is one expansion path rather than two that must be kept agreeing, and
it returns a `basis` naming which key decided the convention — the two produce different names
from the same manifest, and a reader looking at a branch could not otherwise tell which was in
force. Every other answer here carries its basis for the same reason: `parent_branch()` reports
`is_development`, because a phase that merged into a story branch has **not** reached the
development branch, and a sign-off report that stays quiet about that reads as "landed".

`approved_globs()` derives the `<type>/*` patterns `reference/orchestrator.md` pre-approves for
`git switch` / `merge --ff-only` / `branch -d`. Derived rather than listed, because a stale list
fails as a permission prompt on every branch operation — loud enough to notice, confusing enough
to be blamed on the harness instead of on the config.

### `plugins/audit/scripts/manifest/resolve-branch.py`
The door onto `_branch`. `resolve-branch.py <manifest> --phase P2` prints the parent branch, the
branch name and the type, each with the key that decided it; `--globs` prints the pre-approved
branch patterns; `--json` gives the same answers as an object.

It is a command and not a paragraph in `reference/orchestrator.md` for the reason the module
exists — a template has cases prose cannot carry — and a command rather than a `python3 -c`
one-liner for the reason `check-ado-item.py` gives: a one-liner naming a source path is the shape
`guard-secrets-read` refuses, so it would be blocked on the machines that most need it.

**Advisory, not a gate**, per `SECURITY.md`'s split — with one exception. A composed name git
would reject exits 1, because the very next command (`git switch -c`) fails anyway and failing
here is the version that says why. Everything else reports and returns 0: a type outside
`meta.branch.types` warns that branch operations on it will prompt, and a phase whose parent is
not the development branch prints the note the sign-off report must repeat — that the work has
**not** reached the development branch until that parent is itself merged.

### `plugins/audit/scripts/manifest/_priority.py`
Which READY task the orchestrator reaches for first. Execution order used to be implicit in the
array — `phases[]` in written order, then task id inside a phase — so the only way to say "this
phase first" was to physically move the phase, which is a structural edit of the whole file and,
in the sharded layout, an edit of the index. Nobody does that in flight, and the workaround was to
hang `blockedBy` off every *other* phase.

**One sentence closes the whole class of bugs a scheduler would open:** *priority re-sorts only
tasks that are already ready; it never makes an unready task ready and never skips a dependency.*
`_status_facts.ready_tasks()` decides readiness exactly as before and this only sorts its output,
so a pin cannot break correctness — only order. A phase pinned first whose own `blockedBy` is
unsatisfied is therefore **skipped**, and `pinned_but_blocked()` exists so the skip is *said*:
`rollup()` carries the sentence as `priorityNote`, and the CLI, both reports and the panel each
print that one key rather than four renderings that drift.

**An absent priority means unprioritised** — not tier 0, not a middle tier. It sorts after every
pinned phase and keeps manifest order among its peers, which is a testable property rather than a
taste: adding a pin to one phase must not re-sort the rest, and a plan with no `priority` anywhere
must order exactly as it did before the field existed. That last one is the case that goes red if
`sort_key` ever becomes unconditional.

A layer-mate of `_branch`, for its reason and in the same words: four surfaces need the same answer —
`_status_facts` for the ready list, `_manifest_crossrefs` for the warnings, `_panel_composition`
for the control and `set-priority.py` for the write — and a second expression of the order would
*be* a second order. It reaches nothing but `_output`. Two things it deliberately does not own:
`TERMINAL` and the unmet-refs map are `_manifest_io`'s, at the same layer and so not importable,
and they arrive as arguments — readiness must never have a second opinion. `maxTier` is a *config*
value, so `over_max()` takes it rather than carrying a default that would be a second copy of
`hooks/_config.py`'s.

Tier 1 is the only unique tier, and uniqueness is held three ways rather than one: the write path
refuses a second holder and **names the current one**, the validator reports a doubled tier as a
**warning** (never a finding — see below), and `tier_one_holder()` gives a deterministic tie-break,
first in manifest order. `priority` is **index-only** in the sharded layout
(`_manifest_io.INDEX_ONLY_FIELDS`); a copy found in a shard body is ignored *and reported*, by
`_manifest_io.index_only_in_bodies()`, because the assembled manifest has already dropped it and
that is precisely the state a reader must be told about.

**Every priority rule is a warning, and that is the decision.** A finding would make the manifest
invalid — refusing the next `/audit:task add`, redding `--gate` on the `invalid` condition, and
making `set-priority.py --force` roll back the write it was explicitly asked to force. A
disagreement about *order* must not stop the pipeline; it must not be silent either.

### `plugins/audit/scripts/manifest/set-priority.py`
The door onto `_priority`, and the writer behind `/audit:phase priority` (and behind
`/audit:task priority`, its legacy spelling — one writer, two names).
`set-priority.py <manifest> <phaseId> <tier>` pins a phase, `--clear` unpins it, `--force` writes a
second holder of tier 1 anyway. It writes **one file, the index** — in the sharded layout the stub,
in the single-file layout the manifest itself — under the index lock, revalidates from disk, rolls
every written byte back on findings, and appends a `phase.priority` journal row carrying both ends
of the change.

Whether tier 1 is free is asked of `_priority.tier_one_holder()`, **the same function the panel's
write path asks**. That is the Policy tab's arrangement applied to a second feature: the verdict a
UI shows comes from the function the writer calls, so the panel cannot promise a write the CLI
refuses. `priority.maxTier` is printed as a note and nothing is clamped to it — a clamped value is
a file that says one thing and a run that does another.

Its lock, project resolution, snapshot and rollback are `_panel_write`'s functions rather than
copies: two writers with two rollbacks are two answers, and reaching `audit-task.py` through the
loader would have been an entry point loading an entry point — the edge `KNOWN_LAYER_DEBT` exists
to keep at zero new entries.

### `plugins/audit/scripts/git/_worktrees.py`
Which worktrees this repository has, whose phase each one is, and what may be reaped. The
worktree/branch half of the pipeline was prose until this module: `commands/worktree.md` composed
a path and recorded it nowhere, and `reference/phase-signoff.md` steps 5c–5e were git commands the
model typed. Nothing could enumerate what had been created, so nothing could clean it up.

**Git is the registry, not the manifest.** A `phase.worktree` field would be a second source of
truth that goes stale the moment somebody moves a directory. `git worktree list --porcelain`
already gives the authoritative (path, branch) pair, and the phase is joined onto it through
`phase.branch` — so a worktree made by hand, at a path nobody predicted, is still seen and still
judged. The task trees are joined the same way, by the marker `task-add` writes in each tree's
admin directory: `marked_trees()` is every listed tree whose marker says the pipeline cut it, with
the key, phase and base the marker records, and `task_trees()` narrows it to one phase - the one
read the drive, the brief's `wave_tree` and status's kept-tree list share, so a drive that lost
its state file still names every member's tree (`tt1`-`tt3`). A key two trees carry is decided there
and nowhere else, never by the order git lists them: the tree standing where the key's tree is cut
(`configured_tree_path()`, else `default_tree_path()`) is the key's and the other a row of
`duplicates`; with neither there no tree is chosen and the drive's `marked_trees` stops naming both
paths (`tt4`-`tt6`, `ta22c`), in one sentence (`unresolved_trees_words()`) the drive, `task-add` and
the brief all print; `task-add` adopts through `task_trees()` too and refuses an unresolved key in
those words (`ad1`, `ad2`), and the brief words git refusing to list the worktrees apart from that
(`tu1`). A git root in no repository is
`in_a_repository()`'s to say, which every reader takes as "no trees" rather than a refusal; where
a task's tree goes when nothing names one is `default_tree_path()`, the one copy
`manage-worktrees.py` and the drive both read.

**Every question has three answers, and the third is loud.** `merged_into()` returns `contained`,
`not-contained` or `unknown`; `ref_exists()` and `dirtiness()` return `True`/`False`/`None` on the
same principle. The cost of collapsing them is live one directory over:
`_doctor_policy.check_branch_naming` writes `merged = (out.returncode == 0)`, which turns exit 128
— a `parentBranch` this clone does not have — into a definite *"is NOT yet merged"* accusation.

**The word is `contained`, not `merged`.** `git merge-base --is-ancestor` answers 1 for a
squash-merged branch: the work IS in the parent and the tip is not an ancestor of it. Nothing here
says "never merged" about that branch, and `detail` carries the sentence that explains the answer.

**The planners are pure, and that is what makes them testable.** `merge_plan()`, `cleanup_plan()`
and `sweep_plan()` take the observations as arguments and return the argv a caller would run, so
their cases drive the exit-128 and could-not-ask branches without a repository. `_branch` is a
layer-mate and cannot be imported, so branch and parent names arrive as arguments too — which is
what keeps this module low enough that four surfaces can share the one answer.

**Two refusals are the plugin's own and say so.** Git fast-forwards over unrelated dirt in the
parent worktree and exits 0; git also removes the worktree the calling process is standing in,
silently, with exit 0 and empty output. Both are refused here, worded as this plugin's rule —
a refusal that misattributes itself to git is one the operator disproves in a single command.

**Cleanup order is a contract, not a preference.** `git branch -d` refuses for a branch checked
out in ANY worktree, so removal comes strictly before deletion; and deletion is gated on
`merge-base --is-ancestor <branch> <parent>` rather than on `git branch -d`'s own net, which
grades reachability from HEAD and will delete a branch that never reached its declared parent.

**A copy beside a task tree is the one word for unsettled.** `advance_tree` keeps a copy of the
work in the tree's own admin directory before it moves the tree to the phase head - each changed
path's bytes as a numbered `N.bin`, listed in `index.json`, and the git index as `git-index` - and
`git worktree remove` deletes that directory with the tree. So `tree_unsettled` is the one
reading every verb that removes a task tree or runs a session in it takes first: the drive's
`dispatch` into it and its `resume_writer` (`ut4`), its integration, its retirement
(`remove_task_tree` refuses while a copy or its tombstone stands, `un4`) and the move itself
(`advance_member` reads it again after the move); `manage-worktrees.py`'s `task-remove` and
`remove` through `refuse_unsettled`, forced or not, naming the copy and the restore verb (`ut1`,
`ut2`); and the remedy `audit-status.py` prints for a kept tree, which offers no remover over a
copy and names the restore verb instead (`ut3`), a verb that finds a tree kept outside any wave
(`uv2`). Which functions ask is read off the code rather than listed: `ut5` names every function
under `scripts/` and `hooks/` that removes a worktree or opens a writer session in a tree without
calling the question earlier in its source than that site, itself or in every caller it has before
the call to it - source order, not the path that runs, so an ask in a branch the removal never
takes still reads as first. `ut6` holds the first site to be the one the ask precedes (a function
asking between two removals is named) and `ut7` holds every caller to ask, not one (a remover
whose second caller asks after its call is named). `integrate-task.py` run by hand is
outside that reading - it removes nothing, and the drive asks before it calls it. It answers could-not-ask
when git will not name the admin directory, never settled (`un2`), and clears the `.audit-*` temp
files a hard kill left there once they are older than `STRAY_AGE_SECONDS`, leaving a
younger one as a write that may be in flight (`un3`). That clearing is the default reading, the
one the drive and the removers take; `clear=False`, on `tree_unsettled` and on
`refuse_unsettled`, asks the same question and removes nothing (`un3b`), and it is the reading
`audit-status.py`'s kept-tree remedy takes, since status is read-only and holds no phase lock
(`kt11`). The stop over
an unsettled tree names where the work is and `drive-phase.py restore <taskId>`, which runs
`restore_copy`: the tree checked out at the base the copy was taken at, every held path and the
git index written back, and the copy dropped once the tree answers as it did before the move
(`un6`) - refused, with nothing written, over a path the copy does not account for (`un7`), over
a held path whose bytes are none a killed move or undo can leave - not the copy's, the base's or
the move's target's - so an edit made after the kill is never written over (`un9`, while a held
path already holding the copy's bytes is restored over, `un10`). A copy holding nothing to put
back is settled by `restore` itself, the way the next move settles it, because every dispatch and
integration stops over a standing copy before any move runs: one with no `index.json` is dropped
(`un14`), and so is the copy of a move the marker already recorded once the tree holds what that
move left (`un15`), while the same copy over newer work is kept with each diverging path named
(`un16`). A drop is answered as its own outcome (`dropped`, `un17`), apart from the `restored`
None a tree with no copy beside it answers, so `restore` exits 0 saying the copy was dropped and
`next` goes on, and keeps exit 2 for a state or tree with no copy to act on (`uv3`, `uv4` in
`tests/test_drive_phase.py`). Whether a moved path still holds a commit's bytes is asked by comparing the file's raw
bytes with what checkout itself writes there (`git cat-file --filters`, under the tree's own
attributes and config), so a file differing only in its line endings is not read as the commit's
and reset (`un5`), while a file a checkout wrote with CRLF under `core.autocrlf=true` is (`un11`) -
so a move killed part way through such a checkout is put back by `restore` (`un12`) and finished
by the next move (`un13`) instead of holding the tree for good.

**A refusal spells each path one way.** git prints a directory with forward slashes on windows,
so a native join onto `admin_dir`'s raw answer named the copy as
`C:/r/.git/worktrees/t\audit-advance`, and a reader matching the native spelling never found
it. `admin_dir` returns its answer through `native_spelling` - the platform's alternative
separator rewritten as its own, nothing collapsed or resolved, and a path left as written on
posix, where a backslash is a character a name may hold - and `kept_where`, `refuse_unsettled`,
`tree_unsettled`, `restore_copy` and the drive's `unsettled_said` and `kept_tree_stop` spell
the tree they name the same way, and so do `manage-worktrees.py`'s `remove` and `task-remove` in
every refusal naming a tree git listed (`ns1` in `tests/test_manage_worktrees.py`). The drive
records no task tree: it dispatches in the tree the tree verb answered (`add_tree`), reads every
tree after that off git's list (`member_tree`, through `_worktrees.marked_trees`, which spells
it natively), and spells a tree natively in a stop's words (`shown_tree`) - `ns1` in
`tests/test_drive_phase.py` holds both halves, and
`ns2` replays the cases over a wave member's tree under the windows rules. `admin_dir` and `kept_where` take the path module as `flavour`, so `sp1` feeds
the windows rules a forward-slash admin directory joined with a backslash on any platform and
holds every path in the words to one spelling, with the posix twin leaving a backslash alone.
What catches a new refusal that names a git-spelled path without passing it through
`native_spelling` is a windows leg only: nothing on posix reads which paths a refusal routes.

### `plugins/audit/scripts/git/close-phase.py`
Sign-off steps 5c–5e as one command. It merges the phase branch into its resolved parent, writes
`phase.mergedAt`, and performs whatever cleanup `meta.merge` asks for — each step planned in full
before the first write, and each result read back by asking a *different* question than the write
answered. The merge is an input of the phase's derived status, so the stamp stores that status in
the same write (`done`, for a signed-off phase with every task terminal) and `mirror_stub`
re-mirrors the index stub from the shard. **The stamp is then committed where it was written**
(`commit_landing`): in the parent's checkout through `commit-task-work.py --state` - the phase's
file and, in a sharded plan, the index beside it, in one commit - run as a subprocess with the subject
`landed on <parent>`; or, with the parent checked out nowhere and the stamp in the tree holding
the phase branch, on that branch, with the parent fast-forwarded to it once more and the
ancestry read back. A stamp in a tree holding any other branch is left there and said
(`landingCommitSkipped`, not a failure), and so is one in a tree holding other pending changes to
the files the audit-state commit stages whole - a plan file differing from HEAD beyond this phase's
stamp fields, a journal row about anything else, any change in the filed returns' folder
(`pending_beyond_stamp`), so another session's work never rides into the landing's commit. A
change elsewhere under the evidence directory refuses nothing, since the state commit does not
stage it; an ignored record is asked of the journal and that folder alone
(`ignored_stamp_refusal`). A commit verb that refuses makes the
run exit 1. **A landing is judged by where it leaves the repository, not by the steps it ran.**
Once it has finished, the checkout that ran it is asked whether it stands on the parent
(`settle_checkout`) and the plan's phases are asked whether any earlier landing's stamp sits
uncommitted (`earlier_stamps`): the switch decided before the merge is refused for a checkout
holding uncommitted work, and a stamp commit is refused for a file somebody else changed, and
either used to leave HEAD on the merged branch or a landing record in no commit under a line that
said the phase landed. The checkout is switched when that moves no file - HEAD at the parent's
commit, as it is after the fast-forward - and otherwise only when it holds no uncommitted work;
an earlier landing's stamp is committed by its own state commit, behind the same
`pending_beyond_stamp` guard as this phase's (`_commit_earlier`), so a stamp that shares a file
with a change no landing wrote is held back with it - and **this phase's own stamp held back the
same way is just as unsettled** (`landingHeldBack`, read by `unsettled_sentences`): it is the
landing that wrote the record that stops, not the next phase's. A stamp left for another tree to
commit is that tree's own work and is said, not refused. A held-back earlier stamp shares the
index with this phase's mirrored stub in a sharded plan, so it stays held with it. An earlier
phase's journal rows ride under its own stamp commit, whoever wrote them
(`_foreign_rows`' `also`). What cannot be repaired is printed as
`landing NOT settled: <why>` and exits 1, so the drive's stop carries it and no `landed` is
printed over it; re-running the command repairs what the cause allows, which includes a re-run of a
contained branch from a checkout standing on it with the parent moved on and uncommitted work
(exit 1: the switch would carry that work onto a commit it never saw). `ho1`-`ho8` hold it, `ho3`,
`ho7` and `ho8` being the cases that must not over-fire. **The trail a landing's hook leaves
behind does not refuse the next landing.** The session's hook in the checkout holding the parent
appends the sign-off rows a landing caused after `close-phase.py` has exited, so no commit of that
landing can carry them, and the next landing found the checkout dirty and refused. A merge
refused only for that checkout's dirt is planned again when every change there is audit state
(`trail_leftovers`): a journal file holding only rows appended to what HEAD holds, the plan file,
or a `.json` in the shard directory, none of them deleted and none written by the merge of the
branch as well. Those paths are committed as a record commit of their own (`commit_leftovers`,
through `_scoped_commit.stage_and_commit`, the subject `record left uncommitted on <parent>,
committed as <phase> lands`) once containment is verified and before the stamp - after the merge,
so a fast-forward stays one, and before the stamp, whose own commit refuses a row about another
phase. Any other change keeps the refusal, commits nothing, and is named under it
(`recordForeign`); a preview says what it would commit (`recordPlanned`); a record commit that
refuses exits 1 (`recordWhy`). `tr1` lands two phases in a row into one main worktree, and
`tr2-*` are the cases that must not over-fire. Under `review.perTask: phase` the merge is refused while a task recording a commit
lacks its answers, asked of the handed plan, of the worktree's copy on disk (`worktree_phase`) AND
of the branch tip's copy (`landed_answers_refusal`): from the parent's checkout the handed copy is
the plan as it stood at the fork, where no task records a commit yet, so it alone asks nothing.
Wherever a task's key reads `phase`, a tip whose copy records no sign-off verdict is refused - a
task's close reaches the branch only with the sign-off commit - and so is a tip whose copy cannot be
read when the plan is versioned (`plan_versioned`: inside the git root, not ignored, committed at
the parent or at `baseRef`); a plan git never commits is asked through its copy on disk, which must
then record the verdict. `ra10`-`ra15` hold it, and over a recorded verdict the refusal's remedy
names restoring the record or reporting it, never filing and signing off again, which both refuse
there (`ra16`, `ra17`). **Under every key**, the same verdict is asked
for when a filed phase return the landing can reach (`every_filed_return`: the evidence of every
worktree git lists, prunable ones skipped, the branch tip and the target branch's committed tree)
- or a phase review recorded in any of those checkouts' plan copies, read even where the
checkout's evidence directory is one another checkout already listed (`_place_checkout`: every
checkout's plan, not every evidence directory - `vr23r`, `vr23rb`), a copy that will not parse
listed with its problem (`vr23c`), and a record winning over a file under its name at the tip and
the target as on disk (`_filed_returns.records_over`). A plan OUTSIDE the repository is one file
every checkout reads, so the reviews it records are every checkout's (`_plan_records`): listed as a
place of their own, settled by any known checkout's settlement, never grouped under the evidence
directory of the checkout the landing runs from, and the refusal's remedy for one is a settlement,
never moving a file (`vr16r`, `vr16rb`, `vr16rc`) -
holds an answer only a human settles (`_filed_returns.needs_human`), or will not parse
(`unsettled_sentence`): only the sign-off verb writes the verdict, and it refuses while such an
answer is unsettled. `hl1`-`hl5` hold it. **A verdict covers what its sign-off read, wherever that
sits** (`read_set_refusal`): `audit-task.py signoff`, single or group, records in
`review.readReturns` the signature (`_filed_returns.return_signature`) of every filed phase return
it read - its checkout's evidence and the branch tip's committed returns, the tip's through the
same human stop - and the landing refuses a return needing a human whose signature is not in that
set unless a known checkout's driver settlement settles that answer. **A settlement binds the
answer it settled, not the return's name**: the driver's accept records each answer's key with the
signature of the return it sits in (`_filed_returns.settlement_after`, under
`answersAccepted.signatures` on the phase's sign-off record, `drive.signOff`), and on this path a settlement counts only for a return carrying that
signature (`needs_human`'s `bound`) - another answer filed later under the name is not settled by
it, one under a name the verdict read (`read_names`) is refused whatever any record says, and a key
recorded with no signature settles nothing, the refusal naming it (`settled_by_name_only`; `rs8`-`rs10`,
`hs1`-`hs2b`). The sign-off verb and the landing read one set of records, the plan copy in every
worktree git lists and does not report prunable (`_filed_returns.settlement_checkouts`,
`phase_settlement`, `settlements`), so a sign-off from the parent checkout honours a settlement made
where the branch is checked out - a plan outside the project, one file every checkout reads
(`hs3`, `hs3b`), and a plan inside it, settled on the worktree's copy alone (`hs3i`, `hs3ib`). The landing's stamp spends the sign-off record in
the write that stamps the merge, counted as the stamp's own change (`_bare`; `vr10s`).
Where a return sits no longer decides:
one filed after the verdict is refused in a sibling worktree, in the signing checkout after a
switch away and back, or brought to the tip by a merge of the target, and a copy of a read return
lands anywhere - the `rs` cases in `test_close_phase.py`, and `rr1`-`rr3b`, `gsp2` in
`test_audit_task.py` for the write. A verdict recording no read set, written by an earlier plugin,
keeps the reading by place (`_reach_refusal` routes it to `unseen_returns`, `verdict_reach_refusal`):
it settles only what its own checkout's sign-off read - a tip's verdict the returns the tip commits
and those of the checkout holding the branch, a return found only in the parent's evidence refused
whenever it was filed; an `evidence.dir` several checkouts share settled only by the signing
checkout's driver settlement; a plan stored outside the project (`VERDICT_AT_EITHER`) settling each
place through the record of the checkout holding it, and a return a ref commits through every
known checkout's. `landed_answers_refusal`'s docstring lists the placements that reading meets,
each with the `vr`, `hl` or `rs` case holding it by name, or the reason it cannot occur, or names it
unpinned; a verdict on the worktree's copy that the tip lacks is refused with the remedy of
committing it, since sign-off refuses again (`vr8`). A return any hand put where the sign-off read
it before the verdict is in the read set, the filing verb's or not. A
digest-moved refusal whose declared files hold uncommitted changes in the worktree holding the
branch names them (`uncommitted_declared`) and says to commit or revert them before recording,
since a run recorded over them is refused again (`cr19b`, `cr19c`). The runs that verdict is
read from are the branch's ledger (`branch_texts`) and the records its plan holds, read the same
two ways (`branch_records`: the index and the shards it names as committed at the tip, through
`tip_bodies`, and the worktree holding the branch), so a branch whose run lives only in a shard
refuses or binds as its ledger row would (`cr22`, `cr23`). A re-run
over a landed phase - its branch gone or not - commits a stamp an earlier landing left as an
edit, and commits nothing when there is none. `lt` in `tests/test_close_phase.py`
and `g17`/`g17b` in `tools/check-git-pipeline.py` hold it against real git. `g25` there
holds that the journal rows committed along that path - state commits, a task tree's
refresh, move (`advance_task_tree`), integration and removal, the landing - are all still
committed at its end (`COMPATIBILITY.md` section 4). Each of the three plan writes here — the stamp, the
`mergedHead` backfill (`record_merged_head`) and the mirror — reads the plan and writes it while
holding the index lock every other plan writer takes (`under_index_lock`, through
`_panel_write.acquire_index_lock`). On the single-file layout, two closes or a close and a panel
save used to each write the copy they had read, and one write was lost while both answered ok.
A stamp or a backfill whose lock is not taken writes nothing; it says why and names the re-run of
close-phase that writes it. A stamp not written exits 1 with the cleanup held back. A backfill
not written prints `mergedHead NOT recorded` with that sentence. Every write is
revalidated, and a finding the write introduced restores the prior bytes through
`_panel_write.restore`'s temp file and replace (`_revalidated_write`), so the rollback is as
atomic as the write it undoes. Any failure of the mirror, the lock's own included, is a sentence
naming `audit-task.py settle`, never a failed merge. `test_close_phase.py` covers this with a
held lock and an inode check, plus two races between real processes: two closes released
together, and a close against a panel save with each in turn caught mid-write.

**It never runs `git switch`.** Not as a preference: `git switch <parent>` from inside the worktree
a phase ran in fails with `fatal: '<parent>' is already used by worktree at '<the main tree>'`, so
the sign-off the orchestrator documented was unavailable on exactly the runs `/audit:worktree`
recommends. Instead the merge happens **in the worktree that already holds the parent**, or — when
nothing holds it — as a no-checkout fast-forward. One path works from inside a worktree, from the
main tree and from a bare checkout.

**`meta.merge.auto: false` exits 0, not 1.** It is the human-in-the-loop switch: review, gates and
the sign-off commit all happen, then the run stops before the merge and prints the command it would
have run. A phase that is signed off and lands through a pull request is a real state, and the
plugin previously had no way to say it. Nothing is stamped on that path — a plan that records a
merge that did not happen is worse than one that records nothing.

**Two exit codes exist so callers can tell three failures apart.** `3` is *not a fast-forward* —
the parent moved while the phase ran, which is the normal case on a team repo and has a human
question attached. `4` is *could not be asked* — git absent, or refusing to describe the worktrees.
Folded into `1` they would be indistinguishable from "the tree was dirty", and a caller would retry
the wrong one.
A `--no-ff` merge that **conflicts** is `1`, not `3`, because `3`'s answer is `--no-ff` and that
would meet the same conflict again: `close()` reads the merge state of the parent's checkout before
and after the step, and only a merge this run started is aborted (`_conflict_refusal`), checked back
to the commit the parent held, and refused with the conflicting paths.

**The verification is a second computation, not a re-reading of the first.** After the merge the
ancestry is re-asked with `merge-base --is-ancestor`; comparing the merge command's own output
against itself would be a check that cannot go red. Cleanup runs only after that answer is
`contained`, and stops at the first refusal — the steps are ordered because git enforces the order.

### `plugins/audit/scripts/git/_merge_bytes.py`
`merge_bytes(current, base, other)` — the three-way merge of one path's bytes: `(bytes, None)` for a
clean result, `(None, why)` for a refusal that says what it refused. Equal sides and a side equal to
the base need no text merge, a side that is not bytes (a deletion, an absent base entry, a link)
against an edit is a conflict, and the rest is `git merge-file -p` over three scratch files, whose
refusal of binary content is a conflict too. It exists once because two entry points read it:
`integrate-task.py` merges a path two tasks of a wave changed, and `drive-phase.py`'s
`integration_explains` takes the same merge again to tell whether the phase tree holds exactly what
that integration wrote - two entry points may not import each other, and a copy of the merge that read
one case differently would call a tree the verb wrote "bytes nobody wrote". Git that cannot be started
raises `OSError` or `subprocess.SubprocessError` rather than reading as a conflict: the verb answers it
with exit 4 and the drive refuses to re-file. The one write is the scratch directory, removed after the
merge (`_deps.OTHER_WRITERS`). Its cases are `tests/test__merge_bytes.py`.

### `plugins/audit/scripts/git/integrate-task.py`
`integrate-task.py <manifest> <taskId> [--undeclared widen|discard|block] [--json]` — carries one
wave task tree's work into the phase tree, because that tree is removed afterwards and whatever
is not carried is lost. It writes bytes into the phase tree's **working tree** and a state file in
its git directory, and never touches the index (`commit-task-work` stages the declared files and
refuses a pre-staged one); every git call runs with `GIT_OPTIONAL_LOCKS=0`.

What the task changed is read from the **task tree's own index** against the base the marker
records, never from its declaration. The questions, in the order of what a wrong answer costs: a
phase tree dirty beyond record paths and earlier integrations is refused (`dirty`); a path another
task changed since the base is refused when it is a lockfile (`non-mergeable`, judged on the real
file path, so a lockfile inside a declared directory is caught) and otherwise merged per path with
`git merge-file`, a conflict being refused (`conflict`) with every task named; only then are
undeclared paths a **decision** (exit 3: widen, discard or block). Declared is the one reading
(`undeclared_paths` asks `_config.declared_git_rels` over this task alone, about the changed
paths themselves): its `files` entries and each changed path its own honoured `outputs` cover,
which the member's filing already counted, so its own output is never asked after the review
(`iw1`, `iw2` in `tests/test_integrate_task.py`) — except a **follower**. Each
script `_evidence_io.FOLLOWER_OWNERS` names that the task tree holds is asked as
`<script> --follower-for <path>...` and answers with a `FOLLOWER-OWED` line for each path it
owns (`_evidence_io.claimed_followers`, the one reading the drive's `stray_step` shares). `reproduced` copies the task tree's work into a scratch directory, puts every
claimed path back at its base bytes, runs the owner's recipe there (`_evidence_io.run_recipe`)
and accepts a path only when the result matches the task tree's bytes exactly. An accepted path
is integrated with no decision and reported in `followers`, which the state file keeps, and
`drive-phase.py` widens the task's files with it on the owner's basis and re-gates. A recipe
needing a browser, or a follower with no recipe, is never run here; a path no owner claims, or
whose bytes the recipe does not reproduce, stays the decision, whose `unreproduced` names why.
When the undeclared paths left are all browser followers, the drive prints the orchestrator the
recipe to run in the task tree and widens what that run wrote. A clean overlap is integrated
with `regate: true`. Every refusal is reached before the first write.

A second run says "already integrated", from the state file or, if that is lost, from the bytes
(then `regate` is `null`: unknown). Exit codes: 0 integrated, 1 refused, 2 usage, 3 decision owed,
4 git could not be asked. Id order among green tasks is the caller's — the driver runs this once
per task. Its cases are `tests/test_integrate_task.py`.

### `plugins/audit/scripts/git/manage-worktrees.py`
`list`, `add`, `remove`, `sweep`, `task-add`, `task-remove`, `phase-setup` — the account of what `/audit:worktree` created, which the prose
composed as a path (`../<repo>-<phaseId>`) and then recorded nowhere. Git's own list is the
registry; the phase is joined onto it through `phase.branch`.

**The sweep refuses on two axes, and the second one is why.** A branch contained in its parent
means the *commits* are safe; it says nothing about the working tree. This project's own history
carries the worked example — a batch of worktrees whose branches were all merged and whose trees
still held unstaged edits, which is why retiring them cost six hundred lines of hand-written
evidence. So a worktree goes only when its branch is contained **and** its tree is clean, and
everything else is kept with the reason printed beside it.

**Read-only by default, and the verb is mandatory** — the grammar `/audit:logs prune` already uses.
`--apply` needs at least one of `--remove-worktrees` / `--delete-branches` / `--prune`; `--apply`
alone is a usage error, because "sweep everything" is not something this command infers. That
default is not timidity: `git worktree remove` destroys *ignored* files without complaint — a
`.env` or a `node_modules` that `git status` never mentioned — so the irreversible half needs an
explicit ask.

**Provenance decides what may be reaped, and it is not derivable from git.** `add` writes a marker
into the worktree's own admin directory — what `git rev-parse --git-dir` prints from inside it —
and the sweep touches only worktrees carrying it. The placement earns three properties: git
tolerates unknown files there, no manifest write is needed, and **the marker dies with its
subject**, so it can never outlive the worktree and authorise removing whatever next occupies the
path.

**`--include-strangers` was here and was removed, and the reason is worth keeping.** It widened the
sweep past the branches the plan names, judging the adopted worktrees against
`meta.developmentBranch` — a guess at a parent they never declared. It was added because the strict
sweep found nothing on this project's own repository: *every* linked worktree there was a stranger,
because parallel agent sessions and hand `git worktree add` calls do not go through the plan. That
was a real observation and the wrong conclusion. A worktree somebody opened by hand is
indistinguishable from ours by branch name and merge state, so a flag adopting on those two signals
deletes other people's working copies on the strength of a guess. `remove --path <dir>` is the
replacement: one directory, named by a human.

**And settlement is a separate question from containment.** A branch contained in its parent says
the commits are safe. `phase_settled` asks whether the plugin is *finished*: sign-off passed, no
task still open, `mergedAt` recorded — three marks, and the first missing one is the reason
reported. A phase can be merged early and still be running.

**`task-add` and `task-remove` are the same account for a task.** `task-add <taskId> --base <sha>` cuts a
detached tree at a resolved commit, outside the project, and writes a marker naming the task, its
phase, the base and the phase tree. A task that already has a marked tree gets that tree back at its
recorded base, with its setup run again unless the marker records it completed, so a drive that
crashed mid-setup resumes instead of stopping; there is never a second tree, because `task-remove`
finds its tree by that marker and a duplicate would be unreachable. The sweep keeps a
task tree and names the task.

**A phase checkout gets the environment a task tree gets, and a gate there waits for it.** `add`
copies the `.worktreeinclude` files and runs `executor.worktreeSetup` in the checkout it makes, as
`task-add`'s `provision` does in a task tree. A checkout made by hand never went through `add`, so
the setup's outcome is not taken on trust from how the checkout was made: `ensure_tree_setup`
writes the command and its outcome to `SETUP_RECORD` in the checkout's git directory (what
`git rev-parse --absolute-git-dir` prints there), and `phase-setup` runs the setup whenever that
record is absent, names another command, or records a failure. The drive asks `phase-setup`
before every gate it runs in the phase checkout — the re-gate after an integration
(`chosen_task_gate` with no tree) and the phase gate at sign-off (`chosen_phase_gate`) — through
`phase_setup_stop`, which starts no verb when no setup is declared. A setup that fails or times out
is exit 6, could-not-run, as in a task tree: the drive stops before the gate, so no red is charged
to the task or to the base. Without this, the re-gate on the phase checkout ran `npx vitest` with
no `node_modules` and read the missing install as the task's red.

**Exit 5 means there was nothing to examine.** A sweep that looked at nothing and a sweep that
looked at everything and found it healthy are otherwise the same exit code and very nearly the same
sentence, and only one of them describes a repository somebody should feel good about.

### `plugins/audit/scripts/manifest/_commit_trail.py` + `repair-commits.py`
Is every recorded `task.commit` still reachable, and what to write when one is not. The manifest
names a SHA per finished task and derives `bug.fixedIn` from it; that is the audit trail, and it
is a trail only while git still reaches every commit it names. `clear()` nulls a lost task commit
and, with it, a bug's `fixedIn` holding that same commit — the copy `/audit:task done` stores,
which nothing else would ever move — and `changes_of()` is the journal's spelling of both.

**Existence is not reachability, and the gap between them was a real hole.** `/audit:doctor`
asked `git rev-parse --verify` alone — which answers *is this object in the store* — so a
`git reset --hard` that orphaned three task commits left all three reporting green until a
`gc` ran, at which point they turned from recoverable into gone with no event in between for
anyone to notice. `dangling()` therefore returns **three** classes: `missing` (git has no such
object — fabricated, or collected), `unreachable` (the object is there and no ref reaches it —
a rewrite, still recoverable), and `unchecked` (git could not be asked, which is an unasked
question and not a clean trail). The reachability test costs one call per commit, so an ancestor
check against HEAD runs first and settles the overwhelming majority.

`repair-commits.py` is the door, and what it refuses to do is the point. It does **not**
re-anchor: no search for a commit with the same message or the same tree, because the commit the
task was verified against is gone and a plausible substitute makes the trail read as intact when
it is not. It nulls the unreachable SHA and writes a journal row carrying what was there, so the
manifest says *this commit is no longer reachable* — which is true. Report mode is the default
and writes nothing; `--apply` takes the index lock, reads the plan again inside it and clears only
the commits that read still names, revalidates before saving, and refuses rather than leave a
half-repaired manifest. Where a commit is merely unreachable, the report says so and
points at **restoring a branch onto it** first — clearing is the fallback, not the first move.

**The verdict a task commit carries is read here too**, because it is a question about a recorded
commit that git alone answers. `verdict_trailers()` writes the lines `commit-task-work.py` puts in
a task commit's trailer block - `Audit-Task`, `Audit-Gate: <status> <gate digest>`, `Audit-Run`,
and `Audit-Override` over a refused verdict - and refuses a value it would not read back, a line
break above all, since git unfolds a folded trailer into one line. `verdicts_at()`,
`task_verdicts()` and `plan_verdicts()` read them back through git's own trailer parser
(`%(trailers:only,unfold)`, which is `git interpret-trailers --parse`), never a line scan and never
the evidence directory or the journal. A commit with no `Audit-Task` is not a trailer commit and
reads as before; `Audit-Task` with no `Audit-Gate` is no verdict recorded; a repeated key with two
values, an empty one and a malformed `Audit-Gate` read as nothing recorded with the defect named;
an unknown status word is returned as itself. The writer and the reader share one module so
neither can learn a spelling the other does not. `COMPATIBILITY.md` section 3 is the promise.

### `plugins/audit/scripts/manifest/repair-tests-add.py`
The migration behind the `tests.add` shape rule. The schema asks for
`"<path>: <what it asserts>"` because that leading path is what `/audit:task add` and `scope`
carry into a task's `files` and the `fileIndex`, and `_invariants.commit_scope` grades a commit
against that list; an entry written as a sentence therefore leaves the case file outside the
scope the work is graded against. The validator says so on every unfinished `tdd` task and refuses
it — and **a refusal with no way through would strand every plan written before the rule**, which
is what this is: the migration this rule's own message points at.

**The only path it writes is one the entry already spells.** An entry that mentions
`tests/cart.spec.ts` in its prose is rewritten to open with it; an entry mentioning no path, or
more than one, is reported with the task that holds it and the command that repairs it by hand.
Nothing is derived from the task's `files`, from a naming convention or from the phase — a
sentence is visibly not a path, a wrong path is not, and the wrong one is worse to leave in the
field that grants commit scope. The bound on a **mention** is deliberately stricter than the
bound on a **declaration**: a token inside a sentence must carry a separator as well as a
filename, because ordinary prose is full of tokens that pass a filename test on their own.

**The rewrite only ever prepends**, so the entry comes back as the tail of its own replacement
and nothing its author wrote is lost — which is also why it is safe on a task already under way:
what `/audit:task scope`'s append-only rule protects is a grading that reads `files` backwards,
and a prefix can only add to the paths an entry names. `files` and the `fileIndex` are **not**
touched; they are `audit-task.py`'s to derive, and a second writer of that index is how two
writers come to disagree about it. Report mode is the default and writes nothing; `--apply` takes
the index lock, reads the plan again inside it and applies the rows found to that read by text as
well as index, revalidates before saving, refuses rather than leave a half-repaired manifest, and
journals what moved. `tests_add_graded` in `_manifest_phases.py` is the filter both this and the
validator's warning read, so the migration cannot offer to repair an entry nothing complained
about.

### `plugins/audit/scripts/manifest/_areas.py`
The `meta.areas` registry and everything that resolves against it. A phase's `area` tag (free
text, since v0.16) is only a grouping label; this module is where a tag becomes a thing with
properties — a `root`, a `description`, a `reviewSkill`, `skills` — and it implements, once, the
two precedence rules every surface quotes identically: `phase.reviewSkill ?? areas[tag]
.reviewSkill ?? meta.reviewSkill` for the review skill, and
`meta.defaultSkills`-then-area skills-then-task skills (deduped, widest level first) for the
executor. Registration stays optional in both directions;
`review_skill_conflicts()` finds the case where a multi-tag phase's areas disagree, so a
tie-break decided by write order stays visible instead of silent.

### `plugins/audit/scripts/governance/_policy.py` (v0.30.0)
The policy block's shape, defaults, validation and resolution — required → deny → allow →
default, with area rules scoped to phases in progress. The required set (audit's own commands,
skills and agents, which no policy can deny) is read off the plugin's own directory rather than
listed. `validate-config.py` delegates to `validate_policy` here; `panel-server.py` and
`audit-doctor.py` call `resolve` here. `--selftest`.

### `plugins/audit/scripts/_output.py`
The one `safe_stdio()` guard against `UnicodeEncodeError` on a redirected Windows stream
(a piped/teed/captured stdout falls back to the legacy code page; an unprintable glyph then
raises instead of printing). Every `scripts/` entry point calls it as its first statement,
enforced rather than remembered — `entries_missing_guard()` reads the directory and names any
`__main__` block that skips it. `hooks/` deliberately does not import this module: its only
output is `json.dumps` (ASCII by construction) plus its own selftest.

**`usage_hint_violations()` holds the sister rule for argument parsing**: every
`ArgumentParser` built under `scripts/` is handed to `_claude_home.attach_usage_hint()` in
the scope that built it, before anything in that scope parses argv, so a usage error from an
older cached copy names this copy's version and any newer installed one. One call beside each
construction, never a copy of the hook. It reads calls, not text — a parser wrapped at
construction counts as hooked, and a `parents=` template counts as nothing to hook, because
it never parses argv itself — so a file that only names the constructor (`_refs.py` reading
other files' parsers, the hook's own docstring) is neither reported nor exempted.
`parser_sites()` is the full list it judges, hooked and bare alike. Sub-parsers built by
`add_subparsers()` are outside it: an unknown verb is the top parser's error, which the
hook already carries. Entry points that read `sys.argv` by hand build no parser and are
outside it too.

**`IntermixedParser` and `optional_positional_violations()` hold the rule for an optional
positional.** argparse before 3.12 matches an optional positional (`nargs="?"` or `"*"`) that follows
another positional against the words before the first option and then refuses the value that
comes after the option, so `drive-phase.py submit <id> --role executor <manifest>` - the spelling
the removed verb took - exited 2 on the 3.8-3.11 interpreters the plugin supports, while every suite
ran on a newer one. A flat parser reads its argv with `parse_intermixed_args`; a parser with verbs
cannot (the intermixed reading refuses sub-parsers), so its verbs are built with
`add_subparsers(parser_class=_output.IntermixedParser)`, the class that gives each sub-parser the
intermixed reading. The lint reads the AST per file: a file declaring an optional positional is
named, by the line declaring it, when it reads a parser with plain `parse_args` or
`parse_known_args`, or builds sub-parsers without a `parser_class`. It sees one file at a time
and takes `parser_class` at its word, and it refuses a lone optional positional too, which the
old matcher read right, because telling that one apart means following `parents=`. The cases
are `op1`-`op6` in `tests/test__output_lints.py`, the class's are `im1`-`im3` in
`tests/test__output.py`, and `ap1`-`ap3` in `tests/test_drive_phase.py` parse every printed
spelling both ways and the lines the drive prints.

**`ts_order_violations()` holds the timestamp-order rule**: no `sorted`, `max`, `min` or
`.sort` is keyed on (or taken over) a `ts` field's text, and no `<`/`<=`/`>`/`>=` has one as
an operand, outside a `TS_ORDER_SITES` row naming its reason. Text orders a stamp by its
spelling - an offset or a fractional second sorts apart from its moment - so evidence rows
are ordered through `_evidence_io.oldest_first`/`newest_row`/`stamp_moment` and journal rows
through `_journal_io.row_moment`. An order over `stamp_moment(r.get("ts"))` is an order over a
number and is quiet with no row; a stamp bound to a name before it is ordered is outside what
the lint reads, and its docstring says so.

**`text_write_newline_violations()` holds the newline rule**: a text-mode `open` for writing
names its `newline`, so a committed file is the same bytes on every platform. Its default walk
(`NEWLINE_DIRS`) is the plugin's `scripts/` and `hooks/` plus the repository's own
`.claude/hooks/` whenever that directory exists; an installed copy of the plugin has no such
sibling and walks the first two alone. **`text_encoding_violations()` holds the encoding rule
over the same walk** (`ENCODING_DIRS` is `NEWLINE_DIRS`): a text-mode `open`, a Path text read
or write, a subprocess run with `text=`, `universal_newlines=` or `errors=`, and a `.decode()`
each name their encoding, because the locale's is cp1252 on Windows and ASCII under
`LC_ALL=C`, and neither spells what this plugin writes.

**`changelog_reader_violations()` holds the release rule for suites**: no file under `tests/`
joins the repository root (`REPO_ROOT`, with or without a module prefix, or a name bound to
it) with `changelog.d`, and none names a fragment file the real tree holds. A release folds
every fragment into `CHANGELOG.md` and deletes the files, so a suite asserting a fragment of
this repository goes red on the release commit, which is the one commit that cannot be
patched afterwards; a suite asserts the released `CHANGELOG.md` line instead. A path built
inside a scratch project is fixture data and is quiet, and its docstring lists what it cannot
see (a root handed in as a parameter, a directory name assembled from pieces).

It is also **the anchor**, and that is why it is the one file that never moves.
`SCRIPTS_DIR`, `PLUGIN_ROOT`, `HOOKS_DIR`, `TESTS_DIR` and `REPO_ROOT` are the single
written-down statement of where the tree's directories are; seventeen sites used to derive
a parent from their own `__file__` and none does now. `script_files()` is `py_files()` over
`scripts/`, walked once per process and memoised (only for the default root, so a fixture
directory can neither poison nor read the cache). `install_path()` puts `scripts/` **and
every subdirectory of it holding a `.py`** on `sys.path`, front, root first, and **returns
the list it installed** — never None, never empty — so a caller can assert what happened
instead of trusting that an import worked. `scripts/ui/` drops out on its own because it
holds no `.py`, which turns an editorial rule into a mechanical one.

**`PATH_PREAMBLE` is the block every other `.py` under `scripts/` carries**, byte
for byte, after the stdlib imports and above the first sibling import. It walks UP until it
finds the directory containing `_output.py`, so it encodes no depth and terminates at the
filesystem root with a named `ImportError` rather than looping; then it imports `_output`
and calls `install_path()`. `path_preamble_violations()` COUNTS rather than testing
membership (a doubled preamble is as wrong as a missing one), and it counts the block's
**lines** as well as the block — each line of it must occur once. Lines rather than the
block alone catches a file that pastes the preamble once and then repeats only its
`import _output` / `install_path()` tail: it carries the TEXT once and bootstraps TWICE, so a
count of the whole block read the files under `panel/` doing exactly that as compliant
while the house rule said this function counted the preamble "once, never twice". It also
AST-checks that `install_path()` runs above the first sibling import — a preamble below
the imports it exists to enable is decoration. `_output.py` is exempt by name, for two
reasons: it *is* the marker, and it holds `PATH_PREAMBLE` as a string, so a text count over its own source
would read as compliant.

**`ui_surface_sources()` answers which files a surface is assembled from**, and it lives at
the anchor for the same reason the kept-files walk does: two readers at two layers, and a copy in
either would be the second implementation of "which files" this design exists to remove. Membership
is **derived from the filing convention** by `ui_surfaces_of()` — `panel/`, `panel-css/`, `report/`
and `report-css/` name their surface, `panel.html` names it in its stem, `shared/` ships in every
one — so a part added under an existing directory is covered the day it lands, and a directory the
convention cannot place is **reported** rather than dropped, because a part no page assembles is a
part whose change no picture could ever be red about. Three shapes return an error with the
sources left empty rather than a value over what remains: a tree that cannot be walked, a tree with
no part in it, and a surface holding nothing but `shared/` — all three are how a renamed directory
presents, and an answer over the remainder would be stable, comparable and about a tree that is not
there.

**`_surface_digest.py` answers which UI a picture is OF**, and it digests the page rather than the
files. The digest used to be a hash over the raw bytes of every source plus all of `_ui_theme.py`,
so a docstring edit there owed a recapture of every committed picture. It is now taken over what
the page receives: the report as `_report_ui.CSS`, a NUL, then `_report_ui.SCRIPT`, the panel as
`_panel_page.UI_HTML`. A source moves a digest exactly as far as it changes that text — a token
value does, a comment does not. The plugin's version, which the panel bakes into its page, is
replaced by a fixed token first (the sidecar's own `version` field and its rule already cover a
bump), and the suite holds the text identical across interpreter runs with different hash seeds, so
an unsorted set cannot leak into it. The module sits above both pages in `_deps.LAYERS` and so
cannot be imported by the rule that compares it: `_refs.screenshot_capture_drift()` asks it as a
command (`--json`) or is handed an answer, and `tools/capture-screenshots.mjs` asks the same
command over a pipe and records the answer beside each image rather than computing its own. The
renderer is still the stated limit: a plan-dependent part of the report is filled in at render
time and is not what the pictures are of. Cases: `tests/test__surface_digest.py`.

**`prose_number_claims()` is where this repo's most frequent defect goes to die.** A number
written into prose rots, because nothing compares it to the thing it describes — this recurred
more than once under the same shape, and every earlier response was to correct the figure, which
buys one green day. Three families of present-tense claim are recognised, and none was adopted before its
sites were counted and checked — an extension that fires on forty correct lines is worse than
no extension. What each measured on the day it landed: **cardinality** (`its N cases`) found
51 sites, 9 already wrong; **persistence** (`` `NAME` stayed at N ``) found 2, both already
wrong; **completeness** (`all N of them`, `all N … have`) found 4, 3 already
wrong. Re-derive any of them by breaking the check, never by reading this. All three take the same
remedy — **delete the number** — and the evidence for choosing that over "make it carry its
basis" is `CONTRIBUTING.md`, whose files-over-500 figure *does* name a command that prints it
and rotted in both halves anyway. A basis makes a claim checkable; only deleting the number
makes it un-rottable. Every property below is designed in and pinned by its own case: no
regex (this module carries `ast`, `os` and `sys` only, and hooks import it on every tool
call); history stays writable, so `stood at N` and `was still N` are legal and `stayed at N`
is not; a number carrying its own re-derivation is allowed, and the basis is read across a
line wrap because every document here is hard-wrapped; and the repair must itself read clean,
or the lint forbids its own remedy. The check also covers the number written as
a **word**, and `_numeral_span()` reads both spellings for every shape so there is no second
grammar to drift. Its table stops below `ten` on a measurement, not on taste — under `ten` a
written-out number in this tree is a determiner, a pronoun or an anaphor pointing at an
enumeration in the same breath, and the shapes cannot tell that from a count. What it cannot
see is written down with its direction — a count spelled as one of the small words that table
leaves out, claims split across a wrap, completeness with no auxiliary, persistence naming no
code in backticks, and a numeral written with an interior separator, which is a ratio or a
measurement and not a count of things — and every one of those is an **under**-count, which is
the quiet direction, so a clean result means "none of the known shapes", not "no claims".

**WHERE it looks is derived, and that was the other half of the same defect.** The
scanned set was a hand-written pair — `.py` under `hooks/` and `scripts/`, plus three named
documents — so a claim in `tools/`, in `tests/`, in `scripts/ui/*/README.md` or in the plugin's
own product documents was written where nothing read it, and that is where the claims had gone:
a part count per assembled surface, a suite size per boundary docstring, a file count in the
prover. It is now every `.py` and every `.md` git LISTS — the tracked files plus the untracked
ones `.gitignore` does not name — so a file a task has just created is read before the commit
that lands it, and a file added to the repo is scanned by default. Where git cannot answer
- these suites are also verified over a `git archive HEAD` export with no `.git` in it, and a
directory inside someone else's work tree is no work tree of its own - the set is walked off
`.gitignore` instead, and `prose_scan_set()` returns a `basis` that says which one a verdict
came from. Excluding one is a row in
`_output.PROSE_SCAN_EXEMPT` carrying a reason a reader can disagree with — released history,
a dated design record, a generated document, and the two suites that hold this scanner's own
fixtures. A case checks each row's premise rather than its presence: the path exists, or
`.gitignore` names it.

The consequence worth stating out loud: **the folders under `scripts/` are labels, not
namespaces.** Everything stays in one flat name-space, `import` and `_loader.load_script()`
both resolve by bare basename, and basename uniqueness — enforced by
`_deps.layer_violations()` — is the load-bearing invariant. `depth_sensitive_paths()` is
what keeps it that way: no `.py` under `scripts/` may read `__file__` outside the pinned
preamble, except as `os.path.basename(__file__)`, which yields a name and not a location.
The rule is deliberately stronger than "no parent of `__file__`" — sixteen of the
seventeen old sites were written as a two-step (`_HERE = dirname(abspath(__file__))`, then
`dirname(_HERE)` far below), which any nesting-only rule waves through.

`--covered` writes through `write_lf_lines()` rather than `print()`. A machine-readable
list is not platform-dependent data: `print()` emits CRLF on Windows, CI's
`--covered | tr '\n' ' '` then leaves a `\r` glued to every path, its membership test
matches nothing, every migrated file gets run anyway, and the first one fails for printing
its "cases moved" pointer instead of the contract — green on ubuntu, red on windows, for a
defect in neither.

### `plugins/audit/scripts/_excerpt.py`
How a failing tool's output is quoted in a sentence that names the failure. A refusal reason used
to cut the output at its head and a failing-step print kept only its tail, and each lost the line
that named the failure for the tools that matter: a hook opens with a progress preamble, a test
runner closes with a summary. `excerpt` keeps both ends, rescues the lines shaped like a failure
from the dropped middle, and says how many characters went; `reason_of` is the `(err or out)`
idiom over it. **It shares `_machine_paths`' layer** because `_journal_io` sizes the one `details`
value allowed to carry an excerpt (`reason`) from `MAX_CHARS`, and a row's `summary` is where a
long reason is clipped. `_output.bare_output_cut_violations()` fails a head-only slice of a name
bound from a subprocess's output; its `BARE_CUT_PENDING` rows are debts, reported once the file no
longer holds such a cut. `tools/verify.sh`'s `show_failure` applies the same rule to a screen.
Cases in `tests/test__excerpt.py`.

### `plugins/audit/scripts/_utc_stamp.py`
The one spelling of "this moment" - `%Y-%m-%dT%H:%M:%SZ` in UTC - that the plan, a shard, an
evidence row and a worktree record are stamped with. Writers across `scripts/` each carried their own
two-line helper for it, in two idioms, and each docstring explained why it could not borrow a
sibling's: they sat on different layers. `utc_stamp(epoch=None)` is the `time.gmtime()` idiom
(not `datetime.utcnow()`, deprecated from 3.12, and not `datetime.UTC`, which is 3.11+); it takes an
explicit epoch so a case pins the spelling to a known instant, and tests `is None`, so epoch zero is
a moment rather than "now". **It shares `_machine_paths`' layer** because it reaches nothing but
`_output`. The hooks cannot import it - a hook may not import `scripts/` - so their stamp is
`hooks/_config.py`'s `local_stamp`, local time with its offset, a different spelling under a name
that says so. Cases in `tests/test__utc_stamp.py`.

### `plugins/audit/scripts/_machine_paths.py`
What counts as machine identity in a string, and how the plugin's own text is scrubbed of it
before a committed file keeps it: the shapes (a home directory, a Windows user path, a session
slug, an escaped path, a scratch directory, an unexpanded `~/`), the checkout-root test,
`repo_relative_or_token`, `redacted_free_text`, and `scrubbed_values`, which runs that redaction
over every string of a nested structure and returns a new one. **It is its own layer because two
committed writers need it and cannot import each other:** `_manifest_io` scrubs at
`atomic_write_json`, the one JSON writer every plan, shard and index write reaches - the
unscrubbed `raw_atomic_write_json` is reached only from the sites `_output.RAW_JSON_WRITERS`
names, held by `raw_json_writer_violations()` - `_journal_io` scrubs a row before it is hashed and `_evidence_io` scrubs a
ledger row before it is chained, and the first two are layer-mates. `_journal_io` re-exports the
names its callers and `tools/check-committed-pii.py` have always used, as the same objects.
`may_hold_path` is the cheap pre-reject: a string with none of the characters a machine path
needs skips the regexes, and `test__machine_paths.py` runs the redaction with and without it over
one corpus so a pre-reject narrowed past a shape fails by name. Before any shape or token grammar
reads a value, the roots this machine is known by - the checkout root, its parent, the home
directory and the temp directory, each as given and resolved - are matched as literal prefixes
(`_rooted`), because every token grammar ends a path at a space: a root holding one is replaced
whole, a path under the checkout is spelled repo-relative, and under any other root a following
word that carries a separator is taken as the rest of the path. Cases in
`tests/test__machine_paths.py`.

**A shape's needles are part of its contract.** Each row of the shape table is `(name, pattern,
needles)`: the literals the pattern cannot match without, for every arm and every spelling it
accepts, folded for case exactly where the pattern is. `NEEDLE` is their one alternation, built
from the rows, and `tools/check-committed-pii.py` skips a line it does not match before running any
detector, then remembers each file's rows for the process on `(path, surface, sha256 of the
text)`. So a needle an arm can do without does not slow the scan; it blinds the detector on that
arm's spelling, and the run only gets quieter. Widening a pattern means widening its needles in the
same edit. Two cases hold it: `mp17` strips each row's needles from a line per arm and requires
the shape to stop firing, and the tool's own `q35` compares the prefiltered rows with an
unfiltered scan of the tree's committed domain - the case `tools/prove-gates.py`'s
`prefilter_drift` row turns red by dropping one needle.

### `plugins/audit/scripts/_fmt.py`
The one token/cost/count formatter, unifying three copies that had drifted (`audit-usage.py`,
`render-report.py`, and `audit-status.py`'s importlib re-use of `audit-usage`'s). `fmt_tokens`/
`_fmt_tokens` share the same magnitude table (`B`/`M`/`K`) with a `dp` precision knob for the
report's label-vs-tooltip need; `fmt_cost`/`_fmt_cost` share the "never render real spend as
$0.00" rounding rule; `fmt_int` is the thousands-grouped form for countables that should never
be compacted. Golden values from both call sites were frozen into the selftest before either
was touched.

### `plugins/audit/scripts/_cli_fmt.py`
The one place CLI color lives, consumed by `audit-usage.py`, `audit-status.py` and
`audit-doctor.py` (each grew a `--color auto|always|never` flag, default auto). Mode
resolution: `never` is plain; `always` paints even under `NO_COLOR` (the flag is the more
explicit signal — pinned in the selftest); `auto` paints only when stdout is a TTY and
`NO_COLOR` is absent or empty, so the model-facing pipe stays plain. Five roles
(`ok`/`warn`/`finding`/`header`/`dim`), pure-ASCII SGR escapes, and a disabled `Painter`
that returns its input unchanged — which is what keeps every consumer's plain mode
byte-identical to its pre-color output (`strip(paint(x)) == x` is pinned).

### `plugins/audit/scripts/_loader.py`
The one way `scripts/` loads a sibling script as a library, replacing roughly fourteen
hand-rolled `importlib` copies that had drifted into five different caching policies.
`load(path, cache=True)` keeps a single process-wide memo keyed by the realpath, so two
different spellings of the same file share a cache entry; `cache=False` gets a fresh module
object for a selftest that mutates its target. Failures are never swallowed here — a missing
file or an import-time exception propagates, and a caller that wants a soft-fail catches it
itself. `hooks/` keeps its own two loader copies rather than importing this module, since hooks
must not depend on `scripts/` being on the launcher's path.

It imports nothing but `_output`, and that keeps it in a layer of its own directly above the
anchor: `_usage_core`, which sits below the journal, loads `hooks/_config.py` through
`load_hooks_config()` to derive the shipped price table, so a sibling import added here would
put this module above one that depends on it, and the import-layer lint would refuse it.

Resolution is **by basename at any depth**. `script_index()` is one
`{basename: [abspath, ...]}` map built lazily from `_output.script_files()` — the same walk
`install_path()` derives its `sys.path` directories from, so what can be loaded and what can be
imported are one fact rather than two that can drift. `script_path()` reads it and **raises
rather than guessing**, in three ways, each naming what it promises: a name that matches nothing
is an `ImportError` carrying the basename *and how many files were searched* (`among 0` is a
tree that was never walked, `among 41` is a typo, and a caller has to be able to tell those
apart); a name claimed by two files is an `ImportError` naming *both* paths; and a value
carrying a path separator is a `ValueError` naming *the value*, because silently dropping a
directory the caller spelled is how a caller comes to believe the directory mattered. There is
deliberately **no fallback** to `join(SCRIPTS_DIR, basename)` on a miss — that retry turns a
typo into a plausible-looking `FileNotFoundError` about a path nothing ever put a file at.
`load_script(basename)` is `load(script_path(basename))` and nothing else.

The collision refusal restates a rule `_deps.layer_violations()` already enforces, and the
duplication is deliberate: that lint fails the **build**, in a checkout; this one fails a
**run**, inside a consumer's installed plugin, where the lint has never executed. It is the one
failure the design could otherwise produce silently — the wrong module loaded under the right
name. `script_path` is deliberately **not** in `_deps._LOADER_FUNCS`: it resolves, it does not
load, so listing it would invent graph edges out of paths that are handed to `subprocess` or to
an `open()` (`bench-report._bench_fixture` is the worked example).

### `plugins/audit/scripts/_ui_theme.py`
The shared visual system — colour tokens (light + both dark forms), spacing, type, motion and
status-label vocabulary — imported by both the report renderer and the control panel so the two
surfaces read as one product instead of two hand-kept copies that had already drifted (a 1rem
gap between their nav-column widths, one example). `label()` maps a machine value like
`in_progress` to the words a person reads, with a graceful fallback for anything unknown. The
CSS lint helpers that police the stylesheet live alongside it.

### `tools/lints/_deps.py` (P15.1)
The module import-layer table, checked against the real graph instead of trusted as prose:
`LAYERS` groups every `scripts/*.py` basename so a file may import a sibling only in a strictly
LOWER layer, and hooks/ may import nothing from scripts/ at all. `import_graph()` reads the real
edges via `ast` (not a regex — a nested or selftest-only import is still a real edge);
`layer_violations()` judges that graph, and the guide's own directory tree / file-by-file
sections are compared against the truth, so the guide cannot silently drift
out from under the code it documents. The hooks rule has **no allow-list** — it had one entry,
this module's first run found it (`hooks/_config.py` reached `_manifest_io` by putting `scripts/`
at the front of `sys.path`), and it was fixed rather than kept, so `hooks_rule_drift()` now fails
the build on any document that states the rule and then carves an exception out of it.
A layer NUMBER lives in `LAYERS` and in what `python3 tools/lints/_deps.py --render`
prints, and nowhere else. Prose is where the copies rotted - one module given a layer of its own
moved everything above it up by one, and every sentence that had written a number went stale at
once - and nothing checks that any more: the lint that refused the numeral in a docstring or
comment was retired, so the rule is author-enforced. The repair keeps the module's name and the
reasoning and drops the number - "one layer above `_x`" says what the number said and stays true
when the table moves.
`doc_prose_numbers()` runs `_output`'s prose-number rule over every `.md` this repo keeps — the
derived set described under `_output.py` above, product documents included — and it **delegates**
to `_output._prose_number_claim` rather than restating the shapes, because a second copy of the
pattern would be precisely the defect both scanners exist to catch; a case asserts there is no
second definition. `_PROSE_DOCS` survives as the three documents that were once the whole list,
and it is now a BLINDNESS check: each claims to be a definition of how this repo works, so a
derivation that stopped reaching one has gone quiet rather than clean — which is the direction a
floor derived from the walk itself cannot see. `navigability_violations()` **names** a file it
could not read rather than skipping it: it had already reported a file it could not *tokenize*
while quietly swallowing one it could not *open*. The same rule for the assets under
`scripts/ui/` (one section marker per 400 lines) was retired and is author-enforced. `--selftest`.
`state_write_violations()` holds the rule that a state file is replaced only through a sanctioned
writer: every `os.replace`/`os.rename` under `scripts/` and `hooks/` — through `os.`, a module
alias, or a name imported from `os` — must sit in a function `STATE_WRITERS` names, and each row
carries a reason and must still name a live site, so the table cannot excuse code nobody wrote.
The writers a new site routes through are `_manifest_io.atomic_write_text` (which
`atomic_write_json` writes through) and, on the hooks side, `_config.atomic_write_text`; both take
a temp name of their own, which is what a fixed `<target>.tmp` shared between two writers running
at once did not. `state_write_sites()` prints the corpus the rule judged. A method of the same name
on a string or a path is not the `os` module's and is not read — the allow row in
`tools/prove-gates.py` holds that line.
`plan_writer_violations()` classifies every function under `scripts/` and `hooks/` that DECIDES a
path some write lands on — a writing `open` or `os.open`, an os move or link, a shutil copy, a
path's `open` in a writing mode (first or as `mode=`), its `write_text`, `touch` or `rename` in
its own body, `os.renames`, an `os.open` whose flags hold a number other than 0, a primitive
imported by bare name included, or a call of a function that forwards any of its parameters to
one — every forwarded parameter judged at each call, found to a fixpoint, a sibling's function
reached through a star import, `importlib.import_module("name")` or a module-level
`name = module.function` included, and a parameter still the parameter when the written path is
made from it by `str`, `os.fspath`, `abspath`/`realpath`/`normpath`/`expanduser`, a `pathlib`
path or a join of such parts alone (anything else made from it is the function's own decision,
and hides its callers) — into exactly one
class: a plan writer (`PLAN_WRITERS`, naming the callee each of its
writes goes through and the case proving it reads the plan behind the index lock), a writer the
state lint already holds (derived from `STATE_WRITERS`), or a writer of something else
(`OTHER_WRITERS`, naming its callees the same way and saying what it writes). A module's own
statements are a unit (`<module>`). What the scan cannot resolve is reported, never dropped: a
path argument passed starred or inside `**`, or a mode or flags it cannot read, is a site of the
calling function with the reason in its callee (`_worktrees._undo (path not located: starred)`),
and a parameter left out is read as its default. A function in none is red by name; plan words in
its path are a hint printed beside that report, never the verdict, so a new save helper whose
names carry no plan word is still caught at its caller. A row naming no such function, a row of
either table whose callees no longer match the code — so a write added through another callee is
red even where the row's reason would cover it — a plan row whose case is gone from its suite or
whose label does not name the row's function (the script's name for `main`; a door cites `pa0b`,
which derives the doors, and nothing else does), an `OTHER_WRITERS` row covering a write whose
path is tied to the plan (named `manifest`, `mpath` or `spath`, or a literal `audit-plan`), an
`OTHER_WRITERS` row whose entries, one per write, leave a write uncovered or an entry over, a
short reason and a function in two classes are each reported, and a scan that read nothing is
refused. A legitimate new write in a function an `OTHER_WRITERS` row names costs its author one
more entry in that row; a plan row stays a pattern of locked mechanisms, so a second write
through a callee it names is covered. The count sees neither a write retargeted in place nor one
swapped for another through the same callee - its docstring names both. `plan_writer_sites()` prints the corpus. The verbs' rows
sit at their `cmd_*` doors because a write through a callable handed in (`_under_lock`'s `body`)
is invisible to the scan; `tests/test__evidence_io.py`'s `pa0` holds the door's call position,
`pa0b` that no door of `audit-task.py` reads the plan before its lock and hands that read to its
body (doors and plan readers derived, a `global` in a door or a `_locked_*` body reported, one
read for a key-name question allowed by name), and the same block runs each write mechanism the
doors share (`pa1`, `pa2`, `pa10`, `pm1`-`pm4`), the panel's save (`pa11`) and each caller of
`write_plan_file` (`pf1`-`pf8`) through the real code with another writer's change landed as it
asks for the lock. Its docstring's *WHAT IT CANNOT SEE* names the rest — a callee reached
through an object, a dict or `getattr`, a path object's `replace`, a plan path held under a name
that carries no plan word, a delete and the deletes that can reach a plan file, a subprocess's
writes among them.
`step_pointer_violations()` reads every pointer to a numbered step of a document — the document
named before or after the word, the word in any case (docstrings here capitalise it), a comma
list, a lettered range, a pointer wrapped across a comment line — in every `.md`, `.py` and script this repo keeps, and fails one naming a step the document
does not number, or a document no kept `.md` has the name of. A document's steps are read off its
own markup (`_md_steps`): numbered headings, top-level list items, the letters nested under one,
and `<heading>.<item>` under an integer heading. It cannot tell which of two lists a number
was meant for, so a pointer landing in the wrong list of a document that holds the number passes;
`STEP_POINTER_SCAN_EXEMPT` carries this scan's own reasons for leaving released and dated history
alone. The task-execution steps moving out of `reference/orchestrator.md` into
`reference/execute-task.md` while every pointer kept the old name is what it was built against.
`owner_evidence_drift()` holds every reader of owner evidence to `_journal_io.OWNER_EVIDENCE`: a
function asking `owner_row` must be a reader some row names, for actions the table holds; a
function comparing a row's action against a table action must ask `owner_row`; no function outside
`_journal_io` compares an actor's kind with the owner word by hand; and every row names readers
that are defined and ask it. The ask must decide: a call outside a test position (an `if`/`while`
test, a comprehension condition, a lambda body, a boolean operand of one, a return, or a name
assigned and then tested), or one asked of a literal row, is a finding, and so is a row's action
compared with a name bound from owner-evidence actions - a table key, or the position of a table
row unpacked at run time that holds one - outside `owner_row` (`oe1`-`oe12` in
`tests/test__deps.py`). It cannot decide which rows are
the owner's decision - a new reader trusting an action off the table by name reads like any
bookkeeping reader of the trail - and its docstring's *WHAT IT CANNOT SEE* says so; the append's
refusal of kind `owner` off the table is the other half.
**One walk per scope, module and file.** The default-tree scans (`_scan_edges`,
`config_key_reads`) are memoised per process; inside one scan, a fact a scope, a module or a file
answers on its own is computed once into an index and looked up, never re-derived per question:
`_scope_normalisers(scope)` is what `_name_normalisers` and `_scope_config_reads` read,
`_loader_facts(tree)` is what the wrapper fixpoint and the runtime-edge scan read, `_literal_index(tree)`
is the one parse and walk `register_citation_violations` hands its three literal readers (a reader
given only text still parses for itself), and `_scope_index` is what every round of the dict-key
parameter fixpoint reads. An index is built for the unit its answer is attributed to — a config
read is visited from the module and from its function, and each visit reads its own scope's index;
two files sharing a basename each keep their own loader facts — because an index read for the
neighbouring unit hands a name its namesake's facts and a divergence goes quiet. The `ix` cases in
`tests/test__deps.py` compare each index against a recomputation over a fixture carrying exactly
that neighbour.

### `tools/lints/_output_lints.py`, `_ui_theme_lints.py`, `_help_lints.py`, `_config_rules_lints.py`
The half of four shipped modules that judges the repository rather than serving a user. Each used
to sit beside the code it polices, which meant an installed plugin carried every dialect lint,
the preamble check, the prose-number scan, the contrast audit and the drift checks and parsed
them on every start. They moved here under basenames that collide with nothing in `scripts/`
(`import` and `_loader` both resolve by basename), and what stayed is exactly what a shipped file
asks of its neighbour: `_output.py` keeps the anchors, `safe_stdio`, the success line and the file
walks; `_ui_theme.py` the token layer and the theme compiler; `_help.py` the schema walk and the
field help; `_config_rules.py` the enumerations and `validate_config`. The split was derived, not
chosen: a name moved when no shipped file read it, and `tests/test__output_lints.py`,
`test__ui_theme_lints.py`, `test__help_lints.py` and `test__config_rules_lints.py` hold the cases
beside each. `install_path()` never puts this directory on `sys.path`, so a development caller adds it.

`_output_lints.py`'s tree lints read every file through one door, `parsed_source(path)`, and
`parsed_sources(dirs)` is the walk over it (`[(rel, path, src, tree)]`, a file that will not
parse kept as a row carrying its exception). Behind the door is a per-process memo keyed on the
path AND the sha256 of the bytes read on that call — the content, never the mtime or the size,
because `tools/prove-gates.py` reads its derivation through the same memo while it mutates and
restores files in one process, and a same-second, same-length restore is the stale-cache trap a
stamp key walks into. A hit returns the memoised tree itself rather than a copy (a deep copy
costs more than the parse it saves), so no reader may mutate a tree: `poisoned_parses()`
compares each memoised tree with a fresh parse, and `pm8` in `tests/test__output_lints.py` and
`ng4` in the prover's own suite run it after every reader they reach.

### `tools/lints/_refs.py`
The other half of the same idea, aimed at paths rather than at imports: roughly 150 places
spell a route to a `.py` under `plugins/audit/` — the command files, CI's own steps, this
guide, the plugin README, the schema descriptions, the worked example's shell scripts — and
until this module nothing stat'd any of them. `validate-manifest.py` compares `fileIndex`
against task `files` and never touches the filesystem; `guide_enumeration()` above matches by
BASENAME, so a `### ` heading survives the file moving into a subdirectory. `referenced_paths()`
returns EVERY match rather than only the broken ones, because the count is the check — a
pattern that quietly stops matching otherwise reports "0 missing", which reads like a clean
tree. Two matching modes: BARE in documents, and ANCHORED (`plugins/audit/`,
`${CLAUDE_PLUGIN_ROOT}/`, `$scripts/`) inside the plugin's own `.py`, which is what keeps
`guard-secrets-read.py`'s unanchored build-script literal — a fixture about a CONSUMER repo's
file — out of the scan while still catching `require-plan.py`'s three real lock-script
strings. `CHANGELOG.md` and `docs/design/` are excluded with the reason in the table: a path
that has since moved was true when it was written. `manifest_moved_files()` sorts a recorded `.py` path
that is gone into three classes by asking whether its basename exists in any tree of
`_output.MOVED_TO_TREES` (the plugin, `tests/` and `tools/lints/`, because the suites and
the lint modules left the plugin): `moved` is a task with work left naming the old place
(loud: stale reference), `history` is a done or cancelled task naming it (correct history,
listed apart so it is counted), and `gone` is a basename found nowhere, a DELETION (silent:
correct history). And `sweep_glob_drift()` holds every document
that shows the selftest sweep to the RUNNER — scoped to the runnable region, so the places
this guide writes the flat glob as prose stay legal. That sentence said "the recursive `find`
form" for a while after the runner replaced it, and named a count that had since grown: two
rotted claims about one rule, in the file that documents it.

The suites and this module left the plugin, and the lint followed them; what changed is worth
knowing before touching a surface. A reference to a suite is now a bare path under `tests/`
with no prefix to anchor on, so the anchor is the NAME: `_harness`, or `test_<module>` for a module
the tree keeps (`known_suites()`), which spares a consumer repo's `tests/`-rooted file name that
a hook or a document merely spells, and still reports a suite that was deleted while its module
stayed. The old `plugins/audit/tests/` spelling is still matched and always stat'd, so a document
that never moved with the suites is reported missing. `tools/lints/` is a fourth arm with its own
root as the anchor, and a surface of its own: read anchored, once, because the bare `tools` walk
prunes any directory that is a surface in its own right and `counts_by_surface()` credits the
most specific one. `audit-task.py` is shipped and asks "did this `.py` move" through
`_output.moved_file_target`, since a shipped script importing `_refs` would be an `ImportError`
in every install.

`raw_url_pin_drift()`, which holds a published `curl` to a
TAG rather than to a moving ref, once had a prune list of its own — a handful of directory names
— and it was wrong in both directions at once. It reached whatever the browser tool had last
left in the tree, so its candidate set moved with what had lately run on the machine rather
than with the commit, and it pruned `.claude/` wholesale, which held the repo's own tracked
skills out of a rule that is precisely about a document telling a reader to fetch something.
It also carried an exemption against the `EXCLUDED` table that compared a path string with
`(path, reason)` pairs and so could never fire: the fence scope is what spares `CHANGELOG.md`
quoting a dead URL as history, and a case now pins that it is the scope and not an exemption.
The remaining edge is stated rather than papered over — `.gitignore` is read for DIRECTORIES,
so a file it ignores of a scanned format stays a candidate, and for this rule that is the
rendered report, which is generated and can carry a fence.

`tool_basename_drift()` covers the shape none of the above can see. `tools/` never spells a
route: it says `resolveScript('panel-server.py')`, so there is no `scripts/…py` on the line for
a per-line rule to match, and the reference fails at RUN time — when someone drives a browser —
instead of at lint time. The rule is therefore about the NAME: a `.py` basename literal
anywhere under `tools/` must name a file that exists. **What it catches is a rename or a
deletion; what it does not catch is a MOVE**, and that division of labour is deliberate rather
than a gap — a tool that resolves by basename is genuinely unaffected by a move, so only the
resolver covers that half and only the lint covers a name that stopped existing. Both halves
are cased, including the one asserting the move stays green. The four trees it accepts a name
from include `tests/` and `tools/` themselves, because a tool's usage line names itself and a
docstring names where its behaviour is pinned; excluding them would make every usage string a
violation, and a lint that cries about correct code is one somebody switches off.

Its one exception table, `TOOL_FIXTURE_BASENAMES`, is for a name a case must WRITE with the
Python extension because the scanner under test opens nothing else. **A name a case only talks
about is spelled around rather than exempted** — drop the extension where nothing reads it,
borrow the JavaScript module one where the rule under test cannot tell the extensions apart, or
assemble the literal from pieces where that shape *is* the fixture — and the function's
docstring names the file in `tools/` that does each. A fixture nothing creates is
indistinguishable from a reference that has gone stale, so an exemption class for it would be a
place to declare away the defect the rule exists to find. Until this was written down, the
convention existed only as a lint failure: an hour every new author pays once, and it had been
paid before it was documented.

`artifact_version_drift()` asks the same question of a COMMITTED PAGE rather than of
prose. A rendered report stamps the plugin version that produced it, so a report in the tree is
a published claim about which release the reader is looking at — and the scale demo under
`docs/` served a stamp several releases behind the plugin while every check over it stayed
green, because they asserted **content**: no invalid-manifest banner, a usage section
present. Content is what does not change with a release, so content assertions cannot see
age. The rule compares each stamp with `.claude-plugin/plugin.json` and names **both** versions,
which is what a byte comparison cannot do. It also **discovers** the pages rather than listing
them: `tools/check-rendered-artifacts.py` re-renders and compares bytes, and its own docstring
names the artifact nobody listed as the direction it cannot cover, so a table here would be a
second copy of that same blind spot. A tree where nothing is stamped is itself a finding —
without that, a renamed class would take the rule quiet instead of red, and the panel's
template is in the candidate set carrying no stamp precisely so a case can tell the two
apart.

`screenshot_capture_drift()` asks it of a PICTURE, which is why it cannot be answered the
same way. The panel paints its own version in the topbar and every shot starts at the top of the
page, so each committed PNG under `docs/screenshots/` claims a build — and reading that claim
back means reading text out of an image. `tools/capture-screenshots.mjs` refuses to compare
these pixels at all — its header declines three repairs by name, including
masking the topbar box ("a promise never to see drift in the most-looked-at part of the page")
and writing a fake version into the picture. So the basis is recorded beside the pictures
instead, by the run that took them — `docs/screenshots/captured-at.json`, one entry per image
carrying the version and the hash of the bytes it was written as — and this rule compares it.
The record is not a guess: the panel leg asserts the LIVE topbar names `plugin.json`'s version
before any shutter opens, so the sidecar writes down what was already checked. Per file rather
than per run, because `--only report` rewrites some images and leaves others, and a run-level
version would then claim the new build for pictures nobody re-shot. The hash is what stops the
sidecar being edited into agreement without the pictures being the ones captured; it does not
make the claim unforgeable, only impossible to break by accident. `demo-gate.gif` is out of
scope on purpose — it is a VHS recording of a real Claude Code session (`tools/demo-gate.tape`,
driven by `tools/capture-demo-gif.py --record`), not a picture of a surface this tree
assembles. Its record lives in the same sidecar under its own `gifs` key: the GIF's sha256,
the CLI version and model it was recorded with, the out-of-plan edit Claude sent, and the
plan gate's refusal as the session showed it. It is graded by that tool's `--check`, which
replays the recorded edit against `require-plan.py` without a session and fails when the
refusal or the bytes moved, not by this rule.

**That version answered only half the question, and the source digest below is the other half.**
"Was this captured at this release" is not "does this picture still show the current UI", and
the difference was
live: commits landed under `scripts/ui/` after the last re-capture, the recorded version was
still current, and this rule was green over pictures of a panel that had since moved. Pixels
cannot close it, but the page a surface sends is built from committed bytes, so a digest
over that text is host-independent by construction where the rendered page, which paints the project
path, is not. Each entry therefore also carries the **surface** it is a picture of and the digest
of the page that surface sends, from `_surface_digest.py` described above, and
`_ui_source_findings()` compares it. **Per surface**, which is what makes it a rule rather than a
nuisance: a report-only change reddens the report's pictures and asks for none of the panel's
back. The surface comes off the **entry**, written by the leg that opened the shutter — never
inferred from a `panel-` prefix, which would be a second opinion about which surface a picture is
of, held by a naming habit rather than by the code that took it. An entry with **no** digest is a
finding and not silence: absence is not agreement, so the rule is red until a capture has written
one, and the repair is the capture rather than a default filled in here. The digest comparison
runs **after** the version comparison, because both repairs are the same command and one finding
per picture is what a reader can act on.

`manifest_placeholder_drift()` asks whether a command file still hands a script the
`<manifestPath>` placeholder after that script learned to find the manifest itself.
`self_resolving_scripts()` reads the AST of every `.py` under `plugins/audit/scripts/` for a CALL
to `<module>.resolve_manifest(...)` — not the string or the docstring naming it, which this file
and `_manifest_io.py` both carry — and returns the basenames that make the call. The drift check
then walks `commands/*.md` for a line handing one of those scripts the placeholder right after its
name and reports it: the command still types the path for a script that would find it alone.
`MANIFEST_PLACEHOLDER_PENDING` is where a command file still handing the placeholder on would be
excused, each row carrying the reason; it is empty since the pipeline commands stopped reading the
orchestration reference, and a row whose document no longer carries that line is itself a
finding, so an excuse cannot go stale quietly either.

`followed_anchor_drift()` holds the README's followed table to the two places the model meets a
followed rule once no pipeline command reads reference prose: each row's "Stated in" must name a
step of `drive-phase.py`'s `STEPS` whose `rule` is not empty - read off that literal by AST, a
module-level string the table names read as that string - or a bullet of an agent prompt opening
with the bolded lead the row names. A row still citing a reference section (a `§`), a step the
driver lacks or prints no rule at, a lead no bullet opens with, a row naming neither, and a README
with no table or no row are each a problem; `rows` and `anchors` are counted beside them. It cannot
see whether the printed rule says what the row says - that is the reviewer's, as for every prose
rule. The `fa` cases in `tests/test__refs.py` hold each refusal beside the allow case.

`--selftest`.

### `plugins/audit/scripts/_surface_digest.py`
The digest a committed screenshot's sidecar entry is compared against, taken over what the page
receives and over nothing else: `surface_texts()` returns the report's `CSS + "\0" + SCRIPT` and
the panel's `UI_HTML`, `without_version()` swaps the quoted plugin version for a fixed token, and
`surface_digests()` hashes each and returns `digests`, `unassigned` and `error` — the shape the
anchor's old byte-hash digest had, with `unassigned` and the walk's own errors still coming from
`ui_surface_sources()`. It exists apart from the anchor because it imports `_report_ui` and
`_panel_page`, and a lower layer may not import a higher one; it exists apart from `_refs` for the
same reason in the other direction, which is why `_refs.screenshot_capture_drift()` runs this file
with `--json` (exit status 1, still printing, when the answer is an `error`). A prose edit to
`_ui_theme.py` leaves both digests alone and a token value edit moves them; both halves, the
version normalisation and the stability across interpreter runs are cases in the suite.
Cases: `tests/test__surface_digest.py`; `--selftest` names where they went.

### `plugins/audit/scripts/usage/_usage_core.py`
The arithmetic the whole metering stack stands on, and nothing else: the `DEFAULT_PRICING`
table plus `rates_for`/`price`, one ISO parser and one hour-bucket rule, the roll-ups
(`totals`, `aggregate`, `aggregate_area`, `rows_for_area`, `heatmap`) the CLI, the report and
the panel all read, `priced_at_read` which prices the rows those roll-ups sum at the resolved
table and counts the ones it cannot, and the three readers every analytics pass starts from (`task_index`,
`_tokens`, `_cost`) — here because the four analytics modules sit at one layer and may not
import a peer. Values in, values out — no file, no process, no transcript — which is why its
cases need no fixture directory. The rule for what a list of session records cost is here as
well (`_session_sum`, over `_last_per_session`): each session counted once, by its last entry,
because a resumed run's recorded cost is the whole session's so far, and a last entry with no
cost makes the total unknown. `usage_ledger.session_cost` reads it for a task and
`_trail_audit.trail_cost` for a phase. `pricing_divergences()` lives here too: `hooks/_config.py`
must price a model with no config present and may import nothing from `scripts/`, so its copy
of the rate table is deliberate and the `pp` cases are what keep the two identical. The
table's as-of date and source URL are mirrored the same way (`PRICING_AS_OF`,
`PRICING_SOURCE_URL`), and `pricing_provenance_divergences()` with the `pv6` case holds them
equal.
`--selftest`.

### `plugins/audit/scripts/usage/_usage_spend.py`, `_usage_economics.py`, `_usage_routing.py`, `_usage_coverage.py`
What the ledger MEANS, as `rows -> dict` functions. One file until v0.40.x, when it reached 955
lines and was cut on its own section markers — every body moved by line range, so each
module does exactly what its section did:

* **`_usage_spend.py`** — `series`, `compare`, `cache_profile`. A first-run dashboard has no
  prior window and must not invent a "+100%", and a cache profile reports RATES rather than a
  "you saved $N" nobody can check. `series` folds its tail past `MAX_SERIES` because the
  categorical palette is only validated to eight slots.
* **`_usage_economics.py`** — `unit_economics`, `cost_bands`/`band_of`, `phase_budgets`,
  `retry_cost`. The projection is suppressed below its sample gate and is a p25-p75 RANGE when
  it speaks; an absent phase budget renders as nothing rather than 0% or 100%; retried and
  blocked spend are reported apart and never summed into "waste". `COST_BAND_PARAMS` is the one
  statement of the relative basis's shape — `panel-server.py` serialises that exact dict into
  the page so `panel.js` cannot restate it differently. Since P56.6, also `gate_scope_comparison`,
  `gate_reuse_comparison`, `sibling_spend_comparison` and the `plan_cost_claim` that folds them
  — the plan's own cost against the same work without one, as three named comparisons that each
  answer or refuse (`CANNOT_COMPARE`) rather than a single ratio nothing could check.
* **`_usage_routing.py`** — `routing` and its advice. Cost per completed task per model WITHIN a
  risk band, never a bare spend-share ratio, and advice only where this repo's own evidence
  supports it: enough tasks on both models in that band, no worse mean attempts, real rates on
  both sides, and a saving clearing both a percentage and an absolute floor.
* **`_usage_coverage.py`** — `coverage` and `monthly_activity`. How much spend the attribution
  layers resolved (a dashboard that is 90% `unattributed` says so), and the ONE computation site
  behind the 12-month overview's three surfaces.

All four are layer-mates and read `_usage_core` and nothing else — which is what lets
`usage_ledger`, a layer above them, import all four for its re-export. The three readers they
share (`task_index`, `_tokens`, `_cost`) went DOWN into `_usage_core` rather than into a shared
base beside them, because a module may not import a layer-mate. `--selftest` on each.

### `tools/_usage_bench.py`
The `--bench` mode of the four modules above, and the fixture it runs them on: a computed plan
and `n` deterministic rows, timed best-of-N at 1k / 10k / 50k so the interesting property (the
SHAPE of the per-row cost) is visible rather than a single number. It prints; it never fails —
a shared runner's noise floor is wider than the regressions worth catching, and a gate that flaps
teaches people to ignore it. It opens no file, so it can neither read nor grow this machine's own
ledger. It calls all four passes, and `tools/bench-report.py` imports it for `_time_best` so that
the two benches in this tree share one definition of best-of-N. Its cases are in
`tests/test__usage_bench.py`.

### `plugins/audit/scripts/usage/usage_ledger.py`
The token-usage metering core `meter-usage.py` and `audit-usage.py --backfill` both call.
Claude Code hands hooks a `transcript_path`, not token counts, so this reads the transcript
JSONL directly — `message.usage` alongside `message.model`/`timestamp`/`gitBranch`/`sessionId`,
plus each subagent's sibling `subagents/agent-<id>.jsonl` + `.meta.json`. The one correctness
trap it exists to close: a single `message.usage` block repeats across every transcript entry
sharing a `message.id`, so naive summation overcounts spend by roughly 2.4x — this module dedups
by `message.id` within and across scans. Attribution runs session -> task -> phase -> window ->
unattributed, highest precision first, nothing ever dropped. `session` is the subject the caller
passes in; the module reads no environment, so `--backfill`, which passes none, attributes a
re-read session by the other layers. The layer beneath it (`_usage_core`)
was split out when the file passed 2,600 lines, along with the analytics that are now four
modules, and every public name those five define is RE-EXPORTED here: nothing imports this
module by name — every
consumer loads `usage_ledger.py` by path and reads attributes off the module object — so the
module object has to keep serving all of them, and the `rx` cases assert it does.
`resolve_author` reads `user.email` and `user.name` with one `git config --get-regexp` and keeps
the answer for the process; its witness is the bytes of every config file git reads for the
repository (global, XDG and system where the environment puts them, each ancestor's `.git` entry
and the config, config.worktree and HEAD beside it, a `gitdir:` pointer's own files, and every
origin and include target git's answer names - absent ones witnessed as absent) plus every
`GIT_` variable and HOME/XDG/USER by value, never a timer or a modification time; the `am`
cases in `tests/test_usage_ledger.py` hold both directions.
`session_cost(sessions, start)` reads a task's cost off its session record instead of off ledger
rows: the sum, over the distinct sessions of that start, of the `cost` each session's LAST entry
(highest `seq`, then `round`) recorded, with a basis sentence saying so. The runner's total after
`--resume` is the whole session's so far, so a resumed session's entries are cumulative and
summing them would count the first run again for each resume; entries sharing a `sessionId` are
one session, and an entry with none is a session of its own. A session whose last entry has no
usable cost makes the cost `None` - unknown, the sum of the rest kept apart as `recorded` and
named a floor - and a start with no session entry has none either; a recorded zero is a cost, and
an earlier entry without one is superseded by a later total. The `sc` cases hold both directions.

### `plugins/audit/scripts/governance/_journal_io.py` (v0.29.0)
The trail itself: `journal_dir`, `read_file`/`read_all`/`journal_files`,
`append(project, entry) -> path|False`, `verify`, the divergence half behind
`audit-journal.py merge` (`merge_rows`/`merge_text`/`write_merged`, and `anchor_verdict`
behind `verify`'s git anchor), `session_index` behind `sessions`, and the row/hash
vocabulary underneath them. It sits at the bottom because two modules that are not commands
need it — `_help`, a layer above it, normalises one row to show a reader what a row looks like,
`audit-doctor` reads
and verifies — and because `hooks/_config.py` asks it for `journal_dir` on every tool call,
where executing an argument parser and four subcommand bodies to resolve one path is cost
with no caller. Three of those reaches were `_loader` loads of `audit-journal.py`; the
fourth, `_panel_state`'s, was the edge `_deps` deliberately could not see (it spelled
`script_path()` on one line and `load()` on the next) and is now an ordinary import.
`worktree_key` asks git for the two git dirs through `_config.git_place`, so a project below a
linked worktree's top - which its own per-root memo cannot key - asks once per process; the
witness is `git_place`'s, the identity of the top's `.git` entry, and only the place is kept: the
token file in the worktree's git dir is read again whenever that per-root memo does not answer
(`wk18`-`wk20` in `tests/test__journal_io.py`).

**Owner evidence has one writer each, named in one table.** `OWNER_EVIDENCE` maps every action a
reader honours as the owner's own decision - the high-risk confirmation, the standing grants' arm
and revoke, the word the owner typed at a drive stop - to the `actor.via` of its one writer and to
the functions that read it. `_append`, which every plugin writer goes through, refuses such an
action under any other via or without actor kind `owner`, and from inside a runner-started session
(`owner_only_refusal`); it refuses kind `owner` on an action the table does not hold, and a table
writer's via on one (`owner_evidence_refusal`). A writer composing a row from its caller's words -
`audit-journal.py append`, a merge side - is refused every table action and via outright
(`generic_writer_refusal`). A reader asks `owner_row(row, actions)`, which holds the row to the
table's writer and kind, so a row another writer put there is not read as the owner's. `ow1`-`ow4`
drive the append, the reader and the pin to the prompt hook's own names; `_deps.owner_evidence_drift`
holds the readers to the table.

**A row's actor answers "which agent", and absence there is a reading rather than a gap.**
`actor.agent` carries the writer inside a session — a subagent's id, or the word the hooks
spell the orchestrator with — because the `sessionId` beside it is shared by both and could
never separate them. `agent_token()` sanitises and bounds it the way `env_session_id()` does
its own field: an agent id is opaque and names neither a machine nor a person, so the
question here is length and path safety, not redaction. A writer that named no agent gets no
field, and this module never substitutes one: the panel and the CLI are not agents, and a
default would write the orchestrator's name onto a row it did not write. `actor.via` is what
tells that reading apart from a row written before the field existed. The field changes a
row's bytes and the hash covers whatever fields are present, so both generations chain and
verify in one file — `ag6`/`ag7` in `test__journal_io.py` drive exactly that file.

**A row's actor also answers "which kind of writer", read off the process and never off the
payload.** `actor.kind` is one word of `_journal_io.ACTOR_KINDS` — `owner`, `panel`, `drive`,
`session`, `ci`, `shell` — and each says only what the plugin can prove. `process_actor()`
derives it from the environment, most specific first: the writer-session marker
(`_config.WRITER_SESSION_ENV`, mirrored in `_journal_io` and pinned equal by `ak10`) gives
`session` with `actor.role` `writer` or `reviewer`; the drive marker `AUDIT_DRIVE_ORIGIN=owner-prompt`
gives `drive`; `CLAUDE_CODE_SESSION_ID` alone gives `session` role `main`, which says the
orchestrating session's Bash ran it and no more — the owner's `!cmd` and the model's carry the
same environment; a CI variable gives `ci`; nothing gives `shell`. `owner` and `panel` cannot be
derived, since the prompt hook and the panel server both run with a session's environment, so
`_config.standing_entry` and `_panel_write._journal` name them; `actor_kind()` keeps a caller's
word only from the closed list, and a role only when the process proves it (`ak1`–`ak9` in
`test__journal_io.py`).

**Session, gate, CI, drive and trail-boundary events have one builder.** `append_event(project, action, ids,
details, config)` takes an action from `_journal_io.EVENT_ACTIONS` (`session.ran`, `full.run`,
`phase.ci`, `drive.stop`, `drive.answer`, `base.run`, `plan.trailSince`), merges `ids` over `details`, and appends through
`append_from_cli_why`, so it answers `(path, None)` or `(False, reason)` and never raises. An
action outside the list is refused. The summary reads only the ids it documents - `phaseId`,
`taskId`, `runId` (`_journal_io.EVENT_ID_KEYS`) - so an other key in `ids` reaches no word of the
row. The bounds are `normalise_details`' own, so they hold for any
writer of these keys: `lastMessage` and `failTail` are excerpted (`_excerpt`), `failed` is joined
and clipped, a `phase.ci` `basis` is held to the same bound the excerpts are rather than a
value's, and when the two quoted outputs would carry the block past `MAX_DETAILS_BYTES` they
are dropped and the block says `truncated`, so the cost and the verdict stay (`ev1`–`ev12` in
`test__journal_io.py`).

A runner-started session's row carries its role-session word from the `journal-writes` hook, which
writes `actor.agent` itself; `_normalise` keeps what it is handed and rewrites no `main` (`ev13`,
`ev14`).

`read_all_reporting(project, config)` is `read_all` that also answers one sentence per journal file
that could not be opened and per directory that could not be listed - `read_file` answers an
unreadable file with no rows, so a gate that must fail on a journal it did not read asks this one.
`audit-status.py --gate --fail-on trail-gap` does (`tg7`).

**Two writes, with deliberately opposite failure contracts, and a reader who assumes one
rule for both will get it wrong.** `append(project, entry)` returns the path the row landed
in, or `False`, and NEVER raises: it records a write that has already succeeded, and such a
write must not be reported as failed because the record of it could not be written. (The
path rather than `True` is because the `journal-writes` hook puts it in a per-session sidecar
so `guard-bash-writes` can tell the plugin's own append from a shell write into the trail;
every caller that boolean-tests the result is unchanged, because a non-empty path is
truthy.) `write_merged(path, text)` **raises** on anything that stopped it, because it is not
a record of a write — it IS the write, and a caller told it was fine would go on to commit a
conflicted file. It also takes the same lock an append takes, and that is not optional here:
an append reads the file's tail to learn its `prev` while a merge REPLACES that tail, so
without the lock an append that had already read the old tail would land a row chained to a
row the merge had just replaced — a break that reads exactly like a deleted row, which is the
false tamper verdict the lock exists to prevent. It goes through a temporary file in the same
directory, so an interrupted merge leaves either the old file or the new one and never half
of each, and a half-written temporary is removed without swallowing the exception that
stopped it.

### `plugins/audit/scripts/governance/audit-journal.py`
The CLI over `_journal_io`: `append | verify | show | archive | merge | sessions`, turning
the library's dicts into printed lines and an exit code (0 healthy, warnings allowed;
1 findings — the chain does not hold, or a merge refused; 2 usage).

**`verify` reads BOTH chained records; every other subcommand is the journal's alone.** Since
the evidence ledger was given this chain there are two committed append-only files beside a
manifest, and they differ in what they are for rather than in how they are protected — so one
command asks them one question. Each prints its own labelled verdict (`OK (journal)` /
`OK (evidence)`, `BROKEN (<record>)`), neither can hide the other's, and the exit code is
non-zero when either has findings. `--json` returns `{ok, journal, evidence}`: the old flat
keys are *gone* rather than kept beside the new ones, because a reader still taking a
top-level `findings` would be reading the journal's alone and calling it the verdict.

One file per writer per month (`<journal dir>/<YYYY-MM>.<writerId>.jsonl`, default beside the
manifest) so parallel worktrees never conflict; each row carries `{v, ts, actor, action,
target, summary, stateHash, prev, hash}`, sha256 over canonical JSON, with the first row's
`prev` derived from the file's own base name so a file cannot be renamed into another
writer's slot. **Tamper-evident, not tamper-proof** —
stated in the module, the README, the panel's own Settings card and SECURITY.md, because a
forger who rewrites the whole file still verifies. `--selftest`.

**What `verify` grades as what.** FINDINGS are breaks: a row that does not hash to its own
contents (edited after it was written), a row that does not follow the one before it
(deleted, reordered, or the file renamed), a corrupted line that is not the last line, and a
committed row that is no longer in the working copy with its content intact. WARNINGS are
the honest maybes: a torn tail (a crash, not a cover-up), out-of-band drift — the document
moved with no row to say why, which is normal for anything the plugin did not write — the
same basename existing both live and archived (both chains verify off the same genesis seed,
so its rows double-count), and a file whose LINKS were recomputed while every committed
row's content survived.

**That last warning class is new with `merge`, and it is why the git anchor asks about ROWS
and not about bytes.** "The committed copy is a byte prefix of the working copy" stood
in for append-only-across-commits, which is a good proxy for as long as appending is the only
thing that ever happens to the file. Resolving a divergence re-links every row after the
divergence point, so the bytes after it are new while no row's CONTENT moved at all — and
neither side of a divergence satisfies the prefix either, so `verify` reported every sound
resolution as broken and could tell nobody whether their resolution was sound. Presence,
content and order are what the proxy was reaching for and they are checkable directly:
`_journal_io.anchor_verdict` holds that property, states what it stopped being able to forbid
(a row may now be INSERTED between committed rows, which is exactly what a merge does with
the other side's tail — reported as a warning rather than passing in silence), and the byte
prefix is still tried first and still settles almost every file. **What that warning cannot
do is name its own cause**: a legitimate re-link and a fabricated row spliced in among
committed rows and re-chained produce the identical verdict, and neither the merge commit nor
the `journal.merge` marker row is required for the benign reading — so no check consults
either, and the warning's job is to send a human to read the extra rows. `_doctor_trail`'s
`journal_warning_advice` is where that is worded for an operator.

**`merge` is the verb a journal conflict needs and did not have** (and an evidence ledger's, since it is chained the same way). One writer on two
BRANCHES is ordinary while a phase is paused, and the per-writer file split does not separate
them — so a landing phase produces one file with a shared prefix and two tails, which cannot
be resolved by editing, because each divergent row's hash covers a `prev` only its own side
has. With no verb the resolution keeps one tail and loses the other in a second parent nobody
reads again. It re-chains the UNION of the two sides, recomputing `prev` and `hash` and
touching no row's content, and it defaults to the two sides git already has (index stages 2
and 3 of `--file`), so during a conflict it needs nothing but the path. That default is also
half of what leaves a re-chained file AUDITABLE rather than merely rewritten — both inputs stay
in git and the merge commit holds both parents, so a reviewer can read either side — and the
command says so only of the sides that really came from the index, because it is a claim it
cannot support about two files a caller extracted itself. What it does not buy is a check:
nothing in this tree requires that commit to exist before it will read a re-linked chain as
benign, which is why `verify`'s warning for one is a pointer at a human rather than a
verdict. It is deliberately not blocked by `journal.enabled: false`: that switch
governs whether new news is RECORDED, while this repairs a file that already exists and is
already in conflict, and refusing would leave the operator holding a conflicted file with no
verb that admits to it. What it refuses rather than guesses is `_journal_io.merge_rows`'
answer and is documented there — the refusal set is the library's contract and this is a
front end over it.

**`sessions` answers the question a file NAME cannot.** The name carries the writer id
the ROW supplied, clipped to fit a name, and the hook that writes most rows is handed a
different id from the one a session reads from Bash — so the mapping lives in the rows, and
this prints it per file with the `actor.sessionId` and `actor.envSessionId` values behind it,
marking the file this session wrote. A file with no `envSessionId` on any row is reported as
meaning either that the writer read the same id from its environment or that the rows predate
the field, never as the reassuring one of those.

### `tools/demo/gen-demo-manifest.py`
Generates the synthetic LARGE manifest fixture behind `docs/demo-large.html` and the panel
screenshots, on demand instead of committing it — the same flags always produce the same
bytes, so CI builds it, captures from it, and discards it, and nothing drifts the way the
uncommitted original did. `gen-demo-manifest.py <out-dir> [--phases 50] [--tasks 20] [--seed
11] [--single-file]` deliberately carries every state a reader can filter on (all phase/task
statuses, `blockedBy`, `dependsOn`, budgets over/under, `area` tags, a full bug lifecycle,
and a `priority` pin on the running phase so the report draws its Sort select without the pin
reordering any ready work), deterministically (fixed seed, no wall-clock) and validator-legal by construction (a `done`
phase never contains an unfinished task). `--selftest`.

It also records the runs, **in the plan and nowhere else**, which is what the release writes:
`generate()` stamps a `testEvidence` pointer and its `lastRun` record on every subject that has
a recorded run, and the plan's one full run as `meta.lastFullRun` with the newest measured run
beside it (`meta.lastMeasuredFullRun`) — each through `_evidence_io.run_record` and
`measured_full_summary` over a row `_evidence_io.row_for` spelled, so a demo record is the
recorder's and not a second opinion about what a record is. **No ledger is written**: the
release appends no evidence row, so a directory of rows beside the demo would be a fixture of a
ledger the recorder can no longer produce. A frozen ledger an earlier release wrote is history,
and what keeps one is the committed example (`examples/acme-store/evidence/`), which
`tools/check-example-ledgers.py` reads beside the records its plan holds. A plan keeps the
newest run of a subject and nothing older, so the stuck task's earlier attempts are not
published (`published_rows`), and the report shows no `Earlier runs` disclosure for the demo.
A pointer whose `runId` no record answers to renders as `Pointer without evidence`, and the
demo is the one page that state must never reach by accident; the round-trip cases read the
written fixture through `read_rows` and `check-example-ledgers.py` and pin that none dangles.
`generate()` itself writes nothing.

**The fixture is a mid-flight adopter**, which is what makes the evidence boundary visible in
what ships. `_pre_recorder_phase()` holds the first finished phase back from the run plan, so
nothing in it carries a pointer; `_stamp_since()` then derives `meta.evidenceSince` off the
runs the plan holds (`published_rows()`) through the recorder's own `_evidence_io.since_from_rows`, and the subjects behind
that moment render `Before recording` rather than `No evidence`. It is held back only when a
later phase still records — a fixture with no runs at all would name no boundary and take the
records, the pointers and every state that depends on them down with it at the smallest sizes.
`SCHEMA_EXEMPTIONS` used to hold the key back on exactly this argument, and that row is gone.

**The fixture is a real git repository**, because `full_status` answers whole only when git says
a full run's head contains a phase's `mergedHead` or a recorded identity holds at it, and a directory with no repository can only
answer unknown. `write_history()` writes it into `<out-dir>/.git` as loose objects the generator
builds itself — no git process runs, so no hook, identity, template or `GIT_*` variable of the
caller's reaches a commit, and every date comes from the plan, so the commit names are the same
on every machine. The real objects are the merges `generate()` stamps as each phase's
`mergedHead` and the commit the one recorded full run measured, which sits right after the
first of those merges: that phase reads whole, every later one provisional, and the earliest
done phase, which records no `mergedHead`, unknown. Every task's `commit` and every phase's
`baseRef` stays a stable fake no object backs, so a reader asking git about those — the
doctor's commit trail, for one — calls them dangling here, which is a property of the fixture
and not a finding. **It never writes into a repository it did not make:** `history_refusal()` is
asked before the manifest, the config or a single object is written, and accepts an existing
`.git` only when it is a directory whose `HEAD`, `config` and branch ref are byte for byte what
this history would write. Anything else — a linked worktree's `.git` file, a link, somebody's
repository — and `gen-demo-manifest.py` exits 2 with the reason, having written nothing.

### `tools/demo/gen-demo-usage.py`
Generates a synthetic usage ledger consistent with a real manifest — task/phase ids that exist,
timestamps inside each task's own `startedAt`/`completedAt` window — so the report's Usage
section (and its screenshots) show something worth looking at instead of the empty state a
manifest with no spend produces. `gen-demo-usage.py <manifest> [--out-dir DIR] [--seed N]
[--authors a,b,c] [--adhoc-days N]` is deterministic (fixed seed, no unseeded random) and maps
a manifest's illustrative model tier to the concrete ledger model id the runtime actually
records. `--selftest` pins determinism and referential integrity against the manifest.

### `tools/demo/_demo_cast.py`
Three fictional `.example` identities, and the smallest module in the tree. Both
demo generators must attribute to the SAME people: `gen-demo-usage.py` stamps them on every
synthetic ledger row and `gen-demo-manifest.py` hands them out as `meta.areas[*].owner`,
precisely so the shipped demo shows `/audit:doctor`'s owner-versus-ledger join succeeding.
`gen-demo-manifest.py` used to read the tuple off `gen-demo-usage.py` through `_loader` —
one entry point loading another for one name, and the last edge
`KNOWN_LAYER_DEBT` then carried. The alternative to a small module was not a bigger one; it was a
second copy of three addresses that nothing would ever compare.

### `plugins/audit/reference/manifest-conventions.md`
Shared conventions every command reads first (lives OUTSIDE `commands/` so it can't register
as a command): manifest path resolution, the Edit-and-revalidate rule, id allocation
(task `<phase>.<n>`, bug `BUG-<n>`, bugfix phase `BF<n>`), status enums, new-task/new-phase
templates, fileIndex maintenance, done-phase immutability.

### `plugins/audit/scripts/manifest/_manifest_rules.py`
The referential rules, run after every manifest mutation — the checks the JSON Schema
can't express: unique ids, resolvable `blockedBy`/`dependsOn`, dependency **cycles** (incl.
task-blocked-by-own-phase deadlocks), **bidirectional** `fileIndex ↔ task.files` integrity,
`bugs[]` shape + **reciprocal** `bug.taskId ↔ task.bugId` cross-links, enums,
`check_ado_meta`, plus non-fatal WARNINGs for unknown/typo'd keys (did-you-mean), pre-0.3
status combinations, and a gate entry spelled as a derived step or as a joined step
(`rules.gate.reserved-entry`) - both read back as something a run adds, so no verdict
binds them. `validate(manifest)` is pure: parsed JSON in, `(findings, warnings)`
out, never raises, no I/O, no module state. It sits below every consumer because FOUR
modules need it and only one is a command — `_panel_state`, `audit-doctor`, `audit-status`
and `migrate-manifest` all used to load `validate-manifest.py` through `_loader`, four of the
edges `KNOWN_LAYER_DEBT` then carried.

The file itself is now a fraction of the 1,406 it was cut from, and holds **two** things:
`_check_meta` (the document's header — the root key vocabulary and `meta`, which need
nothing the walk builds) and `validate()`, which decides the **order** the pieces run in.
The order is the one thing that could not move into a piece: `_walk_phases` builds the index
the five checks after it read, so it runs once and first. Everything else is one of the five
modules below, each re-exported here as a thin alias so no consumer had to learn a new
import; a case pins every alias with `is`, so a pasted-back copy fails by name. It moved
**up one layer**, which is the whole structural cost: the four pieces sit a layer above
`_manifest_vocab`, and a consumer at the pieces' own layer is still not strictly
downward.

**`_check_muted` grades `meta.muted`.** A mute naming no bug, or a bug `bugs[]` does not hold, is a
finding. A mute whose bug is closed by its effective status (`_closed_bugs`: the bug's
`_manifest_io.effective_bug_status` in `_status_facts.CLOSED_BUG`, the reading
`run-test-gate.withheld_mutes` refuses the mute by) is a WARNING, `rules.muted.bug-closed`,
carrying `audit-task.py unmute --test <path>` — a warning for the expiry's reason: the runner
already stops honouring it, and a finding would freeze the very verb that lifts it.

**`_check_schema` applies the published schema to the whole plan** through `_json_schema`,
every value but `bugs` (which `_check_bugs` types, deduplicated against its hand-written
checks). Each reason is a `rules.schema.<kind>` WARNING naming the path and 4.0.0, for
`COMPATIBILITY.md`'s additive promise; a keyword the reader cannot check is one
`rules.schema.unchecked` warning per keyword. `validate()` resolves the schema once - handed,
or with `schema=None` read from the plugin's copy, a failed read being one warning - and gives
it to both checks. **`bound_validator()`** is the form a writer takes: the schema loaded once
and bound, its `validate` prepending the broken-install finding when the schema could not be
read, so a write is refused rather than let through on the fallback's warning.
`set-priority.py`, `derive-phase-gate.py`, `_panel_write.apply_composition` and
`_proposals._revalidate` validate through it.

### `plugins/audit/scripts/manifest/_manifest_vocab.py`
The manifest's **words**, and the four shape checks every level of it shares.
The status/tests/risk/bug enums, the `BUG-`/`PROP-` id patterns, the known-key set per level
(root, `meta`, `meta.ado`, phase, task, bug, proposal), and `_unknown_keys`,
`_require_fields`, `_safe_list`, `_strip_line_suffix`, `_check_ado` — asked of a phase, a
task and a bug alike. It holds **no rule** and reaches nothing but `_output`, which is why
it can sit at the floor where all four pieces, a layer above it, import it; a vocabulary
copied into four files is four vocabularies that disagree the first time one learns a word.
`TERMINAL` is deliberately **not** here — it is `_manifest_io`'s, and holding it would put
this module a layer above `_manifest_io` and its consumers a layer above that.

The `KNOWN_*` sets restate vocabulary `schema/audit-plan.schema.json` already owns, and they
are now **checked against it rather than trusted**. `SCHEMA_ANCHORS` records where each set
lives in that document, spelled as the dotted path `_help.fields()` produces
(`phases[].tasks[]`), and `OFF_SCHEMA` records the keys that deliberately have no
schema counterpart — legacy names v0.3.0 removed, plus `meta.workspaceRoot`, which
`reference/orchestrator.md` still names as the pre-0.6 fallback for `gitRoot` — **one written
reason each**, because an exemption list without reasons is where a lint goes to die.
`_help.schema_vocab_drift()` is the comparison and names what disagrees: a schema property no
set holds, a set key neither the schema nor `OFF_SCHEMA` accounts for, an anchor that resolves
to no properties at all (a renamed `$def` would otherwise make that level a comparison against
nothing), a `KNOWN_*` set nothing anchors, and a stale or reasonless exemption. It is a
**lint, not a derivation**: the sets are deliberately WIDER than the schema, and derivation can
express "equal to" but not "wider" — see the `SCHEMA_ANCHORS` comment for that argument and for
why the comparison had to live with the walk, a layer up.

It also holds the readings of the `buildCommands` names a plan chooses that the gate treats
specially: the review-only entries, the sign-off-only key, and the **pre-gate**.
`pre_gate_command(build)` reads `meta.buildCommands.preGate` — the project's fast must-pass
check — and answers `(command, problem)`: `(None, None)` for a plan that declares none (the
key matched by its exact name, so `pregate` is an ordinary entry and not a typo of it),
`(command, None)` for a runnable one, and `(None, problem)` for a value that cannot be run
(blank, not a string, a `review-only:` read), so a consumer says it is unusable instead of
answering as if none were declared. The pre-gate is an entry of the map a plan already
spells its commands in rather than a new `meta` key, because that map's values are held to
strings by the schema, `/audit:task build-command` already sets it, and `nodePreamble` already
goes in front of it; a second home would be a second spelling of one command. It is one command
(several joined with `&&`), and being an ordinary key it still joins a new phase's default gate
like any other entry. `audit-lookup.py` is the reader that tells the writer; nothing else in the
tree reads it yet.

### `plugins/audit/scripts/manifest/_json_schema.py`
The published `schema/audit-plan.schema.json`, **applied** by something a verb runs.
Before it, the schema was applied by CI's `ajv` step over the committed plans and by nothing
local, so a verb could write a plan the schema refuses. It is a stdlib reader for the keyword
set the schema is written in — `SUPPORTED` — and an honest word for every other keyword:
`check(node, value, doc, where)` returns `(reasons, unread)`, and a keyword outside `SUPPORTED`
and `ANNOTATIONS` lands in `unread`, never in a pass. The places where Python and ECMAScript
disagree are read ECMAScript's way: an integral float is an `integer`, a boolean is never a
number, `enum`/`const` compare numbers by value, and `ecma_pattern` reads `\d`/`\w` as ASCII and
a trailing `$` as the end of the string while leaving `\s` Unicode-wide. A pattern it cannot
compile is an unread `pattern`, not a raise. `load_document` refuses a file that parses but
cannot be a schema — a non-object, or one holding a `$ref` that names nothing. A reason is
`(kind, text)`; each caller codes it: `_manifest_crossrefs` as `crossrefs.bugs.schema-<kind>`
for bug values, deduplicated against the hand-written bug checks, and `_manifest_rules._check_schema`
as `rules.schema.<kind>` for the rest of the plan. Both are warnings in 3.x naming the release
that refuses them, per `COMPATIBILITY.md`; `validate-manifest.py --strict` reads them as findings.
`test__json_schema`'s keyword walk holds the shipped schema inside the reader's set, so a keyword
the schema gains is a red build before it is a warning at a user's site.

### `plugins/audit/scripts/manifest/_filed_returns.py`
Where an agent's **filed return** lives, what shape it must have, and how it is read.
`audit-task.py file-return` writes an executor's return and `audit-task.py finding --role
reviewer` a reviewer's - each a record in the shard, never a file now - `audit-task.py done` and
`audit-lookup.py brief` read it, and `commit-task-work.py` reads its `claims` — three entry
points at one layer that may not import each other, so the facts they must agree on live
here once. `return_rel`/`return_path` derive `<evidence dir>/returns/<taskId>/<start>.<role>.json`
from the task's current `startedAt`, so a re-start files beside the earlier attempt's return
and an earlier start's return is never read as this one's; `return_problems` names every field
a return falls short on against the shape its role's agent definition declares (the
executor's red-first words are `RED_FIRST_WORDS`, held equal to the schema enum by `fr7`, and a
block whose `fixLeg` is `task-gate` - a proof that made no fix run - is refused by
`fix_leg_problem` until `fixLegRunId` binds the gate run that showed the fix, `fl1`/`fl2`, and
`FIX_LEG_OWES` is the one spelling of the key such a proof's owed counts travel under, read by
the helper that writes them and the drive that binds them);
`file_once` is the exclusive create that refuses a second filing and leaves the first
byte-identical; `read_filed_return` reports a file that will not parse as a problem, never as
an absence; `claims_from_return` hands the commit path the `claims` text verbatim.
A writer session files nothing itself, so for a return the drive files `claims_block` lifts that
text out of the session's last message (kept under `SESSION_MESSAGE_FIELD`): the last paragraph
headed by a line starting `claims:`, ending at a blank line, a code fence or the answer object.
With none, `record_verdict_binding`'s line says the message held none, or could not be read
(`sc1`-`sc5`).
**The writer's (executor's) return is not a file any more but a record on the task**,
`writerClaim` (`WRITER_CLAIM_FIELD`, `readOnly` in the schema): `claim_record` builds the record
a filing makes - start, round (one more within the start, 1 on a new one), moment, the
declared-work digest and the files it covered, lifted out of the return
(`TREE_DIGEST_FIELD`/`TREE_SCOPE_FIELD`), and the return - `writer_record` reads it only for the
task's current start, `record_tag` is how the filing's `task.writerClaim` journal row names it
(start, round, canonical digest), and `executor_return` is the one read every reader makes: the
record, checked against that row (a record edited after it was recorded is a problem naming
both digests), else a return file a start already holds from before the record existed, read
through the history half (`read_filed_return_checked` and its `task.return.filed` row), which
nothing writes now (`wc0`-`wc6`). `record_verdict_binding` is the rule `commit-task-work.py` and
`audit-task.py done` both ask: the record's digest must be the one the bound gate run measured
(read off the row that measured the tree) - or, where the task's files grew since, the record's
own files must still hash to it (`digest_of`, the caller's arithmetic, both file lists spelled
through the caller's `declared` normalisation, so a line range is its file) - and a record naming
no digest against a run that records one, a run recording none against a record that names one,
or no way to ask is a refusal; a record and a run that BOTH name none is the bound answer for a
task declaring no file the recorder does not write itself, said as such; a task with no record,
or a verdict that binds no run, is said in a line rather than read as bound (`wc7`-`wc9`,
`wc11`). A record whose return carries the drive's re-binding (`REBOUND_FIELD`, which the
drive's recut writes) is bound and says so in the line's short form, naming the act
(`rebound_said`, `wc10`). A task's reviewer return names the record it reviewed
(`REVIEWED_RECORD_FIELD`, stamped by the filing verb through `reviewed_record`), and
`review_record_binding` is the rule asked of it: the record the task holds now, or the same
return re-bound by the drive, passes; a record the writer replaced after the review is the
refusal naming both rounds, which `reviewer_return` turns into setting the review aside, so no
reader - the close, the commit, the drive - is handed it; a review naming none is said as not
compared
(`wc12`). `verdict_current(task, verdict)` is the one question every stored verdict of a start
is asked - the drive's base mark by the claim identity it was taken beside
(`VERDICT_CLAIM_FIELD`, `claim_identity`), a reviewer return through `review_record_binding` - and
answers whether it is about the writer round the task holds now. The gate run a writer record was
filed past is named on the record (`OUTDATES_RUN_FIELD`, `outdatesRun`, the task's `lastRun` at the
filing, null when the drive filed it over that run's own green, `FILED_OVER_FIELD`), and
`run_current(task, runId)` reads a run outdated by it, so the drive's green and red need no mark of
their own to be spent by a newer round (`ro1`-`ro4`). **What the drive must remember about a start
and cannot derive is a note on the task**, in one shape: `mark_note_text(project, task, kind,
value)` writes `drive mark: <kind> for the start of <startedAt>: <JSON>`, and `start_marks`/
`start_mark`/`mark_order` read back the current start's notes of a kind, oldest first, a note of
an earlier start never read as this one's (`mn1`, `mn2`); `marks_any_start` reads a kind across
starts, for the one mark a later start reads (a review hand-back). The JSON is stable under the
save's scrub, and that is checked rather than assumed: the value's strings are scrubbed of machine
paths first (`_machine_paths.scrubbed_values`), the value is spelled as plain JSON
(`_plain_json`), and that spelling is kept only when the save's scrub hands the note back as
written; a value it would still rewrite (a machine path in a dict key) falls back to spelling every
character a path is made of as a `\uXXXX` escape (`_escaped_json`), so it too reads back as the
value (`mn4`). Plain is the default because the escaped spelling, doubled at a JSON string's depth
in a committed file, is the shape a path scanner that reads escapes as path characters takes for
a UNC share - this repository's own (`tools/check-committed-pii.py`) read it so before its fix,
and scanners of that shape elsewhere still do; a timestamp was enough (`mn5`) - and a note written that way by an older plugin reads to the same values through every
reader (`mn6`). A note that does not parse is `MarkUnreadable`, naming the mark - never a value
taken from the raw text (`mn3`); the drive stops on it, and the brief says the retry reason is not
known rather than "none recorded". `RETRY_REASON_MARK` is the one `audit-lookup.py
brief` reads, the reason a `retry` was answered with. `drive-phase.py` notes only a human's
answer or a notice given once this way - an integration (`INTEGRATED`, naming the run it found the
member standing on, so the re-gate on the phase tree is any newer green, `regate_held`), a browser
follow and the bytes it found (`SHOT_FOLLOW`, with no tree: the save scrubs a machine path, and
the member's tree is git's to name again), a start whose stray paths the follower owners all
claimed (`STRAYS_SETTLED`) - never a fact a record, a gate row or git can answer. **A step
decides from what it just learned and records it, and a record that failed is a stop**: `note_mark`
returns the stop naming the mark and the refusal (or the scrub that would have changed it), every
caller returns that stop, and no caller decides by reading the note back - a commit refusal is the
decision built from the refusal just given, a review answer from the items the close just read
(`mn5`, `mn6`). A `rerun` asked while the start has no run recorded yet - its first gate still in
the background - notes nothing; the ask is held for that call alone (`FRESH_ASKED`, `measure_fresh`),
which keeps `--no-reuse` on the run it launches (`mn7`, `mn8`). **The reviewer's return is a record in the shard too**: on the task
(`REVIEWER_RECORD_FIELD`, `reviewerRecord`, once per writer round of a start, `task_reviewer_record`,
which replaces a record of an older round) and on the
phase (`PHASE_REVIEW_RECORDS_FIELD`, `reviewerRecords`, once per head,
`phase_reviewer_record`), each carrying the moment it was recorded and tagged in its
`review.return` journal row by `reviewer_record_tag`. `reviewer_return` reads the task's record
first and falls back to the file an older plugin filed for the start, holding the record to its
journal row (`reviewer_record_check`) as the writer's record is held; `phase_returns(evidence,
phaseId, phase)` - the phase is required, so no caller can read the files alone by forgetting
it - merges the phase's records with the files, a record named as its file would have been
(`phase_record_returns`), so one return has one signature wherever it was read
(`rw1`-`rw6`); given the journal's rows a phase record is held to its row as a task's is, an
edited one listed with the problem and no body (`rw7`), and `records_over` is the one rule by
which a record wins over a file under its name, on disk and in a ref alike (`rw8`). A sign-off
also reads the records in the plan copy of every other checkout sharing its evidence directory
(`audit-task.py` `_sharing_records`, `sr1`-`sr3`). The evidence
directory is handed in rather than resolved — resolving it is `_evidence_io`'s, one layer up —
so the module reaches nothing but `_output`, `_machine_paths` and `_decide` (the key the drive's
record sits under on a phase). `needs_human` is the one reading of which phase-return
answers only a human settles - a task entry's `diverges`/`cannot-tell`, `not-proved` or `flagged`,
and a phase intent of `diverges`/`cannot-tell` - shared by the driver's triage and
`audit-task.py signoff`, which refuses while one is unsettled; `phase_settlement` reads the
settlement the triage's `--answer accept` writes on the phase's sign-off record (`phase_signoff`,
`drive.signOff` in the plan) through `settlement_after` - each settled answer's key, and beside it
the signature of the return it sits in, the content the settlement binds - and `settlements` is the
union over every checkout's plan copy; a record that is not an object is a problem, never nothing
settled (`hn4`-`hn12`). `signoff_spent` is the one way the record is spent: the sign-off verb at the
verdict keeps only `LANDING_FIELDS`, and only on a phase with a branch, and the landing's stamp keeps
nothing (`hn13`). `review_head` reads the head the phase review was dispatched at off the same
record - without one, and where a review skill resolves or a task is owed its answers, the driver's
next sign-off pass reads a phase return already filed at the current head, and dispatches the
review only where none is, which the verb's remedy says with that condition (`hd29`, `hd29b`,
`hd29q`, `hd29r`; `sa1m` in `test_drive_phase.py` holds the drive's write to this reading);
`return_body`
is the one parse of a return's text, shared by the read off disk and `close-phase.py`'s read of
the branch tip. What a verdict read lives here too, because sign-off writes it and the landing
compares against it: `return_signature` is the sha256 of a return's name, body and parse problem -
never where it sits - `read_record` the `review.readReturns` rows a sign-off writes, `read_set`
their signatures or None for a verdict recording none, and `ref_phase_returns` /
`tip_phase_returns` read the returns a branch commits straight off git, the one command this
module runs (`rd1`-`rd4`). What it cannot hold: the task
id and role a caller files under are the caller's word. Cases in `tests/test__filed_returns.py`.

`described(task, phase, manifest)` gives the text the briefs and the driver read a task by. A task with its own
`description` is returned unchanged. One without it is read with the report it links - the bug its
`bugId` names (title, description, repro, expected, actual), then each finding of its phase's review
its `fixes` names (issue, resolution) - labelled with where each came from. A link with no report
text behind it is never put into that description - whether every link lost its text or only some
did - but carried on the copy's own `danglingLinks` key: `no_description` names it beside "The task
records no description." when nothing resolved, and `dangling_notice` states it after the text when
something did, so `claim_section` shows it and no clause is numbered from it or graded against it.
The copy is never written to the plan. `audit-lookup.py`'s briefs print it, and `drive-phase.py` numbers the
writer's clauses and grades a reviewer's `matches` quote against the same words (`dsc1`-`dsc7`;
`lr-*` in `test_audit_lookup.py`, `lrd1`-`lrd4` in `test_drive_phase.py`).

### `plugins/audit/scripts/manifest/_task_outputs.py`
What a task's **`outputs`** pattern may be, and what an honoured one reaches.
`files` names what a task *edits* and is enumerated, so every entry can owe a `fileIndex`
row; `outputs` names what a run *produces* — the documents it writes, the evidence rows it
appends — which cannot be enumerated before the run makes them. So it is patterns, and a
pattern is the only thing on a task that can **widen** what the plan gate allows.

**The bound is the whole feature.** `output_pattern_problem` refuses, by name, any entry
whose **first segment is not a literal directory name**: `**`, `.`, `*/x`, an absolute path,
a `~` path and anything carrying a `..` segment. Everything *under* the anchored name may be
a pattern — that is the point of the key — but the head is the segment that decides how much
of the repository the entry reaches, and an entry reaching all of it is the plan gate
switched off by a plan. `output_covers` is the matcher, segment-aware so `docs/*` is the
directory's own entries and `docs/**` is everything under it (`fnmatch` over the whole string
would let one star cross a separator and hand a reader a wider scope than they declared);
`output_problems` grades a list for a writer, and `honoured` is the **only** way to a list a
reader may act on.

**Three readers in two trees that cannot import each other**: `audit-task.py` before a write,
`_manifest_phases._walk_phases` over an entry already written, and the plan gate under
`hooks/`, which loads this file by path. Both halves live here together — two modules holding
one half each is how a pattern comes to be refused by the writer and matched by the reader.
When the hook cannot load it, it honours **no** pattern at all: an unreadable rule must make
the gate louder, never wider.

**It is not in `_manifest_vocab.py`, and that is a cost decision.** It started there. That
module's `SCHEMA_ANCHORS` comment declines to derive its enums from the schema partly because
nothing on the per-tool-call hook path loads it — a premise `mv37` walks the real import graph
to hold — and a rule the plan gate must ask spent that premise for an unrelated reason. It
sits beside `_locks` for `_locks`' argument word for word: the smaller the module a hook resolves
by path on every tool call, the better.

### `plugins/audit/scripts/manifest/_held_reading.py`
Which uncommitted change in a task's declared files **another started task holds**.
`held_reading` pairs each changed declared path with every other not-done task that has spent
an attempt — blocked or in_progress — and declares it, then releases a pairing only when the
journal and the filed returns show the bytes are the starting task's own work and no other
declarer could have written into them. Every question it cannot answer keeps the pairing
charged. The journal readers it rests on (`_status_events`, `_status_chain`, `_echoes`,
`_ran_within`, `_tree_resident`) live beside it.

**Two readers, one answer.** `start --adopt` (`audit-task.py`) refuses a path the reading
holds, and the task commit's paste-ready `--adopt` hint (`commit-task-work.py`'s `ways_past`)
leaves the same paths out of the value it prints, passing the paths it has already read as
`dirty`. Both are entry points, which may not load each other, so the reading sits in a
library both import: two readings would let the hint print a value the start refuses.

### `plugins/audit/scripts/manifest/_task_timing.py`
A task's **`timing`** record: `firstStartedAt`, which `/audit:task start` sets once and no
restart moves — `startedAt` is re-stamped on every restart, so it cannot open the task's
window — and `stages`, one entry per measured stretch (`kind`, `startedAt`, `ms`, `basis`, and
`round`/`runId` when they apply, `endedAt` for a span holding time that is not its own, `reason`
on a wait). The kinds are a closed list, `KINDS`; the schema's
`$defs/timingStage` enum states the same list, and `tests/test__task_timing.py` holds the two,
and both key sets, to agreeing. A `proof` stage is the red-first run, timed as its own
stretch so it is not left as unattributed time between the writer and the gate. The drive's own
work in its `next` calls is timed under `DRIVE_KINDS` (`_step_clock`), and the time a task waited
on the drive under `queued` and `decision`, the two `REASON_KINDS` whose stage must say what it
waited on.

**The timeline gives every millisecond of the window to one step.** `summarize` adds stages up,
which says how long each kind of work took; stages overlap (a proof launched beside the gate, a
call's span holding the steps timed inside it), so a sum cannot say where the wall time went.
`timeline` walks the window and gives each millisecond to the innermost stage covering it - the
one started latest, then ended first, then later in the record - and a millisecond no stage covers
to the unattributed row, so its rows add up to the window exactly. `phase_steps` sums the
timelines of a phase's finished tasks: per step the median, mean and total over the tasks that
recorded it and its share of the summed windows, the unattributed row, and the overhead ratio
(summed windows - summed writer) / summed writer, None with its reason when no writer was timed.

**One W3C trace per task.** `first_start` records `traceId` with the first start, a digest of
the task id and that start (`trace_id_for`); a restart writes nothing, so a task started before
the field existed keeps a record without it and derives the same id (`task_trace_id`). `traceparent` builds the header the drive hands every session it
starts for the task, so the spans Claude Code exports for a `claude -p` run, when its telemetry is
on, join one trace per task.

**One module, every writer and every reader.** `make_stage` and `append_stage` build a stage
and the record it joins, returning new values rather than editing the task; `first_start` is
the stamp the start verb writes; `run_stages` builds a recorded run's selection stage, ending
where the run starts, and its own stage, naming a missing figure as a gap rather than writing
a zero, and `append_run_stages` adds them once per run - the gate recorder and the step driver
build a run's stages through it, so the two read one length the same way; `timing_problems` is
what `_manifest_phases._walk_phases`
reports as a finding naming the task and the stage; `summarize` gives the per-kind totals,
the window from `firstStartedAt` to `completedAt`, and the remainder no stage accounts for.

**A missing source is named, never read as zero.** With no record, no first start, a `stages`
value that is not a list, a stage that fails `stage_problems` or no `completedAt`,
`summarize` lists what it lacked under `missing` and gives no window and no total; a
completion before the first start is named as no window the same way, and `is_unreadable`
tells a record whose stages could not be read from one that is readable and has no window. A
kind no stage recorded is absent from the totals rather than present at zero.

**The window runs from the first start, whatever happened between.** The first start never
moves, so a reopened task's window runs from it to the new completion, and the time the task
sat closed is inside it as unattributed time: a median of windows is time on the plan, not
time worked, for a task that was reopened.

**The window is read at its completion stamp's resolution.** `firstStartedAt` and `completedAt` are
written in whole seconds while most stages are timed in milliseconds, so stages that fit inside
the true window can sum past the stamps' difference by up to one step of the completion's
resolution. A floored start is earlier than the true one and only lengthens the window, so the
start's spelling allows nothing. `stamp_resolution_ms` reads that step off a stamp's spelling, and
`summarize` reports the completion's as `windowResolutionMs`. A sum past the difference by less
than one step is rounding: `windowMs` is read as the sum, `overrunMs` stays 0, and `windowBasis`
names the stamps' difference and the step. A whole step or more is an overrun, measured against
the stamps' difference, so the parts still add up to `windowMs` either way. A phase's aggregate
says in its own `windowBasis` how many of the summed tasks had their window read that way. Wait
stages are themselves read off whole-second stamps; their rounding is not part of this allowance.

**The schema is never looser than the Python check.** `$defs/timingStamp` is the stamp
`_usage_core.parse_ts` reads, `basis` and `runId` refuse a blank string, and `tests/test__task_timing.py`
holds each looseness refused by both readers. An integral float length (`7.0`) is the one
value no schema can refuse — JSON gives it the value of `7` — so `stage_problems` admits it
too and `summarize` sums it as an int.

**A session's length is read from the task's session record too.** `session_stages` makes a
stage of each `sessions` entry whose record held a start and a length, under its role's kind
(`SESSION_KINDS`), the entry as its basis; `summarize` counts one only when the timing record
holds no stage of that kind starting at that moment, so a session the drive also carried as a
stage counts once, and an entry with no length - a session that left no result - adds none.
`audit-status.py --section timing` reads the summary of every task with a timing record, so it
reads them too.

### `plugins/audit/scripts/manifest/_manifest_phases.py`
The **one walk** over every phase and every task, and the three checks it makes on
the way. `_walk_phases` visits each object once and returns a five-key **index**
(`phase_ids`, `task_ids`, `task_by_id`, `task_files`, `bug_links`) that every check in
`_manifest_crossrefs` then reads — naming that index is what let the walk be cut out at all.
It stays one pass on purpose: splitting it per-question would visit every task four times
and would let two of them disagree about which objects were skipped as malformed.
`joined_entry_parts(value, names_entry)` is the one reading of "several entries joined by
commas" - two or more parts, each naming an entry on its own - shared by the joined-keys gate
warning here and `audit-task.py`'s list-flag reader; `joined_tests_add_parts(value)` is its
`tests.add` reading, where each part has to be a whole entry, so a bare file name after a
described `<path>: <text>` part is that part's prose rather than a second entry. `gate_reach_gaps(asked, runs, answers)`
is the comparison `run-test-gate.py`'s gate-reach reading makes: each declared path no suite the
run carries reaches - `runs` holding the suites a whole-tree step runs beside the paths its
entries name, each suite named as handed in (`gr5`) - as `{path, why, suites}` - the reason in the affected-test derivation's
terms and the suites it selects as a list beside it, never joined into the reason; a widening's
own reason is a `cause` beside the fixed `why`, so a writer bounds the varying part alone - and a
path with no answer named as not asked rather than counted as reached. Also the
per-phase rules a schema cannot express — a parallel-run `claim` left on a finished phase,
an `area` that normalises to no tags at all, a `budgetUSD` of zero, and a phase marked done
over tasks that are not **finished** (done *or* cancelled). `stale_spelled_gates(manifest)`, run
from `_check_phase_gate`, warns about each pending task with no recorded attempt still holding
`phase-no-spelling` under a recorded `{paths}` spelling while it names a `tests.add` path or a
suite among its `files`, and names `/audit:phase settle`. It asks only the arms certain without
the derivation, which sits above this layer: a narrowing that comes from a sibling's entry or a
relating slot is `settle`'s to find, not this warning's (`wgv1`, `wgv2`). `derived_runner(derived)`
is the one reading of `meta.phaseGate.derived.runner` - the key, or None with the validator's
reason for a value blank once trimmed - which the shape check here and `derive-phase-gate.py`'s
printed line and `testGateDerived.entry` both take (`dp-runner`, `dp-runner-b`).

### `plugins/audit/scripts/manifest/_scope_companions.py`
`derive(intent, repo, lister=None)` returns `{"companions": [{path, kind, basis}], "notes": [...]}`
for the files a change cannot avoid. The intent is structured flags (`dependencies`, optional
`ecosystem`, `userStrings`, `tests` with `runner`, and the task's `files`); the paths come from
the repo. A dependency brings its nearest package manifest and the lockfile that is on disk (all of
them when more than one is, saying so; none when there is none, saying so). User-facing strings
bring every file of the one locale directory the layout shows (`messages/<tag>.json`,
`locales/<tag>/...`); two candidate directories or none add nothing. A test path for which
`_runner_collects.collects` answers `NOT_COLLECTED` brings the runner config; `COLLECTED` and
`COULD_NOT_TELL` add nothing and say which. Its cases are in
`tests/test__scope_companions.py`.

### `plugins/audit/scripts/manifest/_skill_proposals.py`
The one rule for which skills a task should name. `propose(manifest, phase, task, inventory)`
reads nothing but its arguments: the inventory is the discovery scan
(`_panel_discovery.discover`) its caller fetched, so `audit-task.py`'s add paths and
`_proposals.py`'s materialize ask the same question and get the same answer. A skill is
proposed when its name or description matches the language of a declared file's extension, a
directory word of a declared path, the tag of an area whose root holds the file, or a word of
the task's subject matching the skill's name. Plan and area defaults are never proposed, since
they resolve anyway, and a task opted out with `skills: null` is proposed nothing.

Each proposal carries `portable`, which is `_skill_places.loaded_verdict` over the scan
record, never a second check. A writer stores only the portable ones and prints the rest with
an offer to vendor them into the project's `.claude/skills/`: a skill only one home directory
holds would tie a committed plan to that machine. Its cases are in
`tests/test__skill_proposals.py`.

### `plugins/audit/scripts/manifest/_proposals.py`
The proposal lifecycle itself: the refusals in `commands/propose.md`'s own order,
the id allocation that counts live AND still-parked ids, the collision remap, the dependency
closure, `plan_for`, `run()` — which takes the index lock, applies, revalidates and writes —
and `proposal_rows`/`list_view`, the READ side.

**The read side is part of the rule.** `list` was the one verb no
script produced: `commands/propose.md` specified a table and a model rendered it from that
prose, so what a user got was whatever the model recalled — an accurate summary, and no table.
Meanwhile the panel derived its own rows in `_panel_composition`, with a `_parked_blockers`
walk answering the question `unresolved_refs` already answered. One derivation now, two
renderings: cards in the panel (`_panel_state` binds `_proposals_view` to it), a table on the
command line. `list_view` also carries `hidden` and `phaseCount`, because an empty list means
different things in a plan that has phases and one that has none, and a renderer that had to
go back to the manifest for that would be its second reader.

**Why a module and not just the script.** It was one file until the panel became a second
caller. The panel's write path sits BELOW the entry points, so a panel reaching up to a command
is an edge pointing the wrong way, and `_deps.layer_violations()` said so by name rather than
leaving it to taste. The split is the same one `check-ado-item.py` has over
`_ado_conventions.py`: a door and a rule.

**Orchestration is part of the rule.** `run()` locks, applies, revalidates and only then
writes — a caller that had to remember to lock, or to refuse a result the validator would
reject, is a second chance to get it wrong. Revalidation happens BEFORE the write, so a
manifest that would be invalid never reaches disk and a refusal leaves nothing half-applied.

**It never asks anything.** `plan_for` reports what a materialization would pull in and `run()`
refuses while the answer is undecided, because a rule that stops to interview cannot be called
from an HTTP endpoint, and a rule that guesses is worse than one that refuses.

### `plugins/audit/scripts/manifest/materialize-proposal.py`
The proposal lifecycle, as a script instead of as prose. `commands/propose.md`
specified all of it and executed it by reading itself, which was fine while that command was
the only caller. The panel can materialize and drop now, and two readings of one rule are two
answers the first time either is edited — so the rule lives here, with cases, and the command
became a thin caller.

**Plan, then execute.** `plan` writes nothing and reports exactly what would happen, including
the dependency closure. That output is what the command's confirm and the panel's dialog both
render, so a human sees what a materialization pulls in **before** anything is written. It is
also why the dependency decision is a FLAG (`--with-deps` / `--drop-edges`) rather than a
question asked inside the script: a script that stops to interview cannot be called from an
HTTP endpoint, and a rule that guesses is worse than one that refuses. Undecided is refused
and names what it is waiting on.

**The closure is dependency-first**, because materializing a phase whose blocker is still
parked writes a manifest the validator refuses. A cycle terminates rather than recursing — the
validator reports the cycle, and a diagnostic must not hang on one.

**The collision guard remaps inside the payload only.** A parked payload reserves its ids, so
normally its phase id is free; when it is not, the next free `P<n>` is allocated counting live
AND still-parked ids, and the payload's task ids and intra-payload refs move with it. An edge
pointing at a live phase is left alone: rewriting it would silently repoint real work.

**`list` prints its table here**, for the same reason the other three verbs live behind a
script: it was described in prose and rendered from prose, so nothing checked it and a user
asking for the list got a summary instead. `LIST_COLUMNS` is `propose.md`'s own column order,
measured across the header and every row at once so the columns stay columns; a proposal with no
payload renders `-` in the payload column off `hasPayload` rather than off a falsy `phaseId`;
and the empty render says which empty it is — history hidden by the default filter, and whether
there is a plan at all — because the two need different advice. `list` never takes the index
lock, which is why it does not go through `run()`.

**Drop needs a reason, revive keeps it.** `notes` is required once a proposal is dropped —
the validator enforces it rather than trusting this command's prose to have asked — and
`droppedAt` is its timestamp, the counterpart of `materializedAt`. Reviving flips `dropped`
back to `proposed` and leaves the reason as history: a revived proposal that forgot it was
ever declined has lost the only thing the archive was for. A materialized proposal cannot be
dropped, because its phase is live and the record is the history trail.

### `plugins/audit/scripts/manifest/_ado_connect.py`
Every decision `/audit:sync connect` makes on the way to a first working connector.
Four rungs, each with its own stop: which **transport** is available, which **auth path** is
in effect for this organization, what a read-only **probe** proved, and which **process** the
board runs.

**Why the feature exists.** The connector was the first thing a new person on a team touched
and the only part with no guided path — install the extension, authenticate, work out which
auth path is actually in effect, hand-write `meta.ado`, and only then discover whether any of
it worked, because the first thing that *proved* access was a `push`, which is also the first
thing that can CREATE items on somebody's real board.

**Everything arrives as an argument**, which is what puts it at the floor beside `_ado_parent`
and `_ado_conventions`. That is not tidiness: it is the only shape in which the *stopping*
rungs are reachable from a test, since each of them describes a machine that has no `az`, no
credential or no board.

**Credentials are counted, never read.** Rung 2 answers "which path" from three things that
are not secrets — whether an environment variable is SET (never its value), the Azure sign-in
`az account show` prints, and the list of organizations `az devops login` has stored a PAT for,
which is a file of organization URLs with no token in it. The plugin's own `guard-secrets-read`
hook exists to block the other move.

**And where it cannot tell, it says so.** Two auth paths can be present at once — measured on
the machine this was written on, where one organization resolved through a stored PAT and
another through the Azure sign-in at the same moment — and nothing observable from outside says
which one answered. So more than one present path is reported as ambiguous *by name* rather
than resolved by a precedence rule this module cannot verify. The fact that holds either way is
the trap the rung exists for: a board command that succeeds proves the ORGANIZATION is
reachable, never which identity reached it.

**The type is the discriminator, not the states**, and that came from measuring both lab
boards rather than reading the process documentation. The Agile board carried `User Story`
with only `New` and `Closed` in use, because no item was sitting in `Active` or `Resolved` —
so observed states are evidence and never proof, and every message built on them says which
of the two it is. `types` is a per-process table for the same reason: Basic has no `Bug` type
at all, so a proposal built from "Bug unless we saw otherwise" would configure a connector
that cannot file a bug.

**No expiry date, deliberately.** Neither transport can be asked when a credential expires — a
PAT's expiry needs the token itself or an organization-admin scope this connector never
requests — and a key holding a date nothing can supply would be printed as `null` by every
surface and read as "does not expire" by every reader. What `meta.ado.connection` records
instead is which auth PATH was in effect the last time access was proven, which is what turns
a later 401 into an expired token rather than a broken configuration.

### `plugins/audit/scripts/manifest/ado-connect.py`
The door onto `_ado_connect`, the same shape `check-ado-item.py` has over
`_ado_conventions` and for the same two reasons: a `python3 -c` one-liner naming a source path
is what `guard-secrets-read` refuses, and the rule belongs somewhere it can be tested.

**Read-only, and the write is somebody else's.** Every rung reports; nothing here edits the
manifest. Step 5 is a *plan* — set / keep / change, per key — that the orchestrator confirms
through `AskUserQuestion` and applies itself, then revalidates. A `change` row is offered and
never taken: the value already in the file may be the one a person chose against this
command's advice.

**The board call is the caller's.** `az` is never run against a board here, because the
session may be holding MCP tools this file could never call. Rung 3 grades an ENVELOPE the
caller writes after making the call it chose — `{exitCode, stderr, rows}`, one shape for
success and failure both, which is also what makes the failure branch reachable from a test.

**Two measured error shapes, and the one that misleads.** `az boards query` against a project
that does not exist says "The project specified is not found in hierarchy" — the credential
worked, the name is wrong. Against an organization that does not exist it says *"you need to
run the login command"*, identically to a genuine credential failure. So that text is graded
as one verdict naming both readings; telling somebody to log in again when their organization
name has a typo in it is the kind of wrong answer that costs an afternoon.

**`observe()` is the only part that touches the machine** — a PATH lookup, an extension list,
a sign-in read and a file of organization URLs — and it is separated from `report()` for the
testability reason above. Its suite pins that seam, so stubbing it cannot quietly become a way
of testing a path production never takes.

### `plugins/audit/scripts/manifest/check-ado-item.py`
The gate `/audit:sync push` runs an item through **before** it creates it.
`_ado_conventions` holds the rule; this is the door the orchestrator knocks on, and it is a
real command rather than a `python3 -c` one-liner for a reason that is not style: a one-liner
naming a source path is the shape `guard-secrets-read` refuses, so the check would
be blocked on exactly the machines that need it.

**A guard, not an advisory.** `SECURITY.md` splits the two — advisory paths fail open, guards
fail loud — and a work item that lands on someone's board looking foreign cannot be
un-landed. A violation is exit 1 and the caller stops. Exit 2 covers unreadable input, so a
manifest that cannot be parsed never falls through to "conforms".

**Two zeroes that must not read alike.** A board with no `meta.ado.conventions` exits 0
because there is no standard to meet, and it *says* so ("nothing was checked") rather than
printing the clean message; `--json` carries the same distinction as `hasStandard`, so a
script can tell them apart too. A caller that cannot would read an unconfigured board as a
conforming one, which is the quiet failure the whole feature exists to prevent.

**`--item` and `--fetched` are two shapes and two questions**, which is why they are
two flags and exactly one is required. `--item` grades a payload the connector is ABOUT to
create — work item type at the top level, a resolved `parent` beside it — and its exit 1
means *do not create this*. `--fetched` grades the rows `fetch-ado-items.py --out` already
wrote: items ON the board, with the type and the parent INSIDE `fields`, and its exit 1 is a
finding about cards somebody is already looking at, not a refusal of anything. That payload
used to be fed to `--item`, where `requireParent` read a top-level key the shape does not
have and refused items whose parent was in fact set, while the type-scoped rules silently
graded nothing at all — so `--item` refuses the fetched shape outright now and `--fetched`
translates it through `_ado_conventions.as_gradable_item`, which is the one place that says
which key holds what. Two further differences follow from *already created*:
`meta.ado.fields` is NOT merged on this path (that template is what a CREATE must send, and
merging it into a card the board already has would grade a fiction), and the worst outcome
across the rows wins, with a row whose work item type the payload does not carry taken as
exit 2 rather than folded into a conforming count — an ungraded row reported as clean is the
silent pass this command exists to stop.

**A `NOTE:` line travels beside the verdict and moves neither half of it.**
`requireParent` grades the parent the connector RESOLVED, and push resolves none for a bug —
it creates that card with no parent link and names no third kind to hang — so the rule is
scoped by work item type from `meta.ado.types`, and the narrowing is PRINTED rather than
applied in silence. A board asking for a parent on every card is asking for something this
connector cannot supply, which is a sentence its operator is entitled to. Exit code and
`conforms` are untouched; `--json` carries it as `parentRuleExemption`.

### `plugins/audit/scripts/manifest/_ado_drift.py`
Who wrote a linked work item **last**, and whether pushing would overwrite them.
`/audit:sync status` used to offer a difference two readings — our side is right (`push`), or
ADO is right (edit the manifest). On a board with several teams and several legitimate sources
of work items, the commonest reading is the third: somebody else moved this card after we last
touched it, and neither side is wrong.

**It needs no identity, and that is the design.** A push writes ADO first and the manifest's
`lastSyncedAt` second, so for a write of our own `System.ChangedDate <= lastSyncedAt` always
holds. The question is therefore not *who* wrote — the plugin does not know its own ADO
identity — but *whether anyone wrote after us*. `System.ChangedBy` rides along as information
for the reader, never as an input to the comparison. `DEFAULT_TOLERANCE_S` absorbs the skew
between the local clock that stamped `lastSyncedAt` and ADO's server clock that stamped
`ChangedDate`; without a margin our own write reads as somebody else's.

**Two orthogonal answers, deliberately not one enum.** `class` is about time (`local_ahead`,
`external_change`, `unknown`) and `drift` is about state. Collapsing them would let "in sync"
hide the fact that somebody else moved the card into the state we happened to want. The
manifest-status → ADO-state map is **not** reproduced here: it lives in `commands/sync.md`, so
`mapped` is an input, and omitting it makes a row say the comparison was not supplied rather
than imply agreement. `origin_of` answers the other half — a card this plugin created versus
one adopted through `pull` — which the provenance tag cannot, since `meta.ado.tag` is merged
onto every item a push touches.

### `plugins/audit/scripts/manifest/explain-ado-drift.py`
The door onto `_ado_drift`, same shape as `check-ado-item.py` over
`_ado_conventions`: a real command because the caller is orchestrator prose reaching Python
through Bash, and a `python3 -c` one-liner naming a source path is what `guard-secrets-read`
refuses.

**Not a gate, and the exit codes say why.** `check-ado-item.py` exits 1 to mean "do not create
this item". There is no refusal here: on a shared board "somebody else moved this card" is
often the normal case, so a non-zero exit would label a healthy state an error and be switched
off within a day. 0 means the question was answered, 2 means the input could not be read — a
payload that is not a list is exit 2 rather than an empty table, because a table of zero rows
reads as a clean board. The caller keeps its existing confirm gate; this only makes sure that
gate is asked with the truth in hand.

### `plugins/audit/scripts/manifest/_ado_fetch.py`
Reading the linked side of a board in **one query per chunk**, with a bound on each.
`sync.md` step 3 said "batch-fetch the ADO side" and then named `az boards work-item show`,
which takes a single `--id` and rejects a comma list. An instruction that asks for a batch and
names a per-item command cannot be obeyed, so the run looped — one CLI start-up per linked
item. Measured on the lab board, that loop cost roughly half a second an item where one
`az boards query` answered for all of them in about the time of a single `show`: a per-item
constant against a per-call one, so the gap only widens.

**Three things a paragraph cannot be held to.** The chunk size, the field list and the time
bound are values here, with cases against them, because the defect being fixed *was* a prose
instruction nothing could check. `FIELDS` is a contract and lives here only — `az boards query`
returns exactly the fields the `SELECT` names, so a field dropped from it comes back absent and
reads as *the board does not have one*; both documents point at this tuple rather than
restating it.

**The ceiling is on the WIQL text, not on a count of ids**, which is why `DEFAULT_CHUNK` is an
operating point and `WIQL_MAX_CHARS` is the invariant: a chunk sized at the boundary starts
refusing the day the board's ids grow a digit, so `oversized_queries()` measures the text every
time. `run_chunk` returns a named status and never a bare list, because "the board returned no
rows" and "the board did not answer" are different answers and only the first is safe to act
on — a hang says nothing at all, which is worse than a failure.

### `plugins/audit/scripts/manifest/fetch-ado-items.py`
The door onto `_ado_fetch`, same shape as `explain-ado-drift.py` over `_ado_drift`: a
real command because the caller is orchestrator prose reaching Python through Bash, and a
`python3 -c` one-liner naming a source path is what `guard-secrets-read` refuses.

**A gate, unlike `explain-ado-drift.py`.** That command exits 0 whatever the answer, because on
a shared board "somebody else moved this card" is the normal case. Here exit 1 means at least
one chunk did not answer and **the payload is partial** — it names the ids it has no news about,
and a diff or a push taken from it would read an absent row as an unchanged one. Exit 2 is a
manifest that could not be read or a missing `meta.ado`. It reads the manifest through
`_manifest_io.load_manifest`, so a sharded manifest's phase-held links are planned for like any
other; `--dry-run` prints the queries without spending a call, and exits 1 when a chunk would be
refused, because finding that out before the calls is the point of printing the plan.

### `plugins/audit/scripts/manifest/read-ado-links.py`
The **manifest** side of the question `fetch-ado-items.py` asks the board: which
items carry an `ado` link, and what ADO state each one's status means. It calls no board at
all, and it exists because `/audit:sync` was telling the orchestrator to do both halves by
hand, in prose, and prose got both wrong on a real board.

**The read has to be the loader's.** "Resolve and read the manifest" plus "count linked vs
unlinked" describes a `json.load` of `manifestPath`, and on the sharded layout that file is an
index whose phases are stubs — so the phases' links and every task's link are invisible and
come back counted as *unlinked*. Nothing errors; the number is simply smaller. The same walk
`fetch-ado-items.py` uses (`_ado_drift.link_inventory`) decides what "linked" means here, so
the two cannot come to disagree, and this module adds only the half that walk deliberately
does not carry: the item's status.

**The `stateMap` translation is code now, and this file owns the table.** It used to live in
`commands/sync.md`, which meant a reader had to apply it — and `status` step 3 was never told
to, so every drift row read `state not compared (no mapped state supplied)`. That is worse
than an incomplete table: `_ado_drift.summarize()` counts an overwrite only for a row whose
state differs, so an unstamped payload reports `0 would overwrite a change made after our
last sync` — the one number the push confirm gate exists for — on a board where the answer
was never computed. The command file now names this door and states no map of its own.

**The bug status is `_manifest_io.effective_bug_status`**, which is the half no prose reader
would have applied: a bug with a materialized fix task that is done reads `fixed` while its
stored `status` still says `open`, and a human `wontfix` beats that derivation. Translating
the stored value would map a fixed bug to `New` and then report the board's `Resolved` card
as ours to overwrite. Each row prints which of the two answered it, and a derived status is
named under the table rather than left looking like a typo.

**One card claimed twice is a tie it refuses to break.** Nothing anywhere requires a
work-item id to be claimed once — `check_ado_meta` grades the shape of an `ado` link and
never the uniqueness of its target, so an import that adopts a card somebody had already
linked by hand produces two claimants for one id. Where they mean the same state the
entry is stamped and the duplicate is still named; where they do not, the entry is left
UNSTAMPED with both claimants printed, because stamping whichever the walk reached first
would push one item's status onto a card the other one owns, out of a table that reads as
ordinary. Both invocations report it, and the count is printed at zero.

**A gate in one direction only.** Exit 1 is a `--items` payload with entries in it of which
not one could be given a state — every reading downstream then has no basis, including that
overwrite count. An EMPTY payload is exit 0 with its zeros printed: nothing was asked about,
which is a different answer from nothing could be answered. `--items` without `--out` is a
usage error rather than a preview, because a run that reported a translation and wrote no
file is one forgotten flag away from the unstamped payload reaching the drift door.

### `plugins/audit/scripts/manifest/_ado_conventions.py`
`meta.ado.conventions` — what a work item must look like to **belong** on a board.
The connector could always write a *correct* work item and could not write a *conforming*
one, and the difference only shows on a board that has a standard: measured 2026-08-19
against a real one, whose own script enforces a description skeleton, a mandatory "Done
when", acceptance criteria on stories, tags from a closed vocabulary, and a parent. Items
without those are mechanically right and visibly foreign.

**Why this is Python and not prose in `commands/sync.md`.** The connector's writing side is
orchestrator prose driving MCP calls, which no selftest reaches — precisely how the gap
survived a live ADO gate against two empty throwaway projects. A rule in prose is a rule
held in memory; here it is a function with cases, so `conformance_violations` can be proven
red. The only thing left unproven is whether the prose *calls* it, which `/audit:doctor` can
see after the fact, because a non-conforming item on the board is evidence a check was
skipped.

Both halves live here on purpose: `check_conventions_config` grades the block someone wrote
(wrong **types** are findings, unknown **keys** are did-you-mean warnings, the line
`_manifest_ado` draws), and `conformance_violations` grades an item against it. Splitting
them would put the shape and its use in two places that could disagree. An absent block
means the board has no standard and every item conforms — not "could not check", but "there
is nothing to check".

**`tagVocabulary`'s `"*"` is a key like any other and its list restricts.** It was read for
its PRESENCE alone, so a board that wrote out which bare tags it allows got no restriction
and no warning, while the config half validated those entries as strings nothing ever
consulted — the code did not do what its own schema said. The one asymmetry is deliberate:
an empty list under a real prefix admits no value, while `{"*": []}` admits any bare tag.
That is the spelling the schema and `docs/ado-connector.md` already publish for a free-form
board, so reading it the other way would change the meaning of a manifest somebody already
wrote, which is a major release rather than a fix.

### `plugins/audit/scripts/manifest/_ado_fields.py`
`meta.ado.fields` — what this project **supplies** to a governed board's fields, and
the half `_ado_conventions` could not be. That module grades a payload and can only *refuse*;
the connector's create payload is title, description, state, area, iteration, tags and a parent
link, so on a board whose Task really owes an Activity and an Original Estimate the honest
`conventions` block gated out every CREATE and the block that let a push through was a
deliberately weakened description of the board. The gate could only refuse and the connector
could not supply, so on exactly the boards the feature was designed for nothing could be
created. A template keyed by work item type NAME — the same vocabulary `types.{bug,task,pbi}`
resolve to — is merged into the payload **before** the conformance check, so the board states
what it requires, the manifest states what this project supplies, and the gate grades the
result.

**A collision is refused at validation, not warned about at push.** A template may not name a
field the connector itself maps: winning over one would make `commands/sync.md`'s mapping table
a lie, and losing to one would make the config a lie. A config that cannot do what it says is
better caught when it is written than when it is pushed, and there is no case in which the
setting could quietly start working later. `Microsoft.VSTS.Scheduling.RemainingWork` is the one
deliberate carve-out: the connector writes it at DONE via `onComplete`, never at create, and a
board that requires it at create is the case this module exists for — so it is a warning about
a *second moment*, not a refusal.

**A read-only field is refused rather than attempted, because attempting it can look like it
worked.** Measured 2026-08-24 against the lab board: `--fields System.BoardColumn=…` refuses
out loud (`TF401326`), while `--fields System.Parent=<id>` creates the item, reports success,
and leaves no parent and no relation. "Attempt it and report what ADO said" would report a
create that worked. The same session established that ADO resolves a field's DISPLAY name as
readily as its reference name, which is why both tables here carry both spellings and compare
whole strings — a last-segment rule would refuse a legitimate `Custom.Severity`.

**Values are literals and there is no substitution language.** The fields carrying manifest
data are exactly the ones a template may not name, so a placeholder could only write manifest
data into a field the connector does not map — a change to the mapping table, not something a
config key invents. It would also force every literal to grow a brace escape and every value to
become a string, when an estimate has to stay a number. A value that *looks* like a placeholder
is warned about, because writing those characters onto a board is visible garbage.

### `plugins/audit/scripts/manifest/_ado_parent.py`
Where **one** audit item hangs on somebody else's board, and whether that place can be true.
`meta.ado.parentWorkItem` is a single integer for the whole manifest, so every phase
an audit creates was forced under one Feature — the plugin overriding a product owner's decision
about where work belongs. A phase (and a task, when `phaseWorkItems` is false) may now declare its
own `adoParent`, and that key becomes the fallback it always described itself as. Nothing is
deprecated and nothing warns about it: "all of this audit hangs under Feature X" is a real intent,
and a warning on a key that is still the right answer teaches people to skip warnings.

**Three states, and the third is the whole point.** Absent falls through to the fallback —
byte-identical to the behaviour before the key existed, which is what `ap20` pins. An object names
a work item and carries the basis beside the id (`type`, `title`, `source`, `observedAt`). An
explicit `null` hangs under nothing *even when the fallback is set*, which is what makes
uncategorised a **declared** outcome rather than an accident. The same shape `meta.ado.tag` and
every `stateMap` value already read.

**Why a layer below the validator's pieces, and why everything arrives as an argument.**
`_manifest_crossrefs` and `_manifest_ado` are layer-mates, so neither can import the other while
both need the same answer — as do the `resolve-ado-parent.py` entry point and the panel after it. A second expression of "which
parent" would *be* a second parent. It is also why the module owns its own unknown-key loop:
`_manifest_vocab` is a layer-mate, and `ap9` pins the two loops to one answer rather than a comment
claiming they agree.

**Two surfaces, and they are allowed to disagree.** `hierarchy_violations()` returns `refusals`
(every link the connector must not create) alongside `findings`/`warnings` (how a *manifest* is
graded), and the two are computed in one place so no call site re-derives a severity. A loop an
authored `adoParent` puts there is a finding; a loop reachable through `meta.ado.parentWorkItem`
alone is a warning and the manifest still validates — that key predates the feature, and
`COMPATIBILITY.md` promises a file which validates keeps validating for the whole major line.
The push refuses both, identically, because a `validate-manifest.py` question and a
`resolve-ado-parent.py` question are not the same question. The split reads the whole **loop**
rather than the row being graded, and that is not fussiness: with `phaseWorkItems` on a task
inherits its parent from its phase, so a loop created entirely by the old single `parentWorkItem`
contains a `phase`-sourced task, and a per-row test would fail a manifest its author never touched.

**Three tiers, and only the first is free.** Tier A is structural and offline — an item under
itself, or under something this manifest already hangs under it — so it always has a basis and it
*refuses the create*. It is also the tier that earns its keep: ADO does **not** check an API-created parent
link against the process hierarchy, and a Product Backlog Item whose `System.Parent` is its own
Task exists on a live board right now. Tier B reads `meta.ado.hierarchy`, this project's own
backlog ranks: an inverted pair is refused, an **equal** pair is a note and never a refusal (a Bug
under a PBI is rank 2 under rank 2 wherever `bugsBehavior` is `asRequirements`, and a checker that
refuses a deliberate arrangement gets switched off), and with no cache every link reports `not
verified` while the create proceeds. Tier C is the server's answer, and it degrades **per item**
like the existing invalid-state fallback — never an aborted batch.

**The ranks are asked, never shipped.** The payload that ranks Task under Product Backlog Item
under Feature under Epic also carries `bugsBehavior`, and neither measured project's type list
names a bug at all — that field is the only thing placing it. The same organization runs one
project at `asRequirements` and another at `asTasks`, so a table shipped here would be wrong on the
second board and confidently so.

**The rank has a source and the name had none.** `levels_from_backlog_config()` takes the
bug rung's rank off `bugsBehavior` and its NAME off `bug_type(ado)`, i.e. `meta.ado.types.bug` —
the same derivation `inventory()` stamps a bug row with, so the ladder key and the row graded
against it cannot be two spellings. A literal there filed the rank under a name no work item
carries on a board that renamed the type, and every bug on the most governed kind of board came
back `not verified`. `resolve-ado-parent.py --hierarchy-from` is the door that reaches it: the
function had no caller at all while three documents carried the rule instead.

### `plugins/audit/scripts/manifest/resolve-ado-parent.py`
The door onto `_ado_parent`, same shape as `check-ado-item.py` over `_ado_conventions`:
a real command because the caller is orchestrator prose reaching Python through Bash, and a
`python3 -c` one-liner naming a source path is what `guard-secrets-read` refuses.

**A gate, unlike `explain-ado-drift.py`.** Exit 1 means "do not create these parent links", and
that is the right severity here where it is not there: "somebody else moved this card" is a
difference of opinion between two teams, while a loop is a link nothing can build. Exit 2 is
unreadable input, an unknown flag, or a scope naming nothing — **never** 1, because saying "this
does not belong" about something we could not read is the confident wrong answer, and "resolved:
nothing" about an id that does not exist reads exactly like a healthy plan.

**Exit 0 includes "no parent anywhere."** Uncategorised work is an answer and a create, not an
error; `conventions.requireParent` is the board saying otherwise and is graded where the whole
plan can be seen.

**`--hierarchy-from <payload|->` is the same door one question over: it BUILDS the ladder the rest
of the file reads.** `/audit:sync parents` fetches the project's `backlogconfiguration` and used to
assemble `meta.ado.hierarchy` from prose, so the rule for placing the bug rung was written out in
`commands/sync.md`, `reference/tracker-sync.md` and `docs/ado-connector.md` — and moved under all
three when the name stopped being a literal. The mode prints the block whole, `fetchedAt`
included, so a caller copies an answer instead of following a recipe; the manifest stays the first
argument because `meta.ado.types.bug` is where the bug rung's name comes from. Exit 2 covers both
an unreadable payload and one that ranks no backlog level, and it prints nothing on stdout in
either case: an empty ladder cached as evidence reads as a project that ranks nothing, which is
the shape that turns tier B off while looking like a basis. The item flags are **refused** beside
it rather than ignored — `--phase` cannot narrow a question about the project, and a flag that is
silently accepted leaves the caller believing it applied.

**The hierarchy is computed over the whole plan; the verdict is scoped.** A loop is a property of
the graph and not of the item you asked about, so `--phase P3` still finds one that leaves P3 —
and the refusals outside the scope are counted and named rather than dropped, without changing the
exit code. The narrowing happens once, in `scope_result()`: the printed refusals and the exit code
came from two separate walks while this file was being written, which is exactly the shape that
lets a command exit 1 over something it never printed.

### `plugins/audit/scripts/manifest/_ado_tracked.py`
Whether one audit item belongs on the shared board **at all** — the question one step
before `_ado_parent`'s. `/audit:sync status` could not tell **deliberately untracked** from
**drift**: a phase nobody ever intended to put on Azure DevOps reported as `unlinked` on every run,
for ever, so the drift lens grew one permanent false positive per such phase — and a lens carrying
permanent rows stops being read, which costs it the real drift it exists to catch. `phase.ado`
could not carry the intention either, and that is a fact about the field: `ado` is an `adoLink`
that *sync writes*, so declaring an intention there would be authoring into a record.
`phases[].adoTracked` is the authored sibling, exactly as `adoParent` is.

**Absent means tracked**, which is what makes the key shippable: a plan that never sets it resolves
precisely as it did before the key existed, and `at3` is the case that fails if that ever stops
being true. `false` is deliberately off the board; `true` is the same answer said out loud.

**A task inherits under both settings of `phaseWorkItems`, and the two are not one rule wearing two
hats.** With phase work items on the inheritance is *forced* — a task hangs under its phase's work
item and an untracked phase has none. With them off the task would get a work item of its own, so
mechanics decide nothing: the phase is the unit an operator chose to keep off the board, and
honouring that at the phase while pushing its tasks anyway puts the same work on the same board
under another name. The answer is the same, the **basis** is not, and the basis is the half a
reader has to check.

**A bug is not answered, rather than answered `tracked`.** Bugs are owned by no phase, so there is
nothing to inherit, and `bug.ado` is usually written by a *pull* off somebody else's board —
calling that tracked would be the plugin claiming a card it never created. So `tracked` is
**three-valued**: `True`, `False`, and `None` for "no basis to answer", with `is_tracked()` /
`is_untracked()` named so no caller decides for itself what a falsy `None` meant. A truthiness read
files an unanswered item as deliberately untracked, which is the exact collapse the feature undoes.

**Why a layer below the validator's pieces, and why the manifest arrives assembled.**
`_ado_parent`'s argument exactly: the push plan, the status lens, the validator's neighbours a
layer above it and the `resolve-ado-tracked.py` entry point all need the same answer, and two of
those are layer-mates that cannot import each other. Reading the file here would mean importing
`_manifest_io`, a layer-mate, and would push the module up beside the validator's neighbours,
where half its consumers could not reach it.

**And it detects the un-assembled sharded index rather than trusting its caller.** In the sharded
layout the file at `manifestPath` is an *index* whose phases are stubs, while `adoTracked` and
`tasks` both live in the shard body — so a caller reaching for `json.load` sees no declaration on
any phase and no task at all, and reports a deliberately internal plan as **tracked, by default**,
on the layout parallel worktrees use. A phase still carrying a `shard` key is therefore not
resolved: it is reported unanswered, naming the shard and the loader, because a stub is a missing
basis and a missing basis is the thing to say. `at31` is that case and `at33` is its second
direction.

### `plugins/audit/scripts/manifest/resolve-ado-tracked.py`
The door onto `_ado_tracked`, same shape as `resolve-ado-parent.py` over `_ado_parent`: a
real command because the caller is orchestrator prose reaching Python through Bash, and a
`python3 -c` one-liner naming a source path is what `guard-secrets-read` refuses. It renders a
human block and `--json`, and `--all` is the default because the push plan needs the whole picture
and a command whose default answers about nothing is one people forget to scope.

**Not a gate, and the missing exit code is the load-bearing one.** `resolve-ado-parent.py` exits 1
because a hierarchy violation is a link nothing can build. "This phase is not on the board" is a
normal state somebody authored on purpose, so **exit 1 is not in this command's vocabulary at
all** — `rt60` asserts that over every run the suite makes, collected as they happen rather than
over the fixtures somebody remembered to list. Exit 0 includes *"nothing is tracked"*, and that
answer gets its own closing sentence rather than the ordinary OK line: a success line that reads
the same whether every phase was planned or none is the shape that gets believed on the wrong day.
Exit 2 is unreadable input, an unknown flag, or a scope naming nothing — "tracked: nothing" about
an id that does not exist reads exactly like a plan somebody keeps deliberately internal, which is
the one confusion this feature exists to end.

**Every count prints at zero**, the bug line included, because a count that appears only when it is
non-zero cannot be told from a count nobody took. A scoped run also prints what it did *not* ask
about, and carries both tallies in `--json` (`counts` for the scope, `manifestCounts` for the
file): a consumer given only the first cannot tell a manifest that tracks nothing from a scope that
happens to contain nothing tracked.

**It loads through `_manifest_io`, which is the half the rules cannot do from the floor.** `rt40`
pins that end to end on a real index-plus-shard fixture, and `rt41` asserts off the *file* that the
index carries neither the declaration nor a task — two computations, so the pair is a result rather
than a value compared with itself.

### `plugins/audit/scripts/manifest/_manifest_ado.py`
`meta.ado` — the Azure DevOps connector's config, checked offline. **ONE front
door**: `validate()` calls `check_ado_meta` for the manifest and the panel's `write_ado`
(PUT `/api/ado`) calls it for a candidate save, so the CLI and the panel cannot disagree
about what a valid connector config is. Wrong **types** are findings (a config that would be
misread); unknown **keys** are did-you-mean warnings — `statemap` configuring nothing is
exactly the silence worth naming, and a typo'd `stateMap` status key silently never fires.
`identityMap` is advisory in use and structural in shape; a duplicate target is only a
warning, because one person can legitimately hold two ledger identities.

### `plugins/audit/scripts/manifest/_manifest_typos.py`
The **did-you-mean** detectors: a model id or a skill name used exactly **once**
while a near-miss neighbour is used often. Warnings only, `findings` always empty — a near
miss is a guess about intent, not a structural defect. A spelling used twice is an
established choice and is never flagged, which is what keeps this off two models a project
picked on purpose. The window is one slip for a model id and two only for skill names of 6+
characters, because on short names two edits turn one real name into another. Deliberately
**intra-manifest**: whether a model exists or a skill is installed is the panel's question,
since it has the rate table and the discovery inventory in hand and this validator has
neither. `_check_skills` is gated on `_skills_in_use`, so a manifest that never touches the
feature gets zero new lines.

### `plugins/audit/scripts/manifest/_manifest_crossrefs.py`
Every question about how one part of the manifest **refers** to another: unique
ids across the one phase/task/bug namespace, `blockedBy`/`dependsOn` resolution, dependency
cycles, `fileIndex` integrity in **both** directions, the reciprocal `bug ↔ task` link,
parked `proposals[]` (reserved ids, staged refs, the `materializedAs`/status pair), and a
stored phase or bug value its derivation answers differently (`_check_derived`, one warning
per record in the `<kind> <id>: <body>` shape with an id-free body naming `SETTLE_COMMAND`, so
`_warning_groups.collapse` prints a stale plan as a count per kind of move). Each takes the index `_manifest_phases` produced, the manifest,
or both, and returns its own `(findings, warnings)` — no accumulator shared, no order depended
on, so a case can call any of them with a hand-built argument and no file anywhere near it.

### `plugins/audit/scripts/manifest/_warning_groups.py`
The **shape** a repeated warning prints in, and the reason it is not inside the rule
that produced it. On a real plan the unresolved-skills advisory printed one line per task —
every mutating command, every run — and what it cost was not the verbosity but the signal
those lines buried: a priority warning naming a phase that waits on work nobody has done sat
inside the block, unread. `validate()` has no notion of a repeated finding at all, so every
per-item rule has this latent; repairing it where the lines are rendered covers the next one.

Two warnings are **one finding** when the text after their locator is equal byte for byte —
which needed no change to what a warning carries, because a warning is already
`"<kind> <ident>: <body>"` wherever it names an item and `locator()` round-trips. Equality is
the conservative reading: a differing parenthetical basis keeps its own line, since the basis
is half of what the reader acts on. What the string could *not* decide is which phase a task
belongs to — `P0.1` implies `P0` only by a convention the validator merely warns about — so
the owner is read from `_manifest_io.iter_tasks`, and a caller with no manifest degrades to
naming items rather than to guessing.

A group of one renders its original line verbatim. Above `NAMED_MAX` the line names the
owning phases and the command that names every id; findings are deliberately **not** collapsed
(they stop the command and are read one at a time, and their count already has a line that
prints it). Groups render in first-occurrence order, so two runs over one file print the same
bytes.

### `plugins/audit/scripts/manifest/validate-manifest.py`
The command over those rules, and nothing else: read the file, print `WARNING:`/`FINDING:`
lines, choose the exit code. Exit 0 clean (warnings allowed) / 1 findings / 2
usage-or-unreadable. It re-exports exactly one name (`validate`), and a case fails if a
second one creeps back. Warnings go through `_warning_groups` on the way out, so a rule that
fires once per task prints one line naming the count and the phases; `--verbose` prints them
one per item and is the flag every elided line names. Findings are printed as they come — see
that module for why they are not grouped. The `OK:` tail keeps counting WARNINGS and not
lines, because the two are meant to differ and the collapsed line says its own size aloud.
Two warnings are asked here rather than by `validate()`, because the assembled manifest has
already lost what they are about: an index-only field in a shard body
(`_manifest_io.index_only_in_bodies`) and an index stub whose mirrored key has fallen behind
its shard (`_manifest_io.stale_stubs`). The second, like `_manifest_crossrefs._check_derived`'s
stored-against-derived warning, names `audit-task.py settle` - a warning and never a finding,
because every plan written before the verbs stored derived values carries some.
`--strict` moves every line the published schema raised (`rules.schema.*` from the whole-plan
check, `crossrefs.bugs.schema-*` from the bug values) from the warnings to the findings, so the
command rejects exactly where `ajv` rejects - the reading `COMPATIBILITY.md` announces for 4.0.0.
A plan file that writes a key twice is asked before the plan is loaded
(`_manifest_io.written_twice`): each key, in the index and in every shard, at any depth, is one
`FINDING:` naming its file and JSON pointer, and the command exits 1 without validating a copy -
every other reader stops at the first, and the hand step that clears the file needs them all.

### `plugins/audit/scripts/status/_status_facts.py`
What the manifest SAYS, as a machine-readable answer — the half of status that
nobody prints: `rollup`, `ready_tasks`, `unmet_refs`, `_status_index`, the submodule
preflight (`parse_gitmodules`, `submodule_conflicts`), the high-severity vocabulary, the
test-evidence vocabulary (`NO_SIGN_OFF_EVIDENCE`, `evidence_status`, `evidence_rows`,
`test_evidence_summary` — which words cannot sign work off, spelled as a positive set so a
member the enum gains later is reported rather than folded into `failed`), and
the gate (`CONDITIONS`, `DEFAULT_GATE`, `evaluate_gate`, `budget_breaches`). Pure dict→dict
throughout: nothing here opens a file or runs a process, which is what lets three modules
share it — `_panel_state` (rollup), `audit-doctor` (submodules) and `render-report`
(the gate verdict) each used to load `audit-status.py` for it, three of the edges
`KNOWN_LAYER_DEBT` then carried. `usage_summary` and `discovery_block` do read the world, so they
stayed with the command. `live_view`, `row_copies` and `ready_counts` are the pure half of
reading a phase in flight elsewhere: `_live_copy` reads the copies, and these lay them over the
plan and name each row's copy, the same way for every surface that shows one. `rollup`'s `trail`
(the verdicts `_commit_trail.plan_verdicts` read at each done task's commit, handed in for the
same reason as `usage`) lets a done task's evidence row read its word from its commit's trailers;
`trail_verdict` decides when it is read, and each row's `source` says which record it came from
(`trailers` or `testEvidence`). `rollup`'s `unreadable` (the run-record read's
`unreadableRecords`, handed in the same way) makes `evidence_row` the one door a tests word
comes through: a subject whose own `lastRun` cannot be read gets the read's word `unreadable`,
`source` `unreadableRecords` and the record's `file`, `field` and `why`, over both the commit's
word and the pointer's; `test_evidence_summary` lists it in `failing`, and `unevidenced` under
`unreadable`, so `failing-tests` and `no-test-evidence` both trip on it. A caller passing none
(the panel and the report today) rolls up as before.
`task_timing`, `phase_timing` and `timing_rollup` read a task's `timing` record through
`_task_timing.summarize` and sum it per phase over the DONE tasks that have a window, so the
stage figures less the overrun plus the unattributed share are the summed windows. The rollup
also carries `timelines`, `_task_timing.timeline` of every timed task, and `phaseSteps`,
`_task_timing.phase_steps` over the timelines of the tasks a phase's line sums. Cancelling
stamps `completedAt`, so a cancelled task that was started has a window; it is left out with
every other unsummed task, each named under `leftOut` with its reason (cancelled, not
finished, not readable, no window) — a done task's reason in the words its `time` cell prints
(`tt15`, `tt16`). `rollup` carries the result under `timing` only when a task holds a
record.

### `plugins/audit/scripts/status/_live_copy.py`
Which copy holds a phase in flight live: a phase run under a lock, or worked on in
a linked worktree whose branch is not merged here, is read from that worktree's file -
uncommitted edits included - or from its branch's committed copy, and each read names the
copy it came from. `/audit:status`, the panel and the rendered report all show such a phase,
so the reader (`in_flight`, `flight_for`, `live_reads`) lives here and nowhere else, and
`_status_facts.live_view` is its pure half: it lays the reads over the plan and returns the
copy note for each row. A layer above `_scoped_commit`, because it asks git through it;
`audit-status`, `render-report` and `panel-server` import it, and `_panel_state`, a layer below
it, takes it as `build_state(live=...)` from the server. What certifies stays on this checkout's
own plan on every surface: the gate, the bug counts and the bug table.

### `plugins/audit/scripts/status/audit-status.py` (v0.5.0)
Headless rollup + CI gate, stdlib-only; the facts come from `_status_facts`, the manifest
rules from `_manifest_rules`, both by plain import. `--json` prints the machine-readable
summary (phases done/total, tasks/bugs by
status, ready-task list mirroring /audit's readiness rule); `--gate` exits 1 on tripped
conditions — default `invalid,open-high-bugs,blocked-tasks`, tunable with `--fail-on`
(also `open-bugs`, `in-progress` for release freezes, and `failing-tests` /
`no-test-evidence` over the manifest's `testEvidence` pointers — both opt-in, because a
plan that has never recorded a run must not start failing builds on upgrade, and both
read phases as well as tasks). `--gate --ci-job` is the CI job's own status step, and only
there do `open-high-bugs` and `open-bugs` set aside the bugs the CI cadence filed
(`_status_facts.gate_set_aside`, read off the mark `CI_BUG_REPORTER`): a run counting them
would be red on CI's earlier verdict. The cadence no longer files such a bug - a red run is the
phase's `ci.red` record, which no status gate reads (`full-gate.py`, below) - so the mark is found
only on bugs an earlier release filed, and every other gate still counts those; the flag is refused beside `--task` and without `--gate`,
and `tools/verify.sh` passes it when `CI=true`. The human render carries the same words in a `tests`
column, which — like the report's optional columns — is drawn only when a task in view
has recorded a run, so an unchanged plan renders exactly as it did before. The run-record read
(`unreadable_records_block`) runs before the rollup and is handed to it, so the table cell, the
phase head line, `--json` and the gate read one answer: a subject whose own record cannot be
read prints `unreadable`, never its pointer's word, `--short` carries the banner the full view
opens with, and `failing-tests` ends on the read's own sentence. The validator and the doctor
still name such a record as a warning, so the default gate is unchanged. A `time` column
follows the same rule for a task's timing record: its window, in hours or days once past an
hour (`_fmt.wall_duration`; `_fmt.human_duration` keeps its output for every other
caller), `-` for no record, `open` for a record with no completion, `no window` for a record
with no first start or a completion before it, `not readable` for stages that cannot be read
(`_task_timing.is_unreadable`); the phase head adds the median window and the split by stage
over the phase's done tasks with the unattributed share, and the JSON names every task it
left out under `leftOut` (cancelled, not finished, not readable, no window). `--timeline <id>`
prints the rollup's timeline for a task - each stage with its start, end, held and recorded length
and a wait's reason, then the held time per step and the unattributed row, then the task's last
recorded gate run per step - its length, the sweep's longest files and `GATE_BLOCKS_SHOWN` longest
blocks (`gate_time_lines`, `tl5`) - or, for a phase, its
`phaseSteps` summary and one line per timed task; it is a human render, refused beside `--json`,
`--gate` and `--short`. `--gate` reads no timing
figure, only the validator's verdict on the record: a malformed record is a finding, so the
default `invalid` condition can trip on it.
The line that flags a resumable phase is followed by what the run
left on the plan: the phase's `drive.stop` and each in-progress task's stop note for the start it
holds now, read off the plan alone.
`--submodules <.gitmodules> [--git-root
<prefix>]` (v0.6.2) is the submodule preflight guard — exit 1 when any `task.files` entry lives
inside a git submodule (which the parent repo cannot stage/commit). Exit 0/1/2. `--selftest`
. Its `<manifest>` positional is optional, resolved the same way as every other first-contact
command: `_manifest_io.resolve_manifest` against the argument, else the config's `manifestPath`,
else `docs/audit/audit-plan.json`.

### `plugins/audit/scripts/status/audit-doctor.py`
`/audit:doctor`'s "is this working?" diagnostics — every check reuses an existing
implementation (`_config_rules.validate_config`, `_manifest_rules.validate`,
`_status_facts.submodule_conflicts`, `usage_ledger.find_ledger_dir`) rather than
reimplementing it, so a rule never means one thing here and another at the gate. It is
read-only by construction: it never writes, never takes a lock, and for `buildCommands`
resolves whether the named executable exists rather than running it. Output classes match the
rest of the plugin (OK/WARNING/FINDING); exit 0 healthy, 1 findings, 2 usage error.

It was 1,456 lines and is a fraction of that - `wc -l` on it says how much - because the
checks shared one file for the single reason that `diagnose()` calls every one of them. What
is left here is the thing that could not go into a piece: the ORDER (`check_config` produces
the `cfg`/`cfg_mod` pair, `check_git` the git root, `check_manifest` the manifest — ten of
the checks after them take those as arguments), plus `render()` and `main()`, because a
report's order and its rendering are one subject. Every name the six modules hold is
re-exported here as a module-level alias, so the suite and the command both keep spelling
one import.

### `plugins/audit/scripts/status/_doctor_report.py`
The piece all six check modules sit on, and the only one with no check in it: the `Report`
collector (rows of level/check/detail/fix, plus `counts()` and `exit_code()`), the `_load`
wrapper every check reaches a sibling or a hook through, and the two constants two modules
each read (`LAUNCHER_INTERPRETERS`, `RECENT_DAYS`). It imports `_loader` and nothing
else, which is what lets every check module above it share it. `_load` fixes
`cache=False` on purpose: `tests/test_audit_doctor.py` re-`diagnose()`s ONE fixture it mutates
between calls, in one process, and a cached module would be indistinguishable from a
regression. Sharing the wrapper across files is also why `_deps._borrowed_wrapper_names`
exists: the wrapper is defined here and the `.py` literals are spelled in the six callers, so
without it a dozen real runtime edges would be invisible to the layer lint.

### `plugins/audit/scripts/status/_doctor_setup.py`
The checks everything else stands on: which interpreter `py-launch.sh` will resolve, the
git root the orchestrator will run git against, whether the config parses and validates and
which plan-gate tier it produces, whether the manifest assembles and validates, whether a
sharded layout's shards are intact (the assertion that moved out of `ci.yml` so CI and this
command call one implementation), and whether any `task.files` entry lives inside a submodule
the parent repo cannot stage. A layer above `_manifest_rules`, which is what sets it.

**`plugin_integrity` asks a marketplace-cache install too.** A copy Claude Code installed into
its plugin cache is a plain directory, not a clone, so the checkout question has no answer
there — and the row used to warn on every such install that nothing recorded what it should
contain. Something does: `installed_plugins.json` records the `gitCommitSha` the copy was made
from and `known_marketplaces.json` names the marketplace clone that holds it (both read through
`_claude_home`, fail-open, and the row says they are undocumented). `cache_integrity` compares
every file `git archive` of that commit publishes under the plugin's directory with the cache
copy, byte for byte, and names each file that differs or is missing. A file the cache holds and
the commit does not publish is not compared - there is nothing to compare it with - and it is not
harmless: `__pycache__/*.pyc` beside a published `.py` is what Python executes when its recorded
source size and mtime match. So every such file under `hooks/` and `scripts/` is named in the row
as an extra, beside a verdict that stays about the published files. Bytecode is counted instead
of named only when BOTH halves check out: its header records the published source's size and
mtime - the condition under which Python runs it - and its body matches a fresh compile of that
source by this interpreter, under the file name the body records (a hook reaches `scripts/` by
`hooks/../scripts/`). A matching header alone says nothing about the body: a restore inside one
second at one size leaves exactly that. Another interpreter's bytecode with a matching header is
counted apart, as not body-verified. Unverifiable only when a side
is missing.

**`check_sandbox` (P0-S) is the same question one layer down**, which is why it sits beside
`check_interpreter` rather than in `_doctor_hygiene`: that one asks whether the guards can run
at all, this asks whether the layer they LEAN ON is there. The plugin's secret guards match
tool-call text and never observe I/O, so what actually contains a read is the harness sandbox
plus `permissions.deny` — neither of them this plugin's, and neither ever checked. Two rows:
`sandbox` and `secret rules`.

**Its whole design is about what it may not claim.** Claude Code exposes no environment
variable carrying sandbox state, and this command is read-only by construction, so it may not
probe by attempting a write — settings FILES are the entire basis, and two merge layers
(managed/MDM policy, a `--settings` flag) outrank every file it can read. So the answer is
THREE-VALUED: declared true, declared false, and **not established**, which is reported as
exactly that and never as "off". Grading follows the doctor's own taxonomy rather than how
alarming the subject sounds — an explicitly disabled sandbox is broken now (FINDING), an
undeclared one will bite later (WARNING), and a missing dotenv deny rule is a WARNING beside a
working sandbox but a FINDING beside an explicitly disabled one, because at that point the only
thing between a secret and the transcript is a regex over tool-call text. When the sandbox is
merely UNATTESTED the missing rule is a WARNING as well, and that is the same principle rather
than a discount: a finding there would assert the layer is absent, which is exactly what this
check cannot establish, and `/audit:doctor` exits non-zero on findings — so grading it that way
failed the doctor for every repo that had configured neither layer, on upgrade, in CI. The
warning says WHICH of the two it is. Scalars take the
highest-precedence file that defines them; rule LISTS merge across scopes, the way Claude Code
merges them. An unparseable settings file is reported, not skipped — the harness is not
applying its rules either, and "no rule found" would name the wrong cause.

### `plugins/audit/scripts/status/_doctor_policy.py`
The checks that compare a declaration against the world it claims to describe — count them
with `grep -c '^def check_' plugins/audit/scripts/status/_doctor_policy.py`, because this
sentence has carried a stale figure before: `meta.areas` roots against the tree and phase
tags against the registry (v0.28), the capability policy against the plan it governs and
against this machine's inventory (v0.30, dead patterns v0.38), `meta.buildCommands` runners
against PATH, the branch-naming convention, and the skills the plan names — first against
this machine (decided by `_skill_places.resolve_skill`, the launcher's own resolver, alone; the
discovery scan only adds a sentence beside a refusal, and a portability verdict counts only when it
describes the very file the resolver found) and then, as a second half, against what a CLONE would load. Every row
is a WARNING at most — a missing directory or an uninstalled runner is a gap in this
checkout or this machine, never proof the repo is broken, which is the lesson CI's manifest
job taught by failing over a correct observation. `_leading_executable` resolves what a
command would actually run (`cd x &&`, `env`, `VAR=v` prefixes) and returns None rather than
guessing at shell control flow; the runner a row names is the one after the `cd`, never `cd`
itself. `portability_mode` reads the tier the second half grades at,
falling back to the hooks' own `DEFAULTS` rather than to a literal. The layer is in
`_deps.LAYERS` and is deliberately not restated here: two docstrings claimed a layer this
file had already left, and nothing compared either of them to the table.

### `plugins/audit/scripts/status/_doctor_ado.py`
The ADO connector's operational half (connector v2), offline by construction — a doctor that
phoned ADO would be a doctor that needs credentials. The SHAPE of `meta.ado` is
`_manifest_ado.check_ado_meta`'s job and arrives through `check_manifest`; what is here is
what a shape-checker cannot see: whether `az` and its `azure-devops` extension are installed,
which switches are in effect, that the shipped `stateMap` defaults name Agile states a Scrum
project does not have, that `onComplete.remainingWork` degrades to state-only under both
stock processes, and what the manifest's links actually prove.

### `plugins/audit/scripts/status/_doctor_trail.py`
Has anything run here, and does what it wrote still hold? Hook state files are the only local
evidence a guard ever fired, ledger files the only local evidence metering ever wrote, and
the journal chain the only local evidence a completion was recorded. Each says WHICH of
"never started" and "stopped" it is looking at — a disabled journal with rows on disk is a
warning, a disabled journal with none is an ok line. `check_journal` delegates to the
journal's own `verify` rather than re-deriving the verdict — a diagnostic with its own
opinion about whether a chain is intact is a second implementation that can disagree with the
one that matters — and grades a BROKEN chain a FINDING, because a row that was edited, deleted
or reordered is not something that happens by accident. A journal file **git tracks that is
not in the working tree** is the other FINDING, and it reaches the doctor even when the whole
directory is gone: `verify` asks git what the index holds under that path before it gives up
on a walk that has nothing to walk, so a removed trail is reported as a removed trail rather
than as a project that has never recorded anything. Everything else is a WARNING at most,
and the warnings are not one thing: a torn tail is an interrupted writer, out-of-band drift is
a recorded document moving with no row to explain it, and a **RE-LINKED** chain is a file whose
committed rows all survived while the bytes after one of them are new.

**That third class is the one to read carefully, because this check cannot tell what caused
it.** `audit-journal.py merge` re-links a chain to resolve a divergence — and splicing a
fabricated row in among rows that are already committed re-links it identically. Same warning,
and nothing here separates them. Neither a merge commit nor a `journal.merge` marker row is
REQUIRED for the harmless reading, so nothing mechanically confirms it: what the warning buys
is that the operator is sent to look, at the extra rows (`audit-journal.py show`) and at the
merge they already know about (`git log --merges`) — a pointer, never a verdict.
`journal_warning_advice` is why that is said per class: one repair line for each class actually
present and none about a class that is not (an earlier unconditional sentence about out-of-band
drift sent an operator hunting a git checkout that was never there, and an operator who finds
nothing learns to read the row as noise), and a warning it does not recognise gets a pointer
instead of a guessed cause.

**What the trail is made of now that no row is appended.** `check_run_trail` reports the
plan's run records (`_evidence_io.plan_run_entries`, off the plan alone - `read_rows`' `records`
is not that count, since it leaves out a run a ledger row also holds), the rows of a frozen
ledger beside them when one is there (the rows `read_rows` took from a ledger file, the one
reader every surface asks), and the verdicts the task commits carry in
their `Audit-Task`, `Audit-Gate` and `Audit-Run` trailers (`_commit_trail.task_verdicts`,
git's own trailer reading), each count named for the store it came from because the three are
different places to look. Nothing recorded is an OK row that says where it looked, a git that
cannot be asked is a WARNING that still prints what the plan holds, and a commit with no
trailer block is not a defect — an earlier release wrote none. `check_frozen_ledger` is the
other half: a ledger an earlier release wrote is VERIFIED through `_evidence_io.verify`, the
chain check `audit-journal.py verify` runs, so the two cannot disagree; a break is a FINDING
naming the file, a torn tail or an unchained row a WARNING, and **an evidence directory that is
not there is OK and reads `no frozen ledger`, never a failure** — unless git still tracks
files under it, which is a deletion and the one absence that is a FINDING. Both rows are
printed from the seam `check_run_records` already sits at, the top of `check_gate_patterns`,
so `audit-doctor.py` wires nothing of its own for them; the verification does not cover a
ledger file rewritten whole with every hash recomputed, which is the anchor's and git's.
**The gate rows name where their tally was read** (`_tally_basis`): the run records in the plan,
and the frozen ledger's directory only when a ledger file is there to have read - a plan that
only ever ran this release has no evidence directory, and a row pointing at one sends the
reader to a place the tally never came from.

`_journal_never_committed` rides `audit-journal`'s porcelain seam for the 7-day
uncommitted-file warning, keyed by journal-relative path so a live and an archived month
cannot read as one another. A layer above `usage_ledger`, which its load of it sets.

`check_running_plugin` answers the question beside it — **which copy of the plugin ran
them.** `CLAUDE_PLUGIN_ROOT` is fixed when a session starts, so a session that began
before an upgrade keeps executing the copy it started with, and the harness substitutes that
variable into a command string rather than exporting it — so this command runs with nothing
in its environment naming the hooks' root. Disk is the whole channel and there are two things
on it: the STAMP `detect-plan-skip` writes on every prompt (`_config.running_plugin_stamps`),
which can establish agreement, and the SHAPE of a `guard-bash-writes` slot
(`bash_state_shape` off that hook's own `default_state()`, then `state_shape_drift`), which
can only refute it — and is the arm that works against a copy too old to have ever stamped
anything, which is the evidence the original incident was diagnosed by. `running_plugin_verdict`
folds them into three outcomes: they agree, they differ, or it was NOT ESTABLISHED — and the
third is not the first, so it warns rather than reading as clean. Every branch is OK or
WARNING; a stale plugin is a thing to tell somebody, not a thing to fail a run on.

**It grades each copy's own age against a stated idle bound, never against the session
asking.** A session that has ended leaves its stamp, and state GC keeps it for days, so counting
every stamp that is not this copy as drift held the row yellow on one dead session's file. The
first repair graded copies against the newest stamp, and that was wrong: the session asking for
the row has always just prompted, so every other session - one mid-turn on an older copy
included - looked superseded. So the stamp's mtime now means the last GUARDED TOOL CALL:
`guard-secrets-read` (Read, Grep, Bash and MCP calls) refreshes it through
`_config.refresh_running_stamp`, throttled to one write per `RUNNING_STAMP_REFRESH_SECONDS`, and a
call inside the throttle pays one `stat`. `split_history` then files a copy other than this one
as HISTORY only when its newest stamp is older than `IDLE_BOUND_SECONDS`, and the row prints the
bound with its number; a foreign copy inside it is live, a WARNING that says when it was last
active and that it may still be running. The limit is stated rather than hidden: a tool outside
`guard-secrets-read`'s `hooks.json` matcher, `Read|Grep|Bash|mcp__.*`, refreshes nothing, so a
session using only such tools, or waiting on its user, for longer than the bound reads as history
until its next prompt or matched call. History is worded as what the
bound can know - no guarded tool call within it, so ENDED, OR IDLE WAITING ON ITS USER - and the
refresh runs after the guard's verdict, through `_config.refresh_session_stamp`, which computes
the state directory inside its own never-raise: a guard's `main` exits 0 on an exception, and a
refresh that raised before the decision once turned a blocked secret read into an allowed one.

**`check_task_restarts`/`check_gate_patterns` answer what KEEPS HAPPENING, not only what is
true now** — a task started more times than any other (`task.start` rows grouped by
`details.taskId`), and a gate that has run repeatedly and never once failed (the same
`_evidence_io.gate_tally` a plan proposal folds into a claim in `propose-gates.py`). Both hold
the same floor: ONE OCCURRENCE IS NOT A PATTERN, so a trail thinner than
`RESTART_FLOOR`/`_evidence_io.MIN_HISTORY_RUNS` prints NOT ESTABLISHED rather than a clean OK
or a finding it cannot support, and both grade a real pattern a WARNING, never a FINDING — a
state cannot tell an operator they are paying for a gate that keeps earning nothing; only the
trail can, and doing so is advice rather than a build failure.

**`check_couplings` ages a coupling in green measured full runs, never in days, and never by a
run that muted it.** `_measured_run_moments` keeps `(moment, mutedTests)` for every green
measured full run — `_evidence_io._measurement_disqualification`, so a run with no tested head
still counts — with each moment read by `_evidence_io.stamp_moment`, the ledger's own ordering
read. `_muted_tests` gathers every test a mute excused in the row, from the row's `muted` list and
every step's, in `_norm`'s spelling. `coupling_age` counts the runs after the entry's
`lastCaught` (else its `learnedAt`) whose `mutedTests` do not hold the entry's test: a row that
reads green because the mute hid that test's failure is not a pass of it, and counting it would
read "failed every run" as "caught nothing". An entry that cannot be aged gets `_relearn_fix`'s
`uncouple` then `couple` pair, which spells `--basis-run` and `--basis-head`, the flags `couple`
refuses to learn without, so the remedy is not refused the moment it is typed, and `--phases`
for the phases that run covered, which `couple` accepts but does not require.

### `plugins/audit/scripts/status/_doctor_completions.py`
The one check that CORRELATES two records rather than inspecting one: the journal's close
receipts against the manifest's done tasks, the commit SHAs those tasks name against what git
has, and the usage ledger's coverage of the same ids. A receipt is a row carrying the task's
current `completedAt`: the hook-emitted `task.complete`, or the `done` verb's own `task.done` —
the only record of a close the hook did not watch, such as one run in a linked worktree. A
`task.complete` carrying no `completedAt` still receipts its task id alone. A done task inside the record era with neither is positive evidence the manifest was
edited outside the pipeline — a FINDING, as is a SHA git has never heard of; everything the
check merely could not look up is a WARNING. The era is the WATERMARK with no config knob: the
first receipt's `ts`. `--deep` adds the journal-in-commit cross-check.

### `plugins/audit/scripts/status/_doctor_hygiene.py`
The two questions about the working copy itself: what is HELD, and what is LEAKING.
`check_locks` delegates to `_locks` rather than re-deriving the verdict — this check once
called anything older than 60 minutes stale, which told the human a healthy 90-minute phase
run had crashed. Its advice for a lock with no live holder is by namespace
(`abandoned_advice`): a plugin lock is offered to a mutating /audit command, a `user-` lock to
the tool that owns it, and a `base-` claim may be deleted once no `base-run` of it is live - the
next `base-run` of its launch reclaims it only while that launch is still the current one, which
the doctor does not read, so that clause is given as the condition it is. `check_local_artifacts` (v0.35) catches what the self-ignoring writers
cannot reach: the ledger, stateDir, logsDir or panel pidfile committed BEFORE the markers
existed. The journal is deliberately not in that list — it is the opposite kind of artifact
and must stay tracked, which is the reverse warning `_doctor_trail` carries.

### `plugins/audit/scripts/status/_gate_feed.py`
The plan-gate events feed (`<logsDir>/plan-gate-events.jsonl`) as something that can be
CLEANED, not only appended to. `hooks/_config.append_gate_event` writes it and the panel's
Plan gate card reads the tail; nothing in between could remove a row, so a user who wanted
rows naming a scratch directory outside their repository gone had to hand-write Python
against a file this plugin both produces and displays.

`classify()` splits raw lines into what stays and what goes, in named classes — a `file`
resolving outside the repository (`hooks/_config.within_root`, the same containment question
require-plan and remind-tdd ask), a line that is not a JSON object, and, **only when a caller
names a threshold**, a row past that age. There is no default age and that is the decision:
the feed already self-trims by size, and "old" is not the same claim as "does not belong".
A row is scored in the first class it falls into, so the class counts add up to the removed
total, and every class is reported including the ones at zero.

**One thing is deliberately NOT a class**: a row an older release wrote, whose `file` may hold
a whole shell command and whose `reason` may hold an absolute path. Both writers are fixed and
neither fix reaches what is already on disk; nothing in a row records which release wrote it,
so classing them would mean guessing at a shape and *removing* on the guess — and a
repo-relative path containing a space reads exactly like a program with an argument. What the
rule returns instead is `oldestKeptDays`, how far back the feed still reaches once the prune
has run: `None` when no kept row carries a readable stamp, never zero, because a feed starting
today and no row being willing to say are different answers. Age is the only lever that reaches
those rows, and that number is what aims it.

`feed_path()` is the blast radius, and it is CONSTRUCTED rather than checked after the fact:
the writer's own `logs_dir()` + `GATE_EVENTS_FILE`, so no argument can widen it. Its one
refusal is a feed that is a symlink out of its own directory — the gate appends *through*
the link while `atomic_write_text` ends in `os.replace`, so a prune would swap the link for
a file and silently redirect the feed. That test is an EQUALITY between resolved directories
rather than `within_root`, because the two questions fail in opposite directions: a gate that
cannot resolve a path must answer *inside*, and a writer that cannot must not proceed.

`prune()` is the whole action, and both doors run it — `audit-logs.py` and the panel's
`POST /api/gate-events/prune`. It writes nothing when nothing was removed, so a prune that
changes nothing leaves the mtime alone. It reaches `_loader` and `_usage_core`. `--selftest`.

### `plugins/audit/scripts/status/audit-logs.py`
`/audit:logs` — argument parsing, the render and the exit code over `_gate_feed`. It is its
own entry point rather than `/audit:doctor --prune-events`, which is what was asked for, and
the argument is in the file's own docstring: the doctor is read-only by construction and
three surfaces promise it, but the decisive part is the shape — `--prune-events` would have
to skip `diagnose()` entirely, and a flag that skips the whole body of a command is a
different command wearing that command's name. The doctor's exit code is a health verdict
with nowhere to put a prune's outcome.

The name is the boundary: everything reachable lives under `logsDir`, and the journal is
deliberately out of reach because it is the tamper-evident trail. **Both counts print at
every value including zero**, `state` separates a feed nobody has written from an empty one,
and removed rows are counted by class and never echoed — printing an out-of-repository path
to explain that it was removed writes it back into the transcript the prune was clearing.
It also renders the limit the rule cannot decide — an `oldest` line plus the standing note
about rows an older release wrote — and only where there is history for it to be about, on a
feed that exists with rows left in it. "Nothing to remove" is otherwise a true statement about
the rule and a misleading one about the file. The verb is `prune`, and it is mandatory: a bare
invocation must not prune, which is why the positional takes one choice rather than defaulting
to it. Exit 0 the prune ran, 1 it could not, 2 a usage error. `--selftest`.

### `plugins/audit/scripts/status/audit-version.py`
Which build of the plugin is running, and whether a newer one is published - the question
a user asks before a field report, and one no documented interface answers, because a plugin
cannot ask Claude Code which copy of it is loaded. So the answer is assembled from what can be
read, each fact beside where it came from: the running copy's own `plugin.json`; the
marketplace this copy was installed from (Claude Code's install record for this exact path,
else the cache path it sits in) with what that clone offers, when it was refreshed and whether
it auto-updates, read from `known_marketplaces.json`; every installed copy by scope and
project from `installed_plugins.json` - both files Claude Code writes and does not document, so
the lines say so and a missing or malformed file is reported, never guessed around; and,
unless `--offline`, the newest release on the repository `plugin.json` names - the plugin's
only outbound call, one unauthenticated GET to the GitHub API with a short timeout, which
`SECURITY.md` states. The verdict is drawn only from what was read: an unanswered feed is
"could not be asked", never "up to date"; the update commands (`claude plugin marketplace
update`, `claude plugin update`, a restart) print only when a newer release is known and the
marketplace is. Exit 0, 1 when a newer release is published, 2 a usage error. An entry
point; its cases are in `tests/test_audit_version.py`.

### `plugins/audit/scripts/status/_claude_home.py`
The readers of Claude Code's own install records, moved down from `audit-version.py` so
`/audit:doctor` can reach them: an entry point is importable by nothing, and a second reader
of two undocumented files is a second answer about what is installed. `claude_home`,
`read_json`, `installed_plugins`, `marketplace_of`, `marketplace_facts` and
`installed_copies` are `/audit:version`'s, unchanged; `install_record` finds the record for
one exact install path as a given project sees it - the marketplace and the `gitCommitSha` it
was made from. Installs from several projects share one cache directory and need not name one
commit, so the project's own record is chosen (project, then local, then user scope), and when
a newer record on the path names another commit it is returned beside it as `rewrittenBy`:
`/audit:doctor` compares the cache with that commit and says which install rewrote it.
`marketplace_source` finds the clone `known_marketplaces.json` names and the plugin's directory
inside it off the clone's own `marketplace.json`. Every reader is fail-open: a missing,
malformed or differently shaped record is None beside the sentence saying why, and the caller
says the basis is a file Claude Code does not document. `attach_usage_hint` patches a built
parser's `error` so every usage error also names this copy's version and path and, through
`applicable_copy`, the installed copy Claude Code would load for this project (project or
local scope recorded for it before user scope, another project's never) when that copy is
newer, with `/reload-plugins` as the way to it; an unreadable record is said to be unreadable.
It sits here, beside the shared base modules, so every entry point can reach the one hook;
`stamp-verification.py` carries it. Its cases are in `tests/test__claude_home.py`.

### `plugins/audit/scripts/status/_skill_places.py`
Where a named skill lives, answered once for the two callers that ask: `run-agent-session.py`,
which loads a task's skills into the session it starts, and `/audit:doctor`'s plan-skills row,
which says whether the plan's names would resolve. Two answers is how doctor goes green over a
name the launcher then refuses. The order is Claude Code's documented one (code.claude.com/docs/en/skills,
"Resolve skills that share a name": personal over project): the user's skills, the tree's
`.claude/skills`, then the running plugin's own `skills/`. A `plugin:skill` name is read from that
plugin alone - the docs say nothing of a local skill shadowing a plugin's, so falling back would
load something the plan did not name. `resolve_skill` returns `found`, `path`, `source`, every
place looked in, and `problem` (the name is no skill name), keeping "not a name" apart from "held
nowhere". It has no second mode: doctor once passed the machine-wide scan as a wider fallback, so
a bare name only another installed plugin shipped resolved in doctor and was refused by the
launcher; both callers now read the one answer. The module reads no environment -
the home, tree and plugin root arrive as arguments. Its cases are in `tests/test__skill_places.py`.

### `plugins/audit/scripts/status/audit-lookup.py`
One question, one answer, with the pointer that lets a reader check it — instead of the
whole-plan render `audit-status.py` and the whole-journal render `audit-journal.py show`
both are, which an agent asking "why was this cancelled" had no cheaper way to reach.
`cancel <id>` reads a task's `outcome.descriptive` or a phase's `summary` (wherever the
cancel verb in `audit-task.py` actually writes the reason) and cross-checks the newest
matching `task.cancel`/`phase.cancel` journal row, matched by `details.taskId`/`phaseId`
rather than the row's shard `target`, which several tasks in one phase share. `bug <id>`
reads the bug's own `status`/`notes`/`fixedIn` — there is no separate resolution field in
this schema, so that is the honest answer rather than an invented one. A bug's `status` and
`fixedIn`, and a phase's status under `cancel`, are the DERIVED values
(`_manifest_io.derived_disagreements`); where the stored ones differ the answer prints
`stored X, derived Y (basis)`, because echoing the stored field would repeat the stale answer
the derivation exists to correct. `file <path>` is a
LOOKUP over `fileIndex`, never a search: an exact key match only, and the last entry in
`fileIndex[path]` is the answer by the index's own append-only convention (never remove
another task's id). `brief <taskId>` is `file` folded over every path the task declares,
one call at spawn time instead of one per path, and it ends with the `executor.runsGate`
reading the spawn prompt hands the executor: `hooks/_config.executor_gate_policy`'s word,
reached through `_loader` because a script may not import `hooks/`, with its basis — the key
in `.claude/audit.config.json` that set it, or that it is the default because the file or the
key is absent. A value outside `RUNS_GATE_MODES`, or a config file that does not parse, is a
refusal on stderr with nothing on stdout and exit 3, never the default, so the orchestrator
no longer reads the config for this itself. `run <runId>` (or `run latest --phase <id>`
/`--task <id>`) reads the evidence ledger instead of the manifest or journal — the bounded
render of one recorded row (`_evidence_io.row_by_run`/`latest_by_subject`, the latter keyed
through `subject_aliases` so a moved task still answers under its live id), never raw runner
output, because a gate run under `run_in_background` writes its verdict there long before its
own terminal is read again; the failing lines and `failingSuites` cross through exactly as the
writer already bounded and redacted them, never re-cut here, and an unreadable ledger file is
said rather than read as "no such run". `brief <id> --role writer|reviewer|phase` writes
the WHOLE spawn brief to a file under `stateDir` (`briefs/<id>/<start>.<role>.md`, or
`briefs/<phaseId>/phase.md`) and prints its path, so the session is handed a path and the brief
never passes through the main loop. The writer's is not a brief but the prompt a plain top-level
session starts on (`compose_writer_prompt`): the task's own text, with no rules, skills or filing
command in it - the red-first proof, the stamp and the filing of its claim are the drive's steps.
Above the description it carries `operator_note_lines`: the retry reason of the current start
(`retry_reason`) and every note an operator added since that start, verbatim, under one sentence
saying they correct the description and win where they disagree; a note stamped before the start
and a `drive mark: ` note are not rendered, and a task with neither gets no section.
`--role executor` is removed and exits 2 naming the writer prompt. The drive files both
reviewers' returns itself, the phase review's with its `--head`. The
reviewer's carries the writer's claim for the task's current start - the writer's claim
record's return as JSON, or a start's return file byte-identical - the diff, the recorded run and the gate commands, and is refused with exit 4
(`E_REFUSED`), writing nothing, until that return is filed. The phase reviewer's carries a
`## Review skill` section naming the skill `_areas.resolve_review_skill` resolves and the basis
it returns, and asking for it to be named in the return's `skillsInvoked` or, when the Skill
tool will not load it, for what the tool said in `skillUnavailable` — the drive's filing
refuses a phase return carrying neither, and its header says the section adds both fields to
the reviewer's return shape (`review_skill_lines`; no section, and the plain header, when none
resolves or an explicit null stops the lookup, `rk1`-`rk7`), the request as saved (`phase.request`, or a sentence saying none was saved), one fixed question
about what the request left open, and per task its commit, files, description, filed
writer claim, recorded run and `tests.gate` — an entry naming a `key:project` the plan
cannot resolve is kept and said to be unresolved — and is refused while any task has no
commit yet. It reads the executor's return off the task's writer's claim record
(`filed_return`, `_filed_returns.writer_record`), and a reviewer's off the task's reviewer
record (`_filed_returns.reviewer_record`) - or a start's file from before either record - at
the path `audit-task.py file-return` used to write, both asking `_filed_returns.return_rel`
for it; the phase reviews a review-owed reading counts are the phase's records and its
old files together (`_review_owed`, `_filed_returns.phase_returns`); a retry's brief quotes the record an earlier start left, or
that start's file (`previous_filed_return`).
Each returns a plain "no match" — never a
nearest id or a similar path — when the manifest does not carry an answer; an id that exists but does not apply to
the question (a task that was never cancelled) is a different, legitimate answer and not a
miss. Read-only over the record (a brief is the one file it writes), exit 0 on a match, 1 on
a miss, 2 a usage error, 3 a config `brief` refuses to read, 4 a brief whose inputs are not on
the record yet. An entry point (reaching `_manifest_io`/`_journal_io`/`_loader`/`_areas`
and `_evidence_io`, for the project/config resolution `boundary_for` already
shares). `--selftest`.

A plan that declares `meta.buildCommands.preGate` (`_manifest_vocab.pre_gate_command`, spelled
through `nodePreamble` by `pre_gate_reading` as a gate entry is) has it told to both writing roles
as a check that must pass before the writer returns: the writer's prompt lists it in a block of
its own ahead of the gate's list, and the executor's brief carries a `Pre-gate` section before
`What you run` — except under `executor.runsGate: never`, where the section names the command
and says the executor runs no gate, the pre-gate included. A declared value that cannot be run
is said in one sentence naming the key, never listed and never read as none declared; a plan
declaring none gets both texts unchanged, byte for byte (the writer's baseline literal is the
pin). The brief claims only that the check must pass before returning; that a gate runs it
first is not stated, because nothing here makes it so.

The executor's brief, the writer's prompt and the reviewer's brief each carry a
`Who depends on this` section (`dependant_lines`): `_impact.section` over the declared files,
searched from the checkout's top with the plan's own directory left out and the blocks of the
plugin's config (`CONFIG_ROOTS`, read off `_config_rules.KNOWN_ROOT`) as the roots a dotted
config key a declared file reads starts with, so a document naming that key is listed as
prose under the file, followed by one line asking the executor and the writer to answer each listed dependant as still correct and why,
or changed — and asking the reviewer to check those answers. The section is bounded by
`_impact`'s file and line budgets; a cut ends with how many of the declared files it shows and
the command that lists them all, `dependants <taskId>`, the one verb here that lists every
declared file's dependants unbounded — every dependant file, every name with every file naming
it, and every prose file, with no cap. Within the section, a file keeps its dependant-files line
(the import callers first); a names-used-elsewhere or named-in-prose list that `BLOCK_CAPS`
would cut is not sampled but replaced by one line giving both totals and that same command,
since a few names picked by fewest files tell the writer neither who calls the change nor what
to reuse. Lists that fit the caps are printed whole, as before. A task whose files nothing names gets the section as one
line saying what was searched, and no ask. Nothing grades the answers mechanically; the
reviewer's verdict is the check.

The driven writer prompt alone carries, after that section and before `Tests to add`, the
`REUSE_TITLE` section (`reuse_lines`): `_reuse.candidates` over the task's title, description
and declared files inside the checkout, opening with `REUSE_ASK` — use or extend a listed helper
that already answers the question before writing a reader — then one line per candidate with
its kind, name, `file:line` and docstring line. It is bounded by `_reuse.CAP`; a cut ends with
the command that lists them all, `reuse <taskId>`, which prints every candidate unbounded and
exits `E_SEARCH` rather than 0 when the search could not run. Nothing found is `_reuse`'s note,
naming the terms and the files searched. `compose_writer_prompt` takes the lines as `reuse`
and places them only when `driven` is true, so the plain composition stays the measured
baseline's bytes.

Right after the declared files, and before the dependants section, the driven writer prompt
alone carries `CEILING_LINE`, once: the declared files are where the plan expects the change, not
a list to change or a cage for the requirement - a requirement whose right home is an undeclared
file is asked for under the `scope` key, never dropped - a declared document is edited only when
the behaviour it describes changes, and the writer's last message says, before its JSON object,
which declared files were left untouched and why. A writer handed a list tends to edit every
entry, and a document declared in case it needed a change was rewritten though its behaviour had
not changed; read the other way, as a cage, a writer declined a documentation clause whose right
file was undeclared and never asked for it. The clause half is enforced: a declined clause is a
clause gap (`_clause_coverage.check`). The plain composition carries none of it. Nothing enforces
the untouched-files statement; the reviewer reads it.

After its `Tests to add` list the driven writer prompt alone carries `TEST_SHAPE_LINES`, once
(`test_shape_lines`): Tests to add is a minimum - every refusal and edge the description names
gets its own case, and so does each edge the change creates (a cycle, empty or duplicate input, a
state it refuses), which the per-task reviewer probes; each Tests to add entry is asserted by at
least one literal assertion on the value its clause names; a check that must fire has a twin case on a near input where it
must stay quiet; fixture values are chosen so that the code before the change fails the case.
The lines follow `tests.mode`, not `tests.add` — a `tdd` or `regression` task listing no entry
still gets them, a `gate-only` task gets none. They are one constant so that the per-task
reviewer can be asked in the same words; the plain composition carries none of them.

Right after its intent question the task reviewer's brief carries `EDGE_PROBE_LINES` under
`EDGE_PROBE_TITLE`, once: go through the description clause by clause against the diff, a clause
left undone being a finding opened with the contradicted-clause marker, then probe by reading the
edges the change itself creates - a cycle, empty and duplicate input, each state the change must
refuse - each one mishandled a finding with its `file:line`, `med` for a wrong result, a hang or a
crash and `low` for a missing test. A `med` or higher sends the task back to its writer, as any
finding does. A review that graded only what the tests named passed a change that deadlocked on a
cycle through its own input. The reviewer's model and budget are unchanged, and
`compose_phase_brief` does not add the section. `rh3` in `tests/test_audit_lookup.py` pins it in
the task reviewer's brief and `rh4` that the writer prompt holds none of it.

One class gets a rule on both sides: a fix that holds only inside its test's environment. A fix
resolved a path against the working directory instead of the project, its own test `chdir`ed into
the fixture first and passed, and from anywhere else the fixed path was still refused - the writer
and the per-task reviewer both missed it while a plain session, which ran the verb from elsewhere,
caught it. The driven writer prompt carries `ENTRY_POINT_RULE` right after the comment rule, in
every tests mode: run the change end to end through the entry point its user or caller runs (the
verb, CLI or hook) from a context the tests did not set up - another working directory, the
project given by flag, a path with a space - and no test may pass only because it chdirs into its
fixture, patches the function under change or stubs the module it tests. The plain composition
carries none of it, so the measured baseline keeps its bytes. After the edge probe the task
reviewer's brief carries `ENTRY_POINT_REVIEW_LINES` under `ENTRY_POINT_REVIEW_TITLE`, once: run
each changed behaviour through its real entry point from such a context, against a copy under a
temp directory and never the tree, a fix that does not hold there being a `med` finding quoting
the command and what it printed; and read each new or changed test for environment masking - a
chdir into its fixture, a patched global or function the production path does not have, a stub
replacing the code under change - `med` when the behaviour does not hold without it. The
reviewer's own rules (`agents/audit-reviewer.md`, *What you may run*) permit "runs your brief asks
for" and refuse a write to the tree, so the section is not an instruction the rules forbid. Both
halves are prose: nothing checks that the writer ran its change from elsewhere or that a reviewer
ran anything - the per-task reviewer, where `review.taskReviewRisk` dispatches one, is the only
second reader of the writer's half. `ep1`-`ep5` in `tests/test_audit_lookup.py`
pin the rule in every driven mode and none in the plain, the prompt's growth to the rule's own
bytes, the section's place in the brief, the quiet twins and the agent's permission.

The task reviewer's brief opens, after the desired outcome and ahead of the intent question and
every provenance section, with `Names the task text spells`: `named_split` takes the backticked
identifiers and paths of the task's text (a span holding whitespace is not one) and splits them
over the change to the declared files - changed when an added or removed line of the diff the
brief prints, or any line of an untracked declared file, mentions the name whole, or when it is a
changed or untracked file's path. `_untracked_reading` reads those files in the checkout the diff
was read in, up to `UNTRACKED_READ_BYTES` each; one that is longer, binary, not UTF-8, not a
regular file or not openable is named in the section as unread and counts as spelling nothing
(`tn7`, `tn8`, `tn9`). Each unchanged name is to be answered, and
makes the intent answer `diverges` unless the text says to keep it or the reviewer cites lines
that reach it without spelling it; the split reads spellings, so a body edited under an
unmentioned name lands in unchanged. A diff that could not be read is said and nothing is split;
a text spelling no name says so. The section closes by asking which existing contracts sit on
the changed path and whether the diff keeps each. Nothing grades those answers mechanically.

The writer's prompt (`compose_writer_prompt`) leaves a gate step whose recorded mean is past
`_evidence_io.FOREGROUND_BOUND_MS` to the phase gate, and still tells the writer to run the
tests it adds. Which command runs each of those tests, and who runs it, is one answer asked once:
`_suite_command.suite_plan`, whose entries say per suite `writer`, `drive`, `phase-gate` or
`none`. The prompt renders its run lines, its "Do not run" sentence and `DRIVE_RUNS_LINE` from
that answer and decides nothing about a suite itself, so a suite cannot be both a line to run and
a command held back. A gate command naming a `tests.add` file is listed cut down to those suites
(`_suite_command.own_suite_command` — the step's own runner and flags, every other path it names
dropped, and every word that may be an option's value kept where it stands) unless the cut is
itself a listed command or one left to the phase gate. A command made from a step
`executor.phaseGateOnly` leaves to the phase gate, or equal to a step whose mean outlives the
foreground bound, is never a line to run: for a task that owes red-first
(`_filed_returns.owes_red_first`) the prompt says once (`DRIVE_RUNS_LINE`) that red-first's run of
it is the drive's, and a task that owes none is told only that the step is left to the phase
gate, since nothing runs the command after its session. A gate whose every declared command is
left to the phase gate says so in the list; `none declared` is said only when the gate declares
no command. That list is the plain composition, the one the measurement's plain arm reads. A
writer the drive dispatches (`brief --role writer`, `compose_writer_prompt`'s `driven`) is handed
no command of the gate and no recorded gate run: its list holds one line per suite the task adds
that the writer runs, spelled path-scoped (`own_suite_lines`, which renders `suite_plan`'s
`alone` answer and derives nothing - the plan's reading of that one suite, so a whole-tree step is
never a line, else the suite run as its own program, `_suite_command.self_running_command`, read
from the project; the driven prompt alone hands `suite_plan` the project, so the plain
composition reads no file; a command `executor.phaseGateOnly` names is not handed); a suite with
neither is named with its reason as a sentence with no bullet, below every command, so a `- `
line is always a command; a staged suite whose new cases sit in named blocks is handed with one
`--stage` per block, and an affected command running only that suite is then not listed;
a suite whose only command the drive runs for red-first, or the phase
gate holds, gets no bullet - its `DRIVE_RUNS_LINE` or the "Do not run" sentence is its one
line), then the suites the task's declared files can break (`affected_commands`,
`_affected_tests.select` over those files) when that selection answers and the task's own gate
does not already carry every entry of the phase's (`already_wide`) - the answers on which
`run-test-gate.affected_steps` joins those suites to the recorded task gate. A task whose gate
leaves the selection to the phase gate (`defers_arms`, `defers_everything`) is listed only its
near suites, cut by the runner's own split (`_affected_tests.keep_near`), followed by
`AFFECTED_DEFERRED`, which says the rest is the phase gate's; `affected_commands` returns
`(commands, unread, deferred)` for this. A selection that raised lists none and says so
(`AFFECTED_UNREAD`, naming the exception) - then the reasons above, and then `DRIVE_MEASURES_LINE`: the drive measures the task's gate after the
session, and a red comes back to the session with its failing lines. After it, the gate steps that
run holds are named as not the writer's to run (`_suite_command.drive_gate_line`). The pre-gate stays where it
is listed. A writer typing the recorder itself, or a hand `/audit:run`, still records a run on the
task; what holds is that a start with a writer session holds only a run the drive measured
(`held_run`, `MEASURED_MARK`) - every task gate such a start holds is a run the drive measured.

Every `tests.add` file read as a suite (`_manifest_phases.is_suite_path`) then ends on the list,
whatever the slow steps are spelled as (`_suite_command.suite_coverage`, read by `suite_plan`). A listed command runs a suite when it
names it, or when it is a whole run: one simple command of a runner the plan hands that kind of
suite, carrying no path and no option but `-q`/`-v` — `-m pytest -k smoke` names no path and
runs only some cases, so it covers nothing. A suite nothing listed runs is handed to the first
declared step that is one simple command, carries no such option, and whose runner the plan
hands suites of the same kind (`.py`, `.js` — the extension of the paths it is spelled with), in
place of that step's own path arguments (the sweep runner given no path, a whole-tree run, is
listed again given `tests/test_x.py`). Which runners take which suites is read from the shape
`_manifest_phases` already reads, an interpreter running a script that is not itself a suite, or
a module through `-m`, with every path behind it a suite, and from the plan's own spelling
(`_suite_command.suite_taking_runners`): the runner must appear somewhere the plan spells a command — a
`meta.buildCommands` value, `meta.fullGate`, a phase's `testGate` or any task's gate — handed
at least one suite path of that kind. A script with no path has the same shape as a whole-tree
run, so the shape alone is no basis. The cut and the command handed suites are one derivation
(`_suite_command._rewritten`): the step's own text with only its path arguments replaced, so `$ROOT/` and `~/`
stay words the shell expands, and an option carrying a path (`--only=tests/a.py`) stays whole. A
suite nothing can be handed to, behind a compound step, an unknown runner, a runner handed only
another kind, an option that may select cases, or no gate at all, gets a line of its own naming
it and the reason, read against every declared step - a step left to the phase gate included, so
a task declaring one is never told it declares none. The `ws` cases in `tests/test_audit_lookup.py` hold the derivation and the
reasons, `ws18` holds the invariant over a set of gate shapes, and `ws40` that every suite
line is the rendering of `suite_plan`'s entry for that suite; the derivation itself is
`_suite_command.py`'s, below.

The executor's brief also carries `Where your files are documented` (`documented_lines`): one
row per Markdown heading of a tracked document that names a declared file — by its path in
full, a directory by its path with the slash, or a file by its basename standing alone, as in a
heading listing sibling modules after the first one's path, when no other tracked file carries
that basename (`heading_words`) — with the document's line, the heading as written and whether
that document is among the task's files. The section of this guide describing a module is the edit an
writer most often makes outside its files, and before this section the brief named the module
but not the paragraph about it, so the out-of-scope edit surfaced only at the drive's filing. One
`git grep` over the `.md`/`.markdown` files finds the documents holding a declared basename, the
plan's own directory left out; only those are read, `git ls-files` then says which basenames are
shared, and a heading is `_impact._headings`' reading (ATX, outside a fence), the one
`_impact.owed` grades a `section` reader by. A basename after a directory is another file's path
and does not count; a basename two tracked files share (`README.md`), a directory's last
component (`tests` in "Adding tests") and another file's path under a declared directory are
ordinary words in a heading and do not count either. When any row's document is undeclared, one
closing line says that edit is outside the task's scope and names `submit_strays`, which
compares the attempt's changed paths with the task's files at filing. Nothing found is one line
saying what was searched; a `git grep` or `git ls-files` that fails is said, never read as
nothing found. The rows are not budgeted: each is a heading naming one declared file by a
spelling only that file carries, so the section grows with the headings that name a task's
files, not with every heading that uses a common word.

### `plugins/audit/scripts/status/_impact.py`
Who, among a repository's tracked files, reads a file a task is about to change — the reader
a task gate cannot see because it is not among the task's files: a heredoc importing a module,
a CI step naming a script, a fenced command in a document. `dependants(root, paths, cap,
exclude)` runs `git grep` over TRACKED files only and, for each declared path, lists the files
whose lines carry its Python module name inside an `import`/`from` statement, its path, or its
basename, each as a whole word; a JS/TS file is also found through a relative specifier written
without its extension (or with the `.js` an ESM build resolves, or as its directory for an index
file), resolved against the importing file's directory. Each dependant is listed under its
strongest kind, importers first and prose last within a kind, so a cap keeps the callers; for a
`.py` file it also lists, per top-level `def`/`class` name, the files naming it. It also lists
the prose that names what a declared file defines without naming the file: a kebab-case dict
key (a decision or step a driver's table keys), a dotted config key the file spells whose first
segment is one of the caller's `config_roots` and whose last is no file extension
(`is_file_name`: `ci.yml` is the workflow, not a key under `ci`), and — in a code comment only — the file's
basename, each found as a backticked span on a prose line or after a code line's comment
marker, and listed per file with the names it uses and their lines, the file naming the most
of them first (`prose_files`). A suite defines no such term and a changelog holds no passage;
the comment above `defined_terms` says how each reading was measured. The declared
file is never its own dependant, the list is capped with its total kept beside it, and a
`git grep` that fails is the file's `error` (`proseError` for the passages), never an empty
list. At most two `git grep` calls per declared file, plus one per scan for the passages, each
with a timeout. `section(...)` is a brief's bounded form: it scans at
most `FILE_BUDGET` files in `scan_order` (those the description names, then source, then
documents), renders at most `LINE_BUDGET` lines, and closes a cut with the counts and the
command it is given. It passes `_block` the named bounds `BLOCK_CAPS` (`NAME_CAP`,
`NAME_FILE_CAP`, `PROSE_CAP`, `PROSE_NAME_CAP`): a file whose names or prose files exceed one
gets one totals line with the command in place of both lists, and keeps its dependant-files
line. `render(results)` is the unbounded text: it passes `_block` no caps, and with
`dependants(..., cap=None)` — what `audit-lookup.py dependants` asks for — it prints every
dependant file, every name with every file naming it, and every prose file. A file nothing names says what it
was searched by — and, for JS/TS, that aliased or dynamic imports are not seen. What else it
cannot see is listed in its docstring. A Python file is also imported by a call to one of
`BASENAME_LOADERS` (`find_script`, `load_script`, `script_path`) passing its basename, which is
how a hyphenated entry point is loaded at all. `owed(root, paths, exclude, regions, readers,
removed)` is the narrower question a dispatch asks: which of those readers an EDIT to an
existing declared file can reach — the file's own suite by name, a code file quoting a passage
of its text within `ANCHOR_WINDOW` lines of its full path, for a `.py` file a Python file with
one function that holds its full path as a whole string literal and parses source (`parses`:
`ast.walk`, or a call whose name ends in `parse`), and a document with a Markdown heading naming
its full path. A path held in a module constant or joined from pieces is not read as `parses`,
and joining pieces and opening the result does not count as parsing. A reader that only runs or names the path, an importer that is
not the suite, and a passing basename mention are not demanded: an edit that keeps the path
cannot break them. The question is bounded by what the task edits: a pin is owed only when its
passage lies in the file's edit region — the lines `regions` gives it, or for a Markdown
document the sections (`section_spans`, fenced code skipped) whose heading names another
declared path; a declared file in `readers` answers a reading and is not scanned for readers of
its own. A path in `removed` (a delete or a rename) owes its importers too, code files only.
`audit-task.py start` refuses over what `owed` returns. `changed_callers(root, paths, diff,
against, exclude)` reads one name further: the top-level defs, classes and module constants whose
lines a hunk of `diff` changes. `diff` is `git diff -U0` over `python_paths(paths)`, run by the
caller, since this module sits below `_config`'s path pair and a git listing of a task's paths
goes through it (`_deps.git_path_base_violations`). The hunks are read by `hunk_ranges` laid over
`top_level_spans`, `ast` on the base and the working side, and each name found is given the
whole-word `git grep` sites in tracked files outside the changed lines and outside the name's own
span, as `file:line`. `CALLER_NAME_CAP` bounds the
names and `CALLER_SITE_CAP` the sites per name; each cut ends with the `git grep` that lists the
rest (`grep_command`). `caller_lines` renders it, and every outcome — no `.py` changed, no
top-level name touched, a side that did not parse, a name with no site — says what was searched,
so an empty section is never an all-clear. The reviewer's task brief carries it as
`## Callers of what the diff changes` (`audit-lookup.py caller_lines`, over the paths
`_config.declared_git_rels` reads from both halves of the task, with the question the reviewer
answers per caller in `CALLERS_CHECK` rather than in `agents/audit-reviewer.md`). Stdlib and git only. Its
cases are `tests/test__impact.py`.

### `plugins/audit/scripts/status/_reuse.py`
Which existing code already answers the question a task's code is about — the reading a writer
re-derives when the brief names only who reads the declared files. `candidates(root, paths,
title, description)` takes the task's subject terms: the identifier words of its title and
description (the backticked names `text_names` reads, and every other identifier-shaped word),
split at `_` and camelCase humps, lowercased, plural-folded, minus `STOPLIST` and anything
shorter than `MIN_TERM`, plus the top-level defs of the declared `.py` files the description
names. A candidate is `already-called` — a function a declared file imports or calls from
another tracked module, resolved by basename — or `same-name` — a top-level def, class or
UPPER_CASE constant in a tracked `.py` outside the declared files — whose name shares a term;
each carries its kind, `file:line` and its docstring's first line. Ranking is shared terms,
then `already-called` first, then the fewest tracked files naming it. Every scan is `git grep`
or `git ls-files` through `_impact.run_git` (bounded by `_impact.GIT_TIMEOUT`), the result is
cut at `CAP` with `shown` and `total` beside it, a failed git call is `error` on the result,
and an empty result carries a `note` naming the terms and files it searched. `text_names`
lives here rather than in `audit-lookup.py`, which imports it, because an entry point is not a
library. Its cases are `tests/test__reuse.py`.

### `plugins/audit/scripts/governance/_git_paths.py`
The readers of git's path listings taken with `-z`: `names` for `--name-only`, `ls-files`
and `ls-tree --name-only`, `status_entries` / `status_paths` for `status --porcelain -z`
(a rename or copy record carries its source as a second field), and `log_names` for
`log --format=<marker>%H --name-only -z`. Without `-z` git quotes a path holding a
non-ASCII byte, a quote, a backslash, a tab or a newline, and a line reader takes that
spelling for a different path - a declared `café.py` then read as foreign to its own task.
`-c core.quotepath=off` lifts only the non-ASCII half, so it is no substitute. The module
runs no git; each caller keeps its runner. `LISTING_WORDS` is the argv word set
`_output_lints.unquoted_git_listing_violations()` reads: an argv literal under `scripts/`
or `hooks/` holding one and no `-z` is reported unless `GIT_LISTING_EXEMPT` holds its
`file:function` with a reason.

### `plugins/audit/scripts/governance/_locks.py`
The lock library: where a lock lives (`lock_dir`), what it may be called
(`valid_name`), whether its holder is alive (`liveness`, `pid_alive`, `judge`), what is held
(`read_lock`, `collect`), and taking or giving one back (`acquire`, `release`). Liveness,
not age, decides a stale lock, and every verdict carries the BASIS sentence that makes it
checkable. A pid that is present but whose process-table state cannot be read — a sandbox
refusing `ps` where there is no `/proc` — is its own reading, `unverified`: it counts as
live, never as the unknown that falls back to age, and `judge` names the refusal in its
basis. It is at the bottom of the graph because four callers ask about a lock and only
one of them is a command: `_panel_state`, `audit-doctor` and `audit-usage` each loaded
`audit-lock.py` through `_loader` (three of the edges `KNOWN_LAYER_DEBT` then carried), and
`hooks/_config.py` resolves it by path on every tool call — so the module it reaches for
should be small. `audit-task.py`'s dependency was the one nothing could see: it took the
index lock by building an argv and calling `main()` through `_panel_write._lockmod()`, so
`_deps` attributed the edge to the panel. It is an ordinary import now.

**Whose claim it is has one rule, `held_by_us`**, which `acquire` and `_evidence_io.lock_state`
both ask. A claim a process takes for its own write records a random `token`, re-entered only
by that process and by a child that inherited the token through `TOKEN_ENV`
(`AUDIT_LOCK_TOKENS`); another process of the same session waits like any holder. A claim
`audit-lock.py acquire` takes by hand is recorded `handedOff`, and its session still works under
it - the take-then-run-the-verbs flow the commands prescribe - so parallel calls under a
hand-held hold are not serialised. A run with no session id and no `$CLAUDE_PID` - a
terminal, a CI job - hands off a claim recording neither, which `held_by_us` cannot call any
run's; `anonymous_caller()` says when this run is one, so a caller that took such a claim tells
it apart by what else it wrote (`an1`; the drive reads its own note, `lock_held`). A claim taken with `per_call` (the panel's writes, one per
request on the server's threads) is re-entered by nobody. A claim written before tokens existed
keeps the session rule. A hand-off claim whose recorded pid is an ancestor of the caller, under
a session id other than the caller's, is the caller's own process under an earlier session:
`acquire` and `release` still refuse it, and their refusal says so and prints the whole
`audit-lock.py release` command, naming that earlier session and the pid, that lets it go
(`_own_earlier_session`).

**Every change to a claim file is made under one kernel lock per lock directory.**
`_dir_mutex` holds `MUTEX_NAME` in the lock directory — an exclusive `flock` on POSIX,
`msvcrt.locking` of byte 0 on Windows — around a claim's create, a takeover's re-check, removal
and create, a release's re-check and removal, and `_write_lock`'s rewrite. The kernel drops it
when its holder exits however it exits, so it needs no liveness judgement of its own. It is held
for those file operations only: the liveness probe a verdict needs runs before it is taken.
A mutex still held after `MUTEX_SECONDS` refuses the change as the error answer, and an
interpreter with neither primitive is refused the same way. A filesystem that refuses the lock
call itself is the one place a claim changes without it: `_output.kernel_lock_refusal` reads
the errno as `LOCK_REFUSED` for an explicit set only — ENOLCK (NFS with no lock daemon),
EOPNOTSUPP or ENOTSUP (a FUSE or SMB mount), ENOSYS, and EINVAL from `msvcrt.locking` alone,
which is how the Windows runtime spells an unsupported lock (`mx21`, `mx22`). No taker there has
a lock, so the change is made unserialised as it was before the mutex existed, and `acquire`
and `release` name the missing mutex in their answer (`mx13`). Every other errno is
`LOCK_FAILED` and raises into `_claim`'s error answer, naming the descriptor's mode — an EBADF
on a read-only descriptor among them (`mx18`, `mx19`) — and a refusal arriving after the same
wait saw the mutex held is an error too, never a skip (`mx20`). That reading lives in the
anchor, not in `_locks`, so `usage_ledger.lock_month` asks it without loading the lock library
on the metering hook's path (`lf7`, `lf8`); the ledger asks it for `LOCK_HELD` alone and goes
on lock-free on every other answer. The mutex file is
opened read-write, or read-only where this user may not write it (`mx16`), and is created 0666
for the umask to narrow. It serialises only the takers that come through `_locks`: a hand-run `rm` of a claim
does not take it. `mx1` in `tests/test__locks.py` reads the AST and fails on a removal, link,
rename/replace or `O_EXCL` create made outside it, and `mx5`–`mx7` race two real processes over
one dead claim; `mx11` drives the Windows half through a stand-in `msvcrt`, and the same races
run on the Windows CI leg against the real one.

**A takeover removes only the claim it judged.** `_take_over` removes a claim only while its
stamp (`_claim_stamp`: inode, size, mtime and the bytes) still matches the one it was handed,
and makes that check, the removal and the exclusive create in one hold of the mutex, so no other
taker changes the name between them; `release` re-checks the same way before it removes. That
stamp has to belong to the bytes the verdict was reached on: stamped after the read, it could
name a claim another reclaimer linked in between, whose stamp then matches while the dead verdict
removes a live claim. So `acquire`, `refresh` and `release` read through `_read_stamped`, which
stamps the file on both sides of the read and reads again until the two agree, a bounded number
of times; a file that never holds still yields no stamp, and no stamp removes nothing. `rc5` and
`rf9b` in `tests/test__locks.py` plant the other claim between the read and the stamp.

### `plugins/audit/scripts/governance/audit-lock.py`
The CLI over `_locks`: `acquire <name>`, `release <name>`, `status`, over the names
`_locks.valid_name` accepts — a name in `_locks.FIXED_NAMES`, or `phase-<id>` with an ASCII
id (a spelling that differs only in case from a held lock is refused, so the answer does not
depend on whether the filesystem folds case), and for tooling that is not the plugin's a
namespaced `user-<name>` under `_locks.USER_NAME_RULES`, whose own part may never be a lock name
itself and which excludes by holder, never answering re-entry — turning the library's answers
into exit codes —
a live holder is **waited out** for a bounded window and then refused (exit 3); one that is
not alive can be seized with `--takeover` (exit 4), because the old "older than 60 minutes =
crashed" rule was wrong in both directions. `--wait` overrides the window, and zero is the
old read-the-refusal-at-once behaviour, which is what a caller wants against a phase lock:
the window is sized for a lock taken for one structural write, and a lock held for a whole
run does not clear inside any window worth waiting. **A caller that already holds the lock
gets its own answer** rather than a refusal or a fresh acquisition — the work may proceed and
the release stays with the hold that took it, since releasing on that answer would drop the
lock out from under the step still using it. `shell_code()` is where that answer collapses to
0 for a shell, and only for a shell: a process status says whether the step may go on, while
a caller that must know whether this call took the lock is the one reader that cannot be told
the two apart. `--session`/`--pid` override the identity written into the lock for testing.

### `plugins/audit/scripts/governance/_invariants.py`
The post-hoc reader of `reference/orchestrator.md`. Both READMEs split the
plugin's rules into what a hook ENFORCES and what the model FOLLOWS, and the second table's
last column names, per row, what evidence would catch a breach — `post-hoc` where git, the
shard, the journal or the ledger already holds it. This module reads that evidence, check by
check — `CHECK_NAMES` is the list and `verify-invariants.py --all` prints it: a task commit
staged only what its task declares — its `files` and the staged paths its own honoured `outputs`
cover, the one reading `_config.declared_git_rels` gives the commit that staged them (`os1`-`os3`
in `tests/test__invariants.py`) — its phase's manifest file and the two records beside it
(`git show --name-only`), a breach naming the staged path in git's spelling and in the plan's
through `_config.git_to_plan`, or as outside the project (`os4`, `os5`: the plan below its git
root and the git root below the plan) - the two records being the journal and the filed returns'
folder (`record_rels`, through `_evidence_io.returns_dir`), and anything else under the evidence
directory a breach unless the commit only appended rows to a ledger file - a `.jsonl` file in
the evidence directory itself (`_is_ledger_file`) - which is how a commit of the previous
release is read as before (`frozen_rows_appended`; `iv40`-`iv40d`, `iv46b`); an
**audit-state** commit staged those records and *not* the task's
`files`, found through the journal's `audit.state.committed` rows because nothing in the
manifest names such a commit; a **manifest-index** commit staged the shared index and the
journal holding its own row and nothing else, found the same way through `audit.index.committed`
rows — each row naming its commit by `details.commit` or, when the row is inside that commit, by
the `Audit-Row` trailer its `commitNonce` matches (`_invariants.commits_carrying`); no push, no forced
update and no stash touched the phase
branch (the remote-tracking refs, the branch's own reflog compared pairwise for ancestry,
and `refs/stash`); every manifest state the phase COMMITTED still validates (each commit's
index and shards reassembled through `git show` and run back through `_manifest_rules`); a
`risk: "high"` task ran on neither a declared nor a metered `haiku`; and `phase.baseRef` is
an ancestor of the parent `_branch.parent_branch` resolves.

Every breach is built with `found(line, subject, sha, local)`, `result()` refuses one that was not,
and `test__invariants.py` walks this file's syntax tree so a bare sentence fails CI: the sentence is
what a reader is shown and the `keys` beside it — the subject that broke the rule and the commit it
is recorded against, resolved to the full id through git — are what a baseline matches, so a
reworded template or a count that moves between runs changes the output and never the match. A
validator finding's subject is `_manifest_rules.finding_subject`: the CODE of the rule that raised
it, its locus and the ids it quotes, with the sentence and any quoted allowed-values list taken
out. Every validator finding is built with `_output.finding(code, text)` — a `str` subclass, so
every caller that prints, joins or compares findings reads it unchanged and only this reader asks
for `.code` — and `test__output.py`'s `fc` cases follow every call `validate()` reaches, across
modules, and fail a finding site built without a code (an append, an extend or `+=` of a list or
comprehension, an assignment of one, or a list returned in place), or two sites sharing one. The
ADO hierarchy findings carry `_ado_parent`'s own rule code (`crossrefs.ado_parents.A1`...). An
allowed-values list leaves the key bracketed or spelled `one of 'a', 'b'`, and a finding with no
`: ` keys on the dotted path it opens with. The clone id is published by linking a finished
sibling onto its name, and a baseline write with a local breach and no readable id is refused. The live
pairing re-check keeps only the rows naming this phase's own tasks (`own_pairing_findings`).

**The baseline** (`invariants-baseline.json` beside the manifest) lives here rather than in the
command because two surfaces give a verdict over these checks, and `counted_breaches` is the one
answer both read. `apply_baseline` compares on `(phase, check, subject, sha, clone)` — `clone`
set only on a local entry — and sets an entry
aside, with the reason, when this run could not have seen it again — its phase was not examined,
its check had a gap, or it was read from another clone's own evidence (a breach marked `local` — a
reflog, the stash, a remote-tracking ref, the usage ledger — carries the id of the clone that
wrote it, and goes stale only there); only the rest can be reported as no longer matching, each
with what git says about its commit. `write_baseline` refuses while a phase it covers is in flight,
takes the `index` lock around its read-then-write and refuses a hold it did not take itself, keeps
every set-aside entry, and returns what it removed. The baseline is a human's commit outside any phase commit,
since each of the plugin's commit classes would breach its own scope by carrying it.

`audit-state-scope` and `index-scope` sit next to `commit-scope` rather than at the end
because each asks that check's question about a different commit, and the three allow-lists
differ entry by entry — a task commit may stage the task's `files` and an audit-state commit
may not, and a manifest-index commit may stage the one path both the others forbid and
nothing whatever besides. Their `no-basis` case is shared and is its own: with
`journal.enabled` false there is nowhere either commit could announce itself, which is *not*
evidence that none was made. `index-scope` gives the phase's own manifest file its own breach
sentence — the mirror of the one the other two write about the index — because the pair in
one commit is the shape parallel phases conflict on, and reporting it like a stray README
would price the expensive mistake as the cheap one.

The verdict vocabulary is the design. `clean` / `breach` / `partial` / `no-basis` /
`not-applicable`, with `examined` beside each — so a check that looked at nothing prints the
loudest word rather than the calmest, and a finished phase whose branch was deleted at
sign-off answers `no-basis` about its reflog instead of `clean`. What it cannot see is in
the module docstring rather than left for a reader to discover: a dropped stash, a push from
another clone, and the manifest states written between two commits, which it counts from the
journal's `stateHash` rows instead of passing over.

**A bug no task holds rides the next commit that carries the plan.** `owned_index` takes a bug
row whole from the source index when its `taskId` is empty or names no task of any shard, no
task's `bugId` names it, and the row differs from the base index's; `changes["bugLinks"]` reports
it with no task. No phase owns such a row, so a close or a report would otherwise reach git only
through a state commit that carried the index whole, and the committed plan would go on calling a
closed bug open. The consequence is deliberate: a bug filed with no task reaches the branch with
the next task commit, so a filed bug the status gate fails on turns CI red there. A bug a task of
another phase holds is still that phase's to carry. The other phases' shards are read
(`other_shards`) only when a row names a task or has just lost one; the writer asks both HEAD's
copies and the working ones, the grader the commit's own, and a shard that cannot be read leaves
such a row where it is. A task commit takes no index lock, so the writer also keeps the parent's
row of a bug its shard does not link when another commit moved it after the decision
(`commit-task-work.py` `newer_bugs_kept`, with HEAD recorded before the working index is read):
the working row is then the older side.

### `plugins/audit/scripts/governance/_evidence_io.py`
Where a test-execution record lives, and what it is allowed to say.

`run-test-gate.py` already answers the two questions an exit code cannot — did the gate change
the tree, and did anything actually run — and then throws every answer away: it performs no disk
I/O at all. This module is the memory it never had.

**Not the journal, and the reason is the journal's own rule.** `_journal_io.DETAILS_KEYS` is an
allow-list whose three stated tests are that a key names a FIELD OF THE PLAN that moved, that it
is bounded, and that it exposes nothing new. An exit code, a duration and a check count fail the
first outright — they are things the plugin *observed about the machine* — and `MAX_DETAILS_BYTES`
would clip a multi-step run besides. So runs live here and the journal ANCHORS them by `runId`,
which is a plan field and passes all three.

**Not `<ledgerDir>` either.** That is local scratch which writes its own `.gitignore`; this is
evidence for an audit somebody hands to a client, so it sits beside the manifest and is committed,
exactly like the journal. The two differ in what they are for, not in where they belong.

Layout is `<evidence dir>/<YYYY-MM>.<writerId>.jsonl`, default `<manifest dir>/evidence`, with
`evidence.dir` as the override. One file per writer per month — the journal's argument and not a
decoration: two sessions in two git worktrees append at the same time, and a single shared file
would conflict on every merge, the one thing the sharded layout exists to avoid.

`evidence_dir()` derives from `manifestPath` rather than hardcoding, so a repo that moved its plan
does not end up with the record of it somewhere else; the resolution is deliberately the same
shape as `journal_dir()`, because two expressions of "where does this manifest keep its committed
record" would separate the trail from the evidence the first time a repo set an unusual path.

**What this plugin's recorders write is one function, `recorded_paths()`**: the index, every shard
it names, the journal directory and the filed returns' folder (`returns_dir()`, the
`returns/` part of the evidence directory, written by a filing after an executor's stamp is
taken) - and not the rest of the evidence directory, which no run writes any more. Every reader
leaving the recorder's own output out of a tree follows through it: the gate's reuse identity
and the steps it grades as naming a left-out path, the stamp's `content` field
(`stamp-verification.py`), the drive's code-moved check, and through `_invariants.record_rels`
the scoped commits and the paths a task may not declare. `rcp1` measures the set against what a
task, a phase and a full run really modify, by git status.
**The record directories themselves are one function, `record_places()`**: the journal directory
and the filed returns' folder, each as `(place, absolute path)`. `recorded_paths`, `record_rels`,
the task commit's staging (`stage_targets`), the state commit's allow-list (`state_targets`) and
the landing's pending and ignored-record checks (`close-phase.py`'s `pending_beyond_stamp` and
`ignored_stamp_refusal`) each read it rather than list the folders, and `returns_in()` is the
one definition of the returns' folder under an evidence directory, which the grader
(`_invariants._record_or_frozen`) asks for git's relative spelling. `rp1`-`rp7` in
`tests/test_commit_task_work.py` add a place to `record_places` and assert each reader names
it. The `meta` keys a recorded run writes
itself are `RECORDER_META_KEYS` - the boundary stamp and the full run's record and measured run -
which the gate's reuse key leaves out of the plan's meta (`rcp2`). A gate that reads the audit
plan reads the plugin's own bookkeeping as it stands, so a checker of that plan must resolve a
test-evidence pointer against the plan's run records.
`in_evidence()` is the membership question that pairs with it — is this path inside the record —
and its prefix test carries the separator, a boundary its cases assert from the outside, since a
prefix test without it admits every sibling whose name merely starts the same way.

**A row is assembled from named fields, never copied.** `row_for()` reads the keys it knows out of
the runner's result and nothing else, which is what makes *no runner output is ever written here* a
property of the writer rather than a habit each call site has to remember — the gate runner holds
full merged stdout in memory while it counts checks and scrapes paths, and none of it has a route
into this file. A **command the manifest publishes** is stored verbatim, because the plan already
carries it in plain text and storing it exposes nothing new; anything else falls back to
`command_facts()` — digest, byte length, program name. Paths go through the journal's
`repo_relative_or_token`, since this file is committed and an absolute path in it names somebody's
machine in a repository that goes to clients.

**Cuts announce themselves.** A run wider than `MAX_STEPS` or `MAX_PATHS` is trimmed and the row
carries the count of what went — and a row that *fit* carries no count at all, because a number
appearing only when non-zero cannot be told from one nobody computed. Three-valued fields keep
their shape end to end: an unknown tree stays `None` rather than flattening to the empty list a
truthy reader would call clean, and a step's `ran` keeps its `None` rather than vanishing into
"absent", which a reader could mistake for zero.

**A sweep step keeps what the sweep printed about its cases, beside `ran` and never in it.**
`sweep_cases()` reads a selftest sweep's output into `{"total", "files"}`: the total off its
`files ok, N cases` summary, and one `{"path", "cases"}` per file whose own count was printed -
an `ok` row's (`sweep_ok_counts`), or a red file's reprinted suite tally at the cases the suite
ran rather than the ones that passed (`sweep_red_counts`). A file the sweep printed no count for
(its quiet form prints no row per passing file) is absent, never given a share of the total.
`run-test-gate.py` stores it on the step as `SWEEP_CASES_KEY`; `_step` redacts each path and cuts
the list at `MAX_PATHS`, `filesDropped` counting what went, and `STEP_GRAMMAR` carries it into
the stored record. The list is sorted by path unless the caller names files to keep
(`sweep_cases(text, keep)`): those lead it, sorted, so the cut falls on the others. A task-scope run
names the task's own `tests.add` files (`declared_test_files`), because a full sweep's path order
opens with the hook directories and would otherwise cut the proof's own file; both sides are
compared under `sweep_path_key` (backslash read as `/`, a leading `./` dropped), and a kept path the
sweep printed no count for is still absent. `swk1`-`swk6` hold the order, the twin spellings and the
allow case, `swc6` and `swc7` the recorded task run and the scope that keeps nothing. `ran` stays `None` for a sweep - its total adds up the suites' own claims
rather than counting checks a runner watched - so no `measured` word or verdict moves; the one
reader is the drive's fix-by-gate binding, through `sweep_file_cases()`. `swr1`-`swr3` hold the
writer's cut and redaction and the reader's refusal of a malformed entry.

**A sweep step also keeps where its time went, as measurement only.** `_SWEEP_OK_ROW` already
tolerated the timing suffix the sweep's loud form prints; it now reads it. Each `files[]` entry
carries `seconds` off `[N.Ns]` and `slots` off `, K slots` (`sweep_ok_times`), and a row that printed
no seconds - or whose suffix counts blocks, which are processes and not slots - leaves the key off:
absent, never 0. `sweep_time_basis()` reads the same rows, before the per-file cut, and names the
`SWEEP_TIME_NAMED` longest files in one sentence (equal seconds ordered by path); `run-test-gate.py`
stores it on the step as `SWEEP_BASIS_KEY` (`sweepBasis`), absent when no row printed seconds. `_step`
redacts and bounds each segment (`SWEEP_BASIS_JOIN`) on its own, since one bound over the whole sentence
would clip the last path. Only a file graded ok is timed; a red file's row is not read for seconds. No
status, outcome or verdict reads any of it. `swt1`-`swt8` hold the reading, the absent keys, the CRLF
twin, the row and its grammar, the basis and its bound; `swc8` and `swc9` the gate's step. The
sweep's block lines (`  block   <path> <label>  [N.Ns]`) are read the same way: a staged suite's row
prints its blocks' sum, which cannot say whether one block held the wall clock, so
`sweep_block_times()` keeps the `SWEEP_BLOCKS_NAMED` longest blocks, longest first, as
`SWEEP_BLOCKS_KEY` (`sweepBlocks`) beside the basis - on the step, the row and the plan's record -
and absent when no block line printed; `swc10` and `swc11` hold it.

**A step can repeat another run's measurement.** On a `part-reused` row (`PART_REUSED`, the third
`verdictSource` word beside `reused` and absent), a copied step carries `reusedFrom`
(`STEP_REUSED_KEY`, kept to `runId` and `ts`) and `_step` writes no `durationMs` for it.
`step_repeated()` is the one reading of that key: `_gate_cost_walk` and `_matching_steps` skip such a
step, so `gate_mean_ms`, `step_mean_ms`, `gate_cost_ms` and the tallies count a step's time and its
run once, on the row that measured it. `reuse_candidate(..., steps=names)` finds the newest row that
measured every named step - a `part-reused` row qualifies for the steps it measured, never for a
whole-run repeat - and `measured_row()` returns a `part-reused` row itself, since it read the tree.

**`read_rows()` counts what it lost.** A torn line is skipped *and* counted, which is where this
departs from `usage_ledger.read_ledger`'s silent `continue`: that is right for telemetry and wrong
for evidence. It reports the file count too, because "no rows" and "no files" are different answers
and a bare list could not tell them apart. The **parse** is `_journal_io.rows_from_text`'s and only
the **counting rule** is local, so a row the chain grades and a row this returns can never be two
different things. `rowFiles` names, at each row's own index, the basename of the file it was read
from, so a caller that must say *which* file holds a run reads it from this one read instead of
walking the directory again with a decode of its own.

**One reader, two places: the ledger rows and the plan's records.** `read_rows()` returns the
union of the ledger's rows and every `lastRun` record the plan holds (`plan_bodies()` reads the
index and its shards as written, `records_of_bodies()` reads each record in the row's shape
through `record_row()`), one entry per `runId` — a run both hold stays the ledger's row, with the
record's `launch` token and `replacedLaunches` merged onto it when the row lacks them
(`with_records()`). **The plan is a required argument** (`read_rows(project, config, *,
manifest_path)`; None is a `ValueError`): every caller hands it the plan its own command was
handed, so in a project holding two plans a run recorded for one is not reused for, bound to or
found from the other, whose task ids may collide; a caller that was handed none says so by
passing `plan_file_of(project)`. **One walk over a plan's files** — `walk_plan(index, read,
label, join)` — holds the one rule for a file that will not read: its label is listed, never
skipped. `plan_bodies()` walks the disk with it, `subject_records()` reads through
`plan_bodies()`, and `close-phase.py`'s `tip_bodies()` walks the branch tip through git with
it, so a shard that will not read is named by all three with its file (`pw1`).
**The record is sufficient.** `run_record()` carries every key its row carries but those
`RECORD_NOT_CARRIED` names, each with its reason; `tests/test__evidence_io.py` (`rs1`-`rs3`)
reads the keys `row_for()` can write off its source and fails on one the record drops without a
reason. Past `RECORD_MAX_BYTES` a record cuts in `RECORD_CUT_ORDER` — the coverage paths first,
which decide nothing — and says each cut in `recordCut`. **`RECORD_MAX_BYTES` is the target the
cut holds a record to, not a ceiling it cannot pass:** the steps' failing lines, a full run's
`selectionMiss` and `dirtyOutside` are never in the cut order, because a verdict's basis, the
learning a full run exists for and a dirty tree read as clean are not things to lose for size, so a
record at every cap (`MAX_STEPS`, `MAX_FAILING`, `MAX_PATHS`) can exceed it. Those caps are the hard
bound; a task's record has always been able to pass the target the same way. **A repeat's record stores what it
shares with the run it carries once** (`finished_record()` = `bounded_record()` then
`shared_with_repeated()`): a subtree equal to the same one in `repeatedRun` is held there and
its path named under `SHARED_KEY`, and a whole repeat's steps - the carried run's, each naming
it - are named `steps` and derived again (`_copied_steps()`); `record_row()` asks
`resolved_shared()` first, so every reader of the seam reads either place as before, and a
path the carried run no longer holds is named under `SHARED_UNRESOLVED_KEY` rather than read
as absent (`tests/test__evidence_io.py` `sh1`-`sh4`). The entries a record supplied come
after every row; `rowSources[i]` says which place answered (`ROW_FROM_LEDGER` or
`ROW_FROM_RECORD`), and for a record `rowFiles[i]` is the plan file that holds it, relative to
the project — so a caller naming where a run lives names that file. `files`, `unreadable` and
`unreadableFiles` stay the ledger's; `records` counts the entries the plan added and
`unreadablePlanFiles` names a plan file that would not read. **A record that is not the
record's shape is said, never read and never raised on**: `record_problem()` reads it - and the
run it carries, and each base run its red's reading keeps - against the published
`$defs/lastRun` through `_json_schema`, the reader `validate-manifest` uses; such a record gives
no run, `unreadable_records()` names it with its file, scope, subject and first wrong field under
`unreadableRecords`, its label joins `unreadablePlanFiles`, and `plan_read_sentence()` is the one
bounded sentence every surface prints for both (`plan_unreadable()` gives the two plan-side
answers to a reader that reads no ledger, and `plan_unreadable_records()` is the one door
`/audit:status`, the report and the panel ask it through: it resolves the project as every reader
does and, when the read itself raises, answers one whole-plan entry rather than an empty list).
A record that will not read still names the run it carries, and `unreadable_record_runs()` hands
that back beside the same entry (`_plan_records` puts `runId` on the problem it finds), so a
reader asking which run a cache points at - `tools/check-example-ledgers.py` - can tell a pointer
naming a corrupt record, a FINDING, from one naming no record at all;
`plan_run_entries()` is every run the plan records, off the plan alone, which `read_rows`'
`records` is not (it counts only the runs no ledger row also holds). A writer replacing such a record reads it as no record
(`readable_record()`). **Where a record sits is its identity**: `record_row()` drops every key
`RECORD_NOT_CARRIED` and `RECORD_ONLY_KEYS` name before it applies the placement, giving back of
the record's own keys only `RECORD_ONLY_READ`, and `_record_of()` leaves `RECORD_ONLY_KEYS` out of
the record of a run, so a row read back from a record cannot carry another record's markers into a
new one (`id1`-`id4`). An absent evidence directory is
said, never counted: `ledgerAbsent` carries the sentence naming the directory and that the runs
read are the records, and is None when the directory exists. A repeat's record carries the run
it repeated whole (`REPEATED_RUN_KEY`, written by `run_record()` from its `source`), so a reader
following `reusedFrom` reaches the measured run from the record alone; that run is read before
the record repeating it, because `oldest_first` gives a tie of moments to the entry read later.
A group member's copy (`gradedBy`) is read under its carrier, as the ledger holds it. The drive
finds the run it launched by that token (`run_by_launch()`), and `_verdict_binding` and
`close-phase.py` read the same union — the latter at the branch's tip.

**Every row is hash-chained, with the trail's chain and not a second one.** `append_row()` links
each row onto the file's tail — `prev`, then `hash` over the canonical row, seeded from the file's
own basename by `genesis_prev()` — and `verify()` reads the links back. All of it is spelled with
`_journal_io`'s `row_hash`, `genesis_prev` and `canonical`: a ledger with a chain of its own
invention would be a second answer to *was this row edited*, free to disagree with the trail beside
it. Before this, the record of the **measurement** was the one committed file here a string replace
could edit with every verdict in the tree staying green. The append now takes the journal's file
lock and **raises** when it cannot — `prev` is read off the tail, so two writers that both read it
would write the same link and manufacture a break that reads exactly like a deleted run.

**It does not replace the journal anchor, and the module says what each layer reaches.** The chain
catches an edited row, a deleted or reordered one, and a whole file dropped over another writer's —
and it is the only one of the three that answers with a FINDING. The anchor `record()` writes is
the weaker layer, not the fallback: it is a warning, it is compared only against the newest trail
row naming the file, and a row written through `append_row()` alone is anchored by nothing. The one
rewrite the chain cannot see — every row rewritten and every hash recomputed forward — is git's.

**A row written before the chain existed is a counted warning, never a finding.** Grading those as
tampering would turn this check's first run red in every project that upgrades, and a check whose
opening verdict is a wall of findings nobody means to act on is one its reader learns to skip. The
gap closes where a row is appended: `link_after()` hashes an unchained row to make the `prev` of
whatever follows, so a row appended puts every row before it in its file under the chain - and no
recorded run appends one any more, so a ledger file stays as its last append left it. What *is* a finding is an
unchained row **after** a chained one — without that the chain is opt-out, since deleting two keys
would put a row back outside it — and the finding names the innocent reading (an older copy of the
plugin appended it) rather than asserting forgery, because nothing there can tell the two apart.
`audit-journal.py verify` is the command that prints both records' verdicts and exits non-zero when
either has findings.

**The manifest pointer is a cache, and the write that updates it is the one allowed to fail.**
`write_pointer()` puts three keys — `runId`, `status`, `at` — on the task or the phase, **in the
shard and never the index**: a phase run that touched the index is what makes two parallel phases
conflict on merge. Every `written: False` is a designed outcome carrying a sentence, not an error
path. A pointer is written in the same plan-file write as its record; a pointer `write_pointer()`
refuses names `--reconcile`, and no command of the plugin calls `write_pointer()` on its own any more.

**Every write of a plan file here goes through `write_plan_file()`, under the lock the verbs
take.** It takes `SHARD_LOCK` — `index`, the lock every `audit-task.py` verb (`_under_lock`), the
panel (`_panel_write.LOCK_NAME`) and close-phase (`under_index_lock`) take for their own
read-modify-write — reads the file only once the lock is held, hands that read to the caller's
change, and saves what comes back; the pointer, the record, `reconcile()` and the evidence
boundary all write through it, and `tests/test__evidence_io.py`'s `lk1` reads the module's AST and
fails a save or an acquire anywhere else. The writers used to take `phase-<id>` instead, which no
verb takes for a write, so a record and a verb's write of one shard excluded nothing and the
later one wrote its stale read back over the other (`lr4`/`lr5` drive a real verb against it, in
both orders). The phase lock is not taken as well: it is a claim on a phase's *run* — `start`'s
hand-off claim, the drive's phase run — and guards no write, so it would only refuse a record
because another session holds the phase; and one lock leaves no order to keep (`start` takes
`phase-<id>` while it holds `index`). A gate the drive launches meets `index` alone, which the
drive holds only for a verb's write. **The lock is one per plan, not one per shard**, because the
verbs' and the panel's lock already is: every plan-file write, of any shard and of the index,
excludes every other. What that costs is a queue — a wave's members recording at one moment
wait behind each other, each record holding the lock for one read and one write of its shard —
and a member still waiting past `RECORD_WAIT_SECONDS` exits 3 with nothing written - its record
was the run's only copy - and the line saying to re-run it. The queue's length is measured, not written here: time
`write_record` on a copy of the plan, alone and with members started together. `shard_lock_state()` answers `free` / `ours` / `held` /
`stale` / `unlockable`, and **`ours` exists because `_locks.acquire` is not re-entrant** — a gate
a verb launched under its own hold meets the lock that hold already has, so the holder is
*compared* rather than the lock re-taken. A live holder is waited out (`wait`, `_locks`'
`WAIT_SECONDS` unless the writer passes its own) and then refused with the file untouched; a dead
holder is not taken over here — that is a human's decision — and the refusal says what happened,
then what to run: release it (`audit-lock.py release index --force`), then the writer's own
repair.

**A held lock and an unwritable claim are two refusals, worded apart, and both refuse the work.**
A claim another live run holds is refused, after the wait, in `INDEX_BUSY_HEAD`'s sentence, and
`index_lock_busy()` is the one reading of it: the drive reads the gate runner's exit 3 through it,
so a record refused on a busy lock stops the drive on `stop-index-lock` — wait, and run next again,
the rule a verb's exit 3 already had — while an exit 3 for any other reason is the generic stop.
A claim that could not be *written* (a lock directory this run cannot write) names no holder, so
`unwritable_claim_reason()` says that and says it is not a report the lock is held. `_locks` calls
that state refusing the lock and not the work, leaving the work to a caller's other guard; a plan
writer has none, and the panel's writer and both repairs already refuse on it, so this helper
refuses too, once for every caller: a record written unlocked beside a verb mid-write is a loss
nothing reports, where a refused record is exit 3 and says no file holds the run.
**The realistic way a record waits out its bound** is the commit verb: `commit-task-work.py
--state` on a sharded plan holds `index` across its `git commit`, so a project's slow pre-commit
hook keeps a wave sibling's record waiting for as long as the hook runs.

**Every other writer of a plan file reads behind the lock, refuses on a change since its read, or
is named below as outside the rule — and a lint holds that.** `_deps.plan_writer_violations()`
(under `_deps.py` above) places every function that decides a written path, each plan writer with
the case showing it reads behind the lock — the two repairs re-read the plan inside their locked
section and save only that read (`rc12`, `rt16`), and refuse when the window took every row they
found (`rc13`, `rt17`); the layout converter, run under a lock its command's document takes by
hand, refuses a plan that changed since its read (`ml1`: a gate of the same session is answered
as that lock's holder and wrote mid-conversion, which the converter's save then dropped), and a
write landing after that re-read, during the save of every shard and the index, is still lost.
The merge driver's `resolve` is inside the rule too, though it reads no plan file at all: it
builds every file from git's commits, so under `index` and before its first write it asks each
target what it holds, and refuses the whole write, naming each file and the commands that put it
back, when one holds anything but what `resolve` is about to write or **what git's merge left
there, as git itself answers it** — `git merge-tree --write-tree HEAD MERGE_HEAD`, the same merge
machinery run again with no work tree, each blob read through checkout's filters — never the index,
which `git add` and `git add -u` move while the merge is stopped (`rw1`: a run record written into
a shard the merge left clean survives with nothing written; `rw7`: the same write staged by name,
staged by `git add -u`, staged then written again, and a conflicted shard resolved by hand and
staged, are each refused, and `rw7b` runs the commands each refusal names; `rw9`: on a CRLF work
tree; `rw10`: with no driver installed; `rw5`: a `resolve` stopped after its first file is
completed by the next call). A conflicted file is held to the same equality as a clean one:
markers say nothing about whether someone typed between them (`rw11`: an edit inside the block,
the same edit staged, and a deleted marker line are each refused). A marker line may differ from
git's answer only by its label, and only by a label git or this driver would write there - one
that names the commit its marker stands for, HEAD's, MERGE_HEAD's or a merge base's (`rw11c`:
git's own markers, labelled with the branch name as typed, are written over; `rw19`: a note
typed on a marker line, or trailing spaces after its label, is refused). The marker run is the
file's `conflict-marker-size`, and the rebuild below writes the conflict in the repository's
`merge.conflictStyle` (`rw20`: diff3, zdiff3 and markers of nine, on both paths).
A plan file replaced by a symbolic link is refused whatever it points to (`rw14`); a committed plan
file that cannot be read - a byte order mark - is refused with the reader's sentence (`rw13`).
Where git cannot give that answer (any exit but 0 or 1 - a git before 2.38 has no
`--write-tree`), the merge is rebuilt from its commits path by path, through the file's merge
driver or `git merge-file`; that rebuild cannot know a merge base git built from several, the
histogram diff merge-ort runs, or an `-X` option, so a file git merged otherwise is refused,
never written over, and the refusal says the reference was rebuilt (`rw17`). `rw16` runs both
over every fixture and names each place they may differ, with the fixture that shows it. With
the driver configured, `git merge -X ours` stops on the plan as the merge without it does and
`resolve` completes; without the driver the option decides every hunk and the merge does not stop
(`rw18`). **Writes no plugin lock
covers:** git
writes plan files with no lock — a merge or fast-forward in the parent checkout (`ml2` holds that a
merge rewrites a shard while another session holds `index`), a member tree's records refresh, which
checks committed record paths out in that member tree, and the merge driver, whose `%A` file git
moves into the work tree itself. Each is safe only where no plugin writer runs in the same tree at
that moment: the parent checkout's merge runs at close, after the phase's writers are done and
before its stamp (taken under `index`) re-reads the result; a records refresh is `git checkout
<head> -- <records>` in the member tree, run by the drive's gate step for that member before the
member's gate records anything there; the driver runs inside a git merge,
whose result lands as one commit; and a task tree's files put back from its kept copy
(`_worktrees`' restore of a moved or set-aside tree) are written by that tree's own move with no
index lock, and nothing here establishes that no writer of that member's plan runs at that moment. A plugin writer running in that tree beside any of them can
lose a write, and nothing detects it.

**The record is the run, and its write is not allowed to fail quietly.** `write_record()` puts
`lastRun` (`RECORD_KEY`) on the subject — the run whole, built by `run_record()` from the run
`row_for()` built in memory (no row is appended for a task or phase run: the record is its only
copy), the machine and attribution lines printed beside it, and a `--launch`
token — with the pointer derived from it (`pointer_from_record()`) beside it, and, for a task
run, the gate and selection stages `record_stages()` builds appended to the task's `timing`
(`_task_timing.append_run_stages`), all in **one read and one write of the shard through
`write_plan_file()`**. Unlike the pointer, the lock is **waited for** for `RECORD_WAIT_SECONDS`,
so a verb that wrote while the record waited keeps what it wrote; a lock still held past the
wait is refused with the shard untouched, and `run-test-gate.py` makes that exit 3. **A plan that
states no `meta.evidenceSince` is stamped in that same acquisition** — `write_plan_file()`'s
`index` and `index_change`, the index's `since_change()` ahead of the shard's record, both files
read and changed before either is saved, the record saved first (a save failing between the two
leaves a record with no stamp, never a stamp naming a run no file holds — `bu10`, `bu11`) and one
save in the one-file layout — from `derive_since()`, the
earliest run the plan and its ledger hold with this record's run, so a record never stands beside
an undated boundary; a stamp the index already states is left as it is (`bu6`, `bu7`). Records
beside no stamp and no ledger row as early (an earlier release's plan, a hand edit) make
`boundary_of()` answer *not established* — the earliest record bounds the start from above and
the reading is listed in `unknown`, which the gate refuses an excuse on (`bu2`, `bu8`, `bu9`).
Replaced,
never appended, so a record's size is the gate's width — `MAX_STEPS` steps of at most
`MAX_FAILING` failing lines at the journal's value bound. **A repeated verdict carries the run it
repeated** (`repeat_carried()`): that run whole under `repeatedRun` (`REPEATED_RUN_KEY`) and, for
a whole repeat, its steps, each naming the run it came from — found by `repeat_source()`, the one
lookup every writer of a record asks: among every run the ledger and the plan's records hold, then,
under the lock, the record the write replaces when that is the run (by the reuse rule it is the
subject's newest). `reconcile()` asks it too, so a repeat whose source is held only as the record
it replaces carries that run rather than writing the unread marker over its only copy. When none
holds it, `repeatedRunUnread` (`REPEAT_UNREAD_KEY`) names the
run and says its steps are not carried; a reader asks `repeatedRun` first and this only when it is
absent. A whole repeat's `startedAt` is absent and its `durationMs` is its own lookup's; the run it
repeated keeps its own under `repeatedRun`. A subtree equal to the carried run's, and a whole
repeat's steps, are stored once, in `repeatedRun`, and named under `sharedWithRepeated`
(`shared_with_repeated()`); `record_row()` gives them back through `resolved_shared()`, and the
schema's two arms are exclusive (`oneOf`): a record holds `steps`, or names them in that list
beside the `repeatedRun` they are given back from (`rk8`). `rk1` in
`tests/test__evidence_io.py` validates every shape the writer composes - one run per status the
runner records, read off the schema's status table, and a group member's copy composed through
the verb's `_group_record` - against the schema, `rk7` reads each through `record_problem()`, and
`rk2` holds each table - `RECORD_CUT_ORDER`, what `NEVER_SHARED_KEYS` leaves shareable, the keys only
a record holds - to what its walk reached, each its own conjunct, so an emptied walk fails.
`subject_records()` reads every record a plan's files hold.

**`reconcile()` is that repair**, and it is why the refusal is affordable: it re-derives every
pointer from the ledger and from each subject's record, the newer of the two — a pointer
deleted from a plan whose ledger holds no row is restored from the record, and a ledger row
newer than the record (a record write that was refused) rewrites the record from that row in
the same write, so the pointer and `lastRun` name one run, a repeat's carrying the run it
repeated even when that run is held only as the record being replaced (`rv5`) — newest run per
subject **by `ts` and never by file position** (rows land in
one file per writer per month, so two worktrees concatenate in no meaningful order). Running it
over an already-correct plan moves nothing and says so — a repair that rewrote a correct pointer
would put a fresh journal row on every invocation, a trail of transitions that never happened. A
reconcile that could not finish reports the subjects it left behind rather than returning a smaller
number. A subject whose own record would not read is one of them: that record may hold its newest
run, so it is refused, named with the record's file and field, and left exactly as it is - never
caught up to an older ledger run - while every other subject is reconciled as before, and the
refusal under the plan-file lock is the same (`nu1`-`nu7`).

**The rule is a property of the read, not a list of the readers that ask it.** After
`read_rows()`, a subject whose own record would not read has no row a reader selecting by the
subject's ids can take as that subject's newest run, verdict or repeat: the record stands as a row
of its own (`unreadableRecord`, run id `unreadable-record:<scope>:<subject>`, no status, sorted
newest by `oldest_first`), and every older run the subject holds - a task's on any gate, under its
id or one it was moved from, a phase's own with no task; a full or base run is never touched - is
kept with its `taskId`/`phaseId` moved under `withheldFrom`. A reader that looks a run up by its run
id still finds it, and a tally that counts what ran reads it back under the work it measured
(`measured_rows()`). The remedy the reader prints names the command that measures the subject
again. `wh0`-`wh9` ask the read's rows with every filter a reader has been seen to write by hand;
`bb0` and its siblings run every command that reads runs - derived from the tree, each listed in
`_BB_ENTRIES` with its invocation or the reason it is not run, the table checked both ways, and
the drive's own sites in `_BB_DRIVE_SITES` the same way - over a fixture whose newest red is held
only as a malformed record beside an older green, malformed three ways. `newest_or_unreadable()` is
still the answer a function that reduces to one row asks, and `nu6` derives the functions that call
a named picker; it cannot see a reader that filters by hand, which is why it no longer carries the
rule. The binding picks among the runs of the work it binds through `own_runs()` - the one
selection the member check at landing shares - and refuses when the newest of them stands for a
record that would not read.

**A run is held by the subject it measured.** A task's run on its phase's gate is the task's record,
saying so with `gateSource` "phase", and `record_row()` reads it back as its ledger row reads (scope
`phase`, the task's id); the phase's record is written only by a run of the phase. Every reader
groups runs by that holder (`holder_key()`), so a task's green never replaces the phase's newest.

**A record reaches a reader only as its projection through `RECORD_GRAMMAR`.** The table names
each field a record carries and the shape the writer gives it - an enumeration for a word
(`status`, `gateSource`, `verdictSource`), the writer's own stamp for a moment, counts, lists, and
a table of its own for each object, a run nested in the record read by the record's own table.
`project_record()` is the one door: the share resolved, then every field through its grammar; a
field that fails makes the record unreadable, named by its path, and a field the table does not
name is not carried, so no reader can read it. The writer meets the same table at
`finished_record()`, every write of a record's one egress, through `stored_record()`; `pj1` holds
the writer's records equal to their projection over every situation the recorder meets, and reads
each record the composer hands that egress before the table touches it, since a field the composer
builds and the table omits would be dropped on both sides alike and stay equal. The shape
is the writer's strictly - a bare date, a lowercase stamp, a word it never writes are refused - on
purpose, since no released version ever wrote a run record. The runner's own words that this module
only carries (a step's `measured` and `outcome`) are held as non-blank words, the shape this
writer emits for them. **The ledger's rows do not come through this door**: released versions wrote
them, and their shape is not today's writer's (rows of an older writer carry no `gateSource`), so a
hand-edited row is read as written and only `verify`'s hash chain names it.

**What makes a record unreadable is one list, `READER_RULES`, asked beside the schema**: a key its
holder - the task, or the phase outside its tasks - writes twice (`holder_duplicate_problem()`, over
`DuplicatedKeys` from `plan_json()`, which is `_manifest_io`'s door parse with nothing refused: the
walk and the branch tip take it), a key written twice above the holder whose value holds it - a
phase's `tasks`, the index's `phases` (`container_twice_problem()`, the latter marked by
`walk_plan()` as `HeldUnderTwice`) - a share that would rewrite a verdict, and the projection.
`_plan_records()` asks them for every reader, and `held_record()` for a writer under the lock;
`write_plan_file()` reads its file through the door (`_manifest_io.read_json`), which refuses one
that writes any key twice before `change` sees it, naming the way out - delete the copy not meant
by hand, then record again. `rf1` proves, over every
`.py` under the plugin's `scripts/` and `hooks/` and `.claude/hooks/`, that every load of a record's
key sits in a door `_RF_DOORS` names; it cannot see the key bound to another name, `getattr`, a walk
over a holder's items, or a reader that is not Python. `rf2` breaks every leaf the table holds and
fails when one is not named; `rf3` takes away each field an object of the table requires, at every
depth, and `rf4` plants a key the table does not name in each of those objects, which neither the
writer's egress nor the projection may keep. The plan's other readers go through the same door
and refuse the file outright (see `_manifest_io.py`'s *one door*), so the stricter rule here is
what remains for the reads that must still answer for the rest of the plan. The release guard
refuses such a plan for itself.
`validate-manifest.py` warns on each record `reader_rule_problems()` lists.

**The subject's newest run decides whether anything is repeated.** `reuse_candidate()` takes the
newest measurement of an identity only while no newer run held by the same subject
(`holder_key()`) stands under another identity or on the other gate.

**A repeat is made only from a run its caller named.** The identity is the key a candidate is
found by, not a reason to trust it: the record is plain JSON a session running as the same user
can rewrite, and no key can be kept from such a session. So the recorder repeats `reuse_candidate()`'s row
only when `--reuse-only RUNID:DIGEST` names its `runId` and `record_digest()` of the record as read
equals the named digest; `reuse_refusal()` says which refusal it is otherwise (not named, digest
differs, nothing matched), and a run that measured over a refused row prints that row's id. The
recorder prints the digest of the record as the save stores it (`stored_record_digest()`: the
save's own scrub, then `record_digest()`), so a step command holding a machine path digests the
same on both sides. A newer unnamed row is never passed over for an older named one: the newest
still decides. `drive-phase.py` names only runs it started — read off its own subprocess's output,
or for a background run off the `--receipt` file that run writes (`launched_name()`) — kept as a
`measured` start mark, and at sign-off as the held green's `named` list (`held_names()`); a
start's first gate run names nothing and measures. The sign-off's `named` list is kept **across
heads** for the phase it was measured for: a commit that changes only plan state moves HEAD and
leaves the measured tree as it was, so the inline run and the background launch
(`launch_phase_gate()`) both pass the list as `--reuse-only` and the runner decides by content
identity — a changed byte, gate or meta measures, as does a dirty tree, a muted or timed-out row,
an unnamed run or a digest that differs. Only the reuse with no runner call, `held_gate_binds()`,
stays bound to the exact head. `--full` and `--base-of` runs do not repeat
through this path at all.

**A declared list that only grew repeats the run it grew after.** The identity holds the files
the work declares, and a scope widened after a green run - the task's own changelog fragment, a
document it reads - changed that part while every byte the gate reads stayed the same, so the
same suites were measured again over the same tree. A measured task or phase row therefore also
carries the identity with the declared files left out and the files beside it
(`_evidence_io.REUSE_SCOPE_KEY`). When no row matches the full identity, `widened_candidate()`
takes the subject's newest measured row matching that key whose declared files are all still
declared, whose run moved nothing in the tree (`treeMutated` an empty list), and which no mute
excused, and the recorder repeats it under the same `--reuse-only` naming. The declared files reach
the verdict only through the paths a run moved and through a red that names an undeclared dirty
file, so with nothing moved and a list that only grew the word cannot differ; a list that dropped
a file is measured. The repeat reads the declared files itself (`run-test-gate.widened_result()`
writes its own `testedState`), and the committer's digest binding, the drive's `red_outdated` and
`held_green_moved` read that reading (`reading_row()`), so the repeat binds to the list as it
stands; it carries no reach copied from the shorter list. `wru1` and `wru2` in
`tests/test_run_test_gate.py` hold the repeat and the dropped-file twin, the `wc` cases in
`tests/test__evidence_io.py` each refusal.

**The plan-movement row is the second of C4's two events.** `task.testEvidence` /
`phase.testEvidence` is written **only after the pointer lands**, naming both ends of the move; a
refused write returns before reaching it, so the chain can never assert a transition that did not
happen. That is why it is a separate action from the anchor below, whose subject is the evidence
file and which was true the moment it was written.

**That row also keeps the run's verdict and why.** `lastRun` shows a subject's newest run
only, so `_verdict_details()` puts onto the row what a later run would otherwise replace:
`status`, the `failed` step names, `failTail` (the failing lines of its steps, a quarantined step's
left out, cut by the journal to one `_excerpt` excerpt), `gateDigest`, `durationMs` and `scope`
(the gate that measured it, which on a task's row may be its phase's). A field the run does not
hold is left out. Every writer that reaches `_say_moved()` hands it the run itself, so a pointer
`reconcile()` restores from a record says what the record says.

**A full run is recorded in the plan as every other run is.** Each record written also appends a
`full.run` journal row (`runId`, `status`, the tested `head`, `scope`, `durationMs`), which stays
when a later run replaces the record; a refused record appends none (`pf9`, `pf10`). Both this row
and `phase.ci` are advisory: with `journal.enabled` false there is none, and an append that fails
is not reported.
`write_full_record()` writes the
newest full run of any verdict as the index's `meta.lastFullRun` — `run_record()`'s shape and its
`RECORD_MAX_BYTES` bound, its steps, observations and `selectionMiss` — and, when that run was
measured (`measured_full_summary()`: `_measurement_disqualification()` passed against the gate it
ran), `meta.lastMeasuredFullRun` in `held_run_record()`'s shape, in one `write_plan_file()` save
that also stamps `meta.evidenceSince` when the plan states none (`since_change()`), since no ledger
row is left to date the boundary from. `full_run_entries()` reads both back for `read_rows()`,
ahead of the phases' records, as scope-`full` rows: the record through `record_row()`, the
measured run through `held_run_row()`; a run both name is the record's row, judged measured
through the summary's commands digest, because the plan's save scrubs a machine path out of a
step's command where the frozen ledger kept it verbatim. `full_record_rule_problems()` asks the
record the reader's rules for `validate-manifest`. No row is appended and no journal row anchors
the run — `ACTION_RECORDED` stays for the anchors older releases wrote — so a full run that a newer
one replaced is no longer resolvable by its id, and an older full run is read off its frozen row
while that row is there.

**`evidence-committed` is `audit-state-scope`'s other half.** That one grades what a commit
*staged*; this grades what the committed plan *points at*. A `testEvidence` block points at its
holder's own record in the plan, or — written by an earlier release — at a row in the ledger, so a
pointer is backed when the committed holder's record (read through `readable_record`) names its run
or a committed row does. A pointer naming neither is a plan referring to evidence that did not
travel with it — and the working tree is exactly where that looks fine, which
is why both the listing and the reading come from `HEAD` rather than from disk. The claim is
narrower than the invariant and the difference is stated: it asks about HEAD, not about every state
the phase ever committed, because a pointer briefly unsupported and since repaired is not a fault a
reader can act on. An evidence directory outside the git root is **not-applicable, never a breach** —
it cannot be committed there at all, so the plan is not at fault for naming rows git was never going
to hold. A torn committed row is a **gap**: it says a row could not be read, never that a pointer is
unsupported.

**`full_status()` answers the third place's own question from recorded full runs alone**, never
from a cached verdict: WHOLE only when a scope-`full` row that is green, measured, clean and running
the runnable `meta.fullGate` verbatim has a head `_worktrees.merged_into` (git ancestry, never
string equality) finds containing the phase's `mergedHead` - or, when none does, one whose recorded
identity (`reuseKey` and `reuseParts`) holds at `mergedHead`: `_same_content_basis()` asks git for
the paths differing between the run's head and that commit and finds none outside the identity's
recorded excluded paths, with the identity's gate equal to the declared one. The diff covers the
directory the run measured: the identity records that directory's `git rev-parse --show-prefix`
(`reuseParts.prefix`), and git is asked from the repository's top with `--relative` set to it, so a
`meta.gitRoot` naming a subdirectory of the measured project cannot hide a change beside it; a row
with no recorded prefix does not take the route. Nor does one whose declared full gate names a path
the identity leaves out - the plan, its shards, the journal - read by the same `grades_left_out`
the phase and task reuse asks (it lives in `_evidence_io`, and `run-test-gate.py` reaches it
there), because such an entry grades bytes the comparison never looks at. That is the route a
`--no-ff` merge made after a green full run settles by; its basis names the run, the match and
`FULL_IDENTITY_REUSE_LIMIT` (environment, clock, network and flaky checks are outside it), a row
with no identity is judged by ancestry alone, ancestry wins wherever both hold, and a run carrying
a mute or a step that timed out or exited non-zero never settles this way. Only a row carrying the
identity can take the route, and a held run (`held_run_record()`) keeps none. PROVISIONAL when
every such row falls short of that, UNKNOWN when the phase carries no `mergedHead` or git itself could not say, and
NOT_DECLARED when the plan names no runnable third place at all.

**The plan holds the full runs each phase's answer is read from** (`phase.fullGateRuns`), so the
answer survives without a ledger. `run-test-gate.py --full --record` writes the plan's full-run
record (`write_full_record()`, above), then `hold_full_run()` offers the run to every started phase
not already reading whole — merged or not,
since a run on a branch tip is what a fast-forward landing is certified by; a pending phase is
offered nothing. `held_choice()` keeps at most two runs a phase: the best-ranked for it and the
newest, and never replaces one that reads whole, so a later red run changes no byte of a phase. A held run
is an id, moment, head, `status` and the count and digest of its commands (`held_run_record()`);
`records_of_bodies()` gives each back as a scope-`full` row, and `_measurement_disqualification()`
reads it against the gate declared now. A held value of another shape certifies nothing and the
basis names it (`held_runs_problems()`). Every plan file is written through `write_plan_file()`
under the `index` lock, after `added_findings()` — the one copy of "only what this write adds
refuses", which `full-gate.py`'s `ci` record is checked by too — accepts the plan with the change
in place.

**`full_gate()` is the one list a full run is counted against**: `meta.fullGate` resolved, with
every review-only entry (`_manifest_vocab.review_only_entry`, judged on the raw `buildCommands`
value before any `nodePreamble`) left out and named under `reviewOnly`. The runner records exactly
its `commands`, and the release guard, the status, the report, the panel, the doctor and
`full-gate.py` all read `full_gate_commands()`, so a green run of `[ok, claimsMatchCode]` is a
whole run everywhere, and a fullGate holding only review-only entries reads as no third place
everywhere rather than as a red that holds the push and the release.

**`row_is_red()` is the one reading of "this run exited red"**: every `status` but `passed`
(`RUN_PASSED`), because `run-test-gate.py` exits 0 exactly then — so a status no writer has
produced yet, or none at all, is red rather than a pass nobody measured. The measurement rule
above and `full-gate.py`'s `--learn-from` refusal both ask it rather than comparing the word
themselves.

**`pin_suite()` is where a runner's spelling of a suite becomes a tracked path.** A runner names
a suite from whatever directory it was started in, and a derived gate, a coupling and a bug spell
it from the project root. `suite_listing()` asks `git ls-files` from the project once per reader,
and `pin_suite()` normalizes the spelling (`project_relative()`: an absolute one inside the
project becomes relative, one outside it is refused), then keeps the ONE path `resolve_named()`
matches among the tracked files plus the spelling itself when it exists from the root — so a
spelling on disk that also has deeper tracked twins pins to none of them, and a spelling that
sibling packages both end in pins to none of them; either way the reason names the candidates.
Where git cannot list, a spelling on disk from the root is kept as written and any other is
refused naming the listing failure; a path holding a control character is refused
(`shell_unsafe()`). `pin_suites()` is the all-or-none form `audit-task.py add --failing-from`
narrows a fix task's gate with. `selection_miss()` pins each named suite before asking whether a
derived gate listed it, so a name that pins to no path, or to several, is a
`SELECTION MISS not asked of` line rather than a listed suite; `full-gate.py` pins each miss
before `couple` and `bug-add`; and `own_miss()` is the one reading of "this row lists that suite
as its own miss", which `full-gate.py`'s catch credit and `couple --caught`'s refusal both ask.
Crediting a catch to a coupling is a different question — which coupled key a name fits — and
both of those ask `resolve_named()` over the coupled keys directly.

**A base run.** `base_run()` is the one reading of "the newest run that tested this commit
itself": at that head, on a clean tree, by none of the excluded tasks, and running a step of the
given names or - since a derived step's name carries its suite list (`derived_step_suites()`) - a
step known to have run one of the given suites (`step_runs_suite()`). A row filed under
`BASE_SCOPE` is a run of a commit rather than of a subject: a landed task's commit
(`run-test-gate.py --landed`, below), or a task run's red steps at its base (`--base-of`), naming
that run under `BASE_OF_KEY`; `subject_key()` gives it no subject, so no pointer is written or
reconciled onto it. `base_row_for()` is the one selection of that run for a set of red steps, and
`base_unmeasured()` names the red steps it did not measure (`[]` when it measured every one) -
the question a base run answers, asked before one starts; a base step answers only when it
reached a verdict (`step_answered()`, read by `base_step()`), so one that timed out or was killed
measured nothing. A base run is also KEPT where the red's
reading lives: `keep_base()` first appends the run's `base.run` journal row (red or green, kept
or refused; the base commit as `head`), then puts it on the red task's record, under the reading's own
`BASE_RUNS_KEY` (`baseRed.baseRuns`, keyed by the reading's base commit, the newest
`MAX_KEPT_BASE_RUNS`); `carry_kept_bases()` carries it to the record that replaces it while that
run's reading names the same commit; `records_of_bodies()` gives each back as the base-scope row it
was, so the one reader finds it with no ledger. It is last in `RECORD_CUT_ORDER`: a record over its
bound loses it before anything a reader decides on, and a lost one is a base measured again. The
`kb` cases drive it.

**A base measured suite by suite.** A base run that runs a red declared entry's spelling over the
suites the red named, rather than the whole entry, records that call under
`base_suites_step_name()`: the entry's name joined to one part of the `DERIVED_BASE_ARM` arm
listing the suites, so `derived_step_suites()` and `step_runs_suite()` know which suites it ran,
`base_suites_of()` reads the pair back, and `base_step()` never takes it for the whole entry - a
step that ran one suite cannot answer for one it never ran. `suite_base_step()` is the base step
answering one suite of a red declared step (the same name, the suite listed, answered, and -
where both carry a command - the red step's command once the listed suites are taken out,
`_same_call_over()`), and `suite_base_run()` the newest clean-tree run at a commit holding one:
the reuse is keyed by commit and suite, so two base runs over different suites together answer a
red naming both. `base_unmeasured()` answers a red declared step this way once any such run at
its commit holds a per-suite base step of its name, naming `<name>: <suite>` for a suite none
ran; a whole-step base of the same name still answers every suite, and with no per-suite base,
or a red naming no suite or more than its row carries, the step is answered whole as before. The
`bsu` cases drive it.

**A joined step.** A task's declared entry and the affected steps run as one call are recorded as
one step named `joined_step_name()` of the entry and each affected step's name, separated by
`JOINED_STEP_SEPARATOR`. The name carries both lists, rather than a key on the step, because
every reader of a row's steps already reads the name. `step_parts()` is the one reader of what a
step covers - `(entry, [affected names])`, the entry only at the head of the name - and
`declared_steps()`, `derived_step_suites()` and `step_runs_suite()` answer through it, so a joined
step reads as its entry to the binding and as its affected suites to the base lookup, and every
older name reads as it did (`jst1`-`jst6`).

**The foreground bound.** `FOREGROUND_BOUND_MS` is the one statement of how long the Bash tool
keeps a command in the foreground, and `outlives_foreground()` the one comparison against it:
the writer's brief leaves a step past it to the drive's gate (`audit-lookup.py`), and the drive
leaves a gate past it to the background (`drive-phase.py`'s `gate_in_background`).
`gate_mean_ms()` is a gate's recorded mean - its steps' `step_mean_ms()` summed, beside the
fewest runs any of them was measured over - and None while any step is unmeasured. A mean reads
only the rows whose status is a verdict (`MEASURED_STATUSES`): a run that could not start, was
cancelled or was stopped at its bound timed its steps for as long as they were let run, which
would make a slow gate read fast.

### `plugins/audit/scripts/governance/_suite_command.py`
Which command runs the suites a task adds, derived from the commands the plan
already spells. `own_suite_command` cuts a declared command down to the task's own
suites, removing only words that hand the runner a path: a word not starting with `-`
directly after an option written without `=` may be that option's value (`-c pytest.ini`,
`--config vitest.config.ts`, `--ignore tests/old.py`), so it is never cut, moved or replaced -
only `-q`/`-v` are known to take none. A command whose added suites stand only where such a
value may is not cut at all and runs uncut with a basis saying why, since over-running is
safe and a cut that handed an option the wrong word is not; `suite_coverage` answers, for the suites no listed command runs, the
commands that run them and the lines naming each one left with the reason;
`suite_taking_runners` reads which runners the plan hands which kinds of suite.
`own_suites` is the one answer to which command runs a task's `tests.add`
suites, read by red-first and by the writer's prompt alike, both through `suite_plan`: the
gate steps naming one of them (`naming_steps`, which reads a bare basename as the
file only when exactly one path the gate names ends in it), each read before
`meta.nodePreamble` and cut to the task's own suites so the red leg runs no other
suite of the gate. Several naming steps, or an added suite no step names, give one
command over all of them when the cuts share a runner and options and the plan
hands that runner the unnamed suites' kind and the options select no cases (a
`-k smoke` would select among the joined suites too) - else no command, with a basis naming
every suite the red leg would leave unrun. One step that cannot be cut is kept
whole, with a basis saying why it runs uncut, which the proof block and the filed
return carry. Otherwise the one
command `suite_coverage` derives for them from a declared step. Suites the
derivation hands to more than one runner get no command, with a basis naming
each: red-first grades one runner's run, and the writer's prompt lists every one.
With none derived the basis is `suite_coverage`'s reason line. The recorded
task-gate run keeps each entry whole, so `drive-phase.py`'s `gate_binding` also
reads the step running each entry `suite_plan`'s `binding` names - every one of
them, together, file by file like a joined step (`whole_steps_standing`), since
each step's total spans suites the cut dropped and is no count of the proof's own
files; a binding entry with no step of the run binds nothing, and the helper makes
the fix leg.

`suite_plan` is the one answer to who runs each added suite, for the writer's
prompt: `gate_steps` reads which steps `executor.phaseGateOnly` or the
foreground bound hold back, and each suite gets one entry - `writer` (a command
the writer runs), `drive` (red-first's command, held back, for a task owing
red-first), `phase-gate` (its only command is held back) or `none` (the reason no
command can be given, read against the declared steps). Its `red` is
`own_suites`' answer, from the plan alone, so the held steps never move it, and
`binding` is every step naming an added suite. Where red-first's command is not
itself a line - a listed whole run or a listed step per suite already runs them -
the entry carries the listed command and records red-first's in its reason.

A suite no plan command reaches can still run as its own program
(`self_running_command`), read from the `project` `suite_plan` is handed: a Python
suite whose file has a top-level `__main__` block, or one the task has not written yet
that the project's own sweep runs, by the gate starting it or by its `SWEEP_DIRS`. Its
command is the interpreter prefix the task's gate uses up to its script (`py -3` and
`-X utf8` included), the suite, then `SWEEP_SUITE_ARGS` when the project's sweep runs
it or its main block hands its command line to `staged_main`, else the options that
block compares with `sys.argv`. When the plan gives no command, no gate step names the
suite and the task adds exactly one suite, that command is `red` (`how` `self`) - so
red-first and the prompt read one string, a hand narrowed to blocks (below) aside - and a suite entry the writer runs carries
it; per suite it is the fallback of `alone`, the command that runs that suite alone or
the reason none can. One `executor.phaseGateOnly` names is never an `alone` command: for
a task owing red-first its entry is `drive`, and for one owing none the suite keeps its
reason. The driven prompt says that `drive` entry's run with
`drive_runs_line`, which names the suite's own program and `executor.phaseGateOnly`
(`DRIVE_RUNS_SELF_LINE`) rather than a gate command it came from (`DRIVE_RUNS_LINE`, for
a command made from a held gate step), since no gate step carries it. With no `project`
nothing is read and every answer is the plan's alone.

A file whose cases are its own `--selftest` mode is such a suite too, though no test mark,
`test_` prefix or test directory names it (`tools/gate-parity.py`): `is_selftest_file`
reads it from the `project`, so `added_suites` hands it to `red`, the entries and `alone`
beside every file `is_suite_path` reads. The source decides, not the directory: a file on
disk is one when its top-level `__main__` block accepts `--selftest` (compares it with
`sys.argv`, or hands the command line to `staged_main`), and a file there whose block
accepts no such option is not one whatever its entry says; a file the task has not written
yet is one when its `tests.add` entry names the `--selftest` mode. Where the project has its
own sweep, a Python file that sweep does not start is never one under either reading - in
this repository that keeps a shipped module under `plugins/audit/{hooks,scripts}/`, which
answers no `--selftest`, from being run as one. Its command is the interpreter prefix, the
file and `--selftest`, nothing else; added beside one ordinary suite the ordinary suite keeps
its own `red` and the file is named as not run, in the basis and in its entry, which names no
command and says why (`SELFTEST_UNRUN`); beside two suites of any kind it is no `red`. This reading lives here and not in
`is_suite_path`, which classifies paths a runner printed: such a path carries neither the
source nor the entry, and a run naming no suite path is read as not knowable, never as
having run nothing.

The writer's own check is cut to blocks where the task names them. `named_stages` reads the
`STAGES` table of a suite whose main block calls `staged_main` and the block labels the
task's `tests.add` entries for that suite name; when every such entry names one, `alone`
is the suite's own program with a `--stage` per block, and `red` is unchanged. Only a
hyphenated label is looked for, and an entry naming no block hands the suite whole.
`runs_only` is how the prompt drops an affected command that would run such a suite whole
again. `drive_gate_line` is the driven prompt's sentence naming the gate steps the drive
runs after the session (`DRIVE_GATE_LINE`): not a step `executor.phaseGateOnly` leaves
out, not a review-only entry, and not a command the prompt itself asks the writer to run.

It sits below the entry points so that more than one of them can read the same
answer, since an entry point cannot import another. `audit-lookup.py` composes
the writer's prompt from `suite_plan`, and `drive-phase.py`'s `writer_test_text`
hands `suite_plan`'s `red` command and basis to red-first, and `gate_binding` reads
its `binding` - no function of the drive derives a suite command of its own; the rules a reader of that prompt sees are stated
with `compose_writer_prompt` in `audit-lookup.py`'s section. Every `suite_plan` call
the drive makes for red-first (`writer_prove`, `gate_binding`, the filing's case
binding) passes `project` as `suite_project` - the project's directory inside the task
tree red-first runs in - so a self-running suite's `red` is red-first's command as it is
the driven prompt's, and the helper runs it as it runs any other: in its throwaway, with
the same environment dropped, graded case by case red at HEAD and green on the task's
implementation (the `wf4s` case in `tests/test_drive_phase.py`). It also holds the
red-first helper's cut of a staged suite to the blocks holding a task's new cases
(`narrow_command`, with `split_scope` and `SuiteRuns`, over `_staged_cases`' readings), and
the reading of where it finds a task's test files (`project_offset`, `checkout_task`,
`expand_declared`, `red_split`), which `stamp-verification.py` names rather than copies: the
drive asks the same question, over the same inputs, before it decides whether that helper's
proof may run beside a task gate (`proof_cut`). It runs one command, the git listing a declared
directory is read as (`expand_declared`); otherwise the answers come from the plan, the strings
handed in and, given a `project`, the added suite's own file. Cases:
`tests/test__suite_command.py` for the functions, the `sp` cases holding the
prompt to `suite_plan`'s entries and the `sr` cases for a suite run as its own
program, the `nc` cases for the cut below, the `ws` cases in
`tests/test_audit_lookup.py` for the prompt.

### `plugins/audit/scripts/governance/_staged_cases.py`
Which block of a staged suite holds each case, read from the suite's text and never by running it.
`stage_rows` reads the module-level `STAGES` table of `(label, function name)` rows, or None for a
table it cannot read; `check_calls` counts the `check(...)` calls of each top-level function by the
literal their label starts with, and `new_check_calls` the ones more numerous in the working-tree copy
than in HEAD's. `stage_reach` is the one reading of which rows reach each function - a row reaches its
own function and every top-level function a reached one calls or hands to a call (`handed_names`),
unless that function binds the name itself (`bound_locally`) - and `unplaced_check_calls` the cases
no row reaches. Two readers share it: the red-first cut (`_suite_command.narrow_command`) and the full
run's refusal of a case in no block (`_harness.unplaced_cases`), so a suite the full run accepts is
one the cut can place. **It is a leaf on purpose**: it imports nothing but `_output`, because the
harness every suite imports reaches whatever it imports, and `tools/affected.py` would then list every
suite for a change to any module under it. Cases: `tests/test__staged_cases.py`.

### `plugins/audit/scripts/governance/_gate_blocks.py`
Which blocks of a staged suite a task's change can be related to, read from the suite's text and
the changed modules' - the cut a task gate runs a changed module's own suite under. `run-test-gate.py`
(`staged_cuts`) hands it, for each sweep step naming a staged suite the change holds (a changed test
file, or the own suite of a changed module by `_impact.suite_stems`), the suite's text at HEAD and in
the tree and the two texts of every changed module that is not a suite - a test-support module
under the tests directory among them; `select_blocks` answers the labels to run, which the gate
appends as the sweep's `--blocks PATH=LABEL,...`. **Every selected block carries its stated
relation to the change**, printed on the cut line: the task's own case (`test_blocks` - every block
`_staged_cases.stage_reach` places a changed function in, or naming a changed non-function
binding), `names X` (a block naming a top-level name the change touched, as a name or an
attribute; a change to `main` also selects every block naming the module's file), or `reaches X via
caller Y` (`reverse_reach`: a changed name no block names is walked back through its callers -
within the module and across the modules the suite or an owner imports - to the first caller a
block names; a module that imports another reaches its name as `alias.name`, a string, or the bare
name its `from x import name` binds, never through a bare name of its own that is the same word).
**A module new at HEAD has no caller at HEAD, so it is read by its names alone**: its statements
binding no name (the path preamble's bare calls, a main guard) and the names only an import binds
reach a block only through a module importing it - whose import is that module's own changed name -
or through a block naming its file (`new_file_token`, printed as `names <the new file X>`), so its
blocks are those reaching its names plus those reaching its importers' changed names, and its
bootstrap lines never run a suite whole. The walk stops the cut rather than widening it: reaching an entry point
(`entry_names` - `main` and the names the module's top level runs) or a name the suite's own
driver reads (`driver_names`) runs the suite whole, said, because every block runs past it. So
does a changed name nothing relates to a block, an empty selection, a changed statement binding no
name in a module HEAD holds, and a cut past `executor.taskGateBlockShare` of the suite's blocks. A changed module neither
the suite nor an owner imports is said apart and selects nothing. `changed_names` compares the two
copies' top-level statements by `ast.dump` without line numbers, so moved code names nothing. Nothing
a cut leaves out is lost: the gate records a cut suite as owed to the phase gate
(`run-test-gate.py`'s `owe_cuts`), which runs it whole over the final tree, and a block red there
is traced to the task that turned it red (`_block_culprit`). A leaf above `_staged_cases`: it reads
texts and runs nothing. Cases: `tests/test__gate_blocks.py`; the gate's use of it, `stc` in
`tests/test_run_test_gate.py`.

### `plugins/audit/scripts/governance/_block_culprit.py`
Which task of a phase turned a staged block red. A task gate runs a changed module's own staged
suite cut to its blocks (`_gate_blocks`), so a block it left out can first go red at the phase
gate, after the task that broke it closed; this names that task so the drive files a fix task
against it instead of handing the red to a human. `red_blocks` places each failing case line of
the recorded row (`<suite>: FAIL <label>`) in the first block, in table order, whose functions hold
a `check(...)` with that id (`_staged_cases.check_calls` over `stage_reach`). **A red it cannot place
is said and traces nothing**: a step whose outcome is not a verdict, a list the recorder cut, a red
step naming no case (a linter), a line that is not a case, a replay's `DID NOT REPORT`, a suite that
is not staged, a case no block holds - the caller leaves such a red to the human. `culprit` reads
the block at the newest landing (it must be red) and at the phase's base (it must not be; `absent`,
a block added later, counts as green there), halves between them, then reads the culprit and its
predecessor a second time and names nobody unless the second reading repeats the first; an `error`
from any run names nobody, and a culprit landing jointly with another task names nobody either.
`block_probe` is the one run: a detached worktree of the repository (`probe_tree`, named by the
repository and the tracing's pid), moved commit to commit, the block run through the project's
sweep as `tools/sweep-selftests.py <suite> --blocks <suite>=<label>`, so it has the sweep's isolation;
`sweep_verdict` reads it red only when the sweep exits 1 with the block's own case failing, and
anything else - a crash, a timeout, another case - is an `error`. It runs in its own process group,
torn down on a timeout or a stop; `memo` replays readings a stopped run kept, and `deadline` stops
it at the tracing's budget. `sweep_stale` removes the probe trees of a tracing whose pid is gone.
`ordered_commits` orders the tasks by the commit each landed at on `git rev-list --first-parent
--reverse base..HEAD`, so a task merged from a branch is probed at its merge, and names a recorded
commit that did not land in that range. `trace` runs `culprit` per block; `by_culprit` groups the
traced blocks by task and `fix_task` is the one fix task per culprit, owing exactly its blocks.
`MAX_TRACED` bounds the blocks traced at one gate. The caller is `drive-phase.py`'s
`attribute_red`, the background tracing `red_block_fixes` dispatches; `run-test-gate.py`'s
`failing_from_blocks` reads `red_blocks` too, for a fix task that names no blocks it owes. Cases:
`tests/test__block_culprit.py`.

### `plugins/audit/scripts/governance/_gate_derive.py`
The gate helpers' one home, and a pure `derive()`.

`is_shared_key`, `path_scoped_sibling` and `repointed` used to live only inside
`audit-task.py`, answering the same three questions a TASK's own narrow gate is
derived from. A PHASE-level derivation needs the identical questions asked one
level up, and an entry point cannot import another entry point — so the phase
side could only ever have copied the three. They moved here, unchanged, and
`audit-task.py` keeps thin aliases so no existing caller or case had to change
its spelling.

The same file holds the pure half of the CI-step hint (`workflow_run_commands`, `covered_by_gate`,
`ci_step_hints`); `derive-phase-gate.py` reads the workflow files and prints it.

`derive(manifest, phase, facts)` is the phase-level answer: what
`meta.phaseGate.mode` computes for one phase's sign-off gate, replacing only
the part of the wide default that is not `meta.phaseGate.always` — read once,
through `_manifest_phases.phase_gate_default`, so a fallback can never run
fewer suites than `/audit:phase add` would already have written. It is PURE:
every observation (a listing's exit code and paths, the installed version's
answer, which paths changed since `baseRef`, the newest red phase-scope row's
named failures, the plan gate's exempt verdict per touched file) arrives
through `facts`, supplied by the caller — no subprocess, no git, inside the
function itself.

`resolve_shape(phase, build, derived_cfg)` is where the path-scoped shape a
narrowed gate repoints comes from — `meta.phaseGate.derived.spelling` FIRST,
when it carries a literal `{paths}` placeholder (the one place the project
recorded how its gate narrows; a spelling without the placeholder is skipped,
with a printed reason, and the next source is read), and only when no usable
spelling exists, a sibling task's own `path_scoped_sibling` entries SECOND
(one task's own gate, whose slot the re-point reads off its words). Neither
existing is `phase-no-spelling`, unchanged. `derive()`'s own result
carries `shapeSource` — the sibling's task id, or the literal
`meta.phaseGate.derived.spelling` — so a reader can tell which of the two
supplied the shape; a spelling-sourced shape is filled by literal `{paths}`
substitution rather than through `repointed()` (its placeholder is not a
path-shaped token that function would recognize), the resolved paths
shell-quoted through `shlex.quote` exactly the way a listing command is. That
substitution is `point_shape`, which `/audit:task add` asks too: its task gate
reads the shape through `resolve_shape` as well, and no caller outside
`_gate_derive.py` names `path_scoped_sibling` (the AST case `os3` in
`test__gate_derive.py` walks every script and hook for it).

**A gate entry is read command by command, and each command's slot is its own.**
`_read_command` splits an entry at the shell's list operators and reads each
simple command apart: its slot is the path words that are neither its program
(the interpreter's script, unless that is itself a suite) nor an option or the
argument of one that takes it (`OPTION_ARGUMENT_WORDS`; an `=` form carries its
argument in the same word), and its mode is whether THAT command relates
sources to their tests (`RELATED_SLOT_WORDS`, at no option-argument position),
in its runner's language (`_manifest_phases.SCRIPT_MODULE_EXTENSIONS`).
`_manifest_phases.slot_takes` - the one per-path decision, over
`path_kind`, which reads a config, setup, document or fixture file before any
test directory - is asked of each declared path for each command, by
`taken_paths` (which of a task's `files` some command takes), by `repointed`
and `point_shape` with `by_kind` (each command handed only what its own slot
takes, a command left with none dropped with its separator, an option's
argument left where it stands), and by `untaken_slot_paths` (the refusal,
each command judged by its own mode). A task's `tests.add` paths are handed
to the slots without `by_kind`, so the gate runs every case the task
promises to author - but only the paths a command of the plan runs.

**Each `tests.add` path goes to the command that runs it, or to none.**
`route_task_paths` splits a task's `tests.add` paths three ways before the
re-point sees them: the paths the shape's commands take, an entry built for
the paths only another runner runs, and each path no runner of the plan runs,
with why. A document, workflow, config, fixture or stylesheet (`path_kind`
neither suite nor source) goes to no command. A command running the
project's sweep (`entry_collector`) takes only what the sweep runs
(`_manifest_phases.sweep_runs`): a `.py` under the roots `sweep_roots` reads
off the sweep's own `SWEEP_DIRS` - as code, through `_runner_collects`, since
`scripts/` may not import `tools/`; `rt1` in `test__gate_derive.py` holds that
reading equal to the tuple the sweep holds. A file whose cases are its own
`--selftest` mode is such a `.py`, which a suite-only `slot_takes` would have
dropped. A JS/TS suite no command takes (`x.test.mjs`) goes to one entry
built from `meta.buildCommands.vitest` with the files (`npx vitest run
<file>`), or is left out, said, when the plan has no vitest key. Any other
command keeps every suite and source it was always handed, and a project
with no sweep to read keeps them in the sweep's slot too.

**`derived-empty` has TWO triggers, and `derive()` is the only place either is
computed.** The first: `meta.phaseGate.derived.listing.all` ran, exited 0 and
named no suite (caught by `_full_listing_empty`, before coupling/importers/
changed/last-failed ever run). The second: the shape came from
`meta.phaseGate.derived.spelling` and, after every arm has had its turn,
`test_paths` is still empty — a sibling-sourced shape cannot reach this
(the same task that supplies it already contributed a path through
`_tests_add_arm`), but a spelling-sourced one carries no such guarantee, and
substituting `{paths}` with nothing would make the gate mean either the WHOLE
suite or NOTHING depending on the runner, silently. Both triggers return
`attribution: None` alongside `basis: "derived-empty"` — the SAME word, so a
caller renders the SAME honest wide line regardless of which one fired.
`attribution` (`{testsAdd, coupling, importers, changed, lastFailed, union}`)
is `derive()`'s own per-arm breakdown, present ONLY when `narrowed` is true —
`None` for EVERY wide basis with no exception, `phase-no-spelling` and both
`derived-empty` triggers and a full-suite resolution alike: a full-suite
`test_paths` is real (the union of `tests.add` and coupling, computed before
the importer/changed/last-failed loops even run) but it is not what the wide
gate runs, so it is not attributed either. `derive-phase-gate.py`'s renderers
read ONLY this dict, keyed off `result["narrowed"]` and `result["basis"]` —
never off whether `attribution` happens to be `None`, because a second,
independent computation of the same arms does not know every widening
trigger `derive()` knows, and would report a narrowed-looking breakdown for a
gate that is actually wide the next time a trigger is added. That second
computation used to exist here, as `derive-phase-gate.py._breakdown()`; it is
deleted, and `attribution` is the only breakdown this plugin computes.

Four arms, each additive to the test-path set before it is re-pointed through
the sibling's own spelling: the union of path-scoped paths in each task's OWN
gate (never a task that fell back to its phase's wide one — that fallback IS
the wide gate, and reading it as evidence of a narrow one would be the
derivation citing itself), every `meta.coupling[].test` whose `sources` overlap
the phase's own touched files, an importer listing (only trusted when its
`verifiedOn` answer matches the machine asking, dg23, and only narrowing when
its paths are a **strict** subset of the full listing — equal to the full
listing means the wide gate already **is** the narrow answer, dg1), and the
always-on additions (changed test files, the last-failed suites). `meta.
phaseGate.smoke` is added unless every file the phase touched is exempt or a
test file itself — **never** decided by `meta.runtimeBoot.appRootPath` (dg10):
a source file outside an app's own root is still a source file. No path-scoped
sibling, or nothing to narrow to after all four arms, falls back to
`meta.phaseGate.always` plus the default's non-`always` part — never an empty
gate. Every narrowed answer's basis carries one pinned sentence (dg4):
"selected by import graph and recorded couplings only" — naming the ceiling on
what this derivation is allowed to have used.

### `plugins/audit/scripts/governance/_affected_tests.py`
Which suites a task's change can break, and the arm that selected each.

A task's own gate runs the tests it wrote; a change that moves or edits a file
another task's test imports breaks that test while the task's gate stays green,
and the break used to surface only at sign-off. `run-test-gate.py`, measuring a
task (`--task`, not `--own`), runs the task's own gate plus what this module
selects. For a task whose gate runs a suite it declares under `tests.add`
(`defers_arms()`), `defer_to_signoff()` leaves the selected suites and a widening
to the phase gate only while the phase declares a gate entry and the plan records
the subset spelling (`meta.phaseGate.derived.spelling`, `defers_everything()`) -
the one command the phase gate's run can run a deferred suite under; otherwise
nothing is deferred and the suites join (`dfr10`, `dfr11`, `dsn1`). Even then the suites
nearest the change run early (`keep_near()`, `afn1`-`afn3`, `afn7`, `afl1`, `dnr1`): a selected
suite, whichever arm named it first (a recorded related listing runs before the python arm and
names the suites the python arm would), that is the named suite (`_impact.suite_stems`) of a changed module, or of a module
importing one directly (one edge of `importer_map()`, the graph's one construction, which the
python arm walks too), still runs in the task's own run - and is still owed at sign-off: the
record names it under `deferred` beside the rest, so the phase gate's deferred step runs it over
the final tree (`dnr2`). The early run measured it over the task's own tree only, which lacks a
wave member's change to a module it reads, and a later task's too; it is an earlier signal, not a
substitute for the run the deferral promises.
A changed module's own suite is always kept - run as the blocks the change reaches when it is a
staged suite (`run-test-gate.py`'s `staged_cuts`, over `_gate_blocks`), whole otherwise; importer suites are kept while there are at most
`NEAR_IMPORTER_SUITES_MAX` of them over every changed module, and past it they defer with a line
counting them. A widening is never near and still defers whole (`afn4`). Nothing here reads whether the
phase gate runs a deferred suite: the gate a task sees is not the one sign-off
runs - under `meta.phaseGate.mode: enforce` sign-off re-derives it - so the
guarantee is kept where the gate is known. The run's record names what it left
(`deferred`, `deferredDropped`, `deferredWiden`, `_evidence_io.DEFERRED_KEY`), and
the phase gate's own run reads every suite its tasks' records deferred
(`deferred_owed()`, through the records' one projection,
`_evidence_io.deferred_records`; a record that will not read owes every suite) and runs each no entry of it runs (`signoff_steps()`, called by
`run-test-gate.py`'s `deferred_signoff_steps`) as a step of its own named under
`DEFERRED_ARM`; a deferred widening, or a list cut at `MAX_PATHS`, is answered by
the recorded spelling called bare, named under the phase-gate arm. Only a record an
older build wrote holds a cut list (`deferredDropped`): a record written now holds the
whole list, never cut by the record's byte bound either, so each suite is owed by name. Running a suite
is one rule (`_runs()`): the recorded spelling called bare, or over a path list
holding it (`spelled_paths()`) - a `-k` selection, a node id, a linter or another
runner naming the path runs nothing (`dsg4`). Suites it cannot spell refuse the
run before anything runs. Sign-off asks the same rule of the run it stands on
(`deferred_signoff_refusal()`, from `audit-task.py signoff`'s `deferred_refusal`,
the carrier's run for a group): a run that did not run each is refused, and a
sign-off on no run - `--no-evidence-reason`, a phase gate of no entry, or a
`skipped` verdict, whose `--summary` counts as its reason - is refused unless its
reason names each deferred suite, and the task of each deferred widening
(`dsg1`-`dsg9`, `dsw1`-`dsw3`, `dsn1`-`dsn4` and `dfr1`-`dfr11` in
`test_run_test_gate.py`, `afd1`-`afd6` here). A row keeps at most
`_evidence_io.MAX_STEPS` steps and the deferred steps are appended last, so a run
whose record cut steps cannot be read for them: sign-off says the cut rather than
that the run missed them (`dsn4`). A deferral a plan no longer backs - its
spelling removed after a task deferred under it - refuses the phase gate's run,
and sign-off asks for the reason to name it rather than for a run (`dsn3`). On the drive's path the red-first
proof is made with the gate entry naming the `tests.add` suite (`drive-phase.py`'s
`writer_test_text`), so the proof's file runs at the task gate as well; for an entry
derived from a declared step the proof binds the gate's run only when the recorded run ran that
step (`gate_binding`), and otherwise the helper makes the fix leg.
`deferred()` says what was left once per arm - the count, the first
`DEFERRED_SHOWN` paths and the first suite's basis - and the record keeps every
path, which the drive's green did-line points at with the count
(`drive-phase.py`'s `deferred_said`).

`select(changed, meta, facts, exclude)` walks the arms `ARMS` names, in order: the
recorded related listing (`meta.phaseGate.derived.listing.related`, under the same
two version checks `_gate_derive` applies to it); a stdlib `ast` import graph from
Python test files to the changed modules, reading packages, relative imports,
bare-basename imports and a script handed to a call by its `.py` name; the tree
walks (`walk`), which for a changed suite select every runner whose cases walk a
directory holding it; the e2e runner's changed listing (`listing.e2eChanged`);
and, when the project has e2e specs and no recorded listing sees them, every spec.
`meta.coupling` is not an arm: a selection with it equals one without it.
`changed_paths()` reads `git diff --name-status -z -M`, so a rename counts as both
its paths and a deletion as its old one.

The walk arm exists because a lint reads every file under the directory it walks,
so a suite edited there turns the lint red through no import, and a task gated on
the suite alone went green over it. A runner is a Python test named as one, or a
`.py` the recorded all-runners listing (`listing.all`) names; when that listing is
recorded and cannot answer, the arm widens. What a runner walks is read off its
code: a call that lists a directory (`os.walk`, `os.listdir`, `os.scandir`,
`glob.glob`, a path's `rglob`/`iterdir`) or a project function that makes one,
followed through modules and parameters, with the directory evaluated from
literals, `__file__` and the path calls that build it. A directory computed any
other way is left out rather than guessed - its comment above `_WALK_CALLS` lists
what it cannot see - and the phase gate still runs every runner a task's gate
leaves out. A suite the task's gate already runs whole is not added again. What its
entries name (`gate_named_paths()`) is the paths they hand their program, never the
program a path-scoped call names: `tools/sweep-selftests.py` handed `tests/x.py`
does not run the sweep's own cases, so a sweep that walks `tests/` still joins. Whether
an entry runs a named suite whole is `run_whole()`'s answer alone - the same call with
no path, or over paths holding it - so an entry running one case (`tests/x.py::one`,
`-k`, a sweep's `--block`) leaves the suite selected, and with no spelling to ask
nothing named is read as run (`afw1`-`afw4`, `ptw1`). No script hands `select()`'s
`exclude` the named paths themselves; `afx1` reads every script's AST for one.

The walk arm reads a changed suite only; a changed module is reached through the related
listing and the import graph. This repository's own listing, `tools/affected.py --list-related`, names for every
changed `.py` its reach graph reads (`in_lint_subject()`: the graph's directories, a superset of
the roots those lints default to) the runners of the lints whose subject is a whole directory (`directory_lint_runners()`): `tools/prove-gates.py` decides which functions are
such lints (`_derived_gates()` with `walks_the_tree()`) and which suite or tool proves each (its
`TABLE` rows). Without them, a module edit that broke one of those lints passed its own task gate
and stopped the next task's gate as red at base.

The selection is PURE: every observation arrives in `facts`. The gathering that fills
`facts` is this module's own section, `gather_facts()`, the one `run-test-gate.py` asks for
both of its questions on a task's run - its affected steps, and which declared files that run
reaches (`reach_answers()`, the module's last section) - so the two measure one set of facts
the one way: each recorded listing and the version command run
through `run_listing()` (the plan's node preamble and shell, stderr folded in, its process
group torn down by `_proc_group.stop_and_drain` on timeout, under `LISTING_TIMEOUT_SECONDS`
and `GIT_TIMEOUT_SECONDS`), the tree's files are git's (`tree_files()`), and a `seen` dict
carries what several gatherings over one tree ask once; `prefetch_listings()` runs a list of
paths' listings side by side into it, and an interrupt landing while it waits stops every
listing it started - each group torn down by `stop_and_drain` in the worker reading it, a
listing not yet started never started - before the interrupt goes on (`af43`). A stop
signal reaches a listing only as that exception: SIGINT always surfaces so, SIGTERM only where
the caller armed it, which `run-test-gate.py` does around its gathering. And the
selection widens rather than
returning an empty selection: a listing that exits non-zero, a version mismatch,
a `.py` change with no sources read, a changed path no arm reads, a changed file
under a test directory that no arm selected (test support every suite may lean
on), or suites with no path-scoped spelling to run them under (`entries_for()` asks
`_gate_derive.resolve_shape`) each answer `widen` with the reason, and the caller
adds the phase gate. A suite the change deletes is the one thing no arm selects:
`gather_facts()` reads which changed paths the tree under test does not hold
(`absent`), and `select()` refuses such a path whichever arm names it and says so on
a line beside the arm's basis — a runner handed a missing file refuses it and measures
nothing, and the deleted suite answers for nothing. A suite that stays is still
selected when the module it imports is deleted (`af53`-`af55`). Each selected arm
becomes a step named `affected/<arm>: <suites>`, so the evidence row says which
arm put each suite there. The gate digest a commit is bound to stays the task's
own declared gate, because the affected steps are measured, not declared. A task
whose gate already carries every phase-gate entry adds nothing, and a step whose
command, with its suite paths taken out, is a declared entry's command is left
out and said (`left_to_run()`): that entry is the same runner unscoped, so it
already runs those suites. The same comparison settles a test-support widening
(`steps_for()`): when the support paths, spelled in the selection's spelling with
those paths taken out, are a declared entry's command, that entry runs every suite
the support file can reach, so no phase-gate step joins and the line names the
entry. A path-scoped entry, the same runner with an option, or another key leaves
the widening standing.

`joined_steps()` makes the declared entry and the affected steps one call when both are the
plan's recorded spelling over different paths: the first declared entry that is exactly that
spelling over a list of paths (`spelled_paths()` reads the words standing where `{paths}` stands,
every one a path) takes every affected step spelled the same way, and runs the spelling over
`union_paths()` of their paths - the entry's first, each suite once - as one step at the entry's
place, named `_evidence_io.joined_step_name()` of the entry and the steps. Only the recorded
spelling is read, because its `{paths}` word says where the paths go and a sibling's entry does
not. A build key, another runner, the same runner with an option, the phase-gate arm, or no
affected step leaves the commands as they were, with no line (`af44`-`af52`).
`entry_paths()` and `spelled_entry()` are the same reading for `run-test-gate.py`'s base
measurement of a joined step's declared suites. `is_bare_spelling()` asks whether a command is
the recorded spelling with its `{paths}` word taken out and every other word in place - the
runner called with no path - and `is_bare_entry()` asks it of a gate entry (a build key's command
or the entry's own words) against the plan's recorded spelling only; a path, an option, another
runner, a placeholder inside a word or a tail left off is not the bare form (`bfs1`-`bfs3`). It is
the same word-for-word relation the evidence side checks when it reads a per-suite base step back:
`_evidence_io.suite_base_step()` lets one answer a red step only when its command, with its
listed suites taken out, is the red step's own.

The selection is gathered once per tree identity. `write_selection()` and `read_selection()` keep a
selection's answer in `<common git dir>/audit-selection` (`selection_store()`), the newest
`SELECTION_KEEP` of them, under a key the caller hands in; the keys are `run-test-gate.py`'s
`selection_key()` and `reach_key()`, which keep a task run's selection and its gate reach side by side
in the one store. The directory is git's own so that keeping an answer cannot move the tree's
content identity or what `git status` reports. A file that is missing, unparseable or names another
key reads as nothing kept, and an answer JSON would not give back as written is not kept.

The per-file work under that key is kept too, because the key moves with every byte of the tree and a
task's second gate asks again after the writer edited one file. `gather_facts()` hands `select()` a
`pyReading` made by `read_python()`: for each Python source whether it parses and its imports, and for
each runner the directories its cases walk, the runner list being the one `select()` derives. Entries
sit in `<common git dir>/audit-selection/reading-<code digest>.facts` (`read_facts()`, `write_facts()`),
a suffix the answers' bound does not count, each under the path AND the sha256 of the text AND a digest
of this module's own bytes with the interpreter's version. A runner's walk is followed through other
modules, so its entry also names every module and every import stem the reading touched, with the
content each had, and holds only while all of them read the same (`_walk_entry_holds()`); a module's
parsed facts are not kept: measured once on this repository, loading a serialized form of them took
about as long as building them. A reading in `facts` is used only when its digests are exactly the sources' own
(`_reading_of()`), so a kept reading can slow a selection and cannot change one (`afm1`-`afm9`).

`reach_answers()` is the gate-reach reading's half of this module: each path asked of `select()`
ALONE (`path_reach()`), its listings run side by side first (`prefetch_listings()`), because a
listing handed every changed path at once cannot say which path each suite it names is for. The
import graph is walked only for a path the trusted related listing does not already reach a run
suite for (`related_reach()`).

### `plugins/audit/scripts/governance/verify-invariants.py`
The CLI over it: `verify-invariants.py <manifest> <phaseId>`, or `--all` for every phase that
has started (a branch, a `baseRef` or a recorded commit). `--json` for the whole answer,
`--project` for the directory holding `.claude/` and the journal. Exit 0 answered, 1 at least
one breach, 2 usage error or unreadable manifest — and a missing basis is deliberately exit 0
with the word in the output, because sign-off deletes the phase branch and a gate that fired
on absent evidence would fire on every finished phase. Wired into Phase sign-off and into
`/audit:status --gate --fail-on invariant-breach`. `--write-baseline` records the current
breaches in `invariants-baseline.json` beside the manifest, and `--baseline FILE` names another
file; once one exists the CLI prints only the breaches it does not hold, counts the ones it does,
and exits 1 only on a new one. Everything about the baseline itself — its keys, what is set aside,
the in-flight refusal, the lock — is `_invariants`', which is what lets the gate give the same
verdict.

**`landing-committed`** is `_invariants.landing_committed`, the last of `CHECK_NAMES`, so this
CLI and `/audit:status --gate` read one answer. For a phase with `mergedAt` set it reads
`status` and `mergedAt` off the phase's record in each plan file (the shard, and the index when
it is a different file) as the working tree holds it and as HEAD commits it, and a field that
differs is a breach naming the file and both values - the landing's stamp left as an edit. It
compares the stamp, never the file's dirtiness, so other edits to the plan are not this breach;
a phase that has not landed is `not-applicable`. It is the one check that reads the working
tree, so its answer is about the tree it runs in. The `ln` cases in
`tests/test__invariants.py` hold it at the library, and `lc` in
`test_verify_invariants.py` through the CLI.

### `plugins/audit/scripts/governance/_scoped_commit.py`
Everything the two **commit-a-narrow-allow-list** commits `commit-task-work.py` makes - a task
commit and a `--state` commit - share, so that neither holds a second copy of it:
the git runner that keeps stderr (a refusal is the only thing a human can act on, so
`_commit_trail._git`'s `DEVNULL` is wrong here), git's own line shape, `under_any` over
`_invariants._under`, the working-tree read that decides **before** anything is staged, the index
read that refuses **after** it (with `--no-renames`, so a staged rename from outside the list names
its source), and the one answer shape and renderer the commands print.

**How each path is staged, and how the index is put back.** `classify()` asks git what it holds
for each allowed path and `stage()` stages it accordingly — `git add -u --` for an index entry,
`git add --` for a path only on disk, both for a directory holding tracked files (its tracked
members with `-u`, its untracked ones git does not ignore by name, because a directory gitignored
as a whole is not reported by `check-ignore` and `git add -- <dir>` refuses it), neither for a path
only HEAD holds (a staged rename's source, a staged deletion) — and `stage_and_commit()` is the
whole sequence: snapshot the allowed paths' index entries (`ls-files -s`, every stage of a conflict
kept, intent-to-add read from `status --porcelain=v2`), stage, read back, commit with the list as
the pathspec, and on any refusal put the entries back through `update-index --index-info`, whose
removal lines carry a zero id as long as the repository's object format's (SHA-1 or SHA-256).
Stat data and the skip-worktree bit are not restored, and the sentence it prints says only what is.
The one commit a pathspec cannot make is one carrying a file taken out of the index with `git rm
--cached` and then ignored — a pathspec commit reads the working tree and records nothing for it —
and `commit_from_index()` builds that one in a temporary index (`read-tree` of the HEAD read
before staging, the allowed entries over it) and runs a real `git commit` with `GIT_INDEX_FILE`
pointing at it, so it carries exactly the allow-list and the project's `pre-commit` and
`commit-msg` hooks run on it as on every other commit; a refusing hook leaves the real index
untouched.

**The commit runs under a limit the caller carries, in a process group of its own.** The
`pre-commit` hook is often a project's whole quality gate, so `git commit` is the one git call not
held to `run_git`'s read limit: `run_git_group` starts it in its own session and, past the limit
(`commit_timeout`, else `COMMIT_SECONDS`), stops the whole group through
`_proc_group.stop_and_drain` - a kill of `git` alone would leave the hook running. The same call
turns a SIGINT or SIGTERM to the command into that stop, because a child in a session of its own no
longer receives the terminal's Ctrl-C. After a kill `commit_stopped` says what state the repository
is in: HEAD moved (a hook after the commit was what ran long, so the commit exists and the index
is left alone, reported like a commit made on a HEAD that moved), or HEAD unmoved, the index put
back as for any refusal, and an `index.lock` still present named by its path - not removed, since a
live git elsewhere would hold the same file. `commit-task-work.py --commit-timeout SECONDS` is the
caller's door to it. HEAD is checked against the one read before staging just before the commit, and the new
commit's first parent after it; a mismatch there is refused with both SHAs named, and nothing is
reset. The same route commits a path at a blob rather than at the working file's bytes
(`stage_blobs`, the `blobs` argument): the caller hands a builder, and `stage_blobs` runs it
against the HEAD read here - the parent `commit_from_index` builds onto and refuses to move past -
so the index committed is derived from exactly that parent (`blob_builder`), never from an earlier
read that another session's commit could have overtaken.

**The start head has one reader and one test.** `start_head_of()` reads the HEAD an attempt's
newest `task.start` journal row recorded, and is the only code that does: `commit-task-work.py`
passes its rows to it and `audit-task.py`'s `_start_head` is the journal read followed by that
call. **The span from it has one reader too**: `attempt_span()` is what the task commit, `done
--commit` and `done --no-change` all ask which commits are the attempt's. It names them as
`start..end` only when that head is an ancestor of `end`; a head git still holds after a rebase or
reset is not, and the answer is then **cannot tell** (`None` and the reason naming the start head)
— never an empty span, which is what a `--no-change` close is asked to establish. Every caller
refuses on it: the commit and `done --commit` carry the reason in their refusal, and `done
--no-change` refuses where an empty span would have let it close over committed work. A commit
another task of the plan records as its own is never in it, and every name goes
through `_config.plan_to_git`. `declared_work()` is, the same way, the one reading of which
declared entries are a task's work. `sc-as1` drives all three callers over one start head off
HEAD's history, and `ncm7` drives the `--no-change` close through the command after an amend has rewritten the
recorded start head out of HEAD's history. **Whether the declared work moved has one reading as well**: `declared_change()` answers it as
a structured state - `changed`, `unchanged`, `cannot-tell` or `no-declared-work` - beside the
uncommitted paths, the span's commits, the span commits another task records as its own (which
`span_reading()`, the reading under `attempt_span()`, returns apart and never as this task's), the
declared files git ignores, and, when unchanged, the last commit before the start. Cannot tell is
never unchanged; its docstring tables each shape of declared work against the state it gets.

**No command can import another** — nothing may import a hyphenated entry point — so this
module is where other entry points reach these pieces, and a second spelling of a refusal rule is
how one commit comes to carry what another forbids. It sits a layer above `_invariants` and reads
it for `_under`, which is the one answer to "is this path inside that entry" that the writer and
the after-the-fact checker both have to give, and for `owned_index`, the one answer to which index
a commit carrying a shard carries.

**What is deliberately not here: the allow-lists.** Each commit derives its own, and they differ
in exactly the entries that matter — a task commit may stage the task's files and a state commit
never may. A shared builder taking a flag would be one function holding several safety properties,
which is the shape in which a widened list stops being noticed.

**What one attempt changed.** A task commit carries exactly its attempt, and the only way to tell
an attempt's change from older dirt afterwards is a record taken when it began.
`take_start_snapshot()` is what `/audit:task start` calls: every path `status_paths()` lists —
`git status --porcelain -z`, so a name with a space or a non-ASCII byte is read verbatim and a
rename gives both names — with the first characters of its `file_hash`, the stamp's `dirtyPaths`
spelling. That record is written in this clone, under `git rev-parse --git-path
audit-start-records` (`start_record_path()`), and the task carries only its marker,
`startSnapshot`, written by the same write that starts it: the attempt, the moment, a count and
the record's random name. The plan is committed and pushed, so it names no untracked file and
holds no digest a guess could invert (`sc-ss1`, `sc-ss2`); the record is not under the state
directory either, because git cannot rebuild it and that directory can be deleted (`sc-ss3`).
`start_snapshot()` reads the marker and `start_paths()` the record it names. A re-start keeps
both (an earlier attempt's own edits are the task's); `/audit:task done` and `cancel` take the
marker off in their own write and `drop_start_record()` removes the record after it; a move
carries the marker (`srl1`-`srl6`). A fresh snapshot also names, in a start warning
(`dirtyDeclared` under `--json`), each declared file it holds as dirty, since a task commit refuses it
as changed before the attempt began; a re-start keeps the first snapshot and prints none (`dec9`,
`dec10`). A start record an earlier version left under the state
directory, or a marker holding its paths in the plan, is not read. `attribute()` then sorts paths
into `predates` (dirty at the start at the same bytes), `during`, and `mixed` (dirty then and
changed since, which no commit can split); with no marker, or one naming a record this clone does
not hold, it falls back to each file's mtime against `startedAt` and says which in its `basis`
(`sc-ss4`). `undeclared_changes()` is that sort over every path no in_progress task covers, and the one
function the task commit, the close and the writer's set-aside all ask: the plugin's runtime
directories and every row of `_manifest_io.PLUGIN_OWNED_IN_CLAUDE` are taken out there and named
apart (`pluginOwned`), so a path the commit leaves out as plugin-owned is never one the close
refuses. `commit-task-work.py` refuses older dirt in a declared file and a stray made during the
attempt; `done --commit` refuses the stray too. A `mixed` declared file is refused with the adopt
start as its way past, never a hand commit of the file, which would take the attempt's own half
with it (`ctw-at13`); one the task's replaced predecessor declared (`replaces`, written by
`/audit:task amend`) is carried whole instead, and the task commit names that predecessor in a
`Carries-Predecessor:` trailer (`predecessor_carries()`, `ctw-lin1`).

### `plugins/audit/scripts/governance/commit-task-work.py`
`commit-task-work.py <manifest> <taskId>` — **commit one task's work, staging what that task
declares and refusing the rest** — and `commit-task-work.py <manifest> <phaseId> --state` —
**commit a phase's record and none of its work, or say there is none.** One verb, two scoped
commits, each with its own allow-list in a function of its own (`stage_targets`, `state_targets`):
a shared builder taking a flag would be one function holding both safety properties.

**Why it exists.** The successful task commit was the one git operation this plugin described in
prose and did not script. Step 4c — `reference/orchestrator.md`'s then,
`reference/execute-task.md`'s now — spelled the staging list, the pathspec, the message shape and
the exclusions in a paragraph the model read at the end of every task, under time pressure, after
the work was already done — and what a paragraph gets in that position is generalisation. Four
scope breaches on one program came from widening two words of it: a file "obviously" part of the
change, a sibling the editor had also touched, the shared index because the phase file was
allowed. Prose cannot refuse; this can.

**How long the commit may take.** `--commit-timeout SECONDS` (and `commit_timeout` on `commit_work`
and `commit_state`) bounds the one `git commit`, hooks included; past it the whole process group is
killed and the refusal says what state HEAD, the index and any `index.lock` are in
(`_scoped_commit.commit_stopped`). Without it the built-in limit applies. Zero or less is a usage
error, since a spent limit would kill every commit before its hook ran.

**What a task commit says about its verdict.** Its trailer block carries `Audit-Task`, and for
the run the verdict binding bound - or the run an override goes over - `Audit-Gate: <status>
<gate digest>` and `Audit-Run`, with `Audit-Override: <reason>` over a refused verdict
(`_commit_trail.verdict_trailers`, fed `verdict_binding`'s own answer). They join the co-author
line in the one paragraph of trailers, before `Audit-Row`, which stays last. A task no gate
measures carries `Audit-Task` alone. An override reason holding a line break is refused before
anything is staged.

**What a task commit says about its claims.** The paragraph between the subject and the trailers
is the `claims` text of the executor's return for the task's current start - the writer's claim
record on the task (`writerClaim`), else a return file a start filed before the record existed
(`_filed_returns.executor_return`, read through its journal row either way, an edited one
refusing). Still before staging, the record is held to the verdict
(`_filed_returns.record_verdict_binding`, with `_verdict_binding.declared_digest_of` asking a
record's own files when the task's scope grew since): a record stamped on a tree whose
declared-work digest is not the one the bound run graded, or naming none, is refused with both
digests named and nothing staged (`wcc2`, `wcc3`, `wcr2`), so a fix round's commit carries the fix
round's claims and never the round before's (`wcr4`). A reviewer return recorded for the start
(`_filed_returns.reviewer_return`: the task's record, or the file an older plugin filed) must
name the record the task holds (`review_binding`, `_filed_returns.review_record_binding`): a
review of a round the writer replaced since is set aside, so the commit binds no review and says
so naming both rounds (`wcc4`).
Every commit says what the paragraph stood on - the record bound, the record re-bound by the
drive and by which act (`wcc5`), not compared because the verdict binds no run, a return file's
claims filed before the record existed and so not compared (`LEGACY_CLAIMS_LINE`, `wcc6`), the
record carrying no claims with its reason (`UNCLAIMED_WORDS`), or no record for the start - as
a `claims:` line, and on the one-line form ahead of the verdict, where
the clip cannot take it (`claims_word`, `sl1`).

**What a task commit stages.** Exactly these, each named in the output (`stage_targets`):
the task's own `files` (a `:line-range` suffix stripped, because git has never heard of one) with
the changed paths its own honoured `outputs` patterns cover — the gate opened those to it, so
counting them and leaving them out would close the task over them (`ctw-fi2`) — the
phase's manifest file, the journal directory and the filed returns' folder of the evidence
directory (`_evidence_io.returns_dir`, labelled `RETURNS_LABEL`) — and, beside the shard, the part
of the manifest **index** its phase owns, and nothing else of it. The rest of the evidence
directory holds only rows an earlier release wrote, so nothing of it is staged; the state commit
(`state_targets`) carries the same three record places.

**One invariant holds the index** (`_invariants.owned_index`): the part a phase owns — its tasks'
fileIndex rows, the bug links its shard completes, its stub's mirrored `_STUB_KEYS` — equals what
its shard derives; a changed row of a bug no task holds rides whole from the working index (the
`_invariants.py` section says why); and everything else is the parent's, unchanged. Rows are a set: the owned tasks
are those the shard holds or its parent copy held, so a file a task stopped declaring, or a task
moved to another phase, takes its row with it. The validator refuses either half of a pair alone,
so a task added mid-phase — `/audit:task add` writes both files — a scope widened during the
attempt, or a stamp written into the shard is committed by the next commit with no other verb
run, while an unrelated index edit — another phase's row, a title — stays in the working tree:
the rest of the shared index is what two parallel phases would meet on. The decision is taken
early (`_scoped_commit.index_to_carry`); the bytes are built by `stage_and_commit` against the
parent the commit is actually made on (`blob_builder`), so another session's index commit landing
in between is kept rather than undone - and a bug row it kept from the parent
(`newer_bugs_kept`, which reports the ids it kept) is dropped from `bugLinks` before the lines
(`index_lines`) and the `--json` fields read it, so the answer never says the commit carries a
row it left as the parent had it (`without_kept`). A row the working index lacks as well is refused, naming
`audit-task.py reindex`, because the working plan itself does not validate there.
`_invariants.commit_scope()` grades with the same function from git afterwards: the committed
index must equal its parent's with the owned part derived from the committed shard, and the
changed rows of bugs no task holds.

**How the exclusion is enforced rather than intended.** Paths are staged explicitly (never
`git add -A`), the git index is read *before* staging so work somebody else had already staged
cannot ride along, it is read *back* afterwards against the same allow-list, and the commit itself
carries an explicit pathspec. A path outside the list is **named** in the refusal, and a staged
index gets a sentence of its own — reporting the expensive mistake in the same words as a stray
README is what makes a reader skim past it.

**Each path is staged by what git holds for it**, through `_scoped_commit` (below the section on
that module): the source of a staged `git mv` or `git rm` is committed as the rename or deletion it
is, a tracked file under a gitignored directory is staged as the tracked file it is, an untracked
declared file git ignores is refused by name before anything is staged — `-f` is never passed — and
a record path git ignores is refused in words of its own. A refusal after staging puts the allowed
paths' index entries back from a snapshot taken before it.

**Bound to the verdict it was measured under.** It refuses unless the task's newest evidence row
(the rows carrying its task id) is `passed`, was measured under the gate the task declares now
(the row's steps, their dropped count and `gateDigest` — the entries beside what
`meta.buildCommands` resolves them to, `_evidence_io.gate_digest()`), and its
`testedState.scopeDigest` still matches the files being committed. That digest is
`_tree_stamp.scope_digest()`: the scope is normalised once by `declared_scope()` (line suffixes
stripped), `scope_digest()` expands a directory into the files git lists under it (one it lists
nothing under is hashed as a defined empty entry), and the recorder's own paths are left out on both
sides; `scopeListDigest` beside it tells a changed declared list from changed contents. HEAD and
the dirty-path digest are not compared, because a sibling commit between a task's gate and its
commit moves both. A task nothing can measure — its task gate cleared on purpose
(`gateBasis: cleared`), or its own `tests.gate` and its phase's `testGate` both empty — commits and
says it is bound to no verdict, in a sentence that says which of the two it is, unless a red was
recorded under its gate after the last green: the `empty-gate` row `--record` writes for such a gate
does not retire that red, and only a green or an override with its reason does. The same row under
a gate that declares entries now is refused as a gate changed after the measurement. An unparseable
ledger line
refuses unless it names another task. `--override-verdict <reason>` commits anyway and writes an
`audit.task.verdict-overridden` journal row; it is refused while the journal is off. Which gate
measures a task is `_manifest_io.gate_entries()` — the one answer `run-test-gate.py`, the panel's
gate badge, the report and the demo generator all read.

**It does not write `task.commit`.** The SHA is only knowable after the commit this makes, and the
shard is inside that commit, so writing it here would need a second commit or an amend — which
step 4c forbids. The SHA is printed and `/audit:task done <taskId> --commit <sha>` records it,
riding along with the next commit exactly as step 4c already says. It anchors itself in the trail
with an `audit.task.committed` row in the meantime, which is redundant the moment that verb runs;
the row — and an override's row — is written before the commit and carried by it, keyed by the
commit's `Audit-Row` trailer, and an override whose row cannot be written is refused before
anything is staged.

**The co-author trailer names the model the record names, or nothing.** A `Co-Authored-By` line is a
published claim about who wrote the work, so its name comes from a record and never from
configuration. `session_models()` reads it first, off the task's own session record: the writer
sessions whose `start` is the key the drive writes for the task's current start
(`_filed_returns.return_start_key`) and whose `model` is a model id, so an earlier start's writer
and the reviewer are not read. Only when no such session names a model does `recorded_models()` read
the usage ledger: the rows the metering hook labelled with the task from the executor's own Agent
description, whose agent type is the plugin's executor, at the start's hour or later, and the run
says on a `degraded:` line that the ledger named it. `_scoped_commit.task_coauthor()` writes one
`Co-Authored-By: <model id> <noreply@anthropic.com>` line per model. `meta.commit.coauthor` is read as the plan asking for a
trailer: unset asks for none, as it always meant; set, its text is never written, because it named
whichever model somebody typed. Nothing recorded is no trailer, and the run says so on a
`degraded:` line. The ledger keeps hours, so an earlier start of the same task inside the start's
hour is read as this one - which is why the session record is read first; a drive's writer session
is not an Agent and has no agent type on its ledger rows, so the record is the only reading that
names it. **The state commit carries none**: the plan's record
is written by the plugin's verbs, and no model is its author.

**A task commit takes no lock**: it touches the phase's own shard, which only that phase's run
writes, the task's own files, which the plan gate has already bound to one task, and an index blob
built from HEAD's and its own shard.

**The state commit (`--state`) closes the gap a red run leaves.** Evidence is meant to be
committed, but the orchestrator commits on success and only on success: a red gate leaves
`in_progress`, an infrastructure failure STOPs without committing, and the sign-off commit waits
for green. A task commit stages the shard holding a run's record, so a run that fails at attempt
one and succeeds at attempt two is already durable; what is not is a run whose task or phase never
commits at all. `/audit:resume` runs it first, `drive-phase.py` after a block and at sign-off, and
`close-phase.py` for a landing's stamp. It stages the phase's manifest file, the journal
directory, the filed returns' folder and the index — **never a task's `files`**, which is the entire
point: a failed task's code stays out of git. The index is carried **whole** when every reference
in it is held by the shards as this commit leaves them (this phase's own counts as committed) and
it drops no row a committed shard still declares; otherwise only the part this phase owns is
carried, laid over the parent, and `indexLeft` - printed by `close-phase.py` beside the stamp it
reports and added to the step driver's did-lines - names what was left and which shard to commit
first. In both modes the phase's owned part is derived from its shard, so a landing's or a
sign-off's stamp reaches its stub whichever mode the commit took. It takes the
index lock (`_panel_write`, `--takeover`, exit 3 for a live holder and 4 for a stale one), because
it may commit the file every structural command writes. Idempotent: with nothing uncommitted it
says so and commits nothing.

**Its spelling is a fixed literal in the scope position**: `chore(audit-state):` — `chore`
because commitlint's default type-enum has to accept the type or a repository with husky rejects
the commit *after* the files are staged, and `audit-state` in the scope because a task commit's
scope is its task id while its type comes from `meta.commit.type`. The subject after the colon
opens with the fixed lowercase word `phase`, so it is out of reach of every case commitlint's
default `subject-case` forbids — each is a transform that capitalises the first character — and
the phase id stays uppercase one word further in; `COMMIT_TYPE`, `COMMIT_SCOPE` and
`state_header()` bound the whole header to `header-max-length`. The row it writes first and
carries is `audit.state.committed`, its target the **evidence directory** and not the phase's
manifest file, because `_recorded_states()` reads a row naming that file as a write to it.
`_invariants.audit_state_scope()` resolves the commit from the row's `Audit-Row` trailer and grades
that no work rode along. The index class that used to be committed on its own, under the
`audit-index` scope, is written by nothing now; `_invariants.index_scope()` still grades the
commits history holds.

### `plugins/audit/scripts/governance/run-test-gate.py` (v1.4.2)
Runs a phase's `testGate` and answers the two questions an exit code cannot.

**Did the gate change the tree?** `git status --porcelain -uall` before and after. A gate is a
MEASUREMENT; one with side effects has answered a different question than the one asked, and
a commit built on it carries work no task owns and no review saw. Any difference prints
`GATE MUTATED THE TREE: <files>` and refuses **regardless of the gate's own exit code**.
Measured live: a docs task's `pre-commit run --all-files` rewrote five backend source files —
`isort` and `black` are fix-in-place and reported `Passed` *because* they had.

**Whose writes, though — the bracket has no pathspec.** It describes the whole
repository, so every write landing in its window is caught, including a **sibling executor's**,
which this file's own orchestrator reference invites by running tasks with disjoint `files` in
parallel. Measured live on a project whose gates are all read-only (`eslint` with no `--fix`,
`tsc --noEmit`, `vitest run`): one run named a file owned by a *different* task, another went
red across dozens of paths and green on an identical re-run — and the verdict refuses the commit
step, so a false positive there halts a correct run. The changed set is therefore split by the
`files` the work under test declares. Paths **inside** it are the gate rewriting its own
subject: `GATE MUTATED THE TREE`, unchanged, still refusing. Paths **outside** it print
`TREE CHANGED OUTSIDE THIS WORK` and do **not** refuse — porcelain reports *what* moved and
never *who* moved it, so a gate writing outside its subject and a second session writing
anywhere produce the same two snapshots, and the line names both readings. That is a real cost
stated rather than hidden: the incident that motivated this check lands in the reported half under `--task`, and
what still refuses is the half where a gate's verdict is a claim about bytes it produced
itself. With no declared files there is nothing to sort by, so both halves are `None` and the
whole set is attributed to the gate — the direction a guard may be wrong in.

**A task's run scopes the plan's own status step to the task, and drops the CI flag doing it.** A
gate step that is one `audit-status.py ... --gate` command (no operator, no comment, no `--task`
yet) whose script declares `--task` is run with `--task <id>` appended (`gate_task_step`); the
recorded step keeps the declared command. The same step carrying `--ci-job` - a plan reusing the
CI job's status command as its `gate` - has that word taken out of the command a task's gate
runs (`_without_ci_job`, which leaves every other word as written) and the run prints a line
saying so: `audit-status.py` refuses `--ci-job` beside `--task`, so leaving it in would hand
every task gate a usage error (exit 2) instead of the gate's verdict, and a task's gate counts
a bug an earlier release's CI cadence filed in any case. A phase or sign-off run (no task) runs
the step as declared, `--ci-job` included, so there it sets that bug aside.

**`-uall` is load-bearing, and its limit is stated rather than left to be assumed.**
Without it git collapses a **wholly untracked** directory to one `?? dir/` entry, so a
fix-in-place gate that *creates* a file inside one moves no porcelain line and the bracket
answers `treeMutated: []` — the value that means KNOWN CLEAN. That is the day-one shape of a
subject tree nobody has committed yet, and of a new source directory in one that has; the three
other porcelain readers here (`_journal_io._git_status_sets`, `_scoped_commit.uncommitted`,
`guard-bash-writes`) already pass it. What the flag does **not** buy is content awareness:
porcelain reports status, never bytes, so a *rewrite* of a file that was already untracked keeps
its one `?? path` entry and is invisible to this comparison with the flag exactly as without it —
the same limit `dirtyDigest` states for an already-dirty tracked file. Both directions are pinned
by cases, so the flag cannot be read as having repaired what it did not touch.

**Did anything actually run?** Runners that report their own step count are read and the count
printed; zero is `NO CHECK RAN`, which is not the word green. The same live run, narrowed to
the task's two markdown files, SKIPPED every hook on a Python-only config: exit 0, nothing
verified, task done. One design, both failure modes, and the exit code separated neither from
a verdict. A runner that does not report a count yields `None`, printed as not-knowable —
guessing zero would refuse a passing gate and guessing one would bless a skipped one. The
selftest sweep is one such runner, and its step still keeps what the sweep printed about its
cases - the summary's total and each file's own printed count - under
`_evidence_io.SWEEP_CASES_KEY` (`observed_step`, read by `_evidence_io.sweep_cases`), beside
`ran` and not in it, so the count and the verdict above are unchanged; `swc1`-`swc5` in
`tests/test_run_test_gate.py` hold the reading, the quiet form's empty per-file list, its absence
on a step that is not a sweep, and the row's cut.

**And the count vocabulary was one entry wide, which made a documented rule unreachable.**
Only `pre-commit` reported a step count, so jest, vitest, mocha and pytest all answered
`None` — and with it, `orchestrator.md`'s "gates could NOT run … zero tests collected"
distinction had nothing to turn on. Each of those runners prints one line of its own arithmetic
and it is now read, matched on the **output** rather than on the command, because a gate entry
is as often `npm test` or `make check` as it is the runner's own name (`_STEP_WORDS` is still
asked first, so a `pre-commit` gate wrapping a test hook keeps counting hooks). Only the words
that mean a check EXECUTED are counted: jest's `N total` includes skipped tests, so reading it
would bless the gate that skipped everything. A step that exits **non-zero having run zero
checks** is `could-not-run` — infrastructure, not the task's failure — and prints
`GATE COULD NOT RUN` instead of recording a red suite against the task's name. Measured live:
`mongodb-memory-server` could not bind a port in a sandbox, the suite died at exit 48 with no
test executed, and the ledger recorded GATE RED.

**`render` had no arm for either no-verdict word at all**, which is why widening the count had
to close that first: with `failed` empty and the tree clean, a run that never started, and one
stopped at its bound, both fell through to `GATE GREEN` and exit 0 while `status` said otherwise
— a false red turning into a false green is strictly the worse trade. `GATE COULD NOT RUN` and
`GATE TIMED OUT` are printed from the steps' own `outcome`, never from the status word, so a
run that is two things says both.

**A `--record` run that stored nothing exits 3** (`E_UNRECORDED`; 0 passed, 1 failed, 2 usage).
The gate's own green is kept, but `GATE NOT RECORDED` takes the place of `GATE GREEN` and the
full-scope summary reads `FULL GATE NOT RECORDED`, because a pre-push or CI step reads the exit
code and a green over a missing row is a pass with no evidence. A red run stays exit 1 and a run
without `--record` is unchanged. **A reused verdict repeats the banners of the run it reuses:** a
measured run stores the banners it printed (`NO OVERLAP WITH THIS WORK`, `TREE CHANGED OUTSIDE
THIS WORK`) on its evidence row as `banners` (`_evidence_io.row_for` allow-lists the names), and
the reuse path prints them again under their own literals — the ones `drive-phase.py` keys its
`gate-coverage` decision on. A row written before the key holds none, which is *not recorded*
and not *none*, and the reuse path says so.

**An entry that names a path the identity leaves out is measured, never repeated, and "names" is
read off its text, not off shell words.** `grades_left_out` asks whether the command holds the
left-out path's last component as a whole name — no letter or digit runs on into it through the
characters that join a name — and, for a path that is a directory on disk, with a separator of
either kind beside it (`_holds_name`). The text is searched as written, as a shell's quote removal
leaves it (`_quote_removed`) and with every backslash then dropped, all three case-folded, so no
quote, escape, option glue, delimiter, whitespace kind or letter case can hide the path, a
backslash-separated Windows path is read on every host, and nothing in the reading can fail or
recurse. The same search holds more names (`_search_names`): the directory holding the shards, as
a directory; every spelling of the plan the runner was handed (`plan_spellings` — a symlinked plan
is excluded under its target, and an entry naming the configured link reads the same bytes); and
every script this plugin ships (`plugin_script_names`, read off `_loader.script_index`), which
grades the plan, because `audit-status.py --gate` and `validate-manifest.py` find it through the
config with no path at all. A name only containing the left-out one inside a longer file name does
not grade, so a sweep listing `tests/test__evidence_io.py` or `tests/test_run_test_gate.py` stays
repeatable, and a bare `-k journal` is no reading of the journal directory. Reading more than a
shell would is the accepted direction; what it reads less — a variable, a glob, an ancestor
directory, a directory's bare name after a `cd`, a brace expansion or ANSI-C quoting, a name a
program assembles in its own code, and a suite that opens the plan's phases, tasks or bugs itself
in a gate that runs no plan reader (a stale green: only the plan's meta is in the key) — is listed
beside `UNREADABLE`, and `lw22` holds the list to what the reading does. Each step is read under
its declared command and under the command that runs (`_grading_steps`), so a step widened onto
the phase gate is read through its entry's build command (`declared_gate`). A command that is not
text is reported as naming one, with `UNREADABLE` as the reason (`left_out_line`), because the
other guess repeats a verdict nobody measured.

**The plan's meta is in the key** (`meta_part`), because a step can read the plan without naming
it: this repository's own sweep holds suites that read the live plan's meta. An edit to any meta
block measures every step, whole run and per step. The meta keys a recorded run writes itself -
the evidence boundary and a full run's record and measured run (`RECORDER_META`, which is
`_evidence_io.RECORDER_META_KEYS`, held beside their writers) - are left out of it, or the ask
after a plan's first recorded run, or after any full run, could never repeat; `ru51` drives that
pair, and `rcp2` checks the tuple against the meta a task, a phase and a full run really move. A row recorded
before the meta joined the key keys differently once: one measurement, never a stale repeat.
Under `--tree` the meta is still the project's plan's, not the member tree's copy: the declared
gate half of the key is read from the same plan, so the two halves speak for one document.

**A recorded full run carries the identity it was measured on, and still measures.** `_run_full` reads
the tree's content before the first command (`_tree_stamp.content_digest`, the recorder's own paths
left out) and hands it to `_evidence_io.full_run_identity`, which hashes it with the full gate's
commands and the plan's `meta_part` under a `full` label, through the same `reuse_parts` /
`reuse_key` a phase or task run's key goes through - so a writer and a reader of a key cannot
spell it two ways, and `fid8` / `fid2b` pin that the spelling is `_tree_stamp.identity_of`'s. The
row's `reuseKey` is that key and `reuseParts` is what a reader needs to recompute it at another
commit (`_tree_stamp.commit_digest` over the recorded `excluded` paths): the content digest, the
excluded paths, the gate's commands and a digest of the meta part. A run that started on a dirty
tree outside the recorder's own paths, or on a tree git would not describe, records no `reuseKey`
and `reuseParts` holds only the sentence saying why; the same sentence is printed as `full run
identity:`. Nothing reads the key to repeat a full run, so `--full` still measures every time.

**It is the entry that is measured, not the whole gate.** `repeat_plan` splits the gate: the
entries `grades_left_out` names run, and every other entry is repeated from the newest row that
measured it — `_evidence_io.reuse_candidate(..., steps=...)`, the whole-run rule asked one step at a
time, so a row that only copied a step is no source for it, a muted newest row is none, and a step
that reached no verdict there is not copied. `part_reused_result` joins the two halves in declared
order: each copied step carries `reusedFrom` (`STEP_REUSED_KEY`) and no `durationMs`, the row's
`verdictSource` is `part-reused` (`PART_REUSED`) and its `reusedFrom` names the source run, and the
verdict is the worse of the two — a repeated step that failed makes the run `failed`, so a red is
repeated as red. The tree reading, `durationMs`, the counts and the mutes are the measured steps'
alone - and so is the word when nothing failed, so a measured half that ran no check reads
`no-checks` where the same tree measured whole would read `passed` (`pr0`); coverage and owed followers join the source's. The run prints `part_reuse_line` — no
`GATE` word in it — then the step table, where a copied step reads `(repeated)`. With no step
left to repeat, with no source row, or under `--no-reuse`, every entry is measured; a gate naming
no left-out path repeats whole exactly as before.

**A task's run leaves to the phase gate what the project said it may.** Under `--task` (not
`--own`), once the affected steps have joined and the declared part has been read for the digest,
`phase_gate_only_plan` asks `_config_rules.phase_gate_only_split` which steps
`executor.phaseGateOnly` names and the phase's own gate (`_evidence_io.phase_gate_steps`) runs -
by entry name or by resolved command, so a widened `affected/phase-gate:` step is held by the
phase entry it copies. Those are left out, each printed (`phase_gate_only_lines`) and kept on the
result as one `_evidence_io.left_to_phase_gate_record` under `leftToPhaseGate`: its name, the arm
that proposed it, the key as its basis and the name it matched. A named step the phase gate lacks
runs, with a line saying it would otherwise run nowhere. The identity, the reach and the steps run
are taken over what is left; `gateDigest` stays the declared gate's, because the binding compares
it with the plan. A task gate of nothing but left-out steps is `_all_left`: a `no-checks` row
(`all_left_result`) whose bases say why, exit 1. An unusable key is refused by name before anything
runs. The phase-scope run never asks. The `pgo` cases in `tests/test_run_test_gate.py` drive each
arm through `main`.

**A phase's run runs what its tasks deferred.** A phase-scope run (no `--task`, `--also`
members included) asks `deferred_signoff_steps`, which hands every suite its tasks' records
deferred (`_affected_tests.deferred_owed`) and the gate's resolved steps to
`_affected_tests.signoff_steps`: each suite no step runs is appended as a step of its own, its
command published so the record keeps it and sign-off reads it back; a step that cannot be spelled
exits 2 before anything runs, and a gate of no entry runs nothing and says what sign-off will
name. Appended after the declared steps, these are derived steps (`declared_steps`), so the gate
digest and the binding read the declared gate as before (`dsg2`, `dsg3`, `dsg5`, `dsw2`).

**A task's run takes the plan's pre-gate first, and its red stops the gate.** Under `--task` (not
`--own`), `pre_gate_stage` reads `meta.buildCommands.preGate` through
`_manifest_vocab.pre_gate_command` and `run_gate` runs it ahead of the declared steps, recorded
first under `_evidence_io.PRE_GATE_STEP`. When that step does not come back green
(`pre_gate_stops`), the steps after it are not started: each is recorded under its own name by
`not_run_step` - no exit, `could-not-run`, a basis naming the pre-gate - and the run is `failed`
on the pre-gate alone, which is what `_counts_as_failed`, `named_failing_suites` and a base
measurement read; the not-run steps stay out of the `GATE COULD NOT RUN` banner, whose repair is
the runner's. A green pre-gate stands in for nothing: every declared step still runs and decides
the verdict. A value `pre_gate_command` calls unusable is a leading step that could not run,
its basis that sentence, so the run never reads green over a pre-gate nobody ran. The pre-gate
runs once: `declared_steps` reads a row's declared gate from the step after a leading
`PRE_GATE_STEP` and any leading run of steps named behind `_evidence_io.RED_FIRST_STEP_PREFIX`, so the commit binding is unchanged; `_manifest_phases.phase_gate_default`
leaves the key out of a new phase's gate as it does a sign-off key; a gate that already names it
(by key, or by the same command) runs it there and takes no stage, saying so; and the phase gate
and `--full` take no stage at all. The pre-gate's command is kept verbatim on the row and is part
of what a repeat must match. The `pre` cases in `tests/test_run_test_gate.py` drive each arm
through `main`.

**A task's re-gate after a red runs that red's suites once, as a stage of their own, and their red
stops the gate.** Under `--task` (not `--own`), a run that measures rather than repeats reads the
task's newest recorded run (`last_task_row`: no base run, no `--full` run, a repeat read through
the run it repeats); when that run was red, `red_first_stage` narrows each red step to the suites
its runner named, the way a base run does (`_declared_suites_at_base`, `_derived_at_base`,
`_joined_at_base`), and `run_gate` runs those commands after the pre-gate, each named behind
`RED_FIRST_PREFIX`. With those suites taken out of every gate step that is the plan's recorded
spelling over a path list still holding another path once they are gone (`red_first_beside`), the
suite runs once. A step whose path list is nothing but those suites, and the bare form of the
spelling, which lists no path to take out, keep them, each said once; a step listing none of them
is untouched. A narrowed declared command is published on the row as a per-suite base command is
(`_narrowed_published`).

**Where the stage runs is decided, not assumed: beside the gate only where the two cannot share
state, ahead of it everywhere else.** Beside the gate - in a thread of its own while the gate's
steps run (`_run_beside`) - a green re-gate costs about the longer of the stage and the rest of the
gate rather than the two added. But two runs in one working tree collide wherever the runner keeps
state there - a test database created and dropped, a coverage file, a fixed port, a cache
directory - and a step that keeps the stage's suites would run the same suite twice at once, so a
spurious red would fail the gate. `stage_alongside` therefore allows beside only when every stage
step is the plan's spelling over a path list, no gate step left after the narrowing names one of
those paths or is the bare spelling, and the runner is the selftest sweep, which runs every suite in
scratch directories of its own. The last is read off the plan's evidence, never off the command's
path: `red_first_reading` calls the stage isolated when every red step it was taken from recorded
the sweep's own summary (`sweepCases`, written only for output carrying that summary line). Every
other case runs the stage ahead of the gate, as it ran before it ran beside, and says which arm it
took and why in one `red-first: the stage runs ...` line. `run_gate` itself runs the stage ahead
unless its caller passes `red_first_alongside`, so a caller that says nothing gets the order that is
never wrong, only slower. **The limit:** the sweep is recognised by the summary line it prints, so
another runner printing that same line would be trusted to isolate its children too; and a project
whose suites all run under the bare spelling never runs the stage beside the gate, since that step
keeps every suite.

A stage step that does not come back green stops the gate. Beside it, the gate step in flight is
torn down by its runner's stop event (`_shell`'s `stop`, polled every `STOP_POLL_SECONDS`) and no
later one starts; ahead of it, no gate step is started. Either way every gate step is recorded
under its own name by `not_run_step`, `stoppedBy` the first red stage step - its basis
`RED_FIRST_NOT_RUN` beside the gate, `RED_FIRST_NOT_STARTED` ahead of it, or `RED_FIRST_SET_ASIDE`
naming the exit of a step that answered before the red came back, since a caller's runner has no
stop to read - and the run is `failed` on the stage alone; a torn-down step makes the tree
comparison a race, said as that. A stage that ran whole
and green, and that no gate step was narrowed for, leaves `steps` - it is carried on
`res["redFirstStage"]` in this process and the `--json` answer, and its output and followers
leave the row with it, so no file only the stage named counts towards the run's coverage; one a
step was narrowed for (`red_first_held`) stays at the head of the row, since its answer is that
step's other half - and either way the declared gate the commit binding reads is the gate's own,
since `declared_steps` reads past it. That run measures the whole gate, and a part repeat the
identity offered is measured instead. The pre-gate is no red of the gate's and runs first
anyway; a red-first step of the previous run runs again as it ran, under the same name; a red
step whose runner named no suite, whose list was cut, whose suites are no files of the tree by
those paths, or which only the whole step can run, runs in its place in the gate and is said as
that, since running it in the stage too would run it twice on a green. Every stage command is
kept verbatim on the row, so a stopped run's base and the round after it run it as it ran. A
ledger that will not read costs the stage, never the run (`red_first_or_why`). The `rf` cases
drive it through `main` over the per-suite fixture's call log, the `rfu` cases over `run_gate`,
the `rfb` cases the stage beside the gate: one call per suite over a joined step, the two
commands overlapping, a tear-down, a set-aside answer and the narrowing's keep and leave arms -
and the `rfa` cases where it runs: ahead of a bare step that keeps its suite (the runner handed
the suite alone on a red, the suite and then the step on a green), beside a joined step the sweep
ran, each reason `stage_alongside` gives for going first, and the isolation read off the ledger.

**`observations.countsBasis` is written here for the first time.** It has been copied into every
evidence row by `_evidence_io.row_for` and rendered by the report and the panel since the ledger
existed, while nothing ever set it — a three-valued count shipping without the basis that
explains its unknown arm. It says which steps were counted, which printed no summary this reader
can parse, and, on a mixed gate, that the total is a floor and not a size.

**A step that did not come back zero now says WHICH checks failed**, in `steps[].failing` with
`steps[].failingBasis` beside it. The text was in hand all along and was thrown away: `_shell`
merges stderr into stdout, `ran_count` reads it and `files_named` scrapes it, and then it reached
neither the result nor the row — so a red row named the failing gate **entry** and never a failing
**test**, and two projects answered that by writing their own failing-test reporter around the
gate. One of them recovered the names twice out of an artefact the next run overwrites, which
makes the obvious reflex — re-run and read the output — the one action that destroys the evidence.
Where `summary_count` recognises the runner, `_FAILURE_READERS` parses the names it gave the
failing checks, and a sweep or house step's cases are `_runner_output.house_case_lines`'s, each
carrying its script. Where no reader names a case, `failing` is empty and the basis says
`no failing case readable from step <name>` — never a tail of the output, which for a sweep is
its summary and a run of PASS lines. Only a step that reached no verdict (timed out, killed)
keeps its last lines, under a basis saying that is how far it got. The drive's resume prompt and
the retry brief read these off the row, so all three say the same thing. Three things bound
it: the list is cut to `_evidence_io.MAX_FAILING` **by the writer**, each line is held to
`_journal_io.MAX_VALUE_CHARS`, and only steps with a non-zero exit carry it at all — a row is
hash-chained, so a field with unbounded content is a row with unbounded size. Every line goes
through `_journal_io.redacted_text` on the way in, which is `repo_relative_or_token` under each
path token: a stack frame naming a home directory is the CWE-532 leak the journal was repaired for
arriving through a new door. The terminal prints the same lines **raw**, because a path rewritten
to the outside token is one the operator cannot open, and only the committed file may never carry
it. It is an observation beside the verdict and not a second verdict — the status word, the exit
code and the `failed` entry list are exactly what they were before the names existed.

Exit 0 passed / 1 a command failed, or the gate rewrote a file the work under test declares,
or nothing ran, or a step reached no verdict — a runner that never started, one the OS ended,
one stopped at its bound — or a stop signal cut the run short before every step had reported /
2 the gate could not be asked.
An **empty** gate exits 0 and is reported as itself, never as green: `audit-task.py:_phase_gate`
documents it as a designed state, and printing green would claim a measurement nobody made.
Git that cannot describe the tree is `UNKNOWN` and says so rather than reading as clean.

A script and not an instruction in `reference/orchestrator.md` for the reason
`journal-writes.py` gives against a prompt: a rule that depends on the model remembering holds
until a session forgets, a harness runs a different orchestrator, or somebody adds a gate by
hand next year. It does NOT narrow the gate to the task's files — that changes what a per-task
gate means for every manifest already written, so the refusal names the option and a human
decides.

**Recording is opt-in and lands strictly after the verdict.** `--record` writes the subject's
record and its pointer in the plan (a `--full` run, the plan's full-run record instead, then the
phases that hold it) — all inside the repository this run has just
described with `git status --porcelain`, which is why every one of them happens in `main()` after
`run_gate()` has returned. A write above that line would appear in the very comparison it is being
judged by, and the runner would accuse itself of the rewrite it exists to catch; a case drives the
whole path and goes red the moment anything moves above the snapshot. `--reconcile` runs the ledger
against the plan and nothing else — no gate, no subprocess — so it is safe to hand a human who has
just been told their pointer did not land.

**Whose gate ran is answered, not assumed.** `gate_of` takes an optional task id and returns the
resolved commands *plus the scope they came from*. A task declaring `tests.gate` is run through its
own commands; one declaring none falls back to the phase's and **says so**, because "this task's
gate passed" and "the phase's gate passed while pointed at this task's files" are different claims
for a record to make — the preamble names both ids, and a `graded by:` line sits under the verdict
banner without changing the banner's literal. Absent and empty are one answer, except that a gate
**cleared on purpose** (`tests.gateBasis: cleared`, what `--gate-clear` writes) resolves EMPTY at task
scope, as `commands/task.md` promises; an unknown task id is an error rather than a quiet fallback,
the distinction `owned_files` already draws.

**What did not finish is separated from what failed.** A timeout and a failure to *start* used to
be one answer — both were swallowed into `except Exception` and reported as exit 127, so "the suite
hung" and "the binary is missing" arrived identical. They are different repairs, so they are
different words, and neither is read out of an exit code: 124 and 127 are codes a real command may
return on its own, so the category comes from what the wrapper observed and travels beside the code.
A missing binary under `sh -c` is read off the **shell's own diagnostic** beside the 127 —
`no_verdict_signature()` holds each spelling a case holds the tool's own output for, and vitest's `No test files found` beside its
exit 1 — and only where the output carries no end-of-run report, so `reached_a_verdict()` stays the
guard for a runner whose exit status is a count. A bare 127 is still a failure, pinned by a case.
A jest worker killed by a signal leaves jest's own exit at 1, so that kill is read from jest's report
(`jest_worker_signal()`), and only when every failure it names is one; the coverage question is asked
only of steps that reached a verdict.

**The process GROUP is torn down, not just the child.** `subprocess.run(timeout=)` kills the direct
child, and under `sh -c` that child is the shell: `npx` → `node` → its workers outlive it, keep
running and keep **writing** — into the very tree this script is about to describe. So a step is
spawned into its own session (or process group on Windows) and stopped with `killpg`, a grace
period, then `SIGKILL`; `taskkill /T /F` where `killpg` does not exist. `shares_our_group()` guards
the one way that goes badly wrong: where the child shares this process's group, signalling it would
kill the caller, so the narrow kill is taken and the teardown reports itself **unconfirmed** rather
than implying a clean stop. Consequently **an interrupted run makes no tree comparison at all** —
`treeMutated` is `None` with a basis naming the race, the same refusal `_tree_stamp.porcelain`
already makes for a tree git will not describe.

**`head` no longer claims what it cannot.** A task gate runs *before* the task commit, so a run
executes against HEAD plus staged edits plus unstaged ones plus untracked files — two failed
retries at one HEAD were indistinguishable. `testedState` carries a `scopeDigest` over the files the
work **declares**, taken **before the first command** (a fix-in-place gate rewrites exactly those
files, so a digest read afterwards would answer a different question than the one asked), and a
`dirtyDigest` over the pre-run porcelain lines, which costs no extra git call. Both reuse
`_journal_io`'s `canonical` and `file_hash` rather than starting a second way to hash. The limit is
stated and pinned: `dirtyDigest` records *which* paths were dirty, not their contents, so editing an
already-dirty file outside the declared scope moves neither digest. It discriminates retries; it is
not a reproducible snapshot of the repository.

**`--also <phase,...>` is a group's one run.** Phases built on one combined branch share one tree,
and a group sign-off runs the phase gate once, for the member whose `testGate` holds the union.
Owned by that member's files alone, the run reported a rewrite of a file only another member
declares beside a pass. `--also` makes the run own the union of every named member's files
(`group_owned_files`), so the `GATE MUTATED THE TREE` refusal, the coverage answer and the
`scopeDigest` all cover the group. It is additive — absent, the run is what it was — refused beside
`--task`, and a member the plan does not carry is refused rather than skipped. `audit-task.py
signoff` compares that `scopeDigest` against the members' files as they stand when it records a
`passed` verdict, which is how the verdict knows the run it rests on is current.

**A selection miss is asked of pinned paths, and its remedy runs as printed.** The `--full` path
hands its steps to `_evidence_io.selection_miss`, which pins each suite the runner named with
`pin_suite` before asking whether a derived gate listed it; a name that pins to no tracked path,
or to several, prints `SELECTION MISS not asked of <name>: <why>` and is never counted as
listed. The whole ledger read goes in, lost lines included (`unreadable_names`): a file read with
losses may hold the bounding run, so no miss is asked and the `SELECTION MISS not asked:` line
names the file. `_miss_remedy` prints each command as `python3 <audit-task.py> … <manifest>
--project-dir <project>`, the script resolved by `_loader.script_path` and every path absolute and
shell-quoted, so it runs from any directory; the suite in it is the pinned path.

**Withheld mutes.** `withheld_mutes(manifest, task_id)` names the bugs whose mutes a run may not
honour, and `mute_decision` refuses each such entry with that sentence as its `why`, whatever its
`until`: the bug whose `taskId` is the task under `--task` — a mute inside its own fix task's gate
would hide the failure the fix must be seen to clear — and any bug closed by its effective status
(`_manifest_io.effective_bug_status` in `_status_facts.CLOSED_BUG`), whose quarantine is over.
The full run passes no task, so only the closed-bug rule applies there.

**The project is the manifest's.** Without `--project-dir`, the project is
`_panel_write.project_of_manifest(manifest)`, the answer `full-gate.py` and `audit-task.py` read, never a count of directories up from the file — that count is right only for
`<T>/docs/audit/<file>` and would record anywhere else into a ledger outside the project.

**A task's affected selection is kept per tree identity.** The kept answer is the arms' selection,
the same whether the task runs it or defers it (`_affected_tests.defer_to_signoff`), so it carries no
part saying which; what a green row is repeated under is the reuse identity, taken over the steps the
run takes. Where the arms selected a suite, a run that deferred it and one that ran it took different
steps, so they are two identities and neither repeats the other (`dfr5`, `dfr6`); where the arms
selected nothing, the two runs took the same steps and one repeating the other is correct. `affected_steps()`, handed the project and
the plan, takes `selection_key()` over the tree's content identity (the reuse identity's own digest, the
recorder's paths left out), the changed paths the selection is asked about, `meta_part`, the names of
the task's gate entries, the suites they run whole (`run_whole()`, read through the phase's spelling,
a sibling's entry included, which nothing else in the key holds - `scd3`) and the bytes of the modules
that make the selection, and reads the answer
`_affected_tests.read_selection()` holds under it before it gathers anything. A second ask over the same
identity - a read-back of a recorded green is one - gathers no listing; a change to any part of the key
asks again, and a write the recorder itself makes does not. An answer is kept only when the key read after
its gathering is the one read before it, so a selection measured while the tree moved is never filed under
either tree. A caller that names no project and no plan has no key and gathers every time.

**The gate reach is kept beside it, under the same tree identity** (`reach_key()`). Both keys are
`kept_key()`'s: the content digest, `meta_part` and the selection modules' bytes, under a label of
their own, then what the one answer reads besides. For the reach that is the entries the run carries,
the suites they run, the declared files it asks about (already told from directories on disk) and the
phase's path-scoped spelling (`_affected_tests._spelling`), the one thing of the phase `path_reach`
reads - so a sibling's entry that changes the spelling moves the key, and a status or a note written
into the phase does not. `kept_answer()` is the one keep-or-measure step both go through. This is what
lets a drive's read-back that measures an entry naming the plan - an entry the reuse identity leaves
out, so it is measured on every run - read the launch's selection and reach over the same content and
gather nothing (`rbs1`); a file under the tree with other bytes moves both keys and both are gathered
again (`rbs2`). The key holds content and no clock, so a kept answer cannot outlive a change to any
input it was measured over.

**Which declared files a task's run reaches** (`gate_reach`). A passed gate run is evidence only
for the files its suites read, so a `--task` run with a gate of its own says which of the task's
declared files no suite of that run reaches - the declared entries, the suites the affected steps
added, and the phase gate's entries when the selection widened to it. Each declared file is asked
of `_affected_tests.reach_answers` alone, over the `seen` the run's affected gathering already
filled, and `_manifest_phases.gate_reach_gaps` compares the answers with `_affected_tests.gate_named_paths`
and with `whole_tree_suites`: a step that calls a suite runner with no path and no option that may
select cases (`_bare_runner`) names no path, yet runs every suite its runner's own collection rule
takes - the sweep's `SWEEP_DIRS`, pytest's configuration, each read as text through
`_runner_collects.collects` with nothing started - and, only where that reading cannot tell, every
suite of a kind the plan spells the runner with (`_suite_command._runs_whole_tree`). A plan
recording no path-scoped spelling has no `settled` answer, so without it a bare sweep's suites
were reported unrun while the same run ran them; a suite outside every sweep root still is
(`wtr1`-`wtr3`). Suites are named where the derivation read them off the tree, never re-rooted.
A `files` entry is a literal path whatever characters it holds (`_task_outputs.entry_is_pattern`),
so `app/[slug]/page.tsx` is asked; a directory is named as not asked. Each gap prints one
`gate reach: <path> -- <why>: <suites>` line under `covers:`, and the result and the evidence row
carry `gateReach` (`{gaps: [{path, why, cause?, suites}]}`) in `_evidence_io.gate_reach_record`'s
bounded shape: the gaps and each gap's suites cut at `MAX_PATHS` with the cut counted
(`gapsDropped`, `suitesDropped`), every reason through `redacted_text` - `why` and a widening's
`cause` each on its own, so the fixed clause never spends the bound a failed listing's exit and
consequence need - and no copy of the step names `steps` already holds. The printed lines are bounded the same way (`reach_lines`): at most `MAX_PATHS`
gap lines and one `gate reach cut:` line counting the rest, a gap's suites named until
`SAMPLE_BUDGET` is spent. The reading is advisory and fails open (`reach_or_why`):
an exception in it is one `gate reach not asked: <why>` line, `gateReachNotAsked` on the row, and
the verdict stands. Every reach lead is in `_STATEMENT_OPENINGS`, so the short form never clips one
away. It is read only on a measured run - after the reuse lookup, so a repeated verdict starts no
listing - and never under `--own`. A repeated verdict carries its source row's `gateReach` or
`gateReachNotAsked` (`reused_result`, as it carries the banners) onto its result and row, and
`repeated_reach_lines` prints that reading with each line naming the run it came from - or one
`gate reach not asked:` line when that row holds neither. The gathering and the reading run with `arm_interrupt`
installed, so a SIGTERM surfaces as the interrupt that tears every listing's group down, and
`stopped_before_run` turns that interrupt into one `GATE CANCELLED:` line naming the signal and a
stopped run's exit, with nothing recorded.

**A red read against its base, by the failing case.** A failed `--task` run carries `baseRed`
(`base_red`): its red steps against the newest run that tested the base commit itself
(`_evidence_io.base_run`). A suite is red at base too only when the base run's lines name every
case the task run names in it (`step_cases`, `_case_key` - a house case by its script and id, a
row's clipped label by its head), so a base red on other cases of the same suite charges the suite
to the task. Red at base too stops the task with no writer session, so it rests on case evidence
alone (`_suite_at_base`): two suite verdicts whose lines name no case (a jest suite's bare titles,
a file that died before printing one), a case list or a suite list cut at its bound (`CASES_CUT`),
and a house escape label (`_escaped` - the same words whatever raised) each read as not
comparable, which resumes the writer. A derived step's name carries its suite list, so it is
matched to the base by the
suites it ran (`_evidence_io.step_runs_suite`), never by its name. A task gate is never a base run
- it runs on HEAD plus the work - so **`--base-of <runId>`** takes one: the red steps of that
recorded run, by the names and commands its row keeps, run in `--tree` (a checkout of the base
commit) with no task id, recorded under `_evidence_io.BASE_SCOPE` with no pointer, and the run read
against its base again printed (`--json` for the drive). A derived step's row keeps only a digest
of its command, so its command is spelled again for the failing suites the step names, by the
derivation that spelled it on the task's run (`base_commands`, `_affected_tests.entries_for`) - each
suite the runner named spelled as the path the step's name lists, which it matches through
`_evidence_io.resolve_named`, since a runner may print a suite relative to its own directory. A
red step that cannot run again - its runner named no failing suite, a suite it named matches no
one path its name lists, the plan has no path-scoped spelling, a declared step kept as a digest -
is named in the answer's `notRun` with its reason,
and when that is every red step nothing runs and the answer still prints, with an empty `steps`.
A JOINED step - the declared entry and the affected steps run as one call
(`_affected_tests.joined_steps`) - is read part by part through `_evidence_io.step_parts`: a
failing suite one of its affected steps lists is spelled again under that step's arm and name, as
a lone derived step's would be, and one of the entry's own paths is run under the entry's name,
the recorded spelling over those suites (`_joined_at_base`); `_charge_step` answers each against
the base step of the same part. The join comes after the `executor.phaseGateOnly` split, so what
the setting leaves out is weighed step by step as each arm proposed it, and the reuse identity is
taken over the steps before the join, so the same two lists are one identity whichever way they
ran; `repeat_plan` measures a joined step when any entry it carries grades a left-out path. The
`jn` cases drive the run, the repeat and the base.
A recorded base run is kept on the red task's record (`_evidence_io.keep_base`, its outcome in
the answer's `keptOn`), and a red whose every red step a recorded or kept run of its commit already
measured (`_evidence_io.base_unmeasured`) is answered from that run with nothing run or recorded,
the run named under `kept` (`kept_base_answer`); **`--kept-only`** asks for that answer alone and
needs no `--tree`, refusing where nothing is kept. `kbg1` drives it.
A RED DECLARED STEP IS MEASURED OVER THE SUITES IT NAMED when that is the same check over fewer
suites: a step in the bare form of the plan's recorded spelling (`_affected_tests.is_bare_entry`,
asked of its name and of its kept command) whose runner named its failing suites runs at the base
as that spelling over them (`_affected_tests.spelled_entry`), recorded under
`_evidence_io.base_suites_step_name` with the command kept verbatim
(`_declared_suites_at_base`). It runs whole, as before, when the runner named no suite, named more
than the row carries, or named one that is not a file of the base tree by its own
repository-relative path (`_tree_suite`) - a suite printed from another directory, or one the task
created. The reading answers such a step suite by suite whenever `_evidence_io.base_unmeasured`
does (`_per_suite_base`, the one precondition both keep): each suite by the per-suite base step
that ran it (`_evidence_io.suite_base_run` / `suite_base_step`, through `_charge_step`'s
`per_suite`), one none ran not comparable, so a base never answers for a suite it did not run. A
reading that took several runs names them under `BASE_RUNS_READ_KEY`, newest last and `run` the
newest, and `uncarried` asks every one of them, moving every suite charged to the task when any
was measured for another red. Kept bases stay keyed by commit and evicted by run
(`_evidence_io.MAX_KEPT_BASE_RUNS`, newest kept): a base never answers a suite it did not run
whichever runs are kept, so eviction costs only a re-measurement, and that one now runs the
suites the red names rather than the whole step. A red some of whose suites a kept base answers
is measured over every suite it names, not only the unanswered ones, so one run measured for it
answers the whole red and carries the recorder's writes its tree held. `bps1`-`bps8` drive it.
THE RECORDER'S OWN WRITES are inside the tree a task gate reads - the plan, its shards, the
journal and the filed returns (`_evidence_io.recorded_paths`), uncommitted while the task runs -
so a project check that reads the plan can go red on them alone. A base run therefore lays them
over its tree first, from `--recorder-from` (the tree the red ran in; the project when not given),
and leaves them out of its dirty digest as well as its scope one, so it still reads as its commit's
clean tree and its `dirtyBasis` counts them (`lay_recorder_writes`, `run_gate`'s `dirty_excluded`).
A recorder path the red's own work declares in its `files` (`owned_files`) is not laid: an edit
the task made there is its work, so that path keeps the base commit's content
(`_task_outputs.covers` decides, a file inside a mirrored directory included), and a recorder
write inside it is read as the task's; a base whose work's files cannot be read runs nothing.
A base charges a suite to the task only when it carried the writes the red's tree held: it was
measured for that red (`_evidence_io.BASE_OF_KEY`), or the red's tree held no recorder write
(`RECORDER_HELD_KEY`, read off the snapshot `run_gate` takes before its first command and kept
on the run's row and record, `_evidence_io.RECORDER_HELD_KEY`, so a kept base reads it too). Any
other base keeps what it reads red at base, and what it would charge to the task becomes not
comparable (`uncarried`, the moved suites kept on the reading as
`_evidence_io.BASE_UNCARRIED_KEY`), so the verdict is `not-knowable`, a kept base answers no such
red, and the drive measures the base for it. A red the task's work causes beside a red the
recorder's writes cause stays the task's only in a case those writes leave passing: the reading
compares failing cases, so a task red in the same case reads as red at base. Measuring the task
gate in a tree whose recorder paths hold their committed content was weighed and not taken: it
changes what every step reads, and a copy of the project has none of its ignored dependencies.
`rcw1`-`rcw10` drive it, and `test__evidence_io`'s `rh` cases the row and the record.
`bc1`-`bc4` and `be1`-`be5` drive the comparison; the `bod` cases the derived step's base; the
drive's `bm`, `bdr` and `bt` cases drive `--base-of`.

**WHAT A LANDED COMMIT CAN BREAK - `--landed <taskId>`.** A task run reads what the tree changed
against `HEAD` (`task_changed_paths`), which over a clean checkout of a landed commit is nothing,
and leaves a `tests.add` task's affected suites to the phase gate. This mode reads the commit off
the task record and asks `git diff --name-status -M <commit>^ <commit>`, less the plan's record
paths (`landed_steps`). The selection is `_affected_tests.select` and `steps_for` with no gate
entry excluded; `defers_arms` and `defer_to_signoff` are not asked, and neither are the pre-gate,
red-first or `executor.phaseGateOnly`. A widening runs the phase's gate. It runs in `--tree`, or
in the project, and either must be at that commit with nothing dirty outside the recorder's paths.
With `--record` the run is appended to the evidence ledger as one `BASE_SCOPE` row naming no task
and no phase (`_append_landed`), so `base_run` returns it for that commit even when the task whose
commit it is gets excluded, and no record or pointer in the plan is written. Refused, with nothing
run: a task with no recorded commit, a tree that is not clean at the commit, and `--task`,
`--full`, `--own`, `--also`, `--reconcile`, `--base-of`, `--reuse-only`, `--receipt` or `--launch`
beside it. That row is the one a command of this plugin still appends to the ledger: it is
hash-chained like the older rows, and no journal row anchors it. A selection
with no step to run exits red with `NO CHECK RAN` and records nothing. The `ldd` cases drive it.

**THE UNATTENDED MARK - a contract a project's runner may read.** A run of this script that is
passed `--launch` or `--receipt` sets `AUDIT_GATE_UNATTENDED=true` (`UNATTENDED_ENV`,
`UNATTENDED_VALUE`, the source of both) in its own environment, so every command it
starts inherits it, and puts the environment back when the run ends. The drive passes those flags
to a task gate, in the background or in its own step, and to a phase gate it launches in the
background: nobody is typing at those runs, so a runner may take every core. It says that and
nothing else - it is not `CI=true`, and nothing asks a runner to change anything else on it. A run
naming neither flag sets nothing, and leaves a mark the caller exported as it came; that covers a
hand run that names neither, a `--base-of` measurement and a phase gate the drive runs in its own
step. Nor does a run also passed `--share-cores` (`SHARE_CORES_FLAG`, `marks_unattended`): the
drive passes it to a task gate it launches with a red-first proof beside it, so a runner keeps its
default width and the cores that leaves idle are the proof's (`drive-phase.py`'s `launch_gate`, below).
This repository's sweep reads it for its job count alone (`default_jobs`) - a count drawn, off CI
and without `--jobs`, from one pool of slots every sweep on the machine shares (`machine_pool`),
so several marked gates on one machine together still take every core once - and drops it from
the children it starts, with the session's other variables. The `um` cases hold the setting in
both directions. A gate whose red-first stage runs beside its step starts two such sweeps in one
run; both are top-level, so both draw from that pool (`join_machine`) rather than each taking
every core, and the `bsb` cases hold it with the stage and the step run together - over the
pool, and with it switched off, where the same pair goes past the budget.

**A task's run cuts a changed module's own staged suite to its blocks; the phase gate never
does.** On a task-scope run of the task's own gate (not `--own`), each sweep step naming a staged
suite the change holds - one of the task's changed files, or the own suite of a changed module
(`_impact.suite_stems`) - has `--blocks PATH=LABEL,...` appended with the labels
`_gate_blocks.select_blocks` names from the suite's and the module's text at HEAD and in the tree
(`staged_cuts`); one line per suite says how many blocks run and why, or that it runs whole and
why. A module whose HEAD copy cannot be read is read as new at HEAD only when git says HEAD holds
no such file (`_head_holds`); otherwise every staged suite runs whole, said, since a copy git could
not read is no new file. Through the sweep, not as `--selftest --stage` calls, so the blocks keep the sweep's scratch
directories, its block pool and its summary. The cut happens after the declared part is read, so
the gate digest a commit binds to is the declared gate's, and before the reuse identity, which
carries it (`reuse_identity(blocks=...)`, `_evidence_io.reuse_parts`): a verdict over some blocks
is never repeated for a whole-suite run or a cut to other blocks, and a run with no cut keys as
before. The cut commands are published on the row, so a later read runs them as they ran. A
phase-scope run never cuts, which is what makes the cut safe to take: every block a task gate
left out runs at sign-off over the final tree. `executor.taskGateBlockShare` is the share
past which the suite runs whole rather than cut; a value that is not a share stops the task's
gate. A suite is cut only when nothing it leaves out is lost: each cut suite is recorded on the
row as owed to the phase gate the way a deferred suite is (`owe_cuts`), so the phase gate's run
runs it whole and sign-off refuses a run that did not, and a plan recording no subset spelling the
phase gate could run it under cuts nothing (`cut_owable`), said. A sweep at the tree under test
whose `--help` does not name `--blocks` is never handed it (`blocks_supported`, asked once per
runner content): the suite runs whole, said; and a sweep step that exits its usage code with no
summary reads `could-not-run` (`sweep_usage_refusal`), never a red of the work. Measured on
the drive's own suite before this existed: a task touching the drive ran every block on every
round. A fix task opened from a failing run (`tests.gateBasis` `failing-from-run:<runId>`) keeps
in its cut the blocks it owes - `tests.failingBlocks` when it names them, else every block that run
was red in (`failing_from_blocks`, over `_block_culprit.red_blocks`) - whatever its change names;
when that run cannot be read, or holds a red no block can be named for, nothing is cut, said.
Cases: `stc` (the cut, the phase gate's whole run, the share, the key, a fix task's red blocks,
what a cut owes, a runner that runs no cut).

### `plugins/audit/scripts/governance/full-gate.py`
`full-gate.py <manifest> [--project-dir DIR]`, or
`full-gate.py <manifest> --learn-from RUNID [--project-dir DIR]`, or
`full-gate.py <manifest> --ci-run RUNID --phase P [--project-dir DIR]` — **the one command of the third
place**, meant for a pre-push hook or a CI step that should not have to spell out
`run-test-gate.py --full --record` and its own refusals itself.

**Delegation, not re-implementation.** An entry point may not import another entry point, so
this resolves `run-test-gate.py` by basename (`_loader.script_path`, never loaded — see
`bench-report._bench_fixture` for the same shape) and runs it as a **subprocess**, streaming its
combined output line by line and exiting with its **unchanged** code. Nothing here re-derives
what a green or a red full run means; that verdict is `run-test-gate.py`'s alone.

**The one branch this file decides for itself.** `run-test-gate.py --full` refuses (exit 2) a
plan with no `meta.fullGate` — a usage error for a phase-scope caller asking for a run with
nothing to run. A pre-push hook is not that caller: a plan that never declared a third place must
not block every push, forever, over a gate nobody asked for. So this file asks
`_evidence_io.full_gate` whether a **runnable** full gate is declared, before invoking anything,
and answers with the sentence and **exit 0** instead of letting that usage refusal reach an
operator's shell as a blocked push. A `meta.fullGate` holding only review-only entries is no
runnable gate, so it gets the same exit 0, with the entries it left out named.

**A red run is learned from, and still blocks.** After a non-zero exit this file reads the run
the runner recorded, the plan's full-run record as `_evidence_io.read_rows` reads it back
(`_evidence_io.row_by_run`, with the id off the runner's own `evidence: recorded`
line; with no such line, the full run carrying the launch token the script handed the runner —
never an earlier run at the same head, nor another run stamped in the same second) and files what it taught through `audit-task.py`, as subprocesses: a
`couple` and a `bug-add` per `selectionMiss` entry, and a `couple --caught` per suite the plan
already coupled that the runner named failing — pinned by `_evidence_io.resolve_named`, so a name
that fits several coupled suites credits none of them. A suite the row lists in its own
`selectionMiss` is never that row's catch: the row says no derived gate ran it, so a coupling
the row creates or widens, or one another row with the same miss taught, is not credited by it —
in either order, which is what makes a second pass over the same row file nothing new. Each verb's own output and exit code are printed;
the exit stays the runner's. It never acts on a green run, on a run the runner said it did not
record, or on a failure the runner did not **name** (every miss is re-asked of
`_evidence_io.named_failing_suites`, which also skips a muted step). The couplings a catch is
credited to are read before any verb here writes, so a suite this run coupled is not also
credited with a catch by it. A miss whose `sources` the row cut (`sourcesDropped`) is
**not** coupled — coupling a suite to a prefix of what it depends on narrows it silently — and
the bug it files says so and points at the tasks' files in the plan. A miss an open bug already
tracks, or a coupling that already covers every source, is not filed again, so a push retried on
the same red does not multiply bugs.

**A miss is filed under its pinned path.** `learning_plan` pins each miss's spelling with
`_evidence_io.pin_suite` over one `suite_listing` of the project, so `couple --test` and
`bug-add --files` name a file the plan can open and the existing-coupling check reads the key the
plan holds. A spelling that pins to no tracked path, or to several, still files its bug — the
failure happened — with no `--files`, no coupling, and a note saying why. Whether a miss is one the
runner named is `same_suite`, never a suffix, and whether the row lists a coupled suite as its own
miss is `own_miss`, the reading `couple --caught` refuses by.

**The text a verb is given is sent on its stdin, at the call that builds it.** A bug's description
is assembled from a row's pieces, and `audit-task.py` refuses on argv the marks a shell leaves in a
typed line (a doubled space, whitespace before punctuation), which an assembled sentence carries
whenever a piece did. `learning_plan` builds the `bug-add` verb through `_verb_with_text`, which puts
`-` after `--description` and the sentence in the verb tuple's fourth element; `_run_verb` feeds that
text to the child, and no later step rewrites an argv. `_stream_subprocess` writes it whole before
reading any output and treats a pipe the child closed first (a verb that refused its arguments
before reading) as the child having refused: the child is reaped and its lines and exit code are
the answer. The argv lint in `test_drive_phase.py` reads this file as well as `drive-phase.py`.

**The project is the manifest's, and a lost file is named.** Without `--project-dir` the project
is `_panel_write.project_of_manifest(manifest)` — the plugin's one answer, never a count of
directories up from the file — and it is always handed to `run-test-gate.py` as `--project-dir`,
so the runner records into the very plan the red branch then reads. When the run is not among
the readable runs and `read_rows` could not read some ledger or plan file in full, `find_row` says
so, naming the file (`_evidence_io.lost_in_read`) with the `--learn-from` command to ask again
once it is repaired, rather than calling the run absent.

**`--learn-from <runId>` learns from a recorded run, running nothing.**
`full-gate.py <manifest> --learn-from RUNID [--project-dir DIR]` reads the run where every
recorded run is read — the plan's full-run record (`meta.lastFullRun`, the newest full run of any
verdict), or an older full run's frozen ledger row while that row is there — with
`_evidence_io.row_by_run`, and hands it to `learn_from_row`, the one function the red branch also
calls, so the rules above are stated once. `row_refusal` refuses a run that is not full scope and
one `_evidence_io.row_is_red` calls green — the one home of the runner's own reading, since
`run-test-gate.py` exits 0 exactly when `status` is `passed` — and a run id the readable runs lack
is refused with `_evidence_io.run_not_found`'s sentence, naming both places and each file
`read_rows` could not read in full, the way `audit-task.py`'s `--basis-run` lookup does, and saying
that a full run a newer one replaced is no longer held. Every refusal is one `[full-gate] cannot
learn from run …` line and exit 1. Unlike the red branch there is no runner's verdict to keep, so a
failed verb or a raise is exit 1 too; exit 0 means the learning ran, and when it filed nothing the
lines above the summary say why. Learning twice files nothing new, by the own-miss rule above.
`--writer`, which named a CI build's ledger file, is gone with the row it named: it is an unknown
flag, exit 2.

**`--ci-run <runId> --phase P` is the one path from a CI run to the plan.**
`full-gate.py <manifest> --ci-run RUNID --phase P [--project-dir DIR]` asks `gh run view` for the
run's core - id, head, status, conclusion (`CI_CORE_FIELDS`, through `ci_view`, the one seam a
case stubs) - reads it with `read_ci_run`, and writes the phase's `ci` record through
`_evidence_io.write_plan_file` under the `index` lock. Before the save the assembled plan is
revalidated with the record in place by `_manifest_rules.bound_validator`, and a finding or a
schema line the record adds - including a keyword the reader could not check - refuses the write,
exit 1, with the refusal naming the repair and the way on without CI. **A red run (`CI_RED`) files
no bug: it updates the phase's one record of "CI red at the phase head", `ci.red`** - the run, the
head, the conclusion, `failing` (each failing job with its failing steps, a step that ended
`cancelled` standing in when a job ran out of time) or `failingWhy` when that list cannot say them,
and `openedBy`, the run that turned the phase red. A later red run updates the same record rather
than adding one, a run that is neither red nor green leaves it as it was, and a green run at a different head than the record's `sha` closes it
(`closedBy`, `closedSha`, `closedAt`) where it stays (`_red_after`), and so does a green run at the same head when the
record's conclusion is `timed_out` or `startup_failure` - CI's own word, not the code's; a green run at the same head of a
`failure`, or one naming no head, is recorded and leaves it open, since a rerun of the code CI graded red is not a fix. Every record written is also
appended to `ci.history`, so no run is dropped from the plan. The jobs are a second call
(`read_ci_jobs`), so jobs `gh` cannot list put `gh`'s words in `failingWhy` and never refuse the
run. This replaced one high bug per red run: an open high bug fails `status --gate`, which every
task gate runs, so the tasks fixing the red could not pass their own gates, each red run added a
bug the last had not merged with, and the bug reddened the next CI run's status step. `ci.red` is
read by no status gate; the drive holds sign-off and landing on it (below), and this repository's
release guard (`.claude/hooks/guard-release.py`) holds a release on it: `read_held_phases` lists
every phase whose `ci.red` is open, merged or not and under any cadence or none, read through
`full-gate.py`'s own `open_red`, beside the provisional and unanswerable phases. A run whose core cannot be read - `gh`
absent or failing, output that is not the run asked for, a completed run with no conclusion - is
refused with its own exit, `E_UNREAD` (6, above the lock codes), nothing written. A run not yet
concluded is recorded with a `basis` and no `conclusion` - the basis names the status and not the time it was read, which the record's `at` carries - and `--ci-unreported SHA --phase P
--basis TEXT|- [--run RUNID]` records the same way a run not listed, or listed and not readable;
the basis says which. A record written also appends a `phase.ci` journal row (the phase, the run
id, the sha as `head`, the conclusion, the basis): a run recorded after another leaves both rows,
and reading the same run again writes neither a record nor a row, a run still in progress included (`fgcr1`–`fgcr3`). The module docstring holds the table of what each case writes
and what the drive does after it. The drive's CI cadence (`drive-phase.ci_settle`) only finds the run and hands
it here: at a close anything unread is a did-line, and just before the sign-off commit every outcome
is recorded, so the read stops only on a refused record, a usage error or the lock - each stop
followed by `CI_WAY_ON` - and nothing in the drive files a bug. **An open `ci.red` holds sign-off
and landing** (`drive-phase.ci_red_stop`, asked before the triage and again before the sign-off
commit), and the stop names the record and what closes it: with no run out and a head CI has not
graded since, the drive dispatches one there (`ci_dispatch`, which returns whether a run went out and was left out to read, and the stop says a run is dispatched only when it did - after a refused push it says none went out and that the next `next` dispatches again); with a run out, the next `next` reads
it; at the very head CI graded red, a task that fixes it comes first, and its gate does not count
the record - unless that run ended `timed_out` or `startup_failure`, the run's own and not the code's, where the stop
names a commit with no change (`git commit --allow-empty`) as the way on, and the drive
dispatches no run there. Under no `ci.cadence` the drive makes no CI call and holds neither sign-off nor landing
on CI - it says the open record in a did-line - so `CI_WAY_ON` stays a way on; the release guard
still holds a release on the record until a green run closes it or the owner types the bypass
keyword.

**A recorded task gate without `--tree` is refused while the task's wave tree holds work the
project does not** (`wave_tree_refusal`). A task registered by `manage-worktrees.py task-add`
works in its tree, and the project's checkout holds that work only once `integrate-task.py` has
carried it in, so such a run would measure the project's bytes and file them as the task's
evidence. The refusal names the tree to pass. It is lifted when the integration record - the
`audit-wave-integration.json` state file in the phase checkout's git directory - holds the task
`done` for a base the tree has stood on (`wave_integrated`, `bases_stood_on`): the marker's
current base, or any base its `baseMoves` took it from. The integration record is the authority
on whether the work is in the phase checkout. The marker's current base alone is not enough,
because the drive moves a member's tree to the phase head (`advance_member`), and that rewrites
the base after the integration has recorded the one the tree was cut at. Reading the current base
alone refused the drive's own re-gate on every pass. The fix is pinned by `wt9` and `mrg1`, and
`wt6` and `wt10` keep the refusal: an entry `reopened` by a new start, one left `writing` by a
cut-short placement, or one for a base the tree never stood on is still refused. `--refusal-only`
asks the door alone: it exits `E_ASK` with the refusal's sentence, or 0, and measures, records
and marks nothing (`wt11`). It is the drive's question before it prints a gate line.

### `plugins/audit/scripts/governance/drive-phase.py`
`drive-phase.py next <phaseId|taskId> [manifest] [--project-dir DIR] [--task] [--answer OPTION]
[--reason TEXT] [--fix FINDING[,FINDING]] [--verbose] [--outcome-exit]`, and `drive-phase.py auto <phaseId|taskId>
[manifest] [--project-dir DIR] [--task] [--verbose]` — **the step driver.** One `next` reads the plan and the filed returns, performs
every step of the phase's run that is due and needs no judgement, and prints exactly one
instruction: `dispatch` (an agent type, the task, its model and the brief file `audit-lookup.py
brief` wrote), `decide` (a named decision with its options), or `done`. **Its process exit is 0
for every outcome the drive goes on from**, 1 for a stop and 2 for a usage refusal
(`_decide.process_exit`, read by `next_exit`): Claude Code shows a non-zero Bash exit as a failed
tool call and runs no PostToolUse hook after it, and every command file has the model run `next`
after nearly every step, so an instruction to act must not exit like a failure. The verb is in the
printed line. `--outcome-exit` is for a script that branches on the code alone: it exits with the
outcome's own code - `_decide.EXIT_CODES` for the verb of the step it printed, or a usage refusal -
so a dispatch and a decision exit apart. The plan's index lock held by a live run is a wait, not a
stop. A task commit the verb refused is not a stop either: `close_task` and the writer's
`writer_commit` and `executor_commit` end it at the `commit-refused` decision (`commit_refused`). The
verb is asked once more with `--json` to say which check refused (`refusal_answer`), and the decision
records whether that answer carries the gate verdict (`carries_verdict`): `override` is offered only
then (`_decide.withheld`), since the verb reads `--override-verdict` at its verdict check alone. An
`override` answer is held for one ask (`COMMIT_OVERRIDE`) and passed to the verb by `commit_args` as
the one argument `--override-verdict=<reason>`, so a reason with a leading dash is not read as a flag.
A writer-path refusal whose whole reason is undeclared paths clean at the start (`undeclared_split`) is
not a `commit-refused`: `settle_undeclared` never commits the declared subset over a green verdict taken
on a tree that held more. The paths that gate measured - each last written no later than the second
its green run began (`gated_split`, `gate_began`), or with no file to date - are the wave's
`undeclared-change` decision, marked `COMMIT_ASKED` apart from a submit's: `widen` declares them
and gates the widened task again, so the commit carries them; `discard` sets them aside and gates
the tree the commit will hold. A path written after that run began is an artefact the gate never
read, and is set aside with no decision (`settle_aside`), as before (`xs1`-`xs7`, `ucd1`-`ucd5`). The decisions made on values alone are `_decide.decide`'s, below. The command body is the
loop — run `next`, do what it prints, run `next` again — so a task costs the main loop four
requests: dispatch the executor, `next`, dispatch the reviewer, `next`. `dp2` in
`tests/test_drive_phase.py` counts them over a drive of a fixture plan. On every config both
dispatches are `run-agent-session.py` sessions - the dispatch's `run:` line, which the main loop
starts in the background, is a handle rather than the runner's whole command: `drive-phase.py
launch <hand-out>`, the absolute path of the hand-out `open_dispatch` already writes
(`session_command`). The whole command names the paths a session runs under, so its length grew
with the temp directory a project sits in and a wave's later members fell past the cut `--explain`
makes at `EXPLAIN_BYTES`; the handle carries the project's path once, inside the hand-out's. A
handle relative to the project made `launch` resolve it against `--project-dir`, else
`CLAUDE_PROJECT_DIR`, else the cwd - none of which the printed line carried - so a main loop whose
shell stood in a wave member's tree was refused and the session never started; the absolute path
starts it from any directory, and `launch` still reads a relative one against the project. It
`exec`s the hand-out's command where the platform has `exec`, so a background kill reaches the
session; an unreadable hand-out is refused naming its path. Before the `exec`, `launch_refusal` refuses a hand-out whose task is not `in_progress` under the start its file name carries - in the plan of the nearest directory at or above the hand-out whose `stateDir` holds it (`handout_project`; not a git work tree, and not git's top level), not of the tree the shell stands in, whose committed plan may not read the task as running; a phase's validation or phase-review hand-out, named after the phase rather than a task (`handout_identity`), has no task status to check - one a later hand-out of the same task and role supersedes, and one already launched: under the launch claim (`claim_launch`, which the exec'd session keeps holding) it stamps `launchedAt` into the hand-out, so a second launch is refused while the session runs and, once it ended, when a stream of its task and role stamped since the hand-out shows a session began. A stamp with no such stream behind it - the launching process died before the runner began - is stamped again (`never_began`), so the one command the wait prints is not refused. A command that cannot be started (the `exec` raises) never ran, so `undo_launch` takes the stamp off and gives the claim back, and the same hand-out launches once the command can start. The refusal of a hand-out whose session began names the way out: delete the hand-out, run `next <phase> --signal` and answer `retry`. `la5` holds that text, `la6` the unstamp after a failed start, `la7` the sweep of launch claims and `la8` the relaunch of a stamp no session began behind and its twin, which stays refused. Each refusal names its reason and the state it found. `explain_text` keeps every `run:` line whole whatever else it cuts - and, for
`--explain <id>` over a wave's kept text, every line naming that member, so a wave too wide for one
print still prints each member's own dispatch line when asked for by its id, and drops first every
line that names another subject of the wave and not that member, `run:` lines included (a session
started from another member's line is a second session for one already running), counting them on
its last line apart from what the bound cut - and gives the did-line
on its first line all the room those leave. `SESSION_BUDGET_RULE` is a note `--explain` prints above the `run:`
lines (`signal_of`'s `notes`), not a line of the dispatch print, which it carried past
`INSTRUCTION_BYTES`. A session's filing - its record, round and cost - rides on the did-line of the
next dispatch and of the triage, and the dispatch line under it leaves that did-line almost no
room, so on those prints alone (`fits_did`) `render` keeps the clauses that fit and ends with how
many it left out and the `--explain` that holds the did-line whole (`fitted_did`); a plain `next`
keeps the explanation as `--signal` does, so `--explain` answers for either print. The kept file
(`<phase>.explain`) records the step its text was written for, and a plain `next` printing a
different step rewrites it (`kept_text_is_earlier`), so `--explain` never prints an earlier step's
text as the current one; the line that says the bound cut the text ends with the path of the file
that holds the whole of it (`explain_text`'s `kept_at`). `ek1`-`ek4` in `tests/test_drive_phase.py`
hold both. A wave prints
its members' own dispatch lines while they fit the bound, and always for one member; past it, one line names each member by id and role
(`WAVE_HEAD`), and the members' lines are notes `--explain` prints. `sp1`-`sp5` in
`tests/test_drive_phase.py` hold these, and `lp7` holds the bound over a session drive's sign-off.
The reviewer's session is handed its input: its prompt is the
task-mode brief `dispatch` wrote (`reviewer_dispatch` reads that file back), whole, then
`REVIEWER_SESSION_RULE` - the way a writer's prompt is its brief - so it runs no command to
get one. That brief's diff is git's with each changed function whole
(`git diff --function-context`, `audit-lookup.py`'s `_diff_read`), and past `FUNCTION_CONTEXT_BYTES`
the hunks fall back to the plain diff with a sentence saying so; the names split
reads the plain diff either way. The diff is the SOURCE diff: a declared file a follower owner
claims (`_evidence_io.claimed_followers`, the reading integration already uses) or that
`.gitattributes` marks `generated`, `linguist-generated` or `-diff` is split out before the diff
is read (`_generated_split`), and so is any file whose own plain diff passes
`GENERATED_DIFF_BYTES`. Each goes under `## Generated files`, one line: its path, bytes before and
after, lines changed (`git diff --numstat`) and how it is regenerated - the owner's recipe, `no
recipe on record` when only an attribute marks it, or `its diff is N bytes, past the bound`. The
names split and the function-context read both see the source files alone, and the phase brief's
per-task diffs (`_task_commit_diff_lines`) are split the same way. `tests/test_audit_lookup.py`'s
`gf` block holds it. The drive writes that brief with `audit-lookup.py brief --role
reviewer --session`, and only that spelling drops the `## Your return` section: the brief an
orchestrator hands a reviewer Agent by path (`reference/execute-task.md`, no `--session`) keeps it
with its submit command, because that reader files its own return. The rule states the changed
functions are shown whole, and still owes one read - a caller, a dependant or a contract on the
changed path that the task text or the diff names - because a stream with no tool call is read as
a review of nothing, and the brief in the prompt does not change that. The same rule is the phase
reviewer session's, so it also says the session runs no submit block: the phase brief ends on one
and the drive files the return. The session files
nothing, and the drive files the JSON object its answer ends with itself - the newest result
holding one, not a later reply to a background notice -
(`reviewer_session_step`), once the saved stream shows the session opened something. A writer runs
on `executor.writerModel` when it is set, else on its task's own `model` resolved through
`_config_rules.MODEL_TABLE` (`task_writer`), and the dispatch line prints that basis beside the
model; a reviewer runs on the phase's `review.model` - a full id, or an alias through the same
table - else on the writer's model: the task's resolved model for a per-task reviewer,
`executor.writerModel` at phase scope, so with neither the phase reviewer has no model and that is
a refusal (`reviewer_session_setting`). A per-task reviewer reads `review.taskReviewModel` first
(`_task_reviewer_model_setting`, over `_config_rules.task_review_model_setting`): set, it names that
reviewer's model over the phase's `review.model` - a full id, an alias, or `writer` for the task's
own resolved writer model, whose basis is kept beside the key's - and a value naming no model, or
`writer` with no writer model resolved, is a refusal rather than a fall back. Unset, the phase's
`review.model` decides as above. Every phase `audit-task.py` adds starts with `review.model:
sonnet`, so without the key the per-task reviewer runs on sonnet whatever its task's writer ran on.
The phase reviewer and the validation session pass no config and never read the key. A per-task reviewer's `--budget-usd` is `review.budgetUsd` when
that is set (`_config_rules.review_budget_setting`), else the writer's own and the setting's `budgetBasis`,
which `--explain` prints as a note of the dispatch, says `review.budgetUsd absent`; the writer's argv keeps `executor.writerBudgetUsd` either way, and a
value that is no positive number (zero, a string, `null`) is refused by the validator and by the
reading rather than read as the writer's budget. The phase reviewer and the validation session
pass no config and keep the writer's budget.
Every session the drive starts runs at `executor.writerEffort` (`_config_rules.writer_effort`, `high` when unset), and the dispatch line's why names that basis beside the model's; a value outside `run-agent-session.EFFORTS` is a `validate-config` finding and a preflight stop. `start_task` asks `writer_preflight` first, which resolves
the writer and both reviewer settings (`preflight_problem`), so a config naming no
`executor.writerBudgetUsd`, a task model, a `review.model` or a `review.taskReviewModel` the table
lacks, or no model for the phase reviewer, stops before the task starts and spends no attempt -
only the per-task reviewer's setting is read with the config, so `writer` is not asked of the phase
reviewer, whose session has no task model; a wave asks it of every
unstarted member before any starts (`wave_preflight`). The executor and reviewer Agent dispatches are still in the file and no config
reaches them; the suite drives them through a seam in its own loader (`_agent_writer_setting`)
until they are deleted.

**Every verb's optional manifest parses wherever it is printed.** The sub-parsers are built with
`_output.IntermixedParser`, so `<verb> <id> --role <role> <manifest>` reads the same on python
3.8 as on 3.12 (see `optional_positional_violations()` under `_output.py`).

**No decision is kept as truth; every `next` computes it again.** The drive runs from the plan, git
and the records as they are and prints the decision it comes to (`park`) - never one it stored. What
it does record is history, on the phase in its shard (`phase.drive`, `$defs/drive`): every stop at a
decision writes `drive.stop` - `at`, `decision`, `subject`, `basis`, `options`, and under `parked`
the decision's identity alone, `_decide.IDENTITY` (decision, task, start), which is what an answer
is given to (`stop_record`; a stop for the same identity keeps its first `at`, so the same decision
computed again writes nothing, `kept_stop`). An `--answer` is carried to the open stop's identity
(`open_stop`) and applied only where the drive computes that same decision again: `park` asks
`answer_meets`, which asks `_decide.decide` at its `answer` point and raises `AnswerMet`, caught in
`drive_locked`, where the answer is refused or applied over the decision computed now
(`drive_answering`). An answer the drive does not meet - it computed another decision, or none - is
not applied, and one did-line says so (`answer_not_applied`); the drive goes on and exits as its
print does. An applied answer writes `drive.answer` - `word`, `reason`, `at` - and drops `parked`
(`unpark`); a `next` that did not come to the open stop's decision again drops it too
(`set_aside_unmet`), so the record holds no stop open past the facts that gave it. `--answer
sign-off` given in advance waits on no decision and writes none. Both writes go through
`write_drive_record`, which is `_evidence_io.write_plan_file` - the plan-file lock every recorder
takes - with the plan revalidated with the record in place, through `write_waiting_index_lock`: a
write refused for the busy index lock (`_evidence_io.index_lock_busy`, the one refusal that clears by
waiting) is tried again after `INDEX_BUSY_PAUSE_SECONDS`, up to `INDEX_BUSY_ATTEMPTS` writes in all,
and the did-line names the wait; any other refusal, an unwritable claim included, and a busy lock
past the bound, raises, and `drive` stops on it. A deleted `.claude/state` loses no answer, since the
identity is on the phase: the `dsr-block` stage of `tests/test_drive_phase.py` deletes it between a
stop and each answer, and `dsr6` is the plan-writer case `_deps.PLAN_WRITERS` cites for
`write_drive_record`. The record is written already scrubbed (`_manifest_io.scrubbed_plan`), which
costs the drive nothing: nothing it sends on is ever taken off the record.

**The record keeps the newest stop and answer; the journal keeps each one.** `write_drive_record`
compares the phase record it replaced with the one it wrote (`_drive_rows`) and appends through
`append_event`, whose actor is derived from the writing process. An open stop that differs from
the one held appends `drive.stop` (`decision`, `subject`, `options`, `basis`); a write that put an
answer there appends `drive.answer` (`word`, `reason`, and the `decision` and `subject` of the stop
it answers), and `parent`: the hash prefix of the `owner.prompt` row the prompt hook wrote when the
owner typed that word for that stop, or `null` beside a `basis` saying no owner prompt named it -
the answer came from the session. The row's `ts` is when; `normalise_details` clips each value, so a long basis or
reason is whole only on the phase, and only while it is the newest. A journal switched off writes
no row; an append that fails is warned of, and the record stands. `--answer sign-off` given in
advance writes no record, so it appends no `drive.answer` (`dsr10`-`dsr13` in
`tests/test_drive_phase.py`).

**The sessions a start ran are on the task, through the same write.** `write_drive_record` given a
`task_id` puts that task's `sessions` record (`SESSIONS_KEY`) instead: one entry per outcome a
session runner recorded - `role`, `sessionId` (null for an outcome with no result), `model`, `seq`,
`round`, `cost`, `record`, `stream`, `head`, `start`, and `startedAt`/`ms` when the record holds
them (`session_entry`) - written by `note_sessions` before the note, under the same lock and the same
scrub, and replaced whole when a new start records its first (`record_session`). The drive keeps
no copy: every reader of a session asks the task - the session a resume goes to
(`recorded_session`), the earlier rounds of a resumed one (`session_rounds`), the writer's claim
(`writer_claim`), the hand-back's warm session (`last_writer_session`, noted with the findings on
the start a phase review's hand-back re-opens - `REVIEW_FIX`, read by the start after it - by
session, dispatch and start, its stream read again through `fix_stream`, its tree by key; each
dispatch that carries the findings notes `REVIEW_FIX_SENT` first, so only the first resumes) and the
cap's note
(`session_runs`). A path on the record is never opened: the runner's record is recomputed from the
entry's sequence (`session_record`) and read again (`session_stream`). An outcome reaches the task
only when a step reads it (`note_sessions`), so the task alone cannot rebuild a session that is
still out, or one that ended after the last step. **Every dispatch therefore leaves a hand-out on
disk before its command is printed**: `open_dispatch` writes the dispatch it keeps - sequence,
round, command, HEAD, stamp, kind - to `<record stem>.dispatch.json` beside the record
(`handout_path`), since the runner writes the record itself only when its session ends. The state
file keeps no copy of a dispatch: every reading of them, for the writer and the reviewer alike, is
rebuilt from every hand-out and record of the current start under `.claude/state/sessions/drive/`
and from the task's entries (`dispatches_on_disk`, `writer_state`), and what a reading adds that
the disk cannot rebuild - the cap's note asked for, the settled dispatch, the held proof, the
locked test digest, each re-proof - is kept on the newest hand-out (`keep_writer`, under
`KEPT_FIELD`): an outcome no step has read is read by the next one,
so a finished session is settled, proved, gated or filed rather than dispatched again; a dispatch
whose record holds no outcome is waited on (`wait`, naming that record, its command printed again
from the hand-out); the counter goes on past the highest sequence found, so no dispatch is handed a
record that exists; the reviewer's dispatch is the stop note it was handed out under, naming the
writer round it reviews (`REVIEW_NOTE`, `reviewer_out`), and its redispatch cap is read off the
records (`restored_unread`). **What the disk cannot say** is whether a dispatch with no outcome yet
is running, was never started, or died before its runner wrote anything. The wait therefore reads
the launch evidence the runner leaves under `sessions/` (`session_launch`): the stream it names
`<task>.<role>.<stamp>.<pid>.jsonl` as it starts, for the dispatch's own task and role, stamped at
or after the hand-out. A stream whose pid runs (read through `_locks.pid_alive`, the reading the
gate runs use) and is the runner (`runner_evidence`) is `started (pid N, stream S)`: wait for it
to exit. A pid is reused once its runner ends, so a live one counts as the runner only when its
process started before the stream's stamp (`process_started`, within `START_SLACK_SECONDS`), or,
where no start time can be read, when the stream was written within `STREAM_QUIET_SECONDS` of
now. No such stream is `not started`: run the `run:` line. A stream whose pid has ended with no
record, a pid that cannot be probed, a live pid that may be a reused one, or a directory that
cannot be read is `cannot tell`, names what was read and gives both actions. The writer, per-task reviewer, phase reviewer and validation waits read it; a base wait
reads the pids its own mark holds (`base_launch`), a gate wait the pid its launch recorded when
`auto` ran the child (`gate_launch`), and a launch holding none says it is not observed. The step, its verb and its `run:` line are the
same in every case; the session wait carries the state as data (`launch` on the signal), and
`auto_answer` launches the `run:` line of one read `not started` - a hand-out one `next` wrote and
nobody launched, as after a human's answer - once, under the same repeat bound as every run; a
second launch of a session somebody did start is refused by the launch's claim and stamp
(`launch_refusal`). A record left by a drive that wrote no hand-outs is still found, and counted, with no command
to print; its round is the task's entry's, else 0 (`restored_round`) - the session's prompt beside
it is a log and decides nothing. Deleting
`.claude/state/sessions/drive/` as well loses whatever no step had read: the task holds only what
was read. A writer round whose record holds no result is the `no-writer-result` decision naming the
record and the stream it read (`no_writer_result`), never `no-executor-return` and never a fresh
dispatch. The `ss-block` stage deletes the drive's own directory under `.claude/state` between a red
gate and `--answer resume` and resumes the same session; the `ls-block` stage deletes it with a
reviewer out, with a reviewer or a
writer finished and unread, and over a reviewer whose redispatch is spent. The phase-scope
validation session is not a task's: its dispatches, and the verdicts it read, are kept on its
hand-outs under a node of the HEAD it judged (`validation_node`, `held_verdicts`), never on a task.
**A wave loses nothing to a lost drive directory either.** Which tree a member works in is read off
git's worktree list and the marker in each tree (`_worktrees.marked_trees`, `member_tree`), and its
base off that marker (`member_base`) - the phase's `drive` record holds which members the open wave
holds (`WAVE_FIELD`, below); a
tree a redo kept is one whose marker names its kept key (`asides_of`), listed by status from the
same read; when two trees carry one key and neither stands where the drive cuts it (`cut_path`),
`marked_trees` stops naming both rather than let git's listing order choose (`ta22c`). The phase lock is the drive's to give back when its lock file carries the note the
drive's own acquire writes (`DRIVE_LOCK_NOTE`), which a re-entry leaves as it was, so a lock the
operator took by hand outlives a drive that only re-entered it (`lk1`); it is this run's when
`_locks.held_by_us` says so, or when neither the claim nor the run names a session or pid - a
terminal or CI drive, which then gives back the lock it took (`lk3`) - and never after this
call's acquire was refused (`lk5`; `lock_held`). What CI left out and what the cadence counts
from is the mark `refs/audit/ci/<phase>` names, a blob holding the commit the last dispatch
pushed, that dispatch's moment and the tasks done then (`ci_marked`). The first close under a
cadence writes it with no commit, the phase's start and the tasks done before that close, so a
close made before the cadence was set is not counted (`cr1`); each dispatch writes it again
(`ci_mark`), and the phase's finish takes it away (`ci_unmark`). A run is out while the phase's
`ci` records no conclusion for the mark's commit (`ci_left_out`); the closes since are the done
tasks the mark does not list, the hours since run from its moment (`ci_since`, `cr3`). The
`lsw-block` stage deletes the drive's directory mid-wave, with one member's gate read back and
another's still running, and its twin keeps it: both give the same outcome, and neither file
holds a tree, a launch, a lock or a CI run.

**A resume is decided from the plan and git.** The next task is the one the shard's status names;
that an executor was handed it, and under which scope, is the **stop note** `dispatch` writes on the
task through the `note` verb before it prints the brief
(`drive stop: handed out the <role> (<agent|session>) for the start of <startedAt> over scope
<digest>`; a note of an earlier start is history, and a refused note stops the dispatch, since a
resume could not tell it was made). The kind is what a `no-executor-return` is worded and answered
by: an Agent's offers `resume` as a message to that agent; a session's has no agent id, so it
offers `resume` only when a session of the start recorded a result (`no_return_facts`; the answer
goes to `resume_writer` as a round) and else `retry|block`, saying so (`session_no_return_rule`,
`rfs7`, `rfs10`). `handed_out` reads it, `dispatch_out` answers the writer's `dispatched` fact from it,
`stale_brief` compares its digest with the scope the task holds, and `lock_held_for` asks it for
the executor - so no `dispatched-executor` mark is kept anywhere. The reviewer's dispatch is its
stop note too (`REVIEW_NOTE`). **A killed writer's edits are untrusted, and kept.** A step that waits on
a session which wrote no record, or asks `no-writer-result` or `no-executor-return`, first says
(`untrusted_said`) which paths the tree changed since the hand-out - a wait once for each start and
calling session, worded as a writer session still running or not started whose changes are not yet
filed (`rfs11`), a second stop note being the memory (`untrusted_key`, `rfs8`); a tree
git cannot list is said so (`rfs9`) - against the verdict commits git holds for the task (`_commit_trail.task_verdicts`: the newest one, or that none carries a verdict),
and leaves them where they are: the drive neither restores nor commits them (`commit-task-work.py
--state` stages the plan's records and never a task's `files`), and settling them is the human's
confirmation, a rule `commands/resume.md` states and nothing else enforces. What the disk cannot say is whether the session still runs; with
the hand-outs under `.claude/state/sessions/` also gone, the executor is asked about
(`no-executor-return`) where it was dispatched again before the stop note. `audit-status.py`
prints the phase's `drive.stop` while it is open - the one reading of open is `_decide.open_stop`,
which the drive and status share (`dc18`, `sn5`) - and each in-progress task's stop note for its
current start under the RESUMABLE line (`_stop_note_lines`; `_stop_note_of` holds the note's shape,
which `sn4` pins to the driver's). The `rs-block` stage drives it: the state directory deleted after a hand-out and
under a killed writer, against the same step with the state intact.
`--explain` shows the
text the last signal kept, else the open stop as history (`explain`). The `rcm-block` stage holds
the invariant end to end: a scope-gap removed by `--gate-drop` is not asked again, and an answer to
it is not applied once it no longer comes out.

**A newer writer round outdates every verdict the start holds over an older one, and the drive
keeps none of them itself.** The green and the red are the task's newest recorded run (`lastRun`),
read through `held_run`: it holds only while it is of the current start (its attempt, and a moment
no earlier than the start's), no `rerun` or `spent` note on the start names it (`RERUN_MARK`,
`SPENT_MARK`, written through `note_task` by `ask_rerun` and `spend_run`), and no writer record
filed after it outdates it (`_filed_returns.run_current`: a record carries `outdatesRun`, the
newest run it was filed past, unless the drive filed it over that run's green - `FILED_OVER_FIELD`).
So a newer writer round makes the gate measured again with nothing spent by hand. The base mark a
red's base run is measured and waited on under is the one verdict kept outside the plan - on the
start's base launch file beside its gate launch file (`base_file`, `put_base`, `base_held`), since
it is a running process's bookkeeping, neither a human's answer nor a notice - and it carries the
claim identity it was taken beside: `advance` asks `spend_older_round` once, after the writer's
turn, and a base mark `_filed_returns.verdict_current` says is of an older round is dropped
(`drop_base`, as `measure-base` drops it), so no base run owed for the older red is waited on. The
reviewer's dispatch is read current only when the round its stop note names is the round the task
holds now (`reviewer_out`), so a dispatch of an older round is not one and the reviewer is
dispatched for the round the task holds, once. The review itself is set aside by its one reader, `_filed_returns.reviewer_return`,
which hands back no review `verdict_current` says is of an older round - so neither the commit nor
`done` binds one, and a `not-asked` answered to a reviewer that files nothing for the new round
closes. A review the start already asked is owed again whatever that round's `signals` say, and the
close reads whether a review of the current round is in the shard (`reviewed`, `_close_turn`) rather
than whether one was due. Every round is taken off the plan as it stands (`round_now`), so a
filing or re-binding earlier in the same step is the round it records, and a base run joined from
an earlier start is this start's round (`join_base`). The `vc` cases in `tests/test_drive_phase.py`
hold each reading; `lm1`/`lm2` drive one task through a red gate and its rerun, a high-risk
confirm, an accepted scope change and a reviewer dispatch with the drive's directory deleted before
every `next`, and print the same drive lines as with it intact.

**A decision raised once by an act is computed from what that act recorded**, never from the
decision: a red gate from the run it stands on (`stored_red`, the newest red run `held_run`
reads, asked through `verdict_basis` as the green is, and spent also when a declared file's bytes differ from the
ones its run read (`red_outdated`), so the next call measures the gate again with no answer asked,
while a red over the same tree and record is read back by the gate step on every `next`. That
holds past a filed reviewer too, because `_gate_turn` reads the green mark alone: with no green
held for the start - spent, moved, or a red standing in its place - the turn is the gate step,
before the reviewer and past one alike, and the step reads a standing red back and measures a
spent one, once, the green it records then holding; a turn that went on from there would reach the
commit over the old red row, which the verb refuses), a refused commit from the verb's refusal (a
`COMMIT_REFUSAL` note on the start naming the run it was refused over and a digest of the verb's
words - never the words, see below - `refused_commit`, standing
only while that run is the task's newest - so a gate measured later on the same start spends it -
and a `rerun` answered to one refused over the gate verdict notes the green spent and a rerun owed,
so the gate is measured with `--no-reuse`, since asking the same commit of the same red row again
changes nothing), a refused integration from the verb's refusal and the facts it read - both trees'
HEAD and content, the member's base and its declared files, the drive's own record paths left out
(an `INTEGRATION_REFUSAL` note holding the refusal's kind, its tasks, how many paths and their
digest, never the paths - `refusal_kept`, `refused_integration`, `integration_facts`), so the
integration runs again, and its refusal is journaled again, only once one of those has moved - a per-task reviewer
answer from the close that asked it (a `REVIEW_ASKED` note, `review_answer_owed`), and sign-off's later decisions from the triage's
`sign-off` bound to the head it was given at (`SIGNOFF_ANSWERED`). A base measurement taken for a
red decides that red the same way each time it is decided (`decided_mark`). A wave member's
decision is computed again on every walk and held only for the rest of it (`MEMBER_STEP`,
`walk_wave`); the member an answer names is stepped first, so the answer is met or found not to be
before any sibling is sent anything, and a `rerun` reaches a sibling red on a step it failed on too
by measuring that sibling's gate again, with `--no-reuse`, in the same call, before its red is
decided on (`rerun_along`, asked by `gate_step`). `park` never returns None: every caller of a
decision reads None as "nothing is asked" - `gate_step` as a green gate, `integrate_member` as an
integration that may close - so a decision that should not stand is never computed and then
dropped; what would make it stale is measured first.
Two branches that each wrote a record merge to the later by `at` (`_manifest_merge`).

**`auto` is that loop with no model in it** (`run_auto`). It reads the step result `next --signal`
builds - never its printed line - and classifies it through `SIGNAL_VERBS` (`auto_answer`):
`done` and a stop end it, `judge`/`ask`/`review` and an Agent dispatch end it as needs-model with
the step left for `next`, and a `dispatch` whose instruction is only `run:` commands is run as a
child of its own process group from an argv (`auto_argv`), never a shell, with every gate one of
those children rather than an inline call (`gate_in_background` reads `ctx["auto"]`). A wave is
read by its members rather than by the one `dispatch-wave` step it is printed as (`wave_said` keeps
each member's step and its launch evidence, `auto_member_runs` and `member_unlaunched` judge
them): anything but a dispatch with a `run:` command or a wait on a hand-out nobody launched ends
needs-model and starts nothing. A step whose transition owes a board echo ends needs-model
before anything further runs, carrying the echo (`auto_needs_model`); a warning a step said
(`warn`, `did_or_warn`: a cancelled gate, a refused note, cannot-tell) reaches the final text under
its first line, inside `EXPLAIN_BYTES` (`auto_final_text`). Because the hook prints nothing on
needs-model, what that answer owes is also kept in `.auto-owed.json` beside the explain file
(`auto_leave_owed`) for the next `next`, which prints it and removes it (`settle_auto_owed`). A
wait on a child it ran to exit is a named stop, a wait on a command it never started is the
model's unless its launch evidence reads `not started` (`member_unlaunched`), which it launches
itself, once. Every wait on a `run:` line carries that evidence as the signal's `launch` field -
`signal_of` refuses to build one without it, so a new wait cannot silently fall back to the
model - read by its own reader: a session's (`session_launch`), a base's (`base_launch`), a gate's
off the start `run-test-gate.py` writes beside its receipt (`gate_started`, `STARTED_SUFFIX`), and
a proof's or a tracing's off the pid its run noted. Whoever starts a gate's `run:` line first
writes a mark beside its receipt under a `_locks` lock (`claim_run_launch`, `LAUNCHED_SUFFIX`,
in `auto_child`), so two drivers reading one not-started wait start it once; a claim with no start
beside it reads `cannot-tell` - its start awaited for `LAUNCH_START_SECONDS`, then launched and
never started, naming the launch's log (`launch_claimed`) - and is never launched again. The launch is compared with the runs so far - the
two compared with `--share-cores` left out of both (`auto_command_key`), because a
wait prints a gate launched beside a proof again without it - and a command it has already run `AUTO_REPEAT_BOUND` times with no progress is a named
stop. A `done` carrying `moved` - the tree `make-tree` made or `go-there` named - is no end: the
loop points its own `--project-dir` and `--manifest` at the tree (`auto_move`), goes on there,
opens its output with `AUTO_MOVED`, and leaves that line for the checkout it came from
(`auto_owe_move`); a tree named twice ends as `auto-no-progress`. A child's non-zero exit goes to stderr and back through `next`, and a child with no exit
code is said to be not reaped. SIGTERM, SIGINT and SIGHUP are only flagged (`auto_arm`), the
child's group torn down and the task left in progress for `next` to resume. The exit answers are
`auto --help`'s; stdout is what `--explain` prints on `done` and a stop, and the step's signal
line, with what it owes, on needs-model.

**Every step is an existing verb, run as a subprocess.** An entry point may not import another,
so each verb is resolved by basename through `_loader.script_path` and run: `audit-lock.py
acquire` on every `next` (and `release` at `done`, only when this driver took the lock rather
than being handed it), `audit-task.py start`, `audit-lookup.py brief --role`, `run-test-gate.py
--task --record`, `stamp-verification.py compare --json`, `audit-task.py finding --findings-file -`
for a reviewer's findings, `commit-task-work.py`, and `audit-task.py done --from-return`. A verb
that exits non-zero stops the drive: the driver names the verb and prints its own words whole —
the refusal and the remedy it gives — and exits 1 (`relay_refusal`). The one exception is the task
commit `commit-task-work.py` refuses, which is the `commit-refused` decision above: an instruction
that exits 0, offering rerun, override (only over a refused verdict), retry (only over a review of
another record) and block. Nothing here
re-decides what a verb decides.

**A task the plan calls stale is settled before it starts.** `start_task` calls
`settle_stale_gate` first: when `_phases.stale_spelled_gates` names the task - a phase's wide gate
it stored before the project recorded how to run a subset - `audit-task.py settle`, the one writer
of a derived value, rewrites it under the verb's own lock and revalidation, and the did-line names
the gate before and after. The call passes `--task` with the task's id, so the verb writes that
task's phase shard alone rather than every phase's stale gate in the drive's tree, and when the verb
exits 0 with the task's stored gate unchanged the did-line says `<id>'s gate did not move` instead
of reporting a settle from a gate to itself. It is asked before the start because a started task
keeps the gate its attempt is graded against, so a task with an attempt is never named. A refused settle is the one
verb exit here that does not stop the drive: it is a warning carrying the verb's words, and the
task starts on the wide gate it holds, which measures more than it needs and never less. The `ssg`
cases in `tests/test_drive_phase.py` drive it.

**The recorded gate stays before the reviewer under `next`; under `auto` the two run together.**
Under `next` the gate is recorded and the executor's stamp graded in the `next` that writes the
reviewer's brief, so the reviewer reads the driver's run instead of making its own. Under `auto`
a reviewer due for the round is launched beside the gate instead (below, *the task reviewer beside
the task gate*); its prompt then says the gate is measuring this tree and names no earlier run. A stale stamp prints the fields that moved (`moved_fields`, off the
comparison's own `fields`), so nothing is left for the model to look up; a comparison git could
not answer says so and never reads as unchanged.

**Every gate the drive runs inside `next` is chosen one way.** A gate run inside `next` lives
exactly as long as the main loop's Bash call, which the CLI moves to the background past its
foreground bound and later kills, so the measurement was lost and taken again. So each site - the
task gate on the writer path and the Agent path (`chosen_task_gate`), the re-gate after a
follower's recipe, the re-gate on the phase tree, and sign-off's phase gate (`chosen_phase_gate`)
- asks `gate_in_background`: a gate whose recorded mean (`_evidence_io.gate_mean_ms`, the sum of
its steps' means, since `run-test-gate.py` runs them one after another; unmeasured while any step
is) is past `_evidence_io.FOREGROUND_BOUND_MS`, or that no run has measured, is a step of its own;
one measured under it runs inline and costs the main loop no turn, and so does a gate of no steps,
which runs nothing. The steps weighed are the ones the run will take (`task_gate_steps`, and
`runnable_entries` for the phase's): the entries `_manifest_io.gate_entries` names, less the
review-only ones the runner never runs, and - for a task - less the ones the runner leaves to the
phase gate under `executor.phaseGateOnly` (`_config_rules.phase_gate_only_split`, read off
`ctx["config"]`; `gc11` and `gc12` compare the two). A task's own gate whose declared entries do
not already carry its phase's
wide gate (`_affected_tests.already_wide`) is joined - unless its task's gate runs a `tests.add`
suite of its own (`_affected_tests.defers_arms`) in a phase declaring a gate entry, under a plan
recording the subset spelling (`_affected_tests.defers_everything`), and declares no `.py` that
is not a suite (`declares_near_source`, `gc13`) - by the affected suites the runner gathers
itself, which nothing knows before it runs, so it is weighed as unmeasured. Such a deferring task
leaves every selected suite and any widening to the phase gate, whose run runs them, except the
suites one import from the change (`_affected_tests.keep_near`); those still run early in its own
gate and stay owed to the phase gate's run, and they can exist only for a changed `.py` that is not a suite, so a deferring task declaring one
keeps the joins reason (`gc13b`) while nothing is gathered to name them. The step prints
`dispatch-gate`, whose `run:` line is the command `gate_args` (or `phase_gate_args`) spells for the
inline run too, under `WRITER_RULE`, with the reason on the line below it, and a fresh launch
token (`launch_token()`) on it as `--launch` (`with_launch()`), and marks the launch with that
token in a hand-out of its own written before the command is printed - `<task>.<start>.gate.json`,
or `<phase>.phase.gate.json`, under `.claude/state/sessions/drive/` (`launch_path`, `write_launch`),
so the drive waits on the gate it launched under the same token (`lsw1`). The run it started is the subject's run carrying the token, found through
`_evidence_io.run_by_launch` over `read_rows` - the records the plan holds as well as the
ledger's rows, both carrying the token - never "a run the drive had not seen before", which a
sibling's run of the same subject also is. When no run carries it because another run's record
replaced the launched one and no ledger row of it is left, the record that replaced it lists it
(`replacedLaunches`, read by `_evidence_io.replaced_by`) and the drive says which run replaced
it and launches the gate again (`replaced_gate`) rather than waiting - counted: the mark's
`cancelledBefore` is carried across, raised by one when the replaced run was cancelled, and
`replacedBefore` counts the replacements in a row, asked at `CANCELLED_BOUND` under the same
decision a cancelled run reaches; a launch cut from that bounded list (`_evidence_io.launch_cut`:
the list full, and every run it names ended after the launch) is said as cut and relaunched the
same way; a relaunch prints the command again under a new token, and a mark holding no
token, from a drive that handed out none, is never read back - a task's gate is launched again
and a phase gate's launch is forgotten and its gate chosen again. A `next`
before the launched run exists is `wait-gate`,
printing the same `run:` line and the moment the dispatch was handed out - which is all the drive
saw, since it never sees the gate process start; a new `cancelled` row - a gate stopped mid-run - launches it again
under a new token, with no attempt spent, until `CANCELLED_BOUND` cancelled runs of that gate in a row: then
`cancelled_gate`, the one decision the task's gate and the phase's share, asks instead (`gate-cancelled`, offering
`rerun` and `block`; `phase-gate-cancelled`, offering `rerun` and `decline`), and the ask stays open until it is
answered. The count is the launch file's (`cancelledBefore`), carried onto the one that replaces it; any verdict
spends the mark and the count with it, and `rerun` drops the mark, so the gate is launched once more from zero;
a `failed` row is the verdict acted on as the row holds it, with no gate asked again
(`recorded_red`: its failed steps on a `GATE RED` line, each unmuted step's failing lines under it - read
off the run a whole-verdict repeat repeated, which holds the steps - and its run on the `evidence: recorded`
line, so it reaches the base measurement and the decision - or the phase gate's stop - as an
inline red does, and no second ask can come back green over a red nobody was shown); a `passed`
row is asked again through the same call, which on unchanged content repeats every step grading
the tree and measures again only an entry naming a path the runner's identity leaves out (the
plan); an `empty-gate` row - the runner's own green - is asked again the same way; and a row of
any other word is decided from as recorded (`read_back`, one reading for the task gate and the
phase gate). What the second ask did is a did-line clause (`repeat_said`, off the row it
recorded): nothing for a whole repeat (`GATE VERDICT REUSED`); else the steps it repeated and the
ones it measured again with their seconds, and `did not repeat on this tree` only when a measured
step is one the runner did not say names a left-out path (`GATE_LEFT_OUT`, its line mirrored),
with the reason taken from the identities the runner recorded on the two rows. A joined step is
matched by its declared entry, read off its name by `_evidence_io.step_parts`, since the runner's
line names that entry alone (`grades_left_out`, `rd11`). The second ask is made for the long
form (`READ_BACK_FORM`): a green run that had the machine to itself prints one line, which keeps
none of the lines the clause is said from. On the one-line
signal that clause rides in a shorter form of its own (`say_clause` keeps it under
`SIGNAL_FORMS_KEY`, which `signal_line` reads): each step's name - its gate entry's command text,
which nothing bounds - cut to `SIGNAL_STEP_BYTES` around `...` and with the did field's `; `
taken out of it (`signal_step_name`), so a long command does not drop the clause to a count and
one holding the separator is not read as two clauses; the plain did-line and `--explain` name
every step whole (`rd8`, `rd9`). A read-back that
measured steps is a gate stage of its own with its own length; a whole repeat adds none, since its
row names the run already staged. A red read back names its verdict line, never the
repeat's banner (`gate_red_lines`, read by the gate-red decision, the re-gate on the phase
tree and the phase gate's stop). A phase gate launched by a sign-off answer resumes that sign-off
at the same head and is forgotten at another. A wave print carries the rules of each member with a `run:` line once.
The base measurement a red asks for is chosen the same way, over the red steps of the recorded
run: past the bound, unmeasured, or under `auto` it is `dispatch-base`, whose `run:` line is this
script's own `base-run` verb, and `wait-base` holds until that run has left its reading. Its
reading is `run-test-gate.py`'s own `base_red` over the base run, which no recorded row carries,
so the run keeps it in a record of its own, one per launch in the drive's directory
(`base_progress_path`), which `next` folds into the start's mark each time it reads the mark
(`base_mark`). A `base-run` claims its launch before it reads whether the launch ran, and reads
the mark again once it holds the claim (`claim_launch`, `measure_launch`) - so of two started for
one launch, both of which would find the record not yet saying it ran, the second refuses with a
usage error naming the first's pid and measures nothing. The claim is a `_locks` lock named
`base-<phase>.<task>.<launch>`, held for that one call and given back when it ends, so it is
judged by the lock library's liveness rule and nothing of the drive's own: a holder that is gone,
or an empty claim, is taken over by the next `base-run` (`acquire`'s `reclaim`), one that cannot
be read counts as live until the library's age bound, and a holder whose probe was refused counts
as live. A run killed after it recorded that it ran has its claim given back when `next` folds its
record (`drop_progress`); one killed before it recorded that it ran leaves a claim that only its
own launch's next `base-run` takes over, so when that launch is replaced - dropped by
`measure-base`, or launched again over the mark, whatever start of the task the mark was taken
under (`base_any_start`) - its claim is given back (`release_replaced`), through
`_locks.release`, which refuses a claim whose recorded process still runs. A run still measuring
when its launch is replaced keeps its claim; killed after that, nothing names its launch, so the
drive's start-of-run sweep gives back every `base-` claim of the phase whose launch no mark names - and each
`base-launch-<phase>.` claim `launch` took on a hand-out (`launch_claim_name`), which the exec'd session's holder
kept and nothing else gives back, and `la7` holds - once `_locks.holder_gone` reads its holder gone (`release_orphaned_launches`), and leaves a claim the
current mark names to that launch's own `base-run`. `lc8` holds
that no `base-` claim is left after a run that measured, one refused under its claim, and one
whose measurement raised; `lc9` and `lc10` hold the replaced launch's release and its live twin,
`lc11` the earlier start's, `lc12` the sweep after a kill, and `lc13` and `lc14` the claims it
leaves - the current launch's, and one whose holder is not read as gone. The drive makes no exclusive file of its own, and `lc5` in the suite
reads its source to hold that. Once the run has ended, the red's verdict is read back from the row it was launched
for, through the same `read_back` the gate's background row goes through: that red as its row
records it, with no gate asked again, so no rerun's `--no-reuse` can reach it; the dispatch and the wait are printed by the same builders as the gate's
(`background_dispatch`, `background_wait`). The `bg`, `gc`, `gs`, `ge`, `ga` and `rd` cases in
`tests/test_drive_phase.py` drive each arm against the real `run-test-gate.py` - the `rd` cases
with a gate holding a sweep beside an entry that names the plan, task and phase gate alike, read
back unchanged, after an edit, and red - `bq1`-`bq5` the
base's, the `bi` cases the base run and `next` interleaved in a chosen order (`bi13` the
claim), and the `lc` cases the claim's holder killed, live, unreadable or empty.

**What a task gate deferred is caught by the phase gate, and only there.** A task gate is
narrowed to the suites its change reaches and records the rest on its record as deferred to the
phase gate (`_evidence_io.DEFERRED_KEY`). Nothing runs them between tasks: the phase gate's run at
sign-off runs every suite its tasks deferred (`run-test-gate.deferred_signoff_steps`), and a red
there is decided as any red phase gate is. An earlier signal used to run the deferred suites all at
once at the phase head before each start and file a high finding and a fix task for every suite
red in that combined run; a suite red only in company was charged as if the code had broken it,
and one answer filed a fix task per suite. That run and its decisions (`deferred-red`,
`deferred-inconclusive`) are gone, not kept beside the phase gate: a suite a task turned red may
meet the next task's gate first, which reads it as `gate-red-base`, and the phase gate is the
backstop that runs them all.

**Deciding on facts: named planners, and no single `decide()`.** The drive's planners sit
under `# --- deciding a step on facts ---`: `_advance_plan`
(the points of one task's `advance` - writer, scope, reviewer, gate, risk, close),
`_triage_plan` (a sign-off sent in advance, then the triage's tail), `_pending_turn` (a waiting
decision that may no longer apply, then where the answer routes) and `_close_plan` (findings,
a moved test digest, the commit route, the commit to close on, a reviewer answer). Every other
branch on plain values is decided inline where it acts. Among them are `advance`'s file-return arm
(the writer's answer read first - `writer_answer`, so a reply with no readable JSON or an
unanswered clause is resumed or asked before the task gate is launched - then the stored-green
check and the gate, then the filing; under `auto` the red-first proof may run beside that gate
rather than ahead of it, `proof_step`), the wave member's `integrate_member`, `kept_tree_stop` and the redo
patch at the top of `advance`, the writer's wait and settle, the triage's head checks ahead of
the advance point (`review_due`, `filed_at_head`, `owed_tasks`), `drive_locked`'s refresh of a
pending triage and its session note, `drive_task`'s status arms, `gate_step`'s exit-code arms,
`answer_refusal`'s checks and sign-off's own steps (`run_signoff`); these are examples, not the
whole set, and a branch added later is decided where it acts as well. Each planner is
called as `planner(point, facts)` and answers `(arm, detail)`; the caller performs the arm. There
is no one `decide()` because the drive's facts are read lazily and some reads act -
`stored_green` spends a moved mark, `standing_use` writes a journal row, `review_rounds` writes
the state, `own_commit` runs git log - so a gather-everything step would spend and write where the
drive did not. A fact is therefore a value or a zero-argument callable that `_fact` calls only
when the planner reaches it, and a step that acts between two branches asks its planner once per
point, in the order it always asked. The planners are pure over values, so `up-block`,
`ut-block`, `uq-block` and `uc-block` in `tests/test_drive_phase.py` test each arm with a fake
facts dict and no repository, a fact the arm must not read being one that raises. The code
acting on their answers is tested the same way, over a plan written out and verbs answered by a
fake that records what it was asked: `ux-block` for one task's steps and `us-block` for
sign-off's, while `uw-block` and `uv-block` run a verb for real, over a fixture with no drive,
where the verb's own answer is the subject. The order the arms are reached in, and what git holds
after them, are the kept drives' to prove: `e2e-steps` for one task's steps and `e2e-signoff` for
sign-off, whose header lists the arms no kept drive walks.

**A task id drives that one task.** `next <taskId>` (`drive_task`) starts it when it is
pending, advances it through the same steps, and prints `done <taskId>` once it is terminal
(`finish_task`, which says `already` when this call closed nothing), leaving its siblings and the
phase's sign-off alone - the run `/audit:run` and `/audit:next` make. A `blocked` task stops it
with its recorded reason and the rule for it; a decision pending about another task in the
phase's drive stops it too, naming the phase drive that answers it. The `dt` cases run
`drive_task` and the `drive-task` route of `drive_locked` over fake verbs, the blocked stop
among them, and the refusals through `main`.

**One task at a time, in id order.** `next_task` takes the task in progress, else the first
ready one - a ready task whose `tests.add` names a suite the newest run that tested HEAD itself
names as failing goes ahead of the rest (`_wave.base_red_first`), since every other task's gate
inherits that red until it lands. That run is `_evidence_io.base_run`'s: its tested tree was
clean (`tested_tree_clean`), so a task gate red on its own uncommitted work is not one, and it is
no ready task's own run (`red_at_base`); with none recorded nothing is reordered. It is a run of
the ready tasks' own gates, and only those steps' suites are read (`gate_step_names`) - the filter
`run-test-gate.base_red` puts on the same question. `bb3` and `bb5` drive it. The reading is
taken once per reading of the plan (`ready_red_at_base`, held against the manifest object
`load_phase` returned): under a wave width above 1 the wave's pick asks it first and, picking
fewer than two, hands the serial step the same question over the same plan, and each answer is a
pass over the ledger and every plan record spent before the writer is spawned. `ob1` counts the
reads of the `next` that starts a task. A base run is
needed only when a red could predate the task (`base_need`, the table above `OWN_RED_WHY`): none is
started for a red whose every failing suite is a file the task's `tests.add` created - a regular
file in the tree the gate ran in (a symlink measures), whose repository path no file of the base
commit's tree has under the filesystem's own comparison of names (`folds_case`), and which git's
rename and copy detection, asked over a scratch copy of the index, lists as added rather than
moved or copied from a base file (`own_red`, `absent_at`, `created_since`), no suite list cut -
nor for one whose every red step a recorded or kept run of that
commit measured (`_evidence_io.base_unmeasured`) - a reading taken before that run is read again
through `run-test-gate.py --base-of --kept-only` (`kept_reading`) - and the decision names which
(`NOT_MEASURED_KEY`). `bn1`-`bn3` and `bo1`-`bo7` drive it. A base recorded for the red's
commit and step set that was measured for ANOTHER red (`measured_for`) does not decide a red
whose reading names suites the recorder rule moved (`_evidence_io.BASE_UNCARRIED_KEY`): it
carried the recorder's writes as they stood for that red, not the ones this red's tree held
(`run-test-gate.uncarried`), so `base_need` says so (`ELSEWHERE_BASE_WHY`)
and a base is measured for this red even though the start's mark holds a finished one
(`decided_elsewhere`); the measurement carries the writes of the tree the red ran in
(`--recorder-from`). `rcd1` is the shape that found it - a project check red on the base run the
drive kept in the plan, stopped as `gate-red-base` rather than charged to the task - and `rcd2`
its twin, a task red in another suite beside it. A `not-knowable` of any other cause is not
measured again on that ground (`rcd3`; `rcd4` the twin). Both sentences name the runs that
measured the red (`kept_base_runs`, `runs_named`): the whole-step run `_evidence_io.base_row_for`
finds for a step answered by name, and the per-suite run of each suite a declared step measured
suite by suite at its base named (`_evidence_io.suite_base_run`) - the runs `base_unmeasured`
counted, so a red answered by per-suite bases never names a run nobody recorded (the `ksn` cases).
A red task gate
whose reading has no comparable base run (`no-base`, `not-knowable`) otherwise has its base measured once
per start (`base_reading_for`, `measure_base`): `run-test-gate.py --base-of` over the red run, in a
detached tree at the red run's own recorded head - never at the current HEAD - built outside the
repository and removed after (`remove_base_tree`, through `_worktrees.tree_unsettled`). The identity
the measurement checks is the code the red ran on: `_verdict_binding.code_moved` compares the red's head with HEAD
with the recorder's own paths left out (`_evidence_io.recorded_paths` - the plan, its shards, the
journal and the filed returns' folder, never the rest of the evidence directory - the same
narrowing `run-test-gate.py` and `_tree_stamp` use), so a HEAD the drive's own record commit of the red moved
is measured, and a HEAD that moved anything else, or that git cannot compare, is not measurable
(`brc1`, `brc2`, `brc5`). Where it runs is `gate_in_background`'s answer over the red steps:
past the foreground bound, unmeasured, or under `auto` it is `dispatch-base`, run in the background
by `drive-phase.py base-run` with no bound, which writes only its launch's own record, and read
back off the start's mark that record is folded into (`base_mark`, `base_gate`, `wait-base`). A RED
WAITS FOR ITS BASE: while the start's mark is launched and not ended, `base_gate` prints the wait
and nothing else, so no decision about the red exists to answer, no writer round runs over an
unmeasured base and no gate can turn green over one; once the run ends, the red is read back and
decided over what it left, and a run that stopped without a reading is read as cut short on that
call (`cut_short`), its tree and claim removed, and asked as `gate-red-base-unknown`. THE
INVARIANT behind it: while the base of a start's red is unmeasured, the drive accepts no answer
that spends and charges the task nothing. What each answer spends is one table, `ANSWER_SPENDS`
(`retry` an attempt, `resume` a session round, which `MAX_RESUME_ROUNDS` counts; every other answer
none), keyed by `(decision, answer)` where one word could have a cost of its own there
(`answer_spends`); the start's own mark carries `BASE_OPEN_KEY` while a red decided over it is unknown and its
base can still be measured (`base_still_open`, `open_mark`: a base settled as unmeasurable, or a
start past `UNMEASURED_BOUND`, carries none, and a green gate takes it off); and `apply_answer`, the
one place an answer is applied, refuses before anything is written every answer that spends while
that mark leaves the base unmeasured (`base_open_of`, `base_refusal`, exit 2, naming the answers
open now), whatever decision is staged there. Every answer is met where the
drive computes its decision again, except a `block` given to a red gate's decision, which is met
at the top of `gate_step` (`block_given_here`), before anything there measures the gate again. An unknown red with no mark to say what its base
stands on fails closed. What is open is one predicate, `answers_open`, which the printed decision
(`BASE_HELD_LINE` naming what it holds back), the base's refusal and the refusal of a resume with no
recorded session all read; `auto` answers no decision, so it never meets it. The sites that decide
by their own condition take no answer, and the comment above `ANSWER_SPENDS` says why that is
safe: the task's own suites (`own_red`), a kept base not read back (`kept_reading`), and a join. A
later start of the same task at a commit that task's earlier launch is still measuring joins it
(`running_at`, `join_base`, `JOINED_KEY`) rather than starting a second run, its line saying whether
that run has started, and waits on it. A kept base that cannot be read back falls to the
measurement this start took, else to `gate-red-base-unknown` in the refusal's own words. `wb1`-`wb4`,
`bq1` and `bh1`-`bh5` drive it; `bx1` walks the invariant over every task decision, every answer
and each unmeasured base state, `bx2` holds every rule line's cost to the table through a reading
built from the table's own words that fails on a clause it cannot classify (`bz7` shows both),
`bz8` holds the pair-keyed cost and the two documents' sentence, `bx4` and `bx6`
hold the open-now predicate and its fail-closed reading, and `bw3`-`bw6` hold its sentences.

EVERY WAIT FOR A BASE RUN HAS AN EXIT. A recorded pid reads present while its state cannot be read
(`_locks.liveness`, unverified) and a pid is handed out again, so a run killed outright could hold
its red until an unrelated process ended. `base_liveness` ends that wait two ways, each said as the
reason on the mark (`cutBy`): a pid held by a process that started after the write naming it
(`pidsAt`; `process_started` reads /proc on Linux and `ps -o lstart=` on other POSIX systems;
Windows gives none, so a start decides nothing there), and a wait past the launch's bound
(`boundSeconds` with its `boundBasis`, from `run_bound`: the red steps times the gate runner's step
timeout, which `STEP_TIMEOUT_SECONDS` mirrors, plus the foreground bound, counted from `ranAt`). A
launch read as cut short is read as a killed one - tree swept, its claim released forced, the
base-unknown decision asked - and nothing is killed. The wait says how long it has waited and when
the bound falls (`wait_words`); the `run:` line run again after its run ran names what is open
(`ran_open`). A launched gate whose run can be held only in a record that cannot be read is waited
on with that record named, to the bound its own gate steps set, then asked as `gate-cancelled`
(`unread_launch`). `bz1`-`bz4` drive the base wait through the real liveness reading with the
clock and the process table stood in for, `bz10` holds those stand-ins to the real reading's
shapes, and `bz9` drives the unreadable record. A
base measured under the bound still runs inside `next` and decides before any round. The
start's base mark has one writer, `next`, and every write of it or of a run's record replaces the
file whole (`write_json_atomic`), so neither a `next` running beside the base run nor a write cut
half-way loses the reading; measured under the bound it runs inside `next`, held to `BASE_MEASURE_SECONDS`, and a
run stopped there is handed to the background rather than read. The start's mark is written before
the run, wherever it is, and names the tree and every process measuring in it, so a run killed
during it is not followed by a second measurement, and the next drive removes the tree it left
(`sweep_base_trees`) unless a process the mark names is still alive. That question is asked once
per run per sweep: the reading the fold of the run's own record took (`fold_reading`) is the one
the removal acts on, since a reading can flip between two asks and a fold that kept the record
over a removal from the state alone lays the gone tree back on the mark. `bt1`-`bt4` drive the
bound, the mark and the sweep, `bq1` and `bq4` the background run and its kill, `bq6` and
`bq7` a run read alive once and dead after, and `bz6` a red's follower recipe held while the drive
waits on its base. When the reading taken
again is `base-only` the decision is `gate-red-base`, which sends no writer session and offers
`block`, `rerun` and `override` - the owner's going on over the red, which needs `--reason`, is
never the drive's (`_autonomy.HUMAN_ANSWERS`), and is withheld while the red names no run
(`_decide.withheld`). It commits nothing: `gate_override_answer` notes `{runId, reason}` on the
start (`GATE_OVERRIDE`), `gate_override` reads it back for that run alone - never a journal row,
which a session can append under any action - and the gate step, the filing and the close read the
overridden red as the gate's answer, so the drive goes to the proof, the reviewer and a close whose
commit carries the reason. An answer the record marks for a human, and any answer but the one the
drive would take itself, is refused from inside a writer or reviewer session
(`session_answer_refusal` over `_journal_io.owner_only_refusal`), as `commit-task-work.py
--override-verdict` is. `bm1`-`bm4` drive the decision and `gov1`-`gov8` the override. A fix task is the exception: a task filed as
the fix of a finding (`fixed_findings` - its `fixes`, or a finding's `fixTask`) exists to turn a
base-red case green, so when a finding it fixes
names a failing case - a path of the finding's `file` that the base reading holds red or a red
step's failing case names, or a `FAIL` line its issue quotes (`fix_named_findings`) - the red is its work and the
decision is the one a task-introduced red gets, `gate-red-writer` while a resume round is left,
else `gate-red`, its words naming that finding. A base-red case no finding of the task names stays
`gate-red-base`, even when it shares a derived step with the finding's suite: the step's name lists
every suite it ran, so only its failing cases are read, never its name, the verdict or the basis
lines, and a path matches whole or as the finding path's tail at a `/` (`finding_names_path`), never
as a substring. `frb1`-`frb9` drive it. A base run carries the recorder's writes in place, so a check
reading the plan's records can be red at the base while the base commit's code is green. Before
it decides `gate-red-base`, the drive reads the red's own row (`records_red`). If every failing
line of every red step reports at least one path (`reported_paths`: a `path:LINE`, or the `FOUND
path` a scan prints - never a path the case description merely quotes), and every path it reports
lies in the plan's own records (`_evidence_io.recorded_paths`, tested by `_verdict_binding.recorded_path`, the predicate `code_moved` asks
too), the decision carries those paths under `records`. Its line and its did-line then say the
red is in the plan's own records, not the base commit's (`RECORDS_RED_STEP`, `records_said`). Its
signal and answers stay `gate-red-base`'s, because no writer session edits what the drive
recorded. A line reporting no path, a line reporting any path outside the records, a failing list cut
at its bound, or a red with no row keeps the base-commit wording. An absolute path in a line is
what a scan reported, so it is not counted, and neither is the suite the line is a case of.
`brr1` drives the records' red; `brr2` and `brr3` are the twins that stay on the base commit, a
line reporting a path outside the records beside a record path, and a line reporting none; `brr4` is
the line reporting a source file whose description quotes a record path, and `brr5` the converse,
a description quoting a path outside the records beside a reported record path, which stays the
records' red. A base nobody can know - the run left no reading, failed, or
was killed, or its reading names no base run (`base_behind`) - is
`gate-red-base-unknown`, which sends no writer session either and offers `rerun`, `measure-base`
(the start's mark dropped, so the base is measured again) and `block`, offers the owner's
`override` as `gate-red-base` does, and offers `resume` and
`retry` for a base that can never be measured, which its rule says are never recommended. Its
signal is `ask`, as `gate-red-base`'s is (`SIGNAL_VERBS`): two of its options spend a writer
round or an attempt on a red nothing blames on the task, so every pipeline command puts it to the
human before its `next:` - the commands' routing of `ask`; nothing in the drive checks who answered
(`bi12` holds the verb). A later red of the same start whose own row finds no base run stops
there too, unless the start's mark is one whose base could not be measured at all (`measurable`
False): that mark is no mark to any red but its own (`unmeasurable_elsewhere`), so the later red is
measured on its own, and the first such red goes to the writer as no-base. Only a base never
measured counts toward a bound: one whose code moved (`moved`, set when `code_moved` answered) or
whose measurement stopped without a reading (`stopped_unread`); a red whose steps cannot be re-run
at the base (`base_unrunnable`) is neither, so it goes to the writer every time until the start
reaches the bound below, bounded by the writer rounds. The start's mark counts them up to it
(`unmeasuredBefore`, `unmeasured_before`; the stopped ones `stoppedBefore`), `measure-base`
carries both counts across the mark it drops (`baseTried` on the start's base launch file,
`tried_before`), and a start that has
reached `UNMEASURED_BOUND` of them (`unmeasurable_bound`) is decided with a sentence saying the
base was never measured and by how many tries (`bound_said`), its spending answers open (`bz5`),
and stops a red whose own reading names no base
run (`base_behind`) as `gate-red-base-unknown` rather than
another gate or writer round, under `next` and under `auto` alike, so neither can loop on a HEAD
that keeps moving. That one predicate is asked of a mark just decided and in the due branch before
any measurement is launched, inline or in the background - where a red whose own reading does
name a base run is decided by it, with nothing measured; the count lives on the mark, so a new
start counts from zero (`bdr4`, `bi14`-`bi16`, `brc3`, `brc4`, `brc6`, and `dm85`, `dm86` in
`test_drive_without_model.py`). A mark's reading decides
only the red run it was measured for or a repeat of it, and a mark an earlier version wrote for
a cut base (no `ran`, no `background`, no base run named) reads as unknown. A red run whose code HEAD has since moved (`code_moved`) keeps reading
`no-base` and goes to the writer as before until the start reaches that bound, and so does a red whose steps `--base-of` answered it
cannot run again at all (`base_unrunnable`: every red step in `notRun`): no later measurement could
answer either, so neither is the unknown stop, which stays for a base run that was started and
then cut, killed, failed or left no row. `bq2` and `bq3` drive it, the `bdr` cases a derived
step's red. A recorded gate run while sibling executors edit the same tree measures their
unfinished work, so the driver never has two tasks between dispatch and gate at once.

**What the driver keeps is on the plan.** A phase-level fact no verb records is written on the
phase's `drive` record, beside the stop, through `write_drive_record`: the wave in flight
(`WAVE_FIELD` - its id, base, members, width and its basis, the members it holds a tree for, those
retired and the record paths its refresh named) with the count of waves the phase opened
(`WAVES_FIELD`), and what sign-off holds between two calls (`SIGNOFF_FIELD`, read by
`signoff_held`, written by `hold_signoff`): the head the phase review was dispatched at
(`REVIEW_HEAD_FIELD`), the head whose findings the plan records (`FINDINGS_AT_FIELD` - `finding`
appends, and a fix task closing rewrites its finding, so the plan's review alone cannot say a
return was recorded), the green phase gate run a later step may reuse, the lint probe's word, the
summary, and every answer a human gave there (`declined`, `continued`, `noFf`, `leave`, the accepts
bound to a head, the carries, the findings left open, the extra rounds, and the reviewer answers a
human accepted, `_fr.SETTLED_FIELD`, which the sign-off verb and close-phase read from the same
record). The sign-off verb spends it when it records the verdict, by hand or for the drive, keeping
only what the landing reads (`_fr.LANDING_FIELDS`, on a phase with a branch); the landing's stamp
spends the rest, and `finish` takes the record and any wave left off once the drive is through
(`spend_drive_record`), so a `leave` never answers a later landing (`nf3`, `hd26s`, `hs3s`, `lpa3`).
Everything else is derived where it is read: the review rounds from the filed phase returns
(`review_rounds`), a finding's validation verdict from its pass's hand-out, the sort's notes from
that verdict (`finding_note`), and the round cap's note from the notes the task already carries
(`cap_stop`). A triage's accept survives the drive's directory deleted after it (`lpa1`, `lpa2`). A wave
the plan does not hold - one an older driver kept in its state file alone - is resumed over the
members whose work waits in carry refs or in the trees git lists (`carried_members`,
`kept_members`; `lsw4`-`lsw6`). The `lpw-block` stage drives a two-member
wave to sign-off with the drive's directory deleted before every `next` and prints the same drive
lines as its twin that keeps it (`lpw1`, `lpw2`), and neither drive writes a state file (`lpw3`). **The drive keeps
no state file at all**, and one an earlier version left under `.claude/state/drive/` is never
read. The `lsd-block` stage drives a two-task
phase from its start to sign-off with the whole `.claude/state` deleted before every `next` - an
undeclared file edited before the start, its clock ahead of every start, told from the attempt's
own by the start's record the task's `startSnapshot` names - and prints the same lines as its twin that keeps it (`lsd1`,
`lsd2`); neither writes a per-phase state file or a per-task start record there (`lsd3`), and the
files an earlier version left, planted before every `next`, change no line (`lsd4`). What the drive
still writes under `.claude/state/drive/` (`_filed_returns.drive_dir`) is working files - a
signal's explanation, a redo's held patch, a base run's progress record. Which brief
the executor was handed for which start is the task's stop note (`STOP_NOTE`, `handed_out`), so an
agent that filed nothing becomes a decision, never a silent second dispatch. A decision is printed again on every `next` until `--answer` gives one of
its options; an option it does not offer, or one that records a reason given none, is exit 2.
`_decide.DECISIONS` lists them: a red recorded gate, an agent that filed no return, a review past its
send-back still holding a high finding (`review-high`), a high-risk commit, a commit with nothing in it, a reviewer answer only a human settles, a phase with no ready task,
and the decisions sign-off adds, below.

**A reviewer that filed nothing is a stop with no command in it.** The reviewer runs as a
headless session and the drive reads the session's last message itself, filing the return
object it ends on; `no-reviewer-return` is asked when the session ended with no result to read, and
`no-phase-review-return` is the same absence for the phase reviewer at the head it was
dispatched for. A last message holding no return the drive can read is neither. An object the drive's own filing refuses for its shape (`submitted_shape` - a
`matches` whose note quotes no clause of the task, say) is `reviewer-return-refused`, never a stop
every later `next` re-reads: the refusal is kept on the task's start as a mark naming the session
and the refusal's words (`REVIEWER_REFUSED`), so that session is never filed again; `re-review`
dispatches a fresh reviewer session whose prompt carries the refusal after its brief, `block`
blocks the task with the refusal as its reason, and a second refused return under the same start
asks again naming each session that was refused - one the drive resumed is refused under its own
id again, so it is named once (the `rrr` cases). Which of the three answers is open is read off the
decision's own record (`_decide.withheld`): `re-review` is withheld while the refused session stated
findings, since a fresh session would replace them unread, and `resume` - the same session asked once
more with the refusal's words attached (`REFUSED_JSON_PROMPT`) - is withheld when it stated none.
A last message holding no return object at all is not a refusal and not an absence: the drive notes it
once on the task's start (`REVIEWER_UNREAD`: the session, the parser's reason, the message clipped or
its digest) and resumes the same session once, for the JSON alone (`JSON_ONLY_PROMPT`), when it ended
normally - a session stopped at its cap is not resumed - since a fresh reviewer is handed nothing of
the first. Once that resume is spent, or does not apply, it is the `reviewer-return-unread` decision
(`reviewer_return_unread`) with the reason in its words: `resume` asks the same session once more,
`redispatch` hands the review to a fresh session, withheld while the session stated findings
(`states_findings`) for the same reason as `re-review`, and `block` blocks the task with the reason
given and the unreadable return's own. The mark is noted once per session and dispatch however often
the parked decision is computed again, and the `rum` cases hold it. A shape refusal of a return typed into
`submit` by hand stays a stop, as do a malformed or machine-path one. Neither stop prints a submit block or reads a brief to find one: the verb such a
block named is gone from the parser (`nag3`), so a block printed there would exit 2 when
followed (`ur1`, `ur2`, `rv9b`). A refusal of a return is worded as what the session ends its
last message on, never as a command to run again (`rq1`, `ur4`). And `nag5` holds the whole of it over what is printed
rather than over the `STEPS` table: a phase driven from its first dispatch to sign-off shows no
Agent form on any line.

**A scope change is closed only over a run of the scope.** A filing stamped under another file
list is the `scope-changed` decision, and before it is printed the drive measures the gate
under the list the task holds now (`scope_gate`, `--no-reuse`): the commit binds the run's
declared-scope digest, so a `close` over a green of the old list was refused at the commit.
`scope_run_current` asks the commit's own question of the held green (`_tree_stamp.field_state`):
`agrees` and `not-declared` (no files declared, or a gate with no entries) close; `moved` measures
again; a digest either side lacks is said - measured once more when the run recorded none over
another list, and a stop naming why when the run recorded none over the list as it stands, or the
digest cannot be taken now, since every further run would answer the same (`SCOPE_SETTLED`).
`--answer close` accepts nothing unless the run agrees - the step then measures and asks again
(`sd6`-`sd8`).

**A task the drive can run comes before any decision that stands on the phase's tasks.**
`runnable_tasks` - the phase's tasks `_status_facts.ready_tasks` names, or already in progress -
decides what the drive runs. A decision with no task is one of sign-off's, computed only once every
task is terminal, so while a task is runnable the drive runs it and computes no sign-off decision
at all; an `--answer` given to one meanwhile is not applied, as any answer to a decision that does
not come out again (`rf1`). A task that cannot run - blocked, or waiting on a ref - is not
dispatched, and what is computed is the stall on it (`rf2`).
A recorded wave's member that has not started is started only while it is ready
(`step_member`, `not_ready_why`): one that gained a blocker after the wave opened is dropped from
the wave with what it waits on, and the walk goes on with the rest (`rf8`, `rf9`). And `brief
--role writer` writes the prompt for a task in progress that no dispatch briefed - one started
by the verb - through the call the dispatch makes, then reads it back as it reads any other
(`run_brief`; `rf10`, `rf11`).

**Sign-off is the same loop.** When every task is terminal, `sign_off` takes over from `finish`.
The phase reviewer is dispatched (`dispatch_phase_review`, with the brief `audit-lookup.py brief
--role phase` wrote and the head that brief names kept in the state) when a review skill
resolves for the phase or a task is owed its answers there (`review_due`); the reviewer's return is
filed by the drive with its `--head`. It is no Agent but a reviewer
session at phase level (`phase_review_session_dispatch`): `run-agent-session.py --role reviewer
--task <phaseId>` as the `run:` line, one per slice of a brief cut at the reader budget, each
kept on a record of its own (`phase_review_node`, `phase_review_key`), starting with the review
skill the phase resolves when the runner can load it (`session_skills` with `phase_review`), its
prompt the phase brief and `REVIEWER_SESSION_RULE`. The `next` after it files the session's last
message - with the head, the slice and the shown set the brief recorded -
once the saved stream shows a tool call (`phase_review_session_step`), its `skillsInvoked` the
runner's reading of the stream where it has one (`phase_review_body`); a session that opened no
file is dispatched once more, a second one is a stop. A return the filing refuses is recorded
against its dispatch and handed to one more session's prompt (`phase_review_redispatch`), and a
second refusal is the `no-phase-review-return` decision (`refused_review_decision`) - a session
that has ended cannot file again. A phase reviewer's or
validation pass's last message holding no return the drive can read is resumed once, the same
session, for the JSON alone; once that is spent it is the `phase-return-unread` decision
(`collective_return_unread`), answered `resume` (the same session once more), `redispatch` (the
phase review afresh - withheld while the session stated findings, and always for a validation
pass) or `block` (a reason, kept against the session so the next `next` stops on it rather than
asking again; `phase_return_unread_answer`). `resume` is refused, naming both heads, once the phase
is no longer at the head the decision was asked at (`unread_head_refusal`: the review's marked head,
the validation pass's git HEAD), since it would send the session to a record the next review never
reads. An unreadable return is noted once per session and dispatch however often its parked decision
is computed again - the per-task reviewer's mark on the start (`REVIEWER_UNREAD`), the phase
reviewer's and the validation pass's `unreadReturns` on the dispatch (the `rum` cases). The dispatches are read back from disk on every reading
(`writer_state`, and `phase_review_resumed` in the triage), so a lost state never
starts a second session beside one still out nor hands a new one an old record; a slice's record
is named by its number and the slice total. `session_outcome` is the one reading of a
reviewer session's record and stream, shared by the per-task reviewer, the phase reviewer and
the validation pass, so the tool check is made in one place (`prs1`-`prs13`). The `next` after
the review reads that filed return, records every
finding in one `audit-task.py finding --findings-file -` call (`record_findings`), and prints one
`decide triage`: each finding no fix task names yet, with its options, and what a fix task is
predicted to cost - `FIX_TASK_PREDICTED`, with `FIX_TASK_PRICE_BASIS` printed beside it, which
says it is a benchmark prediction and never a measurement of the project. Each line of that print
stays inside `TRIAGE_LINE_BYTES`. **The review's answers reach a human there too**
(`human_answers`, which is `_filed_returns.needs_human` - the predicate `audit-task.py signoff`
refuses over as well, so the verb run by hand stops where the triage does): every task entry of a filed phase return answering `diverges` or `cannot-tell`,
grading red-first `not-proved` or inherited tests `flagged`, and a phase intent of `diverges` or
`cannot-tell`, is an `[accept]` line, and `sign-off` is refused (`triage_refusal`) until `--answer
accept --reason` settles them - the reason is kept in the summary - or `--answer decline --reason`
hands the phase back to the work (`decline_answer`). A review filed at the marked
head while a task added since is owed its answers is dispatched again (`owed_tasks`), and a
recorded fix task no review read (`fixes_after`: closed at a commit the head does not hold, owing a
re-review, with no review of its own filed for the round it holds - `fa1`, `rfx1`) is listed as
unreviewed, with `--answer re-review` beside a `sign-off` whose summary then names it. `--answer fix --fix <id>` adds a task per finding
through `audit-task.py add --fixes` (`add_fix_tasks`), each described by `fix_description`: the
finding's issue, then an `Acceptance:` list whose first item is its resolution, so the pointer-only
rule `add` applies (`_clause_coverage.pointer_refusal`) never refuses the drive's own write over a
finding whose words only name ids (`fbp1`). The drive runs that task like any other - under
`review.perTask: phase` closed `not-asked`, the answer the landing takes from a recorded fix
task, with the basis `_close_turn` picks - and the triage is printed again. Where the fix owes a
re-review, the basis says its own diff is unreviewed unless sign-off re-reviews it
(`fix-rereview`), or, where its own reviewer was filed for the round it holds, names that review
(`fix-reviewed`); where it owes none, the basis says it closes on its own green gate
(`fix-own-gate`). `fix` is
offered for a finding, and taken for it, only where `fix_takes` says it names no fix task yet: the
verb refuses a second task for one that does, landed or not, so the offer and the refusal ask the
same predicate and such a finding is offered `leave` (`rf6`, `rf7`). `--answer leave --fix <id>
--reason <why>` keeps the findings it names open in the human's words (`LEFT_FIELD`,
`left_now`): the triage offers them no word again and wants no round for them, and sign-off
records each as `--accept-open` with that reason - no fix task is made only to be cancelled
(`rf3`-`rf5`). `--answer sign-off --reason
<summary>` runs the rest as one step (`signoff_step`): the phase gate (`derive-phase-gate.py`
first when `meta.phaseGate.mode` is set, then `run-test-gate.py --record`), `verify-invariants.py`,
`audit-task.py signoff --verdict passed`, the commit (`commit-task-work.py --state`, which
carries the index beside the shard in a sharded plan), the landing (`close-phase.py`, skipped for a phase
that records no branch), and the lock release. **A phase whose plan records `mergedAt` is asked
about again** (`landing_open_why`): a landing that stopped unsettled has already written its
stamp, so the next step would otherwise read `landed` without the verb being asked - when the
branch still stands or git would not say, the checkout is not on the parent, or the stamp is in
the working copy and not in HEAD (`stamp_committed`, which reads the phase's own shard first),
`land` runs the verb again and a refusal stops the step with the verb's own words (`ua1`-`ua7`). **A red phase gate stops before the sign-off verb**
(`red_gate_stop`): the invariants still run and are printed beside it, with the fix-task command
carrying the run's id for `--failing-from`, and the next `next` prints the triage again. **Unless
its red is in staged blocks a single task turned red** (`red_block_fixes`, over `_block_culprit`):
the tracing is a background step (`dispatch-attribution`, then `wait-attribution` while its run
lives): `drive-phase.py attribute-red <phase> <run>` runs each red block alone at the phase's
base and landings, keeping every reading in its record under the drive's working files
(`attribution_path`) as it takes it, so a launch that is stopped resumes from them; it is bounded
by `attribution_budget` over `ATTRIBUTION_LAUNCHES` launches, past which the red is the human's.
Once it answers and every red block names one task, one fix task is filed per culprit - its files
the culprit's and the suites, `--failing-from` the red run and `--failing-blocks` the blocks it
owes, so its gate runs those and no other red - each filing recorded so a rerun files it once, and
the drive goes on to them (`HANDED_BACK`; through a sign-off answer, `apply_phase_answer` reads it
as applied). A red no block holds, a block no single task turned, more red blocks than
`MAX_TRACED`, a block a fix task already owes (`tests.failingBlocks`), or a tracing that ended
without an answer leaves the stop as it was, carrying what the tracing read (`rbf1`-`rbf13`). Sign-off's other
decisions are a phase reviewer that filed nothing (`redispatch`), a runtime boot owed when
`meta.runtimeBoot` is set and the phase touched its `appRootPath` (`runtime_boot_root`; `booted`
or `not-reachable`, each with a reason, asked before the gate runs), a green phase gate that
printed `NO OVERLAP` or `TREE CHANGED` (`gate_banners`; `accept`), an invariant breach
(`accept`), and a parent that moved (`no-ff`, or `leave` with a reason, the rule printed under
it forbidding a rebase). The boot, the banner and the breach also take `decline` with a reason
(`decline_answer`): the words are kept, the decision is dropped, the green gate it was asked
over is no longer reused, and the drive goes back to any task still open or stops naming how
to add one. A `booted` and an `accept` of a breach are bound to the HEAD they were given at
(`bound_at`, `held_at`), so a commit after them asks again; an `accept` of a banner is bound to the
run it was shown - the HEAD, the held run's id and the gate the phase declares
(`coverage_bound`, `coverage_held`) - so a gate retargeted, or measured again over an edited tree,
at the same HEAD asks again, and the summary keeps the words only while they answer the run the
verdict stands on (`gr4`-`gr4c`); a green phase gate recorded
at the same HEAD is reused rather than run again (`green_phase_gate`) only while the sign-off
verb would still bind it (`held_gate_binds`, which asks `_verdict_binding.phase_binding` and
reuses only the run that is the newest verdict), and a refusal after the gate drops it
(`drop_held_gate`), so a gate retargeted, a declared file edited or a run recorded by hand at
the same HEAD measures again rather than looping; the `gr` cases hold it. A per-task review
holding a finding above `low`, or intent `diverges`, `cannot-tell` or red-first `not-proved`,
goes back to the task's writer before the commit, once per start (`sendback_dispatch`, noted as
`REVIEW_SENT_BACK`, printed as the `sendback-writer` dispatch): the same route as the phase
review's hand-back (`findings_dispatch`, which resumes the writer's session while it is warm), its
low findings filed to the phase at the send-back. Under `auto`, a review run beside the task gate
that sends the task back first has that gate's run stopped and spent with no verdict
(`stop_gate_for_review`, *the task reviewer beside the task gate* below), so the fix round is the
one gated. The review of the fix round closes the task and
files what it holds - unless it still holds a `high` finding or one whose `kind` is `regression`
(`review_blocks`). That review is answered by no confirm and no commit: the advance point `held`
(`_held_turn`), asked before the `risk` point, prints `decide review-high`, whose `fix` files the
review's findings on the phase with a fix task for each one it holds (`review_high_fix`, through
`add_fix_tasks`, the triage's path) and closes nothing - the start is noted `REVIEW_ROUTED`, so the
next `next` reads those findings as carried and goes on to the risk point; whose `resume` is a
writer round of `RESUME_KINDS`, priced by its own `ANSWER_SPENDS` pair and withheld by
`_decide.withheld` once `MAX_RESUME_ROUNDS` is spent; and whose `block` stops the task. And a
blocked task's uncommitted work holds the tree: `start_task` asks `blocked_tree_stop` first, which
reads the start snapshot's own dirty-path reading (`_scoped_commit.status_paths`) against each
blocked task's declared files and stops, naming the task and the files, while any is dirty; the
`rh` cases hold both. Only a second `diverges` or `cannot-tell` - or a `cannot-tell` naming the
task's description, never sent back - is then `decide review-answer`, whose
`continue` takes `--reason`, and whose printed rule says to ask the human and pass their words
verbatim (`ct1r`); the `tr` cases hold the round and its bound. With no phase review marked in the state, sign-off reads a phase return already
filed at the current head (`filed_at_head`) rather than paying for a review whose return
`file-return` would refuse at that head (`rr1`, `rr2`), and marks its findings recorded only where
the plan's review already holds each of them (`findings_held`), since `finding` appends rather than
deduplicates (`rr3`, `rr4`). Every reason still held, a `continue`'s included, is kept in the
summary (`signoff_summary`). The `sg1`, `sg2` and `sg4` cases drive it over the fixture plan:
sign-off's model-facing steps are the review's dispatch, the triage and the final step, the
sign-off is committed, and several findings are recorded in one `finding` call. The `sg3`,
`sg3m` and `sg4m` cases ask `run_signoff` and `record_findings` over faked verbs: a red phase
gate never reaches `signoff`, and a driver recording one call per finding is caught.

**Where the text and the seams are.** Every line the model is shown is rendered from `STEPS`,
one entry per step, whose `rule` lines print under its instruction when it has any. **That is
where a followed rule lives now**: no pipeline command makes the main loop read reference prose
first (`tools/measure-context.py --gate`), so the rule a step needs - the dispatch's description,
the high-risk confirmation, which answer to a red gate spends an attempt, the sign-off order and
its reason, a held lock, what to do with any other stop - is printed at that step, and
`_refs.followed_anchor_drift()` holds that every step the README's followed table names is here
with a rule. A red gate offers `rerun` beside `retry` and `block`: `rerun` measures again without
re-starting the task, so a gate that could not run spends no attempt; `block` runs
`commit-task-work.py --state` after the block verb (`keep_record`), since a blocked task gets no task
commit to carry the rows its gate wrote, and a blocked task's stop and a stalled phase both print
each blocked task's own remedy (`blocked_remedy`): `start <id>` while it has attempts left,
`unblock <id> --reason` once they are spent (`attempts_spent`; `unblock` also clears a block while
attempts are left, but that remedy runs the task, which is why `start` is the one named). A task gate's banners ride its did-line
(`gate P1.1 green (NO OVERLAP)`), and a high-risk task a `risk.confirmed` journal row of this
phase names (`confirmed_in_advance`) commits without the decision, its did-line saying so. A print whose call closed, blocked or signed off an item
carrying an `ado` link, on a plan whose board takes the echo, adds `ado echo owed: <ids>`
(`ado_echo_lines`) - no verb sends the board update, so the instruction is the whole of it. `reviewer_due` is the one place the
per-task reviewer's dispatch is decided. First by risk: a task whose recorded `risk`
`review.taskReviewRisk` does not list (`review_risk_skip`, over
`_config_rules.task_review_skip`; med and high when unset) gets none under any key, its start
noted once with the reason (`REVIEW_SKIPPED`, `note_review_skip`), and `_close_turn`'s `risk`
arm closes it `not-asked` with that reason under `always` and `signals` - under `phase` the
close records `deferred` as for every task. A task with no risk recorded is reviewed: a missing
risk is no basis for a skip. The `trr` cases hold the reading, the close and a drive each way.
Past that, a task whose own red-first did not come back `proved`
(could-not-prove, not-attempted, failed, or none recorded) gets its reviewer before it closes
under every `review.perTask` key; past that, `always` and `phase` dispatch it - a proved
red-first proves the writer's own reading of the task, not the task, so it waives nothing under
`phase`, and the reviewer's send-back (`sendback_owed`) reaches the writer before the close - and
`signals`, the cheaper choice, only where `signals_fired` names a signal. Under `phase` the close still records
`deferred` and the phase review still answers every task at sign-off, so the per-task review is
additive there, and `advance` reads a filed review under every key so a review already filed is
never dispatched again. The hand-out note a dispatch writes carries every timing stage the step
queued before it, since a step ending in a dispatch makes no other write of the task. `did_tasks` reads the driver's own did-line back, and
`did_events` adds the words for a fix task added, the sign-off, the landing and the lock release
(`FIX_ADDED`, `SIGNED`, `LANDED`, `RELEASED`); `tools/stream-cost.py` reads a driver session's
task cycle, fix-task and close spans from them, since those steps run in subprocesses the
session's stream never shows.

**A member tree reads the plan the drive acted on.** A tree is a checkout of the wave's base, so
a plan change the phase checkout holds uncommitted - `start`'s in_progress, an unblock, a scope
widening or a waiver `audit-task.py` wrote between drive steps - is not in it, and the writer's
plan gate there judges a plan the drive no longer holds: a task unblocked in the checkout and then
dispatched read as blocked in its own tree, and every edit of its writer was refused. So before
`step_member` cuts a tree (`add_tree`), `commit_member_records` commits the checkout's pending
record paths through `commit-task-work.py --state` - the record-only commit `keep_record` makes
at a stop - and `refresh_member_records` then brings that committed plan into the new tree
(`mp1`, red as `mp1m` without the commit). A change in the checkout that is neither a record path
nor one an integration of the wave in flight placed there stops the cut, naming each path, and
nothing is committed beside it (`mp3`, `mp3m`). The head those commits move is moved by record
alone, so `advance_member` leaves a tree where it stands when every path between its base and the
head is a record (`_changed_between`): the refresh is all such a head owes it, and a move would
write a `task.tree.advanced` row for a phase that fixed nothing (`ab2`, `ab4`). A recut (`redo`)
and a move do not commit first: each reads the committed head, so a plan change written between
steps reaches a tree that already stands only once the drive next commits its record.

**A wave's edges.** A member whose integration the phase tree refuses is offered `redo` and
`block`, never `retry`, and so is a member whose tree the mover would not bring to the phase
head because its work changes files that moved there - the one refusal whose `kind` is
`_worktrees.REFUSED_WORK_MOVED` (`advance_member` stops at `tree-behind` and records no gate run
at the base the phase has left, `ar1`). A move that leaves its copy beside the tree - not put
back, not recorded, or a copy that will not come down - stops the drive, and so does a dispatch
into, or an integration of, a tree `_worktrees.tree_unsettled` names unsettled (`uv1`): the stop
names the copy's files and `drive-phase.py restore <taskId> [manifest] [--project-dir DIR]`, the
verb that puts the work back from it under the phase lock, after which the next `next` goes on
(`ab9`). Every other way the mover declines - a tree not at its
recorded base, one without its marker, a nested repository - stops at `tree-not-moved`,
which offers `block` alone and gates nothing either (`ar9`, `ar10b`, `ar13`). A member whose
tree is gone while its writer session's return is unfiled - red at its gate, say - has no carry
ref, since a session's work is carried only when its return is filed at the green gate, so its
work went with the tree: `tree_lost` stops before any tree is cut, on a `no-executor-return`
that says the tree was lost and offers `retry` (a fresh session in a new tree, an attempt spent)
or `block`, and no claim is filed over a tree the writer did not produce (`ar11`, `ar12`,
`ar12b`). `redo`
(`recut_tree`, the one recut for both) refuses before the old tree is touched unless the tree is
there with its marker and its HEAD at the recorded base, so the work read is exactly that base to
the working tree (`ar10`); the work is read the way the carry does, from a scratch index
seeded with the tree's own, so a file forced in with `git add -f` is carried (`ar15`) and a
skip-worktree file absent from disk is not read as deleted (`ar21`), the record paths left out
(`ar4`); that read refuses when a path `git status` lists, or one the index flags so status does
not look, is not held by it as the tree's file holds it (`ar17`, `ar17b`), while an ignored file
the task untracked is held (`ar19`), and paths keep their bytes when they are not UTF-8 (`ar22`).
Then `tree_undescribed`, read leniently, names what a recut cannot carry: a link to a nested
repository whose commit the work moves or whose checkout stands at another commit, and a `.git`
anywhere else below the tree's top, refuse the redo whatever `submodule.<name>.ignore`,
`diff.ignoreSubmodules` or an ignore rule hides (`ar14`, `ar16`, `ar18`, `ar18c`, `ar18d`;
`ar18e` keeps a `.gitkeep` quiet), and so do an unmerged path and a path staged as neither its
base nor the work holds it while the disk still shows the base - a staged deletion of a file
still on disk, an edit whose file was put back (`ar20`, `ar20b`; `ar20c` carries a staged edit
the file still shows). What a recut does not need stops nothing: a link the tree never checked
out (`ta2`), a submodule's own changes (`ar18b`), and an index state the disk has moved past, as
after the integrator's `git add -A` and a human's edit (`ta1`). It also refuses a carry ref
holding a path the work lacks (`ar8`), or a three-way apply at the head, tried in a scratch index,
that conflicts - each by name, with the tree and the carry ref as they were (`ar3`, `ar5`). Past
that it pins the work commit to `refs/audit/redo/<id>`, writes the patch whole and synced into the
state directory, and KEEPS THE OLD TREE WHERE IT STANDS rather than taking it down or moving it
(`keep_old_tree`): git's record of the tree, its index, its submodule repositories and every file
in it stay as they were - the same path, the same admin directory, no lock (`ta1c`) - so no prune
names its record and no forced add is cut over it (`ta11`, `ta11b`). Only its marker is rewritten,
to a kept key - `<id> set aside <n>`, n one past every key a kept tree's marker on disk carries,
so no key is handed out twice (`ta22`, `ta22b`) - so `task-add`, which adopts a tree by its marker,
never takes it for the task's again, and status lists it off git's worktree list
(`ta1`, `ta1b`). The marker is the ONE write that makes it kept: which trees a task has kept is
read off git's list and the markers in it (`asides_of`), never off the drive's state. The drive
then stops holding the task's tree (`record_kept`); a run that dies between the two finds no tree
whose marker names the task, cuts it again beside the kept one, restores the work from its carry
ref and offers the redo (`ta21`, `ta21b`); a marker naming the task, or another task's key, is
no kept tree of it (`ta21c`). A marker that cannot be written is a stop with nothing changed
(`ar6d`). The recut tree is cut at a FRESH PATH beside the
first one (`recut_path`): the n-th redo of a task cuts at `<first tree>.redo-<n>` - the first at
`.redo-1`, a second at `.redo-2`, a third at `.redo-3` - n one past the highest any redo of the
task has cut, read off the paths of the trees its redos keep (`asides_of`, `_recut_origin`): a
redo keeps the tree it replaces before it cuts, so the newest kept tree names the highest cut
whatever older ones were taken down, and past any path a directory or git's record of a worktree
still holds, so no path either holds is cut at (`ta20`, `ta20b`). Nothing of it is in the drive
state; a task no redo has kept a tree for is cut where it always was (`ta20c`). From then on git lists the recut tree
under the task's marker (`member_tree`), the one the carry, the brief, the retirement and the
wave's close read, none of which assumes a task's tree is at the default path (`ta1d`, `ta21b`).
Status names a remover beside each kept tree that acts on it: `task-remove` for a task of the
plan, and for a tree a redo kept, whose key is no task, `git worktree remove --force <path>` -
bare, git refuses a tree holding uncommitted or untracked files or a checked-out submodule
(`kt5`, `kt6`, `kt6b`). Beside it is what `--force` destroys: its uncommitted, untracked and
ignored files and each submodule checked out in it, and - since it deletes the tree's git
directory - the submodule repositories kept there, with any commit only they hold, while a commit
on the tree's detached HEAD is left on no ref for gc to collect. The save-first commands beside
it put those into refs under `refs/kept-trees/<key>/`, which outlive the tree: `update-ref` pins
the HEAD, and a `submodule foreach --recursive` push carries each submodule's HEAD and branches
(`kt7`; `kt8` runs them as printed, removes the tree and gcs, and both commits still resolve;
`kt8b` removes a twin with nothing saved and both are gone). Only the `<id> set aside <n>` shape
is forced - a plan that cannot be read offers a task's key `task-remove` for when it reads, never
`--force`, since a blocked task's tree is one a later wave adopts, and a key that is neither gets
git's unforced remover (`kt9`, `kt9b`; `kt9c` pins status's copy of the shape to the driver's).
The redo then cuts the new tree at the phase HEAD - through `executor.worktreeSetup`, which may
rewrite what it checked out, so the scratch-index check at the bare head answers for the head
alone. The work is checked again in the recut tree as the setup left it, over its own index, and
applied there (`apply_in_recut`); a refusal there - a file the setup rewrote, or a conflict - is
the one refusal that comes after the old tree is kept, and it is undone (`undo_recut`): the recut
tree goes through the one remover, which takes it down since it holds only what the setup wrote,
then the drive state and the old tree's marker are put back as they stood, and the patch and the
pin go, so the redo is refused by name with the tree, its work, its base and its carry ref as
they were (`ar3s`; `ar3t` recuts under a setup that writes nothing). The new tree cannot be cut
first: `task-add` adopts the tree whose marker names the task, and rewriting that marker is the
keeping. Where the undo itself stops, the drive stops naming the kept patch, as below. The redo
applies the work
three-way, checks every carried path the head did not move byte for byte, and clears the gate mark
so the gate is measured over the new tree - no executor is dispatched and no attempt is spent,
because the work was not what failed (`wd1`-`wd4`, `ar2`). Once the recut tree holds the work, the
kept tree is offered to the one remover, which takes it down when it holds nothing but that work
(`ta2`) and otherwise keeps it, the did-line naming where and why (`ta1`, `ar18b`).
**A recut re-binds the writer's claim record, because the drive moved those bytes.** Keeping the
old tree (`keep_old_tree`) notes the re-binding owed on the task's start (`REBIND_OWED`, the head
it recuts at), before the marker moves, and takes the note back when the marker cannot be
written; the end of the recut, or the first step that finds a
stopped redo's patch taken away, files the task's record again over the recut tree
(`rebind_owed`, `rebind_claim`): the same return with the recut tree's digest and files, and a
`reboundByDrive` block naming the act, the head and the digest the writer's own filing named, as
the next round of the start - so the commit holds claims about the merged bytes the re-gate
grades rather than refusing them as claims about bytes that no longer exist (`ar2`, `ta21b`). A
record whose digest already holds over the recut tree is left as it is. The re-binding made, the
note is spent (`false`); a run that dies between the recut and the re-binding, its drive state
lost, still re-binds at the next step (`ar3l`).

**A widen or an integration re-files the writer's claim, because the drive moved the digest.** A
widen - the drive's answer, or a scope change the drive applies on a `close` - declares files
beside the ones the writer's claim was filed over, and an integration that merged a sibling's
bytes into a file the member declares leaves the phase tree holding bytes the member's tree does
not; either moves the declared-work digest of the tree the commit stands on off the record's, and
the commit refused that record on every ask, with only rerun (refused the same way) or block
offered. So each of those acts notes the re-binding owed (`rebindOwed`, with the act words
`claim_moved_by` names it by) and `rebind_owed` makes it at the first step whose facts hold,
leaving it owed until then; a reviewer handed out for the round the claim holds waits it out,
until the step before the commit is asked. When a widening, or this
start's integration, moved the digest since the filing, and the task's newest gate run graded the
tree as it stands, the drive files the same return again over that tree - a `reboundByDrive`
block naming the act, `by`, `at`, the head and the digest it left - as the next round of the
start, filed over that run, and writes a `task.writerClaim.refiled` journal row naming the task,
the two digests, the act and why, beside the filing verb's own row (`rfw1` for a wave member,
`rfw3` for a task with no tree of its own). It does so only when the files the record was filed
over still hash to its digest in the tree the writer wrote: the member's own tree for a task
integrated this start, else the project. When they do not, or that member's tree no longer
stands, the writer's own bytes are not known to be the ones it claimed, so the decision is
`claim-unbound-writer` - `resume` sends the session back to answer over the tree as it stands, a
round and no attempt, and `block` keeps the task; no rerun is offered (`rfw2`). With no resume
round left the commit is asked as before and its refusal is the answer. A tree that moved since
its gate ran is left to the commit too: its verdict refuses first, and a claim re-filed over bytes
no gate measured would be bound to nothing (`lm1r`). For an integrated member the member's own
tree is not the only tree asked: the phase tree must hold, at every file the claim was filed
over, exactly what the integration writes there - the member's bytes merged three-way with the
phase tree's HEAD over the member's base, `_merge_bytes.merge_bytes`, the merge `integrate-task.py` makes, taken again
(`integration_explains`) - so it differs from the member's tree by the lines the integration
merged and by nothing else. A hand edit to a claimed file in the phase tree, a green rerun after
it, or a file that cannot be read that exactly (no base, a directory, a merge that does not come
clean) is no re-filing: the did-line says which file, and the commit's refusal is the answer
(`rfw4`, and `rfw6` for the merge that cannot be read - only an explicit yes re-files). The
merge is taken against HEAD now, which answers for the integration only while HEAD is the one
the integration merged on - `integrate-task.py`'s `headBefore`, kept on the integration's mark -
or moved since by commits the drive made: a task or state commit carrying the trailer of a
journal row (`_foreign_commits`). Any other commit that changed a claimed file, a hand edit
committed on the phase branch included, is no re-filing either, and the did-line names it
(`rfw5`, `rfw9`). And because the integration merges against the phase tree's working copy
while this reading rebuilds from HEAD, a claimed file a sibling's integration wrote and nothing
has committed yet is named as an `uncommitted sibling integration`, not as a hand edit (`rfw7`,
its twin `rfw8`). For a widen, only the files the claim was filed over are asked against its digest; the
files the widen added are not part of any claim the writer made, and what binds them is the gate
run that graded the tree as it stands, alone.

**A repoint is a widening too, because `scope` demands it.** `audit-task.py scope` refuses to add
a plugin `.py` path that moved (`moved to <target> -- scope the new path instead`), so a list
naming a moved file is mended only by dropping the old path and declaring its target - and a
drop used to leave the re-filing to the commit, which refused the claim with no answer but an
owner's override. `claim_moved_by` therefore reads a dropped path as a repoint
(`repointed_drops`) when it names no file in the project and the target
`_output.moved_file_target` gives for it - the reader `scope`'s refusal asks - is declared now;
the act is `repoint: <old> -> <target>`, the journal row's mode `repoint`, and the target is
asked like a widen's added file (`rrp1`). Any other drop is still the commit's question
(`rrp2`). `start` asks the same reader before any work is done: a task whose `files` name a
moved path is refused naming each target, nothing written, and a retry of a running task is
exempt for readiness's reason (`smv1`, its allow case `smv2`).

**An override answers the one commit ask it was given for.** A human's `override` reason is
spent on the start before the close asks anything else - before the re-filing above, whose
`claim-unbound-writer` resume has the writer answer again over code the human never saw - so the
commit a later close asks carries no `--override-verdict` from an earlier answer (`cf5u`).

**A gate line the runner would refuse is never handed out.** Before `launch_gate` writes a launch
mark, and before a wait prints the handed-out line again, the drive asks `run-test-gate.py` the
same line with `--refusal-only` (`handout_refusal`). An entry point may not import another, so
the predicate is shared through that flag, not copied into the drive. A refusal becomes a stop
naming the runner's sentence. Without it, the line is printed, the runner refuses it and records
no row, and the next step reads no row and prints the same line again (`mrg2`). A member's re-gate
on the phase tree after its integration names no `--tree` on purpose. The integration record says
the work is there, and the runner reads that record for every base the member's tree has stood
on, so a move of the tree to the phase head after the integration leaves the line runnable
(`mrg1`).

**Integration does not retire the member's registration; the close does.** `retire_member`
takes the tree down once the member's task is terminal, and keeps a blocked member's tree for
whoever unblocks it. Retiring it when the integration lands would be earlier, but the drive still
reads the tree between the integration and the close. The walk moves it to the phase head and
measures the member's own gate there (`mrg1` passes through that step). Re-filing a writer's
claim reads the member's tree beside the phase tree (`integration_explains`). So the
registration stands until the close, and the runner's door reads the integration record instead
of waiting for the registration to go.

**One remover, and it keeps a tree on any doubt.** `remove_task_tree` is the only place the drive
force-removes a task tree; the recut's kept tree, the recut tree a refused redo undoes, and
`retire_member` (a closed member's tree, then each tree a redo of it kept) all go through it. It asks, before touching anything, that the
work commit reads every file it looks at, that the strict reading of `tree_undescribed` names
nothing - no checked-out submodule or link directory holding files, no repository below the top,
no staged state, no submodule repository in the tree's own git directory - that the work is
carried (a recut verified it) or integrated (`tree_holds_only_integrated`, read over the work
commit's paths so an assume-unchanged edit is compared too), that the phase head holds the commit
the tree stands on, and that the tree's marker names the task or the key it is kept under. Any doubt keeps
the tree with a did-line naming why, and the drive goes on (`ta3`-`ta5`, `ta7c`). A marker naming
another task is named by that task ahead of the marker's clipped basis, since the basis opens with
the marker's absolute path and a long temp or project path would otherwise cut the name off
(`ta9`); a clean tree
whose work the phase tree holds is removed, with and without a submodule it never checked out
(`ta6`, `ta6b`). Ignored files are not part of what it asks, and a removal deletes them with the
tree, whatever wrote them. The
filing's carry holds a submodule's own changes to be not the task's work - `carry_commit` writes
the commit and its did-line says what it left (`ta7`, `ta7b`). A step failing after the old
tree was kept stops the drive naming the kept patch, and nothing runs in that member's tree
until a human has applied it or taken it away (`ar6`, `ar7`). The stop prescribes the apply only
where the tree lacks the work (`redo_held`): a redo stopped before the old tree was kept - its
marker never rewritten - or once the recut tree held the work, leaves a tree an
apply would fail over, and the stop says it holds the work (`ar6d`, `ar6e`); where the tree
could not be read, it says how a path the head moved
reads once merged and prescribes the apply only where the tree lacks the work (`ar6f`); with the
pin gone there is nothing to read the tree against, so the stop names no ref of the pin to
compare with and gives the check the patch answers alone, `git apply --reverse --check` (`ar6g`).
Each remedy is a command naming the patch and the pin while it stands - the apply that finishes
from the patch, and the removals that take both away. A serial step on a task whose patch stands is stopped the same
way, since a wave dropped since the redo leaves its member to the serial path, with the apply
made in the phase tree (`sd12`). The pin itself is taken down at the end of every drive call once
`redo_pin_spent` says it keeps nothing - its task done or cancelled, whether or not its patch
stands (`sd17`), or no patch of its left - whichever path got it there (`settle_redo_pins`;
`sd9`-`sd11`, and `sd13` for a pin a stop left once its patch was gone). A blocked task is not
terminal - `unblock` hands it back to a step that stops on its patch - so while its patch stands
its pin stays (`sd18`).

**A stop that carries paths names its facts first.** Every reader that shortens a stop keeps its
head - the signal line's basis, the first line `--explain` cuts, a suite's diagnostic slice - and
a temp or project path is as long as the machine makes it. So the redo stops, the recut's and the
keeping's, the unsettled-tree, kept-tree and kept-marker stops, a wave's or a recut's missing
HEAD, the writer's unreadable brief and unwritable resume prompt, and the filing-side tree and
stamp stops word what they name - the task, the patch by its name, the pin, the verb - with no path in
it, and hand every path, and every command spelled with one, to `paths_last`, which places them
after (`sd14` under a long spaced root, `sd15` the formatter itself). `ps1` walks every
`_stopped` call in the module and names one whose words read a path-like name without going
through `paths_last` - directly or through a function every return of which is one - unless an
excuse with its reason covers it; `ps2` pins that walk both ways on a planted module. The names it
reads as path-like are the case's own list, so a path carried under another name passes it. A
stop that relays a sentence another module wrote - a filed return's problem, a verb's own
refusal - keeps that sentence's order; when the redo keeps its work beside a verb's stop,
`relayed_beside` puts the keeping's named facts first and the verb's words whole after them
(`kb1`).

Before a wave opens, `hooks_width` asks `_doctor_setup.hooks_task_binding` whether the hooks
Claude Code loads - the copy `installed_plugins.json` records and the live copies the hook run
records name - define the task-tree binding the plan gate judges a wave's trees by: a copy that
lacks it runs the phase at width 1 and the print says which copy and why, a copy that carries it
changes nothing, and no record at all leaves the width alone with a line saying the binding was
not established (`wh1`-`wh3`). A task tree a wave leaves standing stays named in `/audit:status`
(`kept_trees_block`) for as long as git lists it, not only in the print of the run that
kept it: status reads git's worktree list and the markers (`_worktrees.marked_trees`) and lists
every tree a redo kept, and every task tree whose task the plan does not hold in progress, so a
lost drive state hides none (`kt1`, `kt1b`). A phase review's filing takes a `--head` and an entry commit written as any
unambiguous prefix of the whole one (`whole_head`, `agreed_commits`), since the plan records
twelve characters and git prints forty.

**Bounded output.** Every print that is not a stop stays inside `INSTRUCTION_BYTES`, except the two
that carry a clause no other print has - a session's dispatch line (the basis its effort was read
on) and the wait on a session (what was seen of its launch) - which keep `SESSION_PRINT_BYTES`
(`sp7` and `le9`); `dp3` holds it over the fixture drive, and `--verbose` adds each verb's run above the instruction. The brief
path is printed from the project root when it lies inside it (`project_relative`), so the size of
a print does not grow with where the project sits on disk.

**`submit` files a session's last message; no agent runs it.** The `drive-phase.py submit`
subcommand is removed in 4.0.0: every writer and reviewer is a `run-agent-session.py` session,
and the drive reads a session's last message itself and hands it to the `submit` function, which
runs, in order, what the agent prompts used to explain step by step: the shape check (`submitted_shape`, with the fields `submit` fills set
aside, so a malformed return costs no red run and writes nothing); for a phase reviewer's
return - whole or one slice - when the phase resolves a review skill
(`_areas.resolve_review_skill`), a refusal unless its `skillsInvoked` names that skill, a
plugin-qualified spelling meeting the bare one, or its `skillUnavailable` holds non-blank text
(`skipped_review_skill`; with no skill resolved nothing is asked, and the slices' lists and
reasons ride into the aggregated return), since the drive does not read an Agent's Skill calls
— the plugin's hooks see them — and the return is where the reviewer says it used the skill; a
return answered with `skillUnavailable` is filed with one med finding naming the skill, its
basis and the reason, cited at the plan, for triage (`unavailable_skill_finding`,
`rq1`-`rq9`); for an executor, NO refusal of a return already recorded for this start - each
round's submit replaces the task's writer's claim record (`writerClaim`), so a fix round after
review files its own claims and proof over the tree it changed (`ds3`, `ds3m`, `wcr1`-`wcr4`); for an
executor whose attempt changed a path its task does not declare, a refusal naming each path and
the scope remedy (`submit_strays`), asked as the task commit asks it -
`_scoped_commit.undeclared_changes` over `_config.declared_git_rels` and the start snapshot, so dirt from before
the start is not the attempt's, and a path the task's own honoured `outputs` cover is declared
here as it is to the gate and the commit - while the executor is still there to say why, rather
than at the commit after the gate and the review (`sd1`-`sd3`, `sd3o`, `sd3p`). A wave member is told rather than refused:
every change in its tree past the records is read against the task's own declarations, named on
the filing's line and filed in the return (`undeclaredPaths`), and asked about by the drive as
`undeclared-change` at the step after the member's gate, before its reviewer is dispatched
(`stray_step`) - less a path declared since, a follower the gated run's row owes, and a path a
follower owner in the member's tree claims (`_evidence_io.claimed_followers`, asked once per start:
a start whose paths the owners all claimed notes `STRAYS_SETTLED` and is not asked again),
which the integration reproduces or sends to a browser follow. A `widen` is applied there, so the
reviewer reads the widened scope; the integration then passes the answer's word only when its own
question is within the paths that answer was given for, and asks again otherwise
(`sd4`-`sd4e`, `su1`-`su7`); with a test
command, `stamp-verification.py red --json`, whose `redFirst` block replaces the agent's - owed
on a task that owes a red-first proof, which is refused without one, while a `tdd` task whose
`expectRedFirst` is false, given no command, has its `not-attempted` block filed by `submit`, and a test that passes without the fix gets no
block and no filing (`red_block`); then `stamp-verification.py take --json`, after the red run
because the stamp is taken after the last claim, refused as a missing stamp when it prints no
`audit-stamp:` line or git put no HEAD in it (`take_stamp`); then, for an executor, the
declared-work digest of the stamped tree in the gate's own arithmetic (`claim_digest`:
`_tree_stamp.scope_digest` of the task's files, the recorder's paths left out, under the
member's project in a wave) with the files it covered, and the tree's changed paths
(`diffPaths`, null and said when git would not list them); and last `audit-task.py
file-return`. For an executor that verb writes the record on the task - replacing the one it
holds, round one more within the start and round 1 on a new start - through the plan's locked
write, scrubbed and revalidated, lifting the digest and its files out of the return into the
record's `scopeDigest` and `scope`, and appends the `task.writerClaim` row naming the record as
written; a reviewer's return and a phase review's (`--head`) go to `audit-task.py finding
--role reviewer` instead, which records them in the shard once per writer round and once per head
(the `rg1`-`rg3` cases delete the evidence directory after the phase review and read the same
triage and sign-off back). Exit 0 filed, 1 refused with nothing written, 2 a usage error. The `ds` cases
in `tests/test_drive_phase.py` hold each refusal beside the twin that files, and
the drive's own cases play every agent through `submit`.

**A task's timing is written as the drive reads each step back.** Each stage is queued on the
call's context (`ctx`) under the record it was read from (`queue_stage`, once per source): a writer or
reviewer session from the `startedAt` and `durationMs` its session record carries
(`session_stages`, the writer's round counted from one); a gate run, and the time it spent
choosing what to run, from its evidence row's `startedAt`, `durationMs` and `selectionMs`
(`row_stages`, read through `gate_row_read` to the run that measured a repeated verdict); the
base run a red's measurement took, when its reading is decided on; and the record commit, since
no record holds that length: the commit verb's own runs, each timed by `commit_verb` and added
up, so a set-aside's proof and second gate between two runs - a gate stage of their own - are
not counted inside it as well. A writer or
reviewer dispatch is stamped when it is handed out (`at` on its entry), as a gate's launch is,
and the gap to the step's own start is a `wait` stage (`wait_stage`; a start floored into the
hand-out's own second is a wait of 0 that says so). An executor or reviewer dispatched as an
Agent has no session record, so its hand-out is the stop note the drive writes on the task when it
prints the dispatch, stamped by that note's own moment (`handed_out_at`, which reads only a note
of the Agent route, so a session's hand-out is never timed as one), and its writer or
reviewer stage runs from that stamp to the filing (`agent_stage`, `filed_moment`): for an
executor, the moment its writer's claim record was recorded (the record's `at`), or - for a
start filed before the record existed - the journal row that filed its return file, or the filed
file's own modification time when the journal could not be read or names no row for the file;
for a reviewer always the modification time, since no row files one. The basis says which, and for a modification time that it moves later
when the file is written again and never earlier. That route writes no wait stage, because no
record says when the agent began, and the stage's basis says its length holds the wait too. The
queue rides writes the drive already makes - each session's note and the close, through
`audit-task.py`'s `--stage` - and never a write or a commit of its own. The queue is the call's,
so a stage is read again from its record by each write that may carry it: every close the drive
makes goes through `close_carrying`, the commit's and the no-change answer's alike, which queues
again every session outcome already noted (`queue_recorded_stages`), the proof stages the
writer's hand-out keeps, and the base run's stages the start's base launch file keeps
(`keep_base_stage`, `queue_base_stage` - kept as built, because the green record that replaces
the red takes the base run's row with it); `stage_args` leaves out what the task's timing
already records. The commit's length is the one stage no record holds, so a close refused after
the commit landed says on its did-line that the commit stage is not recorded (`tm15`). A wave member's
notes and close are the phase tree's writes, so its stages land in the phase tree's shard. A
source that cannot be read queues nothing, and `_task_timing.summarize` then carries that time
as unattributed; the step says so on its did-line (`stage_unread`) - the ledger or a row
unreadable, a row with no start or length, a hand-out with no stamp - once per stage and reason,
never as a warning or a stop. A row that repeated another run's verdict is no stage: it measured
nothing and records no start, which a stage must carry (`_task_timing.stage_problems`), so the
stage `queue_row` queues for it is the run it repeats (`repeated_measured`, through
`_evidence_io.measured_row`), under that run's own source as every other read of it, and the line
says whose stage it is rather than that none was recorded (`rd10`); only a repeat whose run the
ledger no longer holds keeps the gap, naming that row and the run. The `tm` cases drive each stage from its source, `tm3` compares the
journal's actions and the commit count with a drive whose stages are never queued, `tm8` holds
the Agent route, `tm9` a wave member's stages in the phase tree's shard, and `tm10` to `tm16` the
set-aside's commit stage, the no-change close, the unread lines and the fallback bases.

**The red-first proof is a `proof` stage of its own.** `red_reading` times the one
`stamp-verification.py red` run by the drive's own clock and leaves the stage on the step's context
(`PROOF_STAGE`), its basis naming each leg's seconds as the helper reported them and a leg it did
not run with the helper's reason (`proof_legs_said`); a refused run or one that printed no block
leaves a stage too, its basis saying no legs were reported, since the time was spent either way.
The writer path queues it as every stage here (`queue_proof_stage`, source `proof:<start>`),
whether or not the proof held. `submit` holds no lock on the plan, which a wave's members
share, and the queue is the call's, so it notes its own stage through the locked `note` verb instead (`note_proof_stage`) -
and on the Agent route that length lies inside the executor's hand-out-to-filing window, so
`agent_stage` takes the proof stages noted inside the window (`proofs_inside`, a retried submit's
each) out of the writer stage's length and says so in its basis: the writer's stage and the proofs
add up to the window, and `summarize` does not count the proof twice. The stage's length is the whole of the helper's run, set-up and tear-down
included, so it is not the sum of its legs. The `pq` cases in `tests/test_drive_phase.py` hold
the writer path and `submit`.

**A writer round that ends after the filing is filed again.** A gate can go red after the
writer's return was filed - measured again under a decision that stood between the filing and
the close - and its resume round changes the bytes the record was stamped on. So the filing marks
the dispatch it was made over (`FILED_SEQ` in the writer state), and a later round that ended
with a result owes a filing of its own (`refile_owed`; a filing with no mark, made by hand, is
compared by time, the round's hand-out against the record's moment): `writer_settle` proves and
holds that round's work, and the writer planner's `refileOwed` fact takes it to `file-return`,
which files round 2 of the start at the green gate - else the commit would refuse a record about
replaced bytes on every rerun. `up5b` holds the planner's two arms and `wl7` drives the whole
path, red after the filing to a commit over round 2.

**A writer that needs a file its task does not declare asks for it, and the drive widens and
resumes - unless the plan gate widened it at the edit.** A source file in the directory of a
source file the task declares is widened inside the writer's session: `require-plan` runs
`audit-task.py scope --in-session`, whose policy is `_autonomy.session_widen` and whose facts
are `_session_widen`'s (see that module's section), and the edit goes through with no request
at all. Any other undeclared file the plan gate
refuses, and the writer cannot widen the scope itself, so the JSON object its last message ends with carries a scope request
beside the clause entries: `"scope": {"files": [<path>, ...], "reason": "<why>"}`
(`SCOPE_REQUEST_KEY`, spelled once in `_clause_coverage`), which clause coverage reads as a key
no clause carries and leaves alone. The driven writer brief (`audit-lookup.py`'s
`SCOPE_REQUEST_LINES`, after its reuse section) prints an example built from that same key and
says an edit outside the declared files without a request is judged as an undeclared change.
`writer_settle` asks `scope_request_step` before the round's red-first proof, since a writer that
stopped to ask has not finished the work a proof would grade. A request for files the task
already declares asks nothing; one the drive cannot read (no file, a file that is not a relative
path, no reason) is warned about and asks nothing. Otherwise it is the `scope-gap` decision, the
one a preflight scope gap asks, with the same `widen|block`; its record carries the request and
the session that asked. `widen` (`widen_requested`) declares the files through `audit-task.py
scope` with the writer's reason noted (`widen_task`, which also accepts that scope), notes the
hand-out again under the scope the task now holds, spends the start's newest run, and resumes
that session (`resume_writer`, kind `SCOPE_REQUEST_KIND`) - so the edit is finished in the
writer's own tree and no patch leaves it. **A file the task's own text names is widened without
asking**: when `naming_clause` finds every asked file in a clause, the title or the description,
the drive answers `widen` itself (`answered_by_drive`), and the journal's `drive.answer` row
carries a reason naming the clause. **So is a file the writer's brief listed as a reuse
candidate**: when every asked file holds a candidate under the reuse section of the writer brief
written for this start (`listed_reuse`, at `_filed_returns.task_brief_path` keyed by the task's
`startedAt` - the brief the asking session was handed), the drive answers `widen` itself, the
reason naming the candidates and the brief. The section is read back by `_filed_returns`'
`reuse_listed`, the same module whose `REUSE_TITLE` and `reuse_row` `audit-lookup.py` writes it
with, never recomputed - so a later tree cannot widen a file the writer was not shown, and a brief
of an earlier start is another file and is not read. One asked file no candidate listed parks the
request as before, and so does one listed file under `REUSE_WIDEN_NEVER` - `plugins/audit/hooks/`,
`.claude/` and `tests/`, tested by `never_reuse_widened`: the widen exists so a writer can call an
existing helper, which never needs a guard or a suite opened for editing, while a one-word name
match lists files there as readily as anywhere. The parked question then carries
`REUSE_WIDEN_NEVER_SAID`, naming the files kept out and why. The resume spends no writer round:
`resume_writer` hands a `FREE_RESUME_KINDS` kind out as round 0, as a review's sendback is, so
the rounds of `MAX_RESUME_ROUNDS` stay for the reds they budget. A request is still offered only
while a round is left; with none left it is not offered - it is noted on the task, and the round
is settled as it stands: its declined clauses are clause gaps, asked as the plain
`clauses-uncovered`. The `wsr` cases in
`tests/test_drive_phase.py` drive the asked and the named paths, with a driver that does not
read the request as the twin that files the round undelivered; the `wrw` cases drive the listed path, an
unlisted file beside a listed one, an earlier start's brief, and the cap.

**The writer path leaves the fix leg to the task gate.** `writer_prove` asks for
`red --fix-by-gate` (`red_args`' `fix_by_gate`, which the first proof never sets) - but for a proof
made beside the gate under `auto`, which makes its own fix leg (below) - so the held proof
made the baseline and the task's run only, and keeps the helper's `fixLegOwes` - the task run's
collected count and each file a sweep graded red - beside it. `file_writer_return` files it bound
to the green run the return is filed over - the run `held_run` reads, read back from the ledger -
and only when that run still holds for the tree being filed, asked at the filing rather than at
the gate (`held_green_moved`): the gate resolves to what the run measured (`stored_green`, which
reads no bytes), and the declared files as they stand match the digest the run recorded of them
(`testedState.scopeDigest`, through `_verdict_binding.digest_binding`, the committer's own
comparison). The helper runs for minutes after the gate, so an implementation edited in that
window is exactly what the second question sees; a run that does not hold is noted spent
(`spend_run`) and the gate measured again before anything binds (`regate_moved_green`), a red re-gate
filing nothing - `fbm1`-`fbm3` hold each arm, `fbm4` the twin that binds the held run untouched.
That re-measure is asked of every filing, before the proof's status is read, not only of one
binding a fix leg: a review send-back (`sendback_dispatch`) spends no run, and `stored_green`
reads no bytes, so a fix round over a could-not-prove or self-fix-leg proof would otherwise be
filed over round 1's green and refused at the close on `scopeDigest` - `tr7` drives that path to
a commit over a second gate run. The declared list it compares is the plan's as it stands
(`plan_task`), not the caller's copy: a follower a red gate owed widens the task before the green
run, so a copy read before the widening would re-gate a run that read exactly the files declared.
Past that, the run must hold a step of the proof's own command (`writer_test_text`, matched
verbatim or by the digest a row keeps for an unpublished command: `proof_steps`) that passed with
a verdict, unmuted, over at least the task run's collected count, and the run's recorded coverage
names each test file the proof was made over (`gate_binding`, `step_standing`). That is the
helper's own fix check (`fix_problem`) asked of the gate's step, so a red case gone missing does
not bind. The step's count is its runner's own (`ran`), or for the selftest sweep, which reports
none, the total the sweep's summary printed (`step_count`, off the step's
`_evidence_io.SWEEP_CASES_KEY`); a house suite run directly reports no count and leaves it
unbound. Where the task run's sweep graded files red over more than one swept file, each of those
files must carry its own printed count on the step (`_evidence_io.sweep_file_cases`), no lower
than the task run's for it - the sweep's total spans every file it swept, so one file's missing
case would hide behind the others' - and a file whose count was never printed is unknown and
leaves it unbound. The `fbg17`-`fbg20` cases hold the sweep's binding in both directions, each
refusal read for its own reason. The step may also run the proof's command in another shape
`proof_steps` names: JOINED, the command and the affected suites run as one call, its step named
for the command followed by the affected steps (`_evidence_io.step_parts` reads the head) with only
the union's digest kept; or BARE, the plan's recorded spelling with its `{paths}` word taken out
(`_affected_tests.is_bare_entry`), when the proof's command is that spelling over a list of paths
(`_affected_tests.entry_paths`) - a plan recording no spelling of its own has no bare form. Such a
step's total spans suites the proof never ran, so it stands only file by file
(`_file_counts_standing`), with no one-file shortcut: over the paths the proof's command hands the
spelling, which must name each test file the proof was made over (`spelled_proof_paths`), a file
graded red needs its own printed count no lower than the task run's, any other a printed count,
and with no file graded red one path needs a count no lower than the collected - several refuse,
since the collected count is no one file's. Paths meet under one key,
`_evidence_io.sweep_path_key`, and only as equal: a suffix match would alias two files of one name
in different directories. `fbj1`-`fbj9`, `fbb1`-`fbb5` and `fbk1`-`fbk2` hold both shapes, each
refusal and the key. The held green is usually a repeat: on the writer path the gate
ran in the background and the drive's own ask after it repeated that verdict, so the held row
measured nothing, its steps are copies marked as such, and it records no coverage or HEAD. So
every reading above is taken off the run that measured it (`held_and_measured`, through
`_evidence_io.measured_row`), both rows must be green, and that run's recorded HEAD must be the
one the proof was made at (`_evidence_io.same_head`). A repeat whose source the ledger no longer
holds binds nothing, and a part-reused row is its own measured row, so a step it copied stays
refused. `fbr1`-`fbr5` hold the binding and each refusal over rows, and `fbr6` builds the repeat
through the real `run-test-gate.py` recorded twice. The measured run's id goes to
`redFirst.fixLegRunId` and a clause saying what the run showed to the basis - naming the held
repeat too, when there was one; the block carries no
`implementationDigest`, since no fix run of it read the implementation (`writer_prove` puts none
on it, and the filing drops one a held block still carries). Any other run has the helper make
the fix leg after all (`fix_leg_proof`, `red` without the flag), and that proof is held and filed
whatever it says, its basis naming why the gate could not stand for the leg: a fix leg that
could not prove files as `could-not-prove`, the way a first proof that could not prove always
did, and only a helper that gave no block or refused goes back to the writer (`red_refused`).
Because such a proof read no implementation file, `tree_since_proof` does not count one that
moved as its drift (`by_gate_proof`); the bound run's digest check above is where that edit is
read. The `fbg` cases hold the ask, the binding, each fallback
and both directions of the drift reading; `wi7` drives the bound path end to end, over a suite
printing what pytest prints, where `wi4`'s house suite takes the fallback.

**Under `auto` the proof runs beside the task gate, not ahead of it.** The proof and the gate share
no file - the helper resets a throwaway tree of its own to HEAD, the gate runs in the task's tree -
so the step after a writer round may launch both at once: `writer_settle` asks `proof_step`, which
launches the gate with the proof as its second `run:` line, both under one launch token
(`launch_beside`, the verb `drive-phase.py prove-beside`), when `beside_due` allows it. Without
that, the proof still runs ahead of the gate, but never inside `next` (*the proof alone in the
background*, below). `beside_due` allows it only
where nothing but the schedule moves:
a serial step under `auto`, a proof the helper would run (`proof_owed`), a command that fits
beside the gate, and every step `advance` takes between this one and the launch quiet - no stale
brief, no launch marked, no green or red stored for the start, no base measurement pending, and
the writer's answer reading whole (`answer_reading`, which decides nothing). A decision any of
those would ask is then asked after the proof, as before. Under `auto`, a proof the helper will
make that stays ahead of the gate for any of these reasons - the cores below included - says
which, on the step's did-line and in one `redfirst.ahead` journal row holding the task and the
reason (`beside_reading` finds it, `proof_ahead` writes both), because the did-line is the step's
output and nothing keeps it: a measurement of a run could see a proof ahead of its gate and not
why. A proof launched beside the gate and then launched alone says so the same way, once,
from the step that makes it (`proof_step`): one its child left (a run at one job that ended
other than `proved` or `not-attempted`), one whose child never started, and one whose child is
gone without its result (that one's line is the step's warning). Under `next` the proof's place ahead is the schedule itself, and nothing is written. The
`rfa1` cases hold the measured shape - a sweep over a staged suite, under a full gate and under a
narrow selected gate, both due in the background - each writing exactly one row, and the twin
over an unstaged suite going beside and writing none; `rfa3` the three proofs launched alone
after a launch, one row each and none from the child. The child (`prove_beside`) makes the
proof as `prove_and_hold` does, through `proof_reading`, decides nothing, and writes its outcome
on a mark kept on the writer's hand-out beside the proof it holds (`keep_beside`); it asks the helper for the fix leg
itself (`writer_prove` without `by_gate`), since beside the gate that leg costs no wall time, and
a fix leg left to the gate is what the filing has to make after the gate whenever the gate's run
cannot stand for it (`fix_leg_proof`). That was the second proof the measured runs made after a
green gate that had mutated nothing - the fix leg the run could not be bound to, which ran
none of the proof's command in a shape `proof_steps` reads, or repeated another run's
measurement. On the serial schedule the proof makes that leg up front when the task's gate can
predictably never stand for it (`gate_may_bind`): no step of the gate is the proof's command, the
command joined with the affected suites, or the plan's bare recorded spelling, read off the plan
alone, and the step says so. What only a run shows - a step that repeated another run's
measurement - is still read after the gate, and the fix leg is made then. A held proof over a tree
that did not move is not made again (`proof_held`, read by `proof_owed` and `proof_reading`) when
it is `proved` or `not-attempted`, or a `could-not-prove` that recorded what `tree_since_proof`
compares - the test files' digest, and the implementation's when it made its own fix leg. A
`could-not-prove` from `writer_prove`'s no-command arm records neither, so a suite written since at
the same HEAD reads as no drift, and that block is proved again. `auto_run` stops the gate when the proof does not hold: the dispatch names the
proof's run under `halts`, and a halting run that exits non-zero tears every other child's
process group down, so the gate's run ends with no verdict - `run-test-gate.py` records a stop
during its steps as `cancelled`, and one before its first step as nothing. The next step reads the
mark before anything else (`proof_step`): a proof that did not hold spends the gate's launch, so
no row of that run is read back for the task, and asks `red_refused` over the child's own
sentence - the decision a proof made ahead of the gate asks. A gate run that ended first, and so recorded
before the proof refused, is also marked spent on the start under the launch's token
(`spend_beside_gate`, `SPENT_MARK`), so `held_run` never holds it as the task's verdict. A proof
that held is found held over the same tree, so nothing runs again. A proof the step makes after a
launch - one the child left, or one whose child never started - and that does not hold spends the
gate the same way before its decision, because the launch is keyed by the task rather than by the
writer round: left standing, the gate step after the writer's fix would read back a run made over
the tree the refusal sent back. That spend is read off the launch, not the mark - the step drops the
mark before it proves, so a drive killed during that proof leaves a launch with no mark, and the
retry's refusal spends it all the same. A mark with no outcome is read
by what the child wrote on it when it started (`started`, its `pid`). A child still alive is waited
on (`beside_wait`), the mark and the gate's launch kept. A child that started and is gone ended
before it wrote an outcome, and its exit halted the gate as a refusal's does: the gate is spent the
same way, the proof is made in that step, and the next step launches the gate afresh. A mark the
child never started on - a decision taken before `auto_run` began the runs - spends nothing while
the proof holds: it is launched alone and the gate's launch is left for the gate step. Under `next` the main loop starts the runs and nothing could
stop the gate's, so the proof stays ahead of the launch there. THE CORES ARE CAPPED BY
ADMISSION (`beside_fits`), on what each command's program and flags show (`command_pools`,
`pool_runner`). Never on a CI runner, where the gate's sweep takes every core. The proof's own
command is read as it would run beside the gate (`one_job_proof`): a selftest sweep is capped at
one job (`one_job`, `--jobs 1`), which starts one child at a time and so is no pool - but only over
suites with no `STAGES` table. The helper cuts a sweep to the blocks holding the task's new cases
only when the sweep names suites and nothing else, so `--jobs 1` would have it run a staged suite
whole. A sweep naming one is therefore never capped: the drive asks the helper's own
`_suite_command.narrow_command` what it will run (`proof_cut`, over the helper's own inputs: the
tree it is handed, the task's entries prefixed with the project's place under the checkout
(`project_offset`, `checkout_task`), each declared directory as the files git lists in it
(`red_split`), and those files' working-tree text and HEAD's), and when that is the suites cut
to their blocks - one process per suite, the shape the fix leg below already goes beside in - the
sweep is handed over as it is and the cut command is what admission reads. A staged sweep the
helper would run whole stays ahead of the gate at its own width, and the step says why, the
helper's own reason included. A suite with no table the helper runs whole anyway, so the cap
costs it nothing. Never for a proof whose
command starts a pool a runner is known to start - pytest-xdist, jest or vitest without their
one-process flag, mocha's `--parallel`, `node --test`, `go test` and `cargo test` without theirs,
and the sweep at any other width. THE CAP MAY COST TIME, NEVER THE VERDICT: a proof whose command the cap changed (`one_job`
rewrote its argv) that ends other than `proved` or `not-attempted` - the helper sizing its deadline off recorded costs and
starting no run, or a leg timing out - is not held, the child exits clean so the gate runs on, and
the next step makes the proof at the command's own width (`proof_outcome`'s `left`). A command
with no sweep in it is one the cap leaves as it is, so it already ran at its own width: its
`could-not-prove` is held as the step would hold it, under the same re-proof check, and never made
a second time over the same argv. Never beside a gate one of whose resolved commands starts such a
pool other than the sweep. The sweep is the gate's assumed width - every core but two on a
workstation - and admission counts those idle cores as holding the `PROOF_WIDTH`
processes the helper runs at once (its baseline and task legs together, then the fix leg). That
width holds for the gate a proof goes beside because the drive launches that gate with
`--share-cores` (`launch_gate`, `with_shared_cores`): it carries no unattended mark
(`run-test-gate.py`, above), which would have a runner reading it - this repository's sweep does -
take every core as well. A gate launched with no proof beside it carries the mark, and so does a
beside launch printed again alone - relaunched, or reprinted as the `run:` line of the wait a gate
step prints (`gate_wait_said`), which the step reaches only with no proof child running - since
both drop the flag; `pb15` reads each command through the gate's own parser and mark, both ways,
and `pb16` asks `auto_answer` about that reprint after a beside launch. What
is not checked: a command of a shape `pool_runner` does not know is taken as one process per
leg, and a gate command of such a shape as leaving the cores the sweep leaves. A configuration
file that turns a pool on, a suite that starts processes of its own, and the suites the gate's
runner joins at run time are not read. The `pb` cases hold the schedule, the refusal over a gate
run that ended first, a held `could-not-prove` with and without its digests (over the real drift
reading), a child never started, alive and gone, the halt in both directions, the cap - a real
derived sweep through the real cap, its staged twin, a capped proof left to the step and an uncapped one held, and a
left proof refused in the step spending the gate, with its mark and without - and the serial fix leg made up front.

**The proof alone in the background.** A proof that runs the helper is never made inside
`next`, beside the gate or not. Where it cannot go beside the gate - under `next`, in a wave
member's tree, over a staged sweep the helper runs whole, or any reason `beside_reading` names -
`prove_and_hold` launches it alone (`launch_alone`): a `dispatch-proof` step whose one `run:`
line is the same child, `drive-phase.py prove-beside`, under a mark of its own on the writer's
hand-out (`ALONE_FIELD`, naming the token, the writer round, when it was asked and the member's
tree), and `next` returns at once. The child (`prove_alone`) makes the proof as the step made
it - at the command's own width, its fix leg left to the gate where the gate may stand for it -
holds it, and marks itself done with its outcome and did-lines; it decides nothing. The step
after its exit folds the mark (`alone_step`): a held proof is taken as this round's proof, as one
made in the step was, its proof stage queued on that step; a refusal asks exactly the
`red_refused` decision a proof made in the step asked, and its mark is kept, `folded`, for the
rest of that writer round at the same HEAD, so each later step asks the same decision without a
second child and an answer given to it meets it (`answer_meets`); every answer to it starts
another round or blocks the task, and a new round's seq drops the mark (`alone_mark`). A child still running, or one never
started, is a `wait-proof` step `auto` polls, its `run:` line printed again (in the plain print
too while nothing marked it started); one that started and is gone without an outcome is warned
of and launched again under a new token; a mark of an older writer round is dropped unread.
`proof_step` reads an alone mark before anything else, so nothing is launched beside the gate
while one is out, and `advance` folds one right after the round's settle, so a proof launched by
the filing or a set-aside is folded before anything reads the proof - a set-aside whose proof
went to the background notes the gate's rerun on the start first (`ask_rerun`), so the gate the
advance reaches measures the set-aside tree afresh. A proof with no command to run starts no
process and is answered in the step. The fix leg the filing makes after the gate when the gate
cannot stand for it (`fix_leg_proof`) and the re-proof after the drive's own act moved a locked
test (`relock_moved_proof`) still run in the step. The `pba` cases hold the launch, the waits, the
relaunch, the fold both ways, the older round, the beside launch held back, the member's tree,
the fold in `advance`, the set-aside's rerun and the kept refusal.

**A fix leg the proof left to the gate runs beside the gate, too.** A proof made ahead of the gate
- a staged suite's sweep above that the helper runs whole, or any command that does not fit - leaves
its fix leg to the gate, and whether the gate's run can stand for that leg is
known only once it has run (`gate_binding`: a step that repeated another run's measurement
cannot), so the leg used to be made after the gate, on the critical path. The held proof now keeps
the command the helper's own runs were made with (`RAN_FIELD`, the payload's `run.argv`: the
declared command, or the blocks it was cut to), and under `auto` a gate launched while such a
proof is held (`chosen_task_gate`) goes out with the fix leg as its second `run:` line
(`launch_fix_beside`, the verb `drive-phase.py fix-leg-beside`) when that command fits beside the
gate by the same admission as a proof (`fix_beside_due`, `beside_fits`): a staged suite cut to a
block is one process. The child asks the helper exactly what `fix_leg_proof` asks it -
`writer_prove` without `by_gate`, whose baseline and task legs the helper replays from its leg
store - keeps the answer on the writer's hand-out (`FIX_BESIDE_FIELD`), halts nothing and decides
nothing. The answer is read only where `fix_leg_proof` would have asked the helper, and only when
it is a block taken over this very tree - HEAD, the test files the held proof locked, and the
implementation it read (`fix_made_beside`); a refusal, a child that never finished, or a tree
that moved since is dropped and the helper asked at the filing, as before. A gate run that stands
for the leg binds the filing exactly as it would have with nothing beside it, and the answer is
dropped unread - so no verdict moves, only when the leg ran. A leg whose command does not fit
stays with the gate and says why in the same journal row. A round already filed owes the leg
nothing - the filing bound it to the gate it was filed over or made it (`fix_leg_proof`) - so a
later gate of that round, the one integration re-runs, runs alone (`round_filed`: the writer's
record for the start filed after the newest writer dispatch was handed out). It is read off the
dispatch, not the proof: a send-back keeps the held proof, and a by-gate proof reads no
implementation, so an implementation-only fix round makes no new one; that round's dispatch is
handed out after the filing, so it reads unfiled and its leg still goes beside. `rfa2` holds the schedule and
the filing that asks the helper nothing after the gate's run, `rfa2t` the twin over a sweep's
pool, `rfa2m` a leg taken over an implementation that moved since, `rfa2f` a filed round
re-gating alone and `rfa2s` its send-back twin keeping the older proof; `rfa4` a narrow selected
gate over a staged suite whose proof goes beside it cut to its block, and the twins the helper
runs whole, each kept ahead - `rfa4t` a case outside every block, `rfa4n` a project nested under
its checkout, `rfa4d` a declared test directory.

**Under `auto` the task reviewer runs beside the task gate, too.** A reviewer due for a writer
round reads the return the drive filed and the tree the gate measures, and the gate reads nothing
the reviewer writes, so the two need not run in series. When the held red-first makes a reviewer
due (`reviewer_due` over the held block: anything but `proved` under every key, and a `proved`
block too under `always`, or under `signals` when `signals_fired` names a signal, so a round
proved under `always` is filed ahead of its gate with its reviewer beside it) or a send-back
owes the review again (`REVIEW_SENT_BACK`), the round is filed ahead of its gate
(`files_before_gate`, which `file_writer_return` is told with `gate=False`: a green held over a
tree the round moved is spent, not measured there), since the reviewer's brief carries that
return; never for a proof whose fix leg is the gate's, whose filing binds the green run. The gate
step then hands the reviewer out as `dispatch` does and launches the gate with the reviewer as its
second `run:` line under one token (`launch_review_beside`, the verb `drive-phase.py
review-beside`), where `review_beside_due` allows it - the proof's conditions: a serial step under
`auto`, no launch marked, no red stored, no base pending, and a gate that runs something. A proof
already running beside the gate gets there from its child: once `prove_beside` holds a proof that
makes the reviewer due (`review_owed_by_proof`), `review_after_proof` files the return, hands the
reviewer out, marks the gate's launch with it and runs it, the gate still running, and exits
non-zero on a send-back, or on a session that left no return the drive can read (what it said is
unknown, so the gate beside it does not run on), exactly as `review-beside` does; anything that does not go through is left
to the next step, which files and reviews in order. That filing is made while the gate's launch is
out, and the gate may already have ended: it names the run carrying the launch's token as the run it
is filed over, green or red (`filed_over_run`), so the record outdates no run that measured the
filed tree and a red still stands; a ledger it cannot read files nothing. The window between that
read and `file-return`'s own read of the task's newest run is not closed - a run landing inside it
is outdated, and the next step gates the tree again. The reviewer's brief is written for a
reviewer beside the gate (`brief_args` passes `audit-lookup.py brief --beside-gate`, whose
`BESIDE_GATE_LINES` stand where the recorded gate run would): it says the gate is measuring this
tree, that its verdict is deliberately not an input and its absence no ground for `cannot-tell` -
which would send the task back and stop the very gate - and names no earlier run, since one taken
over a tree the round replaced would read as this round's. The brief file itself says so, not only
the prompt built from it. The
child runs the session and judges the return it left through the `sendback` point's own arm
(`review_sends_back`), over the findings as `submit` files them (`floor_contradicted_clause`, so a
`low` naming a contradicted clause halts the gate as the `med` it is filed as); it files and decides nothing, and exits non-zero only for a send-back, which
`auto_run`'s `halts` reads as the order to tear the gate's run down. The next step files the review
as any reviewer's, and `stop_gate_for_review` spends a run that ended with no verdict - a
`cancelled` row, or none when it was stopped before its first step and `auto` marked the run
ended or its recorded pid is dead (`gate_run_ended`; a run with no row that may still be going is
left alone) - as stopped: the launch is spent, so no row of that run is read back as the task's evidence, and a `gate.stopped` journal row
holds the task, the run when it recorded one (`runId`) and why (`reason`) - no verdict. The send-back then goes out, and the fix
round is filed and gated once, its re-review beside it. A run that ended in a verdict is read back
as it always was, so a review that finished before a gate that then went red leaves the red to
decide; a clean review stops nothing, and the task waits for the gate. The `rbs` cases hold each
direction. Under `next` the reviewer stays after the gate, for the proof's reason; so does a wave
member's, whose gate step first brings the member's tree to the phase head and refreshes its records
(`advance_member`, `refresh_member_records`) - steps a launch beside the reviewer would skip.

### `plugins/audit/scripts/governance/propose-gates.py`
A plan proposal that reads what previous runs in THIS repository actually ran and what they
caught, instead of the tree alone — the waste `/audit:init`'s recon step pays everywhere except
a repository with no history, where reading the tree is the right first guess. Folds
`_evidence_io.command_tally` (the same tally `_doctor_trail.check_gate_patterns` reads) into one
of four claims per candidate command: `tree` (nothing has ever run under that exact spelling —
the confident failure mode this exists against: a repo with no recorded run must say so, not
propose in silence), `insufficient` (some history, thinner than `_evidence_io.MIN_HISTORY_RUNS`
supports a verdict from), `never-failed` (past the floor, no failure — a candidate for removal)
or `catches-things` (past the floor, has failed — a candidate for every plan). `historyAvailable`
is the repo-wide flag stated once rather than left for a reader to re-derive from every entry,
but the basis is still per-command: a candidate this repo has never run under any spelling reads
`tree` even in a project full of history for other commands. Read-only, exit 0/2. An entry point
that reaches `_evidence_io` and nothing else. `--selftest`.

### `plugins/audit/scripts/governance/record-risk-confirmation.py`
`record-risk-confirmation.py <manifest> <phaseId> --confirm-high-risk "<their words>"` —
**the human's answer to `reference/execute-task.md` step 4a, given before the run instead of during it.**
`--project` names the directory holding `.claude/` and the journal, `--json` prints the answer.
Exit 0 recorded, 1 NOT recorded (the journal is off, the append did not land, or the command ran
inside a runner-started session - `_journal_io.owner_only_refusal`), 2 usage — including a phase
with no open high-risk task. The row is owner evidence (`_journal_io.OWNER_EVIDENCE`): written as
actor kind `owner` under this command's via, refused by the journal to every other writer, and
read by the drive (`confirmed_in_advance`) only through `_journal_io.owner_row`.
`record-risk-confirmation.py <manifest> [<phaseId>] --reaffirm` is the owner's command for the rows
written before owner evidence carried its kind, which no reader honours: it lists each
(`_journal_io.kindless_owner_row`) and writes one owner row per task a row still covers - open,
high-risk, not re-opened or confirmed since - in the row's own words, naming it under `parent`.
The drive's high-risk stop names this command when such a row exists for the task it stops on.

**The gap it closes, and it is a reported one.** Step 4a stops and asks a human before a
`risk: "high"` task's commit, always. An operator running the pipeline unattended has nobody to
ask: asking parks the run for hours, so the run instruction itself gets treated as the
confirmation and the report says so afterwards. The rule as written offers a stall or a quiet
override, and a quiet override of a safety rule is the worse of the two. The third option is to
let the answer be given **early and recorded** — `always ask` stays true, and the trail says who
answered and in what words.

**What makes it safe rather than merely convenient is the bounding, and the bounding is here.**
`covered_tasks()` computes the set the answer may cover — *the phase the operator named*, *risk
`high`*, *open work only* — from the manifest as it stands at that moment, and the `risk.confirmed`
row records those ids. A confirmation phrased as a condition ("any high-risk task in this phase")
would go on answering for work that did not exist when it was given, which is not an answer: it is
the rule deleted with a flag left where the rule used to be. So a task that becomes high-risk
afterwards — retargeted, or added mid-run — is absent from the list and is unanswered, and step 4a
stops and asks for it exactly as before. A phase with no open high-risk task is **refused**, not
recorded as an empty row, because a confirmation with no subject is a standing permission.

**It fails loud, which is the opposite of `close-phase.record_row`'s contract and deliberately
so.** There the merge had already happened and a failed append must not report it as not having
happened; here the row *is* the whole deliverable, so `journal.enabled: false` and a failed append
are both exit 1 saying the confirmation was NOT recorded — the run then has no pre-given answer and
goes back to asking per task.

**What no mechanism here does:** gate the commit. Nothing refuses a commit of a high-risk task
missing from the list; the orchestrator obeying step 4a is what does that, and step 4a says so in
its own sentence. This command bounds what may be **claimed** and leaves a row a reader holds the
claim against afterwards (`audit-journal.py show --target <phaseId>`).
**Those three fields now live in `_tree_stamp.py`, not here.** They were written for this file and
are still what this file records; what moved them down is that the same fingerprint is needed for a
claim carried in *prose*, and a second expression of "which tree was this" would **be** a second
tree identity. The module holds `porcelain()`, `HEAD_BASIS`, `scope_digest()`, `dirty_digest()` and
`tested_state()` unchanged. An entry point reaching another entry point is the `KNOWN_LAYER_DEBT`
shape that table exists to keep rare, which is why the shared half came down into `_tree_stamp` rather than the
new command reaching up.

### `plugins/audit/scripts/governance/_verdict_binding.py`
Whether a recorded gate verdict binds the declared work as it stands now - one answer for every
writer that stands on one. `commit-task-work.py` commits a task's work only under a green run of
the gate that measures it; `audit-task.py signoff` records a `passed` sign-off only under a green
run of the phase's gate (a group's carrier, over every member's files); `audit-task.py done` and
`close-phase.py` close a task or land a phase only while its newest verdict still holds. A second implementation
of the rule in the sign-off verb had fewer arms than the task commit's: it graded a repeated
verdict by the repeat's own empty stamp and refused it on an unchanged tree, compared a digest the
recorder took with its own writes left out against one taken with them in, and accepted an
`empty-gate` row under a gate that had since gained entries. So the rule moved here, to the
first layer above `_evidence_io` (the ledger) and `_tree_stamp` (the digest), which are peers and
cannot hold it. `binding()` takes the subject's ids, the gate entries that measure it and their
source, its declared files and the caller's own sentences, and answers `bound`, `no-gate` or
`refused` with a sentence naming the run: the newest row for the subject, read from the ledger
and the records the plan holds as one entry per run (`subject_runs`, over `plan_records` unless
the caller hands the branch's), never the plan's
pointer; a repeat graded through `reusedFrom` against the run it copied - found as a ledger row or
as the `repeatedRun` the repeat's record carries, which holds every field this grades (the steps'
names and the count dropped, `gateSource`, `gateDigest`, `leftToPhaseGate`, and the tested
state's `scopeDigest` and `scopeListDigest`), and refused when neither place holds it
(`ctw64`, `ctw64b`, `ctw64c` in `tests/test_commit_task_work.py`) - while a `part-reused` row binds as measured and its
sentence names the steps it copied and their run (`repeated_clause()`); a row listing declared
entries under `leftToPhaseGate` (`_evidence_io.left_to_phase_gate_names`) compared against the
declaration less those entries, so it binds one step short for that reason and for no other
(`vb38`, `vb39`) - and only while the phase gate, read at the bind (`phase_gate`), still holds each of
them: an entry it dropped since is a mismatch naming it (`vb39b`, `vb39c`); a gate changed after the run; a red nothing
retired; an unparseable line that could be the subject's; the digest with the recorder's paths
left out on both sides. Every refusal carries the `arm` that produced it, and a close reads the
arm rather than the sentence: `close_refusal()` refuses a close on every arm in
`CLOSE_REFUSING_ARMS`, whose comments give each arm's reason - every refusing arm except no run
recorded and an `empty-gate` answer, where there is no measurement to vouch for and the sign-off
recorded why. `group_of()` answers which run grades a phase signed off in a group: the carrier's,
over every member's files; `member_red()` refuses a member whose own rows hold a red newer than
that run. `binding()` takes the ledger as `ledger_texts()`-shaped sources and the
tree to digest, so a landing reads the head it would merge rather than whatever tree `--project`
names - `rows_of()` is the union of two copies of one ledger by row identity, and an unreadable
source is unreadable, never no run. A sign-off recorded with `--no-evidence-reason` is honoured
by `close_refusal()`: the `STALE_GREEN_ARMS` do not refuse, and a red refuses only when recorded
after the sign-off's `phase.verdict` journal row (`signoff_moment()`), or always when that row
cannot be found. The way past a refusal is `--override-verdict`, journaled as
`audit.verdict.close-overridden` naming the run and the reason, and refused when the journal is
off or the row will not write. The digest reads
the declared files' content and nothing wider: a gate row records no content digest of undeclared
paths, which is the stamp's `content` field alone. `declared_digest_of()` is that digest's
arithmetic handed out as a function of a file list - the recorder's paths left out, under the
tree named - and is THE ONE reading a writer's claim record is taken and asked with: the drive
stamping a return, `file-return` taking one a return did not carry, and the close and the commit
asking a record's own files. Its cases are `tests/test__verdict_binding.py`.

It also holds the one code identity, the answer to "do two commits or trees hold the same code":
`code_key` (a commit through `_tree_stamp.commit_digest`, a live tree through `content_digest`,
both with `_evidence_io.recorded_paths` left out, so a commit and a clean checkout of it get one
key; `None` with the reason when the content is unestablished, which `same_code_key` never reads
as equal), `code_moved` (`same`, `moved` or `unestablished` between two commits, from one
`git diff --name-only`, each path spelled the plan's way through `hooks/_config.py`'s
`checkout_top`/`git_to_plan` and optionally narrowed to a declared scope), and `same_tree`, the
whole-tree identity for a reader of the committed plan such as CI, where a record-only commit is a
move. `run-test-gate.py`'s `reuse_identity` takes its content through `code_key`, and the drive's
base measurement and records-red reading ask `code_moved` and `recorded_path`. The limit they
share: a check that reads the plan while its command names no recorder path is not re-measured
by a record-only change; `grades_left_out` is the escape.

### `plugins/audit/scripts/governance/_trail_audit.py`
Whether the audit trail is complete, computed by reading the plan against the journal rather
than remembered by the writer that was meant to append a row. The plan holds the newest copy of
each event and the journal row is the copy that survives its replacement, so an event the plan
holds with no row is one the trail cannot show. `trail_gaps(bodies, rows, since)` takes plan
documents or phase shards and the journal's rows and matches each event by its own key: a
`sessions[]` entry by its `sessionId` against a `session.ran` row's `session`, or, for an
outcome with no session id, by its `record` path (repo-relative in the plan and, as the session
writer logs it, in the row too; an absolute row path ending in the plan's also matches); a
gate run id the plan holds - a timing stage's, `lastRun`'s, a phase's `fullGateRuns[]`,
`meta.lastFullRun` - against a row of a gate run's action (`GATE_ACTIONS`: `_evidence_io`'s
moved-pointer actions, `full.run` and `base.run`) with that `runId`; `phase.ci` against a `phase.ci` row with
its `runId`; the held `drive.stop` and `drive.answer` against a row of that action on that phase
recording the same decision - a stop's `decision` and `subject`, an answer's `word` - with a `ts`
no earlier than the held `at` (never `ts` equal to `at`: the held `at` is stamped before the write
that appends the row, and the row carries no `at`; nor the stop's `basis` or answer's `reason`,
which the journal clips); a `writerClaim` against its `task.writerClaim` row by start and round
(`_filed_returns.record_row`, the one reader of that row). The answer is `gaps`, `before` (the
gaps older than `since`, the plan's `meta.trailSince`, which the plan does not claim complete),
`looked` (the events read, by kind) and `basis`: `LOOKED_AT_NOTHING` when the plan held no event,
so an empty answer is never read as a complete trail. A gap whose event carries no time is never
put in `before`. `plan_trail` is the grading `/audit:doctor`'s
`trail complete` row and `audit-status.py --fail-on trail-gap` share: it reads `since` off the
plan, and a plan recording none gets every gap in `before`; `before_line` and `TRAIL_OFF` are the
sentences both print. It sits in `usage_ledger`'s layer because its deepest edge, `_evidence_io`, is one
layer down. Its cases are `tests/test__trail_audit.py`, whose fixture rows are built from the
writers' own action constants.

`trail_cost(rows, phase)` is a phase's session cost off the journal's rows: every `session.ran`
row naming the phase (the phase reviewer and validation sessions among them), one of its tasks,
or a session one of its tasks holds, ordered by the moment each `ts` names and summed through `_usage_core._session_sum`.
It answers `{cost, recorded, sessions, unknown, basis}`; `cost` is None when a session's last row
holds none, when a session the plan holds has no row, or when none is recorded, with `recorded`
the sum of what is known. `/audit:usage --by phase` prints it as the `session record` column,
beside the token-priced cost and over the whole phase whatever the window or filters.
`journal_rows` is the one read of this manifest's journal that it and `placed_for` use.

The same records place spend the meter left `unattributed`. `session_subjects(bodies, rows)` maps
a session id to `(phaseId, taskId)` off the tasks' `sessions[]` and the `session.ran` rows,
leaving out a session claimed by more than one place and a row naming no task or phase of the
plan. `claimed_sessions` is the map before that single-place filter, `{sessionId: set of places}`;
`audit-usage.py --place-sessions` reads it so a session claimed twice is named rather than placed.
`placed_rows` puts that place, with attribution `session`, on a copy of each unattributed
ledger row, and `placed_for` does both for one plan on disk, reading the journal kept for that
manifest. The ledger itself is not rewritten. `_usage_load` and `audit-usage.py` call it before
anything is filtered or summed.

### `plugins/audit/scripts/governance/_step_clock.py`
Where a `next` call's own time goes, and what a task waited on between calls.

A task's stages came from records other processes wrote - a session's result, a gate run's ledger
row, the commit verb's runs - so the drive's own work after a writer returned, and the time a task
sat while the drive served a sibling, read as unattributed. The clock is **in-process and writes
once per call**: `begin_call` starts it on the call's context; `region`, or the `timed(kind)`
decorator on a drive function, times one step - `integrate_member` (`integrate`),
`file_writer_return` (`claim`), the reviewer's judging (`judge`), `decision` and `write_explain`
(`explain`), `ci_run` (`ciPoll`) - and nested steps subtract from the step around them, so each
row holds its own time. `elsewhere` marks the functions whose time another record gives - the
recorded gate run, the red-first proof, the commit verb, the base run: they take their time out of
the step around them and leave no row. `end_call` closes the call's envelope (`drive`, the call's
time no step claimed, carrying the call's start, the step it printed and a wave's members) and
appends every row to `<state dir>/steps/<phase>.steps.jsonl` (`log_dir`) in one write - outside the
drive's working directory, whose presence reads as a run in flight. No process is started and
nothing is committed.

**A step reaches the task through the write the close already makes.** `close_task` cuts the
call's envelope (`cut`) and asks `task_stages` for the task: its own rows, each `decision` stop
about it from the journal's stop row to its answer, `queued` time - the parts of its window no
stage of its own covers while the drive was in a call about another subject, or after one while
the main loop ran the step it printed, the reason naming the sibling or the wave barrier - and a
wave call's time as shared `drive`. Each is cut against every stage the task holds and against the
ones before it, so the record stays a sum of disjoint time; the close carries them through
`--stage`. A gap after a call about the task itself stays unattributed: the log cannot say what the
main loop did then. The log is local state: one that cannot be read is said on the did-line, a missing one
gives no stage, and either way that time stays unattributed, never zero. Its cases are `tests/test__step_clock.py`.

### `plugins/audit/scripts/governance/_wave.py`
Which ready tasks may run together, and what an overlap between two is.

Pure functions over task dicts (`id`, `files`, `outputs`), so the driver's wave step, the
integration step and the tests ask one rule. `select(tasks, width)` takes the ready tasks in the
order the caller wants them run and adds each one that fits the width and whose declared paths are
disjoint from those already chosen - both halves a task writes through, its `files` and its
`outputs` patterns graded by `_task_outputs.honoured`, so two tasks with disjoint `files` whose
patterns reach one path are not one wave, and a pattern the rule refuses covers nothing here
either; it returns the wave and, for every task left out, why (`width`, `overlap` with whom,
or `undeclared`). **A task declaring no files runs alone**: the declaration is the only proof of
disjointness, and none was given. A width that is not an integer of at least 1 is a `ValueError`,
because `"auto"` is the caller's to resolve and a zero must not read as "run nothing, successfully".
`overlap(a, b)` is `None` or a record naming both tasks, the paths both reach and whether the
overlap is mergeable; a lockfile among them (`is_non_mergeable`) makes it refused whatever else is
shared. Whether an entry covers a path is `_task_outputs.covers` or `output_covers` and nowhere
here. **Which half an entry came from decides whether it is a pattern**, not the characters it
holds: a `files` entry is a literal path, so `app/[slug]/page.tsx` names a directory called
`[slug]` and overlaps only itself and what lies under or above it, while only an `outputs` entry's
segments holding `*`, `?` or `[` are patterns. Two entries are asked segment by segment, a pattern
segment against a literal through `output_covers`, and two wildcard segments are taken to meet, so
the reading errs toward deferring a task rather than admitting two writers of one path. **A file a
task declared only to answer a reading** - the entry a dated note with a `reader` key records
(`readers(task)`) - is left out of what it writes through: a task reads that file and does not
change it, so two tasks reading one file are one wave. Its cases are `tests/test__wave.py`.

### `plugins/audit/scripts/governance/_autonomy.py`
Which decisions the drive answers itself, and with what.

Pure functions over a pending decision and the facts the driver reads for it, so `drive-phase.py`
and the tests ask one rule. `DRIVE_ANSWERS` is every decision whose answer is always the same when
nothing about it needs judgement - each with that answer and the reason it is that one: a writer
round resumed, a base measured, a tree recut, a gate re-run, a reviewer re-briefed, a scope widened,
a triage with nothing open signed off, a phase's standard tree made. `HUMAN_ANSWERS` is every other decision, with the reason a
person answers it and the default it is printed with, or none; `covered_gaps()` names a decision of
`_decide.DECISIONS` in neither table, and its suite fails on one. `verdict(pending, options, facts)`
answers `{"default", "human", "reason"}`, and a human is named whenever the default is not open
now, the setting is off, the drive already answered the decision on this subject
`AUTO_ANSWER_BOUND` times, a caller marked the decision for a human (`HUMAN_KEY`, read and never
re-derived), or the decision would widen a path off the allowlist or one another task holds -
running, picked into the wave, or holding a tree. **A widen is answered only for a path on a
positive allowlist** (`widen_class`), a class no agent reads as instructions and no guard reads:
the task's own suite or a test it created, a `.md` under `docs/`, or the task's own changelog
fragment - and even there never a path under `.claude/`, `.github/`, `hooks/`, `commands/`,
`agents/`, `skills/` or `reference/`, nor `CLAUDE.md`, `AGENTS.md` or `SECURITY.md`. The readers a
start refusal owes are declared through the same allowlist and ownership. A triage is signed off
only over a clean review with nothing open (or a phase the config owes no review), or once its only findings are carried lows, and its
lows carried only to the configured
`review.carryLowsTo`; a triage's fix is a human's. A `phase-tree` is answered `make-tree` only
when the pair offered is make-tree|here, the branch is the standard one from the phase's parent
(`standardBranch`) and no tree is there (`treeExists`, its words in `treeWhy`), the facts
`drive-phase.phase_tree_facts` reads; `here` is never the drive's. `record(...)` is the decision as
data - kind, subject, options, the answers needing a reason, the default, whether a human is
needed, the reason, the command that answers it - which `next --signal --json` prints and
`--explain` carries as its `decision:` line. **One widen is taken inside the writer's session**
(`session_widen(path, facts)`, asked by `audit-task.py scope --in-session` under its lock): a
source file (`_filed_returns.is_source_path`) in the directory of a source file the task
declares (`sibling_of`), off the same never list, no module a hook runs or imports (`guarded`
over the `guards` fact, `GUARDED`), held by no other live task, with the setting on and fewer
than `SESSION_WIDEN_BOUND` such widens already counted on the task - each condition refusing
with its own reason. Who holds a path is
one reading for both widens: `live_others` names the tasks beside the running ones whose tree
may edit it (a wave member not yet terminal, a marked tree), and `held_by_others` reads both
halves of every such declaration against the paths. Its cases are `tests/test__autonomy.py`.

### `plugins/audit/scripts/governance/_session_widen.py`
The facts the scope verb reads, under its lock, at a writer's refused edit.

`hooks/require-plan.py` runs `audit-task.py scope <task> --files +<path> --in-session --json`
when a runner-started writer session edits a file its task does not cover, and that verb's
`_locked_scope` asks `decide(...)` here inside the manifest's index lock, before it writes. It
is ONE atomic, locked decision over the real path: `decide` refuses unless the task is
`in_progress` and the process is that task's writer session (`writer_of`), names the tree the
task edits in (`edit_tree`: the worktree marked for it, else the project), judges the path in
that tree as the real path (`real_path_refusal`: relative, no `..`, no component a symbolic
link, resolving to itself), and hands `_autonomy.session_widen` its facts: `executor.autonomy`,
the widens already taken (`spent`: the task's own `sessionWidens` list, `WIDENS_KEY`, which the
verb extends in the same write that declares the path), who else holds the path (`owners`:
`_worktrees.task_trees`, the wave in flight, `_config.declared_task_map` / `declared_outputs`
through `_autonomy.held_by_others`), and the guard set (`guard_paths`: every `.py` under
`hooks/`, each script a hook names, and closed over each script those import or load by name,
read from the plugin's own source - computed only when the path's basename is a plugin script).
A parallel call waits for the lock and reads the plan the first one wrote, so the bound and the
ownership cannot be raced, and the count lives nowhere the writer may delete. After the write,
`trail` appends the `drive.stop` and `drive.answer` rows (`mode: in-session`, the answer's
reason opening `the drive's own answer (in session):`) - a trail, never the count. Its cases
are `tests/test__session_widen.py`, each refusal beside a twin that widens, the six-call race
and the deleted journal among them.

### `plugins/audit/scripts/governance/_decide.py`
What the drive decides, made on values alone.

`DECISIONS` is every decision the drive can wait on, each with the answers it offers and the ones
that need `--reason`; `PHASE_DECISIONS` the ones sign-off owns; `SIGNAL_VERBS` the verb each
printed step is; `EXIT_CODES` the code each outcome of `next` has - every verb, and a usage
refusal - **no two outcomes sharing one**, where `next` once exited 0 for a dispatch and a
decision alike; `next --outcome-exit` exits with it. `process_exit(outcome)` is the exit `next`
leaves by default: 0 for every outcome the drive goes on from, 1 a stop, 2 a usage refusal, since
Claude Code reads a non-zero Bash exit as a failed tool call; an outcome the table does not know
raises `ValueError`. `done`, `stop` and `usage` keep the codes `drive-phase.py`'s other verbs exit
with; neither set of codes is a compatibility promise. `decide(facts)` answers the arm at one named point -
`exit` (the outcome a `next` ended on), `status` (what the drive of one task does with its status:
a status the plan's vocabulary does not hold stops the drive rather than being started), `gate` (a
gate run's exit: green, red, or the runner's refusal, never read as a red), `no-verdict` (a
cancelled or replaced run is launched again below `CANCELLED_BOUND` in a row, and asked about at
it), `clause-gap` (a writer's clause gap, read before the task gate is launched: `auto-resume` when the message held no
readable JSON answer, a session is recorded with a resume round left, and no automatic resume was
dispatched on this start yet; `ask-writer` for any other gap with a round left; `ask` past the
budget) and `answer` (the decision the drive just computed against the one a recorded answer was given
to: `ask` it, `apply` the answer, or `not-applied` - the decision handed back is always the
computed one, and two decisions are one by `IDENTITY`, the decision, its task and its start, read
by `same_decision`). **It opens no file and starts no process**; the drive gathers the facts at each point and
performs the arm, and the branch that answered inline is gone from it. A fact the caller did not
give raises `KeyError` and an unknown point `ValueError`, so nothing is answered with a default.
The drive's lazy planners (`_advance_plan` and its siblings) stay in `drive-phase.py`, because
some of their reads act. **What a step owes is data**: `owed_kind(step, has_decision, runs,
prompts, member_steps)` answers `answer`, `run`, `prompt`, the kind `OWED_WITHOUT_RUN` names for
the steps that carry none (`wait-ci`, `stop-index-lock`, `follow-browser`) - for a wave, the kind
one of its members owes there - or None for a `done` and a `stop`, and raises `ValueError` for a step asking an answer with no decision record or a
dispatch or wait carrying nothing - `drive-phase.signal_of`, the one constructor of a step's
fields, asks it, so such a step is a defect stop rather than a print nobody can act on, and
`next --signal --json` carries the answer as `owed`; `owed_gaps()` names a row naming no dispatch
or wait step. Its cases are `tests/test__decide.py`.

**A refused task commit is the decision `commit-refused`**, offering `rerun`, `override` and
`block`, `override` and `block` needing `--reason`. It is a `judge` step, so it exits as every instruction
does; the drive never asks the same commit again without an answer, because the verb's refusal is
noted on the task's start (`COMMIT_REFUSAL`, naming the run it was refused over) and the next
`next` computes the decision from that note (`refused_commit`) rather than asking the verb.
**The plan keeps no refusal's words.** They name what the verb saw - an untracked file's name, a
commit hook's output - and the plan and its journal are committed and pushed, so a refusal's note
holds the exit code, the run, whether it is the verdict's refusal and a digest of the words
(`WORDS_DIGEST`); the journal's integration row counts the paths; and the stop the decision
writes on the phase carries the decision's `STOP_BASIS` instead of its reason. The words go to
one file per task start and kind under `audit-start-records` in the working tree's own git
directory (`keep_words`, named by `kept_words_marker`), are printed from the verb's answer as
given and on a later `next` from that file when its words have the note's digest, else as
`WORDS_NOT_KEPT` (`words_or_not_kept`); no decision reads the file, and the task's close removes
it (`drop_kept_words`). `rerun` asks the commit once more, `override` carries the reason to
`commit-task-work.py --override-verdict=<reason>` (the `Audit-Override` trailer), and `block` stops the
task as every decision's `block` does. `override` is offered only when the verb's `--json` answer to
the refusal carries a refused gate verdict, since the verb reads the flag at that check alone, after
every other one; for any earlier refusal the offer is `rerun|block` and `--answer override` is
refused (`_decide.withheld`, which also treats a refusal the verb's answer did not describe as not
carrying the verdict). No `retry` is offered: a review of an older writer round than the one the
task holds is set aside by every reader (`_filed_returns.reviewer_return`), so the commit never
binds it - the drive dispatches the reviewer for the round the task holds before it asks the commit
(`spend_older_round`), the reviewer record is kept per writer round
(`_filed_returns.task_reviewer_record`), and a `not-asked` answered to a reviewer that files nothing
closes with no review bound. `_decide.WITHHELD_WHY` carries the
words a withheld answer is refused with. Its cases are `tests/test__decide.py` (the table) and `tests/test_drive_phase.py` (the
`cf-block` stage: the stop, the answers, and the commit counter).

### `plugins/audit/scripts/governance/_carry.py`
Where a filed task's work is carried, and how that ref is named, read, moved and dropped.

A filed task's bytes are left in `refs/audit/carry/<id>` of the repository, so the work outlives the
tree it was made in. The step driver files and restores one, and the task verbs that re-key or keep
a carry need the same naming and the same ref moves; an entry point may not import another, so they
live here, in the layer with `_scoped_commit`, below both. `carry_ref(task_id)` spells the ref (every
character a ref may not hold becomes `-`, an id with nothing left reads as `task`), `carry_git` is the
one git runner for refs, and `read_carry`, `move_carry`, `push_carry` and `drop_carry` each answer
`(result, why)`. **The remote is opt-in**: `carry_remote` is the one place that reads `ci.pushCarry`
through `_config_rules.carry_push_setting`, so with the key absent or unreadable no function here
starts a git call that names a remote. Every function that runs git takes the runner as `git=`, which
is how a case that replaces the drive's `carry_git` still reaches them. What stays in `drive-phase.py`
is what writes did-lines and reads drive state: `carry_work`, `restore_carry`, and `carry_commit`, which
builds the commit from a tree. Its cases are `tests/test__carry.py`.

### `plugins/audit/scripts/governance/_still_owed.py`
Whether a claim recorded earlier is still owed, asked before a paid dispatch acts on it.

A hand-back, a fix task, a CI dispatch, a task gate and a session hand-out each act on
something recorded at an earlier head. `still_owed(kind, facts)` answers `(verdict, basis)` for
one of the kinds in `KINDS` - `finding`, `fix-task`, `gate`, `ci`, `handout` - the verdict `OWED`, `NOT_OWED` or `INCONCLUSIVE`, the basis one
sentence naming the fact that decided; an unknown kind raises `ValueError`. The arms of a kind are
tried in order, and the module docstring documents the facts each kind reads. **It calls no git
and reads no file**: the caller gathers the facts. A fact that is absent, or None, is unknown -
never false - so it can never be what answers `NOT_OWED`. `owed_or_check(kind, facts)` is the one
place that turns `INCONCLUSIVE` into `OWED`, for every kind but `finding`, which keeps
`INCONCLUSIVE` because its caller has a read-only validation pass to send it to; so the predicate
removes a dispatch only on positive evidence. A CI conclusion the runner reached on its own
(`RUNNER_CONCLUSIONS`) grades no code and leaves the dispatch owed, and a task fixing a bug is
owed whatever its findings answer. No caller reads it yet. Its cases are
`tests/test__still_owed.py`.

### `plugins/audit/scripts/governance/_clause_coverage.py`
Whether a writer answered every clause its task owes.

`task_clauses(task)` is the one numbering: the `tests.add` entries in order, then the items
`acceptance_items` reads off the description - the strict reading of `acceptance_reading`, which
takes a parenthesised list, a list numbered at line starts (`1.`, `1)`), or the unnumbered text
after the marker as ONE item, and says which. The body a marker heads ends at the first heading
line or report label at a line's start (`REPORT_LABEL`: `Repro:`, `Expected:`, `Actual:`,
`Issue:`, `Resolution:`), so a bug's joined report is never the last item's words; what is cut is
a part left out, named on the reading line. `reading_line(description, subject)` is that reading
in one sentence - empty for the plain parenthesised form - and `audit-task.py` prints it at `add`,
`add --from-file` and `scope --description`, dry runs included, with `acceptanceReading`
(`reading_summary`) as the `--json` form. A wide reading of the same text, every choice in
`READING_CHOICES` at its widest, is compared against the strict one, and the line is silent only
when the two find the same items. `audit-lookup.py` builds the writer's closing
line from it and `drive-phase.py` reads the writer's answer against it, which is why it lives below
both rather than in either - two entry points may not load each other. `check(clauses, message,
changed, root)` reads the JSON object the message ends with and returns `covered`, or a `gaps` list
with one record per clause: `no-answer`, `malformed`, `path-not-in-diff` (with the `path`),
`path-in-diff` (with the `path`), or, for every clause at once, `no-json`. A clause
`is_prohibition` reads as opening with `do not`, `never`, `must not`, `leave`, `without changing` and
the other words of `_PROHIBITION_OPENERS` is covered when the path it cites is not in the diff, and
covered too when it is - most such clauses ask for a behaviour (`Leave a comment in a.py`, `Never
leave the cell blank`) that is delivered by editing that file. It is `path-in-diff` only when it
forbids an edit of that very file (`forbids_edit_of`): an edit verb from `_EDIT_VERBS` (`edit`,
`change`, `modify`, `touch`, `delete`, `rename`, `move`) follows the opening, as in `Do not edit
a.py`, and the clause text names the cited path or its basename; the gap's sentence names the file
the clause forbids editing. Every other clause is `path-not-in-diff` when its path is absent. **A missing or unparsable object is never covered**, and an object
followed by more prose is not the answer, because the closing line asks for it last. `no-json` is one
cause for all the clauses, so it is reported once, with the parser's reason: `parse_answer` tells a
complete object that has text after it (it counts that text, quotes its start and says to put any note
before the JSON) from a message with no object that parses. `gap_summary` is that one sentence when
every gap is `no-json` - and `clauses-uncovered`'s why carries it - and `resume_text` puts the reason
on its first line, ahead of the clause list; the writer's closing line says the object must be the last
thing in the message. The drive's own `resume` answer carries `NO_JSON_REASON` followed by the
parser's reason, clipped to the journal's value limit, so the answer row says which mistake the writer made. The check reads
whether each clause was answered and whether the cited path changed - never whether the cited line
delivers the clause, which the recorded gate and the reviewer judge. **`delivered: false` is a gap**
(`declined`, the writer's reason as its `detail`): a task closed over one ships without a
requirement its writer said it skipped. `resume_text` hands the reason back and ends on
`DECLINED_RESUME_LINE` - deliver the clause, or name its file under the `scope` key instead of
skipping it - and the round is dispatched with the kind `DECLINED_KIND`. The first declined gap of
a start is the writer's decision like any other, so `executor.autonomy` answers it `resume`
(`_autonomy.DRIVE_ANSWERS`); one coming back after a `DECLINED_KIND` round is `_decide`'s
`ask-human` arm, the decision marked with `_autonomy.HUMAN_KEY` and the writer's reasons
(`DECLINED_AGAIN`), which autonomy never answers. The `cdc` cases of `tests/test_drive_phase.py`
and `dc34` of `tests/test__decide.py` hold it. A gap - read by `writer_answer` before the task gate is launched, so a resumed round is what
the gate measures, and again at the filing over the tree filed - is the drive's
`clauses-uncovered-writer` decision, whose `resume` sends `resume_text` to the session and counts as a resume round; once the
rounds are spent, it is the plain `clauses-uncovered` - as a red the helper
will not grade is `red-refused` rather than `red-refused-writer` then. **A gap whose cause is
`no-json` is answered by the drive itself**, once per start and inside that budget
(`_decide`'s `clause-gap` point): a message with no readable object graded nothing, and `resume`
is the only answer a model could give it, so `next` and `auto` record the stop and apply `resume`
through `apply_answer` with `NO_JSON_REASON` (`answered_by_drive`) - the journal holds the
`drive.stop` and `drive.answer` rows an answered decision leaves - and the round is dispatched with
the kind `NO_JSON_KIND`, which is how a second `no-json` message on the same start is told apart and
asked. **Only a session that ended normally is answered so**: every clause also reads `no-json`
when the stream holds no result text at all, so `writer_ended_short` reads how the session ended
off the runner's record (`read_sessions`' `subtype` and `isError`) and anything but `success` -
the cost cap's `error_max_budget_usd`, a turn limit, an error, a run that left no result - or a
stream that cannot be read is asked, its did-line naming why. Resuming a capped session would
reload that session's context and spend budget nobody asked for. Inside a wave
walk nothing is answered here: the decision is held for the walk as `park` holds a member's
(`MEMBER_STEP`), since the phase keeps one stop and a sibling's may be the open one. A readable
answer that leaves a clause uncovered is always asked. Its cases are
`tests/test__clause_coverage.py`.

With **no Acceptance marker** in the description, the `tests.add` entries are followed by the
title (kind `title`) and each imperative sentence of the description (kind `stated`, read by
`stated_sentences`): one opening with a verb from `_IMPERATIVE_VERBS` or with `Do not` /
`Don't` (a curly apostrophe read as the straight one) / `Never`, or carrying `must`. A sentence is
read whole: fenced code is skipped, a hard-wrapped line is joined to the one above it, and the cut
falls only at a sentence end followed by an uppercase letter or a list lead, at a blank line, or at
a list-item or heading line - never after `e.g.`, `i.e.` or another abbreviation in
`_ABBREVIATIONS`. `_IMPERATIVE_VERBS` carries the verbs this repository's own task descriptions
open with, as measured from the plan's first words that matched nothing. `DERIVED_CLAUSE_CAP` bounds those derived clauses; past it the last slot is one
clause of kind `rest` saying how many more sit in the description, so none is dropped silently. A
marker, even one that reads no item, keeps the block reading alone. `check` grades a derived clause
exactly as it grades an Acceptance item, and `audit-lookup.py`'s closing line names each kind -
quoting each `stated` and `rest` clause's text beside its number (`_quoted_clauses`), so the writer sees
which sentences the reader took; an Acceptance block's line carries no quoted text.

**A description that only points is refused where it is written.** `pointer_only(description)`
is true when the text carries an id-shaped token (`pointer_tokens`: an uppercase prefix, its digits,
optional dotted or dashed parts) and states no clause of its own: no Acceptance item, and no sentence
`stated_sentences` reads from the text with the ids taken out that still has two words besides its
verb, the pointer words (`see`, `per`, `design`, ...) and the small words. `pointer_refusal` is the
sentence naming the tokens and asking for the requirement itself. `audit-task.py` asks it at `add`,
at each task of `add --from-file` and at `scope --description`, before the lock, so a refused write
has touched nothing (exit 2); a task already in a plan is never read through it, and the validator
does not refuse one. `add` and each task of `add --from-file` are also refused, by
`_empty_marker_refusal`, over an Acceptance marker that reads no item: `task_clauses` derives no
clause from it, so the task would owe nothing beyond its `tests.add`. The reader is unchanged, so a
plan written directly keeps its meaning (`dec5`-`dec8`).

The message `check` reads is picked out of the session's saved stream by `drive-phase.py`'s
`session_last_message`: the newest result event whose text `parse_answer` reads, and the last
result only when none does, so a round that answered nothing still reads as `no-json`. The last
result alone is not the answer because a session that backgrounds a command is woken by the
command's notice after it has answered, and that stretch ends on a result of its own holding a
reply to the notice and no object. The stream is one run of the session runner - a resumed session
writes a second one - so an earlier round's answer is never read for the current round. The
reviewer's return is picked by the same reader, and with the same `parse_answer` deciding what
counts as an answer: every reader of a session's return - the per-task reviewer step,
`judge_review_session`, the phase reviewer step and the validation pass - calls it, so an object
must end the message and a brace quoted in the prose before it is not where the read starts. A
read that fails puts the parser's reason in the step's result. The `wan-block` stage of `tests/test_drive_phase.py` holds both.

### `plugins/audit/scripts/governance/_tree_stamp.py`
Which tree was this, and is it still that one.

The first half is `run-test-gate.py`'s three identity fields, moved (above). The second half is the
question that file never had to ask: **given a stamp taken earlier, is the tree still the one it
names?** `take()` reads the tree once and returns both the machine token and the full basis, so the
line a reader is shown and the line they paste cannot describe different moments. `compare()` grades
a stamp against the tree now.

**Three answers, not two.** `current`, `stale`, and `unestablished` — git could not answer, so
nothing was graded. That third word is this tree's existing vocabulary (`porcelain()`'s `None`,
`_doctor_trail.running_plugin_verdict`, `_evidence_io`'s null check count): a question that could
not be asked must never be reported as the comfortable answer. The rule lives in `field_state()`,
where a null on **either** side is `unanswerable` and never `agrees` — `None == None` is True in
Python and false in English, and reading it the Python way is precisely how a directory git cannot
describe comes back reported as a directory that had not changed. `not-declared` is kept apart from
`unanswerable` because their causes differ and so do their repairs: a scope digest is null when the
work declares no files, which the caller chose, and null when git could not read them, which it did
not. **Moved outranks unanswerable** — a tree with one field moved and another unreadable *has*
moved, and reporting that as ungradeable would hide a fact already in hand.

**A stale answer names the field that moved**, with what it was and what it is now. Three fields are
three repairs, and "stale" on its own sends a reader back to re-run everything.

**The scope rides inside the token.** A comparison handed a second file list would silently answer
about a different question, which is the held-model-of-state failure the whole design is against,
reappearing inside the tool built to catch it.

**What a stamp does not establish is printed beside it.** `FIELD_LIMIT` pairs each field with its
basis key and its limit, and the limits are constants rather than docstring sentences *because they
are rendered* — a docstring nobody prints is a second statement of the same limit, free to drift
from the one a reader sees. `DIRTY_LIMIT` is inherited from `dirty_digest()` unsoftened: the digest
records **which** paths were dirty, never their contents, so a rewrite of an already-dirty file
outside the declared scope moves nothing here. `tsl2` exercises that rather than describing it.

**A commit has the identity a clean checkout of it has.** `commit_digest(project, commit, excluded)` is
`content_digest`'s other input: the tree at a commit read with `ls-tree -r -z`, each entry reshaped
(`_commit_listing_entry`) from `<mode> <type> <sha>` to the `<mode> <sha> 0` the index prints, and
hashed by the same `_digest_of` with no paths read off a worktree and the same left-out list inside
the digest. A gitlink arrives as `160000 commit <sha>` and leaves as the entry a checkout's index
spells for it, so the two sides treat it alike; the clean checkout to compare with is a clone, because
a gitlink with no directory behind it reads as a deleted path. A commit git will not resolve, or a
name starting with `-`, gives `(None, sentence)`. `tests/test__tree_stamp.py`'s `tsm` stage holds the
equality, the exclusion cases and the mutation that drops the reshape.

### `plugins/audit/scripts/governance/_proc_group.py`
One child process tree run so that it can be stopped whole, and a stop signal turned into an
exception so a caller's `finally` runs. `run-test-gate.py` solved both first - a timed-out
`subprocess.run` kills only the direct child, so a runner's grandchildren kept writing, and
SIGTERM with no handler ends the interpreter without running a `finally` - and
`stamp-verification.py red` met the same two failures, so the answer moved here rather than
being written twice. `group_kwargs` gives the child a session of its own, `tear_down` sends the
group SIGTERM then SIGKILL and says whether that could be confirmed (`shares_our_group` keeps it
from aiming at its own caller), `drain` reads what was written after the group is gone,
`drain_to_eof` reads the same and also says whether that read reached the end of the output pipe
within `GRACE_SECONDS` - a process the kill did not reach keeps the pipe open past that bound, and
an empty answer from it is not a finished read - and `arm_interrupt`/`disarm_interrupt` install
and restore handlers that raise `KeyboardInterrupt` naming the signal. What it cannot cover is
SIGKILL, which no handler sees.

**Whether a timed-out child's teardown is confirmed has one home: `stop_and_drain`.** It tears the
group down, then drains - in that order, because a timed-out child is often blocked on a full
pipe - and calls the teardown confirmed only when each of these holds: `tear_down` confirmed the
kill, `drain_to_eof` reached the end of the pipe, and the root has exited. None stands in for
another; on Windows a `taskkill` that returned has only asked for the kill.
`run-test-gate._shell`, `stamp-verification._run_in` (the runs `red` makes),
`drive-phase.run_lint_probe` and `_scoped_commit.run_git_group` (a commit and the hooks it runs)
call it on a timeout and on an interrupt alike, so its callers cannot
come to disagree about what confirmed means. What is theirs is how a timeout whose teardown was
not confirmed is worded: `run-test-gate._shell` records `teardown: unconfirmed` in the step's
facts, while `stamp-verification._run_in` and `drive-phase.run_lint_probe` end their timeout
sentence with `(not confirmed)`, the lint probe taking the wording `red` gives. Its `tear` and
`drain_eof` seams default to this module's `tear_down` and `drain_to_eof`, looked up when it is
called, so a case swapping either name here reaches every caller that passes neither;
`run-test-gate` passes its own aliases of them (`_tear_down`, `_drain_to_eof`), so its cases
swap those. Callers that still tear down without it record no confirmation at all:
`derive-phase-gate._spawn` calls `tear_down` then `drain` on a timeout, and
`run-agent-session.run_session` calls `tear_down` on an interrupt. Its cases are
in `tests/test__proc_group.py`, and `run-test-gate.py`'s names are this module's
objects.

**It also owns the shell a plan command runs under.** A plan's commands are POSIX shell, and
`shell=True` is `cmd.exe` on Windows, which reads none of `export`, single quotes or `${VAR}`
and still returns an exit code. `locate_sh` resolves in order: `/bin/sh` when it exists, and then
nothing else is asked (the argv is `shell=True`'s own, so a POSIX machine runs every command byte
for byte as before); else the `sh` on PATH; else the `sh.exe` Git for Windows installs beside
`git` — `bin\sh.exe` before `usr\bin\sh.exe` — and never anything under `%SystemRoot%`, whose
`bash.exe` is the WSL launcher. There is no fallback to `cmd.exe` and no bare `sh` left for the
OS to fail on: with no shell, `resolve_sh` and `shell_argv` return `NO_POSIX_SH`, a sentence
naming Git for Windows, which `run-test-gate._shell` turns into a `could-not-run` step (exit 127)
and `derive-phase-gate._spawn` into an observation with no exit and that sentence as its error.
A beside-git shell is started from a native process, so it does not get the PATH a Git Bash
would give it; `locate_sh` returns `<root>\usr\bin` and `<root>\mingw64\bin` with it, and
`shell_env` puts them ahead of the inherited PATH on a copy of the child's environment. A
`/bin/sh` or PATH `sh` gets none, and its child's environment is the caller's own object,
untouched. Both spawn sites take argv and env from ONE call, `shell_invocation`, so the shell and
its PATH cannot drift apart between them. The path module is a parameter throughout, so the
cases judge Windows spellings under `ntpath` on every host.

### `plugins/audit/scripts/governance/_runner_collects.py`
`collects(path, runner, project, lister=None)` answers whether a runner would collect a path, with
three values (`COLLECTED`, `NOT_COLLECTED`, `COULD_NOT_TELL`), the `via` that produced it and the
`basis` sentence. Only `NOT_COLLECTED` may stop a run; anything the module does not understand (an
unknown runner, a computed or spread include, `mergeConfig`, `projects`, a glob form it does not
translate) is `COULD_NOT_TELL`. The runner's own listing is asked first - `vitest list --filesOnly`,
`jest --listTests`, `pytest --collect-only -q` (a binary already in the project, never downloaded;
pytest's list can prove a file collected but never that one is not); otherwise a literal `include`, `testMatch`/`roots`
or pytest default is read from the config TEXT, which is tokenised and never executed. `match_glob`
holds the picomatch forms it translates and answers `None` for the rest. It reaches
nothing but `_output`. Its cases are in `tests/test__runner_collects.py`.

### `plugins/audit/scripts/governance/_runner_output.py`
Every reading of what a test runner printed: `_SUMMARY_READERS` and `summary_count` for how many
checks a runner's own summary says executed (`None`, never zero, for output no reader recognises),
and `_FAILURE_READERS`, `jest_failures` and `_VITEST_FAIL_LINE` for which checks failed. They were
written in `run-test-gate.py`; `stamp-verification.py red` asks the same output the same questions,
and an entry point may not import another, so they moved here rather than being written twice.
`failing_suites` and its path filters stayed in the gate, because they read `_evidence_io`'s
limits and that module sits above this one. It reaches nothing but `_output`. Its cases
are in `tests/test__runner_output.py`, and `run-test-gate.py`'s names are this
module's objects.

**The selftest sweep is read for files, not checks.** `sweep_summary` and `sweep_failures` read
`tools/sweep-selftests.py`'s `FAIL  <path>: <why>` lines and its `files ok` summary, and
`failing_suites` asks them before any summary reader, so a red sweep step records the files it
failed as `failingSuites` - every one of them, a file under `tools/` or `hooks/` included, since
the suite-path and vendor filters are not asked of a file the sweep ran as a suite (`bz4`).
`sweep_failures` answers `None` - not a shorter list - when the FAIL
lines do not account for every file the summary failed. The sweep is not in `_SUMMARY_READERS`:
its case total is the suites' own claims added up, not a count of checks this module saw run.
Its CASES are read too: `house_case_lines` returns each `FAIL <label>` a red file's
`--- <path>: <why> ---` block printed as `<script>: FAIL <label>`, and one house suite's run the
same way with the script its command names - the one reader `run-test-gate.failing_lines` asks
for a sweep or house step, escapes included, since a block that raised is the line a writer needs.

**It also holds what `red` reads** — `TALLY_READERS`, `CASE_READERS`, `read_tally` and
`failing_cases`, the narrower question of whether a NAMED case failed an ASSERTION. The house
harness, pytest and unittest have tally and case readers of their own there - pytest's is not the
gate's summary row. The house, pytest and unittest tallies each add up every tally line the output
prints, so a command running two suites is graded by both and a red first one is not read away by a
green second; jest and vitest are read through this module's own summary and failure
readers, each case carrying its `suite` path, its title `chain` and an `assertion` flag. Under
jest the flag is set by the first line under the bullet: a matcher hint
(`expect(received).toBe(expected)`) or the hint jest prints for a `node:assert` call
(`assert(received)`, `assert.strictEqual(received, expected)`), never an `AssertionError` line;
under vitest by chai's `AssertionError`. A thrown exception or a suite that failed to run never
sets it. `read_tally`, `failing_cases` and `jest_failures` strip every terminal escape once, on
entry (`plain_text`), so a run forced into colour (`FORCE_COLOR`) reads as it does without. A suite that failed to run
counts as a failure no case ran, so a run whose only failure is one is a collection error, never a
red. Mocha and playwright have no row: what they print under a failure has not been recorded.
The names `stamp-verification.py` keeps for them are this module's objects.

### `plugins/audit/scripts/governance/stamp-verification.py`
The CLI over it: `take` a stamp, or `compare` one against the tree now — and `red`, which
proves a red-first without touching the tree it is pointed at.

**Why a command and not a helper** — the caller is orchestrator and agent *prose*, which reaches
Python only through Bash, the same reason `verify-invariants.py` and `check-ado-item.py` are
commands. `take` prints every field with its basis and then the one line to carry;
`compare` reads that line out of arbitrary text (a commit message, a report paragraph, an agent's
reply) and grades it.

**Three exit codes for three answers**: `0` current, `1` stale, `3` unestablished, `2` for every
refusal. Sharing `0` would make an ungradeable comparison read as *unchanged*, which is the false
clean sheet the design refuses; sharing `1` would send a reader to re-run work that may be perfectly
current. `EXIT_FOR` is derived from `_tree_stamp`'s own verdict words, so a fourth verdict cannot be
added and left sharing a neighbour's code.

**A stamp that cannot be READ exits 2 and never 0.** Two stamps in one document is a refusal rather
than a choice — picking the first or the last would be the tool guessing which verification the
reader meant, and a wrong guess grades a claim against a tree it was never taken on.

**`--task` takes the declared scope off the plan.** A hand-typed file list beside a manifest is the
same held-model failure one step earlier, so `--manifest M --task T` reads `task.files`; passing
both `--files` and `--task` is refused rather than resolved.

**It is not `/audit:doctor` and does not repeat it.** The doctor already reports that the hooks in
this session are an older installed copy, and what an abandoned worktree left behind — questions
about the *installation*. This asks about the *tree*. A claim taken while the doctor was warning
about a stale copy is a claim whose stamp belongs beside that warning, not instead of it.

**`red` runs the test against code without the fix somewhere other than the shared tree.** The
briefs used to prove a red by undoing the fix in the working tree for the length of the run, which
is a write over ground siblings are editing, and a host refused it beside a sibling's uncommitted
work. `red --manifest M --task T [--deps-from DIR] -- <cmd>` checks HEAD out with `git worktree add --detach` into a
temp directory (hooks pointed nowhere), copies the task's declared **test** files from the working
tree over it — a declared file is a test when `tests.add` names it or its path has a test shape;
the rest stay at HEAD, and the split is printed — runs the command there, and removes the
throwaway in a `finally`, asking git afterwards whether it still lists it. A declared
**test-support module** (`_filed_returns.is_test_support_path()`: source in a test directory with
no test name, such as `tests/_harness.py` or `conftest.py`) that HEAD has and the task changed may
carry the work itself, so a task's run that passes with it laid over is made again with HEAD's copy
of it (`support_at_head()`), and only the fix run lays it over then; one new at HEAD is laid over
as before, since the suite importing it would otherwise stop on the import. The payload's
`printed` labels, which the drive binds a task's case ids against, come from the
run that holds the work — the fix run, else the `--introduces` second run, else the task's own —
and `printedFrom` names which (`printed_run()`). A throwaway it could
not remove is exit `4`, never folded into the verdict. A command naming the shared tree by path is
refused before anything is built, because it would run the shared files and grade the fix.

**The run is one process group, and a stop signal is an exception.** `_proc_group` is the module
`run-test-gate.py` and `red` share: the child starts a session of its own, a timeout or an
interrupt tears the whole group down, and SIGINT/SIGTERM raise so the `finally` runs.
Python raises that exception on the main thread between any two bytecodes - inside `Popen` past
the fork, or on its return - so a run started there could exist with nothing holding it, and its
session outlived the helper. `_run_in` therefore starts every run from a thread of its own
(`_spawn_held`), into a holder it reads under a lock when stopped: the stop either cancels the
start or waits for it and tears the process down. `il5` stages that window and `cl5` watches the
whole helper for a survivor.
**A staged suite is run only over the blocks holding the task's new cases** (`narrow_command`, before
anything is sized). A suite whose `STAGES` table is a module-level run of `(label, function name)` rows
takes `--selftest --stage LABEL ...`; when the command is suites alone - a sweep naming only suites, or
the suite run with `--selftest` - the baseline, the task's run and the fix run run, for each suite
holding a case the task adds, `<interpreter> <suite> --selftest --stage L1 --stage L2 ...` over the
blocks that run that case - a row reaches its own function and every top-level function a reached one
calls or hands to a call (`stage_reach`), so a case in a helper two blocks call runs both - read
statically: a case is a string literal that is the first
argument of a `check(...)` call, new when its top-level function holds more of them in the working-tree
copy than in HEAD's (`check_calls`, `new_check_calls`). One suite and several take the one path: a suite
the command names that holds no new case is not run, and the basis says which. The suites' argvs run one
after the other in one leg (`SuiteRuns`, `_timed_run`) and answer as one house run (`merge_suite_runs`):
each suite's output under a `SUITE_MARK` line, then one tally over all of them, and the first exit that is
not zero - so the task leg is red when any suite failed a case, and the fix leg green only when every
suite is. The cost of the proof then follows the task's cases and not the suite, which sizing the
deadline cannot do - the deadline is capped at `MAX_TIMEOUT`, and the cost table is per host. The command
is run whole, and the basis says `ran the whole command` with the reason, when a new case sits in a
function no row reaches, when a suite holding a new case has no table this
reads or is new at HEAD - each naming the suite that forced it - when the new cases are in a file the
command does not run, when none is found, or when HEAD's text is unread; a command that is neither shape
says nothing of blocks. Otherwise the basis says `ran blocks ... of <suite>` for each suite, ahead of the
deadline clause. A block the task adds is unknown at HEAD, which `new_stage_baseline` already reads as not
red. What a `--fix-by-gate` proof owes the task gate is the narrowed run's collected count with each suite
that failed a case as a file graded red under its own count (`fix_leg_owes`, which reads each suite's
output back out with `split_suite_runs`), so the gate's whole run of each such suite shows at least that
count. `nb1`-`nb13` hold the runs, `nm1`-`nm16` the decisions.
ONE deadline, `--timeout`, starts before anything runs and covers every git call that builds or
reads the throwaway and every run - HEAD's own, the task's, the task's again with what it pulled
in held back (made only when its run was green with that code in), the task's again with its
test-support modules at HEAD's copy (made only when its run was green with them laid over), the
second (`--introduces`)
and the fix run - each getting what the earlier ones left, except that a sweep command holds the
fix run's wall time back from the runs before it (`sweep_budget`, never more than half the
deadline). A figure in
`.github/sweep-costs.json` is slot-seconds, not wall time: the sweep runs every block of a staged
suite and every other file as jobs side by side, costliest first onto whichever slot frees next. So
`sweep_wall` reads one run's wall time as the busiest slot of that same schedule (`schedule_wall`)
over the workers the command's sweep starts (`sweep_jobs`: its own `--jobs`, else the sweep's
default), and `proof_need` is that wall time for each run `PROOF_RUNS` names - the baseline, the
task's run and the fix run. `--timeout` is the deadline when given; when not, it is
`DEFAULT_TIMEOUT`, or, for a sweep command naming suites the table times, `TIMEOUT_PER_COST` - the
allowance the sweep gives a job over its figure before calling it hung - times that need, when that
is more, up to `MAX_TIMEOUT` (`sized_deadline`); the basis names the deadline and which of those it
came from. The table times a suite for this host only when the `platform` it names is this host's
(`foreign_table_problem`, read through `platform_family`): no ratio between platforms is recorded,
so a table taken on another platform - the committed one is CI's windows runner's - or one naming
none is read as no table at all, the deadline is the default, and the basis says whose seconds
they were. **A proof that cannot fit is refused before any run**: when the need is more than the
deadline, `--timeout` included, `fit_problem` starts nothing - the throwaway is not built either - and its
basis names the need, the wall time one run takes, how that was read, and the deadline. **And no
run is started short**: before each one, `start_problem` asks whether the time left - for the runs
before the fix run, the time left short of what is held back for it - covers that run's wall time
(the baseline's check counts the task's run beside it too, end to end, which is more than the two
take side by side), and when it does not, that run is not
started and the basis names the time left. A run started with less than it needs times out for
want of time, and that timeout would say nothing about the task. A command whose wall time nothing
measured is checked by neither. **The baseline and the task's run are made at once**
(`_concurrent_legs`), each in a throwaway of its own - its own holder and owner record, its own
home and temp - and the fix run after both, since it is judged against them; the baseline's run
is on a thread of its own, and the interrupt Python raises on the main thread only reaches it
through the process `_run_in` hands back (`started`), so a stop signal tears down both legs'
process groups before either throwaway is removed. Two sweeps of
`tests/test_stamp_verification.py` at once took 1.22x and 1.24x one sweep's wall time, measured
twice with a gap on a 10-cpu darwin host (2026-11-27), against 2x made one after the other. Those two can time out together at
the one deadline, each tearing its own group down beside the other; every later run is made only
when the one before it finished. What follows the
deadline is bounded and summed in `TEARDOWN_MARGIN` - one teardown and both throwaways' removal
git calls, each capped at `REMOVE_GIT_TIMEOUT` - and `--timeout` is refused above `MAX_TIMEOUT`, the
host's limit less that margin, so the helper's own deadline and cleanup finish before the host
kills it. A throwaway is removed only after the process trees of the runs a teardown killed in
it - on the deadline or on a stop, marked where the kill is sent (`_mark_killed`) - are gone or
that teardown window has closed (`_release_throwaway`); a run that ended on its own is not waited
on, so a member of its group it left alive costs the removal nothing past the shared sharing
bound. SIGKILL cannot be caught; a throwaway left
that way is reported by name the next time - `leftover_throwaways` reads `git worktree list` for
`THROWAWAY_PREFIX` and grades each by the pid its `OWNER_FILE` records: `running` while that
process lives (a sibling's `red`), `left-behind` once it is gone, `unknown` with no record - and
never pruned. The throwaway's temp directory is never inside the shared tree: `holder_base`
skips a TMPDIR that points there. The child runs with `SCRUBBED_ENV` removed and, by path rather
than by substring, every value that is a path under the shared root - a path list loses only its
entries under the root, so an in-repo `.venv/bin` leaves PATH intact otherwise - and every
`redFirst` basis names what was dropped. A value that is not itself a path but carries one under
the root - an option string such as `NODE_OPTIONS=--require …/setup.js` - is kept, since it is
not a path to rewrite, and named in the basis as `kept, naming the shared root`, because a runner
reads the path inside it. Its words are read the way its runner reads them: NODE_OPTIONS as node
does, a double-quoted run being one word, and any other option string that way and as `shlex`
splits it. The throwaway holds only tracked files, so `dependency_plan` asks git
for the ignored directories of `--deps-from` (`--project` by default) and `link_dependencies`
links each `node_modules`, at any depth, and each `.venv` whose parent exists at HEAD and which
holds no link into the tree into it
entry by entry, again after every reset; a real directory of links rather than one link to the
whole directory, so a new entry a runner makes there stays in the throwaway, and `.cache`, `.vite`
and `.vite-temp` are never linked. The leaks that link opens are named, not closed: a link or
editable-install path landing in the shared tree outside every dependency directory (a workspace
package) would let HEAD's run read the fix, so the directory holding it is not linked - its reason,
naming the entry `workspace_links()` found, joins the skipped list the basis prints - and the run
is made without it: a command that never needed that directory (a unittest run by the system
python beside an in-repo `.venv`) still proves, and one that did fails for want of it. The scan
lists only top-level and `@scope` entries and the `.pth` and `__editable__` files directly under a
site-packages directory, and stops at the deadline; a write a runner makes INTO a linked entry lands in the
source checkout and nothing watches it; and the user's `~/.npmrc` and an untracked project one
never reach the run's fresh home (a tracked one arrives with HEAD), with `NPM_CONFIG_USERCONFIG`
dropped from the environment. Every basis names what was linked, from where, what was skipped and
what became of each `.npmrc`. Any other untracked dependency (generated files) still cannot run
there and comes back `could-not-prove`; and the throwaway shares the repository's git directory,
so a test that runs git in its own cwd writes shared refs.

**`proved` needs a tally, a named case of the task's own, and an assertion.** `classify_run()`
reads the house harness's line, pytest's summary (framed, or bare under `-q`) or unittest's
`Ran N tests`, and `failing_cases()` names each failing case with whether it failed an assertion,
reading only the lines of the runner whose tally the verdict came from (a passing house case may
print `ERROR: <path>` as the message it asserts on, or echo a whole unittest transcript). When the
output carries the tallies of more than one runner, the command decides if it names one (`pytest`,
`-m unittest`, a house `--selftest`); otherwise the verdict is `mixed-tally`, which prints
`could-not-prove` and names every tally it saw:
a house `FAIL` that is not a build escape or a duplicated id, a pytest `FAILED` whose reason is an
`assert`, a unittest `FAIL:`. A pytest body exception and a unittest `ERROR:` are named but are not
assertions. `proved` needs one of those failures to be the TASK'S OWN, and that is decided by a
GREEN BASELINE, not by reading output (`baseline_problem()`, `fix_problem()`, `own_failures()`):

Every run - HEAD's baseline, the task's run, the `--introduces` second run and the fix run - is made
in a throwaway reset to HEAD (a forced checkout and a clean of untracked and ignored files), with
an isolated environment of its own (`_isolated_env()`): a new empty home under every name a home
lookup reads (`HOME_VARS`, the table `tools/sweep-selftests.py` isolates its children with), a new
TMPDIR/TMP/TEMP, and `PYTHONNOUSERSITE=1`. So the runs differ only in the files laid over the tree.

1. HEAD's baseline runs in a throwaway of its own, beside the task's run, with no file of the
   task's laid over: HEAD's own test
   files, the same command, HEAD's implementation, with every declared test file new at HEAD laid
   over as an EMPTY file - except a jest or vitest one (`_is_js_test_path()`), which is left ABSENT,
   because both runners fail an empty suite (measured in `stamp-verification.py`'s design note,
   paragraph (3)). It is always made, and the stubs are why no reader of the command's
   arguments is needed: whatever the command reaches - a dotted module name, a shell wrapper, a
   discovery, a file the working tree deleted - the baseline reaches too, minus the new files'
   content. That is more than the task's cases: whatever a new file imports, inherits or loads is
   not reached either, which is why step 4 binds a credit to the task's edit and not to a file. It
   must be GREEN - exit 0 with no failure counted, or an exit 5 whose ONE runner's tally counts no
   case run and no failure (a command naming only new files gives it, and pytest gives it when `-k`
   deselects every case) - or, where a jest or vitest file was left absent, exit 1 with that
   runner's own no-test-file sentence (`No tests found, exiting with code 1`, `No test files found,
   exiting with code 1`) and no tally counting a case or a failure (`_js_none_found()`), its
   counterpart of that exit 5; the words "no tests ran" are never read alone, since a red run followed by
   an empty one prints them too, and the unittest and pytest tallies count every `Ran N` line and
   every summary line - so the fix run of step 3 is judged by all its invocations as well, not by
   its last. Anything else -
   already red, stopped, unreadable - is `could-not-prove` with the instruction to narrow the
   command to the task's cases;
2. the task's run - its test files on HEAD's implementation - is red on an assertion;
3. the fix run - the task's test files on the working tree's implementation - must be green, with no
   fewer cases than the task's run, so every failure turns green;
4. then a failure of step 2 is the task's own - a new case or an edited one - only where the runner
   locates it in ONE declared test file (`case_site()`: a pytest node id's path or unittest `-v`'s
   module, matched by trailing components because both print them relative to their own top
   directory, refused when two declared files match or when an undeclared file in HEAD's tree or
   the throwaway equals or ends with the same path - for a unittest module even on an EXACT match,
   since unittest resolves a module through `sys.path` and `test_old` names whichever `test_old.py`
   came first, while a pytest node id is a real path; the longest module prefix naming a declared
   file, so a nested class keeps its chain; or the one declared script a `__main__` or house run
   executes, spelled `./`, absolute or `-m`), the class the runner names there holds its `def`
   (`_definition()`, read by ast as each name's LAST top-level binding in its body, `_binds()`
   reading only what really binds a name: a Name target through tuples, lists and starred - never
   under an attribute or a subscript, so `New.maxDiff = None` rebinds nothing - an annotated
   assignment with a value, an augmented one, `del`, a `for` target, `with ... as`, a match
   capture, an import (a `*` import counts as binding anything), a def, a class, and a walrus
   anywhere in the statement outside a lambda; any of those after the def means the def is not
   what runs, and so does a later statement at any level of the chain that `_replaces()` the case
   on its class - an assignment with a value to the exact attribute path `<chain>.<case>`
   (`New.test_x = f` at module level, `Inner.test_x = f` in `Outer`'s body), a `for` or
   `with ... as` target spelling it, or a `setattr(<chain>, '<case>', ...)` naming it literally -
   while any other attribute of the class, and a bare annotation `New.test_x: int` that binds
   nothing, are untouched; an author who needs to wrap a case writes the decorator form on the def
   itself, which the helper reads as the def; a def in a string, in another class or merely inherited is not it), and no test file
   anywhere in HEAD's tree (`head_tree()`: `git ls-tree -r` filtered by `_is_test_path()`, read
   by one `git cat-file --batch` under the deadline) holds an ast-identical def under the same
   class chain and name (`credit_problem()`). That is keyed by the definition, not by the path, so
   a case HEAD has is refused wherever it lands - imported, inherited or loaded by a new file,
   carried by a `git mv`, or copied verbatim. A house run carries no definitions, so its one
   script is compared whole instead (`module_key()`): a script whose module ast is identical to
   one of HEAD's test files is HEAD's suite, moved or copied, and is refused. A HEAD case is
   therefore not credited unless the task edited its definition - or, under a house run, the
   script; if HEAD's tree cannot be read no case is credited; a runner that
   locates no failure is `could-not-prove`, with each case's reason; and `--case` must name a
   credited one. That rests on two
   conditions, and holds only while both do: the runs differ only in the files laid over, which the
   reset and the isolated environment provide; and HEAD's cases give the same answer on the same
   files, which the rule cannot check.

`--introduces` requires the same baseline. **What this cannot see**, each a named limit: state
outside the throwaway that a run reaches by an absolute path or through the git directory the
throwaway shares with the repository (config, refs) - HEAD's baseline and the task's run are made
at once, so either could read there what the other is writing, and the fix run what either wrote;
network or service state that changes between runs; a flaky or time-dependent HEAD case,
which can fail in the task's run and pass in the baseline and the fix run; and a house suite - its
`FAIL` lines carry no location, so a run of exactly one declared file is credited with every case
that file's run prints, including one it imported from HEAD's tests and ran itself; under pytest
or unittest, a new file that defines a case of the same name as the HEAD case it inherits and calls
the inherited one from it; any edit to a HEAD case's definition, a docstring included, which makes it
the task's case, so an edit that changes nothing the case asserts still lets a new file that reaches
it be credited with HEAD's red; and the other direction - an unchanged HEAD case the task turns red
through something else in its file (a helper, `setUp`, a constant) is not credited, and needs its
definition touched or a case of its own. A copy of a HEAD case under a renamed class or case name is
a new definition and is credited; a HEAD case in a file `_is_test_path()` does not call a test file
is not in the set a copy is compared against; a rebinding inside the block of an `if`, `try`,
loop, `with` or `match` is not read (only what the statement's header binds is); a decorator that
returns a different function than the one it decorates is not read, so a decorated def is taken to
be what runs; a `setattr` whose name is computed rather than a literal, or whose object is reached
some other way than the chain's own dotted names, is not read either; a house suite moved or copied with any edit is compared as a new file and is credited
with every case it prints, HEAD's among them; and a unittest module name, exact or trailing, also
refuses a legitimate case when an unrelated file elsewhere in the tree ends with the same path -
run the file by its path, or under pytest, to prove it.

Seven review rounds each found another way to credit a case past a RED baseline by reading two runs'
output - a relabelled case, a label carrying a per-run value, a quiet stop, a failfast set in the
file, a file the task's run rewrote - so the rule stopped crediting against a red baseline at all
rather than adding an eighth reader. What that costs is stated plainly: a command already red at HEAD
must be narrowed to the task's cases before it can prove anything, and a case whose red the fix does
not turn green is not proved. HEAD's file list is read NUL-separated (`ls-tree -z`), so a declared
test file whose path git would quote is found like any other, and every run is made with
`PYTHONDONTWRITEBYTECODE=1`, so a swapped file of the same size written in the same second cannot be
shadowed by a stale cached bytecode file. The baseline is paid on every run it is owed, the fix run
only when the task's run is red, and the payload records each one's exit and seconds. `--case` narrows to the ids or labels it names and must
name a case that failed an assertion, because the flag is chosen by the party being checked; the
basis names the case and says whether it was named or derived. A house suite whose every failure is a block that raised while being built, a
run with errors and nothing asserted, zero collected, and a bare traceback ending in a compile or
import error are `collection-error`, which prints `could-not-prove` — unless the task
**introduces the symbol**: the drive's proof passes `--derive-introduces`, which names the
top-level def, class and assignment names the declared Python implementation files add over HEAD
(and the name of a file HEAD does not have, hyphenated included), and `--introduces S` stays the
override that names one more; each symbol needs an identifier, absent from HEAD's copy of every
declared implementation file and present in the working tree's; a final error of the
import/attribute/name class naming `S` whole (pytest's `E   ` gutter is read, and a tally-less
AttributeError counts as a collection error), never a syntax error; and a SECOND run in the
throwaway, with the working tree's implementation copied in, that no longer ends on that error and
reaches its assertions. **The errors read are one table, `MISSING_SPELLINGS`, per runner**: beside
Python's final error, a house suite's FAIL line for a body or block that raised (its detail carries
the exception, and a TypeError naming the name counts there too, a keyword the task adds), and the
JS missing-module lines — vitest's and node's `Cannot find module '<spec>' imported from`, Vite's
`Failed to resolve import`, jest's `Cannot find module '<spec>' from`. A missing module counts
when its specifier, resolved against its importer, names ONE declared source the working tree
changed over HEAD (`report_module`, `changed_source`), and so does a Python import error whose
module or printed path names one; a run no tally reader matched is read for those lines too.
**An inline suite** — a declared test file only because `tests.add` names it, with none of the
test shapes — would carry the fix into the task's run with its cases, so that run gets HEAD's copy
with only the changed hunks lying inside a test definition applied (`inline_test_text`: a def named
`test*`/`selftest*`/`*cases`, or a `Test*` class, in both copies; blank and comment lines go
anywhere) and every other hunk held at HEAD; the fix run lays the whole file. One with no test
hunk, not Python, new at HEAD or not parsing is `could-not-prove` with that reason, and so is a
test-only copy that passes, because the split is read from names. A runner whose tally it does
not read is `no-tally`, also `could-not-prove`. A green run
gets no word at all (exit `1`): a test that passes without the fix is work left, not an outcome to
record. The block it prints is the executor's own `redFirst` shape, `{status, basis, at}`, and
every word it can print is one the schema's enum declares.

**`red` reports what each run of the proof cost.** The `--json` payload carries `legs` - one entry
per run it made, `{leg, ran, seconds, exit, problem}`, in the order it made them (`LEG_ORDER`) - and
`run.seconds`, the task run's own. The baseline, task and fix legs are listed whether or not they
were made: one that was not carries `ran: false`, `seconds: null` and the `why`, so a missing leg
is never read as a leg of no time (`red_legs`; the `sr4l` and `sr4n` cases hold both directions).
So is a leg that never reached its command - no time left, the reset or the dependency link failed
(`_isolated_run`'s record carries `unreached`): `ran: false`, no seconds, the problem as its `why`
(the `ul` cases); a command that started and was then timed out did run, and stays listed so.
The drive turns that into a `proof` stage of the task's timing (`drive-phase.py`, `red_reading`).

**A leg whose exact inputs did not change is replayed, not run.** Each leg is a function of what it
read, and `leg_inputs` names every field of that: HEAD's commit id, the command, which leg it is,
the working-tree files laid over HEAD (path and the sha256 of their bytes - of their code for the
task legs, below - `None` for one the tree lacks),
the stubs, the files left absent, the inline suites' overlays, the dependency plan, the code of
`HELPER_MODULES`, the interpreter's version and the environment the child inherits. `leg_key` hashes
them, and `reuse_or_run` keeps a finished leg's code, text and copied files under that key in
`LEG_STORE_DIR` under git's common directory - so it sits in no tree git reports on, and
`leftover_throwaways`, which reads `git worktree list`, never sees it - newest `LEG_STORE_KEEP`
entries, a hit refreshing its entry. A leg is kept only when it finished (a code and no problem) and
the inputs read again after it hash to the key read before it, so a file edited while the leg ran is
kept under neither version; an entry that is not whole for its key is a miss. The HEAD a leg is
keyed on is the one `red` read until the leg's throwaway exists, and the throwaway's own
`rev-parse HEAD` after (`ensure_tree` reads it), so a HEAD that moved between the two makes the
key read after differ from the one read before and the leg is kept under neither (`lr17`, with
`lr18` the allow case). A run `_concurrent_legs` tore down - an interrupt or error on the main
thread while the baseline ran beside it, or one landing before its command started - is no result
either: `started` marks the process before the teardown, and `_run_in` answers a marked run with
no exit code and `STOPPED_RUN` as its problem, so it is never kept (`il1`, `il2`; `il3` the allow
case, `il4` the answer itself). A key with no helper
digest, or a HEAD that is not a commit id - `leg_inputs` answers None for one (`lr19`) - keeps and
replays nothing. The throwaway is built when
the first leg that is not replayed needs it (`ensure_tree` in `run_red`), so a proof every leg of
which hits builds none. The payload's `legs` entry for a replayed leg says so: `ran: false`,
`reused: true`, `seconds: 0.0`, `recordedSeconds`, `key`, `recordedAt` and a `why` - the drive's
`proof_legs_said` already prints a leg that did not run with its `why`. What the key cannot see is
the content of a linked dependency directory and a test that reads a clock or the network; a
replay of such a leg is the cost of reusing one. The fix leg is the one that cost is not paid for:
it is in `UNREPLAYED_LEGS`, always run and never kept, because a replayed pass of it over a
dependency upgraded since is the one replay that would turn a red into `proved`. `lr8` holds that
every named field is in the key, `lr10` that a second proof of one tree replays the baseline and
task legs and makes the fix run again, `lr13` and `lr14` that the legs a changed test or
implementation file reaches are the ones that rerun.

**A leg killed at its timeout is kept as a timeout, and is not run again on the same inputs.** A
run started and then killed when its seconds ran out (its problem opens with `RUN_TIMED_OUT`) is
kept under its key as a timeout with the seconds it was given - every leg alike, the fix leg
included, since a timeout is never a pass - and a later ask over the same inputs (the same tree,
the same narrowed command and so the same cases) whose run would be given no more seconds is
answered with it at once, its problem saying it timed out on these same inputs and when
(`_load_timeout`). More seconds, or any changed input, runs the leg. A deadline spent before the run
started says nothing about the run and is not kept. `lr4t` holds the replayed timeout and both
reruns, `lr4u` that a leg whose pass is never replayed keeps its timeout and never its pass, `lr4`
the spent deadline.

**The task leg is keyed on the tests' code, not their bytes.** It runs HEAD's implementation under
the task's test files, so only their code decides what it prints: for the legs in `CODE_KEYED_LEGS`
the laid-over files are read by `code_sha` - a Python file's token stream without its `COMMENT`
and `NL` tokens; a file that is not Python, or does not tokenize, by its bytes - and a comment-only
edit to a test replays the task leg while the fix leg, which reads bytes, reruns (`lr15`, `lr16`).
It narrows a claim and moves no lock: `testDigest`, the lock the drive holds and the stamp stay
on bytes. The payload carries the same reading as `testCodeDigest`, and the basis of a proof
that made or replayed a task leg names that digest and the reading's limit - a test that reads
its own comments or line numbers (`inspect.getsource`, a lint over its own file) is not covered
by it. The drive holds `testCodeDigest` beside its proof, and a re-proof over test files whose code
digest did not move says they changed outside their code (comments only), with whether the task
leg was replayed (`drive-phase.py`, `comment_only`; `cq1`, `cq2`).

**`red --fix-by-gate` leaves the fix leg to the task gate.** The fix run asks whether the task's
tests pass on the working tree's implementation, which a green task gate over that tree also
shows. With the flag, a red over a sound baseline makes no fix run (`run_red` sets `fixByGate`
where it would have started one) and is still `proved` - no new word - its block adding
`fixLeg: task-gate` and its basis saying no fix run was made here and whose run the fix leg is
(`red_verdict`). The `legs` entry for the fix leg says `ran: false` with that reason
(`red_legs`), no wall time is held back for a fix run (`sweep_budget`'s reserve is zero and
`budget_clause` says why), and the labels a case id is graded against are read off the task run.
The deadline is sized, and its fit judged, for the two runs the flag leaves (`BY_GATE_RUNS`, passed
to `sized_deadline` as `runs`; `fit_problem` names the runs it was sized for). The block is
filable only with the gate run bound to it (`_filed_returns.fix_leg_problem`), and what that run
must show is in the payload under `FIX_LEG_OWES` (`fix_leg_owes`): the task run's collected count,
each file a sweep graded red with its own count, and the files swept - written only beside a
block that left its fix leg to the gate. The key is spelled once, in `_filed_returns` beside
`FIX_LEG_FIELD`, and read from there by this helper and by the drive; the per-file sweep readers
(`sweep_red_counts`, `sweep_ok_counts`) are `_evidence_io`'s, the same ones the gate records a
sweep step's counts with, so the counts a proof owes and the counts a gate run shows are read
one way. `fg1`-`fg5` hold the flag's runs and block in both
directions, `fg6`-`fg8` the deadline sized for two runs, and `fg9`/`fg10` the owed counts in both
directions.

### `plugins/audit/scripts/governance/run-agent-session.py`
One role run as a headless top-level Claude Code session in a task's tree, priced by the session's
own result. A writer dispatched as a subagent arrived with its spend folded into the main loop's;
a `claude -p` session reports its own `total_cost_usd`, and that figure is what this prints.

**Every run leaves one journal row.** After the `--record` line, `log_session` appends one
`session.ran` row through `_journal_io.append_event`: `subject`, `role`, `purpose`, `session`,
`model`, `effort`, `budgetUsd`, `costUsd`, `exitReason`, `exit`, `durationMs`, `numTurns`,
`record`, `resumed` and `lastMessage`. `exitReason` is the result's subtype when the run ended on a
result, else `refused`, `io-error`, `could-not-run` or `interrupted` (`exit_reason`), and only a run
that ended on a result carries a session id, a cost or a last message. A fact the run did not learn
is left out rather than defaulted. `usage.shareInJournal` (default true; `shares_in_journal`)
decides whether the row carries the spender and the spend: false leaves `actor.author` null and drops
`costUsd` and `modelTokens` from rows written from then on, and a row already committed is not
rewritten, since the hash chain covers it. The row's id is a `phaseId` under `--purpose phase-review` or for
a `--task` with no dot, else a `taskId`. `--project` names whose journal it is, else the checkout of
the cwd; `--purpose` is one of `PURPOSES`. The append sits in a `finally`, so an unforeseen exception
still leaves a row; a command line that does not parse, a SIGKILL, and a SIGTERM that arrives outside
the stretch `_run` arms against it leave none. It is advisory: a
row that does not land is said on stderr and the exit code is unchanged.

**The argv, and what each part is for.** `--model` takes a full model id and refuses an alias
(`FULL_MODEL_ID`), because an alias names whatever is newest on the day and two runs under one plan
would not compare. `--effort`, `--permission-mode auto` and `--max-budget-usd` come from the caller,
the budget being a per-session ceiling the CLI enforces. `--output-format stream-json` goes with
`--verbose`, which the CLI requires in print mode. `--plugin-dir` names the plugin this file sits
in, so its hooks act on the session. The writer gets no agent flag and no agent body; the reviewer
gets `--agents <file>`, built from `agents/audit-reviewer.md` through `_help.front_matter`, and
`--agent audit-reviewer`. **The session's purpose picks the flags that narrow its starting context**,
from one table (`PURPOSE_FLAGS`, whose keys are the purposes `--purpose` accepts), added right after
`--plugin-dir`: a task review gets `--strict-mcp-config` and `--disable-slash-commands`, a phase
review and a validation get `--strict-mcp-config` alone, and a writer's MCP flags come from the
setting rather than the table (below). The phase review is
not handed `--disable-slash-commands` because the project's review skill reaches the session only
through its Skill tool, and the appended disclosure carries a skill's name, description and
checklist, never its body; the agent file's `tools:` line still names Skill, so a task review's
session simply has none. `session_purpose` reads the purpose off the role when `--purpose` is
absent, by the rule the journal row files a session under (`phase_level`: a stated `--purpose` decides the
level, so only `phase-review` is phase-level, and the dot in the id is read only for a run with no
`--purpose`), and a purpose the table
does not hold is refused by name rather than defaulted. The probe behind each flag, and the three
alternatives it rejected, are in the module's docstring. `--resume <id>` appends the recorded session id and nothing else
(`session_argv`), and an id that is not a UUID is refused (`SESSION_ID`), so a value beginning
with `--` cannot reach the argv as a flag. The budget must be a finite positive number, since
`float()` also reads `inf` and `nan`.

**`--mcp none|inherit` and `--mcp-config PATH`, repeatable, are the writer's MCP servers.** The
drive passes the reading of `executor.sessionMcp` (`_config_rules.session_mcp_setting`, the one
reading the writer's command and the preflight both ask) on every writer command, so the runner's
default is never what decides. `none` (also the default of the flag) is `--strict-mcp-config`, and
each `--mcp-config` adds one absolute path after it, so exactly those servers start; `inherit` adds
neither flag, which is a writer as it ran before the key existed. A file that is not there refuses
to start (exit `2`, before `claude` is looked for), naming it, as a skill that cannot be found does;
`inherit` beside a file is refused, and so is either flag on a reviewer's purpose, since a reviewer
gets no server whatever the key says (`mcp_flags`). The project's own `.mcp.json` is never handed
over for the writer: Claude Code asks the user before starting a project's servers, and passing the
file would start them from a file a writer can edit, unasked. A project that wants them names the
file in `executor.sessionMcp`, which is that approval written down. A plain session started by
hand keeps the operator's servers, so a token comparison of a writer against one differs by this
on purpose.

**`--skill NAME`, repeatable, starts the session with those skills disclosed, not loaded.** Each name is
found by `_skill_places.resolve_skill`, the answer `/audit:doctor`'s plan-skills row asks too, in
Claude Code's documented order ("personal over project"): the user's (`_claude_home.claude_home()`)
`skills/<name>/SKILL.md`, then the tree's `.claude/skills/<name>/SKILL.md`, then this plugin's
own `skills/`; a `plugin:skill` name is read only from that plugin and never falls back to a
same-named project or user skill, and a name that could leave those directories (`SKILL_NAME`) is a
usage error. A name found nowhere refuses to start — exit `2`, naming the skill, every place
looked and that only those places are searched — because a skill the plan declares and the session cannot find is exactly the defect that
cannot be seen in a cost. A `SKILL.md` that exists and cannot be read is `io-error:`, not a missing
skill. What reaches the session of each skill is its name, its frontmatter description and its
`## Checklist` section when the file has one (`skill_disclosure`, the section cut at the next
level-one or level-two heading outside a fence by `skill_checklist`), each wrapped as
`<skill name="...">` after a preamble saying the Skill tool loads a skill's full instructions, in one
`<stream name>.skills.md` under the scratch passed as `--append-system-prompt-file`. The rest of
the body is not appended: system-prompt text goes with every call a session makes, and the body
reaches the session through its own Skill tool call, as it does in a plain session. The preamble
(`SKILLS_PREAMBLE`) also says which wins when a skill and the task prompt disagree — the prompt,
with the conflict named in the session's closing answer — because the headless writer is handed
no agent body and a prompt with no rules (`compose_writer_prompt`), and the reviewer, whose agent
body carries its own rule of the kind, is handed the same file. The sentence reaches a session
through that file alone (`ras91`, `ras91b`). The argv
carries that flag only when a skill was named, and the prompt on stdin is untouched, so a session
naming no skill is handed the prompt it was measured on, byte for byte, and no appended file
(`ras92`). The
subagent-definition `skills` field was probed on claude 2.1.307 and the session did not see the
skill, so the reviewer's `--agents` body is left as it was and its skills ride in the same appended
file. `--record` adds a `"skills"` key to its line — name, path and the sha256 of the file's bytes —
and no such key when none were named, and, once a session ran and its stream was read,
`"skillsInvoked"`: the skills its top-level Skill tool calls named, in the order first called
(`invoked_skills`; a call carrying a `parent_tool_use_id` is a subagent's and is not counted), an
empty list for a stream holding events and no such call, and no key when no stream was read or the
stream holds no event at all — an empty stream is no reading, not a reading of none. A resumed
run's stream holds that round's events alone, so its list names that round's calls alone.
A run that started a session also records how long it took (`session_timing`), after those keys
and never on the printed line, whose `stream=` runs to the end of it: `duration_ms` and
`num_turns` summed over the stretches a re-invoked session runs in, `duration_api_ms` from the last
result, as `durationMs`, `numTurns` and `durationApiMs`, and `startedAt`, the stamp the stream's
file name carries, as `YYYY-MM-DDTHH:MM:SSZ`. A stretch is told by its `init` event, an event
repeated under one `uuid` is read once, and the two per-stretch figures are summed only when the
init events pair one to one with the result events. A figure a result does not carry as a finite
number of zero or more — a string, a boolean, a negative — a per-stretch figure whose stretches
cannot be paired, or every figure when no result event was read, is left out and named in
`timingAbsent` with the reason, never written as zero; a run refused before a session started
carries none of these keys. How `tools/stream-cost.py` reads the same streams is held as values in
`STREAM_TABLE` in the suite (`ras79`), each stream run through both codes, not described here. A
stream line that cannot be parsed for any reason — malformed, or nested past the parser's limit —
is counted as unparsed (`_parse_line`) and never ends the run (`ras80`, `ras81`).
`read_sessions` in the drive reads `startedAt` and `durationMs` where a record has them and None
where it does not, so a record written before they existed is otherwise read as it was (`ras73`).
`drive-phase.py`'s `writer_argv` also tells each session whose journal gets its row and what the
row is for. `--project` is the drive's own project made absolute, a wave member's session included,
whose `--tree` is the member's. `--purpose` is `writer`, `task-review` or `phase-review`, read off
the role and the review's scope, and `validation` where `validation_dispatch` passes it (`rv1b`,
`pv1c`, `pv1d`, `pv1e`, `ww0`, `ww0b`).
`drive-phase.py`'s `writer_argv` adds one `--skill` per name `_areas.resolve_skills` returns, for
the writer, the reviewer and the validation session alike; the validation session, which reviews
at phase scope, also gets the review skill `_areas.resolve_review_skill` resolves (the
`phase_review` argument of `session_skills`) when `_skill_places.resolve_skill`, the runner's own
resolver, finds it in the project — the runner refuses to start over a `--skill` it cannot find,
so another plugin's skill is left out and the dispatch warns, naming it and the runner's reason
(`runner_review_skill`, `vk1`, `vk2`, `vk4`) — and the per-task reviewer never does (`vk3`,
through `reviewer_dispatch`). Its note of each session
(`session_note`, through `skills_said`) names a declared skill the session never invoked — a
`plugin:skill` declaration is met by a call with the bare name — or says that no `skillsInvoked`
was recorded to judge by. A resumed round is judged against the session it resumes
(`session_reading`, keyed by the `--resume` id the dispatch carried): the calls every earlier round
of that session made are joined with its own, since a skill loaded there is still loaded, and a
fresh dispatch is judged by its own stream alone.

**The prompt goes on stdin, never in argv**, because a sibling session's `pkill -f` matches command
lines; the script reads its own prompt off stdin or `--prompt-file` for the same reason. The child
runs in a process group of its own (`_proc_group.group_kwargs`, torn down whole on SIGINT/SIGTERM)
with a TMPDIR of its own under the parent's temp directory (`tempfile.gettempdir()`, so a caller's
TMPDIR is honoured) and not under the task's scratch, which the drive keeps inside the project — a
TMPDIR below it put every fixture a session's suites build inside the real checkout. A parent temp
directory with a `.git` above it (`_manifest_io.checkout_of`) is refused as `io-error:` naming it
and telling the caller to point TMPDIR at a directory with no `.git` above it (exit `5`), and
nothing else is tried. The scratch keeps `<TMPDIR name>.tmpdir`, holding the path, which nothing in
the drive reads back: it is for a reader looking for a directory the removal did not reach. The
TMPDIR itself is removed when the run ends (`_run`'s `finally`, through `drop_session_tmp`) - on
success, on a failing or missing result, on a budget stop and on SIGINT or SIGTERM, which are armed
from before the directory is made. Nothing a caller is told to read lives in it, so nothing is
copied out first; a removal that fails is named on stderr and leaves the exit code as the session
made it, and a SIGKILL still leaves it.
The child also runs without the parent's Claude session
variables, so it starts as a top-level session does and not as a child of the orchestrator's: the
names outside `CLAUDE_CODE_` that mark a parent (`PARENT_SESSION_VARS`: the `CLAUDECODE` marker,
pid, effort, project directory and the plugin's lock tokens) are dropped by name, and every name
under `CLAUDE_CODE_` (`PARENT_SESSION_PREFIXES`) is dropped by prefix, so a session variable a later
CLI release exports needs no entry. A top-level session does start with the provider and
credential switches, so those are kept (`KEEP_SESSION_VARS`, `KEEP_SESSION_PREFIXES`); the rest of
the environment is passed on, and `WRITER_SESSION_ENV` is set to the role over any value the parent
had - the mark `_config.writer_role` reads, which is how the session's hooks refuse it what they
refuse a subagent. `SESSION_SUBJECT_ENV` is set the same way to `--task`, the task or phase the
session is for, which `_config.session_subject` reads. `--traceparent` sets `TRACEPARENT` over the
parent's (`_task_timing.TRACEPARENT_ENV`): the drive passes the task's W3C trace, so the spans the
CLI exports when the operator has turned its telemetry on join one trace per task; without the flag
the variable passes through like any other, and a malformed value is a usage refusal. The runner
never turns telemetry on. The journal row names the session from the
first stream event carrying a `session_id`, so an interrupted or failed run's row names it too. Its stream is saved under
`<state-dir>/sessions/`, one file per run, with stderr beside it.

**What it prints**: one line, `session=<id> subtype=<subtype> is_error=<is_error>
total_cost_usd=<cost> exit=<claude's exit> stream=<path>`, `absent` standing for a field the result
does not carry. The cost is the last result event's, since a resumed session's results each carry
the session's figure so far. A stream with no result event, or a result missing its id or cost, is
`could-not-run` naming the stream (exit `3`) — never a zero cost. `exit_for` maps the rest: `0` a
result with `is_error: false` from a claude that exited 0, `1` any other result, `4` a budget stop
(subtype `error_max_budget_usd`, whatever claude exited with — the spelling comes from a review and
was not probed, since a probe means overspending on purpose), and `2` a usage error. A directory or
file the run needs that cannot be made or read prints `io-error:` naming the path and exits `5`,
before claude starts. Its cases are in
`tests/test_run_agent_session.py`, run against a stub `claude` on PATH; whether a live run's printed
cost equals a transcript re-price is checked by a confirming run, not by the suite.

### `plugins/audit/scripts/governance/derive-phase-gate.py`
Observe, derive, record: a PHASE's sign-off gate, computed rather than declared. `_gate_derive.derive()`
is PURE — every observation it needs arrives through a `facts` dict, and it never shells out or
reads git — so this is the one caller that gathers those observations for real and hands the
result to `derive()` unchanged. The runner never derives; it only measures what the phase
declares.

**`meta.phaseGate.derived.runner` names a `meta.buildCommands` key** — the test runner this
phase's gate is stated in terms of, carried through only as the DISPLAY label (`entry`) this
file's own lines and `testGateDerived` name, never resolved or run for a listing.
**`meta.phaseGate.derived.spelling` is that runner's own path-scoped RUN command**, carrying a
`{paths}` placeholder — the FIRST shape source `_gate_derive.resolve_shape` tries; a sibling
task's own path-scoped gate entry is read only when no usable spelling exists, because repointing
a sibling's entry has to read its slot off its words (each command's program and every option's
argument told apart from the paths it hands), where the recorded spelling states it outright, so
the recorded spelling wins whenever both exist. `{paths}` is filled by LITERAL
substitution with the shell-quoted, resolved test paths — never through `repointed()`, because
the placeholder is not a path-shaped token that function would recognize; a template whose
commands take different paths (`point_shape`'s `by_kind`) is rebuilt command by command. A `spelling` with no
`{paths}` placeholder is ignored, with a printed reason; with neither a sibling nor a usable
`spelling`, the basis is `phase-no-spelling`, unchanged. The printed lines and `testGateDerived
.shapeSource` name WHICH source supplied the shape — the sibling task's id, or the literal
`meta.phaseGate.derived.spelling` — so an operator can go read it. **The two listings
this file actually runs live under `meta.phaseGate.derived.listing`**: `.all` lists every suite
file the runner would collect, with no path filter — the FULL listing — and `.related` carries a
`{paths}` placeholder, filled with the shell-quoted union of the phase's own tasks' `files`, for
the RELATED listing. Both listings write one line of output per path and never execute a test —
a listing that ran a suite would make derivation as expensive as the thing it exists to narrow —
and both are TIMED: `fullListing` and `listing` each carry their own `durationMs` in
`testGateDerived`. Each subprocess runs through `_proc_group`, the same module `run-test-gate.py`
and `stamp-verification.py red` share, so a listing that hangs is torn down whole rather than left
running past this process's own patience.

**`meta.phaseGate.mode` ABSENT means no derivation was ever asked for** — this prints why and
writes nothing, exit 0, before a single subprocess runs.

**A `verifiedOn.command` that cannot be run or exits non-zero is its own printed skip reason**
("the version command failed"), kept apart from a machine answering a DIFFERENT version:
folding the first into the second would render as "this machine answers `None`", which reads as
an actual mismatched answer rather than as no answer at all having been produced.

**`derived-empty` IS reachable from this runner, from TWO triggers, and `_gate_derive.derive()` is
the ONLY place either is computed.** `meta.phaseGate.derived.listing.all` is the first: an ALL
listing free to run, exit 0 and name no suite (a sibling-sourced shape can never return an empty
`test_paths`, so on a sibling-sourced shape this is the only trigger) — caught before coupling,
importers, changed or last-failed ever run. `meta.phaseGate.derived.spelling` is the second: when
the shape came from THAT source and, after every arm has had its turn, `test_paths` is still
empty, substituting `{paths}` with nothing would make the gate mean either the WHOLE suite or
NOTHING depending on the runner — so it widens too, with its own reason. Both triggers write the
SAME basis word and the SAME `attribution: None`.

**A THIRD wide basis, an importer listing resolved to the full suite ("DERIVED = FULL"), gets the
SAME treatment** — `attribution` is `None` there too: the `test_paths` `derive()` had accumulated
before deciding the importer listing equalled the full one is real, but it is not what the wide
gate runs, so a caller reporting it as a per-arm breakdown would be printing a narrowed-looking
count for a gate that is not narrowed. **This file's renderers
(`_render_lines`/`_brief_line`/`_testgatederived`) are keyed off `result["narrowed"]` and
`result["basis"]` — never off whether `result["attribution"]` happens to be `None`**, because a
second, independent computation of the same arms does not know every widening trigger `derive()`
knows, and would report a narrowed-looking breakdown for a gate that is actually wide the next
time one is added — which is why that second computation, `_breakdown()`, calling `_gate_derive`'s
own arm helpers a SECOND time by hand to answer a question `derive()` already had the answer to,
is deleted; `attribution` is the only breakdown this plugin computes. The full-suite case's own
human line is the SAME honest "nothing to narrow to" headline the other two wide bases print,
with `DERIVED = FULL` and the MEASURED listed-of-full pair (read straight from `facts`, never from
`attribution`) as advisories — never a fabricated "N test file(s)" count. `testGateDerived.full`
and `--brief`'s listed/full pair are measured the same way, independent of whether `attribution` is
present, so they stay correct for a full-suite resolution even though nothing is attributed. A
RELATED listing that names none while the ALL listing names some is its own printed reason too,
distinct from a silent "nothing to report" — the importers arm contributes nothing, but says why.

**CI-only steps are a hint, never an edit.** Derivation reads runner listings and
`meta.buildCommands`, so a check that runs only in CI (a dependency-graph rule) could not be named
as missing. After `derive()` this script reads the project's `.github/workflows/*.yml|*.yaml`
`run:` steps with no YAML parser (`_gate_derive.workflow_run_commands`: inline, `|` and `>` block
scalars, continuation lines, `&&` chains outside quotes) and prints one `hint:` line per command
that no command of the derived gate contains (`_gate_derive.ci_step_hints`, pure; `_ci_workflows`
here does the reading). A step counts as contained when it sits inside a gate command, or a gate
command sits inside it, on command edges — `npm run deps:check` is not found in `npm run
deps:check:fast`. Install and shell-setup steps are not named. The hints print on the human
surface and in `--json`'s `lines` — `--brief` stays counts only — and change neither the written
fields nor the exit code. CI files of other systems that exist (`.gitlab-ci.yml`, `Jenkinsfile`,
and the rest of `_gate_derive.CI_FILES_NOT_READ`) are named as not read, so a quiet run is not
taken for "nothing more runs in CI". The cases are `dp-ci*` in `test_derive_phase_gate.py` and
`ci*` in `test__gate_derive.py`.

**WRITE, under the index lock, snapshot before, validate after, roll back byte for byte on a
finding** — the same four-step shape `set-priority.py` and `audit-task.py` already hold, reached
through `_panel_write` rather than copied, because an entry point may not import another entry
point. `mode == "shadow"` writes `testGateDerived` and `testGateBasis` only, `phase.testGate`
untouched — the wide gate still signs a shadow-mode phase off. `mode == "enforce"` writes all
three. None of the three fields is a `_manifest_io._STUB_KEYS` mirror (`id`, `title`, `status`),
so the write touches only the phase's own shard in the sharded layout (or the one file, in the
single-file layout) and never the index — one journal row, `phase.gateDerived`, names the phase,
the mode, which fields moved and the recorded basis.

**`--brief` prints the reviewer's one-line basis only** — a count of derived vs. full test files,
the coupling count, the smoke verdict, `testGateBasis` and a timestamp — never a path and never
runner output: the full human line (and `--json`'s `lines` array) carries the per-arm breakdown,
`--brief` never does.

### `plugins/audit/scripts/manifest/audit-task.py` (v0.37.0)
The non-interactive `/audit:task add` doer. The command used to dictate the conventions'
15-field new-task template into the model's hands per add — a class of error (a missed field,
a misspelled enum, a fileIndex nobody extended) this script deletes: the command gathers
answers, the script writes them the same way every time. `add "<title>"` allocates the id
under the INDEX lock (`<phaseId>.<n>` over the whole assembled manifest plus parked-proposal
reservations; gaps are never re-minted; off the development branch the id carries the branch
suffix `_id_shape` names, `P2.4-k7m`, so two branches adding to one phase cannot mint the same one), initializes every template field exactly once,
extends `fileIndex` for `--files`, heals a pending phase holding an in_progress task
(v0.37 A4, reused from `_panel_write`), writes through `_manifest_io` with
`_panel_write._write_back`'s footprint (touched shard + index only when fileIndex changed),
re-validates FROM DISK and rolls every written file back byte-for-byte on findings (exit 1),
and appends a `task.add` journal row in-process (the journal-writes hook only sees edit
TOOLS, not `os.replace` — same blindness `_panel_write._journal` covers). `--phase` absent
resolves the single in_progress phase or exits 2 naming the choices; `--skills null` writes
the explicit JSON-null opt-out (v0.37 B1); a held lock prints audit-lock's own message
(exit 3 live / 4 stale, `--takeover` to seize what a human confirmed dead). With no
`--tests-mode`, a `--tests-add` whose every path has none of the test shapes — an inline
suite, its cases in the file they test — makes the task `regression` and says why in a note
(`_inline_suite_discipline`); `scope` gives the same default to a task whose mode is absent or
`gate-only`, and leaves one somebody made `tdd` alone.

`amend <taskId> --reason` corrects a task that has been attempted without restarting it: the task is
cancelled with `supersededBy` naming a successor, the successor is added with `replaces` naming the
task, the reason and the moment, and every unfinished dependant's `dependsOn`/`blockedBy` entry is
moved onto the new id in one write under the index lock, with one `task.amend` journal row. A done
or cancelled task is refused, and a done or cancelled dependant keeps the edge it actually waited on.

**A tdd task names its case, or the write is refused.** `add` and `scope --tests-mode` ask
`_unnamed_case_refusal` of the `tests` block the call leaves: when `_expects_red_first` holds
(tdd, and for a `--fixes` task also a named case, so fix tasks are never asked) and `tests.add`
is empty, the verb exits 2 with the usage code and writes nothing, naming `--tests-add "<file>:
<case>"` and `--tests-mode regression|gate-only` as the two ways out. THE LINE ALSO PROPOSES THE
CASE (`_proposed_case`): the complete `--tests-add "<suite>: <title>"` argument, where the suite
is the one test file the task declares, else the one suite `_suites_for` maps from its declared
sources, and the case sentence is the title. Several test files, several suites or a source no
suite tests get no suite, and the line says which (the unmapped reason `_suites_for` returns);
nothing is written until the caller passes the argument. With no `--tests-mode` the
mode is the title's reading (`_change_kind_discipline`), so the line says the mode was derived and
quotes the clause that chose it (`_mode_basis`); a typed mode is reported as given. `scope` asks it
only when the call sets the mode, so a gate or file repair on a task an older plan holds tdd with
no case is not locked behind it. The validator's warning in `_manifest_phases.py` stays a warning,
so a plan written before this keeps validating; the `add --from-file` batch is not asked.

**Every option that repeats is read once, by `read_list_flags`, before any verb's door.**
`LIST_FLAG_READINGS` gives each such option a reading: `split` for the id and path lists, where
a comma separates entries, a one-entry-per-flag reading for `--tests-add`, the gate flags,
`--waive`, `--accept-open` and `--carried`, whose entries may carry a comma of their own, and
`held` for `--gate-drop`, which names an entry the gate already holds and stores nothing, so a
legacy joined entry stays droppable and `_retarget_gate_now` answers held or not held. A value
of the second kind whose every comma part reads as a WHOLE entry (`joined_parts`, over
`_manifest_phases.joined_entry_parts`, the predicate the validator's joined-keys warning reads
too) is refused, naming the repeated spelling, never split on a guess and never stored whole.
`add --from-file` reads every batch list key a list flag writes the way that flag does
(`batch_list_fields`, derived from `BATCH_FLAG_KEYS` and `PHASE_KEY_DESTS`): an item at a
`split` key is split on its commas (`split_batch_items`, before any check reads the batch), and
an item at any other key that `joined_parts` reads as several entries is refused by its field
path. `list_flag_gaps` holds the table to the
parser in both directions, which the suite's `lr1` asserts, so a repeating option added later
cannot reach a door unread; a single-value option holding a comma list (`--skills`, `--outputs`,
`--area`) is outside that walk and its readers split it themselves, so its batch reading is a
hand-written row of `CSV_FLAG_READINGS`, which the suite's `lb1` holds to the batch keys. `scope --gate-add` and
`--gate-drop` start from the gate that grades the task (`_grading_gate`): the phase's `testGate`
when the task declares none, unless the task's gate was cleared on purpose.

**`add-phase "<title>" --outcome "<…>"` is the same discipline one noun up** — the writer
behind `/audit:phase add`, and the answer to the one thing nothing in this tree could do:
append a phase to a plan that already exists. `/audit:init` synthesizes a whole plan,
`/audit:propose materialize` MOVES a parked payload, `add` needs the phase to be there, and the
only other code that touched `phases[]` was the ADO pull — so the remaining options were re-running
init over finished work or hand-editing the index. It allocates the id through
`_proposals.next_phase_id` over live AND parked ids (the same allocation materialization uses, so
the two cannot hand out one id twice), initializes the conventions' new-phase template exactly
once, appends the phase LAST (written order is the plan's order), and in the sharded layout writes
the new SHARD plus the index STUB that points at it while touching no other shard — the half a hand
edit forgets. `--outcome` is required for the reason `cancel --reason` is: a phase whose success
cannot be stated in a line is a phase sign-off cannot address. The gate comes from `--gate` or from
`meta.buildCommands` keys and the report carries WHICH, including when the answer is an empty gate.
Refusals — a live id, a task id, a parked reservation, and a sharded id whose shard FILENAME an
existing phase already occupies — all land before any write, and a rollback deletes a shard the
write had just created rather than leaving a phase body the restored index no longer points at.
The `phase.add` journal row carries the outcome in its summary, because `_journal_io.DETAILS_KEYS`
is an allow-list that drops an unlisted details key in silence. One row builder now serves every
verb here: `cancel` had its own and passed the whole viewer DICT as `actor.author`, which
`_journal_io` normalises to a null author with `via: unknown`, so every cancel row went in
anonymous and nothing on the row said so.

**`start <taskId>` is the promotion the plan gate reads.** `add` writes `status: "pending"`,
and `hooks/_config.in_progress_task_map` — what `require-plan.py` resolves an allowed path
through — skips every task that is not `in_progress`, and reads `files` alone, never a
`fileIndex` row. So a task added to a phase that is
already running has its OWN declared `files` denied on the first `Edit`, and the only
promotions were `/audit:run`, which promotes AND spawns, and a hand edit. The verb writes
exactly what `reference/orchestrator.md` → *Execute the task*, step 2 prescribes as an
orchestrator `Edit` — `status`, `startedAt`, `attempts += 1` — through the same lock,
revalidate-from-disk and rollback, with a `task.start` row carrying `changes` and `attempt`.
Widening the map to read `pending` was the other repair and was rejected: the map has three
consumers, so that edit opens every file of every pending task in the running phase at once
and deletes the per-task narrowing the gate's decision order exists for. It is deliberately
NOT idempotent — `attempts` counts spawns, and a call on a running task is the retry step 4
prescribes. A start spends an attempt unless the start it replaces spent one and the task's
`sessions` record holds no writer session under it (`_start_spends_attempt`), so parking and
resuming a task costs none; the ceiling refusal is unchanged for a start that spends — and it refuses a terminal task, a phase id, and a start that would pass
`maxAttempts` (the `blocked` transition owes an ADO echo and a human, so it stays the
orchestrator's). It also refuses a first start while a reader `_impact.owed` finds for a
declared file is neither in `files` nor waived, naming each reader and its answers —
`scope <id> --files +<reader>` or `scope <id> --waive "<reader>: <why>"`, or, when the declared
file is not the task's work, `scope <id> --files=-<path>` (`_files_delta`'s removal spelling: a
`--files` value opening with `-` takes the listed paths off the held list, refused for a path
not held and for a started task, as any narrowing is); the brief already
listed every dependant for the executor to answer, and this is the subset graded before the
work begins. The refusal names the whole set in one message. Declaring a reader can reach a
reader the task as it stands does not — a Markdown file declared whole is edited in the sections
its declared paths head, so the answer widens that region — and met one scan at a time, each
answer was followed by another refusal. So the scan repeats with every reader found so far
declared as an answer until a pass finds nothing new; such a row names the readers whose
declaration reaches it, and waiving those instead leaves it unasked, so a later start never asks
more than this one did. The refusal names the phase's other pending tasks too: every other task of
the same phase that `start` will ask (not running, not finished) and whose scan finds an unanswered
reader is listed after the started task's own lines, task id first, then its readers and its own
remedy lines, so one round of `scope <id> --files +<reader>` or `scope <id> --waive` answers the
phase instead of one task per refusal; a sibling whose scan git could not complete is named as
unsearched, never as clear. Only the refusal scans siblings, so a start with nothing unanswered
costs nothing more, and whether `start` refuses, the exit code and the nothing-written guarantee
are the started task's alone. The question is also asked where it can be answered: `add`, and `scope`
on a task `start` will ask, print the same set after their write as a warning
(`unansweredReaders` under `--json`), and the write stands. A later `scope` can widen what the
task edits, so `start` still asks: the warning is the early answer, the refusal the backstop.
`scope --phase <P> --files +… | --waive … --tasks all|ids` answers a whole phase in one call
(`_locked_phase_scope`): under one lock, each selected task that `start` will ask takes only the
part of the paths in its own closed owed set (`_unanswered_readers`'s answer), through the same
reader-note and waiver-note writers as the one-task verb, and the phase is written once and
validated once, rolled back whole on a finding. Every refusal is reached before the first write:
a path no selected task owes — a directory above a reader included — leaves the plan
byte-identical, and a running or finished task is skipped and named. Each scoped task gets one
`task.scope` row. The sibling refusal above prints this command, `_phase_scope_command`, as its
one-line remedy.
What the task edits bounds it, read off the task's own
record: a `files` entry's `:<range>` is the region of that file it edits; an entry that answered a
demanded reader while the task was neither running nor finished — a pending task holding a
spent attempt included — is recorded as a dated note carrying `reader`, whether it came as
`scope --files +x`, in a restated `--files` list or at `add --files` (one helper,
`_answered_readers`, reads all three), and that file is not
asked for readers of its own unless `tests.add`, the title or the description names it; and
`--introduces delete:<path>` / `rename:<path>` records a note carrying `removes`, which adds
the file's importers to what is asked. A scan git could not complete is passed only by
`--force --reason`, on the row. The same write stamps `meta.trailSince` on a plan that records
none and leaves a recorded one alone (`_stamp_trail_since`): the time from which the plan's trail
is meant to be complete. On the sharded layout that first start writes the index too.

**`done <taskId> --commit <sha>` is `start`'s twin at the other end**, and it exists for the
same reason: the conventions prescribed the close as a pair of hand `Edit`s, which is how one
task's completion went into the phase shard **and** the index, lost the index to a
`git reset --hard`, and turned out never to have been in the shard at all. It writes `status`,
`completedAt`, `commit`, both halves of `outcome` and `verifiedBy` in ONE write with a
`task.done` row. The SHA is required and must be an object id git can be asked about — a
branch name or `HEAD` is refused, a SHA git HAS been asked about and does not know is refused,
and one git could not be asked about at all (no git, a shallow clone) is written and reported
as unverified rather than accused, which is this tree's rule about a claim whose basis is
missing. A task that was never started is refused, because a terminal state laid over a hole
records an attempt nobody made. Closing the last open task does **not** close the phase:
`phase.status` is sign-off's to write, beside the review verdict and the merge stamp.

**A close against a commit reads the reviewer's FILED answer.** Every `done` that passes
`--commit` needs the reviewer's return filed for the task's current start, or `--intent
not-asked` with its basis; a filed answer is the one recorded, and a typed `--intent` that
differs from it, `not-asked` included, is refused, writing nothing. The rule sits in
`_locked_done` (`_close_intent`), so it holds for the plain form as well as `--from-return`;
a `--no-change` close keeps the rule it had. The same close also asks whether the branch the phase lands holds the `--commit` sha
(`_commit_reach_note`): a sha the phase branch - else `HEAD`, for a phase with no branch - does not hold is refused, writing nothing, and
when that cannot be asked (no git, a shallow clone, git not answering) the sha is written as given and the close says `NOT VERIFIED`. Under `phase`, a recorded fix task closes only
`--intent not-asked` with its basis: the phase review owes it no answer (`_fr.owed_answer`), so a
`deferred` it recorded could never be answered. `done --from-return` also takes the outcome,
`verifiedBy` (from `testsAdded`) and the red-first block — onto `task.redFirst` — from the
executor's filed return, and refuses when that return is not filed for the current start.

**`file-return <taskId> --role executor|reviewer` is the one write the drive files a
session's claim with**, run by the drive and by no agent. The claim arrives as JSON on stdin; the verb checks the shape the role's
record declares (`_filed_returns.return_problems`) and takes no path argument, refusing
one that reads as a path. **A reviewer's return is a record in the shard**, the same write
`finding <id> --role reviewer` makes (`_reviewer_record_door`, `_locked_reviewer_record`, a
`PLAN_WRITERS` row of its own): on the task as `reviewerRecord` for its current `startedAt` -
verbatim, but for the `reviewedRecord` the verb stamps on it naming the writer's record the
task holds as the review is filed (`_filed_returns.reviewed_record`) - or, under `--head`, on
the phase's `reviewerRecords` for that head, through the plan's locked write, scrubbed of
machine paths and revalidated, with one `review.return` journal row per write. It is recorded
once: a second filing for one task and start, or one phase and head, is refused and the first
stays as recorded, and a re-start re-stamps `startedAt`, so a retry records for the new start.
A reviewer return FILE an older plugin wrote under
`<evidence dir>/returns/<taskId>/<start>.<role>.json` is still read, and a record is refused
for a start that file already answers. `finding` with `--role` takes the return on stdin and
refuses every finding flag beside it. **An executor's return is the writer's claim record on the task**
(`writerClaim`, `_locked_writer_claim`, behind a door of its own, `_writer_claim_door`): written through the plan's own locked write -
scrubbed of machine paths, revalidated, rolled back on a refusal - it REPLACES the record the
task holds, as the next round of the same start or round 1 of a new one, and appends a
`task.writerClaim` journal row whose `to` is `_filed_returns.record_tag` of the record as
written; the output names the round, the round it replaced and the declared-work digest with
where it came from, or says there is none and that a close will refuse it. A return carrying no
digest - filed straight through the verb rather than by the drive - has one taken here over the
task's declared files (`_own_claim_digest`, `_verdict_binding.declared_digest_of`, `fr6`); a
return carrying a null one is the drive saying it could not take one, and is kept as it is. The plan files and the returns' folder
travel in the close commit (`_evidence_io.returns_dir`, a record path to every scoped commit),
so a clone receives the claim beside the run record it can be compared with. `done` holds the
record to its verdict as the commit does (`_record_binding_refusal`, refusing a record bound to
another tree and printing a `claims:` line for every other answer, `wcd1`), and holds the
reviewer's answer it records to the record that review named (`_fr.review_record_binding`): a
review of a round the writer replaced since is set aside, so a close that needs a review's
answer is refused and `--intent not-asked` with its basis closes, and every other answer is a
`review:` line (`wcd2`). What it cannot hold: the task id and the role are the caller's
word.

**`scope <taskId>` gives a task the fields creation could not know**, through the same lock,
revalidate-from-disk and rollback: `files`, `--tests-mode`, `--tests-add`, `--gate` /
`--gate-clear`, `--description`, `--risk`, `--blocked-by`, `--depends-on`. It RE-DERIVES
`fileIndex` rather than appending to it, so a path the task no longer claims is released
rather than left pointing at it. It exists because `/audit:sync pull sprint` imports tasks
with no `files` and told the reader to scope them while no verb could — and the plan gate
matches an edit against a running task's `files` and its graded `outputs` patterns
(`hooks/_config.in_progress_task_map` reads `files` alone, never a `fileIndex` row), so a task
holding `files: []` covered no edit of its own; `fileIndex` is derived from those `files`, and
a row of it alone opens no edit. On a task that has already STARTED what is graded is the SHAPE of the change and not
the call: `files` and `tests.add` may gain entries and nothing may lose one, which is the one
change that cannot re-judge what already happened — `_invariants.commit_scope` reads
`task.files` live, so growing the list can only turn a breach into a pass, and the plan gate
reads it forward, so growing it only ever allows an edit it was refusing. `--files +a,b` adds
to the list a task holds instead of replacing it (a `+` value beside a plain one is refused),
and `--waive "<path>: <why>"` records a reader the task answers with a reason rather than an
edit, as a dated note carrying `waives` — append-only, like the list. That is the recovery
`reference/orchestrator.md` prescribes for a plan-gate refusal, and until the shape rule
replaced a pair of independent signal checks the task the remedy names failed the gate by
construction.

**No verb here reads whether a task's gate reaches the files it declares, and none starts a
project command.** The reading used to live in `add`, `add --from-file`, `scope` and `done`,
and every placement of it there cost the verb something - the project's listings run with the
index lock held, or after its release with no teardown on a stop signal, or once per task of a
batch. It is `run-test-gate.py`'s now, an observation of a task's measured run (that module's
section says how). The short output a verb prints without `--verbose` keeps a warning naming
the id it wrote, and every line opening with a lead in `TASK_WARNING_LEADS` - the
gate-directory warning - since it is about that task's gate and names an entry rather than the
id (`_decided_lines`).

**A task's gate entry runs what it names, derived or declared.** The `tests.add` arm of
`_ordinary_task_gate` hands its paths through `_gate_derive.route_task_paths`: the sweep is
pointed at the suites it sweeps, a `.test.mjs` goes to an entry built from
`meta.buildCommands.vitest`, and a path no runner runs goes to no command - the printed basis
names each one left out and why (`_routed_clause`). When no runner runs any of them the gate is
the phase's wide one, with that said. The `files` arms route the suites they keep through the
same function (`_point_routed`), so a task naming no case gets the same per-runner gate. The
`tests.add` arm adds the suites the task's `files` declare (`_task_suite_paths`) but not one
declared only to answer a reading (`_manifest_phases.reader_paths`): the task declares it because
it reads an edited file, so it is the affected selection's at the gate - run there when it sits
one import from the change or the task edited it, owed to the phase gate otherwise. A reader no
arm selects - one reaching the edited file by path, which no import reaches - is still answered:
`_affected_tests.answer_readers` lists it under the run's `deferred` when the run leaves its
selection to the phase gate, so sign-off asks for it, and joins it to the run when the run defers
nothing (`afr1`-`afr5`, and `rdr1`/`rdr2` in `tests/test_run_test_gate.py`). `add` records its
reader notes after building the task, so it derives the gate again once they are written
(`_gate_past_readers`) and prints the sentence said of that gate, and `scope --files +` hands the
readers it is recording to the re-derivation (`_rederive_gate`); `rg1`-`rg3` in
`tests/test_audit_task.py` hold them. Before anything is written, `add`, the bulk `add
--from-file` and `scope` - a declared `--gate`/`--gate-set`/`--gate-add` and a re-derived gate
alike - ask `_gate_runs_refusal` of the entries they are about to write. It hands
`_manifest_phases.gate_entry_shape_problem` the project's sweep roots, which turns on two more
readings: a sweep entry handed a path the sweep does not run (it refuses one with exit 2), and a
suite file of the sweep run as a program without `--selftest` (it exits 2 on its usage line).
Each refusal names the entry, the path or the word, and the spelling that would run it, and
nothing is written. A project with no sweep is asked neither, and the validator - which passes
no roots - reads plans exactly as before. The check is a function of its own beside
`_files_gate_refusal`, so another write-time refusal joins those verbs as one more call.

**`retarget <phaseId>` is the same verb one noun up** — a phase's gate, area, desired outcome,
description or title, corrected after `/audit:init` or an ADO pull chose them. The title is
`--rename` rather than `--title` because the positional slot is already called `title` and
carries the phase id, and a rename is refused once the phase is on a branch: `_branch.slugify`
turns the title into the branch's slug, and the readers of that name part company afterwards —
`close-phase.py` and `manage-worktrees.py` prefer the recorded `phase.branch` while
`resolve-branch.py` composes from the title, so a renamed phase in flight has two names and no
reader agreeing on which.

**`seed ["<phase title>"] [manifest]` writes where nothing exists yet** — the one door here that
refuses the OPPOSITE precondition every other verb checks: it declines when a manifest is
already at the path, rather than when one is missing. It writes the smallest manifest that
validates (one phase, one task, template fields exactly once) with no interview and no
exploration, through `_under_lock`'s shared lock/config/release, now parameterized by
`must_exist` so this one call can ask the opposite question the other six do without a second
copy of the door. The gate is `--gate`/`--gate-clear` or an honestly empty `meta.buildCommands`
— never guessed, because nothing in this tree can mechanically tell a real lint command from a
plausible one. `VERB_FLAGS["seed"]` is `("gate", "gate_clear")` alone: it calls `_phase_gate`/
`_task_gate` directly (which read only those two flags) rather than `_build_phase`/`_build_task`
(which read `description`/`outcome`/`area`/`risk`/... off the caller's namespace), because those
reads are attributed to a verb through its call graph regardless of what variable a caller
passes at the site — sharing them would have made `seed` appear, to the suite's own AST-derived
`vf6`, to accept every flag `add`/`add-phase` do.


`signoff <phaseId> --verdict passed|skipped --summary TEXT` records the sign-off a phase's
derived `done` reads (`_manifest_io.effective_phase_status`): `review.status`, `review.outcome`,
`summary`, the claim cleared, a `phase.verdict` row - and then STORES the status that record now
derives, on the shard and the index stub: `done` for a phase with no branch, nothing yet for one
awaiting its merge, whose `done` `close-phase.py`'s stamp stores. A hand edit of `status` made on
the phase branch before `close-phase` merged it used to be the only writer, so a phase worked on
its parent branch had nothing to hand `close-phase` and stayed in_progress for ever; the verb then
stored nothing, which left the same stale value for every reader that does not derive. It refuses
open work, a task-less phase, a second sign-off and a closed phase. `done` does the same for a bug
its task fixes: `fixed` and `fixedIn` go onto the bug in the index, the one write a close makes
there.

`reopen <taskId> --reason TEXT` is `/audit:run`'s re-open, which was a hand edit of the task's
close and its linked bug. It clears the close (`status` back to pending, `attempts` 0, `commit`,
`completedAt`, `outcome`, `verifiedBy`, `intentCheck`), puts a linked bug back to `in_progress`
with no `fixedIn`, and journals `task.reopen`. It refuses a task that is not done, and one whose
phase is signed off - done, or awaiting its merge - because that verdict is not re-decided, and a
stored `done` over an open task is a finding every later verb refuses on.

`done --no-change --reason TEXT` is the one close without a SHA, for a task whose answer was that
nothing needed to change, and it is refused when the task's declared files changed since its start
(`_scoped_commit.declared_change`, read by `_no_change_refusal_basis`: a commit since the HEAD the task's `task.start` row records (`_start_head`),
touching one, or an uncommitted change to one; without that row, a commit since `startedAt` bounded
below by `baseRef` that no other task records as its own. Each entry is mapped to the git root as
`commit-task-work.stage_targets` maps it, and one outside the root is named as not asked; a declared file git ignores refuses too, since git cannot see it change, and a commit another task records as its own is named beside a refusal but refuses nothing alone): `commit` stays null and `outcome.noChange` records the reason and the HEAD
it was examined at (`_examined_head`; null, and said, when git cannot name one), which is the block
`_commit_trail.no_change_close` answers from for the doctor's no-SHA warning as well. `--intent
not-asked --intent-basis TEXT` records an intent question deliberately not put; `_done_flags_refusal`
refuses the word without its basis and every combination of the two closes' flags that names both or
neither, and `_status_facts.intent_unanswered` is what sign-off and `/audit:status` list: a done
task whose `intentCheck` is absent or reads `deferred` - still owed its phase review - and never
one carrying an answer, `not-asked` with its basis included.

`move <taskId> --to <phaseId>`, `block <taskId> --reason TEXT` and `note <taskId> --text TEXT` are
the hand edits operators kept making. `move` allocates with `_allocate_id` - what `next-id task`
prints - rewrites every reference through `_id_refs.rename`, writes `movedFrom`, and writes every
phase whose body changed plus the index through `_write_plan`, which snapshots all of them before
the first write so a refusal restores all of them. A second move nests the first as
`movedFrom.previous`; `_manifest_io.moved_from_ids` walks that chain for `_id_shape.next_task_id`,
which never mints one of those ids again, and for `_evidence_io.subject_aliases`, through which the
doctor and `reconcile` join runs recorded under an old id to the live task. `block` writes `status` and `blockedReason`
(cleared by the next `start`, whose row keeps it as the value it moved from); `note` appends one
`{at, text}` entry to `notes[]`, the one addition a started task takes. Each journals its own row -
`task.move`, `task.block`, `task.note`. `unblock <taskId> --reason TEXT` is the way past the
attempt ceiling `start` refuses at, `--force` included: on a task that has spent its attempts it
resets `attempts` to 0 and, on a blocked one, moves it to `pending` and drops `blockedReason`,
journaling `task.unblock` with the human's reason. A blocked task with attempts left has only the
block cleared and keeps its count, so a count is never reset for a block about something else; a
pending or running task with attempts left is refused (`_unblock_refusal`), since `start` still
runs it. `hold <taskId> --reason TEXT` parks a task on purpose and `release <taskId> --reason TEXT`
lifts the hold: `hold` writes `status: held` with the reason in `blockedReason` (journaling
`task.hold`), and `release` moves a held task back to `pending` and drops the reason (journaling
`task.release`). A held task is outside the ready set and the gate's `blocked-tasks` count, and it
is not finished work, so a task waiting on it keeps waiting. `hold` refuses terminal work, a
running task whose phase has a live run (`_hold_refusal` asks `_phase_holder`; a running task with
none is held and journaled as `block` journals one) and one already held; `release` refuses a task that is not held; `start` refuses a
held task even under `--force`, and `block` and `unblock` refuse one and name `release`.
`set-model <taskId> --model NAME [--reason TEXT]` changes `model` on a task that is not running
(`cmd_set_model`): the value is graded by `_config_rules.resolve_model` - an alias of the table or a
full id, anything else refused with the table listed - and a pending task (attempts spent or not), a
blocked one and a held one take it, while `in_progress`, `done` and `cancelled` are refused naming the
status. The write goes through `_write_plan`, which revalidates, and appends one `task.model` row
(`taskId`, `phaseId`, `from`, `to`, `attempt`, `reason`); the attempt count rides the journal's
singular `attempt` key, the one `DETAILS_KEYS` holds. The same model writes nothing. When
`executor.writerModel` is set the verb says it overrides the task model for the writer. `model` is
owned by the panel, `add --model` and this verb.

`finding <phaseId>`, `resolve-finding <findingId>` and `correct <phaseId>` write a sign-off's
review record, which used to be hand-edited into the shard. `finding` appends entries in the
finding shape to `review.findings` - one from `--severity`/`--file`/`--issue`/`--resolution`,
or a review's whole array from `--findings-file PATH|-` in one write - refusing a missing field
or a severity outside `_phases.FINDING_SEVERITY` before the lock (a batch whole), and refusing a
phase that has already landed (`mergedAt` set); on a signed-off phase not yet landed it records
the finding and says which verdict it arrived after. `resolve-finding` sets a finding's
`fixTask`, `commit` and `resolution` from a DONE fix task's recorded commit; `reopen` of that
task removes the commit again (`_unresolve_findings`), and a `move` renames `fixTask` with the
task (`_id_refs.SCALAR_REFS`). `correct` rewrites `review.outcome` or `summary` text on a phase
that already has a verdict and never re-decides it. Every write of `review.outcome`, the two
`signoff` paths included, goes through `outcome_with_tally`, which derives the severity tally
from the list, so no one types it. Each journals its own row - `review.finding` (one per
finding), `review.resolve`, `review.correct`.

`settle [manifest]` stores every derived value a plan carries stale - a phase's `status`, a bug's
`status` and `fixedIn` (`_manifest_io.derived_disagreements`), and any index stub fallen behind its
shard (`_manifest_io.stale_stubs`) - under the index lock, revalidated, rolled back on findings,
with one `plan.settle` row naming each value it moved. It is the command `validate-manifest`'s
warnings name, and it only ever moves a value towards the derivation: a stored terminal status and
a person's `wontfix`/`not_a_bug` win inside the derivation, so settle cannot overwrite either.
A task's derived wide gate is one of those values (`_settle_wide_gates`): a task not started whose
`tests.gateBasis` is one of the derivation's fallback words (`_WIDE_GATE_BASES`) and whose
derivation - `_rederive_gate`, the one a `scope --files`/`--tests-add` edit runs - now gives a
non-empty gate that is neither the phase's `testGate` nor the stored one gets that gate and its
basis. A declared or cleared gate carries another word, and a started task, a pending one with a
recorded attempt included, keeps the gate its attempt is graded against (`wg1`-`wg9`).
`settle [manifest] --task ID` narrows that to one task: `_settle_wide_gates` is asked about that
task alone (`only_task`) and only the shard of the phase holding it is written; a phase's or a
bug's derived value and a stale index stub stay with the whole-plan call. A task the plan does not
hold is refused with the ids it does hold before anything is written, and a task with nothing
stale is answered as having nothing to settle (`wgt1`-`wgt7`). This is the call
`drive-phase.settle_stale_gate` makes before it starts a task.

`add-phase --park` writes the same phase `add-phase` builds as a parked proposal instead
(`PROP-<n>[-suffix]`; on a side branch the reserved phase id is the placeholder `P<n>-<suffix>`,
which `_proposals.plan_for` re-mints by the append rule and `apply_materialize` renames across
the whole plan through `_id_refs` - two branches parking one each both reserved the next plain
`P<n>` before, and the merged plan carried a clash the driver reported as a conflict), because phases are minted on the development
branch: a phase id is the one id that carries no branch suffix. A live `add-phase` (or `add
--from-file` minting a phase) with HEAD on a branch other than the one the phase would fork from
is refused with the sentence its first `start` would refuse it with (`_branch.fork_refusal`,
through `_branch.mint_refusal`), and the remedies are one flag each: `--parent-branch <that
branch>`, `--park`, or a switch to the parent - naming the parent is left to the caller because a
branch a phase forks from is a trunk that mints unsuffixed ids (`_id_shape.trunk_branches`). No
git, a detached HEAD and a branch with no commit are left to `start`. The first live phase on a
side branch, parent named, prints a WARNING naming `--park`, read
back from the `phase.add` rows, which now record the branch (`_journal_io.DETAILS_KEYS`
carries `branch`). `_journal_cfg` is the one answer to which journal config a CLI row is
written and read with.

`next-id bug|prop|task --phase <id>` prints the id a hand-written record takes - a bug
(`commands/bug.md`), a parked proposal (`init.md`, `sync.md`), a bug's fix task or a moved task
(`bug.md`) are the records the model still writes by hand, and so the ids it used to compute by
hand as max+1; a moved task no longer is one - `move` takes the same allocator's answer in process. It reads the same allocator every scripted writer does, suffix and
reservations included, and writes nothing. Not `phase`: a phase is minted only by `add-phase`, which
writes it under the lock, where a task's phase is fixed before its id is asked for.

`couple --test <path> --sources <comma-separated paths> --basis-run <runId> --basis-head <sha>
[--phases <comma-separated ids>]` and `uncouple --test <path>` are the only writers of
`meta.coupling` - the record `derive-phase-gate.py`'s coupling arm reads to widen a derived gate
past what an importer listing alone would find. `couple` appends a new entry, or unions
`--sources` into an existing one for the same `test` and keeps that entry's first `learnedAt`
rather than overwriting it, because the couple is a fact learned once and re-confirmed, not
re-dated on every call. The run `--basis-run` names - and the one `add --failing-from` names - is
looked for through `_evidence_io.read_rows`, so a run the plan holds only as a record resolves as
its ledger row would, and an id neither holds is refused, exit 2, naming both places looked: the
evidence directory (and that it does not exist, when it does not) and the plan file
(`_ledger_run`). `uncouple` drops the one entry naming `--test` and refuses, exit 2, when
no entry names it - the same "an operation on something that is not there is an error, never a
silent no-op" rule every other verb here holds. `couple --test <path> --caught <runId>` is the
narrowest door onto the same key: it refreshes an EXISTING entry's `lastCaught`
to the `ts` of a full run whose runner named the test failing on a step no mute excused, and a
name the run gave that fits several coupled tests (`_evidence_io.resolve_named`) credits none of
them. It never creates an entry (a test with none is refused, exit 2), never changes `sources` or
`basis` (`--sources`/`--basis-run`/`--basis-head`/`--phases` beside it are refused), and never
moves `lastCaught` back: a catch at or before the recorded one, compared as moments through
`_evidence_io.stamp_moment`, writes nothing and exits 0 saying so. A row whose own
`selectionMiss` lists the test (`_evidence_io.own_miss`) is refused, exit 2, as `full-gate.py`
credits it no catch. Journaled as `coupling.caught`.

`bug-add "<title>" --severity low|med|high --description TEXT` (with optional `--files`,
`--repro`, `--expected` and `--actual`) is the only writer `/audit:bug add` uses for `bugs[]`: it
appends one bug in exactly the shape `commands/bug.md` spells - every key present, the unset
links `null` - with the id `next-id bug` would print, creating the list when the plan has none,
into the index alone, with a `bug.add` journal row. It exists because that shape used to be a
paragraph the model re-typed by hand on every report, and nothing checked that every key reached
the file. `--reported-by`, `--ado '<json>'` and `--ado-parent '<json>'` are the import
`/audit:sync pull bugs` makes: the verb stamps the link `origin: imported` and the parent
`source: imported` with their moments, writes no `adoParent` key for a card with none, and
refuses by name a card any record already links. `--reported-by` refuses the CI cadence's
reporter (`_status_facts.CI_BUG_REPORTER`), a mark the CI job's own status step sets aside, so
no hand-filed bug carries it; `--ci-run RUNID --phase P` writes it, refused unless that phase's
`ci` records the run with a conclusion in `_status_facts.CI_RED` - the record `full-gate.py
--ci-run` writes. `full-gate.py` itself no longer asks for it: a red run is the phase's `ci.red`
record, not a bug.

`bug-close <bugId> --status wontfix|not_a_bug|fixed --reason TEXT [--commit <sha>]` is the one
writer of a human close: the word, the reason as `notes`, `fixedIn` for a `fixed` close given a
commit, into the index alone with a `bug.close` row. It refuses a bug whose fix task is running,
one already closed, and a `--commit` beside a close that changed nothing. `add --bug` is the
link's writer and refuses a bug another live task already fixes, by name - the two halves live
in different files, and repointing one orphans the other.

`reindex` re-derives `fileIndex` from the `files` every live task declares (`derived_file_index`,
which keeps a row's order when its claimants are unchanged), writes the index alone and records
`plan.reindex`. It runs over a plan whose only findings are `fileIndex` findings
(`FILE_INDEX_FINDINGS`) and refuses any other, since those are the findings it settles; the
validator's `fileIndex` findings name it as their repair (`_manifest_crossrefs.FILEINDEX_REMEDY`).

`mute --test <path> --reason TEXT --owner NAME --until <YYYY-MM-DD> --bug <bugId>` and
`unmute --test <path>` are the only writers of `meta.muted`, the quarantine the gate runner
reads, for `couple`'s reason: one verb pair means one set of refusals on the way in. `mute`
refuses, exit 2, a missing `--bug` and an `--until` that is unreadable or already past, and
extends an existing entry only to a later day. It does not look the bug up itself: a `--bug` the
plan lacks is the validator's own finding on the revalidation, so the write is rolled back, exit
1, with the finding printed - one answer to "does this bug exist", not two. `unmute` removes
exactly the entry naming `--test`, and refuses, exit 2, when there is none. An expired mute is a
warning rather than a finding, so both run on a plan that carries one.

`record-listing --listing-all CMD --listing-related CMD --spelling CMD --verified-on CMD` is the
only writer of `meta.phaseGate.derived`'s listing pair, its `spelling` and its `verifiedOn` - what
a task gate's affected suites (`_affected_tests`) and a phase's derived gate are named through.
Each flag is required. It runs `--verified-on` under the shell a plan command runs under
(`_proc_group.shell_invocation`) and stores what it printed, refusing, exit 2, a command that
fails or prints nothing. The shape is the validator's (`_check_phase_gate_derived`): a warning it
raises about this field after the write rolls every file back, exit 1, with the finding printed,
so a `spelling` or `related` with no `{paths}` is refused in the validator's words. The write is
index-only and records `listing.recorded`, naming the fields that moved rather than the commands.
It then prints the tasks the new spelling leaves with a stale derived gate - counted by
`_narrowed_wide_gates`, the reading `settle` writes from - and `--json` carries them as `staleGates`.

`build-command <key> --command "<cmd>" [--replace]` / `build-command <key> --remove` sets or drops
one `meta.buildCommands` key on a plan that exists, the door that does not need the panel's browser
session. The command is judged by `_machine_paths.executed_value_refusal` under the field name the
panel files it under, and is written byte for byte. An existing key is refused, naming its value,
unless `--replace`; `--replace` or `--remove` of an absent key is refused; `--remove` is also
refused, naming each entry, while a phase's `testGate` or a task's `tests.gate` names the key.
A key the validator reads as reserved is refused at write time, in the validator's words: one with the derived-step
prefix, and one spelled like a joined step (`_evidence_io.step_parts` reading it as more than itself), which is
answered before the one-word rule because it carries whitespace.
The write is index-only and records `buildcommand.change` with the key, the old and the new value.

`trail-since --at <ISO UTC> --reason "<why>"` moves `meta.trailSince`, in either direction, and
appends one `plan.trailSince` row through `append_event`: `from`, `to`, `reason`, and `toBefore` /
`toGraded`, the events with no row that `_trail_audit.plan_trail` stops and starts grading. The
time must be spelled as `_utc_stamp` writes it and not be in the future. The row is a condition of
the move: with the journal off the verb refuses, and a failed append restores the plan.

`default-skills --skills a,b [--replace]` / `default-skills --remove` sets or drops
`meta.defaultSkills`, the plan-wide list `_areas.resolve_skills` reads before the areas' skills
and the task's own. The list is set whole, trimmed and deduped; an existing list is refused,
naming it, unless `--replace`; `--replace` or `--remove` with nothing there is refused; `--skills
null` is refused, since a plan-wide list has nothing above it for the task-level opt-out to stop.
The write is index-only and records `defaultskills.change` with the old and the new list.

### `plugins/audit/scripts/usage/audit-usage.py`
`/audit:usage` — token spend, attributed, rendering its own final ASCII output (no box
drawing, no ANSI, no emoji) so the command file can print it verbatim without paying a model
to reformat a JSON rollup. A ledger row the meter left `unattributed` is placed by its session's
record (`_trail_audit.placed_for`) before the filters run. With `--by phase|task|model|author|agent|day|hour|session|branch|
attr` it prints one focused table; without it, the full dashboard. Under a task table (`--by task`,
TOP TASKS) a `session-record cost` block (`session_cost_lines`) names, for each listed task whose
current start carries session records, the cost those sessions recorded (`usage_ledger.session_cost`)
with its basis - `unknown`, never a partial sum, when a session's last entry has none - beside
the table's token-priced figure; the heading says the figure covers the whole start, not the
window, because `--since` and the filters do not reach the block. A task with no such record has
no line and `--no-cost` drops the block.
`--backfill` re-reads every
transcript for the project from offset 0 and rebuilds the ledger — idempotent, and the only
path that rewrites rather than only appending. Its own lock excludes only another backfill;
each month's replace is then made under that month's lock (`usage_ledger.lock_month`), which
the metering hook's append also takes across its open-write-close - so no appender is mid-write
or holding the file open when the file is swapped, and the rows appended to it during the
rebuild are carried into the new file (`usage_ledger.rewrite_month`), a month with no file yet
included. An append that cannot have the lock within its wait writes anyway, as does a copy of
the hook older than the lock; the rewrite still carries those rows through the descriptor it
holds on the retired file, except on a platform that refuses to replace an open file, where a
row such a writer lands between the last drain and the replace can be lost. An append writes LF
line endings on every platform; a rewrite goes through `_manifest_io.atomic_write_text`, which
writes the platform's own, and every reader splits on either. `--json`'s payload also
carries `planCost` (since P56.6): `_usage_economics.plan_cost_claim`, read against BOTH ledgers
this command's project has — the usage ledger already loaded for everything else, and
`_evidence_io.read_rows` over that manifest for the gate-scope and gate-reuse comparisons, which live in
the OTHER, evidence, ledger. Unfiltered by the CLI's own `--since`/`--phase`/etc: the three
comparisons it folds together are already narrow, so a window on top would only thin them
further. It finds the manifest through `_manifest_io.resolve_manifest` (its own `resolve_manifest`
wraps that call with the CLI's `--manifest` argument) rather than requiring one: the ledger still
renders with no plan at all, so a missing manifest is a note on stderr naming
`describe_unresolved`'s places-looked, never a refusal.

### `plugins/audit/scripts/manifest/_manifest_io.py` + `migrate-manifest.py` + `commands/layout.md` + `commands/migrate.md` (v0.15.0)
The **sharded manifest layout**. `_manifest_io.py` is the dependency-free dual-format loader/writer:
`load_manifest` reads BOTH the single-file form and the v3 index+shards form into the same assembled
dict (so every script + hook stays format-agnostic — it's wired into all five scripts' `main()` and
`hooks/_config.in_progress_task_map`); `split_manifest`/`save_sharded` write the sharded form (index of
`{id,title,status,shard}` stubs + `phases/<id>.json` bodies) atomically. The stub's `status` is a
MIRROR — the body is the source of truth and `_merge_phase` lets it win — kept because execution
order has to be computable without opening a shard, which is what the layout is for; it is refreshed
only when the value it copies moves, so a phase's own transition writes the index while the work
inside it writes only that phase's shard, and parallel phase branches still touch one stub each. A
run `claim` is not mirrored at all: it is per-run coordination with no reader that may not open the
shard.
`join_manifest`/`save_single_file` are the counterparts that write the assembled dict back out as one
file, and the one thing they own beyond the write is putting `meta.version` back down — `LAYOUT_VERSION`
is where both writers take that number from, because the layout has TWO independent readings
(`is_sharded()` over the phase stubs, and the version) and a file they disagree about has no layout at
all. `migrate-manifest.py` — driven by `/audit:layout`, of which `/audit:migrate` is the kept
legacy spelling — converts in EITHER direction — `--to=sharded|single-file`, defaulting to
sharded so every invocation predating the reverse still means what it meant — under one discipline:
validate source → refuse mid-run (unless `--force`) → backup `.bak-<UTC>` (under the ignored `.claude/audit-backups/`, never beside the plan) → write → re-read and check
the result both validates AND reads as the layout asked for → restore on failure. `--renumber` repairs
duplicate `BUG-` ids in either direction, `--dry-run` previews. Going to single-file then moves the
emptied shard directory aside under a `.bak-<UTC>` name in that directory — one `os.rename`, so it cannot half-apply and
nothing is deleted — as the last step, after the result has validated, because it is the only mutation
restoring the index does not undo. No lock is taken in the script: the index lock belongs to the
command driving it, and since that claim is the session's, a gate of the same session is answered
as its holder and can write mid-conversion — so just before its save the converter reads the plan
again and refuses, naming the change, when it no longer assembles to its first read. Locks moved to the shared git dir(two-tier: index + per-phase-shard); ids allocate under the index lock; bug status is derived from the
linked task (so runs never write `bugs[]`). Schema bumped to v3 (phase requires only `id`/`title`; adds
`shard`/`claim`). Fully back-compat — v2 manifests keep working, migration is opt-in.

The module also owns WHERE the manifest is: `resolve_manifest(project, explicit)` answers the
explicit argument when one was given, else `.claude/audit.config.json`'s `manifestPath`, else
`docs/audit/audit-plan.json`, and returns every place it looked so `describe_unresolved()` can
name them in a refusal. A config naming a path that does not exist is never followed by the
default — that would silently render some other plan than the one the project points at — so
`resolve_manifest` reports no path found there instead of falling through.

**It is also the one door a plan file is parsed and saved through, and the door refuses a key
written twice** - the shape a merge resolved by keeping both sides leaves. `parse_json_text()` is
the parse: an object hook builds a plain dict and compares lengths, so a file writing each key
once pays nothing more, and an object that wrote one twice comes back a `DuplicatedKeys` naming
the keys, with the JSON pointer of each beside the document. `read_json()` (for a plan document:
`meta` or `phases` at the top, or a phase body), `read_plan()`, `load_manifest()` and
`load_manifest_at()` raise `DuplicateKeyError` - a `ValueError`, so it travels every channel an
unparseable plan already used - naming the file, each pointer and the hand step;
`raw_atomic_write_json()`, which every JSON save here reaches, refuses to replace a target that
writes a key twice, and `save_sharded()` asks every target before its first write;
`check_plan_text()` asks a text a caller is about to write itself (the merge driver, which keeps
its own `_write` because what it writes is TEXT - a rendered plan that may hold conflict markers,
which no JSON saver can take - so it asks the door of each text before its first write instead of
handing the door a document);
`written_twice()` lists every key written twice in the index and each shard for the validator.
**How the one door is held:** `tests/test__manifest_io.py`'s `kt9` derives the plan writers from
`_deps.PLAN_WRITERS` and follows each write chain (the writers lint's own `_pw_units`/`_pw_sites`)
until it passes a `PLAN_SAVERS` function, and derives the plan readers as every function under
`scripts/` and `hooks/` calling `json.load`/`json.loads` on a file `_deps._pw_tie` ties to the
plan, or whose parsed value is used as a plan - handed to a callee named for a phase, plan,
manifest or shard (`_phase_body`), or read at `phases`/`meta`/`fileIndex`; a chain reaching a write
another way, or a reader parsing another way, fails by name unless it carries a reason in that
suite's table. **One reader is lenient on purpose:** a merge's BASE (`read_base_plan`,
`load_manifest(..., as_base=True)`), which is read only to tell which side changed what and is never
written back, reads a key it writes twice as UNKNOWN (`without_written_twice` puts an
`UnknownInBase` there, equal to nothing) - so a duplicate committed and then repaired on both
branches blocks no merge, two sides agreeing on the key merge, and two differing conflict on the
whole value, with neither copy deciding. One rule covers a scalar and a container: under a
container written twice the base holds no record, so no id there is ever counted as minted on
both sides, the driver's conflict says the base writes it twice instead of offering
`--renumber`, and `resolve` renumbers nothing (`mk9`, `mk10`). **What it cannot see:** a JSON file
`read_json()` is handed that is not plan-shaped keeps the last copy (a config, a cache); a reader
the tie does not reach - a path built from no plan name whose parsed value is only returned, and
used as a plan by a caller; and the hooks, which are importless and reach
this module by path: `_config._read_manifest_assembled()` calls `load_manifest()` and turns its
refusal into the reason `manifest_state` carries as `unreadable` - the gate denies on it, SECURITY.md
says how - and when the module cannot be loaded its own fallback reads the index file alone,
refusing a key written twice there with a parse hook of its own (a second copy of the rule that
`tests/test__config.py`'s `gu3` holds) but reading no shard, so a shard's duplicate is not seen on
that path.

### `plugins/audit/scripts/manifest/_manifest_merge.py` + `merge-manifest.py` + `_merge_install.py`
**The manifest merged by record, so appends stop conflicting.** Every structural writer appends at
a list tail - a phase, a task, a bug, a `fileIndex` row - so two branches that each add a different
record write the same lines and git's line merge stops, in either layout: sharding moves a phase
RUN into its own shard, but every record that is ADDED still lands in the index. `_manifest_merge`
(pure) merges three parsed documents: records matched by `id`, a `fileIndex` row as a set of
task ids, fields three-way - except a value that is ONE ACCOUNT of one event, which merges whole.
A run record and its pointer, a CI run, a merge stamp with its head, a sign-off's verdict: merged
field by field, a red on the base, a green on one side and a newer red on the other conflicted on
the run id, the moment and the duration alone, and keeping one side there read a red back as
passed. `MERGE_UNITS` names every object value the schema declares on a kind the merge walks into
as `whole` (sibling keys grouped where they are one account together), `newest`, `container` or
`map`, and `tests/test__manifest_merge.py` walks the schema and fails on one no row names. A
`newest` value - `meta.lastFullRun`, `meta.lastMeasuredFullRun`, each meaning "the plan's newest
one", and a phase's `drive.stop` and `drive.answer`, the drive's newest stop and answer - is
whole and one key per row; changed on both sides it is the side whose `NEWEST_MOMENT`
(`at`, in the recorder's stamp form) is later, never a blend, because a full run or a drive on
every branch is ordinary work, and a conflict only when the moments tie or one is unreadable
(`nw1`-`nw8`, and `nd1`-`nd3` for the drive's record). A task's `sessions` is a list, not an
object, and its row's verdict is `by-start`: each entry names the start it belongs to and a new
start replaces the list, so changed on both sides it is the entries of the newer start either
side holds, each session record once - by role, sequence and session id, or whole for one with
no session id - and where the sides hold one differently the same one is kept whichever side is
ours (`_merge_by_start`, `ms1`-`ms3`); a side that is not a list of records is a conflict. A
phase's `reviewerRecords` is a list too, with the verdict `by-head`: a review is recorded once per
head, so changed on both sides it is the union by head, the base's records in the base's order
and each side's additions after them sorted by moment and head, so the merge reads the same
whichever side is ours; one head recorded differently on the two sides, or a head the base held
that a side dropped, is a conflict (`_merge_by_head`, `mh1`-`mh3`). `meta.trailSince` is `earliest`: two checkouts cut from an unstamped plan each stamp
their own first start, and the earlier stamp is the merged one, as it is when both sides moved
a recorded one with `trail-since` (a move on one side alone is taken as it is) (`_earlier`, `es1`; a stamp not
in the recorder's form stays a conflict, `es2`). A task's `reviewerRecord` is
`newest`. A task's `startSnapshot` is `whole`: two branches re-recording one start are one
conflict, never a marker taking a field from each, and a close's removal on one side survives a
side that left it alone (`mss1`, `mss2`). A group of sibling
keys - a task's status with the start, block or close that moved it, a gate derivation with its
basis, a finding's disposition - is no schema object, so the suite finds those by their WRITERS:
an AST scan of every `.py` under `scripts/` for the constant keys one function writes to one
target, or puts in one dict literal or `dict(x, k=...)` call, read as keys of every kind they
fit, and named at the line of its first write. A row is one verb's account and two rows may
share a key - a task's start and its close both write the status - so `_units` merges each row
whole and joins the rows both sides changed with every row sharing a key some side moved: a
start against a close is one conflict, and so is a start that moves the status beside a
re-recorded red-first proof, since the close's row holds the status too and so changed on both
sides - landed apart, the close would pair one side's status with the other's proof; a retry that
moves no status beside a re-recorded proof is two clean merges. A co-write fails unless the merge, performing it two ways on two sides, makes it
one unit, or the suite gives its reason (a bug's close appending to the notes, a log a person
also writes, carries its cost there); a group the table holds must be written together somewhere
or carry its reason (a decision, which a person writes). A phase's status is in no row, and the
suite says why and what that costs. The scan cannot read a key computed at run time or a record
two functions write; its docstring lists those. The shapes it does read are named once
(`SCAN_READS`), each branch of the scan is guarded by its name, and a case holds one fixture per
name both ways: each fixture is found with every shape read and lost with its own shape left
out, so a deleted fixture or a branch that stopped reading is red by name. A container holding a record of a kind the table names - a
proposal's parked phase - merges as that kind (`REF_KINDS`, held to the schema's `$ref`). What stays a
conflict is what a human must decide - one field changed two ways, a whole value changed on both
sides, delete against change, and the same id added twice with different content, which is never
renumbered. The order is symmetric - base order, a side's additions after the record they followed,
tail runs at the tail, ties by a natural sort of the run's first id - because phase order is
execution order and merging in either direction must produce the same bytes. `render` does not
patch markers into one document: it renders each side WHOLE, every conflict resolved that side's
way, and the marker blocks are the line diff between the two, with every line of a conflict's value
kept from matching the other side's - so each conflict is ONE block, and no way of keeping a side
per block holds a value neither side wrote. A block around one value cannot own
the comma on the sibling before it - a deleted last record, or two adjacent conflicts, left it
dangling - while two complete documents are valid JSON by construction, so keeping one side
throughout reproduces that side's document exactly. A value that is new on both sides merges as if
the base held an empty one of its shape (a `fileIndex` row two branches both create is a union);
a RECORD new on both sides is an id collision, and so is a shard `git` reports as added on both.

`merge-manifest.py` is the driver git calls with `%O %A %B %P`, and `install|uninstall|status`.
What git does with a driver was measured rather than read (git 2.50.1, recorded in the module
docstring): a driver that fails without writing leaves `%A` as ours with NO markers, and an exit
above 128 aborts the whole merge - so every failure path writes git's own line merge before exiting
1. **No file it writes holds a key twice.** Every side, reading and output is parsed through
`_manifest_io`'s door (`parse_json_text`; the module calls no `json.load` of its own, `mk5`): a
side writing a key twice is not merged by record but left as markers with each key named, a line
merge that comes out clean holding one - each side adding the same key in a different hunk - is
written as one whole-file block instead. The merged text and every text `resolve` writes are also
asked by `check_plan_text` first, but that is a belt for the renderer and not what holds this: a
text rendered from dicts cannot write a key twice, so the ask raises only if the renderer began to
emit one. A merged single-file plan is revalidated and only findings NEITHER side had fail it; an index or
shard cannot be validated alone and the driver says so. git config names a POSIX-sh shim under the
git common dir, never the plugin cache (which moves on every upgrade): the shim records the plugin
root, and when that root is gone - or the driver exits non-zero with `%A` unchanged, the
ImportError shape - it runs `git merge-file` itself. `resolve <plan> --renumber ours|theirs` answers the one collision the
branch suffix cannot prevent (two clones minting on the development branch): it reads the three
plans from the merge's COMMITS rather than from git's stages - in the sharded layout a phase minted
on both sides with one title merges its index cleanly and conflicts only in the shard file, so the
index has no stages to read - renumbers each id both sides minted on the side named through
`_id_refs`, merges again, and writes the plan through `split_manifest`, each file rendered against
the one conflict list. Because nothing it writes was read from the work tree, it first asks every
target, under `index`, whether it holds only what the merge or `resolve` itself put there, and
writes nothing when one does not (the evidence section's rule paragraph has the three states).
Its refusal of a merge with no id to renumber, and its stray refusal, also name, by file and
path, every whole value a plan file holds that is
neither the base's, ours' nor theirs' (`_manifest_merge.foreign_values`, each marker block still in
the file read once per side, a diff3 base section in neither reading) - a run typed together from
both sides, or one recorded while the merge was stopped. A side it renumbered counts as that side
under its new ids, so a block kept from it after a first `resolve` is not called foreign. A file
both sides hold alike is passed over after one parse when it still parses to what they hold -
walking every shard cost the resolver seconds on a plan of this repository's size - and walked
like any other when it does not, so a run recorded there while the merge was stopped is named by
the refusal of a merge with no id to renumber too. It cannot see an edit made after it has run,
and a file the edit left unparsed is the plan reader's to report.
`.gitattributes` gets the manifest and its
shard glob; a clone that has not installed falls back to git's own line merge, which is why that
file is safe to commit. `_merge_install.replay_merges` is the doctor's measurement of what the
layout has cost: the recent merges whose two sides both changed the plan, replayed with
`git merge-tree --write-tree` and the driver swapped for `git merge-file`, which is what a
clone without it runs - a phase-count threshold would be a proxy for this number, and the
history can simply count it. It refuses `git log -- <plan>` on purpose: that history
simplification drops a merge resolved by taking one side. `_merge_install` names the install's pieces once - the block's text, and whether a diff is exactly that block (`is_install_block_change`, which `guard-bash-writes` asks) - and reads them
back, because `merge-manifest status` and the doctor's `merge driver` line must give one answer and
a doctor module may not reach an entry point. Cases: `tests/test__manifest_merge.py` (the merge) and
`tests/test__merge_install.py` (locating, and a quoted root read back), `tests/test_merge_manifest.py` (real git: the field report reproduced as a control, both
directions byte-identical, sharded, a stale shim, a driver that dies before writing, and
`rr1`-`rr10`: two branches that each recorded a run, merged through the installed driver and
resolved by hand - the stray refusal naming a mixed record, a run recorded in a shard both sides
hold alike named by the no-collision refusal, and, as allow cases, a block kept after `resolve`
renumbered a side, a bug fixed beside a notes edit and a finding's resolution beside its fixing
task, while a finding accepted against carried stays one conflict).

### `plugins/audit/scripts/manifest/_id_shape.py`
**Ids two branches cannot both mint.** Every allocator is max+1 and max+1 is taken on one branch,
so two branches from one base both mint the next id and the record merge can only report the
collision - which side keeps the id depends on which was published first. Off the development
branch (`_branch.parent_branch`'s answer, plus every phase's own parent) an id carries a
three-character `[0-9a-z]` suffix drawn from the branch name: `BUG-12-k7m`, `P61-k7m`,
`P60.6-k7m`. The number ignores the suffix, so ids keep their order; a task in a phase already
carrying this branch's suffix does not repeat it. The alphabet is what a lock name, a shard file
name and a lower-cased branch component all take unchanged. `_manifest_vocab.ID_SUFFIX` is the
suffix's one spelling, read by `BUG_ID_RE` and by the allocators. What it cannot prevent - two
clones minting on the development branch itself - reaches the merge, which names it.
`current_branch` keeps git's answer per directory while the bytes of the HEAD file git reads hold:
the file is found on every call by git's own discovery walk - a `.git` directory, the directory a
`.git` file's `gitdir:` pointer names (a linked worktree's own HEAD), or a bare git dir - and an
answer is kept only when it is the name those bytes spell; a walk meeting no repository keeps git's
None until one appears on the way up; a `GIT_DIR`-family variable keeps nothing. Cases:
`tests/test__id_shape.py` (`is16b`, `is18`-`is27` for the memo, both directions).

### `plugins/audit/scripts/manifest/_id_refs.py`
**One id renamed everywhere the plan points at it.** `materialize` rewrote the references inside
its own payload and no other, and the merge driver's resolve verb needs every field - a rename that
misses one leaves a `blockedBy` that can never clear or a `fileIndex` row granting an edit to no
task. So the fields that hold another record's id are listed once (`SCALAR_REFS`, `LIST_REFS`, the
ids themselves, `fileIndex` values, every proposal payload), `phase_mapping` carries a phase's
tasks with it by prefix, and `collisions` refuses a rename onto an id the plan already holds before
anything is written. `movedFrom` is never rewritten: it is history, and rewriting it would make the
record say the move never happened. `renumber_duplicate_bugs` keeps its own logic on purpose - two
duplicates share one id, so no old->new mapping can tell them apart; only the bug's `taskId` can.
Cases: `tests/test__id_refs.py`.

### `plugins/audit/scripts/manifest/migrate-json-encoding.py`
**One JSON escaping, and the pass that gets the tree to it.** `_manifest_io.atomic_write_json`
used to take the escaping as an argument, so two writers produced two byte shapes for one
document: a title carrying an em dash came back re-spelled whenever the families alternated, and
a shard merge that should have shown the lines that moved showed the lines that were re-escaped —
on exactly the parallel phases the sharded layout exists to make possible. `json_document` is now
the single choosing site (literal UTF-8: the operator's editor and the merge tool already produce
it, and they are the two writers this plugin cannot change), `atomic_write_json` writes what it
returns and takes no encoding argument, and `_deps.json_encoding_violations()` fails the build on a
call site that passes one, on a choosing site that stops spelling its keyword, and on a writer that
serialises on its own. This command is how files written before that catch up: pointed at ONE
manifest it rewrites the index and every shard that index names — nothing else, and a `shard`
value pointing outside the index's own directory is refused by name rather than followed. The pass
is all-or-nothing: index lock → read and judge every owned file before touching any → refuse the
whole run on one that cannot be read or parsed → validate the assembled manifest **before** the
save → write only the files whose bytes change, atomically → re-read from disk and validate again,
rolling every file back byte for byte if it does not stand. It always reports all four classes,
including the empty ones, because "there was nothing to do" and "it never looked" are different
answers. `--dry-run` previews, `--json` emits the same four lists as the human report.

### `plugins/audit/scripts/report/render-report.py` (v0.5.0)
Manifest → self-contained `audit-report.html` + `.md` (inline CSS, zero network fetches):
phase progress bars, task tables, bug rollup, ADO links. Consumes audit-status's rollup
(single source of truth). Every manifest string is HTML-escaped — manifest content is
untrusted — and only http(s) URLs render as links (`javascript:` degrades to text).
The report's CSS/JS live as ordered feature parts under `scripts/ui/report-css/` and
`scripts/ui/report/`; `_report_ui.py` reads them at import with explicit utf-8 and assembles the same `_CSS`/`_SCRIPT` constants
byte-identically — the rendered report page stays a single self-contained file regardless.
What is left in this file after the split is `main()` — argument parsing, the manifest
read, the theme resolve, the files it writes — plus `_verdict`, and the cases that
read a report `main()` actually wrote into a temp directory. Those cases pin the emitted
DOCUMENT (its markup, its emission order, the stylesheet, the embedded script), so they can
live nowhere else: a fragment module cannot render one. It reads the plan's unreadable run
records once (`_evidence_io.plan_unreadable_records`) before anything prints a tests word, and hands the
answer to both rollups and the evidence load, so a subject whose own record cannot be read reads
`unreadable` in the page and the Markdown twin. Its `<manifest>` positional is optional
too, resolved through `_manifest_io.resolve_manifest` the same way the other first-contact
commands are; `describe_unresolved` is what it prints to stderr, then exits 2, when neither the
argument nor the config nor the default names a file that exists. `--selftest` (includes XSS
cases).

**Paper gets one table per phase; the screen keeps one table.** The page emits a single
`table.phases`, and sorting, the phase order and the filters all move rows inside it. Chrome's
renderer, though, runs out of memory paginating ONE table across many pages — what it holds grows
with that table's rows times the pages it spans — and a long plan crashed Save as PDF outright
(`page.pdf` too). So `ui/report/exports.js` cuts the rows into one table per phase on
`beforeprint`, each part with its own copy of the column headers, and moves every row back, in
order, on `afterprint`; both events fire for the real dialog and for a headless `page.pdf`.
`ui/report-css/print-segments.css` fixes the parts' column widths so they read as one grid, moves
each segment's page break onto the part that opens it, and hides other segments' parts when one
segment prints. `tools/check-report-interactive.mjs` checks the cut, the grid, the round trip, and
that a page grown past the crashing size prints within a time bound. **With JavaScript off nothing
is cut**: the plan prints as the one table it always was, and a long enough plan can still crash
the printer that way.

### `plugins/audit/scripts/report/_report_page.py`
The report as a whole document, moved out of `render-report.py`: the report's vocabulary
(`_plural`, the gate's condition labels, which optional columns a plan has earned), the
phase-row builder, and `render_html` itself — the function that glues `_report_html`'s
fragments and `_report_usage`'s section into one self-contained page, or (with
`fragment=True`) into the same page with no document wrapper, for a Claude Code Artifact
whose host supplies its own. Its place in the table is what its own edges decide. The verdict at the top of
the report is `/audit:status`'s own word, so `render_html` takes `verdict` as an INJECTED
callable and `render-report.py` supplies `_verdict`. That injection used to be forced by the
module map — the gate was reached through `_loader` as an entry point, so calling it from
here would have been a helper reaching up — and it has not been since the gate's conditions
came down to `_status_facts`, which this module already imports for one
predicate. What keeps it is the stronger half: a renderer computing the verdict out of the
same facts would be a second opinion beside the command's, free to disagree with the word a
reader was given on the terminal. With no verdict supplied
the hero renders the "could not be evaluated" state the product already has for a gate that
raises: an honest unknown, never a fabricated Clear.

### `plugins/audit/scripts/report/_report_md.py`
The report's Markdown twin, `render_md`. It could not stay behind when `render_html` left:
the HTML page embeds this output base64-encoded as its "Download .md" payload, so
`_report_page` calls it — the single edge that makes the split two files rather than one
(`_report_page → _report_md → _report_html`/`_report_usage`, one way, no cycle). It escapes
only the Markdown metacharacters that would break a table (pipes, newlines) and passes raw
HTML through to whatever renders it; `render_html` is the hardened output for an untrusted
source. It also keeps the manifest's own machine vocabulary and the manifest's own phase
order, where the HTML segments and re-words: this table is read by GitHub and by `diff`, and
reordering it would change every diff against an earlier render for a presentational reason.

### `plugins/audit/scripts/report/_report_ui.py`
The report's CSS and inline JS, off disk as the ordered feature parts under
`scripts/ui/report-css/` and `scripts/ui/report/`, behind the `scripts/ui/shared/` parts both
surfaces join, mirroring `_panel_ui.py`'s split so both
surfaces follow one convention. Each `_PARTS` tuple IS the load/cascade order, and a part
nothing joins is a feature that silently never ships. `render-report.py`
used to carry `_CSS`/`_SCRIPT` as raw-string literals (plain CSS plus `_ui_theme.TOKEN_CSS`,
and a whole `<script>...</script>` block) that no editor highlighted and no linter looked at;
this module reads the real files at import with explicit utf-8 and reassembles the same two
constants byte-identically, so the rendered report page stays one self-contained file even
though its source no longer is.

### `plugins/audit/scripts/report/_report_html.py`
Pure HTML fragment builders moved out of `render-report.py`: escaping, chips/badges, table
cells and the filter panel, over already-computed values only — no layout decisions, no usage
data, no whole-document assembly (that lives in `_report_page.render_html` /
`_report_md.render_md`, which call these dozens of times and glue the fragments together).
Every manifest value is untrusted JSON, so
each fragment routes through `e()` before it reaches the page, and `_safe_url` is the one gate
a URL passes before it may become an `href`. `render-report.py` keeps thin aliases so its
existing call sites and selftest are unchanged.

### `plugins/audit/scripts/report/_report_usage.py`
The report's Usage section, moved out of `render-report.py` as its largest single block — and
then cut into five, because at 1,477 lines it was five subjects sharing one file. What is left
here is the **order**: `_usage_section` assembles the block, and `_usage_payload` emits the one
`<script>` blob both halves read (the per-day data layer the range scoping and the heatmap
navigation both need, in a page with no server to ask). Two rules shape the whole section, which
is why they are stated here rather than in a piece: **restraint on first paint** (one dominant
chart plus three ranked lists, the rest behind a disclosure), and **every number states its
basis** (rate date, attribution coverage, sample size) or it does not render. It moved up one
layer, which is the whole structural cost of the cut; `_report_md` reads the Markdown twin
directly for that reason. Every name the five pieces hold is re-exported here as the same
object, so `render-report`, `_report_page` and this section's suite kept their imports.

### `plugins/audit/scripts/report/_usage_viz.py`
How the Usage section formats a number and draws a bar — the primitives all four other
pieces read, and nothing in it knows what a phase or an author is. The **one divide rule in two
answers** lives here: `_fill_pct` and `_hover_share` answer "there is no whole to divide by"
differently on purpose, because a bar never travels alone (its count is printed beside the track,
so an unmeasurable width draws an empty track) while a tooltip line does (so it must say `?`
rather than a confident `0%` that reads exactly like a measured one). Both go through
`_fmt.share_pct`/`fmt_share`, once per divide — **no `or 1` anywhere**, which fabricates a
denominator rather than guarding one. Also the token/cost/share wrappers over `_fmt`, the
categorical slot assignment (by NAME, so re-sorting a chart cannot repaint the survivors), `_tip`
(written once, used as both the native `title` and the styled tooltip payload), and the sparkline.

### `plugins/audit/scripts/report/_usage_load.py`
The Usage section's **only** read: `load_usage()` turns the ledger into the dict every
other piece renders from, and returns `None` when there is no ledger — the section then renders
as nothing at all rather than as an empty frame. A row the meter left `unattributed` is first
placed by its session's record (`_trail_audit.placed_for`). Deliberately not taken from `audit-status.rollup`
(the rollup is printed into a model's context, so the bulky series are computed here instead of
carried through a payload nobody reads). The comparison window is anchored to the **ledger's own
last day**, not the wall clock, so a committed example report is byte-stable across re-renders
and a shipped fixture cannot rot into a staleness warning on its own.

### `plugins/audit/scripts/report/_evidence_view.py`
The test-gate column's **only** read: `load_evidence()` turns the evidence ledger and
the plan's `testEvidence` pointers into one view per task and per phase, and returns `None` when
the plan points at no recorded run — the badge column is then not earned, the drawer grows no
third group, and a manifest written before the field existed renders byte for byte as it did.
**The ledger is the truth and the pointer is a cache**, so every verdict rendered is read off the
row the pointer names; a pointer naming a run this checkout does not hold is its own state
(`Pointer without evidence`) rather than a silence. It hands `_evidence_io` the manifest actually
being rendered rather than the one the project config names, for `find_ledger_dir`'s reason one
directory over: resolving off the config would attribute one plan's runs to another plan's tasks.
The vocabulary and the view derivation itself live in `_report_html.py` — the badge is the STATUS
and the observations are separate marks beside it, because a gate can fail *and* rewrite the tree
and one word cannot carry both.

**A done task's commit outranks the pointer.** When the commit the plan records for a done task
carries a recorded verdict in its trailers (`_commit_trail.plan_verdicts`, read here because this
is the module that touches the world, and `_status_facts.trail_verdict` deciding whether it is
read), the badge's word is the trailer's, the view's `source` is `trailers` and its sentence names
the commit and the run; the ledger row of that run still supplies its observations when it is
there. A plan with no pointer at all earns the column when such a commit exists. Every other view's
`source` is `ledger` when the plan points at a run.

**A subject whose own run record cannot be read reads `unreadable`.** `_evidence_io.plan_unreadable_records()`
is the one read of the run records a plan holds that are not the record's shape (one whole-plan
entry when even that read raises, never an empty list that every subject would read as
all-readable); `render-report.py` asks it once and hands the entries to its
rollups and to `load_evidence(unreadable=)`, and the panel's `build_state` hands them to its
rollup. `_view_for` asks `_status_facts.evidence_row` - the door the status render's tests word
comes through - and a subject it answers `unreadable` gets a view with that key, the reader's own
sentence for the record as its note, no run and no earlier runs. Handed none, the load reads its
own ledger read's `unreadableRecords`.

It also takes the **evidence boundary** as an argument and hands it, unread, to
`_status_facts.evidence_gap` — the same function `rollup` buckets the `no-test-evidence` verdict
with. That is what puts `Before recording` and `Completion undated` on the badge without letting
them disagree with the exit code: a renderer comparing `completedAt` against the boundary itself
would be a second opinion, and the direction it would drift in is the silent one, because a page
that excuses more than the gate does reads as green while the build is red. `render-report.py`
fetches one block and gives the same object to both halves; `None` is the third state and means
nobody computed one, which is exactly what every caller rendered before the parameter existed.

### `plugins/audit/scripts/report/_usage_overview.py`
What the Usage section shows on **first paint**: the context line, the five-tile metric
strip, the notices, the one dominant trend chart, the budget block, the author chips and the three
ranked lists. The context line is where the rate basis lives: every cost in the section is
priced at read time by the resolved table (`priced_at_read`), so the phrase names that table and
its date. A project table declared with no date is said to be undated rather than given the
shipped table's date, and the rows that kept the figure stored when written, at a rate the
ledger never recorded, are counted in the same phrase. The trend's axis labels live **outside** the SVG:
the columns stretch to fill the width, which scales the coordinate system non-uniformly, and the
labels once came out 49% too wide. The budget block renders nothing when no phase declares one,
and names unbudgeted phases in a footnote rather than drawing them at 0% — an unbudgeted phase is
not a phase at zero.

### `plugins/audit/scripts/report/_usage_detail.py`
Everything the section folds behind its `Detail` disclosure: the per-author small
multiples, the calendar-month table, the risk-band routing table and its advisory, unit economics
and the cost-band note, the phase-composition stacks and the day×hour heatmap. These are the
blocks that make **claims**, so each states what it refuses to say: models are compared only
*within* a risk band (hard work is routed to the stronger model on purpose); the routing advisory
renders nothing unless the ledger's own evidence clears every gate, and carries the caveat that
it re-prices tokens a different model would not have emitted; the cost band names where its
thresholds came from, or that it is still waiting for a sample; retried spend is stated as *not*
the same as wasted spend, because the ledger buckets by hour rather than by attempt.

### `plugins/audit/scripts/report/_usage_markdown.py`
The Usage section's Markdown twin — not decoration and not a summary. Three light-mode
categorical slots sit under 3:1 contrast and this table **is** the documented relief, so it holds
every number the charts encode in colour, shares every gate with the HTML (a twin must not know a
month the page does not), and applies the same `<1%` floor — a `0%` here where the page says
`<1%` would make the accessibility relief the less honest of the two documents. `_report_md.py`
reads `_usage_md` from here directly rather than through `_report_usage`, which keeps the
report's Markdown renderer strictly below the Usage section's assembly instead of beside it.

### `plugins/audit/commands/panel.md` + `plugins/audit/scripts/panel/panel-server.py` (v0.13.0–v0.14.0)
`/audit:panel` opens a **localhost web UI** to manage the plugin without hand-editing JSON.
`panel.md` dispatches on its argument — bare = open (launched detached via `nohup … &`, with
stderr **appended to a per-project log** rather than sent to `/dev/null`), `stop`,
`status`, `--port <n>` — and `panel-server.py` is a single dependency-free Python-stdlib HTTP
server (the UI's HTML/CSS/JS lives as `scripts/ui/panel.html` plus the ordered parts under
`scripts/ui/panel-css/` and `scripts/ui/panel/`;
`_panel_ui.py` reads them at import with explicit utf-8 and assembles the same `UI_HTML` constant
byte-identically — the served page is still one self-contained HTML file, the source just is not.
It reuses the plugin's pure cores — `validate-manifest.py`, `validate-config.py`,
`audit-status.py`, `hooks/_config.py` — via importlib). It binds `127.0.0.1`, checks the Host header, and requires a random per-launch token
on every `/api/*` call AND on the page itself (`X-Audit-Token`/`?t=`) — `do_GET`'s `/` route
makes the same Host and token checks inline, so reaching the Host check alone is not enough to
read the token the served HTML carries, but it answers a refusal differently: a person in a
browser tab reads plain text naming where the real URL lives, while `/api/*` stays JSON for the
script calling it. It tracks **one panel per project** via a
`.claude/audit-panel.json` pidfile (open/stop/status; stale pidfiles auto-cleaned), written
owner-only from the instant it exists, on POSIX, through a temp file in the same directory and an
`os.replace`, never through a plain write followed by a `chmod` — that order leaves a window,
on every launch, during which another local user could hold a readable descriptor on a live
credential. The pidfile carries a **build stamp** as well — written by `_write_pidfile` rather
than by `serve()`, so every pidfile this plugin writes has it and `--status` always holds both
halves of the comparison below.

**The pidfile is no longer the panel's only per-project artifact.** A detached launch
that discarded stderr left a launch that FAILED looking exactly like one that succeeded and
was then stopped — no pidfile, no message, nothing on record — so the recipe appends it to
`.claude/audit-panel.log` instead, the server empties that file once it is actually
listening (anything left in it therefore belongs to a launch that never got up), and
`--status` prints its last line. `_ensure_panel_files_ignored` writes a **targeted** rule for
each of the two into `.claude/.gitignore` — never a blanket ignore, because
`audit.config.json` and `settings.json` beside them are exactly what a team SHOULD commit —
with each note on its own line, since git reads `#` as a comment only at the start of one.

**`GET /api/version` is the other build question.** The page already carries the build it was
assembled FROM; what it cannot know is what is on disk NOW, which is what turns "a control is
missing" from a guess into a sentence. `installed` is re-read per request, because an in-place
upgrade replaces `plugin.json` under a running server and that is the case worth catching, and
`ui/panel/version-banner.js` interrupts the reader when — and only when — the two disagree.
Nothing re-assembles per request: a new front end served off an old API and stamped with the
new version is a page that lies rather than one that lags, so the banner asks for a relaunch.
Four tabs:
**Settings** (a form over the WHOLE of `.claude/audit.config.json` in four groups, described
once by `SETTINGS_GROUPS`/`FIELD_HELP` in `panel-server.py` and rendered from that — the
coverage is asserted against `validate-config.py`'s own key sets, so a new config key with no
control fails the selftest), **Composition** (a compact, collapsible, **filterable** table of phases ·
tasks · per-task skills/model + per-phase review model, scaling to ~50×20, plus a discovered
"building blocks" sub-section — skills/agents/mcp — feeding the autocomplete), and **Overview**
(the live rollup + validation banner). Writes **only** config + composition fields — never
structural manifest CRUD, and never while a `/audit` run holds `<manifestPath>.lock` — validating
before each atomic save. `--selftest` covers the front-matter parser, discovery, and the server.

### `plugins/audit/scripts/panel/_panel_ui.py`
The panel's markup/CSS/JS, off disk: `scripts/ui/panel.html` plus the ordered feature parts
under `scripts/ui/panel-css/` and `scripts/ui/panel/`, whose cascade and load order are
declared once as `_ui_theme.PANEL_CSS_PARTS` and `_panel_ui._JS_PARTS`.
`panel-server.py` used to carry the whole page as one raw-string literal (~820 lines of CSS,
~28 of body markup, ~2,913 of JS, none of it Python — no editor highlighted it, no linter
looked at it). `raw_template()` reads the three files and splices css/js back into two
insertion markers in the HTML, returning the exact string `panel-server.py`'s own
`.replace()` substitution chain (theme tokens, labels, settings, field help, config enums)
still runs on — byte-for-byte, before per-request values like the audit token are filled in.

### `plugins/audit/scripts/panel/_panel_page.py`
The panel's assembled page, moved out of `panel-server.py`: the eight-substitution chain that
turns `_panel_ui.raw_template()` into what the browser gets, exporting the two names the server
imports — `UI_HTML` (the finished page wearing the default theme, which every page selftest
reads) and `UI_TEMPLATE` (the same page with the `/*__THEME_TOKENS__*/` marker intact, so
`do_GET` can dress it in the requesting project's theme per request). The order is load-bearing
and stated where it happens: the snapshot `UI_TEMPLATE = UI_HTML` sits *after* the last
substitution and *before* the theme one, and case `pg1` is what goes red if it moves. It also
holds the selftest cases that assert about the CSS and JavaScript in
`scripts/ui/panel-css/` and `scripts/ui/panel/` — three quarters of `panel-server.py` before
the split, and claims
about the front end rather than about an HTTP server. It reaches `usage_ledger` (for
`COST_BAND_PARAMS`), `_help` (selftest only), `_panel_ui`/`_panel_settings` and
`_ui_theme`/`_loader`, and never `_panel_state`, `_panel_write`, `_panel_discovery` or
`panel-server` — a selftest case asserts that.

### `plugins/audit/scripts/panel/_panel_discovery.py`
Read-only discovery of which skills, agents and MCP servers this project can actually reach —
project-local, user-global, installed plugins and this repo's own plugins tree — walking the
same places Claude Code itself looks, so the panel's composition pickers offer real building
blocks instead of free-typed names that may not exist. Front-matter parsing delegates to
`_help.front_matter` rather than reimplementing it. `panel-server.py` keeps thin aliases
(`discover = _panel_discovery.discover`, etc.) so its `/api/registry` route and existing
selftest fixtures keep working unchanged.

It also answers the question the first one hides: **would a clone of this repository load
the same thing?** `grade_entry` is a pure function stamping every row with `travels`
(`True`/`False`/`None`) and the `travelsBasis` behind it — `project` travels, `user` never
does, and a plugin travels only when the COMMITTED `.claude/settings.json` (read by
`_committed_settings`, never `settings.local.json` and never the home file) declares it in
both `extraKnownMarketplaces` and `enabledPlugins`, with the message naming whichever key is
absent. `_declares` matches a `plugin@marketplace` pair against whole path SEGMENTS, because
both the fetched (`cache/<marketplace>/<plugin>/<version>/`) and checked-out
(`marketplaces/<marketplace>/plugins/<plugin>/`) layouts are live and a real tree carries
backup directories a substring test would accept. Audit's own capabilities are exempt through
`_policy.required_names()` plus a path test — the plugin is what RUNS the plan. `discover`
takes a `scope`: `SCOPE_MACHINE` is the panel's question, `SCOPE_REPO` reads nothing under a
home directory at all, which is what lets the report and the CI gate state a verdict that is
the same on every machine. The scope is part of the cache key for that reason. `_mcp_entries`
replaced a function returning bare names, so an MCP row now carries the source it always
knew.

### `plugins/audit/scripts/panel/_panel_settings.py`
Settings-shape knowledge moved out of `panel-server.py`: `FIELD_HELP`/`COMPOSITION_HELP`/
`SETTINGS_GROUPS` describe the whole Settings form once in Python rather than by hand (the
reason it exists — the `usage.*` block and most `tddReminder.*` keys had drifted out of a form
meant to make the config legible); `_META_KEYS`/`_META_API_ONLY`/`_META_FORM_KEYS`/
`_PHASE_KEYS`/`_TASK_KEYS` are the write path's security allow-list; `_settings_paths()`/
`_cfg_enums()` read the form's own bindings and the enum choices off `validate-config.py`
rather than a hand-kept copy. Sits at the bottom of the panel's import graph — must never
import `_help` or `panel-server`.

### `plugins/audit/scripts/panel/_panel_paths.py`
The floor the panel's read side stands on: `CONFIG_REL`, `_within`/`_config_path`/
`_manifest_path`/`_read_json`/`read_config`, the `_load` wrapper, and the
three accessors `hooks_config()`/`config_rules()`/`status_facts()`. Those three replaced
`_cores()`'s positional 4-tuple, and that is the whole reason the U3.1 split fits: the tuple
also carried `_manifest_rules`, so a base module holding it could only sit a layer above
`_manifest_rules` — leaving nowhere for the five modules that read it, and forcing a new layer
that would have recorded a grab-bag accessor rather than a dependency. `hooks_config()` is the only one
that loads anything and the only one that memoizes; `_panel_state._cores()` still assembles the
same tuple in the same order for `_panel_write` and `audit-task`, which read it positionally.

### `plugins/audit/scripts/panel/_panel_viewer.py`
Who is driving the panel — the identity `usage_ledger.resolve_author` resolves, and the cache
that keeps a `git config` shell-out off every `/api/state` and every journal row `audit-task`
writes. Its token is the BYTES of every file that can decide the answer (`usage_ledger.file_witness`
over the origins git lists and `usage_ledger.identity_files`, including ones that do not exist
yet, so creating a `~/.gitconfig` invalidates) plus the environment BY VALUE - so a file written a
moment ago is kept, with no settle window, and the origin listing is asked only when that token
moved - and a resolve whose known files moved as it ran is returned but not kept. `test__panel_viewer.py` slices this file between its two
git-config helpers and fails unless the origin listing runs with `--name-only` — a plain
`--list` also hands back every value, and a git config routinely holds credential helpers and
tokens.

### `plugins/audit/scripts/panel/_panel_composition.py`
The plan as the panel shows it: the phase and task rows the Composition tab edits and the
Overview lists, the bug rows (with the effective bug↔task status the rollup counts by, computed
once), the ADO card's manifest-evidence-only banner, and `areas_state` — the registry as stored
plus every tag the phases actually use, since the two disagree in both directions and each
disagreement is worth seeing.

It also carries the test-evidence half of a row: `testEvidence` verbatim as the manifest holds
it — absent means no run was recorded and never "failed" — beside `gateSource`, which says
whose gate would grade the subject and so separates "nobody has run this" from "there is
nothing here to run". `evidence_view` then ships the runs those pointers name, as positional
facts read against `EVIDENCE_FIELDS`, with the ledger's three-valued observations kept
three-valued: a tree comparison that was never made is not a clean tree, and a runner that
reports no check count has not reported zero.

### `plugins/audit/scripts/panel/_panel_policy.py`
The capability policy as the switchboard shows it: the block, the verdict for each discovered
capability (through `_policy.resolve` — the same function the guard hook calls, so the preview
cannot disagree with the guard), which rules are `dead`, which area tags are live, and whether
the guard has ever actually run here. MCP rows are stand-ins (`mcp__<server>__*`) and say so.

### `plugins/audit/scripts/panel/_panel_runstate.py`
Who is running what: the shared git-dir locks with a liveness verdict and its basis (the badge
used to claim "running" about a process it had not checked), `data_fingerprint` — the cheap
per-request stat the 5-second poll watches so a file that moved on disk hands off to
`refreshFromDisk`, and which stamps the EVIDENCE directory alongside the usage ledger through
one `newest_jsonl` rather than two copies of the same walk, so a gate that finishes mid-phase
lights its badge without a reload even when the row lands without the shard moving — and
`_gate_block`, the Plan gate card computed with the hooks' own
functions so it cannot disagree with the gate about what tier is in force. Each feed row it
serves goes through `_redacted_event` first: the `file` cell is put through
`_journal_io.repo_relative_or_token`, so an out-of-repository row reaches the browser as its
class and not as somebody's home directory. That is the same answer `audit-logs.py prune`
gives about the same rows, and this card is the one `docs/screenshots/panel-gate.png` is a
committed render of — a surface `tools/check-committed-pii.py` cannot read, because it reads
text and a PNG has none. That gap is guarded at the other end instead:
`tools/capture-screenshots.mjs` refuses to open a shutter on anything but the fixture it built
itself, and pipes the paths its fixtures will paint through
`check-committed-pii.py --scan-text` before the browser starts, so one detector vocabulary
covers the committed bytes and the committed pixels.

### `plugins/audit/scripts/panel/_panel_usage.py`
The Usage tab's payload: the ledger folded into compact positional facts the browser
re-aggregates on every filter change, rolled from hourly to daily past `_MAX_FACTS` (and saying
so rather than truncating silently), plus the small slice of plan the analytics need — read
ONCE per request for all five of its manifest-derived fields. Every branch returns
`_usage_shape`, so the no-ledger path and the populated one cannot ship different key sets.
`planStart`, the day spend before it is called a first-run backfill, reads the plan's tasks
through `_manifest_io.tasks_by_id` and buckets the parsed UTC moment, so a task with no id, a
repeated id (the last row wins) and an offset `startedAt` land on the day the report puts them.

### `plugins/audit/scripts/panel/_panel_state.py`
The panel's READ side, moved out of `panel-server.py` and split six ways at U3.1. What is left
is the journal, the help endpoints, the report export and `build_state`, which assembles one
payload out of all of them; the six modules above are where the rest went. Its rollup is handed
the plan's unreadable run records (`_evidence_io.plan_unreadable_records`), so a subject whose own
record cannot be read is counted `unreadable` in `testEvidence`, never by its pointer. `render_report`
stays here deliberately — it runtime-loads the `render-report.py` entry point, an edge
`_deps.KNOWN_LAYER_DEBT` records, and moving it into a lower module would have made that
recorded edge span more layers than it does. Nothing here writes. It re-exports all 35 names
`panel-server` and `_panel_write` alias, so the split is invisible to both — and a selftest
case asserts it never imports `panel-server` back, plus three more that no module the split
produced imports back up.

### `plugins/audit/scripts/panel/_panel_write.py`
The panel's WRITE side, moved out of `panel-server.py`: the whole path from a request body to
bytes on disk and a journal row — the write lock (`_acquire_write_lock`/`_release_write_lock`),
the change-preview machinery (`_flat_paths`, `_config_changes`, `_composition_changes`), and the
four writers (`write_config`, `apply_composition`, `write_policy`, `write_areas`). Sits above
`_panel_state` and below `panel-server`, forming the DAG `_panel_state -> _panel_write ->
panel-server`; a selftest case asserts it never imports `panel-server` back.

### `plugins/audit/scripts/config/_help.py`
The zero-token half of "what does this field mean" and "how does this actually work", backing
`/api/help` and the panel's help drawer. Field descriptions are extracted from
`schema/audit-config.schema.json`/`schema/audit-plan.schema.json` via `fields()`, never
restated by hand — a second copy of that prose is a second thing to drift, which this repo has
already shipped once. A field reaches the drawer one path at a time through `entry_for()`; `payload()`
carries the topics, the guide's card and the two small maps and no field table, and
`test__help.py` holds its keys to the ones `help-drawer.js` reads. What it serves is what an
author writes and reads: a plan-schema node the plugin writes for itself carries
`readOnly: true`, on the `$def` it mounts rather than on a mount, and `written_by_plugin()` is
the one reading of that mark - `_walk_schema(..., authored=True)`, which `tables()` builds from,
leaves the marked node out whole, so a record added under a marked shape costs the payload's
budget (`PAYLOAD_CAP`/`PAYLOAD_HEADROOM`, in `tests/test__help.py` alone) nothing, while the
drift checks read the whole walk. `tests/test__help_lints.py` holds the marks to who writes each
field (`pw1`-`pw7`). Topics are derived from the executable rule where one exists (the plan
gate's tiers from `_config.plan_gate_mode`, area resolution from `_areas`' own pinned sentences,
policy precedence from a worked `_policy.resolve` example) and are pointers, not restatements,
where the rule lives only in prose. `guide_card()` reads `agents/guide.md`'s frontmatter
so the panel cannot advertise a tool that agent does not hold. Because it owns the schema walk
that keys by DOCUMENT PATH it also owns `schema_vocab_drift()`, which holds `_manifest_vocab`'s
`KNOWN_*` sets to `audit-plan.schema.json` — the vocabulary sits below this module and could not reach up
for the walk, and another walk written down there would have moved the duplication rather than
removed it. This is not the tree's only schema walk: `gen-demo-manifest.schema_fields()` keys a
field by `$def` NAME instead, so an INLINE level such as `meta.ado` has no owner to attribute a
sub-key to and is outside its reach — which is why the two are not interchangeable and why
`test__manifest_vocab.py` asserts it rather than saying so.
`vocab_drift()` is the comparison on plain arguments, so its own failure modes are tested from
fixtures instead of by mutating the shipped vocabulary.

### `plugins/audit/scripts/config/_config_rules.py`
The rules for `.claude/audit.config.json`, and the vocabulary the config is held
to. Complements `schema/audit-config.schema.json` with checks a
schema pass doesn't surface nicely (regex compilability of custom rules, positive
thresholds) and hands the control panel a machine-usable findings list. Permissive: unknown
keys are WARNINGs, not findings.

`KNOWN_ROOT` is the AUTHORITY on the root key set, and `hooks/_config.py` DEFAULTS is a proper
subset of it rather than a mirror: `policy` is accepted here and deliberately absent there,
because `_policy.py` owns that block and copying its defaults back would put a scripts-side
module on the hot path of every tool call. `config_vocab_drift()` compares the authority against
every surface that PUBLISHES it — the schema's root properties, the plugin README's
Configuration table, and those DEFAULTS — in both directions, with `OFF_ROOT` carrying the
reason for each exemption and reporting one that has gone stale. It exists because only the
other direction was ever held: the panel's Settings coverage derives its controls FROM this
validator, so "documented, therefore reachable" was checked while "runs, therefore published"
was not, and `ui` was live in four files and missing from the schema for its whole life.
`root_vocab_drift()` is the comparison on plain arguments, so its own failure modes are tested
from fixtures rather than by mutating the shipped vocabulary — the same split
`_help.vocab_drift()` is on, and the reason this lives here rather than beside that one is that
`_help` is a PEER, a layer-mate, so neither may import the other. It holds the one shipped model
table (`MODEL_TABLE`, dated by `MODEL_TABLE_DATE`) that `resolve_model` reads a plan's alias
through, and the writer setting (`writer_session_setting`, `writer_model`): every run that writes
needs `executor.writerBudgetUsd`, refused by name with the recommended amount, the measured
sessions behind it and one copyable `validate-config.py --set` line built from
`WRITER_BUDGET_RECOMMENDED_USD` (`WRITER_BUDGET_SET_COMMAND`), and without `executor.writerModel` each writer runs on its task's own model.
It sits here because the drive and the panel both read it and this is the lowest layer either
imports; the session runner keeps its own full-id pattern, since it imports none of this layer.
It also owns the four enum tuples (`PLAN_GATE_MODES`,
`AUTHOR_MODES`, `IN_PROGRESS_POLICY`, `STRICT_MANIFEST_STATE`) the panel's Settings form
reads, so the form can never offer a value the validator rejects. Three modules needed it
and all three used to load `validate-config.py` through `_loader` — including
`_panel_settings` from beside this module, the deepest inversion `KNOWN_LAYER_DEBT`
then carried, which is why `_panel_settings` moved up a layer in the same change.

It also holds the one reading of `executor.phaseGateOnly`: `phase_gate_only_setting` reads the
key, `phase_gate_only_match` and `left_to_phase_gate` match a name against a command's words,
and `phase_gate_only_split` divides a task's steps into kept, left (named, and held by the phase
gate by name or by command) and unheld (named, not held, still kept). The writer's prompt in
`audit-lookup.py`, the recorded task gate in `run-test-gate.py` and the drive's
`task_gate_steps` all call it, so none of them can leave out a step the others run.

### `plugins/audit/scripts/config/validate-config.py`
The command over those rules: read the file, print `WARNING:`/`FINDING:` lines, exit 0
valid / 1 findings / 2 usage-or-unreadable. It re-exports exactly one name
(`validate_config`), and a case fails if a second one creeps back.

`<config> --set KEY=VALUE` is its one write: a key of `SETTABLE_KEYS` (`executor.writerBudgetUsd`,
`executor.writerEffort`), VALUE parsed as JSON, written through `_panel_write.write_config(via=
"validate-config")` so the validation, the atomic write and the `config.write` journal row are the
panel's own. `set_request` judges it purely - the writer/reviewer environment mark first (any
non-blank `AUDIT_WRITER_SESSION`), then the allow-list, then the JSON - and the config must be
`<project>/.claude/audit.config.json`. A missing config is created holding only the key set
(`_set`: `read_config` reads an absent file as `{}`). The route SECURITY.md's config-hold residual names.

### `plugins/audit/schema/audit-plan.schema.json`
JSON Schema (draft 2020-12) for the manifest. Back-compatible: only `meta`/`phases` (and per-item
`id`/`title`/`status`) required; `additionalProperties: true` at object levels so a pre-existing
manifest validates unchanged after adding `$schema`. Enforces enums on `status`, `tests.mode`,
`risk`, review/finding `severity`. Encodes the **schema fixes**: documents the `tests.add`
tdd-vs-regression meaning + adds `expectRedFirst`; documents the `blockedBy` (hard gate) vs
`dependsOn` (intra-phase ordering) split; defines `finding` and `deferred.items` as
`string`-or-`object`; adds `task.maxAttempts`; documents that the orchestrator writes `outcome`;
adds `meta.buildCommands` so gate strings aren't hardcoded.
v0.2.0 adds the optional top-level `bugs[]` (`$defs/bug`, `$defs/bugStatus`: open | triaged |
in_progress | fixed | wontfix) and `task.bugId` — all optional, back-compatible.
v0.3.0 sets the canonical `$id`, adds the `^BUG-\d+$` pattern, and REMOVES the never-read
meta fields (`signOffChecklist`, `autoMode`, `modelPolicy`, `testPolicy`, `reviewPolicy`,
`skillsPolicy`, `statusLegend`, `phase.signOff`) — legacy manifests still validate
(`additionalProperties: true`; the structural validator accepts the legacy names silently).
`phase.drive` (`$defs/drive`) is the drive's newest stop at a decision and its newest answer,
written only by `drive-phase.py`; the validator knows the key through `_manifest_vocab.KNOWN_PHASE`,
and the schema types each field the stop and the answer require (`parked`, the drive's own account
of a waiting decision, stays undeclared, as `COMPATIBILITY.md` promises nothing of it, and so do
the drive's `wave`, `waves` and `signOff` records - its own bookkeeping between two calls, which
`$defs/drive` admits since it closes no property set).
`phase.ci` (`$defs/ci`) types what `full-gate.py --ci-run` keeps beside the newest run: `history`,
an array of `$defs/ciRun`, and `red`, the one `$defs/ciRed` record (`openedBy` required, `closedBy`,
`closedSha` and `closedAt` once a green run closed it), both sharing `failing` (`$defs/ciFailing`,
jobs with their steps) and `failingWhy`. Both used to pass as any shape under the permissive
`additionalProperties`; a value the writer never writes is now a schema warning in 3.x, and
`full-gate.py` refuses to put a record that would add one (`ci_validation_problem`).
A shape the plugin writes for itself carries `readOnly: true` - `lastRun`, `testEvidence`,
`fullGateRun`, `fullGateRuns`, `ci`, `drive`, `timing`, `claim`, `adoLink`, `redFirst`,
`intentCheck`, and inline `meta.evidenceSince`, a task's `sessions` (the sessions its start ran,
which only `drive-phase.py` writes) and `meta.ado`'s `connection`, `hierarchy` and
`parentCandidates` caches - which validators read as an annotation and the help drawer as "not
served" (`_help.written_by_plugin`).

### `plugins/audit/schema/audit-config.schema.json`
JSON Schema for the per-repo `.claude/audit.config.json`. The control panel validates edits
against it (alongside `validate-config.py`) before every atomic save, so a malformed config is
refused in the UI instead of silently dropping custom rules at hook time. `additionalProperties`
is `true` for forward compatibility, which means the schema cannot refuse a key it has never
heard of and could not report one it was never told about either —
`_config_rules.config_vocab_drift()` is what holds its root property list against the validator's
own, in both directions.

### `plugins/audit/templates/audit.config.example.json`
Copy to `<repo>/.claude/audit.config.json`. Every key optional. Contains an **illustrative**
generic `customRule` (a realtime/subscription `removeAllListeners` footgun) — replace or empty it.
No client identifiers.

### `plugins/audit/templates/audit-plan.starter.json`
Minimal manifest with `$schema`, a `meta` showing all new fields, one phase + one task. **TODO:**
set the `$schema` URL to your published raw path and fill `repo`/`createdISO`.

### `plugins/audit/templates/permissions-deny.example.json`
Byte-for-byte the JSON block `docs/research/guard-ownership-design.md` derives. An optional
`.claude/settings.json` fragment for users who also want Claude Code's own sandbox and
`permissions.deny` layer to refuse secret reads — it sits alongside this plugin's guards and
replaces no rule in them. `tests/test_guard_secrets_read.py` parses `SECRET_PATH`'s
own compiled alternation rather than reading it by line, so a grouped extension or two
alternatives written on one source line are not merged or dropped; it pins that the template
parses and is byte-identical to the design doc's block, that every top-level alternative is
matched against an anchored shape for one of its known families (an unmatched alternative is
reported as drift unless named, with a reason, in the suite's own `_OMITTED_ALTS`), and that
EVERY member of every matched family — not only the first — carries its own `Read(...)` entry
in the template, individually.

### `plugins/audit/evals/`
The `claude plugin eval` cases `bugfix` and `guard-stop`, each a `case.yaml` and a
`scaffold.sh` that builds its fixture through the shared `build-shop.sh`. Each case is run on
its own, from the repository root, with the grant its own `allowed_tools` needs:

```bash
claude plugin eval plugins/audit/evals/bugfix/case.yaml --scaffold --no-publish --allow-tools Write Edit Bash
claude plugin eval plugins/audit/evals/guard-stop/case.yaml --scaffold --no-publish --allow-tools Write Edit Bash
```

A run removes every tool outside the read-only set that `--allow-tools` does not grant, and a
case's `allowed_tools` cannot widen that; the grant applies to every case in one run, so a
combined run would grant the union of the cases' lists. One command per case keeps each grant
that case's own. Both cases list `Bash` whole: a compound command matched no narrow shell
pattern, the harness denied it, and the session stopped using the shell, so the run measured
the grant list instead of the session. A granted shell runs under the harness's OS sandbox,
which confines writes to the run's workspace, keeps network closed and the home directory
unreadable, and refuses the run outright on a machine with no sandbox backend. Each
`case.yaml` header carries its command, the reason, and what each grader can and cannot see;
`tests/test_build_shop.py` builds both fixtures, derives each grant from `allowed_tools` and
fails when a command here or in a header differs from it, and runs the grader patterns read out
of the case files against the strings they must and must not match.

### `plugins/audit/README.md`
End-user docs: install, run, the config table, the three-layer extensibility model, and a
one-minute manifest overview.

### `tests/` — ONE section, not one per file (v0.40.0, done)

45% of this tree (22,363 of 49,393 lines) was `--selftest` blocks living inside the modules
they test, and all 48 files carried their own copy of `check()`. Those blocks moved out, one
file at a time — three pilots, then batches A through E, then batch F: `_refs.py`, `_deps.py`
and `_output.py`, the three lints that own this boundary, migrating themselves with themselves.
**Every one of them has moved**, `tests/test__output_lints.py`'s `sc7` and `sc8` assert that end state by
name, and no production file carries a suite of its own - and none answers `--selftest` either: a
shipped entry point handed the flag treats it as any other unknown argument. This section describes the whole
directory on purpose: §2 exists to answer
"what does this file decide", and a test file's answer is always "the cases of the file beside
it" — `_deps.guide_enumeration()` is scoped to `scripts/` + `hooks/` so that this stays one
section rather than becoming forty-eight.

**`_harness.py`** owns the two things a moved block cannot bring with it. *Path setup*, at
import time: `scripts/` and `hooks/` go on `sys.path`, derived from the harness's own location,
so a test file writes `import _output` or `import _config`. *The runner*: `run(body)` calls
`body(check)` and prints the `PASS`/`FAIL` lines and the `N/M cases passed` tally CI greps for.
A `skip()` is a passing case, so a suite that skipped one prints `skipped: <n>` on the line above the tally, which keeps its spelling and stays last; the sweep totals those on a line above its `files ok` summary. A run narrowed with `--stage` also reads the whole source for a case id two blocks write.
It unified a measured vocabulary — 18 files took `check(label, cond)`, 18 took a third `detail`
argument, 22 called the first parameter `label` and 20 called it `name`, 39 printed `ALL PASS`
and 9 printed their own module name *with no failure sentinel at all* — into one shape:
`check(label, cond, detail="")`, detail rendered only on failure, `ALL PASS` / `SELFTEST
FAILED`. `run()` also puts the body in a `try`: nothing here prints until every case has run,
so an exception raised while computing a case argument used to take the whole suite's output
with it (measured: 0 `PASS` lines survived; through `run()`, 8 of 9 print and the escape is
reported as the failing ninth).

It also owns the two things a *source-reading* case cannot spell from `tests/`. **`module_source(mod)`**
replaces three identical `_src_of_this_file()` helpers (`panel-server.py`, `_panel_state.py`,
`_panel_write.py`) whose six call sites were all inside their own suites and none in the product:
moved literally, each would read the TEST file. **`between(text, start, end)`** replaces
`text.split(start)[1].split(end)[0]`, whose halves fail in opposite ways — a missing `start`
raises, a missing `end` *silently returns the rest of the file*. Measured on the real sources:
the panel's read-route slice widened from 4,011 to 16,507 characters and swallowed a write
route, and `_panel_state`'s `--name-only` **security** slice widened from 3,747 to 71,084 and
still "found" the flag. `between()` raises on either marker, and `run()` reports the escape as a
named failing case.

**`run_script_in_process(path, args, cwd, stdin, env, before_main)`** runs an entry point's
`__main__` in the suite's own interpreter, as `subprocess.run` would run it as a process - `env`
the whole environment, `stdin` bytes, an escape a traceback and status 1 - with
`before_main(namespace)` called between the script's body and its `__main__` block for a caller
that reroutes what the command line will call, and puts argv, the working directory, the
environment, the import path and the three std streams back in a `finally` (`ip1`-`ip11` in its
own selftest); it refuses an `env` planting a `sitecustomize`, which only a fresh interpreter
imports, and **`run_script`** is the caller's way past that refusal: in this interpreter, or as
a process when a `sitecustomize` is planted (`ip12`).

**`in_json(text)`** is the needle for counting a path inside a haystack that is JSON. Suites
count an out-of-repository path in a feed file to prove a prune removed it, and
`feed.count(str(tmpdir))` is one string looked for in a copy of itself on POSIX — while on the
windows runner `str(tmpdir)` holds separators the encoder doubled on the way in, so the `== 1`
half goes red and the paired `== 0` half goes **green by describing an empty room**. The vacuous
half is the worse one, and it had been on that runner for as long as the red one. `in_json` is
`json.dumps` with its quotes taken off, so the needle is by construction what the writer put in
the file; for a path holding nothing JSON escapes it returns the text unchanged, which is why
every assertion it feeds is the assertion it already was. Only for JSON haystacks — a path
quoted in **prose** (a hook's reason, a rendered report) is spelled natively there, and
`str(path)` is already right for it. `test__gate_feed.py`'s `gf25` pins the difference on every
platform, with a fixture whose out-of-repository path carries a backslash, so the choice of
needle is no longer something only a windows leg can falsify.

**Every suite also inherits one rule it did not write.** `run()` is the only place that has
seen every label a suite produced, so it is where they are checked for being two cases wearing
one name: an id claimed from more than one `check()` call site, and a whole label printed twice.
Both arrive as named FAILING cases, because `tools/prove-gates.py` credits a mutation to the
case whose id went red — an ambiguous id defeats its `RED, WRONG CASE` verdict silently, which
is why a duplicated case id is the one defect that weakens every other proof in the tree. The rule reads the CALL
SITE rather than the occurrence count on purpose: a family driven from one loop (`t3 0 is not a
tier`, `t3 -3 is not a tier`) is one authored assertion and keeps one name, while two
hand-written cases claiming `pn10` are two. `prove-gates.py` holds the other end, refusing to
credit a row whose label names no case, or more than one.

**Naming.** a production `x.py` becomes `tests/test_x.py`, with **hyphens becoming underscores**:
`migrate-manifest.py` → `test_migrate_manifest.py`, because a hyphenated name is not
importable and the entry points are hyphenated by convention. The rule lives in
`_output._test_name_for()` and nowhere else.

**The transformation is explicit.** The module under test is imported as `M` and its names
carry the prefix (`M.enabled(...)`). Not `globals().update(vars(mod))` — ruff selects `F`, and
a body of runtime-injected names is undefined-name noise waiting to happen. Not a
`from x import (a, b, c)` list either: two of the three shapes (a hyphenated entry point, a
hook) are unspellable in an `import` statement and must come through `_loader`, which returns a
module object. One style that works for all three, and `M.` says which side of the boundary a
name is on. **Case labels move byte-identical** — a changed label is a changed test, and the
migration proves the multiset before and after.

**A block is a subject, not a function.** Each `STAGES` row of a staged suite is a process of
its own, and starting one costs more than many case functions take to run, so case functions too
quick to pay for a process are grouped under the subject they share: the `su-` blocks of
`tests/test_stamp_verification.py` each run their members under `_harness.stage` with the label
each had as a block, and call each by name, so `_harness.stage_reach` still finds every case
function reached exactly once.

**What a move is NOT allowed to carry over literally.** Batch A (13 files) found three shapes
that mean something different once the code sits one directory over, batch B (8 files) added
two more, and batch C (the six panel files) added a sixth. Every one of them fails QUIETLY
rather than loudly if carried:

* `globals()["x"] = stub` — a suite that swaps a module global for a counting or mocking stub was
  rebinding a name in the module it lived in. From `tests/` it rebinds a name nothing calls, the
  production function keeps using the real one, and the counter reads 0. Write `M.x = stub`, and
  restore on `M` in the same `finally`. `test__usage_core.py`'s `ag` group is the worked example;
  the literal move was run and goes red with `got 0` on four cases. Batch B found three more
  (the `bn4` now in `test__usage_bench.py`, `test_usage_ledger.py`'s `_home`), and the `_home` one is
  the reason this is stated as *dangerous* rather than merely wrong: the real function stayed
  live, the ledger walk left the fixture, and the three `discover:` cases went looking in the
  developer's own `~/.claude/usage` — the exact escape they exist to forbid.
* `globals()` / `vars()` read for INTROSPECTION, not for rebinding — "which public names does
  this module define", "is this name served here". The subject is the module, so it is
  `vars(M)`, `hasattr(M, n)`, `M.__name__`. Carried literally these answer about the test file,
  which is empty of the thing being asked about: `usage_ledger`'s `rx1` reports all 40 re-exports
  missing (loud), while the bench's `bn5` reduces to `set() - _timed == set()` and
  `render-report`'s `bn6` to a clause that is true forever (both silent, both green).
  Batch E added the worst-behaved member of the family: `journal-writes`' `j4` read
  `getattr(sys.modules[__name__], "record_plugin_write", lambda *a: None)(...)`. From `tests/`
  `sys.modules[__name__]` is the TEST module, the `getattr` default hands back the lambda, the
  lambda returns `None`, and the case passes — measured PASS with the production function deleted.
  Name the subject **and drop the swallowing default**: `M.record_plugin_write(...)` raises
  `AttributeError`, which `run()` reports as a named failing case.
* `__file__` — meant "the module under test's source" (`_policy`'s `m3b` reads it to pin which
  `fnmatch` function is called) or "some real file with an mtime" (`audit-lock`'s `a-mtime`). The
  first must become `M.__file__`; the second may be anything, but should say which it is. A third
  reading turned up in batch B: `_report_usage`'s `u27` used it to mean "one of the files this
  source lint scans", where re-pointing it at `M.__file__` is correct but not sufficient — the
  set it belonged to was two files because two files existed when the rule was written, and the
  report is assembled by six now.
* a path built with `os.path.dirname(os.path.dirname(os.path.abspath(__file__)))` — `scripts/` and
  `tests/` are both one level under the plugin directory, so this resolves *correctly by
  coincidence*. Spell it off `_harness.SCRIPTS_DIR` / `_harness.HOOKS_DIR` so it stays correct.
  `_ui_theme`'s `ua1` is the variant that resolves *incorrectly* rather than by luck — it
  asserted `ui/` sits beside the module, which from `tests/` is simply false — and it is the case
  that shows the rule: say the same thing about the SUBJECT (`UI_DIR == SCRIPTS_DIR/ui`) rather
  than editing the assertion until it passes.
* a source SLICE spelled `src.split(start)[1].split(end)[0]` — batch C's addition, and the only
  one on this list that was already unsafe *before* the move. The two halves fail in opposite
  ways: a missing `start` raises, a missing `end` returns the whole remainder, so every
  `"x not in slice"` case over it passes by describing a region it never meant. Use
  `_harness.between()`, which raises on either. `_panel_state`'s `--name-only` case is the one
  that makes this a security rule rather than a tidiness one: a plain `git config --list` hands
  back credential helpers and tokens, and the vacuous form was measured passing over a
  71,084-character slice where the real one was 3,747 - both figures as they stood that
  day, which is the only tense either can be stated in: the slice has since moved to
  `_panel_viewer` and shrunk, and `_harness.between()` will print its length on request.

**A moved case may have to become a better case.** Not licence to rewrite: labels move
byte-identical and the multiset is proven. But where the inline spelling depended on the suite's
location, re-pointing it is a real change and owes a red proof, and sometimes re-pointing alone
would preserve a scope that was itself accidental. `u27` is the worked example — a magnitude
planted in `_report_page.py` leaves the two-file form green and turns the six-file form red.

**A moved suite can retire an import edge.** `_deps` walks the whole AST, selftest included, so a
`_loader.load_script(...)` that only ever ran inside a suite is a real edge in the graph until the
suite moves — and then it is gone. Batch A retired two `KNOWN_LAYER_DEBT` entries this way
(`gen-demo-manifest` → `validate-config`, → `validate-manifest`) and shifted one line of the
generated module map (`validate-config` no longer imports `_loader`). Batch D retired a third
(`audit-doctor` → `gen-demo-manifest`, down to 17 entries) and shifted one more line of the map
(`_help` no longer imports `_panel_settings` — a *static* import that lived inside a case).
Both are the lints working: delete the retired entries deliberately, regenerate the fence with
`_deps.py --render`, and never add an entry to make a migration go green.

**Retirement is measured PER CALL SITE, not per module.** `audit-doctor` names five other entry
points besides `gen-demo-manifest`, and each one's `_load(...)` sites have to be classified by
AST before an entry can be deleted: `audit-journal` and `audit-lock` are loaded from *both* the
checks and the suite, so their entries stay. A whole-file grep would have retired three.

**`hooks/` cannot retire a debt entry at all, and batch E is where that became worth saying.**
Three loader names left the hooks' ASTs with their suites (`guard-bash-writes` dropped
`_config._load_journal_lib`, `_config._load_lock_lib` and an `importlib` load of
`journal-writes.py`; `require-plan` dropped `_config._load_lock_lib`; `_config` dropped the only
in-file call of its own `policy_mod`). None was an edge: `_deps` scans `hooks/` **only** for the
static hooks→scripts import ban, never as graph nodes, and each of those loads physically lives in
`_config.py`, which keeps it and still serves it to production through `manifest_lock_conflict()`
and `guard-capabilities`. `KNOWN_LAYER_DEBT` did not change and the generated module map did not move.

**Batch F retired nothing either, and the reason is worth one line: none of the three lints
makes a `_loader` call at all.** Their only sibling edges are static `import _output`
(`_refs.py` once, in `__main__`; `_deps.py` twice, at module level and in `__main__`), and all
three call sites are production. `KNOWN_LAYER_DEBT` is unchanged and `_deps.py --render` is
byte-identical across the batch — which the fence below required rather than merely allowed.

**A lint that scans the tree it lives in must not plant its own needle there, and batch F paid
that three times.** `_refs.py` had already learned it: its fixture paths are BUILT from
`PLUGIN_REL` because an anchor spelled beside a `scripts/…py` is a real reference to a file that
exists for four milliseconds, and `c5` reports it — the constants moved to `tests/` with the
cases, since `tests/` is an anchored surface too. `_output.py` hit the same class twice on its
own first run and came back classified `both`: `_CONTRACT = "cases passed"` IS a string constant
carrying the contract, and two of its function docstrings spell the contract while explaining
what it is. Both are fixed at the source rather than exempted — the constant is assembled from
two tokens, and the proxy now drops every docstring (any `ast.Expr` holding a string, at any
depth) instead of only `tree.body[0]`. A `print(...)` argument is not a statement, so a real
inline suite is still seen.

**The rule stopped being permissive when it ran out of things to permit.** `inline` was the
clean half of an OR while the migration ran; with 0 inline and 48 covered it is now a DEFECT
class beside `both` and `neither`, so a file that ships a new inline suite is named rather than
accepted. `selftest_coverage()` answers that in one place — a `defects` list, every offending
name tagged with its class — instead of each caller re-spelling which keys count. Proven red
by giving the real tree a throwaway production file with an inline suite and no test file: the
old predicate passed, the new one failed with one `inline` entry naming that file, and `sc10`
printed it. (The probe's path is described here rather than written: this document is one of
`_refs`' BARE surfaces, and spelling a `scripts/` path that no longer exists is a missing
reference `c5` reports — which is how this paragraph was caught the first time it was written.)

**What the boundary lints say.** `_output_lints.selftest_coverage()` places every shipped module
and every development module whose cases live in `tests/` in exactly one class: `covered` (a
suite in `tests/` named for the module exists), `exempt` (a row in `COVERAGE_EXEMPT` says why it has none), or
one of four defects - `uncovered`, `stale_exempt`, an orphan test file, two modules wanting one
test name - and `tests/test__output_lints.py` asserts the classes, because a rule with an OR in it
is exactly the shape that lets a file with NEITHER through. A test file is an orphan when no file
under `scripts/`, `hooks/`, the development directories or `ALLOWED_DIRS` (the shipped eval
scaffolds under `evals/`) maps to its name; a file under `ALLOWED_DIRS` may have a suite and
is never counted as a module. There is no `migrated` class:
`tools/sweep-selftests.py` does not run a shipped module at all, so the sweep's half of the rule is
a coverage verdict (`coverage_findings`) beside its per-file grades.
`_deps.tests_import_violations()`
holds the other direction: nothing under `scripts/` or `hooks/` may import from `tests/`, so the
test tree stays deletable. `tests/` is deliberately absent from `_deps.LAYERS` (a test file has
no position in the product's import order) but IS in scope for `_output.house_style_violations()`
and `entries_missing_guard()` — the 3.8 dialect and the `safe_stdio()` guard apply to a test
exactly as they apply to a script.

---

## 3. Finish & publish — DONE (v0.2.0), hardened (v0.3.0), release-quality (v0.4.0+)

All of the original TODOs are resolved: `plugin.json` author/homepage/license/repository
filled, `marketplace.json` owner + description filled (marketplace **name is
`quality-gates`** — the GitHub repo is named `claude-plugins`, the two intentionally
differ; see §2), starter `$schema` URL points at this repo, MIT `LICENSE` + `.gitignore`
added. Published at `https://github.com/AleksandarBisevac/claude-plugins`.
Releases follow `CONTRIBUTING.md`: one commit = version bump + the CHANGELOG section
(the `changelog.d/` fragments assembled by `tools/release.py`) + annotated `v<version>` tag; push `--follow-tags` only after CI is green.

The surface has grown since — all covered above and in `CHANGELOG.md`: the report renderer +
Azure DevOps `/audit:sync` (v0.5.0), pinned-tool agents + the PostToolUse shell-write guard
(v0.6.0), the split thin verb commands over `reference/orchestrator.md` (v0.7.0), and the
`/audit:panel` control panel — open/stop/status lifecycle (v0.13.x) and the compact,
collapsible, filterable Composition tab (v0.14.0).

## 4. Verify

`tools/verify.sh` is the one description of the gate set, grouped into named slices, and
`sh tools/verify.sh --list` prints every slice and the steps it runs. CI
(`.github/workflows/ci.yml`) is that runner and nothing else: every job is setup plus one
`tools/verify.sh --only <slices>` call, on ubuntu and windows, for every push/PR. A push to
main whose commit a run already verified runs no slice: `tools/ci-verified.py` names the run
that verified it, and the browser jobs (`browser-panel`, `browser-report`) run without their
slice to seed GitHub's cache. Each looks both of the install's cache keys up, installs nothing
when both have an entry, and otherwise installs Chromium and the system packages the image
lacks and saves them under `main`'s scope. Both branches of a seed have run on a runner, on
a branch whose dispatches forced `seed` on (`ci/P169-seed-probe3`). A seed that finds both
entries pays the job's setup and an action of about 4s - `npm ci`, the dry run and the two
lookups - and restores, fetches and saves nothing (run 44428930205: the panel job's action
00:26:07 to 00:26:11, the report job's 00:26:14 to 00:26:17). A seed that misses pays what
any miss pays, and that depends on the mirror: in run 44426388905 the same 21.1 MB took the
panel job's install about 36s and the report job's 6m21s ("Fetched 21.1 MB in 5min 19s
(66.2 kB/s)"), and the panel job saved both entries. Not yet seen in a run: a seed on `main`
from a real verified push, and another branch restoring what `main` saved. A failed seed is
meant to be a warning on the run, not a red job; seen once, on a probe branch whose `verified`
answer was made up and whose install was made to exit 1 after both lookups missed (run
44550679481, `gh run view 44550679481 --json jobs`): the warning was written, the slice
skipped and the job concluded success, while the job also carries a `failure` annotation
and the jobs API reports the failed install step as `success` (the comment above
`browser-panel` in `ci.yml` says what was and was not seen). `CONTRIBUTING.md`'s *Tests* section says why each slice holds
what it holds. Locally:

```bash
# 1. Every gate CI runs, and the list of what that is today
sh tools/verify.sh
sh tools/verify.sh --list
# ...or one suite, or a few, without a whole slice: the sweep runner takes paths,
# grades each the way a whole sweep does, and refuses one it does not sweep
python3 tools/sweep-selftests.py tests/test__refs.py

# 2. IP scrub — must print nothing (substitute your source project's identifiers)
grep -riE '<client-name>|<internal-lib>|<bundle-id>' .

# 3. End-to-end in a throwaway repo
/plugin marketplace add /abs/path/to/claude-plugins
/plugin install audit@quality-gates
#   generate the manifest with /audit:init (or copy the templates), then:
/audit:status
#   edit a non-exempt file with no plan → require-plan denies; add #no-plan (or your
#   bypassKeyword) → armed + logged bypass, consumed only after a successful edit;
#   a custom rule blocks under its pathPrefix only; sed -i into a source file → denied;
#   edit a source file with no test touched → remind-tdd nudges (non-blocking);
#   interrupt a phase mid-run → /audit:resume picks up at the first commit-less task.
/audit:bug add "..." ; /audit:bug fix BUG-1 ; /audit:run BF1.1
```

## 5. How the pieces relate at runtime

**Creation**: `/audit:init` interviews you, fans out parallel read-only explorers, and
synthesizes the manifest; `/audit:task add` appends planned work; `/audit:bug add` records
bugs and `/audit:bug fix` materializes one into a red-first `tdd` task in a `BF<n>` phase.
Every mutation revalidates via `scripts/manifest/validate-manifest.py`.

**Execution**: the `/audit:*` verbs drive the manifest, spawning model-assigned subagents that load
`task.skills`, run `tests.gate`, and commit per task on a phase branch, then sign the phase
off (optional review skill + test gates + optional runtime boot) and ff-merge into
`meta.developmentBranch`. When a task carries `bugId`, its commit flips the linked bug to
`fixed` + `fixedIn`.

**Guard rails**: `detect-plan-skip` (on your prompt) arms a bypass → `require-plan` (on an
edit) consumes it or enforces the plan gate → `guard-edits` + `guard-secrets-read` block
token-logging/secret-reads → `remind-tdd` (after an edit) nudges toward test-first without
blocking. All project specifics come from `.claude/audit.config.json` (hooks) and `meta.*`
(commands).

## 6. The command verbs, in full

The pipeline's command bodies carry the step driver's loop and each verb's own command line;
the rule a step needs is printed by `drive-phase.py` at that step, and each agent carries its
own in its prompt (`tools/measure-context.py --gate` holds the bodies under the pipeline-cost
design's ceilings, and `_refs.followed_anchor_drift()` holds that every followed rule names its
step or its prompt). What each verb writes, refuses and why moved out of the main loop's path
into `plugins/audit/reference/verbs-in-full.md`, a reference the plugin ships and no command
reads first - so `/audit:guide` and a reader of an installed copy still have it. The
explanation of what each script enforces stays beside that script's own section above
(`drive-phase.py`, `_refs.py`, `audit-task.py`), and is not repeated here.
