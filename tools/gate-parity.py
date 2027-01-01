#!/usr/bin/env python3
"""
The workflow runs slices of the one runner, and every slice it names is real.

    tools/gate-parity.py            # the check
    tools/gate-parity.py --list     # each slice verify.sh lists, its tier, and the jobs running it
    tools/gate-parity.py --selftest # this file's own cases

WHY. The gate set used to be described four times by hand - `tools/verify.sh`,
`.github/workflows/ci.yml` and two documents - and the copies drifted IN BOTH
DIRECTIONS at once: the sweep existed twice with different strictness, vitest ran
only in CI, vermin covered a different directory list on each side. This file held
the copies together by reading each one's commands, the report checker's documents
and the sweep's legs, and every CI change cost four edits plus that reader's
fixtures.

ONE EXECUTABLE DESCRIPTION NOW. Every CI job that runs a gate is setup plus one
`tools/verify.sh --only <slices>` call, and the runner alone says what a slice
runs - so the copies are gone rather than compared. A job that runs no slice (the
commit-verified question) names no slice to hold: the slice rules read no run in
it, while the bound, runner-image and job-cap rules read it like any job. A step's
`if:` is read like its job's, since a job that runs on every run may still skip
the step carrying its slice (`job_slices`), and neither that step nor its job may
carry a `continue-on-error` that is not `false`, since a slice allowed to fail
reddens nothing (`_may_fail`). What is left to hold is what
the workflow says ABOUT the slices, and `slice_drift()` and `shard_matrix_drift()`
hold it against `verify.sh --list`, asked of the real runner:

  * every slice a job names is one the list prints;
  * every per-run slice is run by a job outside the release tier;
  * a sharded slice's matrix runs every part 1..N on every runner it runs on;
  * the windows code-page leg sweeps the suites the pass is about on a per-run
    run and the whole tree on a release-tier run (`encoding_leg_drift()`);
  * a per-run cell sweeps the tree on the oldest interpreter the plugin publishes
    support for, the one `vermin -t=X.Y-` pins (`floor_leg_drift()`);
  * every per-run slice is reached by `verify.sh --per-run-here` on each OS class
    or declared CI-only there, with a reason, in verify.sh's one table
    (`selector_drift()`).

The documents point at `verify.sh --list` instead of listing commands, so there is
no document side left to compare.

IT ALSO HOLDS THE RULES THAT ARE NOT PARITY QUESTIONS, because it is already the
thing that reads a runner - and a hand-maintained description of a machine-readable
fact - for a living. None of them is a parity question; each is a property of how
the gates get run or of what a document claims, and the alternative to keeping them
here was a second reader of the same files:

  * every check the `--affected` selector NAMES must be one the runner can
    DISPATCH. `affected_dispatch()` asks that of the real pair, and it is a
    disagreement the slice rule cannot see: the two files once named the same
    gates while disagreeing about which of them run, so a step the runner had no
    arm for was dropped in silence and the summary went on calling the change
    covered.
  * every fail mode `SECURITY.md` documents must be the one `hooks.json` registers,
    and every wired hook-and-event pair must have a row. `failmode_table_drift()`
    says why that document's drift is a security claim rather than a stale
    paragraph, and why the second direction is what makes the first worth having.
    The same rule holds the table's timeout column to each registration's
    `timeout` and `onFailure` (`timeout_findings()`), every refusing handler to
    `"onFailure": "block"` and every other to none (`onfailure_findings()`), and
    this repository's own `.claude/settings.json` guards to the same key
    (`settings_guard_findings()`).
  * every CI job carries a time bound, two to three times the longest run its
    `longest` line records (`untimed_jobs()`, `job_bound_evidence()`) - or, for
    a job that runs the sweep and declares it, up to the whole minute past the
    sweep's deadline read off `tools/sweep-selftests.py`
    (`sweep_deadline_basis()`).
  * every CI job pins its runner image: no `runs-on`, and no value of a matrix it
    reads, is a floating `*-latest` label (`floating_runners()`).
  * ruff and vermin are pointed at the directories the code lives in: the suites
    at the repository root and the two lint modules under `tools/lints/`, and
    ruff at the repository's own guards under `.claude/hooks/` too, never the
    directory the suites left (`lint_dir_findings()`, `lint_dir_verdict()`).
  * every reason-carrying exemption table names who audits it
    (`exemption_audit_drift()`).
  * no tier's run starts more jobs at once than GitHub's concurrent-job cap
    (`job_cap_drift()`, `concurrent_jobs()`): a job past it waits for a running
    one to finish, and the one held is as likely to be a cell on the critical
    path as any other.
"""
import ast
import io
import json
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile

_here = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(_here)
_scripts = os.path.join(REPO, "plugins", "audit", "scripts")
if _scripts not in sys.path:
    sys.path.insert(0, _scripts)

import _output  # noqa: E402

_output.install_path()

VERIFY_REL = os.path.join("tools", "verify.sh")
CI_REL = os.path.join(".github", "workflows", "ci.yml")

# --- reading a runner's commands ---------------------------------------------
def _shell_command_lines(text):
    """Every line of a shell script that could be a command.

    A comment naming a tool is not an invocation of it, and both gate files talk
    about their own gates at length - this file's own docstring would otherwise
    register as a gate set of its own.
    """
    out = []
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        out.append(line.split(" #")[0].strip())
    return out


# --- does the runner run what the selector names? -----------------------------
# A DISAGREEMENT BETWEEN TWO FILES ABOUT ONE GATE SET that the slice rule cannot
# see, because it never runs the selector: `--affected` narrows a local run to what the working
# tree needs, and `affected.py` chooses the checks while `verify.sh` dispatches
# them. The dispatcher matched three command prefixes; the selector emits a fourth
# for any change under `commands/`, `skills/` or `agents/`, so that step matched no
# arm, ran nothing, and the summary went on saying every selected check was green.
# A dropped gate and a passed gate spelled the same way, in the tool whose whole
# subject is what a narrowed run leaves out.
#
# So this asks the pair the only question that settles it: run the selector, and
# check the runner could dispatch every line it printed. Both halves are READ - the
# accepted prefixes off `verify.sh`, the commands off a real selector run - because
# a rule that restated either would go green while the file it describes moved.

# One probe per arm of the selector that appends a GATE. A suite selection emits
# `python3 <suite> --selftest`, which is the one shape nothing has ever got wrong;
# what has to be exercised here is every branch that appends something else.
AFFECTED_PROBES = (
    # The arm that was broken: plugin prose selects a validator that is neither
    # python nor node. Without this probe the check below is green over a command
    # set that never contained the failing shape.
    "plugins/audit/commands/status.md",
    # A report part: the JavaScript suites, the report gates, the artifacts.
    "plugins/audit/scripts/ui/report/areas.js",
    # A panel part: the browser gate that runs a real server.
    "plugins/audit/scripts/ui/panel/boot.js",
    # A tool that is also a side of the gate set: its own cases, plus this check.
    "tools/gate-parity.py",
)

_ACCEPT_RE = re.compile(r"-e\s+'\^([^']+)'")


def dispatchable_prefixes(text):
    """The command prefixes `verify.sh`'s `--affected` runner will dispatch.

    READ OFF THE RUNNER, never listed here. A copy of that list is the same defect
    one file over: it would agree with the runner on the day it was written and
    stop agreeing without anybody being told.
    """
    for line in _shell_command_lines(text):
        if not line.startswith("grep -v "):
            continue
        found = _ACCEPT_RE.findall(line)
        if found:
            return found
    return []


def steps_in(output):
    """The command lines of a selector run - what the runner dispatches over.

    The selector prints its REASONS first and its commands after a `run:` line, and
    both halves are indented the same way, which is why a dispatcher reading the
    whole thing could not tell one from the other. The rule is the runner's: after
    `run:`, indented, and not the parenthesised sentence the selector uses to say it
    selected nothing.
    """
    out = []
    started = False
    for line in output.splitlines():
        if line.strip() == "run:":
            started = True
            continue
        if not started or not line.startswith("  ") or line.startswith("  ("):
            continue
        out.append(line[2:])
    return out


