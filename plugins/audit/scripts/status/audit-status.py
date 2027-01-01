#!/usr/bin/env python3
"""
Headless status rollup + CI gate for the audit manifest — dependency-free (stdlib).

Turns the manifest into a machine-readable summary and, in gate mode, a CI
pass/fail signal — so a pipeline can block a merge on manifest state without
any Claude session involved.

Usage:
  audit-status.py --help
  audit-status.py [<manifest>] [--json [--discovery]] [--gate] [--phase <id>]
                               [--short] [--color auto|always|never]
                               [--fail-on <c1,c2,...>] [--timeline <id>]

With no <manifest>, the plan is the one `.claude/audit.config.json`'s manifestPath
names under the project (CLAUDE_PROJECT_DIR, else the cwd), else
docs/audit/audit-plan.json there - `_manifest_io.resolve_manifest`, the rule every
script a command runs shares. When neither exists it exits 2 naming where it looked.

Modes: a bare invocation renders a human report; --json is for machines.
  --json    print the rollup as JSON
  --discovery  with --json only: add a `discovery` block (the skills/agents this
            project can actually see) so /audit:init and /audit:task suggest from
            ONE mechanical source instead of each scanning the filesystem in
            prose. Without the flag the --json payload is byte-identical to the
            pre-flag output (pinned by case dv1).
  --phase   scope the human render to one phase (totals stay whole-plan)
  --short   the condensed human render (overall line, usage line, READY NOW, a
            pointer to the full view) instead of the full one; ignored with
            --json or --gate. Not a new default - the bare invocation above is
            unchanged whether or not this flag exists (case sh0).
  --gate    evaluate fail conditions; exit 1 when any trips (prints a summary)
  --timeline  where the wall time went: for a task id, each step of its window
            and the unattributed rest; for a phase id, the median and mean per
            step over its finished tasks, each step's share of the wall, the
            overhead ratio over the writer, and one line per task

The `--fail-on` conditions are NOT listed a second time here, and they are not
counted here either - the number was written into this sentence once and went
stale the first time one was added. They live in
`CONDITION_HELP` below, keyed by `_status_facts.CONDITIONS`, and `--help` renders
them - so the names a user can pass and the names the gate evaluates are one list.
Read them with `audit-status.py --help`; cases `ap8`/`ap10` fail the build if the
two ever disagree.

Exit codes: 0 pass · 1 gate failed · 2 usage error / unreadable manifest
(matching validate-manifest.py's convention). `--help` exits 0.

**Under --json, stdout carries exactly one JSON document.** The `GATE PASSED/FAILED`
lines are a human rendering of `summary["gate"]`, which the payload already carries
in full, so with --json they go to stderr - a caller piping into `jq` was getting
JSON with a trailing sentence glued on. Without --json nothing moves: stdout is
byte-for-byte what it has always been, which is what CI reads.

This module carries no `--selftest` of its own any more; its cases live in
`tests/test_audit_status.py`, byte-identical labels and all - see
`tests/_harness.py`. The `_fixture()` most of them start from went
with them (no caller outside the suite), and so did the guard that keeps two case
groups from claiming one id letter.
"""
import argparse
import json
import os
import re
import shlex
import sys
import textwrap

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

import _claude_home  # noqa: E402  (a usage error names this copy and a newer installed one)
import _manifest_io as _mio  # noqa: E402  (dual-format loader; single-file OR index+shards)
import _manifest_vocab as _vocab  # noqa: E402  (the words, and the segment fold --view reads)
import _manifest_rules  # noqa: E402  (the manifest rules - imported, not loaded)
import _areas  # noqa: E402  (meta.areas registry + the resolution every surface shares)
import _ui_theme as _theme  # noqa: E402  (the words a person reads for a machine value)
import _loader  # noqa: E402  (the one way scripts/ loads a sibling script as a library)
import _fmt  # noqa: E402  (the one token/cost formatter, since P10.6 — no indirection needed)
import _task_timing  # noqa: E402  (is_unreadable: which records the time cell cannot read)
import _cli_fmt  # noqa: E402  (the one place CLI color lives - mode resolution + paint)
import _proposals  # noqa: E402  (the proposal READ side: one derivation of the rows
#                                  and of the "reserved phase (N tasks)" cell that this
#                                  block, the /audit:propose table and the panel's tab
#                                  all print)
import _status_facts  # noqa: E402  (what the manifest SAYS: rollup, readiness, the gate)
import _invariants  # noqa: E402  (what GIT says: the post-hoc check behind --fail-on invariant-breach)
import _journal_io  # noqa: E402  (the rows `--fail-on trail-gap` reads, and whether any are kept)
import _trail_audit  # noqa: E402  (which of the plan's events have no row)
import _commit_trail  # noqa: E402  (the verdict a done task's own commit carries)
import _evidence_io  # noqa: E402  (where a run's record lives - and WHEN this
#                                   plan could first have recorded one at all)
import _live_copy  # noqa: E402  (which copy holds a phase in flight live - the one
#                                 reader the panel and the report read it through too)
import _worktrees  # noqa: E402  (marked_trees: which task trees stand; refuse_unsettled: no remover offered over a move's copy)
import _decide  # noqa: E402  (open_stop: the drive's own reading of which stop is still open)

# --- the facts, under the names this command has always called them --------------
# NOT copies. `_status_facts` owns every one of these; the aliases exist
# because the ~600 lines of rendering below spell them unqualified, and because
# `tests/test_audit_status.py` asks for them by hand, case by case. They moved
# out because THREE modules wanted the facts and none wanted the rendering:
# `_panel_state` needs `rollup`, `audit-doctor` needs `submodule_conflicts`,
# `render-report` needs `evaluate_gate` — three of the seventeen edges
# `_deps.KNOWN_LAYER_DEBT` recorded, all of them this file being loaded as a
# library. `tests/test__status_facts.py` pins each name to be that module's own
# object, so a second implementation here fails a case rather than drifting.
CONDITIONS = _status_facts.CONDITIONS
DEFAULT_GATE = _status_facts.DEFAULT_GATE
BUDGET_WARN_PCT = _status_facts.BUDGET_WARN_PCT
CLOSED_BUG = _status_facts.CLOSED_BUG
READY_LIST_MAX = _status_facts.READY_LIST_MAX
HIGH_SEVERITIES = _status_facts.HIGH_SEVERITIES
_is_high_severity = _status_facts._is_high_severity
parse_gitmodules = _status_facts.parse_gitmodules
_strip_git_root = _status_facts._strip_git_root
submodule_conflicts = _status_facts.submodule_conflicts
_status_index = _status_facts._status_index
ready_tasks = _status_facts.ready_tasks
_by_status = _status_facts._by_status
_by_status_values = _status_facts._by_status_values
PARKED_PROPOSAL_STATUS = _status_facts.PARKED_PROPOSAL_STATUS
is_parked_proposal = _status_facts.is_parked_proposal
areas_of = _status_facts.areas_of
effective_bug_status = _status_facts.effective_bug_status
TERMINAL = _status_facts.TERMINAL
rollup = _status_facts.rollup
unmet_refs = _status_facts.unmet_refs
evaluate_gate = _status_facts.evaluate_gate
budget_breaches = _status_facts.budget_breaches
row_copies = _status_facts.row_copies
ready_counts = _status_facts.ready_counts

# --- the reader, under the names this command has always called them -------------
# NOT copies either. `_live_copy` owns the reader of a phase in flight, because the
# panel and the report have to read such a phase exactly as this command does and
# neither may import an entry point; `tests/test__live_copy.py` pins each name to
# be that module's own object.
in_flight = _live_copy.in_flight
flight_for = _live_copy.flight_for
invariant_breaches = _status_facts.invariant_breaches
unfinished_runs = _status_facts.unfinished_runs
provisional_phases = _status_facts.provisional_phases
stale_full_runs = _status_facts.stale_full_runs
unknown_full_runs = _status_facts.unknown_full_runs
NO_SIGN_OFF_EVIDENCE = _status_facts.NO_SIGN_OFF_EVIDENCE
KNOWN_EVIDENCE = _status_facts.KNOWN_EVIDENCE
# `evidence_status` - the pointer's word alone - is deliberately NOT aliased:
# every tests word this command prints is `_status_facts.evidence_row`'s, which
# also hears the run-record read, and an alias would be the other door.
evidence_rows = _status_facts.evidence_rows
test_evidence_summary = _status_facts.test_evidence_summary
evidence_subjects = _status_facts.evidence_subjects
unevidenced = _status_facts.unevidenced
GAP_BEFORE = _status_facts.GAP_BEFORE
GAP_SINCE = _status_facts.GAP_SINCE
GAP_UNDATED = _status_facts.GAP_UNDATED
# `evidence_gap` and `GAP_CLASSES` are deliberately NOT aliased here: this
# command renders a gate LINE, not a per-subject badge, and an alias nothing
# below spells is a name a reader has to check for a caller that does not exist.
# The report and the panel import `_status_facts` directly for that door.
# ...and the boundary's own door, aliased for the same reason: `main` below
# spells it unqualified and the suite drives it by hand to reproduce the exact
# payload the command prints.
boundary_for = _evidence_io.boundary_for


# --- the verdict a done task's commit carries --------------------------------------
TRAIL_ERROR_KEY = _status_facts.TRAIL_ERROR_KEY
# What a `tests` cell read from the commit carries after the word.
TRAIL_CELL_MARK = " (commit)"


def invariants_block(manifest, manifest_path, project=None):
    """`_invariants.check_manifest` over every started phase, or the reason it could not run.

    The project is `project` when the caller resolved one, else
    `_output.project_of_manifest` — the checkout the plan is in, which is the
    anchor every other block here takes, and deliberately neither the
    manifest's own directory (`docs/audit/` on nearly every plan) nor the
    session's or the shell's, which may be another checkout altogether.

    An exception comes back as a BLOCK WITH NO `breaches` KEY rather than as an
    empty one. `_status_facts.invariant_breaches` reads that as "nothing was
    verified" and trips the gate; an empty list would have read as a clean bill of
    health produced by a crash. A baseline beside the manifest that cannot be
    read comes back the same way, for the same reason.

    THE BASELINE IS APPLIED HERE, THROUGH `_invariants`, so the gate and
    `verify-invariants.py` count the same breaches: `breaches` is what the
    verdict is taken on - every breach, or only the new ones when a baseline is
    in use - and `allBreaches` keeps the full list beside it.
    """
    project = project or _output.project_of_manifest(manifest_path)
    try:
        git_root = _invariants.git_root_for(manifest, project)
        result = _invariants.check_manifest(
            manifest, manifest_path, git_root, project,
            ledger_dir=_invariants.ledger_dir_for(manifest, manifest_path))
        block, why = _invariants.apply_baseline(result, manifest_path, git_root)
    except Exception as exc:                       # defensive; the checks fail soft
        return {"error": "the invariant checks could not run: %s" % (exc,)}
    if why:
        return {"error": "the invariant baseline could not be applied: %s"
                % (why,)}
    if block:
        result["baseline"] = block
    result["allBreaches"] = result["breaches"]
    result["breaches"] = _invariants.counted_breaches(result)
    return result


def _invariant_detail(summary):
    """What `GATE FAILED: invariant-breach (...)` says after the name.

    A block that carries its own `error` is said in its own words: a baseline
    that could not be read means the checks RAN, and the generic "did not run"
    sentence would send the reader after the wrong failure.
    """
    block = (summary or {}).get("invariants")
    if isinstance(block, dict) and block.get("error"):
        return str(block["error"])
    found = invariant_breaches(summary) or []
    counted = "%d breach(es)" % (len(found),)
    if isinstance(block, dict) and block.get("baseline"):
        counted = "%d breach(es) the baseline does not hold" % (len(found),)
    return "%s: %s" % (counted, _output.some_of(found, sep="; "))


def _invariant_baseline_note(summary):
    """What the baseline counted as known, or None when none was applied.

    SAID ON BOTH PATHS, for `_evidence_excuse_note`'s reason: a baseline is an
    excuse that turns a red gate green, and `GATE PASSED` carries no detail.
    """
    block = ((summary or {}).get("invariants") or {}).get("baseline")
    if not block:
        return None
    return ("invariant-breach: %d breach(es) held by the baseline %s; %d new; "
            "%d no longer match; %d set aside"
            % (block["matched"], block["path"], len(block["new"]),
               len(block["unmatched"]), block["notCompared"]))


def portability_block(manifest, project):
    """Which of the names this plan uses would survive a clone of the repository.

    `{"graded": [name], "stranded": ["<name> (<where>) - <basis>"]}`, or a block
    with NO `stranded` key when the scan could not run — which
    `_status_facts.stranded_skills` reads as "nothing was verified" and trips on.
    An empty list there would have been a clean bill of health produced by a crash.

    THE REPO SCOPE, NOT THE MACHINE'S. A CI verdict has to be the same on every
    runner and on the author's laptop, so the scan reads nothing under a home
    directory; a name found only in somebody's `~/.claude` is exactly what this is
    looking for, and finding it there would be the bug.
    """
    try:
        import _panel_discovery
        found = _panel_discovery.discover(
            project, scope=_panel_discovery.SCOPE_REPO) or {}
        have = {}
        for entry in (found.get("skills") or []):
            if isinstance(entry, dict) and entry.get("name"):
                have[entry["name"]] = entry
        graded, stranded = [], []
        for where, name in _areas.plan_skill_refs(manifest):
            entry = have.get(name)
            if entry is None:
                # Not in the repository at all, which for THIS question is the
                # same answer as "in a home directory": a clone loads neither.
                stranded.append("%r (%s) - resolves from nothing this repository "
                                "carries" % (name, where))
                graded.append(name)
                continue
            graded.append(name)
            if entry.get("travels") is not True:
                stranded.append("%r (%s) - %s"
                                % (name, where,
                                   entry.get("travelsBasis")
                                   or "no basis was recorded"))
        return {"graded": sorted(set(graded)), "stranded": stranded}
    except Exception as exc:                       # defensive; see the docstring
        msg = " ".join(("%s: %s" % (type(exc).__name__, exc)).split())
        return {"error": "the portability scan could not run: %s" % (msg[:200],)}


def locks_block(manifest, project, manifest_path=None, flight=None):
    """Which audit locks this clone holds — the evidence `unfinished-run` grades.

    `{"scheme": bool, "held": [{"name", "live", "basis"}]}`, or a block with NO
    `held` key when the read could not run, which
    `_status_facts.unfinished_runs` reads as "nothing was verified" and trips on.
    An empty list there would have been a clean bill of health produced by a
    crash — the same shape `invariants_block` and `portability_block` above owe,
    for the same reason.

    NOT A GIT REPOSITORY IS AN ANSWER, NOT A FAILURE, and it is the product's own
    existing reading rather than a new one: `/audit:doctor` says "no audit locks
    held" for a project with no git root, because locks live in the shared git
    dir and no repository really does mean no locks. So `scheme: False` comes
    back with an empty `held`, which grades as "no run is holding anything" —
    and the key is carried so that a consumer can still tell it apart from a
    repository holding nothing.

    THE ROW IS NARROWED ON PURPOSE. `_locks.collect` hands back the lock's whole
    `info` — a pid, a session id, a hostname and the note the holder wrote — and
    `_locks.refusal`'s docstring records what happened the last time a caller
    moved that into a payload. Only the name, the verdict and the verdict's basis
    travel; `/audit:lock status` is the door for "who holds it".

    THE BASIS IS `judge`'s OWN SENTENCE, host and all, and it is kept rather than
    reworded. It names the host because "held by this host" and "held by another
    host" are what a reader decides on, `/audit:doctor` already prints exactly
    this string for exactly this question, and a second host-free liveness
    sentence written here would be a second opinion about liveness. What that
    costs is stated instead of discovered: a terminal render and a `--gate --json`
    payload can name the machine, so neither belongs in a committed artifact —
    and nothing here puts one there (the rendered report never injects this
    block).

    `git_root_for` rather than the project directory, because a workspace whose
    repository is a subdirectory keeps its locks in THAT repository's git dir.
    Third caller of one spelling of "where git runs", which is what that
    function's own docstring asks for.

    EACH HELD PHASE LOCK ALSO CARRIES `readyCount`, `readyLive` AND
    `readyBasis` - that phase's own ready work, whether it was counted from the
    copy holding the phase live, and the sentence naming that copy, all taken
    from `in_flight`, the one reader every other surface of this command reads
    an in-flight phase through. `manifest_path` is what lets it name the file
    to read from a phase branch or the worktree that has it out; without it no
    such copy can be located and the sentence says the count fell back to this
    checkout's.

    `flight` is `in_flight`'s answer when the caller already has one - `main`
    reads it once for the rollup, and this block counts from the same reads
    rather than asking git for every copy, or for the lock directory, a second
    time. Without it the block reads the locks itself. An answer carrying an
    error is that error here: the lock directory was asked for once, and a
    second lookup would be a second answer to the same question.
    """
    try:
        if flight is None:
            flight = in_flight(manifest, manifest_path,
                               _invariants.git_root_for(manifest, project))
        if flight.get("error"):
            return {"error": "the audit locks could not be read: %s"
                             % (flight["error"],)}
        if not flight.get("scheme"):
            return {"scheme": False, "held": []}
        held = [{"name": r.get("name"), "live": r.get("live"),
                 "basis": r.get("basis")} for r in flight["held"]]
    except Exception as exc:                       # defensive; see the docstring
        return {"error": "the audit locks could not be read: %s" % (exc,)}
    prefix = _status_facts.PHASE_LOCK_PREFIX
    counts = ready_counts(manifest, flight["reads"])
    return {"scheme": True,
            "held": [dict(r, **counts.get(
                str(r.get("name"))[len(prefix):], {})) for r in held]}


def _unfinished_detail(summary):
    """What `GATE FAILED: unfinished-run (...)` says after the name.

    Rendered off `unfinished_runs`, which is the same call the verdict is taken
    from — a line derived a second way is a second opinion that can contradict
    the exit code.
    """
    found = unfinished_runs(summary) or []
    return "%d run(s): %s" % (len(found), _output.some_of(found, sep="; "))


