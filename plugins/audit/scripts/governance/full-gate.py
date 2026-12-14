#!/usr/bin/env python3
"""The one command of the third place: a pre-push hook's whole obligation.

WHY IT EXISTS. `run-test-gate.py --full --record` is the one measurement
`meta.fullGate` deserves - the whole product, not one phase's or one task's
claim - but a pre-push hook or a CI step should not have to spell that
sentence out itself, refuse a phase argument beside `--full`, or decide what
a plan with no third place declared means. This file is that decision, made
once: run the real command as a SUBPROCESS (an entry point may not import
another entry point - `_deps.KNOWN_LAYER_DEBT` is the list of the rare
exceptions and this is not one), stream what it prints, and exit with its
code.

THE ONE BRANCH THIS FILE DECIDES FOR ITSELF. With no `meta.fullGate`
declared, `run-test-gate.py --full` refuses (exit 2 - a phase-scope caller
asking for a run with nothing to run is a usage error). A pre-push hook is
not that caller: a plan that never declared a third place must not block
every push from every contributor, forever, over a gate nobody asked for.
So THIS file asks whether a RUNNABLE full gate is declared, before invoking
anything, and answers with the sentence and exit 0 rather than letting the
runner's own usage refusal reach an operator's shell as a blocked push. The
question goes through `_evidence_io.full_gate`, the list `run-test-gate.py`'s
own `_run_full` runs and every reader counts a recorded run against, so a
`meta.fullGate` holding only review-only entries is no third place here
either - the entries it left out are named in the sentence.

THE RED BRANCH LEARNS, AND STILL BLOCKS. After the runner exits non-zero,
this file reads the run it recorded - the plan's full-run record, read back
as a row (`_evidence_io.read_rows`, then `row_by_run` with the run id off the
runner's own `evidence: recorded` line) - and files what the run
taught through `audit-task.py`, as subprocesses: a `couple` and a `bug-add`
for each `selectionMiss` entry, and a `couple --caught` for each suite the
plan already coupled that the runner named failing and the row does not list
as a miss of its own. Each verb's own output
is printed and its exit code named. The exit stays the runner's: a learned
miss is still a red run, and the push it was guarding is still refused.

WHAT IT NEVER ACTS ON. A green run (the runner's exit is the verdict, not
whatever a row says). A run the runner said it did NOT record - a run the
plan or the ledger holds for that head is some other run's. A failure the runner did not
NAME: every miss is re-checked against `_evidence_io.named_failing_suites`,
the one reading of "named", so a suite read off a tail of output is reported
as not learned rather than coupled. A miss whose `sources` the row CUT
(`sourcesDropped`): coupling a suite to a prefix of what it depends on is a
narrowing nobody would see, so the bug is filed saying so and pointing at the
plan, where the full list is the tasks' own files. And a miss an OPEN bug
already tracks, or a coupling that already covers every source named - a
push retried on the same red would otherwise file the same bug each time.

A PHASE'S CI RUN IS RECORDED HERE - THE ONE PATH FROM CI TO THE PLAN.
`--ci-run <runId> --phase <P>` reads that run from GitHub (`gh run view`,
through `ci_view`, the one seam), writes it on the phase as `ci` {runId, sha,
conclusion, at} - `sha` the head the run graded, as CI reports it - and keeps
every earlier record in `ci.history`. The step driver hands every run its
`ci.cadence` dispatched to this verb.

A RED RUN UPDATES ONE RECORD; IT FILES NO BUG. A red conclusion (`CI_RED`)
writes `ci.red`, the phase's one record of "CI red at the phase head": the
head, the run, the conclusion, the failing jobs with each one's failing steps
(`failing`, or `failingWhy` when that list cannot say them), and `openedBy`,
the run that turned the phase red. A later red run updates that record rather
than adding another, and a green run closes it (`closedBy`) - see
`_red_after`. This used to file one high bug per red run, and an open high bug
fails every task gate: the tasks fixing the red could not pass their own gate
while it was open, each red run added another bug, and the bug reddened the
next CI run's status step, which filed another. `ci.red` is read by no status
gate, so a task gate - the fix tasks' - is not red for it; the drive reads it
(`drive-phase.ci_red_stop`) and holds sign-off and landing while it is open,
and this repository's release guard (`.claude/hooks/guard-release.py`,
`read_held_phases`) reads it through `open_red` below and refuses a release
while any phase holds one open - merged or not, under any cadence or none.

WHAT THE RECORD NEEDS IS READ APART FROM WHAT A RED RUN ADDS. The run's id,
head, status and conclusion are read first (`CI_CORE_FIELDS`); only they
being unreadable is "the run cannot be read". The jobs are read in a second
call, for a red run alone: jobs gh cannot list are said in `failingWhy`, in
gh's words, and the run is recorded all the same. `--ci-unreported` records a
run whose word no read got - not listed at the sign-off commit, or listed and
not readable, which `--run` names - and the basis says which. What each state
writes, and what the step driver then does (`drive-phase.ci_settle`):

  known                    | written on phase.ci    | exit | the drive
  -------------------------+------------------------+------+----------------
  run concluded            | runId, sha,            | 0    | did-line; run
                           |   conclusion, at       |      |   no longer held
    ...red (CI_RED)        | ...and ci.red opened,  | 0    | did-line;
                           |   or updated, naming   |      |   sign-off and
                           |   failing jobs, steps  |      |   landing held
    ...red, jobs unread    | ...ci.red saying they  | 0    | the same
                           |   could not be read,   |      |
                           |   in gh's words        |      |
    ...green (success)     | ...ci.red closed       | 0    | did-line
  same run read again      | nothing                | 0    | did-line
  run not concluded        | runId, sha, at, basis  | 0    | at a close: not
                           |   (its status), never  |      |   asked; at the
                           |   a conclusion         |      |   commit: asked
  not listed, at the       | sha, at, basis         | 0    | goes on
    commit (--ci-unreported)                       |      |
  listed, core unreadable  | runId, sha, at, basis  | 0    | goes on
    at the commit          |   quoting gh (via      |      |
    (--ci-unreported --run)|   --ci-unreported)     |      |
  core unreadable (gh      | nothing - refused,     | 6    | at a close:
    refuses or is absent,  |   naming the rerun and |      |   did-line, run
    not JSON, another run, |   --ci-unreported      |      |   held; at the
    no head, no status)    |                        |      |   commit: the row
                           |                        |      |   above
  the plan would not       | nothing - refused,     | 1    | stops, with the
    validate with the      |   naming the repair    |      |   words; the next
    record                 |   and the way on       |      |   `next` reads
                           |   without CI           |      |   again
  plan lock held or stale  | nothing - refused,     | 1    | the same stop
                           |   naming the rerun or  |      |
                           |   the lock command     |      |
  flags asked wrongly      | nothing; GitHub not    | 2    | the same stop
                           |   asked                |      |
  CI not configured, or    | nothing: no verb is    | -    | -
    the phase never pushed |   run, `ci` stays      |      |
                           |   absent               |      |

A list the drive cannot read reaches this verb only at the sign-off commit,
as `--ci-unreported` with a basis quoting gh; at a close it is a did-line and
nothing is recorded. Every stop names its next step, and `ci.cadence` taken
out of the audit config is the way on that needs no CI at all.

No conclusion is ever filled in: a run CI had not concluded is written with
the `basis` that says so, never left out and never given a default. The same
run read again with nothing new writes nothing; a different run replaces the
record, names the one it replaced (`supersedes`) and appends itself to
`history`, so no run recorded here is ever dropped from the plan.

A RECORDED RUN IS LEARNED FROM WITHOUT RUNNING IT AGAIN. `--learn-from
<runId>` runs NOTHING: it reads that run as the recorded runs hold it - the
plan's full-run record (the newest full run, of any verdict), or an older
full run's frozen row in the evidence ledger (`_evidence_io.read_rows`, then
`row_by_run`) - and hands it to `learn_from_row`, the same function the red
branch calls - the rules above are stated once. It refuses a run id neither
holds (naming any file it could not read in full; a full run a newer one
replaced is no longer held), a run that is not full scope, and a green run.

Usage:
  full-gate.py <manifest> [--project-dir DIR]
  full-gate.py <manifest> --learn-from RUNID [--project-dir DIR]
  full-gate.py <manifest> --ci-run RUNID --phase P [--project-dir DIR]
  full-gate.py <manifest> --ci-unreported SHA --phase P --basis TEXT|-
                          [--run RUNID] [--project-dir DIR]
      (a run not reported, or - with --run - listed and not readable; the
      basis says which)

Exit codes:
  0  no runnable meta.fullGate entry declared (nothing to run), or the full
     run was green;
     with --learn-from, the learning ran - even when it filed nothing;
     with --ci-run/--ci-unreported, the run is recorded (or was already)
  1  the full run was red - whether or not a miss was learned from it; with
     --learn-from, the run was refused, the recorded runs could not be read,
     a learning verb failed, or the learning raised; with --ci-run or
     --ci-unreported, the record was refused (the plan would not validate
     with it) or not written (the plan lock)
  2  usage error (an unknown flag - --writer among them, which names a ledger
     file no run writes any more - a CI flag beside another
     mode, no --phase, a phase the plan lacks, --basis missing or stray,
     --run without --ci-unreported), or the manifest will not load
  6  with --ci-run, the run's core could not be read; nothing was written

A verb that fails while learning from a run this file made is printed with its
exit code and does not change this file's own: the runner's verdict is the
only one it reports. With --learn-from there is no runner's verdict, so a
failed verb is the answer.

This module carries no `--selftest` of its own; its cases live in
tests/test_full_gate.py.

Stdlib only, Python 3.8 compatible.
"""
import argparse
import errno
import json
import os
import shutil
import subprocess
import sys
import time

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
import _loader  # noqa: E402  (script_path: resolves run-test-gate.py and
#                              audit-task.py by basename, never loads either -
#                              the subprocess boundary below is exactly why
#                              those edges are not counted by `_deps`)
import _manifest_io as _mio  # noqa: E402  (dual-format loader; single-file OR shards)
import _evidence_io as _ev  # noqa: E402  (row_by_run, named_failing_suites)
import _journal_io  # noqa: E402  (append_event: the one builder of a phase.ci row)
import _status_facts  # noqa: E402  (CLOSED_BUG: the one reading of "not open"; CI_RED)
import _panel_write  # noqa: E402  (project_of_manifest: the project a named manifest is in)
import _manifest_rules as _rules  # noqa: E402  (bound_validator: the plan revalidated with a ci record in place)
import _utc_stamp  # noqa: E402  (utc_stamp: when a CI run was read)