def affected_dispatch(repo=None):
    """{"undispatchable", "commands", "accepted", "problem"} for the real pair.

    `problem` is not None when the question could not be asked at all - the
    selector refusing to narrow, an unreadable runner, a run that printed no
    commands. Each of those produces an EMPTY undispatchable list, which is the
    exact shape of a clean answer, so the caller is told which one it got.
    """
    root = repo or REPO
    try:
        with io.open(os.path.join(root, VERIFY_REL), encoding="utf-8") as fh:
            accepted = dispatchable_prefixes(fh.read())
    except (IOError, OSError, UnicodeDecodeError) as exc:
        return {"undispatchable": [], "commands": [], "accepted": [],
                "problem": "the runner could not be read: %s" % (exc,)}
    if not accepted:
        return {"undispatchable": [], "commands": [], "accepted": [],
                "problem": "no accepted-prefix list could be read out of %s, so "
                           "nothing here knows what the runner dispatches"
                           % (VERIFY_REL,)}
    proc = subprocess.run(
        [sys.executable, os.path.join(root, "tools", "affected.py")]
        + list(AFFECTED_PROBES),
        cwd=root, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    text = proc.stdout.decode("utf-8", "replace")
    if proc.returncode != 0:
        return {"undispatchable": [], "commands": [], "accepted": accepted,
                "problem": "the selector exited %d rather than narrowing, so it "
                           "named no checks to compare: %s"
                           % (proc.returncode, text.strip().splitlines()[:1])}
    commands = steps_in(text)
    if not commands:
        return {"undispatchable": [], "commands": [], "accepted": accepted,
                "problem": "the selector printed no commands for the probe set, "
                           "so an empty result here says nothing"}
    bad = [c for c in commands
           if not any(c.startswith(p) for p in accepted)]
    return {"undispatchable": bad, "commands": commands, "accepted": accepted,
            "problem": None}






# --- SECURITY.md's fail-mode table against the wiring it describes ------------
# ANOTHER RULE HERE THAT IS NOT A PARITY QUESTION, and it is in this file for the
# reason its neighbours above are: this is already the thing that compares a
# hand-maintained description with the machine-readable fact behind it, and what it
# reads is a document against a launcher rather than one document against another.
#
# WHAT THE TABLE PROMISES A READER. `SECURITY.md`'s "Fail modes (by design)" section
# says, per hook and per event, what happens when `hooks/py-launch.sh` can find no
# Python interpreter: a manual approval prompt saying the guards are NOT running, or
# nothing at all. That is decided nowhere near the document - it is the second
# argument of each registration in `hooks/hooks.json`, which the launcher reads as
# `mode`, and SECURITY.md names that file as the authority. Nothing compared them.
#
# WHY THAT MATTERS MORE THAN A STALE DOCUMENT USUALLY DOES. Drift here does not make
# a paragraph out of date; it makes SECURITY.md tell a reader that a BLOCKING guard
# fails silently, or that a silent hook will prompt, at the moment they are deciding
# whether to trust this plugin with their repository. The table was accurate when
# this was written, so the rule catches nothing today - which is the only cheap
# moment there is to start holding one.
#
# BOTH DIRECTIONS, AND THE SECOND IS WHAT MAKES THE FIRST WORTH ANYTHING. A row
# whose cell disagrees with its registration is the obvious half. The other half is
# a wired pair NO row describes: without it, DELETING a row makes the table agree
# with itself, and a description that shrinks quietly is the failure this repo keeps
# finding. A row describing a pair nothing wires any more is reported too, for the
# reason a dead exemption is - an account of a state that has passed stays green
# for ever.
#
# AND THE EVENT DECIDES WHETHER A LOUD FALLBACK IS EVEN POSSIBLE. The launcher's
# prompt is a `permissionDecision`, and the JSON it prints names the one event that
# carries such a channel. A loud mode registered on any other event would print
# JSON the host ignores - a hook the table calls blocking that blocks nothing - so
# the event is checked against the launcher's own payload rather than against a name
# written here.
#
# NOT `check-prohibitions.fail_mode_drift()`, WHICH READS THE SAME FILE AND ASKS
# SOMETHING ELSE. That one asks whether the wiring assigns the loud mode to
# precisely the hooks that can emit a permission decision, over `PreToolUse` and
# `Bash` alone, because that is the set it drives. This one asks whether SECURITY.md
# still describes the wiring, over every event and every hook. Neither subsumes the
# other: a table could be perfectly accurate about a wiring whose loud modes sit on
# the wrong hooks, and a wiring could be exactly right while the document has gone
# stale about it.
HOOKS_JSON_REL = os.path.join("plugins", "audit", "hooks", "hooks.json")
LAUNCHER_REL = os.path.join("plugins", "audit", "hooks", "py-launch.sh")
SECURITY_REL = "SECURITY.md"

# The columns this rule reads, BY HEADING rather than by position: a column inserted
# to the left of one of them would otherwise move every cell it reads one over,
# silently, and the rule would go on comparing something.
HOOK_COLUMN = "Hook"
EVENT_COLUMN = "Event"
FAILMODE_COLUMN = "No interpreter"

# The table's word for the launcher's quiet path. The LOUD word is deliberately NOT
# written here - it is read off `py-launch.sh`, which is the only thing that decides
# which token produces a prompt, and a copy of it here would be one more description
# of the very fact this rule exists to compare.
QUIET_CELL = "silent"

# WHAT A TIMEOUT DOES, which is not the launcher's to decide. Claude Code ends a
# command hook that runs past its `timeout` and, unless the registration carries
# `"onFailure": "block"`, lets the call it was asked about go on through the
# ordinary permission flow - so a guard that is slow enough refuses nothing. The
# table's timeout column states, per hook and event, the registration's `timeout`
# and which of the two a timeout does; both are read off `hooks.json` here, never
# off a list of names. The words are the column's vocabulary and nothing else.
TIMEOUT_COLUMN = "On timeout"
BLOCKS_CELL = "blocks"
PASSES_CELL = "lets the call through"
ON_FAILURE_KEY = "onFailure"
ON_FAILURE_BLOCK = "block"
_TIMEOUT_CELL = re.compile(r"^(\d+)\s*s\b[^A-Za-z]*(%s|%s)$"
                           % (re.escape(BLOCKS_CELL), re.escape(PASSES_CELL)))

# This repository's own hooks. They do not go through the launcher and the table
# above does not describe them, but the same host rule decides what a timeout does
# to them, and every handler this file registers ahead of a tool call exists to
# refuse one: the release guard, the claims a commit owes, the work a tree-wide
# destructive git command would take. So each one carries the key; a handler that
# only records has no business on that event in this file, and adding one is the
# moment to change this rule rather than to exempt it.
SETTINGS_REL = os.path.join(".claude", "settings.json")
REFUSING_EVENT = "PreToolUse"

# What the launcher says about itself. `mode="${2:-open}"` is the default a
# registration gets by writing no token at all; the `[ "$mode" = ... ]` test is the
# token that produces a prompt; and the `hookEventName` in the payload it prints is
# the only event with a permission-decision channel to print into.
#
# A MODE IS A SHELL WORD, so the two mode patterns take one rather than letters
# alone - the token today is a bare word, and a reader that could not see a renamed
# one would report a launcher it cannot read instead of the wiring it describes. An
# event name is an identifier the host defines and needs no such room.
_LAUNCH_DEFAULT = re.compile(r'mode="\$\{2:-([A-Za-z0-9_-]+)\}"')
_LAUNCH_LOUD = re.compile(r'\[\s*"\$mode"\s*=\s*"([A-Za-z0-9_-]+)"\s*\]')
_LAUNCH_EVENT = re.compile(r'"hookEventName"\s*:\s*"([A-Za-z]+)"')

_LAUNCHER_BASENAME = os.path.basename(LAUNCHER_REL)


def launcher_contract(text):
    """({"loud", "default", "decision_event"}, problem) read off the launcher.

    A dict or a NAMED problem, never a usable-looking default: every comparison
    below is against one of these values, so a launcher this cannot read produces
    no verdict rather than a verdict taken against a guess.
    """
    default = _LAUNCH_DEFAULT.search(text)
    loud = _LAUNCH_LOUD.search(text)
    event = _LAUNCH_EVENT.search(text)
    if default is None:
        return None, ("names no default mode, so what a registration with no token "
                      "at all gets cannot be read")
    if loud is None:
        return None, ("tests `$mode` against nothing, so which token produces a "
                      "prompt cannot be read")
    if event is None:
        return None, ("prints no `hookEventName`, so the event whose permission "
                      "channel the prompt uses cannot be read")
    return ({"loud": loud.group(1), "default": default.group(1),
             "decision_event": event.group(1)}, None)


def _launched(command, default_mode):
    """`(hook, mode)` for a command that goes through the launcher, else None.

    The mode is positional because that is how the launcher reads it, and an absent
    one is the launcher's DEFAULT rather than nothing - a registration that writes
    no token still has a fail mode, and reading it as absent would let the quietest
    possible wiring go undescribed.
    """
    try:
        parts = shlex.split(command)
    except ValueError:
        return None
    for index, token in enumerate(parts):
        if os.path.basename(token) != _LAUNCHER_BASENAME:
            continue
        rest = parts[index + 1:]
        if not rest:
            return None
        hook = os.path.splitext(os.path.basename(rest[0]))[0]
        return (hook, rest[1] if len(rest) > 1 else default_mode)
    return None


def hook_registrations(text, default_mode):
    """{"wired", "unlaunched", "events", "problem"} from `hooks.json`'s own text.

    `events` is the event vocabulary the table's Event column is then read against,
    taken from the registration file rather than listed here: a document may only
    be credited with naming an event the wiring actually uses.

    `unlaunched` is a registration that does not go through the launcher at all.
    Its no-interpreter behaviour is whatever its own command does, which is not
    what this table describes - so it is reported rather than skipped.
    """
    blank = {"wired": [], "unlaunched": [], "events": (), "handlers": []}
    try:
        data = json.loads(text)
    except ValueError as exc:
        blank["problem"] = "does not parse as JSON: %s" % (exc,)
        return blank
    if not isinstance(data, dict) or not isinstance(data.get("hooks"), dict) \
            or not data["hooks"]:
        blank["problem"] = "carries no `hooks` object, so it registers nothing"
        return blank
    blocks = data["hooks"]
    wired = []
    unlaunched = []
    handlers = []
    try:
        for event in blocks:
            for block in blocks[event]:
                for entry in block["hooks"]:
                    got = _launched(entry.get("command", ""), default_mode)
                    if got is None:
                        unlaunched.append((event, entry.get("command", "")))
                        continue
                    wired.append((got[0], event, got[1]))
                    handlers.append((got[0], event, got[1],
                                     entry.get("timeout"),
                                     entry.get(ON_FAILURE_KEY)))
    except (AttributeError, KeyError, TypeError) as exc:
        blank["problem"] = ("is not shaped like a registration file, so the wiring "
                            "cannot be read: %s" % (exc,))
        return blank
    return {"wired": sorted(set(wired)), "unlaunched": sorted(unlaunched),
            "events": tuple(sorted(blocks)), "problem": None,
            "handlers": sorted(set(handlers), key=repr)}


def _plain(cell):
    """One table cell with markdown emphasis and code ticks taken off."""
    return cell.replace("**", "").replace("`", "").strip()


def _row_cells(line):
    """The cells of one markdown table row, or None when the line is not one."""
    stripped = line.strip()
    if not stripped.startswith("|") or not stripped.endswith("|"):
        return None
    return [cell.strip() for cell in stripped[1:-1].split("|")]


_RULE_CELL = re.compile(r"^:?-{2,}:?$")


def _table_rows(text, events, value_head):
    """([(lineno, hook, events, cell)], problem) for one column of the fail-mode table.

    THE PARSING TRAPS ARE THE POINT OF THIS FUNCTION, and both are shapes the real
    document already wears:

      * one cell words SEVERAL events (`PreToolUse ..., PostToolUse ...`), so a
        reader that took the first event of a cell would leave the rest of that
        row's pairs described by nothing - and would then agree with a wiring it
        had never looked at;
      * one script appears twice, disambiguated by a parenthetical name, because
        its events fail differently and SECURITY.md says that is what the split is
        for. A reader keying by script name alone would collapse them and score
        one of the pair against the other's cell.

    So a row is a hook plus EVERY event its cell names, and the parenthetical is
    dropped from the hook rather than read as part of its name. The cell comes
    back with its markdown taken off and nothing else, because each column has its
    own vocabulary and the caller reading it is the one that knows it.
    """
    lines = text.splitlines()
    wanted = ((HOOK_COLUMN, "hook"), (EVENT_COLUMN, "event"),
              (value_head, "value"))
    start = None
    columns = None
    for lineno, line in enumerate(lines, 1):
        cells = _row_cells(line)
        if cells is None:
            continue
        heads = [_plain(cell).lower() for cell in cells]
        if all(head.lower() in heads for head, _key in wanted):
            columns = dict((key, heads.index(head.lower()))
                           for head, key in wanted)
            start = lineno
            break
    if start is None:
        return [], ("holds no table headed %s, so the fail modes it documents "
                    "cannot be read"
                    % (", ".join("`%s`" % (head,) for head, _key in wanted),))
    rows = []
    for lineno, line in enumerate(lines[start:], start + 1):
        cells = _row_cells(line)
        if cells is None:
            break
        if all(_RULE_CELL.match(cell) for cell in cells if cell):
            continue
        if len(cells) <= max(columns.values()):
            return [], ("has a fail-mode row at line %d with fewer cells than the "
                        "headings above it, so no column can be read off it"
                        % (lineno,))
        hook = re.sub(r"\([^)]*\)", "", _plain(cells[columns["hook"]])).strip()
        named = tuple(event for event in events
                      if re.search(r"\b%s\b" % (re.escape(event),),
                                   cells[columns["event"]]))
        rows.append((lineno, hook, named, _plain(cells[columns["value"]])))
    if not rows:
        return [], "holds the fail-mode headings with no rows under them"
    return rows, None


def failmode_rows(text, events):
    """([(lineno, hook, events, cell)], problem) for the No-interpreter column.

    The cell is its first word group, before any parenthetical gloss: `**ask**
    (manual approval prompt, loud)` is the token `ask`.
    """
    rows, problem = _table_rows(text, events, FAILMODE_COLUMN)
    return ([(lineno, hook, named, cell.split("(")[0].strip())
             for lineno, hook, named, cell in rows], problem)


def failmode_findings(rows, wired, contract):
    """[(subject, note)] for every disagreement between a table and a wiring.

    Pure over the PARSED pair, so a case can hand it a table and a wiring that
    differ in exactly one place rather than a repo path. Building two real trees
    to move one cell would be a case about the readers wearing a case about the
    rule.
    """
    loud = contract["loud"]
    decision = contract["decision_event"]
    by_pair = {}
    for hook, event, mode in wired:
        by_pair.setdefault((hook, event), set()).add(mode)
    described = {}
    out = []
    for lineno, hook, named, cell in rows:
        if not named:
            out.append(("SECURITY.md line %d" % (lineno,),
                        "names no event any registration uses, so whatever it "
                        "says about `%s` is scored against nothing" % (hook,)))
            continue
        if cell != loud and cell != QUIET_CELL:
            out.append(("SECURITY.md line %d" % (lineno,),
                        "states the fail mode as %r, which is neither `%s` (the "
                        "token the launcher answers with a prompt) nor `%s`"
                        % (cell, loud, QUIET_CELL)))
            continue
        for event in named:
            described.setdefault((hook, event), set()).add(cell)
    conflicted = set()
    for pair in sorted(described):
        hook, event = pair
        cells = described[pair]
        if len(cells) > 1:
            conflicted.add(pair)
            out.append(("%s / %s" % (hook, event),
                        "is described by rows that disagree (%s), and the table's "
                        "grain is one answer per hook and event"
                        % (", ".join(sorted(cells)),)))
            continue
        if pair not in by_pair:
            out.append(("%s / %s" % (hook, event),
                        "has a row stating `%s`, and nothing registers that hook "
                        "on that event any more - the row describes a state that "
                        "has passed" % (sorted(cells)[0],)))
    for pair in sorted(by_pair):
        hook, event = pair
        modes = by_pair[pair]
        if len(set(mode == loud for mode in modes)) > 1:
            out.append(("%s / %s" % (hook, event),
                        "is registered both loudly and silently on one event (%s), "
                        "which the table's grain cannot express at all"
                        % (", ".join(sorted(modes)),)))
        if loud in modes and event != decision:
            out.append(("%s / %s" % (hook, event),
                        "asks the launcher for a `%s` prompt on an event with no "
                        "permission-decision channel - the payload names `%s`, so "
                        "that JSON is printed and ignored and a guard the table "
                        "calls loud blocks nothing" % (loud, decision)))
        if pair in conflicted:
            continue
        if pair not in described:
            out.append(("%s / %s" % (hook, event),
                        "is wired (%s) and no row of the table describes it, so "
                        "deleting a row would leave the table agreeing with itself"
                        % (", ".join(sorted(modes)),)))
            continue
        documented = sorted(described[pair])[0]
        if (documented == loud) != (loud in modes):
            out.append(("%s / %s" % (hook, event),
                        "is documented as `%s` and registered as %s, so the "
                        "document promises %s where the wiring does the opposite"
                        % (documented, ", ".join(sorted(modes)),
                           "a prompt" if documented == loud else "silence")))
    return sorted(out)


def _timeout_word(on_failure):
    """The column's word for what a timeout does under one `onFailure` value."""
    return BLOCKS_CELL if on_failure == ON_FAILURE_BLOCK else PASSES_CELL


def onfailure_findings(handlers, contract):
    """[(subject, note)] for every registration whose `onFailure` its role contradicts.

    WHICH HANDLER REFUSES IS DERIVED, not listed: one registered with the
    launcher's loud token on the event the launcher's payload decides for is a
    guard - that pairing is what makes its no-interpreter path a prompt - and
    every other registration only records or reminds. A guard without
    `"onFailure": "block"` is let through by a timeout; a recorder WITH it would
    stop the call it only watches, which is why the rule runs both ways. Any
    other value is named rather than read as either, because the host's
    vocabulary is not this file's to guess at.
    """
    loud = contract["loud"]
    decision = contract["decision_event"]
    out = []
    for hook, event, mode, timeout, on_failure in handlers:
        subject = "%s / %s" % (hook, event)
        refusing = mode == loud and event == decision
        if not isinstance(timeout, int) or isinstance(timeout, bool) \
                or timeout <= 0:
            out.append((subject, "is registered with `timeout` %r, so how long "
                                 "it may run before the host gives up on it is "
                                 "not a number the table can state" % (timeout,)))
        if on_failure not in (None, ON_FAILURE_BLOCK):
            out.append((subject, "carries `%s` %r, which is neither absent nor "
                                 "%r - what the host does with it is not read "
                                 "here" % (ON_FAILURE_KEY, on_failure,
                                           ON_FAILURE_BLOCK)))
        elif refusing and on_failure != ON_FAILURE_BLOCK:
            out.append((subject, "is a refusing handler (registered `%s` on %s) "
                                 "with no `\"%s\": \"%s\"`, so a timeout lets "
                                 "the call it was asked about through"
                                 % (mode, event, ON_FAILURE_KEY,
                                    ON_FAILURE_BLOCK)))
        elif not refusing and on_failure == ON_FAILURE_BLOCK:
            out.append((subject, "only records or reminds (registered `%s` on %s) "
                                 "and carries `\"%s\": \"%s\"`, so a timeout "
                                 "would stop the call it only watches"
                                 % (mode, event, ON_FAILURE_KEY,
                                    ON_FAILURE_BLOCK)))
    return sorted(out)


def timeout_rows(text, events):
    """([(lineno, hook, events, cell)], problem) for the timeout column."""
    return _table_rows(text, events, TIMEOUT_COLUMN)


def timeout_findings(rows, handlers):
    """[(subject, note)] where the timeout column disagrees with the registrations.

    Only pairs both sides know are compared: a pair one side lacks is already the
    No-interpreter rule's finding, read off the same rows, and saying it twice
    would make one missing row look like two defects.
    """
    by_pair = {}
    for hook, event, _mode, timeout, on_failure in handlers:
        by_pair.setdefault((hook, event), set()).add(
            (timeout, _timeout_word(on_failure)))
    out = []
    described = {}
    for lineno, hook, named, cell in rows:
        got = _TIMEOUT_CELL.match(cell)
        if got is None:
            out.append(("SECURITY.md line %d" % (lineno,),
                        "states the timeout as %r, which is not `<seconds> s` "
                        "followed by `%s` or `%s`"
                        % (cell, BLOCKS_CELL, PASSES_CELL)))
            continue
        for event in named:
            described.setdefault((hook, event), set()).add(
                (int(got.group(1)), got.group(2)))
    for pair in sorted(by_pair):
        wired = by_pair[pair]
        subject = "%s / %s" % pair
        if len(wired) > 1:
            out.append((subject, "is registered with different timeouts or "
                                 "`%s` values on one event (%s), which the "
                                 "table's grain cannot express"
                                 % (ON_FAILURE_KEY, sorted(wired, key=repr))))
            continue
        if pair not in described or len(described[pair]) > 1:
            continue
        documented = sorted(described[pair])[0]
        actual = sorted(wired, key=repr)[0]
        if documented != actual:
            out.append((subject, "is documented as `%s s, %s` on timeout and "
                                 "registered as `%s s, %s`"
                                 % (documented + actual)))
    return sorted(out)


def settings_guard_findings(text):
    """[(subject, note)] for a handler this repository registers to refuse a tool
    call and lets through on a timeout - `SETTINGS_REL`'s own hooks, which no
    launcher token marks, so every one on `REFUSING_EVENT` is read as a guard."""
    try:
        data = json.loads(text)
        blocks = data["hooks"].get(REFUSING_EVENT) or []
        entries = [entry for block in blocks for entry in block["hooks"]]
    except (ValueError, AttributeError, KeyError, TypeError) as exc:
        return [(SETTINGS_REL, "cannot be read as a hook registration file, so "
                               "whether its guards block on a timeout is "
                               "unanswered: %s" % (exc,))]
    if not entries:
        return [(SETTINGS_REL, "registers nothing on %s, so this rule compared "
                               "nothing" % (REFUSING_EVENT,))]
    out = []
    for entry in entries:
        if entry.get(ON_FAILURE_KEY) != ON_FAILURE_BLOCK:
            names = [os.path.basename(w) for w in entry.get("command", "").split()
                     if w.strip('"').endswith(".py")]
            out.append(("%s %s" % (SETTINGS_REL, (names or ["?"])[-1].strip('"')),
                        "is a %s guard with no `\"%s\": \"%s\"`, so a timeout "
                        "lets the call it was asked about through"
                        % (REFUSING_EVENT, ON_FAILURE_KEY, ON_FAILURE_BLOCK)))
    return sorted(out)


def _failmode_answer(problem, findings=(), rows=(), wired=(), contract=None):
    """One shape for every way this rule can answer, so no arm can omit a key.

    A caller reads `problem` FIRST: an empty finding list is what perfect agreement
    looks like and also what a file nobody could read produces, and spelling those
    two the same way is the defect this rule exists to catch one document up.
    """
    return {"problem": problem, "findings": sorted(findings), "rows": list(rows),
            "wired": list(wired), "contract": contract,
            "described": sorted((hook, event, cell)
                                for _lineno, hook, named, cell in rows
                                for event in named)}


def failmode_table_drift(repo=None):
    """{"problem", "findings", "rows", "described", "wired", "contract"}.

    The findings hold the No-interpreter column, the timeout column, each
    registration's `onFailure` against its role, and `SETTINGS_REL`'s guards.
    """
    root = repo or REPO
    texts = {}
    for rel in (LAUNCHER_REL, HOOKS_JSON_REL, SECURITY_REL, SETTINGS_REL):
        try:
            with io.open(os.path.join(root, rel), encoding="utf-8") as fh:
                texts[rel] = fh.read()
        except (IOError, OSError, UnicodeDecodeError) as exc:
            return _failmode_answer("%s could not be read: %s" % (rel, exc))
    contract, problem = launcher_contract(texts[LAUNCHER_REL])
    if problem is not None:
        return _failmode_answer("%s %s" % (LAUNCHER_REL, problem))
    reg = hook_registrations(texts[HOOKS_JSON_REL], contract["default"])
    if reg["problem"] is not None:
        return _failmode_answer("%s %s" % (HOOKS_JSON_REL, reg["problem"]),
                                contract=contract)
    rows, problem = failmode_rows(texts[SECURITY_REL], reg["events"])
    if problem is not None:
        return _failmode_answer("%s %s" % (SECURITY_REL, problem),
                                wired=reg["wired"], contract=contract)
    trows, problem = timeout_rows(texts[SECURITY_REL], reg["events"])
    if problem is not None:
        return _failmode_answer("%s %s" % (SECURITY_REL, problem),
                                wired=reg["wired"], contract=contract)
    findings = failmode_findings(rows, reg["wired"], contract)
    findings += onfailure_findings(reg["handlers"], contract)
    findings += timeout_findings(trows, reg["handlers"])
    findings += settings_guard_findings(texts[SETTINGS_REL])
    findings += [("%s / %s" % (HOOKS_JSON_REL, event),
                  "does not go through `%s`, so its no-interpreter behaviour is "
                  "not the one the fail-mode table describes: %s"
                  % (_LAUNCHER_BASENAME, command))
                 for event, command in reg["unlaunched"]]
    return _failmode_answer(None, findings=findings, rows=rows,
                            wired=reg["wired"], contract=contract)


# --- the slices ci.yml runs, against the slices verify.sh lists ----------------
# ONE EXECUTABLE DESCRIPTION. ci.yml used to carry the gate set as inline shell, and
# this file held hand-maintained copies of it together - the runner, the workflow and
# two documents - by reading each one's commands, the report checker's documents and
# the sweep's legs. Every CI job that runs a gate is now setup plus one
# `verify.sh --only` call, so the workflow names SLICES and the runner alone says
# what a slice runs. What is left to hold is what the workflow says about the
# slices:
#
#   * every slice a job names is one `verify.sh --list` prints - a misspelt or
#     retired name is otherwise refused by the runner on the day the job runs;
#   * every per-run slice is run by some job outside the release tier, so no gate
#     the runner defines is one an ordinary CI run never reaches;
#   * a sharded slice's matrix runs every part 1..N, on every runner it runs on.
#
# `--list` is ASKED of the real runner rather than parsed out of its text, because
# the list is what a run executes - `run` prints instead of running under it - and
# a second reading of the file would be a second description of it.
VERIFY_LIST_TIMEOUT = 60
_SLICE_LINE = re.compile(r"^  ([a-z0-9][a-z0-9-]*) \((per-run|release)\)$")
_STEP_LINE = re.compile(r"^    (\S.*)$")
_COMMAND_LINE = re.compile(r"^        (\S.*)$")
# The terms a job's `if:` may be made of and still be PROVED to run on every run: the
# two the workflow puts on its jobs (not cancelled, and no earlier run verified the
# commit) and, for the release-tier job, the tier input. They are compared as whole
# terms of an `&&` chain with the spaces removed, so a condition that merely MENTIONS
# one of them (`... || false`, a `github.event_name` test beside it) is not one.
_GUARD_TERMS = frozenset(["!cancelled()", "needs.verified.outputs.run==''"])
_RELEASE_TERM = "inputs.tier=='release'"
# A VALUE THAT DEPENDS ON THE TIER, spelled the one way the workflow spells it -
# `${{ inputs.tier == 'release' && 'A' || 'B' }}`, read with its spaces removed:
# A on a release-tier run, B on every other. A run reading one is two runs, one
# per arm, each carrying the tier it runs on (`_tier_arms`, `job_slices`).
_TIER_CHOICE = re.compile(r"\$\{\{inputs\.tier=='release'&&'([^']*)'\|\|'([^']*)'\}\}")
_EXPR = re.compile(r"\$\{\{\s*(.*?)\s*\}\}")
_MATRIX_WORD = re.compile(r"\$\{\{matrix\.([A-Za-z0-9_-]+)\}\}")
_VERIFY_CALL = re.compile(r"(?:^|[\s;&|(])(?:\./)?tools/verify\.sh(?=\s|$)(.*)$",
                          re.M)
_CALL_END = re.compile(r"\s(?:;|&&|\|\||\||#|>|<)")


def _output_tail(text, lines=6):
    return "\n".join(text.strip().splitlines()[-lines:])


def parse_verify_list(text):
    """{"order", "tiers", "steps", "commands"} read off `verify.sh --list`, or
    None when the text holds no slice: a list that printed nothing must not read
    as a runner with no slices to hold a workflow to. `steps` are each slice's
    step labels, `commands` the command printed under each label."""
    order, tiers, steps, commands = [], {}, {}, {}
    current = None
    for line in text.splitlines():
        got = _SLICE_LINE.match(line)
        if got:
            current = got.group(1)
            order.append(current)
            tiers[current] = got.group(2)
            steps[current] = []
            commands[current] = []
            continue
        if current is None:
            continue
        step = _STEP_LINE.match(line)
        if step:
            steps[current].append(step.group(1))
            continue
        command = _COMMAND_LINE.match(line)
        if command:
            commands[current].append(command.group(1))
    if not order:
        return None
    return {"order": order, "tiers": tiers, "steps": steps, "commands": commands}


def verify_list(repo=None):
    """(parsed `--list`, problem) for the runner itself; exactly one is None."""
    root = repo or REPO
    path = os.path.join(root, VERIFY_REL)
    if not os.path.isfile(path):
        return None, "%s is not there, so its slices cannot be listed" % (
            VERIFY_REL,)
    shell = shutil.which("sh")
    if shell is None:
        return None, "no `sh` on PATH, so `%s --list` cannot be asked" % (
            VERIFY_REL,)
    try:
        done = subprocess.run([shell, path, "--list"], cwd=root,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                              timeout=VERIFY_LIST_TIMEOUT)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return None, "`%s --list` could not be run: %s" % (VERIFY_REL, exc)
    text = done.stdout.decode("utf-8", "replace")
    if done.returncode != 0:
        return None, "`%s --list` exited %d: %s" % (VERIFY_REL, done.returncode,
                                                   _output_tail(text, 3))
    parsed = parse_verify_list(text)
    if parsed is None:
        return None, "`%s --list` printed no slice" % (VERIFY_REL,)
    return parsed, None


def _workflow_jobs(text):
    """[(job id, [the job's lines])] under the top-level `jobs:`, read by
    indentation the way `untimed_jobs` reads it; [] when there is no such block."""
    lines = text.splitlines()
    start = None
    for i, line in enumerate(lines):
        if re.match(r"jobs:\s*(#.*)?$", line):
            start = i + 1
            break
    if start is None:
        return []
    jobs = []
    depth = None
    for line in lines[start:]:
        if line.strip() and not line.startswith((" ", "\t", "#")):
            break
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        indent = len(line) - len(line.lstrip(" "))
        if depth is None:
            depth = indent
        if indent == depth:
            jobs.append((stripped.split(":", 1)[0].strip(), []))
        elif jobs and indent > depth:
            jobs[-1][1].append(line)
    return jobs


def _job_keys(lines):
    """{key: value} for a job's own keys - the first depth under its id."""
    keys = {}
    depth = None
    for line in lines:
        got = _key_line(line)
        if got is None:
            continue
        indent, key, value = got
        if depth is None:
            depth = indent
        if indent == depth:
            keys[key] = value
    return keys


def _matrix_cells(lines):
    """{"cells": [dict], "problem": str or None} for one job's `matrix:`.

    Axes (`key: [a, b]`) are crossed, `exclude` entries remove the cells they
    match, `include` entries are added as cells. A job with no matrix is ONE cell
    with no keys. Only the shapes this repo writes are read; anything else is a
    `problem`, never an empty cell list, because no cells would read as "nothing
    is wrong".
    """
    body = [re.sub(r"\s+#.*$", "", ln.rstrip()) for ln in lines
            if ln.strip() and not ln.strip().startswith("#")]
    heads = [i for i, ln in enumerate(body) if ln.strip() == "matrix:"]
    if not heads:
        return {"cells": [{}], "problem": None}
    if len(heads) != 1:
        return {"cells": [], "problem": "the job has %d `matrix:` blocks, so "
                "which cells run cannot be read" % len(heads)}
    base = len(body[heads[0]]) - len(body[heads[0]].lstrip())
    block = []
    for ln in body[heads[0] + 1:]:
        if len(ln) - len(ln.lstrip()) <= base:
            break
        block.append(ln)
    if not block:
        return {"cells": [], "problem": "the `matrix:` block is empty"}
    top = len(block[0]) - len(block[0].lstrip())
    axes, groups, current = {}, {"include": [], "exclude": []}, None
    for ln in block:
        indent = len(ln) - len(ln.lstrip())
        text = ln.strip()
        if indent == top:
            key, _sep, rest = text.partition(":")
            rest = rest.strip()
            current = None
            if key in groups and not rest:
                current = key
            elif rest.startswith("[") and rest.endswith("]"):
                axes[key] = [v.strip().strip("'\"") for v in rest[1:-1].split(",")
                             if v.strip()]
            else:
                return {"cells": [], "problem": "matrix key `%s` is in a form "
                        "this reader cannot resolve" % key}
        elif current is not None:
            if text.startswith("- "):
                groups[current].append({})
                text = text[2:]
            key, _sep, val = text.partition(":")
            if not groups[current]:
                return {"cells": [], "problem": "an `%s` entry is not a list item"
                        % current}
            groups[current][-1][key.strip()] = val.strip().strip("'\"")
    cells = [{}]
    for name in sorted(axes):
        cells = [dict(c, **{name: v}) for c in cells for v in axes[name]]
    cells = [c for c in cells
             if not any(all(c.get(k) == v for k, v in ex.items())
                        for ex in groups["exclude"])]
    # `include` AS GITHUB READS IT: an entry is added to every combination it can join
    # without overwriting a value the matrix lists (a value an earlier entry added may
    # be overwritten), and becomes a combination of its own only when it joins none.
    extra = []
    for entry in groups["include"]:
        joined = [c for c in cells
                  if all(c.get(k) == v for k, v in entry.items() if k in axes)]
        for cell in joined:
            cell.update(entry)
        if not joined:
            extra.append(dict(entry))
    return {"cells": cells + extra, "problem": None}


def _job_runs(lines):
    """Every `run:` a job's steps carry, one string each: a `|` block's lines
    joined as the shell reads them, a `>` block's folded with spaces."""
    out = []
    i = 0
    while i < len(lines):
        got = re.match(r"^(\s*)(?:-\s+)?run:\s*(.*)$", lines[i])
        if not got:
            i += 1
            continue
        indent = len(got.group(1))
        rest = got.group(2).strip()
        i += 1
        if rest and rest[0] not in "|>":
            out.append(rest)
            continue
        body = []
        while i < len(lines) and (not lines[i].strip()
                                  or len(lines[i]) - len(lines[i].lstrip())
                                  > indent):
            body.append(lines[i].strip())
            i += 1
        out.append(("\n" if rest.startswith("|") else " ")
                   .join(b for b in body if b))
    return out


def _step_runs(lines):
    """{"runs": [(run, the step's `if:` or "", its `continue-on-error:` or "")],
    "flow": [the opening line of each flow-style step]} for a job's lines.

    A step is one item of the job's `steps:` list, and its keys sit at the
    item's own depth whichever key opens the item (`- if:` or `- name:` with
    `if:` below it), so a script line that happens to read `if:` is never taken
    for one. A job with no `steps:` block gives its runs neither key. A step
    written in flow style (`- { name: a, run: ... }`) has no key lines to read,
    so it is returned by its opening line rather than read as a step with no
    run and no `continue-on-error`."""
    head = next((i for i, ln in enumerate(lines)
                 if re.match(r"^\s*steps:\s*(#.*)?$", ln)), None)
    if head is None:
        return {"runs": [(run, "", "") for run in _job_runs(lines)], "flow": []}
    base = len(lines[head]) - len(lines[head].lstrip(" "))
    steps, item = [], None
    for ln in lines[head + 1:]:
        stripped = ln.strip()
        if (stripped and not stripped.startswith("#")
                and len(ln) - len(ln.lstrip(" ")) <= base):
            break
        dash = re.match(r"^(\s*)-\s", ln)
        if dash and (item is None or len(dash.group(1)) == item):
            item = len(dash.group(1))
            steps.append([ln])
        elif steps:
            steps[-1].append(ln)
    out, flow = [], []
    for step in steps:
        if step[0][item + 2:].lstrip().startswith(("{", "[")):
            flow.append(step[0].strip())
            continue
        own = [" " * (item + 2) + step[0][item + 2:]] + step[1:]
        keys = {}
        for got in (_key_line(ln) for ln in own):
            if got is not None and got[0] == item + 2:
                keys.setdefault(got[1], got[2])
        out += [(run, keys.get("if", ""), keys.get("continue-on-error", ""))
                for run in _job_runs(step)]
    return {"runs": out, "flow": flow}


# A SLICE IS NEVER THE THING ALLOWED TO FAIL. `continue-on-error` turns a failed step
# (or job) into a success for the job's (or run's) conclusion, so a red slice under
# it reddens nothing and reads as a pass. The browser jobs carry it on purpose on
# their install step, and only on a seed (a verified push to main, which runs no
# slice): a cache it could not fill must not redden a commit already verified. That
# step runs no verify.sh, so the rule never reads it; any value on a step or job that
# runs one - `true`, or an expression that might be true on some run - is a finding,
# because only a literal `false` is proved false on every run.
def _may_fail(value):
    """True when a `continue-on-error:` value is anything but absent or false."""
    text = _collapse(value).strip().strip("'\"").lower()
    return text not in ("", "false", "${{false}}")


def _call_tier(job_tier, step_tier):
    """The tier a verify.sh call runs on, from its job's and its step's: either
    unproved makes it unproved, either release-only makes it release-only."""
    tiers = (job_tier, step_tier)
    if "unproved" in tiers:
        return "unproved"
    return "release" if "release" in tiers else "per-run"


def _collapse(text):
    """`${{ x }}` spelled without its spaces, so one expression is one word."""
    return _EXPR.sub(lambda m: "${{%s}}" % (m.group(1).replace(" ", ""),), text)


def _verify_args(run):
    """[[word, ...]] for each `tools/verify.sh` call in one `run:` value."""
    calls = []
    for match in _VERIFY_CALL.finditer(_collapse(run)):
        rest = match.group(1)
        cut = _CALL_END.search(rest)
        calls.append((rest[:cut.start()] if cut else rest).split())
    return calls


def _flag(words, name):
    """The value `words` gives `name` (`--x V` or `--x=V`), or None."""
    for i, word in enumerate(words):
        if word == name and i + 1 < len(words):
            return words[i + 1]
        if word.startswith(name + "="):
            return word.split("=", 1)[1]
    return None


def _resolve(word, cell):
    """`word` with each `${{matrix.K}}` replaced by the cell's value; a key the
    cell lacks is left in place, so the caller can see it was not resolved."""
    return _MATRIX_WORD.sub(lambda m: cell.get(m.group(1), m.group(0)), word)


def _if_tier(condition):
    """`(tier, why)` for a job's `if:` value - exactly one is None.

    No condition, or one made only of the guard terms, is `per-run`; with the
    release-tier term it is `release`. Any other term is a `why`, because a job
    that may be skipped on an ordinary run (`false`, a push-only test) runs its
    slices on no run the caller can name.
    """
    expr = condition.strip()
    if expr.startswith("${{") and expr.endswith("}}"):
        expr = expr[3:-2]
    terms = [t for t in "".join(expr.split()).split("&&") if t]
    other = [t for t in terms if t not in _GUARD_TERMS and t != _RELEASE_TERM]
    if other:
        return None, ("its condition %r cannot be proved to run on every run "
                      "(unproved: %s), so its slices are not counted as run "
                      "by an ordinary CI run" % (condition.strip(),
                                                  ", ".join(other)))
    return ("release" if _RELEASE_TERM in terms else "per-run"), None


def _tier_arms(values):
    """[(arm, values)] for one cell's resolved verify.sh arguments: one entry,
    arm None, when no value depends on the tier; else a `release` and a
    `per-run` entry, each value taking that arm of its `_TIER_CHOICE`."""
    if not any(v is not None and _TIER_CHOICE.search(v) for v in values):
        return [(None, values)]
    return [(arm, [None if v is None
                   else _TIER_CHOICE.sub(lambda m: m.group(group), v)
                   for v in values])
            for arm, group in (("release", 1), ("per-run", 2))]


def _run_tiers(job_tier, arm):
    """The tiers a run executes on, as a tuple: a per-run job's on both, a
    release-tier job's on the release tier alone, narrowed to its arm when a
    value depends on the tier - empty for an arm its job never reaches - and
    `unproved` for a job whose condition cannot be proved."""
    if job_tier == "unproved":
        return ("unproved",)
    on = ("per-run", "release") if job_tier == "per-run" else ("release",)
    return on if arm is None else tuple(t for t in on if t == arm)


def job_slices(text):
    """{"jobs": [...], "problems": [...], "problem": str or None} for a workflow.

    One entry per job: its id, its tier (`release` when its `if:` carries
    `inputs.tier == 'release'`, `per-run` when it carries only the guard terms or
    nothing, and `unproved` when a job that calls verify.sh has any other
    condition - which is also a `problems` row), its `runs-on`, and one run per
    verify.sh call per matrix cell - per arm, when a value depends on the tier
    (`_tier_arms`) - with the slices it names (None for a call with no `--only`,
    which runs every per-run slice), its `--shard`, the matrix keys that
    produced it and the tiers it runs on (`_run_tiers`). A value a cell cannot
    resolve is a `problems` row naming the job, never a silently dropped run.
    The `if:` of the step carrying a call is read the same way as the job's
    (`_step_runs`, `_call_tier`): a job that runs on every run can still skip
    the step its slices are in. A `continue-on-error` that is not `false` on
    that step, or on a job carrying a call, is a `problems` row (`_may_fail`),
    and so is a step written in flow style, whose keys this reader cannot see.
    """
    jobs = _workflow_jobs(text)
    if not jobs:
        return {"jobs": [], "problems": [],
                "problem": "no top-level `jobs:` block, so no job could be read"}
    out, problems = [], []
    for job, lines in jobs:
        calls = []
        stepped = _step_runs(lines)
        problems += [(job, "a flow-style step (%s) this reader cannot read, so a "
                      "`run:` in it is not counted as run and its "
                      "`continue-on-error` is not checked; write it as a block "
                      "mapping, one key per line" % (opening,))
                     for opening in stepped["flow"]]
        for run, condition, tolerated in stepped["runs"]:
            step_calls = _verify_args(run)
            if not step_calls:
                continue        # a step running no gate has no condition to prove
            step_tier, step_why = _if_tier(condition)
            if step_why is not None:
                problems.append((job, "the step running verify.sh: %s"
                                 % (step_why,)))
            if _may_fail(tolerated):
                problems.append((job, "the step running verify.sh carries "
                                 "`continue-on-error: %s`, so a red slice there "
                                 "leaves the job green" % (tolerated,)))
            calls += [(args, step_tier or "unproved") for args in step_calls]
        keys = _job_keys(lines)
        tier, why = _if_tier(keys.get("if", ""))
        entry = {"job": job, "tier": tier or "unproved", "runs": [],
                 "runs_on": keys.get("runs-on", "")}
        out.append(entry)
        if not calls:
            continue            # a guard job carries no slice, so no condition to prove
        if why is not None:
            problems.append((job, why))
        if _may_fail(keys.get("continue-on-error", "")):
            problems.append((job, "the job runs verify.sh and carries "
                             "`continue-on-error: %s`, so a red slice in it leaves "
                             "the run green" % (keys["continue-on-error"],)))
        matrix = _matrix_cells(lines)
        if matrix["problem"] is not None:
            problems.append((job, matrix["problem"]))
            continue
        for words, step_tier in calls:
            call_tier = _call_tier(entry["tier"], step_tier)
            only, shard = _flag(words, "--only"), _flag(words, "--shard")
            for cell in matrix["cells"]:
                resolved = [None if w is None else _collapse(_resolve(w, cell))
                            for w in (only, shard)]
                for arm, (only_v, shard_v) in _tier_arms(resolved):
                    values = [v for v in (only_v, shard_v) if v is not None]
                    if any("${{" in v for v in values):
                        problems.append((job, "a verify.sh argument the matrix "
                                         "cell %r cannot resolve: %r"
                                         % (cell, values)))
                        continue
                    tiers = _run_tiers(call_tier, arm)
                    if not tiers:
                        continue        # an arm its job never reaches
                    entry["runs"].append({
                        "cell": cell,
                        "slices": (None if only_v is None
                                   else [s for s in only_v.split(",") if s]),
                        "shard": shard_v,
                        "shard_keys": (set(_MATRIX_WORD.findall(shard))
                                       if shard is not None else set()),
                        "tiers": tiers})
    return {"jobs": out, "problems": problems, "problem": None}


def slice_drift(text, listed):
    """[(slice, why)] for a slice the workflow and the runner disagree about.

    `listed` is `{slice: tier}` as `verify.sh --list` prints it, or None when
    the list could not be read - which is one finding rather than a check of
    the workflow against nothing.
    """
    if listed is None:
        return [("verify.sh --list", "could not be read, so which slices exist "
                 "is unknown and no job can be held to them")]
    got = job_slices(text)
    if got["problem"] is not None:
        return [("ci.yml", got["problem"])]
    per_run = sorted(name for name, tier in listed.items() if tier == "per-run")
    named = {}
    for job in got["jobs"]:
        for run in job["runs"]:
            for name in (per_run if run["slices"] is None else run["slices"]):
                named.setdefault(name, set()).update(
                    (job["job"], tier) for tier in run["tiers"])
    findings = []
    for name in sorted(named):
        if name not in listed:
            findings.append((name, "job(s) %s run it and `verify.sh --list` does "
                             "not print it, so the runner refuses it the day the "
                             "job runs" % (", ".join(sorted(j for j, _t
                                                            in named[name])),)))
    for name in per_run:
        tiers = set(t for _j, t in named.get(name, ()))
        if "per-run" in tiers:
            continue
        findings.append((name, "a per-run slice no job outside the release tier "
                         "runs, so an ordinary CI run never runs it%s"
                         % "".join(
                             ["; only the release tier does"
                              if "release" in tiers else "",
                              "; a job whose condition cannot be proved runs it "
                              "(see that job's own finding)"
                              if "unproved" in tiers else ""])))
    return findings + [("%s (job)" % (job,), why) for job, why in got["problems"]]


def shard_matrix_drift(text):
    """[(subject, why)] for a sharded slice whose parts are not all run.

    A sweep slice may be split into `--shard I/N` cells only because the cells
    together still run every file - which holds only if, for each slice on each
    runner, the cells cover exactly 1..N. Cells are grouped by everything but
    the keys the shard is read from, so an `exclude` that drops one part on one
    runner is found even though every list still carries every value.
    """
    got = job_slices(text)
    if got["problem"] is not None:
        return [("ci.yml", got["problem"])]
    findings = []
    for job in got["jobs"]:
        groups = {}
        for run in job["runs"]:
            if run["shard"] is None:
                continue
            rest = tuple(sorted((k, v) for k, v in run["cell"].items()
                                if k not in run["shard_keys"]))
            subject = "%s (%s)" % (job["job"], ", ".join(
                ["%s=%s" % kv for kv in rest]
                + ["--only %s" % (",".join(run["slices"] or ["<per-run>"]),)]))
            spec = re.match(r"^([0-9]+)/([0-9]+)$", run["shard"])
            if spec is None:
                findings.append((subject, "a `--shard` of %r, a form this reader "
                                 "cannot resolve, so whether every part runs is "
                                 "unknown" % (run["shard"],)))
                continue
            groups.setdefault(subject, set()).add((int(spec.group(1)),
                                                   int(spec.group(2))))
        for subject, parts in sorted(groups.items()):
            totals = sorted(set(n for _i, n in parts))
            if len(totals) != 1:
                findings.append((subject, "its cells split it into different "
                                 "totals %r, so no one part list covers it"
                                 % (totals,)))
                continue
            total = totals[0]
            have = set(i for i, _n in parts)
            want = set(range(1, total + 1))
            if have - want:
                findings.append((subject, "asks for part(s) %s of %d, which do "
                                 "not exist" % (sorted(have - want), total)))
            if want - have:
                findings.append((subject, "runs parts %s of %d, so part(s) %s "
                                 "never run" % (sorted(have), total,
                                                sorted(want - have))))
    return findings


# --- the windows code-page leg: its selection per run, the whole tree on release ---
# The windows sweep under a legacy code page costs as much as the plain windows
# sweep, and on a windows runner it adds only the pin itself - a child's pipe there
# is already that code page. So a per-run run sweeps it over the suites the pass is
# about (`sweep-selftests.py --encoding-subjects`, which derives them) and a
# release-tier run sweeps the whole tree under it. Both halves fail silently in the
# other direction: a per-run cell sweeping the whole tree is complete, only slow,
# and a release tier left with the selection is green over every suite it dropped.
# What a slice sweeps is read off the command `verify.sh --list` prints for it, and
# which tier a cell runs on off `job_slices`, so the rule holds the runner's half
# and the workflow's half at once. Linux cells are not asked: the stress leg sweeps
# the whole tree with the codec pinned on every run.
_ENCODING_FAMILY = "windows"


def encoding_sweep_shape(commands):
    """`subjects`, `whole`, or None: what a slice's printed `commands` sweep
    under `--encoding` - its selection, the whole tree, or no such sweep."""
    for command in commands:
        words = command.split()
        if (any(w.endswith("sweep-selftests.py") for w in words)
                and "--encoding" in words):
            return "subjects" if "--encoding-subjects" in words else "whole"
    return None


def _family(job, run):
    """The runner a run's cell lands on: its matrix `os`, else its job's
    `runs-on`."""
    return str(run["cell"].get("os") or job.get("runs_on") or "")


def encoding_leg_drift(text, listed):
    """[(subject, why)] when a per-run windows cell sweeps the whole tree under
    `--encoding`, or no windows cell a release-tier run starts does.

    `listed` is the parsed `verify.sh --list`; a slice's shape is
    `encoding_sweep_shape` over its printed commands."""
    got = job_slices(text)
    if got["problem"] is not None:
        return [("ci.yml", got["problem"])]
    every = [n for n in listed["order"] if listed["tiers"][n] == "per-run"]
    per_run_whole, release_whole = set(), False
    for job in got["jobs"]:
        for run in job["runs"]:
            if not _family(job, run).startswith(_ENCODING_FAMILY):
                continue
            for name in (every if run["slices"] is None else run["slices"]):
                if encoding_sweep_shape(listed["commands"].get(name, [])) \
                        != "whole":
                    continue
                if "per-run" in run["tiers"]:
                    per_run_whole.add((name, job["job"]))
                if "release" in run["tiers"]:
                    release_whole = True
    findings = [("%s %s" % (_ENCODING_FAMILY, name),
                 "a %s cell of job %s that a per-run run starts sweeps the whole "
                 "tree under --encoding, so every run pays for the leg the "
                 "release tier exists to carry; per run it sweeps the suites "
                 "the pass is about (--encoding-subjects)"
                 % (_ENCODING_FAMILY, job))
                for name, job in sorted(per_run_whole)]
    if not release_whole:
        findings.append(("%s code-page leg" % (_ENCODING_FAMILY,),
                         "no %s cell a release-tier run starts sweeps the whole "
                         "tree under --encoding, so the release tier has "
                         "dropped every suite the per-run selection leaves out"
                         % (_ENCODING_FAMILY,)))
    return findings


# --- the oldest interpreter the plugin supports, exercised -------------------------
# The plugin publishes support for the version `vermin -t=X.Y-` pins, and vermin reads
# syntax and the stdlib surface, not behaviour: argparse before 3.12 refusing an
# optional positional after an option parses everywhere vermin looks and broke every
# `submit` on the versions in between. Only running the sweep on that interpreter sees
# a difference like that, so the claim "supported from X.Y" needs a cell whose
# interpreter IS X.Y - read from the same vermin line that makes the claim, so moving
# one without the other is named. A floor that cannot be read, a runner with no floor
# slice and a workflow with no cell for it each report: none of them may read as "the
# floor is covered".
FLOOR_SLICE = "selftests-floor"
_FLOOR_TARGET = re.compile(r"\bvermin\b[^\n]*?\s-t=([0-9]+\.[0-9]+)-")
_SETUP_MATRIX_PYTHON = re.compile(
    r"python-version:\s*\$\{\{\s*matrix\.python\b")


def claimed_floor(listed):
    """The `X.Y` that `vermin -t=X.Y-` pins in `verify.sh --list`, or None when no
    printed command names one, or two name different ones."""
    found = set(got.group(1)
                for cmds in listed["commands"].values() for cmd in cmds
                for got in [_FLOOR_TARGET.search(cmd)] if got)
    return found.pop() if len(found) == 1 else None


def floor_leg_drift(text, listed):
    """[(subject, why)] when no per-run cell sweeps the tree on the interpreter the
    plugin claims as its floor.

    The claim is `claimed_floor`; the cell is every run of the `FLOOR_SLICE` slice
    a per-run run starts. Each such cell must carry a `python` key equal to the
    floor, and its job's setup-python must read that key - a cell whose key nothing
    reads runs the version every other cell runs."""
    floor = claimed_floor(listed)
    if floor is None:
        return [("floor", "no single `vermin -t=X.Y-` in `verify.sh --list` names "
                 "the floor, so which interpreter the floor leg must run is "
                 "unknown")]
    if listed["tiers"].get(FLOOR_SLICE) != "per-run":
        return [(FLOOR_SLICE, "`verify.sh --list` prints no per-run slice of this "
                 "name, so nothing sweeps the tree on the %s the plugin "
                 "publishes support for" % (floor,))]
    got = job_slices(text)
    if got["problem"] is not None:
        return [("ci.yml", got["problem"])]
    every = [n for n in listed["order"] if listed["tiers"][n] == "per-run"]
    bodies = dict((job, "\n".join(lines)) for job, lines in _workflow_jobs(text))
    findings, cells = [], 0
    for job in got["jobs"]:
        for run in job["runs"]:
            names = every if run["slices"] is None else run["slices"]
            if FLOOR_SLICE not in names or "per-run" not in run["tiers"]:
                continue
            cells += 1
            python = run["cell"].get("python")
            if python != floor:
                findings.append((
                    "%s (%s)" % (job["job"], FLOOR_SLICE),
                    "a cell sweeping the floor slice sets python %r, but the "
                    "plugin publishes support for %s" % (python, floor)))
            elif not _SETUP_MATRIX_PYTHON.search(bodies.get(job["job"], "")):
                findings.append((
                    "%s (%s)" % (job["job"], FLOOR_SLICE),
                    "its cells name python %s, but the job's setup-python does "
                    "not read `matrix.python`, so they run the version every "
                    "other cell runs" % (floor,)))
    if not cells:
        findings.append((FLOOR_SLICE, "no job a per-run run starts runs it, so "
                         "the %s the plugin publishes support for is never "
                         "exercised" % (floor,)))
    return sorted(set(findings))


# --- how many jobs one run asks GitHub for at once --------------------------------
# GitHub runs at most JOB_CAP of an account's jobs at once and holds the rest until a
# running job finishes, so a run asking for more waits on its own jobs - and the
# windows sweep cells, the critical path, are the ones that end up held. Basis: GitHub
# documents twenty concurrent jobs for the Free plan, and ci.yml's comment above the
# lint job records the measurement on this account (release-tier runs of twenty-two
# jobs, exactly two of which started only when an earlier job finished). The cap is
# the ACCOUNT's, so two runs at once share it; this counts one run, which is the
# least a run can ask for, not a promise that nothing waits.
JOB_CAP = 20
_RUN_TIERS = ("per-run", "release")


def _job_needs(keys):
    """([job, ...], problem) for a job's `needs`: a scalar or a `[a, b]` flow
    list. The block form reads as an empty value here, so it is a problem,
    never a job that needs nothing."""
    if "needs" not in keys:
        return [], None
    value = keys["needs"].strip()
    if value.startswith("[") and value.endswith("]"):
        value = value[1:-1]
    names = [v.strip().strip("'\"") for v in value.split(",") if v.strip()]
    if not names:
        return [], ("its `needs` is in a form this reader does not resolve (a "
                    "block list?), so which jobs it waits for is unknown")
    return names, None


def _ancestors(needs):
    """{job: set of every job it waits for, directly or through another}."""
    out = {}
    for job in needs:
        seen, todo = set(), list(needs[job])
        while todo:
            name = todo.pop()
            if name not in seen:
                seen.add(name)
                todo.extend(needs.get(name, ()))
        out[job] = seen
    return out


def concurrent_jobs(text):
    """{"tiers": {tier: {"count", "jobs", "alone"}}, "problems", "problem"}.

    Per tier, the jobs one run starts: each job's matrix cells after `exclude`
    and `include` (`_matrix_cells`; a job with no matrix is one), on the tiers
    its `if:` reaches (`_if_tier`; a condition that cannot be proved is counted
    on both, since it may run). A job every other job of its tier waits for or
    is waited for by - through `needs`, directly or not - runs ALONE, never
    beside another, so it is in `alone` and not in `count`. Every other job is
    counted as running at once: a `needs` chain that keeps two of them apart is
    an over-count here, never an under-count, so a tier this reports over the
    cap may in fact fit - and one it reports under the cap does. A job whose
    matrix or `needs` cannot be read is a `problems` row, not a job left out.
    """
    jobs = _workflow_jobs(text)
    if not jobs:
        return {"tiers": {}, "problems": [],
                "problem": "no top-level `jobs:` block, so no job could be counted"}
    cells, tiers, needs, problems = {}, {}, {}, []
    for job, lines in jobs:
        keys = _job_keys(lines)
        tier, _why = _if_tier(keys.get("if", ""))
        tiers[job] = _RUN_TIERS if tier in (None, "per-run") else ("release",)
        names, why = _job_needs(keys)
        if why is not None:
            problems.append((job, why))
        unknown = [n for n in names if n not in dict(jobs)]
        if unknown:
            problems.append((job, "its `needs` names %s, which no job of the "
                             "workflow is" % (", ".join(unknown),)))
        needs[job] = [n for n in names if n not in unknown]
        matrix = _matrix_cells(lines)
        if matrix["problem"] is not None:
            problems.append((job, "%s, so how many jobs it starts is unknown"
                             % (matrix["problem"],)))
        cells[job] = len(matrix["cells"])
    above = _ancestors(needs)
    out = {}
    for tier in _RUN_TIERS:
        on = [job for job, _lines in jobs if tier in tiers[job]]
        alone = [job for job in on
                 if all(job in above[other] or other in above[job]
                        for other in on if other != job)]
        counted = [(job, cells[job]) for job in on if job not in alone]
        out[tier] = {"count": sum(n for _j, n in counted), "jobs": counted,
                     "alone": alone}
    return {"tiers": out, "problems": problems, "problem": None}


def job_cap_drift(text, cap=JOB_CAP):
    """[(subject, why)] for a tier whose run starts more than `cap` jobs at
    once (`concurrent_jobs`), and for every job that could not be counted."""
    got = concurrent_jobs(text)
    if got["problem"] is not None:
        return [("ci.yml", got["problem"])]
    findings = []
    for tier in _RUN_TIERS:
        row = got["tiers"][tier]
        if row["count"] <= cap:
            continue
        findings.append((
            "%s tier" % (tier,),
            "a %s run starts %d jobs at once (%s), over the cap of %d GitHub "
            "runs at once, so %d wait for a running job to finish%s"
            % (tier, row["count"],
               ", ".join("%s: %d" % jn for jn in row["jobs"]), cap,
               row["count"] - cap,
               "; %s run alone first" % (", ".join(row["alone"]),)
               if row["alone"] else "")))
    return findings + [("%s (job)" % (job,), why) for job, why in got["problems"]]


# THE MANIFEST-VALIDATION WORK, each piece found by a word its command or label
# carries in `verify.sh --list` rather than by a slice's name, so moving a piece
# into a slice of its own changes what is read and not whether it is read. A
# piece the runner's list no longer carries maps to no slice, which the case
# reading this reports rather than passing over.
MANIFEST_WORK = (("validator", "validate-manifest.py"),
                 ("sharded layout", "sharded_layout_intact"),
                 ("doctor", "audit-doctor.py"),
                 ("report smoke", "status_gate_and_render"),
                 ("rendered artifacts", "check-rendered-artifacts.py"))


def manifest_work_slices(listed):
    """[(piece, [slice, ...])] in MANIFEST_WORK's order - the slices of a parsed
    `verify.sh --list` whose printed commands run each piece; [] for a piece
    no slice runs."""
    return [(piece, [name for name in listed["order"]
                     if any(word in c for c in listed["commands"][name])])
            for piece, word in MANIFEST_WORK]


def per_run_named(text, listed_tiers):
    """{slice: [job, ...]} for every slice a per-run job of the workflow runs -
    a call with no `--only` runs every per-run slice `listed_tiers` holds - or
    None when the workflow's jobs could not be read."""
    got = job_slices(text)
    if got["problem"] is not None:
        return None
    every = sorted(n for n, t in listed_tiers.items() if t == "per-run")
    named = {}
    for job in got["jobs"]:
        for run in job["runs"]:
            if "per-run" not in run["tiers"]:
                continue
            for name in (every if run["slices"] is None else run["slices"]):
                named.setdefault(name, set()).add(job["job"])
    return dict((n, sorted(j)) for n, j in named.items())


def family_shard_parts(text, family):
    """{slice: sorted [(part, total)]} for the sharded runs of the matrix cells
    whose `os` starts with `family`, or None when the workflow's jobs could not
    be read. A cell with no `os` belongs to no family."""
    got = job_slices(text)
    if got["problem"] is not None:
        return None
    parts = {}
    for job in got["jobs"]:
        for run in job["runs"]:
            if run["shard"] is None or not str(run["cell"].get("os", "")
                                               ).startswith(family):
                continue
            spec = re.match(r"^([0-9]+)/([0-9]+)$", run["shard"])
            key = (int(spec.group(1)), int(spec.group(2))) if spec else run["shard"]
            for name in (run["slices"] or ["<per-run>"]):
                parts.setdefault(name, set()).add(key)
    return dict((n, sorted(p, key=str)) for n, p in parts.items())


def render_slices(listed, text, stream=None):
    """`--list`: each slice the runner lists, its tier, and the jobs that run it.
    Returns the number of slices printed."""
    out = stream if stream is not None else sys.stdout
    got = job_slices(text)
    runs = {}
    for job in got["jobs"]:
        for run in job["runs"]:
            for name in (run["slices"] or []):
                runs.setdefault(name, set()).add(job["job"])
    for name in listed["order"]:
        out.write("  %-18s %-8s %s\n" % (name, listed["tiers"][name],
                                         ", ".join(sorted(runs.get(name, ())))
                                         or "(no job)"))
    return len(listed["order"])


# --- who audits an exemption's REASON ------------------------------------------
# Asked for the tree rather than for one table: every exemption carrying a reason
# must name the instrument that reads it, or say why it can have none.
#
# THE DERIVATION IS BY SHAPE, and the shape cannot tell an exemption from a help
# table - `FIELD_HELP`, `PRESETS` and `VERDICT_HELP` are all `{subject: sentence}`
# and excuse nothing. That is the same first-filter problem `prove-gates` has with
# lint names, and this is its answer: derive everything the shape reaches, and let
# a table declare itself out in a row that is itself checked. A classification made
# once by hand and then enforced is worth more than a cleverer rule that is wrong
# about the next table somebody adds.
_EXEMPTION_ROOTS = ("plugins/audit/scripts", "plugins/audit/hooks", "tools")

# WHO AUDITS EACH TABLE, and the value NAMES A FUNCTION this tree defines - checked,
# so a row cannot outlive the instrument it points at. That check is what stops this
# becoming the thing `NOT_A_GATE`'s own rule forbids: a row that silences something
# and can never be wrong.
#
# TWO STRENGTHS, SPELLED APART, because collapsing them would make this table assert
# more than it can show:
#
#   `reason` — the SENTENCE is compared against the world, and each such instrument
#     cost a defect to build: `prohibition_drift`, for one, asks the document
#     whether the rule an excuse stands against is still stated.
#   `live`  — the SUBJECT is checked to still be there, so a row that excuses nothing
#     is reported. Weaker, and it is the half both earlier fixes ultimately needed:
#     a row survives its subject long before its sentence stops being true.
#
# A table with neither is a finding, which is the whole point of deriving them.
AUDITED_EXEMPTIONS = {
    # `schema_coverage()` reports an exemption naming a field the schema dropped; it
    # does not read the sentence, so this is the weaker of the two strengths.
    "SCHEMA_EXEMPTIONS": ("live", "schema_coverage"),
    "NOT_A_GATE": ("live", "coverage"),
    "PLUGIN_OWNED_IN_CLAUDE": ("live", "tests/test_commit_task_work.py ctw-at9"),
    # The real tools the browser install's shell may reach: `bp8` reports an entry no
    # step's script names any longer, or one a stub serves too; the sentence beside
    # each entry is not compared against anything.
    "ALLOWED_TOOLS": ("live", "tools/check-browser-install.py bp8"),
    # The builtins that install's shell keeps; every other is disabled before a
    # step's first line. `bp9` reports an entry no step the check runs calls any
    # longer, or one a stub or a tool serves too; the sentence beside each entry is
    # not compared against anything.
    "BUILTINS": ("live", "tools/check-browser-install.py bp9"),
    # The keys of a ledger row the plan's record does not carry: `rs2` reports an
    # entry naming a key `row_for` cannot write, so a row outliving its key is red;
    # the sentence beside each entry is not compared against anything.
    "RECORD_NOT_CARRIED": ("live", "tests/test__evidence_io.py rs2"),
    "ALLOW_EXEMPT": ("live", "prove"),
    "PROSE_SCAN_EXEMPT": ("live", "prose_number_claims"),
    "CITATION_SCAN_EXEMPT": ("live", "register_citation_violations"),
    "STEP_POINTER_SCAN_EXEMPT": ("live", "step_pointer_violations"),
    # `h4f` asks each row whether its hook still stops short of the floor.
    "BELOW_FLOOR": ("live", "tools/bench-hooks.py h4f"),
    # The prohibitions this repo states and does NOT enforce. `check-prohibitions`
    # reads each row's reason for length and asks the document whether the rule it
    # excuses is still stated - so the table cannot go stale quietly, and a rule
    # that gains a hook has to leave it.
    "ADVISORY": ("reason", "prohibition_drift"),
    # The sections of `orchestrator.md` that carry no anchor, each with why. The
    # document was once measured at one anchored sentence in fourteen sections, so
    # what this table has to stop is the honest subset quietly becoming the whole file
    # again: a section that GAINS an anchor must leave here, and a reason a reader
    # cannot disagree with is not a reason.
    "UNANCHORED_SECTIONS": ("reason", "claim_drift"),
    "CONTRAST_EXEMPTIONS": ("live", "contrast_exemption_problems"),
    "BASELINE": ("live", "dead_baseline"),
    "KNOWN_CONFIG_MIRRORS": ("reason", "config_read_violations"),
    "TOOL_FIXTURE_BASENAMES": ("live", "tool_basename_drift"),
    # The hook scopes that read the project's plan on purpose. The lint that
    # reads the table reports a row naming no finding as stale, and a row with
    # no reason excuses nothing.
    "HOOK_TREE_EXEMPT": ("live", "hook_tree_violations"),
    # The sites allowed to replace a state file themselves. The lint that reads
    # the table reports a row whose function no longer replaces anything, and a
    # row whose reason is short enough to be a label; it does not judge whether
    # the sentence is true, so this is the weaker of the two strengths.
    "STATE_WRITERS": ("live", "state_write_violations"),
    # The functions that call a plan save, each with the case showing it reads the
    # plan behind the index lock. The lint that reads the table reports a caller no
    # row names, a row naming no caller, and a row whose case is gone from its
    # suite; whether the sentence is true it does not judge, so this is the weaker
    # of the two strengths.
    "PLAN_WRITERS": ("live", "plan_writer_violations"),
    # Every other function that decides a path it writes, each saying WHAT it
    # writes. The same lint reports a writer no table classifies and a row naming
    # no such function; that the file named is not a plan file is the sentence's
    # claim and not judged, so this too is the weaker strength.
    "OTHER_WRITERS": ("live", "plan_writer_violations"),
    # The sites allowed to write JSON without the machine-path scrub. The lint
    # reports a reach of the raw writer from a site no row names, and a row whose
    # site no longer reaches it; whether its reason is true it does not judge.
    "RAW_JSON_WRITERS": ("live", "raw_json_writer_violations"),
    # `git_path_base_violations` reports a git listing site that neither routes
    # through the path pair nor has a row here, a row whose function no longer makes
    # a listing call, and a row with a blank reason; whether a reason is true it does
    # not judge.
    "GIT_PATH_BASE_EXEMPT": ("live", "git_path_base_violations"),
    # `unquoted_git_listing_violations()` reports a row whose function builds no
    # listing without `-z` any more, and a blank reason; the sentence itself is
    # not compared against anything.
    "GIT_LISTING_EXEMPT": ("live", "unquoted_git_listing_violations"),
    # ...and the two whose instrument is a CASE rather than a function. This tree's
    # suites lint other files' source, so an auditor living in one is not a lesser
    # auditor - `r2` is the strongest row in this table, refusing a NEW debt and a
    # RETIRED one alike so the list may only shrink and only deliberately.
    "KNOWN_LAYER_DEBT": ("reason", "tests/test__deps.py r2"),
    # What the sweep leaves out of the checkout's own `.claude/` it watches. `cw5`
    # builds a `.claude/` holding every kind of entry and asks which survive the
    # snapshot, naming the left-out ones, so a row whose subject stopped being
    # left out is reported; whether its sentence is still true of a live session
    # it does not judge, so this is the weaker of the two strengths.
    "CLAUDE_UNWATCHED": ("live", "tools/sweep-selftests.py cw5"),
    # ...and what it leaves out of `state/` by name. `cw10` drives every row with
    # the example it carries - skipped - and the same name with a character put
    # in at its head or on its tail - not skipped - so a dead row, and a row
    # loosened at its anchor or its ending, are both reported; a row loosened
    # only in its middle is not. `cw10b` formats each writer's constant and asks
    # the table to skip it, but whether a row's sentence is true of a live
    # session neither judges, so this is the weaker strength too.
    "CLAUDE_LIVE_WRITES": ("live", "tools/sweep-selftests.py cw10"),
    # ...and what it excuses of the drive's writes for a run the drive launched.
    # `cw10e` drives every row with its example under the drive's own subjects -
    # excused - under none or another phase's - not excused - and a removal -
    # never excused; `cw10b` formats each writer's constant. Whether a row's
    # sentence is true of a live drive neither judges, so the weaker strength.
    "CLAUDE_DRIVE_WRITES": ("live", "tools/sweep-selftests.py cw10e"),
    "EXCLUDED": ("live", "tests/test__refs.py t2"),
    # The suites whose own cases walk every script's source: `af27c` reports a row
    # whose suite file is gone or no longer defines the walk it names; the sentence
    # beside each entry is not compared against anything.
    "SCRIPT_WALKERS": ("live", "tests/test__affected_tests.py af27c"),
}

# ...and the tables the shape reaches that excuse nothing. `{subject: sentence}` is
# how this tree writes help text, remedies and message fragments too, and no rule
# that reads only the shape can tell those from an excuse - which is why the
# classification is made once by hand and then enforced, rather than guessed at
# every run. Each row says WHY, because a row that silences nothing can never be
# wrong and would sit here for ever.
NOT_AN_EXEMPTION = {
    "COMPOSITION_HELP": "panel help text: what each composition lever means, shown "
                        "in the drawer beside the control it describes",
    "FIELD_HELP": "panel help text for the config fields, same drawer",
    "FIELD_LIMIT": "what each identity field of a tree stamp can and cannot "
                   "establish, printed beside the field on the way in and on the "
                   "way out - the opposite of an exemption: every row NARROWS "
                   "what the stamp is allowed to claim rather than excusing "
                   "anything from a rule",
    "PRESETS": "theme presets - a named palette per preset, not an excuse",
    "OWNER_REMEDIES": "what the owner does instead of a merge for an owner-evidence "
                      "row the other branch holds, printed in the refusal - an "
                      "instruction per writer, not an excuse from any rule",
    "CACHE_KEYS": "the key expression each cache path of the browser install must "
                  "be stored under - a value a case requires, not an excuse",
    "_SYSDEPS_ENV": "the env the browser install's `sysdeps` step must read from "
                    "the `pins` step's outputs - a value a case requires, not an "
                    "excuse",
    "VERDICT_HELP": "what each invariant verdict means, printed beside it",
    "_SH_SELF_DIR_SHAPES": "a RULE table, and the opposite of an exemption: each "
                           "row is a way a shell script may NOT read its own "
                           "directory, with the sentence the lint prints to "
                           "say why - a row adds a refusal rather than "
                           "excusing anything",
    "_EVAL_SHAPE":"the two spellings of an inline eval, used to name the form the "
                   "operator actually typed in a refusal",
    "_UNENCODED": "a RULE table, and the opposite of an exemption: each row is a "
                  "shape of text I/O that may NOT leave its encoding unnamed, "
                  "with the sentence `text_encoding_violations` prints to say "
                  "what to pass instead - a row adds a refusal rather than "
                  "excusing a site",
    "_FILE_REFUSALS": "a RULE table, and the opposite of an exemption: each row is "
                      "a prefix a `--files` entry may NOT open with, and the "
                      "sentence beside it is the clause the refusal prints to say "
                      "why that string is not a repository-relative path - so a row "
                      "adds a string the verb rejects rather than excusing one from "
                      "a check",
    "_TEV_WHY": "the report's explanation of a testEvidence state, rendered to a "
                "reader rather than excusing anything",
    "_TEV_GAP_WHY": "the same, for the states where a pointer resolves to nothing - "
                    "read by a person looking at a report, excusing no rule",
    "SYNTHETIC": "the wordings a synthetic PII verdict is printed with, so an empty "
                 "run cannot read as a clean one",
    "FINDINGS": "what each release-publication finding means, printed with it",
    "REFUSALS": "what each question a release check could not put means, printed "
                "with it so a refusal cannot read as a clean run",
    "STOP_KINDS": "the closed vocabulary a drive stop declares its kind from, "
                  "each kind with its definition - every row narrows what a "
                  "stop may be, and none excuses a stop from a rule",
    "WITHHELD_WHY": "refusal wording, and the opposite of an exemption: each row is "
                    "the clause printed to say why an answer of a refused commit "
                    "is withheld - a row adds a refusal rather than excusing a "
                    "check",
    "_ALWAYS": "a RULE table, and the opposite of an exemption: every row is a "
               "history rewrite this hook always refuses, with the why it prints",
    "LIST_ANCHORS": "a RULE table too, and the opposite of an exemption twice over: "
                    "each row DERIVES a vocabulary from the enum that owns it and "
                    "requires a section of `orchestrator.md` to name every member, "
                    "in both directions - so a row adds a thing the document must "
                    "do rather than excusing it from one, and the reason on each "
                    "row says which enum is the authority",
    "PROJECT_BASES": "a RULE table, and the opposite of an exemption twice over: "
                     "the rows ARE the order a manifest writer resolves its "
                     "project root in, and each sentence is the clause the "
                     "command PRINTS to say which row won - so a row obliges a "
                     "verb to explain itself rather than excusing it from a "
                     "check, and a row nothing can resolve to is a red case "
                     "rather than a quiet excuse",
    "_EMPTY_RECORDS": "the append-only records the gates leave behind, each with "
                      "the sentence the doctor prints when one holds nothing - the "
                      "opposite of an exemption: a row makes the command say WHICH "
                      "of two facts an empty file is, where the row's absence "
                      "would leave the silence reading as good news",
    "_PANEL_FILES": "the panel's own local files, with the remedy the doctor prints "
                    "when one is tracked - subjects of a check, not excuses from it",
    "CLAUDE_IGNORE_LINES": "every line the plugin writes into `.claude/.gitignore`, "
                           "each with the writer that owns it and the comment that "
                           "explains it in the file - the rows the ignore file's "
                           "commit check recognises, not an excuse from any rule",
    "OWED_REASON": "what the tests.add migration prints about an entry it will "
                   "NOT rewrite, one sentence per reason it refused - the "
                   "opposite of an exemption: a row is why a repair was declined "
                   "and what the human has to decide, so a verdict with no row "
                   "would say less rather than escape a rule",
    "_JOURNAL_WARNING_CLASSES": "the repair text the doctor prints for each class "
                                "of journal warning, and the opposite of an "
                                "exemption: a class with no row gets a POINTER and "
                                "no cause rather than borrowing another class's "
                                "sentence, which is a defect this repairs - so a "
                                "row makes the check say more, never less",
    "CLASS_MEANING": "what each content class of a recorded session's cost means, "
                     "printed beside the class's figures - a legend for a reader, "
                     "excusing nothing from any rule",
    "_BASIS_WORDS": "what each basis of a usage figure is, in the words the "
                    "panel's usage tab prints beside a person's figure - labels "
                    "served in the payload for a reader, excusing nothing from "
                    "any rule",
    "_PROJECT_TABLE_NAMES": "the two project price-table sources (the plan's "
                            "manifest, the project's config) with the words a "
                            "cost basis prints to name which one priced a figure "
                            "- a label for a reader, excusing nothing from any "
                            "rule",
    "CANNOT_CHANGES": "the one change that would make a red-first proof possible, "
                      "printed beside the could-not-prove branch that refused it - "
                      "the opposite of an exemption: a branch with no row would "
                      "print less of a remedy, and no row excuses a check",
}

# The reason has to be a SENTENCE. A one-word value is a label - `{"P1": "done"}` -
# and a table of labels is data rather than a set of excuses somebody has to stand
# behind. Measured against the real tables: the shortest live reason is well over
# this, and the shortest help-table value is too, so this separates data from prose
# and NOT exemptions from help.
_REASON_MIN = 30


def _module_sentences(tree):
    """`{name: text}` for every module-level `NAME = "a long enough sentence"`.

    A REASON MAY BE SHARED, and until `guard-history-rewrite.py`'s rework nothing
    here could see one that was. It names its refusal sentences once and
    reads each from TWO places - the regex fallback table and the tokenized arm -
    so duplicating the text would be the defect this repository names most often.
    The cost was silent: `_reason_table_names` matched only literal values, so the
    day those sentences moved into constants `_ALWAYS` stopped being a reason table
    and dropped out of the exemption audit with nothing to say so. A blind spot that
    swallows a table is worse than a table that fails loudly, which is why this
    resolves the name rather than asking the hook to repeat itself.
    """
    found = {}
    for node in tree.body:
        if not isinstance(node, ast.Assign) or len(node.targets) != 1:
            continue
        target = node.targets[0]
        if not isinstance(target, ast.Name):
            continue
        value = node.value
        if isinstance(value, ast.Constant) and isinstance(value.value, str):
            found[target.id] = value.value
    return found


def _sentence_text(node, shared):
    """The string a table's sentence slot holds, or None when it is not one.

    A literal, or a module constant resolved through `shared`. None rather than ""
    on purpose: an empty string and "this slot is not a sentence" are different
    answers, and a caller comparing against `_REASON_MIN` would fold them together.
    """
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.Name):
        return shared.get(node.id)
    return None