def full_run_block(manifest, manifest_path, project):
    """`{phaseId: full_status(...)}` — `full_status`'s own dict, unchanged
    (`answer`, `basis`, `runId`, `wholeRunId`, `wholeRunTs`) — the third
    place's own answer for every MERGED phase, or `{}` when this plan names no
    `meta.fullGate` at all (there is nothing to ask, and reading the ledger to
    say so would be a cost paid for a silence — the reading `provisional` and
    `stale-full-run` refuse the same way `no-test-evidence` refuses a plan that
    never adopted the recorder).

    ONE RESOLUTION OF THE GATE (`_evidence_io.full_gate_commands`: the runnable
    `meta.fullGate`, review-only entries left out, never a second reading of
    `meta.buildCommands` - a fullGate holding only review-only entries is
    no third place, and answers `{}` like an absent one) and ONE READ OF THE LEDGER
    (`project_config_for` + `read_rows`, the SAME pair `boundary_for` uses) — so
    a plan whose config points its evidence somewhere unusual is read from the
    one place its report and its gate already agree on.

    NOTHING IS ADDED TO THAT DICT. Which run counts as "a full run happened"
    is `_full_disqualification`'s question and nobody else's, and
    `full_status` already names that run and its moment together as
    `wholeRunId` and `wholeRunTs`. A moment copied here under a key of its
    own would sit beside `runId`, which on a WHOLE answer can be an older
    run than the one the moment belongs to, and a reader would pair the two
    as one run. A second reading of the run here, checking only its status
    and scope, is also how a run on a dirty tree once made a phase read
    stale.

    WHICH PHASES ARE ASKED is `_evidence_io.merged_phase`, the one predicate
    the report, the panel and the doctor call too.

    A FAILURE COMES BACK AS EVERY MERGED PHASE ANSWERING UNKNOWN, with the
    failure as its basis, and never as a block no phase id is a key of: that
    shape rendered no full-run word for any phase, the silence a plan with no
    `meta.fullGate` gets, over a question that was asked and could not be
    answered. The read's own failure is `_manifest_vocab.LEDGER_READ_FAILED`, the
    sentence every surface fills; failing to resolve WHERE the ledger lives is a
    different fact and keeps a wording of its own. UNKNOWN is what the panel
    answers for the same failure. `provisional_phases` and `stale_full_runs`
    count neither UNKNOWN nor a failure, so neither of those conditions fails a
    gate on an unreadable ledger; `unknown_full_runs` counts exactly these rows,
    and its gate line carries the basis written here.
    """
    full_commands = _evidence_io.full_gate_commands(manifest)
    if not full_commands:
        return {}
    try:
        project_root, config = _evidence_io.project_config_for(
            manifest_path, project)
        git_root = _invariants.git_root_for(manifest, project_root)
    except Exception as exc:                       # defensive; see the docstring
        return _full_run_unknown(manifest,
                                 _vocab.LEDGER_LOCATION_FAILED % (exc,))
    try:
        rows = _evidence_io.read_rows(project_root, config=config,
                                      manifest_path=manifest_path)["rows"]
    except Exception as exc:                       # defensive; see the docstring
        return _full_run_unknown(manifest, _vocab.LEDGER_READ_FAILED % (exc,))
    out = {}
    for p in (manifest.get("phases") or []):
        if not _evidence_io.merged_phase(p):
            continue
        out[p["id"]] = _evidence_io.full_status(rows, p, git_root,
                                                 full_commands)
    return out


def _full_run_unknown(manifest, basis):
    """Every MERGED phase answering UNKNOWN for `basis` - `full_status`'s own
    keys, so a reader of the block cannot tell a failed read from an ancestry
    question git could not answer by its SHAPE, only by the sentence."""
    return dict((p["id"], {"answer": _vocab.FULL_STATUS_UNKNOWN, "basis": basis,
                           "runId": None, "wholeRunId": None, "wholeRunTs": None})
                for p in (manifest.get("phases") or [])
                if _evidence_io.merged_phase(p))


def _provisional_detail(summary):
    """What `GATE FAILED: provisional (...)` says after the name."""
    found = provisional_phases(summary) or []
    return "%d phase(s): %s" % (len(found), _output.some_of(found, sep="; "))


def _stale_full_run_detail(summary):
    """What `GATE FAILED: stale-full-run (...)` says after the name."""
    found = stale_full_runs(summary) or []
    return "%d phase(s): %s" % (len(found), _output.some_of(found, sep="; "))


def _unknown_full_run_detail(summary):
    """What `GATE FAILED: unknown-full-run (...)` says after the name."""
    found = unknown_full_runs(summary) or []
    return "%d phase(s): %s" % (len(found), _output.some_of(found, sep="; "))


def _stranded_detail(summary):
    """What `GATE FAILED: stranded-skills (...)` says after the name."""
    found = _status_facts.stranded_skills(summary) or []
    return "%d name(s): %s" % (len(found), _output.some_of(found, sep="; "))


def _subject_id(row):
    """An evidence row's id for a gate line, or `-` when the subject has none.

    `_status_facts.evidence_rows` carries an id-less subject ON PURPOSE: a subject
    with no id is the validator's finding to report, and dropping it here would
    quietly shrink a gate the reader believes covers the plan. So the row reaches
    these two renderers with `id: None`, and `%s` over that printed the WORD `None`
    into the one sentence somebody reads while a build is red.

    THE REPAIR IS THE RENDERING BOUNDARY AND NOTHING ELSE. The row is still walked,
    still counted and still trips its condition; only the text changes. `-` is the
    mark this same command already spells an absent `commit` and an absent `model`
    with, so the reader meets one vocabulary for "nothing here" rather than two.
    """
    sid = row.get("id")
    return "-" if sid is None or sid == "" else str(sid)


def _failing_tests_detail(summary):
    """What `GATE FAILED: failing-tests (...)` says after the name.

    NAMES THE SUBJECTS AND REPRODUCES THE WORD, never a bare count -- the same call
    `_budget_detail` makes below and for the same reason: the whole point of caching
    a verdict beside the task is that "which one, and what did it say" is already
    known, so a line that only counted would send the reader back into the plan.

    THE WORD IS COPIED, NOT TRANSLATED. `no-checks` prints as `no-checks`, so it can
    never be mistaken for the pass it is not, and a status this build has never seen
    would print as itself. `some_of` keeps the line bounded and says how many it
    left out, so the count in front and the list behind it cannot disagree.

    A subject whose own record cannot be read is listed by the read's word,
    and the line ends on the read's own sentence for those records - file,
    subject, field, and the step that gets out - so a red build names the
    repair, not only the word.
    """
    rows = evidence_subjects(summary, "failing")
    detail = "%d subject(s): %s" % (
        len(rows),
        _output.some_of(["%s %s %s" % (r.get("scope"), _subject_id(r),
                                       r.get("status")) for r in rows],
                        sep="; "))
    lost = _unreadable_entries_of(summary, [
        r for r in rows if _status_facts.unreadable_evidence(r)])
    if lost:
        detail += " - %s" % (_evidence_io.unreadable_records_sentence(lost),)
    return detail


def _left_out_cancelled_line(summary):
    """The line a test-evidence gate prints for the cancelled subjects whose
    pointers it did not read, or None when there are none.

    Printed on a pass as on a failure: a build that turns green over a failed
    pointer says which pointer it read as history, and why.
    """
    rows = evidence_subjects(summary, "leftOutCancelled")
    if not rows:
        return None
    return "test evidence left out: %s" % (_output.some_of(
        ["%s %s (cancelled; its %s pointer is history)"
         % (r.get("scope"), _subject_id(r), r.get("status")) for r in rows],
        sep="; "),)


def _unreadable_entries_of(summary, rows):
    """The read's entries (`summary['unreadableRecords']`) for the evidence
    `rows` whose word is the read's, in the read's order."""
    entries = summary.get("unreadableRecords") or []
    return [e for e in entries if isinstance(e, dict) and any(
        _status_facts.unreadable_entry([e], r.get("scope"), r.get("id"))
        for r in rows)]


def _subject_list(rows):
    """`scope id` for each row, bounded, in the one spelling both details use."""
    return _output.some_of(["%s %s" % (r.get("scope"), _subject_id(r))
                            for r in rows], sep=", ")


def _no_evidence_detail(summary):
    """What `GATE FAILED: no-test-evidence (...)` says after the name.

    Worded as an ABSENCE throughout -- "no run recorded", never "failed" -- because
    that is the whole distinction this condition exists to keep, and a gate line is
    the one place a reader meets it under time pressure.

    NAMES THE SCOPE, exactly as `_failing_tests_detail` above does and for the same
    reason: the condition reads phases as well as tasks, and `phase PE` and `task
    PE.1` send a reader to two different places in the plan. "done subject" is the
    word that covers both without claiming the wrong one.

    ONE CONDITION, A SENTENCE PER REPAIR, because the repairs differ and a reader
    under a red build must be able to tell which one they have without opening the
    manifest: run the gate for a subject the recorder existed for, set the stamp
    for one the plan cannot date, record again a subject whose own run record
    cannot be read, and make the unreadable source readable when the excuse
    itself is what failed. Rendered off `unevidenced`, which is the same
    call the gate's verdict is taken from -- a line derived a second way is a
    second opinion that can contradict the exit code.
    """
    bits = unevidenced(summary)
    parts = []
    if bits[GAP_SINCE]:
        parts.append("%d done subject(s) with no run recorded: %s"
                     % (len(bits[GAP_SINCE]), _subject_list(bits[GAP_SINCE])))
    if bits[GAP_UNDATED]:
        parts.append("%d done subject(s) this plan cannot date, so whether a run "
                     "was possible cannot be told: %s"
                     % (len(bits[GAP_UNDATED]),
                        _subject_list(bits[GAP_UNDATED])))
    lost = bits[_status_facts.UNREADABLE_EVIDENCE]
    if lost:
        parts.append("%d done subject(s) whose own run record cannot be read, "
                     "so no run is recorded for them: %s"
                     % (len(lost), _subject_list(lost)))
    if bits["unsound"]:
        parts.append("the boundary that would excuse them cannot be trusted: %s"
                     % (_output.some_of(bits["unsound"], sep="; "),))
    return "; ".join(parts)


def _evidence_excuse_note(summary):
    """What the gate says about work the boundary EXCUSED, or None when it excused
    nothing.

    ON THE PASSING PATH TOO, AND THAT IS THE POINT. `GATE PASSED` carries no
    per-condition detail, so a boundary that turned a red build green would say
    nothing at all -- and a silently widened excuse is the failure this whole
    mechanism exists to prevent. The claim ("this work could not have been
    recorded") travels with the basis that makes it true, which is the block's own
    sentence rather than one written again here.
    """
    excused = evidence_subjects(summary, GAP_BEFORE)
    if not excused:
        return None
    boundary = summary.get("evidenceBoundary")
    basis = (boundary or {}).get("basis")
    return ("no-test-evidence: %d done subject(s) excused (%s) - %s"
            % (len(excused), _subject_list(excused),
               basis or "no basis was recorded for the boundary, which is "
                        "itself a reason not to rely on it"))


def _exemption_lines(task_id, exempt, known):
    """The human lines saying which open high bugs a task gate set aside and
    why - or that it set aside none, and whether that is because the plan
    holds no such task, which a reader of a red task gate needs as much as
    the list. `known` is whether the plan holds `task_id`."""
    if not known:
        return ["GATE TASK %s (--task): the plan holds no task %s, so no open "
                "high bug is exempted" % (task_id, task_id)]
    if not exempt:
        return ["GATE TASK %s (--task): no open high bug is exempted - none is "
                "linked to this task or to an open task of its phase"
                % (task_id,)]
    return (["GATE TASK %s (--task): open-high-bugs exempts %d bug(s) its "
             "phase is fixing; a gate run for no task still counts them:"
             % (task_id, len(exempt))]
            + ["  exempted %s: %s" % (bug_id, exempt[bug_id])
               for bug_id in sorted(exempt)])


def _open_high_detail(summary, exempt, ci_job=False):
    """The `open-high-bugs` failure detail: the count the condition read, and
    how many it set aside when a task gate exempted some. The CI cadence's
    own bugs, which the CI job's own step (`ci_job`) sets aside, are named on
    lines of their own (`_set_aside_lines`)."""
    counted = _status_facts.open_high_counted(summary["bugs"], exempt, ci_job)
    if not exempt:
        return "%d open high-severity bug(s)" % counted
    return ("%d open high-severity bug(s) after %d exempted for this task"
            % (counted, len(exempt)))


def _set_aside_lines(aside):
    """The lines naming the open bugs the CI cadence filed, which the bug
    conditions of the CI job's own step (`--ci-job`) did not count, each with
    why - nothing when there are none."""
    if not aside:
        return []
    return (["GATE: open-high-bugs and open-bugs set aside %d bug(s) the CI "
             "cadence filed:" % (len(aside),)]
            + ["  set aside %s: %s" % (bug_id, aside[bug_id])
               for bug_id in sorted(aside)])


def _budget_detail(summary, threshold_pct):
    """Name the phases and their numbers, never just the count.

    "2 phase(s) over budget" sends the reader hunting; the whole point of tying spend
    to the plan is that it can say WHICH phase and by how much.

    Stayed HERE when `budget_breaches` went to `_status_facts`, and the seam is the
    point: breaches are a fact, an English sentence with currency in it is a
    command's output. Moving it down would have made `_fmt` a dependency of every
    module that only wanted the rollup."""
    rows = budget_breaches(summary, threshold_pct)
    if not rows:
        return "no phase past %.0f%%" % threshold_pct
    parts = ["%s at %.0f%% (%s of %s)"
             % (p.get("id"), p.get("pct") or 0,
                _fmt.fmt_cost(p.get("spent")), _fmt.fmt_cost(p.get("budget")))
             for p in sorted(rows, key=lambda x: -(x.get("pct") or 0))[:3]]
    more = "" if len(rows) <= 3 else ", +%d more" % (len(rows) - 3)
    return "; ".join(parts) + more


# --- loading ---------------------------------------------------------------------
def _load_validator():
    """The manifest rules. A plain module now, not a `_loader.load_script` of
    `validate-manifest.py`: that was this file loading another entry point, one of
    the edges `_deps.KNOWN_LAYER_DEBT` recorded, and the rules moved into a module
    so every consumer could import the one implementation instead.

    Kept as a function rather than inlined at the call site: it is what the
    suite substitutes to run the gate against a stub validator."""
    return _manifest_rules


# --- orchestrator context --------------------------------------------------------
def orchestrator_context(manifest, manifest_path, project_dir=None):
    """`{"tokens", "model", "nextCostUSD", "reason"}` for THIS run's OWN
    session, read via `$CLAUDE_CODE_SESSION_ID` - the id Bash already has
    when this runs inside the orchestrator's own session, so no argument
    carries it in.

    Every key but `reason` is `None`, and `reason` names why, when nothing
    could be read: no session id in this process' environment, no
    transcript found for it, or the transcript carrying no assistant usage
    yet - never a default standing in for a number that was not measured.

    `nextCostUSD` prices `tokens` as a fresh `in` read at the resolved
    table - the no-cache UPPER BOUND a next turn this size would cost - and
    is set only past `usage_ledger.LONG_PROMPT_THRESHOLD_TOKENS`, the one
    cliff this already prices a prompt differently at, reused rather than
    inventing a second number for the same idea."""
    session_id = os.environ.get("CLAUDE_CODE_SESSION_ID")
    if not session_id:
        # `noSession` is its own key, read by `_context_line` to stay silent -
        # never a string match on `reason`'s wording, which is free to change.
        return {"tokens": None, "model": None, "nextCostUSD": None,
                "noSession": True,
                "reason": "no $CLAUDE_CODE_SESSION_ID in this process' environment"}
    try:
        ul = _loader.load_script("usage_ledger.py", modname="usage_ledger",
                                 cache=False)
    except Exception as exc:
        return {"tokens": None, "model": None, "nextCostUSD": None,
                "reason": "usage_ledger.py could not be loaded (%s)" % (exc,)}
    path = ul.main_transcript_path(session_id)
    if not path:
        return {"tokens": None, "model": None, "nextCostUSD": None,
                "reason": "no transcript found for session %s" % (session_id,)}
    tokens, model, reason = ul.current_context_size(path)
    if reason:
        return {"tokens": None, "model": None, "nextCostUSD": None,
                "reason": reason}
    next_cost = None
    if model and tokens is not None and tokens > ul.LONG_PROMPT_THRESHOLD_TOKENS:
        try:
            pricing = ul.project_pricing(manifest, manifest_path, project_dir)
            priced_model = ul.tiered_model_key(model, tokens)
            next_cost = ul.price({"in": tokens}, priced_model, pricing["table"])
        except Exception:
            next_cost = None
    return {"tokens": tokens, "model": model, "nextCostUSD": next_cost,
            "reason": None}


def _context_line(ctx):
    """The one line `_header_lines`/`render_short` print for `ctx`
    (`orchestrator_context`'s own return), or `None` when there is no
    session id to ask about at all - the ordinary case for every run outside
    a live Claude Code session, which stays exactly as quiet as it was
    before this existed."""
    if ctx is None or ctx.get("noSession"):
        return None
    if ctx.get("reason"):
        return "  orchestrator context: unknown (%s)" % (ctx["reason"],)
    line = "  orchestrator context: %s tok" % (_fmt.fmt_tokens(ctx["tokens"]),)
    if ctx.get("model"):
        line += " (%s)" % (ctx["model"],)
    if ctx.get("nextCostUSD") is not None:
        line += (" - past a long prompt, each further request costs ~%s"
                 % (_fmt.fmt_cost(ctx["nextCostUSD"]),))
    return line