# --- delegating the run -----------------------------------------------------------
E_OK, E_FAIL, E_USAGE = 0, 1, 2

PREFIX = "[full-gate]"

NO_THIRD_PLACE = (
    "%s no meta.fullGate declared - this plan names no third place, so "
    "nothing here blocks the push" % (PREFIX,))


REVIEW_ONLY_LEFT_OUT = (
    "%s meta.fullGate names only review-only entries (%s) - no runnable full "
    "gate is declared, so nothing here blocks the push")


def declares_full_gate(manifest):
    """True when `meta.fullGate` names at least one RUNNABLE entry.

    `_evidence_io.full_gate`, the one list the runner records and every
    reader counts against - so a fullGate holding only review-only entries
    is no third place here exactly as it is to the release guard and the
    status, rather than a declared gate the runner can record nothing for.
    """
    return bool(_ev.full_gate(manifest)["commands"])


def _feed_stdin(proc, text):
    """Write `text` to the child's stdin and close it. A verb that exits before
    it reads (an argparse refusal, a bad manifest path) leaves a closed pipe, and
    the write or the close meets it: that is the child having refused, not a
    fault here, so it is not raised - the child's own lines and exit code, read
    by the caller, are the answer. Windows reports the same pipe as EINVAL.

    The text is written whole before any output is read: a verb reads its stdin
    before it prints, so neither pipe fills."""
    try:
        proc.stdin.write(text)
        proc.stdin.close()
    except OSError as exc:
        if not isinstance(exc, BrokenPipeError) \
                and exc.errno not in (errno.EPIPE, errno.EINVAL):
            raise
    finally:
        try:
            proc.stdin.close()
        except OSError:
            pass


def _stream_subprocess(cmd, out, stdin=None):
    """Run `cmd`, printing every line of its combined output as it arrives,
    and return its exit code. `stdin`, when given, is the text fed to the
    child's standard input; without it the child inherits ours.

    THE SEAM. A test replaces this function rather than the subprocess module
    itself, so a fixture can hand back canned lines and an exit code without
    a real child process - the same shape `derive-phase-gate.py`'s `_spawn`
    is replaced by in its own tests. Combined stdout+stderr, unbuffered line
    by line, because the point of streaming at all is that an operator
    watching a pre-push hook sees the runner's own progress rather than a
    silence followed by one final verdict.
    """
    import subprocess
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, text=True,
                            stdin=None if stdin is None else subprocess.PIPE,
                            encoding="utf-8", errors="replace", bufsize=1)
    try:
        if stdin is not None:
            _feed_stdin(proc, stdin)
        for line in proc.stdout:
            out(line.rstrip("\n"))
    except BaseException:
        proc.kill()
        raise
    finally:
        proc.stdout.close()
        proc.wait()
    return proc.wait()


def _run_full_gate(manifest_path, project_dir, out):
    """Build and run the one delegated command, returning its exit code.

    NEVER RE-IMPLEMENTS THE RUN. Every flag here is `run-test-gate.py`'s own:
    `--full --record` is the measurement this file exists to make easy to
    reach. `project_dir` is ALWAYS passed - the caller's `--project-dir`, or
    the project `main` resolved for the manifest - so the runner records into
    the very plan the red branch then reads.
    """
    cmd = [sys.executable, _loader.script_path("run-test-gate.py"),
          manifest_path, "--full", "--record"]
    if project_dir:
        cmd += ["--project-dir", project_dir]
    return _stream_subprocess(cmd, out)


# --- learning from a red run ----------------------------------------------------
# The runner prints exactly one of these for a `--record` run, and the run id
# after the first is the only pointer to the row this run wrote.
RECORDED_MARK = "evidence: recorded "
NOT_RECORDED_MARK = "evidence: NOT recorded"
# What a read of the recorded runs covers, as a refusal names it.
RECORDED_RUNS = ("the recorded runs (the plan's records and the evidence "
                 "ledger's older rows)")


def bug_title(test):
    """The title of the bug a selection miss files - the runner's own remedy
    spells the same one, pinned by a case, so a bug pasted from that line and
    one filed here read as the same bug."""
    return "SELECTION MISS: %s" % (test,)


