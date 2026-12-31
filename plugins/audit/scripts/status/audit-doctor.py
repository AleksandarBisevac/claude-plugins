#!/usr/bin/env python3
"""
Answer "is this working?" before you find out the hard way — stdlib only.

Every failure this reports was previously discoverable only by hitting it: a guard
silently off because no interpreter resolved, a gate command refusing because
`gitRoot` points at a non-repo, a phase that will die at commit time because a task
file lives inside a submodule, `buildCommands` naming a runner that is not installed,
metering writing nothing. The README covered these as Troubleshooting prose, which
is help you can only find once you already know the symptom.

    audit-doctor.py [--project DIR] [--json] [--deep]

It reuses the checks that already exist rather than reimplementing them —
`_config_rules.validate_config`, `_manifest_rules.validate`,
`_status_facts.submodule_conflicts`, `usage_ledger.find_ledger_dir` — so a rule can
never mean one thing here and another at the gate. The sharded-layout assertion
moved here out of ci.yml for the same reason: CI and this command now call one
implementation.

READ-ONLY BY CONSTRUCTION. It never writes, never takes a lock, and never runs a
`buildCommands` entry — it resolves the executable each one names and reports
whether it exists. A doctor that runs your test suite is not a diagnostic, it is a
build; and one that mutates state cannot be run on a repo mid-phase.

Output classes match the rest of the plugin:
  OK       — checked and healthy
  WARNING  — works, but something will bite later; or a fact this read-only
             command may not establish, named as such rather than as its
             absence (`sandbox`, `secret rules`). Exit stays 0 either way
  FINDING  — broken now (exit 1)
Exit: 0 healthy (warnings allowed) · 1 findings · 2 usage error.

WHAT THIS FILE IS NOW: THE ORDER, AND THE PUBLIC SURFACE. It was 1,456 lines, and
the size was the symptom rather than the fault — the checks shared one file
because `diagnose()` calls every one of them. They are six modules now, cut where the
file's own section markers already cut it, and the 646-line `hooks, ledger &
trail` block cut again at the three seams inside it:

  `_doctor_report`       the collector, the loader, the two constants
  `_doctor_ado`          the connector's operational half
  `_doctor_hygiene`      what is HELD (locks) and what is LEAKING (git)
  `_doctor_setup`        interpreter, git, config, manifest, shards, submodules
  `_doctor_trail`        hook state, the usage ledger, the journal chain
  `_doctor_completions`  the `task.complete` receipts against the plan
  `_doctor_policy`       areas, the capability policy, the build runners, and
                         whether the plan's skills would survive a clone

THIS TABLE USED TO CARRY A LAYER COLUMN AND IT WENT STALE. `_panel_discovery`
moved down, `_doctor_policy` followed it, `_deps.py`'s own comment was rewritten to
say so, and both this column and `_doctor_policy`'s docstring were left asserting the
layer the module had left - because nothing compares either of them to the table. The
subject of each piece is what this list is for; `_deps.LAYERS` is where the layer is,
and `--render` prints the whole graph.

What is left here is the one thing that could not go into a piece: `diagnose()`
decides the ORDER, and the order is not arbitrary — `check_config` produces the
`cfg`/`cfg_mod` pair, `check_git` the git root and `check_manifest` the manifest
that ten of the checks after them take as arguments, so those three run first and
in that sequence. `render()` and `main()` stayed with it because a report's ORDER
and its RENDERING are the same subject: the rows come out in the order this file
put them in.

AND THE NAMES. Every name those six modules hold is re-exported here, as a thin
module-level alias rather than a copy, because this module is what the suite and
the command both spell. `_manifest_rules` keeps a dozen aliases for the same
reason; the alternative was making every caller learn which of six files a check
now sits in, for a check that has not changed.

This module carries no `--selftest` of its own; its cases live in
`tests/test_audit_doctor.py`, byte-identical labels and all — see
`tests/_harness.py`. They moved WHOLE: 53 of them re-`diagnose()` one
temp repository that the suite mutates step by step, so the sequence is the test.
`_json_ok()` went with them (its only caller was one case). `_load()` stayed in the
product — it is how the checks reach `_config` and `guard-capabilities` in
`hooks/`, and `_manifest_io`, `_areas`, `_policy`, `_panel_discovery` and
`usage_ledger` in `scripts/` — and it now lives in `_doctor_report` where all six
check modules can share the one definition.
"""
import argparse
import json
import os
import signal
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