# --- usage summary --------------------------------------------------------------
def usage_summary(manifest, manifest_path, project_dir=None, full=True):
    """Compact token-usage block for the rollup, or None when there is no ledger.

    Kept OUT of `rollup` so that function stays a pure dict -> dict transform; the
    ledger is I/O and belongs to the caller. Never raises: a missing, empty or
    unreadable ledger simply means no usage key, and every consumer treats that as
    "metering not in use" rather than an error.

    `full=False` DROPS THE AGGREGATES THE TERMINAL RENDER NEVER READS. Each of
    `byModel`, `byAuthor` and `byPhase` is another sweep of every ledger row, and
    the human render prints the first two never and the third only when a phase
    is running — measured on this repository, the two it never prints were a
    quarter of the whole command's runtime, spent to produce nothing. What is
    dropped is ABSENT rather than empty: an empty `byModel` would claim no model
    was recorded, which is a different and false statement.

    THE DEFAULT IS TRUE ON PURPOSE. A library that computes everything and lets
    one caller ask for less fails safe; the reverse hands every future caller a
    subset it did not know it was getting. The narrowing is `main()`'s, on the
    one path that was measured — the same split `render_status(view=None)` makes:
    policy at the command, not in the thing the command calls.

    `totals` is never dropped, and neither is the ledger read behind it: the line
    prints those two numbers. The `since`/`until` window `read_ledger` offers is
    deliberately unused, because narrowing it would change an all-time figure a
    reader has been shown before, and a number that quietly changes meaning is
    worse than a number that took longer to compute."""
    try:
        ul = _loader.load_script("usage_ledger.py", modname="usage_ledger",
                                  cache=False)
    except Exception:
        return None

    meta_usage = ((manifest or {}).get("meta") or {}).get("usage") or {}
    rel = (meta_usage.get("ledgerDir")
           if isinstance(meta_usage, dict) else None) or os.path.join(
               ".claude", "usage")
    # Search upward from the manifest rather than assuming a fixed depth — see
    # usage_ledger.find_ledger_dir for why the fixed-depth version was dangerous.
    ledger_dir = ul.find_ledger_dir(
        manifest_path, rel, project_dir or os.environ.get("CLAUDE_PROJECT_DIR"))
    if not ledger_dir:
        return None

    try:
        rows = ul.read_ledger(ledger_dir)
    except Exception:
        return None
    if not rows:
        return None
    try:
        # Which place prices these rows - the resolver every cost surface
        # asks, over this manifest and the raw config beside the ledger. Every
        # sum below is of `priced_at_read`'s copies - a stamped row at its own
        # stamp, an unstamped one at that table on its own date - and the
        # read's mix, with the rows that kept the figure stored when written,
        # is carried into the basis the phrase `_usage_line` prints is worded
        # from.
        pricing = ul.project_pricing(
            manifest, manifest_path,
            project_dir or os.environ.get("CLAUDE_PROJECT_DIR"))
        priced = ul.priced_at_read(rows, pricing["table"])
        rows = priced["rows"]
        pricing = dict(pricing, pricedWhenWritten=priced["pricedWhenWritten"],
                       **priced["mix"])
        total = ul.totals(rows)
        # WHICH OPTIONAL SWEEPS ARE WORTH THEIR PASS, asked of the MANIFEST so the
        # answer is a function of the plan and the flag alone: the same plan
        # narrowed twice gives the same block both times, and no caller can hand
        # this function a shape by accident.
        phases = (manifest.get("phases") or []) if isinstance(manifest, dict) else []
        dicts = [p for p in phases if isinstance(p, dict)]
        # `byPhase` is read by `_usage_line` for exactly one clause - the tokens of
        # the phase that is RUNNING - so with nothing running there is no clause to
        # print and no reason to sweep for it.
        #
        # THIS TEST MUST KEEP AGREEING WITH `_usage_line`'s, and the two ask
        # different objects. That one reads the ROLLUP (`summary["phases"]`); this
        # one reads the MANIFEST, because `usage_summary` runs before a rollup
        # exists. They agree because both ask `_mio.phase_running` - the rollup's
        # `running` flag is that function's answer - so neither can read a phase
        # only awaiting sign-off as running while the other does not.
        want_phase = full or any(_mio.phase_running(p) for p in dicts)
        # `budgets` renders nothing unless a phase declares one. The truth test is
        # `phase_budgets`' own, restated as a QUESTION rather than reimplemented as
        # an answer: whether to pay for the pass, not what the pass would return.
        want_budgets = full or any(
            isinstance(p.get("budgetUSD"), (int, float))
            and not isinstance(p.get("budgetUSD"), bool)
            and p.get("budgetUSD") > 0
            for p in dicts)
        # Trimmed at the door: the plan schema asks only that
        # `meta.usage.pricingAsOf` be non-empty, so a string of spaces validates.
        # A whitespace-only setting is a typo, not a declaration, so it collapses
        # to the shape absence already has. `isinstance` guards a hand-edited
        # number, and the same trim is what `_usage_core._declared_as_of`
        # applies to both copies of this key when the resolver dates a table.
        as_of_raw = meta_usage.get("pricingAsOf") \
            if isinstance(meta_usage, dict) else None
        # One shape for every aggregate, so a key added to one is added to all.
        def _slice(grouped):
            return {k: {"tokens": v["tokens"], "costUSD": v["costUSD"],
                        "msgs": v["msgs"]} for k, v in grouped.items()}

        # The resolver's answer as data, and as the one phrase
        # `rate_basis_phrase` words it in, which `_usage_line` prints.
        block = {
            "ledgerDir": ledger_dir,
            "pricingAsOf": (as_of_raw.strip() or None)
            if isinstance(as_of_raw, str) else None,
            "pricingBasis": {k: pricing[k] for k in
                             ("basis", "asOf", "source", "pricedWhenWritten")
                             + tuple(priced["mix"])},
            "rateBasis": ul.rate_basis_phrase(pricing),
            "showCost": bool(meta_usage.get("showCost", True))
            if isinstance(meta_usage, dict) else True,
            "totals": total,
        }
        if want_phase:
            block["byPhase"] = _slice(ul.aggregate(rows, "phase"))
        if full:
            block["byModel"] = _slice(ul.aggregate(rows, "model"))
            block["byAuthor"] = _slice(ul.aggregate(rows, "author"))
        if want_budgets:
            # `phase_budgets` is reused verbatim, not re-derived: it already returns
            # spent/budget/pct/over per phase and encodes the rule that 0, negative,
            # boolean and non-numeric all mean "no budget" rather than a budget of
            # zero. Re-implementing that here is how the three existing copies of it
            # would become four.
            block["budgets"] = ul.phase_budgets(manifest, rows)
        return block
    except Exception:
        return None


# --- discovery (--json --discovery only) ----------------------------------------
# The init/task suggestion helper (v0.38 B): ONE mechanical source for "which
# skills/agents exist here", so commands/init.md step 6.1 and commands/task.md's
# skills step offer real names from a payload instead of each scanning the
# filesystem in prose. Opt-in behind --discovery because the bare --json payload
# is a pinned machine surface (case dv1); the import is lazy AND inside the
# try so a broken discovery module can never take down the status/gate surface
# it merely enriches.

# Mirrors _panel_discovery._entry's own description cap; re-applied here so THIS
# payload's bound does not silently follow a future discovery-side change.
DISCOVERY_DESC_CAP = 280


def discovery_block(project, home=None):
    """{"skills": [{name, description, source, travels, travelsBasis}], "agents": [...]}.

    Rows come from _panel_discovery.discover (the panel's own scan: project
    .claude/, user ~/.claude/, installed plugins, this repo's plugins tree)
    trimmed to the three keys a suggestion needs -- `path` is dropped on
    purpose: an absolute path is machine-specific noise in a payload meant to
    be read back as names. Descriptions are clipped to DISCOVERY_DESC_CAP, the
    same cap discovery itself applies at ingest. An empty inventory is empty
    lists, never an error; ANY failure is {"skills": [], "agents": [],
    "error": "<one line>"} -- fail-open, because a status surface must keep
    answering when an enrichment cannot."""
    try:
        import _panel_discovery
        found = _panel_discovery.discover(project, home=home) or {}

        def rows(kind):
            out = []
            for e in found.get(kind) or []:
                if isinstance(e, dict):
                    out.append({
                        "name": e.get("name"),
                        "description": (e.get("description")
                                        or "")[:DISCOVERY_DESC_CAP],
                        "source": e.get("source"),
                        "travels": e.get("travels"),
                        "travelsBasis": e.get("travelsBasis"),
                    })
            return out

        return {"skills": rows("skills"), "agents": rows("agents")}
    except Exception as exc:
        msg = " ".join(("%s: %s" % (type(exc).__name__, exc)).split())
        return {"skills": [], "agents": [],
                "error": (msg or type(exc).__name__)[:200]}


# --- human rendering ------------------------------------------------------------
# `_marker` and the layout below are the vocabulary commands/status.md used to hand
# to the model as prose. Moving it here is the same move commands/usage.md already
# made for itself: a status command that spends tokens re-tabulating a rollup it was
# just handed is paying twice for one answer, and the layout comes out different
# every run. The model reads nothing here — this renders from the manifest that is
# already loaded in this process, so nothing is re-read either.
_MARKERS = {"done": "[x]", "in_progress": "[~]", "blocked": "[!]",
            "pending": "[ ]", "cancelled": "[-]", "held": "[=]"}


def _marker(status):
    return _MARKERS.get(status, "[?]")


def _short(sha):
    s = str(sha or "")
    return s[:7] if s else "-"


# The `tests` column's cap, DERIVED from the vocabulary rather than typed: every
# word the enum declares today fits whole, and a longer one a later release adds is
# elided with a visible marker instead of widening every row in the table.
EVIDENCE_CELL_MAX = max(len(w) for w in KNOWN_EVIDENCE)


def _evidence_cell(holder, verdict=None, unreadable=None):
    """The `tests` cell: the word the manifest recorded, or `-` for no record.

    THE RAW WORD, NEVER A TRANSLATION OF IT, and the three distinctions that survive
    because of that are each a defect this repository has already fixed once:

      * `no-checks` is exit 0 and is NOT a pass, so it prints as `no-checks` and
        cannot be read as one -- nothing here maps a status onto a nicer word, and
        no cell is ever painted;
      * an ABSENT block is `-`, the same mark `commit` already uses for a task that
        has not landed. It means "no run recorded", which is not a failure and is
        not worded like one;
      * a status this build has never seen prints as itself, because the enum may
        gain members and folding one into a word it is not is the reading the schema
        forbids by name.

    AND IT CLAIMS NOTHING ABOUT THE RUN. `runId` is not resolved -- whether this
    checkout's evidence ledger holds it is `verify-invariants.py`'s question and
    `/audit:doctor`'s -- so this cell reports what the manifest SAYS and is worded
    as no more than that.

    `verdict` is the verdict the task's own commit carries (`plan_verdicts`),
    and `_status_facts.evidence_row` decides whether it is read - a done task
    with a recorded `Audit-Gate`. Read, the cell is the commit's word followed
    by `TRAIL_CELL_MARK`, so a reader can always tell which record a word came
    from; otherwise it is the pointer's word, unmarked, as before trailers.

    `unreadable` is the read's `unreadableRecords`: a task it names reads
    `unreadable` over both the commit's word and the pointer's, unmarked, and
    the render's banner names the file and the field.
    """
    row = _status_facts.evidence_row(holder, "task", verdict, unreadable)
    status = row["status"]
    if not status:
        return "-"
    cell = _clip(status, EVIDENCE_CELL_MAX)
    if row["source"] == _status_facts.SOURCE_TRAILERS:
        return cell + TRAIL_CELL_MARK
    return cell


def _time_cell(summary):
    """The `time` cell: a task's whole window, `timing.firstStartedAt` to
    `completedAt`, read off `_status_facts.task_timing`'s summary.

    `-` is no record, the same mark `tests` and `commit` use. A record with no
    window is never a number: `open` when the one thing it lacks is a
    completion; `not readable` when its stages could not be read - the list or
    a stage in it - so no figure from it is printed; `no window` when it is
    readable and still gives none, which is a record with no first start or a
    completion before its first start. The JSON's `missing` names which
    source."""
    if summary is None:
        return "-"
    if summary.get("windowMs") is not None:
        return _fmt.wall_duration(summary["windowMs"]) or "-"
    if summary.get("missing") == ["completedAt"]:
        return "open"
    if _task_timing.is_unreadable(summary):
        return "not readable"
    return "no window"


def _time_clause(aggregate):
    """The phase head's clause: the median task window and the split by stage
    over the phase's done tasks with a window (`_status_facts.phase_timing`
    leaves a cancelled or unfinished task out, and names it under the JSON's
    `leftOut`), kinds in `_task_timing.KINDS` order as the aggregate holds them,
    then the unattributed share and any overrun - so the figures, less the
    overrun, add up to the summed windows. Empty when no task of the phase is
    summed."""
    if not aggregate or not aggregate.get("tasks"):
        return ""
    parts = ["%s %s" % (kind, _fmt.wall_duration(row["ms"]))
             for kind, row in (aggregate.get("byKind") or {}).items()]
    parts.append("unattributed %s" % _fmt.wall_duration(aggregate["unattributedMs"]))
    if aggregate.get("overrunMs"):
        parts.append("overrun -%s" % _fmt.wall_duration(aggregate["overrunMs"]))
    return "  time median %s per task over %s: %s" % (
        _fmt.wall_duration(aggregate["medianWindowMs"]),
        _fmt.plural(aggregate["tasks"], "finished task"), ", ".join(parts))


# --- the step timeline (--timeline) ----------------------------------------------
def _held(ms):
    """A held or recorded length, or `-` for one nobody measured."""
    return "-" if ms is None else (_fmt.wall_duration(ms) or "-")


def _share(part, whole):
    return "-" if not whole or part is None else "%.1f%%" % (100.0 * part / whole)


def _step_cells(line):
    """`step held` for each step of a task's timeline in `_task_timing.KINDS`
    order, then the unattributed rest - the row that is never left out."""
    parts = ["%s %s" % (kind, _held(ms)) for kind, ms in line["byKind"].items()]
    parts.append("%s %s" % (_task_timing.UNATTRIBUTED, _held(line["unattributedMs"])))
    return ", ".join(parts)


def task_timeline_lines(tid, line):
    """The `--timeline <task>` render: the window, each stage in the order it
    began - its start and end, the milliseconds of the window it holds, what
    it recorded and its reason - then the held time per step with its share
    and the unattributed rest, which add up to the window. A task with no
    window lists its stages unheld and names what the window lacks."""
    out = ["TIMELINE %s" % (tid,)]
    window = line.get("windowMs")
    if window is None:
        out.append("  no window - lacks %s; stages listed, none held"
                   % (", ".join(line.get("missing") or ["a record"]),))
    else:
        out.append("  window %s, first start to completion" % (_fmt.wall_duration(window),))
    widths = (10, 26, 26, 10, 10)
    out.append("  " + "".join(h.ljust(w) for h, w in zip(
        ("step", "start", "end", "held", "recorded"), widths)) + "reason")
    for row in line.get("rows") or []:
        cells = (row.get("kind") or "?", row.get("startedAt") or "-",
                 row.get("endedAt") or "-", _held(row.get("attributedMs")),
                 _held(row.get("ms")))
        out.append(("  " + "".join(str(c).ljust(w) for c, w in zip(cells, widths))
                    + _clip(_one_line(row.get("reason") or ""), 60)).rstrip())
    if window is not None:
        out.append("  BY STEP")
        for kind, ms in line["byKind"].items():
            out.append("    %-12s %10s  %s" % (kind, _held(ms), _share(ms, window)))
        out.append("    %-12s %10s  %s" % (
            _task_timing.UNATTRIBUTED, _held(line["unattributedMs"]),
            _share(line["unattributedMs"], window)))
    out.append("  basis: %s" % (line.get("basis"),))
    return out


def phase_timeline_lines(pid, steps, lines, tids):
    """The `--timeline <phase>` render: per step the tasks that recorded it, the
    median and the mean held time and its share of the summed windows, the
    unattributed row, the overhead ratio over the writer with its basis, then
    one line per task of the phase that carries a timeline."""
    out = ["TIMELINE %s" % (pid,)]
    if not steps:
        out.append("  no finished task of %s has a window to sum" % (pid,))
    else:
        out.append("  %s, window median %s / mean %s" % (
            _fmt.plural(steps["tasks"], "finished task"),
            _fmt.wall_duration(steps["medianWindowMs"]),
            _fmt.wall_duration(steps["meanWindowMs"])))
        out.append("    %-12s %6s %10s %10s %8s" % ("step", "tasks", "median",
                                                    "mean", "share"))
        rows = list(steps["steps"].items()) + [
            (_task_timing.UNATTRIBUTED, steps[_task_timing.UNATTRIBUTED])]
        for kind, row in rows:
            out.append("    %-12s %6d %10s %10s %8s" % (
                kind, row["tasks"], _held(row["medianMs"]), _held(row["meanMs"]),
                "-" if row["share"] is None else "%.1f%%" % (100.0 * row["share"])))
        ratio = steps.get("overheadRatio")
        out.append("  overhead (wall - writer) / writer: %s - %s" % (
            "-" if ratio is None else "%.2f" % (ratio,), steps["overheadBasis"]))
        out.append("  basis: %s" % (steps["basis"],))
    for tid in tids:
        line = lines.get(tid)
        if line is None:
            continue
        if line.get("windowMs") is None:
            out.append("  %s  no window (lacks %s)" % (
                tid, ", ".join(line.get("missing") or [])))
        else:
            out.append("  %s  %s: %s" % (tid, _fmt.wall_duration(line["windowMs"]),
                                         _step_cells(line)))
    return out


# How many of a gate step's blocks the timeline names.
GATE_BLOCKS_SHOWN = 3


def gate_time_lines(task):
    """Where the task's last recorded gate run spent its time, off its record
    (`_evidence_io.RECORD_KEY`): per step its length, the longest files its
    sweep printed (`SWEEP_BASIS_KEY`) and its longest blocks
    (`SWEEP_BLOCKS_KEY`) - a suite run block by block prints its blocks' sum,
    which cannot say whether one block held the wall clock. The record is read
    through the one projection (`_evidence_io.held_record`), so a record that
    is not the writer's shows nothing here. A step keeping neither shows its
    length alone; a task with no readable recorded run, nothing."""
    record = _evidence_io.held_record(task, task)[0]
    steps = [s for s in (record or {}).get("steps") or [] if isinstance(s, dict)]
    if not steps:
        return []
    out = ["  GATE TIME, run %s" % (record.get("runId") or "-",)]
    for step in steps:
        out.append("    %s  %s" % (_held(step.get("durationMs")),
                                   _clip(_one_line(str(step.get("name") or "?")),
                                         80)))
        if step.get(_evidence_io.SWEEP_BASIS_KEY):
            out.append("      %s" % (step[_evidence_io.SWEEP_BASIS_KEY],))
        blocks = [b for b in step.get(_evidence_io.SWEEP_BLOCKS_KEY) or []
                  if isinstance(b, dict)][:GATE_BLOCKS_SHOWN]
        if blocks:
            out.append("      longest blocks by their own seconds: %s" % (
                "; ".join("%s %s %.1fs" % (b.get("path"), b.get("label"),
                                           b.get("seconds") or 0)
                          for b in blocks),))
    return out


def render_timeline(manifest, summary, ident):
    """`(text, None)` - the `--timeline` render of task or phase `ident` off
    the rollup's `timing` block - or `(None, why)` when the plan has no such
    id, or the id carries no timing record."""
    timing = summary.get("timing") or {}
    lines = timing.get("timelines") or {}
    for phase in manifest.get("phases") or []:
        if not isinstance(phase, dict):
            continue
        tids = [str(t.get("id")) for t in phase.get("tasks") or []
                if isinstance(t, dict)]
        if str(phase.get("id")) == ident:
            return "\n".join(phase_timeline_lines(
                ident, (timing.get("phaseSteps") or {}).get(ident), lines,
                tids)), None
        if ident in tids:
            if ident not in lines:
                return None, ("task %s carries no timing record, so there is "
                              "no timeline to print" % (ident,))
            task = [t for t in phase.get("tasks") or []
                    if isinstance(t, dict) and str(t.get("id")) == ident][0]
            return "\n".join(task_timeline_lines(ident, lines[ident])
                             + gate_time_lines(task)), None
    return None, "no task or phase %r in the plan" % (ident,)