def bug_description(miss, run_id, head):
    """The sentence the runner's remedy files as the bug's description."""
    return ("full run %s at %s failed %s, and no derived sign-off gate in %s "
            "listed it" % (run_id, head, miss.get("test"),
                           ", ".join(miss.get("phases") or [])))


def recorded_run(lines):
    """`(state, value)` read off the runner's printed lines: `("recorded",
    runId)`, `("not-recorded", the runner's line)`, or `(None, None)` when
    neither line was printed."""
    for line in lines:
        text = line.strip()
        if text.startswith(RECORDED_MARK):
            return "recorded", text[len(RECORDED_MARK):].strip()
        if text.startswith(NOT_RECORDED_MARK):
            return "not-recorded", text
    return None, None


def start_moment(now=None):
    """The moment a run starts, in epoch seconds FLOORED TO THE WHOLE SECOND:
    the runner stamps a row's `ts` at whole-second precision, so an unfloored
    start taken later within the same second would read this run's own row
    as earlier than the run."""
    return float(int(time.time() if now is None else now))


def _moment_text(epoch):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(epoch))


def _newest_full_since(rows, started):
    """The newest full row stamped at or after `started` (epoch seconds) -
    this run's, when the runner printed no evidence line at all.

    BOUNDED BY THE MOMENT rather than by the head: an earlier full run at the
    same head would otherwise be read as this one and its miss filed a second
    time. COMPARED AS MOMENTS, never as text, through `_evidence_io`'s own
    `stamp_moment` and `newest_row` - the one moment read and the one order
    the ledger's readers share - because a fractional second or an offset
    spelling sorts differently as a string than it falls in time. A `ts` that
    names no moment is not since anything."""
    since = [r for r in rows or [] if isinstance(r, dict)
             and r.get("scope") == _ev.FULL_SCOPE
             and _stamped_since(r, started)]
    return _ev.newest_row(since)


def _stamped_since(row, started):
    moment = _ev.stamp_moment(row.get("ts"))
    return moment is not None and moment >= started


def find_row(rows, lines, started, lost):
    """`(row, why)` - the run this run recorded, read as a row (the plan's
    full-run record, or a frozen ledger row), or None and the sentence
    saying why nothing can be acted on.

    `lost` names each file `read_rows` could not read in full
    (`_evidence_io.lost_in_read`: the ledger's, then the plan's). A run not
    among the readable ones is then never called absent: it may be in what
    that read lost, so the sentence names those files, as `--learn-from`'s
    own refusal does."""
    state, value = recorded_run(lines)
    if state == "not-recorded":
        return None, ("the runner printed %r, so there is no record of this "
                      "run to learn from; a run the plan or the ledger holds "
                      "is some other run's" % (value,))
    if state == "recorded":
        row = _ev.row_by_run(rows, value)
        if row is None:
            return None, ("the runner printed that it recorded %s, and the "
                          "readable recorded runs (the plan's records and the "
                          "evidence ledger's rows) hold no run with that id%s"
                          % (value, _lost_note(lost)))
        return row, None
    row = _newest_full_since(rows, started)
    if row is None:
        return None, ("the runner printed no evidence line, and the readable "
                      "recorded runs hold no full run stamped since %s%s"
                      % (_moment_text(started), _lost_note(lost)))
    return row, None


def _lost_note(lost):
    """`find_row`'s tail naming the files read with losses, or ""."""
    if not lost:
        return ""
    return ("; %s could not be read in full - the run may be on a line that "
            "read lost, so repair it before asking again (full-gate.py "
            "--learn-from <runId>)" % (", ".join(lost),))


def _couple_skip(miss, run_id, head, coupled):
    """Why a miss is not coupled, or None when it should be."""
    test, sources = miss.get("test"), list(miss.get("sources") or [])
    phases = ", ".join(miss.get("phases") or []) or "no named phase"
    if miss.get("sourcesDropped"):
        return ("no couple for %s: run %s's selectionMiss keeps only the "
                "first %d of its sources (sourcesDropped: %s), and coupling "
                "the suite to that prefix would narrow it silently; the full "
                "list is the files of the tasks of %s in the plan"
                % (test, run_id, len(sources), miss.get("sourcesDropped"),
                   phases))
    if not sources:
        return ("no couple for %s: the tasks of %s declare no files to "
                "couple it to (run %s)" % (test, phases, run_id))
    if not head:
        return ("no couple for %s: run %s records no head, and a coupling "
                "names the head that taught it" % (test, run_id))
    held = coupled.get(test)
    if held is not None and all(s in held for s in sources):
        return ("no couple for %s: meta.coupling already couples it to "
                "every source run %s names" % (test, run_id))
    return None


def _described(miss, run_id, head):
    """The bug's description: the runner's sentence, plus what the row cut."""
    text = bug_description(miss, run_id, head)
    if miss.get("sourcesDropped"):
        text += (". Not coupled: the row keeps only the first %d sources "
                 "(sourcesDropped: %s); the full list is the files of the "
                 "tasks of those phases in the plan"
                 % (len(miss.get("sources") or []), miss["sourcesDropped"]))
    if miss.get("phasesDropped"):
        text += (". The row keeps only the phases named (phasesDropped: %s)"
                 % (miss["phasesDropped"],))
    return text


def _verb_with_text(label, test, argv, flag, text):
    """The plan's verb tuple for `argv` plus one prose option whose value is
    text this file built. That value goes on stdin (`-` on argv): `audit-task.py`
    reads the marks a shell leaves (a run of spaces, whitespace before
    punctuation) off every prose value on argv and refuses it - right for a line
    a person typed, wrong for a sentence assembled from a row's pieces, which
    holds a doubled space whenever a piece did. Stdin carries the text of ONE
    option per call, so a verb with a second built prose option needs a second
    channel, not a second call of this. A blank text goes on argv, where a verb
    reads an empty value as none."""
    if not str(text).strip():
        return (label, test, list(argv) + [flag, ""], None)
    return (label, test, list(argv) + [flag, "-"], text)