def _reason_table_names(source):
    """Every module constant in `source` shaped `{subject: sentence}`.

    Both spellings the tree uses: a dict, and a tuple/list of pairs whose LAST
    element is the sentence. Read from the AST, so a name assembled at runtime or
    mentioned in a comment is not one. A sentence may also be a module constant
    rather than a literal - see `_module_sentences` for why that had to be read.
    """
    out = []
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return out
    shared = _module_sentences(tree)
    for node in tree.body:
        if not isinstance(node, ast.Assign) or len(node.targets) != 1:
            continue
        target = node.targets[0]
        if not isinstance(target, ast.Name):
            continue
        name = target.id
        if not (name.isupper() or name.lstrip("_").isupper()):
            continue
        value = node.value
        sentences = []
        if isinstance(value, ast.Dict) and value.values:
            sentences = list(value.values)
        elif isinstance(value, (ast.Tuple, ast.List)) and value.elts \
                and all(isinstance(e, (ast.Tuple, ast.List)) and e.elts
                        for e in value.elts):
            sentences = [e.elts[-1] for e in value.elts]
        if not sentences:
            continue
        texts = [_sentence_text(s, shared) for s in sentences]
        if all(t is not None and len(t) >= _REASON_MIN for t in texts):
            out.append(name)
    return out


def exemption_tables(repo=None):
    """`{name: path}` — every reason-carrying table this tree declares."""
    root = repo or REPO
    found = {}
    for sub in _EXEMPTION_ROOTS:
        base = os.path.join(root, sub.replace("/", os.sep))
        for dirpath, _dirs, files in os.walk(base):
            for fname in sorted(files):
                if not fname.endswith(".py"):
                    continue
                path = os.path.join(dirpath, fname)
                try:
                    with open(path, "r", encoding="utf-8") as fh:
                        text = fh.read()
                except (OSError, UnicodeDecodeError):
                    continue
                rel = os.path.relpath(path, root).replace(os.sep, "/")
                for name in _reason_table_names(text):
                    found.setdefault(name, rel)
    return found


def _instrument_missing(repo, who):
    """"" when the named auditor is really there, else why it is not.

    Two spellings, both falsifiable by renaming the thing they name: a bare word is
    a function and must be defined somewhere under the walked roots; `<path> <case>`
    is a suite case and the file must exist and carry that case id.
    """
    root = repo or REPO
    who = who.strip()
    if not who:
        return ("names no instrument, so the row asserts an audit nobody performs")
    if " " in who:
        rel, case = who.rsplit(" ", 1)
        path = os.path.join(root, rel.replace("/", os.sep))
        try:
            with open(path, "r", encoding="utf-8") as fh:
                text = fh.read()
        except (OSError, UnicodeDecodeError):
            return ("names a case in %s and that file cannot be read, so the audit "
                    "it claims cannot be happening" % (rel,))
        if ('"%s ' % (case,)) not in text and ("'%s " % (case,)) not in text:
            return ("names case %r in %s and no case by that id is there any more"
                    % (case, rel))
        return ""
    needle = "def %s(" % (who,)
    for sub in _EXEMPTION_ROOTS + ("tests",):
        base = os.path.join(root, sub.replace("/", os.sep))
        for dirpath, _dirs, files in os.walk(base):
            for fname in files:
                if not fname.endswith(".py"):
                    continue
                try:
                    with open(os.path.join(dirpath, fname), "r",
                              encoding="utf-8") as fh:
                        if needle in fh.read():
                            return ""
                except (OSError, UnicodeDecodeError):
                    continue
    return ("names %r as its auditor and nothing under the walked roots defines a "
            "function by that name - the row outlived its instrument" % (who,))


def exemption_audit_drift(repo=None, audited=None, not_exemptions=None):
    """[(name, problem)] — a reason-carrying table nobody audits, or a dead row.

    THE SAME PROBLEM, ASKED OF EVERY TABLE. Two defects were recorded before this
    existed and both had the same shape: a row whose SENTENCE had stopped being true
    while the row stayed
    green — `gen-demo-usage.py` behind "same throwaway demo tree" while CI diffed a
    committed ledger, and `meta.branch` behind "REVISIT when the panel grows a card"
    for releases after the panel grew one. Each was fixed with its own instrument.
    What was missing is the rule that every such table HAS one.

    BOTH DIRECTIONS, for `NOT_A_GATE`'s reason: a table added later must not opt out
    by being forgotten, and a row must not outlive the table it classifies. A row
    that silences nothing can never be wrong, which is the shape this refuses.
    """
    audited = AUDITED_EXEMPTIONS if audited is None else audited
    not_exemptions = (NOT_AN_EXEMPTION if not_exemptions is None
                      else not_exemptions)
    found = exemption_tables(repo)
    # THE CLASSIFICATION IS NOT ITSELF CLASSIFIED, and saying so is cheaper than the
    # regress. Both tables below are `{subject: sentence}` and the derivation reaches
    # them, so without this the rule would demand a row about itself - and the row
    # about the row after that. They are audited by THIS function, which checks every
    # subject is still derived and every reason is a sentence; a classification whose
    # own rows rot is what `exemption_audit_drift` reports on its next run.
    for own in ("AUDITED_EXEMPTIONS", "NOT_AN_EXEMPTION"):
        found.pop(own, None)
    out = []
    for name in sorted(found):
        if name in audited and name in not_exemptions:
            out.append((name, "is classified twice - it cannot both carry excuses "
                              "somebody audits and excuse nothing"))
        elif name not in audited and name not in not_exemptions:
            out.append((name, "carries a reason per entry and nothing says who "
                              "reads it: add it to AUDITED_EXEMPTIONS naming the "
                              "instrument, or to NOT_AN_EXEMPTION saying why it "
                              "excuses nothing (found in %s)" % (found[name],)))
    for name in sorted(set(audited) | set(not_exemptions)):
        if name not in found:
            out.append((name, "is classified here and no reason-carrying table by "
                              "that name exists any more - the row outlived its "
                              "subject"))
    # ...and the instrument each row names must EXIST. Without this the table would
    # be the shape `NOT_A_GATE` forbids: a row that silences a finding and can never
    # itself be wrong. Two spellings, because an auditor here legitimately lives in
    # either place - a function, or a case in a suite that lints another file's
    # source, which is how half this tree's rules are written.
    for name, row in sorted(audited.items()):
        if name not in found:
            continue
        strength, who = (row if isinstance(row, tuple) else ("live", row))
        if strength not in ("reason", "live"):
            out.append((name, "claims an unknown strength %r - a row says whether "
                              "the SENTENCE is audited or only the subject's "
                              "liveness, and those are different promises"
                        % (strength,)))
        gone = _instrument_missing(repo, str(who))
        if gone:
            out.append((name, gone))
    for name, why in sorted(not_exemptions.items()):
        if name in found and len(str(why).strip()) < _REASON_MIN:
            out.append((name, "is excused from the rule with a label rather than a "
                              "reason a reader can disagree with"))
    return out


def failmode_table_verdict(repo=None):
    """`failmode_table_drift()` as a finding list, with an unreadable tree AS a finding.

    `parity()` renders one verdict, and a rule whose "could not ask" arm arrived
    there as an empty list would be the exact shape the rest of this file exists to
    refuse. So the problem is raised to a finding HERE rather than inside the rule,
    where a case still needs the two told apart.
    """
    got = failmode_table_drift(repo)
    if got["problem"] is not None:
        return [("fail-mode wiring", got["problem"])]
    return got["findings"]


# --- every CI job carries a time bound -------------------------------------------
# A job with no `timeout-minutes` gets GitHub's default of six hours, and a gate
# that hangs spends all of it: the run ends "cancelled", naming no step, and the
# head it was testing waits that long for any verdict at all. A bound is a key on
# the job, so whether one is there is a fact this file can read off the workflow
# rather than a habit a reviewer has to remember. Only the JOB-level key counts: a
# step-level `timeout-minutes` bounds that one step and leaves the rest of the job
# at the default.
_JOB_TIMEOUT_KEY = "timeout-minutes"


def _key_line(line):
    """(indent, key, value) for a `key: value` line, or None for anything else -
    a blank, a comment, a list item, or a line inside a block scalar that does not
    read as a key."""
    stripped = line.strip()
    if not stripped or stripped.startswith("#") or stripped.startswith("-"):
        return None
    match = re.match(r"(\s*)([A-Za-z0-9_-]+):(?:\s+(.*?))?\s*$", line)
    if not match:
        return None
    value = (match.group(3) or "").split(" #")[0].strip()
    return len(match.group(1)), match.group(2), value


def untimed_jobs(text):
    """{"findings": [(job, why)], "jobs": n, "problem": str|None} for a workflow.

    A finding is a job under the top-level `jobs:` whose own keys carry no
    `timeout-minutes`, or carry one that is not a positive whole number of
    minutes (an expression is reported too: what it resolves to is not
    readable here). `jobs` counts the jobs read, so an empty finding list over
    zero jobs cannot pass for a clean workflow; a text with no `jobs:` block at
    all is a `problem`, not an empty verdict.

    Indentation is read, not assumed: the first job sets the depth of a job id,
    and each job's first key sets the depth of that job's own keys, so a key
    nested deeper - a step's `timeout-minutes` among them - is never taken for
    the job's.
    """
    lines = text.splitlines()
    start = None
    for i, line in enumerate(lines):
        if re.match(r"jobs:\s*(#.*)?$", line):
            start = i + 1
            break
    if start is None:
        return {"findings": [], "jobs": 0, "bounds": {}, "names": [],
                "problem": "no top-level `jobs:` block, so no job could be read"}
    jobs = []          # [(job id, {key: value} at that job's own depth)]
    job_depth = None
    key_depth = None
    for line in lines[start:]:
        if line.strip() and not line.startswith((" ", "\t", "#")):
            break                                   # the next top-level key
        got = _key_line(line)
        if got is None:
            continue
        indent, key, value = got
        if job_depth is None:
            job_depth = indent
        if indent == job_depth:
            jobs.append((key, {}))
            key_depth = None
            continue
        if not jobs or indent < job_depth:
            continue
        if key_depth is None:
            key_depth = indent
        if indent == key_depth:
            jobs[-1][1][key] = value
    findings = []
    bounds = {}
    for job, keys in jobs:
        if _JOB_TIMEOUT_KEY not in keys:
            findings.append((job, "no job-level %s, so a hang runs to GitHub's "
                                  "six-hour default" % _JOB_TIMEOUT_KEY))
            continue
        value = keys[_JOB_TIMEOUT_KEY]
        if not re.match(r"[0-9]+$", value) or int(value) <= 0:
            findings.append((job, "%s is %r, not a positive whole number of "
                                  "minutes this check can read"
                                  % (_JOB_TIMEOUT_KEY, value)))
            continue
        bounds[job] = int(value)
    if not jobs:
        return {"findings": [], "jobs": 0, "bounds": {}, "names": [],
                "problem": "the `jobs:` block names no job"}
    return {"findings": findings, "jobs": len(jobs), "bounds": bounds,
            "names": [job for job, _keys in jobs], "problem": None}


# --- ...and every bound is two to three times the longest run it was measured against
# A bound set by feel is either too tight - a slow runner fails a green job - or
# so loose it is the six hours again under another number. So the workflow
# carries, as comment lines, the longest finished run of each job over the runs
# its comment names, and each bound must be at least twice that and at most
# three times it. A job whose three times is under `BOUND_FLOOR_MINUTES` may
# sit at that floor: a sub-minute measurement samples none of the runner
# provisioning and package-install variance a bound still has to cover. The figures are
# written by whoever measured them (`gh run view` prints them; nothing here can
# ask GitHub, and a selftest that did would fail offline); what this holds is
# that the bound and the measurement written beside it agree, which is the claim
# the comment makes and the one that was once false by half.
_LONGEST_LINE = re.compile(
    r"^\s*#\s+longest\s+([A-Za-z0-9_-]+):\s+([0-9]+)m([0-9]{2})s\b", re.M)
BOUND_FACTOR = 2
BOUND_CEILING_FACTOR = 3
BOUND_FLOOR_MINUTES = 5

# --- ...or held up by the sweep's own deadline, declared and checked
# A job that runs the sweep cannot be bounded below the sweep's deadline plus the
# time its cell spends outside the sweep, or the runner kills the job before the
# sweep can name the file that hung (`tools/sweep-selftests.py` case tt5 holds
# that side). When the heaviest block's calibrated timeout sets that deadline, a
# job split into more parts runs well under a third of it, and three times its
# measured run no longer reaches the bound tt5 forces. So such a job may declare
# `# bound <job>: held by the sweep deadline (...)`, and its ceiling is then also
# the smallest whole minute M with SWEEP_DEADLINE + CI_SETUP_ALLOWANCE < M * 60 -
# both read out of the runner's source, never copied here - provided the job
# really runs a sweep by what `verify.sh --list` prints for its slices. A
# declaration none of that can be checked for is a finding and holds nothing up.
_BOUND_HELD_LINE = re.compile(
    r"^\s*#\s+bound\s+([A-Za-z0-9_-]+):\s+held by the sweep deadline\b", re.M)
SWEEP_REL = os.path.join("tools", "sweep-selftests.py")
_DEADLINE_NAMES = (("deadline", "SWEEP_DEADLINE"),
                   ("setup", "CI_SETUP_ALLOWANCE"))


def sweep_deadline_basis(repo=None):
    """{"deadline", "setup", "problem"}: the sweep's deadline and setup
    allowance in seconds, read as the whole-number literals the runner's source
    assigns them at module level - or both None and a `problem` saying why
    they could not be read. Read off the AST rather than imported, so the
    runner's import-time work is never this check's."""
    path = os.path.join(repo or REPO, SWEEP_REL)
    missing = {"deadline": None, "setup": None}
    try:
        with io.open(path, encoding="utf-8") as fh:
            tree = ast.parse(fh.read())
    except (IOError, OSError, UnicodeDecodeError, SyntaxError) as exc:
        return dict(missing, problem="%s could not be read: %s" % (SWEEP_REL, exc))
    found = {}
    for node in tree.body:
        if not (isinstance(node, ast.Assign) and len(node.targets) == 1
                and isinstance(node.targets[0], ast.Name)):
            continue
        found[node.targets[0].id] = node.value
    got = {}
    for key, name in _DEADLINE_NAMES:
        value = found.get(name)
        if not (isinstance(value, ast.Constant) and type(value.value) is int):
            return dict(missing, problem="%s assigns %s no whole-number literal "
                                         "at module level" % (SWEEP_REL, name))
        got[key] = value.value
    return dict(got, problem=None)


def deadline_ceiling_minutes(basis):
    """The smallest whole minute M with deadline + setup < M * 60."""
    return (basis["deadline"] + basis["setup"]) // 60 + 1


def sweep_running_jobs(text, listed):
    """The ids of the workflow's jobs with a run whose slices print a sweep of
    the tree in `listed` (the parsed `verify.sh --list`) - a call with no
    `--only` runs every per-run slice - or None when the jobs could not be
    read. The runner's own `--selftest` is not a sweep: the deadline does not
    bound it."""
    got = job_slices(text)
    if got["problem"] is not None:
        return None
    every = [n for n in listed["order"] if listed["tiers"][n] == "per-run"]

    def sweeps(name):
        for command in listed["commands"].get(name, []):
            words = command.split()
            if (any(w.endswith("sweep-selftests.py") for w in words)
                    and "--selftest" not in words):
                return True
        return False

    return set(job["job"] for job in got["jobs"] for run in job["runs"]
               if any(sweeps(n) for n in (every if run["slices"] is None
                                          else run["slices"])))


def _held_basis_problem(job, deadline, sweep_jobs):
    """Why `job`'s declared deadline basis cannot hold its bound up, or None."""
    if deadline is None:
        return "no sweep deadline was read to check it against"
    if deadline["problem"] is not None:
        return deadline["problem"]
    if sweep_jobs is None:
        return ("which jobs run the sweep could not be read off "
                "`verify.sh --list`")
    if job not in sweep_jobs:
        return "the job runs no sweep, so the sweep's deadline bounds nothing in it"
    return None