def render_status(manifest, summary, width=18, only_phase=None, pt=None,
                  view=None, own=None, manifest_path=None, trail=None):
    """Plain-ASCII status report. Printed verbatim by /audit:status.

    Pure ASCII, no ANSI, no box-drawing — the same constraint audit-usage.py's
    suite enforces on its own output, so this reads in any terminal. `pt` is
    a _cli_fmt.Painter; None (every pre-color caller) means plain, and a
    disabled painter returns its input unchanged, so plain mode stays
    byte-identical to the pre-color render.

    Every block is a `_*_lines()` helper returning its own list, in print order.
    Three of them used to be written out inline here — the header, the phase
    table and READY NOW — which made this function four times the length of any
    block it sits beside and hid that they are all the same kind of thing.

    `own` is this checkout's own plan when `manifest` has live copies laid
    over it; the BUGS block and RESUMABLE read it, because a bug is open until
    its fix lands here and RESUMABLE offers to resume a run here. None means
    `manifest` is this checkout's own.

    `trail` is `_commit_trail.plan_verdicts`' map, the one `summary` was
    rolled up with;
    None (every caller that read no commits) renders every `tests` cell from
    its pointer, byte for byte as before trailers.
    """
    pt = pt or _cli_fmt.PLAIN
    here = own if own is not None else manifest
    lines = _header_lines(manifest, summary, width, pt=pt,
                          manifest_path=manifest_path)
    lines += _phase_table_lines(manifest, summary, only_phase, view, trail)
    lines += _ready_lines(manifest, summary, pt=pt)
    lines += _area_lines(summary, pt=pt)
    lines += _bug_lines(here, summary, pt=pt)
    lines += _proposal_lines(manifest, summary, pt=pt)
    lines += _resumable_lines(here, summary, pt=pt)
    lines += _unfinished_lines(summary, pt=pt)
    lines += _kept_tree_lines(summary, pt=pt)
    lines += _standing_approval_lines(summary, pt=pt)
    return "\n".join(lines)


# The line the short render ends on, so a reader knows where the rest of the
# plan lives without re-deriving the command from memory.
SHORT_FULL_VIEW_POINTER = "/audit:status"


def _unreadable_lines(summary, pt):
    """The banner naming each run record the plan holds that cannot be read,
    in the read's own sentence; `[]` when every record reads."""
    unread = summary.get("unreadableRecords")
    if not unread:
        return []
    return [pt.paint("  RUN RECORDS UNREADABLE: %s"
                     % (_evidence_io.unreadable_records_sentence(unread),),
                     "finding")]


def render_short(manifest, summary, width=18, pt=None, manifest_path=None):
    """The condensed render an automated run echoes mid-flight: the overall
    line, the full view's banner for a run record that cannot be read, the
    usage line, the READY NOW block (with the command to type), the
    UNFINISHED block when a lock was read, and a closing line naming the
    command for the full view.

    NOT THE DEFAULT, and never substituted for it: `render_status` is what a
    typed `/audit:status` renders, unchanged — `sh0` pins its bytes against
    this function's mere existence, because a short form that quietly became
    the default the day it was added is the one correction the operator
    explicitly refused. This is what `reference/orchestrator.md`'s Progress
    output section echoes BETWEEN waves instead, where nobody is reading for
    the phase table or the per-task waiting-on column, so the table's cost is
    one nobody there was paying attention to anyway.

    It ends by naming the full-view command rather than trailing off, because
    that is the actual reason this document instructs printing a verbatim
    entry view at all: a run has finished with an answer sitting behind a
    tool call, unread, while the model believed it had already replied. This
    closing line is cheap insurance against the same thing happening to the
    condensed form.
    """
    pt = pt or _cli_fmt.PLAIN
    lines = [_overall_line(summary, width)]
    # The full view's banner too: the condensed form prints no tests word, so
    # a record nobody can read is said here or nowhere.
    lines += _unreadable_lines(summary, pt)
    usage = summary.get("usage")
    if usage:
        lines.append("  " + _usage_line(summary, usage))
    ctx_line = _context_line(orchestrator_context(manifest, manifest_path))
    if ctx_line:
        lines.append(ctx_line)
    lines += _ready_lines(manifest, summary, pt=pt)
    # The same block the full view ends on, so a run stopped mid-phase reads the
    # same sentence in the view an automated run echoes between waves.
    lines += _unfinished_lines(summary, pt=pt)
    lines.append("")
    lines.append("  Full view: %s" % SHORT_FULL_VIEW_POINTER)
    return "\n".join(lines)


def _tasks_bar(done, total, cancelled, width):
    """The done/total progress bar for a task tally whose TOTAL already
    excludes cancelled work.

    `_fmt.fmt_bar` reads a zero total as "nothing was measured" and draws it
    empty, which is still right for a phase or plan that never had any tasks
    at all (`zb1`/`zb2`/`zb3` pin that reading and it is unchanged here). What
    is NEW is the other way a total reaches zero: every task existed and every
    one of them was cancelled, so `cancelled` is the tell — a zero total WITH
    cancelled work behind it means nothing that could still be open remains,
    which reads as COMPLETE, not as unmeasured. `done` can never exceed
    `total` by construction (a done task is never cancelled), so `total == 0`
    also means `done == 0` either way; the printed fraction stays honest (0/0)
    and only the BAR is what this widens, and only for the cancelled case."""
    if total == 0 and cancelled:
        return _fmt.fmt_bar(1, 1, width)
    return _fmt.fmt_bar(done, total, width)


def _overall_line(summary, width=18):
    """`<bar>  N/M tasks done... - N/M phases signed off - N open bug(s) - N ready now`.

    Split out of `_header_lines` so `render_short` below can carry exactly this
    one line, with no title, no notices and no budget block beside it. The full
    render calls this in the same place it always built the line in place, so
    `render_status`'s own bytes do not move — `sh0` pins that they do not.
    """
    t_total = summary["tasks"]["total"]
    t_done = summary["tasks"]["byStatus"].get("done", 0)
    ph_done = sum(1 for p in summary["phases"] if p.get("status") == "done")
    bugs = summary["bugs"]
    # `t_total` already excludes cancelled work (`_status_facts.rollup`) — see
    # `_header_lines`'s own note on the same fraction, which this is split from.
    t_cancelled = summary["tasks"]["byStatus"].get("cancelled", 0)
    return ("  %s  %d/%d tasks done%s - %d/%d phases signed off - "
           "%d open bug(s) - %d ready now"
           % (_tasks_bar(t_done, t_total, t_cancelled, width), t_done, t_total,
              (" (%d cancelled)" % t_cancelled) if t_cancelled else "",
              ph_done, len(summary["phases"]), bugs["open"],
              len(summary["ready"])))


def _header_lines(manifest, summary, width=18, pt=None, manifest_path=None):
    """Who this plan is, the whole-plan bar, and every notice that qualifies it.

    The notices sit here rather than in their own blocks because each one is a
    caveat ON the bar directly above it: an invalid manifest means the counts are
    not to be trusted, a plan with no phases but parked proposals is not the
    "nothing to do" the bar reads as, and the usage/budget lines are what the
    same numbers cost."""
    pt = pt or _cli_fmt.PLAIN
    meta = (manifest or {}).get("meta") or {}
    out = [pt.paint("AUDIT  %s   repo %s"
                    % (meta.get("title") or "audit", meta.get("repo") or "-"),
                    "header"), ""]

    out.append(_overall_line(summary, width))
    if not summary["valid"]:
        out.append(pt.paint(
            "  INVALID MANIFEST: %d validator finding(s) - fix before "
            "running a phase" % summary["findings"], "finding"))
    out += _unreadable_lines(summary, pt)
    # A park-all /audit:init leaves a valid plan with zero phases. Without this
    # line that plan reads as "nothing to do" on the one surface everyone
    # checks first, when the actual state is "everything is waiting for you".
    props_sum = summary.get("proposals") or {}
    if not summary["phases"] and props_sum.get("parked"):
        out.append(pt.paint("  empty plan - %d parked proposal(s) waiting: "
                            "/audit:propose list" % props_sum["parked"],
                            "warn"))

    usage = summary.get("usage")
    if usage:
        out.append("  " + _usage_line(summary, usage))
        out += _budget_lines(summary, usage, pt=pt)
    ctx_line = _context_line(orchestrator_context(manifest, manifest_path))
    if ctx_line:
        out.append(ctx_line)
    return out


def _phase_table_lines(manifest, summary, only_phase=None, view=None,
                       trail=None):
    """The phase-by-phase table: one header row, then a block per phase.

    Column widths are computed across EVERY task, then the header is printed
    once. Per-phase tables re-printed their own header and re-derived their own
    widths, so a fifty-phase manifest produced fifty header rows and fifty
    different alignments — the columns stopped being columns. That shared
    `widths` is why `fmt_row` is a closure, and why this block is one function:
    the rows and the measurement of the rows cannot be separated.

    `only_phase` and `view` scope only which phases are LISTED. The overall line,
    the usage line and the bug counts stay whole-plan on purpose (they are
    `_header_lines`' business): a phase view that silently rescoped the totals
    would misreport the project, so the scope note says so where the scoping
    happens.

    `view` is a `_vocab.VIEW_SEGS` key, and `None` means every phase. THE DEFAULT
    PICK IS NOT HERE: which view a reader opens on is a CLI policy, `main()` owns
    it, and leaving it there is what keeps every pre-flag caller of this function
    byte-identical. `only_phase` wins when both are given — it names one phase,
    which is narrower than any segment, and two filters silently intersecting is
    how a reader ends up staring at an empty table.

    The fold NAMES ITS REMAINDER, both halves of it, and the flag that undoes it.
    A cap that goes quiet reads as "that is all of them", which is the failure
    `READY_LIST_MAX` already refuses one block down; and the counts are computed
    here rather than written anywhere, which is the house rule
    `_output_lints.prose_number_claims()` (tools/lints/) enforces on prose and
    this line honours by
    construction.
    """
    unmet = unmet_refs(manifest)
    ready = set(summary["ready"])
    by_id = {p.get("id"): p for p in (manifest.get("phases") or [])
             if isinstance(p, dict)}
    segs = _vocab.VIEW_SEGS.get(view) if view else None
    shown_phases = [p for p in summary["phases"]
                    if (only_phase and p.get("id") == only_phase)
                    or (not only_phase
                        and (segs is None
                             or _vocab.segment_of(p.get("status")) in segs))]
    out = []
    if only_phase:
        out.append("  scoped to phase %s - totals above are whole-plan"
                   % only_phase)

    # THE `tests` COLUMN IS EARNED, the rule `_report_page._present_columns`
    # already applies to the report's optional columns and for the same reason: a
    # plan that has never recorded a run must render exactly as it did before this
    # feature existed, rather than pay a header and a `-` on every task row for a
    # column no task in it fills. Asked of the TASKS in the rendered scope, because
    # the cells are theirs -- a phase's own verdict has its own clause on the phase
    # head below, which is conditional in its own right.
    trail = trail or {}
    # The run-record read's answer the rollup counted from, so a cell and the
    # count it sits under read one answer.
    unreadable = summary.get("unreadableRecords")

    def tests_cell(t):
        return _evidence_cell(t, trail.get(str(t.get("id"))), unreadable)
    show_tests = any(tests_cell(t) != "-"
                     for pe in shown_phases
                     for t in ((by_id.get(pe.get("id")) or {}).get("tasks") or [])
                     if isinstance(t, dict))
    # The `time` column is earned the same way, off the rollup's `timing` block
    # rather than a second reading of the records: a task in the rendered scope
    # has to carry one.
    timing = summary.get("timing") or {}
    timed = timing.get("tasks") or {}
    show_time = any(str(t.get("id")) in timed
                    for pe in shown_phases
                    for t in ((by_id.get(pe.get("id")) or {}).get("tasks") or [])
                    if isinstance(t, dict))

    all_rows = {}
    # One line under a held task's row, parallel to its phase's rows: the status
    # column says THAT a task is held, only the recorded reason says why. `None`
    # for every other task, so a plan holding none prints no extra line.
    held_notes = {}
    for pe in shown_phases:
        ph = by_id.get(pe.get("id")) or {}
        rows = []
        notes = []
        for t in (ph.get("tasks") or []):
            if not isinstance(t, dict):
                continue
            tid = t.get("id") or "?"
            cells = [
                "%s %s" % (_marker(t.get("status")), tid),
                _clip(_one_line(t.get("title")), 44),
                _theme.label(t.get("status")) or "?",
                t.get("model") or "-",
                _clip(", ".join(unmet.get(tid, [])) or "-", 26),
            ]
            if show_tests:
                cells.append(tests_cell(t))
            if show_time:
                cells.append(_time_cell(timed.get(str(tid))))
            cells += [_short(t.get("commit")),
                      "READY" if tid in ready else ""]
            rows.append(cells)
            notes.append(("       held: %s" % _clip(
                _one_line(t.get("blockedReason")) or "(no reason recorded)", 88))
                if t.get("status") == "held" else None)
        all_rows[pe.get("id")] = rows
        held_notes[pe.get("id")] = notes

    # `tests` sits beside `commit` because they are the same kind of fact -- what
    # HAPPENED to this task -- and because both spell "nothing recorded" as `-`.
    # The column is as wide as the longest word actually present.
    cols = (("task", "title", "status", "model", "waiting on")
            + (("tests",) if show_tests else ())
            + (("time",) if show_time else ())
            + ("commit", ""))
    widths = [len(c) for c in cols]
    for rows in all_rows.values():
        for r in rows:
            for i, cell in enumerate(r):
                widths[i] = max(widths[i], len(cell))

    def fmt_row(cells):
        return "     " + "  ".join("%-*s" % (widths[i], cells[i])
                                   for i in range(len(cols))).rstrip()

    out.append("")
    out.append(fmt_row(list(cols)))

    for pe in shown_phases:
        out.append("")
        pdone, ptotal = pe.get("done", 0), pe.get("total", 0)
        ph = by_id.get(pe.get("id")) or {}
        head = "  %-4s %-26s %-11s %s %d/%d" % (
            pe.get("id") or "?", _clip(pe.get("title") or "", 26),
            _theme.label(pe.get("status")) or "?",
            _tasks_bar(pdone, ptotal, pe.get("cancelled", 0), 12), pdone, ptotal)
        # `cancelled` is counted separately and never folded into `done` -
        # `rollup`'s comment is right that a bar reading 5/5 for three landed
        # tasks and two dropped ones would be a lie in the one direction that
        # matters. `ptotal` itself is the OTHER direction of that same lie
        # fixed: it no longer counts a dropped task as part of what is still
        # outstanding, so `pdone/ptotal` is the fraction of the RUNNABLE work
        # that landed, and the parenthetical below is what tells the reader
        # some of the gap they might expect is not a gap at all.
        #
        # NON-ZERO ONLY, and that is the one case where silence and zero say the
        # same thing. `(0 cancelled)` on every phase is noise.
        if pe.get("cancelled"):
            head += "  (%d cancelled)" % pe["cancelled"]
        # Every task terminal and no sign-off recorded: the work is finished and
        # nobody has reviewed it. Said on the line, because the status column still
        # reads in_progress and a reader would otherwise take it for work in flight.
        if pe.get("signoffDue"):
            head += "  sign-off due"
        # The badge, off the rollup's already-resolved tier rather than the raw
        # field: an invalid `priority` orders nothing, and a badge rendered from
        # the raw value would advertise a pin the run does not honour. The table
        # itself stays in MANIFEST order - the written plan is the plan, and
        # priority is an overlay on which of its READY tasks runs first.
        if pe.get("priority") is not None:
            head += "  prio %d" % pe["priority"]
        if ph.get("branch"):
            head += "  %s" % ph["branch"]
        # A PHASE carries a pointer too, and `--fail-on failing-tests` reads it. A
        # render that showed only the task column would leave a tripped gate with
        # nothing on screen explaining it. Printed only when the phase records
        # something: absent is the ordinary case, and a `tests -` on every phase
        # head would be noise for every plan that has never run a gate. The word
        # is the row's, so a phase whose own record cannot be read says so.
        phase_tests = _status_facts.evidence_row(
            ph, "phase", unreadable=unreadable)["status"]
        if phase_tests:
            head += "  tests %s" % _clip(phase_tests, EVIDENCE_CELL_MAX)
        # THE THIRD PLACE'S OWN WORD, beside the sign-off gate's above and never
        # in place of it - a phase can be `passed` on its own gate and still
        # unwritten by the full run. A basis with no claim is noise: with no
        # `meta.fullGate` at all `full_run_block` returns `{}`, this phase is
        # never a key in it, and the column renders exactly as it always has -
        # no `full: not_declared` text anywhere.
        full_row = (summary.get("fullRun") or {}).get(pe.get("id"))
        if isinstance(full_row, dict):
            answer = full_row.get("answer")
            if answer == _vocab.FULL_STATUS_WHOLE:
                # The SAME word `_manifest_vocab.VERIFIED` spells for this
                # place, on purpose - one vocabulary rather than a rendering
                # that invents a second spelling of "whole".
                word = _vocab.VERIFIED[2]
            elif answer == _vocab.FULL_STATUS_PROVISIONAL:
                word = "provisional (since %s)" % (ph.get("mergedAt") or "?")
            elif answer == _vocab.FULL_STATUS_UNKNOWN:
                word = "unknown - %s" % (full_row.get("basis") or "?")
            else:
                word = None
            if word:
                head += "  full %s" % _clip(word, 88)
        # CI's recorded word for the phase. Off the rollup entry, so the
        # --json `ciWord` and this clause are one string; a phase with no `ci`
        # key has no such entry and prints nothing.
        if pe.get("ciWord"):
            head += "  %s" % _clip(pe["ciWord"], 88)
        head += _time_clause(
            (timing.get("phases") or {}).get(str(pe.get("id"))))
        out.append(head)
        # WHICH COPY THIS ROW IS, whenever it is not this checkout's own live
        # one: a phase in flight elsewhere is shown as that copy holds it, and
        # a row whose live copy could not be read says it shows this
        # checkout's and that this may not be current. Never clipped - the
        # end of the sentence is the half that says whether to trust it.
        if isinstance(pe.get("copy"), dict):
            out.append("       copy: %s" % (pe["copy"].get("basis"),))
        if pe.get("desiredOutcome"):
            out.append("       desired: %s"
                       % _clip(_one_line(pe["desiredOutcome"]), 88))
        scope = _scope_line(manifest, ph, pe)
        if scope:
            out.append(scope)
        if pe.get("id") in unmet and pe.get("status") != "done":
            out.append("       blocked by: %s"
                       % _clip(", ".join(unmet[pe["id"]]), 70))
        # WHERE SIGN-OFF IS DUE, the done tasks carrying no intent answer - the
        # question sign-off has to address. Only there: a plan older than the
        # field has no answer on any finished phase, and listing those would be a
        # line about history nobody can rewrite.
        if pe.get("signoffDue"):
            unanswered = _status_facts.intent_unanswered(ph)
            if unanswered:
                out.append("       no intent answer: %s"
                           % _clip(", ".join(unanswered), 70))
        # A finding sign-off left open on purpose, with the reason or the
        # destination it was recorded with - on every phase that holds one,
        # signed off or not, since the signed-off phase is where it lives.
        for left in _status_facts.findings_left_open(ph):
            out.append("       left open: %s" % _clip(_one_line(left), 120))
        for r, note in zip(all_rows.get(pe.get("id")) or [],
                           held_notes.get(pe.get("id")) or []):
            out.append(fmt_row(r))
            if note:
                out.append(note)

    # WHAT THE VIEW LEFT OUT, said where it was left out. Both counts, because
    # they answer different questions - how much of the PLAN is out of sight, and
    # how much of the OUTPUT the fold actually bought - and the view is named so
    # the line carries the basis that makes it true rather than an unattributed
    # number. Emitted only when something really was hidden: `--view all` folds
    # nothing, and a line reporting a remainder of zero is noise.
    if not only_phase and segs is not None:
        hidden = [p for p in summary["phases"]
                  if _vocab.segment_of(p.get("status")) not in segs]
        if hidden:
            rows = sum(len((by_id.get(p.get("id")) or {}).get("tasks") or [])
                       for p in hidden)
            out.append("  --view %s hides %d phase(s) and %d task row(s) - "
                       "--view all shows them" % (view, len(hidden), rows))
    # WHICH RECORD THE `tests` WORDS CAME FROM, said under the table. The mark's
    # meaning only where a marked cell is on screen; a trail git could not read
    # whenever the rollup says so, with git's reason, because then every cell is
    # the pointer's even where the commit may say otherwise.
    if show_tests and any(r[cols.index("tests")].endswith(TRAIL_CELL_MARK)
                          for rows in all_rows.values() for r in rows):
        out.append("  tests: a cell marked%s is the Audit-Gate trailer of the "
                   "task's own commit; an unmarked one is the plan's "
                   "testEvidence pointer" % (TRAIL_CELL_MARK,))
    if summary.get(TRAIL_ERROR_KEY):
        out.append("  tests: the verdicts on the task commits could not be "
                   "read - %s; every tests word is the plan's testEvidence "
                   "pointer" % (summary[TRAIL_ERROR_KEY],))
    return out