def learning_plan(row, coupled, open_titles, listing):
    """What a red row teaches: `{"verbs": [(label, test, argv, stdin)], "notes":
    [line]}`, `stdin` being the text a verb reads on its standard input (None
    for a verb that reads none).

    `coupled` maps each test the plan already couples to its sources, read
    BEFORE anything here writes - so a suite coupled by this run is not also
    credited with a catch by it. `open_titles` maps an open bug's title to
    its id. `listing` is `_evidence_io.suite_listing` of the project, the
    tracked files each miss is pinned onto. Nothing is run and nothing else
    is read.

    EVERY MISS IS RE-ASKED, never trusted off the row: a suite counts only
    when a step whose runner NAMED its failing suites names it
    (`_evidence_io.named_failing_suites`, compared by `same_suite`), so a
    failure read off a tail of output is a note, never a verb.

    A MISS IS FILED UNDER ITS ONE TRACKED PATH (`_evidence_io.pin_suite`),
    never under the runner's spelling: `couple --test` and `bug-add --files`
    name a path the plan can open, and the existing-coupling check reads the
    key the plan holds. A spelling that pins to none or several still files
    its bug - the failure happened - with no `--files` and no coupling, and
    a note naming why."""
    run_id = str(row.get("runId") or "")
    head = (row.get("testedState") or {}).get("head")
    steps = row.get("steps") or []
    named = _ev.named_failing_suites(steps)
    verbs, notes = [], []
    notes.extend("not learned from run %s: the runner did not name the "
                 "failing suites (basis: %s)" % (run_id, basis)
                 for basis in _ev.unnamed_failure_bases(steps))
    misses = [m for m in row.get("selectionMiss") or [] if isinstance(m, dict)]
    if row.get("selectionMissDropped"):
        notes.append("not learned from run %s: its selectionMiss keeps the "
                     "first %d misses (selectionMissDropped: %s), and the "
                     "rest are named nowhere this file can read"
                     % (run_id, len(misses), row["selectionMissDropped"]))
    for miss in misses:
        spelled = miss.get("test")
        if not spelled or not any(_ev.same_suite(spelled, s, listing)
                                  for s in named):
            notes.append("not learned from run %s: it records a miss for %s, "
                         "and no step whose runner named its failing suites "
                         "names it" % (run_id, spelled))
            continue
        test, why = _ev.pin_suite(spelled, listing)
        pinned = dict(miss, test=test if test is not None else spelled)
        if test is None:
            notes.append("no couple for %s: it pins to no one tracked path - "
                         "%s; the bug is filed naming no file" % (spelled, why))
        else:
            skip = _couple_skip(pinned, run_id, head, coupled)
            if skip:
                notes.append(skip)
            else:
                verbs.append(("couple", test, [
                    "couple", "--test", test,
                    "--sources", ",".join(miss["sources"]),
                    "--basis-run", run_id, "--basis-head", head,
                    "--phases", ",".join(miss.get("phases") or [])], None))
        title = bug_title(pinned["test"])
        if title in open_titles:
            notes.append("no bug for %s: %s is already open under the title "
                         "%r" % (pinned["test"], open_titles[title], title))
            continue
        verbs.append(_verb_with_text(
            "bug-add", pinned["test"],
            ["bug-add", title, "--severity", "med"]
            + (["--files", test] if test is not None else []),
            "--description",
            _described(pinned, run_id, head or "an unrecorded head")))
    # EACH NAMED SUITE IS PINNED TO ONE COUPLED KEY OR TO NONE
    # (`_evidence_io.resolve_named`): a runner may print a suite relative to
    # its own directory, and a name that fits several coupled suites cannot
    # say which one failed - crediting any of them would reset the age of a
    # coupling that caught nothing, so that name credits none.
    #
    # A SUITE THIS ROW LISTS AS ITS OWN MISS IS NEVER ITS CATCH: the row says
    # no derived gate ran it, so no coupling did the work a catch credits -
    # whichever run taught the coupling, in whatever order imported rows are
    # learned from, and whether this row's `couple` created it or widened it.
    # Asked of `_evidence_io.own_miss`, the reading `couple --caught` refuses
    # by: equal or pinned to one tracked path, never a suffix, so a miss
    # spelled one way cannot withhold a catch from a different suite.
    caught, own = [], []
    for spelling in named:
        key, why = _ev.resolve_named(spelling, list(coupled))
        if key is not None and _ev.own_miss(row, [key, spelling], listing):
            if key not in own:
                own.append(key)
                notes.append("no catch credited for %s in run %s: its own "
                             "selectionMiss lists that suite, so no derived "
                             "gate ran it and no coupling caught anything"
                             % (key, run_id))
        elif key is not None:
            if key not in caught:
                caught.append(key)
        elif _ev.listed_by(spelling, list(coupled)):
            notes.append("no catch credited for %s in run %s: %s"
                         % (spelling, run_id, why))
    verbs.extend(("couple --caught", key, ["couple", "--test", key,
                                           "--caught", run_id], None)
                 for key in caught)
    return {"verbs": verbs, "notes": notes}


def _plan_state(manifest):
    """`(coupled, open_titles)` off the plan as it stands - `learning_plan`'s
    two inputs. Open means not in `_status_facts.CLOSED_BUG` by the bug's
    EFFECTIVE status, so a bug whose fix task is done is not open."""
    meta = manifest.get("meta") or {}
    coupled = dict((e.get("test"), list(e.get("sources") or []))
                   for e in meta.get("coupling") or []
                   if isinstance(e, dict) and e.get("test"))
    by_id = _mio.tasks_by_id(manifest)
    open_titles = dict((b.get("title"), b.get("id"))
                       for b in manifest.get("bugs") or []
                       if isinstance(b, dict) and b.get("title")
                       and _mio.effective_bug_status(b, by_id)
                       not in _status_facts.CLOSED_BUG)
    return coupled, open_titles


def _run_verb(label, test, argv, stdin, manifest_path, project, out):
    """Run one `audit-task.py` verb, printing what it is and what it said, with
    `stdin` (the text it reads there, or None) fed to it. Returns its exit code."""
    cmd = ([sys.executable, _loader.script_path("audit-task.py")] + argv
           + [manifest_path, "--project-dir", project])
    out("%s learning: audit-task.py %s for %s" % (PREFIX, label, test))
    code = (_stream_subprocess(cmd, out) if stdin is None
            else _stream_subprocess(cmd, out, stdin=stdin))
    out("%s audit-task.py %s for %s exited %d%s"
        % (PREFIX, label, test, code,
           "" if code == 0 else " - its own lines above say what it refused"))
    return code


def learn_from_row(row, manifest_path, project, out):
    """Act on one red full row: `{"verbs": ran, "failed": failed, "error":
    sentence or None}`.

    THE ONE PLACE THE LEARNING HAPPENS, for both doors into it - the red
    branch of a run this file made, and `--learn-from` over a row some other
    machine recorded. Neither door re-states a rule: which misses count,
    which catches are credited, what is skipped as already filed, is all
    `learning_plan`'s, read against the plan as it stands now.

    Every refusal to act is printed with its reason - a red run that taught
    nothing says so, rather than looking like one that was never asked."""
    try:
        manifest = _mio.load_manifest(manifest_path)
    except Exception as exc:
        why = "the plan could not be re-read (%s)" % (exc,)
        out("%s learned nothing from run %s: %s"
            % (PREFIX, row.get("runId"), why))
        return {"verbs": 0, "failed": 0, "error": why}
    coupled, open_titles = _plan_state(manifest)
    plan = learning_plan(row, coupled, open_titles,
                         _ev.suite_listing(project))
    for note in plan["notes"]:
        out("%s %s" % (PREFIX, note))
    if not plan["verbs"]:
        why = ("each line above says why" if plan["notes"] else
               "it names no selection miss and no coupled suite as failing, "
               "and the runner's own lines above say whether the question "
               "could be asked")
        out("%s learned nothing from run %s: %s"
            % (PREFIX, row.get("runId"), why))
        return {"verbs": 0, "failed": 0, "error": None}
    failed = [label for label, test, argv, stdin in plan["verbs"]
              if _run_verb(label, test, argv, stdin, manifest_path, project,
                           out) != 0]
    return {"verbs": len(plan["verbs"]), "failed": len(failed), "error": None}