import _claude_home  # noqa: E402  (a usage error names this copy and a newer installed one)
import _cli_fmt  # noqa: E402  (the one place CLI color lives - mode resolution + paint)
import _doctor_report as _base  # noqa: E402  (Report, the loader, the constants)
import _doctor_setup as _setup  # noqa: E402  (interpreter, git, config, manifest)
import _doctor_policy as _policy_checks  # noqa: E402  (areas, policy, build runners)
import _doctor_ado as _ado  # noqa: E402  (the ADO connector's operational half)
import _doctor_trail as _trail  # noqa: E402  (hook state, ledger, journal chain)
import _doctor_completions as _completions  # noqa: E402  (the task.complete receipts)
import _doctor_hygiene as _hygiene  # noqa: E402  (locks, and local artifacts in git)
import _panel_runstate  # noqa: E402  (has the panel ever been opened)

# --- the re-exported surface ----------------------------------------------------
# ALIASES, NOT COPIES. Each name below is the SAME object the module beside it
# defines, so there is one definition of every check and one of every constant.
# They exist because this module is what `tests/test_audit_doctor.py` loads and
# what `diagnose()` calls, and a split that made either of them learn which of six
# files a check moved to would be charging the caller for a change it did not ask
# for. `tests/test__doctor_report.py` pins the identity of the whole set with `is`,
# so a re-export that forks into a second definition fails by name.
Report = _base.Report
_load = _base._load
_HOOKS = _base._HOOKS
LAUNCHER_INTERPRETERS = _base.LAUNCHER_INTERPRETERS
RECENT_DAYS = _base.RECENT_DAYS

check_interpreter = _setup.check_interpreter
check_sandbox = _setup.check_sandbox
check_git_instructions = _setup.check_git_instructions
plugin_integrity = _setup.plugin_integrity
check_plugin_files = _setup.check_plugin_files
settings_sources = _setup.settings_sources
read_settings = _setup.read_settings
sandbox_state = _setup.sandbox_state
env_deny_rules = _setup.env_deny_rules
check_git = _setup.check_git
check_worktree_env = _setup.check_worktree_env
check_config = _setup.check_config
check_plan_gate = _setup.check_plan_gate
check_manifest = _setup.check_manifest
_check_shards = _setup._check_shards
check_submodules = _setup.check_submodules

check_areas = _policy_checks.check_areas
check_policy = _policy_checks.check_policy
check_build_commands = _policy_checks.check_build_commands
check_plan_skills = _policy_checks.check_plan_skills
portability_mode = _policy_checks.portability_mode
check_branch_naming = _policy_checks.check_branch_naming
_leading_executable = _policy_checks._leading_executable

check_ado = _ado.check_ado

check_hooks_fired = _trail.check_hooks_fired
bash_state_shape = _trail.bash_state_shape
state_shape_drift = _trail.state_shape_drift
running_plugin_verdict = _trail.running_plugin_verdict
check_running_plugin = _trail.check_running_plugin
check_ledger = _trail.check_ledger
check_unpriced_models = _trail.check_unpriced_models
check_ttl_trade = _trail.check_ttl_trade
check_dispatch_cache = _trail.check_dispatch_cache
_journal_never_committed = _trail._journal_never_committed
_anchor_row = _trail._anchor_row
check_journal = _trail.check_journal
check_trail_complete = _trail.check_trail_complete
check_standing_approval = _trail.check_standing_approval
check_task_restarts = _trail.check_task_restarts
check_gate_patterns = _trail.check_gate_patterns
check_gate_economy = _trail.check_gate_economy
check_shadow_recall = _trail.check_shadow_recall
check_full_run = _trail.check_full_run
check_couplings = _trail.check_couplings