def _ready_lines(manifest, summary, pt=None):
    """READY NOW — what can be started right this second, and how many there are.

    A wide-open plan can have hundreds of ready tasks, and a 464-line list is a
    list nobody reads. Fold it, and SAY the count — a silent cap would read as
    "that is all of them", which is the worse failure. The empty case is a
    sentence rather than an absent heading, because "nothing is ready" and "this
    surface forgot to say" must not look the same."""
    pt = pt or _cli_fmt.PLAIN
    out = [""]
    ready_list = summary["ready"]
    # The same sentence the panel and both reports print, from the same key. A
    # phase pinned first that its own dependencies will not let through is
    # SKIPPED, and a silent skip reads as "the plan is being followed" - which
    # is the failure this whole block already exists to refuse one line down.
    # It prints in the empty case too: "nothing is ready" and "the phase you
    # pinned is blocked" are different news.
    pnote = summary.get("priorityNote")
    copies = _copy_notes(summary)
    if not ready_list:
        out.append(pt.paint("  READY NOW  nothing - every pending task is "
                            "waiting on something, or the plan is complete",
                            "header"))
        if pnote:
            out.append("    note: %s" % pnote)
        return out + copies
    shown = ready_list[:READY_LIST_MAX]
    out.append(pt.paint("  READY NOW  %d task(s)%s"
                        % (len(ready_list),
                           "" if len(shown) == len(ready_list)
                           else ", first %d shown" % len(shown)),
                        "header"))
    if pnote:
        out.append("    note: %s" % pnote)
    task_by_id = _mio.tasks_by_id(manifest)
    for tid in shown:
        t = task_by_id.get(tid) or {}
        out.append("    %-9s %-44s %-7s run: /audit:run %s"
                   % (tid, _clip(_one_line(t.get("title")), 44),
                      t.get("model") or "-", tid))
    if len(shown) < len(ready_list):
        out.append("    ... and %d more - /audit:next runs the first in order"
                   % (len(ready_list) - len(shown)))
    return out + copies


def _copy_notes(summary):
    """One line per phase this list was read from a copy other than this
    checkout's own live one, and one when nobody could ask which those are.

    Said in READY NOW and not only in the table, because `--short` carries
    this block and no table: a phase whose tasks a worktree finished is
    ABSENT from the list, and an absence with no word beside it reads as
    this checkout's own state. Said for every such phase, whether or not it
    has a task listed, for that reason.
    """
    out = ["    phase %s %s" % (p.get("id"), p["copy"].get("basis"))
           for p in summary.get("phases") or []
           if isinstance(p, dict) and isinstance(p.get("copy"), dict)]
    if summary.get("liveCopyError"):
        out.append("    %s" % (summary["liveCopyError"],))
    return out


def _scope_line(manifest, phase, entry):
    """`area: api, security   review: backend-review (area api)` — or nothing.

    Two facts that were computable and never shown. The area tags existed since
    v0.16 and appeared only in the report and the panel, so the terminal — the
    surface an orchestrator run actually watches — could not tell you which part of
    a monorepo a phase belonged to. And the review skill was resolvable but never
    resolved: a reader had to check the phase, then the registry, then meta, to
    learn who signs this phase off.

    The BASIS is printed with the answer. A reviewer chosen three levels away is
    otherwise a reviewer nobody can explain, and "backend-review" alone gives no
    hint about which of the three files to edit to change it.

    Nothing is printed when there is nothing to say — no tags and no reviewer is
    the ordinary single-app repo, and a line saying so on every phase would be
    this feature charging every project for a monorepo it does not have.
    """
    parts = []
    tags = (entry or {}).get("area") or areas_of((phase or {}).get("area"))
    if tags:
        parts.append("area: %s" % _clip(", ".join(tags), 44))
    skill, basis = _areas.resolve_review_skill(manifest, phase)
    if skill:
        parts.append("review: %s (%s)" % (_clip(skill, 40), basis))
    return "       " + "   ".join(parts) if parts else ""


def _one_line(text):
    return " ".join(str(text or "").split())


def _clip(text, limit):
    """Truncate with a visible marker, and never mid-word if a word boundary is
    close. A bare slice produced rows like 'Fix BUG-3: cart total off-by-one with st',
    which reads as corruption rather than as elision."""
    s = str(text or "")
    if len(s) <= limit:
        return s
    cut = s[:limit - 3]
    space = cut.rfind(" ")
    if space >= limit - 14:          # only back up to a word break if it is near
        cut = cut[:space]
    return cut.rstrip(" ,;:") + "..."


def _usage_line(summary, usage):
    """`usage: <tokens> tok - ~$<cost> equiv - this phase <tokens>`.

    The cost clause is dropped when `showCost` is false, because naming dollars
    would leak exactly what that setting exists to hide. The phase clause is
    dropped when nothing is running, because there is no phase to attribute to.

    A phase carrying `mergedAt` is never "this phase", whatever `status` still
    says: `close-phase.py` stamps `mergedAt` and never touches `status`, so a
    phase whose branch landed hours ago can still read `in_progress`. Printing
    its token count as the RUNNING phase's spend would attribute fresh work to
    a phase that stopped accruing any the moment it merged. `summary["phases"]`
    carries `running` for exactly this reading - `_mio.phase_running`, which also
    passes over a phase only awaiting sign-off - see `rollup()`."""
    totals = usage.get("totals") or {}
    parts = ["usage: %s tok" % _fmt.fmt_tokens(totals.get("tokens"))]
    if usage.get("showCost"):
        parts.append("~%s equiv" % _fmt.fmt_cost(totals.get("costUSD")))
    running = [p.get("id") for p in summary["phases"] if p.get("running")]
    if running:
        per = (usage.get("byPhase") or {}).get(running[0]) or {}
        if per:
            parts.append("this phase %s" % _fmt.fmt_tokens(per.get("tokens")))
    # The rate table behind this cost AND behind the budget lines under it, which
    # is why it belongs here rather than only in the report: those percentages are
    # what the preflight budget check acts on, and a number that can stop a phase
    # should say what priced it. The phrase is the one `usage_summary` recorded
    # (`rate_basis_phrase` over the resolver's answer), the same words the
    # report and `/audit:usage` print; a block that arrived without it says so
    # rather than guessing the shipped table's date into it.
    if usage.get("showCost") and (totals.get("tokens") or 0):
        parts.append(usage.get("rateBasis") or "rate basis not served")
    return " - ".join(parts)


def _budget_lines(summary, usage, pt=None):
    """Budget lines, and only for phases that actually declare one.

    Renders nothing when no phase carries a `budgetUSD`, which is the common case —
    an empty "0 of 0" frame would be worse than silence, the same call
    `_budget_block` makes in the HTML report. Phases without a budget are counted in
    a footnote rather than drawn at 0%: an unbudgeted phase is not a phase at zero."""
    if not usage.get("showCost"):
        return []                       # a budget is a money claim; honour the setting
    budgets = usage.get("budgets") or {}
    rows = [p for p in (budgets.get("phases") or []) if p.get("budget")]
    if not rows:
        return []
    pt = pt or _cli_fmt.PLAIN
    out = []
    for p in sorted(rows, key=lambda x: -(x.get("pct") or 0)):
        pct = p.get("pct") or 0.0
        flag = ""
        if pct >= 100.0:
            flag = "  " + pt.paint("OVER", "finding")
        elif pct >= BUDGET_WARN_PCT:
            flag = "  " + pt.paint("WARN", "warn")
        # `pct` is ALREADY a percentage, so the whole is a literal 100 — a
        # percentage is a hundred-cell bar. bar_cells' clamp is what keeps an
        # over-budget phase (470%) inside its own bracket.
        out.append("  budget %-5s %s %3.0f%%  %s of %s%s"
                   % (p.get("id") or "?", _fmt.fmt_bar(pct, 100, 12), pct,
                      _fmt.fmt_cost(p.get("spent")), _fmt.fmt_cost(p.get("budget")),
                      flag))
    unbudgeted = len(budgets.get("phases") or []) - len(rows)
    if unbudgeted:
        out.append("  budget       %d phase(s) declare none - not shown, and not "
                   "phases at zero" % unbudgeted)
    return out


def _area_lines(summary, pt=None):
    """`BY AREA` — the per-area rollup, printed instead of only shipped in --json.

    `summary["areas"]` has been computed (and carried in --json) since the tags
    existed; this renders THAT block rather than re-deriving it, so the terminal
    and the machine can never disagree. Nothing is printed when no phase carries
    a tag — the ordinary single-app repo pays nothing for this, the same call
    `_scope_line` makes.

    The `untagged` footer keeps the columns honest: without it, phases carrying
    no tag would silently vanish from the one grouping a monorepo reader trusts.
    And the multi-tag caveat is stated only when a phase actually carries more
    than one tag — a phase tagged with N areas counts its tasks under each of
    the N, so the per-area column can sum past the plan total, and a reader who
    adds the column up deserves to be told why. A single-tag project has nothing
    to be warned about, so it is not."""
    areas = summary.get("areas") or {}
    if not areas:
        return []
    pt = pt or _cli_fmt.PLAIN
    phases = [p for p in (summary.get("phases") or []) if isinstance(p, dict)]
    untagged = [p for p in phases if not p.get("area")]
    rows = [(tag, g.get("phases", 0), g.get("done", 0), g.get("total", 0),
             g.get("owner"), g.get("cancelled", 0))
            for tag, g in sorted(areas.items())]
    if untagged:
        rows.append(("untagged", len(untagged),
                     sum(p.get("done", 0) for p in untagged),
                     sum(p.get("total", 0) for p in untagged), None,
                     sum(p.get("cancelled", 0) for p in untagged)))
    # The cross-cutting blind spot (v0.37 B3), said HERE and said ONCE. The
    # surface was a choice among three: the VALIDATOR would print a line per
    # untagged phase (a wall on a plan where untagged is common and perfectly
    # legal), a PANEL per-phase-row note repeats itself fifty times at fifty
    # phases, and this rollup is the one place a reader is already comparing
    # tags against phases - directly under the untagged row it explains.
    # Aggregated by construction (one line however many phases), and gated on
    # the registry existing: with no meta.areas there are no defaults to miss.
    advisory = bool(untagged) and bool(summary.get("areasRegistered"))
    out = ["", pt.paint("  BY AREA  %d tag(s) - %d of %d phase(s) tagged"
                        % (len(areas), len(phases) - len(untagged),
                           len(phases)), "header")]
    w = max(len(r[0]) for r in rows)
    for tag, n_ph, done, total, owner, cancelled in rows:
        line = ("    %-*s  %2d phase(s)  %s %d/%d tasks%s"
                % (w, tag, n_ph, _tasks_bar(done, total, cancelled, 12), done, total,
                   (" (%d cancelled)" % cancelled) if cancelled else ""))
        if owner:
            # The advisory owner, from the same rollup --json ships - the
            # person to coordinate with, never an assignee.
            line += " - %s" % owner
        out.append(line)
    if advisory:
        out.append("    note: area defaults (skills, reviewer, owner) do not "
                   "apply to untagged phases - tag them, or leave them out of "
                   "the areas system on purpose")
    if any(len(p.get("area") or []) > 1 for p in phases):
        out.append("    note: a phase with several tags counts under each - "
                   "per-area sums can exceed the plan total")
    return out


def _bug_lines(manifest, summary, pt=None):
    bugs = [b for b in ((manifest or {}).get("bugs") or []) if isinstance(b, dict)]
    if not bugs:
        return []
    pt = pt or _cli_fmt.PLAIN
    # `_mio.tasks_by_id` drops a task with no id, where the index built here used
    # to key it under `None`. That is the shape `_manifest_io.effective_bug_status`
    # documents as the hazard it guards against — a bug with no `taskId` matching
    # the `None` key and reading 'fixed'. The guard still stands; the hazard it
    # guards against no longer reaches it from this file.
    tasks = _mio.tasks_by_id(manifest)
    ready = set(summary["ready"])
    out = ["", pt.paint("  BUGS  %d total - %d open (%d high severity)"
                        % (summary["bugs"]["total"], summary["bugs"]["open"],
                           summary["bugs"]["openHighSeverity"]), "header")]
    # A fix a live copy elsewhere shows done, named on the line under its bug
    # (`_status_facts.bugs_fixed_elsewhere`): the bug stays open here, and the
    # copy that holds the fix is the news. Never clipped, for the copy line's
    # reason - the end of the sentence says which file it was.
    shown = dict((e.get("id"), e) for e in
                 (summary["bugs"].get("elsewhere") or [])
                 if isinstance(e, dict))
    for b in bugs:
        eff = effective_bug_status(b, tasks)
        if eff in CLOSED_BUG:
            continue
        flag = ""
        if b.get("taskId") in ready:
            flag = "   its fix is READY: /audit:run %s" % b["taskId"]
        out.append("    %-8s %-11s %-5s %s%s"
                   % (b.get("id") or "?", _theme.label(eff) or "?",
                      b.get("severity") or "-",
                      _one_line(b.get("title"))[:44], flag))
        there = shown.get(b.get("id"))
        if there:
            out.append("             %s elsewhere by task %s - %s"
                       % (there.get("status"), there.get("taskId"),
                          there.get("copy") or "which copy could not be named"))
    return out


def _proposal_lines(manifest, summary, pt=None):
    """Parked proposals — phases synthesized by /audit:init but not materialized.

    Listed only while parked (status 'proposed'): a materialized proposal is
    already visible as its phase, and a dropped one is history. A payload-bearing
    row carries the copy-pasteable materialize command; a legacy free-form entry
    (no payload) is listed without one — there is nothing to materialize.

    A status OUTSIDE that vocabulary (hand-written or older-init entries carry
    things like "open") is neither parked nor history — it used to be silently
    invisible here, which is the one failure a status surface must not have.
    Such entries are counted in a legacy footer that points at
    /audit:propose list, which reads them in full. The validator stays tolerant
    of them on purpose; counting is this surface's job, judging is not.

    THE ROWS COME FROM `_proposals.proposal_rows` AND THE CLASSIFICATION FROM
    THE RAW STATUS. This block used to walk `proposals[]` itself and
    compose the reserved cell itself, which made it the third spelling of a
    string two other surfaces already print. Routing it NAIVELY would have
    changed what it reports, and that is the thing the fault turned on:
    `proposal_rows` normalises a MISSING status to `proposed`, so an entry
    carrying none would have moved out of the legacy footer and into the parked
    list -- a status surface inventing a status is exactly the failure the
    paragraph above is about. So the rows carry both readings and this block
    reads `statusRaw`/`statusKnown`, which is the same classification it always
    made, from a derivation it no longer owns."""
    rows = _proposals.proposal_rows(manifest or {})
    # `_status_facts.is_parked_proposal`, not `== "proposed"` spelled again here:
    # the rollup that feeds the header line above asks the same question, and the
    # two used to answer it differently — see that function for what `parked`
    # means and why the payload is not part of it.
    parked = [r for r in rows if _status_facts.is_parked_proposal(r["statusRaw"])]
    legacy = [r for r in rows if not r["statusKnown"]]
    if not parked and not legacy:
        return []
    pt = pt or _cli_fmt.PLAIN
    sp = summary.get("proposals") or {}
    out = ["", pt.paint("  PROPOSALS  %d total - %d parked"
                        % (sp.get("total", len(rows)), len(parked)),
                        "header")]
    for r in parked:
        row = "    %-16s %-14s %s" % (
            r["id"] or "?", _proposals.reserved_cell(r),
            _clip(_one_line(r["name"] or r["id"]), 40))
        if r["hasPayload"]:
            row += "   materialize: /audit:propose materialize %s" % (r["id"] or "?")
        out.append(row)
    if legacy:
        out.append("    +%d legacy proposal(s) (free-form) - /audit:propose list"
                   % len(legacy))
    return out