def learn(manifest_path, project, lines, started, out):
    """Act on the run a red run recorded; return how many verbs failed."""
    try:
        recorded = _ev.read_rows(project, manifest_path=manifest_path)
    except Exception as exc:
        out("%s learned nothing: %s could not be read (%s)"
            % (PREFIX, RECORDED_RUNS, exc))
        return 0
    row, why = find_row(recorded.get("rows") or [], lines, started,
                        _ev.lost_in_read(project, recorded))
    if row is None:
        out("%s learned nothing: %s" % (PREFIX, why))
        return 0
    return learn_from_row(row, manifest_path, project, out)["failed"]


# --- learning from a recorded run, running nothing --------------------------------
# The run the id names is read where every recorded run is read: the plan's
# full-run record holds the newest full run of any verdict, and an older full
# run is read off its frozen ledger row while that row is there.
def row_refusal(row, run_id):
    """Why the recorded run `run_id` (`row`) cannot be learned from, or None.
    Red is `_evidence_io.row_is_red`, the runner's own reading, and a run
    that exited red is the one the red branch learns from."""
    scope = row.get("scope")
    if scope != _ev.FULL_SCOPE:
        return ("run %s is a run of scope %r, not %r - a selection miss is "
                "asked only of the third place's run"
                % (run_id, scope, _ev.FULL_SCOPE))
    if not _ev.row_is_red(row):
        return ("run %s passed - a green run has nothing to teach"
                % (run_id,))
    return None


def _missing_row(recorded, run_id, project, manifest_path):
    """The refusal for a run id the recorded runs do not hold:
    `_evidence_io.run_not_found`, the one sentence every lookup by run id
    refuses with - both places named, each file that could not be read in
    full (the run may be in what that read lost, and 'no such run' would then
    be a false answer), and that a run a newer one replaced is no longer
    held."""
    return _ev.run_not_found(project, recorded, manifest_path, run_id)


def learn_from(manifest_path, project, run_id, out):
    """`--learn-from`: learn from the recorded run `run_id` - the plan's
    full-run record or an older run's frozen ledger row - running no gate.
    Returns the exit code.

    EXIT 1 WHEN THE LEARNING DID NOT HAPPEN OR DID NOT FINISH - a refused
    run, recorded runs that could not be read, a verb that failed, a raise.
    Unlike the red branch there is no runner's verdict to preserve here: the
    learning IS the command, so its failure is the answer. Exit 0 once it
    ran, including when it filed nothing, and the lines above the summary
    say why."""
    try:
        recorded = _ev.read_rows(project, manifest_path=manifest_path)
    except Exception as exc:
        out("%s cannot learn from run %s: %s could not be read (%s)"
            % (PREFIX, run_id, RECORDED_RUNS, exc))
        return E_FAIL
    row = _ev.row_by_run(recorded.get("rows") or [], run_id)
    why = (_missing_row(recorded, run_id, project, manifest_path)
           if row is None else row_refusal(row, run_id))
    if why:
        out("%s cannot learn from run %s: %s" % (PREFIX, run_id, why))
        return E_FAIL
    try:
        done = learn_from_row(row, manifest_path, project, out)
    except Exception as exc:
        out("%s learned nothing from run %s: learning raised %s: %s"
            % (PREFIX, run_id, type(exc).__name__, exc))
        return E_FAIL
    if done["error"]:
        return E_FAIL
    if done["failed"]:
        out("%s learning from run %s ran %d verb(s); %d failed, printed above"
            % (PREFIX, run_id, done["verbs"], done["failed"]))
        return E_FAIL
    if done["verbs"]:
        out("%s learned from run %s: %d verb(s) ran, none failed"
            % (PREFIX, run_id, done["verbs"]))
    return E_OK


# --- a phase's CI run: read, recorded on the phase, a red one held ------------
# The table of what each state writes is in the module docstring; the code below
# is its rows, in order: read the run (`ci_view`, `read_ci_run`, and for a red
# one `read_ci_jobs`), compose the record (`ci_record`, `unreported_record`),
# then revalidate the plan with it in place and write it under the plan lock,
# with its history and the phase's one red record (`write_ci`, `_put_ci`).
CI_KEY = "ci"
# The conclusions that open or update `ci.red`, read from `_status_facts`, the
# one copy of which conclusions are red.
CI_RED = _status_facts.CI_RED
# What a record NEEDS, read first and alone: a `gh` that cannot answer for
# these cannot say which run it graded or how it ended. The jobs are detail
# for a red run's record, read in a second call, so a `gh` that cannot list
# them (an older one that does not know the field) costs the record its job
# names and never costs the run its record.
CI_CORE_FIELDS = "databaseId,headSha,headBranch,status,conclusion,url"
CI_JOBS_FIELDS = "jobs"
CI_TIMEOUT = 120
# The run's core could not be read: nothing was written, and the caller may go
# on without it. Distinct from E_FAIL (a record that was refused), and
# above the codes `_locks` gives a held, stale or own lock (3, 4, 5), so no
# reader of an exit code takes one for the other.
E_UNREAD = 6
# How much of gh's own words a refusal or a record quotes: one line, folded, cut
# by `_output.clip_bytes` and marked when cut.
CI_SAID_BYTES = 200


def ci_view(run_id, cwd, fields=CI_CORE_FIELDS):
    """`(code, stdout, stderr)` of `gh run view <run_id> --json <fields>` in
    `cwd`.

    THE ONE SEAM TO GITHUB in this file, which a case replaces. It never
    raises, never reads stdin and never prompts: no `gh` on PATH, a timeout or
    a refused start is a code and a sentence, which the reader refuses. `gh`
    is resolved through PATH by `shutil.which`, so the `.cmd` a Windows install
    puts there is found as the binary is elsewhere."""
    gh = shutil.which("gh")
    if gh is None:
        return 127, "", "gh is not on PATH, so GitHub could not be asked"
    env = dict(os.environ, GH_PROMPT_DISABLED="1", GIT_TERMINAL_PROMPT="0")
    try:
        done = subprocess.run([gh, "run", "view", str(run_id), "--json",
                               fields], cwd=cwd, env=env,
                              stdin=subprocess.DEVNULL, capture_output=True,
                              text=True, encoding="utf-8", errors="replace",
                              timeout=CI_TIMEOUT)
    except (OSError, subprocess.SubprocessError) as exc:
        return 127, "", "gh could not be run (%s: %s)" % (type(exc).__name__, exc)
    return done.returncode, done.stdout, done.stderr


def _said(text):
    """The first non-blank line of `text`, folded, at most `CI_SAID_BYTES` of
    UTF-8 and marked when cut - or "no output"."""
    lines = [" ".join(ln.split()) for ln in str(text or "").splitlines()
             if ln.strip()]
    if not lines:
        return "no output"
    cut = _output.clip_bytes(lines[0], CI_SAID_BYTES)
    return cut if cut == lines[0] else cut.rstrip() + "..."