_hours_between = _completions._hours_between
check_completions = _completions.check_completions
check_evidence_pointers = _completions.check_evidence_pointers

check_gate_feed = _hygiene.check_gate_feed
check_locks = _hygiene.check_locks
check_worktrees = _hygiene.check_worktrees
check_local_artifacts = _hygiene.check_local_artifacts

check_panel_opened = _panel_runstate.check_panel_opened


# --- diagnose / render / cli ----------------------------------------------------
def diagnose(project, deep=False, transcript_path=None, rep=None):
    """Run every check. Returns a Report. `deep` adds the journal-in-commit
    cross-check to check_completions (read-only, just slower). `transcript_path`
    names a session's own transcript .jsonl for the TTL-trade row - absent by
    default, because it prints no figure without one (see
    `check_ttl_trade`). `rep` is the Report the rows are added to, for a caller
    that reads it while the run is still going (`interrupted_words`)."""
    rep = Report() if rep is None else rep
    check_interpreter(rep)
    # Next, because it is the same question one layer down: `check_interpreter`
    # asks whether the guards can run at all, and this asks whether the layer they
    # lean on is there. Neither takes the cfg/git/manifest trio, so both precede it.
    check_sandbox(rep, project)
    # Beside it: the same settings files answer a second question this
    # command cannot set either way - where includeGitInstructions is coming
    # from. Read-only and documentation-only, like `check_ttl_trade` below.
    check_git_instructions(rep, project)
    # ...and the layer BELOW that one: the plugin's own files. This product ships
    # hooks that run on every tool call, so whether those files are the published
    # ones is the first question a careful operator asks, and it is asked before
    # the config because a modified copy is what would be reading the config.
    check_plugin_files(rep, project)
    cfg, cfg_mod = check_config(rep, project)
    git_root = check_git(rep, project, cfg)
    check_worktree_env(rep, cfg, git_root)
    manifest_rel, manifest = check_manifest(rep, project, cfg)
    check_plan_gate(rep, project, cfg, cfg_mod, manifest_rel)
    check_submodules(rep, project, cfg, manifest, git_root)
    check_areas(rep, project, cfg, manifest, manifest_rel)
    # ONE discovery scan for the two checks that need one. `check_policy`'s own
    # docstring sets that rule ("One discovery scan per run, batched across
    # kinds"), and `check_plan_skills` added a second reader of the same inventory
    # - so the scan
    # is memoised here rather than each check calling it. Both take `_discover` as
    # a seam their selftests already use, so the sharing costs neither of them
    # their testability.
    _scanned = {}

    def _scan_once(proj, home=None):
        key = (proj, home)
        if key not in _scanned:
            mod = _policy_checks._load("_panel_discovery", "_panel_discovery.py")
            _scanned[key] = mod.discover(proj, home=home)
        return _scanned[key]

    check_policy(rep, project, cfg, cfg_mod, manifest, _discover=_scan_once)
    # THE SKILLS THE PLAN NAMES, against what this machine can find. Beside
    # `check_build_commands` on purpose - a runner that is not installed and a
    # reviewer that is not installed are the same claim, and they now read as a
    # pair instead of one warning and one silence.
    check_plan_skills(rep, project, cfg, cfg_mod, manifest, _discover=_scan_once)
    check_build_commands(rep, project, manifest)
    check_branch_naming(rep, project, manifest, git_root)
    check_ado(rep, project, manifest)
    check_hooks_fired(rep, project, cfg, cfg_mod)
    # Directly after it, because they are one question asked twice: "hooks" says
    # whether anything has run here, and this says WHICH COPY ran it. Reading the
    # second without the first is how a guard several releases behind stayed
    # invisible while the command asked to name it answered about the
    # installation.
    check_running_plugin(rep, project, cfg, cfg_mod)
    check_ledger(rep, project, cfg, manifest_rel)
    # Directly after: the same ledger's pricing table, read the way every other
    # priced usage surface reads it - resolved unconditionally now, since
    # `check_unpriced_models` needs it whether or not a transcript was named;
    # `check_ttl_trade` still says so plainly when none was given.
    ul = _trail._load("usage_ledger", "usage_ledger.py")
    try:
        pricing = ul.project_pricing(
            manifest, manifest_path=os.path.join(project, manifest_rel),
            project_dir=project)["table"]
    except Exception:
        pricing = None
    # The CLI's own per-session read, only when a transcript was named - the
    # one place this run can see it at all.
    cost_state = None
    if transcript_path:
        try:
            cost_state = ul.read_cost_state(transcript_path)
        except Exception:
            cost_state = None
    check_ttl_trade(rep, transcript_path, pricing)
    # Directly after: the same transcript's subagent dispatches, read for a
    # different question - whether a LATER dispatch's own start was served
    # from a predecessor's cache. Documentation only, like the row above.
    check_dispatch_cache(rep, transcript_path)
    check_unpriced_models(rep, project, cfg, manifest_rel, pricing, cost_state)
    check_journal(rep, project, cfg, cfg_mod, git_root)
    # ONE reading of this tree's journal for every check below that wants its
    # rows, taken when the first of them asks and not before: each of the tens of
    # thousands of rows a long-lived trail holds is parsed once per run.
    journal = _trail.own_journal(project, cfg)
    # Directly after: the rows that are there, then the rows that should be.
    check_trail_complete(rep, project, manifest, cfg, cfg_mod, journal=journal)
    # Directly after: the same trail, read for the one approval that lets a
    # high-risk commit through without asking.
    check_standing_approval(rep, project, cfg, cfg_mod, journal=journal)
    # Directly after: `check_journal` asks whether the trail still HOLDS, and
    # these two ask what it has been SAYING all along. Both fold the whole
    # trail into a claim about a repeated fact rather than a single moment,
    # which is why they come after the checks a snapshot could answer and
    # never before them.
    check_task_restarts(rep, project, cfg, journal=journal)
    check_gate_patterns(rep, project, manifest_rel, cfg)
    # Directly after: the same evidence-ledger tally, graded on cost rather
    # than on whether it ever failed - see check_gate_economy's own docstring
    # for why it is restricted to the entries the row above already calls a
    # candidate to drop.
    check_gate_economy(rep, project, manifest_rel, manifest, cfg)
    # Directly after: the same evidence-ledger read, over the one field
    # `check_gate_economy` leaves untouched - whether a phase's derived
    # sign-off gate, still running in shadow, would have caught what
    # actually failed. Both grade the SAME rows past the same read; neither
    # answers the other's question.
    check_shadow_recall(rep, project, manifest_rel, manifest, cfg)
    # Directly after: the third place's own verdict on the same ledger -
    # whether a merged phase's own full run is WHOLE, PROVISIONAL or
    # UNKNOWN, the fact the release guard actually blocks a tag on.
    check_full_run(rep, project, manifest_rel, manifest, git_root, cfg)
    # Directly after: the couplings the third place taught, graded against
    # the green measured full runs of the ledger the row above reads - a
    # coupling whose file git no longer tracks, or one those runs have long
    # stopped catching anything with, named with the command that drops it
    # and never dropped.
    check_couplings(rep, project, manifest_rel, manifest, git_root, cfg)
    check_completions(rep, project, cfg, manifest, manifest_rel, git_root,
                      deep=deep, journal=journal)
    check_evidence_pointers(rep, project, manifest)
    check_gate_feed(rep, project, cfg, cfg_mod)
    check_locks(rep, git_root, project, manifest_rel)
    check_worktrees(rep, git_root, manifest)
    check_local_artifacts(rep, project, cfg, cfg_mod, manifest, git_root)
    check_panel_opened(rep, project, cfg)
    return rep