def _resumable_lines(manifest, summary, pt=None):
    """Flag an interrupted run, which is the one state a reader must not miss.

    A phase with `mergedAt` set is skipped even when `status` still reads
    `in_progress`: its branch already landed, so `/audit:resume`'s `git switch`
    has nothing to switch to. `close-phase.py` stamps `mergedAt` without ever
    writing `status`, which is what leaves a merged phase looking interrupted
    forever if this does not ask about the stamp too.

    `_mio.phase_running` is that question and the rest of it, asked where the plan
    gate asks it: a phase whose every task is finished and whose sign-off is not
    recorded still reads in_progress, and has no run in it to resume.

    `manifest` is THIS CHECKOUT'S OWN PLAN, never one with live copies laid
    over it: `/audit:resume` resumes a run from here, and a phase another
    worktree has running is not interrupted because its copy says
    in_progress. For the same reason a phase whose lock is held by a live
    holder (`summary["locks"]`, `judge`'s verdict) is skipped - that is a run
    going on, not one that stopped. A gone holder's phase still prints."""
    pt = pt or _cli_fmt.PLAIN
    prefix = _status_facts.PHASE_LOCK_PREFIX
    running_live = set(
        str(r.get("name"))[len(prefix):]
        for r in ((summary or {}).get("locks") or {}).get("held") or []
        if isinstance(r, dict) and r.get("live") is True
        and str(r.get("name")).startswith(prefix))
    for p in ((manifest or {}).get("phases") or []):
        if not isinstance(p, dict) or str(p.get("id")) in running_live:
            continue
        if _mio.phase_running(p):
            where = " on %s" % p["branch"] if p.get("branch") else ""
            return ["", pt.paint(
                "  RESUMABLE  phase %s is %s%s - interrupted? "
                "run /audit:resume"
                % (p.get("id") or "?",
                   (_theme.label("in_progress") or "in progress").lower(),
                   where), "warn")] + _stop_note_lines(p)
    return []


# The note the driver writes on a task when it hands the task to an executor
# and stops (`STOP_NOTE` in drive-phase.py). Status cannot import the driver, so
# the shape is held here and `sn4` pins the two to agree.
_STOP_NOTE_RE = re.compile(r"^drive stop: handed out the (\w+) \((?:agent|session)\) "
                           r"for the start of (\S+) over scope \S+$")


def _stop_note_of(text):
    """`(role, start)` of a stop note's text, or None when `text` is not one."""
    found = _STOP_NOTE_RE.match(str(text or ""))
    return (found.group(1), found.group(2)) if found else None


def _stop_note_lines(phase):
    """Where the run stopped, read off the plan alone: the drive's stop on
    `phase` while it is open (`_decide.open_stop` - an answered stop is history
    and prints nothing) and, for each in-progress task, the newest stop note it
    carries for the start it holds now. A note of an earlier start is history
    and prints nothing; so does a phase holding neither."""
    out = []
    stop = _decide.open_stop(phase)
    if stop and stop.get("decision"):
        out.append("    stop note  phase %s: %s on %s at %s%s" % (
            phase.get("id") or "?", stop["decision"], stop.get("subject") or "?",
            stop.get("at") or "?",
            " - %s" % (stop["basis"],) if stop.get("basis") else ""))
    for task in phase.get("tasks") or []:
        if not isinstance(task, dict) or task.get("status") != "in_progress":
            continue
        held = None
        for note in task.get("notes") or []:
            read = _stop_note_of(note.get("text")) if isinstance(note, dict) else None
            if read and read[1] == str(task.get("startedAt")):
                held = note
        if held is not None:
            out.append("    stop note  %s: %s (noted %s)" % (
                task.get("id") or "?", held["text"], held.get("at") or "?"))
    return out


def _unfinished_lines(summary, pt=None):
    """UNFINISHED — a phase lock still held while that phase has work of its own
    ready, or whose ready work could not be counted from the live copy.

    THE OTHER HALF OF A RUN STOPPING MID-PHASE. The condition makes the state
    gradeable; this is what makes it VISIBLE, and visibility is what the defect
    was actually about — no gate had failed, nothing had refused, and the run
    simply sat there until
    somebody asked a day later. The surface everyone checks first has to say so.

    NOTHING AT ALL WHEN NOBODY LOOKED. Every other caller of `render_status` —
    and every `--json` invocation — passes a summary with no `locks` block, and
    a render is not a verdict: printing `unfinished_runs`' refusal there would
    put a gate's sentence into a report nobody asked to gate. The condition is
    where an unasked question is refused; here it is simply not asked.

    TWO ARMS, BECAUSE THEY ARE TWO DIFFERENT PIECES OF NEWS. "a run stopped
    mid-phase" and "the locks could not be read" have different repairs, and
    collapsing them under one heading is the reading this repository refuses
    everywhere else. Neither arm restates the sentence itself, which stays in
    `_status_facts` so the render and the exit code cannot disagree.

    NOT FOLDED INTO `RESUMABLE`, which sits directly above it. That block reads
    the PHASE STATUS this checkout's plan wrote down, and consults a lock only
    to stay quiet while a live holder is running the phase; this one reads the
    LOCK on disk. A phase left `in_progress` by an interrupted command is a
    different fact from a lock nobody gave back, they can each be true without
    the other, and one heading over two pieces of evidence is how a reader
    stops trusting either.
    """
    pt = pt or _cli_fmt.PLAIN
    block = (summary or {}).get("locks")
    if not isinstance(block, dict):
        return []
    if block.get("error"):
        return ["", pt.paint("  UNFINISHED  unknown - %s" % block["error"],
                             "warn")]
    rows = unfinished_runs(summary)
    if rows is None:
        return []
    # The heading counts every row it lists, and a row may be a lock whose
    # ready work could not be counted from the live copy - so it promises what
    # each line says rather than that every one is a run with work left.
    out = ["", pt.paint("  UNFINISHED  %d held phase lock(s) to look at - each "
                        "line says how much of that phase's own work is still "
                        "ready and which copy it was counted from, or why it "
                        "could not be counted"
                        % len(rows), "warn")]
    out += ["    %s" % r for r in rows]
    return out


# `_load_usage_fmt()` used to sit here: a runtime load of audit-usage.py — an ENTRY
# POINT, a peer of this one — purely to borrow its `bar()`. The share bar now lives in
# _fmt (`fmt_bar`/`bar_cells`), which this file already imports for fmt_tokens/fmt_cost,
# so the four call sites take the same downward edge as everything else and the loader
# has nothing left to load. Its entry in _deps.KNOWN_LAYER_DEBT went with it — that
# list may only shrink, and only deliberately.


# --- the CLI ---------------------------------------------------------------------
# The one-line meaning of each `--fail-on` condition, keyed by the SAME tuple the
# gate evaluates (`_status_facts.CONDITIONS`). It is a dict rather than prose so
# `--help` can render it and a case can compare its keys against `CONDITIONS`: the
# names used to exist only in this file's docstring, unreachable from the
# command line, and a name added to `CONDITIONS` alone would have gone undocumented
# with nothing going red. `ap8`/`ap10` are what make that impossible now.
CONDITION_HELP = {
    "invalid": "the structural validator reports findings",
    # CLOSED IS A WORD RATHER THAN A LIST, and that is the repair the second
    # closing verdict forced rather than a vaguer sentence: three words spelled
    # here is a fourth copy of the vocabulary, and the day one is added this line
    # goes on describing the old one while `CLOSED_BUG` decides. What closes a bug
    # is the schema's enum and `/audit:bug close`; what this line owes the reader
    # is which bugs the condition counts.
    "open-high-bugs": "high-or-worse severity bugs not yet closed "
                      "(high/critical/blocker/severe/fatal/urgent/sev0-1/s0-1/p0-1); "
                      "with --ci-job, save those the CI cadence filed",
    "open-bugs": "ANY bug not yet closed (with --ci-job, save those the CI "
                 "cadence filed)",
    "blocked-tasks": 'any task with status "blocked"',
    "in-progress": 'any phase or task "in_progress" (for release-freeze gates)',
    "over-budget": "a phase at or past 100% of its `budgetUSD`",
    "budget-80": "a phase at or past %g%% of its `budgetUSD`" % BUDGET_WARN_PCT,
    "invariant-breach": "a started phase breaks an orchestrator invariant "
                        "(scripts/governance/verify-invariants.py reads git, the "
                        "shard, the journal and the ledger; several git calls per "
                        "phase, so it is opt-in)",
    # THE MEMBERSHIP AND ITS REASONING TRAVEL TOGETHER, because the set is a
    # judgement and a user gating a pipeline on it is entitled to the argument
    # rather than to the list. `passed` is the only verdict that signs anything off;
    # `empty-gate` says no gate was configured, which is a plan's choice and not a
    # result. `no-checks` is the one worth spelling out: it is exit 0, and a reader
    # who assumed exit 0 meant "tests passed" would be reading a green build with no
    # tests in it as a signed-off one. `gate-mutated` is exit 0 as well and is the
    # same misreading one step further on: every command came back green AND the
    # gate rewrote the files it was grading, so the exit code describes bytes the
    # gate produced - the run whose own verdict line says GATE MUTATED THE TREE, and
    # the one this condition used to pass because the enum had no word for it.
    # `timed-out`, `cancelled` and `could-not-run` reached no verdict at all - the
    # first two were stopped, the third never started - and a gate whose job is to
    # refuse to sign off on unfinished evidence must refuse those too.
    "failing-tests": "a recorded test run that cannot sign work off "
                     "(`testEvidence.status` on a task or phase is `failed`, "
                     "`gate-mutated` - exit 0, and the gate rewrote what it was "
                     "grading - `no-checks` - exit 0, and still not a verdict - "
                     "`timed-out`, `cancelled` or `could-not-run`, which never "
                     "started at all; `passed` and `empty-gate` do not trip it, "
                     "an ABSENT block never does because absent means no run was "
                     "recorded rather than a failure, and a word this build does "
                     "not recognise is reported as itself and judged by nothing, "
                     "since the enum may gain members. A task or phase whose own "
                     "run record cannot be read trips it too, as `unreadable`, "
                     "naming the record and the step that gets out. It reports "
                     "what the manifest says; whether the ledger holds that run "
                     "is /audit:doctor's question)",
    "no-test-evidence": "a `done` task OR PHASE carrying no `testEvidence` at "
                        "all (that COULD have carried one - see the boundary "
                        "below. Both scopes, exactly "
                        "like failing-tests above: a "
                        "phase's sign-off gate records a run of its own and no "
                        "task's pointer stands in for it, so a task-only reading "
                        "would go quiet on the one sign-off this condition exists "
                        "to ask about. It is opt-in, and deliberately out of "
                        "the --gate default: a plan that has never recorded a "
                        "run carries no "
                        "pointers anywhere, so a default holding this would fail "
                        "every build on the day the plugin was upgraded). Work "
                        "finished BEFORE the evidence boundary - the earlier of "
                        "`meta.evidenceSince.at` and the earliest run in the "
                        "ledger - is EXCUSED, because a plan adopted mid-flight "
                        "finished it before the recorder existed and no setting "
                        "could tell that apart from neglect; the gate prints the "
                        "basis it excused on. A subject the plan cannot date is "
                        "named apart, since the repair is to set `completedAt` / "
                        "`mergedAt` rather than to run the gate. A done subject "
                        "whose own run record cannot be read has no evidence "
                        "either, and is named apart too. And when a "
                        "source of the boundary could not be READ, work excused "
                        "on it fails instead: an unaskable source may have held "
                        "an earlier moment, which would make the excuse wider "
                        "than it should be",
    # The lead sentence stays SHORT on purpose: `--help` wraps this at a fixed
    # width behind an indent, and case ap9 asserts the part before the first
    # bracket survives on one line.
    "stranded-skills": "a skill this plan NAMES that a clone would not load "
                       "(one in somebody's home directory, or from a plugin the "
                       "COMMITTED .claude/settings.json does not declare in both "
                       "of its keys. Graded from the repository alone and never "
                       "from a home directory, so the verdict is the same on "
                       "every runner as on the author's laptop - which is the "
                       "point, since the machine that wrote the plan is the one "
                       "machine where every name resolves. Opt-in and "
                       "deliberately out of the --gate default: a plan naming a "
                       "skill only its author has is a correct observation about "
                       "a repository nobody may ever clone, and /audit:doctor "
                       "already says so at exit zero)",
    # The lead sentence stays short for `stranded-skills`' reason - ap9 asserts
    # the part before the first bracket survives on one line of `--help`.
    "unfinished-run": "a phase lock still held with tasks ready to run "
                      "(a run that stopped mid-phase: "
                      "a wave committed, the next wave was named, and the turn "
                      "ended. THREE STATES, and the third is the reason this is "
                      "worth having - a lock held while its own phase has "
                      "ready work left, counted from the copy holding that "
                      "phase live, is an unfinished run, and so is a held lock "
                      "whose count could not be taken from that copy; no lock "
                      "and no ready work is a finished "
                      "plan, and NO LOCK with ready work left is every planned "
                      "phase there has ever been, which is why it must not "
                      "trip. A STALE lock counts as readily as a live one: the "
                      "liveness verdict resolves every uncertainty to live, so "
                      "`gone` is the positive finding that the holder was "
                      "probed and is not there, and a signal that fell silent "
                      "as the abandonment became certain would go quiet exactly "
                      "when somebody finally looks. The sentence names which, "
                      "because the repair differs. Opt-in and out of the --gate "
                      "default: a lock lives in the shared git dir rather than "
                      "in the tree, so it is never cloned and a fresh CI "
                      "checkout holds none)",
    # The lead sentence stays SHORT on purpose, for `stranded-skills`' reason -
    # ap9 asserts the part before the first bracket survives textwrap on one line.
    "provisional": "a MERGED phase not yet certified WHOLE "
                   "(no green, measured, clean, verbatim full run's head is yet "
                   "known to contain this phase's merge - see VERIFIED and "
                   "FULL_STATUS in _manifest_vocab.py. Opt-in and out of the "
                   "--gate default, for `no-test-evidence`'s own reason: a plan "
                   "that has never recorded a full run, or names no "
                   "`meta.fullGate` at all, carries no whole-bearing row "
                   "anywhere, and a default holding this would fail every such "
                   "build the day the plugin adds it)",
    "stale-full-run": "a `provisional` phase a full run has already run past "
                      "(not merely unwritten - a full run that happened AFTER "
                      "this phase merged and STILL does not contain it, which "
                      "is a plan actively falling behind its own third place "
                      "rather than one that has not reached it yet. Opt-in and "
                      "out of the --gate default for the same reason "
                      "`provisional` is)",
    "unknown-full-run": "a MERGED phase whose full-run answer is UNKNOWN "
                        "(the question could not be asked at all: the phase "
                        "records no mergedHead, git could not establish "
                        "ancestry, or the evidence ledger could not be read or "
                        "located - the gate line carries which. Never counted "
                        "by `provisional`, whose claim is 'not yet contained'. "
                        "Opt-in and out of the --gate default for the same "
                        "reason `provisional` is; a plan naming no "
                        "`meta.fullGate` never trips it)",
    "trail-gap": "an event past `meta.trailSince` with no journal row "
                 "(a session, gate run, CI run, drive stop or answer, or "
                 "writer's claim; a journal that cannot be read fails it too. "
                 "Opt-in; a journal switched off, and events before the "
                 "boundary, are said and not failed)",
}
# What `--help` says about a condition CONDITION_HELP has no entry for. It is a
# `.get` default rather than a KeyError because the caller is `--help`: a condition
# added to `CONDITIONS` alone must make the omission visible in the output someone
# is reading, not take the help screen down. Case `ap10` fails the build on it
# either way, so this is loud without being fatal.
UNDOCUMENTED = "(undocumented - add it to CONDITION_HELP)"


def _conditions_epilog():
    """Every condition name with its meaning, for `--help`.

    Rendered from CONDITIONS + CONDITION_HELP rather than typed, so the listing a
    user reads IS the list the gate evaluates."""
    lines = ["conditions for --fail-on (comma list; the --gate default is",
             "  %s):" % ",".join(DEFAULT_GATE)]
    width = max(len(c) for c in CONDITIONS)
    body = 2 + width + 2
    for cond in CONDITIONS:
        lines.append(textwrap.fill(
            CONDITION_HELP.get(cond, UNDOCUMENTED), width=78,
            initial_indent="  %-*s  " % (width, cond),
            subsequent_indent=" " * body))
    lines.append("")
    lines.append(textwrap.fill(
        "Neither budget condition is in the --gate default: spend is a signal, "
        "not a defect, and a phase at 105% of budget may be entirely justified. "
        "Opt in when a budget is a commitment.", width=78))
    lines.append("")
    lines.append(textwrap.fill(
        "Neither test-evidence condition is in it either. A plan carries no "
        "`testEvidence` until something records a run, so a default holding "
        "them would fail builds on the day the plugin was upgraded rather than "
        "on the day anything went wrong. Absent evidence is never read as a "
        "failure by either one.", width=78))
    lines.append("")
    lines.append(textwrap.fill(
        "Nor is stranded-skills, for a reason of its own: a plan naming a skill "
        "only its author has is a correct observation about a repository nobody "
        "may ever clone. A team that wants it enforced is a team that will type "
        "it. What it does NOT do is pass quietly - a scan that could not run "
        "fails the condition rather than clearing it.", width=78))
    lines.append("")
    lines.append(textwrap.fill(
        "exit codes: 0 pass | 1 gate failed | 2 usage error / unreadable "
        "manifest. Under --json, stdout is exactly one JSON document and the "
        "human GATE line goes to stderr - the verdict is already in the "
        "payload's `gate` key.", width=78))
    return "\n".join(lines)