def read_ci_run(run_id, code, text, err):
    """`(run, None)` - the run's core as GitHub described it - or `(None,
    why)`.

    A run is READ only when the answer is the run asked for, names the head it
    graded and a status, and - once completed - a conclusion: anything short
    of that is a run that cannot be read, and the caller writes nothing,
    rather than a record holding a guess. `run` carries `runId`, `sha`,
    `status`, `conclusion` ("" while not completed), `branch` and `url`; the
    jobs are `read_ci_jobs`'s, and only a red run asks for them."""
    if code != 0:
        return None, "gh exited %d: %s" % (code, _said(err or text))
    try:
        body = json.loads(text)
    except ValueError:
        return None, "gh's answer is not JSON (%s)" % (_said(text),)
    if not isinstance(body, dict):
        return None, "gh's answer is not a JSON object"
    if str(body.get("databaseId")) != str(run_id):
        return None, "gh answered for run %s, not for run %s" % (
            body.get("databaseId"), run_id)
    sha, status = body.get("headSha"), body.get("status")
    conclusion = body.get("conclusion")
    if not isinstance(sha, str) or not sha.strip():
        return None, "the run names no head it graded (headSha)"
    if not isinstance(status, str) or not status.strip():
        return None, "the run names no status"
    if conclusion is not None and not isinstance(conclusion, str):
        return None, "the run's conclusion is not a word (%r)" % (conclusion,)
    if status == "completed" and not conclusion:
        return None, "the run is completed and names no conclusion"
    return {"runId": str(run_id), "sha": sha.strip(), "status": status,
            "conclusion": conclusion or "",
            "branch": str(body.get("headBranch") or ""),
            "url": str(body.get("url") or "")}, None


def _failed_steps(job):
    """The names of a red `job`'s failing steps, in the order gh lists them:
    those whose conclusion is in `CI_RED` - else those that ended `cancelled`,
    since a job that ran out of time or was killed ends the step it was in as
    cancelled rather than failed - and empty when gh lists neither."""
    steps = [s for s in (job.get("steps") if isinstance(job.get("steps"), list)
                         else []) if isinstance(s, dict)]
    red = [s for s in steps if s.get("conclusion") in CI_RED]
    return [str(s.get("name")) for s in red or [
        s for s in steps if s.get("conclusion") == "cancelled"]]


def read_ci_jobs(code, text, err):
    """`(jobs, None)` - `{"count", "failing"}`, `failing` one `{"job",
    "steps"}` per job whose conclusion is in `CI_RED`, `steps` that job's
    failing steps (`_failed_steps`) - or `(None, why)`, gh's words when it
    could not list them. Detail for a red run's record: an answer refused here
    is said in the record, never a reason to refuse the run."""
    if code != 0:
        return None, "gh exited %d: %s" % (code, _said(err or text))
    try:
        body = json.loads(text)
    except ValueError:
        return None, "gh's answer is not JSON (%s)" % (_said(text),)
    jobs = body.get("jobs") if isinstance(body, dict) else None
    if not isinstance(jobs, list):
        return None, "gh's answer holds no list of jobs"
    return {"count": len(jobs),
            "failing": [{"job": str(j.get("name")), "steps": _failed_steps(j)}
                        for j in jobs if isinstance(j, dict)
                        and j.get("conclusion") in CI_RED]}, None


def ci_record(run, at, jobs=None, jobs_why=None):
    """The `ci` a read run writes: its conclusion once CI reported one, else
    the basis saying it had not - never a conclusion filled in. A red run also
    names what failed: `failing` (`read_ci_jobs`), and `failingWhy` when that
    list cannot say it - the jobs could not be read (`jobs_why`, gh's words),
    or none of the jobs the run lists ended red."""
    record = {"runId": run["runId"], "sha": run["sha"], "at": at}
    if run["status"] != "completed":
        # The read time is `at`, never part of the basis: a basis carrying it
        # differs on every re-read of the same run, and `_unchanged` would
        # write the record and its row again.
        record["basis"] = ("run %s was %s when read, so CI had not reported "
                           "a conclusion" % (run["runId"], run["status"]))
        return record
    record["conclusion"] = run["conclusion"]
    if run["conclusion"] not in CI_RED:
        return record
    if jobs is None:
        record["failingWhy"] = ("the failing jobs could not be read (%s); "
                                "open the run for them" % (jobs_why,))
        return record
    record["failing"] = jobs["failing"]
    if not jobs["failing"]:
        record["failingWhy"] = ("none of the %d job(s) the run lists ended %s; "
                                "open the run for why"
                                % (jobs["count"], ", ".join(CI_RED)))
    return record


def unreported_record(sha, basis, at, run_id=None):
    """The `ci` for a run dispatched on `sha` whose word no read got - not
    listed, or listed as `run_id` and not readable: no conclusion, and the
    caller's basis saying which."""
    record = {"sha": sha, "at": at, "basis": basis}
    if run_id:
        record["runId"] = str(run_id)
    return record


def ci_validation_problem(manifest_path, phase_id, record, validator):
    """Why the plan with `record` as phase `phase_id`'s `ci` would not
    validate, or None - asked of the plan as it is now and as the record would
    leave it, through the plugin's own validator with the published schema
    bound in (`_manifest_rules.bound_validator`). Only what the record ADDS
    refuses - a finding, or a line the schema check raised, the `--strict`
    reading - and the one copy of that rule is `_evidence_io.added_findings`,
    which the full run's held runs are checked by too."""
    def put(plan):
        held = [p for p in plan.get("phases") or []
                if isinstance(p, dict) and str(p.get("id")) == str(phase_id)]
        if not held:
            return "no phase %s in the assembled plan" % (phase_id,)
        held[0][CI_KEY] = record
        return None
    return _ev.added_findings(manifest_path, put, validator,
                              _rules.SCHEMA_CODE_PREFIX)


# What a person does next when the record itself is refused: the record is
# this verb's own composition, so the plan or the plugin is at fault, and the
# phase still has a way on that does not need CI's word recorded.
CI_REFUSED_NEXT = (
    "Run validate-manifest.py on the plan and repair what it reports, then run "
    "this again; if the plan is clean, file it with /audit:bug. To go on "
    "without recording CI, take `ci.cadence` out of the audit config.")


# What a phase's `ci` keeps beside its newest run. `history` holds every record
# written, in order - the phase used to hold its newest run alone, so a run a
# later one replaced was left to the journal. `red` is the ONE record of "CI red
# at the phase head": the newest red run's head, run, conclusion and failing
# jobs and steps, and `openedBy`, the run that turned the phase red. A later
# red run UPDATES it - one open record per phase, never one per run - and a
# green run closes it (`closedBy`, `closedSha`, `closedAt`), where it stays. A
# run that says neither - cancelled, skipped, not concluded, not listed -
# leaves it as it was: CI has not said the head is green.
CI_HISTORY_KEY = "history"
CI_RED_KEY = "red"
CI_GREEN = ("success",)
# The fields of a written record that `history` and `red` copy: never the
# history itself, the red record, or `supersedes`, which history's order says.
CI_RUN_FIELDS = ("runId", "sha", "conclusion", "basis", "at", "failing",
                 "failingWhy")


def open_red(record):
    """The open "CI red at the phase head" record a phase's `ci` holds, or
    None - None for a `red` record a green run closed, and for a plan written
    before `red` existed, whose red runs were filed as bugs instead."""
    red = record.get(CI_RED_KEY) if isinstance(record, dict) else None
    return red if isinstance(red, dict) and not red.get("closedBy") else None


def _run_entry(record):
    return dict((k, record[k]) for k in CI_RUN_FIELDS if k in record)


def _later_head(red_sha, green_sha):
    """Whether a green run's head is one the red record can be closed by: both
    heads named, and not the same one."""
    return bool(red_sha) and bool(green_sha) and red_sha != green_sha