def interrupted_words(rep, signum):
    """The sentence a run stopped by `signum` prints: the signal's name and the
    last check that had finished, so a log ending mid-run says where it ended
    and not nothing."""
    try:
        name = signal.Signals(signum).name
    except ValueError:
        name = "signal %d" % (signum,)
    done = rep.rows[-1]["check"] if rep.rows else None
    return ("audit-doctor: stopped by %s %s - no verdict was reached"
            % (name, "after the %r check" % (done,) if done
               else "before any check finished"))


def render(rep, project, pt=None):
    """Plain ASCII, printed verbatim by the command - no re-formatting needed.

    `pt` is a _cli_fmt.Painter; None (every pre-color caller) means plain.
    Only the [OK]/[WARNING]/[FINDING] level tokens are painted - restrained
    on purpose - and a disabled painter returns its input unchanged, so
    plain mode stays byte-identical to the pre-color render."""
    pt = pt or _cli_fmt.PLAIN
    role = {"OK": "ok", "WARNING": "warn", "FINDING": "finding"}
    lines = ["AUDIT DOCTOR  %s" % project, ""]
    width = max([len(r["check"]) for r in rep.rows] or [7])
    for r in rep.rows:
        lines.append("  %s %-*s  %s" % (
            pt.paint("[%-7s]" % r["level"], role.get(r["level"], "")),
            width, r["check"], r["detail"]))
        if r["fix"]:
            lines.append("  %s  %s-> %s" % (" " * 9, " " * width, r["fix"]))
    c = rep.counts()
    lines.append("")
    lines.append("  %d ok - %d warning(s) - %d finding(s)"
                 % (c["OK"], c["WARNING"], c["FINDING"]))
    if c["FINDING"]:
        lines.append("  Findings are broken now. Fix those first.")
    elif c["WARNING"]:
        lines.append("  No findings - a warning will bite later, or names "
                     "something this command could not establish.")
    else:
        lines.append("  Healthy.")
    return "\n".join(lines)