def build_parser():
    """The argument parser, separated so a case can read the option table.

    `allow_abbrev=False` on purpose: the hand-rolled parser this replaced treated an
    abbreviation as an unknown argument, and argparse's default would have silently
    started accepting `--js` for `--json` - a widening nobody asked for."""
    p = argparse.ArgumentParser(
        prog="audit-status.py", add_help=True, allow_abbrev=False,
        formatter_class=argparse.RawDescriptionHelpFormatter,
        description="Headless status rollup + CI gate for the audit manifest.",
        epilog=_conditions_epilog())
    p.add_argument("manifest", nargs="?", default=None,
                   help="path to the audit manifest (single-file or sharded "
                        "index); omitted, the project's configured "
                        "manifestPath, else docs/audit/audit-plan.json")
    p.add_argument("--json", action="store_true", dest="as_json",
                   help="print the rollup as JSON instead of the human render")
    p.add_argument("--discovery", action="store_true",
                   help="with --json only: add a `discovery` block naming the "
                        "skills and agents this project can actually see")
    # --section <key>: with --json only, print ONE top-level key of the same
    # payload. A projection, never a reshape - the bare payload is untouched, so
    # COMPATIBILITY's promise that an emitted key keeps being emitted is not put in
    # play. It exists because the orchestrator's budget step read the whole rollup
    # to reach one array inside `usage`.
    p.add_argument("--section", default=None, metavar="KEY",
                   help="with --json only: print one top-level key of the "
                        "payload instead of all of it")
    p.add_argument("--gate", action="store_true",
                   help="evaluate the fail conditions; exit 1 when any trips")
    p.add_argument("--fail-on", dest="fail_on", default=None, metavar="c1,c2,...",
                   help="override the gate conditions (see the list below)")
    # --task <id>: the gate of ONE task. Read by `open-high-bugs` alone, which
    # then sets aside the high bugs that task and its phase's open siblings are
    # fixing (`_status_facts.gate_exemptions`). THE FLAG IS THE ONLY CHANNEL:
    # an environment variable would be inherited by every other `--gate` run in
    # the same shell or CI job - sign-off included - and exempt bugs there.
    # `run-test-gate.py --task` appends it to the plan's gate step
    # (`with_gate_task`).
    p.add_argument("--task", default=None, metavar="ID",
                   help="with --gate: grade one task's gate - open-high-bugs "
                        "sets aside the bugs that task and the open tasks of "
                        "its phase are fixing, and names each; without it, "
                        "every open high bug counts")
    # --ci-job: this gate is the CI job's OWN status step, grading the plan the
    # CI cadence dispatched. There alone both bug conditions set aside the bugs
    # the cadence filed (`_status_facts.gate_set_aside`): that run counting
    # them would be red on its own earlier verdict, and reading it would file
    # another. Every other gate - a task's, sign-off's, a person's - counts
    # them, so a red run holds the phase. A FLAG, for `--task`'s reason: an
    # environment variable would reach every `--gate` in the shell. Refused
    # beside `--task` (a task's gate is never CI's own step) and without
    # `--gate`. This repository's `tools/verify.sh` passes it when `CI=true`.
    p.add_argument("--ci-job", dest="ci_job", action="store_true",
                   help="with --gate: this is the CI job's own status step - "
                        "set aside the open bugs the CI cadence filed for a "
                        "red run, which every other gate counts")
    # --phase <id>: scope the HUMAN render to one phase. /audit:phase and
    # /audit:next need a deterministic entry view; their per-task progress lines are
    # emitted as the work happens and cannot be pre-rendered, so this covers the
    # half that can be, rather than pretending to cover both.
    p.add_argument("--phase", default=None, metavar="ID",
                   help="scope the human render to one phase (totals stay "
                        "whole-plan)")
    # --view <segment>: scope the HUMAN render to a segment of the plan, the same
    # four words the report's toggle and the panel's Overview select already use.
    # NO DEFAULT HERE, deliberately: `None` means "the reader did not choose", and
    # main() then picks the way both of those surfaces pick. A default spelled
    # `"active"` in this table would open a finished plan on an empty table.
    p.add_argument("--view", default=None, choices=sorted(_vocab.VIEW_SEGS),
                   help="scope the human render to a segment of the plan "
                        "(default: active unless nothing is active or pending; "
                        "totals stay whole-plan)")
    # --color auto|always|never: ANSI for the human render only (--json and
    # --gate output stay plain). Resolution lives in _cli_fmt - the one place
    # CLI color lives.
    p.add_argument("--color", choices=list(_cli_fmt.MODES), default="auto",
                   help="ANSI color for the human render (auto colors only a TTY "
                        "and respects NO_COLOR; --json never colors)")
    # --short: with no --json and no --gate only, the condensed human render
    # (render_short) instead of the full one. NOT a new default — omitting the
    # flag renders exactly as before, which `sh0` pins byte for byte. Built for
    # the orchestration reference's own mid-run echo, where the phase table and
    # the per-task waiting-on column are not what a reader between waves needs;
    # a typed `/audit:status` never passes this itself.
    # --timeline <id>: the step timeline, read off the rollup's `timing` block
    # (`_task_timing.timeline` per task, `_task_timing.phase_steps` per phase),
    # human render only - `--json --section timing` carries the same figures.
    p.add_argument("--timeline", default=None, metavar="ID",
                   help="print where a task's wall time went step by step, or "
                        "for a phase id the per-step summary of its finished "
                        "tasks; human render only")
    p.add_argument("--short", action="store_true",
                   help="print the condensed render (overall line, usage line, "
                        "READY NOW, a pointer to the full view) instead of the "
                        "full one; ignored with --json or --gate")
    # --submodules <.gitmodules path> [--git-root <prefix>]: preflight guard,
    # exits 1 when a task file lives inside a submodule. Standalone mode.
    p.add_argument("--submodules", default=None, metavar="GITMODULES",
                   help="standalone preflight: exit 1 when a task file lives "
                        "inside a submodule listed in this .gitmodules")
    p.add_argument("--git-root", dest="git_root", default="", metavar="PREFIX",
                   help="path prefix stripped from task files before the "
                        "--submodules comparison")
    return _claude_home.attach_usage_hint(p)


def success_line(lines):
    """None, always: every render this command makes is a PAYLOAD, printed whole.

    The `--short` entry view is printed verbatim into the reply `/audit:phase`
    and the orchestrator open a run with, the bare table is what a typed
    `/audit:status` exists to show, and a gate's verdict lines are what CI
    reads - so there is no shorter line any of them could be said in. The
    command still goes through `_output.terse_cli`, so `--verbose` is accepted
    here as on every verb the main loop calls, and prints the same bytes.
    """
    return None


# What `--force` takes with a kept tree. git's bare `git worktree remove`
# refuses a tree with uncommitted or untracked files, and any tree with a
# submodule checked out, so the remover a redo's kept tree is offered is the
# forced one - and the row says what it destroys, since a kept tree is kept
# because it may hold work. Removing the tree removes its git directory under
# `.git/worktrees/`, and the submodule repositories of a linked tree live
# there, so a commit only one of them holds goes with it; the tree's detached
# HEAD was the only ref its last commit had, so that commit is left for gc.
# `kt8b` removes a tree that way with nothing saved and watches both go.
KEPT_TREE_FORCE = ("--force deletes its uncommitted, untracked and ignored files "
                   "and each submodule checked out in it, and with the tree's git "
                   "directory the submodule repositories kept there, so a commit "
                   "only one of them holds is destroyed; a commit on its detached "
                   "HEAD is left on no ref, for gc to collect. Carry what it holds "
                   "first, and save both with the commands below")

# The key the driver records a redo's kept tree under (`ASIDE_KEY` in
# drive-phase.py, `<id> set aside <n>`), which no task id has. Status cannot
# import the driver, so the shape is held here and `kt9c` pins the two to
# agree.
_ASIDE_KEY_RE = re.compile(r"^(.+) set aside \d+$")


def _is_aside_key(key):
    """Is `key` the shape a redo's kept tree is recorded under?"""
    return bool(_ASIDE_KEY_RE.match(str(key)))


def _shell_word(text):
    """`text` as one word of a POSIX shell command line - unchanged when it
    holds nothing a shell reads, single-quoted otherwise, so a path holding a
    space, or a Windows path's backslashes, stays one word.

    THE SHELL THESE ROWS ARE WRITTEN FOR IS A POSIX SHELL: sh or bash, and on
    Windows the sh Git for Windows ships - the one Git Bash runs and the one
    `_proc_group.locate_sh` resolves for every plan command this plugin runs.
    It is not cmd.exe, where a single quote quotes nothing, nor PowerShell; a
    row quoted for either would be wrong in the shell the rest of this
    plugin's commands are run in. The inner command of a `submodule foreach`
    save is read by the sh git itself starts, whatever shell typed the outer
    one."""
    return shlex.quote(text)


def _kept_tree_saves(task_id, path):
    """The commands that save what `KEPT_TREE_FORCE` says --force destroys, in
    the repository's shared refs, which outlive the tree:
    `refs/kept-trees/<key>/HEAD` pins the tree's HEAD, and each submodule
    checked out in it, nested ones included, pushes its HEAD and its branches
    to `refs/kept-trees/<key>/modules/<its path>/`. A submodule push is told
    the file transport is allowed because git refuses a local path inside
    `submodule foreach` otherwise; a push that fails stops the loop and exits
    non-zero, so a save that did not happen is never silent."""
    ref = "refs/kept-trees/%s" % (re.sub(r"[^A-Za-z0-9._-]+", "-",
                                         str(task_id)).strip("-."),)
    target = '"%s"' % (re.sub(r'([\\"$`])', r"\\\1", path),)
    push = ('git -c protocol.file.allow=always push -q %s '
            '"+HEAD:%s/modules/$displaypath/HEAD" '
            '"+refs/heads/*:%s/modules/$displaypath/heads/*"' % (target, ref, ref))
    word = _shell_word(path)
    return ["git -C %s update-ref %s/HEAD HEAD" % (word, ref),
            "git -C %s submodule foreach --recursive %s" % (word, _shell_word(push))]


def _kept_tree_remedy(task_id, path, task_ids, manifest_path, project):
    """`{"remedy", "warning", "saveFirst"}` for the kept tree recorded under
    `task_id`: the command that takes it down, and - for the forced one alone -
    what it destroys and the commands that save that first.

    Asked first, whatever the key: a move's copy of the work, or its
    tombstone, standing beside the tree (`_worktrees.refuse_unsettled`, the
    refusal `task-remove` says too), read with `clear=False`: status is
    read-only and holds no phase lock, so it removes none of the temp files
    a hard kill left in the tree's admin directory. Then no remover is offered - every one
    deletes the admin directory the copy lives in - and the remedy is where
    the work is and the restore verb for `task_id`, spelled against
    `manifest_path` and `project`.

    --force goes only to a key a redo keeps an old tree under
    (`_is_aside_key`), which no task id has: `task-remove` refuses it, so it
    gets git's own remover, forced, `KEPT_TREE_FORCE` and the saves
    (`_kept_tree_saves`). A task of the plan keeps `task-remove`. `task_ids`
    None is a plan that could not be read, which cannot say whether a key is
    its task, so such a key is offered `task-remove` for when it reads - never
    a forced remover, since a blocked task's tree is one a later wave adopts.
    Any other key gets git's remover unforced, which git refuses while the
    tree holds work or a submodule."""
    held = _worktrees.refuse_unsettled(path, manifest_path, project,
                                       task_id=str(task_id), clear=False)
    if held is not None:
        return {"remedy": "%s; %s" % (held["error"], held["remedy"]),
                "warning": None, "saveFirst": []}
    if _is_aside_key(task_id):
        return {"remedy": "git worktree remove --force %s" % (_shell_word(path),),
                "warning": KEPT_TREE_FORCE,
                "saveFirst": _kept_tree_saves(task_id, path)}
    if task_ids is not None and task_id in task_ids:
        said = "/audit:worktree task-remove %s" % (task_id,)
    elif task_ids is None:
        said = ("/audit:worktree task-remove %s once the plan can be read - it "
                "could not be, so whether %s is its task is unknown, and nothing "
                "forced is offered" % (task_id, task_id))
    else:
        said = ("git worktree remove %s - unforced: git refuses it while the tree "
                "holds work or a submodule, so carry what it holds first"
                % (_shell_word(path),))
    return {"remedy": said, "warning": None, "saveFirst": []}


def kept_trees_block(manifest_path, project, manifest=None):
    """Task trees a wave left standing: `{"trees": [{"phase", "taskId",
    "path", "remedy", "warning", "saveFirst"}]}` read off git's worktree list
    and the marker in each tree (`_worktrees.marked_trees`), or `{"error":
    why}` when git, or the project, could not be asked. `remedy` is the
    command that acts on that tree, `warning` what it destroys when it forces
    and `saveFirst` the commands that save that first (`_kept_tree_remedy`),
    read against `manifest`, or the plan at `manifest_path` when none is
    given.

    A TREE IS KEPT WHEN NO RUNNING TASK WORKS IN IT: one whose marker names a
    key a redo keeps an old tree under, or a task of the plan that is not in
    progress - blocked, or closed with its tree kept - or a task the plan does
    not hold. An in-progress task's tree is the one its wave works in, not a
    tree left standing. No driver record is asked: a drive whose state was
    lost still has every kept tree listed here. A git root in no repository
    (`_worktrees.in_a_repository`) holds no worktree: nothing kept, not an
    error."""
    try:
        project_root, config = _evidence_io.project_config_for(manifest_path,
                                                               project)
        git_root = os.path.abspath(os.path.join(
            project_root, (config or {}).get("gitRoot") or "."))
    except Exception as exc:                       # defensive; see the docstring
        return {"error": "the project could not be resolved: %s" % (exc,)}
    read = _worktrees.marked_trees(git_root)
    if read["rows"] is None and not _worktrees.in_a_repository(git_root):
        return {"trees": []}
    if read["rows"] is None:
        return {"error": "git would not list the worktrees of %s: %s"
                         % (git_root, read["error"])}
    plan = manifest if manifest is not None else _mio.load_manifest_safe(manifest_path)
    status = dict((str(t.get("id")), t.get("status"))
                  for _ph, t in _mio.iter_tasks(plan) if isinstance(t, dict)) \
        if plan else None
    task_ids = set(status) if status is not None else None
    trees = []
    for row in sorted(read["rows"], key=lambda r: (str(r["phaseId"]), r["key"])):
        key = row["key"]
        if not _is_aside_key(key) and status is not None \
                and status.get(key) == "in_progress":
            continue
        trees.append(dict(_kept_tree_remedy(key, row["path"], task_ids,
                                            manifest_path, project),
                          phase=str(row["phaseId"]), taskId=key, path=row["path"]))
    return {"trees": trees}


def _kept_tree_lines(summary, pt=None):
    """`KEPT TREES` - the trees `kept_trees_block` found, one line each, with the
    command that takes that one down. Nothing when the summary carries no such block
    (every caller but the bare render) or it found none."""
    pt = pt or _cli_fmt.PLAIN
    block = (summary or {}).get("keptTrees")
    if not isinstance(block, dict):
        return []
    if block.get("error"):
        return ["", pt.paint("  KEPT TREES  unknown - %s" % block["error"], "warn")]
    trees = block.get("trees") or []
    if not trees:
        return []
    out = ["", pt.paint("  KEPT TREES  %d task tree(s) a wave left standing, each "
                        "holding work the phase tree does not - take one down "
                        "with the command beside it once it is dealt with"
                        % len(trees), "warn")]
    for t in trees:
        out.append("    %-8s %-4s %s - %s" % (t["taskId"], t["phase"], t["path"],
                                              t.get("remedy")
                                              or "no remover was named for it"))
        if t.get("warning"):
            out.append("      %s:" % (t["warning"],))
        out += ["      save first: %s" % (cmd,) for cmd in t.get("saveFirst") or ()]
    return out


def trail_gap_block(manifest, manifest_path, project):
    """`summary["auditTrail"]`: `{"gaps": [sentence, ...], "notes": [...]}` -
    the events past `meta.trailSince` with no journal row, and what was not
    graded - or `{"error": why}` when the trail could not be read. A journal
    switched off grades nothing and says so in a note."""
    try:
        _root, config = _evidence_io.project_config_for(manifest_path, project)
        if not _journal_io.enabled(config):
            return {"gaps": [], "notes": [_trail_audit.TRAIL_OFF]}
        rows, unread = _journal_io.read_all_reporting(project, config)
        if unread:
            # A file the read could not open grades as a journal that never held
            # its rows, so the gate fails on it rather than on the gaps it caused.
            return {"error": "the trail could not be read: %s"
                    % ("; ".join(unread),)}
        found = _trail_audit.plan_trail(manifest, rows)
    except Exception as exc:                       # the gate fails on it, by name
        return {"error": "the trail could not be read: %s" % (exc,)}
    notes = [line for line in (_trail_audit.before_line(found), found["basis"])
             if line]
    return {"gaps": [gap["says"] for gap in found["gaps"]], "notes": notes}


def standing_approval_block(manifest_path, project):
    """The owner's standing high-risk approval as the drive reads it, over the
    journals of this tree and the main worktree: `{}` when none was ever
    armed or revoked (nothing to say), else the answer of
    `_config.standing_approval_across` - `armed`, `since`, `uses`,
    `revokedAt`, and `tree`, the tree whose journal holds the live arming - or
    `{"error": why}` when a tree's journal, the trail or the reader could not
    be had, because "not armed" is a claim none of those cases supports."""
    try:
        _root, config = _evidence_io.project_config_for(manifest_path, project)
        hooks = _loader.load_hooks_config(modname="audit__config")
        reader = getattr(hooks, "standing_approval_across", None)
        if reader is None:
            return {"error": "the hooks' _config has no standing-approval reader"}
        state = reader(project, config, record=False)
    except Exception as exc:                       # defensive; see the docstring
        return {"error": "the journal could not be read: %s" % (exc,)}
    if state.get("unread"):
        return {"error": "; ".join(state["unread"])}
    if not state["armed"] and not state["revokedAt"]:
        return {}
    return dict(state)


def _standing_approval_lines(summary, pt=None):
    """`STANDING APPROVAL` - armed (since when, in which tree's journal, how
    many commits used it) or revoked. Nothing when the block is absent or
    empty (never armed)."""
    pt = pt or _cli_fmt.PLAIN
    block = (summary or {}).get("standingApproval")
    if not isinstance(block, dict) or not block:
        return []
    if block.get("error"):
        return ["", pt.paint("  STANDING APPROVAL  unknown - %s" % block["error"],
                             "warn")]
    if block.get("armed"):
        where = (" in the journal of tree %s" % (block["tree"],)
                 if block.get("tree") else "")
        return ["", pt.paint("  STANDING APPROVAL  armed since %s%s; %d commit(s) "
                             "used it" % (block.get("since"), where,
                                          block.get("uses", 0)),
                             "warn")]
    return ["", "  STANDING APPROVAL  revoked %s" % (block.get("revokedAt"),)]