def _same_head_not_the_code(red, green_sha):
    """Whether a green run at the very head the red record names closes it: the
    red ended `timed_out` or `startup_failure` (in `CI_RED`, not `failure`) -
    CI's own word, not the code's - so a rerun of that head is the answer a
    failure's is not. A `failure` is the code graded red; a rerun of it fixes
    nothing. A record or run naming no head, or a red naming no conclusion,
    cannot be told apart, so it does not close."""
    return (bool(green_sha) and green_sha == red.get("sha")
            and red.get("conclusion") in CI_RED
            and red.get("conclusion") != "failure")


def _red_after(previous_red, written):
    """What `red` holds once `written` is the phase's newest run: updated by a
    red run (keeping the run that opened it), closed by a green run at a
    DIFFERENT head - or at the same head when the red's conclusion is not
    `failure` - and otherwise as it was - None when there was none and the run
    is not red.

    A green run closes when its `sha` is set and differs from the red record's
    `sha`. At the very head CI graded red it closes only a red that ended
    `timed_out` or `startup_failure`; a `failure` is the code graded red, so
    green there is a rerun of the same code, not a fix, and the head needs a
    commit CI grades green. A record or run naming no `sha` cannot be
    compared, so it does not close either - the basis is missing, and the
    record stays open rather than being closed on a guess. What a differing
    sha cannot tell is older from newer: a green run read late for an EARLIER
    head still closes it, because a head's age is not in the run's record."""
    conclusion = written.get("conclusion")
    held = open_red({CI_RED_KEY: previous_red})
    if conclusion in CI_RED:
        red = _run_entry(written)
        red.pop("basis", None)
        red["openedBy"] = str((held or {}).get("openedBy")
                              or (held or {}).get("runId")
                              or written.get("runId") or "")
        return red
    if held is not None and conclusion in CI_GREEN \
            and (_later_head(held.get("sha"), written.get("sha"))
                 or _same_head_not_the_code(held, written.get("sha"))):
        return dict(held, closedBy=str(written.get("runId") or ""),
                    closedSha=written.get("sha"), closedAt=written.get("at"))
    return previous_red if isinstance(previous_red, dict) else None


def _unchanged(previous, record):
    """Whether `record` says nothing `previous` did not but when it was read -
    `history` and `red` are kept by the write, never compared."""
    kept = ("at", CI_HISTORY_KEY, CI_RED_KEY)
    return (dict((k, v) for k, v in previous.items() if k not in kept)
            == dict((k, v) for k, v in record.items() if k not in kept))


def _put_ci(body, sharded, phase_id, record, check):
    """`write_plan_file`'s change: `(body | None, problem | None, (previous,
    written))`. The record names the run it replaced, carries every earlier
    run in `history` - a record written before `history` existed is its first
    entry - and the phase's one `red` record as this run leaves it
    (`_red_after`); the same record again is no change at all; a record `check`
    refuses (`ci_validation_problem`) is never put."""
    phases = [body] if sharded else [
        p for p in (body.get("phases") or [])
        if isinstance(p, dict) and str(p.get("id")) == str(phase_id)]
    if not phases or not isinstance(phases[0], dict):
        return None, "no phase %s in this plan file" % (phase_id,), None
    phase = phases[0]
    previous = phase.get(CI_KEY) if isinstance(phase.get(CI_KEY), dict) else None
    written = dict(record)
    if previous and previous.get("runId") != record.get("runId") \
            and previous.get("runId"):
        written["supersedes"] = str(previous["runId"])
    elif previous and previous.get("supersedes"):
        written["supersedes"] = previous["supersedes"]
    if previous is not None and _unchanged(previous, written):
        return None, None, (previous, previous)
    history = list((previous or {}).get(CI_HISTORY_KEY) or [])
    if previous and not history:
        history = [_run_entry(previous)]
    written[CI_HISTORY_KEY] = history + [_run_entry(written)]
    red = _red_after((previous or {}).get(CI_RED_KEY), written)
    if red is not None:
        written[CI_RED_KEY] = red
    problem = check(written)
    if problem:
        return None, ("the plan with this record would not validate (%s), so "
                      "nothing was written. %s" % (problem, CI_REFUSED_NEXT)), None
    phase[CI_KEY] = written
    return body, None, (previous, written)


def _say_ci(project, phase_id, record):
    """The `phase.ci` journal row of the `ci` record just written on phase
    `phase_id`: the run id, the sha (as `head`), the conclusion and the basis,
    a field the record does not hold left out. The phase keeps every record
    in `ci.history` as well; this row is the journal's own copy, which the
    trail audit matches the phase's newest run against. ADVISORY: the record
    is written whether or not the row lands."""
    ids = {"phaseId": str(phase_id)}
    if record.get("runId"):
        ids["runId"] = record["runId"]
    said = {"head": record.get("sha"),
            "conclusion": record.get("conclusion"),
            "basis": record.get("basis")}
    _journal_io.append_event(
        project, _journal_io.PHASE_CI_ACTION, ids,
        dict((key, value) for key, value in said.items() if value is not None))


def write_ci(project, manifest_path, phase_id, record):
    """`{"written", "reason", "previous", "record", "releaseRefused"}` - the
    record put on the phase through `_evidence_io.write_plan_file`, the one save
    of a plan file: the lock every plan writer takes, the file read under it,
    and the plan revalidated with the record in place before the save.
    `written` False with no reason is the same record already there. A record
    written also appends a `phase.ci` journal row (`_say_ci`)."""
    validator = _rules.bound_validator()
    if validator.unreadable:
        return {"written": False, "reason": (
            "%s, so the record could not be checked and nothing was written"
            % ("; ".join(str(u) for u in validator.unreadable),))}
    path, sharded = _ev._phase_file(manifest_path, phase_id)
    if not path or not os.path.exists(path):
        return {"written": False, "reason": "no file holds phase %s, so nothing "
                                            "was written" % (phase_id,)}
    got = _ev.write_plan_file(
        project, path, lambda body: _put_ci(
            body, sharded, phase_id, record,
            lambda written: ci_validation_problem(manifest_path, phase_id,
                                                  written, validator)),
        "recording phase %s's CI run" % (phase_id,),
        outcome="nothing was written to the plan",
        repair="run this again once the lock is free")
    previous, written = got["answer"] or (None, None)
    if got["written"]:
        _say_ci(project, phase_id, written)
    return {"written": got["written"], "reason": got["reason"],
            "previous": previous, "record": written,
            "releaseRefused": got["releaseRefused"]}


def failing_said(red):
    """The failing jobs and their failing steps a red record names, in one
    clause - or its `failingWhy` when the list cannot say them."""
    named = ["%s%s" % (f.get("job"), " (step %s)" % (", ".join(f["steps"]),)
                       if f.get("steps") else " (no failing step listed)")
             for f in red.get("failing") or [] if isinstance(f, dict)]
    return ("failing " + "; ".join(named) if named
            else red.get("failingWhy") or "its failing jobs are not recorded")


def red_clause(previous, written):
    """The clause the summary line carries for what this run did to the
    phase's one CI-red record: opened, updated, closed, or nothing."""
    before, after = open_red(previous), (written or {}).get(CI_RED_KEY)
    after = after if isinstance(after, dict) else None
    if after is not None and not after.get("closedBy") and (
            before is None or before != after):
        return ("; CI red at the phase head is %s (opened by run %s), %s - it "
                "holds sign-off and landing, not a task gate, until a green "
                "run" % ("updated" if before is not None else "open",
                         after.get("openedBy"), failing_said(after)))
    if before is not None and after is not None and after.get("closedBy"):
        return ("; it closes the CI-red record opened by run %s"
                % (after.get("openedBy"),))
    return ""