def build_parser():
    """The option surface, MODULE LEVEL so something other than a process can read it.

    It was built inside `main()`, which meant the only way to learn what
    `--color` accepts was to start the command and read the error it printed.
    `_refs.command_choice_drift()` compares the value lists a command doc
    advertises against the ones its parser really takes, and it asks argparse
    rather than the AST for them — because `choices=list(_cli_fmt.MODES)` is a
    call, not a literal, and a checker that read the source would have to
    re-implement enough of Python to evaluate it. Lifting this out is what makes
    the answer askable; `audit-status.py` and `audit-usage.py` were already this
    shape, so this is the tree becoming uniform rather than a new convention.
    """
    ap = argparse.ArgumentParser(
        prog="audit-doctor.py",
        description="Diagnose an audit plugin setup. Read-only.")
    ap.add_argument("--project", default=os.getcwd())
    ap.add_argument("--json", action="store_true", dest="as_json")
    ap.add_argument("--deep", action="store_true",
                    help="also verify each task commit carries the journal "
                         "file that records it (read-only, slower)")
    ap.add_argument("--transcript", default=None,
                    help="a session's own transcript .jsonl, to print the "
                         "main-loop cache TTL trade (documentation only - "
                         "no figure is printed without it)")
    ap.add_argument("--color", choices=list(_cli_fmt.MODES), default="auto",
                    help="ANSI color for the terminal render (auto colors "
                         "only a TTY and respects NO_COLOR; --json never "
                         "colors)")
    return _claude_home.attach_usage_hint(ap)


def main(argv):
    args = build_parser().parse_args(argv)

    project = os.path.abspath(args.project)
    if not os.path.isdir(project):
        sys.stderr.write("ERROR: %s is not a directory\n" % project)
        return 2

    rep = _base.Report()

    def stop(signum, _frame):
        sys.stderr.write(interrupted_words(rep, signum) + "\n")
        sys.stderr.flush()
        raise SystemExit(128 + signum)
    for name in ("SIGTERM", "SIGHUP"):
        if hasattr(signal, name):
            signal.signal(getattr(signal, name), stop)
    diagnose(project, deep=args.deep, transcript_path=args.transcript, rep=rep)
    if args.as_json:
        print(json.dumps({"project": project, "counts": rep.counts(),
                          "checks": rep.rows}, indent=2))
    else:
        print(render(rep, project, pt=_cli_fmt.painter(args.color)))
    return rep.exit_code()


if __name__ == "__main__":
    from _output import safe_stdio  # same dir; sys.path[0] when run as a command
    safe_stdio()
    raise SystemExit(main(sys.argv[1:]))