def main(argv):
    try:
        args = build_parser().parse_intermixed_args(list(argv))
    except SystemExit as exc:
        # argparse EXITS the process on --help and on a usage error. This command
        # RETURNS its exit code - `__main__` hands it to sys.exit, and the cases in
        # tests/test_audit_status.py call main() in-process and compare against 0/1/2
        # - so the exit is converted here rather than escaping. argparse has already
        # written the help to stdout or the error to stderr.
        return exc.code if isinstance(exc.code, int) else 2
    want_json = args.as_json
    want_gate = args.gate
    want_short = args.short
    want_discovery = args.discovery
    want_section = args.section
    if want_discovery and not want_json:
        sys.stderr.write("usage: --discovery requires --json (it enriches the "
                         "machine payload only)\n")
        return 2
    if want_section is not None and not want_json:
        sys.stderr.write("usage: --section requires --json (it projects the "
                         "machine payload, and a render has no sections)\n")
        return 2
    if args.timeline is not None and (want_json or want_gate or want_short):
        sys.stderr.write("usage: --timeline is a human render; --json --section "
                         "timing carries the same figures, and --gate and "
                         "--short print no timeline\n")
        return 2
    if args.ci_job and not want_gate:
        sys.stderr.write("usage: --ci-job requires --gate (it says which gate "
                         "this is, and nothing else is graded)\n")
        return 2
    if args.ci_job and args.task:
        sys.stderr.write("usage: --ci-job is refused beside --task: a task's "
                         "gate is never the CI job's own status step, so the "
                         "bugs the CI cadence filed are counted there\n")
        return 2

    gitmodules = args.submodules
    git_root_prefix = args.git_root or ""
    only_phase = args.phase
    pt = _cli_fmt.painter(args.color)

    conditions = list(DEFAULT_GATE)
    if args.fail_on is not None:
        conditions = [c.strip() for c in args.fail_on.split(",") if c.strip()]
        unknown = [c for c in conditions if c not in CONDITIONS]
        if unknown:
            sys.stderr.write("unknown condition(s): %s (known: %s)\n"
                             % (", ".join(unknown), ", ".join(CONDITIONS)))
            return 2

    resolved = _mio.resolve_manifest(
        os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd(), args.manifest)
    manifest_path = resolved["path"]
    if manifest_path is None:
        sys.stderr.write(_mio.describe_unresolved(resolved) + "\n")
        return 2
    try:
        manifest = _mio.load_manifest(manifest_path)
    except Exception as exc:
        sys.stderr.write("ERROR: cannot read/parse %s: %s\n" % (manifest_path, exc))
        return 2
    if not isinstance(manifest, dict):
        sys.stderr.write("ERROR: %s is not a JSON object (got %s)\n"
                         % (manifest_path, type(manifest).__name__))
        return 2

    if gitmodules is not None:
        # No `__MISSING__` sentinel branch any more: the hand-rolled `_extract_opt`
        # returned one when a flag was last on the line, and argparse answers that
        # case itself ("expected one argument", exit 2, measured). A branch nothing
        # can reach reads like a guard that is working.
        try:
            with open(gitmodules, "r", encoding="utf-8") as fh:
                sub_paths = parse_gitmodules(fh.read())
        except (FileNotFoundError, NotADirectoryError):
            sub_paths = []  # no .gitmodules => no submodules => clean
        except Exception as exc:
            sys.stderr.write("ERROR: cannot read %s: %s\n" % (gitmodules, exc))
            return 2
        conflicts = submodule_conflicts(manifest, sub_paths, git_root_prefix)
        if conflicts:
            for tid, f, sub in conflicts:
                print("SUBMODULE CONFLICT: task %s file '%s' is inside submodule '%s'"
                      % (tid, f, sub))
            print("\n%d task file(s) live inside a submodule — the orchestrator "
                  "cannot commit them from the parent repo. Point meta.gitRoot at "
                  "the submodule, or remove those files from the task(s)."
                  % len(conflicts))
            return 1
        print("OK: no task files inside submodules (%d submodule(s) checked)"
              % len(sub_paths))
        return 0

    vm = _load_validator()
    try:
        findings, warnings = vm.validate(manifest)
    except Exception as exc:  # defensive
        findings, warnings = ["internal validator error: %s" % exc], []

    # THE HUMAN RENDER IS THE ONLY NARROWED PATH, for both of the reads below.
    # `--json` is a machine contract and must describe the same plan whatever else
    # was passed; `--gate` reads `usage.budgets` for its two budget conditions and
    # the boundary for `no-test-evidence`. So both of those ask for everything, and
    # the terminal render -- the one caller measured paying for work it never
    # prints -- asks for what it prints.
    #
    # THE BOUNDARY'S OLD COMMENT HERE WAS WRONG, and it is worth saying why rather
    # than only deleting it. It called this read "a directory listing and a JSON
    # read", which is what made reading it on every invocation look free.
    # `_evidence_io.read_rows` walks the directory and `json.loads` every row of
    # every recorded run; `earliest_recorded` then parses every row's `ts` and
    # keeps the earliest moment, falling back to the least `ts` as text only when
    # no row's `ts` parses. That is a full parse per run recorded, and this
    # repository has no evidence directory, which is the only reason nobody here
    # ever felt it.
    # What licenses the deferral is not the cost, though -- it is that the human
    # render is BYTE-IDENTICAL with a boundary and without one (`eb1`). The
    # consumers are `--json`'s `evidenceBoundary` key, the panel that reads it, and
    # the gate's excuse note; each of those still gets it.
    want_boundary = want_json or want_gate or want_discovery
    # EVERY SURFACE READS AN IN-FLIGHT PHASE FROM ITS LIVE COPY, through the
    # one reader (`in_flight`), asked once here. Its bodies are laid over the
    # plan, and that plan - not this checkout's files alone - is what the
    # rollup counts and the renders print: READY NOW, the phase table, the
    # counts, --short and --json alike, and the UNFINISHED block counts from
    # the same reads.
    #
    # THREE READERS STAY ON THIS CHECKOUT'S OWN COPY, because they certify it
    # or advise about it. The bug counts: a fix that exists only in another
    # worktree has not landed here, so `own=` counts the bugs from this
    # checkout and names, beside each, the copy that shows its fix. RESUMABLE
    # (`render_status`'s `own`): it offers to resume THIS checkout's run. And
    # --gate: every condition is evaluated over a rollup of this checkout's
    # own copy (`gate_view` below), never over the overlay - a gate that
    # passed on work sitting uncommitted in somebody else's worktree would be
    # certifying a tree it never read. The validator reads this checkout's
    # files too, because those are what it is asked to validate, and so do
    # the gate-only blocks below, which ask git about this checkout's history.
    # THE CHECKOUT IS THE ONE THE PLAN IS IN (`_output.project_of_manifest`),
    # never `CLAUDE_PROJECT_DIR` or the cwd: run from another checkout, those
    # asked the wrong history and every full-run answer came back unknown.
    project = _output.project_of_manifest(manifest_path)
    flight = flight_for(manifest, manifest_path, project)
    # The overlay the panel and the report take too (`live_view`). `own` is
    # set only when a read laid a body over the plan: only then is `plan` a
    # different plan from this checkout's own, and with none the payload
    # stays the one a plan with nothing in flight always had.
    live = _status_facts.live_view(manifest, flight)
    plan = live["plan"]
    laid = live["own"] is not None
    boundary = boundary_for(manifest_path) if want_boundary else None
    # Every mode reads the trail, by `_status_facts.TRAIL_ERROR_KEY`'s rule, at
    # the git root the plan names.
    git_root = _invariants.git_root_for(manifest, project)
    trail, trail_error = _commit_trail.plan_verdicts(plan, git_root)
    # A RUN RECORD THE PLAN HOLDS THAT IS NOT THE RECORD'S SHAPE gives no run
    # to any reader. The read comes before the rollup, which counts each
    # subject it names by the read's word rather than its pointer's - the one
    # answer every tests word below is printed from, the gate's included.
    unread = _evidence_io.plan_unreadable_records(
        manifest_path, project)["unreadableRecords"]
    summary = rollup(plan, findings, warnings,
                     usage=usage_summary(plan, manifest_path,
                                         full=(want_json or want_gate)),
                     boundary=boundary, copies=live["copies"], own=live["own"],
                     trail=trail, unreadable=unread)
    rolled_keys = set(summary)
    if live["note"]:
        summary["liveCopyError"] = live["note"]
    if trail is None:
        summary[TRAIL_ERROR_KEY] = trail_error

    if want_discovery:
        # The plan's own project root, not the manifest's directory - which
        # may be docs/audit/ while the skills live at the root.
        summary["discovery"] = discovery_block(project)

    if want_gate and "invariant-breach" in conditions:
        # Computed HERE and injected, not inside the rollup. `_status_facts` sits
        # below `_invariants`, so the gate cannot reach the
        # checks; and this costs several git calls per started phase, which no
        # `/audit:status` that was not asked for it should pay.
        summary["invariants"] = invariants_block(manifest, manifest_path,
                                                 project)

    if want_gate and "stranded-skills" in conditions:
        # Injected for `invariant-breach`'s reason — `_status_facts` sits
        # below the scan — and computed only when asked, because it walks
        # the repository's `.claude/` tree.
        summary["portability"] = portability_block(manifest, project)

    if want_gate and "trail-gap" in conditions:
        summary["auditTrail"] = trail_gap_block(manifest, manifest_path,
                                                project)

    # THE ONE INJECTED BLOCK THE HUMAN RENDER ASKS FOR TOO, and that asymmetry is
    # the point rather than an oversight. A run stopping mid-phase is not a gate
    # that passed wrongly - no gate had been asked anything. A run stopped between
    # waves and the state sat on disk, knowable, until a human asked a day later, so the
    # surface a human actually opens has to carry it. The three other injected
    # blocks are gate-only because each costs git calls per phase or a walk of
    # the repository; this one costs nothing further - the lock directory was
    # found and listed by `in_flight` above, once, which is what `/audit:doctor`
    # already pays to answer the same question. Each held phase's own ready work
    # is counted from the reads `in_flight` already took, so no copy is read
    # twice.
    #
    # `--json` IS DELIBERATELY NOT ON THIS LIST. The bare payload is pinned byte
    # for byte against the pure rollup (case dv1) of a plan with nothing in
    # flight, and a lock row is a fact about this checkout at this instant
    # rather than about the plan the payload describes. What --json does carry
    # is the plan as its live copies hold it, each row read from elsewhere
    # naming its copy. Under `--gate --json` the block travels, because then it
    # was asked for.
    if ((want_gate and "unfinished-run" in conditions)
            or not (want_json or want_gate)):
        summary["locks"] = locks_block(manifest, project, manifest_path,
                                       flight=flight)
    # Kept trees travel on the lock's asymmetry for the same reason: a fact about
    # this checkout now, read by the surface a person opens, not by a payload.
    if not (want_json or want_gate):
        summary["keptTrees"] = kept_trees_block(manifest_path, project, manifest)

    # THE THIRD PLACE'S OWN ANSWER, injected on the SAME asymmetry as `locks`
    # above and for a sibling reason: the human render's `tests` column names it
    # on every merged phase (see `_phase_table_lines`), so the surface a person
    # actually reads has to carry it whether or not a gate was asked - while
    # `--gate --json` only pays for it when a condition in
    # `_status_facts.FULL_RUN_CONDITIONS` was named. A plan naming no
    # `meta.fullGate` costs nothing here either way: `full_run_block` returns
    # `{}` before touching the ledger.
    if ((want_gate and any(c in conditions
                           for c in _status_facts.FULL_RUN_CONDITIONS))
            or not (want_json or want_gate)):
        summary["fullRun"] = full_run_block(manifest, manifest_path, project)
    # ...and every mode says which records those are: `--json` as the reader's
    # own entries, the human render as its one sentence. Present only then, so
    # a plan whose records all read keeps its payload byte for byte.
    if unread:
        summary["unreadableRecords"] = unread

    # Every mode carries it, but only when an approval was ever armed or revoked,
    # so a plan whose trail never held one keeps its payload byte for byte.
    standing = standing_approval_block(manifest_path, project)
    if standing:
        summary["standingApproval"] = standing

    gate_view = summary
    if want_gate and laid:
        # This checkout's own rollup, with every block injected above carried
        # over as it is: those were asked of this checkout already.
        # Its trail is this checkout's own plan's commits, read by the same
        # rule; a refusal is the overlay's, carried over below.
        gate_view = rollup(manifest, findings, warnings,
                           usage=usage_summary(manifest, manifest_path,
                                               full=True),
                           boundary=boundary,
                           trail=_commit_trail.plan_verdicts(manifest,
                                                             git_root)[0],
                           unreadable=unread)
        gate_view.update((k, v) for k, v in summary.items()
                         if k not in rolled_keys)
    gate_task = args.task or None
    # FROM THIS CHECKOUT'S OWN PLAN, the copy every condition below is graded
    # over, so a sibling counted as open is open here.
    exempt = (_status_facts.gate_exemptions(manifest, gate_task)
              if want_gate and "open-high-bugs" in conditions else {})
    if want_gate:
        failed = evaluate_gate(gate_view, conditions, exempt, args.ci_job)
        summary["gate"] = {
            "conditions": conditions,
            "failed": failed,
            "passed": [c for c in conditions if c not in failed],
        }
        if gate_task is not None:
            summary["gate"]["task"] = gate_task
            summary["gate"]["exempted"] = exempt
        aside = (_status_facts.gate_set_aside(gate_view)
                 if args.ci_job and set(conditions)
                 & set(("open-high-bugs", "open-bugs")) else {})
        if aside:
            summary["gate"]["setAside"] = aside

    if want_json and want_section is not None:
        # A KEY THIS PAYLOAD DOES NOT HAVE IS AN ERROR, not a `null`. `usage` is
        # absent exactly when metering is off and `gate` exactly when --gate was
        # not passed, so printing `null` would answer "the plan recorded nothing"
        # to a question that was really "is anything recording at all" - and the
        # caller cannot tell those apart from the same four characters. Naming the
        # sections this payload HAS says which of the two it is, and is the shape
        # --fail-on already uses for an unknown condition.
        if want_section not in summary:
            sys.stderr.write("ERROR: no section %r in this payload (have: %s)\n"
                             % (want_section, ", ".join(sorted(summary))))
            return 2
        print(json.dumps(summary[want_section], indent=2))
    elif want_json:
        print(json.dumps(summary, indent=2))
    elif not want_gate:
        # A bare invocation now renders for a human. It used to print raw JSON and
        # leave commands/status.md telling the model how to lay it out, which cost
        # tokens on every call and produced a different layout each time — the exact
        # thing commands/usage.md refuses to do. `--json` is unchanged for machines.
        if only_phase:
            known = [p.get("id") for p in summary["phases"]]
            if only_phase not in known:
                sys.stderr.write("ERROR: no phase %r in %s (have: %s)\n"
                                 % (only_phase, manifest_path, ", ".join(
                                     str(k) for k in known)))
                return 2
        if args.timeline is not None:
            text, problem = render_timeline(plan, summary, args.timeline)
            if problem:
                sys.stderr.write("ERROR: %s\n" % (problem,))
                return 2
            print(text)
        elif want_short:
            # A SEPARATE BRANCH, not a parameter threaded into `render_status`.
            # The default path below is untouched by this flag's existence -
            # `sh0` pins its output byte for byte - and `only_phase`/`view` are
            # a full-render policy that the condensed form has no table to
            # apply either to.
            print(render_short(plan, summary, pt=pt, manifest_path=manifest_path))
        else:
            # THE DEFAULT PICK, and it is copied rather than invented: the
            # identical expression decides `_report_page`'s starting view and
            # `overview.js`'s. Open on what is still to do, unless there is
            # none of it left - a finished plan greeting its reader with an
            # empty table would be the fold's own failure wearing a flag. It
            # lives HERE and not in the renderer because which view a reader
            # opens on is a policy of the command, and every other caller of
            # `render_status` must keep rendering every phase.
            view = args.view
            if view is None:
                segs_present = set(_vocab.segment_of(p.get("status"))
                                   for p in summary["phases"])
                view = ("active" if (segs_present & set(("active", "pending")))
                        else "all")
            print(render_status(plan, summary, only_phase=only_phase, pt=pt,
                                view=view, own=manifest,
                                manifest_path=manifest_path, trail=trail))

    if want_gate:
        # WHERE THE VERDICT GOES. The machine-readable verdict is already whole in
        # `summary["gate"]` (conditions/failed/passed) and in the exit code; these
        # lines are its HUMAN rendering. Printing them after the JSON put a trailing
        # sentence on the payload, so `--gate --json | jq` failed on "Extra data".
        # Under --json they go to stderr - a CI log still shows them, `jq` no longer
        # chokes, and nothing had to be duplicated into the payload to say it twice.
        # Without --json this is `print` unchanged: stdout is what CI has always
        # grepped, and moving it there too would break that for no gain.
        say = (lambda line: sys.stderr.write(line + "\n")) if want_json else print
        # SAID ON BOTH PATHS, before the verdict. An excuse that only printed
        # under a red build would be invisible in exactly the case it decided,
        # since the whole point of the boundary is to turn a fail into a pass -
        # and it is emitted only when `no-test-evidence` was actually asked for,
        # so a gate that never read the boundary stays byte-for-byte as it was.
        # Every sentence below reads `gate_view`, the rollup the verdict was
        # taken from, so a detail cannot count a different copy than its
        # condition did.
        gv = gate_view
        if "no-test-evidence" in conditions:
            note = _evidence_excuse_note(gv)
            if note:
                say(note)
        if "invariant-breach" in conditions:
            note = _invariant_baseline_note(gv)
            if note:
                say(note)
        # SAID ON BOTH PATHS for the boundary note's reason: an exemption is a
        # fail turned into a pass, so it has to be visible when it decided.
        if gate_task is not None and "open-high-bugs" in conditions:
            for line in _exemption_lines(
                    gate_task, exempt,
                    gate_task in _mio.tasks_by_id(manifest)):
                say(line)
        for line in _set_aside_lines(summary["gate"].get("setAside")):
            say(line)
        # SAID ON BOTH PATHS: a pass over a trail nothing graded is not a pass
        # over a complete one.
        if "trail-gap" in conditions:
            for line in (gv.get("auditTrail") or {}).get("notes") or []:
                say("trail-gap: %s" % (line,))
        if {"failing-tests", "no-test-evidence"} & set(conditions):
            left_out = _left_out_cancelled_line(gv)
            if left_out:
                say(left_out)
        failed = summary["gate"]["failed"]
        if failed:
            for c in failed:
                detail = {
                    "invalid": "%d validator finding(s)" % gv["findings"],
                    "open-high-bugs": _open_high_detail(gv, exempt,
                                                        args.ci_job),
                    "open-bugs": "%d open bug(s)"
                                 % _status_facts.open_counted(gv["bugs"],
                                                              args.ci_job),
                    "blocked-tasks": "%d blocked task(s)"
                                     % gv["tasks"]["byStatus"].get("blocked", 0),
                    "in-progress": "work in progress",
                    "over-budget": _budget_detail(gv, 100.0),
                    "budget-80": _budget_detail(gv, BUDGET_WARN_PCT),
                    "invariant-breach": _invariant_detail(gv),
                    "failing-tests": _failing_tests_detail(gv),
                    "no-test-evidence": _no_evidence_detail(gv),
                    "stranded-skills": _stranded_detail(gv),
                    "unfinished-run": _unfinished_detail(gv),
                    "provisional": _provisional_detail(gv),
                    "stale-full-run": _stale_full_run_detail(gv),
                    "unknown-full-run": _unknown_full_run_detail(gv),
                    "trail-gap": "; ".join(
                        _status_facts.trail_gap_breaches(gv) or []),
                }.get(c, "")
                say("GATE FAILED: %s (%s)" % (c, detail))
            return 1
        say("GATE PASSED: %s" % ", ".join(conditions))
    return 0


if __name__ == "__main__":
    from _output import safe_stdio  # same dir; sys.path[0] when run as a command
    safe_stdio()
    sys.exit(_output.terse_cli(main, sys.argv[1:], success_line))