def record_ci_run(manifest_path, project, phase_id, run_id, unreported, out):
    """`--ci-run` (`run_id` given) or `--ci-unreported` (`unreported` the
    triple `(sha, basis, run_id or None)`): the exit code. Everything a
    refusal leaves is said on one line, with what to do next, and nothing is
    written past it."""
    at = _utc_stamp.utc_stamp()
    run = None
    if run_id is not None:
        code, text, err = ci_view(run_id, project)
        run, why = read_ci_run(run_id, code, text, err)
        if run is None:
            out("%s cannot read CI run %s: %s; nothing was written. Run this "
                "again once `gh run view %s` answers, or record that it could "
                "not be read with --ci-unreported <sha> --run %s --basis TEXT"
                % (PREFIX, run_id, why, run_id, run_id))
            return E_UNREAD
        jobs, jobs_why = None, None
        if run["status"] == "completed" and run["conclusion"] in CI_RED:
            jcode, jtext, jerr = ci_view(run_id, project, CI_JOBS_FIELDS)
            jobs, jobs_why = read_ci_jobs(jcode, jtext, jerr)
        record = ci_record(run, at, jobs, jobs_why)
    else:
        sha, basis, listed = unreported
        record = unreported_record(sha, basis, at, listed)
    got = write_ci(project, manifest_path, phase_id, record)
    if got.get("releaseRefused"):
        out("%s %s" % (PREFIX, got["releaseRefused"]))
    if not got["written"] and got["reason"]:
        out("%s cannot record %s on %s.%s: %s" % (
            PREFIX, "CI run %s" % (run_id,) if run_id is not None
            else "an unreported CI run", phase_id, CI_KEY, got["reason"]))
        return E_FAIL
    where = "%s.%s" % (phase_id, CI_KEY)
    if run is None:
        out("%s recorded %s as not reported: %s" % (PREFIX, where, record["basis"]))
        return E_OK
    if "conclusion" not in record:
        out("%s recorded run %s as not reported on %s (%s)"
            % (PREFIX, run_id, where, run["status"]))
        return E_OK
    said = ("recorded run %s (%s) on %s" if got["written"]
            else "run %s (%s) is already recorded on %s") % (
                run_id, run["conclusion"], where)
    tail = red_clause(got.get("previous"), got.get("record")) \
        if got["written"] else ""
    if not got["written"] and open_red(got.get("record")):
        tail = "; CI red at the phase head stays open, %s" % (
            failing_said(open_red(got["record"])),)
    out("%s %s%s" % (PREFIX, said, tail))
    return E_OK


def _ci_usage(args, manifest):
    """The usage error a CI flag earns, or None."""
    asked = args.ci_run is not None or args.ci_unreported is not None
    if not asked:
        return ("--phase, --basis and --run belong to --ci-run/--ci-unreported"
                if args.phase is not None or args.basis is not None
                or args.run is not None else None)
    if args.run is not None and args.ci_unreported is None:
        return ("--run names the run --ci-unreported could not read; --ci-run "
                "takes its run id itself")
    if args.ci_run is not None and args.ci_unreported is not None:
        return "--ci-run reads a run and --ci-unreported records none; pass one"
    if args.learn_from is not None:
        return ("--ci-run/--ci-unreported record a CI run and run no gate, so "
                "--learn-from has no place beside them")
    if not args.phase:
        return "a CI run is recorded on a phase: pass --phase <id>"
    if args.ci_unreported is not None and not (args.basis or "").strip():
        return ("--ci-unreported records no run, so --basis says why: pass "
                "--basis TEXT, or - to read it from stdin")
    if args.ci_run is not None and args.basis is not None:
        return ("--basis is --ci-unreported's; a run read with --ci-run says its "
                "own state")
    if not any(isinstance(p, dict) and str(p.get("id")) == str(args.phase)
               for p in manifest.get("phases") or []):
        return "no phase %s in the plan" % (args.phase,)
    return None


def main(argv, out=print):
    p = argparse.ArgumentParser(prog="full-gate.py", add_help=True)
    p.add_argument("manifest")
    p.add_argument("--project-dir", dest="project_dir", default=None)
    p.add_argument("--learn-from", dest="learn_from", default=None,
                   metavar="RUNID")
    p.add_argument("--ci-run", dest="ci_run", default=None, metavar="RUNID")
    p.add_argument("--ci-unreported", dest="ci_unreported", default=None,
                   metavar="SHA")
    p.add_argument("--phase", dest="phase", default=None)
    p.add_argument("--basis", dest="basis", default=None)
    p.add_argument("--run", dest="run", default=None, metavar="RUNID")
    _claude_home.attach_usage_hint(p)
    try:
        args = p.parse_args(argv)
    except SystemExit as exc:
        return E_USAGE if exc.code else E_OK
    if args.basis == "-":
        args.basis = sys.stdin.read().strip()
    try:
        manifest = _mio.load_manifest(args.manifest)
    except Exception as exc:
        out("%s cannot read the manifest: %s" % (PREFIX, exc))
        return E_USAGE
    wrong = _ci_usage(args, manifest)
    if wrong:
        out("%s %s; nothing was asked or written - `full-gate.py --help` "
            "lists the flags" % (PREFIX, wrong))
        return E_USAGE
    # THE PLUGIN'S ONE ANSWER to which project a named manifest belongs to
    # (`_panel_write.project_of_manifest`: the first ancestor holding
    # `.claude/` or `.git`, the default layout's root, else the manifest's own
    # directory) - never a count of directories, which is right only for
    # `<T>/docs/audit/<file>`. It is handed to the runner as `--project-dir`
    # below, so the plan read here is the one the run was recorded into.
    project = args.project_dir or _panel_write.project_of_manifest(
        args.manifest)
    if args.learn_from is not None:
        return learn_from(args.manifest, project, args.learn_from, out)
    if args.ci_run is not None or args.ci_unreported is not None:
        return record_ci_run(args.manifest, project, args.phase, args.ci_run,
                             (args.ci_unreported, args.basis, args.run), out)
    if not declares_full_gate(manifest):
        left = _ev.full_gate(manifest)["reviewOnly"]
        out(REVIEW_ONLY_LEFT_OUT % (PREFIX, ", ".join(left)) if left
            else NO_THIRD_PLACE)
        return E_OK
    printed = []

    def tee(line):
        printed.append(line)
        out(line)

    started = start_moment()
    code = _run_full_gate(args.manifest, project, tee)
    if code == E_OK:
        return code
    # LEARNING IS ADVISORY, THE VERDICT IS NOT: a row this file cannot read
    # must not turn the runner's red into a traceback with no verdict line.
    try:
        failed = learn(args.manifest, project, printed, started, out)
    except Exception as exc:
        out("%s learned nothing: learning from the run raised %s: %s"
            % (PREFIX, type(exc).__name__, exc))
        failed = 0
    out("%s the run is still red - exit %d from run-test-gate.py blocks the "
        "push, whatever was learned%s"
        % (PREFIX, code, "" if not failed
           else "; %d learning verb(s) failed, printed above" % (failed,)))
    return code


if __name__ == "__main__":
    from _output import safe_stdio
    safe_stdio()
    raise SystemExit(main(sys.argv[1:]))