def job_bound_evidence(text, deadline=None, sweep_jobs=None):
    """[(job, why)] for every job whose bound is not backed by a `longest` line.

    A job with a readable bound needs exactly one `# longest <job>: <m>m<ss>s`
    line, and `timeout-minutes` must be at least BOUND_FACTOR times it and at
    most BOUND_CEILING_FACTOR times it, or `BOUND_FLOOR_MINUTES` when that is
    more, or - for a job carrying one `# bound <job>: held by the sweep
    deadline` line - `deadline_ceiling_minutes(deadline)` when that is more.
    `deadline` is `sweep_deadline_basis()`'s answer and `sweep_jobs` is
    `sweep_running_jobs()`'s; a declaration either cannot vouch for is a
    finding and raises no ceiling. A `longest` or `bound` line
    naming a job the workflow does not have is reported too: it is a
    measurement of nothing, and it would let a renamed job keep a figure that
    no longer describes it. Jobs with no readable bound are `untimed_jobs`'
    findings and are not repeated here.
    """
    got = untimed_jobs(text)
    if got["problem"] is not None:
        return []
    longest = {}
    findings = []
    for match in _LONGEST_LINE.finditer(text):
        job = match.group(1)
        secs = int(match.group(2)) * 60 + int(match.group(3))
        if job in longest:
            findings.append((job, "two `longest` lines, so which measurement the "
                                  "bound answers to cannot be read"))
        longest[job] = secs
    for job in sorted(set(longest) - set(got["names"])):
        findings.append((job, "a `longest` line names a job this workflow "
                              "does not have"))
    held = {}
    for match in _BOUND_HELD_LINE.finditer(text):
        job = match.group(1)
        if job in held:
            findings.append((job, "two `bound ... held by the sweep deadline` "
                                  "lines for one job"))
        held[job] = True
    for job in sorted(set(held) - set(got["names"])):
        findings.append((job, "a `bound ... held by the sweep deadline` line "
                              "names a job this workflow does not have"))
    for job, minutes in sorted(got["bounds"].items()):
        if job not in longest:
            findings.append((job, "%s is %d with no `# longest %s: <m>m<ss>s` "
                                  "line, so nothing says what it was measured "
                                  "against" % (_JOB_TIMEOUT_KEY, minutes, job)))
            continue
        need = BOUND_FACTOR * longest[job]
        if minutes * 60 < need:
            findings.append((job, "%s is %d, under %d times its longest recorded "
                                  "run of %dm%02ds (%dm%02ds needed)"
                                  % (_JOB_TIMEOUT_KEY, minutes, BOUND_FACTOR,
                                     longest[job] // 60, longest[job] % 60,
                                     need // 60, need % 60)))
        allowed = max(BOUND_CEILING_FACTOR * longest[job],
                      BOUND_FLOOR_MINUTES * 60)
        held_by = ""
        if job in held:
            problem = _held_basis_problem(job, deadline, sweep_jobs)
            if problem is not None:
                findings.append((job, "declares its bound held by the sweep "
                                      "deadline, which cannot be checked: %s"
                                      % (problem,)))
            else:
                ceiling = deadline_ceiling_minutes(deadline) * 60
                allowed = max(allowed, ceiling)
                held_by = (" and over the %d minutes the sweep deadline holds "
                           "it to (%s %ds + %s %ds)"
                           % (ceiling // 60, _DEADLINE_NAMES[0][1],
                              deadline["deadline"], _DEADLINE_NAMES[1][1],
                              deadline["setup"]))
        if minutes * 60 > allowed:
            findings.append((job, "%s is %d, over %d times its longest recorded "
                                  "run of %dm%02ds and over the %d-minute floor"
                                  "%s (%dm%02ds allowed) - a hung job holds its "
                                  "runner until the bound"
                                  % (_JOB_TIMEOUT_KEY, minutes,
                                     BOUND_CEILING_FACTOR,
                                     longest[job] // 60, longest[job] % 60,
                                     BOUND_FLOOR_MINUTES, held_by,
                                     allowed // 60, allowed % 60)))
    return findings


def job_timeout_verdict(repo=None, listed=None):
    """`untimed_jobs()` and `job_bound_evidence()` over ci.yml as [(job, why)],
    with an unreadable workflow or one with no jobs in it AS a finding - a
    question nobody could ask must not reach `render()` as an empty list.

    `listed` is the parsed `verify.sh --list` when the caller already holds it;
    otherwise it is asked only when a job declares a deadline-held bound, the
    one reading that needs it."""
    root = repo or REPO
    path = os.path.join(root, CI_REL)
    try:
        with io.open(path, encoding="utf-8") as fh:
            text = fh.read()
    except (IOError, OSError) as exc:
        return [("ci.yml", "could not be read: %s" % (exc,))]
    got = untimed_jobs(text)
    if got["problem"] is not None:
        return [("ci.yml", got["problem"])]
    deadline, sweep_jobs = None, None
    if _BOUND_HELD_LINE.search(text):
        deadline = sweep_deadline_basis(root)
        if listed is None:
            listed = verify_list(root)[0]
        if listed is not None:
            sweep_jobs = sweep_running_jobs(text, listed)
    return got["findings"] + job_bound_evidence(text, deadline, sweep_jobs)


# --- every CI job pins its runner image -------------------------------------------
# A `*-latest` label is a pointer GitHub moves: `ubuntu-latest` went from ubuntu-24.04
# to ubuntu-26.04 between two runs of the same commit, and the new image could not
# install the browser the lockfile pins nor offered the interpreter the lint job asks
# for. Nothing in the repository changed, so no diff explains the red. An explicit
# image changes when this file does. The label is read where it is WRITTEN: a job's
# `runs-on`, and - when that is `${{ matrix.K }}` - every value the job's matrix
# gives K, in its axes and in its `include` and `exclude` rows, because an
# `exclude` left on the old label matches no cell once the axis is pinned and
# silently stops excluding.
_FLOATING_LABEL = re.compile(r"^[A-Za-z0-9._-]*-latest$", re.IGNORECASE)
_RUNS_ON_MATRIX = re.compile(r"^\$\{\{\s*matrix\.([A-Za-z0-9_-]+)\s*\}\}$")


def _block_items(body, start, key_indent):
    """The scalar items of the block sequence that follows `body[start - 1]`, as
    ([item], index after the last one). An item is a `- value` line at or below
    the key's own indent; the first line that is not one ends the block."""
    items = []
    i = start
    while i < len(body):
        ln = body[i]
        got = re.match(r"^(\s*)-\s+(\S.*)$", ln)
        if not got or len(got.group(1)) < key_indent or ":" in got.group(2):
            break
        items.append(got.group(2).strip())
        i += 1
    return items, i


def _matrix_key_values(lines, key):
    """{"values": [...], "unread": [...]} for the job's `matrix:` block, or None
    when it has no such block. `values` is every label the block writes for `key`
    - the axis as an inline list, a scalar or a block sequence, and each `include`
    / `exclude` row's entry; `unread` holds each place the key is written in a form
    this cannot resolve to labels (an expression, a list spread over lines, a key
    with nothing under it), so a value nobody read is reported and not dropped.

    Read from the lines rather than from `_matrix_cells()`, which resolves the
    cells that RUN and so no longer shows an `exclude` value that matches none."""
    body = [re.sub(r"\s+#.*$", "", ln.rstrip()) for ln in lines
            if ln.strip() and not ln.strip().startswith("#")]
    heads = [i for i, ln in enumerate(body) if ln.strip() == "matrix:"]
    if len(heads) != 1:
        return None
    base = len(body[heads[0]]) - len(body[heads[0]].lstrip())
    values, unread = [], []
    i = heads[0] + 1
    while i < len(body):
        ln = body[i]
        i += 1
        if len(ln) - len(ln.lstrip()) <= base:
            break
        got = re.match(r"^(\s*)(?:-\s+)?%s:\s*(.*)$" % re.escape(key), ln)
        if not got:
            continue
        rest = got.group(2).strip()
        if not rest:
            # The key's own column: after a `- ` it is two columns past the dash.
            key_col = ln.index(key + ":")
            rest_items, i = _block_items(body, i, key_col)
            if not rest_items:
                unread.append(ln.strip())
            texts = rest_items
        elif rest.startswith("[") and rest.endswith("]"):
            texts = [v for v in rest[1:-1].split(",") if v.strip()]
        elif rest.startswith("["):
            unread.append(ln.strip())
            continue
        else:
            texts = [rest]
        for text in texts:
            text = text.strip().strip("'\"")
            if "${{" in text:
                unread.append(ln.strip())
            else:
                values.append(text)
    return {"values": values, "unread": unread}


# A runner image written the way GitHub labels one: `ubuntu-24.04`, `windows-2025`,
# `macos-latest`. In a job's display name it ties the check's name to the image, so
# the next image move renames the check a branch-protection rule may be waiting on.
_IMAGE_LABEL = re.compile(r"\b(?:ubuntu|windows|macos)-(?:latest|[0-9][0-9A-Za-z.]*)",
                          re.IGNORECASE)


def image_in_job_names(text):
    """[(job, why)] for each job whose `name:` carries a runner image - a label
    written out, or `${{ matrix.K }}` where `runs-on` reads that K. A name built
    from the family (`startsWith(matrix.os, 'windows')`) is not the image."""
    findings = []
    for job, lines in _workflow_jobs(text):
        keys = _job_keys(lines)
        name = keys.get("name")
        if name is None:
            continue
        ref = _RUNS_ON_MATRIX.match((keys.get("runs-on") or "").strip())
        via_key = ref is not None and re.search(
            r"\$\{\{\s*matrix\.%s\s*\}\}" % re.escape(ref.group(1)), name)
        if via_key or _IMAGE_LABEL.search(name):
            findings.append((job, "display name %r carries the runner image, so "
                                  "the next image move renames the check; name "
                                  "the family (windows, linux) instead" % name))
    return findings


def floating_runners(text):
    """{"findings": [(job, why)], "jobs": n, "problem": str|None} for a workflow.

    A finding is a job whose runner image is a floating `*-latest` label - written
    as its `runs-on`, or as a value its matrix gives the key `runs-on` reads - or
    whose label this cannot read: none at all, an expression other than a
    `matrix.` reference, or a reference to a key its matrix never lists. An
    unreadable label is reported rather than passed, because a label nobody could
    read is not a label somebody pinned. `jobs` counts the jobs read, so an empty
    finding list over zero jobs cannot pass for a clean workflow; a text with no
    `jobs:` block is a `problem`.
    """
    jobs = _workflow_jobs(text)
    if not jobs:
        return {"findings": [], "jobs": 0,
                "problem": "no top-level `jobs:` block naming a job, so no "
                           "runner image could be read"}
    findings = []
    for job, lines in jobs:
        label = _job_keys(lines).get("runs-on")
        if label is None:
            findings.append((job, "no `runs-on`, so which image runs it cannot "
                                  "be read"))
            continue
        label = label.strip().strip("'\"")
        ref = _RUNS_ON_MATRIX.match(label)
        if ref:
            got = _matrix_key_values(lines, ref.group(1))
            labels = got["values"] if got else []
            if got and got["unread"]:
                findings.append((job, "`runs-on` reads matrix key `%s`, written "
                                      "as %r, which this check cannot read into "
                                      "labels" % (ref.group(1), got["unread"][0])))
            elif not labels:
                findings.append((job, "`runs-on` reads matrix key `%s`, which "
                                      "the job's matrix does not list"
                                 % ref.group(1)))
                continue
        elif "${{" in label or not label:
            findings.append((job, "`runs-on` is %r, a form this check cannot "
                                  "resolve to an image" % label))
            continue
        else:
            labels = [v.strip().strip("'\"")
                      for v in label.strip("[]").split(",") if v.strip()]
        findings += [(job, "runner image %r floats: GitHub moves a `-latest` "
                           "label, so pin the image it points at today" % one)
                     for one in labels if _FLOATING_LABEL.match(one)]
    findings += image_in_job_names(text)
    return {"findings": findings, "jobs": len(jobs), "problem": None}


def runner_image_verdict(repo=None):
    """`floating_runners()` over ci.yml as [(job, why)], with an unreadable
    workflow or one with no jobs in it AS a finding."""
    path = os.path.join(repo or REPO, CI_REL)
    try:
        with io.open(path, encoding="utf-8") as fh:
            text = fh.read()
    except (IOError, OSError, UnicodeDecodeError) as exc:
        return [("ci.yml", "could not be read: %s" % (exc,))]
    got = floating_runners(text)
    if got["problem"] is not None:
        return [("ci.yml", got["problem"])]
    return got["findings"]


def job_cap_verdict(repo=None):
    """`job_cap_drift()` over ci.yml, with an unreadable workflow AS a finding."""
    path = os.path.join(repo or REPO, CI_REL)
    try:
        with io.open(path, encoding="utf-8") as fh:
            text = fh.read()
    except (IOError, OSError, UnicodeDecodeError) as exc:
        return [("ci.yml", "could not be read: %s" % (exc,))]
    return job_cap_drift(text)


# --- the directories ruff and vermin are pointed at -----------------------------
# THE DIRECTORY LISTS LIVE IN ONE PLACE, `verify.sh`, and what that place says is a
# claim about where the code is. The suites and the two lint modules left the
# plugin, so a list still naming the old suite directory lints a directory that is
# gone and silently stops linting the suites that moved - the cheap failure being
# a `ruff` or `vermin` that exits 0 over fewer files than it did. Ruff's list also
# owes `.claude/hooks`, this repository's own guards: the sweep runs them, and an
# unused import sat in one of them for as long as no list named the directory.
#
# `required` is by COVERAGE, not spelling: `tools` covers `tools/lints`, which is
# why ruff's list does not have to name it. `retired` is a spelling that must not
# come back, matched as a prefix so a subdirectory of it does not slip through.
LINT_DIR_RULES = (
    ("ruff", ("ruff", "check"), ("plugins/audit", "tools", "tests",
                                 ".claude/hooks")),
    ("vermin", ("vermin",), ("plugins/audit/scripts", "plugins/audit/hooks",
                             "tests", "tools/lints")),
)
RETIRED_LINT_DIRS = ("plugins/audit/tests",)


def _joined_commands(text):
    """The command lines of a shell script with each `\\` continuation joined, so
    an invocation spread over two lines is one string to read."""
    out, pending = [], ""
    for line in _shell_command_lines(text):
        pending = (pending + " " + line).strip() if pending else line
        if pending.endswith("\\"):
            pending = pending[:-1].rstrip()
            continue
        out.append(pending)
        pending = ""
    if pending:
        out.append(pending)
    return out


def _covers(listed, wanted):
    """True when `wanted` is one of `listed` or sits under one of them."""
    return any(wanted == one or wanted.startswith(one.rstrip("/") + "/")
               for one in listed)


def lint_dir_findings(text):
    """{"findings": [(tool, why)], "read": [tool, ...]} for a `verify.sh` text.

    Each rule in `LINT_DIR_RULES` names a tool whose command line must be found
    and must cover every directory the rule requires; a command that is not there
    is a finding rather than a pass, because a list nobody could read is not a
    list somebody checked. A directory in `RETIRED_LINT_DIRS` named by any of the
    commands is a finding, whatever else is listed beside it.
    """
    commands = _joined_commands(text)
    findings, read = [], []
    for tool, words, required in LINT_DIR_RULES:
        found = None
        for command in commands:
            tokens = command.split()
            for i in range(len(tokens) - len(words) + 1):
                if tuple(tokens[i:i + len(words)]) == words:
                    found = tokens[i + len(words):]
                    break
            if found is not None:
                break
        if found is None:
            findings.append((tool, "verify.sh has no `%s` command, so the "
                                   "directories it lints cannot be read"
                             % " ".join(words)))
            continue
        read.append(tool)
        listed = [w.strip("'\"") for w in found
                  if not w.startswith("-") and w not in ("&&", "||", ";")]
        for want in required:
            if not _covers(listed, want):
                findings.append((tool, "its directory list %r does not cover `%s`"
                                 % (listed, want)))
        for old in RETIRED_LINT_DIRS:
            if any(_covers([old], one) for one in listed):
                findings.append((tool, "its directory list still names `%s`, "
                                       "a directory the suites left" % old))
    return {"findings": findings, "read": read}


def lint_dir_verdict(repo=None):
    """`lint_dir_findings()` over the tree's `verify.sh` as [(tool, why)], an
    unreadable runner AS a finding."""
    path = os.path.join(repo or REPO, VERIFY_REL)
    try:
        with io.open(path, encoding="utf-8") as fh:
            text = fh.read()
    except (IOError, OSError, UnicodeDecodeError) as exc:
        return [("verify.sh", "could not be read: %s" % (exc,))]
    return lint_dir_findings(text)["findings"]


# --- the per-run slices a machine can run, and the ones only CI runs -------------
# `verify.sh --per-run-here` is every per-run slice minus the rows of verify.sh's
# CI-only table for the OS it runs on, so a slice is either run by it or named in that
# table with a reason - and a reader of a green local run learns what CI still owes.
# The check asks the runner itself, once per OS class (`VERIFY_OS` makes it answer for
# an OS other than the one this runs on), and compares: a per-run slice in neither set
# is one a local run would never reach and nothing says why, a row without a reason
# declares a slice absent without saying what covers it, and a row for a slice the
# selector also reaches contradicts itself.
SELECTOR_OSES = ("posix", "windows")


def parse_ci_only(text):
    """[(slice, os, reason)] from `verify.sh --ci-only`, or None for text with a
    row that is not three tab-separated fields; the reason may be empty."""
    rows = []
    for line in text.splitlines():
        if not line.strip():
            continue
        fields = line.split("\t", 2)
        if len(fields) != 3:
            return None
        rows.append(tuple(fields))
    return rows


def selector_drift(tiers, reached, declared):
    """[(subject, why)] for a per-run slice the selector and the CI-only table
    do not account for.

    `tiers` is `{slice: tier}` from `verify.sh --list`, `reached` is `{os: [slice,
    ...]}` as `--per-run-here --list` prints it for each OS class, `declared` is
    the table's `(slice, os, reason)` rows. The selector reaching nothing on an
    OS is a finding of its own: a run over nothing is not a green run."""
    per_run = sorted(n for n, t in tiers.items() if t == "per-run")
    findings = []
    for slice_name, os_name, reason in declared:
        subject = "%s on %s" % (slice_name, os_name)
        if os_name not in SELECTOR_OSES:
            findings.append((subject, "a CI-only row for an OS class the check "
                             "does not know (%s)" % (", ".join(SELECTOR_OSES),)))
        if slice_name not in tiers:
            findings.append((subject, "a CI-only row naming a slice `verify.sh "
                             "--list` does not print"))
        elif slice_name not in per_run:
            findings.append((subject, "a CI-only row naming a slice that is not "
                             "per-run, which the selector never reaches"))
        if not reason.strip():
            findings.append((subject, "declared CI-only with no reason, so nothing "
                             "says what covers it where this OS cannot run it"))
        if slice_name in reached.get(os_name, ()):
            findings.append((subject, "declared CI-only and also reached by "
                             "`--per-run-here`, which is two answers to one "
                             "question"))
    for os_name in SELECTOR_OSES:
        got = reached.get(os_name)
        if not got:
            findings.append((os_name, "`verify.sh --per-run-here --list` reached "
                             "no slice, so a local run would check nothing"))
            continue
        for name in sorted(set(got) - set(per_run)):
            findings.append(("%s on %s" % (name, os_name), "reached by "
                             "`--per-run-here` and not a per-run slice"))
        owed = set(n for n, o, _r in declared if o == os_name)
        for name in per_run:
            if name not in got and name not in owed:
                findings.append(("%s on %s" % (name, os_name), "a per-run slice "
                                 "neither reached by `--per-run-here` nor "
                                 "declared CI-only there"))
    return sorted(set(findings))


def _ask_verify(root, args, env_extra=None):
    """(text, problem) from the runner run with `args`; exactly one is None."""
    shell = shutil.which("sh")
    path = os.path.join(root, VERIFY_REL)
    if shell is None or not os.path.isfile(path):
        return None, "%s or `sh` is not there, so `%s` cannot be asked" % (
            VERIFY_REL, " ".join(args))
    env = dict(os.environ)
    env.update(env_extra or {})
    try:
        done = subprocess.run([shell, path] + list(args), cwd=root, env=env,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                              timeout=VERIFY_LIST_TIMEOUT)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return None, "`%s %s` could not be run: %s" % (VERIFY_REL, " ".join(args),
                                                      exc)
    text = done.stdout.decode("utf-8", "replace")
    if done.returncode != 0:
        return None, "`%s %s` exited %d: %s" % (
            VERIFY_REL, " ".join(args), done.returncode, _output_tail(text, 3))
    return text, None


def selector_verdict(repo=None, listed=None):
    """[(subject, why)] for the tree: the runner asked for its CI-only table and for
    what `--per-run-here` reaches on each OS class. A question that could not be
    asked is a finding, never an empty list."""
    root = repo or REPO
    if listed is None:
        listed, problem = verify_list(root)
        if listed is None:
            return [("verify.sh --list", problem)]
    text, problem = _ask_verify(root, ["--ci-only"])
    if text is None:
        return [("verify.sh --ci-only", problem)]
    declared = parse_ci_only(text)
    if declared is None:
        return [("verify.sh --ci-only", "printed a row that is not `slice`, `os` "
                 "and `reason` separated by tabs")]
    reached = {}
    for os_name in SELECTOR_OSES:
        text, problem = _ask_verify(root, ["--per-run-here", "--list"],
                                    {"VERIFY_OS": os_name})
        parsed = None if text is None else parse_verify_list(text)
        if parsed is None:
            return [("verify.sh --per-run-here --list", problem or
                     "printed no slice on %s" % (os_name,))]
        reached[os_name] = parsed["order"]
    return selector_drift(listed["tiers"], reached, declared)


def slice_verdict(repo=None):
    """`(slice findings, the parsed list or None, job count)` for the tree.

    A list that could not be had and a workflow that could not be read are each
    a finding, so neither silence reaches `render()` as an empty list.
    """
    root = repo or REPO
    listed, problem = verify_list(root)
    try:
        with io.open(os.path.join(root, CI_REL), encoding="utf-8") as fh:
            text = fh.read()
    except (IOError, OSError, UnicodeDecodeError) as exc:
        return [("ci.yml", "could not be read: %s" % (exc,))], listed, 0
    findings = ([("verify.sh --list", problem)] if listed is None
                else slice_drift(text, listed["tiers"])
                + encoding_leg_drift(text, listed)
                + floor_leg_drift(text, listed))
    return (findings + shard_matrix_drift(text), listed,
            len(_workflow_jobs(text)))


def parity(repo=None):
    """{"slices", "selector", "failmodes", "job_timeouts", "runner_images", "lint_dirs",
    "stale_exemptions", "job_cap", "counts"}.

    The rules that are not slice questions ride here because this command is
    already the one that reads a runner and the documents describing it, and a
    second place to run them from would be a second reader of the same files.
    """
    slices, listed, jobs = slice_verdict(repo)
    return {"slices": slices,
            "selector": selector_verdict(repo, listed),
            "failmodes": failmode_table_verdict(repo),
            "job_timeouts": job_timeout_verdict(repo, listed),
            "runner_images": runner_image_verdict(repo),
            "lint_dirs": lint_dir_verdict(repo),
            "stale_exemptions": exemption_audit_drift(repo),
            "job_cap": job_cap_verdict(repo),
            "counts": {"slices": len(listed["order"]) if listed else 0,
                       "jobs": jobs}}


def render(result, stream=None):
    """Print the verdict. Returns the exit code."""
    out = stream if stream is not None else sys.stdout
    bad = (result["slices"] + result["selector"] + result["failmodes"]
           + result["job_timeouts"] + result["runner_images"] + result["lint_dirs"]
           + result["stale_exemptions"] + result["job_cap"])
    out.write("gate parity: %d slice(s) listed by verify.sh --list, %d job(s) in "
              "ci.yml\n" % (result["counts"].get("slices", 0),
                            result["counts"].get("jobs", 0)))
    for subject, note in result["slices"]:
        out.write("  slice drift (%s): %s\n" % (subject, note))
    for subject, note in result["selector"]:
        out.write("  per-run selector (%s): %s\n" % (subject, note))
    for subject, note in result["failmodes"]:
        out.write("  fail-mode drift (%s): %s\n" % (subject, note))
    for job, note in result["job_timeouts"]:
        out.write("  CI job bound (%s): %s\n" % (job, note))
    for job, note in result["runner_images"]:
        out.write("  CI runner image (%s): %s\n" % (job, note))
    for tool, note in result["lint_dirs"]:
        out.write("  lint directories (%s): %s\n" % (tool, note))
    for name, note in result["stale_exemptions"]:
        out.write("  exemption table (%s): %s\n" % (name, note))
    for tier, note in result["job_cap"]:
        out.write("  CI job cap (%s): %s\n" % (tier, note))
    if not bad:
        out.write("  every slice ci.yml names is one verify.sh lists, every "
                  "per-run slice has a job, every per-run slice is reached by "
                  "`--per-run-here` or declared CI-only with a reason, every sharded slice runs all its "
                  "parts, the windows code-page leg sweeps its selection per "
                  "run and the whole tree on the release tier, a per-run cell sweeps the tree on the "
                  "floor interpreter vermin's `-t=` claims, SECURITY.md's fail modes and timeouts are the ones hooks.json "
                  "registers, every refusing handler blocks on a timeout and no other does, every CI job carries a time bound two to three "
                  "times its longest recorded run (or the floor for a "
                  "sub-minute job, or the sweep's deadline for a sweep job "
                  "declaring it), every CI job pins its runner image "
                  "instead of a floating `-latest` label, ruff and vermin are "
                  "pointed at the directories the code now lives in, every "
                  "exemption table names who audits it, and no tier's run starts "
                  "more jobs at once than the concurrent-job cap\n")
    return 1 if bad else 0


def main(argv):
    if "-h" in argv or "--help" in argv:
        sys.stdout.write(__doc__.strip() + "\n")
        return 0
    result = parity()
    if "--list" in argv:
        listed, problem = verify_list()
        if listed is None:
            sys.stdout.write("  (no list: %s)\n" % (problem,))
        else:
            with io.open(os.path.join(REPO, CI_REL), encoding="utf-8") as fh:
                render_slices(listed, fh.read())
    return render(result)


# --- verify.sh removes its scratch directories under a strict POSIX sh ----------
# `trap '...' RETURN` is spelled correctly and does nothing in any POSIX sh that is
# not bash, so `verify.sh` (which asks for `/bin/sh`) left a `verify-ledger-*`
# directory under `$TMPDIR` on every run where `sh` is dash. Only a process can say
# whether a directory is still there afterwards, so these cases run the functions
# the script defines - cut out of the shipped file - in a shell, against a `python3`
# shim standing for the demo generator in one of three shapes (it reproduces the
# committed ledger, it writes a different one, it fails). The shell is `dash` when
# the machine has one and `sh` otherwise, and each label names the one that ran.
_VERIFY_CLAUSE = "the case named in the description"
_LEDGER_FUNCS = ("ledger_compare", "ledger_reproducible")
_GENERATOR_STUB = """#!/bin/sh
case "$STUB_MODE" in
  fail) exit 1 ;;
  same) cp examples/acme-store/.claude/usage/a.jsonl "$4/a.jsonl" ;;
  differ) printf 'other\\n' >"$4/a.jsonl" ;;
  term) printf 'partial\\n' >"$4/a.jsonl"; kill -TERM $PPID ;;
  int) printf 'partial\\n' >"$4/a.jsonl"; kill -INT $PPID ;;
esac
exit 0
"""
# The removed spelling, so the cases can show this shell is one that would keep it.
_RETURN_TRAP_FUNC = (
    "old() {\n  regen=$(mktemp -d \"${TMPDIR:-/tmp}/verify-ledger-XXXXXX\")\n"
    "  trap 'rm -rf \"$regen\"' RETURN\n  return 0\n}\nold\n")


def shell_function_text(source, name):
    """The shell function `name` as written in `source`, or None."""
    found = re.search(r"^%s\(\) \{\n.*?^\}\n" % (re.escape(name),), source,
                      re.S | re.M)
    return found.group(0) if found else None


def _default_sigint():
    """Runs in the child before exec: SIGINT back to its default action.

    A caller that is a background job passes SIGINT down as ignored, and a
    POSIX shell keeps an inherited-ignored signal ignored, so verify.sh's INT
    trap would never be reachable and the cases would grade the caller instead
    of the script. Windows has no preexec_fn, and its shell cases do not send
    signals through it."""
    signal.signal(signal.SIGINT, signal.SIG_DFL)


def run_in_scratch_shell(sh, root, script, mode=None):
    """(exit code, output, what is left in the TMPDIR it was given).

    The child's SIGINT is reset to its default, whatever this process holds."""
    scratch = os.path.join(root, "tmp")
    if os.path.isdir(scratch):
        shutil.rmtree(scratch)
    os.makedirs(scratch)
    env = {"PATH": os.path.join(root, "bin") + os.pathsep + "/usr/bin"
           + os.pathsep + "/bin", "TMPDIR": scratch, "HOME": root}
    if mode is not None:
        env["STUB_MODE"] = mode
    done = subprocess.run([sh, "-c", script], cwd=root, env=env,
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          preexec_fn=_default_sigint if os.name == "posix" else None)
    return (done.returncode, done.stdout.decode("utf-8", "replace"),
            sorted(os.listdir(scratch)))


def return_trap_probe(shell, argv_prefix=()):
    """(honoured, reason): whether `shell` runs a function-scoped RETURN trap.

    `argv_prefix` is put in front of the shell's own argv, so a stand-in that is
    a Python program can be run through the interpreter on every OS instead of
    through a shebang Windows cannot read. The shell is asked directly, one
    line, and it answers True only by printing the trap's word. A program the
    OS refuses to start is an answer too, not an escape: it is False with the
    reason named, so one unrunnable shell can fail its case without ending the
    suite body that asked. `reason` is None whenever the probe actually ran."""
    argv = list(argv_prefix) + [shell, "-c",
                                "f() { trap 'echo honoured' RETURN; return 0; }; f"]
    try:
        done = subprocess.run(argv, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    except OSError as exc:
        return False, "OSError starting %r: %s" % (shell, exc)
    return b"honoured" in done.stdout, None


def return_trap_honoured(shell, argv_prefix=()):
    """True when `shell` runs a function-scoped RETURN trap, asked directly.

    The skip for a missing control has to rest on what the shell IS, so it is
    probed here with a one-line function rather than inferred from how many
    directories the control left. A shell that rejects the signal name (dash
    prints `bad trap`), runs nothing, or cannot be started answers False; the
    reason for the last is `return_trap_probe`'s."""
    return return_trap_probe(shell, argv_prefix)[0]


def return_trap_verdict(dash_present, left_count, honoured):
    """'control', 'skip' or 'fail' for the RETURN-trap control.

    Only a machine with no dash may skip, and only when the shell it fell back
    on provably honours the trap and left nothing behind. Dash on PATH never
    skips: a dash that no longer leaves its directory is a control that stopped
    working, and it must turn the suite red."""
    if left_count == 1:
        return "control"
    if not dash_present and left_count == 0 and honoured:
        return "skip"
    return "fail"


def _verify_cleanup_cases(check):
    from _suite import remove_tree
    dash = shutil.which("dash")
    shell = dash or shutil.which("sh")
    if shell is None:
        check("vsh0 no POSIX shell on PATH, so verify.sh's cleanup cannot be run",
              False)
        return
    ran = os.path.basename(shell)
    with io.open(os.path.join(REPO, VERIFY_REL), encoding="utf-8") as fh:
        source = fh.read()
    funcs = [shell_function_text(source, name) for name in _LEDGER_FUNCS]
    check("vsh1 %s - both functions that make and compare the regenerated ledger "
          "are found in the shipped script, so the cases below run its text and "
          "not a copy: %r" % (_VERIFY_CLAUSE, [f is not None for f in funcs]),
          all(f is not None for f in funcs))
    if not all(f is not None for f in funcs):
        return
    # The functions run under the script's own scratch-directory preamble (its
    # WORKDIR and traps, cut out of the shipped file), because the regenerated
    # directory is made under that workdir and only its exit trap can remove it on a
    # signal. The second printf reports what the workdir still holds at the moment
    # the function has returned, so an explicit early release is seen as well as the
    # trap's final one.
    head = source.split("WORKDIR=$(mktemp", 1)[1].split("\n\n", 1)[0]
    trapped = "WORKDIR=$(mktemp" + head + "\n"
    run_ledger = (trapped + "".join(funcs) + "ledger_reproducible\n"
                  "ledger_rc=$?\nprintf 'status=%s\\n' $ledger_rc\n"
                  "printf 'workdir_left=[%s]\\n' \"$(ls -A \"$WORKDIR\")\"\n")

    root = tempfile.mkdtemp(prefix="verify-sh-selftest-")
    try:
        os.makedirs(os.path.join(root, "bin"))
        stub = os.path.join(root, "bin", "python3")
        with io.open(stub, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(_GENERATOR_STUB)
        os.chmod(stub, 0o755)
        usage = os.path.join(root, "examples", "acme-store", ".claude", "usage")
        os.makedirs(usage)
        with io.open(os.path.join(usage, "a.jsonl"), "w", encoding="utf-8") as fh:
            fh.write("committed\n")

        _, out, left = run_in_scratch_shell(shell, root, run_ledger, mode="same")
        check("vsh2 %s - a regenerated ledger identical to the committed one is "
              "reported reproducible (status 0) and the scratch directory is gone "
              "afterwards, under %s: out=%r left=%r"
              % (_VERIFY_CLAUSE, ran, out, left),
              "status=0" in out and "workdir_left=[]" in out and left == [])

        _, out, left = run_in_scratch_shell(shell, root, run_ledger, mode="differ")
        check("vsh3 %s - a regenerated ledger that differs is refused (status 1), "
              "named, and the scratch directory is gone afterwards, under %s: "
              "out=%r left=%r" % (_VERIFY_CLAUSE, ran, out, left),
              "status=1" in out and "no longer matches" in out
              and "workdir_left=[]" in out and left == [])

        _, out, left = run_in_scratch_shell(shell, root, run_ledger, mode="fail")
        check("vsh4 %s - a generator that fails is refused (status 1) and the "
              "scratch directory is gone afterwards, under %s: out=%r left=%r"
              % (_VERIFY_CLAUSE, ran, out, left),
              "status=1" in out and "workdir_left=[]" in out and left == [])

        # A signal that arrives WHILE the generator runs ends the run through the
        # script's exit trap; the regenerated directory must go with it. This is the
        # case that is red when that directory is made under the system temp
        # directory instead of the workdir, which only the explicit removal after
        # the comparison would then reach.
        for sig, want in (("TERM", 143), ("INT", 130)):
            code, out, left = run_in_scratch_shell(
                shell, root, run_ledger, mode=sig.lower())
            check("vsh9 %s - a %s arriving while the generator runs ends the run "
                  "with status %d, never reports a ledger verdict, and leaves no "
                  "regenerated directory behind, under %s: code=%r out=%r left=%r"
                  % (_VERIFY_CLAUSE, sig, want, ran, code, out, left),
                  code == want and "status=" not in out and left == [])

        # The control. If the shell in use ran a RETURN trap, the cases above
        # could not have seen the defect and their green would say nothing. Three
        # outcomes, decided by return_trap_verdict(): the directory is left behind
        # (a real control); the shell is not dash, honours the trap when asked
        # directly, and left nothing (a skip the run SAYS it took, through the
        # house helper); or anything else, which is red - above all a dash that
        # stopped leaving its directory, because that is the vacuous state this
        # control exists to catch and "install dash" would tell the reader to
        # install the shell already running.
        _, _, left = run_in_scratch_shell(shell, root, _RETURN_TRAP_FUNC,
                                          mode="same")
        honoured = return_trap_honoured(shell)
        verdict = return_trap_verdict(dash is not None, len(left), honoured)
        if verdict == "control":
            check("vsh5 the cases can see the defect they guard - the removed "
                  "`trap ... RETURN` spelling leaves its directory behind under "
                  "%s: left=%r" % (ran, left), True)
        elif verdict == "skip":
            from _harness import skip
            skip(check, "vsh5",
                 "under %s (no dash on PATH) a function-scoped `trap ... RETURN` "
                 "runs when probed directly and the removed spelling left no "
                 "directory behind, so vsh2-vsh4 and vsh9 above could not have "
                 "seen the defect it guards; install dash to run the control: "
                 "left=%r" % (ran, left), honoured and len(left) == 0)
        else:
            check("vsh5 the cases can see the defect they guard - under %s the "
                  "removed `trap ... RETURN` spelling left %d directories "
                  "(dash on PATH: %s, RETURN trap honoured when probed: %s), so "
                  "vsh2-vsh4 and vsh9 cannot see the defect: left=%r"
                  % (ran, len(left), dash is not None, honoured, left), False)

        # The signal half: TERM and INT must END the run with the directory
        # removed, not remove it and let the script carry on.
        for sig, want in (("TERM", 143), ("INT", 130)):
            code, out, left = run_in_scratch_shell(
                shell, root,
                trapped + "kill -%s $$\nprintf 'resumed\\n'\n" % (sig,))
            check("vsh6 %s - a %s ends the run with status %d and removes the "
                  "workdir instead of resuming, under %s: code=%r out=%r left=%r"
                  % (_VERIFY_CLAUSE, sig, want, ran, code, out, left),
                  code == want and "resumed" not in out and left == [])

        # A background job (nohup, `&`, a harness runner) hands its children SIGINT
        # as ignored, and a POSIX shell keeps an inherited-ignored signal ignored,
        # so a trap on it never fires. This process ignores it here, as such a
        # caller would, and the INT legs must still end at 130: the cases measure
        # verify.sh's trap, not the caller's disposition. The two legs are the
        # ones vsh6 and vsh9 run; they are red without the reset in
        # run_in_scratch_shell.
        was = signal.signal(signal.SIGINT, signal.SIG_IGN)
        try:
            code_a, out_a, left_a = run_in_scratch_shell(
                shell, root, trapped + "kill -INT $$\nprintf 'resumed\\n'\n")
            code_b, out_b, left_b = run_in_scratch_shell(
                shell, root, run_ledger, mode="int")
        finally:
            signal.signal(signal.SIGINT, was)
        check("vsh13 the INT leg exits 130 even when this process ignores SIGINT, "
              "under %s: kill=%r/%r/%r generator=%r/%r/%r"
              % (ran, code_a, out_a, left_a, code_b, out_b, left_b),
              code_a == 130 and "resumed" not in out_a and left_a == []
              and code_b == 130 and "status=" not in out_b and left_b == [])

        code, out, left = run_in_scratch_shell(shell, root, trapped + "exit 3\n")
        check("vsh7 %s - a plain exit still removes the workdir and keeps its "
              "status, under %s: code=%r left=%r"
              % (_VERIFY_CLAUSE, ran, code, left),
              code == 3 and left == [])
    finally:
        remove_tree(root)

    check("vsh8 %s - the script names RETURN as a trap signal nowhere outside a "
          "comment" % (_VERIFY_CLAUSE,),
          not re.search(r"^[^#\n]*\btrap\b[^\n]*\bRETURN\b", source, re.M))


# --- the status step scopes blocked tasks to the phase a ci/ branch drives ------
# Four functions of the shipped script, cut out and run in a shell, against a
# stand-in for `audit-status.py` that grades a fixture plan the way the real gate
# grades conditions it was handed: `blocked-tasks` fails on any blocked task in the
# plan, whichever phase holds it. What the stand-in cannot do is read the plan's
# phases, which is the half the shipped `blocked_outside_phase` does, run for real.
_STATUS_FUNCS = ("ci_branch_phase", "blocked_outside_phase", "status_gate")
_STATUS_STUB = """python3() {
  case "$1" in
    *audit-status.py)
      printf 'status %s\\n' "$*" >> "$SG_LOG"
      case "$*" in
        *--fail-on*) _conds=$(printf '%s' "$*" | sed 's/.*--fail-on //; s/ .*//') ;;
        *) _conds=$SG_DEFAULT ;;
      esac
      case ",$_conds," in
        *,blocked-tasks,*) [ "$SG_BLOCKED_ANY" = 1 ] && return 1 ;;
      esac
      return 0 ;;
    *) "$SG_PY" "$@" ;;
  esac
}
"""


def _status_fixture(root, name, extra):
    """The path of a plan, written under `root/name`, with two phases (the ids
    `P229` and `P230` are arbitrary fixture values) that each hold a done task
    and one task per status word `extra` lists for them
    (`{phase id: [status, ...]}`)."""
    phases = []
    for phase in ("P229", "P230"):
        tasks = [{"id": phase + ".1", "status": "done"}]
        for n, status in enumerate(extra.get(phase, ()), start=2):
            tasks.append({"id": "%s.%d" % (phase, n), "status": status})
        phases.append({"id": phase, "status": "in_progress", "tasks": tasks})
    os.makedirs(os.path.join(root, name))
    path = os.path.join(root, name, "plan.json")
    with io.open(path, "w", encoding="utf-8", newline="\n") as fh:
        json.dump({"phases": phases}, fh)
    return path


def _run_status_gate(shell, funcs, root, plan, env_extra):
    """(exit code, output, the audit-status calls) of `status_gate` over `plan`."""
    from _status_facts import DEFAULT_GATE
    log = os.path.join(root, "calls.log")
    if os.path.exists(log):
        os.remove(log)
    with io.open(plan, encoding="utf-8") as fh:
        any_blocked = any(t.get("status") == "blocked" for p in json.load(fh)["phases"]
                          for t in p["tasks"])
    script = _STATUS_STUB + "".join(funcs) + "status_gate \"$SG_PLAN\"\n"
    env = dict((k, v) for k, v in os.environ.items()
               if k not in ("CI", "GITHUB_REF_NAME", "GITHUB_HEAD_REF"))
    env.update({"SG_PY": shell_spelled(sys.executable),
                "SG_LOG": shell_spelled(log), "SG_PLAN": shell_spelled(plan),
                "SG_DEFAULT": ",".join(DEFAULT_GATE),
                "SG_BLOCKED_ANY": "1" if any_blocked else "0"})
    env.update(env_extra)
    done = subprocess.run([shell, "-c", script], cwd=REPO, env=env,
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    calls = []
    if os.path.exists(log):
        with io.open(log, encoding="utf-8") as fh:
            calls = fh.read().splitlines()
    return done.returncode, done.stdout.decode("utf-8", "replace"), calls


def _status_gate_cases(check):
    from _suite import remove_tree
    from _status_facts import DEFAULT_GATE
    shell = _live_window_shell()
    with io.open(os.path.join(REPO, VERIFY_REL), encoding="utf-8") as fh:
        source = fh.read()
    funcs = [shell_function_text(source, name) for name in _STATUS_FUNCS]
    check("sg0 the three functions the status step is made of are found in the "
          "shipped script, so the cases below run its text and not a copy: %r"
          % ([f is not None for f in funcs],),
          all(f is not None for f in funcs) and shell is not None)
    if not all(f is not None for f in funcs) or shell is None:
        return
    ci_branch = {"CI": "true", "GITHUB_REF_NAME": "ci/p229"}
    on_main = {"CI": "true", "GITHUB_REF_NAME": "main"}
    root = tempfile.mkdtemp(prefix="status-gate-selftest-")
    try:
        own = _status_fixture(root, "own", {"P229": ["blocked"]})
        other = _status_fixture(root, "other", {"P230": ["blocked"]})
        clean = _status_fixture(root, "clean", {})

        code, out, calls = _run_status_gate(shell, funcs, root, own, ci_branch)
        flagged = [c.split("--fail-on ")[-1] for c in calls if "--fail-on " in c]
        check("sg1 on ci/p229 the status step asks audit-status.py for the default "
              "gate WITHOUT blocked-tasks, once, still as the CI job's own step, "
              "and a blocked task of that phase leaves it green: code=%r calls=%r"
              % (code, calls),
              len(calls) == 1 and "--ci-job" in calls[0]
              and flagged == [",".join(c for c in DEFAULT_GATE
                                       if c != "blocked-tasks")]
              and code == 0)

        code, out, calls = _run_status_gate(shell, funcs, root, other, ci_branch)
        check("sg2 on ci/p229 a blocked task of ANOTHER phase still fails the step "
              "and is named: code=%r out=%r" % (code, out),
              code == 1 and "blocked task P230.2 in phase P230" in out)

        code, out, calls = _run_status_gate(shell, funcs, root, clean, ci_branch)
        check("sg3 ...and a plan with no blocked task passes on ci/p229: code=%r "
              "out=%r" % (code, out), code == 0 and out == "")

        code, out, calls = _run_status_gate(shell, funcs, root, own, on_main)
        check("sg4 on main the step keeps blocked-tasks - no --fail-on, so the "
              "default gate, which holds it - and a blocked task fails it: "
              "code=%r calls=%r" % (code, calls),
              "blocked-tasks" in DEFAULT_GATE and code == 1 and len(calls) == 1
              and "--fail-on" not in calls[0] and "--ci-job" in calls[0])

        # The near inputs: each looks like a ci/ branch to a looser reading and
        # must keep the whole default gate, so a blocked task of any phase fails.
        for ref in ("ci/probe", "fix/ci/p229", "ci/p", "main-ci/p229", ""):
            code, out, calls = _run_status_gate(
                shell, funcs, root, own, {"CI": "true", "GITHUB_REF_NAME": ref})
            check("sg5 branch %r is not a phase's ci/ branch, so the default gate "
                  "stands and the blocked task fails it: code=%r calls=%r"
                  % (ref, code, calls),
                  code == 1 and len(calls) == 1 and "--fail-on" not in calls[0])

        # The prefix and the phase are read case-insensitively, a probe suffix is
        # allowed, and a pull request's own branch name is the one asked.
        for extra in ({"GITHUB_REF_NAME": "CI/P229"},
                      {"GITHUB_REF_NAME": "ci/p229-seed-probe2"},
                      {"GITHUB_REF_NAME": "12/merge", "GITHUB_HEAD_REF": "ci/p229"}):
            code, out, calls = _run_status_gate(
                shell, funcs, root, own, dict(ci_branch, **extra))
            check("sg6 %r is read as the ci/ branch of P229: code=%r calls=%r"
                  % (extra, code, calls),
                  code == 0 and len(calls) == 1 and "--fail-on" in calls[0])

        code, out, calls = _run_status_gate(
            shell, funcs, root, own, {"CI": "", "GITHUB_REF_NAME": "ci/p229"})
        check("sg7 outside a CI job even a ci/ branch name gets the default gate, "
              "unscoped and without --ci-job: code=%r calls=%r" % (code, calls),
              code == 1 and len(calls) == 1 and "--fail-on" not in calls[0]
              and "--ci-job" not in calls[0])

        for tier, want_scoped in (("release", False), ("per-run", True), ("", True)):
            code, out, calls = _run_status_gate(
                shell, funcs, root, own, dict(ci_branch, AUDIT_CI_TIER=tier))
            check("sg7r a run of tier %r on ci/p229 grades %s: code=%r calls=%r"
                  % (tier, "the scoped gate" if want_scoped else "the whole plan",
                     code, calls),
                  len(calls) == 1 and ("--fail-on" in calls[0]) == want_scoped
                  and code == (0 if want_scoped else 1))

        # The conditions the step names are the default gate's minus the one it
        # hands to blocked_outside_phase, read from the shipped text.
        named = re.findall(r"--fail-on ([a-z,-]+)", funcs[2])
        check("sg8 the conditions status_gate names are exactly _status_facts."
              "DEFAULT_GATE without blocked-tasks, so a condition added to the "
              "default gate cannot go missing from a ci/ branch: %r vs %r"
              % (named, DEFAULT_GATE),
              named == [",".join(c for c in DEFAULT_GATE if c != "blocked-tasks")])

        # Mutations, so sg1-sg4 are known to be able to fail: the condition
        # dropped on every path (main included), and the other-phase check removed.
        everywhere = funcs[2].replace(
            '--gate --ci-job || return 1',
            '--gate --ci-job --fail-on invalid,open-high-bugs || return 1')
        code, out, calls = _run_status_gate(
            shell, [funcs[0], funcs[1], everywhere], root, own, on_main)
        check("sg9 with blocked-tasks dropped from main's arm too, the main case "
              "of sg4 is red (a blocked task no longer fails it): code=%r "
              "mutated=%r" % (code, everywhere != funcs[2]),
              everywhere != funcs[2] and code == 0)
        unchecked = funcs[2].replace(
            'blocked_outside_phase "$_plan" "$_phase" || _gate_rc=1', ':')
        code, out, calls = _run_status_gate(
            shell, [funcs[0], funcs[1], unchecked], root, other, ci_branch)
        check("sg10 with the other-phase check removed, the case of sg2 is red "
              "(a blocked task of another phase passes): code=%r mutated=%r"
              % (code, unchecked != funcs[2]),
              unchecked != funcs[2] and code == 0)
    finally:
        remove_tree(root)


# --- the live-plan window reads the evidence the full plan reads ---------------
# The report leg renders a WINDOW of this repo's own plan, and it is the one leg
# whose page carries real evidence. Written outside any checkout under a path
# that is not record-shaped, the renderer resolved the window's own directory as
# its project, read no ledger there, and the page showed every pointer as
# dangling - a status the real plan never shows - while validation and the
# browser check both passed. These cases are the WIRING: they RUN the window step
# verify.sh runs (its shell function cut out of the shipped file, against this
# repo's real plan) and then ask the renderer's own evidence reader of both plans,
# independently of the step's own comparison. Which phases the window keeps, and
# the step refusing a window whose evidence reads differently - its command exiting
# 1 and naming the dangling pointers (pw22, with pw23 its agreeing twin) - are the
# tool's and are cased over a fixture plan in tests/test_plan_window.py: this
# repo's plan moves with every merged phase, so a case over it cannot pin a
# selection, and lw2 sees a refusal only when the live plan happens to produce one.
_LIVE_WINDOW_FUNC = "live_plan_window"
# The tool the step runs, named whole so lw0 can count it in the function.
_LIVE_WINDOW_TOOL = os.path.join("tools", "plan-window.py")


def _live_window_shell():
    """A POSIX shell to run the step under: dash when there is one, else sh."""
    return shutil.which("dash") or shutil.which("sh")


def shell_spelled(path, sep=None):
    """`path` as a POSIX shell will execute it, for a platform whose separator
    is `sep` (this one's by default).

    A shell looks a command name holding no `/` up on PATH, so a native Windows
    path - backslashes only - is never run as a path: dash answers `not found`.
    The forward-slash form is the one `cygpath -m` prints, which verify.sh hands
    a native program, and the one the suites in tests/ give Git Bash for an
    interpreter; the MSYS runtime executes it."""
    sep = os.sep if sep is None else sep
    return path if sep == "/" else path.replace(sep, "/")


def _run_live_window(shell, func_text, workdir, cwd=None, executable=None,
                     sep=None):
    """(exit code, output) of the window step run into `workdir`, from `cwd`
    (REPO by default).

    `python3` is a function calling this interpreter, or `executable`, either
    one passed through `shell_spelled` for a separator `sep` - which is what
    verify.sh does itself when the name on PATH does not run - so the step meets
    the interpreter the suite is running under, on every runner."""
    script = ("python3() { \"$LW_PY\" \"$@\"; }\n" + func_text
              + "%s \"$LW_DIR\"\n" % (_LIVE_WINDOW_FUNC,))
    env = dict(os.environ)
    env["LW_PY"] = shell_spelled(
        sys.executable if executable is None else executable, sep)
    env["LW_DIR"] = os.path.join(workdir, "live-window")
    done = subprocess.run([shell, "-c", script], cwd=REPO if cwd is None else cwd,
                          env=env,
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    return done.returncode, done.stdout.decode("utf-8", "replace")


def _evidence_of(manifest_path):
    """What the report's evidence reader answers for the plan at the path, read
    with the boundary render-report.py hands it. The renderer's third-place
    argument (`full_run`, a question to git) is not passed, as plan-window's own
    reading does not pass it, so the comparisons below do not cover it."""
    import _evidence_io
    import _evidence_view
    import _manifest_io
    manifest = _manifest_io.load_manifest(manifest_path)
    return _evidence_view.load_evidence(
        manifest, manifest_path,
        boundary=_evidence_io.boundary_for(manifest_path))


def _view_word(view):
    return (view["key"], [k for k, _w in view["flags"]])


def _window_disagreements(full, window):
    """Each way the window's evidence reads differently from the full plan's.

    Per subject, because the chip sets alone could agree while a task the window
    kept had lost its run to another status."""
    if window is None or full is None:
        return ([] if window is None and full is None
                else ["evidence: full %r, window %r"
                      % (full is not None, window is not None)])
    out = []
    for field in ("keys", "flags"):
        if window[field] != full[field]:
            out.append("%s: full %r, window %r" % (field, full[field], window[field]))
    for kind in ("tasks", "phases"):
        for sid in sorted(window[kind]):
            mine = window[kind][sid]
            theirs = full[kind].get(sid)
            if kind == "phases":
                mine = mine["own"]
                theirs = theirs["own"] if theirs is not None else None
            if theirs is None or _view_word(mine) != _view_word(theirs):
                out.append("%s %s: full %r, window %r"
                           % (kind, sid, theirs and _view_word(theirs),
                              _view_word(mine)))
    return out


def _live_window_cases(check):
    from _suite import remove_tree
    with io.open(os.path.join(REPO, VERIFY_REL), encoding="utf-8") as fh:
        source = fh.read()
    func = shell_function_text(source, _LIVE_WINDOW_FUNC)
    legs = shell_function_text(source, "rendered_plan_legs") or ""
    calls = legs.count("%s \"$WORKDIR/live-window\"" % (_LIVE_WINDOW_FUNC,))
    renders = legs.count("\"$WORKDIR/live-window/docs/audit/audit-plan.json\"")
    tool = (func or "").count("python3 %s docs/audit/audit-plan.json \"$1\""
                              % (_LIVE_WINDOW_TOOL.replace(os.sep, "/"),))
    check("lw0 the window step is a function of the shipped script that runs the "
          "window tool once over the plan's record path, the report leg calls it "
          "once, and the leg renders the plan it writes under a record-shaped "
          "path: function %r, tool runs %d, calls %d, record-shaped renders %d"
          % (func is not None, tool, calls, renders),
          func is not None and tool == 1 and calls == 1 and renders >= 1)
    shell = _live_window_shell()
    if func is None or shell is None:
        check("lw1 a POSIX shell and the window step to run under it: shell %r, "
              "function %r" % (shell, func is not None), False)
        return
    ran = os.path.basename(shell)
    full_path = os.path.join(REPO, "docs", "audit", "audit-plan.json")
    root = tempfile.mkdtemp(prefix="live-window-selftest-")
    try:
        # The full plan is read BEFORE the step, and once more, AFTER it, only when
        # the two readings disagree. The step reads its own snapshot partway
        # through, so the re-read rules out a ledger row that landed between the
        # first reading and that snapshot: the window and the re-read both hold
        # that row. It cannot rule out a row landing between the snapshot and the
        # re-read, which makes the re-read newer than the window, so in a checkout
        # where a drive appends rows while this runs, a disagreement can survive
        # the re-read with no defect behind it. The re-read narrows that race; it
        # does not close it.
        full = _evidence_of(full_path)
        code, out = _run_live_window(shell, func, os.path.join(root, "ok"))
        window_root = os.path.join(root, "ok", "live-window")
        window_path = os.path.join(window_root, "docs", "audit", "audit-plan.json")
        written = os.path.isfile(window_path)
        project = _output.project_of_manifest(window_path) if written else None
        check("lw1 the shipped window step, run under %s against this repo's "
              "plan, exits 0 and writes its plan under a record-shaped path "
              "whose project is the window itself: code=%r project=%r out=%r"
              % (ran, code, project, out[-1500:]),
              code == 0 and written
              and os.path.realpath(project or "") == os.path.realpath(window_root))
        if code != 0 or not written:
            return
        window = _evidence_of(window_path)
        diff = _window_disagreements(full, window)
        reread = bool(diff)
        if reread:
            full = _evidence_of(full_path)
            diff = _window_disagreements(full, window)
        check("lw2 every subject the window keeps reads as the full plan reads "
              "it, and the chip sets are the full plan's - asked of the "
              "report's own evidence reader, not of the step: %d disagreement(s) "
              "over %d task(s)%s, first %r"
              % (len(diff), len((window or {}).get("tasks") or {}),
                 " after a re-read of the full plan" if reread else "", diff[:6]),
              window is not None and diff == [])
        # THE FIXTURE-VALUE CASE: lw2 compares two readings, and two readings
        # that both found no ledger agree perfectly. The window must hold runs
        # the reader actually resolved, and no pointer it cannot.
        found = sorted(set(v["key"] for v in ((window or {}).get("tasks") or {})
                           .values()))
        full_keys = (full or {}).get("keys") or []
        check("lw3 ...and the window's reading resolved runs - a ledger was read "
              "and some task's pointer reached a recorded run - with no dangling "
              "pointer the full plan lacks: files=%r keys=%r full keys=%r"
              % ((window or {}).get("files"), found, full_keys),
              window is not None and (window.get("files") or 0) > 0
              and any(k not in ("no-evidence", "dangling") for k in found)
              and ("dangling" not in found or "dangling" in full_keys))
    finally:
        remove_tree(root)


# The interpreter as a Windows runner hands it over: a native path, backslashes
# only. These cases feed it to the step on any OS, because the defect is visible
# on posix too: a shell looks a command name with no `/` in it up on PATH.
_WINDOWS_INTERPRETER = "C:\\hostedtoolcache\\windows\\Python\\3.12.10\\x64\\python3.exe"

# The cases the run half of `_live_window_spelling_cases` holds, each named as
# skipped where that half cannot run. lw6 holds this tuple to the ids the half
# really prints, so a case added to it without a row here is red where it runs.
_LW_RUN_HALF = ("lw5", "lw5w")


def _live_window_spelling_cases(check, splitdrive=None):
    """The spelling cases. `splitdrive` stands in for `os.path.splitdrive` so lw6
    can take the branch a drive-reading path module takes on any platform."""
    from _harness import skip
    from _suite import remove_tree
    splitdrive = splitdrive or os.path.splitdrive
    mixed = _WINDOWS_INTERPRETER.replace("\\", "/")
    check("lw4 a Windows-shaped interpreter is spelled for the shell in the "
          "forward-slash form `cygpath -m` prints, and a posix path is left as "
          "it is: %r / %r"
          % (shell_spelled(_WINDOWS_INTERPRETER, "\\"),
             shell_spelled("/usr/bin/python3", "/")),
          shell_spelled(_WINDOWS_INTERPRETER, "\\") == mixed
          and shell_spelled("/usr/bin/python3", "/") == "/usr/bin/python3")
    # The run half needs a directory named like a drive, relative to the cwd, so
    # the forward-slash spelling resolves to a stand-in there. Only a path module
    # that reads `C:` as a drive cannot hold one - and there lw1 runs the real
    # interpreter in this very spelling. Both cases the run half holds stand on
    # that directory, so each is named as skipped: returning after one would
    # leave its twin with no line at all on exactly the platform that skips.
    drive_named = splitdrive(mixed)[0] != ""
    if drive_named:
        for label in _LW_RUN_HALF:
            skip(check, label, "this platform's path module reads `C:` as a "
                 "drive, so no directory under a scratch root can carry that "
                 "name; lw1 runs the real interpreter through the same spelling "
                 "here", drive_named)
        return
    shell = _live_window_shell()
    if shell is None:
        check("lw5 a POSIX shell to run the window step's interpreter under: "
              "none on PATH", False)
        return
    ran = os.path.basename(shell)
    root = tempfile.mkdtemp(prefix="live-window-spelling-")
    try:
        stand_in = os.path.join(root, *mixed.split("/"))
        os.makedirs(os.path.dirname(stand_in))
        with io.open(stand_in, "w", encoding="utf-8", newline="\n") as fh:
            fh.write('#!/bin/sh\nexec "%s" "$@"\n' % (sys.executable,))
        os.chmod(stand_in, 0o755)
        step = ("%s() { python3 -c 'import sys; print(\"ran \" + sys.argv[1])' "
                "\"$1\"; }\n" % (_LIVE_WINDOW_FUNC,))
        code, out = _run_live_window(shell, step, root, cwd=root,
                                     executable=_WINDOWS_INTERPRETER, sep="\\")
        check("lw5 the window step, handed a Windows-shaped interpreter, runs it "
              "under %s - the step's `python3` reaches the interpreter through "
              "the spelling lw4 pins: code=%r out=%r" % (ran, code, out[-600:]),
              code == 0
              and out.strip() == "ran %s" % (os.path.join(root, "live-window"),))
        # The twin that tells the fix from the defect: the same interpreter handed
        # over as it is - what the step did before the spelling - is the CI
        # failure, reproduced here, so lw5 passing is the spelling's doing.
        code_raw, out_raw = _run_live_window(shell, step, root, cwd=root,
                                             executable=_WINDOWS_INTERPRETER,
                                             sep="/")
        check("lw5w ...and the same interpreter handed over unspelled is looked "
              "up on PATH and not found under %s, the failure the spelling "
              "removes: code=%r out=%r" % (ran, code_raw, out_raw[-600:]),
              code_raw != 0 and "not found" in out_raw
              and "ran " not in out_raw)
    finally:
        remove_tree(root)


def _case_ids(run):
    """The case ids `run(check)` reports, in order - the first word of each label,
    the token a skipped case keeps across platforms."""
    ids = []
    run(lambda label, *_rest: ids.append(label.split()[0]))
    return ids


def _live_window_skip_parity_cases(check):
    """The spelling cases, run for real, and lw6: the branch that skips the run
    half reports every case id the branch that runs it reports, so no case falls
    silent on the platform that skips. Taken where the run half can run, since
    the comparison needs both branches; elsewhere lw6 is itself named skipped."""
    from _harness import skip
    real = []

    def recording(label, *rest):
        real.append(label.split()[0])
        return check(label, *rest)

    _live_window_spelling_cases(recording)
    mixed = _WINDOWS_INTERPRETER.replace("\\", "/")
    if os.path.splitdrive(mixed)[0] != "":
        skip(check, "lw6", "this platform's path module reads `C:` as a drive, "
             "so only the skipping branch runs here and there is no running "
             "branch to compare it with; the posix legs hold it", True)
        return
    skipped = _case_ids(lambda c: _live_window_spelling_cases(
        c, splitdrive=lambda p: ("C:", p[2:])))
    check("lw6 the branch that skips the run half names every case the running "
          "branch reports, each as its own line: running %r, skipping %r"
          % (real, skipped),
          skipped == real and set(_LW_RUN_HALF) <= set(real))


# --- the slices ci.yml runs against the slices verify.sh lists: the cases ------
_SLICE_CLAUSE = ("a slice ci.yml names that verify.sh --list does not print is "
                 "red, a per-run slice no job runs is red, and shards that do not "
                 "cover 1..N are red")
_SLICE_RUN_CLAUSE = ("verify.sh --only lint under dash leaves no verify-* "
                     "directory in TMPDIR, and --list prints exactly the slices "
                     "the run calls execute")

# A workflow of the shape ci.yml has: a guard job, a sharded sweep job whose
# slice and shard come from its matrix, plain jobs naming their slices, and a
# job only the release tier runs.
_SLICE_CI = """\
on:
  workflow_dispatch:
    inputs:
      tier:
        default: per-run
jobs:
  verified:
    timeout-minutes: 5
    steps:
      - run: python tools/ci-verified.py --sha "$GITHUB_SHA"
  selftests:
    timeout-minutes: 26
    strategy:
      matrix:
        os: [ubuntu-latest, windows-latest]
        slice: [selftests, selftests-stress]
        shard: [1, 2, 3]
        exclude:
          - os: windows-latest
            slice: selftests-stress
    steps:
      - uses: actions/checkout@v5
      - run: sh tools/verify.sh --only ${{ matrix.slice }} --shard ${{ matrix.shard }}/3
  lint:
    timeout-minutes: 5
    steps:
      - run: sh tools/verify.sh --only lint,runner
  resample:
    if: ${{ !cancelled() && inputs.tier == 'release' }}
    timeout-minutes: 40
    steps:
      - run: sh tools/verify.sh --only resample
"""
_SLICE_LISTED = {"selftests": "per-run", "selftests-stress": "per-run",
                 "lint": "per-run", "runner": "per-run",
                 "release": "release", "resample": "release"}


def _slice_cases(check):
    clean = slice_drift(_SLICE_CI, _SLICE_LISTED) + shard_matrix_drift(_SLICE_CI)
    check("sv0 %s (THE ALLOW CASE: a workflow running every per-run slice, with "
          "a full shard matrix and a release-only slice no job runs, is clean: "
          "%r)" % (_SLICE_CLAUSE, clean), clean == [])

    unknown = slice_drift(_SLICE_CI.replace("--only lint,runner",
                                            "--only lint,runner,lnt"),
                          _SLICE_LISTED)
    check("sv1 %s (a job naming a slice the list does not print is named: %r)"
          % (_SLICE_CLAUSE, unknown),
          [s for s, _why in unknown] == ["lnt"])

    listed = dict(_SLICE_LISTED, js="per-run")
    unrun = slice_drift(_SLICE_CI, listed)
    check("sv2 %s (a per-run slice no job runs is named: %r)"
          % (_SLICE_CLAUSE, unrun), [s for s, _why in unrun] == ["js"])

    # A per-run slice that only the release-tier job runs is unrun on every
    # ordinary run, which is the same gap as no job at all.
    release_only = slice_drift(
        _SLICE_CI.replace("--only lint,runner", "--only lint"),
        _SLICE_LISTED.copy())
    tiered = slice_drift(
        _SLICE_CI.replace("--only lint,runner", "--only lint")
                 .replace("--only resample", "--only resample,runner"),
        _SLICE_LISTED)
    check("sv3 %s (a per-run slice dropped from its job, and one left only to "
          "the release-tier job, are both named: %r / %r)"
          % (_SLICE_CLAUSE, release_only, tiered),
          [s for s, _why in release_only] == ["runner"]
          and [s for s, _why in tiered] == ["runner"])

    short = shard_matrix_drift(_SLICE_CI.replace("shard: [1, 2, 3]",
                                                 "shard: [1, 2]"))
    over = shard_matrix_drift(_SLICE_CI.replace("shard: [1, 2, 3]",
                                                "shard: [1, 2, 3, 4]"))
    check("sv4 %s (a matrix missing part 3 of 3, and one listing a part 4 of 3, "
          "are both named: %r / %r)" % (_SLICE_CLAUSE, short, over),
          len(short) >= 1 and any("3" in why for _s, why in short)
          and len(over) >= 1 and any("4" in why for _s, why in over))

    # Read as GitHub reads the matrix: an exclude that drops one part of one
    # slice leaves that slice short on that runner, though every list still
    # carries all three values.
    holed = shard_matrix_drift(_SLICE_CI.replace(
        "        exclude:\n",
        "        exclude:\n          - os: windows-latest\n"
        "            shard: 2\n"))
    check("sv5 %s (an exclude removing part 2 on one runner leaves that "
          "runner's slice short, and it is named: %r)" % (_SLICE_CLAUSE, holed),
          len(holed) >= 1 and any("windows-latest" in s or "windows-latest" in why
                                  for s, why in holed))

    # The shape ci.yml really has: cells named by a `leg` axis, and `include` rows
    # that add the slice to every cell of a leg because they overwrite no listed
    # value. Read as plain extra cells - the old reading - the slices would ride on
    # three cells with no os and no shard, and the real cells would resolve no slice.
    by_leg = _SLICE_CI.replace(
        "        slice: [selftests, selftests-stress]\n",
        "        leg: [plain, stress]\n").replace(
        "            slice: selftests-stress\n",
        "            leg: stress\n")
    by_leg = by_leg.replace(
        "          - os: windows-latest\n            leg: stress\n",
        "          - os: windows-latest\n            leg: stress\n"
        "        include:\n          - leg: plain\n            slice: selftests\n"
        "          - leg: stress\n            slice: selftests-stress\n")
    legged = job_slices(by_leg)
    cells = [(r["cell"].get("leg"), r["cell"].get("slice"), r["shard"])
             for j in legged["jobs"] if j["job"] == "selftests" for r in j["runs"]]
    alone = _matrix_cells(["        matrix:", "          os: [a, b]",
                           "          include:", "            - os: c",
                           "              extra: x"])
    check("sv11 %s (an `include` row joins every cell it overwrites nothing in, so "
          "each leg's cells carry its slice and the workflow is clean; one naming a "
          "value the matrix does not list is a cell of its own: %r / %r / %r)"
          % (_SLICE_CLAUSE, sorted(set(cells)), legged["problems"], alone),
          len(cells) == 9 and legged["problems"] == []
          and set((leg, sl) for leg, sl, _s in cells)
          == set([("plain", "selftests"), ("stress", "selftests-stress")])
          and slice_drift(by_leg, _SLICE_LISTED) == []
          and shard_matrix_drift(by_leg) == []
          and alone["cells"] == [{"os": "a"}, {"os": "b"}, {"os": "c", "extra": "x"}])

    # A PART COUNT PER RUNNER FAMILY, the shape ci.yml has once the two families
    # stop sharing one: the total is a matrix value an `include` row keyed by `os`
    # adds, and an `exclude` drops the parts the smaller family does not have. Each
    # family is still held to every part of ITS total - a reader taking one total
    # for the whole job would call the smaller family short, and a forgotten
    # exclude, or a family's total raised with no part added, must each be named.
    per_family = _SLICE_CI.replace(
        "          - os: windows-latest\n            slice: selftests-stress\n",
        "          - os: windows-latest\n            slice: selftests-stress\n"
        "          - os: ubuntu-latest\n            shard: 3\n"
        "        include:\n          - os: ubuntu-latest\n            parts: 2\n"
        "          - os: windows-latest\n            parts: 3\n").replace(
        "${{ matrix.shard }}/3", "${{ matrix.shard }}/${{ matrix.parts }}")
    no_exclude = per_family.replace(
        "          - os: ubuntu-latest\n            shard: 3\n", "")
    raised = per_family.replace("            parts: 3\n", "            parts: 4\n")
    unset = per_family.replace(
        "          - os: windows-latest\n            parts: 3\n", "")
    fam_clean = slice_drift(per_family, _SLICE_LISTED) + shard_matrix_drift(
        per_family)
    fam_parts = (family_shard_parts(per_family, "ubuntu"),
                 family_shard_parts(per_family, "windows"))
    fam_over, fam_short = (shard_matrix_drift(no_exclude),
                           shard_matrix_drift(raised))
    fam_unset = slice_drift(unset, _SLICE_LISTED)
    check("sv16 %s (a part count per runner family - two on one, three on the "
          "other - is clean and each family runs every part of its own total; a "
          "missing exclude asks the smaller family for a part it does not have, a "
          "raised total leaves a part unrun, and a family with no total is a "
          "named job problem: %r / %r / %r / %r / %r)"
          % (_SLICE_CLAUSE, fam_clean, fam_parts, fam_over, fam_short, fam_unset),
          per_family.count("matrix.parts") == 1 and no_exclude != per_family
          and raised != per_family and unset != per_family
          and fam_clean == []
          and fam_parts == ({"selftests": [(1, 2), (2, 2)],
                             "selftests-stress": [(1, 2), (2, 2)]},
                            {"selftests": [(1, 3), (2, 3), (3, 3)]})
          and sorted(s for s, _w in fam_over)
          == ["selftests (os=ubuntu-latest, slice=selftests, --only selftests)",
              "selftests (os=ubuntu-latest, slice=selftests-stress, "
              "--only selftests-stress)"]
          and all("part(s) [3] of 2" in w for _s, w in fam_over)
          and [s for s, _w in fam_short]
          == ["selftests (os=windows-latest, slice=selftests, --only selftests)"]
          and "part(s) [4] never run" in fam_short[0][1]
          and len(fam_unset) == 3
          and set(s for s, _w in fam_unset) == set(["selftests (job)"]))

    # A job's `if:` is held to what it reduces to, not to whether it mentions the
    # release tier: a condition that is false, or true on a push only, leaves its
    # slices unrun on an ordinary run while the job still reads as per-run.
    def with_if(cond):
        text = _SLICE_CI.replace("  lint:\n    timeout-minutes: 5\n",
                                 "  lint:\n    if: %s\n    timeout-minutes: 5\n"
                                 % (cond,))
        assert text != _SLICE_CI, "the lint job's header moved in the fixture"
        return text

    guard = "${{ !cancelled() && needs.verified.outputs.run == '' }}"
    tiered_guard = ("${{ !cancelled() && needs.verified.outputs.run == '' && "
                    "inputs.tier == 'release' }}")
    release_job = _SLICE_CI.replace("${{ !cancelled() && inputs.tier == 'release' }}",
                                    tiered_guard)
    assert release_job != _SLICE_CI, "the resample job's condition moved"
    never = slice_drift(with_if("${{ false }}"), _SLICE_LISTED)
    push_only = slice_drift(with_if("${{ github.event_name == 'push' }}"),
                            _SLICE_LISTED)
    guarded = slice_drift(with_if(guard), _SLICE_LISTED)
    released = slice_drift(release_job, _SLICE_LISTED)
    check("sv12 a per-run job carrying `if: ${{ false }}` and one carrying a "
          "push-only condition are each reported by slice_drift naming the job, "
          "while the verified-run guard alone and with the release-tier term "
          "report nothing (%r / %r / %r / %r)" % (never, push_only, guarded,
                                                  released),
          [(s, w) for s, w in never if s == "lint (job)"]
          and all("cannot be proved" in w for s, w in never if s == "lint (job)")
          and [s for s, _w in push_only if s.endswith("(job)")] == ["lint (job)"]
          and guarded == [] and released == [])

    unread = slice_drift(_SLICE_CI, None)
    check("sv6 %s (a list that could not be read is a named problem, never an "
          "empty verdict: %r)" % (_SLICE_CLAUSE, unread), len(unread) == 1)

    real = parity()
    check("sv7 %s (THE LIVE CLAIM: ci.yml against the real `verify.sh --list` - "
          "%d slice(s) listed, %d job(s) read, and the counts are what keep an "
          "unread list or workflow from passing: %r)"
          % (_SLICE_CLAUSE, real["counts"]["slices"], real["counts"]["jobs"],
             real["slices"]),
          real["slices"] == [] and real["counts"]["slices"] > 0
          and real["counts"]["jobs"] > 0)

    absent = parity(os.path.join(REPO, "no-such-repo-dir"))
    check("sv8 %s (a tree with no runner and no workflow is a NAMED failure, not "
          "a clean verdict over nothing: %r)" % (_SLICE_CLAUSE, absent["slices"]),
          len(absent["slices"]) >= 1
          and any("could not be read" in why or "not there" in why
                  for _s, why in absent["slices"]))

    # Every other verdict `parity()` renders has its own cases call it directly,
    # and its live claim asks the real tree, which is clean; so a verdict replaced
    # by an empty list, or asked of this checkout instead of the tree `parity()`
    # was handed, would leave both green. Over a tree holding none of the files
    # each one reads, each must arrive carrying a finding.
    wired = ("selector", "failmodes", "job_timeouts", "runner_images",
             "lint_dirs", "stale_exemptions", "job_cap")
    check("sv20 every verdict `parity()` renders besides the slices is asked of "
          "the tree `parity()` is handed and reaches its result: over a tree with "
          "none of their files, each carries a finding (findings per verdict: %r)"
          % (dict((k, len(absent[k])) for k in wired),),
          all(absent[k] for k in wired))

    clean = {"slices": [], "selector": [], "failmodes": [], "job_timeouts": [],
             "runner_images": [], "lint_dirs": [],
             "stale_exemptions": [], "job_cap": [],
             "counts": {"slices": 3, "jobs": 2}}
    for key, row, needle in (("slices", ("js", "no job runs it"), "js"),
                             ("selector", ("js on posix", "neither"), "js on posix"),
                             ("failmodes", ("guard-edits / PreToolUse", "why"),
                              "guard-edits / PreToolUse"),
                             ("job_timeouts", ("lint", "no bound"), "lint"),
                             ("runner_images", ("e2e", "floats"), "e2e"),
                             ("lint_dirs", ("vermin", "no tests"), "vermin"),
                             ("stale_exemptions", ("GONE", "outlived"), "GONE"),
                             ("job_cap", ("release tier", "over"),
                              "release tier")):
        buf = io.StringIO()
        code = render(dict(clean, **{key: [row]}), stream=buf)
        check("sv9 %s (a %s finding alone exits 1 and names its subject, so no "
              "kind of finding can hide behind the others being clean: %r)"
              % (_SLICE_CLAUSE, key, buf.getvalue()[-160:]),
              code == 1 and needle in buf.getvalue()
              and "every slice ci.yml names" not in buf.getvalue())
    buf = io.StringIO()
    code = render(clean, stream=buf)
    check("sv10 %s (and a clean verdict exits 0 saying what was checked - "
          "'nothing to report' must not read like 'nothing was compared': %r)"
          % (_SLICE_CLAUSE, buf.getvalue()),
          code == 0 and "every slice ci.yml names" in buf.getvalue()
          and "3 slice(s)" in buf.getvalue())

    # A STEP'S `if:` IS READ AS THE JOB'S IS. A job may run on every run and
    # still skip the step carrying its verify.sh call; read by the job's
    # condition alone, that step's slices are counted as run on runs that skip
    # them. The allow case first: the guard term on the step is the same proof
    # the job-level guard is (and is red under a reader that refuses every
    # step condition).
    lint_step = "      - run: sh tools/verify.sh --only lint,runner\n"
    guarded = _SLICE_CI.replace(
        lint_step, "      - if: ${{ needs.verified.outputs.run == '' }}\n"
                   "        run: sh tools/verify.sh --only lint,runner\n")
    guarded_runs = [r["tiers"] for j in job_slices(guarded)["jobs"]
                    if j["job"] == "lint" for r in j["runs"]]
    check("sv21 %s (THE ALLOW CASE: a verify step guarded by the verified "
          "commit's output alone runs on every run, as a job carrying that guard "
          "does: %r, %r)" % (_SLICE_CLAUSE, slice_drift(guarded, _SLICE_LISTED),
                             guarded_runs),
          _SLICE_CI.count(lint_step) == 1
          and slice_drift(guarded, _SLICE_LISTED) == []
          and guarded_runs == [("per-run", "release")])

    pushed = _SLICE_CI.replace(
        lint_step, "      - if: ${{ github.event_name == 'push' }}\n"
                   "        run: sh tools/verify.sh --only lint,runner\n")
    pushed_found = slice_drift(pushed, _SLICE_LISTED)
    check("sv22 %s (a verify step whose own condition cannot be proved to hold "
          "on every run is the job's finding, and the slices it carries are not "
          "counted as run: %r)" % (_SLICE_CLAUSE, pushed_found),
          sorted(s for s, _w in pushed_found)
          == ["lint", "lint (job)", "runner"]
          and any("step" in w for s, w in pushed_found if s == "lint (job)"))

    tiered_step = _SLICE_CI.replace(
        lint_step, "      - if: ${{ inputs.tier == 'release' }}\n"
                   "        run: sh tools/verify.sh --only lint,runner\n")
    tiered_found = slice_drift(tiered_step, _SLICE_LISTED)
    check("sv23 %s (a verify step only a release-tier run reaches makes its "
          "slices release-only, as the release-tier job does: %r)"
          % (_SLICE_CLAUSE, tiered_found),
          sorted(s for s, _w in tiered_found) == ["lint", "runner"]
          and all("only the release tier" in w for _s, w in tiered_found))

    # THE FORM ci.yml WRITES: `- name:` opens the step and `if:` follows it at the
    # same depth. The cases above open the step with `- if:`, so a reader that found
    # a step's keys only on its opening line would pass them and read ci.yml's verify
    # steps as unconditioned. Both directions, in this form.
    def named(cond):
        text = _SLICE_CI.replace(
            lint_step, "      - name: verify slices\n"
                       "        if: %s\n"
                       "        shell: bash\n"
                       "        run: sh tools/verify.sh --only lint,runner\n" % (cond,))
        assert text != _SLICE_CI, "the lint step moved in the fixture"
        return text

    named_guarded = named("${{ needs.verified.outputs.run == '' }}")
    named_pushed = slice_drift(named("${{ github.event_name == 'push' }}"),
                               _SLICE_LISTED)
    named_runs = [r["tiers"] for j in job_slices(named_guarded)["jobs"]
                  if j["job"] == "lint" for r in j["runs"]]
    check("sv24 %s (a verify step written `- name:` first with its `if:` below, as "
          "ci.yml writes it, is read by that `if:`: the verified-commit guard runs on "
          "every run, and a push-only condition is the job's finding: %r / %r / %r)"
          % (_SLICE_CLAUSE, slice_drift(named_guarded, _SLICE_LISTED), named_runs,
             named_pushed),
          slice_drift(named_guarded, _SLICE_LISTED) == []
          and named_runs == [("per-run", "release")]
          and sorted(s for s, _w in named_pushed) == ["lint", "lint (job)", "runner"]
          and any("step" in w for s, w in named_pushed if s == "lint (job)"))

    # A SLICE IS NEVER THE THING ALLOWED TO FAIL (`_may_fail`). Red: the verify step
    # carrying `continue-on-error`, literal or an expression, and the job carrying it.
    def tolerated_step(value):
        return _SLICE_CI.replace(
            lint_step, "      - name: verify slices\n"
                       "        continue-on-error: %s\n"
                       "        run: sh tools/verify.sh --only lint,runner\n" % (value,))

    tolerant = [slice_drift(tolerated_step(v), _SLICE_LISTED)
                for v in ("true", "${{ needs.verified.outputs.run != '' }}")]
    tolerant_job = slice_drift(_SLICE_CI.replace(
        "  lint:\n    timeout-minutes: 5\n",
        "  lint:\n    continue-on-error: true\n    timeout-minutes: 5\n"), _SLICE_LISTED)
    check("sv25 a verify step carrying `continue-on-error: true`, one carrying an "
          "expression that may be true, and a slice-running job carrying it are each "
          "the job's finding naming the key: %r / %r" % (tolerant, tolerant_job),
          all([s for s, _w in found] == ["lint (job)"]
              and "continue-on-error" in found[0][1] for found in tolerant)
          and [s for s, _w in tolerant_job] == ["lint (job)"]
          and "continue-on-error" in tolerant_job[0][1])

    # THE ALLOW CASE, red under a reader that refuses the key wherever it sits: the
    # seed's shape - a step that runs no verify.sh tolerated on an expression, beside
    # the verify step - and a verify step whose value is a literal false.
    seed_shape = _SLICE_CI.replace(
        lint_step, "      - name: install\n"
                   "        id: install\n"
                   "        continue-on-error: ${{ needs.verified.outputs.run != '' }}\n"
                   "        uses: ./.github/actions/browser-install\n"
                   "      - name: verify slices\n"
                   "        if: ${{ needs.verified.outputs.run == '' }}\n"
                   "        run: sh tools/verify.sh --only lint,runner\n")
    falsy = tolerated_step("false")
    check("sv26 (THE ALLOW CASE for sv25) a step that runs no verify.sh may carry "
          "`continue-on-error`, and a verify step may carry it as a literal false: "
          "%r / %r" % (slice_drift(seed_shape, _SLICE_LISTED),
                       slice_drift(falsy, _SLICE_LISTED)),
          seed_shape != _SLICE_CI and falsy != _SLICE_CI
          and slice_drift(seed_shape, _SLICE_LISTED) == []
          and slice_drift(falsy, _SLICE_LISTED) == [])

    # A FLOW-STYLE STEP is not read, so it is a finding of its own: the verify step
    # written `- { ... }` and allowed to fail, and one that runs nothing. sv26 above
    # is this case's allow side - a reader taking every step for flow style turns
    # it red.
    flows = [_SLICE_CI.replace(lint_step, step) for step in (
        "      - { name: verify slices, continue-on-error: true, "
        "run: sh tools/verify.sh --only lint,runner }\n",
        "      - { uses: actions/checkout@v5 }\n" + lint_step)]
    flow_found = [[w for s, w in slice_drift(t, _SLICE_LISTED)
                   if s == "lint (job)" and "flow-style" in w] for t in flows]
    check("sv27 a flow-style step is the job's finding, once, naming its line - "
          "whether it would run verify.sh or not - never a step read as running "
          "nothing: %r" % (flow_found,),
          all(t != _SLICE_CI for t in flows)
          and [len(f) for f in flow_found] == [1, 1]
          and "continue-on-error: true" in flow_found[0][0]
          and "actions/checkout@v5" in flow_found[1][0])


# THE WINDOWS PART COUNT, pinned rather than read, because the windows sweep cells
# are the run's critical path and the count is what its wall clock rests on: a
# matrix narrowed back to fewer parts is still complete, so shard_matrix_drift
# accepts it, and only this pin names it. The linux legs' count is not pinned -
# shard_matrix_drift holds each family to every part of its own total either way,
# and job_cap_drift fails a count that would push a run's jobs past the cap.
# The code-page leg (a slice `encoding_sweep_shape` reads as a sweep under
# `--encoding`) has a count of its own: per run it sweeps a selection, split into
# the fewest parts that each carry less than a plain part, so its cells end first.
# Nothing here re-derives that from the cost table; the pin holds the count the
# split printed when it was chosen.
WINDOWS_SHARDS = 5
WINDOWS_ENCODING_SHARDS = 3
_CI_SHAPE_CLAUSE = ("every slice a per-run job of ci.yml runs is one `verify.sh "
                    "--list` prints, each piece of the manifest-validation work is "
                    "run by one of them, and the Windows sweep cells run parts "
                    "1..%d of %d of each slice, 1..%d of %d of the code-page leg's"
                    % (WINDOWS_SHARDS, WINDOWS_SHARDS, WINDOWS_ENCODING_SHARDS,
                       WINDOWS_ENCODING_SHARDS))


def _ci_shape_findings(text, listed):
    """[(subject, why)] for the live claim the ci-shape cases make, over a
    workflow `text` and a parsed `verify.sh --list`."""
    named = per_run_named(text, listed["tiers"])
    windows = family_shard_parts(text, "windows")
    if named is None or windows is None:
        return [("ci.yml", "its jobs could not be read")]
    out = [(name, "a per-run job (%s) runs it and `verify.sh --list` does not "
            "print it" % (", ".join(jobs),))
           for name, jobs in sorted(named.items()) if name not in listed["tiers"]]
    for piece, slices in manifest_work_slices(listed):
        if not slices:
            out.append((piece, "no slice `verify.sh --list` prints runs it"))
        elif not [s for s in slices if s in named]:
            out.append((piece, "run only by slice(s) %s, which no per-run job "
                        "runs" % (", ".join(slices),)))
    if not windows:
        out.append(("windows", "no sharded sweep cell runs on a windows runner"))
    for name, parts in sorted(windows.items()):
        total = (WINDOWS_ENCODING_SHARDS
                 if encoding_sweep_shape(listed["commands"].get(name, []))
                 else WINDOWS_SHARDS)
        if set(parts) != set((i, total) for i in range(1, total + 1)):
            out.append(("windows %s" % (name,), "its cells run parts %r, not "
                        "1..%d of %d" % (parts, total, total)))
    return out


def _ci_shape_cases(check):
    listed, problem = verify_list()
    try:
        with io.open(os.path.join(REPO, CI_REL), encoding="utf-8") as fh:
            text = fh.read()
    except (IOError, OSError, UnicodeDecodeError) as exc:
        text, problem = None, problem or "ci.yml could not be read: %s" % (exc,)
    if listed is None or text is None:
        check("sv13 %s (the runner's list or the workflow could not be read, so "
              "nothing was compared: %r)" % (_CI_SHAPE_CLAUSE, problem), False)
        return
    work = manifest_work_slices(listed)
    windows = family_shard_parts(text, "windows")
    live = _ci_shape_findings(text, listed)
    check("sv13 %s (THE LIVE CLAIM, over the real ci.yml and `verify.sh --list`: "
          "the work is run by %r, the windows cells run %r, and the findings "
          "are %r)" % (_CI_SHAPE_CLAUSE, work, windows, live),
          live == [] and all(slices for _p, slices in work)
          and len(work) == len(MANIFEST_WORK) and bool(windows)
          and "selftests" in windows)

    # A per-run job naming a manifest slice the runner does not list, and a
    # workflow from which the manifest job's slice has gone: the first is named
    # by its slice, the second by every piece of the work it carried.
    calls = re.findall(r"--only (\S*manifests\S*)", text)
    unlisted = _ci_shape_findings(
        text.replace(calls[0], calls[0].replace("manifests",
                                                "manifests,manifests-doctor"), 1)
        if calls else text, listed)
    without = (text.replace(calls[0], calls[0].replace("manifests,", "").replace(
        ",manifests", ""), 1) if calls else text)
    dropped = _ci_shape_findings(without, listed)
    # ...and moved to the release-tier job alone, which an ordinary run skips.
    moved = without.replace("--only resample", "--only resample,manifests", 1)
    released = _ci_shape_findings(moved, listed)
    check("sv14 %s (a per-run job naming `manifests-doctor`, which the list does "
          "not print, is named; and the manifest job's slice dropped from it, or "
          "left only to the release-tier job, leaves every piece of the work "
          "named as unrun: %r / %r / %r)"
          % (_CI_SHAPE_CLAUSE, unlisted, dropped, released),
          len(calls) == 1 and moved != without
          and [s for s, _w in unlisted] == ["manifests-doctor"]
          and sorted(s for s, _w in dropped)
          == sorted(p for p, _w in MANIFEST_WORK)
          and sorted(s for s, _w in released)
          == sorted(p for p, _w in MANIFEST_WORK))

    # The windows cells held to their pinned part count: the windows family
    # narrowed to one part fewer, complete in itself, and an exclude dropping the
    # last part on windows alone, are each named by the windows slice they leave
    # short - shard_matrix_drift accepts the first, since N-1 of N-1 is complete.
    # Built off the live text, so the windows `parts` row must be there to edit.
    last = WINDOWS_SHARDS
    row = "          - os: windows-2025\n            parts: %d\n" % (last,)
    drop_last = ("        exclude:\n          - os: windows-2025\n"
                 "            shard: %d\n" % (last,))
    fewer = text.replace(row, row.replace("parts: %d" % (last,),
                                          "parts: %d" % (last - 1,)), 1)
    fewer = fewer.replace("        exclude:\n", drop_last, 1)
    holed = text.replace("        exclude:\n", drop_last, 1)
    narrowed, excluded = (_ci_shape_findings(fewer, listed),
                          _ci_shape_findings(holed, listed))
    check("sv15 %s (the windows family narrowed to %d parts of %d, and an "
          "exclude dropping part %d on windows, are each named by a windows "
          "slice: %r / %r)" % (_CI_SHAPE_CLAUSE, last - 1, last - 1, last,
                               narrowed, excluded),
          text.count(row) == 1 and fewer != text and holed != text
          and shard_matrix_drift(fewer) == []
          and shard_matrix_drift(holed) != []
          and narrowed and all(s.startswith("windows ") for s, _w in narrowed)
          and "windows selftests" in [s for s, _w in narrowed]
          and "windows selftests" in [s for s, _w in excluded])


_EL_CLAUSE = ("the windows code-page leg sweeps the suites the pass is about on a "
              "per-run run and the whole tree on a release-tier run, and a "
              "per-run cell sweeping the whole tree, or a release tier left "
              "without the whole tree, is named")
_EL_PER_RUN_ARM = "|| 'selftests-cp1252' }}"
_EL_RELEASE_ARM = "'selftests-cp1252-whole' ||"
_EL_RELEASE_JOB = """\
  cp1252-whole:
    name: selftests (windows, cp1252-whole)
    needs: verified
    if: ${{ !cancelled() && needs.verified.outputs.run == '' && inputs.tier == 'release' }}
    timeout-minutes: 33
    runs-on: windows-2025
    steps:
      - name: verify slice
        run: sh tools/verify.sh --only selftests-cp1252-whole
"""


def _encoding_leg_cases(check):
    listed, problem = verify_list()
    try:
        with io.open(os.path.join(REPO, CI_REL), encoding="utf-8") as fh:
            text = fh.read()
    except (IOError, OSError, UnicodeDecodeError) as exc:
        text, problem = None, problem or "ci.yml could not be read: %s" % (exc,)
    if listed is None or text is None:
        check("el0 %s (the runner's list or the workflow could not be read, so "
              "nothing was compared: %r)" % (_EL_CLAUSE, problem), False)
        return
    arms = sorted(set(
        (tuple(run["slices"] or []), run["tiers"])
        for job in job_slices(text)["jobs"] for run in job["runs"]
        if _family(job, run).startswith("windows")
        and any(encoding_sweep_shape(listed["commands"].get(n, []))
                for n in run["slices"] or [])))
    stress = encoding_sweep_shape(listed["commands"].get("selftests-stress", []))
    live = encoding_leg_drift(text, listed)
    # THE ALLOW CASE, over the real pair: a rule that fired on every workflow
    # would convict this one, and the linux stress leg - which sweeps the whole
    # tree under --encoding on every run - is the cell an unscoped rule convicts.
    check("el0 %s (THE LIVE CLAIM: the windows code-page cells run %r, the "
          "linux stress leg sweeps %r on every run, and the findings are %r)"
          % (_EL_CLAUSE, arms, stress, live),
          live == [] and stress == "whole"
          and arms == [(("selftests-cp1252",), ("per-run",)),
                       (("selftests-cp1252-whole",), ("release",))]
          and encoding_sweep_shape(listed["commands"]["selftests-cp1252"])
          == "subjects"
          and encoding_sweep_shape(listed["commands"]["selftests-cp1252-whole"])
          == "whole")

    # The per-run arm sweeping the whole tree, from either side: the workflow
    # naming the whole slice there, the arms dropped for the whole slice, or the
    # runner's per-run slice losing the narrowing flag.
    swapped = text.replace(_EL_PER_RUN_ARM, "|| 'selftests-cp1252-whole' }}", 1)
    unarmed = re.sub(r"slice: \$\{\{ inputs\.tier[^\n]*",
                     "slice: selftests-cp1252-whole", text, count=1)
    widened = dict(listed, commands=dict(listed["commands"]))
    widened["commands"]["selftests-cp1252"] = [
        c.replace(" --encoding-subjects", "")
        for c in listed["commands"]["selftests-cp1252"]]
    found = [encoding_leg_drift(t, lst) for t, lst in
             ((swapped, listed), (unarmed, listed), (text, widened))]
    check("el1 %s (a per-run windows cell sweeping the whole tree is named, "
          "whether the workflow's per-run arm names the whole slice, the arms "
          "give way to the whole slice, or the runner's per-run slice loses "
          "--encoding-subjects: %r)" % (_EL_CLAUSE, found),
          swapped != text and unarmed != text
          and widened["commands"]["selftests-cp1252"]
          != listed["commands"]["selftests-cp1252"]
          and [[s for s, _w in f] for f in found]
          == [["windows selftests-cp1252-whole"],
              ["windows selftests-cp1252-whole"],
              ["windows selftests-cp1252"]]
          and all("per-run" in f[0][1] for f in found))

    # The release tier left without the whole tree: its arm naming the
    # selection, the arms dropped for the selection (the shape before the
    # split), or the runner's release slice narrowed too.
    narrowed = text.replace(_EL_RELEASE_ARM, "'selftests-cp1252' ||", 1)
    selection_only = re.sub(r"slice: \$\{\{ inputs\.tier[^\n]*",
                            "slice: selftests-cp1252", text, count=1)
    trimmed = dict(listed, commands=dict(listed["commands"]))
    trimmed["commands"]["selftests-cp1252-whole"] = [
        c + " --encoding-subjects"
        for c in listed["commands"]["selftests-cp1252-whole"]]
    dropped = [encoding_leg_drift(t, lst) for t, lst in
               ((narrowed, listed), (selection_only, listed), (text, trimmed))]
    check("el2 %s (a release tier no windows cell of which sweeps the whole tree "
          "is named, whether its arm names the selection, the arms give way to "
          "the selection, or the runner's release slice is narrowed: %r)"
          % (_EL_CLAUSE, dropped),
          narrowed != text and selection_only != text
          and [[s for s, _w in f] for f in dropped]
          == [["windows code-page leg"]] * 3)

    # THE SECOND ALLOW CASE: the whole tree moved to a release-only windows job
    # of its own, with the matrix keeping only the selection, is clean - the rule
    # reads which tier a cell runs on, not how the workflow spells the choice.
    moved = selection_only + _EL_RELEASE_JOB
    check("el3 %s (the whole tree run by a release-only windows job instead of a "
          "tier arm is clean: %r)" % (_EL_CLAUSE, encoding_leg_drift(moved,
                                                                   listed)),
          encoding_leg_drift(moved, listed) == []
          and "cp1252-whole" in [j for j, _l in _workflow_jobs(moved)])

    # The arms themselves: a value with no choice is one run on its job's
    # tiers, one with a choice is two, and an arm its job never reaches is none.
    check("el4 a value with no tier choice is one arm, one with a choice is a "
          "release and a per-run arm, and a release-tier job keeps only the "
          "release arm: %r / %r / %r"
          % (_tier_arms(["a", None]),
             _tier_arms(["${{inputs.tier=='release'&&'w'||'s'}}", "1/3"]),
             [_run_tiers("release", a) for a in ("per-run", "release", None)]),
          _tier_arms(["a", None]) == [(None, ["a", None])]
          and _tier_arms(["${{inputs.tier=='release'&&'w'||'s'}}", "1/3"])
          == [("release", ["w", "1/3"]), ("per-run", ["s", "1/3"])]
          and [_run_tiers("release", a) for a in ("per-run", "release", None)]
          == [(), ("release",), ("release",)]
          and _run_tiers("per-run", None) == ("per-run", "release"))


# --- the floor interpreter leg: the cases ---------------------------------------------
_FL_CLAUSE = ("a per-run cell sweeps the tree on the interpreter `vermin -t=X.Y-` "
              "claims as the floor, and a cell on another version, a setup that "
              "does not read it, a missing cell, a missing slice or an unreadable "
              "claim is named")
_FL_PYTHON = 'python: "3.8"'
_FL_SETUP = "python-version: ${{ matrix.python || '3.12' }}"


def _with_floor(listed, floor):
    """`listed` with every `vermin -t=` pin read as `floor`, a copy."""
    moved = dict(listed, commands=dict(
        (n, [re.sub(r"-t=[0-9.]+-", "-t=%s-" % (floor,), c) for c in cmds])
        for n, cmds in listed["commands"].items()))
    return moved


def _floor_leg_cases(check):
    listed, problem = verify_list()
    try:
        with io.open(os.path.join(REPO, CI_REL), encoding="utf-8") as fh:
            text = fh.read()
    except (IOError, OSError, UnicodeDecodeError) as exc:
        text, problem = None, problem or "ci.yml could not be read: %s" % (exc,)
    if listed is None or text is None:
        check("fl0 %s (the runner's list or the workflow could not be read, so "
              "nothing was compared: %r)" % (_FL_CLAUSE, problem), False)
        return
    floor = claimed_floor(listed)
    cells = [run["cell"] for job in job_slices(text)["jobs"]
             for run in job["runs"]
             if FLOOR_SLICE in (run["slices"] or []) and "per-run" in run["tiers"]]
    live = floor_leg_drift(text, listed)
    check("fl0 %s (THE LIVE CLAIM, the allow case over the real pair: vermin "
          "claims %r, the floor slice runs in %d cell(s) naming python %r, and "
          "the findings are %r)"
          % (_FL_CLAUSE, floor, len(cells),
             sorted(set(c.get("python") for c in cells)), live),
          live == [] and floor is not None and len(cells) >= 1
          and set(c.get("python") for c in cells) == set([floor]))

    # THE OVER-FIRE DIRECTION: the rule reads the pin, not the literal 3.8. Move
    # the claim and the cells together and it stays quiet; a rule comparing against
    # a typed-in version would convict this pair.
    moved = _with_floor(listed, "3.9")
    moved_text = text.replace(_FL_PYTHON, 'python: "3.9"')
    # ...and each way the claim and the cell part: the cells on another version,
    # the claim moved alone, the setup ignoring the key, the cell gone.
    other = floor_leg_drift(moved_text, listed)
    claim_only = floor_leg_drift(text, moved)
    unread = floor_leg_drift(text.replace(_FL_SETUP, 'python-version: "3.12"'),
                             listed)
    gone = floor_leg_drift(text.replace("leg: [plain, floor,", "leg: [plain,"),
                           listed)
    check("fl1 %s (the pin and the cells moved together are clean; the cells "
          "alone on another version, the pin alone, a setup that ignores the "
          "key and a workflow with no floor cell are each named: %r / %r / %r / "
          "%r / %r)"
          % (_FL_CLAUSE, floor_leg_drift(moved_text, moved), other, claim_only,
             unread, gone),
          moved_text != text and text.count(_FL_SETUP) == 1
          and "leg: [plain, floor," in text
          and floor_leg_drift(moved_text, moved) == []
          and [s for s, _w in other] == ["selftests (selftests-floor)"]
          and "sets python '3.9'" in other[0][1]
          and [s for s, _w in claim_only] == ["selftests (selftests-floor)"]
          and "sets python '3.8'" in claim_only[0][1]
          and [s for s, _w in unread] == ["selftests (selftests-floor)"]
          and "does not read `matrix.python`" in unread[0][1]
          and [s for s, _w in gone] == [FLOOR_SLICE]
          and "never exercised" in gone[0][1])

    # THE CLAIM'S OWN GAPS: a runner whose list pins no floor, or two, and one
    # without the floor slice, are named - none of them reads as a covered floor.
    unpinned = dict(listed, commands=dict(
        (n, [c.replace("-t=", "-x=") for c in cmds])
        for n, cmds in listed["commands"].items()))
    split = dict(listed, commands=dict(listed["commands"]))
    split["commands"]["lint"] = listed["commands"]["lint"] + [
        "vermin -t=3.9- --no-tips tests"]
    noslice = dict(listed, tiers=dict((n, t) for n, t in listed["tiers"].items()
                                      if n != FLOOR_SLICE))
    gaps = [floor_leg_drift(text, lst) for lst in (unpinned, split, noslice)]
    check("fl2 %s (a list pinning no floor, a list pinning two, and a list "
          "without the slice are each named: %r)" % (_FL_CLAUSE, gaps),
          [[s for s, _w in g] for g in gaps]
          == [["floor"], ["floor"], [FLOOR_SLICE]]
          and unpinned["commands"] != listed["commands"]
          and len(split["commands"]["lint"]) == len(listed["commands"]["lint"]) + 1)


# --- how many jobs a run asks for at once, against the cap: the cases -----------
_JC_CLAUSE = ("a tier whose run starts more jobs at once than the concurrent-job "
              "cap is named, and one starting exactly the cap is not")
_JC_GATE = """\
  verified:
    name: verified
    if: ${{ github.event_name == 'push' }}
    timeout-minutes: 5
    runs-on: ubuntu-24.04
    steps:
      - run: python tools/ci-verified.py
"""
_JC_GUARD = "${{ !cancelled() && needs.verified.outputs.run == '' }}"
# The anchor a live mutation gives the release-tier job a matrix after: its
# display name, which no other job carries.
_JC_RESAMPLE = "    name: resample (windows)\n"


def _jc_job(name, cells=0, needs="verified", release=False, raw_needs=None):
    """One job of a fixture workflow: a matrix of `cells` parts when `cells`,
    a plain job otherwise; `needs` None for a job needing nothing."""
    cond = _JC_GUARD[:-3] + (" && inputs.tier == 'release' }}" if release
                             else " }}")
    lines = ["  %s:" % (name,)]
    if raw_needs is not None:
        lines.append(raw_needs)
    elif needs is not None:
        lines.append("    needs: %s" % (needs,))
    lines.append("    if: %s" % (cond,))
    lines.append("    timeout-minutes: 5")
    if cells:
        lines += ["    strategy:", "      matrix:",
                  "        part: [%s]" % (", ".join(str(i) for i in
                                                    range(1, cells + 1)),)]
    lines += ["    runs-on: ubuntu-24.04", "    steps:",
              "      - run: sh tools/verify.sh --only lint"]
    return "\n".join(lines) + "\n"


def _jc_workflow(*jobs):
    return "name: ci\njobs:\n" + _JC_GATE + "".join(jobs)


def _job_cap_cases(check):
    try:
        with io.open(os.path.join(REPO, CI_REL), encoding="utf-8") as fh:
            text = fh.read()
    except (IOError, OSError, UnicodeDecodeError) as exc:
        check("jc0 %s (the workflow could not be read, so nothing was counted: "
              "%r)" % (_JC_CLAUSE, exc), False)
        return
    live = concurrent_jobs(text)
    found = job_cap_drift(text)
    tiers = live["tiers"]
    # THE LIVE CLAIM, and the case a matrix grown past the cap turns red.
    check("jc0 %s (THE LIVE CLAIM, over the real ci.yml: per tier the jobs a run "
          "starts at once and the ones that run alone are %r against a cap of %d, "
          "and the findings are %r)" % (_JC_CLAUSE, tiers, JOB_CAP, found),
          found == [] and live["problem"] is None and live["problems"] == []
          and sorted(tiers) == ["per-run", "release"]
          and all(0 < tiers[t]["count"] <= JOB_CAP for t in tiers)
          and all(tiers[t]["alone"] == ["verified"] for t in tiers)
          and tiers["release"]["count"] > tiers["per-run"]["count"])

    # One job over the cap on a per-run job's matrix: both tiers start it, so
    # both are named, each with the count it asked for and the cap.
    over = _jc_workflow(_jc_job("cells", cells=JOB_CAP - 1),
                        _jc_job("one"), _jc_job("two"))
    over_found = job_cap_drift(over)
    check("jc1 %s (a per-run run asking for one job over the cap names both "
          "tiers, each with its count and the cap: %r)" % (_JC_CLAUSE,
                                                           over_found),
          [s for s, _w in over_found] == ["per-run tier", "release tier"]
          and all(("%d" % (JOB_CAP + 1,)) in w and ("%d" % (JOB_CAP,)) in w
                  for _s, w in over_found))

    # THE ALLOW CASE, for the over-fire in either of its two shapes: a cap read
    # as a strict bound convicts a run asking for exactly the cap, and the gate
    # job counted beside the jobs that wait for it convicts it too - every job
    # here needs `verified`, so it ends before any of them starts.
    at = _jc_workflow(_jc_job("cells", cells=JOB_CAP - 1), _jc_job("one"))
    at_jobs = concurrent_jobs(at)
    check("jc2 %s (a run asking for exactly the cap, behind a gate job every other "
          "job needs, is clean on both tiers: %r / %r)"
          % (_JC_CLAUSE, at_jobs["tiers"], job_cap_drift(at)),
          job_cap_drift(at) == []
          and [at_jobs["tiers"][t]["count"] for t in ("per-run", "release")]
          == [JOB_CAP, JOB_CAP]
          and [at_jobs["tiers"][t]["alone"] for t in ("per-run", "release")]
          == [["verified"], ["verified"]])

    # The tier split: a release-only job tipping the release tier over leaves
    # the per-run tier clean, and so does the live workflow's release-tier job
    # given a matrix of the cap's size.
    release_only = _jc_workflow(_jc_job("cells", cells=JOB_CAP - 1),
                                _jc_job("one"), _jc_job("late", release=True))
    grown = text.replace(_JC_RESAMPLE, _JC_RESAMPLE + (
        "    strategy:\n      matrix:\n        draw: [%s]\n"
        % (", ".join(str(i) for i in range(1, JOB_CAP + 1)),)), 1)
    split = [[s for s, _w in job_cap_drift(t)] for t in (release_only, grown)]
    check("jc3 %s (a release-only job past the cap names the release tier alone, "
          "in a fixture and in the live workflow whose release-tier job is given "
          "a matrix of the cap's size: %r)" % (_JC_CLAUSE, split),
          text.count(_JC_RESAMPLE) == 1 and grown != text
          and split == [["release tier"], ["release tier"]])

    # A job running alone only when every other job is tied to it by `needs`:
    # one job needing nothing runs beside the gate, so the gate is counted.
    side = _jc_workflow(_jc_job("cells", cells=3), _jc_job("side", needs=None))
    side_jobs = concurrent_jobs(side)
    check("jc4 a job runs alone only when every other job of its tier needs it or "
          "is needed by it: with a job needing nothing beside it, the gate job is "
          "counted (%r)" % (side_jobs["tiers"],),
          [side_jobs["tiers"][t]["alone"] for t in ("per-run", "release")]
          == [[], []]
          and [side_jobs["tiers"][t]["count"] for t in ("per-run", "release")]
          == [5, 5])

    # What cannot be counted is said, never read as a run under the cap.
    unread = [
        job_cap_drift(_jc_workflow(_jc_job("cells", raw_needs="    needs:\n"
                                           "      - verified"))),
        job_cap_drift(_jc_workflow(_jc_job("cells", needs="no-such-job"))),
        job_cap_drift(_jc_workflow(_jc_job("cells").replace(
            "    runs-on:", "    strategy:\n      matrix:\n        os: "
            "${{ fromJSON(inputs.oses) }}\n    runs-on:", 1))),
        job_cap_drift("name: ci\n")]
    check("jc5 a `needs` in block form, a `needs` naming no job, a matrix the "
          "reader cannot resolve and a workflow with no jobs are each a finding "
          "naming what could not be counted, never a clean verdict: %r"
          % (unread,),
          all(len(f) == 1 for f in unread)
          and [f[0][0] for f in unread]
          == ["cells (job)", "cells (job)", "cells (job)", "ci.yml"])


# --- the verdict the command renders carries what each rule it wires finds ------
# Every rule `slice_verdict()` sums has cases calling it directly, and the live
# claims assert the real tree is clean. Neither goes red when a rule's term is
# dropped from the sum: a dropped rule contributes nothing, and nothing is what a
# clean tree contributes. So each rule is broken once, in a tree of its own built
# off the live workflow, and the verdict the command renders is asked about it.
# The tree's runner prints back the real `verify.sh --list` as parsed, so what
# varies between the trees is the workflow alone.
_LIST_STUB = ("while IFS= read -r line; do printf '%s\\n' \"$line\"; "
              "done < tools/verify-list.txt\n")


def _list_text(listed):
    """A parsed `verify.sh --list` printed back in the runner's own layout."""
    lines = []
    for name in listed["order"]:
        lines.append("  %s (%s)" % (name, listed["tiers"][name]))
        lines.extend("    %s" % (step,) for step in listed["steps"][name])
        lines.extend("        %s" % (c,) for c in listed["commands"][name])
    return "\n".join(lines) + "\n"


def _write(root, rel, text):
    path = os.path.join(root, rel)
    if not os.path.isdir(os.path.dirname(path)):
        os.makedirs(os.path.dirname(path))
    with io.open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)


def _wiring_cases(check):
    listed, problem = verify_list()
    try:
        with io.open(os.path.join(REPO, CI_REL), encoding="utf-8") as fh:
            text = fh.read()
    except (IOError, OSError, UnicodeDecodeError) as exc:
        text, problem = None, problem or "ci.yml could not be read: %s" % (exc,)
    if listed is None or text is None:
        check("sv17 the verdict `slice_verdict()` renders over a tree of its own "
              "(the runner's list or the workflow could not be read, so nothing "
              "was compared: %r)" % (problem,), False)
        return
    drop_last = ("        exclude:\n          - os: windows-2025\n"
                 "            shard: %d\n" % (WINDOWS_SHARDS,))
    # (rule, its direct call, anchor, replacement, the subjects only that rule
    # names). Each anchor must sit in the live workflow exactly once, so an edit
    # that lands nowhere is a red here rather than a tree identical to the clean one.
    edits = (("encoding_leg_drift", encoding_leg_drift, _EL_PER_RUN_ARM,
              "|| 'selftests-cp1252-whole' }}",
              ["windows selftests-cp1252-whole"]),
             ("encoding_leg_drift", encoding_leg_drift, _EL_RELEASE_ARM,
              "'selftests-cp1252' ||", ["windows code-page leg"]),
             ("slice_drift", lambda t, lst: slice_drift(t, lst["tiers"]),
              "--only resample", "--only resample,no-such-slice",
              ["no-such-slice"]),
             ("shard_matrix_drift", lambda t, _lst: shard_matrix_drift(t),
              "        exclude:\n", drop_last, None))
    root = tempfile.mkdtemp(prefix="gate-parity-wiring-")
    try:
        _write(root, VERIFY_REL, _LIST_STUB)
        _write(root, os.path.join("tools", "verify-list.txt"), _list_text(listed))
        _write(root, CI_REL, text)
        clean, read, _jobs = slice_verdict(root)
        broken = []
        for rule, direct, anchor, repl, own in edits:
            mutated = text.replace(anchor, repl, 1)
            _write(root, CI_REL, mutated)
            names = [s for s, _w in direct(mutated, listed)]
            broken.append((rule, text.count(anchor), own or names, names,
                           [s for s, _w in slice_verdict(root)[0]]))
    finally:
        shutil.rmtree(root, ignore_errors=True)

    # THE ALLOW CASE for the trees below: the live workflow in a tree of its own,
    # against the runner's list printed back, reads clean - so a finding in a
    # broken tree is that tree's edit, not the tree.
    check("sv17 the verdict `slice_verdict()` renders over a tree holding the live "
          "workflow and the runner's list printed back is clean, and the list it "
          "read is the one the runner printed: %r" % (clean,),
          clean == [] and read == listed)

    def carried(row):
        _rule, landed, own, names, verdict = row
        return (landed == 1 and bool(own) and set(own) <= set(names)
                and set(names) <= set(verdict))

    encoding = [row for row in broken if row[0] == "encoding_leg_drift"]
    check("sv18 %s, in the verdict `slice_verdict()` renders and not only in the "
          "rule: a tree whose per-run arm names the whole slice carries `windows "
          "selftests-cp1252-whole`, one whose release arm names the selection "
          "carries `windows code-page leg` (rule, anchor hits, wanted, the rule "
          "named, the verdict carried: %r)" % (_EL_CLAUSE, encoding),
          len(encoding) == 2 and all(carried(row) for row in encoding))

    others = [row for row in broken if row[0] != "encoding_leg_drift"]
    check("sv19 %s - and so does the verdict `slice_verdict()` renders: a job "
          "naming `no-such-slice` and an exclude dropping windows part %d each "
          "reach it, so neither rule's term can leave the sum unseen (rule, "
          "anchor hits, wanted, the rule named, the verdict carried: %r)"
          % (_SLICE_CLAUSE, WINDOWS_SHARDS, others),
          [row[0] for row in others] == ["slice_drift", "shard_matrix_drift"]
          and all(carried(row) for row in others))


def _verify_stub_bin(root):
    """A bin directory whose interpreters and tools answer at once and record
    nothing, so verify.sh's own control flow is what runs: every slice, every
    trap, every label. `0.0.0` is what each stub prints, so a step whose label
    is built from a stub's output reads the same in `--list` and in a run."""
    bin_dir = os.path.join(root, "bin")
    os.makedirs(bin_dir)
    for name in ("python3", "python", "ruff", "vermin", "node", "npx", "claude"):
        path = os.path.join(bin_dir, name)
        with io.open(path, "w", encoding="utf-8", newline="\n") as fh:
            fh.write("#!/bin/sh\necho 0.0.0\nexit 0\n")
        os.chmod(path, 0o755)
    return bin_dir


def run_verify(shell, root, args, extra_env=None):
    """(exit code, output, what is left in the TMPDIR it was given) for the
    shipped verify.sh run under `shell` with the stubs `root/bin` holds, and
    `extra_env` added to the environment it is given."""
    scratch = os.path.join(root, "tmp")
    if os.path.isdir(scratch):
        shutil.rmtree(scratch)
    os.makedirs(scratch)
    env = {"PATH": os.path.join(root, "bin") + os.pathsep + "/usr/bin"
           + os.pathsep + "/bin", "TMPDIR": scratch, "HOME": root}
    env.update(extra_env or {})
    done = subprocess.run([shell, os.path.join(REPO, VERIFY_REL)] + list(args),
                          cwd=root, env=env, stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT)
    return (done.returncode, done.stdout.decode("utf-8", "replace"),
            sorted(os.listdir(scratch)))


def summary_labels(output):
    """The labels a run's summary table names, in order, without their status."""
    tail = output.split("verify: summary", 1)
    if len(tail) < 2:
        return None
    labels = []
    for line in tail[1].splitlines():
        got = re.match(r"^  (?:ok|FAIL|skip)  +(.*?)"
                       r"(?: \(--fast\)| \(skipped: .*\))?$", line)
        if got:
            labels.append(got.group(1))
    return labels


def _floor_skip_cases(check, shell, root, ran):
    """The floor slice's two ways of meeting a missing interpreter: outside CI
    it is skipped under a reason naming FLOOR_PYTHON and the run says it was not
    every gate, in CI (`CI=true`) it is red. `FLOOR_PYTHON` names a program no
    PATH holds, so no interpreter the machine happens to have decides the case."""
    gone = {"FLOOR_PYTHON": "no-such-floor-python"}
    steps = ["the floor interpreter runs, and which one it is",
             "selftests on the floor interpreter"]
    code, out, left = run_verify(shell, root, ["--only", "selftests-floor"], gone)
    rows = [l for l in out.split("verify: summary", 1)[-1].splitlines()
            if l.startswith("  skip  ")]
    check("svr6 %s (outside CI a floor interpreter that does not run skips both "
          "steps, each row naming `skipped:` and FLOOR_PYTHON's value, exits 0 "
          "and does not claim every gate was green, under %s: exit %r, rows %r, "
          "%r)" % (_SLICE_RUN_CLAUSE, ran, code, rows, _output_tail(out)),
          code == 0 and summary_labels(out) == steps and len(rows) == 2
          and all("skipped: " in r and "no-such-floor-python" in r for r in rows)
          and "NOT every gate" in out and "every step of the named" not in out)
    code, out, left = run_verify(shell, root, ["--only", "selftests-floor"],
                                 dict(gone, CI="true"))
    check("svr7 %s (with CI=true the same missing interpreter is red - both steps "
          "FAIL, no row is skipped, exit 1, under %s: exit %r, %r)"
          % (_SLICE_RUN_CLAUSE, ran, code, _output_tail(out)),
          code == 1 and summary_labels(out) == steps
          and "skip  " not in out.split("verify: summary", 1)[-1])
    code, out, left = run_verify(shell, root, ["--only", "selftests-floor"],
                                 {"FLOOR_PYTHON": "python3"})
    check("svr8 %s (a floor interpreter that runs is not skipped outside CI - the "
          "steps run, exit 0, no skip row, under %s: exit %r, %r)"
          % (_SLICE_RUN_CLAUSE, ran, code, _output_tail(out)),
          code == 0 and summary_labels(out) == steps
          and "skip  " not in out.split("verify: summary", 1)[-1])


def _verify_slice_run_cases(check):
    from _suite import remove_tree
    shell = shutil.which("dash") or shutil.which("sh")
    if shell is None:
        check("svr0 %s (no POSIX shell on PATH, so verify.sh cannot be run)"
              % (_SLICE_RUN_CLAUSE,), False)
        return
    ran = os.path.basename(shell)
    root = tempfile.mkdtemp(prefix="verify-slices-selftest-")
    try:
        _verify_stub_bin(root)
        code, out, left = run_verify(shell, root, ["--only", "lint"])
        check("svr1 %s (under %s, `--only lint` ran its steps, exited %r and left "
              "%r in TMPDIR: %r)" % (_SLICE_RUN_CLAUSE, ran, code, left,
                                     _output_tail(out)),
              code == 0 and left == [] and bool(summary_labels(out)))

        code, out, left = run_verify(shell, root, ["--list"])
        listed = parse_verify_list(out)
        check("svr2 %s (under %s, `--list` exited %r, printed slices %r and "
              "left %r in TMPDIR)" % (_SLICE_RUN_CLAUSE, ran, code,
                                      sorted((listed or {}).get("tiers", {})),
                                      left),
              code == 0 and left == [] and listed is not None
              and "lint" in listed["tiers"]
              and "per-run" in listed["tiers"].values()
              and "release" in listed["tiers"].values())
        if listed is None:
            return
        unpaired = [(name, len(listed["steps"][name]), len(listed["commands"][name]))
                    for name in listed["order"]
                    if len(listed["commands"][name]) != len(listed["steps"][name])]
        check("svr2b `--list` prints one command under each step label, and the "
              "parse reads it apart from the label - the sweep's own command is "
              "what says a slice runs it unscoped (slices whose counts differ: %r; "
              "the selftests slice reads %r)"
              % (unpaired, listed["commands"].get("selftests")),
              unpaired == []
              and listed["commands"].get("selftests") == [
                  "python3 tools/sweep-selftests.py"])
        drift = []
        for name in listed["order"]:
            code, out, left = run_verify(shell, root, ["--only", name])
            ran_labels = summary_labels(out)
            if ran_labels != listed["steps"][name] or left:
                drift.append((name, listed["steps"][name], ran_labels, left,
                              _output_tail(out)))
        check("svr3 %s (every slice `--list` prints is one `--only` runs, step "
              "for step, and none leaves a directory behind: %r)"
              % (_SLICE_RUN_CLAUSE, drift), drift == [])

        per_run = [label for name in listed["order"]
                   if listed["tiers"][name] == "per-run"
                   for label in listed["steps"][name]]
        code, out, left = run_verify(shell, root, [])
        check("svr4 %s (a run with no flag executes exactly the per-run slices' "
              "steps, in the order `--list` prints them: %r vs %r, left %r)"
              % (_SLICE_RUN_CLAUSE, summary_labels(out), per_run, left),
              summary_labels(out) == per_run and left == [])

        _floor_skip_cases(check, shell, root, ran)

        code, out, left = run_verify(shell, root, ["--only", "lnt"])
        code2, out2, left2 = run_verify(shell, root, ["--only", "lint",
                                                      "--shard", "1/3"])
        check("svr5 %s (a slice the list does not print, and a shard of a slice "
              "that is not a sweep, are refused with exit 2 having run nothing: "
              "%r %r / %r %r)" % (_SLICE_RUN_CLAUSE, code, _output_tail(out),
                                  code2, _output_tail(out2)),
              code == 2 and code2 == 2 and summary_labels(out) is None
              and summary_labels(out2) is None and left == [] and left2 == [])
    finally:
        remove_tree(root)


# --- the per-run selector and the CI-only table: the cases ----------------------------
_SEL_CLAUSE = ("every per-run slice is reached by `verify.sh --per-run-here` on each "
               "OS class or declared CI-only there with a reason, and a slice that "
               "is neither, or a declaration with no reason, is named")
_SEL_TIERS = {"alpha": "per-run", "beta": "per-run", "gamma": "release"}
# A case here opens its label with its own id (`sel1`), and the clause that follows is
# shared text: the drive binds a declared case by an id equal to the label's leading
# id-shaped token (`_filed_returns._printed_ids`), so the id has to stay first.


def _selector_pure_cases(check):
    both = {"posix": ["alpha", "beta"], "windows": ["alpha", "beta"]}
    # THE ALLOW CASE FIRST: every per-run slice reached on both classes, nothing
    # declared, is clean - so the findings below are the edit, not the fixture.
    check("sel1 %s (the allow case: both per-run slices reached on both OS classes "
          "and no row is clean: %r)"
          % (_SEL_CLAUSE, selector_drift(_SEL_TIERS, both, [])),
          selector_drift(_SEL_TIERS, both, []) == [])
    # A per-run slice the selector does not reach on one OS and no row declares is
    # named, by slice and OS; declaring it with a reason is the twin that stays quiet.
    short = {"posix": ["alpha"], "windows": ["alpha", "beta"]}
    neither = selector_drift(_SEL_TIERS, short, [])
    declared = selector_drift(_SEL_TIERS, short,
                              [("beta", "posix", "a Windows cell's leg")])
    check("sel2 %s (a per-run slice neither reached nor declared is named by slice "
          "and OS, and the same slice declared with a reason is not: %r / %r)"
          % (_SEL_CLAUSE, neither, declared),
          [s for s, _w in neither] == ["beta on posix"]
          and "neither reached" in neither[0][1] and declared == [])
    # A row for one OS does not cover the other: the slice stays owed on the OS
    # whose row is missing.
    wrong_os = selector_drift(_SEL_TIERS, short,
                              [("beta", "windows", "not here")])
    check("sel3 %s (a row declared for windows leaves the posix gap named, and the "
          "windows row that contradicts the selector reaching it is named too: %r)"
          % (_SEL_CLAUSE, wrong_os),
          sorted(s for s, _w in wrong_os) == ["beta on posix", "beta on windows"])
    # THE WINDOWS CELL: declared CI-only with a reason passes; the counterpart with
    # no reason, or only spaces, is red.
    win = {"posix": ["alpha", "beta"], "windows": ["alpha"]}
    ok = selector_drift(_SEL_TIERS, win, [("beta", "windows", "needs symlinks")])
    bare = selector_drift(_SEL_TIERS, win, [("beta", "windows", "")])
    blank = selector_drift(_SEL_TIERS, win, [("beta", "windows", "   ")])
    check("sel4 %s (a windows-only declaration with a reason is clean; with no reason "
          "or a blank one it is named as having none: %r / %r / %r)"
          % (_SEL_CLAUSE, ok, bare, blank),
          ok == [] and [s for s, _w in bare] == ["beta on windows"]
          and "no reason" in bare[0][1] and blank == bare)
    # The row's own faults: a slice the list does not print, a release slice the
    # selector cannot reach, an OS class nobody asked about, a slice declared while
    # the selector reaches it.
    bad = selector_drift(_SEL_TIERS, both, [
        ("ghost", "posix", "r"), ("gamma", "posix", "r"),
        ("alpha", "plan9", "r"), ("beta", "posix", "r")])
    check("sel5 %s (a row for a slice that is not listed, for a release slice, for "
          "an unknown OS and for a slice the selector reaches each name their row: "
          "%r)" % (_SEL_CLAUSE, bad),
          sorted(s for s, _w in bad) == ["alpha on plan9", "beta on posix",
                                         "gamma on posix", "ghost on posix"])
    # A selector that reached nothing is not a clean verdict over nothing, and one
    # that reached a release slice is over-reaching.
    empty = selector_drift(_SEL_TIERS, {"posix": [], "windows": ["alpha", "beta"]},
                           [])
    over = selector_drift(_SEL_TIERS, {"posix": ["alpha", "beta", "gamma"],
                                       "windows": ["alpha", "beta"]}, [])
    check("sel6 %s (a selector reaching no slice on an OS is named as checking "
          "nothing, and one reaching a release slice is named: %r / %r)"
          % (_SEL_CLAUSE, empty, over),
          [s for s, _w in empty] == ["posix"] and "check nothing" in empty[0][1]
          and [s for s, _w in over] == ["gamma on posix"])
    rows = parse_ci_only("a\tposix\twhy\nb\twindows\t\n")
    check("sel7 `--ci-only` rows parse as slice, os, reason - an empty reason stays "
          "a row, and a row of the wrong shape refuses the whole text: %r / %r"
          % (rows, parse_ci_only("a\tposix\n")),
          rows == [("a", "posix", "why"), ("b", "windows", "")]
          and parse_ci_only("a\tposix\n") is None)


def _selector_run_cases(check):
    from _suite import remove_tree
    shell = shutil.which("dash") or shutil.which("sh")
    if shell is None:
        check("sel8 %s (no POSIX shell on PATH, so verify.sh cannot be run)"
              % (_SEL_CLAUSE,), False)
        return
    ran = os.path.basename(shell)
    listed, problem = verify_list()
    root = tempfile.mkdtemp(prefix="verify-selector-selftest-")
    try:
        _verify_stub_bin(root)
        code, out, _left = run_verify(shell, root, ["--ci-only"])
        rows = parse_ci_only(out)
        check("sel8 %s (under %s `--ci-only` exits %r and prints rows naming a "
              "slice, an OS class and a reason: %r)"
              % (_SEL_CLAUSE, ran, code, rows),
              code == 0 and bool(rows) and all(
                  o in SELECTOR_OSES and r.strip() for _s, o, r in rows))
        if listed is None or not rows:
            check("sel9 %s (the runner's list could not be read: %r)"
                  % (_SEL_CLAUSE, problem), False)
            return
        per_run = [n for n in listed["order"] if listed["tiers"][n] == "per-run"]
        summaries = {}
        for os_name in SELECTOR_OSES:
            code, out, left = run_verify(
                shell, root, ["--per-run-here"],
                {"VERIFY_OS": os_name, "FLOOR_PYTHON": "python3"})
            summaries[os_name] = (code, summary_labels(out), left, out)
        verdicts = []
        for os_name in SELECTOR_OSES:
            code, labels, left, out = summaries[os_name]
            owed = [n for n in per_run
                    if n not in [s for s, o, _r in rows if o == os_name]]
            want = [l for n in owed for l in listed["steps"][n]]
            verdicts.append((os_name, code, labels == want, left,
                             "CI-only here, not run:" in out))
        check("sel9 %s (under %s a `--per-run-here` run executes the steps of every "
              "per-run slice no row declares for its OS, in list order, says what "
              "it left out and leaves nothing in TMPDIR - the stubs make some "
              "steps red, as under a plain run, so the exit is not read: %r)"
              % (_SEL_CLAUSE, ran, verdicts),
              all(match and left == [] and said
                  for _o, _c, match, left, said in verdicts)
              and summaries["posix"][1] != summaries["windows"][1])
        # THE OWED SLICE THAT CANNOT RUN: a floor interpreter that is absent is a
        # red step naming the interpreter and the variable, where a plain run skips.
        code, out, _left = run_verify(
            shell, root, ["--per-run-here"],
            {"VERIFY_OS": "posix", "FLOOR_PYTHON": "no-such-floor-python"})
        plain_code, plain_out, _l = run_verify(
            shell, root, ["--only", "selftests-floor"],
            {"FLOOR_PYTHON": "no-such-floor-python"})
        check("sel10 %s (with the floor interpreter absent `--per-run-here` exits 1 "
              "with the floor steps FAILED and the message naming "
              "no-such-floor-python and FLOOR_PYTHON, no row skipped, while the "
              "same absence under `--only` skips and exits 0: %r / %r)"
              % (_SEL_CLAUSE, (code, _output_tail(out, 4)), plain_code),
              code == 1 and "FAIL  the floor interpreter runs" in out
              and "FAIL  selftests on the floor interpreter" in out
              and "no-such-floor-python does not run here" in out
              and "FLOOR_PYTHON=" in out
              and "skip  " not in out.split("verify: summary", 1)[-1]
              and plain_code == 0 and "skip  " in plain_out)
        refused = []
        for extra in (["--only", "lint"], ["--fast"], ["--release"], ["--affected"],
                      ["--shard", "1/2"]):
            code, out, left = run_verify(shell, root, ["--per-run-here"] + extra)
            refused.append((extra, code, summary_labels(out), left))
        code, out, left = run_verify(shell, root, ["--list"], {"VERIFY_OS": "plan9"})
        check("sel11 %s (`--per-run-here` combined with a narrowing flag, and a "
              "VERIFY_OS naming no OS class, are refused with exit 2 having run "
              "nothing: %r / %r)" % (_SEL_CLAUSE, refused, (code, left)),
              all(c == 2 and labels is None and left == []
                  for _e, c, labels, left in refused)
              and code == 2 and left == [])
    finally:
        remove_tree(root)


def _selector_live_cases(check):
    listed, problem = verify_list()
    live = selector_verdict(REPO, listed) if listed is not None else None
    check("sel12 %s (THE LIVE CLAIM over the real runner: the verdict is %r, "
          "and the list it read %s)" % (_SEL_CLAUSE, live,
                                        "was readable" if listed else problem),
          live == [] and listed is not None)
    absent = selector_verdict(os.path.join(REPO, "no-such-repo-dir"))
    check("sel13 %s (a tree with no runner is a named finding, not a clean verdict "
          "over nothing: %r)" % (_SEL_CLAUSE, absent),
          len(absent) == 1 and bool(absent[0][1]))


# --- every CI job pins its runner image: the cases ---------------------------------
_RI_CLAUSE = ("a workflow job whose runs-on is a floating *-latest label is reported "
              "by name, while an explicit image (ubuntu-24.04, windows-2025) is not")
_RI_PLAIN = ("name: ci\njobs:\n"
             "  floats:\n    runs-on: ubuntu-latest\n    steps:\n      - run: x\n"
             "  pinned:\n    runs-on: ubuntu-24.04\n    steps:\n      - run: x\n"
             "  win-pinned:\n    runs-on: windows-2025\n    steps:\n      - run: x\n"
             "  win-floats:\n    runs-on: windows-latest\n    steps:\n      - run: x\n")
_RI_BLOCK = ("name: ci\njobs:\n  cells:\n    strategy:\n      matrix:\n"
             "        os:\n          - ubuntu-24.04\n          - %s\n"
             "        leg: [a, b]\n        include:\n          - os: %s\n"
             "            leg: c\n"
             "    runs-on: ${{ matrix.os }}\n    steps:\n      - run: x\n")
_RI_BLOCK_RAW = ("name: ci\njobs:\n  cells:\n    strategy:\n      matrix:\n"
                 "        os:\n%s"
                 "        leg: [a, b]\n"
                 "    runs-on: ${{ matrix.os }}\n    steps:\n      - run: x\n")
_RI_NAMED = ("name: ci\njobs:\n  cells:\n    name: %s\n    strategy:\n"
             "      matrix:\n        os: [ubuntu-24.04, windows-2025]\n"
             "    runs-on: ${{ matrix.os }}\n    steps:\n      - run: x\n")
_RI_MATRIX = ("name: ci\njobs:\n  cells:\n    strategy:\n      matrix:\n"
              "        os: [ubuntu-24.04, windows-2025]\n        leg: [a, b]\n"
              "%s"
              "    runs-on: ${{ matrix.os }}\n    steps:\n      - run: x\n")


def _runner_image_cases(check):
    plain = floating_runners(_RI_PLAIN)
    check("ri1 %s (the plain `runs-on:` label: %r)" % (_RI_CLAUSE, plain),
          plain["problem"] is None and plain["jobs"] == 4
          and [job for job, _why in plain["findings"]] == ["floats", "win-floats"]
          and all("-latest" in why for _job, why in plain["findings"]))

    # The over-fire direction: a check that reported every job, or every label that
    # carries a hyphen, fails this one, which names no floating label at all.
    pinned = floating_runners(_RI_PLAIN.replace("ubuntu-latest", "ubuntu-24.04")
                              .replace("windows-latest", "windows-2025"))
    check("ri2 ...and the same workflow with every label an explicit image is "
          "clean, over all four jobs read: %r" % (pinned,),
          (pinned["findings"], pinned["jobs"], pinned["problem"]) == ([], 4, None))

    axis = floating_runners(_RI_MATRIX % "").get("findings")
    floated = floating_runners(
        (_RI_MATRIX % "").replace("windows-2025]", "windows-latest]"))
    check("ri3 ...a `runs-on: ${{ matrix.os }}` job is judged by the values its "
          "matrix lists for `os`: pinned values are clean and one floating value "
          "is reported, naming the job and the value: %r / %r" % (axis, floated),
          axis == [] and [j for j, _w in floated["findings"]] == ["cells"]
          and "windows-latest" in floated["findings"][0][1])

    # An `exclude` or `include` row is a value the matrix names too: left on the old
    # label after the axis was pinned, an exclude matches no cell and silently stops
    # excluding, which is a wrong CI that no job's runs-on shows.
    stale = floating_runners(_RI_MATRIX % (
        "        exclude:\n          - os: windows-latest\n            leg: a\n"))
    added = floating_runners(_RI_MATRIX % (
        "        include:\n          - os: ubuntu-latest\n            leg: c\n"))
    check("ri4 ...and so are the values in a matrix's `exclude` and `include` "
          "rows: %r / %r" % (stale["findings"], added["findings"]),
          [j for j, _w in stale["findings"]] == ["cells"]
          and "windows-latest" in stale["findings"][0][1]
          and [j for j, _w in added["findings"]] == ["cells"]
          and "ubuntu-latest" in added["findings"][0][1])

    unreadable = (
        floating_runners("name: ci\njobs:\n  a:\n    steps:\n      - run: x\n"),
        floating_runners("name: ci\njobs:\n  a:\n"
                         "    runs-on: ${{ inputs.runner }}\n    steps:\n"
                         "      - run: x\n"),
        floating_runners("name: ci\njobs:\n  a:\n    runs-on: ${{ matrix.os }}\n"
                         "    steps:\n      - run: x\n"),
        floating_runners("name: ci\non:\n  push:\n"))
    check("ri5 ...a job with no runs-on, one whose label is an expression this "
          "cannot resolve, a matrix reference to a key the matrix does not list, "
          "and a workflow with no `jobs:` block are each NAMED, never an empty "
          "list over a question nobody could ask: %r" % (unreadable,),
          [j for j, _w in unreadable[0]["findings"]] == ["a"]
          and [j for j, _w in unreadable[1]["findings"]] == ["a"]
          and [j for j, _w in unreadable[2]["findings"]] == ["a"]
          and unreadable[3]["problem"] is not None
          and unreadable[3]["jobs"] == 0)

    with io.open(os.path.join(REPO, CI_REL), encoding="utf-8") as fh:
        live = floating_runners(fh.read())
    check("ri6 THE LIVE CLAIM: no job in ci.yml and no value of a matrix it "
          "crosses is a floating label, over %d job(s) read - the count keeps a "
          "workflow nobody parsed from reading as clean: %r"
          % (live["jobs"], live),
          live["problem"] is None and live["findings"] == [] and live["jobs"] > 0
          and runner_image_verdict() == [] and parity()["runner_images"] == [])

    absent = runner_image_verdict(os.path.join(REPO, "no-such-repo-dir"))
    check("ri7 a tree with no workflow in it is a NAMED finding, so the verdict "
          "`parity()` renders cannot come back clean over a file nobody read: %r"
          % (absent,),
          len(absent) == 1 and "could not be read" in absent[0][1])

    # The axis written as a BLOCK sequence. Read as nothing, its floating value was
    # invisible and the `include` row naming the same key made the list non-empty,
    # so the job passed over a label no diff would have caught moving.
    block = floating_runners(_RI_BLOCK % ("windows-latest", "ubuntu-24.04"))
    block_ok = floating_runners(_RI_BLOCK % ("windows-2025", "ubuntu-24.04"))
    block_inc = floating_runners(_RI_BLOCK % ("windows-2025", "ubuntu-latest"))
    check("ri8 ...a matrix axis written as a block sequence is read as the inline "
          "list is: a floating value in it is reported beside an `include` row "
          "naming the same key, the same workflow pinned is clean (the over-fire "
          "direction), and a floating `include` value is still reported: "
          "%r / %r / %r" % (block["findings"], block_ok["findings"],
                            block_inc["findings"]),
          [j for j, _w in block["findings"]] == ["cells"]
          and "windows-latest" in block["findings"][0][1]
          and block_ok["findings"] == []
          and [j for j, _w in block_inc["findings"]] == ["cells"]
          and "ubuntu-latest" in block_inc["findings"][0][1])

    unread = (
        floating_runners(_RI_BLOCK_RAW % "          - ${{ fromJSON(inputs.os) }}\n"),
        floating_runners(_RI_BLOCK_RAW % ""),
        floating_runners(
            _RI_BLOCK_RAW % "          - windows-2025\n          - ubuntu-24.04\n"
            ).get("findings"))
    check("ri9 ...a matrix value this cannot read - an expression, a key with no "
          "value under it - is NAMED for its job, never dropped; a readable block "
          "is not reported: %r" % (unread,),
          [j for j, _w in unread[0]["findings"]] == ["cells"]
          and "cannot read" in unread[0]["findings"][0][1]
          and [j for j, _w in unread[1]["findings"]] == ["cells"]
          and "cannot read" in unread[1]["findings"][0][1]
          and unread[2] == [])

    named = floating_runners(_RI_NAMED % "selftests (${{ matrix.os }}, a)")
    named_lit = floating_runners(_RI_NAMED % "e2e (windows-2025)")
    named_clean = floating_runners(
        _RI_NAMED % "selftests (${{ startsWith(matrix.os, 'windows') && "
                    "'windows' || 'linux' }}, a)")
    check("ri10 ...and a job's display name carries no runner image: the matrix "
          "key `runs-on` reads, or a literal label, in `name:` is reported; a name "
          "derived from the family is not: %r / %r / %r"
          % (named["findings"], named_lit["findings"], named_clean["findings"]),
          [j for j, _w in named["findings"]] == ["cells"]
          and "display name" in named["findings"][0][1]
          and [j for j, _w in named_lit["findings"]] == ["cells"]
          and "display name" in named_lit["findings"][0][1]
          and named_clean["findings"] == [])

    with io.open(os.path.join(REPO, CI_REL), encoding="utf-8") as fh:
        live_names = image_in_job_names(fh.read())
    check("ri11 THE LIVE CLAIM, names: no job in ci.yml names its runner image in "
          "its display name, so the next image move renames no check: %r"
          % (live_names,), live_names == [])


# A `verify.sh` fragment in the two shapes the real one has: `ruff` on one line and
# `vermin` spread over two with a `\\` continuation, between comment lines that name
# both tools and so must not be read as an invocation.
_LD_GOOD = (
    "# ruff check is run below, and vermin -t=3.8- after it\n"
    "slice_lint() {\n"
    "  run \"ruff\" ruff check plugins/audit tools tests .claude/hooks\n"
    "  run \"vermin (3.8 floor)\" vermin -t=3.8- --no-tips --violations \\\n"
    "    plugins/audit/scripts plugins/audit/hooks tests tools/lints\n"
    "}\n")
_LD_OLD = _LD_GOOD.replace("tests tools/lints", "plugins/audit/tests")


def _lint_dir_cases(check):
    good = lint_dir_findings(_LD_GOOD)
    check("ld1 the two directory lists name the suites at the repository root and "
          "the lint modules under tools/lints, and a `\\` continuation is read as "
          "part of its command: %r" % (good,),
          good == {"findings": [], "read": ["ruff", "vermin"]})

    old = lint_dir_findings(_LD_OLD)
    check("ld2 the lists as they stood before the move - vermin naming the "
          "suite directory inside the plugin and no tools/lints - are findings "
          "that name the tool and the directory, one for what is missing and "
          "one for the spelling that must not come back: %r" % (old,),
          [tool for tool, _why in old["findings"]] == ["vermin", "vermin", "vermin"]
          and any("tests" in why and "does not cover" in why
                  for _tool, why in old["findings"])
          and any("tools/lints" in why and "does not cover" in why
                  for _tool, why in old["findings"])
          and any("the suites left" in why for _tool, why in old["findings"]))

    # The over-fire direction: a check that demanded every directory be SPELLED,
    # or that flagged the repository root's `tests` for sharing a word with the
    # retired path, goes red on this text and on nothing else here.
    covered = lint_dir_findings(_LD_GOOD.replace("tests tools/lints", "tests tools"))
    check("ld3 `tools` covers `tools/lints`, and `tests` is not the retired "
          "`plugins/audit/tests`: a list that names the parent directory is "
          "clean for vermin, and this names no finding: %r" % (covered,),
          covered["findings"] == [])

    missing = lint_dir_findings(_LD_GOOD.replace("run \"ruff\" ruff check", "run \"ruff\" echo"))
    absent = lint_dir_findings("slice_lint() {\n  run x true\n}\n")
    check("ld4 a runner with no `ruff check` command, or with neither tool, is a "
          "NAMED finding per tool and the tool is not in `read` - an empty list "
          "over a command nobody found would read as a clean one: %r / %r"
          % (missing, absent),
          [t for t, _w in missing["findings"]] == ["ruff"]
          and missing["read"] == ["vermin"]
          and [t for t, _w in absent["findings"]] == ["ruff", "vermin"]
          and absent["read"] == [])

    ruff_old = lint_dir_findings(_LD_GOOD.replace("plugins/audit tools tests",
                                                  "plugins/audit tools"))
    check("ld5 ruff's list without `tests` is a finding of its own, so the check "
          "is not satisfied by vermin's list alone: %r" % (ruff_old,),
          [t for t, _w in ruff_old["findings"]] == ["ruff"]
          and "`tests`" in ruff_old["findings"][0][1])

    no_hooks = lint_dir_findings(_LD_GOOD.replace(" .claude/hooks\n", "\n"))
    check("ld8 ruff's list without `.claude/hooks` is a finding naming that "
          "directory, so the repository's own guards cannot drop out of the "
          "lint the way an unused import in one of them once went unseen: %r"
          % (no_hooks,),
          [t for t, _w in no_hooks["findings"]] == ["ruff"]
          and "`.claude/hooks`" in no_hooks["findings"][0][1])

    check("ld6 THE LIVE CLAIM: this repository's verify.sh points ruff and vermin "
          "at the directories the code lives in, and `parity()` renders that "
          "verdict instead of omitting it: %r" % (lint_dir_verdict(),),
          lint_dir_verdict() == [] and parity()["lint_dirs"] == []
          and lint_dir_findings(io.open(os.path.join(REPO, VERIFY_REL),
                                        encoding="utf-8").read())["read"]
          == ["ruff", "vermin"])

    gone = lint_dir_verdict(os.path.join(REPO, "no-such-repo-dir"))
    check("ld7 a tree with no verify.sh is a NAMED finding, so the verdict "
          "`parity()` renders cannot come back clean over a file nobody read: %r"
          % (gone,),
          len(gone) == 1 and "could not be read" in gone[0][1])


# --- selftest -----------------------------------------------------------------
def _cases(check):
    # --- the runner really runs what the selector names -----------------------
    # F: `--affected` narrowed a run by dropping a gate it could not dispatch and
    # then reported every selected check green. The slice rule cannot see it - the
    # two files disagree about which checks RUN, not about which slices exist.
    _ad = affected_dispatch()
    check("ad0 THE LIVE CLAIM: every command the selector prints for the probe "
          "set is one the runner can dispatch, over %d command(s) against %d "
          "accepted prefix(es) read off the runner itself - and a run that could "
          "not ask the question says so instead of coming back empty: %r / %r"
          % (len(_ad["commands"]), len(_ad["accepted"]), _ad["problem"],
             _ad["undispatchable"]),
          _ad["problem"] is None and _ad["undispatchable"] == [])
    # THE FIXTURE-VALUE CASE, and without it ad0 is green over a command set that
    # never contains the failing shape. `claude plugin validate` is what the
    # dispatcher dropped, and a probe set that stopped emitting it would leave ad0
    # asserting nothing while still passing.
    check("ad1 ...and the probe set really does reach the arm that broke: the "
          "command the dispatcher used to drop is among the ones it emitted, so "
          "ad0 is a claim about that shape rather than about python and node: %r"
          % (_ad["commands"],),
          any(c.startswith("claude plugin validate") for c in _ad["commands"]))
    check("ad2 the accepted prefixes are READ OFF the runner and there is more "
          "than one, so this cannot be a list that agreed on the day it was "
          "written: %r" % (_ad["accepted"],),
          len(_ad["accepted"]) >= 2
          and "python3 " in _ad["accepted"])
    # `ruff check ...` is a real gate of this repo that `--affected` never selects,
    # so it is a command the runner legitimately cannot dispatch - which makes it
    # the honest half of this pair rather than an invented string.
    _made_up = [c for c in ["node tools/x.mjs", "ruff check plugins/audit tools"]
                if not any(c.startswith(p) for p in _ad["accepted"])]
    check("ad3 ...and those prefixes DO refuse something: a command outside them "
          "is rejected while one inside is not, which is the pair that tells ad0 "
          "apart from a comparison nothing can fail: %r" % (_made_up,),
          _made_up == ["ruff check plugins/audit tools"])
    # THE INVENTED TOOL NAMES CARRY THE JAVASCRIPT MODULE EXTENSION, for the reason
    # the fixtures further up this file do: `_refs.tool_basename_drift()` holds that
    # a `.py` basename written anywhere under `tools/` must name a file that exists,
    # and a fixture nobody creates is exactly what a stale reference looks like.
    _steps = steps_in("affected: 1 changed path(s) against HEAD\n"
                      "  tools/x.mjs - a reason indented like a command\n"
                      "\nrun:\n"
                      "  node tools/x.mjs --check\n"
                      "  claude plugin validate plugins/audit\n")
    check("ad4 the step reader takes ONLY what follows `run:` - the selector's "
          "reasons are indented exactly like its commands, which is the "
          "ambiguity that made a catch-all arm impossible and the silent skip "
          "the only shape available: %r" % (_steps,),
          _steps == ["node tools/x.mjs --check",
                     "claude plugin validate plugins/audit"])
    check("ad5 ...and the sentence the selector prints when it selected NOTHING "
          "is not read as a command, while a run with no `run:` section at all "
          "yields nothing rather than the whole document",
          steps_in("run:\n  (nothing - no check covers what changed)\n") == []
          and steps_in("affected: FULL SET required\n"
                       "  x - UNRECOGNISED\n") == [])
    check("ad6 a runner nothing could read is a NAMED problem and not an empty "
          "undispatchable list - the two spell the same way otherwise, and one "
          "of them means the check did not run",
          affected_dispatch(os.path.join(REPO, "no-such-repo-dir"))["problem"]
          is not None)

    # THE INVENTED GATE NAMES BELOW CARRY THE JAVASCRIPT MODULE EXTENSION, and it is
    # not decoration: `_refs.tool_basename_drift()` holds that a `.py` basename
    # written anywhere under `tools/` must name a file that exists, prose included,
    # and a fixture nobody creates is exactly what a stale reference looks like. That
    # rule's docstring is where the spellings live. Do not "fix" them to the Python
    # extension - the lint will stop the commit, and the thing it is protecting is
    # the rule rather than these names.
    body = _shell_command_lines(
        "# node tools/ghost.mjs\n  ruff check x  # ruff check y\n")
    check("c0 a commented invocation is NOT an invocation, and a trailing "
          "comment is cut - the runner discusses its own commands at length, so "
          "without this the scratch-path and dispatch readers would read every "
          "mention as a command: %r" % (body,),
          body == ["ruff check x"])

    # --- THE GENERAL RULE: every exemption names who audits its reason ---------
    # Two defects were recorded before this existed and both had one shape - a row
    # whose sentence had stopped being true while the row stayed green. Each was
    # fixed with its own instrument; what was missing is the rule that every such
    # table HAS one, so a third instance is a finding rather than a discovery.
    _ea_live = exemption_audit_drift()
    check("ea1 THE LIVE CLAIM: every reason-carrying table in this tree is "
          "classified, and every instrument a row names really exists: %r"
          % (_ea_live,),
          _ea_live == [])
    _ea_tables = exemption_tables()
    check("ea2 ...over a derivation that reached a REAL set, not an empty one - "
          "an empty walk classifies nothing and clears everything, which is the "
          "silence this whole rule exists to refuse. %d tables found, and the "
          "two the classification is made OF are excluded by name because "
          "classifying the classification is a regress"
          % (len(_ea_tables),),
          len(_ea_tables) >= 20
          and "PROSE_SCAN_EXEMPT" in _ea_tables
          and "FIELD_HELP" in _ea_tables,
          repr(sorted(_ea_tables)[:6]))
    # ea2b. A REASON MAY BE SHARED, and this is the case that stops the derivation
    # losing a table the day it is. `_ALWAYS` names its refusal sentences as module
    # constants because the tokenized arm and the regex fallback must give the SAME
    # reason - duplicating the text would be the defect this repo names most often.
    # The literal-only reader dropped it silently, so `ea1` went on reporting a
    # clean classification over a set one table smaller. A fixture proves the
    # resolution rather than the real file alone, because the real file is free to
    # stop sharing and this rule is about the SHAPE.
    _ea_shared = _reason_table_names(
        'WHY_ONE = "a sentence long enough to be a reason and not a label"\n'
        'WHY_TWO = "a second sentence, equally long, equally not a label"\n'
        "SHARED_REASONS = ((1, WHY_ONE), (2, WHY_TWO))\n")
    _ea_unresolvable = _reason_table_names(
        "SHARED_REASONS = ((1, WHY_MISSING), (2, WHY_ALSO_MISSING))\n")
    check("ea2b ...and a table whose sentences are module CONSTANTS rather than "
          "literals is still one, because a reason two readers share may not be "
          "written twice - while a name that resolves to nothing is NOT a reason "
          "table, so the resolution cannot become a way in for any tuple: %r / %r"
          % (_ea_shared, _ea_unresolvable),
          _ea_shared == ["SHARED_REASONS"] and _ea_unresolvable == []
          and "_ALWAYS" in _ea_tables)
    _ea_expect = sorted(set(_ea_tables) - {"AUDITED_EXEMPTIONS",
                                           "NOT_AN_EXEMPTION"})
    check("ea3 a table in NEITHER classification is reported, which is how one "
          "added later cannot opt out by being forgotten - EVERY derived table "
          "except the two the classification is made of",
          [n for n, _w in exemption_audit_drift(
              audited={}, not_exemptions={})] == _ea_expect,
          repr([n for n, _w in exemption_audit_drift(
              audited={}, not_exemptions={})][:4]))
    _ea_ghost = exemption_audit_drift(
        audited=dict(AUDITED_EXEMPTIONS, GONE_TABLE=("live", "x")),
        not_exemptions=NOT_AN_EXEMPTION)
    check("ea4 ...and a row for a table that no longer exists is reported too - "
          "the other direction, without which the table becomes the place a "
          "retired excuse goes to keep being green: %r"
          % ([n for n, _w in _ea_ghost],),
          [n for n, _w in _ea_ghost] == ["GONE_TABLE"])
    _ea_noinst = exemption_audit_drift(
        audited=dict(AUDITED_EXEMPTIONS,
                     CONTRAST_EXEMPTIONS=("live", "no_such_auditor_anywhere")),
        not_exemptions=NOT_AN_EXEMPTION)
    check("ea5 ...and an instrument that does not exist is reported, which is "
          "what stops this table being the shape NOT_A_GATE forbids: a row that "
          "silences a finding and can never itself be wrong: %r"
          % ([n for n, _w in _ea_noinst],),
          [n for n, _w in _ea_noinst] == ["CONTRAST_EXEMPTIONS"])
    _ea_case = exemption_audit_drift(
        audited=dict(AUDITED_EXEMPTIONS,
                     KNOWN_LAYER_DEBT=("reason",
                                       "tests/test__deps.py zz9")),
        not_exemptions=NOT_AN_EXEMPTION)
    check("ea6 ...and the same for an auditor named as a CASE, because half this "
          "tree's rules are cases in suites that lint another file's source - a "
          "spelling that could not be checked would be the loophole: %r"
          % ([n for n, _w in _ea_case],),
          [n for n, _w in _ea_case] == ["KNOWN_LAYER_DEBT"])
    _ea_label = exemption_audit_drift(
        audited=AUDITED_EXEMPTIONS,
        not_exemptions=dict(NOT_AN_EXEMPTION, FIELD_HELP="help"))
    check("ea7 ...and a table excused with a LABEL rather than a reason is "
          "reported, for `NOT_A_GATE`'s reason one register over: an excuse "
          "nobody can disagree with is not one: %r" % ([n for n, _w in _ea_label],),
          [n for n, _w in _ea_label] == ["FIELD_HELP"])

    # --- SECURITY.md's fail modes against the wiring that decides them --------
    # The table says, per hook and per event, whether a missing interpreter
    # PROMPTS or passes in silence, and nothing in this tree compared it with the
    # second argument of each registration - the thing that actually decides. It
    # was accurate when this arrived, so these cases start no repair; what they
    # start is the only cheap moment there is to begin holding one.
    _fm = failmode_table_drift()
    check("fm0 THE LIVE CLAIM: every fail mode SECURITY.md documents is the one "
          "`hooks.json` registers, every wired hook+event pair has a row, no row "
          "describes a pair nothing wires any more, and a run that could not ask "
          "the question says so instead of coming back empty - read over %d "
          "row(s), %d documented pair(s) and %d registration(s) against the "
          "launcher's own %r: %r / %r"
          % (len(_fm["rows"]), len(_fm["described"]), len(_fm["wired"]),
             _fm["contract"], _fm["problem"], _fm["findings"]),
          _fm["problem"] is None and _fm["findings"] == []
          and _fm["rows"] != [] and _fm["described"] != [] and _fm["wired"] != [])

    # ...and the property that makes fm0 worth anything about the REAL document.
    # Both shapes below are ones a careless reader loses IN SILENCE, and losing
    # either leaves fm0 green over pairs it never compared.
    _fm_wide = sorted(hook for _l, hook, named, _c in _fm["rows"] if len(named) > 1)
    _fm_cells = {}
    for _hook, _event, _cell in _fm["described"]:
        _fm_cells.setdefault(_hook, set()).add(_cell)
    _fm_split = sorted(h for h in _fm_cells if len(_fm_cells[h]) > 1)
    check("fm1 the document really wears both shapes the parser is built for: a "
          "row whose ONE cell words several events %r, and a script appearing "
          "twice under a parenthetical name with DIFFERENT fail modes %r. A "
          "reader taking the first event of a cell would leave the rest of that "
          "row's pairs described by nothing; one keying by script name alone "
          "would score one of the pair against the other's cell"
          % (_fm_wide, _fm_split),
          _fm_wide != [] and _fm_split != [])

    # A MINIATURE TABLE AND A MINIATURE WIRING, and every name in both is
    # invented: what is under test is that the launcher's tokens are READ, so a
    # fixture spelling the real ones would pass against a rule that had them
    # written in. The hook files borrow the JavaScript extension because the rule
    # strips whatever extension it is handed and cannot tell them apart - a
    # `.py` basename invented under `tools/` is a finding of its own
    # (`_refs.tool_basename_drift()`), and this is the spelling that rule names
    # for a fixture the scanner under test does not open.
    _fmc = {"loud": "PROBE_LOUD", "default": "PROBE_QUIET",
            "decision_event": "ProbeDecide"}
    _fm_events = ("ProbeDecide", "ProbeAfter")
    _fm_table = (
        "| Hook | Event | No interpreter | On internal error |\n"
        "|---|---|---|---|\n"
        "| `probe-one` | ProbeDecide reads | **PROBE_LOUD** (loud) | allow |\n"
        "| `probe-one` (state commit) | ProbeAfter reads | silent | no-op |\n"
        "| `probe-two` | ProbeDecide reads **+ writes**, ProbeAfter writes "
        "| silent | no-op |\n")
    _fm_wiring = (("probe-one", "ProbeDecide", "PROBE_LOUD"),
                  ("probe-one", "ProbeAfter", "PROBE_QUIET"),
                  ("probe-two", "ProbeDecide", "PROBE_QUIET"),
                  ("probe-two", "ProbeAfter", "PROBE_QUIET"))
    _fm_parsed, _fm_parse_why = failmode_rows(_fm_table, _fm_events)
    check("fm2 the parser drops the parenthetical from a hook name and reads "
          "EVERY event a cell words - so one script may carry two fail modes and "
          "one row may cover two pairs: %r / %r"
          % (_fm_parse_why, _fm_parsed),
          _fm_parse_why is None
          and [(hook, named, cell) for _l, hook, named, cell in _fm_parsed]
          == [("probe-one", ("ProbeDecide",), "PROBE_LOUD"),
              ("probe-one", ("ProbeAfter",), "silent"),
              ("probe-two", ("ProbeDecide", "ProbeAfter"), "silent")])

    # THE PAIR. A table and a wiring differing in nothing but one cell's mode.
    # Asserting the flipped one alone would pass against a rule that reported
    # every pair always; asserting the agreeing one alone would pass against a
    # rule that found nothing either way.
    _fm_agree = failmode_findings(_fm_parsed, _fm_wiring, _fmc)
    _fm_flip = failmode_findings(
        failmode_rows(_fm_table.replace("**PROBE_LOUD** (loud)", "silent"),
                      _fm_events)[0], _fm_wiring, _fmc)
    check("fm3 a cell that disagrees with its registration is reported by pair, "
          "with both sides of the disagreement in the note - and the agreeing "
          "table reports nothing, which is the direction that fails if this "
          "starts firing unconditionally: %r vs %r"
          % (_fm_agree, _fm_flip),
          _fm_agree == [] and len(_fm_flip) == 1
          and _fm_flip[0][0] == "probe-one / ProbeDecide"
          and "silent" in _fm_flip[0][1] and "PROBE_LOUD" in _fm_flip[0][1])

    _fm_shrunk = failmode_findings(
        failmode_rows(_fm_table.replace(", ProbeAfter writes", ""),
                      _fm_events)[0], _fm_wiring, _fmc)
    _fm_dead = failmode_findings(_fm_parsed, _fm_wiring[:3], _fmc)
    check("fm4 THE SECOND DIRECTION, which is what makes the first worth "
          "anything: a wired pair NO row describes is reported %r, so deleting a "
          "row cannot make the table agree with itself - and a row describing a "
          "pair nothing wires any more is reported too %r, because an account of "
          "a state that has passed stays green for ever"
          % (_fm_shrunk, _fm_dead),
          [s for s, _n in _fm_shrunk] == ["probe-two / ProbeAfter"]
          and "no row of the table describes it" in _fm_shrunk[0][1]
          and [s for s, _n in _fm_dead] == ["probe-two / ProbeAfter"]
          and "has passed" in _fm_dead[0][1])

    _fm_loud_late = failmode_findings(
        _fm_parsed, (("probe-one", "ProbeDecide", "PROBE_LOUD"),
                     ("probe-one", "ProbeAfter", "PROBE_LOUD"),
                     ("probe-two", "ProbeDecide", "PROBE_QUIET"),
                     ("probe-two", "ProbeAfter", "PROBE_QUIET")), _fmc)
    check("fm5 a loud mode asked for on an event with no permission-decision "
          "channel is a finding on its own terms - the launcher's payload names "
          "the one event that has one, so the JSON is printed and ignored and a "
          "guard the table calls blocking blocks nothing. The agreeing wiring "
          "says none of it, which is the same pair the other way: %r / %r"
          % ([n for _s, n in _fm_loud_late if "permission-decision" in n],
             _fm_agree),
          any("permission-decision channel" in n for _s, n in _fm_loud_late)
          and not any("permission-decision" in n for _s, n in _fm_agree))

    _fm_launcher = ('mode="${2:-PROBE_QUIET}"\n'
                    'if [ "$mode" = "PROBE_LOUD" ]; then\n'
                    '  printf \'{"hookSpecificOutput":{"hookEventName":'
                    '"ProbeDecide"}}\'\n'
                    'fi\n'
                    'exit 0\n')
    _fm_read, _fm_read_why = launcher_contract(_fm_launcher)
    _fm_no_default = launcher_contract(
        _fm_launcher.replace('mode="${2:-PROBE_QUIET}"', 'mode="$2"'))[1]
    _fm_no_loud = launcher_contract(
        _fm_launcher.replace('"$mode" = "PROBE_LOUD"', '"$mode" = "$3"'))[1]
    _fm_no_event = launcher_contract(
        _fm_launcher.replace("hookEventName", "hookEventNamed"))[1]
    check("fm6 the tokens every comparison above turns on are READ off the "
          "launcher - the default a registration gets by writing none, the one "
          "that produces a prompt, and the event whose channel that prompt uses "
          "- and a launcher missing any of them is a NAMED problem rather than a "
          "usable-looking default: %r / %r / %r / %r"
          % (_fm_read, _fm_no_default, _fm_no_loud, _fm_no_event),
          _fm_read_why is None
          and _fm_read == {"loud": "PROBE_LOUD", "default": "PROBE_QUIET",
                           "decision_event": "ProbeDecide"}
          and "default mode" in (_fm_no_default or "")
          and "produces a prompt" in (_fm_no_loud or "")
          and "hookEventName" in (_fm_no_event or ""))

    _fm_json = ('{"hooks": {"ProbeDecide": [{"matcher": "X", "hooks": ['
                '{"type": "command", "command":'
                ' "sh \\"${R}/hooks/py-launch.sh\\" probe-one.mjs PROBE_LOUD"},'
                '{"type": "command", "command":'
                ' "sh \\"${R}/hooks/py-launch.sh\\" probe-two.mjs"},'
                '{"type": "command", "command": "node probe-three.mjs"}]}]}}')
    _fm_reg = hook_registrations(_fm_json, "PROBE_QUIET")
    _fm_bad_json = hook_registrations("{not json", "PROBE_QUIET")["problem"]
    _fm_no_hooks = hook_registrations('{"other": {}}', "PROBE_QUIET")["problem"]
    check("fm7 a registration that writes NO mode token gets the launcher's "
          "DEFAULT rather than none - a hook with no token still has a fail mode "
          "- the event vocabulary comes off the registration file rather than a "
          "list written here, and a command that never reaches the launcher is "
          "reported rather than skipped, as is a file that cannot be read as a "
          "registration at all: %r / %r / %r"
          % (_fm_reg, _fm_bad_json, _fm_no_hooks),
          _fm_reg["problem"] is None
          and _fm_reg["wired"] == [("probe-one", "ProbeDecide", "PROBE_LOUD"),
                                   ("probe-two", "ProbeDecide", "PROBE_QUIET")]
          and [e for e, _c in _fm_reg["unlaunched"]] == ["ProbeDecide"]
          and _fm_reg["events"] == ("ProbeDecide",)
          and "does not parse as JSON" in (_fm_bad_json or "")
          and "registers nothing" in (_fm_no_hooks or ""))

    _fm_absent = failmode_table_drift(os.path.join(REPO, "no-such-repo-dir"))
    _fm_absent_verdict = failmode_table_verdict(os.path.join(REPO, "no-such-repo-dir"))
    _fm_tableless = failmode_rows("nothing here is a table\n", _fm_events)[1]
    check("fm8 a tree with none of those files in it, and a document with no "
          "such table in it, are NAMED problems rather than a comparison that "
          "agrees with nothing - and `parity()` raises the problem TO a finding, "
          "so the verdict cannot come back clean over a question nobody could "
          "ask: %r / %r / %r"
          % (_fm_absent["problem"], _fm_tableless, _fm_absent_verdict),
          _fm_absent["problem"] is not None and _fm_absent["findings"] == []
          and _fm_tableless is not None
          and len(_fm_absent_verdict) == 1
          and _fm_absent_verdict[0][1] == _fm_absent["problem"])

    # WHAT A TIMEOUT DOES. Claude Code lets a PreToolUse call through when its hook
    # times out unless the registration says `"onFailure": "block"`, so a guard
    # without the key refuses nothing once it is slow enough. Which registration
    # refuses is DERIVED - the launcher's loud token on its decision event - so
    # these fixtures use the invented tokens fm2-fm7 use, and a rule with the real
    # names written into it would fail them.
    _of_wiring = [("probe-one", "ProbeDecide", "PROBE_LOUD", 7, "block"),
                  ("probe-two", "ProbeDecide", "PROBE_QUIET", 7, None),
                  ("probe-two", "ProbeAfter", "PROBE_QUIET", 7, None)]
    _of_agree = onfailure_findings(_of_wiring, _fmc)
    _of_bare = onfailure_findings(
        [("probe-one", "ProbeDecide", "PROBE_LOUD", 7, None)] + _of_wiring[1:], _fmc)
    _of_over = onfailure_findings(
        _of_wiring[:2] + [("probe-two", "ProbeAfter", "PROBE_QUIET", 7, "block")],
        _fmc)
    _of_odd = onfailure_findings(
        [("probe-one", "ProbeDecide", "PROBE_LOUD", None, "warn")], _fmc)
    check("fm9 a refusing handler (the launcher's loud token on its decision "
          "event) with no `onFailure: block` is reported BY NAME, and a handler "
          "that only records carrying the key is reported too, because it would "
          "stop the call it only watches - the agreeing wiring reports nothing, "
          "which is the direction that fails if the rule fires unconditionally; "
          "an unknown value and a missing timeout are named rather than read as "
          "either: %r / %r / %r / %r" % (_of_agree, _of_bare, _of_over, _of_odd),
          _of_agree == []
          and [x for x, _n in _of_bare] == ["probe-one / ProbeDecide"]
          and "refusing handler" in _of_bare[0][1]
          and "onFailure" in _of_bare[0][1]
          and [x for x, _n in _of_over] == ["probe-two / ProbeAfter"]
          and "only records" in _of_over[0][1]
          and len(_of_odd) == 2
          and any("'warn'" in n for _x, n in _of_odd)
          and any("`timeout` None" in n for _x, n in _of_odd))

    _to_table = (
        "| Hook | Event | No interpreter | On timeout |\n"
        "|---|---|---|---|\n"
        "| `probe-one` | ProbeDecide reads | **PROBE_LOUD** | 7 s, **blocks** |\n"
        "| `probe-two` | ProbeDecide, ProbeAfter | silent "
        "| `7` s, lets the call through |\n")
    _to_rows, _to_why = timeout_rows(_to_table, _fm_events)
    _to_agree = timeout_findings(_to_rows, _of_wiring)
    _to_secs = timeout_findings(
        timeout_rows(_to_table.replace("7 s, **blocks**", "9 s, **blocks**"),
                     _fm_events)[0], _of_wiring)
    _to_verdict = timeout_findings(
        timeout_rows(_to_table.replace("7 s, **blocks**",
                                       "7 s, lets the call through"),
                     _fm_events)[0], _of_wiring)
    _to_garbled = timeout_findings(
        timeout_rows(_to_table.replace("7 s, **blocks**", "seven"),
                     _fm_events)[0], _of_wiring)
    _to_mixed = timeout_findings(
        _to_rows, _of_wiring + [("probe-two", "ProbeAfter", "PROBE_QUIET", 30, None)])
    check("fm10 SECURITY.md's timeout column is compared with each registration's "
          "`timeout` and `onFailure`: a cell naming other seconds, or the other "
          "verdict, is reported by pair with both sides in the note; a cell that "
          "is not `<seconds> s` and a verdict word is named; a pair registered "
          "two ways is named; the agreeing table reports nothing: %r / %r / %r / "
          "%r / %r / %r" % (_to_why, _to_agree, _to_secs, _to_verdict,
                            _to_garbled, _to_mixed),
          _to_why is None and _to_agree == []
          and [x for x, _n in _to_secs] == ["probe-one / ProbeDecide"]
          and "9 s" in _to_secs[0][1] and "7 s" in _to_secs[0][1]
          and [x for x, _n in _to_verdict] == ["probe-one / ProbeDecide"]
          and "lets the call through" in _to_verdict[0][1]
          and "blocks" in _to_verdict[0][1]
          and len(_to_garbled) == 1 and "'seven'" in _to_garbled[0][1]
          and [x for x, _n in _to_mixed] == ["probe-two / ProbeAfter"]
          and "grain" in _to_mixed[0][1])

    _of_json = ('{"hooks": {"ProbeDecide": [{"matcher": "X", "hooks": ['
                '{"type": "command", "command":'
                ' "sh \\"${R}/hooks/py-launch.sh\\" probe-one.mjs PROBE_LOUD",'
                ' "timeout": 7, "onFailure": "block"}]}]}}')
    _of_reg = hook_registrations(_of_json, "PROBE_QUIET")
    check("fm11 the registration reader carries each handler's `timeout` and "
          "`onFailure` beside its mode, so the two rules above are scored against "
          "the file rather than against a default: %r" % (_of_reg,),
          _of_reg["handlers"] == [("probe-one", "ProbeDecide", "PROBE_LOUD", 7,
                                   "block")])

    # END TO END, over a scratch copy of the four real files with one thing
    # broken in each, so the cases above are known to be wired into the verdict
    # `parity()` renders and not only true of the helpers.
    _e2e = tempfile.mkdtemp(prefix="gate-parity-onfailure-")
    try:
        for _rel in (LAUNCHER_REL, HOOKS_JSON_REL, SECURITY_REL, SETTINGS_REL):
            os.makedirs(os.path.join(_e2e, os.path.dirname(_rel) or "."),
                        exist_ok=True)
            shutil.copy(os.path.join(REPO, _rel), os.path.join(_e2e, _rel))
        _e2e_clean = failmode_table_drift(_e2e)

        def _e2e_mutate(rel, old, new):
            path = os.path.join(_e2e, rel)
            with io.open(path, encoding="utf-8") as fh:
                text = fh.read()
            with io.open(path, "w", encoding="utf-8") as fh:
                fh.write(text.replace(old, new, 1))
            got = failmode_table_drift(_e2e)
            with io.open(path, "w", encoding="utf-8") as fh:
                fh.write(text)
            # Only what the break ADDED: the copy's own drift is fm0's to report,
            # and a case that re-reported it would go red on every live finding.
            got["findings"] = [f for f in got["findings"]
                               if f not in _e2e_clean["findings"]]
            return text.count(old), got

        _e2e_hj_n, _e2e_hj = _e2e_mutate(
            HOOKS_JSON_REL,
            'guard-capabilities.py ask",\n            "timeout": 10,\n'
            '            "onFailure": "block"',
            'guard-capabilities.py ask",\n            "timeout": 10')
        _e2e_sec_n, _e2e_sec = _e2e_mutate(
            SECURITY_REL,
            "| `guard-edits` | PreToolUse edits | **ask** | allow if caught, "
            "**blocks** if not | 10 s, **blocks** |",
            "| `guard-edits` | PreToolUse edits | **ask** | allow if caught, "
            "**blocks** if not | 10 s, lets the call through |")
        _e2e_set_n, _e2e_set = _e2e_mutate(
            SETTINGS_REL,
            'guard-release.py\\"",\n            "timeout": 10,\n'
            '            "onFailure": "block"',
            'guard-release.py\\"",\n            "timeout": 10')
    finally:
        shutil.rmtree(_e2e, ignore_errors=True)
    check("fm12 a refusing PreToolUse handler in the real hooks.json, with its "
          "`onFailure: block` taken away, is reported BY NAME by the rule "
          "`parity()` runs - once as a guard a timeout lets through, once as "
          "the timeout column now promising what the wiring does not - counting "
          "only what the break added to the copy's own findings: %r / %r"
          % (_e2e_clean["problem"], _e2e_hj["findings"]),
          _e2e_clean["problem"] is None
          and _e2e_hj_n == 1 and _e2e_hj["problem"] is None
          and sorted(set(x for x, _n in _e2e_hj["findings"]))
          == ["guard-capabilities / PreToolUse"]
          and sum("refusing handler" in n for _x, n in _e2e_hj["findings"]) == 1
          and sum("documented as `10 s, blocks`" in n
                  for _x, n in _e2e_hj["findings"]) == 1)
    check("fm13 SECURITY.md's timeout column, moved off what hooks.json "
          "registers for one row, is reported by the rule `parity()` runs, "
          "naming the pair: %r" % (_e2e_sec["findings"],),
          _e2e_sec_n == 1 and _e2e_sec["problem"] is None
          and [x for x, _n in _e2e_sec["findings"]]
          == ["guard-edits / PreToolUse"]
          and "lets the call through" in _e2e_sec["findings"][0][1])
    _sg_none = settings_guard_findings('{"hooks": {"PreToolUse": []}}')
    _sg_bad = settings_guard_findings("{not json")
    check("fm14 this repository's own PreToolUse guard in .claude/settings.json, "
          "with its `onFailure: block` taken away, is reported by script name; a "
          "file registering no guard says it compared nothing, and one that does "
          "not parse says it could not ask: %r / %r / %r"
          % (_e2e_set["findings"], _sg_none, _sg_bad),
          _e2e_set_n == 1 and _e2e_set["problem"] is None
          and [x for x, _n in _e2e_set["findings"]]
          == [SETTINGS_REL + " guard-release.py"]
          and len(_sg_none) == 1 and "compared nothing" in _sg_none[0][1]
          and len(_sg_bad) == 1 and "cannot be read" in _sg_bad[0][1])

    with io.open(os.path.join(REPO, CI_REL), encoding="utf-8") as fh:
        _jt_live = untimed_jobs(fh.read())
    check("jt0 THE LIVE CLAIM: every job in ci.yml carries a job-level time "
          "bound, over %d job(s) read - the count is what keeps an empty finding "
          "list over a workflow nobody parsed from reading as clean: %r"
          % (_jt_live["jobs"], _jt_live),
          _jt_live["problem"] is None and _jt_live["findings"] == []
          and _jt_live["jobs"] > 0 and job_timeout_verdict() == [])

    # The fixture's bound sits on a STEP of the untimed job: a reader that took
    # any `timeout-minutes` inside a job's block for the job's own passes it.
    _jt_wf = ("name: ci\non:\n  push:\njobs:\n"
              "  timed:\n    name: timed\n    timeout-minutes: 30\n"
              "    runs-on: ubuntu-latest\n    steps:\n      - run: |\n"
              "          echo hi\n"
              "  untimed:\n    name: untimed\n    runs-on: ubuntu-latest\n"
              "    steps:\n      - name: one step\n        timeout-minutes: 5\n"
              "        run: echo hi\n")
    _jt_red = untimed_jobs(_jt_wf)
    check("jt1 a job with no job-level bound IS reported, by name, and a bound on "
          "one of its STEPS does not count for the job, while its timed sibling "
          "is not reported: %r" % (_jt_red,),
          _jt_red["problem"] is None and _jt_red["jobs"] == 2
          and [job for job, _why in _jt_red["findings"]] == ["untimed"])

    # The over-fire direction: a reader that reported every job, or that read
    # the first job's key depth as every job's, fails this one.
    _jt_ok = untimed_jobs(_jt_wf.replace(
        "  untimed:\n    name: untimed\n",
        "  untimed:\n    name: untimed\n    timeout-minutes: 10\n"))
    check("jt2 ...and the same workflow with that job bounded is clean, over both "
          "jobs: %r" % (_jt_ok,),
          (_jt_ok["findings"], _jt_ok["jobs"], _jt_ok["problem"]) == ([], 2, None)
          and _jt_ok["bounds"] == {"timed": 30, "untimed": 10})

    _jt_zero = untimed_jobs(_jt_wf.replace("timeout-minutes: 30",
                                           "timeout-minutes: 0"))
    _jt_expr = untimed_jobs(_jt_wf.replace(
        "timeout-minutes: 30", "timeout-minutes: ${{ inputs.minutes }}"))
    check("jt3 a bound of zero, or one written as an expression this cannot "
          "resolve, is reported rather than taken on trust: %r / %r"
          % (_jt_zero["findings"], _jt_expr["findings"]),
          [job for job, _w in _jt_zero["findings"]] == ["timed", "untimed"]
          and [job for job, _w in _jt_expr["findings"]] == ["timed", "untimed"])

    with io.open(os.path.join(REPO, CI_REL), encoding="utf-8") as fh:
        _jb_live_text = fh.read()
    _jb_live_list0 = verify_list()[0]
    _jb_live = job_bound_evidence(
        _jb_live_text, sweep_deadline_basis(),
        None if _jb_live_list0 is None
        else sweep_running_jobs(_jb_live_text, _jb_live_list0))
    _jb_lines = _LONGEST_LINE.findall(_jb_live_text)
    check("jb0 THE LIVE CLAIM: every bounded job in ci.yml carries one `longest` "
          "line and a bound at least %d and at most %d times it (or the floor), "
          "over %d such line(s) read: %r"
          % (BOUND_FACTOR, BOUND_CEILING_FACTOR, len(_jb_lines), _jb_live),
          _jb_live == [] and len(_jb_lines) == _jt_live["jobs"])

    # A fixture whose bound is just under, at, and just over twice its figure:
    # 49m58s needed for 24m59s, so 49 is red and 50 is green - a factor read as
    # 1, or a comparison against minutes instead of seconds, moves the line.
    _jb_wf = ("name: ci\njobs:\n"
              "  one:\n    timeout-minutes: %s\n    runs-on: x\n"
              "  two:\n    timeout-minutes: 5\n    runs-on: x\n")
    _jb_rows = "# measured\n#   longest one: 24m59s (run 1)\n#   longest two: 1m12s (run 1)\n"
    _jb_under = job_bound_evidence(_jb_rows + _jb_wf % "49")
    _jb_over = job_bound_evidence(_jb_rows + _jb_wf % "50")
    check("jb1 a bound under twice its recorded longest run IS reported, naming "
          "the job and the minutes it needed, and the same job one minute over "
          "is clean - the direction a check firing on every bound fails: %r / %r"
          % (_jb_under, _jb_over),
          [job for job, _w in _jb_under] == ["one"]
          and "49m58s needed" in _jb_under[0][1] and _jb_over == [])

    _jb_bare = job_bound_evidence(_jb_wf % "50")
    _jb_ghost = job_bound_evidence(_jb_rows + "#   longest gone: 1m00s (run 1)\n"
                                   + _jb_wf % "50")
    _jb_twice = job_bound_evidence(_jb_rows + "#   longest one: 24m59s (run 2)\n"
                                   + _jb_wf % "50")
    check("jb2 a bound with no `longest` line is reported (a figure set by feel "
          "is the defect), as is a line for a job the workflow does not have and "
          "a job measured twice: %r / %r / %r" % (_jb_bare, _jb_ghost, _jb_twice),
          [job for job, _w in _jb_bare] == ["one", "two"]
          and [job for job, _w in _jb_ghost] == ["gone"]
          and [job for job, _w in _jb_twice] == ["one"])

    _jb_tree = tempfile.mkdtemp(prefix="gate-parity-jb-")
    try:
        os.makedirs(os.path.dirname(os.path.join(_jb_tree, CI_REL)))
        with io.open(os.path.join(_jb_tree, CI_REL), "w", encoding="utf-8") as fh:
            fh.write(_jb_rows + _jb_wf % "49")
        _jb_verdict = job_timeout_verdict(_jb_tree)
    finally:
        shutil.rmtree(_jb_tree, ignore_errors=True)
    check("jb3 ...and the verdict `parity()` renders carries that finding, so an "
          "under-twice bound fails the command and not only this function: %r"
          % (_jb_verdict,),
          [job for job, _w in _jb_verdict] == ["one"])

    # The other direction: 74m57s is three times 24m59s, so 74 is clean and 75
    # is over; a sub-minute job may sit at the five-minute floor and not past it.
    _jb_cap = [job_bound_evidence(_jb_rows + (_jb_wf % m).replace(
        "timeout-minutes: 5\n", "timeout-minutes: %s\n" % (t,)))
        for m, t in (("74", "5"), ("75", "5"), ("74", "6"))]
    check("jb4 a bound MORE than three times its longest run - or, for a job "
          "whose three times is under five minutes, past five minutes - is "
          "reported too, since a hung job holds its runner until the bound: "
          "%r" % (_jb_cap,),
          _jb_cap[0] == []
          and [job for job, _w in _jb_cap[1]] == ["one"]
          and "74m57s allowed" in _jb_cap[1][0][1]
          and [job for job, _w in _jb_cap[2]] == ["two"]
          and "5m00s allowed" in _jb_cap[2][0][1])

    # THE SECOND BASIS: a job that runs the sweep and says so may sit at the
    # smallest whole minute its deadline plus setup allowance fits strictly
    # inside. 1800s + 120s is exactly 32 minutes, so the strict inequality puts
    # the ceiling at 33: a `<=`, or a ceiling division, would put it at 32 and
    # turn the at-the-ceiling run red. The measured run is 7m00s, so three
    # times it (21m00s) is far under 33 and only the deadline can hold it.
    _jb_held = ("#   bound one: held by the sweep deadline "
                "(tools/sweep-selftests.py SWEEP_DEADLINE)\n")
    _jb_fast = ("# measured\n#   longest one: 7m00s (run 1)\n"
                "#   longest two: 1m12s (run 1)\n")
    _jb_dl = {"deadline": 1800, "setup": 120, "problem": None}
    _jb_sweeps = set(["one"])
    _jb_dlrun = [job_bound_evidence(_jb_fast + held + _jb_wf % m, _jb_dl,
                                    _jb_sweeps)
                 for held, m in ((_jb_held, "33"), (_jb_held, "34"), ("", "33"))]
    check("jb5 a bound the sweep's deadline holds may sit at the smallest whole "
          "minute the deadline plus the setup allowance fits strictly inside, "
          "over a measured run three times would not reach - and not one minute "
          "past it, and not at all without the declaration: %r" % (_jb_dlrun,),
          _jb_dlrun[0] == []
          and [job for job, _w in _jb_dlrun[1]] == ["one"]
          and "33m00s allowed" in _jb_dlrun[1][0][1]
          and [job for job, _w in _jb_dlrun[2]] == ["one"]
          and "21m00s allowed" in _jb_dlrun[2][0][1])

    _jb_text = _jb_fast + _jb_held + _jb_wf % "33"
    _jb_unread = job_bound_evidence(
        _jb_text, {"deadline": None, "setup": None,
                   "problem": "tools/sweep-selftests.py is not there"},
        _jb_sweeps)
    _jb_unasked = job_bound_evidence(_jb_text, None, _jb_sweeps)
    _jb_nosweep = job_bound_evidence(_jb_text, _jb_dl, set(["two"]))
    _jb_unlisted = job_bound_evidence(_jb_text, _jb_dl, None)
    _jb_hghost = job_bound_evidence(
        _jb_text.replace("bound one:", "bound gone:"), _jb_dl, _jb_sweeps)
    _jb_htwice = job_bound_evidence(_jb_held + _jb_text, _jb_dl, _jb_sweeps)
    check("jb6 a declared deadline basis nobody could check is a finding, never "
          "a ceiling: a deadline that could not be read, or was never handed "
          "in, a declaring job that runs no sweep, a workflow whose sweep jobs "
          "could not be asked, a declaration for a job the workflow does not "
          "have, and a job declared twice: %r / %r / %r / %r / %r / %r"
          % (_jb_unread, _jb_unasked, _jb_nosweep, _jb_unlisted, _jb_hghost,
             _jb_htwice),
          [job for job, _w in _jb_unread] == ["one", "one"]
          and "is not there" in _jb_unread[0][1]
          and [job for job, _w in _jb_unasked] == ["one", "one"]
          and [job for job, _w in _jb_nosweep] == ["one", "one"]
          and "runs no sweep" in _jb_nosweep[0][1]
          and [job for job, _w in _jb_unlisted] == ["one", "one"]
          and sorted(job for job, _w in _jb_hghost) == ["gone", "one"]
          and [job for job, _w in _jb_htwice] == ["one"])

    # The two constants are read off the sweep runner's own source, so values
    # no other file holds - 1500 and 300, a ceiling of 31 - tell a reader of
    # that file from one carrying its own copy of the live figures.
    _jb_dtree = tempfile.mkdtemp(prefix="gate-parity-dl-")
    try:
        _jb_none = sweep_deadline_basis(_jb_dtree)
        _write(_jb_dtree, os.path.join("tools", "sweep-selftests.py"),
               "SWEEP_DEADLINE = 1500\nCI_SETUP_ALLOWANCE = 300\n")
        _jb_read = sweep_deadline_basis(_jb_dtree)
        _write(_jb_dtree, os.path.join("tools", "sweep-selftests.py"),
               "SWEEP_DEADLINE = 25 * 60\nCI_SETUP_ALLOWANCE = 300\n")
        _jb_expr = sweep_deadline_basis(_jb_dtree)
    finally:
        shutil.rmtree(_jb_dtree, ignore_errors=True)
    _jb_ceil = [job_bound_evidence(_jb_fast + _jb_held + _jb_wf % m, _jb_read,
                                   _jb_sweeps) for m in ("31", "32")]
    check("jb7 the deadline and the setup allowance are read off the sweep "
          "runner's own source - a file that is missing, or that spells a "
          "figure as anything but a whole number, is a problem rather than a "
          "default - and the ceiling follows what was read: %r / %r / %r / %r"
          % (_jb_none, _jb_read, _jb_expr, _jb_ceil),
          _jb_none["problem"] is not None and _jb_none["deadline"] is None
          and (_jb_read["deadline"], _jb_read["setup"], _jb_read["problem"])
          == (1500, 300, None)
          and _jb_expr["problem"] is not None and _jb_expr["deadline"] is None
          and _jb_ceil[0] == [] and "31m00s allowed" in _jb_ceil[1][0][1])

    # THE LIVE HALF: the workflow as committed, with the selftests job's
    # `longest` figure rewritten to a short measured run, stays clean - so
    # recording a real measurement of the job's current shape cannot turn this
    # gate red - and the same text without the declaration is red, naming the
    # job. The basis and the sweep jobs are the ones `parity()` uses.
    _jb_live_basis = sweep_deadline_basis()
    _jb_live_list, _jb_live_problem = verify_list()
    _jb_live_sweeps = (None if _jb_live_list is None
                       else sweep_running_jobs(_jb_live_text, _jb_live_list))
    _jb_measured = re.sub(r"(?m)^(\s*#\s+longest selftests:\s+)\S+.*$",
                          r"\g<1>7m00s (run 1)", _jb_live_text)
    _jb_m_clean = job_bound_evidence(_jb_measured, _jb_live_basis,
                                     _jb_live_sweeps)
    _jb_m_bare = job_bound_evidence(
        re.sub(r"(?m)^\s*#\s+bound selftests:.*\n", "", _jb_measured),
        _jb_live_basis, _jb_live_sweeps)
    check("jb8 THE LIVE CLAIM, MEASURED: ci.yml with a short measured `longest "
          "selftests` figure in place of the one it carries is clean under the "
          "deadline read off tools/sweep-selftests.py (%r) and the sweep jobs "
          "read off verify.sh --list (%r, problem %r), and red without its "
          "declaration: %r / %r"
          % (_jb_live_basis, sorted(_jb_live_sweeps or []), _jb_live_problem,
             _jb_m_clean, _jb_m_bare),
          _jb_measured != _jb_live_text and _jb_m_clean == []
          and _jb_live_basis["problem"] is None
          and "selftests" in (_jb_live_sweeps or set())
          and [job for job, _w in _jb_m_bare] == ["selftests"])

    # Which jobs sweep is read off what each slice PRINTS: the runner's own
    # cases are not a sweep, a slice that runs neither is not one, and a call
    # with no `--only` runs every per-run slice - the sweep among them.
    _jb_sw_list = {"order": ["sweep", "runner", "other"],
                   "tiers": {"sweep": "per-run", "runner": "per-run",
                             "other": "release"},
                   "steps": {},
                   "commands": {"sweep": ["python3 tools/sweep-selftests.py"],
                                "runner": ["python3 tools/sweep-selftests.py "
                                           "--selftest"],
                                "other": ["npx vitest run"]}}
    _jb_sw_wf = "".join(
        "  %s:\n    timeout-minutes: 5\n    runs-on: x\n    steps:\n"
        "      - run: sh tools/verify.sh%s\n" % (job, only)
        for job, only in (("a", " --only sweep"), ("b", " --only runner"),
                          ("c", ""), ("d", " --only other")))
    _jb_sw = sweep_running_jobs("name: ci\njobs:\n" + _jb_sw_wf, _jb_sw_list)
    _jb_sw_none = sweep_running_jobs("name: ci\non:\n  push:\n", _jb_sw_list)
    check("jb9 a job sweeps when a slice it runs prints a sweep of the tree - "
          "not the runner's own `--selftest`, not a slice running neither - and "
          "a call with no `--only` sweeps through the per-run slices; a "
          "workflow with no jobs is None, not an empty set: %r / %r"
          % (sorted(_jb_sw or []), _jb_sw_none),
          _jb_sw == set(["a", "c"]) and _jb_sw_none is None)

    _jt_none = untimed_jobs("name: ci\non:\n  push:\n")
    _jt_absent = job_timeout_verdict(os.path.join(REPO, "no-such-repo-dir"))
    _jt_tree = tempfile.mkdtemp(prefix="gate-parity-jt-")
    try:
        os.makedirs(os.path.dirname(os.path.join(_jt_tree, CI_REL)))
        with io.open(os.path.join(_jt_tree, CI_REL), "w", encoding="utf-8") as fh:
            fh.write("name: ci\non:\n  push:\n")
        _jt_jobless = job_timeout_verdict(_jt_tree)
    finally:
        shutil.rmtree(_jt_tree, ignore_errors=True)
    check("jt4 a workflow with no `jobs:` block, and a tree with no workflow at "
          "all, are NAMED problems - and the verdict raises each to a finding, "
          "so `parity()` cannot come back clean over a file nobody read: "
          "%r / %r / %r" % (_jt_none, _jt_jobless, _jt_absent),
          _jt_none["problem"] is not None and _jt_none["jobs"] == 0
          and _jt_jobless == [("ci.yml", _jt_none["problem"])]
          and len(_jt_absent) == 1 and "could not be read" in _jt_absent[0][1])

    _verify_cleanup_cases(check)
    _status_gate_cases(check)
    _live_window_cases(check)
    _live_window_skip_parity_cases(check)
    _slice_cases(check)
    _ci_shape_cases(check)
    _encoding_leg_cases(check)
    _floor_leg_cases(check)
    _job_cap_cases(check)
    _wiring_cases(check)
    _verify_slice_run_cases(check)
    _selector_pure_cases(check)
    _selector_run_cases(check)
    _selector_live_cases(check)
    _runner_image_cases(check)
    _lint_dir_cases(check)

    # The verdict behind vsh5, in all its corners. The dash rows are the ones
    # that must stay red: a dash that left nothing is a control that stopped
    # working, not a machine without one. The no-dash row that skips is the
    # over-fire direction - a verdict that always failed would pass every row but it.
    _rt = [(d, n, h, return_trap_verdict(d, n, h))
           for d in (True, False) for n in (0, 1, 2) for h in (True, False)]
    _rt_want = {(d, n, h): ("control" if n == 1 else
                            "skip" if (not d and n == 0 and h) else "fail")
                for d in (True, False) for n in (0, 1, 2) for h in (True, False)}
    check("vsh10 the RETURN-trap control skips only with no dash on PATH, a shell "
          "that honours the trap when probed and no directory left; dash with "
          "nothing left, a shell with nothing left that does not honour the trap, "
          "and two directories all fail: %r"
          % ([r for r in _rt if _rt_want[r[:3]] != r[3]],),
          all(_rt_want[r[:3]] == r[3] for r in _rt)
          and return_trap_verdict(True, 0, True) == "fail"
          and return_trap_verdict(False, 0, True) == "skip")
    # The probe reads what the shell PRINTS, so two stub "shells" separate its
    # verdicts on any machine: one that prints the word, one that prints nothing.
    # The stubs are Python programs handed to the interpreter running this suite,
    # because a file starting with a shell shebang is not a program Windows can
    # start at all.
    _rt_root = tempfile.mkdtemp(prefix="return-trap-probe-")
    try:
        _rt_stubs = {}
        for _name, _body in (("says", "print('honoured')\n"),
                             ("silent", "pass\n")):
            _rt_stubs[_name] = os.path.join(_rt_root, _name + ".py")
            with io.open(_rt_stubs[_name], "w", encoding="utf-8", newline="\n") as fh:
                fh.write(_body)
        _rt_run = (sys.executable,)
        _rt_says = return_trap_honoured(_rt_stubs["says"], _rt_run)
        _rt_silent = return_trap_honoured(_rt_stubs["silent"], _rt_run)
        # A file the OS cannot start as a program: a plain text file with no
        # execute bit raises an OSError on posix, and starting an extensionless
        # path raises an OSError on Windows too, so the probe's OSError path is
        # reachable on both. Which error it is differs and the case does not read it.
        _rt_dead = os.path.join(_rt_root, "not-a-program")
        with io.open(_rt_dead, "w", encoding="utf-8", newline="\n") as fh:
            fh.write("echo honoured\n")
        os.chmod(_rt_dead, 0o644)
        _rt_ok = return_trap_probe(_rt_stubs["says"], _rt_run)
        try:
            _rt_gone = return_trap_probe(_rt_dead)
            _rt_gone_bool = return_trap_honoured(_rt_dead)
            _rt_raised = None
        except OSError as exc:
            _rt_gone = _rt_gone_bool = None
            _rt_raised = exc
    finally:
        from _suite import remove_tree
        remove_tree(_rt_root)
    check("vsh11 the direct probe reads the shell's own answer: a shell that prints "
          "the trap's word is honoured and one that prints nothing is not: %r / %r"
          % (_rt_says, _rt_silent), _rt_says is True and _rt_silent is False)
    check("vsh14 (inline --selftest) return_trap_honoured over stubs that are not "
          "shell scripts runs on every OS - the stub is a Python program run "
          "through the interpreter, so no shebang is needed and the probe ran "
          "(reason None): %r" % (_rt_ok,),
          _rt_ok == (True, None) and _rt_says is True and _rt_silent is False)
    check("vsh15 (inline --selftest) an OSError from the program is recorded as a "
          "failed case instead of ending the selftest body - the probe answers "
          "False with the reason named, return_trap_honoured stays a plain False, "
          "and this case itself ran: raised=%r probe=%r bool=%r"
          % (_rt_raised, _rt_gone, _rt_gone_bool),
          _rt_raised is None and _rt_gone is not None
          and _rt_gone[0] is False and "OSError" in (_rt_gone[1] or "")
          and _rt_gone_bool is False)
    _rt_dash = shutil.which("dash")
    if _rt_dash is None:
        from _harness import skip
        skip(check, "vsh12", "no dash on PATH, so dash's own refusal of the RETURN "
             "trap is not probed", _rt_dash is None)
    else:
        # The probe's own answer, not the boolean: a dash that cannot be started is
        # also False, and that would satisfy the boolean without the shell ever
        # having been asked. A reason of None is the probe having run.
        _rt_dash_probe = return_trap_probe(_rt_dash)
        check("vsh12 dash rejects the RETURN trap when probed directly, so no dash "
              "machine can reach the skip - the probe ran (reason None) and the "
              "shell refused the trap: %r on %r" % (_rt_dash_probe, _rt_dash),
              _rt_dash_probe == (False, None))


def _selftest():
    from _suite import run          # the house runner; tools/_suite.py says why here
    return run(_cases)


if __name__ == "__main__":
    from _output import safe_stdio
    safe_stdio()
    if "--selftest" in sys.argv[1:]:
        sys.exit(_selftest())
    sys.exit(main(sys.argv[1:]))
